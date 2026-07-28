@echo off
set "LOCALPILOT_SCRIPT_DIR=%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%LOCALPILOT_SCRIPT_DIR%start-dev.ps1" %*
exit /b %ERRORLEVEL%
