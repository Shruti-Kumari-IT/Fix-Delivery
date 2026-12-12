# Database

SQLAlchemy 2.0 models in `backend/app/models.py`. Alembic migrations in `backend/alembic/versions/` run automatically at startup (`alembic upgrade head`). SQLite is the local default; PostgreSQL is supported via `DATABASE_URL=postgresql+psycopg://…`.

To create a new migration after changing models:

```bash
cd backend && ../.venv/bin/alembic revision --autogenerate -m "describe change" && ../.venv/bin/alembic upgrade head
```

| Table | Purpose | Key relationships |
|---|---|---|
| `users` | Accounts, role (`customer`/`admin`), active flag | owns projects, issues, jobs |
| `projects` | Project metadata, source type (zip/github/demo), storage path, GitHub repo, nightly patch settings | `users` (cascade) |
| `issues` | Reported problems: title, description, log, severity, category, tier, attachments (JSON) | `projects`, `users` |
| `repair_jobs` | One repair or security-patch delivery. String ID `FD-XXXXXXXXXX`, status, progress, provider, runner, patch text, injection findings, PR info, timings | `issues`, `projects`, `users` |
| `job_events` | Timeline: status, stage, level, message, details | `repair_jobs` (cascade) |
| `twin_environments` | Error Twin records: runner, limits, network, mocks, synthetic env keys, expiry, signed deletion record | `repair_jobs` |
| `ai_analyses` | Structured AI output and `verified_by_tests` flag | `repair_jobs` |
| `code_changes` | Per-file diff, before/after content, line counts | `repair_jobs` |
| `test_results` | Phase (before/after), suite (reproduction/regression), counts, per-test outcomes, log, `executed` | `repair_jobs` |
| `verification_reports` | Status, checks, summaries, modified files, reproduction test, HMAC signature | `repair_jobs` |
| `security_scans` | Findings, counts, risk level, tools run/unavailable, recommended upgrades | `projects`, optional `repair_jobs` |
| `github_connections` | GitHub username, scopes, **encrypted** token (one per user) | `users` |
| `approval_records` | Approve/reject decisions with feedback | `repair_jobs`, `users` |
| `notifications` | In-app notifications (kind, link, read) | `users` |
| `audit_logs` | Actions, entities, details, IP, security flag | `users` (SET NULL) |
| `ai_usage` | Every provider call: provider, model, purpose, tokens, mock flag, success | `users`, `repair_jobs` |

Deleting a project cascades to its issues, jobs, events, twins, analyses, changes, tests, reports, approvals and scans, and removes its source files from storage.
