# Fix Delivery: Error-Twin Bug Repair Service

Fix Delivery is a web platform that **finds, reproduces, fixes and verifies bugs** in Python web services, without touching production.
A customer uploads a project (ZIP or GitHub). The platform:

1. **Finds bugs** with a Bug scan (static analysis, security rules, the project's tests, and runtime crash probing of every API route);
2. builds an isolated **Error Twin**: a sealed Docker copy of the service with no network and synthetic settings;
3. **reproduces** each bug as a failing test;
4. **locates** the faulty lines with Bug Region Isolation (spectrum-based fault localization);
5. **fixes** it with the built-in repair engine (verified search over fix patterns), or an optional cloud AI engine;
6. **proves** the fix with before-and-after test runs and a fix quality report;
7. waits for the customer to **approve**. Only then is the change delivered as a patch, a patched ZIP or a GitHub pull request.

Nothing touches production without approval, and nothing is reported as **VERIFIED** unless the tests actually ran and passed.

![workflow](docs/workflow.svg)

## Features

| Area | What it does |
|---|---|
| Bug scan | pyflakes + custom AST bug patterns (shared-state shallow copies, colliding cache keys, discarded results, missing `await`, swallowed errors, mutable defaults, float equality), Bandit / Semgrep / pip-audit, the project's own tests, import checks and API crash probing. Crashes and failing tests come with a generated failing test and can be fixed in one click. |
| Error Twin | Each job runs in a throwaway Docker container: no network, read-only root file system, non-root user, CPU/memory/PID limits, mocked payment and email APIs, real secrets excluded. |
| Bug Region Isolation | Traces which lines each test executes and ranks them with Ochiai / Tarantula / DStar / Op2, then groups them into code regions (for example, 93% of the code set aside on the MediReport sample). |
| Built-in repair engine | 15 fix patterns tried best-first in parallel inside the twin; a fix counts only if the failing test passes and no existing test breaks; mutation analysis of the fix site decides whether the tests really confirm it, otherwise it is offered as a suggestion. No AI cost. |
| Fix quality report | ODC / IEEE 1044 defect type, CWE where one applies, before/after static analysis, complexity and PEP 8 checks, an ISO/IEC 25010, ISO/IEC/IEEE 29119 and 14764 checklist, Conventional Commits message and PR description. |
| Security & patches | Dependency and secret scanning, prompt-injection detection in logs, nightly patch jobs that upgrade vulnerable packages inside a twin and ask for approval. |
| Data protection | Project code encrypted at rest with a per-project key; retention policies (keep, after delivery, 24 h, 7 d); crypto-shredding with signed deletion certificates. |
| Accounts | Email + password sign-up with email verification, Google sign-in, password reset, sessions that end with the browser unless "keep me signed in". |
| Business | Courier-style delivery tiers, Razorpay / UPI payments, GST tax invoices (PDF), coupons, subscriptions, reviews, earnings dashboard, admin console. |
| Support | In-app support chat with instant answers, email notifications, free WhatsApp alerts (CallMeBot) and optional Twilio SMS. |
| Interface | React dashboard with live job tracking, 3D landing page, English / Hindi, light / dark, mobile friendly; Privacy Policy, Terms and Refund pages. |

## Technologies

| Layer | Technologies |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic, JWT, bcrypt, Fernet (cryptography), fpdf2 |
| Analysis & repair | Python `ast`, `sys.settrace` coverage tracer, pytest, pyflakes, Bandit, Semgrep, pip-audit |
| Isolation | Docker (Error Twins), restricted local sandbox for the bundled demo only |
| Database / queue | SQLite (local) or PostgreSQL (Neon); in-process worker pool or Celery + Redis |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Framer Motion, Three.js (react-three-fiber), Recharts |
| Integrations | Razorpay, Brevo / SMTP email, Google Identity Services, GitHub REST API, CallMeBot, Twilio, optional Anthropic API |

## Quick start (Windows)

Requirements: **Python 3.10+** (3.12 recommended), **Node.js 18+**, optionally **Docker Desktop**.

```powershell
cd Twinvaidyas\fix-delivery
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # venv, pip, npm, .env, twin image if Docker runs
powershell -ExecutionPolicy Bypass -File scripts\start.ps1   # backend :8000 + frontend :5173, opens the browser
```

macOS / Linux: `scripts/setup.sh`, then `scripts/start.sh`.

Manual start, if you prefer two terminals:

```bash
# terminal 1
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000   # Windows path shown
# terminal 2
cd frontend && npm run dev
```

Open **http://localhost:5173**. API docs are at **http://localhost:8000/docs**.

Single-port mode: run `npm run build` in `frontend/`, then the backend serves the built UI at http://localhost:8000.

### Accounts

Customers must **sign up** (email + password, or Google). There is no shared demo login: an old
`demo@fixdelivery.dev` account is disabled at start-up. The admin account is seeded from `.env`
(`ADMIN_EMAIL`, `ADMIN_PASSWORD`); set a strong password before any real deployment.

Sessions end when the browser closes unless "Keep me signed in on this device" is ticked (then 12 hours).

## Demonstrating the complete repair workflow

1. Create an account (email + password, or Google) and sign in.
2. **Projects → Load demo project.** This copies *ShopKart*, a FastAPI shop with three seeded bugs.
3. **Report issue.** Pick one of the three scenario cards:
   - **Scenario 1, wrong API response:** a 10% discount returns 1990 instead of 1800.
   - **Scenario 2, database error:** `sqlite3.OperationalError: no such column: created`.
   - **Scenario 3, crash on invalid input:** `coupon: null` raises `TypeError`. Its log also hides a prompt-injection attempt (`curl … | sh`, `os.system`), which is detected, shown to you, and ignored.
4. Submit. The animated tracker follows the real job states: analysis, Error Twin, reproduction (the failing test is shown), the fix diff being written, live test results, and verification.
5. **Review & approve.** The approval page shows the root cause, diff, before/after tests, the signed verification report and security warnings. You can approve or reject (with feedback).
6. After approval an invoice appears (Express ₹10,000 · Standard ₹6,000 · Planned ₹2,000; 50% off automatically if delivered late). Click **Pay** on the job or under **Billing**. With Razorpay keys this opens Razorpay Checkout; without them it records a labelled test payment.
7. After payment, download the `.patch` or the **patched project ZIP**, or **Create GitHub PR** if the project is linked to GitHub. Then mark the fix as delivered.
8. Optional: **Security & patches → Run patch check.** The nightly patch service upgrades `jinja2 3.1.2 → 3.1.6` inside a twin, proves that the vulnerable version was installed before and the fixed one after, and asks for approval.
9. Sign in as admin to see users, every job, live and destroyed twins, security reports, the audit log and AI usage.

## Required API keys and credentials

| Credential | Needed for | Without it |
|---|---|---|
| `ANTHROPIC_API_KEY` (optional) | The optional cloud AI engine for bugs beyond the built-in fix patterns | The free built-in repair engine is used for every job (Bug scan, Bug Region Isolation, verified fix-pattern search). |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Real payments for verified fixes (UPI, cards, netbanking, wallets) | **Test payment mode**: payments are recorded as test payments, clearly labelled, and no money moves |
| GitHub fine-grained token (per user, entered in Settings) | Importing repositories, creating repair branches, commits and pull requests | The local ZIP workflow: upload a ZIP, then download the verified `.patch` or patched ZIP |
| Docker (no key) | Running **uploaded/untrusted** code in isolated twins | Only the bundled demo projects run, in the restricted local sandbox. Uploaded projects are refused (honestly) until Docker is available. |
| PostgreSQL / Redis | Production database / Celery queue | SQLite plus an in-process worker pool (the defaults) |

## Put it online (free: Render + Neon)

1. **Database**: create a free project on [neon.tech](https://neon.tech) (region Singapore) and copy its connection string (`postgresql://...`).
2. **Code**: push this folder to a private GitHub repository (`.env` is git-ignored, so your secrets stay on your laptop).
3. **Email**: Render's free plan blocks SMTP, so create a free [Brevo](https://brevo.com) account, verify your sender email and create an API key.
4. **Deploy**: on [render.com](https://render.com) choose **New > Blueprint**, pick the repository (it reads `render.yaml`) and fill in:
   `DATABASE_URL` (Neon), `APP_BASE_URL` (e.g. `https://fix-delivery.onrender.com`), `ADMIN_EMAIL`, `ADMIN_PASSWORD` (your own, strong),
   `BREVO_API_KEY`, `SMTP_FROM`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `UPI_ID`, `UPI_PAYEE_NAME` and any optional keys.
5. Open the `onrender.com` address. Add it to Google Cloud "Authorized JavaScript origins" if you use Google sign-in.

Notes: the free plan sleeps after 15 minutes without visitors (the first visit then takes about a minute). The online site repairs the built-in
demo projects; repairing uploaded customer code needs Docker, which the free plan does not provide. On a public (https) address the admin account stays
disabled until `ADMIN_PASSWORD` is set to a strong password (12+ characters).

## Bug scan: find bugs without a bug report

Project page → **Find bugs** (1–3 minutes):
- **Code analysis**: pyflakes (undefined names, duplicate dict keys, always-true asserts, ...) and Fix Delivery's own bug patterns (shallow copy of nested templates, cache keys that do not identify the record, discarded string results, missing `await`, swallowed errors, mutable defaults, float equality).
- **Security rules**: secrets, dangerous code, insecure config, vulnerable packages (Bandit / Semgrep when installed).
- **Runtime checks in the Error Twin**: the project's own tests, an import check of every module, and calls to every FastAPI / Flask route with test inputs; a crash (5xx) is a bug.
- Failing tests and crashes are **auto-fixable**: the scan generates the failing test the repair engine needs.

## Free built-in repair engine (no AI, ₹0 per fix)

With no AI key (or `AI_PROVIDER=builtin`) every repair uses Fix Delivery's own engine:

1. **Reproduce**: the customer's failing test (optional field on the issue form) or a test that already fails in their suite proves the bug. Without a failing test the engine asks for one instead of guessing.
2. **Bug Region Isolation** ranks every line the failing test executes (Ochiai SBFL).
3. **Fix patterns** are applied to the suspicious lines: shallow copy, mutable default argument, wrong key/field, comparison and off-by-one boundaries, boolean and arithmetic operators, inverted conditions, argument order, wrong variable. Edits keep the file's own formatting.
4. **Verified search** in the Error Twin: a candidate counts only if the failing test passes and every previously passing test still passes. Precise patterns are tried before condition-inverting ones, and among plausible fixes the one that changes the passing tests' behaviour least is chosen (patch-correctness heuristic after Xiong et al., ICSE 2018). Other plausible fixes are listed for the reviewer.
5. **Fix quality report** for every verified fix: ODC / IEEE 1044 classification, CWE where one applies, before/after static analysis (project rules, Bandit, Semgrep when installed), cyclomatic complexity, PEP 8 checks, an ISO/IEC 25010, ISO/IEC/IEEE 29119 and 14764 checklist, a Conventional Commits message, a pull-request description and the regression test to keep.

The engine fixes bugs that need one focused change. Bugs that need new logic or several coordinated edits end as "Needs investigation" with the isolated bug region, never with an unverified guess.

## Business features

- **GST tax invoices**: every payment (Razorpay, verified UPI, prepaid fix, coupon) emails a PDF tax invoice; customers can download it from Billing or the repair job. Set `GSTIN`, `BUSINESS_ADDRESS` in `.env`.
- **Coupons**: customers enter a code at checkout (invoice or subscription dialog). A `STUDENT20` (20% off) coupon is created automatically; admins create, limit and pause coupons in Admin > Coupons.
- **Reviews**: after approving and paying for a fix, customers rate it (1-5 stars). Reviews show on the home page; admins can hide any review.
- **Live support chat**: chat bubble in the dashboard; admins reply in Admin > Support chat (customer gets a notification and email). Optional WhatsApp button via `SUPPORT_WHATSAPP`.
- **Earnings**: Admin > Earnings shows income by month, by tier and by plan, GST included and coupon discounts.
- **Google sign-in**: set `GOOGLE_CLIENT_ID` to show "Sign in with Google" on the login and sign-up pages.
- **SMS / WhatsApp alerts**: customers add their mobile number in Settings and choose SMS and/or WhatsApp. They are alerted when a fix is ready for approval, needs review, fails, or a security patch is ready. Set the `TWILIO_*` keys to send for real (otherwise messages are written to `backend/data/outbox/messages.log`).
- **Hindi / English**: the EN / हिं switch in the header translates the interface; the choice is remembered.
- **Mobile friendly**: every page is checked at 360-390 px phone widths.

## Project structure

```
fix-delivery/
├── backend/                 FastAPI + SQLAlchemy + Alembic
│   ├── app/
│   │   ├── api/             auth, projects, issues, jobs, dashboard, security, admin, misc routers
│   │   ├── services/
│   │   │   ├── ai/          provider abstraction, optional cloud AI provider, built-in provider, code context
│   │   │   ├── bugscan/     static bug rules, runtime crash probe, scan orchestration
│   │   │   ├── localization/  Bug Region Isolation (SBFL formulas, code blocks)
│   │   │   ├── repair/      fix patterns, verified search, fix quality report
│   │   │   ├── twin/        Error Twin engine, Docker/local runners, mocks, fix guard
│   │   │   ├── security/    scanner, offline advisory snapshot, prompt-injection detector
│   │   │   ├── github/      GitHub REST client
│   │   │   ├── pipeline.py  repair pipeline (the state machine)
│   │   │   └── patch_service.py  security scans + nightly patch jobs
│   │   ├── workers/         thread pool / Celery tasks, scheduler (nightly + twin reaper)
│   │   ├── models.py        database tables      security.py  JWT, bcrypt, Fernet, HMAC signing
│   ├── alembic/             migrations
│   ├── demo_projects/shopkart/   demo app with 3 seeded bugs
│   └── tests/               67 tests: end-to-end pipeline, bug scan, repair engine, isolation, safeguards, auth, billing
├── frontend/                React 18 + TypeScript + Vite + Tailwind + Framer Motion + Recharts
│   └── src/{pages,components,lib}
├── docker/twin.Dockerfile   Error Twin base image
├── Dockerfile, docker-compose.yml   production stack (Postgres, Redis, Celery, Docker twins)
├── scripts/                 setup/start, end-to-end check, repair-engine benchmark
└── docs/                    architecture, Error Twin, API, database, security, testing, deployment
```

## Running the tests

```bash
cd backend
../.venv/bin/python -m pytest -q        # Windows: ..\.venv\Scripts\python.exe -m pytest -q
```

All 67 tests run without Docker or network access. `scripts/benchmark_engine.py` measures fault localization and repair accuracy on seeded bugs (results in `benchmark-results.json`).

## Documentation

- [Installation](docs/INSTALLATION.md) · [Environment variables](docs/ENVIRONMENT.md) · [API](docs/API.md) · [Database](docs/DATABASE.md)
- [Architecture](docs/ARCHITECTURE.md) · [Error Twin workflow](docs/ERROR_TWIN.md) · [Security](docs/SECURITY.md)
- [Testing](docs/TESTING.md) · [Deployment](docs/DEPLOYMENT.md) · [Development progress](DEVELOPMENT_PROGRESS.md)

## Known limitations (MVP)

- Python projects only, with FastAPI and Flask prioritised. Twins are L2 "service twins" (one service plus mocks). Multi-service slice twins, race conditions and performance bugs are out of scope, as the business plan specifies.
- The free built-in engine needs one failing test and fixes single-change bugs (see the fix patterns above). Larger changes need a developer or the cloud AI engine.
- The local sandbox is **not** a security boundary. It is only used for the platform's own demo code. Use Docker for real customer code.
- Customer approval and the PR are the final steps. Canary rollout and Argo CD deployment from the business plan are not implemented: customers merge and deploy themselves.
- Without an email provider configured (SMTP or Brevo), emails such as verification codes are written to `backend/data/outbox/` instead of being sent.
- The offline advisory snapshot is a curated subset. Install `pip-audit` (in `requirements-prod.txt`) for live OSV data.

## Contact

If you have any query, contact **Shruti Kumari**: [shrutipanjiyar8@gmail.com](mailto:shrutipanjiyar8@gmail.com)
