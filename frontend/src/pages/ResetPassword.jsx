import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (password.length < 8) {
      setError("Use at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("The two passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: { token, password },
        auth: false,
      });
      setDone(true);
    } catch (err) {
      setError(
        err.status === 422
          ? "This reset link is invalid or has expired."
          : err.message
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="site">
      <TopBar />
      <main className="container auth-wrap">
        <div className="card auth-card">
          <div className="mono accent">NEW PASSWORD</div>
          <h1 className="serif">Choose a new password</h1>
          {!token ? (
            <>
              <div className="notice error">
                This reset link is incomplete. Open the link in your email
                again.
              </div>
              <Link to="/signin" className="btn btn-primary btn-lg">
                Back to sign in
              </Link>
            </>
          ) : done ? (
            <>
              <div className="notice">
                Your password is updated. Sign in with the new password.
              </div>
              <Link to="/signin" className="btn btn-primary btn-lg">
                Sign in
              </Link>
            </>
          ) : (
            <form onSubmit={submit} className="form">
              <label className="field">
                <span className="mono muted">NEW PASSWORD (MIN 8 CHARACTERS)</span>
                <input
                  className="input"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={8}
                  autoComplete="new-password"
                />
              </label>
              <label className="field">
                <span className="mono muted">CONFIRM NEW PASSWORD</span>
                <input
                  className="input"
                  type="password"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  required
                  minLength={8}
                  autoComplete="new-password"
                />
              </label>
              {error && <div className="notice error">{error}</div>}
              <button className="btn btn-primary btn-lg" type="submit" disabled={busy}>
                {busy ? "Please wait…" : "Save new password"}
              </button>
            </form>
          )}
          <div className="auth-switch">
            <Link to="/" className="mono muted">
              ← Back to home
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
