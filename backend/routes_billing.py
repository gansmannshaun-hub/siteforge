"""Billing routes: Stripe Checkout, customer portal, and the Stripe webhook.

Env:
  STRIPE_API_KEY            sk_test_... or sk_live_...
  STRIPE_WEBHOOK_SECRET     whsec_... (needed for webhook calls)
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import billing
import integrations
import observability
import rate_limit
import store


class CheckoutIn(BaseModel):
    plan_key: str = Field(min_length=3, max_length=40)


def _app_url() -> str:
    return integrations.public_app_url()


def plan_list() -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": plan["label"],
            "tier": plan["tier"],
            "amount_cents": plan["amount_cents"],
            "amount_usd": plan["amount_cents"] / 100,
            "currency": plan["currency"],
            "interval": plan["interval"],
            "trial_days": plan["trial_days"],
            "description": plan["description"],
            "limits": billing.PLAN_LIMITS[plan["tier"]],
        }
        for key, plan in billing.PLANS.items()
    ]


def _apply_subscription_event(conn, obj: dict[str, Any]) -> None:
    meta = obj.get("metadata") or {}
    customer_id = obj.get("customer")
    user_id = meta.get("user_id")
    if not user_id and customer_id:
        row = conn.execute(
            "SELECT user_id FROM subscriptions WHERE stripe_customer_id = ?",
            (customer_id,),
        ).fetchone()
        user_id = row["user_id"] if row else None
    if not user_id:
        return

    items = ((obj.get("items") or {}).get("data") or []) if isinstance(obj.get("items"), dict) else []
    price_meta = ((items[0].get("price") or {}).get("metadata") or {}) if items else {}
    plan_key = meta.get("plan_key") or price_meta.get("plan_key")
    plan = billing.PLANS.get(plan_key) if plan_key else None
    tier = meta.get("tier") or price_meta.get("tier") or (plan or {}).get("tier")
    status = str(obj.get("status") or "").lower()

    if status in ("active", "trialing") and tier in billing.PLAN_LIMITS and tier != "free":
        pass
    else:
        tier = "free"

    period_end = obj.get("current_period_end")
    if period_end is None and items:
        period_end = items[0].get("current_period_end")
    period_iso = None
    if isinstance(period_end, (int, float)) and period_end:
        period_iso = datetime.fromtimestamp(int(period_end), tz=timezone.utc).isoformat()
    elif isinstance(period_end, str) and period_end:
        period_iso = period_end

    fields: dict[str, Any] = {
        "tier": tier,
        "status": status or "free",
        "plan_key": plan_key,
        "current_period_end": period_iso,
        "cancel_at_period_end": bool(obj.get("cancel_at_period_end")),
    }
    if customer_id:
        fields["stripe_customer_id"] = customer_id
    if obj.get("id"):
        fields["stripe_subscription_id"] = obj.get("id")
    if status == "trialing":
        fields["trial_used"] = True
    billing.save_subscription(conn, user_id, **fields)


def build_billing_router(ctx: SimpleNamespace) -> APIRouter:
    db_conn = ctx.db_conn
    get_current_user = ctx.get_current_user
    router = APIRouter(prefix="/api/billing")

    @router.get("/plans")
    def billing_plans() -> dict[str, Any]:
        return {
            "plans": plan_list(),
            "configured": integrations.stripe_configured(),
            "limits": billing.PLAN_LIMITS,
        }

    @router.get("/me")
    def billing_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        with db_conn() as conn:
            tier = billing.effective_tier(conn, user["id"])
            sub = billing.get_subscription(conn, user["id"])
            used = billing.ai_uploads_used(conn, user["id"])
        limits = billing.PLAN_LIMITS[tier]
        return {
            "tier": tier,
            "subscription": {
                k: sub.get(k)
                for k in (
                    "tier",
                    "status",
                    "plan_key",
                    "current_period_end",
                    "cancel_at_period_end",
                    "trial_used",
                    "stripe_customer_id",
                )
            }
            | {"has_customer": bool(sub.get("stripe_customer_id"))}
            | {"has_subscription": bool(sub.get("stripe_subscription_id"))},
            "limits": limits,
            "usage": {"period": billing.period_key(), "ai_uploads": used},
        }

    @router.post("/checkout")
    def billing_checkout(
        payload: CheckoutIn,
        request: Request,
        user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        rate_limit.check(request, "checkout", user_id=user["id"])
        plan_key = payload.plan_key.strip()
        if plan_key not in billing.PLANS:
            raise HTTPException(400, "Unknown plan")
        plan = billing.PLANS[plan_key]
        app_url = _app_url()

        with db_conn() as conn:
            sub = billing.get_subscription(conn, user["id"])
            active = sub.get("status") in ("active", "trialing")
            if active and sub.get("tier") == plan["tier"]:
                raise HTTPException(409, "You already have an active plan at this tier")
            customer_id = sub.get("stripe_customer_id")
            subscription_id = sub.get("stripe_subscription_id")

        if subscription_id and not active:
            # A subscription exists but is not in good standing (past_due,
            # unpaid, incomplete, canceled, ...). Send the customer to the
            # Stripe portal. A new Checkout would create a second
            # subscription.
            if not customer_id:
                raise HTTPException(409, "No billing account yet. Choose a plan first.")
            portal = integrations.stripe_request(
                "POST",
                "/billing_portal/sessions",
                {"customer": customer_id, "return_url": f"{app_url}/billing"},
            )
            if not portal.get("url"):
                raise HTTPException(502, "Stripe did not return a portal url")
            return {"portal": True, "url": portal["url"]}

        if subscription_id:
            # Plan change (upgrade or downgrade): update the current Stripe
            # subscription. A new Checkout session would add a second
            # subscription and charge the customer twice.
            current = integrations.stripe_request("GET", f"/subscriptions/{subscription_id}")
            item_data = current.get("items")
            items = item_data.get("data") if isinstance(item_data, dict) else None
            item_id = items[0].get("id") if items and isinstance(items[0], dict) else None
            if not item_id:
                raise HTTPException(502, "Stripe subscription has no item to update")
            integrations.stripe_request(
                "POST",
                f"/subscriptions/{subscription_id}",
                {
                    "items[0][id]": item_id,
                    "items[0][price_data][currency]": plan["currency"],
                    "items[0][price_data][product_data][name]": f"SiteForge {plan['label']}",
                    "items[0][price_data][unit_amount]": str(plan["amount_cents"]),
                    "items[0][price_data][recurring][interval]": plan["interval"],
                    "items[0][quantity]": "1",
                    "proration_behavior": "create_prorations",
                    "cancel_at_period_end": "false",
                    "metadata[user_id]": user["id"],
                    "metadata[plan_key]": plan_key,
                    "metadata[tier]": plan["tier"],
                },
            )
            return {
                "updated": True,
                "subscription_id": subscription_id,
                "plan_key": plan_key,
                "url": None,
            }

        if not customer_id:
            customer = integrations.stripe_request(
                "POST",
                "/customers",
                {
                    "email": user["email"],
                    "name": user.get("name") or user["email"],
                    "metadata[user_id]": user["id"],
                },
            )
            customer_id = customer.get("id")
            if not customer_id:
                raise HTTPException(502, "Stripe did not return a customer id")
            with db_conn() as conn:
                billing.save_subscription(conn, user["id"], stripe_customer_id=customer_id)

        trial_days = plan["trial_days"] if not sub.get("trial_used") else 0
        origin = app_url
        form: dict[str, str] = {
            "mode": "subscription",
            "customer": customer_id,
            "line_items[0][price_data][currency]": plan["currency"],
            "line_items[0][price_data][product_data][name]": f"SiteForge {plan['label']}",
            "line_items[0][price_data][unit_amount]": str(plan["amount_cents"]),
            "line_items[0][price_data][recurring][interval]": plan["interval"],
            "line_items[0][quantity]": "1",
            "success_url": f"{origin}/billing?status=success",
            "cancel_url": f"{origin}/billing?status=cancelled",
            "allow_promotion_codes": "true",
            "metadata[user_id]": user["id"],
            "metadata[plan_key]": plan_key,
            "subscription_data[metadata][user_id]": user["id"],
            "subscription_data[metadata][plan_key]": plan_key,
            "subscription_data[metadata][tier]": plan["tier"],
        }
        if trial_days:
            form["subscription_data[trial_period_days]"] = str(trial_days)
        session = integrations.stripe_request("POST", "/checkout/sessions", form)
        if not session.get("url"):
            raise HTTPException(502, "Stripe did not return a checkout url")
        return {"url": session["url"], "session_id": session.get("id")}

    @router.post("/portal")
    def billing_portal(
        request: Request, user: dict[str, Any] = Depends(get_current_user)
    ) -> dict[str, Any]:
        rate_limit.check(request, "portal", user_id=user["id"])
        with db_conn() as conn:
            sub = billing.get_subscription(conn, user["id"])
        customer_id = sub.get("stripe_customer_id")
        if not customer_id:
            raise HTTPException(409, "No billing account yet. Choose a plan first.")
        portal = integrations.stripe_request(
            "POST",
            "/billing_portal/sessions",
            {
                "customer": customer_id,
                "return_url": f"{_app_url()}/billing",
            },
        )
        if not portal.get("url"):
            raise HTTPException(502, "Stripe did not return a portal url")
        return {"url": portal["url"]}

    @router.post("/webhook")
    async def billing_webhook(request: Request) -> dict[str, Any]:
        secret = (os.environ.get("STRIPE_WEBHOOK_SECRET") or "").strip()
        if not secret:
            raise HTTPException(
                503, "Stripe webhooks are not configured. Set STRIPE_WEBHOOK_SECRET on the server."
            )
        payload = await request.body()
        try:
            event = integrations.stripe_verify_webhook(
                payload, request.headers.get("Stripe-Signature", ""), secret
            )
        except HTTPException as exc:
            observability.log_error(
                "Stripe webhook rejected",
                status=exc.status_code,
                reason=str(exc.detail)[:200],
            )
            raise
        etype = event.get("type") or ""
        event_id = str(event.get("id") or "").strip()
        obj = ((event.get("data") or {}).get("object")) or {}
        supported = etype in (
            "customer.subscription.created",
            "customer.subscription.updated",
            "customer.subscription.deleted",
        )

        if event_id:
            with db_conn() as conn:
                seen = conn.execute(
                    "SELECT status FROM stripe_events WHERE id = ?", (event_id,)
                ).fetchone()
            if seen is not None and seen["status"] == "processed":
                observability.log_info(
                    "Stripe webhook duplicate ignored",
                    event_id=event_id,
                    type=etype,
                )
                return {"received": True, "duplicate": True}

        if supported and isinstance(obj, dict):
            try:
                with db_conn() as conn:
                    _apply_subscription_event(conn, obj)
            except Exception as exc:  # noqa: BLE001 - Stripe must see a failure and retry
                observability.report_exception(
                    exc,
                    "Stripe webhook processing failed",
                    event_id=event_id,
                    type=etype,
                )
                if event_id:
                    with db_conn() as conn:
                        conn.execute(
                            "INSERT INTO stripe_events (id, type, status, received_at) "
                            "VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                            "status = excluded.status, received_at = excluded.received_at",
                            (event_id, etype, "failed", store.now_iso()),
                        )
                raise HTTPException(
                    500, "Webhook processing failed. Stripe will retry."
                )
        else:
            observability.log_info(
                "Stripe webhook event ignored", event_id=event_id, type=etype
            )

        if event_id:
            with db_conn() as conn:
                conn.execute(
                    "INSERT INTO stripe_events (id, type, status, received_at) "
                    "VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                    "status = excluded.status, type = excluded.type, "
                    "received_at = excluded.received_at",
                    (event_id, etype, "processed", store.now_iso()),
                )
        observability.log_info(
            "Stripe webhook processed", event_id=event_id, type=etype
        )
        return {"received": True}

    return router
