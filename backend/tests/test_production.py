from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.assistant_database import AssistantDatabase
from app.core.config import get_settings
from app.frontend import configure_frontend


def test_frontend_boundary(tmp_path):
    app = FastAPI()
    app.state.settings = SimpleNamespace(allowed_frontend_origins=["https://example.test"])
    (tmp_path / "index.html").write_text("React")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/app.js").write_text("true")
    (tmp_path / ".env").write_text("private")
    configure_frontend(app, tmp_path)
    client = TestClient(app, base_url="https://example.test")
    for path in ("/", "/dashboard", "/transactions", "/budgets", "/savings-goals", "/assistant", "/settings"):
        assert client.get(path).text == "React"
    assert "javascript" in client.get("/assets/app.js").headers["content-type"]
    for path in ("/api", "/api/unknown", "/assets/missing.js", "/.env", "/app/main.py",
                 "/assets/%2e%2e/.env", "/alembic.ini", "/.git/config"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.headers["content-type"] == "application/json"
    assert client.get("/", headers={"host": "evil.test"}).status_code == 400


def test_managed_postgres(monkeypatch):
    monkeypatch.setenv("APP_ENVIRONMENT", "production")
    monkeypatch.setenv("ALLOWED_FRONTEND_ORIGINS", '["https://example.test"]')
    monkeypatch.setenv("CSRF_SIGNING_SECRET", "x" * 40)
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        get_settings.__wrapped__()
    url = "postgresql://db.example.test/finance"
    monkeypatch.setenv("DATABASE_URL", url)
    with pytest.raises(ValueError, match="verify-full"):
        get_settings.__wrapped__()
    monkeypatch.setenv("DATABASE_URL", url + "?sslmode=verify-full&sslrootcert=system")
    settings = get_settings.__wrapped__()
    assert settings.sqlalchemy_url.drivername == "postgresql+psycopg"
    assert settings.sqlalchemy_url.query["sslrootcert"] == "system"
    AssistantDatabase(create_engine(settings.sqlalchemy_url))
