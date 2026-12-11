@echo off
setlocal
set "ROOT=%~dp0"
set "APP="
for %%F in ("%ROOT%LunHeng-Portable\*.exe") do set "APP=%%~fF"
if not defined APP goto missing
start "" "%APP%" --data-dir "%LOCALAPPDATA%\LunHeng\workbench"
exit /b 0

:missing
echo Portable app not found in:
echo %ROOT%LunHeng-Portable
echo Extract the portable ZIP into that folder, then launch again.
pause
exit /b 1
