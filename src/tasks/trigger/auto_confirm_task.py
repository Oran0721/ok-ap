"""自动确认系统弹窗：识别带「确认 / 取消」按钮的提示框并点击确认。

游戏里不少流程会被「本次…是否确认…」这类提示框挡住（孵化消耗星结卡、元素微粒
上限已满、家园等级提升等）。它们既不属于剧情跳过，也不在任何已注册页面里，现有
自动化跑到这里只能等超时。

判定思路
--------
提示框真正稳定的特征是**成对的底部按钮栏**：

1. 「确认」与「取消」出现在**同一行**（纵向偏移受限），说明它们属于同一组按钮栏，
   而不是正文里恰好出现的「确认」二字；
2. 「确认」位于「取消」右侧，且两者有明显横向间隔——按钮栏的固定排布。

只认「确认」文本会误点正文（例如「是否确认孵化?」本身也含「确认」），所以必须要求
同屏同时见到这两项；任一条件不成立就不点击。

「本次登录不再提示」
--------------------
按钮栏上方常有一行可选复选框，勾上后本次登录不再弹同一个框。开关打开时先点复选框，
再点确认。
"""

import re

from ok import Box, Logger, TriggerTask

from src.core.base_game_task import BaseGameTask
from src.icons import Icons

logger = Logger.get_logger(__name__)

# 按钮栏区域：屏幕中下部的横向条带，覆盖各类系统提示框的底部按钮。
BUTTON_BAND = (0.18, 0.52, 0.82, 0.95)
# 「本次登录不再提示」所在窄带：按钮栏正上方，比按钮栏窄。
REMEMBER_BAND = (0.30, 0.48, 0.70, 0.78)

# 两个按钮中心的最小横向间隔占按钮栏宽度的比例：太近说明是同一段文字被切开。
MIN_BUTTON_GAP_RATIO = 0.08
# 两个按钮中心的最大纵向偏移占按钮栏高度的比例：必须大致同一行。
MAX_BUTTON_ROW_OFFSET_RATIO = 0.12

REMEMBER_TEXTS = (
    re.compile(r"本次登[录錄]不再提示"),
    re.compile(r"^不再(?:提示|显示|弹出)$"),
    re.compile(r"(?i)don'?t\s+show\s+(?:this\s+)?again"),
)


def _matches(name: str, patterns) -> bool:
    """按语言条目匹配 OCR 文本；空格在 OCR 结果里不稳定，去掉再比一次。"""
    if not name:
        return False
    compact = "".join(name.split())
    for pattern in patterns:
        if isinstance(pattern, str):
            if name == pattern or compact == pattern:
                return True
        elif pattern.search(name) or pattern.search(compact):
            return True
    return False


class AutoConfirmTask(BaseGameTask, TriggerTask):
    """识别带「确认 / 取消」按钮的系统提示框并自动点击确认。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = self.tr("自动确认弹窗")
        self.description = self.tr(
            "识别带「确认 / 取消」按钮的系统提示框时自动点击确认，避免流程被弹窗卡住。"
        )
        self.icon = Icons.Trigger
        self.trigger_interval = 1.0
        self.default_config.update({"本次登录不再提示": False})
        self.config_description["本次登录不再提示"] = self.tr(
            "同时勾选弹窗上的「本次登录不再提示」类选项，使其在本次登录内不再弹出。"
        )

    def _button_pair(self, frame):
        """同一行找到「确认」与「取消」时返回 (confirm, cancel)，否则返回 None。"""
        confirms = self.lang.confirm_dialog.matchers_for_all_locales("confirm_button")
        cancels = self.lang.confirm_dialog.matchers_for_all_locales("cancel_button")
        if not confirms or not cancels:
            return None
        band = self.box_of_screen(*BUTTON_BAND)
        # 一次 OCR 拿全条带文本，再在本地分流成确认 / 取消，避免重复识别同一区域。
        texts = self.ocr(box=band, frame=frame)
        if not texts:
            return None
        found_confirm = [box for box in texts if _matches(box.name, confirms)]
        found_cancel = [box for box in texts if _matches(box.name, cancels)]
        if not found_confirm or not found_cancel:
            return None
        return self._closest_row_pair(found_confirm, found_cancel, band)

    @staticmethod
    def _closest_row_pair(confirms, cancels, band):
        """取同一行内横向间隔最大的一对「确认 / 取消」。"""
        best = None
        for confirm in confirms:
            confirm_cx, confirm_cy = confirm.center()
            for cancel in cancels:
                cancel_cx, cancel_cy = cancel.center()
                if abs(confirm_cy - cancel_cy) > band.height * MAX_BUTTON_ROW_OFFSET_RATIO:
                    continue
                gap = confirm_cx - cancel_cx
                if gap < band.width * MIN_BUTTON_GAP_RATIO:
                    continue
                if best is None or gap > best[0]:
                    best = (gap, confirm, cancel)
        return None if best is None else (best[1], best[2])

    def _remember_checkbox(self, frame):
        """按「本次登录不再提示」文本定位其左侧复选框，返回可点击的 Box 或 None。"""
        hits = self.ocr(box=self.box_of_screen(*REMEMBER_BAND), frame=frame)
        for text in hits:
            if not _matches(text.name, REMEMBER_TEXTS):
                continue
            # 复选框是文字最左侧的独立图标：以文字左边缘为界再向左取一个方形区域。
            size = max(10.0, text.height * 1.1)
            center_x = text.x - size * 0.5
            center_y = text.y + text.height * 0.5
            return Box(
                int(center_x - size / 2),
                int(center_y - size / 2),
                int(size),
                int(size),
                1.0,
                "remember_checkbox",
            )
        return None

    def run(self):
        frame = self.executor.nullable_frame()
        if frame is None:
            return
        pair = self._button_pair(frame)
        if pair is None:
            return
        confirm, _cancel = pair
        if self.config.get("本次登录不再提示"):
            checkbox = self._remember_checkbox(frame)
            if checkbox is not None:
                self.click(checkbox, after_sleep=0.2)
        logger.info("检测到系统确认弹窗，点击确认")
        self.click(confirm)
