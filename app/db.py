"""SQLite persistence for settings, schedules and apply history."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("CONFIG_DIR", "/config"))
DB_PATH = CONFIG_DIR / "prerollarr.db"

_lock = threading.Lock()

DEFAULT_SETTINGS = {
    "plex_url": os.environ.get("PLEX_URL", "http://192.168.1.10:32400"),
    "plex_token": os.environ.get("PLEX_TOKEN", ""),
    "plex_verify_ssl": "false",
    # Folder where pre-rolls are mounted inside THIS container
    "local_preroll_root": os.environ.get("PREROLL_ROOT", "/prerolls"),
    # The same folder as seen by the PLEX container/server
    "plex_preroll_root": os.environ.get("PLEX_PREROLL_ROOT", "/prerolls"),
    "check_interval": "60",
    "scheduler_enabled": "true",
    "default_paths": "[]",
    "default_mode": "random",
}


def _connect() -> sqlite3.Connection:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def get_conn():
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with get_conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 0,
                start_date TEXT,          -- 'MM-DD' (yearly) or 'YYYY-MM-DD'
                end_date TEXT,
                yearly INTEGER NOT NULL DEFAULT 1,
                days_of_week TEXT NOT NULL DEFAULT '[]',  -- [0..6], 0 = Monday
                start_time TEXT,          -- 'HH:MM'
                end_time TEXT,
                paths TEXT NOT NULL DEFAULT '[]',
                mode TEXT NOT NULL DEFAULT 'random',      -- random | sequential
                color TEXT NOT NULL DEFAULT '#35c5f4'
            );
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                schedule TEXT,
                value TEXT,
                status TEXT NOT NULL,
                message TEXT
            );
            """
        )
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))


# ---------- settings ----------
def get_settings() -> dict:
    with get_conn() as c:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: r["value"] for r in rows})
    return s


def save_settings(values: dict) -> None:
    with get_conn() as c:
        for k, v in values.items():
            if k in DEFAULT_SETTINGS:
                c.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, str(v)),
                )


# ---------- schedules ----------
def _row_to_schedule(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["enabled"] = bool(d["enabled"])
    d["yearly"] = bool(d["yearly"])
    d["days_of_week"] = json.loads(d["days_of_week"] or "[]")
    d["paths"] = json.loads(d["paths"] or "[]")
    return d


def list_schedules() -> list[dict]:
    with get_conn() as c:
        rows = c.execute("SELECT * FROM schedules ORDER BY priority DESC, id").fetchall()
    return [_row_to_schedule(r) for r in rows]


def get_schedule(sid: int) -> dict | None:
    with get_conn() as c:
        r = c.execute("SELECT * FROM schedules WHERE id = ?", (sid,)).fetchone()
    return _row_to_schedule(r) if r else None


_FIELDS = [
    "name", "enabled", "priority", "start_date", "end_date", "yearly",
    "days_of_week", "start_time", "end_time", "paths", "mode", "color",
]


def _prep(data: dict) -> list:
    out = []
    for f in _FIELDS:
        v = data.get(f)
        if f in ("days_of_week", "paths"):
            v = json.dumps(v or [])
        elif f in ("enabled", "yearly"):
            v = 1 if v else 0
        elif isinstance(v, str) and v.strip() == "":
            v = None
        out.append(v)
    return out


def create_schedule(data: dict) -> int:
    with get_conn() as c:
        cur = c.execute(
            f"INSERT INTO schedules({', '.join(_FIELDS)}) VALUES ({', '.join('?' * len(_FIELDS))})",
            _prep(data),
        )
        return cur.lastrowid


def update_schedule(sid: int, data: dict) -> None:
    with get_conn() as c:
        c.execute(
            f"UPDATE schedules SET {', '.join(f + ' = ?' for f in _FIELDS)} WHERE id = ?",
            _prep(data) + [sid],
        )


def delete_schedule(sid: int) -> None:
    with get_conn() as c:
        c.execute("DELETE FROM schedules WHERE id = ?", (sid,))


# ---------- history ----------
def add_history(schedule: str | None, value: str | None, status: str, message: str = "") -> None:
    with get_conn() as c:
        c.execute(
            "INSERT INTO history(ts, schedule, value, status, message) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().astimezone().isoformat(timespec="seconds"), schedule, value, status, message),
        )
        c.execute("DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT 500)")


def list_history(limit: int = 100) -> list[dict]:
    with get_conn() as c:
        rows = c.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
