import { Link, useNavigate } from "react-router-dom";
import { getToken, setToken } from "../lib/api.js";

export default function TopBar({ user }) {
  const nav = useNavigate();
  const logged = !!getToken();
  return (
    <header className="topbar">
      <Link to="/" className="brand">
        SITE<span>FORGE</span>
      </Link>
      <nav className="topnav">
        {logged ? (
          <>
            <Link to="/app" className="btn btn-ghost btn-sm">
              Projects
            </Link>
            <Link to="/billing" className="btn btn-ghost btn-sm">
              Billing
            </Link>
            {user && <span className="mono muted user-name">{user.name}</span>}
            <button
              className="btn btn-ghost btn-sm"
              onClick={() => {
                setToken(null);
                nav("/signin");
              }}
            >
              Log out
            </button>
          </>
        ) : (
          <>
            <Link to="/signin" className="btn btn-ghost btn-sm">
              Sign in
            </Link>
            <Link to="/signin?mode=register" className="btn btn-primary btn-sm">
              Create account
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
