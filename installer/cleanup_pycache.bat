@echo off
rem Remove Python bytecode caches created at runtime during this install session.
rem User data lives outside the installation directory and is not touched.
setlocal EnableExtensions
for /d /r "%~dp0" %%D in (__pycache__) do (
  if exist "%%D" rd /s /q "%%D" 2>nul
)
exit /b 0
