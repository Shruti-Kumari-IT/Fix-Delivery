@echo off
setlocal
cd /d "%~dp0"
rem Security scanners installed with pipx (semgrep, pip-audit) live here
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
if not exist ".venv\Scripts\python.exe" ( echo Run INSTALL.bat first. & pause & exit /b 1 )
if not exist "frontend\dist\index.html" ( echo Frontend not built. Run INSTALL.bat first. & pause & exit /b 1 )
rem Restart cleanly: stop a previous Fix Delivery server if one is still running
call "%~dp0STOP.bat" >nul 2>&1
rem Pick the first free port (8000 is often taken by other tools)
for /f %%p in ('".venv\Scripts\python.exe" scripts\free_port.py') do set PORT=%%p
if not defined PORT set PORT=8765
echo.
echo  ==============================================================
echo    Fix Delivery is running at  http://localhost:%PORT%
echo    Demo login:   demo@fixdelivery.dev  /  DemoPass123!
echo    Admin login:  admin@fixdelivery.dev /  AdminPass123!
echo    Keep this window open. Close it (or Ctrl+C) to stop.
echo    Server log: server-log.txt
echo  ==============================================================
echo.
start "" cmd /c "timeout /t 6 >nul & start http://localhost:%PORT%"
cd backend
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT% > "..\server-log.txt" 2>&1
