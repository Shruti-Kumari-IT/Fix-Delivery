# Installation

## Prerequisites

- Python **3.10 or newer** (3.12 recommended; 3.10 itself reached end-of-life in October 2026)
- Node.js **18+** (22 recommended) and npm
- Optional: Docker Desktop (required to repair uploaded projects), PostgreSQL 14+, Redis 7+

## Windows (PowerShell)

```powershell
cd C:\Users\<you>\Downloads\Twinvaidyas\fix-delivery
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

`setup.ps1` creates `.venv`, installs `backend/requirements.txt`, copies `.env.example` to `.env`, runs `npm install` and, if Docker is running, builds `fixdelivery-twin:latest`.

## macOS / Linux

```bash
scripts/setup.sh
scripts/start.sh
```

## Manual

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt     # Windows
# .venv/bin/python -m pip install -r backend/requirements.txt       # macOS/Linux
cp .env.example .env
cd frontend && npm install && cd ..
docker build -t fixdelivery-twin:latest -f docker/twin.Dockerfile . # optional
```

Run the backend from `backend/` with `python -m uvicorn app.main:app --reload --port 8000`, and the frontend from `frontend/` with `npm run dev`.

## Enabling the AI engine

Add `ANTHROPIC_API_KEY=sk-ant-...` to `.env` and restart the backend. The sidebar's *Platform mode* card switches from "Demonstration (mock)" to "the AI engine". Optionally set `ANTHROPIC_MODEL`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| UI shows "Cannot reach the Fix Delivery API" | Backend not running on port 8000, or a different port: set `VITE_API_PROXY` |
| Uploaded project fails with "only executed inside Docker-isolated Error Twins" | Start Docker Desktop and build the twin image (see above) |
| Patch check → NEEDS_INVESTIGATION "could not install" | The twin installer needs access to PyPI (proxy settings are passed through) |
| Jobs show FAILED "Interrupted by a server restart" | Expected after restarting mid-job. Click **Retry** |
