# Fix Delivery - one-time setup for Windows (PowerShell)
# Usage (from the project root):  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== Fix Delivery setup ==" -ForegroundColor Cyan
$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { $python = "py"; $pyArgs = @("-3") } else { $python = "python"; $pyArgs = @() }
& $python @pyArgs -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ required'; print('Python', sys.version.split()[0])"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 18+ is required (https://nodejs.org)" }
Write-Host "Node $(node --version)"

if (-not (Test-Path ".venv")) { & $python @pyArgs -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

if (-not (Test-Path ".env")) { Copy-Item .env.example .env; Write-Host "Created .env from .env.example" }

Push-Location frontend
npm install --no-audit --no-fund
Pop-Location

if (Get-Command docker -ErrorAction SilentlyContinue) {
  docker info *> $null
  if ($LASTEXITCODE -eq 0) {
    Write-Host "Docker detected: building the Error Twin image (needed for uploaded projects)..." -ForegroundColor Cyan
    docker build -t fixdelivery-twin:latest -f docker\twin.Dockerfile .
  } else { Write-Host "Docker is installed but not running: demo projects will use the local sandbox." -ForegroundColor Yellow }
} else { Write-Host "Docker not found: demo projects will use the local sandbox; uploaded projects need Docker." -ForegroundColor Yellow }

Write-Host "`nSetup complete. Start with:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1" -ForegroundColor Green
