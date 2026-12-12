"""In-memory store shared by all services (stands in for the database)."""
_tables: dict[str, dict[int, dict]] = {}


def save(record: dict) -> dict:
    _tables.setdefault(record["kind"], {})[record["id"]] = record
    return record


def get(kind: str, record_id: int) -> dict | None:
    return _tables.get(kind, {}).get(record_id)


def all_of(kind: str) -> list[dict]:
    return list(_tables.get(kind, {}).values())


def reset() -> None:
    _tables.clear()
