@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Stop Local RAG Document Assistant
chcp 65001 >nul
set "PYTHONUNBUFFERED=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "EXITCODE=1"
if /I "%~1"=="--no-pause" set "LRA_NO_PAUSE=1"

if exist "%~dp0runtime\python\python.exe" (
  "%~dp0runtime\python\python.exe" stop.py %*
  set "EXITCODE=%ERRORLEVEL%"
  goto :finish
)

where py >nul 2>nul
if not errorlevel 1 (
  py -3.11 -c "import sys" >nul 2>nul
  if not errorlevel 1 (
    py -3.11 stop.py %*
    set "EXITCODE=%ERRORLEVEL%"
    goto :finish
  )
)

where python >nul 2>nul
if not errorlevel 1 (
  python stop.py %*
  set "EXITCODE=%ERRORLEVEL%"
  goto :finish
)

echo.
echo Python 3.11 or newer was not found.
echo.
if /I not "%LRA_NO_PAUSE%"=="1" pause
exit /b 1

:finish
if /I not "%LRA_NO_PAUSE%"=="1" pause
exit /b %EXITCODE%
