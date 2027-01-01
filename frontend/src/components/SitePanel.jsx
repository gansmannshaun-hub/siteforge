import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api.js";

export default function SitePanel({ projectId, canEdit, onSite }) {
  const [site, setSite] = useState(null);
  const [loaded, setLoaded] = useState(false);
  const [address, setAddress] = useState("");
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [zoom, setZoom] = useState(18);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(() => {
    api(`/projects/${projectId}/site`)
      .then((d) => {
        const s = d && d.captured ? d : null;
        setSite(s);
        setLoaded(true);
        if (s) {
          setAddress(s.address || "");
          setLat(String(s.lat));
          setLng(String(s.lng));
          setZoom(s.zoom || 18);
        }
        onSite?.(s);
      })
      .catch((e) => {
        setLoaded(true);
        setError(e.message);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  useEffect(() => {
    setSite(null);
    setError("");
    setNotice("");
    load();
  }, [load]);

  const capture = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    const body = { zoom: Number(zoom) || 18 };
    const addr = address.trim();
    const latNum = lat.trim() === "" ? null : Number(lat);
    const lngNum = lng.trim() === "" ? null : Number(lng);
    if (latNum !== null && lngNum !== null && Number.isFinite(latNum) && Number.isFinite(lngNum)) {
      body.lat = latNum;
      body.lng = lngNum;
      if (addr) body.address = addr;
    } else if (addr) {
      body.address = addr;
    } else {
      setError("Enter an address, or enter latitude and longitude.");
      return;
    }
    setBusy(true);
    try {
      const s = await api(`/projects/${projectId}/site`, { method: "POST", body });
      setSite(s);
      onSite?.(s);
      setAddress(s.address || "");
      setLat(String(s.lat));
      setLng(String(s.lng));
      setNotice("Site image captured. Open 3D VIEW to see it under the model.");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    if (!window.confirm("Remove the site image from this project?")) return;
    setError("");
    setNotice("");
    try {
      await api(`/projects/${projectId}/site`, { method: "DELETE" });
      setSite(null);
      onSite?.(null);
      setNotice("Site image removed.");
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="panel-stack">
      <div className="card">
        <div className="mono muted">SITE CAPTURE</div>
        <h2 className="serif">Satellite view of the lot</h2>
        <p className="muted">
          Enter the site address, or latitude and longitude. The server gets a
          satellite image from Google Maps and keeps it with this project.
        </p>
        {error && <div className="notice error">{error}</div>}
        {notice && <div className="notice">{notice}</div>}
        {canEdit ? (
          <form onSubmit={capture} className="site-form">
            <div className="form-row">
              <label className="field">
                <span className="mono muted">ADDRESS</span>
                <input
                  className="input"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="1600 Pennsylvania Ave NW"
                  maxLength={200}
                />
              </label>
              <label className="field">
                <span className="mono muted">ZOOM (10-21)</span>
                <input
                  className="input"
                  type="number"
                  min="10"
                  max="21"
                  value={zoom}
                  onChange={(e) => setZoom(e.target.value)}
                />
              </label>
            </div>
            <div className="form-row">
              <label className="field">
                <span className="mono muted">LATITUDE (OPTIONAL)</span>
                <input
                  className="input"
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                  placeholder="38.8977"
                />
              </label>
              <label className="field">
                <span className="mono muted">LONGITUDE (OPTIONAL)</span>
                <input
                  className="input"
                  value={lng}
                  onChange={(e) => setLng(e.target.value)}
                  placeholder="-77.0365"
                />
              </label>
              <div className="field field-end">
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {busy ? "Capturing…" : "Capture site"}
                </button>
              </div>
            </div>
          </form>
        ) : (
          <div className="notice">View-only access: you cannot change the site.</div>
        )}
        <p className="mono muted panel-note">
          SITE IMAGES NEED A GOOGLE MAPS API KEY ON THE SERVER
        </p>
      </div>

      {loaded && !site && (
        <div className="card">
          <p className="muted">No site image yet for this project.</p>
        </div>
      )}

      {site && (
        <div className="card">
          <div className="mono muted">CAPTURED SITE</div>
          <img
            className="site-image"
            src={site.image_data_url}
            alt={`Satellite image of ${site.address || "the site"}`}
          />
          <div className="stat-row">
            <div className="stat">
              <div className="stat-num">
                {Number(site.lat).toFixed(5)}, {Number(site.lng).toFixed(5)}
              </div>
              <div className="mono muted">LATITUDE · LONGITUDE</div>
            </div>
            <div className="stat">
              <div className="stat-num">{site.width_m} m</div>
              <div className="mono muted">IMAGE WIDTH · {site.width_ft} FT</div>
            </div>
            <div className="stat">
              <div className="stat-num">{site.zoom}</div>
              <div className="mono muted">ZOOM LEVEL</div>
            </div>
          </div>
          {site.address && <p className="muted">{site.address}</p>}
          {canEdit && (
            <button className="btn btn-danger" onClick={clear}>
              Remove site image
            </button>
          )}
        </div>
      )}
    </div>
  );
}
