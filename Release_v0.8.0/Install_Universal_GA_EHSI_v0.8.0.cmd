@echo off
where python.exe >nul 2>&1
if errorlevel 1 (
 py.exe -3 "%~dp0Install_Universal_GA_EHSI_v0.8.0.py" %*
) else (
 python.exe "%~dp0Install_Universal_GA_EHSI_v0.8.0.py" %*
)
exit /b %ERRORLEVEL%
