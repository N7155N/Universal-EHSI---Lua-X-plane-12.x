@echo off
setlocal
cd /d "%~dp0"
set "RUNTIME=%LOCALAPPDATA%\UniversalGAEHSI\Research077\venv"
if exist "%RUNTIME%\.ready-077" del "%RUNTIME%\.ready-077"
where py.exe >nul 2>&1
if errorlevel 1 goto python
py.exe -3.12 -c "import tkinter" >nul 2>&1
if errorlevel 1 (
  py.exe -3 -m venv "%RUNTIME%"
) else (
  py.exe -3.12 -m venv "%RUNTIME%"
)
if errorlevel 1 goto fail
goto install
:python
where python.exe >nul 2>&1
if errorlevel 1 goto fail
python.exe -m venv "%RUNTIME%"
if errorlevel 1 goto fail
:install
"%RUNTIME%\Scripts\python.exe" -m pip install --only-binary=:all: -r "%~dp0requirements.txt"
if errorlevel 1 goto fail
"%RUNTIME%\Scripts\python.exe" -c "import tkinter,numpy,h5py,pyproj,PIL,keyring; print('Research runtime verified')"
if errorlevel 1 goto fail
echo 0.7.7>"%RUNTIME%\.ready-077"
exit /b 0
:fail
echo Install Python 3.12 x64 with Tcl/Tk, then retry. Internet access required.
exit /b 1
