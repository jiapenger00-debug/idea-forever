"""全局热键：直接调 Win32 RegisterHotKey，不引第三方库。

注册成功后在任何软件里按热键都能触发；被别的软件占用时注册失败，
调用方拿到的返回值是 False，界面上会说明并让用户改用窗口里的按钮。
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from typing import Callable

MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
HOTKEY_ID = 1

NAMED_KEYS = {
    "space": 0x20,
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "backspace": 0x08,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """把 'Ctrl+Shift+Space' 解析成 (修饰键位掩码, 虚拟键码)。解析不了返回 None。"""
    parts = [part.strip().lower() for part in (spec or "").split("+") if part.strip()]
    if len(parts) < 2:
        return None

    modifiers = 0
    key = None
    for part in parts:
        if part in MODIFIERS:
            modifiers |= MODIFIERS[part]
        elif part in NAMED_KEYS:
            key = NAMED_KEYS[part]
        elif len(part) == 1 and part.isalnum():
            key = ord(part.upper())
        else:
            return None

    if key is None or modifiers == 0:
        return None
    return modifiers | MOD_NOREPEAT, key


class HotkeyThread(threading.Thread):
    def __init__(self, spec: str, callback: Callable[[], None]) -> None:
        super().__init__(name="hotkey", daemon=True)
        self.spec = spec
        self.callback = callback
        self.registered = False

    def run(self) -> None:
        parsed = parse_hotkey(self.spec)
        if parsed is None:
            return
        modifiers, key = parsed

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        if not user32.RegisterHotKey(None, HOTKEY_ID, modifiers, key):
            return
        self.registered = True
        try:
            message = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) != 0:
                if message.message == WM_HOTKEY:
                    try:
                        self.callback()
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)


# 默认组合被别的软件占用时依次尝试这些。
FALLBACK_HOTKEYS = ("Ctrl+Alt+Space", "Ctrl+Shift+I", "Ctrl+Alt+I", "Ctrl+Shift+F9")


def start_hotkey(spec: str, callback: Callable[[], None], fallbacks=FALLBACK_HOTKEYS) -> str:
    """按顺序尝试注册热键，返回真正注册成功的那个；全部失败返回空字符串。"""
    candidates = [spec] + [item for item in fallbacks if item != spec]
    for candidate in candidates:
        thread = HotkeyThread(candidate, callback)
        thread.start()
        # 注册发生在子线程里，给它一点时间把结果写出来。
        thread.join(timeout=1.0)
        if thread.registered:
            return candidate
    return ""
