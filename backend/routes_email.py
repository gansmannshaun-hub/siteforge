"""Email routes: daily activity digest via Resend, plus the once-a-day sender.

Env:
  RESEND_API_KEY   key from resend.com. When empty, email is skipped.
  RESEND_FROM      sender address (default onboarding@resend.dev)
  DIGEST_HOUR_UTC  hour of the day to send (default 8)

The digest covers projects where the user is owner or pm, and only events
from other people in the last 24 hours. Each user can turn it off in settings.
"""
from __future__ import annotations

import asyncio
import html
import os
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import integrations
import observability
import rate_limit
import store

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ACTION_LABELS = {
    "project.created": "created the project",
    "project.updated": "updated the project details",
    "plan.updated": "updated the plan or settings",
    "project.shared": "created a share link",
    "project.unshared": "revoked the share link",
    "member.invited": "invited a teammate",
    "member.accepted": "joined the project",
    "member.role_changed": "changed a teammate role",
    "member.removed": "removed a teammate",
    "document.analyzed": "uploaded and analyzed a plan",
    "document.applied": "applied an AI plan to the project",
    "site.captured": "captured a satellite site image",
    "site.cleared": "removed the site image",
}


class SettingsIn(BaseModel):
    email_daily_digest: bool


class TestDigestIn(BaseModel):
    to: Optional[str] = None


def digest_hour_utc() -> int:
    try:
        return max(0, min(23, int(os.environ.get("DIGEST_HOUR_UTC", "8"))))
    except ValueError:
        return 8


def fmt_action(action: str) -> str:
    return ACTION_LABELS.get(action, action.replace("_", " ").replace(".", " "))


def gather_user_digest(conn, user: dict[str, Any]) -> dict[str, Any]:
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    owned = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM projects WHERE user_id = ?", (user["id"],)
        ).fetchall()
    ]
    pm = [
        r["project_id"]
        for r in conn.execute(
            "SELECT project_id FROM project_members "
            "WHERE email = ? AND role = 'pm' AND accepted = 1",
            (user["email"].lower(),),
        ).fetchall()
    ]
    project_ids = list(dict.fromkeys(owned + pm))
    if not project_ids:
        return {"per_project": [], "total_events": 0, "empty": True}

    marks = ",".join("?" for _ in project_ids)
    rows = conn.execute(
        "SELECT a.project_id, a.user_email, a.action, a.target_name, a.created_at, "
        "p.name AS project_name FROM activity a JOIN projects p ON p.id = a.project_id "
        f"WHERE a.project_id IN ({marks}) AND a.user_email != ? "
        "AND datetime(a.created_at) >= datetime(?) "
        "ORDER BY a.created_at DESC LIMIT 500",
        (*project_ids, user["email"].lower(), since),
    ).fetchall()
    if not rows:
        return {"per_project": [], "total_events": 0, "empty": True}

    by_project: dict[str, dict[str, Any]] = {}
    for r in rows:
        bucket = by_project.setdefault(
            r["project_id"],
            {"id": r["project_id"], "name": r["project_name"], "events": []},
        )
        ts = r["created_at"] or ""
        bucket["events"].append(
            {
                "actor": r["user_email"],
                "action": fmt_action(r["action"]),
                "target_name": r["target_name"] or "",
                "when": ts[11:16] if len(ts) >= 16 else ts,
            }
        )
    return {
        "per_project": list(by_project.values()),
        "total_events": len(rows),
        "empty": False,
    }


def render_digest_html(
    user_name: str, day_label: str, per_project: list[dict[str, Any]], empty: bool
) -> str:
    safe_name = html.escape(user_name or "there")
    safe_day = html.escape(day_label)
    if empty:
        body = (
            '<tr><td style="padding:24px 32px;color:#999;font-family:monospace;'
            'font-size:13px;">Quiet day - nothing new on your projects in the last '
            "24 hours.</td></tr>"
        )
    else:
        blocks = []
        for project in per_project:
            lines = []
            for evt in project["events"][:20]:
                actor = html.escape(evt["actor"])
                action = html.escape(evt["action"])
                target = html.escape(evt.get("target_name") or "")
                when = html.escape(evt["when"])
                target_html = f' <span style="color:#bbb">{target}</span>' if target else ""
                lines.append(
                    '<tr><td style="padding:6px 0;border-bottom:1px solid #1a1a1a;'
                    'color:#ddd;font-family:monospace;font-size:12px;">'
                    f'<span style="color:#ffcc00">{actor}</span> {action}{target_html}'
                    f'<span style="color:#555;float:right">{when} UTC</span></td></tr>'
                )
            more = len(project["events"]) - 20
            if more > 0:
                lines.append(
                    '<tr><td style="padding-top:6px;color:#666;font-family:monospace;'
                    f'font-size:11px;">+ {more} more</td></tr>'
                )
            blocks.append(
                '<tr><td style="padding:20px 32px 8px;">'
                '<div style="font-family:Georgia,serif;font-size:18px;color:#fff;'
                f'margin-bottom:10px;">{html.escape(project["name"])}</div>'
                f'<table width="100%" cellpadding="0" cellspacing="0">{"".join(lines)}</table>'
                "</td></tr>"
            )
        body = "".join(blocks)

    return (
        '<!doctype html><html><head><meta charset="utf-8"><title>SiteForge digest</title>'
        "</head><body style=\"margin:0;padding:0;background:#0a0a0a;color:#eee;"
        'font-family:-apple-system,BlinkMacSystemFont,sans-serif;">'
        '<table width="100%" cellpadding="0" cellspacing="0" style="background:#0a0a0a;">'
        '<tr><td align="center"><table width="600" cellpadding="0" cellspacing="0" '
        'style="background:#0f0f0f;border:1px solid #1f1f1f;">'
        '<tr><td style="padding:24px 32px;border-bottom:1px solid #1f1f1f;">'
        '<div style="font-family:monospace;font-size:10px;letter-spacing:2px;color:#ffcc00;">'
        "// SITEFORGE · DAILY DIGEST</div>"
        '<div style="font-family:Georgia,serif;font-size:26px;color:#fff;margin-top:4px;">'
        f"Hi {safe_name}, here is what changed {safe_day}.</div></td></tr>"
        f"{body}"
        '<tr><td style="padding:24px 32px;border-top:1px solid #1f1f1f;color:#555;'
        'font-family:monospace;font-size:11px;line-height:1.6;">'
        "You get this email because the daily digest is on. "
        "Turn it off in the app under Billing and email settings.</td></tr>"
        "</table></td></tr></table></body></html>"
    )


def build_digest(conn, user: dict[str, Any]) -> dict[str, Any]:
    bundle = gather_user_digest(conn, user)
    day = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%A %b %d")
    html_body = render_digest_html(
        user.get("name") or "there", day, bundle["per_project"], bundle["empty"]
    )
    if bundle["empty"]:
        subject = "SiteForge daily digest"
    else:
        count = bundle["total_events"]
        subject = f"SiteForge daily digest: {count} update{'' if count == 1 else 's'} in the last 24 hours"
    return {
        "html": html_body,
        "subject": subject,
        "total_events": bundle["total_events"],
        "empty": bundle["empty"],
    }


def send_daily_digest(conn, user: dict[str, Any]) -> dict[str, Any]:
    digest = build_digest(conn, user)
    result = integrations.send_email(user["email"], digest["subject"], digest["html"])
    return {
        **result,
        "total_events": digest["total_events"],
        "empty": digest["empty"],
    }


def run_daily_digests() -> dict[str, Any]:
    """Send the digest to every user that has it turned on."""
    sent = skipped = failed = 0
    with db_conn_ref() as conn:
        users = conn.execute(
            "SELECT id, email, name, created_at FROM users "
            "WHERE email_daily_digest = 1 AND email IS NOT NULL"
        ).fetchall()
        for u in users:
            user = dict(u)
            try:
                result = send_daily_digest(conn, user)
                if result.get("sent"):
                    sent += 1
                else:
                    skipped += 1
                    if result.get("error"):
                        observability.log_error(
                            "Digest email not sent",
                            user=u["email"],
                            error=result.get("error"),
                        )
            except Exception as exc:  # noqa: BLE001 - one bad user must not stop the run
                failed += 1
                observability.report_exception(
                    exc, "Digest send failed", user=u["email"]
                )
    return {
        "sent": sent,
        "skipped": skipped,
        "failed": failed,
        "ran_at": store.now_iso(),
    }


_db_conn_factory = None


def db_conn_ref():
    return _db_conn_factory()


_scheduler_task: Optional[asyncio.Task] = None


async def _scheduler_loop() -> None:
    last_run_day: Optional[str] = None
    while True:
        try:
            now = datetime.now(timezone.utc)
            today = now.date().isoformat()
            if (
                now.hour == digest_hour_utc()
                and last_run_day != today
                and integrations.email_configured()
            ):
                last_run_day = today
                await asyncio.to_thread(run_daily_digests)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(60)


def start_digest_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task and not _scheduler_task.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _scheduler_task = loop.create_task(_scheduler_loop())


def stop_digest_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task:
        _scheduler_task.cancel()
        _scheduler_task = None


def build_email_router(ctx: SimpleNamespace) -> APIRouter:
    global _db_conn_factory
    _db_conn_factory = ctx.db_conn
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api/notifications")

    @router.get("/settings")
    def get_settings(user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            row = conn.execute(
                "SELECT email_daily_digest FROM users WHERE id = ?", (user["id"],)
            ).fetchone()
        return {
            "email_daily_digest": bool(row["email_daily_digest"]) if row else True,
            "configured": integrations.email_configured(),
            "sender": integrations.email_sender(),
            "digest_hour_utc": digest_hour_utc(),
        }

    @router.put("/settings")
    def put_settings(
        payload: SettingsIn, user: dict[str, Any] = Depends(get_current_user)
    ):
        with db_conn() as conn:
            conn.execute(
                "UPDATE users SET email_daily_digest = ? WHERE id = ?",
                (1 if payload.email_daily_digest else 0, user["id"]),
            )
        return {
            "email_daily_digest": payload.email_daily_digest,
            "configured": integrations.email_configured(),
            "sender": integrations.email_sender(),
            "digest_hour_utc": digest_hour_utc(),
        }

    @router.get("/digest-preview")
    def digest_preview(user: dict[str, Any] = Depends(get_current_user)):
        with db_conn() as conn:
            digest = build_digest(conn, user)
        return {**digest, "configured": integrations.email_configured()}

    @router.post("/test-digest")
    def test_digest(
        request: Request,
        payload: TestDigestIn = TestDigestIn(),
        user: dict[str, Any] = Depends(get_current_user),
    ):
        rate_limit.check(request, "test_digest", user_id=user["id"])
        if not integrations.email_configured():
            raise HTTPException(
                503, "Email is not configured. Set RESEND_API_KEY on the server."
            )
        to = (payload.to or user["email"]).strip().lower()
        if not EMAIL_RE.match(to):
            raise HTTPException(400, "Enter a valid email address")
        with db_conn() as conn:
            digest = build_digest(conn, user)
        result = integrations.send_email(to, digest["subject"], digest["html"])
        if not result.get("sent"):
            raise HTTPException(502, f"Email could not be sent: {result.get('error', 'unknown error')}")
        return {
            **result,
            "to": to,
            "total_events": digest["total_events"],
            "empty": digest["empty"],
        }

    return router
