import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { money } from "../lib/plan.js";

export default function Billing() {
  const [params] = useSearchParams();
  const [user, setUser] = useState(null);
  const [plans, setPlans] = useState(null);
  const [me, setMe] = useState(null);
  const [emailSettings, setEmailSettings] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const load = () => {
    api("/billing/plans")
      .then(setPlans)
      .catch((e) => setError(e.message));
    api("/billing/me")
      .then(setMe)
      .catch((e) => setError(e.message));
    api("/notifications/settings")
      .then(setEmailSettings)
      .catch(() => {});
  };

  useEffect(() => {
    api("/auth/me").then(setUser).catch(() => {});
    const status = params.get("status");
    if (status === "success") {
      setNotice("Payment received. Your plan updates as soon as Stripe sends the webhook.");
    } else if (status === "cancelled") {
      setNotice("Checkout was cancelled. No charge was made.");
    }
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const checkout = async (planKey) => {
    setError("");
    setNotice("");
    setBusy(planKey);
    try {
      const data = await api("/billing/checkout", {
        method: "POST",
        body: { plan_key: planKey },
      });
      if (data.url) {
        window.location.href = data.url;
      } else {
        setNotice(
          "Plan changed. Your new plan starts as soon as Stripe sends the webhook."
        );
        load();
        setBusy("");
      }
    } catch (e) {
      setError(e.message);
      setBusy("");
    }
  };

  const portal = async () => {
    setError("");
    setBusy("portal");
    try {
      const data = await api("/billing/portal", { method: "POST" });
      window.location.href = data.url;
    } catch (e) {
      setError(e.message);
      setBusy("");
    }
  };

  const saveDigest = async (enabled) => {
    setError("");
    try {
      const next = await api("/notifications/settings", {
        method: "PUT",
        body: { email_daily_digest: enabled },
      });
      setEmailSettings(next);
    } catch (e) {
      setError(e.message);
    }
  };

  const previewDigest = async () => {
    setError("");
    try {
      setPreview(await api("/notifications/digest-preview"));
    } catch (e) {
      setError(e.message);
    }
  };

  const sendTest = async () => {
    setError("");
    setNotice("");
    setBusy("digest");
    try {
      const r = await api("/notifications/test-digest", { method: "POST", body: {} });
      setNotice(`Test digest sent to ${r.to}.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  const sub = me?.subscription || {};
  const limit = me?.limits?.ai_uploads_per_month;
  const used = me?.usage?.ai_uploads ?? 0;
  const needsPortal =
    sub.has_subscription && !["active", "trialing"].includes(sub.status);

  return (
    <div className="site">
      <TopBar user={user} />
      <main className="container dashboard">
        <div className="mono accent">BILLING AND EMAIL</div>
        <h1 className="serif">Your plan</h1>

        {error && <div className="notice error">{error}</div>}
        {notice && <div className="notice">{notice}</div>}
        {needsPortal && (
          <div className="notice">
            Your subscription status is {sub.status}. Open the Stripe billing
            portal to fix the payment or pick a plan.
          </div>
        )}
        {!me || !plans ? (
          <div className="notice">Loading billing…</div>
        ) : (
          <>
            <div className="stat-row">
              <div className="stat">
                <div className="stat-num">{me.tier.toUpperCase()}</div>
                <div className="mono muted">CURRENT PLAN</div>
              </div>
              <div className="stat">
                <div className="stat-num">
                  {used} {limit === -1 ? "· UNLIMITED" : `/ ${limit}`}
                </div>
                <div className="mono muted">AI PLAN UPLOADS THIS MONTH</div>
              </div>
              <div className="stat">
                <div className="stat-num">{sub.status || "free"}</div>
                <div className="mono muted">SUBSCRIPTION STATUS</div>
              </div>
            </div>

            {!plans.configured && (
              <div className="notice">
                Billing is not set up on this server yet. Set STRIPE_API_KEY on
                the backend to turn on payments. The Free plan still works.
              </div>
            )}
            {sub.current_period_end && (
              <p className="muted">
                Current period ends {new Date(sub.current_period_end).toLocaleString()}
                {sub.cancel_at_period_end ? " (cancelled: it will not renew)" : ""}.
              </p>
            )}

            <div className="project-grid">
              <div className="card project-card">
                <div className="mono muted">FREE</div>
                <h2 className="serif">$0</h2>
                <p className="muted">
                  {plans.limits.free.projects_max} projects.{" "}
                  {plans.limits.free.ai_uploads_per_month} AI plan uploads a month.
                </p>
                {me.tier === "free" && <span className="mono accent">CURRENT PLAN</span>}
              </div>
              {plans.plans.map((p) => {
                const current =
                  me.tier === p.tier && ["active", "trialing"].includes(sub.status);
                return (
                  <div className="card project-card" key={p.key}>
                    <div className="mono muted">{p.label.toUpperCase()}</div>
                    <h2 className="serif">{money(p.amount_usd)}/mo</h2>
                    <p className="muted">{p.description}</p>
                    {p.trial_days > 0 && (
                      <p className="mono muted">{p.trial_days}-DAY FREE TRIAL ON FIRST UPGRADE</p>
                    )}
                    {current ? (
                      <span className="mono accent">CURRENT PLAN</span>
                    ) : needsPortal ? (
                      <span className="mono muted">USE THE STRIPE PORTAL</span>
                    ) : (
                      <button
                        className="btn btn-primary"
                        onClick={() => checkout(p.key)}
                        disabled={!plans.configured || busy === p.key}
                      >
                        {busy === p.key
                          ? "Opening Stripe…"
                          : `Choose ${p.label}`}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>

            {(sub.has_customer || sub.has_subscription) && (
              <div className="takeoff-actions">
                <button className="btn btn-ghost" onClick={portal} disabled={busy === "portal"}>
                  {busy === "portal" ? "Opening…" : "Manage billing in Stripe"}
                </button>
                <span className="mono muted">
                  CANCEL, CHANGE CARD, OR GET INVOICES IN THE STRIPE PORTAL
                </span>
              </div>
            )}

            {emailSettings && (
              <div className="card digest-card">
                <div className="mono muted">DAILY EMAIL DIGEST</div>
                <h2 className="serif">Project updates by email</h2>
                <p className="muted">
                  One email a day at {emailSettings.digest_hour_utc}:00 UTC. It
                  lists changes by other people on projects where you are the
                  owner or project manager.
                </p>
                {!emailSettings.configured && (
                  <div className="notice">
                    Email is not set up on this server yet. Set RESEND_API_KEY
                    on the backend to send digests and invites.
                  </div>
                )}
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={emailSettings.email_daily_digest}
                    onChange={(e) => saveDigest(e.target.checked)}
                  />
                  <span>Send me the daily digest</span>
                </label>
                <div className="takeoff-actions">
                  <button className="btn btn-ghost" onClick={previewDigest}>
                    Preview digest
                  </button>
                  <button
                    className="btn btn-primary"
                    onClick={sendTest}
                    disabled={!emailSettings.configured || busy === "digest"}
                  >
                    {busy === "digest" ? "Sending…" : "Send test email"}
                  </button>
                </div>
                {preview && (
                  <div className="digest-preview">
                    <div className="mono muted">SUBJECT: {preview.subject}</div>
                    <iframe
                      title="Digest preview"
                      sandbox=""
                      srcDoc={preview.html}
                      className="digest-frame"
                    />
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
