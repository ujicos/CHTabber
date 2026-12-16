@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup CHTabber.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m chtabber gui
if errorlevel 1 pause
