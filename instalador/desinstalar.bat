@echo off
rem Desinstalador do onu-dns-bot - chama o desinstalar.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar.ps1" %*
echo.
pause
