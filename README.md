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
  8 MB) or a PDF (max 15 MB, first page only). The AI reads the footprint
  size, the interior walls, and the room names. You check the result, then
  apply it to the plan. Old results stay in a list and you can apply them
  again.
- **Plan history and safe saves.** SiteForge keeps a copy of the plan and
  settings before an edit, an AI plan apply, or a restore. You can see and
  restore earlier versions in the HISTORY tab. If another person saved the
  project after you opened it, the save stops with a conflict message. You
  choose to load the latest version or to save your version anyway.
- **Account recovery and verification.** You can reset a forgotten
  password by email. New accounts verify their email address before they
  invite teammates or accept an invite. A password reset signs out older
  sessions. When `RESEND_API_KEY` is not set, new accounts are marked
  verified and password reset is off, because no email can be sent.
- **Limits and alerts.** Rate limits slow down abuse on login, signup,
  password reset, AI upload, site capture, email, and billing routes.
  Failed Stripe webhooks return an error so Stripe retries, and duplicate
  webhook events are ignored. Set `SENTRY_DSN` to send errors to Sentry.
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
  httpx, PyMuPDF (PDF plans), Sentry SDK (optional error alerts).
- Frontend: React, Vite, Three.js. Tests use Vitest and Testing Library;
  lint uses ESLint.

## Outside services (optional)

Set these in `backend/.env` or in the server environment. Never put a key
in the code.

| Variable | What it turns on |
| --- | --- |
| `OPENAI_API_KEY` | AI plan vision. `OPENAI_MODEL` defaults to `gpt-4o`. `OPENAI_BASE_URL` lets you use any OpenAI-compatible endpoint. |
| `STRIPE_API_KEY` | Stripe Checkout and the customer portal. Use a secret key (`sk_test_...` or `sk_live_...`). |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signature checks. Point a Stripe webhook at `/api/billing/webhook` for subscription events. |
| `GOOGLE_MAPS_API_KEY` | Geocoding and Static Maps (satellite image) for site capture. |
| `RESEND_API_KEY` | Email digests, invites, verification, and password resets. `RESEND_FROM` sets the sender. `RESEND_BASE_URL` overrides the Resend API address for tests. `DIGEST_HOUR_UTC` defaults to 8. |
| `APP_URL` | Public web address of the app, used in invite links, verification and reset links, and in Stripe Checkout and portal redirects. On Render, `RENDER_EXTERNAL_URL` is used when `APP_URL` is empty. Defaults to `http://localhost:5173`. |
| `SENTRY_DSN` | Error alerts. Sends unhandled errors and failed Stripe webhook data to Sentry. `SENTRY_ENVIRONMENT` defaults to `production`. Without a DSN, errors go to the server log as JSON lines. |
| `TRUST_PROXY` | Set to `1` behind a proxy such as Render. Rate limits then use the client address from `X-Forwarded-For`. |

Rate limits are per IP (or per user when signed in). Each one is set as
`count/seconds`, for example `RATE_LIMIT_LOGIN=20/300`. See
`backend/.env.example` for the full list. Limits are kept in memory, so
each server process has its own count.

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

The output is in `frontend/dist`. When `frontend/dist/index.html` exists,
the backend serves the built frontend at the same address as `/api`, so no
CORS setup is needed. For a separate frontend host, set `CORS_ORIGINS` on
the backend and point `/api` at the backend.

## Deploy to Render

`render.yaml` defines one Render web service. It builds the frontend, serves
the API and the built web app from the same address, and keeps the SQLite
file on a persistent disk at `/data/siteforge.db`. A persistent disk needs a
paid instance type.

1. Push this repository to GitHub.
2. In Render, choose New > Blueprint and pick the repository.
3. Set the secret values in the Render dashboard: `STRIPE_API_KEY`,
   `STRIPE_WEBHOOK_SECRET`, `OPENAI_API_KEY`, `GOOGLE_MAPS_API_KEY`,
   `RESEND_API_KEY`, `RESEND_FROM`, `SENTRY_DSN`.
4. Set `APP_URL` to the Render web address (for example
   `https://siteforge.onrender.com`) after the first deploy. When `APP_URL`
   is empty, `RENDER_EXTERNAL_URL` is used.
5. In Stripe, point a webhook at `https://<your-app>/api/billing/webhook`
   and copy the signing secret to `STRIPE_WEBHOOK_SECRET`.

Render sets `JWT_SECRET` for you. The disk does not make backups by itself.
`render.yaml` turns on `BACKUP_ENABLED=1` with `BACKUP_DIR=/data/backups`, so
the web service makes one copy a day at 03:00 UTC (Render cron jobs cannot
mount the disk). Each copy is a consistent SQLite snapshot checked with
`integrity_check`. The newest 14 copies are kept (`BACKUP_KEEP` changes
that, `BACKUP_HOUR_UTC` moves the hour).

Render also keeps daily disk snapshots for 7 days on paid plans. For a copy
the server disk cannot lose, copy `/data/backups` to storage outside Render
(for example with `rclone` or `aws s3 sync`).

To make a copy by hand:

```bash
cd backend
DB_PATH=/data/siteforge.db BACKUP_DIR=/data/backups \
  .venv/bin/python scripts/backup_db.py
```

To restore a copy, stop the web service, then run one of:

```bash
cd backend
DB_PATH=/data/siteforge.db .venv/bin/python scripts/restore_db.py --latest
DB_PATH=/data/siteforge.db .venv/bin/python scripts/restore_db.py /data/backups/siteforge-20270102-030000.db
```

The restore checks the backup first and saves the current database as
`siteforge.before-restore-<stamp>.db` in the same folder. Start the service
again after the restore. The API tests cover the backup, rotation, and
restore steps with a temporary database.

## Run the API tests

```bash
cd backend
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The tests use a temporary SQLite file and a throwaway JWT secret. They do
not need the dev server or a `.env` file. Tests for the outside services
replace the network calls with fakes.

## Run the frontend lint and tests

```bash
cd frontend
npm run lint
npm test
```

The tests cover the plan helpers and the Billing page (plan buttons, plan
change without redirect, checkout error, and the portal path for a bad
standing subscription).

## Check Stripe in test mode

The API tests fake Stripe. To check real Stripe test mode:

```bash
cd backend
STRIPE_API_KEY=sk_test_... .venv/bin/python scripts/stripe_smoke.py
```

The script refuses live keys. It creates a customer, makes a Pro
subscription, changes it to Studio with prorations, opens the billing
portal, and cancels the subscription. All objects are in Stripe test mode.
To check the webhook, run the app with `STRIPE_WEBHOOK_SECRET` and send a
test webhook to `/api/billing/webhook`. The server log shows
`Stripe webhook processed` for each new event and `duplicate ignored` for
a replay.

## CI

`.github/workflows/ci.yml` runs two jobs on each push and pull request:
the API tests (`api-tests`) and the frontend checks (`frontend-build`:
lint, unit tests, and build).

## Files

```
siteforge/
├── backend/
│   ├── server.py          API entry, auth, projects, takeoff, share
│   ├── billing.py         plans, limits, usage, subscription storage
│   ├── store.py           new tables, roles, activity log, plan history
│   ├── integrations.py    OpenAI, Google Maps, Resend, Stripe calls
│   ├── routes_auth.py     email verification and password reset
│   ├── routes_history.py  plan versions and restore
│   ├── rate_limit.py      per-IP and per-user rate limits
│   ├── observability.py   JSON error log and optional Sentry
│   ├── routes_team.py     members, invites, activity
│   ├── routes_ai.py       AI plan upload (image or PDF), list, apply
│   ├── routes_site.py     site capture and clear
│   ├── routes_billing.py  plans, checkout, portal, webhook
│   ├── routes_email.py    digest preview, test, settings, scheduler
│   ├── backup.py          daily database backup, restore, rotation
│   ├── scripts/           stripe_smoke.py, backup_db.py, restore_db.py
│   ├── requirements.txt
│   └── .env.example
├── render.yaml            Render blueprint (web app + disk)
└── frontend/
    ├── index.html
    ├── vite.config.js, vitest.config.js, eslint.config.js
    └── src/
        ├── App.jsx, styles.css
        ├── lib/api.js, plan.js
        ├── test/setup.js
        ├── components/PlanEditor.jsx, Viewer3D.jsx, Takeoff.jsx,
        │              SharePanel.jsx, TopBar.jsx, AiPlanPanel.jsx,
        │              SitePanel.jsx, TeamPanel.jsx, HistoryPanel.jsx
        └── pages/Landing.jsx, Auth.jsx, Dashboard.jsx, Workspace.jsx,
                  Shared.jsx, Billing.jsx, Invite.jsx, ResetPassword.jsx,
                  VerifyEmail.jsx
```

## Rules the app follows

- No secrets in the code. Keys come from the environment.
- The public share response leaves out unit prices and owner details.
- Passwords are stored as bcrypt hashes.
- Project routes check the caller's role: read for all members, edit for
  owner / pm / estimator, member and share changes for owner / pm, delete
  for the owner only.
- The Stripe webhook rejects calls with a missing or bad signature. It
  applies each event id once, and returns HTTP 500 on a failure so Stripe
  retries.
- Password reset links and email verification links work once, expire, and
  are stored as hashes. A password reset signs out older sessions.
- When email is configured, only verified accounts can invite teammates or
  accept an invite. Existing accounts stay verified.
- A project save, AI plan apply, or version restore with a stale
  `base_updated_at` returns HTTP 409 and does not change the project.
- Rate limits return HTTP 429 with a `Retry-After` header.
