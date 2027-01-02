import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { fmtFtIn } from "../lib/plan.js";

export default function Dashboard() {
  const nav = useNavigate();
  const [user, setUser] = useState(null);
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    name: "",
    address: "",
    width_ft: 40,
    depth_ft: 28,
  });
  const [busy, setBusy] = useState(false);
  const [verifyBusy, setVerifyBusy] = useState(false);
  const [verifyNotice, setVerifyNotice] = useState("");
  const [verifyError, setVerifyError] = useState("");

  const resendVerification = async () => {
    setVerifyError("");
    setVerifyNotice("");
    setVerifyBusy(true);
    try {
      const r = await api("/auth/resend-verification", { method: "POST" });
      if (r.already_verified) {
        setUser((u) => (u ? { ...u, email_verified: true } : u));
        setVerifyNotice("Your email address is already verified.");
      } else {
        setVerifyNotice("Verification email sent. Check your inbox.");
      }
    } catch (err) {
      setVerifyError(err.message);
    } finally {
      setVerifyBusy(false);
    }
  };

  const load = () => {
    setError("");
    api("/projects")
      .then(setProjects)
      .catch((e) => {
        if (e.status === 401) nav("/signin");
        else setError(e.message);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    api("/auth/me").then(setUser).catch(() => {});
    load();
  }, []);

  const create = async (e) => {
    e.preventDefault();
    if (!form.name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const p = await api("/projects", {
        method: "POST",
        body: {
          name: form.name.trim(),
          address: form.address.trim(),
          width_ft: Number(form.width_ft) || 40,
          depth_ft: Number(form.depth_ft) || 28,
        },
      });
      nav(`/app/projects/${p.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const remove = async (p) => {
    if (!window.confirm(`Delete "${p.name}"? This cannot be undone.`)) return;
    try {
      await api(`/projects/${p.id}`, { method: "DELETE" });
      setProjects((list) => list.filter((x) => x.id !== p.id));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="site">
      <TopBar user={user} />
      <main className="container dashboard">
        <div className="dash-head">
          <div>
            <div className="mono accent">PROJECTS</div>
            <h1 className="serif">Your buildings</h1>
          </div>
          <button className="btn btn-primary" onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Close" : "+ New project"}
          </button>
        </div>

        {user && user.email_verified === false && (
          <div className="notice">
            Your email address is not verified yet. Check your inbox for the
            link.{" "}
            <button
              className="btn btn-ghost btn-sm"
              onClick={resendVerification}
              disabled={verifyBusy}
            >
              {verifyBusy ? "Sending…" : "Resend verification email"}
            </button>
          </div>
        )}
        {verifyNotice && <div className="notice">{verifyNotice}</div>}
        {verifyError && <div className="notice error">{verifyError}</div>}
        {error && <div className="notice error">{error}</div>}

        {showForm && (
          <form className="card new-project" onSubmit={create}>
            <div className="form-row">
              <label className="field">
                <span className="mono muted">PROJECT NAME</span>
                <input
                  className="input"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="Maple Street Duplex"
                  required
                  maxLength={120}
                  autoFocus
                />
              </label>
              <label className="field">
                <span className="mono muted">ADDRESS (OPTIONAL)</span>
                <input
                  className="input"
                  value={form.address}
                  onChange={(e) => setForm({ ...form, address: e.target.value })}
                  placeholder="12 Maple St"
                  maxLength={200}
                />
              </label>
            </div>
            <div className="form-row">
              <label className="field">
                <span className="mono muted">WIDTH (FT)</span>
                <input
                  className="input"
                  type="number"
                  min="8"
                  max="400"
                  value={form.width_ft}
                  onChange={(e) => setForm({ ...form, width_ft: e.target.value })}
                />
              </label>
              <label className="field">
                <span className="mono muted">DEPTH (FT)</span>
                <input
                  className="input"
                  type="number"
                  min="8"
                  max="400"
                  value={form.depth_ft}
                  onChange={(e) => setForm({ ...form, depth_ft: e.target.value })}
                />
              </label>
              <div className="field field-end">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {busy ? "Creating…" : "Create project"}
                </button>
              </div>
            </div>
          </form>
        )}

        {loading ? (
          <div className="notice">Loading projects…</div>
        ) : projects.length === 0 ? (
          <div className="card empty">
            <h2 className="serif">No projects yet</h2>
            <p className="muted">
              Start with a footprint. You can draw walls and see the 3D view in
              the next step.
            </p>
            <button className="btn btn-primary" onClick={() => setShowForm(true)}>
              + New project
            </button>
          </div>
        ) : (
          <div className="project-grid">
            {projects.map((p) => {
              const plan = p.plan || {};
              const w = plan.width_ft || 0;
              const d = plan.depth_ft || 0;
              return (
                <div className="card project-card" key={p.id}>
                  <div className="mono muted">
                    {fmtFtIn(w)} × {fmtFtIn(d)} · {Math.round(w * d).toLocaleString()} SQ FT
                  </div>
                  <h2 className="serif">
                    <Link to={`/app/projects/${p.id}`}>{p.name}</Link>
                  </h2>
                  {p.address && <div className="muted">{p.address}</div>}
                  {p.role && p.role !== "owner" && (
                    <div className="mono accent">SHARED · {p.role.toUpperCase()}</div>
                  )}
                  <div className="project-meta mono muted">
                    {(plan.interior_walls || []).length} INTERIOR WALL
                    {(plan.interior_walls || []).length === 1 ? "" : "S"} ·
                    UPDATED {new Date(p.updated_at).toLocaleDateString()}
                  </div>
                  <div className="project-actions">
                    <Link to={`/app/projects/${p.id}`} className="btn btn-primary btn-sm">
                      Open
                    </Link>
                    {(!p.role || p.role === "owner") && (
                      <button className="btn btn-ghost btn-sm" onClick={() => remove(p)}>
                        Delete
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>
    </div>
  );
}
