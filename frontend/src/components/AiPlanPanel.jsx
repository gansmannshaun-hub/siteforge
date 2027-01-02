import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api.js";
import { fmtFtIn } from "../lib/plan.js";

const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const MAX_PDF_BYTES = 15 * 1024 * 1024;
const ALLOWED = [
  "image/png",
  "image/jpeg",
  "image/webp",
  "application/pdf",
];

function mediaTypeOf(file) {
  const t = (file.type || "").toLowerCase();
  if (ALLOWED.includes(t)) return t;
  const name = (file.name || "").toLowerCase();
  if (name.endsWith(".png")) return "image/png";
  if (name.endsWith(".jpg") || name.endsWith(".jpeg")) return "image/jpeg";
  if (name.endsWith(".webp")) return "image/webp";
  if (name.endsWith(".pdf")) return "application/pdf";
  return "";
}

function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Could not read the file"));
    reader.readAsDataURL(file);
  });
}

export default function AiPlanPanel({
  projectId,
  canEdit,
  baseUpdatedAt,
  syncKey,
  onApplied,
  onConflict,
}) {
  const [docs, setDocs] = useState([]);
  const [active, setActive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [applying, setApplying] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const inputRef = useRef(null);

  const load = useCallback(() => {
    api(`/projects/${projectId}/documents`)
      .then(setDocs)
      .catch((e) => setError(e.message));
  }, [projectId]);

  useEffect(() => {
    setActive(null);
    setNotice("");
    setError("");
    load();
  }, [load]);

  useEffect(() => {
    // A newer project version was loaded. Clear any conflict error.
    setError("");
  }, [syncKey]);

  const upload = async (file) => {
    if (!file) return;
    setError("");
    setNotice("");
    const media_type = mediaTypeOf(file);
    if (!media_type) {
      setError("Upload a PNG, JPG, WebP, or PDF plan file.");
      return;
    }
    const isPdf = media_type === "application/pdf";
    if (file.size > (isPdf ? MAX_PDF_BYTES : MAX_IMAGE_BYTES)) {
      setError(
        isPdf
          ? "The PDF is too large (max 15 MB)."
          : "The image is too large (max 8 MB)."
      );
      return;
    }
    setBusy(true);
    try {
      const dataUrl = await readAsDataUrl(file);
      const doc = await api(`/projects/${projectId}/documents`, {
        method: "POST",
        body: {
          filename: file.name,
          media_type,
          image_base64: dataUrl.split(",")[1] || "",
        },
      });
      setActive(doc);
      setNotice("The AI read the plan. Check the result, then apply it to the plan.");
      load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const apply = async (doc) => {
    setError("");
    setNotice("");
    setApplying(doc.id);
    try {
      const data = await api(`/projects/${projectId}/documents/${doc.id}/apply`, {
        method: "POST",
        body: { base_updated_at: baseUpdatedAt },
      });
      onApplied?.(data.project);
      setNotice("Applied to the plan. Open 2D PLAN to check the walls.");
    } catch (e) {
      if (e.status === 409 && e.detail?.current) onConflict?.(e.detail.current);
      setError(e.message);
    } finally {
      setApplying("");
    }
  };

  const remove = async (doc) => {
    setError("");
    try {
      await api(`/projects/${projectId}/documents/${doc.id}`, { method: "DELETE" });
      if (active?.id === doc.id) setActive(null);
      load();
    } catch (e) {
      setError(e.message);
    }
  };

  const shown = active || docs[0] || null;

  return (
    <div className="panel-stack">
      <div className="card">
        <div className="mono muted">AI PLAN VISION</div>
        <h2 className="serif">Read a floor plan image or PDF</h2>
        <p className="muted">
          Upload a floor plan as a PNG, JPG, or WebP image (max 8 MB), or a
          PDF (max 15 MB). For a PDF, the AI reads the first page. The AI
          reads the building size and the interior walls. Nothing changes in
          your plan until you click apply.
        </p>
        {error && <div className="notice error">{error}</div>}
        {notice && <div className="notice">{notice}</div>}
        {canEdit ? (
          <div className="ai-upload-row">
            <input
              ref={inputRef}
              className="input"
              type="file"
              accept="image/png,image/jpeg,image/webp,application/pdf,.pdf"
              disabled={busy}
              onChange={(e) => upload(e.target.files && e.target.files[0])}
              aria-label="Floor plan image or PDF"
            />
            {busy && <span className="mono accent">ANALYZING… THIS CAN TAKE UP TO A MINUTE</span>}
          </div>
        ) : (
          <div className="notice">View-only access: you cannot upload a plan.</div>
        )}
        <p className="mono muted panel-note">
          AI VISUAL ANALYSIS NEEDS AN OPENAI KEY ON THE SERVER
        </p>
      </div>

      {shown && (
        <div className="card">
          <div className="mono muted">
            LATEST RESULT · <span className="file-name">{shown.filename}</span>
          </div>
          <p>{shown.summary}</p>
          <div className="stat-row">
            <div className="stat">
              <div className="stat-num">
                {fmtFtIn(shown.layout.width_ft)} × {fmtFtIn(shown.layout.depth_ft)}
              </div>
              <div className="mono muted">FOOTPRINT</div>
            </div>
            <div className="stat">
              <div className="stat-num">{(shown.layout.interior_walls || []).length}</div>
              <div className="mono muted">INTERIOR WALLS</div>
            </div>
            <div className="stat">
              <div className="stat-num">
                {Math.round(shown.layout.width_ft * shown.layout.depth_ft).toLocaleString()}
              </div>
              <div className="mono muted">FLOOR AREA · SQ FT</div>
            </div>
          </div>
          {shown.rooms && shown.rooms.length > 0 && (
            <div className="chip-row">
              {shown.rooms.map((r, i) => (
                <span className="chip mono" key={`${r.name}-${i}`}>
                  {r.name}
                  {r.approx_sqft ? ` · ${Math.round(r.approx_sqft)} SF` : ""}
                </span>
              ))}
            </div>
          )}
          {shown.notes && shown.notes.length > 0 && (
            <ul className="notes-list muted">
              {shown.notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
          {canEdit ? (
            <button
              className="btn btn-primary"
              onClick={() => apply(shown)}
              disabled={applying === shown.id}
            >
              {applying === shown.id ? "Applying…" : "Apply to plan"}
            </button>
          ) : null}
        </div>
      )}

      {docs.length > 0 && (
        <div className="card">
          <div className="mono muted">UPLOADED PLANS</div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>File</th>
                  <th>Footprint</th>
                  <th className="num">Walls</th>
                  <th>When</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}>
                    <td>{d.filename}</td>
                    <td>
                      {fmtFtIn(d.layout.width_ft)} × {fmtFtIn(d.layout.depth_ft)}
                    </td>
                    <td className="num">{(d.layout.interior_walls || []).length}</td>
                    <td className="muted">
                      {new Date(d.created_at).toLocaleString()}
                    </td>
                    <td className="row-actions">
                      <button className="btn btn-ghost btn-sm" onClick={() => setActive(d)}>
                        View
                      </button>
                      {canEdit && (
                        <>
                          <button
                            className="btn btn-primary btn-sm"
                            onClick={() => apply(d)}
                            disabled={applying === d.id}
                          >
                            Apply
                          </button>
                          <button
                            className="btn btn-danger btn-sm"
                            onClick={() => remove(d)}
                          >
                            Delete
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
