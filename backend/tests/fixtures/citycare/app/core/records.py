"""Shared record factory used by every CityCare service.

All services build their records through `new_record()` so that every record carries the same
metadata (id, kind, timestamps, audit trail, flags). Keeping the shape in one place means the
reporting and audit jobs can read any record the same way.
"""
import itertools
from datetime import datetime, timezone

_ids = itertools.count(1)

# The standard shape of every record. Services add their own fields on top.
BASE_RECORD = {
    "id": None,
    "kind": None,
    "created_at": None,
    "tags": [],          # free-form labels, e.g. "urgent", "vip"
    "alerts": [],        # clinical or billing alerts shown in red on screens
    "audit": [],         # who did what, appended by services
    "meta": {"source": "web", "version": 1},
}


def new_record(kind: str, **fields) -> dict:
    """Create a record of the given kind with the standard metadata."""
    record = dict(BASE_RECORD)  # start from a copy of the template so the template is never modified
    record.update(fields)
    record["id"] = next(_ids)
    record["kind"] = kind
    record["created_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return record


def add_audit(record: dict, actor: str, action: str) -> None:
    record["audit"].append({"actor": actor, "action": action})
