"""Thin ctypes layer over the few Win32 calls the app needs."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
else:  # keep imports working on other platforms for tests
    user32 = None

VK = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "caps": 0x14,
    "`": 0xC0, "-": 0xBD, "=": 0xBB,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
VK.update({chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)})
VK.update({str(d): ord(str(d)) for d in range(10)})

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

WM_CLOSE = 0x0010
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


def parse_hotkey(spec: str) -> list[int]:
    keys = []
    for part in str(spec or "ctrl+space").lower().replace(" ", "").split("+"):
        if not part:
            continue
        if part not in VK:
            raise ValueError(f"unknown key: {part}")
        keys.append(VK[part])
    if not keys:
        raise ValueError("empty hotkey")
    return keys


class HotkeyWatcher(threading.Thread):
    """Push-to-talk: polls the key state so we see press *and* release."""

    def __init__(self, spec: str, on_press, on_release, poll: float = 0.012):
        super().__init__(daemon=True, name="hotkey")
        self.keys = parse_hotkey(spec)
        self.on_press = on_press
        self.on_release = on_release
        self.poll = poll
        self._stop = threading.Event()
        self._down = False

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        if not IS_WINDOWS:
            return
        while not self._stop.is_set():
            try:
                down = all(user32.GetAsyncKeyState(vk) & 0x8000 for vk in self.keys)
            except Exception:
                down = False
            if down and not self._down:
                self._down = True
                try:
                    self.on_press()
                except Exception:
                    pass
            elif not down and self._down:
                self._down = False
                try:
                    self.on_release()
                except Exception:
                    pass
            time.sleep(self.poll)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG))]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("ki", KEYBDINPUT), ("pad", ctypes.c_ubyte * 8)]


def type_text(text: str) -> None:
    """Type arbitrary unicode text into the focused window."""
    if not IS_WINDOWS or not text:
        return
    for ch in text:
        code = ord(ch)
        units = [code]
        if code > 0xFFFF:  # encode as a surrogate pair
            code -= 0x10000
            units = [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]
        for unit in units:
            for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
                inp = INPUT(type=INPUT_KEYBOARD,
                            ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=flags,
                                          time=0, dwExtraInfo=None))
                user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
                time.sleep(0.001)


def press_media_key(vk: int, times: int = 1) -> None:
    if not IS_WINDOWS:
        return
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)


def foreground_window() -> int:
    return int(user32.GetForegroundWindow()) if IS_WINDOWS else 0


def focus_window(hwnd: int) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.SetForegroundWindow(hwnd))
    except Exception:
        return False


def close_window(hwnd: int) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
    except Exception:
        return False


def set_dpi_aware() -> None:
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
