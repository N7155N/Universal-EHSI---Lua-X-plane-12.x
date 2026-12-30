@echo off
call "%~dp0Start_EHSI_v0.8.0.cmd" --choose-data-mode %*
exit /b %ERRORLEVEL%
