import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api, getToken } from "../lib/api.js";

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [state, setState] = useState(token ? "loading" : "error");
  const [message, setMessage] = useState(
    token
      ? ""
      : "This verification link is incomplete. Open the link in your email again."
  );

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    api("/auth/verify-email", {
      method: "POST",
      body: { token },
      auth: false,
    })
      .then(() => {
        if (!cancelled) {
          setState("success");
          setMessage("Your email address is verified.");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setState("error");
          setMessage(
            err.status === 422
              ? "This verification link is invalid or has expired."
              : err.message
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const signedIn = !!getToken();
  const nextLink = signedIn ? "/app" : "/signin";

  return (
    <div className="site">
      <TopBar />
      <main className="container auth-wrap">
        <div className="card auth-card">
          <div className="mono accent">EMAIL VERIFICATION</div>
          <h1 className="serif">Verify your email</h1>
          {state === "loading" && <div className="notice">Checking your link…</div>}
          {state === "success" && <div className="notice">{message}</div>}
          {state === "error" && <div className="notice error">{message}</div>}
          {state !== "loading" && (
            <Link to={nextLink} className="btn btn-primary btn-lg">
              {signedIn ? "Open your projects" : "Sign in"}
            </Link>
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
