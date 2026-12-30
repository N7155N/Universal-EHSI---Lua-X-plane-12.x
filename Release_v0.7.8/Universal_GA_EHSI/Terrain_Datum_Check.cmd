@echo off
setlocal
cd /d "%~dp0"
set "TERRPY=D:\TerrainData\Importer\runtime_v1.0.0\Scripts\python.exe"
if not exist "%TERRPY%" (
 echo Terrain importer runtime not found.
 exit /b 1
)
"%TERRPY%" "%~dp0terrain_datum_audit.py" %*
exit /b %ERRORLEVEL%
