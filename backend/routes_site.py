"""Site capture routes: geocode an address, fetch a satellite image of the lot
from Google Static Maps, and keep it with the project."""
from __future__ import annotations

import base64
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import integrations
import rate_limit
import store


class SiteCaptureIn(BaseModel):
    address: Optional[str] = Field(default=None, max_length=200)
    lat: Optional[float] = Field(default=None, ge=-85, le=85)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
    zoom: int = Field(default=18, ge=10, le=21)


def site_to_dict(row: Any) -> dict[str, Any]:
    width_m = float(row["width_m"])
    b64 = row["image_b64"]
    return {
        "captured": True,
        "lat": row["lat"],
        "lng": row["lng"],
        "zoom": row["zoom"],
        "address": row["address"],
        "width_m": round(width_m, 1),
        "width_ft": round(width_m * 3.280839895, 1),
        "image_data_url": f"data:image/png;base64,{b64}",
        "captured_at": row["captured_at"],
    }


def build_site_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api")

    @router.get("/projects/{pid}/site")
    def get_site(pid: str, user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user)
            row = conn.execute(
                "SELECT * FROM sites WHERE project_id = ?", (pid,)
            ).fetchone()
        if row is None:
            return {"captured": False}
        return site_to_dict(row)

    @router.post("/projects/{pid}/site")
    def capture_site(
        pid: str,
        request: Request,
        payload: SiteCaptureIn,
        user: dict[str, Any] = Depends(get_current_user),
    ):
        rate_limit.check(request, "site_capture", user_id=user["id"])
        address = (payload.address or "").strip()
        lat, lng = payload.lat, payload.lng
        if lat is None or lng is None:
            if not address:
                raise HTTPException(400, "Enter an address, or enter latitude and longitude")
            lat, lng, formatted = integrations.google_geocode(address)
            if not address:
                address = formatted
        with db_conn() as conn:
            store.get_project_row(conn, pid, user, store.EDIT_ROLES)

        image = integrations.google_static_map(float(lat), float(lng), payload.zoom)
        width_m = integrations.world_meters(float(lat), payload.zoom)
        b64 = base64.b64encode(image).decode("ascii")
        now = ctx.now_iso()
        with db_conn() as conn:
            conn.execute(
                "INSERT INTO sites (project_id, lat, lng, zoom, address, image_b64, width_m, captured_at) "
                "VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(project_id) DO UPDATE SET lat=excluded.lat, lng=excluded.lng, "
                "zoom=excluded.zoom, address=excluded.address, image_b64=excluded.image_b64, "
                "width_m=excluded.width_m, captured_at=excluded.captured_at",
                (
                    pid,
                    float(lat),
                    float(lng),
                    payload.zoom,
                    address[:200],
                    b64,
                    width_m,
                    now,
                ),
            )
            store.log_activity(
                conn,
                pid,
                user["email"],
                "site.captured",
                address or f"{lat:.5f}, {lng:.5f}",
            )
            row = conn.execute(
                "SELECT * FROM sites WHERE project_id = ?", (pid,)
            ).fetchone()
        return site_to_dict(row)

    @router.delete("/projects/{pid}/site")
    def clear_site(pid: str, user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            cur = conn.execute("DELETE FROM sites WHERE project_id = ?", (pid,))
            if cur.rowcount:
                store.log_activity(conn, pid, user["email"], "site.cleared")
        return {"ok": True, "captured": False}

    return router
