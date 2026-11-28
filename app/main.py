"""Prerollarr - schedule Plex movie pre-roll videos by date, weekday and time."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import db, plex, scheduler
from .scheduler import engine

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("prerollarr")

STATIC_DIR = Path(__file__).parent / "static"
TOKEN_MASK = "********"
AUTH_USER = os.environ.get("AUTH_USERNAME", "")
AUTH_PASS = os.environ.get("AUTH_PASSWORD", "")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    engine.start()
    log.info("Prerollarr started (TZ=%s)", os.environ.get("TZ", "system"))
    yield
    engine.stop()


app = FastAPI(title="Prerollarr", lifespan=lifespan)


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if AUTH_USER and AUTH_PASS and request.url.path != "/api/health":
        header = request.headers.get("authorization", "")
        ok = False
        if header.lower().startswith("basic "):
            try:
                user, _, pw = base64.b64decode(header[6:]).decode().partition(":")
                ok = secrets.compare_digest(user, AUTH_USER) and secrets.compare_digest(pw, AUTH_PASS)
            except Exception:
                ok = False
        if not ok:
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Prerollarr"'})
    return await call_next(request)


# ------------------------------------------------------------------ models
DATE_RE = re.compile(r"^(\d{4}-)?\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    priority: int = 0
    start_date: str | None = None
    end_date: str | None = None
    yearly: bool = True
    days_of_week: list[int] = []
    start_time: str | None = None
    end_time: str | None = None
    paths: list[str] = []
    mode: str = "random"
    color: str = "#35c5f4"

    @field_validator("start_date", "end_date")
    @classmethod
    def _date(cls, v):
        if v in (None, ""):
            return None
        if not DATE_RE.match(v):
            raise ValueError("date must be MM-DD or YYYY-MM-DD")
        return v

    @field_validator("start_time", "end_time")
    @classmethod
    def _time(cls, v):
        if v in (None, ""):
            return None
        if not TIME_RE.match(v):
            raise ValueError("time must be HH:MM")
        return v

    @field_validator("days_of_week")
    @classmethod
    def _dow(cls, v):
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("days_of_week values must be 0-6")
        return sorted(set(v))

    @field_validator("mode")
    @classmethod
    def _mode(cls, v):
        if v not in ("random", "sequential"):
            raise ValueError("mode must be random or sequential")
        return v


class SettingsIn(BaseModel):
    plex_url: str | None = None
    plex_token: str | None = None
    plex_verify_ssl: bool | None = None
    local_preroll_root: str | None = None
    plex_preroll_root: str | None = None
    check_interval: int | None = Field(default=None, ge=15, le=3600)
    scheduler_enabled: bool | None = None
    default_paths: list[str] | None = None
    default_mode: str | None = None


# ------------------------------------------------------------------ api
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status():
    state = scheduler.desired_state()
    settings = state.pop("settings")
    plex_value, plex_error = None, None
    if settings.get("plex_token"):
        try:
            plex_value = plex.PlexClient.from_settings(settings).get_preroll()
        except Exception as e:
            plex_error = str(e)
    else:
        plex_error = "Plex token not configured"
    return {
        "now": scheduler.now_local().isoformat(timespec="seconds"),
        "timezone": os.environ.get("TZ", ""),
        "desired": state,
        "plex_value": plex_value,
        "in_sync": plex_value == state["value"] if plex_value is not None else False,
        "plex_error": plex_error,
        "scheduler_enabled": settings.get("scheduler_enabled") == "true",
        "last_check": engine.last_check,
        "last_error": engine.last_error,
    }


@app.post("/api/apply")
def apply_now():
    try:
        return engine.apply(force=True)
    except Exception as e:
        raise HTTPException(502, f"Failed to update Plex: {e}")


# settings
@app.get("/api/settings")
def get_settings():
    s = db.get_settings()
    s["plex_token"] = TOKEN_MASK if s.get("plex_token") else ""
    s["plex_verify_ssl"] = s.get("plex_verify_ssl") == "true"
    s["scheduler_enabled"] = s.get("scheduler_enabled") == "true"
    s["check_interval"] = int(s.get("check_interval") or 60)
    s["default_paths"] = json.loads(s.get("default_paths") or "[]")
    return s


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    data = body.model_dump(exclude_none=True)
    if data.get("plex_token") == TOKEN_MASK:
        data.pop("plex_token")
    for k in ("plex_verify_ssl", "scheduler_enabled"):
        if k in data:
            data[k] = "true" if data[k] else "false"
    if "default_paths" in data:
        data["default_paths"] = json.dumps(data["default_paths"])
    if data.get("default_mode") not in (None, "random", "sequential"):
        raise HTTPException(400, "default_mode must be random or sequential")
    db.save_settings(data)
    engine.trigger()
    return get_settings()


@app.post("/api/settings/test")
def test_plex(body: SettingsIn):
    s = db.get_settings()
    if body.plex_url:
        s["plex_url"] = body.plex_url
    if body.plex_token and body.plex_token != TOKEN_MASK:
        s["plex_token"] = body.plex_token
    if body.plex_verify_ssl is not None:
        s["plex_verify_ssl"] = "true" if body.plex_verify_ssl else "false"
    try:
        c = plex.PlexClient.from_settings(s)
        return {"ok": True, "server": c.identity(), "current_preroll": c.get_preroll()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# schedules
@app.get("/api/schedules")
def list_schedules():
    return db.list_schedules()


@app.post("/api/schedules")
def create_schedule(body: ScheduleIn):
    sid = db.create_schedule(body.model_dump())
    engine.trigger()
    return db.get_schedule(sid)


@app.put("/api/schedules/{sid}")
def update_schedule(sid: int, body: ScheduleIn):
    if not db.get_schedule(sid):
        raise HTTPException(404, "Schedule not found")
    db.update_schedule(sid, body.model_dump())
    engine.trigger()
    return db.get_schedule(sid)


@app.delete("/api/schedules/{sid}")
def delete_schedule(sid: int):
    db.delete_schedule(sid)
    engine.trigger()
    return {"ok": True}


@app.post("/api/preview")
def preview(body: ScheduleIn):
    s = db.get_settings()
    files = scheduler.expand_paths(body.paths)
    return {
        "files": files,
        "plex_paths": [scheduler.to_plex_path(f, s) for f in files],
        "value": scheduler.build_pref_value(body.paths, body.mode, s),
    }


@app.get("/api/timeline")
def get_timeline(days: int = 7):
    days = max(1, min(days, 31))
    return scheduler.timeline(scheduler.now_local(), days=days)


@app.get("/api/calendar")
def get_calendar(year: int, month: int):
    if not 1 <= month <= 12:
        raise HTTPException(400, "invalid month")
    return scheduler.calendar_month(year, month)


@app.get("/api/history")
def history(limit: int = 100):
    return db.list_history(min(limit, 500))


# file browser (restricted to the pre-roll root)
@app.get("/api/browse")
def browse(path: str = ""):
    root = Path(db.get_settings()["local_preroll_root"]).resolve()
    target = (root / path.lstrip("/\\")).resolve() if path else root
    if target != root and root not in target.parents:
        raise HTTPException(400, "Path outside pre-roll root")
    if not target.is_dir():
        raise HTTPException(404, f"Folder not found: {target}")
    dirs, files = [], []
    for p in sorted(target.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith("."):
            continue
        if p.is_dir():
            dirs.append({"name": p.name, "path": str(p)})
        elif p.suffix.lower() in scheduler.VIDEO_EXTS:
            files.append({"name": p.name, "path": str(p), "size": p.stat().st_size})
    rel = "" if target == root else str(target.relative_to(root)).replace("\\", "/")
    return {"root": str(root), "path": str(target), "rel": rel, "dirs": dirs, "files": files}


# ------------------------------------------------------------------ ui
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
