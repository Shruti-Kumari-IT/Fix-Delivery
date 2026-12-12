# Deployment

## Docker Compose (recommended)

```bash
cp .env.example .env          # set SECRET_KEY, POSTGRES_PASSWORD, ANTHROPIC_API_KEY, SEED_DEMO_DATA=false
sudo mkdir -p /var/lib/fixdelivery
docker compose --profile build build twin-image
docker compose up -d --build
```

Services: `postgres`, `redis`, `api` (FastAPI and the built UI on :8000), `worker` (Celery), `beat` (nightly patches and twin reaper).

`/var/lib/fixdelivery` is mounted at the **same path** in the host and the api/worker containers. When the worker runs `docker run -v /var/lib/fixdelivery/...:/twin`, the host Docker daemon resolves the path correctly.

The Docker socket is mounted into `api` and `worker` (trusted platform code) so they can start twins. It is never mounted into a twin. Because socket access is root-equivalent, run the stack on a dedicated VM. For stronger isolation, install gVisor and add `--runtime=runsc` in `DockerRunner.run`.

## TLS and reverse proxy

Put Nginx, Caddy or a cloud load balancer in front of `api:8000` with HTTPS, and set `CORS_ORIGINS` to your domain. Uvicorn runs with `--proxy-headers`.

## Without Docker Compose

1. PostgreSQL and Redis available; `pip install -r backend/requirements-prod.txt`
2. `npm run build` in `frontend/` (the backend serves `frontend/dist`)
3. `uvicorn app.main:app --host 0.0.0.0 --port 8000` (from `backend/`)
4. `celery -A app.workers.celery_app worker` and `celery -A app.workers.celery_app beat` with `TASK_BACKEND=celery`
5. `docker build -t fixdelivery-twin:latest -f docker/twin.Dockerfile .` with `TWIN_RUNNER=docker`

## Upgrades

Migrations run automatically on API start. Back up the database and `STORAGE_DIR` before upgrading.
