"""Shared storage helpers for the SiteForge feature routes.

Tables for team roles, activity, AI plan documents, site capture,
billing and usage are added here. Existing data is kept.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException

ROLES = ("owner", "pm", "estimator", "viewer")
EDIT_ROLES = ("owner", "pm", "estimator")
MANAGE_ROLES = ("owner", "pm")
INVITE_ROLES = ("pm", "estimator", "viewer")

FEATURE_SCHEMA = """
CREATE TABLE IF NOT EXISTS project_members (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    role TEXT NOT NULL,
    invited_by TEXT NOT NULL,
    invited_at TEXT NOT NULL,
    accepted INTEGER NOT NULL DEFAULT 0,
    accepted_at TEXT,
    UNIQUE(project_id, email)
);
CREATE TABLE IF NOT EXISTS activity (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_email TEXT NOT NULL,
    action TEXT NOT NULL,
    target_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    layout TEXT NOT NULL,
    rooms TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sites (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    zoom INTEGER NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    image_b64 TEXT NOT NULL,
    width_m REAL NOT NULL,
    captured_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    tier TEXT NOT NULL DEFAULT 'free',
    status TEXT NOT NULL DEFAULT 'free',
    plan_key TEXT,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    current_period_end TEXT,
    cancel_at_period_end INTEGER NOT NULL DEFAULT 0,
    trial_used INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    ai_uploads INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, period)
);
CREATE TABLE IF NOT EXISTS auth_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stripe_events (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_versions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    user_email TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    plan TEXT NOT NULL,
    settings TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activity_project ON activity(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_members_email ON project_members(email);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_user ON auth_tokens(user_id, purpose);
CREATE INDEX IF NOT EXISTS idx_plan_versions_project ON plan_versions(project_id, created_at);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_feature_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(FEATURE_SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "email_daily_digest" not in cols:
        conn.execute(
            "ALTER TABLE users ADD COLUMN email_daily_digest INTEGER NOT NULL DEFAULT 1"
        )
    if "email_verified" not in cols:
        # Existing accounts were made before verification existed. Keep them active.
        conn.execute(
            "ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1"
        )
    if "session_version" not in cols:
        conn.execute(
            "ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1"
        )


def get_role(conn: sqlite3.Connection, project_id: str, user: dict[str, Any]) -> Optional[str]:
    row = conn.execute(
        "SELECT user_id FROM projects WHERE id = ?", (project_id,)
    ).fetchone()
    if row is None:
        return None
    if row["user_id"] == user["id"]:
        return "owner"
    member = conn.execute(
        "SELECT role FROM project_members "
        "WHERE project_id = ? AND email = ? AND accepted = 1",
        (project_id, user["email"].strip().lower()),
    ).fetchone()
    return member["role"] if member else None


def get_project_row(
    conn: sqlite3.Connection,
    project_id: str,
    user: dict[str, Any],
    allowed: Optional[tuple[str, ...]] = None,
) -> tuple[sqlite3.Row, str]:
    """Return the project row and the caller's role.

    404 when the project does not exist. 403 when the caller is not a member,
    or when the caller's role is not in `allowed`.
    """
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Project not found")
    role = get_role(conn, project_id, user)
    if role is None:
        raise HTTPException(403, "This is not your project")
    if allowed is not None and role not in allowed:
        raise HTTPException(403, f"Your role ({role}) cannot do this")
    return row, role


def log_activity(
    conn: sqlite3.Connection,
    project_id: str,
    user_email: str,
    action: str,
    target_name: str = "",
) -> None:
    conn.execute(
        "INSERT INTO activity (id, project_id, user_email, action, target_name, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            str(uuid.uuid4()),
            project_id,
            user_email.strip().lower(),
            action,
            (target_name or "")[:120],
            now_iso(),
        ),
    )


MAX_PLAN_VERSIONS = 30
VERSION_COALESCE_SECONDS = 600


def save_plan_version(
    conn: sqlite3.Connection,
    project_row: sqlite3.Row,
    label: str,
    actor_email: str,
    actor_id: Optional[str] = None,
    coalesce: bool = False,
) -> bool:
    """Save the current plan and settings as a version.

    When coalesce is true, repeated edits by the same user within 10 minutes
    reuse the existing snapshot, so one editing session makes one version.
    Returns True when a new row was added.
    """
    project_id = project_row["id"]
    email = (actor_email or "").strip().lower()[:200]
    if coalesce:
        latest = conn.execute(
            "SELECT user_email, label, created_at FROM plan_versions "
            "WHERE project_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if (
            latest is not None
            and latest["user_email"] == email
            and str(latest["label"]).startswith("Before edit")
        ):
            try:
                made = datetime.fromisoformat(latest["created_at"])
                if made.tzinfo is None:
                    made = made.replace(tzinfo=timezone.utc)
                age = (datetime.now(timezone.utc) - made).total_seconds()
            except ValueError:
                age = VERSION_COALESCE_SECONDS + 1
            if age < VERSION_COALESCE_SECONDS:
                return False
    conn.execute(
        "INSERT INTO plan_versions (id, project_id, user_id, user_email, label, plan, settings, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            str(uuid.uuid4()),
            project_id,
            actor_id or project_row["user_id"],
            email,
            (label or "")[:160],
            project_row["plan"],
            project_row["settings"],
            now_iso(),
        ),
    )
    old = conn.execute(
        "SELECT id FROM plan_versions WHERE project_id = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?",
        (project_id, MAX_PLAN_VERSIONS),
    ).fetchall()
    for item in old:
        conn.execute("DELETE FROM plan_versions WHERE id = ?", (item["id"],))
    return True
