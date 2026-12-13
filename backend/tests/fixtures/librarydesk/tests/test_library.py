from fastapi.testclient import TestClient

from app.fees import late_fee
from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_get_book():
    assert client.get("/books/1").json()["title"] == "Wings of Fire"


def test_unknown_book_is_404():
    assert client.get("/books/99").status_code == 404


def test_no_fee_inside_grace_period():
    assert late_fee(0) == 0
    assert late_fee(3) == 0


def test_fee_after_grace_period():
    assert late_fee(5) == 10


def test_member_summary():
    assert client.get("/members/1/summary").json() == {"name": "Riya", "borrowed": 1, "fee_due": 10}
