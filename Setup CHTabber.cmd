@echo off
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Install Node.js 22 or newer, then run setup again. Modern .gp imports need Node.js.
  goto fail
)
call npm install --omit=dev --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto fail
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto fail
echo Ready. Open Launch CHTabber.cmd to start.
pause
exit /b 0
:fail
echo Setup failed. Check the error above. Requires Python 3.11+ with Tcl/Tk and pip, and Node.js 22+.
pause
exit /b 1
