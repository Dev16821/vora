@echo off
rem Start VORA and open the web dashboard (developer/monitoring interface).
setlocal
cd /d "%~dp0"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -Command ". '.\activate.ps1'; vora-open"
