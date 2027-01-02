import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

vi.mock("../lib/api.js", () => ({
  api: vi.fn(),
  getToken: () => "test-token",
  setToken: vi.fn(),
}));

import Billing from "./Billing.jsx";
import { api } from "../lib/api.js";

const PLANS = {
  configured: true,
  limits: { free: { projects_max: 3, ai_uploads_per_month: 5 } },
  plans: [
    {
      key: "pro_monthly",
      label: "Pro",
      tier: "pro",
      amount_usd: 49,
      trial_days: 7,
      description: "Pro plan.",
    },
    {
      key: "studio_monthly",
      label: "Studio",
      tier: "studio",
      amount_usd: 149,
      trial_days: 0,
      description: "Studio plan.",
    },
  ],
};

const ME_FREE = {
  tier: "free",
  subscription: {
    tier: "free",
    status: "free",
    has_customer: false,
    has_subscription: false,
  },
  limits: { ai_uploads_per_month: 5 },
  usage: { ai_uploads: 1 },
};

function setupApi(overrides = {}) {
  api.mockImplementation((path) => {
    if (path in overrides) {
      const value = overrides[path];
      return value instanceof Error
        ? Promise.reject(value)
        : Promise.resolve(value);
    }
    if (path === "/billing/plans") return Promise.resolve(PLANS);
    if (path === "/billing/me") return Promise.resolve(ME_FREE);
    if (path === "/notifications/settings") {
      return Promise.resolve({
        configured: false,
        email_daily_digest: true,
        digest_hour_utc: 8,
      });
    }
    if (path === "/auth/me") {
      return Promise.resolve({ name: "Test", email: "test@example.com" });
    }
    return Promise.reject(new Error(`Unexpected API call: ${path}`));
  });
}

function renderBilling() {
  return render(
    <MemoryRouter>
      <Billing />
    </MemoryRouter>
  );
}

beforeEach(() => {
  api.mockReset();
});

describe("Billing page", () => {
  it("shows the current plan, usage, and plan choices", async () => {
    setupApi();
    renderBilling();
    expect(await screen.findByRole("button", { name: "Choose Pro" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Choose Studio" })).toBeEnabled();
    expect(screen.getByText("1 / 5")).toBeInTheDocument();
    expect(screen.getAllByText("CURRENT PLAN").length).toBeGreaterThan(0);
  });

  it("sends the plan key and shows a notice when no redirect is needed", async () => {
    setupApi({
      "/billing/checkout": { updated: true, url: null, plan_key: "pro_monthly" },
    });
    renderBilling();
    fireEvent.click(await screen.findByRole("button", { name: "Choose Pro" }));
    expect(api).toHaveBeenCalledWith("/billing/checkout", {
      method: "POST",
      body: { plan_key: "pro_monthly" },
    });
    expect(
      await screen.findByText(/Plan changed\. Your new plan starts/)
    ).toBeInTheDocument();
  });

  it("shows an error and re-enables the button when checkout fails", async () => {
    const error = Object.assign(new Error("Billing is not configured"), {
      status: 503,
    });
    setupApi({ "/billing/checkout": error });
    renderBilling();
    const button = await screen.findByRole("button", { name: "Choose Pro" });
    fireEvent.click(button);
    expect(await screen.findByText("Billing is not configured")).toBeInTheDocument();
    expect(button).toBeEnabled();
  });

  it("sends a past-due customer to the Stripe portal, not Checkout", async () => {
    setupApi({
      "/billing/me": {
        ...ME_FREE,
        subscription: {
          tier: "free",
          status: "past_due",
          has_customer: true,
          has_subscription: true,
        },
      },
    });
    renderBilling();
    expect(
      await screen.findByText(/subscription status is past_due/)
    ).toBeInTheDocument();
    expect(screen.getAllByText("USE THE STRIPE PORTAL").length).toBe(2);
    expect(
      screen.queryByRole("button", { name: "Choose Pro" })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Manage billing in Stripe" })
    ).toBeInTheDocument();
  });
});
