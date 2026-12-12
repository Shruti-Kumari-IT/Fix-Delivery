# Development progress

| Phase | Scope | Status |
|---|---|---|
| 1 | Workspace inspection (empty folder), architecture, folder structure | ✅ Done |
| 2 | FastAPI backend, 14-table SQLAlchemy schema, Alembic migration, JWT auth, RBAC, REST API (57 endpoints) | ✅ Done |
| 3 | React/TS/Vite/Tailwind frontend, animated landing page, dashboard with live charts, project management | ✅ Done |
| 4 | Issue reporting (logs, screenshots, log files, severity, category, tier), AI analysis (the AI engine and mock providers) | ✅ Done |
| 5 | Error Twin engine: Docker runner and restricted local runner, mocks, synthetic env, network guard, TTL reaper, signed deletion | ✅ Done |
| 6 | Reproduction tests, AI code fixing with fix guard, retry with failure feedback | ✅ Done |
| 7 | Before/after verification, regression comparison, signed verification reports | ✅ Done |
| 8 | Approval page (approve/reject with feedback), patch / patched-ZIP download, GitHub connect/import/PR/status | ✅ Done |
| 9 | Security scanning (secrets, patterns, config, advisories, EOL runtime, Bandit, optional pip-audit/Semgrep), nightly patch service | ✅ Done |
| 10 | Admin dashboard (users, projects, jobs, failed jobs, twins, scans, audit, AI usage), notifications, animated workflow | ✅ Done |
| 11 | 22 backend tests, typecheck and build, Playwright browser pass (desktop and mobile), docs | ✅ Done |

## Verified in this build

- All 3 demo scenarios: reproduced → fixed → **VERIFIED** with real pytest runs (about 2.5 s each)
- Prompt injection in scenario 3 detected, displayed and audited; fix contains no injected code
- Nightly patch: jinja2 3.1.2 → 3.1.6 really installed and verified inside a twin
- Uploaded code is refused without Docker; the local sandbox is used only for demo projects

## Pending / next steps

- [ ] Verify the Docker runner on a machine with Docker running. It was implemented but could not be executed in the build environment (no Docker daemon); the local runner path is fully tested
- [ ] Verify GitHub PR creation against a real repository with a fine-grained token (the client is implemented; untested without credentials)
- [ ] Verify the cloud AI provider with a real API key (prompt and parsing tested with a faked SDK)
- [ ] Email provider for password reset and notifications
- [ ] Canary rollout / Argo CD delivery and the rented-expert workflow from the business plan
- [ ] Second independent verification test (different prompt/model), as the business plan recommends
- [ ] L3 slice twins (multi-service with throwaway Postgres)

## Update: business features, alerts, languages, hosting
- GST tax invoice PDFs (fpdf2), emailed after every payment and downloadable from Billing / repair jobs.
- Coupons (STUDENT20 seeded; admin create/limit/pause), one use per customer.
- Customer reviews after a paid fix, shown on the home page; admins can hide reviews.
- Live support chat (customer bubble, admin inbox, email + notification on reply) and optional WhatsApp button.
- Admin earnings charts: income by month, tier and plan; GST included; coupon discounts.
- Google sign-in (Google Identity Services, ID token verified server-side).
- SMS / WhatsApp alerts through Twilio when a fix is ready, needs review, fails or a patch is ready.
- Hindi / English switch; dashboard 3D card tilt, 3D buttons and header cubes; every page checked at 360-390 px.
- Hosting: Dockerfile honours $PORT, render.yaml blueprint, Postgres URL normalisation, Brevo HTTPS email for hosts that block SMTP,
  production start-up guard against the published demo admin password. Test suite passes on SQLite and PostgreSQL 16.
