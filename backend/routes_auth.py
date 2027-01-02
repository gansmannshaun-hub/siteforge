"""Email verification and password reset routes.

Tokens are random, single-use, and stored as SHA-256 hashes. Links point
at APP_URL. When RESEND_API_KEY is not set, the routes return 503 and new
accounts are marked verified, because there is no way to send a link.
"""
from __future__ import annotations

import hashlib
import html
import re
import secrets
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import integrations
import observability
import rate_limit
import store

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_TTL = {"verify": 24 * 3600, "reset": 3600}


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)


class ResetIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class TokenIn(BaseModel):
    token: str = Field(min_length=16, max_length=200)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_token(conn, user_id: str, purpose: str, ttl_seconds: int) -> str:
    """Make a new token. Older unused tokens for the same purpose stop working."""
    now = _now()
    conn.execute(
        "UPDATE auth_tokens SET used_at = ? "
        "WHERE user_id = ? AND purpose = ? AND used_at IS NULL",
        (now.isoformat(), user_id, purpose),
    )
    raw = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO auth_tokens (id, user_id, purpose, expires_at, used_at, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (
            _hash(raw),
            user_id,
            purpose,
            (now + timedelta(seconds=ttl_seconds)).isoformat(),
            None,
            now.isoformat(),
        ),
    )
    return raw


def consume_token(conn, raw: str, purpose: str) -> str | None:
    """Return the user id for a valid token, and mark the token as used."""
    if not raw or len(raw) > 200:
        return None
    token_id = _hash(raw.strip())
    row = conn.execute(
        "SELECT * FROM auth_tokens WHERE id = ? AND purpose = ? AND used_at IS NULL",
        (token_id, purpose),
    ).fetchone()
    if row is None:
        return None
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return None
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < _now():
        return None
    cur = conn.execute(
        "UPDATE auth_tokens SET used_at = ? WHERE id = ? AND used_at IS NULL",
        (_now().isoformat(), token_id),
    )
    if cur.rowcount == 0:
        return None
    return row["user_id"]


def _email_html(title: str, lines: list[str], link: str, button: str) -> str:
    body = "".join(f"<p>{html.escape(x)}</p>" for x in lines)
    return (
        '<!doctype html><html><body style="margin:0;background:#0a0a0a;color:#eee;'
        'font-family:-apple-system,BlinkMacSystemFont,sans-serif;">'
        '<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">'
        '<table width="560" cellpadding="0" cellspacing="0" '
        'style="background:#0f0f0f;border:1px solid #1f1f1f;">'
        '<tr><td style="padding:28px 32px;">'
        '<div style="font-family:monospace;font-size:10px;letter-spacing:2px;'
        'color:#ffcc00;">// SITEFORGE</div>'
        f'<h1 style="font-family:Georgia,serif;font-size:24px;color:#fff;">'
        f"{html.escape(title)}</h1>"
        f'<div style="font-size:14px;line-height:1.6;color:#bbb;">{body}</div>'
        '<p style="margin-top:24px;">'
        f'<a href="{html.escape(link)}" style="background:#ffcc00;color:#0a0a0a;'
        "padding:12px 20px;text-decoration:none;font-weight:bold;border-radius:4px;"
        f'">{html.escape(button)}</a></p>'
        '<p style="font-size:12px;color:#666;word-break:break-all;">'
        f"{html.escape(link)}</p>"
        "</td></tr></table></td></tr></table></body></html>"
    )


def send_verification_email(conn, user: dict[str, Any]) -> dict[str, Any]:
    """Create a verification token and send the link by email."""
    if not integrations.email_configured():
        return {"sent": False, "error": "Email is not configured"}
    raw = issue_token(conn, user["id"], "verify", TOKEN_TTL["verify"])
    link = f"{integrations.public_app_url()}/verify-email?token={raw}"
    body = _email_html(
        "Verify your email address",
        [
            f"Hi {user.get('name') or user['email']},",
            "Confirm this address to accept project invites and keep your "
            "account secure. The link works once and expires in 24 hours.",
        ],
        link,
        "Verify email",
    )
    result = integrations.send_email(
        user["email"], "Verify your SiteForge email address", body
    )
    if not result.get("sent"):
        observability.log_error(
            "Verification email failed",
            user=user["email"],
            error=result.get("error"),
        )
    return result


def build_auth_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api/auth")

    @router.post("/forgot-password")
    def forgot_password(payload: ForgotIn, request: Request) -> dict[str, Any]:
        rate_limit.check(request, "forgot_password")
        email = payload.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Enter a valid email address")
        if not integrations.email_configured():
            raise HTTPException(
                503, "Email is not configured. Set RESEND_API_KEY on the server."
            )
        with db_conn() as conn:
            row = conn.execute(
                "SELECT id, email, name FROM users WHERE email = ?", (email,)
            ).fetchone()
            if row is not None:
                raw = issue_token(conn, row["id"], "reset", TOKEN_TTL["reset"])
                link = f"{integrations.public_app_url()}/reset-password?token={raw}"
                body = _email_html(
                    "Reset your password",
                    [
                        f"Hi {row['name'] or row['email']},",
                        "Use this link to choose a new password. It works once "
                        "and expires in 1 hour.",
                        "If you did not ask for this, ignore this email.",
                    ],
                    link,
                    "Choose a new password",
                )
                result = integrations.send_email(
                    row["email"], "Reset your SiteForge password", body
                )
                if not result.get("sent"):
                    raise HTTPException(
                        502,
                        f"Email could not be sent: {result.get('error', 'unknown error')}",
                    )
        return {
            "ok": True,
            "message": "If that email has an account, a reset link is on its way.",
        }

    @router.post("/reset-password")
    def reset_password(payload: ResetIn, request: Request) -> dict[str, Any]:
        rate_limit.check(request, "reset_password")
        with db_conn() as conn:
            user_id = consume_token(conn, payload.token, "reset")
            if not user_id:
                raise HTTPException(
                    400, "This reset link is invalid or has expired."
                )
            user = conn.execute(
                "SELECT id FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if user is None:
                raise HTTPException(
                    400, "This reset link is invalid or has expired."
                )
            conn.execute(
                "UPDATE users SET password_hash = ?, "
                "session_version = session_version + 1, email_verified = 1 "
                "WHERE id = ?",
                (ctx.hash_password(payload.password), user_id),
            )
            conn.execute(
                "UPDATE auth_tokens SET used_at = ? "
                "WHERE user_id = ? AND purpose = 'reset' AND used_at IS NULL",
                (store.now_iso(), user_id),
            )
        return {"ok": True}

    @router.post("/verify-email")
    def verify_email(payload: TokenIn, request: Request) -> dict[str, Any]:
        rate_limit.check(request, "verify_email")
        with db_conn() as conn:
            user_id = consume_token(conn, payload.token, "verify")
            if not user_id:
                raise HTTPException(
                    400, "This verification link is invalid or has expired."
                )
            conn.execute(
                "UPDATE users SET email_verified = 1 WHERE id = ?", (user_id,)
            )
        return {"ok": True, "email_verified": True}

    @router.post("/resend-verification")
    def resend_verification(
        request: Request, user: dict[str, Any] = Depends(get_current_user)
    ) -> dict[str, Any]:
        rate_limit.check(request, "resend_verification", user_id=user["id"])
        if user.get("email_verified"):
            return {"ok": True, "already_verified": True, "sent": False}
        if not integrations.email_configured():
            raise HTTPException(
                503, "Email is not configured. Set RESEND_API_KEY on the server."
            )
        with db_conn() as conn:
            result = send_verification_email(conn, user)
        if not result.get("sent"):
            raise HTTPException(
                502,
                f"Email could not be sent: {result.get('error', 'unknown error')}",
            )
        return {"ok": True, "already_verified": False, "sent": True}

    return router
