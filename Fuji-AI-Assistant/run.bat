@echo off
chcp 65001 >nul
title Ayesha
cd /d "%~dp0"
rem v2.7.8: Ayesha.exe toiri thakle setai chalao - bat-er jhamela nai.
rem Na thakle setup/source theke chalbe, ar prothom chalutei
rem pechone Ayesha.exe + Desktop shortcut nije toiri hobe.
if exist "%~dp0Ayesha.exe" (
    start "" "%~dp0Ayesha.exe"
    exit /b
)
if not exist ".venv\Scripts\python.exe" (
    echo Setup ekhono kora hoyni - nije thekei setup shuru korchi...
    call setup_and_run.bat
    exit /b
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 (
    echo.
    echo Ayesha hothat bondho hoye geche. Bhoy nei - setup abar chaliye
    echo nije theke thik kore nicchi, tarpor abar khulbe...
    call setup_and_run.bat --no-launch
    ".venv\Scripts\python.exe" main.py
    if errorlevel 1 (
        echo.
        echo Tobuo cholche na. ayesha_setup.log file-ta Muse ke pathao,
        echo se dekhe thik kore debe. Internet chalu ache kina dekho.
        pause
    )
)
