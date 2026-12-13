from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_get_item():
    assert client.get("/items/1").json()["name"] == "Notebook"


def test_missing_item_is_404():
    assert client.get("/items/55").status_code == 404


def test_sell_through():
    assert client.get("/items/7/sell-through").json() == {"item": "Pen", "rate": 0.75}
