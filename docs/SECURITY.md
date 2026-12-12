# Security

## Application security

| Area | Control |
|---|---|
| Authentication | JWT (HS256, 12 h expiry); bcrypt (cost 12) over a SHA-256 pre-hash; password strength rules; login, register and forgot-password rate limiting |
| Authorisation | Role-based (`customer`, `admin`). Every project, job, scan, attachment and file lookup checks ownership and returns **404** for other tenants' IDs. Only the owner can approve or reject |
| Input validation | Pydantic schemas, enumerated categories, severities and tiers, size limits on all text fields |
| Uploads | ZIP only, 25 MB. Zip-slip, absolute-path and drive-letter rejection; symlink rejection; zip-bomb checks (ratio, total size, file count, per-file size); secret files excluded. Attachments are verified by magic bytes (images) or UTF-8 (logs) and stored under random names |
| Secrets | `.env` is git-ignored; `.env.example` has no secrets; GitHub tokens are Fernet-encrypted at rest; dev `SECRET_KEY` is auto-generated per installation |
| Headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`; configurable CORS |
| Audit | `audit_logs` records logins and failures, uploads and rejections, twin create/destroy, approvals, PRs, scans, admin changes and detected prompt injections (`security_relevant` flag) |
| Integrity | Verification reports and twin deletion records are HMAC-SHA256 signed |

## Untrusted code

- Uploaded code is **never imported or executed** by the platform process. Analysis is text and AST parsing only; scanners are static.
- Execution happens only inside Error Twins. Uploaded projects require the Docker runner (see [ERROR_TWIN.md](ERROR_TWIN.md)).
- Twins never receive production credentials or databases; synthetic values are generated.
- Subprocesses are always started with argument lists (`shell=False`), so there is no command-injection surface from user input.

## AI agent safety (OWASP Agentic Top 10)

- Logs, descriptions and source code are sent to the AI engine inside `<untrusted_data>` tags. The system prompt forbids following instructions found there.
- A regex detector flags instruction-like content (overrides, `curl | sh`, exfiltration, `os.system`…). Findings are shown to the customer and audited.
- Independently of detection, the **fix guard** blocks dangerous code and protected files, so a manipulated model still cannot ship a malicious patch.
- The AI has no tools: it returns JSON suggestions only, with no shell and no network.

## Production checklist

- Set a strong `SECRET_KEY`, change the demo and admin passwords or set `SEED_DEMO_DATA=false`, restrict `CORS_ORIGINS`.
- Use PostgreSQL, Celery and Redis, and the Docker twin runner. Consider gVisor (`--runtime=runsc`) or Kata for stronger twin isolation.
- Put the API behind TLS. Mounting the Docker socket gives the API and worker root-equivalent access to the host, so run them on a dedicated host or VM.
- Configure an email provider for password resets (development shows the link in the UI).
