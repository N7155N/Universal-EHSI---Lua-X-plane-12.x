@echo off
setlocal
cd /d "%~dp0"
set "RUNTIME=%LOCALAPPDATA%\UniversalGAEHSI\Research077\venv"
if exist "%RUNTIME%\Scripts\python.exe" if exist "%RUNTIME%\.ready-077" goto launch
echo Universal GA EHSI v0.7.7 research lab needs its own Python environment.
echo Existing EHSI and simulator files will not be changed.
choice /C YN /M "Install the isolated research dependencies"
if errorlevel 2 exit /b 1
call "%~dp0Setup_Research_Runtime.cmd"
if errorlevel 1 goto failed
:launch
if /I "%~1"=="--self-test" (
  "%RUNTIME%\Scripts\python.exe" "%~dp0test_lab.py"
) else (
  "%RUNTIME%\Scripts\python.exe" "%~dp0app.py"
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
:failed
echo Setup did not finish. Run Setup_Research_Runtime.cmd again.
pause
exit /b 1
