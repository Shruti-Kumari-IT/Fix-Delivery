"""Order confirmation emails. External service (SMTP): mocked inside Error Twins."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage

from jinja2 import Template

RECEIPT = Template("Namaste {{ name }}, your ShopKart order #{{ order_id }} of Rs {{ '%.2f'|format(total) }} is confirmed.")


def send_receipt(to: str, name: str, order_id: int, total: float) -> str:
    body = RECEIPT.render(name=name, order_id=order_id, total=total)
    msg = EmailMessage()
    msg["From"] = "orders@shopkart.example.in"
    msg["To"] = to
    msg["Subject"] = f"Order #{order_id} confirmed"
    msg.set_content(body)
    with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.shopkart.example.in"), 587, timeout=10) as smtp:
        smtp.send_message(msg)
    return body
