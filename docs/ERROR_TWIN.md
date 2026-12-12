# Error Twin workflow

An **Error Twin** is a temporary, isolated copy of the parts of a customer application that are needed to reproduce and fix one issue. Every repair or patch job gets its own twin, and every twin is destroyed when the job ends.

## Lifecycle (`app/services/twin/engine.py`)

| # | Step | Implementation |
|---|---|---|
| 1 | Create | `create_twin()` makes `storage/twins/<TW-id>/workspace` |
| 2 | Prepare | Copies only application files. Excluded: `.git`, virtualenvs, caches, symlinks, `.env*`, keys (`*.pem`, `id_rsa`…), credential files, `*.db`/`*.sqlite` |
| 3 | Install approved dependencies | Docker: `pip install --only-binary=:all: --target .deps`, wheels only, so no `setup.py` code runs. Only plain `name==version` requirements; URLs, VCS and local paths are dropped |
| 4 | Synthetic data | Environment variables found in the code (`os.environ.get("X")`) get synthetic values: `*_DATABASE_URL` → throwaway SQLite, `*KEY/TOKEN/SECRET/PASSWORD` → `twin-dummy-…`, `*_URL/_HOST` → `*.twin.invalid` |
| 5 | Mocked services | `_fd_twin/sitecustomize.py` loads automatically in every twin Python process and installs `fd_twin_mocks`: `requests` and `httpx` network transports return canned JSON (payments → `succeeded`), `smtplib.SMTP` becomes a fake, and every call is logged to `mock_calls.jsonl` |
| 6 | Reproduce | AI-written `test_fd_reproduction.py` must **fail** on the original code |
| 7 | Apply fix | `fix_guard.validate_and_apply()`. Changes are written inside the twin workspace only |
| 8 | Verify | Reproduction and regression suites rerun; results parsed from JUnit XML (`defusedxml`) |
| 9 | Proof | `VerificationReport`, HMAC-SHA256 signed over the results, files and diff |
| 10 | Destroy | Workspace deleted, containers removed, signed deletion record saved. A scheduler reaps any twin past `TWIN_TTL_MINUTES` |

## Isolation levels

| Runner | Used for | Controls |
|---|---|---|
| **DockerRunner** | All uploaded / GitHub projects (required) | `--network none` (network only for the wheel-install step), `--cpus`, `--memory` (no swap), `--pids-limit`, `--read-only` rootfs plus a small `/tmp` tmpfs, `--cap-drop ALL`, `no-new-privileges`, uid 10001, hard timeout, socket-level network guard. **The Docker socket is never mounted into a twin.** |
| **LocalRunner** | Bundled demo projects only (code the platform ships) | Scrubbed environment, private HOME/TMP, socket and DNS guard, POSIX rlimits (memory, CPU, file size), process group, timeout. **Not a security boundary.** |

`select_runner()` refuses to run uploaded code locally unless an operator explicitly sets `ALLOW_LOCAL_SANDBOX_FOR_UPLOADS=true` (not recommended).

## Fix safeguards (`fix_guard.py`)

- At most `MAX_FIX_FILES` (3) files and `MAX_FIX_CHANGED_LINES` (60) changed lines.
- Only existing files. No tests, `conftest.py`, CI, dependency manifests, Dockerfiles, AI-agent config (`AGENTS.md`, `.cursorrules`…) or twin infrastructure.
- Path traversal is rejected. Each search string must match exactly once.
- Blocked if newly introduced: `os.system`, `subprocess`, `eval/exec`, dynamic imports, deletions, sockets, `pickle`, `ctypes`, new URLs, `b64decode`, new network clients, `os.environ`.
- The result must parse (`ast.parse`, which never executes code).
- Reproduction tests are statically checked for the same dangerous constructs.

## When a twin cannot reproduce

The job becomes **NEEDS_INVESTIGATION**, the reason is recorded, and the customer is told what extra information would help (full trace, failing payload, steps). No fix is claimed.
