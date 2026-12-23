# Alliance Analytics

FastAPI backend for alliance dashboards, Iron Gates analytics, Discord auth, OCR respawn parsing, and Web Push alerts.

## Alliance roster and CP registration

The public roster and profile picker include admin additions under `cp_list/{name}/manualRoster`.
Only status (active or seasonal), clan, leader and party_class supplement the CP name.
Sheet rows take precedence by case-insensitive name. Removing manualRoster preserves the
nickname link. Manual entries are read separately from the five-minute sheet cache.


`GET /api/alliance/parties` reads the public [CP sheet](https://docs.google.com/spreadsheets/d/19F-fN-Tz42zVq4KJeAk3kb8uZjk0g9PKHK7xs-4tcJM/edit?gid=1797228183)
and returns Active and Seasonal parties with their clan, leader, class and status. Only Active parties appear
on the clan board. The default CSV export can be overridden with `ALLIANCE_ROSTER_CSV_URL`.
Each worker caches results for five minutes. On a failed or invalid export the route returns 503 and retries
on the next request after 30 seconds. No automatic writes to Firebase or Sheets are performed.

`GET /api/auth/profile/cps` requires a Firebase ID token from Discord sign-in and returns names from the
same roster, falling back to Firebase `cp_list` on failure. The separate `SHEET_CSV_URL` overview continues
to drive DKP totals and `/api/cp-list`.

Each `cp_list/<name>` entry accepts an optional Google Sheets link in a string or an object with a `url` field.
`GET /api/cp-players?cp=<name>` reads nicknames from row 3, from column F onward, of the tab
specified by the link’s `gid`. The backend needs read access to the CSV export.
CPs without a roster return an empty nickname list for manual entry.

## CP attendance

`TIME_SERIES_CSV_URL` points to the **AllyActivities** CSV. Row 4 names each party from column F
onward, row 3 holds its points and rows 5 onward hold attendance. Leave unused headers blank.
New CP columns are picked up on the next read. The importer skips blank headers, names in
`cp_ignore_list` or `inactive_cp`, and events without a date or any eligible participants.
Positive points are required only for the points snapshot.

`GET /api/timeline` returns `data.current_snapshot`, `data.timeline` and a top-level `summary`
computed from the same filtered events. `GET /api/summary` remains available for older clients.

## Epic inventory

Set `EPIC_CSV_URL` to the CSV export for tab `831602729`. The first five columns contain farm date,
item, Shared flag, recipient and share date. Dates such as `16/12` and `16-Dec` normalize to `16-Dec`.
If the export suppresses the date, known items explicitly marked unshared without a recipient or share
date still count as stock. The adjacent stock summary is never counted a second time.

## Run

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Configure secrets in `.env` (see `Settings` in `app/core/config.py`). Firebase credentials default to `firebase-credentials.json`.

## Layout

- `app/main.py` — FastAPI application, CORS, scheduler
- `app/api/routers/` — HTTP endpoints
- `app/schemas/` — Pydantic request/response models
- `app/services/` — domain logic and sheet/Firebase processors
- `app/core/` — config, logging, Firebase bootstrap, shared helpers
- `main.py` — ASGI entrypoint (`gunicorn main:app`)

### Schedule screenshots in Discord

Set the backend secret `SCHEDULE_DISCORD_BOT_TOKEN` to the IronGatesManager bot token.
The backend and bot must use the same Firebase database. Keep client writes to
`discord_settings/schedule` disabled. Discord membership and channel write
permissions are checked before publishing.

### Clan PVP reminders

The recurring Web Push key `clan-pvp` targets 19:00 UTC Monday through Saturday.
Discord skip dates have no effect on subscriptions. Deduplication includes the event key
so simultaneous siege or boss reminders still reach subscribed devices.

### Shared development frontend

The Render API accepts the exact branch origin https://iron-gates-git-dev-tobe-l2.vercel.app
alongside the configured CORS origins. Keep DISCORD_REDIRECT_URI set to the production callback.
Register https://iron-gates-git-dev-tobe-l2.vercel.app/auth/callback as an additional redirect
on the same Discord OAuth2 application. Only requests from the stable dev origin select it.
The same Firebase roles, data and notification workers apply. No second worker is needed.
