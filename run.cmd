@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHON=.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    python -m venv .venv || exit /b 1
)
"%PYTHON%" -c "import serial, PyQt5.QtWidgets" 2>nul
if errorlevel 1 (
    "%PYTHON%" -m pip install --only-binary=:all: pyserial==3.5 PyQt5==5.15.11 || exit /b 1
)
if /i "%~1"=="--setup" exit /b 0
if /i "%~1"=="--test" (
    "%PYTHON%" -m unittest discover -s tests
) else (
    "%PYTHON%" program.py
)
exit /b %errorlevel%
