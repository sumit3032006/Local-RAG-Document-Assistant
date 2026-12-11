@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Build Local RAG Document Assistant installer
set "ISCC="

if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%I"

if defined ISCC goto :have_iscc
echo Inno Setup 6 was not found.
echo Install it with:
echo   winget install --id JRSoftware.InnoSetup -e
echo The compiler is usually installed at:
echo   "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
exit /b 1

:have_iscc

if not exist "..\frontend\dist\index.html" (
  echo The production frontend build is missing: frontend\dist\index.html
  echo Run "npm run build" inside the frontend folder first.
  exit /b 1
)
if not exist "..\README.md" (
  echo README.md is missing; it is included in the installer.
  exit /b 1
)

echo Compiling with: %ISCC%
"%ISCC%" /Qp LocalRAGDocumentAssistant.iss %*
if errorlevel 1 exit /b 1

echo.
echo Installer written to:
dir /b output\LocalRAGDocumentAssistant-Setup-*.exe
exit /b 0
