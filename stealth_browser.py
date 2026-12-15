"""Stealth Edge-powered (WebView2) browser excluded from Windows screen recorders & OBS."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import threading
import time

import webview

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL

WDA_EXCLUDEFROMCAPTURE = 0x00000011
MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_W = 0x57
VK_F1 = 0x70
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
SW_HIDE = 0
SW_SHOW = 5


def _get_own_window_handles() -> list[int]:
    """Return all top-level window handles owned by this process."""
    pid = os.getpid()
    handles: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if user32.GetParent(hwnd):
            return True
        win_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if win_pid.value == pid:
            handles.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return handles


def exclude_current_process_windows() -> int:
    """Apply WDA_EXCLUDEFROMCAPTURE to all visible windows owned by this process."""
    applied = 0
    for hwnd in _get_own_window_handles():
        if user32.IsWindowVisible(hwnd):
            if user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
                applied += 1
    return applied


def toggle_own_windows_visibility() -> None:
    """Hide or show this browser window when running standalone."""
    handles = _get_own_window_handles()
    if not handles:
        return
    any_visible = any(bool(user32.IsWindowVisible(h)) for h in handles)
    cmd = SW_HIDE if any_visible else SW_SHOW
    for hwnd in handles:
        user32.ShowWindow(hwnd, cmd)
        if cmd == SW_SHOW:
            user32.SetForegroundWindow(hwnd)


def _watch_and_exclude(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        exclude_current_process_windows()
        time.sleep(0.5)


def _hotkey_loop(stop_event: threading.Event, thread_id_holder: list[int]) -> None:
    """Register Alt+W and F1 for standalone mode (no-op if WriteIt Desktop already owns them)."""
    thread_id_holder.append(kernel32.GetCurrentThreadId())
    user32.RegisterHotKey(None, 1, MOD_ALT | MOD_NOREPEAT, VK_W)
    user32.RegisterHotKey(None, 2, MOD_NOREPEAT, VK_F1)

    msg = wintypes.MSG()
    while not stop_event.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_HOTKEY:
            toggle_own_windows_visibility()

    user32.UnregisterHotKey(None, 1)
    user32.UnregisterHotKey(None, 2)


def main() -> None:
    start_url = sys.argv[1] if len(sys.argv) > 1 else "https://www.google.com"
    storage_dir = Path.home() / ".writeit_browser"
    storage_dir.mkdir(parents=True, exist_ok=True)
    stop_event = threading.Event()
    hotkey_tid: list[int] = []

    watcher = threading.Thread(target=_watch_and_exclude, args=(stop_event,), daemon=True)
    hotkeys = threading.Thread(target=_hotkey_loop, args=(stop_event, hotkey_tid), daemon=True)

    window = webview.create_window(
        "Stealth Browser (Edge WebView2)",
        start_url,
        width=1120,
        height=760,
        resizable=True,
    )
    window.events.shown += lambda: exclude_current_process_windows()
    watcher.start()
    hotkeys.start()
    try:
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(storage_dir))
    finally:
        stop_event.set()
        if hotkey_tid:
            user32.PostThreadMessageW(hotkey_tid[0], WM_QUIT, 0, 0)


if __name__ == "__main__":
    main()
