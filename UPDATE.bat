@echo off
rem Installs new requirements, tidies test data, restarts Fix Delivery and runs the end-to-end check.
rem Log: update-log.txt and e2e-log.txt
cd /d "%~dp0"
echo ===== update %DATE% %TIME% ===== > update-log.txt
call "%~dp0STOP.bat" >> update-log.txt 2>&1
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt >> update-log.txt 2>&1
".venv\Scripts\python.exe" -m pip check >> update-log.txt 2>&1
cd backend
"..\.venv\Scripts\python.exe" -m alembic upgrade head >> "..\update-log.txt" 2>&1
cd ..
".venv\Scripts\python.exe" scripts\cleanup_test_messages.py >> update-log.txt 2>&1
echo ===== update finished ===== >> update-log.txt
call "%~dp0E2E.bat"
