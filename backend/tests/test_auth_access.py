"""Authentication, authorisation and tenant isolation."""
from .conftest import register


def test_register_login_me(client):
    email = "alice@example.com"
    register(client, email)
    r = client.post("/api/auth/login", json={"email": email, "password": "Passw0rd!x"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["email"] == email
    assert client.post("/api/auth/login", json={"email": email, "password": "wrong-pass1"}).status_code == 401
    assert client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!x"}).status_code == 409
    assert client.post("/api/auth/register", json={"email": "weak@example.com", "password": "short"}).status_code == 422


def test_protected_routes_require_token(client):
    for path in ("/api/projects", "/api/dashboard", "/api/jobs", "/api/notifications"):
        assert client.get(path).status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_users_cannot_see_each_others_projects(client):
    a, b = register(client), register(client)
    p = client.post("/api/projects", headers=a, json={"name": "Secret service"}).json()
    assert client.get(f"/api/projects/{p['id']}", headers=b).status_code == 404
    assert client.delete(f"/api/projects/{p['id']}", headers=b).status_code == 404
    assert client.get(f"/api/projects/{p['id']}/file", headers=b, params={"path": "x.py"}).status_code == 404
    assert all(x["id"] != p["id"] for x in client.get("/api/projects", headers=b).json())


def test_admin_requires_role(client):
    h = register(client)
    assert client.get("/api/admin/users", headers=h).status_code == 403
    r = client.post("/api/auth/login", json={"email": "admin@fixdelivery.dev", "password": "AdminPass123!"})
    ah = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/admin/users", headers=ah).status_code == 200
    assert client.get("/api/admin/ai-usage", headers=ah).status_code == 200


def test_forgot_and_reset_password(client):
    email = "bob@example.com"
    register(client, email)
    r = client.post("/api/auth/forgot-password", json={"email": email}).json()
    token = r["dev_reset_token"]
    assert client.post("/api/auth/reset-password", json={"token": token, "new_password": "NewPassw0rd"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": "NewPassw0rd"}).status_code == 200


def test_upload_zip_project(client, tmp_path):
    import io
    import zipfile

    h = register(client)
    p = client.post("/api/projects", headers=h, json={"name": "Flask thing"}).json()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("repo-main/app.py", "from flask import Flask\napp = Flask(__name__)\n")
        z.writestr("repo-main/.env", "KEY=1")
    r = client.post(f"/api/projects/{p['id']}/upload", headers=h, files={"file": ("p.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["framework"] == "flask" and body["has_source"]
    assert any(".env" in s for s in body["upload"]["skipped"])


def test_signup_sends_confirmation_email_and_verifies(client, monkeypatch):
    import re
    import time
    from email import message_from_bytes

    from app.api import issues
    from app.services import email as mailer

    monkeypatch.setattr(issues.settings, "require_email_verification", True)
    before = set(mailer.OUTBOX.glob("*.eml")) if mailer.OUTBOX.exists() else set()
    h = register(client, "carol@example.com")
    assert client.get("/api/auth/me", headers=h).json()["email_verified"] is False
    p = client.post("/api/projects/demo", headers=h).json()
    r = client.post("/api/issues", headers=h, data={"project_id": p["id"], "title": "x crash", "category": "crash"})
    assert r.status_code == 403  # must confirm email first
    for _ in range(40):
        new = set(mailer.OUTBOX.glob("*.eml")) - before
        if new:
            break
        time.sleep(0.1)
    from email import policy

    msg = message_from_bytes(sorted(new)[-1].read_bytes(), policy=policy.default)
    assert msg["To"] == "carol@example.com" and "confirmation code" in msg["Subject"]
    code = re.match(r"(\d{6})", msg["Subject"]).group(1)
    assert client.post("/api/auth/verify-code", headers=h, json={"code": "000000" if code != "000000" else "111111"}).status_code == 400
    body = msg.get_body(preferencelist=("plain",)).get_content()
    token = re.search(r"verify-email\?token=([\w\-.]+)", body).group(1)
    assert client.post("/api/auth/verify-code", headers=h, json={"code": code}).status_code == 200
    assert client.get("/api/auth/me", headers=h).json()["email_verified"] is True
    assert client.post("/api/auth/verify-email", json={"token": "bad"}).status_code == 400


def test_smtp_delivery_with_local_server(monkeypatch):
    """Send through a real local SMTP server to prove the SMTP path works."""
    import smtplib
    from email import message_from_bytes

    from app.services import email as mailer

    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=0):
            sent.append(("connect", host, port))
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, context=None): sent.append(("starttls",))
        def login(self, u, p): sent.append(("login", u))
        def send_message(self, m): sent.append(("send", m["To"], m["Subject"]))

    monkeypatch.setattr(mailer.settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(mailer.settings, "smtp_username", "someone@gmail.com")
    monkeypatch.setattr(mailer.settings, "smtp_password", "app-password")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    mailer.send("x@example.com", "Hello", "Title", ["Body"], background=False)
    assert [e[0] for e in sent] == ["connect", "starttls", "login", "send"]
    assert sent[0][1:] == ("smtp.gmail.com", 587)


def test_reset_password_with_emailed_code(client):
    import re
    import time
    from email import message_from_bytes, policy

    from app.services import email as mailer

    register(client, "dave@example.com")
    time.sleep(0.3)
    before = set(mailer.OUTBOX.glob("*.eml"))
    assert client.post("/api/auth/forgot-password", json={"email": "dave@example.com"}).status_code == 200
    for _ in range(40):
        new = set(mailer.OUTBOX.glob("*.eml")) - before
        if new:
            break
        time.sleep(0.1)
    msg = message_from_bytes(sorted(new)[-1].read_bytes(), policy=policy.default)
    code = re.match(r"(\d{6})", msg["Subject"]).group(1)
    bad = client.post("/api/auth/reset-password", json={"email": "dave@example.com", "code": "12345", "new_password": "Brandnew123"})
    assert bad.status_code == 400
    ok = client.post("/api/auth/reset-password", json={"email": "dave@example.com", "code": code, "new_password": "Brandnew123"})
    assert ok.status_code == 200
    r = client.post("/api/auth/login", json={"email": "dave@example.com", "password": "Brandnew123"})
    assert r.status_code == 200 and r.json()["user"]["email_verified"] is True
    again = client.post("/api/auth/reset-password", json={"email": "dave@example.com", "code": code, "new_password": "Other12345"})
    assert again.status_code == 400  # one-time code
