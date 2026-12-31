@echo off
chcp 65001 >nul
"%~dp0solidworks-mcp.exe" --selftest
echo.
pause
