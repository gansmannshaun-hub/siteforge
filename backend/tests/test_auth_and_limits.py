"""Tests for email verification, password reset, and rate limits."""
import base64
import re
import uuid

import integrations
import rate_limit


def _token_from(html_body, path):
    match = re.search(
        re.escape(path) + r"\?token=([A-Za-z0-9_\-]+)", html_body or ""
    )
    assert match, html_body
    return match.group(1)


def _register(client, name):
    email = f"a{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "TestPass123!"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    return {
        "email": email,
        "token": body["token"],
        "headers": {"Authorization": f"Bearer {body['token']}"},
        "body": body,
    }


def test_email_verification_and_password_reset(client, monkeypatch):
    sent = []

    def fake_send(to, subject, html_body):
        sent.append({"to": to, "subject": subject, "html": html_body})
        return {"sent": True, "id": "email_auth"}

    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(integrations, "send_email", fake_send)

    user = _register(client, "Reset User")
    email = user["email"]
    headers = user["headers"]
    assert user["body"]["user"]["email_verified"] is False
    assert user["body"]["verification_sent"] is True
    assert client.get("/api/auth/me", headers=headers).json()["email_verified"] is False
    assert sent and sent[-1]["to"] == email
    first_token = _token_from(sent[-1]["html"], "/verify-email")

    # Resend creates a new link and stops the older one.
    r = client.post("/api/auth/resend-verification", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is True
    second_token = _token_from(sent[-1]["html"], "/verify-email")
    assert second_token != first_token
    assert (
        client.post("/api/auth/verify-email", json={"token": first_token}).status_code
        == 400
    )

    r = client.post("/api/auth/verify-email", json={"token": second_token})
    assert r.status_code == 200, r.text
    assert client.get("/api/auth/me", headers=headers).json()["email_verified"] is True
    # A link works once.
    assert (
        client.post("/api/auth/verify-email", json={"token": second_token}).status_code
        == 400
    )
    r = client.post("/api/auth/resend-verification", headers=headers)
    assert r.json() == {"ok": True, "already_verified": True, "sent": False}

    # Forgot password: an unknown email gets the same answer and no email.
    count = len(sent)
    r = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert r.status_code == 200
    assert len(sent) == count

    r = client.post("/api/auth/forgot-password", json={"email": email})
    assert r.status_code == 200, r.text
    assert len(sent) == count + 1
    reset_token = _token_from(sent[-1]["html"], "/reset-password")

    # A weak password and a bad token are refused. The token stays usable.
    r = client.post(
        "/api/auth/reset-password", json={"token": reset_token, "password": "short"}
    )
    assert r.status_code in (400, 422)
    r = client.post(
        "/api/auth/reset-password",
        json={"token": "x" * 40, "password": "SecondPass123!"},
    )
    assert r.status_code == 400
    r = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "password": "SecondPass123!"},
    )
    assert r.status_code == 200, r.text
    # The reset link works once.
    r = client.post(
        "/api/auth/reset-password",
        json={"token": reset_token, "password": "ThirdPass123!"},
    )
    assert r.status_code == 400

    # Old sessions stop working after a password reset.
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    r = client.post(
        "/api/auth/login", json={"email": email, "password": "FirstPass123!"}
    )
    assert r.status_code == 401
    r = client.post(
        "/api/auth/login", json={"email": email, "password": "SecondPass123!"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email_verified"] is True


def test_register_is_verified_without_email(client, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    user = _register(client, "No Mail")
    assert user["body"]["user"]["email_verified"] is True
    assert user["body"]["verification_sent"] is False
    r = client.post("/api/auth/forgot-password", json={"email": "a@b.co"})
    assert r.status_code == 503
    assert "RESEND_API_KEY" in r.json()["detail"]


def test_invite_requires_verified_email(client, monkeypatch):
    sent = []

    def fake_send(to, subject, html_body):
        sent.append({"to": to, "html": html_body})
        return {"sent": True, "id": "email_inv"}

    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(integrations, "send_email", fake_send)

    def verify(email):
        message = [
            m
            for m in sent
            if m["to"] == email and "/verify-email" in m["html"]
        ][-1]
        token = _token_from(message["html"], "/verify-email")
        r = client.post("/api/auth/verify-email", json={"token": token})
        assert r.status_code == 200, r.text

    owner = _register(client, "Owner")
    mate = _register(client, "Mate")
    r = client.post(
        "/api/projects", json={"name": "Verify House"}, headers=owner["headers"]
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]

    # An unverified owner cannot invite teammates.
    r = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "viewer"},
        headers=owner["headers"],
    )
    assert r.status_code == 403
    assert "Verify" in r.json()["detail"]

    verify(owner["email"])
    r = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "viewer"},
        headers=owner["headers"],
    )
    assert r.status_code == 200, r.text
    invite_id = r.json()["id"]

    # The invited user must verify the address before accepting.
    r = client.post(f"/api/invites/{invite_id}/accept", headers=mate["headers"])
    assert r.status_code == 403
    assert "Verify" in r.json()["detail"]
    verify(mate["email"])
    r = client.post(f"/api/invites/{invite_id}/accept", headers=mate["headers"])
    assert r.status_code == 200, r.text


def test_rate_limits_return_429(client, monkeypatch):
    user = _register(client, "Limit")
    email = user["email"]
    headers = user["headers"]

    # AI upload: 1 per hour for this user.
    pid = client.post(
        "/api/projects", json={"name": "Rate House"}, headers=headers
    ).json()["id"]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("RATE_LIMIT_AI_UPLOAD", "1/3600")
    monkeypatch.setattr(
        integrations,
        "analyze_plan_image",
        lambda b64, media: {
            "summary": "ok",
            "width_ft": 30,
            "depth_ft": 20,
            "interior_walls": [],
            "rooms": [],
            "notes": [],
        },
    )
    payload = {
        "filename": "plan.png",
        "media_type": "image/png",
        "image_base64": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode(),
    }
    r = client.post(f"/api/projects/{pid}/documents", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/projects/{pid}/documents", json=payload, headers=headers)
    assert r.status_code == 429
    assert "Retry-After" in r.headers

    # Login: 3 tries per window.
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "3/300")
    for _ in range(3):
        r = client.post(
            "/api/auth/login", json={"email": email, "password": "WrongPass123!"}
        )
        assert r.status_code == 401
    r = client.post(
        "/api/auth/login", json={"email": email, "password": "TestPass123!"}
    )
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    assert "Too many requests" in r.json()["detail"]

    # Register: 3 per window (the account at the top of this test used one).
    monkeypatch.setenv("RATE_LIMIT_REGISTER", "3/3600")
    for _ in range(2):
        r = client.post(
            "/api/auth/register",
            json={
                "name": "New",
                "email": f"nr{uuid.uuid4().hex[:8]}@example.com",
                "password": "TestPass123!",
            },
        )
        assert r.status_code == 200, r.text
    r = client.post(
        "/api/auth/register",
        json={
            "name": "New",
            "email": f"nr{uuid.uuid4().hex[:8]}@example.com",
            "password": "TestPass123!",
        },
    )
    assert r.status_code == 429


def test_trust_proxy_uses_forwarded_client_ip(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_LOGIN", "2/300")
    bad = {"email": "proxy@example.com", "password": "WrongPass123!"}

    # Without TRUST_PROXY, X-Forwarded-For is ignored. All calls share one count.
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    for ip in ("203.0.113.9", "203.0.113.10"):
        r = client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": ip})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "203.0.113.11"})
    assert r.status_code == 429

    # Behind a proxy, each forwarded address has its own count.
    rate_limit.reset()
    monkeypatch.setenv("TRUST_PROXY", "1")
    for _ in range(2):
        r = client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "203.0.113.9"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "203.0.113.9"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    r = client.post("/api/auth/login", json=bad, headers={"X-Forwarded-For": "203.0.113.10"})
    assert r.status_code == 401
