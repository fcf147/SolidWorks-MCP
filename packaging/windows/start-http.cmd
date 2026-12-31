@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0solidworks-mcp-http.ps1" -BindHost 127.0.0.1 -Port 8765
if errorlevel 1 pause
