@echo off
rem Restarts Fix Delivery, then runs the free repair engine end to end on the website (Docker twins).
rem Results: e2e-log.txt
cd /d "%~dp0"
start "Fix Delivery server" cmd /c START.bat
echo Waiting for the server to start...
timeout /t 30 /nobreak >nul
echo Running the end-to-end repair check (a few minutes)...
".venv\Scripts\python.exe" -u scripts\e2e_engine.py > e2e-log.txt 2>&1
echo ===== e2e finished ===== >> e2e-log.txt
echo Done. See e2e-log.txt
