"""WriteIt Desktop — Global Auto Typer, Write It Max, Cleaner, AI Check, and Apollo Assistant."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import pyperclip

from src.file_loader import load_text_from_file
from src.text_tools import (
    CleanOptions,
    align_text,
    call_llm_assistant,
    clean_text,
    detect_ai_patterns,
    humanize_offline,
)
from src.typer_engine import AutoTyperEngine, TypingConfig, TypingProgress, estimate_duration_seconds
from src.win_input import (
    GlobalHotkeyManager,
    focus_window,
    get_foreground_window_title,
    list_open_windows,
    set_window_capture_excluded,
    set_windows_visible_by_title,
)

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"


class WriteItApp(ctk.CTk):
    """Main desktop application window."""

    def __init__(self) -> None:
        super().__init__()
        self.title("WriteIt Desktop — Universal Auto Typer")
        self.geometry("760x740")
        self.minsize(640, 620)

        self._settings = self._load_settings()
        ctk.set_appearance_mode(self._settings.get("theme", "Dark"))
        ctk.set_default_color_theme("blue")

        self._last_external_window = "None detected"
        self._window_map: dict[str, int] = {}
        self._engine = AutoTyperEngine(
            on_progress=self._on_engine_progress,
            on_state_change=self._on_engine_state,
            on_countdown=self._on_engine_countdown,
        )
        self._hotkeys = GlobalHotkeyManager(
            on_toggle_window=lambda: self.after(0, self._toggle_window_visibility),
            on_start_pause=lambda: self.after(0, self._hotkey_start_pause),
            on_stop=lambda: self.after(0, self._stop_typing),
            on_esc_pause=lambda: self.after(0, self._pause_typing),
        )
        self._hotkeys.start()

        self._build_ui()
        self._refresh_metrics()
        self._poll_foreground_window()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------
    # Settings persistence
    # ------------------------------------------------------------------
    def _load_settings(self) -> dict:
        if CONFIG_PATH.exists():
            try:
                return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"theme": "Dark", "provider": "openai", "model": "", "api_key": ""}

    def _save_settings(self) -> None:
        self._settings["theme"] = self.theme_var.get()
        self._settings["provider"] = self.provider_var.get()
        self._settings["model"] = self.model_entry.get().strip()
        self._settings["api_key"] = self.api_key_entry.get().strip()
        CONFIG_PATH.write_text(json.dumps(self._settings, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # Header
        header = ctk.CTkFrame(self, corner_radius=0, height=48)
        header.pack(fill="x", padx=0, pady=0)

        title_lbl = ctk.CTkLabel(
            header,
            text="WriteIt Desktop",
            font=ctk.CTkFont(size=18, weight="bold"),
        )
        title_lbl.pack(side="left", padx=14, pady=10)

        self.target_lbl = ctk.CTkLabel(
            header,
            text="Target: Click any IDE or browser",
            font=ctk.CTkFont(size=12),
            text_color=("gray30", "gray70"),
        )
        self.target_lbl.pack(side="left", padx=10)

        self.pin_var = ctk.BooleanVar(value=False)
        pin_switch = ctk.CTkSwitch(
            header,
            text="Always on Top",
            variable=self.pin_var,
            command=self._toggle_always_on_top,
            width=42,
        )
        pin_switch.pack(side="right", padx=(6, 14), pady=10)

        self.stealth_var = ctk.BooleanVar(value=True)
        stealth_switch = ctk.CTkSwitch(
            header,
            text="Hide from Recorders",
            variable=self.stealth_var,
            command=self._toggle_capture_exclusion,
            width=42,
        )
        stealth_switch.pack(side="right", padx=(6, 6), pady=10)
        self.bind("<Map>", lambda _e: self._toggle_capture_exclusion(), add="+")
        self.after(150, self._toggle_capture_exclusion)
        self.after(600, self._toggle_capture_exclusion)

        # Hotkey banner
        hotkey_bar = ctk.CTkLabel(
            self,
            text="Global Hotkeys:  Alt+W / F1 Show/Hide Both   |   F8 Start / Pause   |   Esc Pause while typing   |   F9 Stop",
            font=ctk.CTkFont(size=11),
            text_color=("gray35", "gray65"),
        )
        hotkey_bar.pack(fill="x", padx=14, pady=(6, 0))

        # Tabs
        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=(4, 12))

        self.tab_typer = self.tabs.add("Auto Typer")
        self.tab_cleaner = self.tabs.add("Cleaner & AI Check")
        self.tab_apollo = self.tabs.add("Apollo & Humanizer")
        self.tab_settings = self.tabs.add("Settings")

        self._build_typer_tab()
        self._build_cleaner_tab()
        self._build_apollo_tab()
        self._build_settings_tab()

    def _build_typer_tab(self) -> None:
        # Top metric & quick-action row
        top_row = ctk.CTkFrame(self.tab_typer, fg_color="transparent")
        top_row.pack(fill="x", padx=6, pady=(4, 6))

        self.est_lbl = ctk.CTkLabel(top_row, text="Est. 0.0 min", font=ctk.CTkFont(size=12, weight="bold"))
        self.est_lbl.pack(side="left", padx=(0, 12))

        self.count_lbl = ctk.CTkLabel(top_row, text="0 words · 0 chars", font=ctk.CTkFont(size=12))
        self.count_lbl.pack(side="left")

        ctk.CTkButton(top_row, text="Import File", width=90, height=28, command=self._import_file).pack(side="right", padx=3)
        ctk.CTkButton(top_row, text="Clean", width=68, height=28, command=self._quick_clean_typer).pack(side="right", padx=3)
        ctk.CTkButton(top_row, text="Humanize", width=82, height=28, command=self._quick_humanize_typer).pack(side="right", padx=3)
        ctk.CTkButton(top_row, text="Check AI", width=80, height=28, command=self._quick_check_ai_typer).pack(side="right", padx=3)

        # Target Interface / Window Selector Row
        target_row = ctk.CTkFrame(self.tab_typer, fg_color="transparent")
        target_row.pack(fill="x", padx=6, pady=(0, 6))

        ctk.CTkLabel(target_row, text="Target Interface:", font=ctk.CTkFont(size=12, weight="bold")).pack(
            side="left", padx=(0, 8)
        )
        self.target_window_var = ctk.StringVar(value="Auto (Active Window)")
        self.target_window_menu = ctk.CTkOptionMenu(
            target_row,
            values=["Auto (Active Window)"],
            variable=self.target_window_var,
            width=360,
        )
        self.target_window_menu.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            target_row, text="Refresh", width=75, height=28, command=self._refresh_window_list
        ).pack(side="right")
        self.after(200, self._refresh_window_list)

        # Alignment Row (Left / Center / Right / Code 4-Space)
        align_row = ctk.CTkFrame(self.tab_typer, fg_color="transparent")
        align_row.pack(fill="x", padx=6, pady=(0, 6))
        ctk.CTkLabel(align_row, text="Align:", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(0, 8))
        for al_lbl, al_mode in [
            ("Left", "left"),
            ("Center", "center"),
            ("Right", "right"),
            ("Code 4-Sp", "code_4sp"),
        ]:
            ctk.CTkButton(
                align_row,
                text=al_lbl,
                width=78,
                height=26,
                font=ctk.CTkFont(size=11),
                command=lambda m=al_mode: self._apply_alignment(m),
            ).pack(side="left", padx=3)

        # Main Text Box
        self.text_box = ctk.CTkTextbox(self.tab_typer, height=210, wrap="word", font=ctk.CTkFont(size=13))
        self.text_box.pack(fill="both", expand=True, padx=6, pady=(0, 8))
        self.text_box.bind("<KeyRelease>", self._on_text_modified)

        # Typing Settings Card
        settings_card = ctk.CTkFrame(self.tab_typer)
        settings_card.pack(fill="x", padx=6, pady=(0, 8))

        # Row 1: WPM (20-500) + Direct Entry + Error Rate
        r1 = ctk.CTkFrame(settings_card, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))

        self.wpm_var = ctk.IntVar(value=75)
        self.wpm_lbl = ctk.CTkLabel(r1, text="Speed (WPM):", width=95, anchor="w")
        self.wpm_lbl.pack(side="left")
        ctk.CTkSlider(
            r1, from_=20, to=2000, number_of_steps=198, variable=self.wpm_var, command=self._on_wpm_slider
        ).pack(side="left", fill="x", expand=True, padx=(4, 6))
        self.wpm_entry = ctk.CTkEntry(r1, width=54, justify="center")
        self.wpm_entry.insert(0, "75")
        self.wpm_entry.pack(side="left", padx=(0, 14))
        self.wpm_entry.bind("<Return>", self._on_wpm_entry)
        self.wpm_entry.bind("<FocusOut>", self._on_wpm_entry)

        self.err_var = ctk.DoubleVar(value=0.7)
        self.err_lbl = ctk.CTkLabel(r1, text="Mistakes: 0.7%", width=105, anchor="w")
        self.err_lbl.pack(side="left")
        ctk.CTkSlider(
            r1, from_=0.0, to=5.0, number_of_steps=50, variable=self.err_var, command=self._on_setting_change
        ).pack(side="left", fill="x", expand=True, padx=4)

        # Row 1b: Speed Presets
        r1b = ctk.CTkFrame(settings_card, fg_color="transparent")
        r1b.pack(fill="x", padx=10, pady=(0, 4))
        ctk.CTkLabel(r1b, text="Speed Presets:", font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 8))
        for preset_lbl, preset_wpm in [
            ("Slow (45)", 45),
            ("Human (75)", 75),
            ("Fast (200)", 200),
            ("Turbo (600)", 600),
            ("Max (2000)", 2000),
        ]:
            ctk.CTkButton(
                r1b,
                text=preset_lbl,
                width=78,
                height=24,
                font=ctk.CTkFont(size=11),
                command=lambda w=preset_wpm: self._set_wpm(w),
            ).pack(side="left", padx=3)

        # Row 2: Countdown + Scheduled Duration (Cloud Typer style)
        r2 = ctk.CTkFrame(settings_card, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=4)

        ctk.CTkLabel(r2, text="Countdown (s):").pack(side="left", padx=(0, 6))
        self.countdown_var = ctk.StringVar(value="3")
        ctk.CTkOptionMenu(
            r2, values=["0", "1", "2", "3", "5", "10"], variable=self.countdown_var, width=70
        ).pack(side="left", padx=(0, 18))

        ctk.CTkLabel(r2, text="Schedule Finish In:").pack(side="left", padx=(0, 6))
        self.schedule_var = ctk.StringVar(value="Off (use WPM)")
        ctk.CTkOptionMenu(
            r2,
            values=["Off (use WPM)", "2 min", "5 min", "15 min", "30 min", "60 min", "120 min"],
            variable=self.schedule_var,
            command=lambda _: self._refresh_metrics(),
            width=145,
        ).pack(side="left")

        # Row 3: Toggles
        r3 = ctk.CTkFrame(settings_card, fg_color="transparent")
        r3.pack(fill="x", padx=10, pady=(4, 8))

        self.patterns_var = ctk.BooleanVar(value=True)
        self.mistakes_var = ctk.BooleanVar(value=True)
        self.pauses_var = ctk.BooleanVar(value=True)
        self.breaks_var = ctk.BooleanVar(value=True)
        self.max_var = ctk.BooleanVar(value=True)
        self.ide_indent_var = ctk.BooleanVar(value=False)
        self.paste_var = ctk.BooleanVar(value=False)

        toggles = [
            ("Realistic Patterns", self.patterns_var),
            ("Realistic Mistakes", self.mistakes_var),
            ("Sentence Pauses", self.pauses_var),
            ("Natural Breaks", self.breaks_var),
            ("Write It Max", self.max_var),
            ("IDE Smart Indent", self.ide_indent_var),
            ("Paste Mode", self.paste_var),
        ]
        for idx, (label, var) in enumerate(toggles):
            cb = ctk.CTkCheckBox(
                r3, text=label, variable=var, command=self._refresh_metrics, font=ctk.CTkFont(size=12)
            )
            cb.grid(row=idx // 4, column=idx % 4, sticky="w", padx=6, pady=3)

        # Execution & Progress
        ctrl_row = ctk.CTkFrame(self.tab_typer, fg_color="transparent")
        ctrl_row.pack(fill="x", padx=6, pady=(0, 6))

        self.start_btn = ctk.CTkButton(
            ctrl_row,
            text="Insert Text (Start)",
            height=36,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._start_typing,
        )
        self.start_btn.pack(side="left", padx=(0, 8))

        self.pause_btn = ctk.CTkButton(
            ctrl_row, text="Pause", width=90, height=36, state="disabled", command=self._toggle_pause
        )
        self.pause_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ctk.CTkButton(
            ctrl_row,
            text="Stop",
            width=80,
            height=36,
            fg_color="#B91C1C",
            hover_color="#991B1B",
            state="disabled",
            command=self._stop_typing,
        )
        self.stop_btn.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            ctrl_row,
            text="Stealth Browser",
            width=120,
            height=36,
            fg_color="#334155",
            hover_color="#1E293B",
            command=self._open_stealth_browser,
        ).pack(side="left")

        self.status_lbl = ctk.CTkLabel(ctrl_row, text="Ready", font=ctk.CTkFont(size=12))
        self.status_lbl.pack(side="right", padx=6)

        self.progress_bar = ctk.CTkProgressBar(self.tab_typer)
        self.progress_bar.pack(fill="x", padx=6, pady=(0, 4))
        self.progress_bar.set(0)

    def _build_cleaner_tab(self) -> None:
        opts_frame = ctk.CTkFrame(self.tab_cleaner)
        opts_frame.pack(fill="x", padx=6, pady=6)

        self.cl_hidden_var = ctk.BooleanVar(value=True)
        self.cl_md_var = ctk.BooleanVar(value=True)
        self.cl_quotes_var = ctk.BooleanVar(value=True)
        self.cl_dash_var = ctk.StringVar(value="hyphens")

        ctk.CTkCheckBox(opts_frame, text="Hidden Watermarks", variable=self.cl_hidden_var).pack(side="left", padx=8, pady=8)
        ctk.CTkCheckBox(opts_frame, text="Strip Markdown", variable=self.cl_md_var).pack(side="left", padx=8, pady=8)
        ctk.CTkCheckBox(opts_frame, text="Straighten Quotes", variable=self.cl_quotes_var).pack(side="left", padx=8, pady=8)
        ctk.CTkLabel(opts_frame, text="Em-dashes:").pack(side="left", padx=(10, 4))
        ctk.CTkOptionMenu(opts_frame, values=["hyphens", "commas", "keep"], variable=self.cl_dash_var, width=100).pack(
            side="left", padx=4
        )

        self.cleaner_box = ctk.CTkTextbox(self.tab_cleaner, height=220, wrap="word", font=ctk.CTkFont(size=13))
        self.cleaner_box.pack(fill="both", expand=True, padx=6, pady=4)

        btn_row = ctk.CTkFrame(self.tab_cleaner, fg_color="transparent")
        btn_row.pack(fill="x", padx=6, pady=4)
        ctk.CTkButton(btn_row, text="Clean Text", command=self._run_cleaner).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_row, text="Check AI Score", command=self._run_ai_detector).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_row, text="Copy", width=80, command=self._copy_cleaner).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btn_row, text="Send to Auto Typer", command=self._send_cleaner_to_typer).pack(side="right")

        self.cleaner_report = ctk.CTkTextbox(self.tab_cleaner, height=110, wrap="word", font=ctk.CTkFont(size=12))
        self.cleaner_report.pack(fill="x", padx=6, pady=(4, 6))
        self.cleaner_report.insert("1.0", "What changed / AI analysis will appear here.")

    def _build_apollo_tab(self) -> None:
        top = ctk.CTkFrame(self.tab_apollo, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=6)

        ctk.CTkLabel(top, text="Action:").pack(side="left", padx=(0, 6))
        self.apollo_action_var = ctk.StringVar(value="Humanize (Natural Student Tone)")
        ctk.CTkOptionMenu(
            top,
            values=[
                "Humanize (Natural Student Tone)",
                "Fix Grammar & Spelling",
                "Rephrase Clearly",
                "Shorten",
                "Lengthen",
                "Custom Instruction",
            ],
            variable=self.apollo_action_var,
            width=230,
        ).pack(side="left", padx=(0, 10))

        self.apollo_run_btn = ctk.CTkButton(top, text="Run Assistant", command=self._run_apollo)
        self.apollo_run_btn.pack(side="left", padx=4)

        ctk.CTkButton(top, text="Pull from Typer", width=115, command=self._pull_to_apollo).pack(side="right", padx=4)
        ctk.CTkButton(top, text="Send to Typer", width=110, command=self._send_apollo_to_typer).pack(side="right")

        self.apollo_prompt_entry = ctk.CTkEntry(
            self.tab_apollo, placeholder_text="Optional custom instruction (e.g. 'Write a Python binary search function' or 'Make it concise')..."
        )
        self.apollo_prompt_entry.pack(fill="x", padx=6, pady=(0, 6))

        self.apollo_input = ctk.CTkTextbox(self.tab_apollo, height=140, wrap="word", font=ctk.CTkFont(size=13))
        self.apollo_input.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        ctk.CTkLabel(self.tab_apollo, text="Output:", anchor="w").pack(fill="x", padx=6)
        self.apollo_output = ctk.CTkTextbox(self.tab_apollo, height=160, wrap="word", font=ctk.CTkFont(size=13))
        self.apollo_output.pack(fill="both", expand=True, padx=6, pady=(2, 6))

    def _build_settings_tab(self) -> None:
        frame = ctk.CTkFrame(self.tab_settings)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(frame, text="Appearance Theme:").grid(row=0, column=0, sticky="w", padx=12, pady=10)
        self.theme_var = ctk.StringVar(value=self._settings.get("theme", "Dark"))
        ctk.CTkOptionMenu(
            frame,
            values=["Dark", "Light", "System"],
            variable=self.theme_var,
            command=lambda val: ctk.set_appearance_mode(val),
        ).grid(row=0, column=1, sticky="w", padx=12, pady=10)

        ctk.CTkLabel(frame, text="AI Provider (Optional for Apollo/Humanize):").grid(row=1, column=0, sticky="w", padx=12, pady=10)
        self.provider_var = ctk.StringVar(value=self._settings.get("provider", "openai"))
        ctk.CTkOptionMenu(frame, values=["openai", "gemini"], variable=self.provider_var).grid(
            row=1, column=1, sticky="w", padx=12, pady=10
        )

        ctk.CTkLabel(frame, text="Model (blank = default):").grid(row=2, column=0, sticky="w", padx=12, pady=10)
        self.model_entry = ctk.CTkEntry(frame, width=260, placeholder_text="gpt-4o-mini or gemini-2.5-flash")
        self.model_entry.insert(0, self._settings.get("model", ""))
        self.model_entry.grid(row=2, column=1, sticky="w", padx=12, pady=10)

        ctk.CTkLabel(frame, text="API Key (stored locally in config.json):").grid(row=3, column=0, sticky="w", padx=12, pady=10)
        self.api_key_entry = ctk.CTkEntry(frame, width=320, show="*")
        self.api_key_entry.insert(0, self._settings.get("api_key", ""))
        self.api_key_entry.grid(row=3, column=1, sticky="w", padx=12, pady=10)

        ctk.CTkButton(frame, text="Save Settings", command=self._save_settings_click).grid(
            row=4, column=1, sticky="w", padx=12, pady=14
        )

    # ------------------------------------------------------------------
    # Actions & Callbacks
    # ------------------------------------------------------------------
    def _save_settings_click(self) -> None:
        self._save_settings()
        messagebox.showinfo("Settings Saved", "Your preferences have been saved locally.")

    def _toggle_always_on_top(self) -> None:
        self.attributes("-topmost", self.pin_var.get())

    def _toggle_capture_exclusion(self) -> None:
        self.update_idletasks()
        set_window_capture_excluded(self.winfo_id(), self.stealth_var.get())

    def _open_stealth_browser(self) -> None:
        script_path = Path(__file__).resolve().parent.parent / "stealth_browser.py"
        if not script_path.exists():
            messagebox.showerror("Missing Script", f"Could not find {script_path}")
            return
        subprocess.Popen([sys.executable, str(script_path)], creationflags=subprocess.CREATE_NO_WINDOW)
        self.after(1500, self._refresh_window_list)

    def _toggle_window_visibility(self) -> None:
        if self.state() == "withdrawn" or not self.winfo_viewable():
            self.deiconify()
            self.lift()
            self.focus_force()
            set_windows_visible_by_title("Stealth Browser (Edge WebView2)", True)
        else:
            self.withdraw()
            set_windows_visible_by_title("Stealth Browser (Edge WebView2)", False)

    def _poll_foreground_window(self) -> None:
        title = get_foreground_window_title()
        if title and "WriteIt Desktop" not in title:
            self._last_external_window = title
            short = title if len(title) <= 42 else title[:39] + "..."
            self.target_lbl.configure(text=f"Target: {short}")
        self.after(600, self._poll_foreground_window)

    def _get_typer_text(self) -> str:
        return self.text_box.get("1.0", "end-1c")

    def _current_config(self) -> TypingConfig:
        sched_str = self.schedule_var.get()
        sched_min = 0.0
        if sched_str != "Off (use WPM)":
            sched_min = float(sched_str.split()[0])
        return TypingConfig(
            wpm=float(self.wpm_var.get()),
            error_rate=float(self.err_var.get()),
            realistic_patterns=self.patterns_var.get(),
            realistic_mistakes=self.mistakes_var.get(),
            sentence_pauses=self.pauses_var.get(),
            natural_breaks=self.breaks_var.get(),
            write_it_max=self.max_var.get(),
            paste_mode=self.paste_var.get(),
            ide_smart_indent=self.ide_indent_var.get(),
            countdown_seconds=int(self.countdown_var.get()),
            schedule_minutes=sched_min,
        )

    def _refresh_window_list(self) -> None:
        current = self.target_window_var.get()
        wins = list_open_windows()
        self._window_map.clear()
        labels = ["Auto (Active Window)"]
        seen: dict[str, int] = {}
        for hwnd, title in wins:
            short = title if len(title) <= 65 else title[:62] + "..."
            if short in seen:
                seen[short] += 1
                short = f"{short} ({seen[short]})"
            else:
                seen[short] = 1
            self._window_map[short] = hwnd
            labels.append(short)
        self.target_window_menu.configure(values=labels)
        if current in labels:
            self.target_window_var.set(current)
        else:
            self.target_window_var.set("Auto (Active Window)")

    def _set_wpm(self, wpm: int) -> None:
        clamped = max(20, min(2000, int(wpm)))
        self.wpm_var.set(clamped)
        self.wpm_entry.delete(0, "end")
        self.wpm_entry.insert(0, str(clamped))
        self._on_setting_change()

    def _on_wpm_slider(self, val: float) -> None:
        wpm = max(20, min(2000, int(round(val))))
        self.wpm_entry.delete(0, "end")
        self.wpm_entry.insert(0, str(wpm))
        self._on_setting_change()

    def _on_wpm_entry(self, _event=None) -> None:
        try:
            wpm = int(self.wpm_entry.get().strip())
        except ValueError:
            wpm = self.wpm_var.get()
        self._set_wpm(wpm)

    def _on_setting_change(self, _val=None) -> None:
        self.err_lbl.configure(text=f"Mistakes: {self.err_var.get():.1f}%")
        if self._engine.state in ("running", "paused", "countdown"):
            self._engine.update_config(self._current_config())
        self._refresh_metrics()

    def _on_text_modified(self, _event=None) -> None:
        text = self._get_typer_text()
        if self._engine.state in ("running", "paused"):
            self._engine.update_remaining_text(text)
        self._refresh_metrics()

    def _refresh_metrics(self) -> None:
        text = self._get_typer_text()
        words = len(text.split())
        chars = len(text)
        self.count_lbl.configure(text=f"{words} words · {chars} chars")
        est_sec = estimate_duration_seconds(text, self._current_config())
        self.est_lbl.configure(text=f"Est. {est_sec / 60.0:.1f} min")

    def _import_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Import Text, Document, or Code File",
            filetypes=[
                ("Supported Files", "*.txt *.md *.docx *.pdf *.py *.js *.ts *.html *.css *.json"),
                ("All Files", "*.*"),
            ],
        )
        if not path:
            return
        try:
            content = load_text_from_file(path)
            self.text_box.delete("1.0", "end")
            self.text_box.insert("1.0", content)
            self._refresh_metrics()
        except Exception as exc:
            messagebox.showerror("Import Error", f"Could not read file:\n{exc}")

    def _apply_alignment(self, mode: str) -> None:
        text = self._get_typer_text()
        if not text:
            return
        aligned = align_text(text, mode)
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", aligned)
        justify = mode if mode in ("left", "center", "right") else "left"
        self.text_box.tag_configure("align", justify=justify)
        self.text_box.tag_add("align", "1.0", "end")
        self._refresh_metrics()
        self.status_lbl.configure(text=f"Aligned: {mode}")

    def _quick_clean_typer(self) -> None:
        text = self._get_typer_text()
        res = clean_text(text, CleanOptions())
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", res.cleaned_text)
        self._refresh_metrics()
        self.status_lbl.configure(text="Cleaned text")

    def _quick_humanize_typer(self) -> None:
        text = self._get_typer_text()
        if not text.strip():
            return
        api_key = self._settings.get("api_key", "").strip()
        if not api_key:
            self.text_box.delete("1.0", "end")
            self.text_box.insert("1.0", humanize_offline(text))
            self._refresh_metrics()
            self.status_lbl.configure(text="Humanized (offline)")
            return
        self.status_lbl.configure(text="Humanizing with AI...")
        threading.Thread(target=self._bg_humanize_typer, args=(text, api_key), daemon=True).start()

    def _bg_humanize_typer(self, text: str, api_key: str) -> None:
        try:
            out = call_llm_assistant(
                "Rewrite this text to sound natural, human-written, and clear while preserving meaning and formatting.",
                text,
                api_key,
                self._settings.get("provider", "openai"),
                self._settings.get("model", ""),
            )
            self.after(0, lambda: self._apply_typer_text(out, "Humanized (AI)"))
        except Exception as exc:
            self.after(0, lambda: messagebox.showerror("AI Error", str(exc)))

    def _apply_typer_text(self, text: str, status: str) -> None:
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", text)
        self._refresh_metrics()
        self.status_lbl.configure(text=status)

    def _quick_check_ai_typer(self) -> None:
        score, label, reasons = detect_ai_patterns(self._get_typer_text())
        messagebox.showinfo("AI Pattern Check", f"AI Signal: {label} ({score}/100)\n\n" + "\n".join(f"• {r}" for r in reasons))

    # ------------------------------------------------------------------
    # Typing Lifecycle
    # ------------------------------------------------------------------
    def _hotkey_start_pause(self) -> None:
        state = self._engine.state
        if state in ("idle", "finished"):
            self._start_typing()
        elif state in ("running", "paused"):
            self._toggle_pause()

    def _start_typing(self) -> None:
        text = self._get_typer_text()
        if not text:
            messagebox.showwarning("Empty Text", "Enter or import text before starting.")
            return
        selected = self.target_window_var.get()
        hwnd = self._window_map.get(selected)
        if hwnd:
            focus_window(hwnd)
        self.progress_bar.set(0)
        self._engine.start(text, self._current_config())

    def _pause_typing(self) -> None:
        self._engine.pause()

    def _toggle_pause(self) -> None:
        self._engine.toggle_pause()

    def _stop_typing(self) -> None:
        self._engine.stop()

    def _on_engine_countdown(self, sec: int) -> None:
        self.after(0, lambda: self.status_lbl.configure(text=f"Switch to IDE/Browser... {sec}s"))

    def _on_engine_progress(self, prog: TypingProgress) -> None:
        def _update() -> None:
            self.progress_bar.set(prog.percent / 100.0)
            self.status_lbl.configure(text=f"{prog.percent:.0f}% · {prog.status_text}")

        self.after(0, _update)

    def _on_engine_state(self, state: str) -> None:
        def _update() -> None:
            self._hotkeys.set_esc_pause_enabled(state == "running")
            if state == "running":
                hwnd = self._window_map.get(self.target_window_var.get())
                if hwnd:
                    focus_window(hwnd)
            if state in ("countdown", "running"):
                self.start_btn.configure(state="disabled")
                self.pause_btn.configure(state="normal", text="Pause")
                self.stop_btn.configure(state="normal")
            elif state == "paused":
                self.start_btn.configure(state="disabled")
                self.pause_btn.configure(state="normal", text="Resume")
                self.stop_btn.configure(state="normal")
                self.status_lbl.configure(text="Paused (F8 or Resume)")
            else:
                self.start_btn.configure(state="normal")
                self.pause_btn.configure(state="disabled", text="Pause")
                self.stop_btn.configure(state="disabled")
                if state == "idle":
                    self.status_lbl.configure(text="Stopped")
                elif state == "finished":
                    self.progress_bar.set(1.0)
                    self.status_lbl.configure(text="Completed 100%")

        self.after(0, _update)

    # ------------------------------------------------------------------
    # Cleaner & AI Check Tab
    # ------------------------------------------------------------------
    def _run_cleaner(self) -> None:
        text = self.cleaner_box.get("1.0", "end-1c")
        opts = CleanOptions(
            remove_hidden=self.cl_hidden_var.get(),
            strip_markdown=self.cl_md_var.get(),
            em_dash_mode=self.cl_dash_var.get(),
            straighten_quotes=self.cl_quotes_var.get(),
        )
        res = clean_text(text, opts)
        self.cleaner_box.delete("1.0", "end")
        self.cleaner_box.insert("1.0", res.cleaned_text)
        self.cleaner_report.delete("1.0", "end")
        self.cleaner_report.insert("1.0", "What Changed:\n" + "\n".join(f"• {c}" for c in res.changes))

    def _run_ai_detector(self) -> None:
        text = self.cleaner_box.get("1.0", "end-1c")
        score, label, reasons = detect_ai_patterns(text)
        self.cleaner_report.delete("1.0", "end")
        self.cleaner_report.insert(
            "1.0", f"AI Signal: {label} ({score}/100)\n\n" + "\n".join(f"• {r}" for r in reasons)
        )

    def _copy_cleaner(self) -> None:
        pyperclip.copy(self.cleaner_box.get("1.0", "end-1c"))

    def _send_cleaner_to_typer(self) -> None:
        self._apply_typer_text(self.cleaner_box.get("1.0", "end-1c"), "Loaded from Cleaner")
        self.tabs.set("Auto Typer")

    # ------------------------------------------------------------------
    # Apollo & Humanizer Tab
    # ------------------------------------------------------------------
    def _pull_to_apollo(self) -> None:
        self.apollo_input.delete("1.0", "end")
        self.apollo_input.insert("1.0", self._get_typer_text())

    def _send_apollo_to_typer(self) -> None:
        self._apply_typer_text(self.apollo_output.get("1.0", "end-1c"), "Loaded from Apollo")
        self.tabs.set("Auto Typer")

    def _run_apollo(self) -> None:
        text = self.apollo_input.get("1.0", "end-1c")
        action = self.apollo_action_var.get()
        custom = self.apollo_prompt_entry.get().strip()
        api_key = self._settings.get("api_key", "").strip()

        if not api_key:
            # Offline fallback for Humanize
            out = humanize_offline(text)
            self.apollo_output.delete("1.0", "end")
            self.apollo_output.insert("1.0", out)
            if action != "Humanize (Natural Student Tone)":
                messagebox.showinfo(
                    "Offline Mode",
                    "No API key configured in Settings. Applied offline Humanizer/Cleaner.\n"
                    "Add an OpenAI or Gemini API key in Settings for full AI rewriting & generation.",
                )
            return

        prompt = custom if (action == "Custom Instruction" and custom) else f"Task: {action}. {custom}".strip()
        self.apollo_run_btn.configure(state="disabled", text="Running...")
        threading.Thread(target=self._bg_apollo, args=(prompt, text, api_key), daemon=True).start()

    def _bg_apollo(self, prompt: str, text: str, api_key: str) -> None:
        try:
            out = call_llm_assistant(
                prompt,
                text,
                api_key,
                self._settings.get("provider", "openai"),
                self._settings.get("model", ""),
            )
            self.after(0, lambda: self._set_apollo_output(out))
        except Exception as exc:
            self.after(0, lambda: messagebox.showerror("Apollo Error", str(exc)))
        finally:
            self.after(0, lambda: self.apollo_run_btn.configure(state="normal", text="Run Assistant"))

    def _set_apollo_output(self, out: str) -> None:
        self.apollo_output.delete("1.0", "end")
        self.apollo_output.insert("1.0", out)

    def _on_close(self) -> None:
        self._engine.stop()
        self._hotkeys.stop()
        self.destroy()
