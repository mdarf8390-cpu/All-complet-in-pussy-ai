@echo off
REM Build Ayesha (Bangla_AI_Assistant) .exe with PyInstaller.
REM Entry point: main.py  |  Spec: build_app.spec
REM Prerequisite: pip install -r requirements.txt  and  pip install pyinstaller

python --version >nul 2>&1
if errorlevel 1 (
    echo Python not found. Install Python 3.10+ from https://www.python.org
    pause
    exit /b 1
)

python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller not found. Run: pip install pyinstaller
    pause
    exit /b 1
)

python -m PyInstaller --clean build_app.spec
if errorlevel 1 (
    echo Build failed. Check that dependencies are installed:
    echo   pip install -r requirements.txt
    pause
    exit /b 1
)

echo Build successful: dist\Bangla_AI_Assistant.exe
echo Note: Ollama must be installed separately on the target PC.
pause
