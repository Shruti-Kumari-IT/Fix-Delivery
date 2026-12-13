"""LibraryDesk: a small library API for books, members and late fees."""
from fastapi import FastAPI, HTTPException

from .fees import late_fee

app = FastAPI(title="LibraryDesk")

BOOKS = {
    1: {"title": "Wings of Fire", "author": "A. P. J. Abdul Kalam", "copies": 3},
    2: {"title": "Godan", "author": "Munshi Premchand", "copies": 1},
}
MEMBERS = {
    1: {"name": "Riya", "borrowed": [1], "days_late": {1: 5}},
}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/books/{book_id}")
def get_book(book_id: int):
    if book_id not in BOOKS:
        raise HTTPException(404, "Book not found")
    return BOOKS[book_id]


@app.get("/members/{member_id}/summary")
def member_summary(member_id: int):
    """Books borrowed by a member and the fee they owe."""
    member = MEMBERS.get(member_id)
    total = sum(late_fee(days) for days in member["days_late"].values())
    return {"name": member["name"], "borrowed": len(member["borrowed"]), "fee_due": total}
