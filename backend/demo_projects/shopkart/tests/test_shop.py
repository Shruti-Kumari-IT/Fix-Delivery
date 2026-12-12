"""Existing regression tests for ShopKart (these pass on the buggy code: the bugs are untested paths)."""
from app import db, pricing


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_products_listed(client):
    skus = {p["sku"] for p in client.get("/products").json()}
    assert {"TEA-500", "RICE-5K"} <= skus


def test_subtotal():
    assert pricing.subtotal([{"sku": "TEA-500", "qty": 2}]) == 900.0


def test_cart_total_without_discount(client):
    r = client.post("/cart/total", json={"items": [{"sku": "GHEE-1L", "qty": 1}]})
    assert r.status_code == 200
    assert r.json()["total"] == 650.0


def test_known_coupon_applied():
    assert pricing.apply_coupon(1000.0, "diwali20") == 800.0


def test_create_and_fetch_order():
    conn = db.connect()
    oid = db.create_order(conn, user_id=7, total=499.0)
    assert db.get_order(conn, oid)["total"] == 499.0


def test_checkout_with_coupon(client):
    r = client.post(
        "/checkout",
        json={"user_id": 1, "items": [{"sku": "RICE-5K", "qty": 1}], "coupon": "WELCOME10"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 809.1
    assert body["payment_status"] == "succeeded"
