"""Tests for the added features: team roles, AI plan vision, site capture,
Stripe billing, and email digests. Outside calls are replaced with fakes."""
import base64
import hashlib
import hmac
import json
import time
import uuid

import integrations


def make_user(client, name="Test User"):
    email = f"u{uuid.uuid4().hex[:10]}@example.com"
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


def make_project(client, headers, name="Test House"):
    r = client.post(
        "/api/projects",
        json={"name": name, "address": "1 Test St", "width_ft": 30, "depth_ft": 20},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


# ---------- Team roles ----------


def test_team_invite_roles_and_permissions(client):
    owner = make_user(client, "Owner")
    mate = make_user(client, "Mate")
    boss = make_user(client, "Boss")
    pid = make_project(client, owner["headers"])["id"]

    r = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "viewer"},
        headers=owner["headers"],
    )
    assert r.status_code == 200, r.text
    invite = r.json()
    assert invite["role"] == "viewer"
    assert invite["accepted"] is False
    assert invite["email_sent"] is False
    assert invite["invite_url"].endswith(f"/invite/{invite['id']}")

    # Invite only shares the project after it is accepted.
    mate_projects = client.get("/api/projects", headers=mate["headers"]).json()
    assert all(p["id"] != pid for p in mate_projects)

    preview = client.get(f"/api/invites/{invite['id']}").json()
    assert preview["project_name"] == "Test House"
    assert preview["role"] == "viewer"
    assert preview["needs_signup"] is False

    # The wrong email address cannot accept the invite.
    assert (
        client.post(f"/api/invites/{invite['id']}/accept", headers=boss["headers"]).status_code
        == 403
    )
    r = client.post(f"/api/invites/{invite['id']}/accept", headers=mate["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["project_id"] == pid

    shared = [p for p in client.get("/api/projects", headers=mate["headers"]).json() if p["id"] == pid]
    assert shared and shared[0]["role"] == "viewer"

    # A viewer can read but cannot change anything.
    assert client.get(f"/api/projects/{pid}", headers=mate["headers"]).status_code == 200
    assert (
        client.put(f"/api/projects/{pid}", json={"name": "Nope"}, headers=mate["headers"]).status_code
        == 403
    )
    assert client.post(f"/api/projects/{pid}/share", headers=mate["headers"]).status_code == 403
    assert client.delete(f"/api/projects/{pid}", headers=mate["headers"]).status_code == 403

    # Owner promotes the member to estimator: edits work, member management does not.
    r = client.patch(
        f"/api/projects/{pid}/members/{invite['id']}",
        json={"role": "estimator"},
        headers=owner["headers"],
    )
    assert r.status_code == 200, r.text
    assert (
        client.put(f"/api/projects/{pid}", json={"name": "Mate Edit"}, headers=mate["headers"]).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/projects/{pid}/members",
            json={"email": boss["email"], "role": "viewer"},
            headers=mate["headers"],
        ).status_code
        == 403
    )

    members = client.get(f"/api/projects/{pid}/members", headers=owner["headers"]).json()
    assert members["your_role"] == "owner"
    assert members["owner"]["email"] == owner["email"]
    assert len(members["members"]) == 1
    assert members["members"][0]["email"] == mate["email"]

    activity = client.get(f"/api/projects/{pid}/activity", headers=owner["headers"]).json()
    actions = [a["action"] for a in activity]
    for expected in ("member.invited", "member.accepted", "member.role_changed", "project.updated"):
        assert expected in actions

    assert (
        client.delete(
            f"/api/projects/{pid}/members/{invite['id']}", headers=owner["headers"]
        ).status_code
        == 200
    )
    assert client.get(f"/api/projects/{pid}", headers=mate["headers"]).status_code == 403


# ---------- AI plan vision ----------


def _image_payload():
    raw = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    return {
        "filename": "plan.png",
        "media_type": "image/png",
        "image_base64": base64.b64encode(raw).decode(),
    }


def test_ai_plan_upload_apply_and_quota(client, monkeypatch):
    owner = make_user(client)
    pid = make_project(client, owner["headers"])["id"]
    payload = _image_payload()

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    r = client.post(f"/api/projects/{pid}/documents", json=payload, headers=owner["headers"])
    assert r.status_code == 503

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    fake = {
        "summary": "Two room plan",
        "width_ft": 50,
        "depth_ft": 30,
        "rooms": [{"name": "Kitchen", "approx_sqft": 200}, {"name": "", "approx_sqft": 1}],
        "notes": ["scale inferred"],
        "interior_walls": [
            {"x1": 20, "y1": 0, "x2": 20, "y2": 30},
            {"x1": -5, "y1": 10, "x2": 60, "y2": 10},
            {"x1": 5, "y1": 5, "x2": 5.1, "y2": 5.1},
            {"x1": "bad", "y1": 0, "x2": 1, "y2": 1},
        ],
    }
    monkeypatch.setattr(integrations, "analyze_plan_image", lambda b64, media: fake)

    r = client.post(f"/api/projects/{pid}/documents", json=payload, headers=owner["headers"])
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["layout"]["width_ft"] == 50
    assert doc["layout"]["depth_ft"] == 30
    walls = doc["layout"]["interior_walls"]
    assert len(walls) == 2
    assert walls[1]["x1"] == 0 and walls[1]["x2"] == 50
    assert [rm["name"] for rm in doc["rooms"]] == ["Kitchen"]
    assert doc["notes"] == ["scale inferred"]

    docs = client.get(f"/api/projects/{pid}/documents", headers=owner["headers"]).json()
    assert len(docs) == 1

    r = client.post(f"/api/projects/{pid}/documents/{doc['id']}/apply", headers=owner["headers"])
    assert r.status_code == 200, r.text
    applied = r.json()["project"]
    assert applied["plan"]["width_ft"] == 50
    assert len(applied["plan"]["interior_walls"]) == 2
    got = client.get(f"/api/projects/{pid}", headers=owner["headers"]).json()
    assert got["plan"]["depth_ft"] == 30

    # The free plan allows 5 AI uploads a month. One is used now.
    for _ in range(4):
        assert (
            client.post(f"/api/projects/{pid}/documents", json=payload, headers=owner["headers"]).status_code
            == 200
        )
    r = client.post(f"/api/projects/{pid}/documents", json=payload, headers=owner["headers"])
    assert r.status_code == 403
    assert "AI plan uploads" in r.json()["detail"]

    # An answer without a building size is rejected.
    other = make_user(client)
    other_pid = make_project(client, other["headers"])["id"]
    monkeypatch.setattr(
        integrations,
        "analyze_plan_image",
        lambda b64, media: {"summary": "No floor plan found", "width_ft": 0, "depth_ft": 0},
    )
    r = client.post(
        f"/api/projects/{other_pid}/documents", json=payload, headers=other["headers"]
    )
    assert r.status_code == 502


# ---------- Stripe billing ----------


def _sign(payload: bytes, secret: str) -> dict:
    ts = str(int(time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return {"Stripe-Signature": f"t={ts},v1={sig}", "Content-Type": "application/json"}


def test_billing_plans_checkout_webhook_and_limits(client, monkeypatch):
    monkeypatch.delenv("STRIPE_API_KEY", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)

    plans = client.get("/api/billing/plans").json()
    assert plans["configured"] is False
    assert {p["key"] for p in plans["plans"]} == {"pro_monthly", "studio_monthly"}

    user = make_user(client)
    me = client.get("/api/billing/me", headers=user["headers"]).json()
    assert me["tier"] == "free"
    assert me["limits"]["ai_uploads_per_month"] == 5

    r = client.post(
        "/api/billing/checkout",
        json={"plan_key": "pro_monthly", "origin_url": "http://localhost:5173"},
        headers=user["headers"],
    )
    assert r.status_code == 503

    # Free plan: three projects, the fourth is refused.
    for i in range(3):
        make_project(client, user["headers"], f"House {i}")
    assert (
        client.post("/api/projects", json={"name": "House 4"}, headers=user["headers"]).status_code
        == 403
    )

    calls = []

    def fake_stripe(method, path, data=None):
        calls.append((method, path, data or {}))
        if path == "/customers":
            return {"id": "cus_test_1"}
        if path == "/checkout/sessions":
            return {"id": "cs_test_1", "url": "https://checkout.stripe.test/session"}
        if path == "/billing_portal/sessions":
            return {"url": "https://billing.stripe.test/portal"}
        raise AssertionError(f"unexpected Stripe call {path}")

    monkeypatch.setattr(integrations, "stripe_request", fake_stripe)
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_fake123")
    assert client.get("/api/billing/plans").json()["configured"] is True

    r = client.post(
        "/api/billing/checkout",
        json={"plan_key": "pro_monthly", "origin_url": "http://localhost:5173/"},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    assert r.json()["url"] == "https://checkout.stripe.test/session"
    form = [c for c in calls if c[1] == "/checkout/sessions"][0][2]
    assert form["customer"] == "cus_test_1"
    assert form["subscription_data[trial_period_days]"] == "7"
    assert form["line_items[0][price_data][unit_amount]"] == "4900"
    assert form["success_url"] == "http://localhost:5173/billing?status=success"

    portal = client.post(
        "/api/billing/portal",
        json={"origin_url": "http://localhost:5173"},
        headers=user["headers"],
    )
    assert portal.status_code == 200, portal.text
    assert portal.json()["url"] == "https://billing.stripe.test/portal"

    event = {
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_test_1",
                "customer": "cus_test_1",
                "status": "active",
                "current_period_end": int(time.time()) + 30 * 86400,
                "cancel_at_period_end": False,
                "metadata": {"plan_key": "pro_monthly", "tier": "pro"},
            }
        },
    }
    payload = json.dumps(event).encode()

    # Webhook without a signing secret is refused.
    r = client.post("/api/billing/webhook", content=payload, headers={"Content-Type": "application/json"})
    assert r.status_code == 503

    secret = "whsec_test_secret"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    r = client.post("/api/billing/webhook", content=payload, headers=_sign(payload, secret))
    assert r.status_code == 200, r.text

    me2 = client.get("/api/billing/me", headers=user["headers"]).json()
    assert me2["tier"] == "pro"
    assert me2["subscription"]["status"] == "active"

    # Pro lifts the project limit.
    assert (
        client.post("/api/projects", json={"name": "House 4"}, headers=user["headers"]).status_code
        == 200
    )

    # A bad signature is rejected.
    r = client.post("/api/billing/webhook", content=payload, headers=_sign(payload, "wrong-secret"))
    assert r.status_code == 400
    assert client.get("/api/billing/me", headers=user["headers"]).json()["tier"] == "pro"


def test_billing_plan_change_updates_existing_subscription(client, monkeypatch):
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_fake123")
    monkeypatch.setenv("APP_URL", "https://app.siteforge.test/")
    secret = "whsec_change_secret"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)

    user = make_user(client)
    calls = []

    def fake_stripe(method, path, data=None):
        calls.append((method, path, data or {}))
        if method == "POST" and path == "/customers":
            return {"id": "cus_change_1"}
        if method == "POST" and path == "/checkout/sessions":
            return {"id": "cs_change_1", "url": "https://checkout.stripe.test/change"}
        if method == "GET" and path == "/subscriptions/sub_change_1":
            return {
                "id": "sub_change_1",
                "items": {"data": [{"id": "si_change_1"}]},
            }
        if method == "POST" and path == "/subscriptions/sub_change_1":
            return {"id": "sub_change_1", "status": "active"}
        if method == "POST" and path == "/billing_portal/sessions":
            return {"url": "https://billing.stripe.test/portal"}
        raise AssertionError(f"unexpected Stripe call {method} {path}")

    monkeypatch.setattr(integrations, "stripe_request", fake_stripe)

    def send_subscription_event(plan_key, tier):
        event = {
            "type": "customer.subscription.updated",
            "data": {
                "object": {
                    "id": "sub_change_1",
                    "customer": "cus_change_1",
                    "status": "active",
                    "current_period_end": int(time.time()) + 30 * 86400,
                    "cancel_at_period_end": False,
                    "metadata": {"plan_key": plan_key, "tier": tier},
                }
            },
        }
        payload = json.dumps(event).encode()
        r = client.post("/api/billing/webhook", content=payload, headers=_sign(payload, secret))
        assert r.status_code == 200, r.text

    # First purchase: no subscription yet, so Checkout is used. Redirect URLs
    # come from APP_URL, not from the browser.
    r = client.post(
        "/api/billing/checkout",
        json={"plan_key": "pro_monthly", "origin_url": "https://evil.example"},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    form = [c for c in calls if c[1] == "/checkout/sessions"][0][2]
    assert form["success_url"] == "https://app.siteforge.test/billing?status=success"
    assert form["cancel_url"] == "https://app.siteforge.test/billing?status=cancelled"

    portal = client.post(
        "/api/billing/portal",
        json={"origin_url": "https://evil.example"},
        headers=user["headers"],
    )
    assert portal.status_code == 200, portal.text
    portal_form = [c for c in calls if c[1] == "/billing_portal/sessions"][0][2]
    assert portal_form["return_url"] == "https://app.siteforge.test/billing"

    send_subscription_event("pro_monthly", "pro")
    assert client.get("/api/billing/me", headers=user["headers"]).json()["tier"] == "pro"

    # The same tier is still refused.
    r = client.post(
        "/api/billing/checkout", json={"plan_key": "pro_monthly"}, headers=user["headers"]
    )
    assert r.status_code == 409

    sessions_before = len([c for c in calls if c[1] == "/checkout/sessions"])

    # Upgrade Pro -> Studio updates the same subscription. No second Checkout.
    r = client.post(
        "/api/billing/checkout",
        json={"plan_key": "studio_monthly"},
        headers=user["headers"],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["updated"] is True
    assert body["url"] is None
    assert body["subscription_id"] == "sub_change_1"
    assert len([c for c in calls if c[1] == "/checkout/sessions"]) == sessions_before
    assert len([c for c in calls if c[1] == "/customers"]) == 1
    updates = [c for c in calls if c[0] == "POST" and c[1] == "/subscriptions/sub_change_1"]
    assert len(updates) == 1
    up = updates[0][2]
    assert up["items[0][id]"] == "si_change_1"
    assert up["items[0][price_data][unit_amount]"] == "14900"
    assert up["items[0][price_data][recurring][interval]"] == "month"
    assert up["proration_behavior"] == "create_prorations"
    assert up["cancel_at_period_end"] == "false"
    assert up["metadata[plan_key]"] == "studio_monthly"
    assert up["metadata[tier]"] == "studio"

    send_subscription_event("studio_monthly", "studio")
    assert client.get("/api/billing/me", headers=user["headers"]).json()["tier"] == "studio"

    # Downgrade Studio -> Pro also updates the same subscription.
    r = client.post(
        "/api/billing/checkout", json={"plan_key": "pro_monthly"}, headers=user["headers"]
    )
    assert r.status_code == 200, r.text
    assert r.json()["updated"] is True
    updates = [c for c in calls if c[0] == "POST" and c[1] == "/subscriptions/sub_change_1"]
    assert len(updates) == 2
    down = updates[1][2]
    assert down["items[0][id]"] == "si_change_1"
    assert down["items[0][price_data][unit_amount]"] == "4900"
    assert down["metadata[plan_key]"] == "pro_monthly"
    assert down["metadata[tier]"] == "pro"
    assert len([c for c in calls if c[1] == "/checkout/sessions"]) == sessions_before
    assert len([c for c in calls if c[1] == "/customers"]) == 1


def test_billing_bad_standing_subscription_uses_portal(client, monkeypatch):
    monkeypatch.setenv("STRIPE_API_KEY", "sk_test_fake123")
    monkeypatch.setenv("APP_URL", "https://app.siteforge.test")
    secret = "whsec_due_secret"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)

    user = make_user(client)
    calls = []

    def fake_stripe(method, path, data=None):
        calls.append((method, path, data or {}))
        if method == "POST" and path == "/customers":
            return {"id": "cus_due_1"}
        if method == "POST" and path == "/checkout/sessions":
            return {"id": "cs_due_1", "url": "https://checkout.stripe.test/due"}
        if method == "POST" and path == "/billing_portal/sessions":
            return {"url": "https://billing.stripe.test/portal"}
        raise AssertionError(f"unexpected Stripe call {method} {path}")

    monkeypatch.setattr(integrations, "stripe_request", fake_stripe)

    def send_event(status):
        event = {
            "type": "customer.subscription.updated",
            "data": {
                "object": {
                    "id": "sub_due_1",
                    "customer": "cus_due_1",
                    "status": status,
                    "current_period_end": int(time.time()) + 30 * 86400,
                    "cancel_at_period_end": False,
                    "metadata": {"plan_key": "pro_monthly", "tier": "pro"},
                }
            },
        }
        payload = json.dumps(event).encode()
        r = client.post("/api/billing/webhook", content=payload, headers=_sign(payload, secret))
        assert r.status_code == 200, r.text

    # First purchase at a time with no subscription yet can use Checkout.
    r = client.post(
        "/api/billing/checkout", json={"plan_key": "pro_monthly"}, headers=user["headers"]
    )
    assert r.status_code == 200, r.text
    sessions_before = len([c for c in calls if c[1] == "/checkout/sessions"])
    assert sessions_before == 1

    # A subscription that is not active must not start a second Checkout. The
    # customer goes to the Stripe portal instead.
    for status in ("past_due", "unpaid", "incomplete", "incomplete_expired", "canceled"):
        send_event(status)
        me = client.get("/api/billing/me", headers=user["headers"]).json()
        assert me["subscription"]["status"] == status
        assert me["subscription"]["has_subscription"] is True
        assert me["tier"] == "free"

        r = client.post(
            "/api/billing/checkout",
            json={"plan_key": "pro_monthly"},
            headers=user["headers"],
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["portal"] is True
        assert body["url"] == "https://billing.stripe.test/portal"
        assert len([c for c in calls if c[1] == "/checkout/sessions"]) == sessions_before
        assert len([c for c in calls if c[1] == "/customers"]) == 1

    portals = [c for c in calls if c[1] == "/billing_portal/sessions"]
    assert len(portals) == 5
    for _, _, data in portals:
        assert data["customer"] == "cus_due_1"
        assert data["return_url"] == "https://app.siteforge.test/billing"


# ---------- Google Maps site capture ----------


def test_site_capture_access_and_clear(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_MAPS_SERVER_KEY", raising=False)
    owner = make_user(client)
    pid = make_project(client, owner["headers"])["id"]

    r = client.post(f"/api/projects/{pid}/site", json={"address": "1 Main St"}, headers=owner["headers"])
    assert r.status_code == 503

    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "maps-test-key")
    monkeypatch.setattr(integrations, "google_geocode", lambda address: (40.0, -80.0, "1 Main St, Testville"))
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
    monkeypatch.setattr(integrations, "google_static_map", lambda lat, lng, zoom: png)

    r = client.post(
        f"/api/projects/{pid}/site",
        json={"address": "1 Main St", "zoom": 18},
        headers=owner["headers"],
    )
    assert r.status_code == 200, r.text
    site = r.json()
    assert site["captured"] is True
    assert site["lat"] == 40.0 and site["lng"] == -80.0
    assert site["image_data_url"].startswith("data:image/png;base64,")
    assert abs(site["width_m"] - round(integrations.world_meters(40.0, 18), 1)) < 0.2
    assert site["width_ft"] > site["width_m"]

    got = client.get(f"/api/projects/{pid}/site", headers=owner["headers"]).json()
    assert got["captured"] is True
    assert got["image_data_url"].startswith("data:image/png;base64,")

    # A viewer can look at the site but cannot capture or clear it.
    mate = make_user(client)
    invite = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "viewer"},
        headers=owner["headers"],
    ).json()
    assert client.post(f"/api/invites/{invite['id']}/accept", headers=mate["headers"]).status_code == 200
    assert (
        client.post(
            f"/api/projects/{pid}/site",
            json={"lat": 40.0, "lng": -80.0},
            headers=mate["headers"],
        ).status_code
        == 403
    )
    assert client.get(f"/api/projects/{pid}/site", headers=mate["headers"]).status_code == 200
    assert client.delete(f"/api/projects/{pid}/site", headers=mate["headers"]).status_code == 403

    assert client.delete(f"/api/projects/{pid}/site", headers=owner["headers"]).status_code == 200
    assert client.get(f"/api/projects/{pid}/site", headers=owner["headers"]).json() == {"captured": False}


# ---------- Email: settings, preview, digest, invites ----------


def test_email_settings_preview_digest_and_invites(client, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    fresh = make_user(client)
    make_project(client, fresh["headers"])
    preview = client.get("/api/notifications/digest-preview", headers=fresh["headers"]).json()
    assert preview["empty"] is True
    assert preview["total_events"] == 0
    assert preview["configured"] is False

    settings = client.get("/api/notifications/settings", headers=fresh["headers"]).json()
    assert settings["email_daily_digest"] is True
    r = client.put(
        "/api/notifications/settings",
        json={"email_daily_digest": False},
        headers=fresh["headers"],
    )
    assert r.json()["email_daily_digest"] is False
    assert (
        client.get("/api/notifications/settings", headers=fresh["headers"]).json()["email_daily_digest"]
        is False
    )
    client.put(
        "/api/notifications/settings", json={"email_daily_digest": True}, headers=fresh["headers"]
    )
    assert (
        client.post("/api/notifications/test-digest", json={}, headers=fresh["headers"]).status_code
        == 503
    )

    owner = make_user(client, "Owner")
    mate = make_user(client, "Mate")
    pid = make_project(client, owner["headers"])["id"]
    invite = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "estimator"},
        headers=owner["headers"],
    ).json()
    assert client.post(f"/api/invites/{invite['id']}/accept", headers=mate["headers"]).status_code == 200

    # The owner's own change is left out of the owner's digest.
    client.put(
        f"/api/projects/{pid}",
        json={"settings": {"wall_height_ft": 11}},
        headers=owner["headers"],
    )
    # A teammate change is included.
    client.put(
        f"/api/projects/{pid}",
        json={"settings": {"wall_height_ft": 12}},
        headers=mate["headers"],
    )
    preview = client.get("/api/notifications/digest-preview", headers=owner["headers"]).json()
    assert preview["empty"] is False
    assert preview["total_events"] >= 2
    assert mate["email"] in preview["html"]
    assert "updated the plan or settings" in preview["html"]
    assert owner["email"] not in preview["html"]

    # An estimator does not get a digest for a project they do not own or manage.
    mate_preview = client.get("/api/notifications/digest-preview", headers=mate["headers"]).json()
    assert mate_preview["empty"] is True

    sent = []

    def fake_send(to, subject, html_body):
        sent.append({"to": to, "subject": subject, "html": html_body})
        return {"sent": True, "id": "email_1"}

    monkeypatch.setenv("RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(integrations, "send_email", fake_send)

    r = client.post("/api/notifications/test-digest", json={}, headers=owner["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["sent"] is True
    assert r.json()["total_events"] >= 2
    assert sent[0]["to"] == owner["email"]
    assert "SiteForge daily digest" in sent[0]["subject"]
    assert mate["email"] in sent[0]["html"]

    # Invites include a link when email is configured.
    mate2 = make_user(client, "Mate2")
    r = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate2["email"], "role": "viewer"},
        headers=owner["headers"],
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["email_sent"] is True
    assert sent[-1]["to"] == mate2["email"]
    assert f"/invite/{body['id']}" in sent[-1]["html"]
