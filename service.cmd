@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /i "%~1"=="setup" (
    call run.cmd --setup
    if errorlevel 1 exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo Run service.cmd setup first.
    exit /b 1
)
".venv\Scripts\python.exe" -u service.py %*
exit /b %errorlevel%
