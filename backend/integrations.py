"""Calls to outside services for SiteForge.

Each function reads its key from the environment at call time. When a key is
missing, the function raises HTTPException(503) with a short message that says
which variable to set. No key is ever written in the code.

Services:
  - OpenAI vision (OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL)
  - Google Maps (GOOGLE_MAPS_API_KEY) - geocode, satellite image
  - Resend email (RESEND_API_KEY, RESEND_FROM, RESEND_BASE_URL)
  - Stripe billing (STRIPE_API_KEY, STRIPE_WEBHOOK_SECRET)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import time
from typing import Any, Optional

import httpx
from fastapi import HTTPException

EARTH_PIXEL_BASE = 156543.03392  # meters per pixel at zoom 0, at the equator
STATIC_SIZE_PX = 640
STATIC_SCALE = 2


def _env(name: str, default: str = "") -> str:
    return (os_environ(name) or default).strip()


def os_environ(name: str) -> str:
    import os

    return os.environ.get(name, "")


def public_app_url() -> str:
    """The public web address of the app, with no trailing slash.

    APP_URL wins. Render sets RENDER_EXTERNAL_URL, so a Render deploy works
    without also setting APP_URL.
    """
    return (
        _env("APP_URL") or _env("RENDER_EXTERNAL_URL") or "http://localhost:5173"
    ).rstrip("/")


# ============================ OpenAI vision ============================

PLAN_PROMPT = """You read a construction floor plan image and return the frame of the building
and its interior walls as numbers in feet.

Return STRICT JSON only (no prose, no markdown) with this schema:
{
  "summary": "1-2 sentence description of the plan",
  "width_ft": <overall building width in feet>,
  "depth_ft": <overall building depth in feet>,
  "rooms": [{"name": "KITCHEN", "approx_sqft": <number>}],
  "interior_walls": [{"x1": <feet>, "y1": <feet>, "x2": <feet>, "y2": <feet>}],
  "notes": ["short note about scale, dimension callouts, or low confidence"]
}

Rules:
- Origin (0,0) is the TOP-LEFT corner of the building footprint. +x goes right,
  +y goes down. All coordinates are in real-world feet.
- width_ft and depth_ft are the overall exterior footprint. They must be
  between 8 and 400 feet.
- interior_walls are the walls INSIDE the footprint only. Do NOT list the four
  exterior walls. Put every wall point inside [0, width_ft] x [0, depth_ft].
- Use printed dimensions or a scale callout when you can see one. If you cannot,
  infer from standard sizes (a door is about 3 ft, a bedroom about 12 ft).
- List every interior wall you can see, up to 200 walls. Split a wall at a door
  opening only if the drawing clearly shows it. Keep axis-aligned walls
  axis-aligned. Snap endpoints to 0.25 ft.
- If the image is not a floor plan or no layout is visible, return
  {"summary": "No floor plan found", "width_ft": 0, "depth_ft": 0,
   "interior_walls": [], "rooms": [], "notes": []}.
- Output JSON only."""


def ai_configured() -> bool:
    return bool(_env("OPENAI_API_KEY"))


def _strip_code_fence(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t)
    return t.strip()


def parse_json_object(text: str) -> Optional[dict[str, Any]]:
    cleaned = _strip_code_fence(text)
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", cleaned)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


def analyze_plan_image(image_b64: str, media_type: str) -> dict[str, Any]:
    key = _env("OPENAI_API_KEY")
    if not key:
        raise HTTPException(
            503, "AI vision is not configured. Set OPENAI_API_KEY on the server."
        )
    base = _env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = _env("OPENAI_MODEL", "gpt-4o")
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You are an architectural plan analyst. You output only valid JSON.",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PLAN_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{media_type};base64,{image_b64}"},
                    },
                ],
            },
        ],
        "temperature": 0,
        "max_tokens": 3000,
    }
    try:
        with httpx.Client(timeout=90) as client:
            r = client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=body,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"AI service could not be reached: {str(exc)[:160]}")
    if r.status_code != 200:
        raise HTTPException(
            502, f"AI service returned HTTP {r.status_code}: {r.text[:160]}"
        )
    try:
        content = r.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "AI service returned an unexpected response")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    data = parse_json_object(content if isinstance(content, str) else str(content))
    if data is None:
        raise HTTPException(502, "The AI reply was not valid JSON. Try again.")
    return data


# ============================ Google Maps ============================


def maps_configured() -> bool:
    return bool(_env("GOOGLE_MAPS_API_KEY") or _env("GOOGLE_MAPS_SERVER_KEY"))


def _maps_key() -> str:
    return _env("GOOGLE_MAPS_API_KEY") or _env("GOOGLE_MAPS_SERVER_KEY")


def world_meters(lat: float, zoom: int, size_px: int = STATIC_SIZE_PX) -> float:
    mpp = EARTH_PIXEL_BASE * math.cos(math.radians(lat)) / (2 ** zoom)
    return size_px * mpp


def google_geocode(address: str) -> tuple[float, float, str]:
    key = _maps_key()
    if not key:
        raise HTTPException(
            503, "Google Maps is not configured. Set GOOGLE_MAPS_API_KEY on the server."
        )
    try:
        with httpx.Client(timeout=20) as client:
            r = client.get(
                "https://maps.googleapis.com/maps/api/geocode/json",
                params={"address": address, "key": key},
            )
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, f"Google Geocoding failed: {str(exc)[:160]}")
    if r.status_code != 200 or data.get("status") != "OK" or not data.get("results"):
        raise HTTPException(
            502,
            "Google could not find this address. Check it, or enter latitude and "
            f"longitude. ({data.get('status', r.status_code)})",
        )
    top = data["results"][0]
    loc = top["geometry"]["location"]
    return float(loc["lat"]), float(loc["lng"]), top.get("formatted_address", address)


def google_static_map(lat: float, lng: float, zoom: int) -> bytes:
    key = _maps_key()
    if not key:
        raise HTTPException(
            503, "Google Maps is not configured. Set GOOGLE_MAPS_API_KEY on the server."
        )
    params = {
        "center": f"{lat},{lng}",
        "zoom": str(zoom),
        "size": f"{STATIC_SIZE_PX}x{STATIC_SIZE_PX}",
        "scale": str(STATIC_SCALE),
        "maptype": "satellite",
        "key": key,
    }
    try:
        with httpx.Client(timeout=30) as client:
            r = client.get("https://maps.googleapis.com/maps/api/staticmap", params=params)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Google Static Maps failed: {str(exc)[:160]}")
    ctype = r.headers.get("content-type", "")
    if r.status_code != 200 or not ctype.startswith("image/") or not r.content:
        body = r.text[:200] if "json" in ctype or "text" in ctype else "<no image>"
        raise HTTPException(
            502, f"Google Static Maps failed: HTTP {r.status_code} - {body}"
        )
    return r.content


# ============================ Resend email ============================


def email_configured() -> bool:
    return bool(_env("RESEND_API_KEY"))


def email_sender() -> str:
    return _env("RESEND_FROM", "onboarding@resend.dev")


def send_email(to: str, subject: str, html_body: str) -> dict[str, Any]:
    key = _env("RESEND_API_KEY")
    if not key:
        return {"sent": False, "error": "Email service is not configured"}
    base = _env("RESEND_BASE_URL", "https://api.resend.com").rstrip("/")
    try:
        with httpx.Client(timeout=20) as client:
            r = client.post(
                f"{base}/emails",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "from": email_sender(),
                    "to": [to],
                    "subject": subject,
                    "html": html_body,
                },
            )
        if r.status_code >= 400:
            return {"sent": False, "error": f"Resend HTTP {r.status_code}: {r.text[:160]}"}
        data = r.json() if r.content else {}
        return {"sent": True, "id": data.get("id")}
    except (httpx.HTTPError, ValueError) as exc:
        return {"sent": False, "error": str(exc)[:160]}


# ============================ Stripe ============================


def stripe_key() -> str:
    return _env("STRIPE_API_KEY")


def stripe_configured() -> bool:
    key = stripe_key()
    return key.startswith(("sk_test_", "sk_live_"))


def stripe_request(method: str, path: str, data: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    key = stripe_key()
    if not key:
        raise HTTPException(
            503, "Billing is not configured. Set STRIPE_API_KEY on the server."
        )
    if not key.startswith(("sk_test_", "sk_live_")):
        raise HTTPException(
            503,
            "Billing is not configured: STRIPE_API_KEY must be a secret key that "
            "starts with sk_test_ or sk_live_.",
        )
    try:
        with httpx.Client(timeout=30) as client:
            r = client.request(
                method.upper(),
                f"https://api.stripe.com/v1{path}",
                auth=(key, ""),
                data=data or {},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Stripe could not be reached: {str(exc)[:160]}")
    body: Any
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400:
        detail = ""
        if isinstance(body, dict):
            detail = (body.get("error") or {}).get("message", "") or body.get("message", "")
        raise HTTPException(502, f"Stripe error: {(detail or r.text)[:200]}")
    return body if isinstance(body, dict) else {}


def stripe_verify_webhook(payload: bytes, sig_header: str, secret: str) -> dict[str, Any]:
    """Check the Stripe-Signature header and return the parsed event."""
    if not sig_header:
        raise HTTPException(400, "Missing Stripe-Signature header")
    parts: dict[str, list[str]] = {}
    for item in sig_header.split(","):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        parts.setdefault(k.strip(), []).append(v.strip())
    timestamp = (parts.get("t") or [""])[0]
    signatures = parts.get("v1") or []
    if not timestamp or not signatures:
        raise HTTPException(400, "Invalid Stripe signature")
    try:
        if abs(time.time() - int(timestamp)) > 300:
            raise HTTPException(400, "Stripe signature timestamp is too old")
    except ValueError:
        raise HTTPException(400, "Invalid Stripe signature")
    signed = timestamp.encode("utf-8") + b"." + payload
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise HTTPException(400, "Invalid Stripe signature")
    try:
        event = json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid Stripe event body")
    if not isinstance(event, dict):
        raise HTTPException(400, "Invalid Stripe event body")
    return event
