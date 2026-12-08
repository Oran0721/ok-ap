"""后台运行开关：统一控制各处"要求窗口在前台"的检查。

默认前台模式（蓝色星原为 Unity 游戏，实测不响应 PostMessage 后台键，必须前台）。
设置环境变量 OKAP_BACKGROUND_KEYBOARD=1 可切换到后台模式做实验。
"""

from __future__ import annotations

import os

import win32gui


def background_enabled() -> bool:
    """是否允许在游戏窗口不在前台时仍然操作。默认关闭。"""
    return os.environ.get("OKAP_BACKGROUND_KEYBOARD", "0").strip() in ("1", "true", "True")


def is_foreground(hwnd) -> bool:
    """窗口在前台，或已启用后台模式时为真。"""
    if background_enabled():
        return True
    try:
        return bool(hwnd) and win32gui.GetForegroundWindow() == hwnd
    except Exception:
        return False
