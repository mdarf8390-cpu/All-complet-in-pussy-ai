@echo off
chcp 65001 >nul
title Ayesha.exe banacchi
cd /d "%~dp0"
set "PY="
if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if not defined PY for %%V in (3.12 3.11 3.13 3.10 3) do if not defined PY for /f "delims=" %%P in ('py -%%V -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY echo %%P|findstr /I /C:"\WindowsApps\" >nul || set "PY=%%P"
if not defined PY (echo Python paoa jayni. setup_and_run.bat age chalao. & pause & exit /b 1)
echo Python: %PY%
"%PY%" -c "import base64,pathlib; p=pathlib.Path('ayesha.ico'); p.exists() or p.write_bytes(base64.b64decode(pathlib.Path('ayesha.ico.b64').read_text()))"
"%PY%" -m pip install --upgrade pyinstaller || (echo PyInstaller install fail & pause & exit /b 1)
"%PY%" -m PyInstaller --clean --noconfirm build_app.spec || (echo Ayesha.exe build fail & pause & exit /b 1)
copy /Y "dist\Ayesha.exe" "%~dp0Ayesha.exe" >nul
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){$s=$w.CreateShortcut($d+'\Ayesha.lnk');$s.TargetPath='%~dp0Ayesha.exe';$s.WorkingDirectory='%~dp0';$s.IconLocation='%~dp0ayesha.ico,0';$s.Description='Ayesha - Bangla AI Assistant';$s.Save()}"
echo.
echo Hoyeche! Ayesha.exe toiri, icon-soho Desktop ar Start Menu-te Ayesha shortcut ache.
echo Ekhon theke shortcut / Ayesha.exe double click korlei Ayesha cholbe, bat lagbe na.
echo Phone theke PC control: Ayesha khulle phone remote URL ar PIN dekhabe, phone-e seta diye connect koro.
pause
