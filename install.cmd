@echo off
setlocal
if defined PROFACE_PYTHON (
  "%PROFACE_PYTHON%" -I -X utf8 "%~dp0install.py" %*
) else (
  where py.exe >nul 2>&1
  if errorlevel 1 (
    python.exe -I -X utf8 "%~dp0install.py" %*
  ) else (
    py.exe -3 -I -X utf8 "%~dp0install.py" %*
  )
)
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Installation failed. Check Python 3.11+ and the messages above.
if "%~1"=="" pause
exit /b %rc%
