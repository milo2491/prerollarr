#!/bin/sh
set -e

PUID=${PUID:-99}
PGID=${PGID:-100}
PORT=${WEBUI_PORT:-7979}

mkdir -p "$CONFIG_DIR"

if [ "$(id -u)" = "0" ]; then
  # Unraid convention: run as nobody:users (99:100)
  chown -R "$PUID:$PGID" "$CONFIG_DIR" 2>/dev/null || true
  exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups \
    python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --no-access-log
fi

exec python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --no-access-log
