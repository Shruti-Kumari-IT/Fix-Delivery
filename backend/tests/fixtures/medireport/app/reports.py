"""Builds the downloadable text version of a lab report."""
from datetime import datetime

from . import cache
from .config import CLINIC_NAME


def _cache_key(report) -> str:
    # One rendered document per patient per day is enough: reports are generated once each morning.
    day = datetime.fromisoformat(report["created_at"]).date().isoformat()
    return f"report:{report['patient_id']}:{day}"


def render_report(report, patient) -> str:
    key = _cache_key(report)
    cached = cache.get(key)
    if cached is not None:
        return cached
    lines = [
        CLINIC_NAME,
        "=" * len(CLINIC_NAME),
        f"Patient : {patient['name']} (ID {patient['id']})",
        f"Report  : #{report['id']} - {report['test_name']}",
        f"Date    : {report['created_at']}",
        "",
        "Result",
        "------",
        report["result"],
        "",
        "This report is for the named patient only.",
    ]
    doc = "\n".join(lines)
    cache.put(key, doc)
    return doc
