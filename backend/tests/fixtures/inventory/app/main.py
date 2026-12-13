"""Inventory API: stock levels and sales figures for the shop dashboard."""
from fastapi import FastAPI, HTTPException

app = FastAPI(title="Inventory")

STOCK = {
    0: {"name": "Gift card", "qty": 0, "sold": 0},
    1: {"name": "Notebook", "qty": 40, "sold": 10},
    7: {"name": "Pen", "qty": 120, "sold": 90},
}


@app.get("/items/{item_id}")
def get_item(item_id: int):
    if item_id not in STOCK:
        raise HTTPException(404, "Item not found")
    return STOCK[item_id]


@app.get("/items/{item_id}/sell-through")
def sell_through(item_id: int):
    """Share of stock sold, shown on the dashboard as a percentage."""
    item = STOCK.get(item_id)
    if item is None:
        raise HTTPException(404, "Item not found")
    rate = item["sold"] / item["qty"]
    return {"item": item["name"], "rate": round(rate, 3)}
