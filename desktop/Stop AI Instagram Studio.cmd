@echo off
setlocal
set "ROOT=%~dp0.."
"%ROOT%\.venv\Scripts\python.exe" "%ROOT%\scripts\studio_ctl.py" stop
pause
endlocal
