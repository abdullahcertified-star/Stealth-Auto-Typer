@echo off
cd /d "%~dp0"
call bootstrap_env.bat
if errorlevel 1 exit /b 1
start "" ".\.venv\Scripts\pythonw.exe" stealth_browser.py
