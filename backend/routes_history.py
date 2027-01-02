"""Plan version history routes: list snapshots and restore one."""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

import store


class RestoreIn(BaseModel):
    base_updated_at: Optional[str] = None


def version_to_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "label": row["label"],
        "user_email": row["user_email"],
        "created_at": row["created_at"],
        "plan": json.loads(row["plan"]),
        "settings": json.loads(row["settings"]),
    }


def build_history_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api")

    @router.get("/projects/{pid}/versions")
    def list_versions(
        pid: str,
        limit: int = 30,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> list[dict[str, Any]]:
        with db_conn() as conn:
            store.get_project_row(conn, pid, user)
            rows = conn.execute(
                "SELECT * FROM plan_versions WHERE project_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (pid, max(1, min(int(limit or 30), 50))),
            ).fetchall()
        return [version_to_dict(r) for r in rows]

    @router.post("/projects/{pid}/versions/{vid}/restore")
    def restore_version(
        pid: str,
        vid: str,
        payload: RestoreIn = RestoreIn(),
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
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
            version = conn.execute(
                "SELECT * FROM plan_versions WHERE id = ? AND project_id = ?",
                (vid, pid),
            ).fetchone()
            if version is None:
                raise HTTPException(404, "Version not found")
            plan = ctx.clean_plan(json.loads(version["plan"]))
            settings = ctx.clean_settings(json.loads(version["settings"]), {})
            store.save_plan_version(
                conn,
                row,
                f"Before restore by {user['email']}",
                user["email"],
                actor_id=user["id"],
            )
            now = ctx.now_iso()
            conn.execute(
                "UPDATE projects SET plan = ?, settings = ?, updated_at = ? WHERE id = ?",
                (json.dumps(plan), json.dumps(settings), now, pid),
            )
            store.log_activity(
                conn,
                pid,
                user["email"],
                "plan.restored",
                version["label"] or "earlier version",
            )
            new_row = conn.execute(
                "SELECT * FROM projects WHERE id = ?", (pid,)
            ).fetchone()
        return {"ok": True, "project": ctx.project_to_dict(new_row, role)}

    return router
