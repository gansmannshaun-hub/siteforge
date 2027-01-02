"""Team roles routes: members, invites, and the activity feed.

Roles:
  owner      - the user who made the project. Full access.
  pm         - project manager. Can edit the project and manage members.
  estimator  - can edit the plan, settings, takeoff, AI plans, and site.
  viewer     - read-only.
"""
from __future__ import annotations

import html
import os
import re
import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import integrations
import rate_limit
import store

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class MemberInviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    role: str = Field(default="estimator", max_length=20)


class MemberPatchIn(BaseModel):
    role: str = Field(max_length=20)


def _app_url() -> str:
    return integrations.public_app_url()


def _member_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "role": row["role"],
        "invited_by": row["invited_by"],
        "invited_at": row["invited_at"],
        "accepted": bool(row["accepted"]),
        "accepted_at": row["accepted_at"],
        "invite_url": f"{_app_url()}/invite/{row['id']}",
    }


def build_team_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api")

    @router.get("/projects/{pid}/members")
    def list_members(pid: str, user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            _, role = store.get_project_row(conn, pid, user)
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            owner = conn.execute(
                "SELECT email, name FROM users WHERE id = ?", (row["user_id"],)
            ).fetchone()
            members = conn.execute(
                "SELECT * FROM project_members WHERE project_id = ? ORDER BY invited_at DESC",
                (pid,),
            ).fetchall()
        return {
            "your_role": role,
            "owner": {
                "email": owner["email"] if owner else "",
                "name": owner["name"] if owner else "",
                "role": "owner",
            },
            "members": [_member_dict(m) for m in members],
        }

    @router.post("/projects/{pid}/members")
    def invite_member(
        pid: str,
        request: Request,
        payload: MemberInviteIn,
        user: dict[str, Any] = Depends(get_current_user),
    ):
        rate_limit.check(request, "invite", user_id=user["id"])
        if not user.get("email_verified"):
            raise HTTPException(
                403, "Verify your email address before you invite teammates."
            )
        role = payload.role.strip().lower()
        if role not in store.INVITE_ROLES:
            raise HTTPException(400, "Role must be pm, estimator, or viewer")
        email = payload.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Enter a valid email address")
        with db_conn() as conn:
            row, _ = store.get_project_row(conn, pid, user, store.MANAGE_ROLES)
            owner = conn.execute(
                "SELECT email FROM users WHERE id = ?", (row["user_id"],)
            ).fetchone()
            if owner and owner["email"].lower() == email:
                raise HTTPException(400, "The project owner is already a member")
            existing = conn.execute(
                "SELECT id FROM project_members WHERE project_id = ? AND email = ?",
                (pid, email),
            ).fetchone()
            if existing:
                raise HTTPException(400, "This email is already invited or a member")
            token = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO project_members (id, project_id, email, role, invited_by, invited_at) "
                "VALUES (?,?,?,?,?,?)",
                (token, pid, email, role, user["email"].lower(), store.now_iso()),
            )
            store.log_activity(
                conn, pid, user["email"], "member.invited", f"{email} as {role}"
            )
            member = conn.execute(
                "SELECT * FROM project_members WHERE id = ?", (token,)
            ).fetchone()
            project_name = row["name"]
        member_dict = _member_dict(member)
        email_sent = False
        if integrations.email_configured():
            link = member_dict["invite_url"]
            body = (
                f"<p>{html.escape(user.get('name') or user['email'])} invited you to "
                f"<b>{html.escape(project_name)}</b> on SiteForge as <b>{role}</b>.</p>"
                f"<p><a href=\"{html.escape(link)}\">Open the invite</a></p>"
                f"<p>If you do not have an account, create one with this email address: "
                f"{html.escape(email)}.</p>"
            )
            result = integrations.send_email(
                email, f"SiteForge invite: {project_name}", body
            )
            email_sent = bool(result.get("sent"))
        return {**member_dict, "email_sent": email_sent}

    @router.patch("/projects/{pid}/members/{member_id}")
    def change_member_role(
        pid: str,
        member_id: str,
        payload: MemberPatchIn,
        user: dict[str, Any] = Depends(get_current_user),
    ):
        role = payload.role.strip().lower()
        if role not in store.INVITE_ROLES:
            raise HTTPException(400, "Role must be pm, estimator, or viewer")
        with db_conn() as conn:
            store.get_project_row(conn, pid, user, store.MANAGE_ROLES)
            member = conn.execute(
                "SELECT * FROM project_members WHERE id = ? AND project_id = ?",
                (member_id, pid),
            ).fetchone()
            if member is None:
                raise HTTPException(404, "Member not found")
            conn.execute(
                "UPDATE project_members SET role = ? WHERE id = ?", (role, member_id)
            )
            store.log_activity(
                conn, pid, user["email"], "member.role_changed", f"{member['email']} is now {role}"
            )
        return {"ok": True, "role": role}

    @router.delete("/projects/{pid}/members/{member_id}")
    def remove_member(
        pid: str, member_id: str, user: dict[str, Any] = Depends(get_current_user)
    ):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user, store.MANAGE_ROLES)
            member = conn.execute(
                "SELECT * FROM project_members WHERE id = ? AND project_id = ?",
                (member_id, pid),
            ).fetchone()
            if member is None:
                raise HTTPException(404, "Member not found")
            conn.execute("DELETE FROM project_members WHERE id = ?", (member_id,))
            store.log_activity(
                conn, pid, user["email"], "member.removed", member["email"]
            )
        return {"ok": True}

    @router.get("/invites/{token}")
    def get_invite(token: str):
        with db_conn() as conn:
            member = conn.execute(
                "SELECT * FROM project_members WHERE id = ?", (token,)
            ).fetchone()
            if member is None:
                raise HTTPException(404, "Invite not found or was removed")
            project = conn.execute(
                "SELECT name FROM projects WHERE id = ?", (member["project_id"],)
            ).fetchone()
            inviter = conn.execute(
                "SELECT name, email FROM users WHERE email = ?", (member["invited_by"],)
            ).fetchone()
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?", (member["email"],)
            ).fetchone()
        return {
            "token": token,
            "email": member["email"],
            "role": member["role"],
            "project_id": member["project_id"],
            "project_name": (project["name"] if project else "(unknown project)"),
            "invited_by_name": (
                (inviter["name"] or inviter["email"]) if inviter else "A teammate"
            ),
            "accepted": bool(member["accepted"]),
            "needs_signup": existing is None,
        }

    @router.post("/invites/{token}/accept")
    def accept_invite(token: str, user: dict[str, Any] = Depends(get_current_user)):
        if not user.get("email_verified"):
            raise HTTPException(
                403, "Verify your email address before you accept an invite."
            )
        with db_conn() as conn:
            member = conn.execute(
                "SELECT * FROM project_members WHERE id = ?", (token,)
            ).fetchone()
            if member is None:
                raise HTTPException(404, "Invite not found")
            if member["email"].lower() != user["email"].lower():
                raise HTTPException(403, "This invite was sent to a different email address")
            if member["accepted"]:
                return {
                    "ok": True,
                    "already_accepted": True,
                    "project_id": member["project_id"],
                }
            conn.execute(
                "UPDATE project_members SET accepted = 1, accepted_at = ? WHERE id = ?",
                (store.now_iso(), token),
            )
            store.log_activity(
                conn,
                member["project_id"],
                user["email"],
                "member.accepted",
                f"{user['email']} as {member['role']}",
            )
        return {
            "ok": True,
            "already_accepted": False,
            "project_id": member["project_id"],
        }

    @router.get("/projects/{pid}/activity")
    def project_activity(
        pid: str, limit: int = 50, user: dict[str, Any] = Depends(get_current_user)
    ):
        with db_conn() as conn:
            store.get_project_row(conn, pid, user)
            rows = conn.execute(
                "SELECT * FROM activity WHERE project_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (pid, max(1, min(int(limit or 50), 200))),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "user_email": r["user_email"],
                "action": r["action"],
                "target_name": r["target_name"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    return router
