"""Tiny in-memory cache so repeated report downloads don't rebuild the document."""
import time

from .config import CACHE_TTL_SECONDS

_store: dict[str, tuple[float, str]] = {}


def get(key: str) -> str | None:
    hit = _store.get(key)
    if not hit:
        return None
    expires, value = hit
    if expires < time.monotonic():
        _store.pop(key, None)
        return None
    return value


def put(key: str, value: str) -> None:
    _store[key] = (time.monotonic() + CACHE_TTL_SECONDS, value)


def clear() -> None:
    _store.clear()
