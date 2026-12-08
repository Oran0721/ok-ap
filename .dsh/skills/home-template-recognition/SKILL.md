---
name: home-template-recognition
description: 当要在 ok-ap 里开发家园（建筑列表、孵化桩、制作、农田、餐桌）相关识别功能时使用。提供 AzurAssistant 移植来的模板识别系统：TemplateCatalog 模板匹配、BuildingNumberReader 建筑编号寻址。也用于给其他界面添加模板识别（需扩展 recognition.json）。
---

# 家园模板识别系统

移植自 [AzurAssistant](https://github.com/1848639272/AzurAssistant)（AGPL-3.0）的视觉识别层。
**这是本项目的现成能力，开发家园相关功能时先复用它，不要重新实现模板匹配。**

## 两个模块

| 文件 | 作用 |
|---|---|
| `src/image/home_templates.py` | `TemplateCatalog`：加载模板清单、匹配、坐标换算 |
| `src/image/home_buildings.py` | `BuildingNumberReader`：建筑列表编号寻址 |

## 资源

`assets/home_templates/`：**55 个 PNG + `recognition.json`**

`recognition.json` 每个模板声明：

```json
"building-no": {
  "File": "building-no.png",
  "Search": { "X": 205, "Y": 145, "Width": 1175, "Height": 790 },
  "Threshold": 0.85,
  "Sha256": "32f4cc8f...",
  "SourceCrop": { "X": 219, "Y": 190, "Width": 49, "Height": 24 },
  "Channel": null      // 可选: "Gray"(默认) | "RedMinusBlue"
}
```

- **坐标全部基于 1920×1080 客户区**，`TemplateCatalog.validate_frame()` 会拒绝其他分辨率
- **加载时校验 SHA256**，模板被改动会直接报错
- `SourceCrop` 记录了模板在原始截图里的裁剪位置，便于日后重截

## TemplateCatalog 用法

```python
from src.image.home_templates import TemplateCatalog

catalog = TemplateCatalog()                    # 默认读 assets/home_templates
catalog.validate_frame(frame)                  # 非 1920x1080 会抛 ValueError

hit = catalog.match(frame, "building-no")      # 用清单里的 Search 区域
if hit:
    hit.score, hit.x, hit.y                    # 相似度与命中中心

# 指定搜索区域（局部搜索更快更准）
from src.image.home_templates import Region
hit = catalog.match(frame, "pile-ready", Region(x - 36, y + 156, 116, 48))

# 支持反向对比（明暗相反的同类元素）
hit = catalog.match(frame, "close", allow_inverted_contrast=True)

# 命中后的实际矩形
box = catalog.bounds("building-no", hit)
```

**匹配语义**（与上游一致，勿改）：

- 灰度：`cv2.COLOR_BGR2GRAY`
- `RedMinusBlue`：`R/2 - B/2 + 127.5`，压掉中性光照只留冷暖形变
- 算法：`cv2.TM_CCOEFF_NORMED` 取最大值
- 命中中心：`search.x + peak.x + w/2`（模板左上角对齐，取几何中心）

## BuildingNumberReader 用法

```python
from src.image.home_buildings import BuildingNumberReader

reader = BuildingNumberReader(catalog, ocr=my_ocr)   # ocr 可选，仅未知建筑兜底用
cells = reader.scan(frame)                           # 空列表 = 编号规律不成立，不要动

for cell in cells:
    cell.number       # 建筑编号
    cell.column       # 0..3
    cell.y            # 行 y
    cell.state        # "pile-ready" | "pile-idle" | "pile-working" | None
    cell.is_pile      # 是否采集堆（孵化桩/产出堆）
    cell.label        # 编号标签坐标，用于 OCR 裁剪基准
    cell.open_point   # 点击进入该建筑的坐标
```

### 布局常量（勿随意改）

| 常量 | 值 | 说明 |
|---|---|---|
| `LIST_TOP` / `LIST_BOTTOM` | 148 / 932 | 列表纵向范围 |
| `ROW_PITCH` | 307 | 行距 |
| `COLUMN_COUNT` | 4 | 列数 |
| `label_x(c)` | `243 + 347.3*c` | 每列编号标签 x |

### 关键设计：编号规律校验

```python
if not headers or not self.validate_headers(headers):
    return []   # 编号不可信 → 整体放弃
```

它要求所有表头满足 `number == first + 4*row + column`、`(number-1) % 4 == column`、
纵坐标偏差 ≤3px。**任何一条不成立就返回空**——宁可不动，也不按错误编号乱点。

这是该模块最重要的鲁棒性来源：气泡遮挡导致个别编号读错时，不会误操作。

## 编号在业务里的用途（来自上游实践）

| 用途 | 做法 |
|---|---|
| **滚动到底判定** | 对比翻页前后编号集合；编号与 y 都不变 → 到底 |
| **精确点击** | 用 `building-open:{number}` 作为点击目标，坐标由编号推出 |
| **读取名称** | `CardTitleRegion(label) = (label.x-29, label.y+14, 124, 28)` 裁 OCR |
| **枚举可见项** | `VisibleOpenNumbers` 取当前可见编号，逐个读名称 |

**编号是建筑列表的主键。** 没有它就只能硬编码像素坐标，列表一滚或建筑顺序变化全失效。

## 给新界面加模板识别

1. 从游戏截图裁出模板 PNG，存到 `assets/home_templates/`
2. 在 `recognition.json` 的 `Templates` 里加条目：`File`、`Search`（搜索区域）、
   `Threshold`、`Sha256`（`sha256sum` 生成）、`SourceCrop`、`Version`
3. 代码里 `catalog.match(frame, "你的模板名")`
4. **不要改匹配算法**——上游已验证，改了就偏离基线

## 扩展数字/状态识别

- 数字模板是 `building-digit-0..9`，单字符 16×24，靠 `read_digit` 的
  “最高分比次高分高 0.035” 消歧
- 状态模板是 `pile-ready/idle/working`，在同一 `Search` 区域依次尝试
- 建筑外观模板 `building-{bench,orchard,furnace,...}` 共 17 种，用于已知建筑分类

## 注意事项

- **必须 1920×1080 客户区**。其他分辨率要么先缩放，要么扩展 `recognition.json`
- `TemplateCatalog()` 初始化会读 55 个文件并校验 SHA256，**不要每帧新建**，缓存一个实例
- 模板是从游戏画面裁的，**游戏 UI 更新后需要重截**：用 `SourceCrop` 定位原位置重截，
  再更新 `Sha256`
- 目前 `BuildingNumberReader` 是独立模块，**尚未接入 `home_hatch_task.py`**。
  接入前需实机确认坐标，不要凭空假设流程

## 许可

模板与匹配语义来自 AzurAssistant（AGPL-3.0）。若要向上游提交本项目代码，
注意 `src/image/home_templates.py`、`src/image/home_buildings.py` 属衍生作品。
