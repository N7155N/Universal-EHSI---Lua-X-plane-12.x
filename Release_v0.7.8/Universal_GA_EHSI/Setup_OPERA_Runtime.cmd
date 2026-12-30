@echo off
setlocal
cd /d "%~dp0"
set "RUNTIME=%LOCALAPPDATA%\UniversalGAEHSI\Opera078\venv"
echo Optional OPERA setup - creates a separate environment, leaves v0.7.7 unchanged.
if exist "%RUNTIME%\.ready-078" goto ready
where py.exe >nul 2>&1
if errorlevel 1 goto python
py.exe -3.12 -m venv "%RUNTIME%"
if errorlevel 1 goto fail
goto install
:python
python.exe -m venv "%RUNTIME%"
if errorlevel 1 goto fail
:install
"%RUNTIME%\Scripts\python.exe" -m pip install --only-binary=:all: -r "%~dp0requirements-opera.txt"
if errorlevel 1 goto fail
"%RUNTIME%\Scripts\python.exe" -c "import h5py,numpy,PIL,pyproj,keyring"
if errorlevel 1 goto fail
echo 0.7.8>"%RUNTIME%\.ready-078"
:ready
echo OPERA runtime ready. Close and restart EHSI.
pause
exit /b 0
:fail
echo Setup failed. Install Python 3.12 x64 and retry with internet access.
pause
exit /b 1
