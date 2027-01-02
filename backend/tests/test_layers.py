"""Layer settings: color, material, and visibility per building layer."""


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
