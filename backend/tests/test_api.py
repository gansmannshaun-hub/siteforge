"""API flow tests for SiteForge.

Each test uses its own fresh user and the temporary database from conftest.
"""
import json


# ---------- Health and auth ----------

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_register_login_and_me(client, user):
    r = client.post(
        "/api/auth/login",
        json={"email": user["email"], "password": user["password"]},
    )
    assert r.status_code == 200
    token = r.json()["token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["email"] == user["email"]


def test_bad_login_and_missing_token(client, user):
    r = client.post(
        "/api/auth/login",
        json={"email": user["email"], "password": "WrongPass123!"},
    )
    assert r.status_code == 401
    assert client.get("/api/projects").status_code == 401
    assert (
        client.get("/api/projects", headers={"Authorization": "Bearer not-a-token"}).status_code
        == 401
    )


def test_register_rejects_duplicate_and_short_password(client, user):
    r = client.post(
        "/api/auth/register",
        json={"name": "Dup", "email": user["email"], "password": "TestPass123!"},
    )
    assert r.status_code == 400
    r = client.post(
        "/api/auth/register",
        json={"name": "Short", "email": "short@example.com", "password": "short"},
    )
    assert r.status_code in (400, 422)


# ---------- Project flow ----------

def test_project_create_list_get_update_delete(client, headers, project):
    pid = project["id"]
    assert project["plan"]["width_ft"] == 30
    assert project["plan"]["depth_ft"] == 20

    r = client.get("/api/projects", headers=headers)
    assert r.status_code == 200
    assert any(p["id"] == pid for p in r.json())

    plan = {
        "width_ft": 30,
        "depth_ft": 20,
        "interior_walls": [{"id": "w1", "x1": 10, "y1": 0, "x2": 10, "y2": 20}],
    }
    settings = {"wall_height_ft": 10, "roof_type": "hip", "roof_pitch": 8}
    r = client.put(
        f"/api/projects/{pid}",
        json={"name": "Renamed House", "plan": plan, "settings": settings},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Renamed House"
    assert body["plan"]["interior_walls"][0]["id"] == "w1"
    assert body["settings"]["roof_type"] == "hip"

    r = client.get(f"/api/projects/{pid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed House"

    assert client.delete(f"/api/projects/{pid}", headers=headers).status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=headers).status_code == 404
    assert client.delete(f"/api/projects/{pid}", headers=headers).status_code == 404


def test_validation_errors(client, headers, project):
    pid = project["id"]
    assert (
        client.put(
            f"/api/projects/{pid}",
            json={"settings": {"wall_height_ft": 99}},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        client.put(
            f"/api/projects/{pid}",
            json={"settings": {"roof_type": "dome"}},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        client.put(
            f"/api/projects/{pid}",
            json={"plan": {"width_ft": 2, "depth_ft": 20}},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        client.put(
            f"/api/projects/{pid}",
            json={"plan": {"width_ft": 30, "depth_ft": 20, "interior_walls": [{"x1": "a"}]}},
            headers=headers,
        ).status_code
        == 400
    )


# ---------- Takeoff ----------

def test_takeoff_quantities_and_prices(client, headers, project):
    pid = project["id"]
    plan = {
        "width_ft": 30,
        "depth_ft": 20,
        "interior_walls": [{"id": "w1", "x1": 10, "y1": 0, "x2": 10, "y2": 20}],
    }
    r = client.put(
        f"/api/projects/{pid}",
        json={"plan": plan, "settings": {"wall_height_ft": 10}},
        headers=headers,
    )
    assert r.status_code == 200

    r = client.get(f"/api/projects/{pid}/takeoff", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert len(data["rows"]) == 8
    assert data["stats"]["floor_area_sqft"] == 600
    assert data["stats"]["interior_wall_length_ft"] == 20
    assert data["total"] > 0
    keys = {row["key"] for row in data["rows"]}
    assert {"concrete", "stud", "drywall", "shingles"} <= keys

    r = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"prices": {"drywall": 0.99}}},
        headers=headers,
    )
    assert r.status_code == 200
    data2 = client.get(f"/api/projects/{pid}/takeoff", headers=headers).json()
    drywall = [row for row in data2["rows"] if row["key"] == "drywall"][0]
    assert drywall["unit_price"] == 0.99
    assert data2["total"] != data["total"]


def test_takeoff_csv_export(client, headers, project):
    r = client.get(f"/api/projects/{project['id']}/takeoff.csv", headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.startswith("Item,Quantity,Unit")
    assert "Concrete slab" in r.text
    assert "Total" in r.text


# ---------- Share link ----------

def test_share_link_is_public_and_hides_private_data(client, headers, project):
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/share", headers=headers)
    assert r.status_code == 200
    token = r.json()["share_token"]

    r = client.get(f"/api/share/{token}")  # no auth header
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Test House"
    assert "prices" not in body["settings"]
    assert "email" not in json.dumps(body).lower()
    assert body["stats"]["floor_area_sqft"] == 600

    assert client.get("/api/share/not-a-real-token").status_code == 404
    assert client.delete(f"/api/projects/{pid}/share", headers=headers).status_code == 200
    assert client.get(f"/api/share/{token}").status_code == 404


# ---------- Access control ----------

def test_other_user_cannot_read_or_change_project(client, project, headers, other_headers):
    pid = project["id"]
    assert client.get(f"/api/projects/{pid}", headers=other_headers).status_code == 403
    assert (
        client.put(
            f"/api/projects/{pid}", json={"name": "Hacked"}, headers=other_headers
        ).status_code
        == 403
    )
    assert client.delete(f"/api/projects/{pid}", headers=other_headers).status_code == 403
    assert (
        client.get(f"/api/projects/{pid}/takeoff", headers=other_headers).status_code == 403
    )
    assert (
        client.get(f"/api/projects/{pid}/takeoff.csv", headers=other_headers).status_code
        == 403
    )
    assert (
        client.post(f"/api/projects/{pid}/share", headers=other_headers).status_code == 403
    )
    assert (
        client.delete(f"/api/projects/{pid}/share", headers=other_headers).status_code == 403
    )
    # Owner can still read it.
    assert client.get(f"/api/projects/{pid}", headers=headers).status_code == 200
