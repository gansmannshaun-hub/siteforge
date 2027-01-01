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

It also has the features that were left out of the first build:

- **AI plan vision.** Upload a floor plan image (PNG, JPG, or WebP, max
  8 MB). The AI reads the footprint size, the interior walls, and the room
  names. You check the result, then apply it to the plan. Old results stay
  in a list and you can apply them again. Images only: PDF is not supported.
- **Team roles.** Invite people by email as project manager, estimator, or
  viewer. Owners and project managers can change roles and remove people.
  Viewers can read only. Every accepted member sees the project in their
  project list. Each project has an activity feed.
- **Google Maps site capture.** Enter an address, or latitude and longitude.
  The server gets a satellite image from Google Maps, keeps it with the
  project, and shows it under the 3D model.
- **Stripe billing.** Free, Pro ($49/month, 7-day trial), and Studio
  ($149/month) plans. Stripe Checkout, the Stripe customer portal, and a
  signed webhook. A plan change updates the current Stripe subscription
  with prorations, so the customer never gets a second subscription. A
  customer with a past-due, unpaid, incomplete, or canceled subscription
  goes to the Stripe portal, not to a new Checkout. The free plan allows 3 projects and 5 AI plan uploads a
  month. Pro allows 100 uploads a month. Studio has no limits.
- **Email.** A daily activity digest through Resend, sent at 08:00 UTC.
  You can preview it, send a test, and turn it off. It lists changes by
  other people on projects where you are the owner or project manager.
  Invite emails include the invite link.

The outside services are optional. Without their keys, the app still runs
and the related buttons show a short message that says which key is missing.

## Stack

- Backend: Python, FastAPI, SQLite (no database server), PyJWT, bcrypt,
  httpx.
- Frontend: React, Vite, Three.js.

## Outside services (optional)

Set these in `backend/.env` or in the server environment. Never put a key
in the code.

| Variable | What it turns on |
| --- | --- |
| `OPENAI_API_KEY` | AI plan vision. `OPENAI_MODEL` defaults to `gpt-4o`. `OPENAI_BASE_URL` lets you use any OpenAI-compatible endpoint. |
| `STRIPE_API_KEY` | Stripe Checkout and the customer portal. Use a secret key (`sk_test_...` or `sk_live_...`). |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signature checks. Point a Stripe webhook at `/api/billing/webhook` for subscription events. |
| `GOOGLE_MAPS_API_KEY` | Geocoding and Static Maps (satellite image) for site capture. |
| `RESEND_API_KEY` | Email digests and invite emails. `RESEND_FROM` sets the sender. `DIGEST_HOUR_UTC` defaults to 8. |
| `APP_URL` | Public web address of the app, used in invite links and in Stripe Checkout and portal redirects. Defaults to `http://localhost:5173`. |

## Run the backend

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env: set JWT_SECRET (32+ characters) and your demo login.
.venv/bin/python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

The database file `backend/siteforge.db` is created on first start. New
tables are added to an existing database on start; existing data is kept.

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
not need the dev server or a `.env` file. Tests for the outside services
replace the network calls with fakes.

## CI

`.github/workflows/ci.yml` runs two jobs on each push and pull request:
the API tests (`api-tests`) and the frontend build (`frontend-build`).

## Files

```
siteforge/
├── backend/
│   ├── server.py          API entry, auth, projects, takeoff, share
│   ├── billing.py         plans, limits, usage, subscription storage
│   ├── store.py           new tables, roles, activity log
│   ├── integrations.py    OpenAI, Google Maps, Resend, Stripe calls
│   ├── routes_team.py     members, invites, activity
│   ├── routes_ai.py       AI plan upload, list, apply
│   ├── routes_site.py     site capture and clear
│   ├── routes_billing.py  plans, checkout, portal, webhook
│   ├── routes_email.py    digest preview, test, settings, scheduler
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── index.html
    ├── vite.config.js
    └── src/
        ├── App.jsx, styles.css
        ├── lib/api.js, plan.js
        ├── components/PlanEditor.jsx, Viewer3D.jsx, Takeoff.jsx,
        │              SharePanel.jsx, TopBar.jsx, AiPlanPanel.jsx,
        │              SitePanel.jsx, TeamPanel.jsx
        └── pages/Landing.jsx, Auth.jsx, Dashboard.jsx, Workspace.jsx,
                  Shared.jsx, Billing.jsx, Invite.jsx
```

## Rules the app follows

- No secrets in the code. Keys come from the environment.
- The public share response leaves out unit prices and owner details.
- Passwords are stored as bcrypt hashes.
- Project routes check the caller's role: read for all members, edit for
  owner / pm / estimator, member and share changes for owner / pm, delete
  for the owner only.
- The Stripe webhook rejects calls with a missing or bad signature.
