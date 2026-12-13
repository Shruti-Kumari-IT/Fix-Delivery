from fastapi.testclient import TestClient

from app.main import app, order_total
from app.menu import discount_percent

client = TestClient(app)


def test_menu():
    assert client.get("/menu").json()["1"]["name"] == "Masala Dosa"


def test_student_big_order_gets_discount():
    assert discount_percent(True, 150) == 10


def test_student_small_order_has_no_discount():
    assert discount_percent(True, 60) == 0


def test_non_student_never_gets_discount():
    assert discount_percent(False, 500) == 0


def test_order_total_with_discount():
    assert client.get("/orders/1").json()["total"] == 135


def test_split_bill():
    assert client.get("/orders/1/split/3").json() == {"each": 45}


def test_unknown_order_is_404():
    assert client.get("/orders/42").status_code == 404
