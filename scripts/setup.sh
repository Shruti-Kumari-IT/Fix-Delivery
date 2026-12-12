#!/usr/bin/env bash
# Fix Delivery - one-time setup for macOS / Linux
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
$PY -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ required'; print('Python', sys.version.split()[0])"
command -v node >/dev/null || { echo "Node.js 18+ is required"; exit 1; }
[ -d .venv ] || $PY -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
[ -f .env ] || cp .env.example .env
(cd frontend && npm install --no-audit --no-fund)
if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  echo "Building Error Twin image..."
  docker build -t fixdelivery-twin:latest -f docker/twin.Dockerfile .
else
  echo "Docker not available: demo projects use the local sandbox; uploaded projects need Docker."
fi
echo "Done. Start with: scripts/start.sh"
