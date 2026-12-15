"""Win32 SendInput keyboard simulation, foreground window inspection, and global hotkeys."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import random
import threading
import time
from typing import Callable

import pyperclip

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_ESCAPE = 0x1B
VK_DELETE = 0x2E
VK_V = 0x56
VK_W = 0x57
VK_F1 = 0x70
VK_F8 = 0x77
VK_F9 = 0x78

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
user32.VkKeyScanW.restype = wintypes.SHORT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetAncestor.restype = wintypes.HWND
user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL


def _send_inputs(*inputs: INPUT) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def send_vk(vk: int, key_up: bool = False) -> None:
    """Send a single virtual-key press or release with hardware scan code."""
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_KEYUP if key_up else 0
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)),
    )
    _send_inputs(inp)


def tap_vk(vk: int, dwell: float | None = None) -> None:
    """Press and release a virtual key with realistic key-hold dwell time."""
    hold = random.uniform(0.018, 0.048) if dwell is None else max(0.0, dwell)
    send_vk(vk, key_up=False)
    if hold > 0:
        time.sleep(hold)
    send_vk(vk, key_up=True)


def send_unicode_char(ch: str, dwell: float | None = None) -> None:
    """Type a character using physical VK+scancode + dwell time, with Unicode fallback."""
    if ch == "\n":
        tap_vk(VK_RETURN, dwell=dwell)
        return
    if ch == "\r":
        return
    if ch == "\t":
        tap_vk(VK_TAB, dwell=dwell)
        return

    hold = random.uniform(0.015, 0.042) if dwell is None else max(0.0, dwell)

    # Prefer physical VK + scan code for standard keyboard characters so JS/OS listeners
    # see natural keyCode, scanCode, Shift sequence, and non-zero dwell time.
    code = ord(ch)
    if code <= 0xFFFF:
        vk_res = user32.VkKeyScanW(ch)
        if vk_res != -1:
            vk = vk_res & 0xFF
            shift_state = (vk_res >> 8) & 0xFF
            # Only use VK path when at most Shift (bit 0) is required
            if shift_state in (0, 1):
                need_shift = shift_state == 1
                if need_shift:
                    send_vk(VK_SHIFT, key_up=False)
                    time.sleep(random.uniform(0.008, 0.020))
                send_vk(vk, key_up=False)
                if hold > 0:
                    time.sleep(hold)
                send_vk(vk, key_up=True)
                if need_shift:
                    time.sleep(random.uniform(0.006, 0.016))
                    send_vk(VK_SHIFT, key_up=True)
                return

        down = INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
            ),
        )
        up = INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=KEYBDINPUT(
                    wVk=0,
                    wScan=code,
                    dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                    time=0,
                    dwExtraInfo=0,
                )
            ),
        )
        _send_inputs(down)
        if hold > 0:
            time.sleep(hold)
        _send_inputs(up)
    else:
        # UTF-16 surrogate pair for characters outside BMP (e.g. emojis)
        encoded = ch.encode("utf-16-le")
        hi = int.from_bytes(encoded[0:2], "little")
        lo = int.from_bytes(encoded[2:4], "little")
        _send_inputs(
            INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=hi, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)),
            ),
            INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=lo, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)),
            ),
        )
        if hold > 0:
            time.sleep(hold)
        _send_inputs(
            INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(
                    ki=KEYBDINPUT(wVk=0, wScan=hi, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
                ),
            ),
            INPUT(
                type=INPUT_KEYBOARD,
                union=_INPUT_UNION(
                    ki=KEYBDINPUT(wVk=0, wScan=lo, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
                ),
            ),
        )


def send_backspace(count: int = 1) -> None:
    """Send one or more Backspace keystrokes."""
    for _ in range(count):
        tap_vk(VK_BACK)


def paste_text(text: str) -> None:
    """Paste text immediately via clipboard + Ctrl+V, preserving previous clipboard when possible."""
    try:
        prev = pyperclip.paste()
    except Exception:
        prev = None

    pyperclip.copy(text)
    time.sleep(0.05)
    _send_inputs(
        INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(wVk=VK_CONTROL, wScan=0, dwFlags=0, time=0, dwExtraInfo=0))),
        INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(wVk=VK_V, wScan=0, dwFlags=0, time=0, dwExtraInfo=0))),
        INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=KEYBDINPUT(wVk=VK_V, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)),
        ),
        INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=KEYBDINPUT(wVk=VK_CONTROL, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)),
        ),
    )
    if prev is not None:
        time.sleep(0.15)
        try:
            pyperclip.copy(prev)
        except Exception:
            pass


def get_foreground_window_title() -> str:
    """Return the title of the currently focused Windows application."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def list_open_windows(exclude_title: str = "WriteIt Desktop") -> list[tuple[int, str]]:
    """Return a list of (hwnd, title) for all visible top-level windows."""
    windows: list[tuple[int, str]] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title and exclude_title not in title:
            windows.append((int(hwnd), title))
        return True

    user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
    return windows


def focus_window(hwnd: int) -> bool:
    """Restore (if minimized) and bring the specified window handle to the foreground."""
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Allow SetForegroundWindow reliably from background/another process
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    cur_tid = kernel32.GetCurrentThreadId()
    attached = False
    if fg_tid and fg_tid != cur_tid:
        attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
    try:
        user32.BringWindowToTop(hwnd)
        ok = bool(user32.SetForegroundWindow(hwnd))
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
    return ok


def set_window_capture_excluded(tk_hwnd: int, exclude: bool) -> bool:
    """Hide or show a window in screen recorders (OBS, Windows Game Bar, Snipping Tool, etc.)."""
    GA_ROOT = 2
    WDA_NONE = 0x00000000
    WDA_EXCLUDEFROMCAPTURE = 0x00000011
    root_hwnd = user32.GetAncestor(tk_hwnd, GA_ROOT) or tk_hwnd
    affinity = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
    return bool(user32.SetWindowDisplayAffinity(root_hwnd, affinity))


def set_windows_visible_by_title(title_substr: str, visible: bool) -> int:
    """Hide or show all top-level windows whose title contains title_substr."""
    SW_HIDE = 0
    SW_SHOW = 5
    cmd = SW_SHOW if visible else SW_HIDE
    matched = 0
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        nonlocal matched
        if user32.GetParent(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if title_substr in buf.value:
            user32.ShowWindow(hwnd, cmd)
            matched += 1
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return matched


class GlobalHotkeyManager:
    """Manages Windows global hotkeys on a dedicated Win32 message-loop thread."""

    ID_TOGGLE_WINDOW = 1     # Alt+W
    ID_START_PAUSE = 2       # F8
    ID_STOP = 3              # F9
    ID_ESC_PAUSE = 4         # Esc (registered only while actively typing)
    ID_TOGGLE_WINDOW_F1 = 5  # F1

    def __init__(
        self,
        on_toggle_window: Callable[[], None],
        on_start_pause: Callable[[], None],
        on_stop: Callable[[], None],
        on_esc_pause: Callable[[], None],
    ) -> None:
        self._callbacks = {
            self.ID_TOGGLE_WINDOW: on_toggle_window,
            self.ID_TOGGLE_WINDOW_F1: on_toggle_window,
            self.ID_START_PAUSE: on_start_pause,
            self.ID_STOP: on_stop,
            self.ID_ESC_PAUSE: on_esc_pause,
        }
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._esc_active = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="GlobalHotkeyLoop")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    def set_esc_pause_enabled(self, enabled: bool) -> None:
        """Dynamically enable/disable Esc global pause so Esc works normally when not typing."""
        self._esc_active = enabled
        if not self._thread_id:
            return
        # Use custom app message WM_APP + 1 (0x8001) to register/unregister on the loop thread
        user32.PostThreadMessageW(self._thread_id, 0x8001, 1 if enabled else 0, 0)

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        user32.RegisterHotKey(None, self.ID_TOGGLE_WINDOW, MOD_ALT | MOD_NOREPEAT, VK_W)
        user32.RegisterHotKey(None, self.ID_TOGGLE_WINDOW_F1, MOD_NOREPEAT, VK_F1)
        user32.RegisterHotKey(None, self.ID_START_PAUSE, MOD_NOREPEAT, VK_F8)
        user32.RegisterHotKey(None, self.ID_STOP, MOD_NOREPEAT, VK_F9)
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                cb = self._callbacks.get(msg.wParam)
                if cb:
                    try:
                        cb()
                    except Exception:
                        pass
            elif msg.message == 0x8001:
                if msg.wParam:
                    user32.RegisterHotKey(None, self.ID_ESC_PAUSE, MOD_NOREPEAT, VK_ESCAPE)
                else:
                    user32.UnregisterHotKey(None, self.ID_ESC_PAUSE)

        user32.UnregisterHotKey(None, self.ID_TOGGLE_WINDOW)
        user32.UnregisterHotKey(None, self.ID_TOGGLE_WINDOW_F1)
        user32.UnregisterHotKey(None, self.ID_START_PAUSE)
        user32.UnregisterHotKey(None, self.ID_STOP)
        user32.UnregisterHotKey(None, self.ID_ESC_PAUSE)
