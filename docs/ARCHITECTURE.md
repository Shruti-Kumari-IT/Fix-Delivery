# Architecture

```
 Browser (React + Vite)                FastAPI backend                         Isolation layer
 ───────────────────────               ─────────────────────────────           ─────────────────────────
 Landing, auth, dashboard  ── JWT ──▶  /api/* routers ── SQLAlchemy ──▶ SQLite / PostgreSQL
 Live job tracker (polls)              │
                                       ├─ enqueue_job ──▶ thread pool  (TASK_BACKEND=thread)
                                       │                  Celery+Redis (TASK_BACKEND=celery)
                                       │
                                       ▼
                               services/pipeline.py  (repair state machine)
                                 ├─ ai/   AIProvider ─▶ LLMProvider (official SDK)
                                 │                   └▶ MockProvider   (demo mode, no network)
                                 ├─ twin/ create_twin ─▶ DockerRunner  (docker run --network none …)
                                 │                    └▶ LocalRunner   (demo projects only)
                                 ├─ twin/fix_guard     (size limits, protected paths, blocked calls)
                                 ├─ security/          (scanner, advisories, prompt-injection)
                                 └─ github/            (branch, commit, PR after approval)
                               workers/scheduler.py    (nightly patch checks, twin TTL reaper)
```

## Key design decisions

| Decision | Why |
|---|---|
| **Statuses are written only by the pipeline after real work** (`services/jobs.py` enforces allowed transitions) | The UI can never show a stage the backend has not reached. You cannot approve a job that is not `WAITING_FOR_APPROVAL` with a `VERIFIED` report. |
| **The UI paces the real event history** (`usePacedStatus`) | Demo jobs finish in about 3 seconds. The tracker replays the statuses the backend actually reached, at least 1.3 s per stage. It can lag behind but never runs ahead. |
| **AI output is a suggestion; pytest is the judge** | The analysis is marked "unverified hypothesis" until verification passes (`ai_analyses.verified_by_tests`). |
| **Search/replace edits instead of whole files** | Edits must match the real file exactly once, so they are minimal, reviewable and safe to apply. |
| **Provider abstraction** | `AIProvider` has `analyze`, `generate_reproduction_test` and `generate_fix`. New models plug in by subclassing. |
| **Polling instead of WebSockets** | Simple and robust behind proxies. `/api/jobs/{id}` is polled every 1.2 s only while a job is active. |
| **Thread pool by default, Celery optional** | Runs out of the box on Windows with no Redis. Production uses Celery workers and beat. |
| **Interrupted jobs become FAILED at startup** | A crash mid-pipeline is reported honestly and can be retried. It is never left as "in progress". |

## Repair pipeline

See [ERROR_TWIN.md](ERROR_TWIN.md) for the twin lifecycle. The pipeline stages, in `services/pipeline.py`:

1. **ANALYZING**: prompt-injection scan of the title, description and log; code context built from stack frames and route and keyword ranking; `provider.analyze()`.
2. **TWIN_CREATED**: runner selected (Docker, or local for demo projects only); filtered copy of the code; mocks; synthetic environment; dependency install (Docker).
3. **REPRODUCING**: `provider.generate_reproduction_test()` → static validation → run. A passing or non-executing test means **NEEDS_INVESTIGATION**.
4. Baseline regression run.
5. **FIX_GENERATED**: `provider.generate_fix()` → `fix_guard.validate_and_apply()` → diff stored.
6. **TESTING**: reproduction and regression rerun → `evaluate()` → signed `VerificationReport`. the AI engine gets one retry with the failure output; the original files are restored between attempts.
7. **VERIFIED → WAITING_FOR_APPROVAL**, or **FAILED**. The twin is always destroyed in `finally`, with a signed deletion record.

Patch jobs (`services/patch_service.py`) follow the same states with a deterministic upgrade engine instead of AI.
