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
import { api } from "../lib/api.js";

const TABS = [
  { id: "plan", label: "2D PLAN" },
  { id: "model", label: "3D VIEW" },
  { id: "takeoff", label: "TAKEOFF" },
  { id: "ai", label: "AI PLAN" },
  { id: "site", label: "SITE" },
  { id: "team", label: "TEAM" },
  { id: "share", label: "SHARE" },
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
  const loadedRef = useRef(false);
  const saveTimer = useRef(null);
  const statusTimer = useRef(null);

  const role = project?.role || "owner";
  const canEdit = role !== "viewer";
  const canManage = role === "owner" || role === "pm";

  useEffect(() => {
    api("/auth/me").then(setUser).catch(() => {});
    api(`/projects/${id}`)
      .then((p) => {
        setProject(p);
        setPlan(p.plan);
        setSettings(p.settings);
        setMeta({ name: p.name, address: p.address || "" });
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
        const updated = await api(`/projects/${id}`, { method: "PUT", body: patch });
        setProject(updated);
        setStatus("Saved");
        clearTimeout(statusTimer.current);
        statusTimer.current = setTimeout(() => setStatus(""), 1500);
      } catch (e) {
        setStatus("");
        setError(e.message);
      }
    },
    [id]
  );

  useEffect(() => {
    if (!loadedRef.current || !plan || !settings || !canEdit) return;
    setStatus("Saving…");
    clearTimeout(saveTimer.current);
    saveTimer.current = setTimeout(() => {
      saveNow({ plan, settings });
    }, 800);
    return () => clearTimeout(saveTimer.current);
  }, [plan, settings, saveNow, canEdit]);

  const saveMeta = () => {
    if (!project || !canEdit) return;
    if (meta.name.trim() === project.name && meta.address.trim() === (project.address || ""))
      return;
    if (!meta.name.trim()) {
      setMeta({ name: project.name, address: meta.address });
      return;
    }
    saveNow({ name: meta.name.trim(), address: meta.address.trim() });
  };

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
        {error && <div className="notice error">{error}</div>}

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
          <PlanEditor
            plan={plan}
            onChange={canEdit ? setPlan : () => {}}
            readOnly={!canEdit}
          />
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
              <label className="field color-field">
                <span className="mono muted">WALL COLOR</span>
                <input
                  type="color"
                  value={settings.wall_color}
                  disabled={!canEdit}
                  onChange={(e) =>
                    setSettings({ ...settings, wall_color: e.target.value })
                  }
                />
              </label>
              <label className="field color-field">
                <span className="mono muted">ROOF COLOR</span>
                <input
                  type="color"
                  value={settings.roof_color}
                  disabled={!canEdit}
                  onChange={(e) =>
                    setSettings({ ...settings, roof_color: e.target.value })
                  }
                />
              </label>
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
            onApplied={(p) => {
              setProject(p);
              setPlan(p.plan);
              setSettings(p.settings);
            }}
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
      </main>
    </div>
  );
}
