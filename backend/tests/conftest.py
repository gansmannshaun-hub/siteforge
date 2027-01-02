"""Shared test setup.

Sets the environment before the app is imported, so tests use a
temporary SQLite file and a throwaway JWT secret.
"""
import os
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_tmp_dir = tempfile.mkdtemp(prefix="siteforge-test-")
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["DB_PATH"] = str(Path(_tmp_dir) / "test.db")
os.environ.pop("DEMO_EMAIL", None)
os.environ.pop("DEMO_PASSWORD", None)
# Outside services stay off unless a test turns them on.
for _key in (
    "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL",
    "STRIPE_API_KEY", "STRIPE_WEBHOOK_SECRET",
    "GOOGLE_MAPS_API_KEY", "GOOGLE_MAPS_SERVER_KEY",
    "RESEND_API_KEY", "RESEND_FROM", "RESEND_BASE_URL", "APP_URL",
    "SENTRY_DSN", "SENTRY_ENVIRONMENT", "RENDER_EXTERNAL_URL", "TRUST_PROXY",
    "BACKUP_ENABLED", "BACKUP_DIR", "BACKUP_HOUR_UTC", "BACKUP_KEEP",
):
    os.environ.pop(_key, None)

from fastapi.testclient import TestClient  # noqa: E402
import rate_limit  # noqa: E402
import server  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    rate_limit.reset()
    yield
    rate_limit.reset()


@pytest.fixture(scope="session")
def client():
    with TestClient(server.app) as c:
        yield c


def new_user(client, name="Test User"):
    email = f"u{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "TestPass123!"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {
        "email": email,
        "password": "TestPass123!",
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.fixture()
def user(client):
    return new_user(client)


@pytest.fixture()
def headers(user):
    return user["headers"]


@pytest.fixture()
def other_headers(client):
    return new_user(client, name="Other User")["headers"]


@pytest.fixture()
def project(client, headers):
    r = client.post(
        "/api/projects",
        json={"name": "Test House", "address": "1 Test St", "width_ft": 30, "depth_ft": 20},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()
