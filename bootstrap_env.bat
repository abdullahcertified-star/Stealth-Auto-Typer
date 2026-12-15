@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo [WriteIt Setup] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [Error] Python 3.10+ is required. Please install Python from python.org and check "Add Python to PATH".
        pause
        exit /b 1
    )
    echo [WriteIt Setup] Installing required libraries...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [Error] Failed to install dependencies.
        pause
        exit /b 1
    )
) else (
    ".venv\Scripts\python.exe" -c "import customtkinter, docx, pypdf, pyperclip, webview" >nul 2>&1
    if errorlevel 1 (
        echo [WriteIt Setup] Missing libraries detected. Installing from requirements.txt...
        ".venv\Scripts\python.exe" -m pip install -r requirements.txt
        if errorlevel 1 (
            echo [Error] Failed to install dependencies.
            pause
            exit /b 1
        )
    )
)
exit /b 0
