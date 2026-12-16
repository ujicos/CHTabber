@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup CHTabber.cmd first.
  pause
  exit /b 1
)
echo Rebuilding the example from Songsterr with vocal lyrics enabled.
echo The log reports whether timed lyrics were actually embedded.
".venv\Scripts\python.exe" -m chtabber convert "https://www.songsterr.com/a/wsa/from-first-to-last-picking-clothes-to-die-in-complete-tab-s7340743t1" --track 1 --merge-rhythm 2 --youtube "https://www.youtube.com/watch?v=cBUxECaegOs" --chart-offset-ms -100 --title "Picking Clothes to Die In" --artist "From First to Last" --album "We Were Bleeding Anyway" --year 2026 --genre Metal -o "exports\From First to Last - Picking Clothes to Die In (lyrics-%RANDOM%)-CH.sng"
if errorlevel 1 (
  echo Export failed. See the error above.
  pause
  exit /b 1
)
echo Finished. Copy the newly created SNG into Clone Hero and rescan songs.
pause
