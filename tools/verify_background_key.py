"""验证蓝色星原是否响应 PostMessage 后台发键。

在游戏运行、窗口可见的情况下执行（不需要窗口在前台）：
    .venv\\Scripts\\python.exe tools\\verify_background_key.py E

会向游戏窗口 PostMessage 一个按键，然后观察游戏内角色是否响应。
"""

import sys
import time

import win32api
import win32con
import win32gui


def find_game_window():
    found = []

    def enum_cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        try:
            cls = win32gui.GetClassName(hwnd)
            title = win32gui.GetWindowText(hwnd)
        except Exception:
            return True
        if cls == "UnityWndClass" and title:
            found.append((hwnd, cls, title))
        return True

    win32gui.EnumWindows(enum_cb, None)
    return found


def main():
    args = sys.argv[1:]
    key_name = args[0] if args else "E"

    wins = find_game_window()
    if not wins:
        print("未找到 UnityWndClass 游戏窗口。请先启动游戏并让它可见（不必在前台）。")
        return 1

    print(f"找到 {len(wins)} 个候选窗口：")
    for hwnd, cls, title in wins:
        print(f"  hwnd={hwnd}  class={cls}  title={title!r}")

    hwnd = wins[0][0]
    fg = win32gui.GetForegroundWindow()
    print(f"\n目标 hwnd={hwnd}")
    print(f"当前前台 hwnd={fg}  →  {'游戏在前台' if fg == hwnd else '游戏在后台（这正是要测的场景）'}")

    vk = win32api.VkKeyScan(key_name) & 0xFF
    scan = win32api.MapVirtualKey(vk, 0)
    lparam_down = (scan << 16) | 1
    lparam_up = lparam_down | (1 << 30) | (1 << 31)

    print(f"\n向窗口 PostMessage WM_KEYDOWN/WM_KEYUP: key={key_name!r} vk={vk} scan={scan}")
    win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, vk, lparam_down)
    time.sleep(0.05)
    win32gui.PostMessage(hwnd, win32con.WM_KEYUP, vk, lparam_up)
    print("已发送。请观察游戏内是否响应该按键。")
    print("\n对照：如果角色没反应，说明游戏不监听 WM_KEYDOWN（PostMessage 后台发键不可用）；")
    print("      如果角色有反应，说明后台键盘可行。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
