"""Minimal Plex Media Server client for the pre-roll preference.

The 'Movie pre-roll video' field in Settings > Extras is the server preference
`CinemaTrailersPrerollID`. Multiple paths: ',' plays all in order, ';' picks one at random.
"""
from __future__ import annotations

import httpx

PREF_KEY = "CinemaTrailersPrerollID"


class PlexClient:
    def __init__(self, url: str, token: str, verify_ssl: bool = False) -> None:
        self.url = url.rstrip("/")
        self.token = token
        self.verify = verify_ssl

    @classmethod
    def from_settings(cls, s: dict) -> "PlexClient":
        return cls(s["plex_url"], s["plex_token"], s.get("plex_verify_ssl") == "true")

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.url,
            verify=self.verify,
            timeout=15,
            headers={
                "X-Plex-Token": self.token,
                "Accept": "application/json",
                "X-Plex-Product": "Prerollarr",
                "X-Plex-Client-Identifier": "prerollarr",
            },
        )

    def identity(self) -> dict:
        with self._client() as c:
            r = c.get("/")
            r.raise_for_status()
            mc = r.json().get("MediaContainer", {})
            return {"name": mc.get("friendlyName"), "version": mc.get("version"),
                    "platform": mc.get("platform")}

    def get_preroll(self) -> str:
        with self._client() as c:
            r = c.get("/:/prefs")
            r.raise_for_status()
            for s in r.json().get("MediaContainer", {}).get("Setting", []):
                if s.get("id") == PREF_KEY:
                    return s.get("value") or ""
        return ""

    def set_preroll(self, value: str) -> None:
        with self._client() as c:
            r = c.put("/:/prefs", params={PREF_KEY: value})
            r.raise_for_status()
