@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set LOG=%~dp0install-log.txt
echo === Fix Delivery install %DATE% %TIME% === > "%LOG%"
echo.
echo  ==========================================
echo    Fix Delivery - installing dependencies
echo    Full log: install-log.txt
echo  ==========================================
echo.

rem ---------- 1. Python (3.12 / 3.13 / 3.11 / 3.10 preferred, via the py launcher)
set PY=
for %%V in (3.12 3.13 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set PY=py -%%V
  )
)
if not defined PY (
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo [1/6] Python 3.10-3.13 not found. Installing Python 3.12 with winget...
  echo [python] installing via winget >> "%LOG%"
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements >> "%LOG%" 2>&1
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo ERROR: Python could not be installed. Install Python 3.12 from https://www.python.org and run INSTALL.bat again.
  echo [python] FAILED >> "%LOG%"
  goto :fail
)
for /f "delims=" %%i in ('!PY! --version 2^>^&1') do set PYVER=%%i
echo [1/6] Using !PYVER!
echo [python] !PY! !PYVER! >> "%LOG%"

rem ---------- 2. Node.js 18+
set NODEOK=
node -e "process.exit(parseInt(process.versions.node)>=18?0:1)" >nul 2>&1 && set NODEOK=1
if not defined NODEOK (
  if exist "%ProgramFiles%\nodejs\node.exe" (
    set "PATH=%ProgramFiles%\nodejs;%PATH%"
    node -e "process.exit(parseInt(process.versions.node)>=18?0:1)" >nul 2>&1 && set NODEOK=1
  )
)
if not defined NODEOK (
  echo [2/6] Node.js 18+ not found. Installing Node.js LTS with winget ^(approve the Windows prompt if one appears^)...
  echo [node] installing via winget >> "%LOG%"
  winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements >> "%LOG%" 2>&1
  set "PATH=%ProgramFiles%\nodejs;%PATH%"
  node -e "process.exit(parseInt(process.versions.node)>=18?0:1)" >nul 2>&1 && set NODEOK=1
)
if not defined NODEOK (
  echo ERROR: Node.js could not be installed. Install Node.js LTS from https://nodejs.org and run INSTALL.bat again.
  echo [node] FAILED >> "%LOG%"
  goto :fail
)
for /f "delims=" %%i in ('node --version') do set NODEVER=%%i
echo [2/6] Using Node !NODEVER!
echo [node] !NODEVER! >> "%LOG%"

rem ---------- 3. Python virtual environment + backend packages
echo [3/6] Installing backend packages (a few minutes the first time)...
if not exist ".venv\Scripts\python.exe" !PY! -m venv .venv >> "%LOG%" 2>&1
".venv\Scripts\python.exe" -m pip install --upgrade pip >> "%LOG%" 2>&1
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt >> "%LOG%" 2>&1
if errorlevel 1 ( echo ERROR: backend package installation failed. & echo [pip] FAILED >> "%LOG%" & goto :fail )
echo [pip] OK >> "%LOG%"
if not exist ".env" copy /y ".env.example" ".env" >nul

rem ---------- 4. Frontend packages + production build
echo [4/6] Installing frontend packages and building the UI...
pushd frontend
call npm install --no-audit --no-fund >> "%LOG%" 2>&1
if errorlevel 1 ( popd & echo ERROR: npm install failed. & echo [npm] FAILED >> "%LOG%" & goto :fail )
call npm run build >> "%LOG%" 2>&1
if errorlevel 1 ( popd & echo ERROR: frontend build failed. & echo [build] FAILED >> "%LOG%" & goto :fail )
popd
echo [npm] OK >> "%LOG%"

rem ---------- 5. Docker (optional) - Error Twin image for uploaded projects
set DOCKEROK=
docker info >nul 2>&1 && set DOCKEROK=1
if defined DOCKEROK (
  echo [5/6] Docker is running: building the Error Twin image...
  docker build -t fixdelivery-twin:latest -f docker\twin.Dockerfile . >> "%LOG%" 2>&1 && echo [docker] image OK >> "%LOG%"
) else (
  echo [5/6] Docker not running - demo projects use the local sandbox. ^(Install/start Docker Desktop to repair uploaded projects.^)
  echo [docker] not available >> "%LOG%"
)

rem ---------- 6. Self-test on this machine
echo [6/6] Running the test suite (about 30 seconds)...
pushd backend
"..\.venv\Scripts\python.exe" -m pytest tests -q -p no:warnings >> "%LOG%" 2>&1
set TESTRC=!errorlevel!
popd
echo [tests] exit code !TESTRC! >> "%LOG%"
if not "!TESTRC!"=="0" ( echo WARNING: some tests failed - see install-log.txt ) else ( echo        All tests passed. )

echo [done] >> "%LOG%"
echo.
echo  Installation complete. Double-click START.bat to run Fix Delivery.
echo.
pause
exit /b 0

:fail
echo [failed] >> "%LOG%"
echo.
echo  Installation stopped. See install-log.txt for details.
pause
exit /b 1
