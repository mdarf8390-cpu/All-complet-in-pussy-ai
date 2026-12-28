@echo off
chcp 65001 >nul
title Ayesha - Setup and Run
cd /d "%~dp0"
where python >nul 2>nul
if not errorlevel 1 (
    python bootstrap.py --with-optional %*
    if errorlevel 1 pause
    exit /b
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 bootstrap.py --with-optional %*
    if errorlevel 1 pause
    exit /b
)
echo Python paoa jayni. Python 3.10+ install koro: https://www.python.org/downloads/
echo Install er somoy "Add python.exe to PATH" tick dite bhulo na.
echo Tarpor ei file-tay abar double click koro.
pause
exit /b 1
