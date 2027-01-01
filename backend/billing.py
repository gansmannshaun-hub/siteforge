"""Plan catalogue, limits, and subscription storage for SiteForge.

Free: 3 projects, 5 AI plan uploads a month.
Pro: $49/mo, unlimited projects, 100 AI plan uploads a month, 7-day trial.
Studio: $149/mo, unlimited projects and AI plan uploads.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

import store

PLANS: dict[str, dict[str, Any]] = {
    "pro_monthly": {
        "tier": "pro",
        "label": "Pro",
        "amount_cents": 4900,
        "currency": "usd",
        "interval": "month",
        "trial_days": 7,
        "description": "Unlimited projects and 100 AI plan uploads a month.",
    },
    "studio_monthly": {
        "tier": "studio",
        "label": "Studio",
        "amount_cents": 14900,
        "currency": "usd",
        "interval": "month",
        "trial_days": 0,
        "description": "Unlimited projects and unlimited AI plan uploads.",
    },
}

PLAN_LIMITS: dict[str, dict[str, Any]] = {
    "free": {"label": "Free", "projects_max": 3, "ai_uploads_per_month": 5},
    "pro": {"label": "Pro", "projects_max": -1, "ai_uploads_per_month": 100},
    "studio": {"label": "Studio", "projects_max": -1, "ai_uploads_per_month": -1},
}

_SUB_FIELDS = (
    "tier",
    "status",
    "plan_key",
    "stripe_customer_id",
    "stripe_subscription_id",
    "current_period_end",
    "cancel_at_period_end",
    "trial_used",
)


def default_subscription() -> dict[str, Any]:
    return {
        "tier": "free",
        "status": "free",
        "plan_key": None,
        "stripe_customer_id": None,
        "stripe_subscription_id": None,
        "current_period_end": None,
        "cancel_at_period_end": False,
        "trial_used": False,
    }


def get_subscription(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM subscriptions WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row is None:
        return {**default_subscription(), "user_id": user_id}
    sub = dict(row)
    sub["cancel_at_period_end"] = bool(sub.get("cancel_at_period_end"))
    sub["trial_used"] = bool(sub.get("trial_used"))
    return sub


def save_subscription(conn: sqlite3.Connection, user_id: str, **fields: Any) -> dict[str, Any]:
    sub = get_subscription(conn, user_id)
    for key, value in fields.items():
        if key in _SUB_FIELDS:
            sub[key] = value
    sub["updated_at"] = store.now_iso()
    conn.execute(
        "INSERT INTO subscriptions (user_id, tier, status, plan_key, stripe_customer_id, "
        "stripe_subscription_id, current_period_end, cancel_at_period_end, trial_used, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET tier=excluded.tier, status=excluded.status, "
        "plan_key=excluded.plan_key, stripe_customer_id=excluded.stripe_customer_id, "
        "stripe_subscription_id=excluded.stripe_subscription_id, "
        "current_period_end=excluded.current_period_end, "
        "cancel_at_period_end=excluded.cancel_at_period_end, trial_used=excluded.trial_used, "
        "updated_at=excluded.updated_at",
        (
            user_id,
            sub.get("tier") or "free",
            sub.get("status") or "free",
            sub.get("plan_key"),
            sub.get("stripe_customer_id"),
            sub.get("stripe_subscription_id"),
            sub.get("current_period_end"),
            1 if sub.get("cancel_at_period_end") else 0,
            1 if sub.get("trial_used") else 0,
            sub["updated_at"],
        ),
    )
    return sub


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def effective_tier(conn: sqlite3.Connection, user_id: str) -> str:
    sub = get_subscription(conn, user_id)
    if sub.get("status") in ("active", "trialing"):
        end = _parse_dt(sub.get("current_period_end"))
        if end is not None and end < datetime.now(timezone.utc):
            save_subscription(conn, user_id, tier="free", status="expired")
            return "free"
        tier = sub.get("tier") or "free"
        return tier if tier in PLAN_LIMITS else "free"
    return "free"


def period_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def ai_uploads_used(conn: sqlite3.Connection, user_id: str) -> int:
    row = conn.execute(
        "SELECT ai_uploads FROM usage WHERE user_id = ? AND period = ?",
        (user_id, period_key()),
    ).fetchone()
    return int(row["ai_uploads"]) if row else 0


def add_ai_usage(conn: sqlite3.Connection, user_id: str) -> None:
    conn.execute(
        "INSERT INTO usage (user_id, period, ai_uploads) VALUES (?,?,1) "
        "ON CONFLICT(user_id, period) DO UPDATE SET ai_uploads = ai_uploads + 1",
        (user_id, period_key()),
    )


def check_project_quota(conn: sqlite3.Connection, user: dict[str, Any]) -> None:
    tier = effective_tier(conn, user["id"])
    limits = PLAN_LIMITS[tier]
    limit = int(limits["projects_max"])
    if limit == -1:
        return
    count = conn.execute(
        "SELECT COUNT(*) AS c FROM projects WHERE user_id = ?", (user["id"],)
    ).fetchone()["c"]
    if count >= limit:
        raise HTTPException(
            403,
            f"The {limits['label']} plan allows {limit} project"
            f"{'' if limit == 1 else 's'}. Upgrade your plan to add more.",
        )


def check_ai_quota(conn: sqlite3.Connection, user: dict[str, Any]) -> None:
    tier = effective_tier(conn, user["id"])
    limits = PLAN_LIMITS[tier]
    limit = int(limits["ai_uploads_per_month"])
    if limit == -1:
        return
    used = ai_uploads_used(conn, user["id"])
    if used >= limit:
        raise HTTPException(
            403,
            f"The {limits['label']} plan allows {limit} AI plan uploads a month. "
            "Upgrade your plan for more.",
        )
