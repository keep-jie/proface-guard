@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo Please run install.cmd first.
  exit /b 2
)
"%~dp0.venv\Scripts\python.exe" -I -X utf8 "%~dp0guard.py" %*
exit /b %errorlevel%
