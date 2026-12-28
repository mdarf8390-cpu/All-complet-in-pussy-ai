@echo off
chcp 65001 >nul
title Ayesha.exe banacchi
cd /d "%~dp0"
set "PY="
for %%V in (3.12 3.11 3.13 3.10 3) do if not defined PY for /f "delims=" %%P in ('py -%%V -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY echo %%P|findstr /I /C:"\WindowsApps\" >nul || set "PY=%%P"
if not defined PY (echo Python paoa jayni. setup_and_run.bat age chalao. & pause & exit /b 1)
echo Python: %PY%
"%PY%" -m pip install --upgrade pyinstaller || (echo PyInstaller install fail & pause & exit /b 1)
"%PY%" -m PyInstaller --clean --noconfirm build_app.spec || (echo Ayesha.exe build fail & pause & exit /b 1)
"%PY%" -m PyInstaller --clean --noconfirm AyeshaSetup.spec
copy /Y "dist\Ayesha.exe" "%~dp0Ayesha.exe" >nul
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Ayesha.lnk');$s.TargetPath='%~dp0Ayesha.exe';$s.WorkingDirectory='%~dp0';$s.Save()"
echo.
echo Hoyeche! Ayesha.exe toiri, Desktop-e Ayesha shortcut-o ache.
echo Ekhon theke Ayesha.exe / shortcut-e double click korlei Ayesha cholbe, bat lagbe na.
pause
