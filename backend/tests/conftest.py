import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

os.environ["FD_IGNORE_DOTENV"] = "1"  # never use real SMTP / Razorpay / UPI settings in tests
_tmp = tempfile.mkdtemp(prefix="fd-test-")
# FD_TEST_DATABASE_URL lets the suite run against Postgres (as used when hosted online)
os.environ["DATABASE_URL"] = os.environ.get("FD_TEST_DATABASE_URL") or f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(Path(_tmp, "storage"))
os.environ["AI_PROVIDER"] = "mock"
os.environ["TWIN_RUNNER"] = "local"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["SECRET_KEY"] = "test-secret-key-for-fix-delivery-tests-only-0123456789"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["REQUIRE_EMAIL_VERIFICATION"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def register(client, email=None, password="Passw0rd!x"):
    email = email or f"user{time.time_ns()}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": password, "full_name": "Test"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def wait_for_job(client, headers, job_id, timeout=180):
    terminal = {"WAITING_FOR_APPROVAL", "FAILED", "NEEDS_INVESTIGATION", "COMPLETED", "REJECTED"}
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = client.get(f"/api/jobs/{job_id}", headers=headers).json()
        if j["status"] in terminal:
            return j
        time.sleep(0.5)
    raise AssertionError(f"job {job_id} did not finish: {j['status']}")
