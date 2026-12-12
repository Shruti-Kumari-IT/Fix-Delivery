"""ShopKart API - a small Indian e-commerce service used as the Fix Delivery demo project.

It contains three intentionally seeded bugs:
  1. POST /cart/total applies a percentage discount incorrectly (wrong response).
  2. GET /users/{user_id}/orders queries a column that does not exist (database error).
  3. POST /checkout crashes when the mobile app sends "coupon": null (invalid input handling).
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import db, payments, pricing

app = FastAPI(title="ShopKart")


class CartItem(BaseModel):
    sku: str
    qty: int = 1


class CartRequest(BaseModel):
    items: list[CartItem]
    discount_percent: float = 0


class CheckoutRequest(BaseModel):
    user_id: int
    items: list[CartItem]
    coupon: str | None = None
    payment_method: str = "upi"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/products")
def products():
    return [{"sku": sku, **p} for sku, p in pricing.CATALOG.items()]


@app.post("/cart/total")
def cart_total(req: CartRequest):
    try:
        total = pricing.cart_total([i.model_dump() for i in req.items], req.discount_percent)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return {"total": total}


@app.post("/checkout")
def checkout(req: CheckoutRequest):
    items = [i.model_dump() for i in req.items]
    total = pricing.subtotal(items)
    total = pricing.apply_coupon(total, req.coupon)
    charge = payments.charge(total, req.payment_method)
    conn = db.connect()
    order_id = db.create_order(conn, req.user_id, total, req.payment_method)
    return {"order_id": order_id, "total": total, "payment_status": charge.get("status")}


@app.get("/orders/{order_id}")
def get_order(order_id: int):
    order = db.get_order(db.connect(), order_id)
    if not order:
        raise HTTPException(404, "order not found")
    return order


@app.get("/users/{user_id}/orders")
def order_history(user_id: int):
    return db.get_order_history(db.connect(), user_id)
