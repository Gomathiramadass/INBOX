"""Shared pytest setup.

Each test app gets its own throwaway SQLite file, passed into
`create_app({...})` *before* extensions are initialized, so tests can never
read or write the developer database.

The module-level `DATABASE_URL` set below is only a safety net in case a test
constructs an app without the override.
"""
import os
import socket
import tempfile

import pytest

_SAFETY_DIR = tempfile.mkdtemp(prefix="inboxpilot_tests_")
_SAFETY_DB = os.path.join(_SAFETY_DIR, "safety_net.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _SAFETY_DB.replace("\\", "/")
# Encryption key for OAuth tokens in tests (never a real key).
os.environ.setdefault("TOKEN_ENCRYPTION_KEY", "test-encryption-key-32-bytes!!")


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    """The test suite must never make a real network call."""
    real_connect = socket.socket.connect

    def guard(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if isinstance(host, str) and host not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"Network access blocked in tests: {host}")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guard)


@pytest.fixture(autouse=True)
def isolate_gemini_budget(tmp_path, monkeypatch):
    """Never touch the developer's real Gemini usage counter from tests."""
    monkeypatch.setenv("GEMINI_USAGE_FILE", str(tmp_path / "gemini_usage.json"))
    monkeypatch.setenv("GEMINI_DAILY_BUDGET", "1000")


@pytest.fixture(autouse=True)
def force_mock_ai(monkeypatch):
    """Tests never talk to a real model, even if .env says AI_PROVIDER=gemini."""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    from app.services import ai

    ai.reset_provider()
    yield
    ai.reset_provider()


@pytest.fixture
def app():
    from app import create_app
    from app.extensions import db

    fd, path = tempfile.mkstemp(prefix="inboxpilot_test_", suffix=".db")
    os.close(fd)
    uri = "sqlite:///" + path.replace("\\", "/")

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": uri,
            "RATELIMIT_ENABLED": False,
            "AI_PROVIDER": "mock",
            # Tests are network-free: real Gmail send is off unless a test
            # explicitly turns it on and mocks the HTTP call.
            "REAL_SEND_ENABLED": "false",
        }
    )

    with app.app_context():
        db.drop_all()
        db.create_all()

    yield app

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    try:
        os.unlink(path)
    except OSError:
        pass


@pytest.fixture
def client(app):
    return app.test_client()
