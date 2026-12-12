@echo off
rem Checks Fix Delivery: packages, scanners, automated tests, then starts the website. Log: check-log.txt
setlocal
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set LOG=check-log.txt
echo ===== Fix Delivery check %DATE% %TIME% ===== > %LOG%
echo [1/4] Stopping the server...
call "%~dp0STOP.bat" >> %LOG% 2>&1
echo [2/4] Checking packages...
".venv\Scripts\python.exe" -m pip uninstall -y sse-starlette >> %LOG% 2>&1
echo ----- pip check ----- >> %LOG%
".venv\Scripts\python.exe" -m pip check >> %LOG% 2>&1
echo ----- tool versions ----- >> %LOG%
semgrep --version >> %LOG% 2>&1
pip-audit --version >> %LOG% 2>&1
echo [3/4] Running the automated tests (about 2 minutes)...
echo ----- tests ----- >> %LOG%
cd backend
"..\.venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider >> "..\%LOG%" 2>&1
cd ..
echo ===== check finished ===== >> %LOG%
echo [4/4] Starting Fix Delivery...
call "%~dp0START.bat"
