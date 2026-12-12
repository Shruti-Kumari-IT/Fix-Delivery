# Testing

```bash
cd backend
../.venv/bin/python -m pytest -q          # Windows: ..\.venv\Scripts\python -m pytest -q
cd ../frontend && npm run typecheck && npm run build
```

The backend suite (22 tests, about 20 s) uses a temporary SQLite database, the mock AI provider and the local twin runner. **No test mocks the pipeline**: twins are really created, pytest really runs inside them, fixes are really applied, and twins are really destroyed.

| File | Covers |
|---|---|
| `tests/test_workflow.py` | All three ShopKart scenarios end to end to `WAITING_FOR_APPROVAL` with a `VERIFIED` report (repro fails before and passes after; 7/7 regression); original source untouched; injection detected; approve → patch → patched ZIP → complete; reject; approve-after-reject refused; unreproducible issue → `NEEDS_INVESTIGATION` without a report; dashboard computed from data; security scan findings |
| `tests/test_patch_and_security.py` | Nightly patch job: installs `jinja2==3.1.2` in a twin, version test fails, upgrades to 3.1.6, test passes (skipped if PyPI is unreachable). Fix guard rejects 8 malicious or oversized edits. Zip-slip and secret exclusion. Network blocked and services mocked inside a twin, `.env` not copied, workspace deleted. Uploaded code refused without Docker. Injection detector |
| `tests/test_auth_access.py` | Register/login/me, weak passwords, protected routes, tenant isolation (404 across users), admin RBAC, forgot/reset password, ZIP upload with framework detection |
| `tests/test_llm_provider.py` | cloud AI provider with a faked SDK: untrusted-data wrapping, system prompt rules, JSON parsing, malformed output rejected |

## Last recorded results

```
backend:  22 passed in 19.23s
frontend: tsc --noEmit OK; vite build OK
browser (Playwright, Chromium 1440×900 and 390×844): landing, login, demo project, scenario submission,
live tracker through all stages, review/approve, dashboard, security page; 0 console errors
```

## Manual end-to-end check

Follow "Demonstrating the complete repair workflow" in the README for each scenario, then check **Admin → Error Twins**: every twin should show `destroyed` with a deletion timestamp.
