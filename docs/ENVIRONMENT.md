# Environment variables

Read from `.env` in the project root (or `backend/.env`). Empty values fall back to the defaults.

| Variable | Default | Description |
|---|---|---|
| `ENVIRONMENT` | `development` | `development` exposes the password-reset link in the API response (no email provider) |
| `SECRET_KEY` | auto-generated | Signs JWTs, encrypts GitHub tokens, signs reports. **Set it in production.** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | JWT lifetime |
| `CORS_ORIGINS` | `http://localhost:5173,…` | Comma-separated allowed origins |
| `DATABASE_URL` | SQLite in `backend/data/` | e.g. `postgresql+psycopg://user:pass@host:5432/fixdelivery` |
| `STORAGE_DIR` | `backend/data/storage` | Project sources, attachments, twin workspaces |
| `MAX_UPLOAD_MB` | `25` | ZIP upload limit |
| `ANTHROPIC_API_KEY` | empty | Enables the cloud AI provider |
| `ANTHROPIC_MODEL` | built-in default | Optional model override for the cloud AI engine |
| `AI_PROVIDER` | `auto` | `auto` (cloud AI if a key exists), `llm`, `mock` |
| `AI_MAX_TOKENS` | `8000` | Max output tokens per call |
| `TASK_BACKEND` | `thread` | `thread` (in-process) or `celery` |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker/backend |
| `WORKER_THREADS` | `2` | Concurrent jobs in thread mode |
| `TWIN_RUNNER` | `auto` | `auto`, `docker`, `local` |
| `TWIN_IMAGE` | `fixdelivery-twin:latest` | Twin container image |
| `TWIN_CPU_LIMIT` / `TWIN_MEMORY_LIMIT` / `TWIN_PIDS_LIMIT` | `1.0` / `512m` / `256` | Container limits |
| `TWIN_TIMEOUT_SECONDS` | `180` | Per test run |
| `TWIN_TTL_MINUTES` | `60` | Max twin lifetime before the reaper deletes it |
| `ALLOW_LOCAL_SANDBOX_FOR_UPLOADS` | `false` | **Unsafe.** Allows uploaded code in the local sandbox |
| `MAX_FIX_FILES` / `MAX_FIX_CHANGED_LINES` | `3` / `60` | Fix guard limits |
| `GITHUB_API_URL` | `https://api.github.com` | GitHub Enterprise: `https://host/api/v3` |
| `SCHEDULER_ENABLED` / `SCHEDULER_POLL_SECONDS` | `true` / `60` | Nightly patch checks and twin reaper (thread mode) |
| `SEED_DEMO_DATA` | `true` | Create the admin account and default coupon at startup |
| `DEMO_USER_EMAIL` | `demo@fixdelivery.dev` | Old shared demo login; disabled at startup if it exists |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | `admin@fixdelivery.dev` / `AdminPass123!` | |
| `POSTGRES_PASSWORD` | `change-me` | Used by `docker-compose.yml` |
| `VITE_API_PROXY` (frontend) | `http://127.0.0.1:8000` | Dev-server proxy target |
| `VITE_API_URL` (frontend) | empty | Absolute API base URL if the UI is hosted separately |
| `SMTP_HOST` / `SMTP_PORT` | `""` / `587` | SMTP server (Gmail: `smtp.gmail.com`, 587 STARTTLS; 465 uses SSL) |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | empty | SMTP login. For Gmail use a 16-character **App Password** |
| `SMTP_FROM` | username | Sender address |
| `APP_BASE_URL` | `http://localhost:8000` | Base URL used in email links |
| `REQUIRE_EMAIL_VERIFICATION` | `true` | Unconfirmed users can sign in but cannot submit repairs |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | empty | Real payments; empty means test payment mode |
| `PRICE_EXPRESS` / `PRICE_STANDARD` / `PRICE_PLANNED` | `10000` / `6000` / `2000` | Tier prices (INR) |
