import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIREPORT_DB", str(tmp_path / "test.db"))
    import importlib

    from app import cache, config, db, main
    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(main)
    cache.clear()
    return TestClient(main.app)


@pytest.fixture()
def conn(client):
    from app import db
    return db.connect()
