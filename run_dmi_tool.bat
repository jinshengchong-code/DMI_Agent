@echo off
title DMI Automation Tool
cd /d "%~dp0DMI_Agent"

echo ============================================
echo   DMI Automation Tool - Setup and Launch
echo ============================================
echo.

:: Check if Python is installed
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not on PATH.
    echo.
    echo Please install Python 3.11+ from https://www.python.org/downloads/
    echo IMPORTANT: Check "Add Python to PATH" during installation.
    echo.
    goto :end
)

echo [OK] Python found:
python --version
echo.

:: Create virtual environment if it doesn't exist
if not exist ".venv\Scripts\activate.bat" (
    echo [SETUP] Creating virtual environment - first time only...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        goto :end
    )
    echo [OK] Virtual environment created.
    echo [SETUP] Installing dependencies - this may take a few minutes...
    call .venv\Scripts\activate.bat
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        goto :end
    )
    echo [OK] All dependencies installed.
) else (
    call .venv\Scripts\activate.bat
    echo [OK] Virtual environment activated.
)

:: Check for service account file
if not exist "djscraping-6a46e9cc1624.json" (
    echo.
    echo [ERROR] Could not find service account file: djscraping-6a46e9cc1624.json
    echo Ask your team lead for a copy and place it in the DMI_Agent folder.
    echo.
    goto :end
)

echo.
echo ============================================
echo   Launching DMI Automation Tool...
echo   A menu will appear below - pick a task by number.
echo ============================================
echo.

python run.py

:end
echo.
echo [Press any key to close this window]
pause >nul
