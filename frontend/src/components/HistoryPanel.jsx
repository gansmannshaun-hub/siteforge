import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api.js";
import { fmtFtIn } from "../lib/plan.js";

export default function HistoryPanel({
  projectId,
  canEdit,
  baseUpdatedAt,
  syncKey,
  onRestored,
  onConflict,
}) {
  const [versions, setVersions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(() => {
    setLoading(true);
    api(`/projects/${projectId}/versions`)
      .then((rows) => {
        setVersions(rows);
        setError("");
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [projectId]);

  useEffect(() => {
    // Reload when the parent loads a newer version (for example after a conflict).
    setError("");
    load();
  }, [load, syncKey]);

  // The By column shows the user. Keep the version label short.
  const versionTitle = (v) => {
    const suffix = v.user_email ? ` by ${v.user_email}` : "";
    return suffix && v.label.endsWith(suffix)
      ? v.label.slice(0, -suffix.length)
      : v.label;
  };

  const restore = async (version) => {
    setError("");
    setNotice("");
    setBusy(version.id);
    try {
      const data = await api(
        `/projects/${projectId}/versions/${version.id}/restore`,
        { method: "POST", body: { base_updated_at: baseUpdatedAt } }
      );
      onRestored?.(data.project);
      setNotice(
        "Restored this version. A copy of the current plan is kept in history."
      );
      load();
    } catch (e) {
      if (e.status === 409 && e.detail?.current) onConflict?.(e.detail.current);
      setError(e.message);
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="panel-stack">
      <div className="card">
        <div className="mono muted">PLAN HISTORY</div>
        <h2 className="serif">Earlier plan versions</h2>
        <p className="muted">
          SiteForge keeps a copy of the plan and settings before each edit,
          AI plan apply, or restore. Restoring a version also keeps the
          current plan, so nothing is lost.
        </p>
        {error && <div className="notice error">{error}</div>}
        {notice && <div className="notice">{notice}</div>}
        {loading ? (
          <div className="notice">Loading history…</div>
        ) : versions.length === 0 ? (
          <div className="notice">
            No plan versions yet. The first edit or AI plan apply creates one.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>By</th>
                  <th>Footprint</th>
                  <th className="num">Walls</th>
                  <th>When</th>
                  {canEdit && <th />}
                </tr>
              </thead>
              <tbody>
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td>{versionTitle(v)}</td>
                    <td className="muted">{v.user_email}</td>
                    <td>
                      {fmtFtIn(v.plan.width_ft)} × {fmtFtIn(v.plan.depth_ft)}
                    </td>
                    <td className="num">
                      {(v.plan.interior_walls || []).length}
                    </td>
                    <td className="muted">
                      {new Date(v.created_at).toLocaleString()}
                    </td>
                    {canEdit && (
                      <td className="row-actions">
                        <button
                          className="btn btn-primary btn-sm"
                          onClick={() => restore(v)}
                          disabled={busy === v.id}
                        >
                          {busy === v.id ? "Restoring…" : "Restore"}
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
