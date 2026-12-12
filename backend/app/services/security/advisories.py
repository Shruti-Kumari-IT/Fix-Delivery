"""Built-in offline advisory snapshot used when pip-audit / OSV are unavailable.

This is a small curated subset of well-known PyPI advisories, so scans work without network access.
It is NOT exhaustive: install pip-audit (and allow network) for live OSV / PyPA advisory data.
Each entry: package -> list of (advisory id, fixed_in version, severity, summary).
"""
from __future__ import annotations

SNAPSHOT_DATE = "2026-06"

ADVISORIES: dict[str, list[tuple[str, str, str, str]]] = {
    "jinja2": [
        ("CVE-2024-22195", "3.1.3", "medium", "XSS via xmlattr filter keys containing spaces"),
        ("CVE-2024-34064", "3.1.4", "medium", "xmlattr filter accepts keys with non-attribute characters"),
        ("CVE-2024-56326", "3.1.5", "high", "Sandbox breakout through indirect str.format reference"),
        ("CVE-2025-27516", "3.1.6", "high", "Sandbox breakout through the |attr filter"),
    ],
    "requests": [
        ("CVE-2023-32681", "2.31.0", "medium", "Proxy-Authorization header leaked on redirects"),
        ("CVE-2024-35195", "2.32.0", "medium", "verify=False persists across a Session for the same host"),
        ("CVE-2024-47081", "2.32.4", "medium", ".netrc credentials leaked to third parties via crafted URLs"),
    ],
    "urllib3": [
        ("CVE-2023-43804", "1.26.17", "high", "Cookie header not stripped on cross-origin redirects"),
        ("CVE-2023-45803", "1.26.18", "medium", "Request body not removed on 303 redirects"),
        ("CVE-2024-37891", "1.26.19", "medium", "Proxy-Authorization header kept on cross-origin redirects"),
    ],
    "flask": [("CVE-2023-30861", "2.3.2", "high", "Session cookie may be cached and shared by proxies")],
    "werkzeug": [
        ("CVE-2023-25577", "2.2.3", "high", "Unlimited multipart form parts allow denial of service"),
        ("CVE-2024-34069", "3.0.3", "high", "Debugger PIN bypass may allow remote code execution"),
        ("CVE-2024-49767", "3.0.6", "medium", "Resource exhaustion parsing multipart/form-data"),
    ],
    "pyyaml": [("CVE-2020-14343", "5.4", "critical", "Arbitrary code execution via full_load / FullLoader")],
    "cryptography": [("CVE-2023-50782", "42.0.0", "high", "Bleichenbacher timing oracle in RSA decryption")],
    "pillow": [("CVE-2023-50447", "10.2.0", "high", "Arbitrary code execution via PIL.ImageMath.eval")],
    "starlette": [("CVE-2024-47874", "0.40.0", "high", "Unbounded multipart form fields allow denial of service")],
    "fastapi": [("CVE-2024-24762", "0.109.1", "high", "ReDoS in form Content-Type parsing (python-multipart)")],
    "python-multipart": [("CVE-2024-53981", "0.0.18", "high", "Excessive logging on malformed boundaries (DoS)")],
    "gunicorn": [("CVE-2024-1135", "22.0.0", "high", "HTTP request smuggling via Transfer-Encoding")],
    "idna": [("CVE-2024-3651", "3.7", "medium", "Quadratic complexity in idna.encode (DoS)")],
    "certifi": [("CVE-2024-39689", "2024.7.4", "medium", "GLOBALTRUST root certificates removed")],
    "setuptools": [("CVE-2024-6345", "70.0.0", "high", "Remote code execution via package_index download functions")],
    "django": [("CVE-2024-27351", "4.2.11", "medium", "ReDoS in Truncator.words()")],
    "sqlalchemy": [("CVE-2019-7164", "1.3.0", "critical", "SQL injection via order_by parameter")],
}

# Python runtime end-of-life dates (YYYY-MM-DD)
PYTHON_EOL = {
    "2.7": "2020-01-01", "3.6": "2021-12-23", "3.7": "2023-06-27", "3.8": "2024-10-07",
    "3.9": "2025-10-31", "3.10": "2026-10-31", "3.11": "2027-10-31", "3.12": "2028-10-31",
}


def parse_version(v: str) -> tuple:
    parts = []
    for p in v.replace("-", ".").split("."):
        num = ""
        for ch in p:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def vulnerabilities_for(package: str, version: str) -> list[dict]:
    out = []
    for adv_id, fixed, sev, summary in ADVISORIES.get(package.lower(), []):
        if parse_version(version) < parse_version(fixed):
            out.append({"id": adv_id, "fixed_in": fixed, "severity": sev, "summary": summary})
    return out
