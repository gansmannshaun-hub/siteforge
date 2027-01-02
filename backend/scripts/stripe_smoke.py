"""Real Stripe test-mode check for SiteForge billing.

Run it with a test-mode secret key:

  cd backend
  STRIPE_API_KEY=sk_test_... .venv/bin/python scripts/stripe_smoke.py

The script refuses live keys. In Stripe test mode it makes a customer, a
Pro subscription, changes it to Studio with prorations, opens a billing
portal session, and cancels the subscription. No real money moves.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import integrations  # noqa: E402


def main() -> int:
    key = (os.environ.get("STRIPE_API_KEY") or "").strip()
    if key.startswith("sk_live_"):
        print("Refusing to run with a live key. Use a test-mode key (sk_test_...).")
        return 2
    if not key.startswith("sk_test_"):
        print("Set STRIPE_API_KEY to a Stripe test-mode secret key (sk_test_...).")
        return 2
    if not os.environ.get("APP_URL"):
        os.environ["APP_URL"] = "http://localhost:5173"

    steps: list[str] = []
    subscription_id: str | None = None
    try:
        customer = integrations.stripe_request(
            "POST",
            "/customers",
            {
                "email": "billing-smoke@example.com",
                "name": "Billing Smoke Test",
                "metadata[user_id]": "billing-smoke",
            },
        )
        customer_id = customer["id"]
        steps.append(f"created customer {customer_id}")

        payment_method = integrations.stripe_request(
            "POST",
            "/payment_methods",
            {"type": "card", "card[token]": "tok_visa"},
        )
        integrations.stripe_request(
            "POST",
            f"/payment_methods/{payment_method['id']}/attach",
            {"customer": customer_id},
        )
        integrations.stripe_request(
            "POST",
            f"/customers/{customer_id}",
            {"invoice_settings[default_payment_method]": payment_method["id"]},
        )

        subscription = integrations.stripe_request(
            "POST",
            "/subscriptions",
            {
                "customer": customer_id,
                "items[0][price_data][currency]": "usd",
                "items[0][price_data][product_data][name]": "SiteForge Pro",
                "items[0][price_data][unit_amount]": "4900",
                "items[0][price_data][recurring][interval]": "month",
                "items[0][quantity]": "1",
                "metadata[user_id]": "billing-smoke",
                "metadata[plan_key]": "pro_monthly",
                "metadata[tier]": "pro",
            },
        )
        subscription_id = subscription["id"]
        status = subscription.get("status")
        steps.append(f"created Pro subscription {subscription_id} (status {status})")
        if status not in ("active", "trialing"):
            raise RuntimeError(f"new subscription has status {status}, expected active")

        current = integrations.stripe_request("GET", f"/subscriptions/{subscription_id}")
        item_id = current["items"]["data"][0]["id"]
        updated = integrations.stripe_request(
            "POST",
            f"/subscriptions/{subscription_id}",
            {
                "items[0][id]": item_id,
                "items[0][price_data][currency]": "usd",
                "items[0][price_data][product_data][name]": "SiteForge Studio",
                "items[0][price_data][unit_amount]": "14900",
                "items[0][price_data][recurring][interval]": "month",
                "items[0][quantity]": "1",
                "proration_behavior": "create_prorations",
                "cancel_at_period_end": "false",
                "metadata[plan_key]": "studio_monthly",
                "metadata[tier]": "studio",
            },
        )
        new_item = updated["items"]["data"][0]
        new_amount = new_item["price"]["unit_amount"]
        new_tier = (new_item.get("price", {}).get("metadata") or {}).get("tier")
        if new_amount != 14900:
            raise RuntimeError(f"updated subscription amount is {new_amount}, expected 14900")
        if updated.get("metadata", {}).get("tier") != "studio":
            raise RuntimeError("updated subscription metadata does not say tier=studio")
        steps.append(
            f"changed plan to Studio (amount {new_amount}, tier metadata "
            f"{updated['metadata'].get('tier')}, price tier {new_tier})"
        )

        portal = integrations.stripe_request(
            "POST",
            "/billing_portal/sessions",
            {
                "customer": customer_id,
                "return_url": f"{integrations.public_app_url()}/billing",
            },
        )
        if not str(portal.get("url") or "").startswith("http"):
            raise RuntimeError("Stripe did not return a billing portal url")
        steps.append("opened a billing portal session")

        canceled = integrations.stripe_request(
            "DELETE", f"/subscriptions/{subscription_id}"
        )
        if canceled.get("status") != "canceled":
            raise RuntimeError(
                f"canceled subscription has status {canceled.get('status')}"
            )
        steps.append("canceled the subscription")
    except Exception as exc:  # noqa: BLE001 - show the Stripe message to the user
        print("Stripe smoke test FAILED:", exc)
        if subscription_id:
            try:
                integrations.stripe_request(
                    "DELETE", f"/subscriptions/{subscription_id}"
                )
            except Exception:  # noqa: BLE001
                pass
        for step in steps:
            print("  ok:", step)
        return 1

    for step in steps:
        print("  ok:", step)
    print("Stripe smoke test PASSED (test mode).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
