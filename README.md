# SiteForge

A new, from-scratch construction app. It covers the core of the original
ConstructVision 3D app:

- Accounts with email and password (JWT).
- Projects with a floor plan.
- A 2D plan editor: draw walls, move wall ends, delete, undo, redo.
- A 3D viewer: walls, floor slab, gable / hip / flat roof. Wall height,
  roof pitch, and colors are adjustable.
- A materials takeoff: quantities and cost for concrete, studs, plates,
  insulation, drywall, paint, shingles, and trim. Unit prices are editable.
  Export to CSV.
- A public share link. Anyone with the link can see the 3D view and the
  area numbers. No sign-in is needed.

It does not include the AI vision pipeline, Stripe billing, Google Maps
site capture, email, or team roles from the original app.

## Stack

- Backend: Python, FastAPI, SQLite (no database server), PyJWT, bcrypt.
- Frontend: React, Vite, Three.js.

## Run the backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env: set JWT_SECRET (32+ characters) and your demo login.
.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

The database file `backend/siteforge.db` is created on first start.

## Run the frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The dev server sends `/api` calls to
`http://127.0.0.1:8000`.

For a production build:

```bash
npm run build
```

The output is in `frontend/dist`. Set `CORS_ORIGINS` on the backend to the
site that serves the frontend, and point `/api` at the backend.

## Run the API tests

```bash
cd backend
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The tests use a temporary SQLite file and a throwaway JWT secret. They do
not need the dev server or a `.env` file.

## CI

`.github/workflows/ci.yml` runs the API tests on each push and pull
request. GitHub reads this file only when SiteForge is its own repository
at the repo root.

## Files

```
siteforge/
├── backend/
│   ├── server.py          API, SQLite, takeoff math
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── index.html
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── styles.css
        ├── lib/api.js, plan.js
        ├── components/PlanEditor.jsx, Viewer3D.jsx, Takeoff.jsx,
        │              SharePanel.jsx, TopBar.jsx
        └── pages/Landing.jsx, Auth.jsx, Dashboard.jsx, Workspace.jsx,
                  Shared.jsx
```

## Rules the app follows

- No secrets in the code. `JWT_SECRET` must come from the environment.
- The public share response leaves out unit prices and owner details.
- Passwords are stored as bcrypt hashes.
- All project and takeoff routes check that the user owns the project.
