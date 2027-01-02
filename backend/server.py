"""SiteForge backend — construction 3D estimator API.

FastAPI + SQLite. One file, no external database server.
Endpoints:
  POST /api/auth/register, POST /api/auth/login, GET /api/auth/me
  GET/POST /api/projects, GET/PUT/DELETE /api/projects/{id}
  POST/DELETE /api/projects/{id}/share
  GET /api/projects/{id}/takeoff, GET /api/projects/{id}/takeoff.csv
  GET /api/share/{token}   (public, read only)
"""
from __future__ import annotations

import csv
import io
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
import math
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import bcrypt
import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import backup
import billing
import integrations
import observability
import rate_limit
import routes_ai
import routes_auth
import routes_billing
import routes_email
import routes_history
import routes_site
import routes_team
import store

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
observability.init_error_reporting()

JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
if len(JWT_SECRET) < 32:
    raise RuntimeError(
        "JWT_SECRET is missing or too short. Set it in backend/.env (32+ characters)."
    )
JWT_ALGORITHM = "HS256"
JWT_TTL_DAYS = 7

DB_PATH = Path(os.environ.get("DB_PATH", str(ROOT / "siteforge.db")))
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_SETTINGS: dict[str, Any] = {
    "wall_height_ft": 9.0,
    "roof_type": "gable",
    "roof_pitch": 6.0,
    "wall_color": "#d8d2c4",
    "roof_color": "#4b515a",
    "prices": {},
}

DEFAULT_PRICES: dict[str, float] = {
    "concrete": 145.0,   # per cubic yard
    "stud": 4.20,        # per stud
    "plate": 1.10,       # per linear foot
    "insulation": 0.75,  # per square foot
    "drywall": 0.55,     # per square foot
    "paint": 38.0,       # per gallon
    "shingles": 42.0,    # per bundle
    "trim": 3.20,        # per linear foot
}

LAYER_IDS = (
    "excavation",
    "foundation",
    "plumbing",
    "electrical",
    "framing",
    "insulation",
    "drywall",
    "exterior",
    "roofing",
)


# ============================ Database ============================

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with db_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                address TEXT NOT NULL DEFAULT '',
                plan TEXT NOT NULL,
                settings TEXT NOT NULL,
                share_token TEXT UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        store.init_feature_tables(conn)


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_token(user_id: str, email: str, session_version: int = 1) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "sv": int(session_version or 1),
        "exp": datetime.now(timezone.utc) + timedelta(days=JWT_TTL_DAYS),
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


# ============================ Models ============================

class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: str
    password: str


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str = ""
    width_ft: float = 40.0
    depth_ft: float = 28.0


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    plan: Optional[dict[str, Any]] = None
    settings: Optional[dict[str, Any]] = None
    base_updated_at: Optional[str] = None


# ============================ Validation ============================

def clean_plan(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        w = float(raw.get("width_ft", 40))
        d = float(raw.get("depth_ft", 28))
    except (TypeError, ValueError):
        raise HTTPException(400, "width_ft and depth_ft must be numbers")
    if not (8 <= w <= 400 and 8 <= d <= 400):
        raise HTTPException(400, "Footprint must be between 8 and 400 ft")
    walls_in = raw.get("interior_walls") or []
    if not isinstance(walls_in, list) or len(walls_in) > 500:
        raise HTTPException(400, "interior_walls must be a list of at most 500 walls")
    walls = []
    for item in walls_in:
        if not isinstance(item, dict):
            raise HTTPException(400, "Each wall must be an object")
        try:
            x1, y1, x2, y2 = (float(item[k]) for k in ("x1", "y1", "x2", "y2"))
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "Each wall needs numeric x1, y1, x2, y2")
        if any(v < -0.01 or v > 400.01 for v in (x1, y1, x2, y2)):
            raise HTTPException(400, "Wall points are out of range")
        if math.hypot(x2 - x1, y2 - y1) < 0.5:
            continue
        wid = str(item.get("id") or f"w_{uuid.uuid4().hex[:8]}")[:40]
        walls.append(
            {
                "id": wid,
                "x1": round(x1, 2),
                "y1": round(y1, 2),
                "x2": round(x2, 2),
                "y2": round(y2, 2),
            }
        )
    return {
        "width_ft": round(w, 2),
        "depth_ft": round(d, 2),
        "interior_walls": walls,
    }


def clean_settings(raw: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    s = {**DEFAULT_SETTINGS, **(current or {})}
    s["prices"] = {**DEFAULT_PRICES, **((current or {}).get("prices") or {})}
    if "wall_height_ft" in raw:
        try:
            h = float(raw["wall_height_ft"])
        except (TypeError, ValueError):
            raise HTTPException(400, "wall_height_ft must be a number")
        if not 6 <= h <= 20:
            raise HTTPException(400, "wall_height_ft must be between 6 and 20")
        s["wall_height_ft"] = round(h, 2)
    if "roof_type" in raw:
        rt = str(raw["roof_type"]).lower().strip()
        if rt not in ("gable", "hip", "flat"):
            raise HTTPException(400, "roof_type must be gable, hip, or flat")
        s["roof_type"] = rt
    if "roof_pitch" in raw:
        try:
            p = float(raw["roof_pitch"])
        except (TypeError, ValueError):
            raise HTTPException(400, "roof_pitch must be a number")
        if not 0 <= p <= 12:
            raise HTTPException(400, "roof_pitch must be between 0 and 12")
        s["roof_pitch"] = round(p, 2)
    for key in ("wall_color", "roof_color"):
        if key in raw:
            c = str(raw[key]).strip()
            if not HEX_RE.match(c):
                raise HTTPException(400, f"{key} must be a hex color like #aabbcc")
            s[key] = c.lower()
    if "layers" in raw and raw["layers"] is not None:
        if not isinstance(raw["layers"], dict):
            raise HTTPException(400, "layers must be an object")
        merged = dict(s.get("layers") or {})
        for lid, val in raw["layers"].items():
            if lid not in LAYER_IDS:
                continue
            if not isinstance(val, dict):
                raise HTTPException(400, "Each layer must be an object")
            cur = dict(merged.get(lid) or {})
            if "visible" in val:
                if not isinstance(val["visible"], bool):
                    raise HTTPException(400, f"Layer {lid} visible must be true or false")
                cur["visible"] = val["visible"]
            if "color" in val:
                c = str(val["color"]).strip()
                if not HEX_RE.match(c):
                    raise HTTPException(
                        400, f"Layer {lid} color must be a hex color like #aabbcc"
                    )
                cur["color"] = c.lower()
            if "material" in val:
                m = str(val["material"]).strip().lower()
                if not re.fullmatch(r"[a-z0-9_]{1,40}", m):
                    raise HTTPException(400, f"Layer {lid} material name is not valid")
                cur["material"] = m
            merged[lid] = cur
        s["layers"] = merged
    if "prices" in raw and raw["prices"] is not None:
        if not isinstance(raw["prices"], dict):
            raise HTTPException(400, "prices must be an object")
        merged = dict(s["prices"])
        for k, v in raw["prices"].items():
            if k not in DEFAULT_PRICES:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"Price for {k} must be a number")
            if not 0 <= fv <= 100000:
                raise HTTPException(400, f"Price for {k} is out of range")
            merged[k] = round(fv, 2)
        s["prices"] = merged
    return s


# ============================ Takeoff ============================

def compute_takeoff(plan: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any]:
    W = float(plan.get("width_ft", 40))
    D = float(plan.get("depth_ft", 28))
    walls = plan.get("interior_walls") or []
    H = float(settings.get("wall_height_ft", 9))

    prices = dict(DEFAULT_PRICES)
    for k, v in (settings.get("prices") or {}).items():
        if k in prices:
            try:
                prices[k] = max(0.0, float(v))
            except (TypeError, ValueError):
                pass

    ext_len = 2 * (W + D)
    int_len = sum(
        math.hypot(float(w["x2"]) - float(w["x1"]), float(w["y2"]) - float(w["y1"]))
        for w in walls
    )
    floor_area = W * D
    ext_wall_area = ext_len * H
    int_wall_area = int_len * H
    drywall_area = ext_wall_area + 2 * int_wall_area

    roof_type = settings.get("roof_type", "gable")
    pitch = float(settings.get("roof_pitch", 6))
    if roof_type == "flat":
        roof_factor = 1.05
    elif pitch > 0:
        roof_factor = 1.0 / math.cos(math.atan(pitch / 12.0))
    else:
        roof_factor = 1.0
    roof_area = floor_area * roof_factor
    roof_squares = roof_area / 100.0

    raw_rows = [
        ("concrete", "Concrete slab (4 in)", floor_area * (4 / 12) / 27.0, "cu yd", "concrete"),
        ("stud", "Wall studs (16 in on center)", math.ceil((ext_len + int_len) / (16 / 12)) + 8, "pcs", "stud"),
        ("plate", "Wall plates (top and bottom)", (ext_len + int_len) * 2, "lf", "plate"),
        ("insulation", "Exterior wall insulation", ext_wall_area, "sq ft", "insulation"),
        ("drywall", "Drywall (1/2 in)", drywall_area, "sq ft", "drywall"),
        ("paint", "Paint (2 coats)", drywall_area * 2 / 350.0, "gal", "paint"),
        ("shingles", "Roof shingles", roof_squares * 3, "bundle", "shingles"),
        ("trim", "Baseboard trim", ext_len + 2 * int_len, "lf", "trim"),
    ]

    rows = []
    total = 0.0
    for key, label, qty, unit, price_key in raw_rows:
        q = round(qty, 2)
        price = round(prices[price_key], 2)
        line = round(q * price, 2)
        total += line
        rows.append(
            {
                "key": key,
                "label": label,
                "qty": q,
                "unit": unit,
                "unit_price": price,
                "total": line,
            }
        )

    return {
        "rows": rows,
        "total": round(total, 2),
        "stats": {
            "floor_area_sqft": round(floor_area, 1),
            "exterior_wall_length_ft": round(ext_len, 1),
            "interior_wall_length_ft": round(int_len, 1),
            "gross_wall_area_sqft": round(ext_wall_area + int_wall_area, 1),
            "drywall_area_sqft": round(drywall_area, 1),
            "roof_area_sqft": round(roof_area, 1),
        },
        "prices": {k: round(v, 2) for k, v in prices.items()},
    }


# ============================ App ============================

@asynccontextmanager
async def lifespan(_app: FastAPI):
    routes_email.start_digest_scheduler()
    backup.start_backup_scheduler(DB_PATH)
    try:
        yield
    finally:
        routes_email.stop_digest_scheduler()
        backup.stop_backup_scheduler()


app = FastAPI(title="SiteForge API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_server_errors(request: Request, call_next):
    response = await call_next(request)
    if response.status_code >= 500 and response.status_code != 503:
        observability.log_error(
            "Request failed",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
        )
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    observability.report_exception(
        exc, "Unhandled API error", method=request.method, path=request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Server error. The team was notified."},
    )

api = APIRouter(prefix="/api")
security = HTTPBearer(auto_error=False)


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict[str, Any]:
    if creds is None:
        raise HTTPException(401, "Missing token")
    try:
        payload = jwt.decode(
            creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    with db_conn() as conn:
        row = conn.execute(
            "SELECT id, email, name, created_at, email_verified, session_version "
            "FROM users WHERE id = ?",
            (payload.get("sub"),),
        ).fetchone()
    if not row:
        raise HTTPException(401, "User not found")
    if int(payload.get("sv", 1)) != int(row["session_version"] or 1):
        raise HTTPException(401, "Session expired. Sign in again.")
    return {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "created_at": row["created_at"],
        "email_verified": bool(row["email_verified"]),
    }


def default_plan(width: float = 40.0, depth: float = 28.0) -> dict[str, Any]:
    return {
        "width_ft": float(width),
        "depth_ft": float(depth),
        "interior_walls": [],
    }


def project_to_dict(row: sqlite3.Row, role: str = "owner") -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "address": row["address"],
        "plan": json.loads(row["plan"]),
        "settings": json.loads(row["settings"]),
        "share_token": row["share_token"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "role": role,
    }


def get_owned_project(
    conn: sqlite3.Connection,
    pid: str,
    user: dict[str, Any],
    allowed: Optional[tuple[str, ...]] = None,
) -> sqlite3.Row:
    row, _ = store.get_project_row(conn, pid, user, allowed)
    return row


# ---------- Health ----------

@api.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "SiteForge API"}


# ---------- Auth ----------

@api.post("/auth/register")
def register(payload: RegisterIn, request: Request) -> dict[str, Any]:
    rate_limit.check(request, "register")
    email = payload.email.strip().lower()
    name = payload.name.strip()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address")
    if not name:
        raise HTTPException(400, "Name is required")
    with db_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()
        if existing:
            raise HTTPException(400, "An account with this email already exists")
        uid = str(uuid.uuid4())
        now = now_iso()
        verified = 1 if not integrations.email_configured() else 0
        conn.execute(
            "INSERT INTO users (id, email, name, password_hash, created_at, email_verified) "
            "VALUES (?,?,?,?,?,?)",
            (uid, email, name[:80], hash_password(payload.password), now, verified),
        )
        user = {
            "id": uid,
            "email": email,
            "name": name[:80],
            "created_at": now,
            "email_verified": bool(verified),
        }
        verification: dict[str, Any] = {"sent": False}
        if not verified:
            verification = routes_auth.send_verification_email(conn, user)
    return {
        "token": create_token(uid, email),
        "user": user,
        "verification_sent": bool(verification.get("sent")),
    }


@api.post("/auth/login")
def login(payload: LoginIn, request: Request) -> dict[str, Any]:
    rate_limit.check(request, "login")
    email = payload.email.strip().lower()
    with db_conn() as conn:
        row = conn.execute(
            "SELECT id, email, name, password_hash, created_at, email_verified, session_version "
            "FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(401, "Invalid email or password")
    user = {
        "id": row["id"],
        "email": row["email"],
        "name": row["name"],
        "created_at": row["created_at"],
        "email_verified": bool(row["email_verified"]),
    }
    return {
        "token": create_token(row["id"], row["email"], row["session_version"]),
        "user": user,
    }


@api.get("/auth/me")
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return user


# ---------- Projects ----------

@api.get("/projects")
def list_projects(user: dict[str, Any] = Depends(get_current_user)) -> list[dict[str, Any]]:
    with db_conn() as conn:
        owned = conn.execute(
            "SELECT * FROM projects WHERE user_id = ? ORDER BY updated_at DESC",
            (user["id"],),
        ).fetchall()
        shared = conn.execute(
            "SELECT p.*, m.role AS member_role FROM projects p "
            "JOIN project_members m ON m.project_id = p.id "
            "WHERE m.email = ? AND m.accepted = 1",
            (user["email"].strip().lower(),),
        ).fetchall()
    items = [project_to_dict(r, "owner") for r in owned]
    items += [project_to_dict(r, r["member_role"]) for r in shared]
    items.sort(key=lambda p: p.get("updated_at") or "", reverse=True)
    return items


@api.post("/projects")
def create_project(
    payload: ProjectIn, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise HTTPException(400, "Name is required")
    width = min(400.0, max(8.0, float(payload.width_ft or 40)))
    depth = min(400.0, max(8.0, float(payload.depth_ft or 28)))
    plan = default_plan(width, depth)
    settings = {**DEFAULT_SETTINGS, "prices": {}}
    pid = str(uuid.uuid4())
    now = now_iso()
    with db_conn() as conn:
        billing.check_project_quota(conn, user)
        conn.execute(
            "INSERT INTO projects (id, user_id, name, address, plan, settings, share_token, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                pid,
                user["id"],
                name[:120],
                (payload.address or "").strip()[:200],
                json.dumps(plan),
                json.dumps(settings),
                None,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
    return project_to_dict(row)


@api.get("/projects/{pid}")
def get_project(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    with db_conn() as conn:
        row, role = store.get_project_row(conn, pid, user)
    return project_to_dict(row, role)


@api.put("/projects/{pid}")
def update_project(
    pid: str,
    payload: ProjectUpdate,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with db_conn() as conn:
        row, role = store.get_project_row(conn, pid, user, store.EDIT_ROLES)
        if (
            payload.base_updated_at is not None
            and payload.base_updated_at != row["updated_at"]
        ):
            raise HTTPException(
                409,
                detail={
                    "message": "This project changed since you opened it. "
                    "Load the latest version before you save.",
                    "current": project_to_dict(row, role),
                },
            )
        plan = json.loads(row["plan"])
        settings = json.loads(row["settings"])
        name = row["name"]
        address = row["address"]
        if payload.name is not None:
            nm = payload.name.strip()
            if not nm:
                raise HTTPException(400, "Name cannot be empty")
            name = nm[:120]
        if payload.address is not None:
            address = payload.address.strip()[:200]
        if payload.plan is not None:
            plan = clean_plan(payload.plan)
        if payload.settings is not None:
            settings = clean_settings(payload.settings, settings)
        if payload.plan is not None or payload.settings is not None:
            store.save_plan_version(
                conn,
                row,
                f"Before edit by {user['email']}",
                user["email"],
                actor_id=user["id"],
                coalesce=True,
            )
        now = now_iso()
        conn.execute(
            "UPDATE projects SET name=?, address=?, plan=?, settings=?, updated_at=? WHERE id=?",
            (name, address, json.dumps(plan), json.dumps(settings), now, pid),
        )
        if payload.plan is not None or payload.settings is not None:
            store.log_activity(conn, pid, user["email"], "plan.updated", name)
        elif payload.name is not None or payload.address is not None:
            store.log_activity(conn, pid, user["email"], "project.updated", name)
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
    return project_to_dict(row, role)


@api.delete("/projects/{pid}")
def delete_project(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    with db_conn() as conn:
        get_owned_project(conn, pid, user, ("owner",))
        conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
    return {"ok": True}


# ---------- Share ----------

@api.post("/projects/{pid}/share")
def share_project(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    with db_conn() as conn:
        row = get_owned_project(conn, pid, user, store.MANAGE_ROLES)
        token = row["share_token"] or secrets.token_urlsafe(24)
        conn.execute(
            "UPDATE projects SET share_token = ? WHERE id = ?", (token, pid)
        )
        store.log_activity(conn, pid, user["email"], "project.shared", row["name"])
    return {"share_token": token}


@api.delete("/projects/{pid}/share")
def unshare_project(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    with db_conn() as conn:
        row = get_owned_project(conn, pid, user, store.MANAGE_ROLES)
        conn.execute("UPDATE projects SET share_token = NULL WHERE id = ?", (pid,))
        store.log_activity(conn, pid, user["email"], "project.unshared", row["name"])
    return {"ok": True}


@api.get("/share/{token}")
def public_share(token: str) -> dict[str, Any]:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM projects WHERE share_token = ?", (token,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "This share link is not valid or was revoked")
    proj = project_to_dict(row)
    settings = {k: v for k, v in proj["settings"].items() if k != "prices"}
    takeoff = compute_takeoff(proj["plan"], proj["settings"])
    return {
        "name": proj["name"],
        "address": proj["address"],
        "plan": proj["plan"],
        "settings": settings,
        "stats": takeoff["stats"],
    }


# ---------- Takeoff ----------

@api.get("/projects/{pid}/takeoff")
def project_takeoff(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> dict[str, Any]:
    with db_conn() as conn:
        row = get_owned_project(conn, pid, user)
    return compute_takeoff(json.loads(row["plan"]), json.loads(row["settings"]))


@api.get("/projects/{pid}/takeoff.csv")
def project_takeoff_csv(
    pid: str, user: dict[str, Any] = Depends(get_current_user)
) -> Response:
    with db_conn() as conn:
        row = get_owned_project(conn, pid, user)
    data = compute_takeoff(json.loads(row["plan"]), json.loads(row["settings"]))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Item", "Quantity", "Unit", "Unit price", "Total"])
    for r in data["rows"]:
        writer.writerow([r["label"], r["qty"], r["unit"], r["unit_price"], r["total"]])
    writer.writerow([])
    writer.writerow(["Total", "", "", "", data["total"] ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="takeoff.csv"'},
    )


ctx = SimpleNamespace(
    db_conn=db_conn,
    get_current_user=get_current_user,
    hash_password=hash_password,
    clean_plan=clean_plan,
    clean_settings=clean_settings,
    compute_takeoff=compute_takeoff,
    project_to_dict=project_to_dict,
    now_iso=now_iso,
)
app.include_router(routes_team.build_team_router(ctx))
app.include_router(routes_ai.build_ai_router(ctx))
app.include_router(routes_site.build_site_router(ctx))
app.include_router(routes_billing.build_billing_router(ctx))
app.include_router(routes_email.build_email_router(ctx))
app.include_router(routes_history.build_history_router(ctx))
app.include_router(routes_auth.build_auth_router(ctx))

app.include_router(api)


# ============================ Frontend ============================

FRONTEND_DIST = ROOT.parent / "frontend" / "dist"
if (FRONTEND_DIST / "index.html").is_file():
    _assets_dir = FRONTEND_DIST / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(404, "Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(FRONTEND_DIST.resolve())
        except ValueError:
            raise HTTPException(404, "Not found")
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")


# ============================ Seed ============================

def seed_demo() -> None:
    email = os.environ.get("DEMO_EMAIL", "").strip().lower()
    password = os.environ.get("DEMO_PASSWORD", "").strip()
    if not email or len(password) < 8:
        return
    with db_conn() as conn:
        row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            uid = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO users (id, email, name, password_hash, created_at) VALUES (?,?,?,?,?)",
                (uid, email, "Demo Builder", hash_password(password), now_iso()),
            )
        else:
            uid = row["id"]
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM projects WHERE user_id = ?", (uid,)
        ).fetchone()["c"]
        if count == 0:
            plan = {
                "width_ft": 40.0,
                "depth_ft": 28.0,
                "interior_walls": [
                    {"id": "w_demo1", "x1": 16.0, "y1": 0.0, "x2": 16.0, "y2": 28.0},
                    {"id": "w_demo2", "x1": 16.0, "y1": 14.0, "x2": 40.0, "y2": 14.0},
                ],
            }
            settings = {
                **DEFAULT_SETTINGS,
                "wall_height_ft": 9.0,
                "roof_type": "gable",
                "roof_pitch": 6.0,
                "prices": {},
            }
            pid = str(uuid.uuid4())
            now = now_iso()
            conn.execute(
                "INSERT INTO projects (id, user_id, name, address, plan, settings, share_token, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    pid,
                    uid,
                    "Demo · Lake House",
                    "1240 Shoreline Dr",
                    json.dumps(plan),
                    json.dumps(settings),
                    None,
                    now,
                    now,
                ),
            )


init_db()
seed_demo()
