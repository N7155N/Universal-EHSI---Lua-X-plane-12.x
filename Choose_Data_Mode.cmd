@echo off
call "%~dp0Start_EHSI_v0.7.4.cmd" --choose-data-mode %*
exit /b %ERRORLEVEL%
