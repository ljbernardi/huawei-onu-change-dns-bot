@echo off
rem Instalador do onu-dns-bot - chama o instalar.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
echo.
pause
