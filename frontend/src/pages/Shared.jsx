import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import Viewer3D from "../components/Viewer3D.jsx";
import { api } from "../lib/api.js";
import { fmtFtIn } from "../lib/plan.js";

export default function Shared() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api(`/share/${token}`, { auth: false })
      .then(setData)
      .catch((e) => setError(e.message));
  }, [token]);

  return (
    <div className="site">
      <TopBar />
      <main className="container shared-page">
        {error && (
          <div className="card">
            <h1 className="serif">Link not available</h1>
            <p className="muted">{error}</p>
            <Link to="/" className="btn btn-ghost">
              Go to SiteForge
            </Link>
          </div>
        )}
        {!data && !error && <div className="notice">Loading shared project…</div>}
        {data && (
          <>
            <div className="mono accent">SHARED PROJECT · READ ONLY</div>
            <h1 className="serif shared-title">{data.name}</h1>
            {data.address && <p className="muted">{data.address}</p>}
            <Viewer3D plan={data.plan} settings={data.settings} height={560} />
            <div className="stat-row">
              <div className="stat">
                <div className="stat-num">
                  {data.stats.floor_area_sqft.toLocaleString()}
                </div>
                <div className="mono muted">FLOOR AREA · SQ FT</div>
              </div>
              <div className="stat">
                <div className="stat-num">
                  {fmtFtIn(data.plan.width_ft)} × {fmtFtIn(data.plan.depth_ft)}
                </div>
                <div className="mono muted">FOOTPRINT</div>
              </div>
              <div className="stat">
                <div className="stat-num">
                  {(data.plan.interior_walls || []).length}
                </div>
                <div className="mono muted">INTERIOR WALLS</div>
              </div>
              <div className="stat">
                <div className="stat-num">
                  {Number(data.settings.wall_height_ft).toFixed(1)} ft
                </div>
                <div className="mono muted">WALL HEIGHT</div>
              </div>
            </div>
            <p className="mono muted shared-foot">
              SHARED FROM SITEFORGE · UNIT PRICES ARE NOT SHOWN
            </p>
          </>
        )}
      </main>
    </div>
  );
}
