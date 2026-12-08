"""家园建筑列表的模板识别。

移植自 AzurAssistant（AGPL-3.0）的 Vision/TemplateCatalog.cs 与
OpenCvTemplateMatcher.cs，保持其匹配语义：

- recognition.json 声明每个模板的搜索区域、阈值、SHA256 与颜色通道
- 灰度通道用 BGRA2GRAY；RedMinusBlue 用 R/2 - B/2 + 127.5 压掉中性光照
- 匹配用 cv2.TM_CCOEFF_NORMED，取最大响应，支持反向对比
- 命中中心 = 搜索区左上 + 峰值坐标 + 模板尺寸/2
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

DEFAULT_UI_THRESHOLD = 0.85
TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "assets" / "home_templates"
MANIFEST_NAME = "recognition.json"


@dataclass(frozen=True)
class Region:
    """参考分辨率（1920x1080）下的像素矩形。"""

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def validate(self, frame_width: int, frame_height: int) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"搜索区域尺寸无效: {self}")
        if self.x < 0 or self.y < 0 or self.right > frame_width or self.bottom > frame_height:
            raise ValueError(f"搜索区域越界: {self} 帧={frame_width}x{frame_height}")


@dataclass(frozen=True)
class Match:
    """一次模板命中：相似度与命中中心。"""

    score: float
    x: int
    y: int


@dataclass(frozen=True)
class TemplateDef:
    file: str
    search: Region
    sha256: str
    threshold: float
    channel: str | None = None


class TemplateCatalog:
    """加载并校验模板清单，提供命中查询。"""

    def __init__(self, directory: Path | str | None = None, manifest_file: str = MANIFEST_NAME):
        self.directory = Path(directory) if directory is not None else TEMPLATE_DIR
        manifest_path = self.directory / manifest_file
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if data.get("SchemaVersion") not in (1, 2):
            raise ValueError("模板清单版本不受支持")
        self.reference_width = int(data["ReferenceWidth"])
        self.reference_height = int(data["ReferenceHeight"])
        raw = data.get("Templates") or {}
        if not raw:
            raise ValueError("模板清单为空")

        self._defs: dict[str, TemplateDef] = {}
        self._images: dict[str, np.ndarray] = {}
        for template_id, item in raw.items():
            search = item["Search"]
            definition = TemplateDef(
                file=item["File"],
                search=Region(search["X"], search["Y"], search["Width"], search["Height"]),
                sha256=item["Sha256"],
                threshold=float(item.get("Threshold", DEFAULT_UI_THRESHOLD)),
                channel=item.get("Channel"),
            )
            if definition.channel is not None and data.get("SchemaVersion") == 1:
                raise ValueError(f"Schema 1 不允许指定颜色通道: {template_id}")
            if not 0 < definition.threshold <= 1:
                raise ValueError(f"模板阈值无效: {template_id}")
            self._defs[template_id] = definition
            self._images[template_id] = self._load_image(template_id, definition)

    def _load_image(self, template_id: str, definition: TemplateDef) -> np.ndarray:
        path = self.directory / definition.file
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest.lower() != definition.sha256.lower():
            raise ValueError(f"模板校验失败: {template_id}")
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"模板无法解码: {template_id}")
        gray = _convert_channel(image, definition.channel)
        if float(gray.std()) < 1:
            raise ValueError(f"模板缺少可匹配的图像特征: {template_id}")
        if image.shape[1] > definition.search.width or image.shape[0] > definition.search.height:
            raise ValueError(f"模板大于搜索区域: {template_id}")
        return gray

    def validate_frame(self, frame: np.ndarray) -> None:
        height, width = frame.shape[:2]
        if width != self.reference_width or height != self.reference_height:
            raise ValueError(f"此功能仅支持 {self.reference_width}x{self.reference_height} 客户区，当前 {width}x{height}")

    def search_region(self, template_id: str) -> Region:
        return self._defs[template_id].search

    def match(
        self,
        frame: np.ndarray,
        template_id: str,
        search: Region | None = None,
        *,
        allow_inverted_contrast: bool = False,
    ) -> Match | None:
        """在搜索区域内匹配模板，达到阈值才返回命中。"""
        definition = self._defs.get(template_id)
        if definition is None:
            raise KeyError(f"模板清单缺少 {template_id}")
        region = search or definition.search
        region.validate(frame.shape[1], frame.shape[0])
        crop = frame[region.y:region.bottom, region.x:region.right, :3]
        target = self._images[template_id]
        if target.shape[0] > crop.shape[0] or target.shape[1] > crop.shape[1]:
            raise ValueError(f"模板超出搜索区域: {template_id}")

        gray = _convert_channel(crop, definition.channel)
        if float(gray.std()) < 1:
            return None

        scores = cv2.matchTemplate(gray, target, cv2.TM_CCOEFF_NORMED)
        _, best, _, best_loc = cv2.minMaxLoc(scores)
        loc = best_loc
        if allow_inverted_contrast:
            inverted = -float(scores.min())
            if inverted > best:
                best, loc = inverted, cv2.minMaxLoc(scores)[2]
        if not np.isfinite(best) or best < definition.threshold:
            return None
        height, width = target.shape[:2]
        return Match(float(best), region.x + loc[0] + width // 2, region.y + loc[1] + height // 2)

    def bounds(self, template_id: str, hit: Match) -> Region:
        """命中的模板在帧中的实际矩形。"""
        target = self._images[template_id]
        height, width = target.shape[:2]
        return Region(hit.x - width // 2, hit.y - height // 2, width, height)


def _convert_channel(image: np.ndarray, channel: str | None) -> np.ndarray:
    """灰度，或 R/2 - B/2 + 127.5 的对立色通道。"""
    if channel in (None, "Gray"):
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if channel == "RedMinusBlue":
        b, _, r = cv2.split(image.astype(np.float32))
        return np.clip(r * 0.5 - b * 0.5 + 127.5, 0, 255).astype(np.uint8)
    raise ValueError(f"颜色通道不受支持: {channel}")
