@echo off
chcp 65001 >nul
title Ayesha.exe banacchi
cd /d "%~dp0"
rem v2.7.8: eta ar alada kore chalano lage na - prothombar Ayesha
rem chalalei pechone Ayesha.exe + Desktop shortcut nije toiri hoy.
rem Keu hate banate chaile ei file-ta ekhono kaj korbe.
set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY for %%V in (3.12 3.11 3.13 3.10 3) do if not defined PY for /f "delims=" %%P in ('py -%%V -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY echo %%P|findstr /I /C:"\WindowsApps\" >nul || set "PY=%%P"
if not defined PY (echo Python paoa jayni. setup_and_run.bat age chalao. & pause & exit /b 1)
echo Python: %PY%
"%PY%" -m core.exe_builder
if exist "%~dp0Ayesha.exe" (
    echo.
    echo Hoyeche! Ayesha.exe toiri, icon-soho Desktop ar Start Menu-te Ayesha shortcut ache.
    echo Ekhon theke shortcut / Ayesha.exe double click korlei Ayesha cholbe, bat lagbe na.
) else (
    echo.
    echo Ayesha.exe ekhono toiri hoyni. ayesha_exe_build.log dekho,
    echo othoba Ayesha chalale se pechone nije abar chesta korbe.
)
pause
