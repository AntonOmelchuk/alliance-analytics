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
`GET /api/cp-players?cp=<name>` supports legacy nickname lists (third row from column F) and
the **AllyActivity** template. A workbook that opens on CP Control Panel uses AllyActivity
for nicknames. The backend needs read access to the CSV export. Missing links still allow manual entry.

### CP member statistics

`GET /api/cp-activity?cp=<name>` returns member names and aggregated counts, percentages and maximum
consecutive attendance for 7, 30, 90 UTC calendar days and all time (key `0`). Filter against
the CP's own dated rows, including missed events. An empty period has no ranking.
Sheets and raw attendance logs are not returned. Each worker reuses a snapshot for up to five
minutes, expiring at UTC midnight or on a change of source URL.

In **Admin → CP list**, paste the workbook share link. A plain link selects **AllyActivity**
by name. A link with a gid checks that tab first. The template has Ally Action and Date in A/B,
then individual member names from F until Driver or Sum of Inactive. A blank action header
is accepted only when B–D are Date, Window and Points / Activity, preserving compatibility
with copies of the template for both nickname and attendance endpoints. Supported presence
markers include `1`, `TRUE` and `+`. Iron Gates retains its configured `CP_SHEET_TAB2_URL` and
existing member exclusions. Only add links for CPs that want these statistics shown publicly.

## CP attendance

`TIME_SERIES_CSV_URL` points to the **AllyActivities** CSV. Row 4 names each party from column F
onward, row 3 holds its points and rows 5 onward hold attendance. Leave unused headers blank.
New CP columns are picked up on the next read. The importer skips blank headers, names in
`cp_ignore_list` or `inactive_cp`, and events without a date or any eligible participants.
Positive points are required only for the points snapshot.

`GET /api/timeline` returns `data.current_snapshot`, `data.timeline` and a top-level `summary`
computed from the same filtered events. `GET /api/summary` remains available for older clients.

The timeline includes a parallel `event_dates` array of ISO dates. A missing or invalid date
is represented by `null`. Original display labels and CP columns stay intact. Keep activities
in chronological order and include the year where possible. For day/month labels the API
infers years backwards from the current UTC date, using large month jumps for year boundaries.
Weekly MVP and turnout cover today and the preceding six UTC dates. Lifetime totals and peak
attendance include all recorded events, even those with unreadable dates.

## Dashboard cache

`GET /api/alliance-stats` returns `data.stats` (DKP), `data.timeline` (points snapshot and
attendance history) and `data.summary`. The two CSV exports and the two CP exclusion lists
load concurrently. Both calculations share the same exclusions. Legacy dashboard routes
remain available.

`/api/alliance-stats` and `/api/epics` include `updated_at` (Unix seconds of the successful
fetch) and `stale`. Each worker holds one public snapshot per route for five minutes.
Configured dashboards warm once in the background at startup. Refreshes continue while
the dashboard has been viewed in the last 15 minutes. Otherwise the next visit refreshes
expired data on demand.

Use `?refresh=true` to request a fresh read. Simultaneous requests share one refresh.
A 30-second cooldown limits forced reads and retries per worker. If a source fails or
returns empty history, the last valid snapshot can be served with `stale: true` for up
to 24 hours from its fetch. Without a usable snapshot the API returns HTTP 503 with
`Retry-After: 30`. A process restart clears its cache. No additional services or secrets
are required.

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

The recurring Web Push key `clan-pvp` targets 19:00 UTC Monday through Friday.
Set `regroups/clanPvp/disabled/YYYY-MM-DD` to boolean `true` to omit that UTC date.
The subscription remains active for the next enabled weekday.
Discord skip dates have no effect on subscriptions. Deduplication includes the event key
so simultaneous siege or boss reminders still reach subscribed devices.

### Shared development frontend

The Render API accepts the exact branch origin https://iron-gates-git-dev-tobe-l2.vercel.app
alongside the configured CORS origins. Keep DISCORD_REDIRECT_URI set to the production callback.
Register https://iron-gates-git-dev-tobe-l2.vercel.app/auth/callback as an additional redirect
on the same Discord OAuth2 application. Only requests from the stable dev origin select it.
The same Firebase roles, data and notification workers apply. No second worker is needed.

### System Status

Since 1.12, stable dev and production clients send one POST to `/api/system/launch`
on a visible, online page load. Only version, build, mobile flag and launch mode are
accepted. The server increments a daily counter under `client_activity_v1/launches`
without reading a profile or storing an installation ID. The existing origin guard and
short-lived in-memory rate limits also apply. The ADMIN status endpoint with `scope=launches` returns
`launches` for today or the last seven calendar days including today (UTC). Reloads
count again. Counts are best effort and separate from legacy member reports.

For signed-in accounts, `POST /api/system/member-version` verifies the Discord session
and overwrites the latest version and mode per account and device class (mobile or desktop).
The nickname comes from Firebase. Only the UTC day is stored for expiry. These snapshots
are separate from launch counters and expire after seven UTC calendar days. They are
available to ADMIN as `members` in the `scope=launches` response. Neither the account
key nor a timestamp is returned. An older release without this reporter cannot be detected.

Old cached clients can still send optional reports to `POST /api/system/activity`
on startup and roughly every 15 minutes per active tab. Sharing is an optional browser
setting that stays enabled until turned off or cleared. Each profile replaces its previous
snapshot. Opting out calls `POST /api/system/activity/remove`. Both operations use the
request origin and an installation UUID. Only verified Firebase Discord sessions can
attach a nickname. Anonymous reports omit names, OS and browser details.

`GET /api/system/status?environment=production&period=week` accepts `dev` or `production`
and `day` or `week`. The API checks the current ADMIN role in Firebase for every read.
It returns member snapshots and grouped guest counts. Keep the new top-level
`client_activity_v1` node private (no client read/write grants, including at the database
root). The Admin SDK handles access. No new secrets are required. Snapshots older
than seven days drop out of the results and are purged on startup and every six hours.
This retention window is independent of the browser preference.

The same admin response includes `api` with the worker start time, number of API
responses and number of 5xx errors. These shared service totals span both sites
and are independent of the selected activity window. Each API process keeps its
own counters in memory until restart. No per-request details or identifiers are
recorded by the counters. Preflights, pings and system endpoints are excluded.

### Official loot history

- `GET /api/loot/stats` is public and returns only aggregate CP names, played and won.
- `POST /api/loot/draws` requires a verified Discord Firebase token and current role:
  ADMIN, CO_ADMIN (including legacy CO-ADMIN), ASSISTANT, ALLY_HEAD, ALLY_GENERAL, RAID_CALLER or CP_LEADER.
- A new UUIDv4 records a classic distribution once, with active roster names and the per-lot winner/items.
  Repeat submissions of the same payload are idempotent; conflicting payloads return 409.
  Each CP gets one participation and at most one win per saved draw, irrespective of lot count.
- Admin SDK writes `loot_history/v1/draws/{id}`. Before deployment, verify that the effective
  RTDB rules deny all direct client reads/writes of `loot_history` (including inherited root grants).
  Do not grant public access to this path; aggregate reads are mediated by the API.
  The stored record includes server save time and authenticated author ID for accountability.
- Mobile shuffle/custom CPs never produce official history. Classic saves do not change DKP balances or eligibility.
  Weighted draws are recorded through the separate verified endpoint below.

### Weighted loot distribution

- `GET /api/loot/policy`: public shared minimum. `PUT /api/loot/policy`: verified ADMIN/CO_ADMIN (legacy CO-ADMIN supported), integer 0–100, default 25%.
- Read the configured `TIME_SERIES_CSV_URL` AllyActivities CSV. Sum raw CP cells for events with dates in the last completed Tuesday 00:00 UTC to Tuesday 00:00 UTC (end excluded). Ignore lifetime balance, server Window Open times and bonus formulas. Active non-excluded CPs with sheet columns establish the reference: maximum of their weekly totals, independent of selection.
- `GET /api/loot/weighted/preview` returns raw totals, reference, minimum (rounded to the nearest whole point, half up), eligibility and a snapshot ID. Optional `refresh=true` requests a fresh source. Unavailable, stale, missing or all-zero source fails closed; an absent CP column is not eligible.
- `POST /api/loot/weighted/roll` and `/queue` validate snapshot ID and selected eligible CPs. Exact rational weights are 60% proportional to points and 40% uniform; winners leave the pool until all have won. Changed snapshots return 409. Queue does not save history.
- Verified history roles can roll an official desktop draft at private `loot_history/v1/pending/{uid}`. A subsequent roll replaces their previous unsaved draft. `POST /api/loot/weighted/save` accepts only the draw ID and records the server-generated result once. Guests can roll without draft writes. Classic history remains supported; clients cannot submit a weighted result through the classic save endpoint.
- Before deployment, verify effective RTDB rules deny direct access to all of `loot_history` (draws, pending, policy; including ancestor grants). Firebase Admin SDK writes only. Tests use mocks; actual data and runtime require integration verification. Deploy backend before frontend #206.

## Loot administration and isolated Test Mode

ADMIN/CO_ADMIN (including legacy CO-ADMIN on the API) can open the Loot Distribution
Settings, Analytics and History views. Server-side authorization applies to all
admin routes. History and participation/win analytics filter by official/test scope,
UTC save date (inclusive), CP and Classic/Weighted mode. A draw detail retains
participants, lots, winners and the weighted snapshot with per-lot probabilities
when available. Analytics count one participation and at most one win per draw;
voided official draws and removed test draws never count.

Test Mode is enabled by default on the shared dev frontend only for administrators,
off elsewhere, and captured when a draw starts. Test draws and weighted drafts use
separate private RTDB paths `loot_history/v1/test_draws` and `loot_history/v1/test_pending`;
they cannot enter official aggregates. Test removal replaces the results with a
tombstone to prevent replay. Official history is retained: administrators may void
an incorrect draw with a required reason, actor and UTC timestamp. This is not a
hard delete and there is no restore action. Both Classic and Weighted retain their
existing selection logic, minimum and weekly DKP rules.

Before deployment verify effective RTDB rules deny client reads/writes throughout
`loot_history`, including inherited grants. Shared dev and production use the same
API/data, so test mode is not a separate Firebase project. Deploy backend first;
do not test official mutations against live data.
