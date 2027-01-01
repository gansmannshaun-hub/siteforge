import { useState } from "react";
import { api } from "../lib/api.js";

export default function SharePanel({ project, onProject, canManage = true }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  const url = project.share_token
    ? `${window.location.origin}/share/${project.share_token}`
    : "";

  const create = async () => {
    setBusy(true);
    setError("");
    try {
      const d = await api(`/projects/${project.id}/share`, { method: "POST" });
      onProject((p) => ({ ...p, share_token: d.share_token }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    if (!window.confirm("Revoke this share link? The old link will stop working."))
      return;
    setBusy(true);
    setError("");
    try {
      await api(`/projects/${project.id}/share`, { method: "DELETE" });
      onProject((p) => ({ ...p, share_token: null }));
      setCopied(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setError("Could not copy. Select the link and copy it by hand.");
    }
  };

  return (
    <div className="card share-panel">
      <div className="mono muted">PUBLIC SHARE LINK</div>
      <h2 className="serif">Send a read-only 3D view</h2>
      <p className="muted">
        Anyone with the link can open the 3D view and the area numbers. They
        cannot edit the plan. Unit prices stay private.
      </p>
      {error && <div className="notice error">{error}</div>}
      {url ? (
        <>
          <div className="share-link-row">
            <input className="input" readOnly value={url} onFocus={(e) => e.target.select()} />
            <button className="btn btn-primary" onClick={copy}>
              {copied ? "Copied" : "Copy link"}
            </button>
          </div>
          <div className="share-actions">
            <a className="btn btn-ghost" href={url} target="_blank" rel="noreferrer">
              Open link
            </a>
            {canManage && (
              <button className="btn btn-danger" onClick={revoke} disabled={busy}>
                Revoke link
              </button>
            )}
          </div>
        </>
      ) : canManage ? (
        <button className="btn btn-primary" onClick={create} disabled={busy}>
          {busy ? "Working…" : "Create share link"}
        </button>
      ) : (
        <p className="mono muted">
          ONLY OWNERS AND PROJECT MANAGERS CAN CREATE OR REVOKE A SHARE LINK
        </p>
      )}
    </div>
  );
}
