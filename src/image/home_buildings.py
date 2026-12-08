"""从家园生产建筑列表里读出每个建筑的编号与状态。

移植自 AzurAssistant（AGPL-3.0）的 Features/HomeCenter/BuildingNumberReader.cs，
保持其判定语义：

- 4 列布局：列 x = 243 + 347.3 * column，行距 307，列表纵向范围 148..932
- 先用 building-no 模板找 "NO." 前缀，再逐个字符用 building-digit-N 识别
- 只有全部表头都符合「行距 + 列序」规律时才认为编号可信，否则放弃
- 卡片状态用 pile-ready / pile-idle / pile-working 三个模板判定
- 有等距草地砖（绿色像素采样）才说明该格有建筑
- 名称完全可读但外观未知时，用 OCR 兜底判定是否为孵化桩
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from src.image.home_templates import Match, Region, TemplateCatalog

LIST_TOP = 148
LIST_BOTTOM = 932
ROW_PITCH = 307
COLUMN_COUNT = 4

STATES = ("pile-ready", "pile-idle", "pile-working")
ORDINARY_ART = (
    "bench", "starlight-mine", "orchard", "resonance", "pot",
    "furnace", "alchemy", "copper-mine", "forge", "elemental-stove", "feeder",
    "mill", "workshop", "tannery", "weaving", "smelter", "cooking",
)
HATCHERY_NAME = "孵化桩"


def label_x(column: int) -> int:
    """第 column 列编号标签的 x（243 + 347.3 * column）。"""
    return 243 + round(347.3 * column)


@dataclass(frozen=True)
class Header:
    """一个可读的建筑编号表头。"""

    column: int
    y: int
    number: int


@dataclass(frozen=True)
class BuildingCell:
    """扫描到的一个建筑格。"""

    number: int
    column: int
    x: int
    y: int
    state: str | None = None
    is_pile: bool = False
    basket: Match | None = None

    @property
    def label(self) -> tuple[int, int]:
        return label_x(self.column), self.y

    @property
    def open_point(self) -> tuple[int, int]:
        return label_x(self.column) + 60, self.y + 125


class BuildingNumberReader:
    """读取建筑列表的编号、状态与可点击位置。"""

    def __init__(self, catalog: TemplateCatalog, ocr=None):
        self.catalog = catalog
        self.ocr = ocr

    # ── 编号 ────────────────────────────────────────────────

    def find_headers(self, frame: np.ndarray) -> list[Header]:
        """在 4 列里找 "NO." 前缀并读出编号。"""
        headers: list[Header] = []
        for column in range(COLUMN_COUNT):
            top = LIST_TOP
            while top <= LIST_BOTTOM - 24:
                region = Region(label_x(column) - 30, top, 61, min(178, LIST_BOTTOM - top))
                prefix = self.catalog.match(frame, "building-no", region)
                if prefix is not None and not any(
                    h.column == column and abs(h.y - prefix.y) < 5 for h in headers
                ):
                    number = self.read_digits(frame, prefix)
                    if number > 0:
                        headers.append(Header(column, prefix.y, number))
                top += 150
        headers.sort(key=lambda h: h.y)
        return headers

    def read_digits(self, frame: np.ndarray, prefix: Match) -> int:
        """在 "NO." 右侧按列扫描墨迹，逐位识别数字。"""
        ink, paper = 255, 0
        gray = _green_channel(frame)
        for y in range(prefix.y - 9, prefix.y + 10, 2):
            for x in range(prefix.x - 22, prefix.x + 22, 2):
                value = int(gray[y, x])
                ink = min(ink, value)
                paper = max(paper, value)
        if paper - ink < 30:
            return 0

        threshold = ink + (paper - ink) * 0.37
        value = 0
        start = -1
        end = prefix.x + 24
        for x in range(end + 1, prefix.x + 121):
            dark = int(np.count_nonzero(gray[prefix.y - 9:prefix.y + 10, x] < threshold))
            if dark >= 2:
                if start < 0:
                    start = x
                end = x
            elif start >= 0:
                digit = self.read_digit(frame, start, end, prefix.y)
                if digit < 0 or (value == 0 and digit == 0):
                    return 0
                value = value * 10 + digit
                start = -1
            elif x - end > 7:
                return value
        return 0

    def read_digit(self, frame: np.ndarray, left: int, right: int, y: int) -> int:
        """用 10 个数字模板比对单字符，要求最高分比次高分高 0.035。"""
        middle = (left + right) // 2
        search = Region(middle - 12, y - 14, 25, 29)
        best = runner_up = 0.0
        result = -1
        for digit in range(10):
            hit = self.catalog.match(frame, f"building-digit-{digit}", search)
            if hit is None or abs(hit.x - middle) > 2 or abs(hit.y - y) > 2:
                continue
            if hit.score <= best:
                runner_up = max(runner_up, hit.score)
                continue
            runner_up = best
            best = hit.score
            result = digit
        return result if best - runner_up >= 0.035 else -1

    def validate_headers(self, headers: list[Header]) -> bool:
        """编号必须符合「行距 + 列序」规律，否则认为读数不可信。"""
        if not headers:
            return False
        first = headers[0]
        first_number = first.number - first.column
        for header in headers:
            row = round((header.y - first.y) / ROW_PITCH)
            if (header.number != first_number + COLUMN_COUNT * row + header.column
                    or (header.number - 1) % COLUMN_COUNT != header.column
                    or abs(header.y - first.y - row * ROW_PITCH) > 3):
                return False
        return True

    # ── 卡片 ────────────────────────────────────────────────

    def has_platform(self, frame: np.ndarray, x: int, y: int) -> bool:
        """生产建筑都站在等距草地砖上，空格子没有。"""
        gray = frame[:, :, 1].astype(np.int16)  # G
        blue = frame[:, :, 0].astype(np.int16)
        red = frame[:, :, 2].astype(np.int16)
        green_samples = 0
        for dy in range(103, 152, 5):
            for dx in range(-90, 91, 5):
                yy, xx = y + dy, x + dx
                if not (0 <= yy < frame.shape[0] and 0 <= xx < frame.shape[1]):
                    continue
                if gray[yy, xx] > blue[yy, xx] + 4 and gray[yy, xx] > red[yy, xx] + 18:
                    green_samples += 1
        return green_samples >= 55

    def read_cell(self, frame: np.ndarray, number: int, column: int, header_y: int,
                  numbered: bool) -> BuildingCell | None:
        """读取单个建筑格的状态与类型。"""
        x = label_x(column) + 60
        complete = header_y + 204 <= LIST_BOTTOM
        platform = header_y + 151 < LIST_BOTTOM and self.has_platform(frame, x, header_y)

        state = None
        if complete:
            for candidate in STATES:
                if self.catalog.match(frame, candidate, Region(x - 36, header_y + 156, 116, 48)) is not None:
                    state = candidate
                    break

        if not platform and state is None:
            # 最后一行可能被产出气泡裁切，遮住 NO. 标签
            top = max(LIST_TOP, header_y - 41)
            height = min(LIST_BOTTOM, header_y + 18) - top
            if height < 37 or self.catalog.match(
                frame, "building-yield-edge", Region(x - 103, top, 59, height)
            ) is None:
                return None

        cell = BuildingCell(number, column, x, header_y, state=state)
        if not numbered or not complete or not platform:
            return cell

        basket = self.catalog.match(frame, "pile-basket", Region(x - 46, header_y + 114, 94, 50))
        title_area = Region(label_x(column) - 29, header_y + 14, 124, 28)
        is_pile = basket is not None or self.catalog.match(frame, "pile-name", title_area) is not None

        if not is_pile:
            if state is None:
                return cell
            artwork = Region(x - 43, header_y + 89, 89, 73)
            known = any(
                self.catalog.match(frame, f"building-{kind}", artwork) is not None
                for kind in ORDINARY_ART
            )
            if not known and self.ocr is not None:
                # 新建筑类型可以靠完全可读的名称分类，不必补图
                name = self.ocr(frame, title_area)
                if name:
                    is_pile = name == HATCHERY_NAME
                    if not is_pile and any(ch in HATCHERY_NAME for ch in name):
                        return cell
        return BuildingCell(number, column, x, header_y, state=state, is_pile=is_pile, basket=basket)

    # ── 整体扫描 ────────────────────────────────────────────

    def scan(self, frame: np.ndarray) -> list[BuildingCell]:
        """扫描整张列表，返回所有识别到的建筑格。

        编号规律不成立时返回空列表：宁可不动，也不按错误编号乱点。
        """
        self.catalog.validate_frame(frame)
        headers = self.find_headers(frame)
        if not headers or not self.validate_headers(headers):
            return []

        first = headers[0]
        first_number = first.number - first.column
        numbered_set = {h.number for h in headers}

        top = first.y
        while top - ROW_PITCH >= LIST_TOP + 12:
            top -= ROW_PITCH

        cells: list[BuildingCell] = []
        y = top
        while y < LIST_BOTTOM:
            row = (y - first.y) // ROW_PITCH
            for column in range(COLUMN_COUNT):
                number = first_number + row * COLUMN_COUNT + column
                if number <= 0:
                    continue
                numbered = len(headers) >= 2 or number in numbered_set
                cell = self.read_cell(frame, number, column, y, numbered)
                if cell is not None:
                    cells.append(cell)
            y += ROW_PITCH
        return cells


def _green_channel(frame: np.ndarray) -> np.ndarray:
    """编号墨迹判定用的绿色通道（BGR 第 1 通道）。"""
    return frame[:, :, 1]
