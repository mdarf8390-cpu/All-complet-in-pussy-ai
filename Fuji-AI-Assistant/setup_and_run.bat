@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title Ayesha - Setup and Run
cd /d "%~dp0"
set "PF86=%ProgramFiles(x86)%"
set "PY="

rem ============================================================
rem  Python khujo - PATH-e na thakleo cholbe.
rem  Microsoft Store-er nakal python.exe (WindowsApps stub)
rem  kokhonoi neoa hobe na - otai "Python was not found..."
rem  lekha dekhay. Asol Python 3.10+ khuje ber kora hoy:
rem  py launcher, registry, PATH, sadharon install folder.
rem ============================================================
call :find_python
if defined PY goto run

rem Kothao na pele winget diye Python 3.12 install kore abar khujo.
where winget >nul 2>nul
if not errorlevel 1 (
    echo Python khuje paoa jayni - winget diye Python 3.12 install korchi...
    winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
    call :find_python
)
if defined PY goto run

echo.
echo Python paoa jayni.
echo 1. https://www.python.org/downloads/ theke Python 3.12 install koro.
echo    Install er somoy "Add python.exe to PATH" tick dile bhalo,
echo    na dileo ei file nijei khuje nebe.
echo 2. Tao "Python was not found" ashle: Settings ^> Apps ^>
echo    Advanced app settings ^> App execution aliases - ekhane
echo    python.exe ar python3.exe dutoi Off kore dao.
echo Tarpor ei file-tay abar double click koro.
pause
exit /b 1

:run
echo Python paoa geche: %PY%
"%PY%" --version
"%PY%" bootstrap.py --with-optional %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%

rem ------------------------------------------------------------
:find_python
rem Age toiri .venv thakle setai.
call :try_path "%~dp0.venv\Scripts\python.exe"
if defined PY exit /b

rem 1. py launcher (PATH charao kaj kore)
for %%V in (3.12 3.11 3.13 3.10 3.14 3) do if not defined PY call :try_py %%V
if defined PY exit /b

rem 2. Registry-te lekha asol install jayga
call :try_registry HKCU
if not defined PY call :try_registry HKLM
if defined PY exit /b

rem 3. PATH-er sob python (WindowsApps stub baad)
for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY call :try_path "%%P"
for /f "delims=" %%P in ('where python3 2^>nul') do if not defined PY call :try_path "%%P"
if defined PY exit /b

rem 4. Sadharon install folder-gulo
for %%V in (312 311 313 310 314) do if not defined PY (
    call :try_path "%LocalAppData%\Programs\Python\Python%%V\python.exe"
    if not defined PY call :try_path "%ProgramFiles%\Python%%V\python.exe"
    if not defined PY call :try_path "%PF86%\Python%%V\python.exe"
    if not defined PY call :try_path "C:\Python%%V\python.exe"
)
if defined PY exit /b
call :try_path "%UserProfile%\anaconda3\python.exe"
if not defined PY call :try_path "%UserProfile%\miniconda3\python.exe"
if not defined PY call :try_path "%LocalAppData%\Programs\Python\Python311\python.exe"
exit /b

rem ------------------------------------------------------------
:try_py
if defined PY exit /b
where py >nul 2>nul
if errorlevel 1 exit /b
for /f "delims=" %%P in ('py -%~1 -c "import sys;print(sys.executable)" 2^>nul') do call :try_path "%%P"
exit /b

rem ------------------------------------------------------------
:try_registry
if defined PY exit /b
for /f "tokens=1,2,*" %%A in ('reg query "%~1\Software\Python\PythonCore" /s /v ExecutablePath 2^>nul') do if /I "%%A"=="ExecutablePath" if not defined PY call :try_path "%%C"
if defined PY exit /b
for /f "tokens=1,2,*" %%A in ('reg query "%~1\Software\WOW6432Node\Python\PythonCore" /s /v ExecutablePath 2^>nul') do if /I "%%A"=="ExecutablePath" if not defined PY call :try_path "%%C"
exit /b

rem ------------------------------------------------------------
:try_path
if defined PY exit /b
if "%~1"=="" exit /b
if not exist "%~1" exit /b
rem Microsoft Store stub baad dao.
echo %~1| findstr /I /C:"\WindowsApps\" >nul && exit /b
rem Sotti chole kina ar version 3.10+ kina jachai koro.
"%~1" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if errorlevel 1 exit /b
set "PY=%~1"
exit /b
