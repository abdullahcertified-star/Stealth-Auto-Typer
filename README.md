# Stealth Auto Typer

A privacy-focused Windows desktop auto-typer, writing toolkit, and built-in stealth browser (`Edge WebView2`) designed to type naturally into any IDE, browser, or editor while staying hidden from screen recorders (OBS Studio, Windows Screen Recorder, Zoom, Teams).

---

## Features

- **Universal Global Typing (`SendInput`)**: Types into any focused window (VS Code, PyCharm, IntelliJ, Chrome, Edge, Google Docs, Word, terminals) using hardware-mapped virtual keys, scan codes, Shift sequences, and natural key-hold dwell times.
- **Target Interface Selector**: Pick a specific open window from the dropdown (or use `Auto (Active Window)`) and WriteIt Desktop automatically focuses it before typing.
- **20–500 WPM Live Speed Control**: Adjust speed with the slider, direct WPM input, or quick presets (`Slow 45`, `Human 75`, `Fast 150`, `Turbo 300`, `Max 500`)—even live while typing is running.
- **Human-Like Realism & Write It Max**:
  - Configurable mistake rate (`0%–5%`) with 9 self-correcting typo behaviors and delayed multi-word fixes.
  - Variable word/letter timing (`Realistic Patterns`), sentence pauses, natural breaks, `IDE Smart Indent`, `Paste Mode`, and scheduled finish durations.
  - **Write It Max**: Complexity-based hesitation, per-sentence confidence variability, and occasional simulated decoy rewrites.
- **Hide from Screen Recorders (`WDA_EXCLUDEFROMCAPTURE`)**: Enabled by default so the app window stays visible on your monitor while remaining invisible to OBS, Windows Screen Recorder, and screen-sharing tools.
- **Built-in Stealth Browser (`stealth_browser.py`)**: Edge WebView2 browser excluded from screen capture, with a built-in navigation & search bar (`←`, `→`, `↻`, `⌂`, URL/Search box, `Go`), persistent login/cookie storage (`~/.writeit_browser`), and standalone `Alt + W` / `F1` hide/show hotkeys.
- **Text Cleaner, AI Check & Apollo/Humanizer**: Remove hidden Unicode watermarks, strip Markdown, normalize quotes/dashes, check AI patterns offline, and import `.txt`, `.docx`, `.pdf`, or code files.

---

## Global Hotkeys

| Shortcut | Action |
| :--- | :--- |
| `Alt + W` or `F1` | Show / Hide **WriteIt Desktop** and **Stealth Browser** together (also works standalone in Stealth Browser) |
| `F8` | Start / Pause typing |
| `Esc` | Pause while actively typing |
| `F9` | Stop typing |

---

## Installation & Setup (Clone and Run)

### Prerequisites
- **Windows 10 / 11** (64-bit, build 2004+ for screen-capture exclusion)
- **Python 3.10+** installed and added to `PATH`
- **Git** installed

### 1. Clone the Repository
```powershell
git clone https://github.com/abdullahcertified-star/Stealth-Auto-Typer.git
cd Stealth-Auto-Typer
```

### 2. Create a Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Run the Application
- **Launch WriteIt Desktop**: Double-click `Launch WriteIt.bat` or run:
  ```powershell
  .\.venv\Scripts\python.exe main.py
  ```
- **Launch Stealth Browser standalone**: Double-click `Launch Stealth Browser.bat` or run:
  ```powershell
  .\.venv\Scripts\python.exe stealth_browser.py
  ```

### 4. Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
