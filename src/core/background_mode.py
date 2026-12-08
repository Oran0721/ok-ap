"""后台运行开关：统一控制各处"要求窗口在前台"的检查。

默认后台模式开启（与 GameInteraction 的 PostMessage 后台发键配套）。
设置环境变量 OKAP_BACKGROUND_KEYBOARD=0 可整体退回前台模式。
"""

from __future__ import annotations

import os

import win32gui


def background_enabled() -> bool:
    """是否允许在游戏窗口不在前台时仍然操作。"""
    return os.environ.get("OKAP_BACKGROUND_KEYBOARD", "1").strip() not in ("0", "false", "False")


def is_foreground(hwnd) -> bool:
    """窗口在前台，或已启用后台模式时为真。"""
    if background_enabled():
        return True
    try:
        return bool(hwnd) and win32gui.GetForegroundWindow() == hwnd
    except Exception:
        return False
