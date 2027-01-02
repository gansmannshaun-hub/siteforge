import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api, setToken } from "../lib/api.js";

export default function Auth() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const [mode, setMode] = useState(
    params.get("mode") === "register" ? "register" : "login"
  );
  const next = params.get("next") || "";
  const [name, setName] = useState("");
  const [email, setEmail] = useState(params.get("email") || "");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError("");
    setNotice("");
  };

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    setBusy(true);
    try {
      if (mode === "forgot") {
        const data = await api("/auth/forgot-password", {
          method: "POST",
          body: { email },
          auth: false,
        });
        setNotice(data.message || "Check your email for a reset link.");
        return;
      }
      const body =
        mode === "register"
          ? { name, email, password }
          : { email, password };
      const data = await api(`/auth/${mode}`, { method: "POST", body, auth: false });
      setToken(data.token);
      const dest = next.startsWith("/") && !next.startsWith("//") ? next : "/app";
      nav(dest, { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const heading =
    mode === "forgot"
      ? "Reset your password"
      : mode === "register"
        ? "Create your account"
        : "Sign in";
  const kicker =
    mode === "forgot"
      ? "RESET PASSWORD"
      : mode === "register"
        ? "NEW ACCOUNT"
        : "WELCOME BACK";
  const buttonLabel =
    mode === "forgot"
      ? "Send reset link"
      : mode === "register"
        ? "Create account"
        : "Sign in";

  return (
    <div className="site">
      <TopBar />
      <main className="container auth-wrap">
        <div className="card auth-card">
          <div className="mono accent">{kicker}</div>
          <h1 className="serif">{heading}</h1>
          {mode === "forgot" && (
            <p className="muted">
              Enter your email address. We will send you a link to choose a new
              password.
            </p>
          )}
          <form onSubmit={submit} className="form">
            {mode === "register" && (
              <label className="field">
                <span className="mono muted">NAME</span>
                <input
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  maxLength={80}
                  autoComplete="name"
                />
              </label>
            )}
            <label className="field">
              <span className="mono muted">EMAIL</span>
              <input
                className="input"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </label>
            {mode !== "forgot" && (
              <label className="field">
                <span className="mono muted">
                  PASSWORD{mode === "register" ? " (MIN 8 CHARACTERS)" : ""}
                </span>
                <input
                  className="input"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={mode === "register" ? 8 : 1}
                  autoComplete={
                    mode === "register" ? "new-password" : "current-password"
                  }
                />
              </label>
            )}
            {error && <div className="notice error">{error}</div>}
            {notice && <div className="notice">{notice}</div>}
            <button className="btn btn-primary btn-lg" type="submit" disabled={busy}>
              {busy ? "Please wait…" : buttonLabel}
            </button>
          </form>
          <div className="auth-switch muted">
            {mode === "forgot" ? (
              <>
                Remembered your password?{" "}
                <button className="link-btn" onClick={() => switchMode("login")}>
                  Sign in
                </button>
              </>
            ) : mode === "register" ? (
              <>
                Already have an account?{" "}
                <button className="link-btn" onClick={() => switchMode("login")}>
                  Sign in
                </button>
              </>
            ) : (
              <>
                No account yet?{" "}
                <button className="link-btn" onClick={() => switchMode("register")}>
                  Create one
                </button>
              </>
            )}
          </div>
          {mode === "login" && (
            <div className="auth-switch">
              <button className="link-btn mono muted" onClick={() => switchMode("forgot")}>
                Forgot password?
              </button>
            </div>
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
