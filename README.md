# Alliance Analytics

FastAPI backend for alliance dashboards, Iron Gates analytics, Discord auth, OCR respawn parsing, and Web Push alerts.

## CP registration

`GET /api/auth/profile/cps` accepts a Firebase ID token from Discord sign-in and returns CP names
configured in Realtime Database `cp_list`. The frontend can manage the directory with existing
admin permissions. The overview spreadsheet configured through `SHEET_CSV_URL` drives analytics.

Each `cp_list/<name>` entry accepts an optional Google Sheets link in a string or an object with a `url` field.
`GET /api/cp-players?cp=<name>` reads nicknames from row 3, from column F onward, of the tab
specified by the link’s `gid`. The backend needs read access to the CSV export.
CPs without a roster return an empty nickname list for manual entry.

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
