"""Layer settings: color, material, and visibility per building layer."""
from conftest import new_user


def test_layer_settings_save_and_validate(client, headers, project):
    pid = project["id"]

    r = client.put(
        f"/api/projects/{pid}",
        json={
            "settings": {
                "layers": {
                    "framing": {"visible": True, "color": "#AA8866", "material": "steel"},
                    "roofing": {"visible": False, "material": "standing_seam"},
                    "not_a_layer": {"visible": True},
                }
            }
        },
        headers=headers,
    )
    assert r.status_code == 200, r.text
    layers = r.json()["settings"]["layers"]
    assert layers["framing"] == {"visible": True, "color": "#aa8866", "material": "steel"}
    assert layers["roofing"] == {"visible": False, "material": "standing_seam"}
    assert "not_a_layer" not in layers

    # A partial update keeps the other values of the same layer.
    r = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"framing": {"visible": False}}}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["layers"]["framing"] == {
        "visible": False,
        "color": "#aa8866",
        "material": "steel",
    }

    bad_color = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"framing": {"color": "blue"}}}},
        headers=headers,
    )
    assert bad_color.status_code == 400

    bad_material = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"framing": {"material": "bad value!"}}}},
        headers=headers,
    )
    assert bad_material.status_code == 400

    bad_visible = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"framing": {"visible": "yes"}}}},
        headers=headers,
    )
    assert bad_visible.status_code == 400

    not_object = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": []}},
        headers=headers,
    )
    assert not_object.status_code == 400


def test_layers_in_share_link_and_history_restore(client, headers, project):
    pid = project["id"]
    first = {"visible": False, "color": "#aa3311", "material": "standing_seam"}
    r = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"roofing": first}}},
        headers=headers,
    )
    assert r.status_code == 200, r.text

    # The public share link shows the layers and still hides unit prices.
    token = client.post(f"/api/projects/{pid}/share", headers=headers).json()[
        "share_token"
    ]
    share = client.get(f"/api/share/{token}").json()
    assert share["settings"]["layers"]["roofing"] == first
    assert share["settings"]["wall_color"]
    assert "prices" not in share["settings"]

    # A teammate edit saves a version that holds the first layer settings.
    mate = new_user(client, name="Mate")
    invite = client.post(
        f"/api/projects/{pid}/members",
        json={"email": mate["email"], "role": "estimator"},
        headers=headers,
    ).json()
    assert client.post(f"/api/invites/{invite['id']}/accept", headers=mate["headers"]).status_code == 200
    r = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"wall_height_ft": 10}},
        headers=mate["headers"],
    )
    assert r.status_code == 200, r.text

    # The owner changes the layers again.
    r = client.put(
        f"/api/projects/{pid}",
        json={"settings": {"layers": {"roofing": {"color": "#22aa44", "visible": True}}}},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["layers"]["roofing"] == {
        "visible": True,
        "color": "#22aa44",
        "material": "standing_seam",
    }

    versions = client.get(
        f"/api/projects/{pid}/versions", headers=headers
    ).json()
    target = [
        v
        for v in versions
        if (v["settings"].get("layers") or {}).get("roofing") == first
    ]
    assert target, "expected a version with the first layer settings"
    r = client.post(
        f"/api/projects/{pid}/versions/{target[0]['id']}/restore",
        json={},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    restored = r.json()["project"]
    assert restored["settings"]["layers"]["roofing"] == first
    assert restored["settings"]["layers"]["roofing"]["material"] == "standing_seam"
    assert restored["settings"]["wall_height_ft"] == 10

    # The share link now shows the restored layers.
    share2 = client.get(f"/api/share/{token}").json()
    assert share2["settings"]["layers"]["roofing"] == first
    assert "prices" not in share2["settings"]
