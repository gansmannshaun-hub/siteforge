"""Tests for edit conflicts, plan history, PDF plan input, webhook retries."""
import base64
import hashlib
import hmac
import json
import time
import uuid

import integrations
import routes_billing


def make_user(client, name="Test User"):
    email = f"h{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "TestPass123!"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {
        "id": r.json()["user"]["id"],
        "email": email,
        "headers": {"Authorization": f"Bearer {token}"},
    }


def make_project(client, headers, width=40, depth=28):
    r = client.post(
        "/api/projects",
        json={
            "name": "Test House",
            "address": "1 Test St",
            "width_ft": width,
            "depth_ft": depth,
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


def _sign(payload: bytes, secret: str) -> dict:
    ts = str(int(time.time()))
    sig = hmac.new(
        secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256
    ).hexdigest()
    return {"Stripe-Signature": f"t={ts},v1={sig}", "Content-Type": "application/json"}


def test_edit_conflict_and_plan_history(client):
    user = make_user(client)
    proj = make_project(client, user["headers"], width=30, depth=20)
    pid = proj["id"]
    base = proj["updated_at"]

    plan = {
        "width_ft": 30,
        "depth_ft": 20,
        "interior_walls": [{"id": "w1", "x1": 10, "y1": 0, "x2": 10, "y2": 20}],
    }
    r = client.put(
        f"/api/projects/{pid}",
        json={"plan": plan, "base_updated_at": base},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["updated_at"] != base

    # Stale base: refused, and the project does not change.
    stale_plan = {
        "width_ft": 30,
        "depth_ft": 20,
        "interior_walls": [{"id": "w2", "x1": 5, "y1": 0, "x2": 5, "y2": 20}],
    }
    r = client.put(
        f"/api/projects/{pid}",
        json={"plan": stale_plan, "base_updated_at": base},
        headers=user["headers"],
    )
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert "changed" in detail["message"]
    assert detail["current"]["plan"]["interior_walls"][0]["id"] == "w1"
    got = client.get(f"/api/projects/{pid}", headers=user["headers"]).json()
    assert got["plan"]["interior_walls"][0]["id"] == "w1"

    # Fresh base: accepted. Close edits by the same user reuse one snapshot.
    r = client.put(
        f"/api/projects/{pid}",
        json={"plan": stale_plan, "base_updated_at": second["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    third = r.json()

    versions = client.get(
        f"/api/projects/{pid}/versions", headers=user["headers"]
    ).json()
    assert len(versions) == 1
    assert versions[0]["plan"]["interior_walls"] == []
    assert versions[0]["label"].startswith("Before edit")

    # Restore: the earlier plan comes back and the current plan is kept.
    r = client.post(
        f"/api/projects/{pid}/versions/{versions[0]['id']}/restore",
        json={"base_updated_at": third["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    restored = r.json()["project"]
    assert restored["plan"]["interior_walls"] == []
    assert restored["updated_at"] != third["updated_at"]
    versions2 = client.get(
        f"/api/projects/{pid}/versions", headers=user["headers"]
    ).json()
    assert len(versions2) == 2
    assert versions2[0]["label"].startswith("Before restore")
    assert versions2[0]["plan"]["interior_walls"][0]["id"] == "w2"

    # A stale restore is refused.
    r = client.post(
        f"/api/projects/{pid}/versions/{versions[0]['id']}/restore",
        json={"base_updated_at": third["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 409

    activity = client.get(
        f"/api/projects/{pid}/activity", headers=user["headers"]
    ).json()
    assert any(a["action"] == "plan.restored" for a in activity)


def test_ai_apply_conflict_and_snapshot(client, monkeypatch):
    user = make_user(client)
    proj = make_project(client, user["headers"])
    pid = proj["id"]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        integrations,
        "analyze_plan_image",
        lambda b64, media: {
            "summary": "AI plan",
            "width_ft": 50,
            "depth_ft": 30,
            "interior_walls": [{"x1": 20, "y1": 0, "x2": 20, "y2": 30}],
            "rooms": [],
            "notes": [],
        },
    )
    payload = {
        "filename": "plan.png",
        "media_type": "image/png",
        "image_base64": base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode(),
    }
    doc = client.post(
        f"/api/projects/{pid}/documents", json=payload, headers=user["headers"]
    ).json()

    # The project changes after the user loaded it.
    r = client.put(
        f"/api/projects/{pid}",
        json={"name": "Changed", "base_updated_at": proj["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/projects/{pid}/documents/{doc['id']}/apply",
        json={"base_updated_at": proj["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 409
    current = r.json()["detail"]["current"]
    r = client.post(
        f"/api/projects/{pid}/documents/{doc['id']}/apply",
        json={"base_updated_at": current["updated_at"]},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["project"]["plan"]["width_ft"] == 50

    versions = client.get(
        f"/api/projects/{pid}/versions", headers=user["headers"]
    ).json()
    assert versions[0]["label"].startswith("Before AI plan apply")
    assert versions[0]["plan"]["width_ft"] == 40

    # A call without a base still works for older clients.
    r = client.post(
        f"/api/projects/{pid}/documents/{doc['id']}/apply", headers=user["headers"]
    )
    assert r.status_code == 200, r.text


def _make_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=200, height=100)
    page.draw_rect(
        pymupdf.Rect(20, 20, 120, 80), color=(0, 0, 0), fill=(0.5, 0.5, 0.5)
    )
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_plan_upload_converts_first_page(client, monkeypatch):
    user = make_user(client)
    pid = make_project(client, user["headers"])["id"]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    seen = {}

    def fake_analyze(image_b64, media_type):
        seen["media"] = media_type
        seen["bytes"] = base64.b64decode(image_b64)
        return {
            "summary": "PDF plan",
            "width_ft": 40,
            "depth_ft": 25,
            "interior_walls": [],
            "rooms": [],
            "notes": [],
        }

    monkeypatch.setattr(integrations, "analyze_plan_image", fake_analyze)
    pdf = _make_pdf()
    payload = {
        "filename": "drawing.pdf",
        "media_type": "application/pdf",
        "image_base64": base64.b64encode(pdf).decode(),
    }
    r = client.post(
        f"/api/projects/{pid}/documents", json=payload, headers=user["headers"]
    )
    assert r.status_code == 200, r.text
    assert r.json()["layout"]["width_ft"] == 40
    assert seen["media"] == "image/png"
    assert seen["bytes"].startswith(b"\x89PNG\r\n\x1a\n")

    # A broken PDF and an unsupported file type are refused.
    bad = dict(payload, image_base64=base64.b64encode(b"not a pdf at all").decode())
    r = client.post(
        f"/api/projects/{pid}/documents", json=bad, headers=user["headers"]
    )
    assert r.status_code == 400
    r = client.post(
        f"/api/projects/{pid}/documents",
        json=dict(payload, media_type="application/msword"),
        headers=user["headers"],
    )
    assert r.status_code == 400


def test_webhook_idempotency_and_failure_retry(client, monkeypatch):
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_fake123")
    secret = "whsec_idem_secret"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    user = make_user(client)
    event = {
        "id": "evt_test_1",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_idem_1",
                "customer": "cus_idem_1",
                "status": "active",
                "current_period_end": int(time.time()) + 30 * 86400,
                "cancel_at_period_end": False,
                "metadata": {
                    "user_id": user["id"],
                    "plan_key": "pro_monthly",
                    "tier": "pro",
                },
            }
        },
    }
    payload = json.dumps(event).encode()

    original = routes_billing._apply_subscription_event
    calls = []

    def boom(conn, obj):
        calls.append(obj.get("id"))
        raise RuntimeError("database is busy")

    # First try fails. The route returns 500 and does not mark the event done.
    monkeypatch.setattr(routes_billing, "_apply_subscription_event", boom)
    r = client.post(
        "/api/billing/webhook", content=payload, headers=_sign(payload, secret)
    )
    assert r.status_code == 500
    assert calls == ["sub_idem_1"]
    me = client.get("/api/billing/me", headers=user["headers"]).json()
    assert me["tier"] == "free"

    # Stripe retries: the event is handled this time.
    monkeypatch.setattr(routes_billing, "_apply_subscription_event", original)
    r = client.post(
        "/api/billing/webhook", content=payload, headers=_sign(payload, secret)
    )
    assert r.status_code == 200, r.text
    assert r.json().get("duplicate") is not True
    me = client.get("/api/billing/me", headers=user["headers"]).json()
    assert me["tier"] == "pro"

    # A replay of the same event id is ignored.
    called = []

    def counting(conn, obj):
        called.append(obj.get("id"))
        original(conn, obj)

    monkeypatch.setattr(routes_billing, "_apply_subscription_event", counting)
    r = client.post(
        "/api/billing/webhook", content=payload, headers=_sign(payload, secret)
    )
    assert r.status_code == 200, r.text
    assert r.json()["duplicate"] is True
    assert called == []


def test_error_reporting_is_off_without_dsn(monkeypatch):
    import observability

    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert observability.init_error_reporting() is False
