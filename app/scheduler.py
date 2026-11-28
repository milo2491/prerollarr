"""Schedule matching and the background engine that pushes pre-rolls to Plex.

A schedule matches when *every* constraint it defines is satisfied:
  * date range  (yearly 'MM-DD' or absolute 'YYYY-MM-DD'; may wrap over new year)
  * days of week (0 = Monday ... 6 = Sunday)
  * time window  ('HH:MM'-'HH:MM'; may wrap over midnight)
A schedule with no constraints always matches. The highest-priority match wins;
if nothing matches, the default pre-roll from settings is used.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from . import db, plex

log = logging.getLogger("prerollarr.scheduler")


def local_tz() -> tzinfo:
    """Real zone from TZ (DST-aware), falling back to the system offset."""
    try:
        return ZoneInfo(os.environ["TZ"])
    except Exception:
        return datetime.now().astimezone().tzinfo


def now_local() -> datetime:
    return datetime.now(local_tz())

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".m4v", ".webm", ".ts", ".wmv", ".mpg", ".mpeg"}


# ---------------------------------------------------------------- matching
def _parse_time(s: str | None) -> time | None:
    if not s:
        return None
    h, m = s.split(":")[:2]
    return time(int(h), int(m))


def _time_matches(sched: dict, t: time) -> tuple[bool, bool]:
    """Return (matches, belongs_to_previous_day)."""
    start, end = _parse_time(sched.get("start_time")), _parse_time(sched.get("end_time"))
    if start is None and end is None:
        return True, False
    start = start or time(0, 0)
    if end is None or end == time(0, 0):
        return t >= start, False  # runs until midnight
    if start < end:
        return start <= t < end, False
    if start == end:
        return True, False  # full 24h
    # wraps past midnight, e.g. 22:00 -> 02:00
    if t >= start:
        return True, False
    if t < end:
        return True, True
    return False, False


def _date_matches(sched: dict, d: date) -> bool:
    sd, ed = sched.get("start_date"), sched.get("end_date")
    if not sd and not ed:
        return True
    sd = sd or ed
    ed = ed or sd
    if sched.get("yearly", True):
        s = tuple(int(x) for x in sd[-5:].split("-"))
        e = tuple(int(x) for x in ed[-5:].split("-"))
        cur = (d.month, d.day)
        if s <= e:
            return s <= cur <= e
        return cur >= s or cur <= e  # wraps new year, e.g. 12-20 -> 01-05
    return date.fromisoformat(sd) <= d <= date.fromisoformat(ed)


def schedule_matches(sched: dict, now: datetime) -> bool:
    if not sched.get("enabled", True):
        return False
    ok, prev_day = _time_matches(sched, now.time())
    if not ok:
        return False
    # For windows that wrap midnight, the early-morning part belongs to the day
    # the window started on (Fri 22:00-02:00 still covers Sat 01:00).
    day = (now - timedelta(days=1)).date() if prev_day else now.date()
    dows = sched.get("days_of_week") or []
    if dows and day.weekday() not in dows:
        return False
    return _date_matches(sched, day)


def active_schedule(schedules: list[dict], now: datetime) -> dict | None:
    matches = [s for s in schedules if schedule_matches(s, now)]
    if not matches:
        return None
    matches.sort(key=lambda s: (-int(s.get("priority") or 0), s.get("id") or 0))
    return matches[0]


# ---------------------------------------------------------------- paths
def expand_paths(paths: list[str]) -> list[str]:
    """Expand folders into the video files they contain (recursively, sorted)."""
    out: list[str] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            out.extend(
                str(f) for f in sorted(path.rglob("*"))
                if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")
            )
        elif path.is_file():
            out.append(str(path))
        else:
            log.warning("Pre-roll path not found inside container: %s", p)
    return out


def to_plex_path(local: str, settings: dict) -> str:
    lroot = settings["local_preroll_root"].rstrip("/\\")
    proot = settings["plex_preroll_root"].rstrip("/\\")
    if lroot and (local == lroot or local.startswith(lroot + "/")):
        rest = local[len(lroot):]
        # Windows Plex servers use backslashes
        if "\\" in proot or (len(proot) > 1 and proot[1] == ":"):
            rest = rest.replace("/", "\\")
        return proot + rest
    return local


def build_pref_value(paths: list[str], mode: str, settings: dict) -> str:
    files = [to_plex_path(f, settings) for f in expand_paths(paths)]
    # Plex: ';' = pick one at random, ',' = play all in order
    sep = "," if mode == "sequential" else ";"
    return sep.join(files)


def desired_state(now: datetime | None = None) -> dict:
    now = now or now_local()
    settings = db.get_settings()
    sched = active_schedule(db.list_schedules(), now)
    if sched:
        name, paths, mode, sid = sched["name"], sched["paths"], sched["mode"], sched["id"]
    else:
        name, sid = "Default", None
        paths = json.loads(settings.get("default_paths") or "[]")
        mode = settings.get("default_mode", "random")
    return {
        "schedule_id": sid,
        "schedule": name,
        "mode": mode,
        "value": build_pref_value(paths, mode, settings),
        "settings": settings,
    }


# ---------------------------------------------------------------- timeline
def timeline(start: datetime, days: int = 7, step_min: int = 5) -> list[dict]:
    """Collapse the active schedule over time into segments for the UI."""
    schedules = db.list_schedules()
    segs: list[dict] = []
    t = start.replace(second=0, microsecond=0)
    t -= timedelta(minutes=t.minute % step_min)
    end = t + timedelta(days=days)
    while t < end:
        s = active_schedule(schedules, t)
        sid, name = (s["id"], s["name"]) if s else (None, "Default")
        color = s["color"] if s else "#5d6670"
        if segs and segs[-1]["schedule_id"] == sid:
            segs[-1]["end"] = (t + timedelta(minutes=step_min)).isoformat()
        else:
            segs.append({
                "schedule_id": sid, "schedule": name, "color": color,
                "start": t.isoformat(), "end": (t + timedelta(minutes=step_min)).isoformat(),
            })
        t += timedelta(minutes=step_min)
    return segs


def calendar_month(year: int, month: int) -> dict:
    """For each day of the month, which schedules are active at some point."""
    schedules = db.list_schedules()
    tz = local_tz()
    d = date(year, month, 1)
    out = {}
    while d.month == month:
        ids: list[int] = []
        for minute in range(0, 24 * 60, 15):
            t = datetime.combine(d, time(minute // 60, minute % 60), tzinfo=tz)
            s = active_schedule(schedules, t)
            if s and s["id"] not in ids:
                ids.append(s["id"])
        out[d.isoformat()] = ids
        d += timedelta(days=1)
    return out


# ---------------------------------------------------------------- engine
class Engine:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._apply_lock = threading.Lock()
        self.last_check: str | None = None
        self.last_error: str | None = None
        self.current_schedule: str | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="prerollarr-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def trigger(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            settings = db.get_settings()
            if settings.get("scheduler_enabled", "true") == "true":
                try:
                    self.apply()
                except Exception as e:  # never let the loop die
                    log.exception("Scheduler tick failed")
                    self.last_error = str(e)
            interval = max(15, int(settings.get("check_interval") or 60))
            self._wake.wait(interval)
            self._wake.clear()

    def apply(self, force: bool = False) -> dict:
        # Called from both the engine thread and the "Apply now" API request.
        with self._apply_lock:
            return self._apply(force)

    def _apply(self, force: bool) -> dict:
        state = desired_state()
        settings = state["settings"]
        self.last_check = now_local().isoformat(timespec="seconds")
        self.current_schedule = state["schedule"]
        if not settings.get("plex_token"):
            self.last_error = "Plex token not configured"
            return {"changed": False, "error": self.last_error, **_public(state)}

        client = plex.PlexClient.from_settings(settings)
        current = client.get_preroll()
        if not force and current == state["value"]:
            self.last_error = None
            return {"changed": False, **_public(state)}
        try:
            client.set_preroll(state["value"])
            self.last_error = None
            db.add_history(state["schedule"], state["value"], "ok",
                           f"Changed from previous value ({len(current or '')} chars)")
            log.info("Pre-roll set to '%s' (%s)", state["schedule"], state["value"])
            return {"changed": True, **_public(state)}
        except Exception as e:
            self.last_error = str(e)
            db.add_history(state["schedule"], state["value"], "error", str(e))
            raise


def _public(state: dict) -> dict:
    return {k: v for k, v in state.items() if k != "settings"}


engine = Engine()
