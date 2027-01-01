import { Link } from "react-router-dom";
import TopBar from "../components/TopBar.jsx";
import { getToken } from "../lib/api.js";

export default function Landing() {
  const logged = !!getToken();
  return (
    <div className="site">
      <TopBar />
      <main>
        <section className="hero container">
          <div className="mono accent">CONSTRUCTION · 2D PLAN · 3D VIEW · TAKEOFF</div>
          <h1 className="serif hero-title">
            From floor plan to <em>3D build</em> in minutes.
          </h1>
          <p className="hero-sub">
            Draw the walls on a simple grid. Watch the building rise in 3D.
            Get a materials list with costs right away.
          </p>
          <div className="hero-actions">
            <Link to={logged ? "/app" : "/signin?mode=register"} className="btn btn-primary btn-lg">
              {logged ? "Open your projects" : "Start a project"}
            </Link>
            <Link to="/signin" className="btn btn-ghost btn-lg">
              Sign in
            </Link>
          </div>
        </section>

        <section className="container features">
          <div className="card feature">
            <div className="feature-num mono">01</div>
            <h3 className="serif">2D plan editor</h3>
            <p className="muted">
              Set the footprint. Draw interior walls on a 1 ft grid. Move wall
              ends, undo and redo, and see each wall length in feet and inches.
            </p>
            <svg viewBox="0 0 240 120" className="feature-svg" aria-hidden="true">
              <rect x="20" y="15" width="200" height="90" fill="none" stroke="#5b6470" strokeWidth="2" />
              <line x1="90" y1="15" x2="90" y2="105" stroke="#00E5FF" strokeWidth="2" />
              <line x1="90" y1="60" x2="220" y2="60" stroke="#00E5FF" strokeWidth="2" />
              <circle cx="90" cy="15" r="4" fill="#FFCC00" />
              <circle cx="90" cy="105" r="4" fill="#FFCC00" />
            </svg>
          </div>
          <div className="card feature">
            <div className="feature-num mono">02</div>
            <h3 className="serif">3D viewer</h3>
            <p className="muted">
              Walls, floor slab and roof from your plan. Pick a gable, hip or
              flat roof. Change wall height, pitch and colors. Orbit and zoom
              around the model.
            </p>
            <svg viewBox="0 0 240 120" className="feature-svg" aria-hidden="true">
              <path d="M60 85 L120 105 L180 85 L120 65 Z" fill="#1e252e" stroke="#5b6470" strokeWidth="1.5" />
              <path d="M60 85 L120 65 L180 85 L120 105 Z" fill="none" stroke="#5b6470" strokeWidth="1.5" />
              <path d="M60 85 L60 55 L120 35 L180 55 L180 85 L120 65" fill="none" stroke="#d8d2c4" strokeWidth="2" />
              <path d="M60 55 L120 35 L180 55" fill="none" stroke="#FFCC00" strokeWidth="2.5" />
            </svg>
          </div>
          <div className="card feature">
            <div className="feature-num mono">03</div>
            <h3 className="serif">Materials takeoff</h3>
            <p className="muted">
              Concrete, studs, plates, insulation, drywall, paint, shingles and
              trim. Edit unit prices to match your area. Export the list to CSV.
            </p>
            <svg viewBox="0 0 240 120" className="feature-svg" aria-hidden="true">
              {[20, 42, 64, 86].map((y, i) => (
                <g key={y}>
                  <rect x="20" y={y} width={40 + i * 22} height="10" fill={i === 1 ? "#FFCC00" : "#2a3340"} />
                  <rect x="190" y={y} width="30" height="10" fill="#2a3340" />
                </g>
              ))}
            </svg>
          </div>
        </section>

        <section className="container cta-band">
          <div>
            <div className="mono accent">READY WHEN YOU ARE</div>
            <h2 className="serif">Draw it. See it. Price it.</h2>
          </div>
          <Link to={logged ? "/app" : "/signin?mode=register"} className="btn btn-primary btn-lg">
            {logged ? "Open the app" : "Create a free account"}
          </Link>
        </section>
      </main>
      <footer className="container footer mono muted">
        SITEFORGE · A NEW CONSTRUCTION ESTIMATING APP · NOT AFFILIATED WITH THE ORIGINAL
      </footer>
    </div>
  );
}
