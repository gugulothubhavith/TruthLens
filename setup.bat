@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows-workspace.ps1" Setup %*
if errorlevel 1 (
  if "%~1"=="" pause
  exit /b 1
)
