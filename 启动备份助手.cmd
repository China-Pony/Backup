@echo off
setlocal
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" -B -X utf8 "%~dp0app.py"
  exit /b 0
)
where pythonw.exe >nul 2>nul
if errorlevel 1 (
  echo Python 3.13 is required. Please check your PATH.
  pause
  exit /b 1
)
start "" pythonw.exe -B -X utf8 "%~dp0app.py"
