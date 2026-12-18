@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup.ps1"
if errorlevel 1 (
    echo Cai dat chua hoan tat. Kiem tra loi phia tren va chay lai.
    pause
    exit /b 1
)
call "%~dp0Mo_tool.cmd"
exit /b %errorlevel%
