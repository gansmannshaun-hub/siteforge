"""AI plan vision routes.

A user uploads a floor plan image. The vision model returns the building
footprint and the interior walls. The user can apply the result to the plan.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import billing
import integrations
import store

ALLOWED_MEDIA = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
}
MAX_IMAGE_BYTES = 8 * 1024 * 1024


class DocumentIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    media_type: str = Field(min_length=3, max_length=60)
    image_base64: str = Field(min_length=16)


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_layout(raw: dict[str, Any]) -> dict[str, Any]:
    w = _num(raw.get("width_ft"))
    d = _num(raw.get("depth_ft"))
    if w is None or d is None or w <= 0 or d <= 0:
        summary = str(raw.get("summary") or "").strip()[:200]
        detail = "The AI could not find a floor plan in this image."
        if summary and summary.lower() != "no floor plan found":
            detail += f" ({summary})"
        raise HTTPException(502, detail)
    w = round(min(400.0, max(8.0, w)), 2)
    d = round(min(400.0, max(8.0, d)), 2)

    walls_in = raw.get("interior_walls")
    if not isinstance(walls_in, list):
        walls_in = []
    walls: list[dict[str, Any]] = []
    for item in walls_in[:500]:
        if not isinstance(item, dict):
            continue
        coords = [_num(item.get(k)) for k in ("x1", "y1", "x2", "y2")]
        if any(c is None for c in coords):
            continue
        x1, y1, x2, y2 = [float(c) for c in coords]
        x1 = min(w, max(0.0, x1))
        x2 = min(w, max(0.0, x2))
        y1 = min(d, max(0.0, y1))
        y2 = min(d, max(0.0, y2))
        if math.hypot(x2 - x1, y2 - y1) < 0.5:
            continue
        walls.append(
            {
                "id": f"w_ai_{len(walls) + 1}",
                "x1": round(x1, 2),
                "y1": round(y1, 2),
                "x2": round(x2, 2),
                "y2": round(y2, 2),
            }
        )

    rooms: list[dict[str, Any]] = []
    for item in (raw.get("rooms") or [])[:40] if isinstance(raw.get("rooms"), list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()[:60]
        if not name:
            continue
        area = _num(item.get("approx_sqft"))
        rooms.append({"name": name, "approx_sqft": round(area, 1) if area and area > 0 else 0})

    notes: list[str] = []
    if isinstance(raw.get("notes"), list):
        for note in raw["notes"][:10]:
            text = str(note).strip()[:300]
            if text:
                notes.append(text)

    summary = str(raw.get("summary") or "").strip()[:500]
    if not summary:
        summary = f"Floor plan: {w:g} ft x {d:g} ft with {len(walls)} interior walls."
    return {
        "summary": summary,
        "width_ft": w,
        "depth_ft": d,
        "interior_walls": walls,
        "rooms": rooms,
        "notes": notes,
    }


def doc_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "summary": row["summary"],
        "layout": json.loads(row["layout"]),
        "rooms": json.loads(row["rooms"]),
        "notes": json.loads(row["notes"]),
        "created_at": row["created_at"],
    }


def build_ai_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api")

    @router.get("/projects/{pid}/documents")
    def list_documents(pid: str, user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user)
            rows = conn.execute(
                "SELECT * FROM documents WHERE project_id = ? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()
        return [doc_to_dict(r) for r in rows]

    @router.post("/projects/{pid}/documents")
    def upload_document(
        pid: str, payload: DocumentIn, user: dict[str, Any] = Depends(get_current_user)
    ):
        media_type = ALLOWED_MEDIA.get(payload.media_type.strip().lower())
        if media_type is None:
            raise HTTPException(400, "Upload a PNG, JPG, or WebP plan image")
        try:
            raw_bytes = base64.b64decode(payload.image_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, "The image data is not valid base64")
        if not raw_bytes:
            raise HTTPException(400, "The image file is empty")
        if len(raw_bytes) > MAX_IMAGE_BYTES:
            raise HTTPException(400, "The image is too large (max 8 MB)")

        with db_conn() as conn:
            row, role = store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            billing.check_ai_quota(conn, user)
            owner_id = row["user_id"]

        result = integrations.analyze_plan_image(payload.image_base64, media_type)
        layout = normalize_layout(result)

        doc_id = str(uuid.uuid4())
        now = store.now_iso()
        filename = payload.filename.strip()[:200] or "plan.png"
        with db_conn() as conn:
            conn.execute(
                "INSERT INTO documents (id, project_id, user_id, filename, summary, layout, rooms, notes, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    doc_id,
                    pid,
                    user["id"],
                    filename,
                    layout["summary"],
                    json.dumps(
                        {
                            "width_ft": layout["width_ft"],
                            "depth_ft": layout["depth_ft"],
                            "interior_walls": layout["interior_walls"],
                        }
                    ),
                    json.dumps(layout["rooms"]),
                    json.dumps(layout["notes"]),
                    now,
                ),
            )
            # Count the upload against the plan of the project owner when a
            # teammate does the upload, so the quota matches the project plan.
            billing.add_ai_usage(conn, owner_id if owner_id != user["id"] else user["id"])
            store.log_activity(conn, pid, user["email"], "document.analyzed", filename)
            saved = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return doc_to_dict(saved)

    @router.post("/projects/{pid}/documents/{doc_id}/apply")
    def apply_document(
        pid: str, doc_id: str, user: dict[str, Any] = Depends(get_current_user)
    ):
        with db_conn() as conn:
            _, role = store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            doc = conn.execute(
                "SELECT * FROM documents WHERE id = ? AND project_id = ?", (doc_id, pid)
            ).fetchone()
            if doc is None:
                raise HTTPException(404, "Document not found")
            layout = json.loads(doc["layout"])
            plan = ctx.clean_plan(layout)
            now = ctx.now_iso()
            conn.execute(
                "UPDATE projects SET plan = ?, updated_at = ? WHERE id = ?",
                (json.dumps(plan), now, pid),
            )
            store.log_activity(conn, pid, user["email"], "document.applied", doc["filename"])
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
        return {"ok": True, "project": ctx.project_to_dict(row, role)}

    @router.delete("/projects/{pid}/documents/{doc_id}")
    def delete_document(
        pid: str, doc_id: str, user: dict[str, Any] = Depends(get_current_user)
    ):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            cur = conn.execute(
                "DELETE FROM documents WHERE id = ? AND project_id = ?", (doc_id, pid)
            )
            if cur.rowcount == 0:
                raise HTTPException(404, "Document not found")
        return {"ok": True}

    return router
