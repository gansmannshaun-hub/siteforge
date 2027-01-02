import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import PlanEditor from "../components/PlanEditor.jsx";
import Viewer3D from "../components/Viewer3D.jsx";
import Takeoff from "../components/Takeoff.jsx";
import SharePanel from "../components/SharePanel.jsx";
import AiPlanPanel from "../components/AiPlanPanel.jsx";
import SitePanel from "../components/SitePanel.jsx";
import TeamPanel from "../components/TeamPanel.jsx";
import HistoryPanel from "../components/HistoryPanel.jsx";
import LayerPanel from "../components/LayerPanel.jsx";
import { api } from "../lib/api.js";
import { normalizeLayers } from "../lib/layers.js";

const TABS = [
  { id: "plan", label: "2D PLAN" },
  { id: "model", label: "3D VIEW" },
  { id: "takeoff", label: "TAKEOFF" },
  { id: "ai", label: "AI PLAN" },
  { id: "site", label: "SITE" },
  { id: "team", label: "TEAM" },
  { id: "share", label: "SHARE" },
  { id: "history", label: "HISTORY" },
];

export default function Workspace() {
  const { id } = useParams();
  const nav = useNavigate();
  const [user, setUser] = useState(null);
  const [project, setProject] = useState(null);
  const [plan, setPlan] = useState(null);
  const [settings, setSettings] = useState(null);
  const [site, setSite] = useState(null);
  const [meta, setMeta] = useState({ name: "", address: "" });
  const [tab, setTab] = useState("plan");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [conflict, setConflict] = useState(null);
  const [syncKey, setSyncKey] = useState(0);
  const loadedRef = useRef(false);
  const saveTimer = useRef(null);
  const statusTimer = useRef(null);
  const baseRef = useRef(null);
  const skipSaveRef = useRef(false);

  const role = project?.role || "owner";
  const canEdit = role !== "viewer";
  const canManage = role === "owner" || role === "pm";
  const layerSettings = plan && settings ? normalizeLayers(settings) : null;
  // Copy the exterior and roofing colors into the old keys too, so anything
  // that still reads wall_color or roof_color stays in step.
  const changeLayers = (next) =>
    setSettings((s) => ({
      ...s,
      layers: next,
      wall_color: next.exterior?.color || s.wall_color,
      roof_color: next.roofing?.color || s.roof_color,
    }));

  useEffect(() => {
    api("/auth/me").then(setUser).catch(() => {});
    api(`/projects/${id}`)
      .then((p) => {
        // The server already has this state. Do not save it back on load.
        skipSaveRef.current = true;
        window.setTimeout(() => {
          skipSaveRef.current = false;
        }, 500);
        setProject(p);
        setPlan(p.plan);
        setSettings(p.settings);
        setMeta({ name: p.name, address: p.address || "" });
        baseRef.current = p.updated_at;
        loadedRef.current = true;
      })
      .catch((e) => {
        if (e.status === 401) nav("/signin");
        else setError(e.message);
      });
    api(`/projects/${id}/site`)
      .then((d) => setSite(d && d.captured ? d : null))
      .catch(() => {});
    return () => {
      clearTimeout(saveTimer.current);
      clearTimeout(statusTimer.current);
    };
  }, [id, nav]);

  const saveNow = useCallback(
    async (patch) => {
      setStatus("Saving…");
      try {
        const updated = await api(`/projects/${id}`, {
          method: "PUT",
          body: { ...patch, base_updated_at: baseRef.current },
        });
        setProject(updated);
        baseRef.current = updated.updated_at;
        setStatus("Saved");
        setError("");
        clearTimeout(statusTimer.current);
        statusTimer.current = setTimeout(() => setStatus(""), 1500);
      } catch (e) {
        setStatus("");
        if (e.status === 409 && e.detail?.current) {
          clearTimeout(saveTimer.current);
          setConflict({ current: e.detail.current, patch });
          setError(e.message);
        } else {
          setError(e.message);
        }
      }
    },
    [id]
  );

  // Replace the local state with a project object from the server. The next
  // save effect is skipped because the server already has this state.
  const applyServerProject = useCallback((p) => {
    clearTimeout(saveTimer.current);
    clearTimeout(statusTimer.current);
    skipSaveRef.current = true;
    // If the incoming plan matches local state, the save effect may not run.
    // Clear the flag shortly after so later edits still save.
    window.setTimeout(() => {
      skipSaveRef.current = false;
    }, 500);
    setProject(p);
    setPlan(p.plan);
    setSettings(p.settings);
    setMeta({ name: p.name, address: p.address || "" });
    baseRef.current = p.updated_at;
    setConflict(null);
    setError("");
    setStatus("");
    setSyncKey((k) => k + 1);
  }, []);

  useEffect(() => {
    if (!loadedRef.current || !plan || !settings || !canEdit) return;
    if (conflict) return;
    if (skipSaveRef.current) {
      skipSaveRef.current = false;
      return;
    }
    setStatus("Saving…");
    clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => {
      saveNow({ plan, settings });
    }, 800);
    return () => clearTimeout(saveTimer.current);
  }, [plan, settings, saveNow, canEdit, conflict]);

  const saveMeta = () => {
    if (!project || !canEdit || conflict) return;
    if (meta.name.trim() === project.name && meta.address.trim() === (project.address || ""))
      return;
    if (!meta.name.trim()) {
      setMeta({ name: project.name, address: meta.address });
      return;
    }
    saveNow({ name: meta.name.trim(), address: meta.address.trim() });
  };

  const loadLatest = () => {
    if (!conflict?.current) return;
    applyServerProject(conflict.current);
  };

  const overwrite = async () => {
    if (!conflict?.patch) return;
    const patch = conflict.patch;
    const base = conflict.current?.updated_at || baseRef.current;
    setStatus("Saving…");
    try {
      const updated = await api(`/projects/${id}`, {
        method: "PUT",
        body: { ...patch, base_updated_at: base },
      });
      setProject(updated);
      baseRef.current = updated.updated_at;
      setConflict(null);
      setError("");
      setStatus("Saved");
      clearTimeout(statusTimer.current);
      statusTimer.current = setTimeout(() => setStatus(""), 1500);
    } catch (e) {
      if (e.status === 409 && e.detail?.current) {
        setConflict({ current: e.detail.current, patch });
      } else {
        setError(e.message);
      }
      setStatus("");
    }
  };

  const flagConflict = useCallback((current) => {
    setConflict({ current, patch: null });
    setError("This project changed since you opened it. Load the latest version, then try again.");
  }, []);

  if (error && !project) {
    return (
      <div className="site">
        <TopBar user={user} />
        <main className="container">
          <div className="notice error">{error}</div>
          <Link to="/app" className="btn btn-ghost">
            ← Back to projects
          </Link>
        </main>
      </div>
    );
  }

  if (!project || !plan || !settings) {
    return (
      <div className="site">
        <TopBar user={user} />
        <main className="container">
          <div className="notice">Loading project…</div>
        </main>
      </div>
    );
  }

  return (
    <div className="site">
      <TopBar user={user} />
      <main className="container workspace">
        <div className="ws-head">
          <Link to="/app" className="btn btn-ghost btn-sm">
            ← Projects
          </Link>
          <input
            className="input title-input"
            value={meta.name}
            onChange={(e) => setMeta({ ...meta, name: e.target.value })}
            onBlur={saveMeta}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
            }}
            maxLength={120}
            aria-label="Project name"
            disabled={!canEdit}
          />
          <span className="mono muted save-status">{status}</span>
        </div>
        <div className="ws-address">
          <input
            className="input input-address"
            value={meta.address}
            placeholder="Address (optional)"
            onChange={(e) => setMeta({ ...meta, address: e.target.value })}
            onBlur={saveMeta}
            onKeyDown={(e) => {
              if (e.key === "Enter") e.currentTarget.blur();
            }}
            maxLength={200}
            aria-label="Project address"
            disabled={!canEdit}
          />
          {role !== "owner" && (
            <span className="mono accent role-tag">SHARED · {role.toUpperCase()}</span>
          )}
        </div>

        {!canEdit && (
          <div className="notice">You have view-only access to this project.</div>
        )}
        {error && !conflict && <div className="notice error">{error}</div>}
        {conflict && (
          <div className="notice error">
            <div>
              {error || "This project changed since you opened it. Choose what to keep."}
            </div>
            <div className="takeoff-actions">
              {conflict.current && (
                <button className="btn btn-primary btn-sm" onClick={loadLatest}>
                  Load latest version
                </button>
              )}
              {conflict.patch && (
                <button className="btn btn-ghost btn-sm" onClick={overwrite}>
                  Save my version anyway
                </button>
              )}
            </div>
          </div>
        )}

        <div className="tabs">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={`tab ${tab === t.id ? "active" : ""}`}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab === "plan" && (
          <div className="model-layout">
            <PlanEditor
              plan={plan}
              settings={settings}
              layers={layerSettings}
              onChange={canEdit ? setPlan : () => {}}
              readOnly={!canEdit}
            />
            <aside className="sidebar card">
              <LayerPanel
                layers={layerSettings}
                onChange={changeLayers}
                readOnly={!canEdit}
              />
              <p className="sidebar-note muted">
                Turn a layer on to show it on the plan. Changes save with the project.
              </p>
            </aside>
          </div>
        )}

        {tab === "model" && (
          <div className="model-layout">
            <Viewer3D plan={plan} settings={settings} height={560} site={site} />
            <aside className="sidebar card">
              <div className="mono accent">MODEL SETTINGS</div>
              <label className="field">
                <span className="mono muted">
                  WALL HEIGHT · {Number(settings.wall_height_ft).toFixed(1)} FT
                </span>
                <input
                  type="range"
                  min="6"
                  max="16"
                  step="0.5"
                  value={settings.wall_height_ft}
                  disabled={!canEdit}
                  onChange={(e) =>
                    setSettings({ ...settings, wall_height_ft: Number(e.target.value) })
                  }
                />
              </label>
              <label className="field">
                <span className="mono muted">ROOF TYPE</span>
                <select
                  className="input"
                  value={settings.roof_type}
                  disabled={!canEdit}
                  onChange={(e) =>
                    setSettings({ ...settings, roof_type: e.target.value })
                  }
                >
                  <option value="gable">Gable</option>
                  <option value="hip">Hip</option>
                  <option value="flat">Flat</option>
                </select>
              </label>
              <label className="field">
                <span className="mono muted">
                  ROOF PITCH · {Number(settings.roof_pitch)} / 12
                </span>
                <input
                  type="range"
                  min="0"
                  max="12"
                  step="1"
                  value={settings.roof_pitch}
                  disabled={!canEdit || settings.roof_type === "flat"}
                  onChange={(e) =>
                    setSettings({ ...settings, roof_pitch: Number(e.target.value) })
                  }
                />
              </label>
              <LayerPanel
                layers={layerSettings}
                onChange={changeLayers}
                readOnly={!canEdit}
              />
              <p className="sidebar-note muted">
                Drag to orbit. Scroll to zoom. Right-drag to pan.
                {site ? " The site image sits under the model." : ""}
              </p>
            </aside>
          </div>
        )}

        {tab === "takeoff" && (
          <Takeoff
            projectId={id}
            project={project}
            readOnly={!canEdit}
            onPrices={(prices) =>
              setSettings((s) => ({ ...s, prices: { ...(s.prices || {}), ...prices } }))
            }
          />
        )}

        {tab === "ai" && (
          <AiPlanPanel
            projectId={id}
            canEdit={canEdit}
            baseUpdatedAt={project.updated_at}
            syncKey={syncKey}
            onConflict={flagConflict}
            onApplied={applyServerProject}
          />
        )}

        {tab === "site" && (
          <SitePanel projectId={id} canEdit={canEdit} onSite={setSite} />
        )}

        {tab === "team" && <TeamPanel projectId={id} role={role} />}

        {tab === "share" && (
          <SharePanel
            project={project}
            canManage={canManage}
            onProject={(updater) => setProject(updater)}
          />
        )}

        {tab === "history" && (
          <HistoryPanel
            projectId={id}
            canEdit={canEdit}
            baseUpdatedAt={project.updated_at}
            syncKey={syncKey}
            onRestored={applyServerProject}
            onConflict={flagConflict}
          />
        )}
      </main>
    </div>
  );
}
