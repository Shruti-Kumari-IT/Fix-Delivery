"""Coupons, GST PDF receipts, reviews, live support chat, admin earnings and Google sign-in."""
import time
from types import SimpleNamespace

from .conftest import register, wait_for_job


def admin_headers(client):
    tok = client.post("/api/auth/login", json={"email": "admin@fixdelivery.dev", "password": "AdminPass123!"}).json()["access_token"]
    return {"Authorization": "Bearer " + tok}


def approved_job(client, headers):
    project = client.post("/api/projects/demo", headers=headers).json()
    sc = {s["key"]: s for s in client.get("/api/demo/scenarios").json()}["database-error"]
    r = client.post("/api/issues", headers=headers, data={
        "project_id": project["id"], "title": sc["title"], "description": sc["description"], "error_log": sc["error_log"],
        "severity": sc["severity"], "category": sc["category"], "tier": "planned"})
    job = wait_for_job(client, headers, r.json()["job"]["id"])
    assert job["status"] == "WAITING_FOR_APPROVAL"
    assert client.post(f"/api/jobs/{job['id']}/approve", headers=headers, json={}).status_code == 200
    return client.get(f"/api/jobs/{job['id']}", headers=headers).json()


def test_coupon_pdf_review_and_earnings(client):
    h, ah = register(client), admin_headers(client)
    job = approved_job(client, h)
    inv = job["invoice"]
    assert inv["status"] == "pending" and inv["amount_due"] == 2000
    # seeded student coupon: validate, apply, cannot reuse
    v = client.post("/api/billing/coupons/validate", headers=h, json={"code": "student20", "target": "fixes", "amount": 2000}).json()
    assert v["discount"] == 400 and v["final"] == 1600
    assert client.post("/api/billing/coupons/validate", headers=h, json={"code": "NOPE", "target": "fixes", "amount": 1}).status_code == 400
    inv = client.post(f"/api/billing/invoices/{inv['id']}/coupon", headers=h, json={"code": "STUDENT20"}).json()
    assert inv["amount_due"] == 1600 and inv["coupon_code"] == "STUDENT20" and inv["coupon_discount"] == 400
    assert client.post(f"/api/billing/invoices/{inv['id']}/coupon", headers=h, json={"code": "STUDENT20"}).status_code == 409
    # review not allowed before payment
    assert client.post(f"/api/jobs/{job['id']}/review", headers=h, json={"rating": 5}).status_code == 409
    paid = client.post(f"/api/billing/invoices/{inv['id']}/pay-test", headers=h).json()
    assert paid["status"] == "paid"
    pdf = client.get(f"/api/billing/invoices/{inv['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and pdf.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/billing/invoices/{inv['id']}/pdf", headers=register(client)).status_code == 404
    # review after payment, shown publicly, admin can hide it
    assert client.get(f"/api/jobs/{job['id']}/review", headers=h).json()["eligible"] is True
    r = client.post(f"/api/jobs/{job['id']}/review", headers=h, json={"rating": 5, "comment": "Fast and proven fix"}).json()
    assert r["rating"] == 5
    pub = client.get("/api/reviews/public").json()
    assert pub["count"] >= 1 and any(x["comment"] == "Fast and proven fix" for x in pub["reviews"])
    assert all(x["job_id"] is None for x in pub["reviews"])  # no internal ids leak publicly
    rid = [x for x in client.get("/api/admin/reviews", headers=ah).json() if x["comment"] == "Fast and proven fix"][0]["id"]
    assert client.post(f"/api/admin/reviews/{rid}/toggle", headers=ah).json()["hidden"] is True
    assert not any(x["comment"] == "Fast and proven fix" for x in client.get("/api/reviews/public").json()["reviews"])
    # admin coupons + earnings
    c = client.post("/api/billing/admin/coupons", headers=ah, json={"code": "full100", "percent_off": 100, "applies_to": "subscriptions"})
    assert c.status_code == 201 and c.json()["code"] == "FULL100"
    assert client.post("/api/billing/admin/coupons", headers=h, json={"code": "HACK", "percent_off": 100}).status_code == 403
    s = client.post("/api/billing/subscriptions", headers=h, json={"plan": "patch_guard", "method": "upi_qr", "coupon": "FULL100"}).json()
    assert s["status"] == "active" and s["amount"] == 0 and s["method"] == "coupon"
    sp = client.get(f"/api/billing/subscriptions/{s['id']}/pdf", headers=h)
    assert sp.status_code == 200 and sp.content[:5] == b"%PDF-"
    e = client.get("/api/billing/admin/earnings", headers=ah).json()
    assert len(e["by_month"]) == 12 and e["test_payments"] >= 1600 and e["coupon_discounts"] >= 400 + 12000
    assert {t["tier"] for t in e["by_tier"]} == {"express", "standard", "planned"}
    assert client.get("/api/billing/admin/earnings", headers=h).status_code == 403


def test_support_chat_roundtrip(client):
    h, ah = register(client), admin_headers(client)
    assert client.post("/api/support/messages", headers=h, json={"body": "Hi, how long does Express take?"}).status_code == 201
    threads = client.get("/api/admin/support/threads", headers=ah).json()
    me = client.get("/api/auth/me", headers=h).json()
    t = [x for x in threads if x["user_id"] == me["id"]][0]
    assert t["unread"] == 1
    assert client.get(f"/api/admin/support/threads/{me['id']}", headers=ah).json()[0]["sender"] == "customer"
    assert client.post(f"/api/admin/support/threads/{me['id']}", headers=ah, json={"body": "4 hours after reproduction."}).status_code == 201
    assert client.get("/api/support/unread", headers=h).json()["unread"] == 1
    msgs = client.get("/api/support/messages", headers=h).json()["messages"]
    assert [m["sender"] for m in msgs] == ["customer", "bot", "admin"]
    assert client.get("/api/support/unread", headers=h).json()["unread"] == 0
    assert client.get("/api/admin/support/threads", headers=h).status_code == 403
    assert client.post("/api/support/messages", headers=h, json={"body": ""}).status_code == 422


def test_google_sign_in(client, monkeypatch):
    import httpx

    from app.api import auth as auth_api

    assert client.post("/api/auth/google", json={"credential": "x" * 40}).status_code == 400  # not configured
    monkeypatch.setattr(auth_api.settings, "google_client_id", "cid.apps.googleusercontent.com")
    email = f"g{time.time_ns()}@gmail.com"
    good = {"aud": "cid.apps.googleusercontent.com", "iss": "https://accounts.google.com", "exp": str(int(time.time()) + 600),
            "email": email, "email_verified": "true", "name": "Google User"}
    replies = {"good": (200, good), "wrongaud": (200, good | {"aud": "other"}), "bad": (400, {"error": "invalid_token"})}

    def fake_get(url, params=None, timeout=None):
        code, body = next(v for k, v in replies.items() if params["id_token"].startswith(k))
        return SimpleNamespace(status_code=code, json=lambda: body)

    monkeypatch.setattr(httpx, "get", fake_get)
    r = client.post("/api/auth/google", json={"credential": "good" + "x" * 40})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["created"] is True and d["user"]["email"] == email and d["user"]["email_verified"] is True
    assert client.post("/api/auth/google", json={"credential": "good" + "x" * 40}).json()["created"] is False
    assert client.post("/api/auth/google", json={"credential": "wrongaud" + "x" * 40}).status_code == 401
    assert client.post("/api/auth/google", json={"credential": "bad" + "x" * 40}).status_code == 401
    info = client.get("/api/system/info").json()
    assert info["google_client_id"] == "cid.apps.googleusercontent.com"


def test_phone_alerts(client, monkeypatch):
    from app.services import messaging

    h = register(client)
    assert client.patch("/api/auth/me", headers=h, json={"full_name": "A", "company": "", "notify_sms": True}).status_code == 422  # no phone
    assert client.patch("/api/auth/me", headers=h, json={"full_name": "A", "company": "", "phone": "12345"}).status_code == 422
    u = client.patch("/api/auth/me", headers=h, json={"full_name": "A", "company": "", "phone": "98765 43210",
                                                     "notify_sms": True, "notify_whatsapp": True}).json()
    assert u["phone"] == "+919876543210" and u["notify_sms"] and u["notify_whatsapp"]
    # profile save without phone fields keeps them
    assert client.patch("/api/auth/me", headers=h, json={"full_name": "B", "company": ""}).json()["phone"] == "+919876543210"
    # not configured -> saved to the outbox log
    assert client.post("/api/auth/test-message", headers=h).json() == {"sms": "saved", "whatsapp": "saved"}
    assert "+919876543210" in messaging.LOG_FILE.read_text()
    # configured -> Twilio REST call with whatsapp: prefixes
    sent = []
    monkeypatch.setattr(messaging.settings, "twilio_account_sid", "AC123")
    monkeypatch.setattr(messaging.settings, "twilio_auth_token", "tok")
    monkeypatch.setattr(messaging.settings, "twilio_sms_from", "+15550001111")

    class R:
        status_code = 201

        def json(self):
            return {}

    def fake_post(url, data=None, auth=None, timeout=None):
        sent.append((url, data))
        return R()

    monkeypatch.setattr(messaging.httpx, "post", fake_post)
    assert client.post("/api/auth/test-message", headers=h).json() == {"sms": "sent", "whatsapp": "sent"}
    assert sent[0][1]["To"] == "+919876543210" and sent[1][1]["To"] == "whatsapp:+919876543210"
    assert sent[1][1]["From"] == "whatsapp:+14155238886" and "/Accounts/AC123/" in sent[0][0]
    assert client.get("/api/system/info").json()["messaging"] == {"sms": True, "whatsapp": True, "whatsapp_free": True}


def test_brevo_https_email(monkeypatch):
    import base64

    from app.services import email as mailer

    sent = []

    class R:
        status_code = 201
        text = "{}"

    monkeypatch.setattr(mailer.settings, "brevo_api_key", "xkeysib-test")
    monkeypatch.setattr("httpx.post", lambda url, json=None, headers=None, timeout=None: sent.append((url, json, headers)) or R())
    mailer.send("cust@example.com", "Receipt", "Thanks", ["Paid"], background=False, attachments=[("r.pdf", b"%PDF-1", "application/pdf")])
    url, body, headers = sent[0]
    assert url.endswith("/v3/smtp/email") and headers["api-key"] == "xkeysib-test"
    assert body["to"] == [{"email": "cust@example.com"}] and "Paid" in body["htmlContent"]
    assert base64.b64decode(body["attachment"][0]["content"]) == b"%PDF-1"
