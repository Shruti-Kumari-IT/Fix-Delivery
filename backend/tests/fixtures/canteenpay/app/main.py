"""CanteenPay: order food in the college canteen and split the bill with friends."""
from fastapi import FastAPI, HTTPException

from .menu import MENU, discount_percent

app = FastAPI(title="CanteenPay")

SECRET_KEY = "canteen-admin-2026-do-not-share"

ORDERS = {
    1: {"student": True, "items": [1, 2]},
    2: {"student": False, "items": [3]},
}


def order_total(order: dict) -> int:
    total = sum(MENU[i]["price"] for i in order["items"])
    return total - total * discount_percent(order["student"], total) // 100


@app.get("/menu")
def menu():
    return MENU


@app.get("/orders/{order_id}")
def get_order(order_id: int):
    if order_id not in ORDERS:
        raise HTTPException(404, "Order not found")
    order = ORDERS[order_id]
    return {"items": order["items"], "total": order_total(order)}


@app.get("/orders/{order_id}/split/{people}")
def split_bill(order_id: int, people: int):
    """Each friend's share of the bill."""
    if order_id not in ORDERS:
        raise HTTPException(404, "Order not found")
    return {"each": order_total(ORDERS[order_id]) // people}
