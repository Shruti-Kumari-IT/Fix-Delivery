@echo off
rem Development mode: backend with auto-reload + Vite dev server with hot reload on :5173
cd /d "%~dp0"
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
set PORT=8765
start "Fix Delivery API" cmd /k "cd /d %~dp0backend && ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port %PORT%"
start "Fix Delivery UI" cmd /k "cd /d %~dp0frontend && set VITE_API_PROXY=http://127.0.0.1:%PORT% && npm run dev"
timeout /t 8 >nul
start http://localhost:5173
