@echo off
setlocal
set "launcher=%~dp0scripts\windows-workspace.ps1"
if "%~1"=="" goto menu
if /i "%~1"=="--help" goto help
if /i "%~1"=="-h" goto help
set "command=%~1"
if "%command:~0,1%"=="-" goto legacy
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%launcher%" %*
exit /b %ERRORLEVEL%

:legacy
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%launcher%" Run %*
exit /b %ERRORLEVEL%

:help
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%launcher%" Help
exit /b %ERRORLEVEL%

:menu
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%launcher%" Menu
exit /b %ERRORLEVEL%
