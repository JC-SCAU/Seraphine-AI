@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Please follow readme.md to create the Python environment first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py --guide
