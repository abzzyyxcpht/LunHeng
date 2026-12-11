@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHON=%ROOT%demo\.venv\Scripts\python.exe"
set "APP=%ROOT%demo\quickstart.py"
if not exist "%PYTHON%" goto missing
if not exist "%APP%" goto missing
cd /d "%ROOT%demo"
title LunHeng local web
"%PYTHON%" "%APP%" %*
if errorlevel 1 pause
endlocal
exit /b 0

:missing
echo Local Python environment or quickstart.py is missing.
echo Run demo\setup.ps1 once, then launch this file again.
pause
exit /b 1
