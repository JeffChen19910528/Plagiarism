@echo off
title Plagiarism Checker

cd /d "%~dp0"

echo ============================================
echo   Academic Plagiarism Checker
echo ============================================
echo(

:: Skip Streamlit first-launch email prompt
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
    echo [general] > "%USERPROFILE%\.streamlit\credentials.toml"
    echo email = "" >> "%USERPROFILE%\.streamlit\credentials.toml"
)

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.11+
    echo Download: https://www.python.org/downloads/
    pause
    exit /b 1
)

:: Private environment for this project
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 goto :install_failed
)

:: Install on first run and again whenever requirements.txt changes
fc /b requirements.txt ".venv\requirements.installed" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing / updating required packages...
    echo(
    ".venv\Scripts\python.exe" -m pip install --upgrade pip setuptools
    ".venv\Scripts\python.exe" -m pip install --upgrade -r requirements.txt
    if errorlevel 1 goto :install_failed
    copy /y requirements.txt ".venv\requirements.installed" >nul
    echo(
    echo [OK] Packages installed successfully.
    echo(
)

echo Starting server... Browser will open at http://localhost:8501
echo Close this window to stop the server.
echo ============================================
echo(

".venv\Scripts\python.exe" -m streamlit run app.py --browser.gatherUsageStats false

pause
exit /b 0

:install_failed
echo(
echo [ERROR] Installation failed. Check your internet connection.
pause
exit /b 1
