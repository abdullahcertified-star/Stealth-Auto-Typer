"""Stealth Edge-powered (WebView2) browser excluded from Windows screen recorders & OBS."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import threading
import time
import urllib.parse

import clr

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")
import System.Drawing as Drawing  # type: ignore
import System.Windows.Forms as WinForms  # type: ignore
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
HOME_URL = "https://www.google.com"


def _get_own_window_handles() -> list[int]:
    """Return all top-level window handles owned by this process."""
    pid = os.getpid()
    handles: list[int] = []
    WNDENUMPROC = ctypes.WINFYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if hasattr(ctypes, "WINFYPE") else ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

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


def _resolve_url_or_search(raw: str) -> str:
    text = raw.strip()
    if not text:
        return HOME_URL
    if text.startswith(("http://", "https://", "file://")):
        return text
    if " " not in text and "." in text:
        return "https://" + text
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(text)


def _attach_toolbar(window: webview.Window) -> None:
    """Attach a native WinForms navigation + search bar above the WebView2 control."""
    form = getattr(window, "native", None)
    if form is None:
        return

    url_box_holder: list[WinForms.TextBox] = []

    def _build() -> None:
        bar = WinForms.Panel()
        bar.Dock = WinForms.DockStyle.Top
        bar.Height = 40
        bar.BackColor = Drawing.Color.FromArgb(30, 32, 36)
        bar.Padding = WinForms.Padding(6, 6, 6, 6)

        btn_font = Drawing.Font("Segoe UI", 10, Drawing.FontStyle.Bold)
        box_font = Drawing.Font("Segoe UI", 10)

        def _make_btn(label: str, width: int, on_click) -> WinForms.Button:
            b = WinForms.Button()
            b.Text = label
            b.Width = width
            b.Dock = WinForms.DockStyle.Left
            b.FlatStyle = WinForms.FlatStyle.Flat
            b.FlatAppearance.BorderSize = 0
            b.ForeColor = Drawing.Color.White
            b.BackColor = Drawing.Color.FromArgb(46, 49, 56)
            b.Font = btn_font
            b.Click += lambda _s, _e: on_click()
            return b

        url_box = WinForms.TextBox()
        url_box.Dock = WinForms.DockStyle.Fill
        url_box.Font = box_font
        url_box.BackColor = Drawing.Color.FromArgb(20, 22, 25)
        url_box.ForeColor = Drawing.Color.White
        url_box.BorderStyle = WinForms.BorderStyle.FixedSingle
        url_box.Text = HOME_URL
        url_box_holder.append(url_box)

        def _navigate() -> None:
            target = _resolve_url_or_search(url_box.Text)
            threading.Thread(target=lambda: window.load_url(target), daemon=True).start()

        def _on_key_down(_s, e) -> None:
            if e.KeyCode == WinForms.Keys.Enter:
                e.SuppressKeyPress = True
                _navigate()

        url_box.KeyDown += _on_key_down

        go_btn = WinForms.Button()
        go_btn.Text = "Go"
        go_btn.Width = 52
        go_btn.Dock = WinForms.DockStyle.Right
        go_btn.FlatStyle = WinForms.FlatStyle.Flat
        go_btn.FlatAppearance.BorderSize = 0
        go_btn.ForeColor = Drawing.Color.White
        go_btn.BackColor = Drawing.Color.FromArgb(37, 99, 235)
        go_btn.Font = Drawing.Font("Segoe UI", 9, Drawing.FontStyle.Bold)
        go_btn.Click += lambda _s, _e: _navigate()

        home_btn = _make_btn("⌂", 34, lambda: threading.Thread(target=lambda: window.load_url(HOME_URL), daemon=True).start())
        reload_btn = _make_btn("↻", 34, lambda: threading.Thread(target=lambda: window.evaluate_js("location.reload()"), daemon=True).start())
        fwd_btn = _make_btn("→", 34, lambda: threading.Thread(target=lambda: window.evaluate_js("history.forward()"), daemon=True).start())
        back_btn = _make_btn("←", 34, lambda: threading.Thread(target=lambda: window.evaluate_js("history.back()"), daemon=True).start())

        # Dock order matters: add Fill first, then Right, then Left buttons in reverse visual order
        bar.Controls.Add(url_box)
        bar.Controls.Add(go_btn)
        bar.Controls.Add(home_btn)
        bar.Controls.Add(reload_btn)
        bar.Controls.Add(fwd_btn)
        bar.Controls.Add(back_btn)

        form.Controls.Add(bar)
        # Ensure WebView2 (DockStyle.Fill) lays out below the Top bar
        bar.SendToBack()

    form.Invoke(WinForms.MethodInvoker(_build))

    def _sync_url() -> None:
        if not url_box_holder:
            return
        try:
            cur = window.get_current_url()
            if cur:
                form.Invoke(WinForms.MethodInvoker(lambda: setattr(url_box_holder[0], "Text", cur)))
        except Exception:
            pass

    window.events.loaded += _sync_url


def main() -> None:
    start_url = sys.argv[1] if len(sys.argv) > 1 else HOME_URL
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
        text_select=True,
        zoomable=True,
    )

    def _on_shown() -> None:
        exclude_current_process_windows()
        _attach_toolbar(window)

    window.events.shown += _on_shown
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
