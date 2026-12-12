"""Client for the external payment gateway (UPI / cards). External service: mocked inside Error Twins."""
from __future__ import annotations

import os

import requests

from .config import PAYMENT_API_KEY

GATEWAY_URL = os.environ.get("PAYMENT_GATEWAY_URL", "https://api.payments.example.in")


def charge(amount: float, method: str = "upi") -> dict:
    resp = requests.post(
        f"{GATEWAY_URL}/v1/charges",
        json={"amount": amount, "currency": "INR", "method": method},
        headers={"Authorization": f"Bearer {os.environ.get('PAYMENT_API_KEY', PAYMENT_API_KEY)}"},
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()
