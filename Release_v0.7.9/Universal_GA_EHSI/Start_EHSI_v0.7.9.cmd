@echo off
setlocal
cd /d "%~dp0"
set "DESKTOP=%LOCALAPPDATA%\UniversalGAEHSI\DesktopRuntime"
echo Universal GA EHSI v0.7.9 - NOAA SIGMET + adaptive VSD beta candidate
if /I "%~1"=="--setup-desktop" goto setup
if /I "%~1"=="--self-test" goto selftest
if exist "%DESKTOP%\.ready-v0.6.0" (
    "%DESKTOP%\Scripts\python.exe" "%~dp0Universal_GA_EHSI_v0.7.9_External.py" %*
) else (
    where python.exe >nul 2>&1
    if errorlevel 1 (
        py.exe -3 "%~dp0Universal_GA_EHSI_v0.7.9_External.py" %*
    ) else (
        python.exe "%~dp0Universal_GA_EHSI_v0.7.9_External.py" %*
    )
)
set "RESULT=%ERRORLEVEL%"
goto finish
:selftest
set "TERRPY=D:\TerrainData\Importer\runtime_v1.0.0\Scripts\python.exe"
if not exist "%TERRPY%" (
 echo Terrain runtime not found.
 exit /b 1
)
"%TERRPY%" "%~dp0test_source_modes.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_window_geometry.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_typography.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_terrain.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_terrain_raster.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_fms_opera.py"
if errorlevel 1 exit /b 1
"%TERRPY%" "%~dp0test_sigmet.py"
if errorlevel 1 exit /b 1
set "OPPY=%LOCALAPPDATA%\UniversalGAEHSI\Research077\venv\Scripts\python.exe"
if exist "%LOCALAPPDATA%\UniversalGAEHSI\Opera078\venv\.ready-078" set "OPPY=%LOCALAPPDATA%\UniversalGAEHSI\Opera078\venv\Scripts\python.exe"
if not exist "%OPPY%" (
 echo OPERA runtime missing; projection test skipped.
 exit /b 0
)
"%OPPY%" "%~dp0test_opera_projection.py"
exit /b %ERRORLEVEL%
:setup
if exist "%DESKTOP%\.ready-v0.6.0" del "%DESKTOP%\.ready-v0.6.0"
echo Installing optional desktop host into an isolated local virtual environment.
echo This requires Internet access and the Microsoft Edge WebView2 Runtime.
where python.exe >nul 2>&1
if errorlevel 1 (
    py.exe -3 -m venv "%DESKTOP%"
) else (
    python.exe -m venv "%DESKTOP%"
)
if errorlevel 1 goto setupfail
"%DESKTOP%\Scripts\python.exe" -m pip install "pywebview==6.2.1"
if errorlevel 1 goto setupfail
"%DESKTOP%\Scripts\python.exe" -c "import webview; print('Desktop host import verified')"
if errorlevel 1 goto setupfail
echo 6.2.1>"%DESKTOP%\.ready-v0.6.0"
echo Setup complete. Run this launcher again without arguments.
set "RESULT=0"
goto finish
:setupfail
echo Native desktop setup failed. You can still launch with --browser.
set "RESULT=1"
:finish
echo.
pause
exit /b %RESULT%
