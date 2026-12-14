@echo off
setlocal
cd /d "%~dp0"
title AI Development Operator

echo Checking the Python environment...
where python >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python was not found on PATH.
    echo Install Python 3.12 and enable "Add python.exe to PATH", then run this file again.
    pause
    exit /b 1
)

python -c "import sys;sys.exit(0 if sys.version_info[:2] >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python 3.10 or newer is required.
    python --version
    pause
    exit /b 1
)

echo Checking the required packages...
python -c "import PyQt6, uiautomation, pyperclip, PIL" >nul 2>nul
if errorlevel 1 (
    echo Some packages are missing. Installing them now from requirements.txt...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo ERROR: Package installation failed. Check your internet connection.
        pause
        exit /b 1
    )
)

if not exist "data" mkdir "data"
if not exist "logs" mkdir "logs"
if not exist "reports" mkdir "reports"

echo Starting the operator. Nothing runs until you press Start.
echo Keep Freebuff and the ChatGPT conversation visible on screen.
echo Tip: run "run_operator.bat --demo" to see the interface with fake data.
python main.py %*
if errorlevel 1 (
    echo.
    echo The operator stopped with an error. See logs\errors.log
    pause
)
endlocal
