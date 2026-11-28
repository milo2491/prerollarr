# Prerollarr

Schedule Plex **movie pre-roll videos** by calendar and clock. Examples: Christmas pre-rolls all December, horror trailers in October, a "late show" bumper after 23:00 and kid-friendly ones on weekend mornings.

Plex has one setting for this: **Settings → Extras → Movie pre-roll video** (internally `CinemaTrailersPrerollID`). Prerollarr checks your schedules every minute and updates that setting through the Plex API whenever the active schedule changes.

## How scheduling works

Each schedule can have any combination of these rules. A schedule is active only when **every** rule you set matches:

| Rule | Example | Notes |
|---|---|---|
| Date range | Dec 1 → Dec 26 | Yearly (`MM-DD`) or one-off (`YYYY-MM-DD`). Ranges can wrap over New Year. |
| Days of week | Fri, Sat | Leave all days unselected to match every day. |
| Time window | 22:00 → 02:00 | Can cross midnight. The part after midnight counts as the day the window started. |

- When several schedules match, the one with the **highest priority** wins.
- When none match, the **default pre-roll** from Settings is used. If the default is empty, the pre-roll is cleared in Plex.
- Each schedule has a list of files and/or **folders**. Folders are scanned every time a pre-roll is applied, so new videos you drop in are picked up automatically.
- **Random** mode sends `a;b;c` to Plex, so Plex plays one at random. **Sequential** mode sends `a,b,c`, so Plex plays them all in order.

The UI has a 7-day timeline, a month calendar, a history log, a file browser and presets (Christmas, Halloween, New Year, weekend nights and more).

## Installing on Unraid

1. **Put the pre-rolls in a share**, for example `/mnt/user/media/prerolls/christmas/…`, `/prerolls/halloween/…`.
2. **Make sure Plex can see that folder.** Plex reads the files itself, so the folder must be mounted in your Plex container. Note the path Plex sees it under:
   - If your Plex container maps `/mnt/user/media` → `/data`, Plex sees `/data/prerolls`.
   - The simplest option is to add the same mapping to Plex: `/mnt/user/media/prerolls` → `/prerolls`. Then no translation is needed.
3. **Add the template.** In the Unraid terminal, run:
   ```sh
   wget -O /boot/config/plugins/dockerMan/templates-user/my-Prerollarr.xml \
     https://raw.githubusercontent.com/milo2491/prerollarr/main/unraid/prerollarr.xml
   ```
   The template uses the image `ghcr.io/milo2491/prerollarr:latest`.
4. Go to **Docker → Add Container** and select *Prerollarr* from the template list.
5. Fill in **Plex URL**, **Plex Token** and **Pre-roll path inside Plex**. Click Apply, then open the WebUI on port `7979`.

> Environment variables only set the *initial* values. After the first start, change settings in the web UI. They are stored in `/config/prerollarr.db`.

### Finding your Plex token
In Plex Web, open any movie → `⋯` → **Get Info** → **View XML**. The URL ends with `X-Plex-Token=xxxxxxxx`. That value is your token. The account must be the server owner/admin.

### Path mapping
Under **Settings → Path mapping**:
- *Pre-roll folder in this container*: `/prerolls`
- *Same folder as seen by Plex*: e.g. `/data/prerolls`. For a Windows Plex server use `D:\Prerolls`; backslashes are handled.

Use **Preview** in the schedule editor to see the exact paths that will be sent to Plex.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `TZ` | `Etc/UTC` | **Important:** schedules use this timezone. Unraid sets it automatically. |
| `PLEX_URL` | | Initial Plex URL |
| `PLEX_TOKEN` | | Initial Plex token |
| `PLEX_PREROLL_ROOT` | `/prerolls` | Pre-roll folder path inside Plex |
| `PUID` / `PGID` | `99` / `100` | User and group to run as |
| `AUTH_USERNAME` / `AUTH_PASSWORD` | | Optional basic auth for the UI |
| `WEBUI_PORT` | `7979` | Port to listen on |
| `LOG_LEVEL` | `INFO` | |

## Development

```sh
pip install -r requirements.txt
CONFIG_DIR=./config PREROLL_ROOT=./sample uvicorn app.main:app --reload --port 7979
python -m unittest discover -s tests -v
```

## Notes
- Prerollarr overwrites the pre-roll field in Plex. If you edit that field by hand, Prerollarr changes it back on the next check. To stop that, pause the scheduler in Settings.
- Plex only plays pre-rolls for **movies**, not TV episodes. Some clients don't play them at all; this is a Plex limitation.
