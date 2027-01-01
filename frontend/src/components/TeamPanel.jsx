import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api.js";

const ROLES = [
  { id: "pm", label: "Project manager", hint: "Can edit and manage members" },
  { id: "estimator", label: "Estimator", hint: "Can edit the plan and takeoff" },
  { id: "viewer", label: "Viewer", hint: "Read only" },
];

const ACTION_LABELS = {
  "project.created": "created the project",
  "project.updated": "updated the project details",
  "plan.updated": "updated the plan or settings",
  "project.shared": "created a share link",
  "project.unshared": "revoked the share link",
  "member.invited": "invited a teammate",
  "member.accepted": "joined the project",
  "member.role_changed": "changed a teammate role",
  "member.removed": "removed a teammate",
  "document.analyzed": "uploaded and analyzed a plan",
  "document.applied": "applied an AI plan",
  "site.captured": "captured a site image",
  "site.cleared": "removed the site image",
};

const roleLabel = (id) => ROLES.find((r) => r.id === id)?.label || id;

export default function TeamPanel({ projectId, role }) {
  const canManage = role === "owner" || role === "pm";
  const [members, setMembers] = useState([]);
  const [owner, setOwner] = useState(null);
  const [activity, setActivity] = useState([]);
  const [email, setEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("estimator");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [inviteLink, setInviteLink] = useState("");

  const load = useCallback(() => {
    api(`/projects/${projectId}/members`)
      .then((d) => {
        setOwner(d.owner);
        setMembers(d.members || []);
      })
      .catch((e) => setError(e.message));
    api(`/projects/${projectId}/activity?limit=50`)
      .then(setActivity)
      .catch(() => {});
  }, [projectId]);

  useEffect(() => {
    setNotice("");
    setInviteLink("");
    load();
  }, [load]);

  const invite = async (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setError("");
    setNotice("");
    setInviteLink("");
    try {
      const res = await api(`/projects/${projectId}/members`, {
        method: "POST",
        body: { email: email.trim(), role: inviteRole },
      });
      setEmail("");
      if (res.email_sent) {
        setNotice(`Invite email sent to ${res.email}.`);
      } else {
        setNotice(
          `Invite created for ${res.email}. Email is not set up on this server, so send this link yourself:`
        );
        setInviteLink(res.invite_url);
      }
      load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const changeRole = async (member, nextRole) => {
    setError("");
    setNotice("");
    try {
      await api(`/projects/${projectId}/members/${member.id}`, {
        method: "PATCH",
        body: { role: nextRole },
      });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  const remove = async (member) => {
    if (!window.confirm(`Remove ${member.email} from this project?`)) return;
    setError("");
    setNotice("");
    try {
      await api(`/projects/${projectId}/members/${member.id}`, { method: "DELETE" });
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="panel-stack">
      <div className="card">
        <div className="mono muted">TEAM · YOUR ROLE IS {String(role || "owner").toUpperCase()}</div>
        <h2 className="serif">People on this project</h2>
        {error && <div className="notice error">{error}</div>}
        {notice && <div className="notice">{notice}</div>}
        {inviteLink && (
          <div className="share-link-row">
            <input className="input" readOnly value={inviteLink} onFocus={(e) => e.target.select()} />
            <button
              className="btn btn-primary"
              onClick={() => navigator.clipboard?.writeText(inviteLink)}
            >
              Copy link
            </button>
          </div>
        )}

        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Person</th>
                <th>Role</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {owner && (
                <tr>
                  <td>
                    {owner.name} <span className="muted">({owner.email})</span>
                  </td>
                  <td>Owner</td>
                  <td className="muted">Active</td>
                  <td />
                </tr>
              )}
              {members.map((m) => (
                <tr key={m.id}>
                  <td>{m.email}</td>
                  <td>
                    {canManage ? (
                      <select
                        className="input input-sm role-select"
                        value={m.role}
                        onChange={(e) => changeRole(m, e.target.value)}
                        aria-label={`Role for ${m.email}`}
                      >
                        {ROLES.map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.label}
                          </option>
                        ))}
                      </select>
                    ) : (
                      roleLabel(m.role)
                    )}
                  </td>
                  <td className="muted">{m.accepted ? "Accepted" : "Invite pending"}</td>
                  <td className="row-actions">
                    {canManage && (
                      <button className="btn btn-danger btn-sm" onClick={() => remove(m)}>
                        Remove
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {members.length === 0 && (
          <p className="muted">No teammates yet. Only the owner is on this project.</p>
        )}

        {canManage ? (
          <form className="invite-form" onSubmit={invite}>
            <div className="mono muted team-subhead">INVITE A TEAMMATE</div>
            <div className="form-row">
              <label className="field">
                <span className="mono muted">EMAIL</span>
                <input
                  className="input"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="teammate@example.com"
                  required
                />
              </label>
              <label className="field">
                <span className="mono muted">ROLE</span>
                <select
                  className="input"
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                >
                  {ROLES.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.label} — {r.hint}
                    </option>
                  ))}
                </select>
              </label>
              <div className="field field-end">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {busy ? "Inviting…" : "Send invite"}
                </button>
              </div>
            </div>
          </form>
        ) : (
          <p className="mono muted panel-note">
            ONLY OWNERS AND PROJECT MANAGERS CAN INVITE OR CHANGE PEOPLE
          </p>
        )}
      </div>

      <div className="card">
        <div className="mono muted">ACTIVITY</div>
        <h3 className="serif">What changed on this project</h3>
        {activity.length === 0 ? (
          <p className="muted">No activity yet.</p>
        ) : (
          <ul className="activity-list">
            {activity.map((a) => (
              <li key={a.id}>
                <span className="mono muted">
                  {new Date(a.created_at).toLocaleString()}
                </span>
                <span>
                  <b>{a.user_email}</b>{" "}
                  {ACTION_LABELS[a.action] || a.action}
                  {a.target_name ? ` · ${a.target_name}` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
