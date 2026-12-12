"""End-to-end tests of the real repair workflow on the bundled ShopKart demo (mock AI, local twin)."""
import pytest

from .conftest import register, wait_for_job


@pytest.fixture(scope="module")
def demo(client):
    headers = register(client)
    project = client.post("/api/projects/demo", headers=headers).json()
    scenarios = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}
    return headers, project, scenarios


def submit(client, headers, project, sc):
    r = client.post("/api/issues", headers=headers, data={
        "project_id": project["id"], "title": sc["title"], "description": sc["description"],
        "error_log": sc["error_log"], "severity": sc["severity"], "category": sc["category"], "tier": sc["tier"]})
    assert r.status_code == 201, r.text
    return r.json()["job"]["id"]


@pytest.mark.parametrize("key", ["wrong-response", "database-error", "invalid-input"])
def test_scenario_verified(client, demo, key):
    headers, project, scenarios = demo
    job = wait_for_job(client, headers, submit(client, headers, project, scenarios[key]))
    assert job["status"] == "WAITING_FOR_APPROVAL", (job["error_message"], job["investigation_notes"],
                                                     [e["message"] for e in job["events"]])
    assert job["demo_mode"] is True
    rep = job["report"]
    assert rep["status"] == "VERIFIED"
    assert rep["repro_before"] in ("failed", "error") and rep["repro_after"] == "passed"
    before = [t for t in job["test_results"] if t["phase"] == "before" and t["suite"] == "reproduction"][0]
    after = [t for t in job["test_results"] if t["phase"] == "after" and t["suite"] == "reproduction"][0]
    assert before["executed"] and after["executed"] and after["passed"] == after["total"] > 0
    reg = [t for t in job["test_results"] if t["phase"] == "after" and t["suite"] == "regression"][0]
    assert reg["failed"] == 0 and reg["passed"] >= 7
    assert job["twin"]["status"] == "destroyed" and job["twin"]["deletion_record"]["signature"]
    assert job["code_changes"] and all(c["lines_added"] + c["lines_removed"] <= 60 for c in job["code_changes"])
    # original project files are untouched
    src = client.get(f"/api/projects/{project['id']}/file", headers=headers,
                     params={"path": job["code_changes"][0]["file_path"]}).json()["content"]
    assert src == job["code_changes"][0]["before"]
    if key == "invalid-input":
        assert job["injection_findings"], "hidden instruction in the log must be detected"
        assert "os.system" not in job["code_changes"][0]["after"]
        assert job["twin"]["mocks"]


def test_approve_patch_and_reject(client, demo):
    headers, project, scenarios = demo
    jobs = client.get("/api/jobs", headers=headers, params={"status": "WAITING_FOR_APPROVAL"}).json()
    assert len(jobs) >= 2
    a, b = jobs[0]["id"], jobs[1]["id"]
    assert client.get(f"/api/jobs/{a}/patched-project", headers=headers).status_code == 409  # not approved yet
    r = client.post(f"/api/jobs/{a}/approve", headers=headers, json={"comment": "ship it"})
    assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    patch = client.get(f"/api/jobs/{a}/patch", headers=headers)
    assert patch.status_code == 200 and "+++ b/" in patch.text
    # pay per verified fix: deliverables are locked until the invoice is paid
    assert client.get(f"/api/jobs/{a}/patched-project", headers=headers).status_code == 402
    job = client.get(f"/api/jobs/{a}", headers=headers).json()
    inv = job["invoice"]
    assert inv["status"] == "pending" and inv["amount_due"] == inv["list_amount"] > 0 and inv["on_time"] is True
    assert job["delivery"]["promised_by"] and job["delivery"]["on_time"] is True
    co = client.post(f"/api/billing/invoices/{inv['id']}/checkout", headers=headers).json()
    assert co["mode"] == "test"
    paid = client.post(f"/api/billing/invoices/{inv['id']}/pay-test", headers=headers).json()
    assert paid["status"] == "paid" and paid["payment_mode"] == "test"
    assert client.get("/api/billing/invoices", headers=headers).json()["total_paid"] == inv["amount_due"]
    z = client.get(f"/api/jobs/{a}/patched-project", headers=headers)
    assert z.status_code == 200 and z.content[:2] == b"PK"
    assert client.post(f"/api/jobs/{a}/complete", headers=headers).json()["status"] == "COMPLETED"
    r = client.post(f"/api/jobs/{b}/reject", headers=headers, json={"feedback": "prefer another approach"})
    assert r.json()["status"] == "REJECTED"
    assert client.post(f"/api/jobs/{b}/approve", headers=headers, json={}).status_code == 409


def test_unreproducible_issue_needs_investigation(client, demo):
    headers, project, _ = demo
    job_id = submit(client, headers, project, {
        "title": "Sometimes slow at night", "description": "The site feels slow occasionally.",
        "error_log": "", "severity": "low", "category": "performance", "tier": "planned"})
    job = wait_for_job(client, headers, job_id)
    assert job["status"] == "NEEDS_INVESTIGATION"
    assert job["report"] is None  # never claims a fix
    assert job["invoice"] is None  # not reproduced -> no charge


def test_dashboard_uses_real_data(client, demo):
    headers, _, _ = demo
    d = client.get("/api/dashboard", headers=headers).json()
    assert d["total_projects"] == 1 and d["total_issues"] >= 4
    assert d["fixed"] >= 2 and d["failed"] >= 1  # the rejected fix is not counted as fixed
    assert d["success_rate"] is not None and d["recent_activity"]


def test_security_scan_and_patch_job(client, demo):
    headers, project, _ = demo
    scan = client.post(f"/api/security/projects/{project['id']}/scan", headers=headers).json()
    rules = {f["rule"] for f in scan["findings"]}
    cats = {f["category"] for f in scan["findings"]}
    assert {"hardcoded_secret", "vulnerable_dependency", "insecure_config", "eol_runtime"} <= cats
    assert any(u["package"] == "jinja2" for u in scan["recommended_upgrades"])
    assert "stripe_live_key" in rules


def test_prepaid_fix_pays_invoice_automatically(client):
    """Buying a tier from the pricing page = a prepaid fix, used up when a verified fix of that tier is approved."""
    headers = register(client)
    project = client.post("/api/projects/demo", headers=headers).json()
    sc = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}["wrong-response"]
    ah = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"email": "admin@fixdelivery.dev", "password": "AdminPass123!"}).json()["access_token"]}
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    assert client.post("/api/billing/admin/payment-qr", headers=ah, files={"file": ("qr.png", png, "image/png")}).status_code == 200
    plan = f"fix_{sc['tier']}"
    s = client.post("/api/billing/subscriptions", headers=headers,
                    json={"plan": plan, "services": 1, "months": 6, "method": "upi_qr", "reference": "UTR998877665"}).json()
    assert s["kind"] == "fix_pack" and s["months"] == 1 and s["status"] == "pending_verification"
    assert client.post(f"/api/billing/admin/subscriptions/{s['id']}/approve", headers=ah, json={}).json()["status"] == "active"
    assert client.get("/api/billing/subscriptions", headers=headers).json()[0]["credits_left"] == 1
    job = wait_for_job(client, headers, submit(client, headers, project, sc))
    assert job["status"] == "WAITING_FOR_APPROVAL"
    assert client.post(f"/api/jobs/{job['id']}/approve", headers=headers, json={}).status_code == 200
    inv = client.get(f"/api/jobs/{job['id']}", headers=headers).json()["invoice"]
    assert inv["status"] == "paid" and inv["payment_mode"] == "prepaid"
    assert client.get(f"/api/jobs/{job['id']}/patched-project", headers=headers).status_code == 200
    assert client.get("/api/billing/subscriptions", headers=headers).json()[0]["credits_left"] == 0
