# ShopKart (Fix Delivery demo project)

A small FastAPI shop (catalog, cart, checkout) with UPI payments through an external gateway,
SQLite orders and email receipts. It ships with three intentionally seeded bugs used to
demonstrate the Fix Delivery repair workflow:

| # | Scenario | Symptom |
|---|----------|---------|
| 1 | API returns an incorrect response | `POST /cart/total` with a 10% discount on a Rs 2000 cart returns 1990 instead of 1800 |
| 2 | Database error | `GET /users/{id}/orders` raises `sqlite3.OperationalError: no such column: created` |
| 3 | Crash on invalid input | `POST /checkout` with `"coupon": null` raises `TypeError: object of type 'NoneType' has no len()` |

It also pins two dependencies with published advisories (`jinja2==3.1.2`, `requests==2.31.0`)
and contains a fake hardcoded API key, so security scans and the nightly patch service have
real findings to report.
