import { useCallback, useEffect, useState } from "react";
import { api, getToken } from "../lib/api.js";
import { money } from "../lib/plan.js";

export default function Takeoff({ projectId, project, onPrices, readOnly = false }) {
  const [data, setData] = useState(null);
  const [priceDraft, setPriceDraft] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setError("");
    api(`/projects/${projectId}/takeoff`)
      .then((d) => {
        setData(d);
        setPriceDraft({});
      })
      .catch((e) => setError(e.message));
  }, [projectId]);

  useEffect(() => {
    load();
  }, [load, project?.updated_at]);

  const priceOf = (row) =>
    priceDraft[row.key] !== undefined ? priceDraft[row.key] : row.unit_price;

  const total = data
    ? data.rows.reduce(
        (sum, r) => sum + (Number(priceOf(r)) || 0) * r.qty,
        0
      )
    : 0;

  const savePrices = async () => {
    if (!data) return;
    const merged = { ...(data.prices || {}) };
    let changed = false;
    for (const r of data.rows) {
      const v = priceDraft[r.key];
      if (v !== undefined && v !== "" && Number.isFinite(Number(v))) {
        merged[r.key] = Math.max(0, Number(v));
        changed = true;
      }
    }
    if (!changed) return;
    setBusy(true);
    setError("");
    try {
      await api(`/projects/${projectId}`, {
        method: "PUT",
        body: { settings: { ...(project.settings || {}), prices: merged } },
      });
      onPrices?.(merged);
      load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const exportCsv = async () => {
    setError("");
    try {
      const res = await fetch(`/api/projects/${projectId}/takeoff.csv`, {
        headers: { Authorization: `Bearer ${getToken()}` },
      });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "takeoff.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e.message);
    }
  };

  if (error && !data) return <div className="notice error">{error}</div>;
  if (!data) return <div className="notice">Loading takeoff…</div>;

  const s = data.stats;
  return (
    <div className="takeoff">
      <div className="stat-row">
        <div className="stat">
          <div className="stat-num">{s.floor_area_sqft.toLocaleString()}</div>
          <div className="mono muted">FLOOR AREA · SQ FT</div>
        </div>
        <div className="stat">
          <div className="stat-num">
            {s.exterior_wall_length_ft.toLocaleString()}
          </div>
          <div className="mono muted">EXTERIOR WALLS · LF</div>
        </div>
        <div className="stat">
          <div className="stat-num">
            {s.interior_wall_length_ft.toLocaleString()}
          </div>
          <div className="mono muted">INTERIOR WALLS · LF</div>
        </div>
        <div className="stat">
          <div className="stat-num">{s.roof_area_sqft.toLocaleString()}</div>
          <div className="mono muted">ROOF AREA · SQ FT</div>
        </div>
      </div>

      {error && <div className="notice error">{error}</div>}

      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Item</th>
              <th className="num">Quantity</th>
              <th>Unit</th>
              <th className="num">Unit price (USD)</th>
              <th className="num">Total</th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.key}>
                <td>{r.label}</td>
                <td className="num">{r.qty.toLocaleString()}</td>
                <td className="muted">{r.unit}</td>
                <td className="num">
                  <input
                    className="input input-sm price-input"
                    type="number"
                    min="0"
                    step="0.01"
                    value={priceOf(r)}
                    disabled={readOnly}
                    onChange={(e) =>
                      setPriceDraft((d) => ({
                        ...d,
                        [r.key]: e.target.value,
                      }))
                    }
                  />
                </td>
                <td className="num">
                  {money((Number(priceOf(r)) || 0) * r.qty)}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={4} className="total-label">
                TOTAL
              </td>
              <td className="num total-value">{money(total)}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div className="takeoff-actions">
        <button
          className="btn btn-primary"
          onClick={savePrices}
          disabled={readOnly || busy || Object.keys(priceDraft).length === 0}
        >
          {busy ? "Saving…" : "Save unit prices"}
        </button>
        <button className="btn btn-ghost" onClick={load}>
          Refresh
        </button>
        <button className="btn btn-ghost" onClick={exportCsv}>
          Export CSV
        </button>
        <span className="mono muted">
          QUANTITIES RUN ONLY ON SAVED PLAN CHANGES
        </span>
      </div>
    </div>
  );
}
