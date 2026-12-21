@echo off
rem Start VORA: backend if needed, then the floating desktop assistant.
setlocal
cd /d "%~dp0"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -Command ". '.\activate.ps1'; vora-desktop"
