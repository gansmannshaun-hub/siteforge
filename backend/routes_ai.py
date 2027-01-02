"""AI plan vision routes.

A user uploads a floor plan image or PDF. The vision model returns the
building footprint and the interior walls. The user can apply the result
to the plan.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import uuid
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import billing
import integrations
import rate_limit
import store

ALLOWED_MEDIA = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
    "application/pdf": "application/pdf",
}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PDF_BYTES = 15 * 1024 * 1024


class DocumentIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    media_type: str = Field(min_length=3, max_length=60)
    image_base64: str = Field(min_length=16)


class ApplyIn(BaseModel):
    base_updated_at: Optional[str] = None


def _pdf_first_page_png(raw_bytes: bytes) -> bytes:
    """Turn the first page of a PDF into a PNG image. No network call."""
    try:
        import pymupdf
    except ImportError:
        raise HTTPException(
            503, "PDF support is not installed. Install pymupdf on the server."
        )
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception:
        raise HTTPException(400, "The PDF file could not be read")
    try:
        if doc.page_count == 0:
            raise HTTPException(400, "The PDF has no pages")
        page = doc[0]
        width = float(page.rect.width) or 1.0
        zoom = max(1.0, min(3.0, 1600.0 / width))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        png = pix.tobytes("png")
    finally:
        doc.close()
    if not png:
        raise HTTPException(400, "The PDF page could not be converted to an image")
    return png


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
        pid: str,
        request: Request,
        payload: DocumentIn,
        user: dict[str, Any] = Depends(get_current_user),
    ):
        rate_limit.check(request, "ai_upload", user_id=user["id"])
        media_type = ALLOWED_MEDIA.get(payload.media_type.strip().lower())
        if media_type is None:
            raise HTTPException(400, "Upload a PNG, JPG, WebP, or PDF plan file")
        try:
            raw_bytes = base64.b64decode(payload.image_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, "The file data is not valid base64")
        if not raw_bytes:
            raise HTTPException(400, "The file is empty")
        is_pdf = media_type == "application/pdf"
        max_bytes = MAX_PDF_BYTES if is_pdf else MAX_IMAGE_BYTES
        if len(raw_bytes) > max_bytes:
            if is_pdf:
                raise HTTPException(400, "The PDF is too large (max 15 MB)")
            raise HTTPException(400, "The image is too large (max 8 MB)")

        with db_conn() as conn:
            row, role = store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            billing.check_ai_quota(conn, user)
            owner_id = row["user_id"]

        if is_pdf:
            png = _pdf_first_page_png(raw_bytes)
            if len(png) > MAX_IMAGE_BYTES:
                raise HTTPException(
                    400,
                    "The first PDF page is too large after conversion. "
                    "Export a smaller image instead.",
                )
            image_b64 = base64.b64encode(png).decode("ascii")
            ai_media_type = "image/png"
        else:
            image_b64 = payload.image_base64
            ai_media_type = media_type

        result = integrations.analyze_plan_image(image_b64, ai_media_type)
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
        pid: str,
        doc_id: str,
        payload: ApplyIn = ApplyIn(),
        user: dict[str, Any] = Depends(get_current_user),
    ):
        with db_conn() as conn:
            row, role = store.get_project_row(conn, pid, user, store.EDIT_ROLES)
            if (
                payload.base_updated_at is not None
                and payload.base_updated_at != row["updated_at"]
            ):
                raise HTTPException(
                    409,
                    detail={
                        "message": "This project changed since you opened it. "
                        "Reload the latest version before you save.",
                        "current": ctx.project_to_dict(row, role),
                    },
                )
            doc = conn.execute(
                "SELECT * FROM documents WHERE id = ? AND project_id = ?", (doc_id, pid)
            ).fetchone()
            if doc is None:
                raise HTTPException(404, "Document not found")
            layout = json.loads(doc["layout"])
            plan = ctx.clean_plan(layout)
            store.save_plan_version(
                conn,
                row,
                f"Before AI plan apply ({doc['filename']})",
                user["email"],
                actor_id=user["id"],
            )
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
