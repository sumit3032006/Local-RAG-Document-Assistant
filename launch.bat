@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Local RAG Document Assistant
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "EXITCODE=1"

if exist "%~dp0runtime\python\python.exe" (
  "%~dp0runtime\python\python.exe" -m launcher.start %*
  set "EXITCODE=%ERRORLEVEL%"
  goto :finish
)

where py >nul 2>nul
if not errorlevel 1 (
  py -3.11 -c "import sys" >nul 2>nul
  if not errorlevel 1 (
    py -3.11 -m launcher.start %*
    set "EXITCODE=%ERRORLEVEL%"
    goto :finish
  )
)

where python >nul 2>nul
if not errorlevel 1 (
  python -m launcher.start %*
  set "EXITCODE=%ERRORLEVEL%"
  goto :finish
)

echo.
echo Python 3.11 or newer was not found.
echo Install Python 3.11 from https://www.python.org/downloads/windows/
echo and enable "Add python.exe to PATH", then run launch.bat again.
echo.
pause
exit /b 1

:finish
if not "%EXITCODE%"=="0" (
  echo.
  echo The assistant stopped with exit code %EXITCODE%.
  echo Check the logs folder inside:
  echo   %%LOCALAPPDATA%%\LocalRAGDocumentAssistant\data\logs
  echo.
  if /I not "%LRA_NO_PAUSE%"=="1" pause
)
exit /b %EXITCODE%
