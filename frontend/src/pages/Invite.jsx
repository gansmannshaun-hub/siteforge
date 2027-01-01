import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { api, getToken, setToken } from "../lib/api.js";

export default function Invite() {
  const { token } = useParams();
  const nav = useNavigate();
  const logged = !!getToken();
  const [invite, setInvite] = useState(null);
  const [user, setUser] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api(`/invites/${token}`, { auth: false })
      .then(setInvite)
      .catch((e) => setError(e.message));
    if (logged) {
      api("/auth/me").then(setUser).catch(() => {});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const next = `/invite/${token}`;
  const signInLink = `/signin?next=${encodeURIComponent(next)}${
    invite ? `&email=${encodeURIComponent(invite.email)}` : ""
  }`;
  const signUpLink = `${signInLink}&mode=register`;

  const accept = async () => {
    setError("");
    setBusy(true);
    try {
      const r = await api(`/invites/${token}/accept`, { method: "POST" });
      nav(`/app/projects/${r.project_id}`, { replace: true });
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  const switchAccount = () => {
    setToken(null);
    nav(signInLink);
  };

  const wrongUser =
    user && invite && user.email.toLowerCase() !== invite.email.toLowerCase();

  return (
    <div className="site">
      <TopBar user={user} />
      <main className="container auth-wrap">
        <div className="card auth-card invite-card">
          {error && !invite && (
            <>
              <h1 className="serif">Invite not available</h1>
              <p className="muted">{error}</p>
              <Link to="/" className="btn btn-ghost">
                Go to SiteForge
              </Link>
            </>
          )}
          {!invite && !error && <div className="notice">Loading invite…</div>}
          {invite && (
            <>
              <div className="mono accent">PROJECT INVITE</div>
              <h1 className="serif">{invite.project_name}</h1>
              <p className="muted">
                {invite.invited_by_name} invited <b>{invite.email}</b> to join as{" "}
                <b>{invite.role}</b>.
              </p>
              {error && <div className="notice error">{error}</div>}
              {notice && <div className="notice">{notice}</div>}

              {invite.accepted ? (
                <div className="notice">
                  This invite was already accepted.
                  {logged && !wrongUser && (
                    <>
                      {" "}
                      <Link to={`/app/projects/${invite.project_id}`} className="link-btn">
                        Open the project
                      </Link>
                    </>
                  )}
                </div>
              ) : !logged ? (
                <div className="form">
                  <p className="muted">
                    Sign in or create an account with <b>{invite.email}</b> to accept.
                  </p>
                  <Link to={signInLink} className="btn btn-primary btn-lg">
                    Sign in
                  </Link>
                  <div className="auth-switch">
                    <Link to={signUpLink} className="link-btn">
                      Create an account
                    </Link>
                  </div>
                </div>
              ) : wrongUser ? (
                <div className="form">
                  <div className="notice">
                    You are signed in as {user.email}. This invite was sent to{" "}
                    {invite.email}.
                  </div>
                  <button className="btn btn-ghost" onClick={switchAccount}>
                    Sign in with the invited email
                  </button>
                </div>
              ) : (
                <button className="btn btn-primary btn-lg" onClick={accept} disabled={busy}>
                  {busy ? "Accepting…" : "Accept invite"}
                </button>
              )}
              <div className="auth-switch">
                <Link to="/" className="mono muted">
                  ← Back to home
                </Link>
              </div>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
