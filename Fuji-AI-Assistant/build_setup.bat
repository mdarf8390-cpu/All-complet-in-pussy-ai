@echo off
REM Build AyeshaSetup.exe + Ayesha app exe on Windows.
REM Prerequisite: Python 3.10+ and: pip install pyinstaller
cd /d "%~dp0"
python --version >nul 2>&1 || (echo Python paoa jayni. https://www.python.org & pause & exit /b 1)
python -m PyInstaller --version >nul 2>&1 || (echo PyInstaller nei. Chalao: pip install pyinstaller & pause & exit /b 1)
echo AyeshaSetup.exe banacchi...
python -m PyInstaller --clean AyeshaSetup.spec || (echo Setup build fail. & pause & exit /b 1)
echo Ayesha app exe banacchi...
python -m PyInstaller --clean build_app.spec || (echo App build fail. & pause & exit /b 1)
echo.
echo Hoyeche: dist\AyeshaSetup.exe ar dist\Bangla_AI_Assistant.exe
echo AyeshaSetup.exe project folder er pashe rekhe chalao - ja nei install kore Ayesha chalu korbe.
pause
