@echo off
rem Starts PALMS. The first time this sets it up, all inside this folder: only that uses the internet.
rem To end PALMS, close its window, press Ctrl+C in it, or use its icon by the clock.
setlocal
title PALMS
cd /d "%~dp0"
fc /b uv.lock .tools\ready >nul 2>&1 && ".venv\Scripts\python.exe" -c "" >nul 2>&1 && goto start
rem The newer PowerShell leaves its own modules here, which the one of Windows cannot use.
set "PSModulePath="
powershell -NoProfile -ExecutionPolicy Bypass -File setup\windows.ps1
if errorlevel 1 goto failed
:start
".venv\Scripts\python.exe" -m palms %*
if errorlevel 1 goto failed
exit /b
:failed
pause
exit /b 1
