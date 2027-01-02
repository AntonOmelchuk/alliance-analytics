# Respawn — Backend context
Last reviewed: 2026-12-27, dev 3581ef7a.

## Shared project map

Respawn is the Lineage II alliance management project (The 3rd Side / Iron Gates), not a single repository.

| Repository | Responsibility | Integration branch / release branch |
| --- | --- | --- |
| [boss-schedule](https://github.com/AntonOmelchuk/boss-schedule) | React web app and PWA | dev / main |
| [alliance-analytics](https://github.com/AntonOmelchuk/alliance-analytics) | FastAPI analytics, OAuth, Web Push and Discord publishing | dev / main |
| [IronGatesManager](https://github.com/AntonOmelchuk/IronGatesManager) | Node.js Discord bot | topic branch / master |

Production: https://iron-gates.vercel.app/  
Stable shared development: https://iron-gates-git-dev-tobe-l2.vercel.app/

Both stable websites use the same live Firebase data and forward /api requests to the Render backend. A DEV label does not mean sandbox data. Verify the deployed versions independently of GitHub branch heads. The bot also uses the shared Firebase database. Never run write-oriented smoke tests, Discord broadcasts, real push sends, OAuth changes or sheet writes against live services without an explicitly approved test scope. Use mocks, fixtures and a dedicated test destination.

## Cross-repository contracts

- Time calculations use UTC for schedules and calendar periods; user-facing times may be localized. Clan PVP is Mon–Fri 19:00–20:00 UTC, an independent recurring event. `regroups/clanPvp/skips/YYYY-MM-DD` suppresses only its automatic Discord reminder; `disabled/YYYY-MM-DD` cancels that occurrence on the site, in /event, in automatic Discord alerts and personal Web Push. Restore removes only the selected flag. Already sent messages are not deleted. All three apps must stay aligned.
- Firebase RTDB supplies live schedules, ownership, profiles/roles, CP directory, Marketplace and bot settings. Google Sheets/CSV supplies DKP, attendance and loot. The backend mediates protected access; clients must not be granted broad database writes. Never expose credentials, private identifiers, member records or live data snapshots in these public repositories.
- CP roster and attendance are different sources. The active/seasonal directory combines sheet and manual roster data; DKP overview and AllyActivities drive alliance points/attendance; a CP's linked AllyActivity sheet drives individual member statistics. No automatic nickname merging or sheet writes when reading statistics.
- Marketplace: public viewing, guests and Discord-linked accounts may post; maintain ownership rules and moderation. GB is default; 1 GB = 500,000,000 Adena, 1 KK = 1,000,000 Adena; decimal GB, multiple items, Sell/Buy/Trade and Offers. Bump is normally allowed after 24h (moderator exception in UI). Discord delivery is per subscribed guild; price edits update the existing card, not a new post; refresh does not re-post; deletion removes the linked Discord message. Keep website and embed conversion in sync.
- Schedule screenshots: website initiates; backend verifies Discord access and publishes to the guild's configured channel; bot manages /schedule set-channel and /schedule disable. Scheduled screenshot messages mention @everyone; Marketplace messages do not. Never use live pings for tests.
- Preserve existing access roles, identity flows, cache contracts, translations and responsive UX. Review cross-repo changes together, deploy compatible API and notification workers before clients that need them.

## Navigation count badges

GET `/api/epics/badge-count` exposes only total_farmed and existing dashboard freshness metadata from the public cached epic snapshot. No force-refresh parameter, database writes, or new private data. The paired frontend compares a browser-local baseline; sheet corrections can affect net totals.

## Backend architecture

Python >=3.11, FastAPI/Uvicorn, Gunicorn, Pydantic, Pandas/NumPy, Firebase Admin SDK, Requests/httpx, APScheduler and pywebpush. app/main.py includes routers, initializes Firebase, schedules Web Push every minute and cache warming/diagnostics pruning. main.py is ASGI entrypoint. Render hosting from README; exact deployment state not audited. Configuration in app/core/config.py (env variables, no committed secrets).

| Domain | Main code |
| --- | --- |
| Analytics/cache | app/api/routers/analytics.py, app/services/data_processor.py, dashboard.py, attendance_dates.py |
| CP directory/members | app/services/alliance_roster.py, players.py, party_activity.py; app/api/routers/players.py, auth.py |
| Auth | app/core/discord_auth.py, firebase.py; app/api/routers/auth.py |
| Push | app/services/push_worker.py, push_endpoints.py, clan_pvp.py; app/api/routers/push.py |
| Discord screenshots | app/api/routers/schedule_discord.py |
| System Status | app/api/routers/activity.py, app/services/activity.py, api_totals.py; app/schemas/activity.py |
| Iron Gates/other | app/api/routers/iron_gates.py, ig_analytics.py, gvg_setup.py, ocr.py, proof.py; matching services |

## Data/API contracts (dev)

- /api/cp-list and /api/cp-stats use DKP overview; /api/timeline returns data.current_snapshot, data.timeline, and summary from same read; parallel ISO event_dates with null for unreadable dates. /api/summary legacy compatible. /api/alliance-stats returns data.stats, data.timeline, data.summary; /api/epics delivers stock and distributions. Combined snapshot routes return updated_at and stale, coalesce reads, 5-minute cache, 30s cooldown, 24h maximum stale; no usable data => 503 Retry-After: 30. Cache is per worker, startup warms configured sources and periodic warming while recently viewed.
- AllyActivities uses header row 4 and points row 3, columns F onward; rows 5+ attendance. Exclude blank names, cp_ignore_list, inactive_cp, no eligible attendance. Positive points needed only for overview snapshot. Date inference from UTC calendar, chronological data, handle year boundary; weekly = today and six prior UTC dates. Preserve undated rows semantics where documented.
- /api/alliance/parties returns Active/Seasonal data; sheet wins case-insensitive manual collision; cp_list/{name}/manualRoster supplements missing CPs without overwriting nickname links. Only Active shown on public clan board. /api/auth/profile/cps requires Firebase ID token and fallback to cp_list; /api/cp-players?cp=... supports legacy third-row F+ and AllyActivity format. Missing link permits manual entry.
- /api/cp-activity?cp=... aggregates individual member rates, counts and longest consecutive event streak for 7/30/90/0 periods; uses that CP's own dated rows including missed events, no raw logs/links returned. Plain workbook URL selects AllyActivity, explicit gid checked first; template columns A/B for action/date, F onwards for members until boundary header. Both member endpoints also recognize a blank action header when B–D match Date, Window and Points / Activity. Supports 1/TRUE/+ markers for this parser. Iron Gates source/exclusions preserved. Five-minute per-source cache, invalidated on UTC midnight/URL change. Missing/empty is not fabricated zero.
- Epic inventory: first five columns farm date, item, shared flag, recipient, share date; normalize dates and avoid adjacent stock summary double counting. Frontend distribution-date calculations depend on source chronology.
- /api/ping health (GET/HEAD). Stable dev and production share API; exact dev origin selects Discord callback; do not widen allowed origins. SCHEDULE_DISCORD_BOT_TOKEN matches bot token and is server-only; verify Discord membership and channel write permissions before posting.
- Legacy optional System Status on dev: POST /api/system/activity and /activity/remove (under /api/system), admin-only GET /api/system/status, private client_activity_v1, seven-day retention, separate in-memory per-worker API response and 5xx counters. Proposed replacement #31 is unmerged; details in WORK_STATUS.

## Loot history contract (merged into dev)

The frontend snapshots official active CP participants and winners for each classic desktop draw.
`POST /api/loot/draws` verifies Discord identity and current role, checks roster/lot eligibility,
and creates an immutable record in `loot_history/v1/draws/{uuid}` via a transaction.
`GET /api/loot/stats` exposes aggregate played/won counts only (one participation and at most one win
per CP per recorded distribution). Direct RTDB client access must remain denied; confirm effective
rules before deployment. The mobile shuffle is not an official draw. Classic history preserves the prior eligibility rules.

## Weighted loot distribution

Owner confirmed 60% raw weekly DKP proportion / 40% equal base chance. The default
minimum is 25% of the highest weekly total of an active, non-excluded CP with a sheet column,
not per-event maxima and not just selected CPs. ADMIN/CO_ADMIN can edit an integer 0–100%
threshold. The actual minimum is rounded to the nearest whole point, half up, and inclusive. The completed-week UTC calendar range is Tuesday 00:00 inclusive to next Tuesday
00:00 exclusive; use AllyActivities dates, not Window Open or current balance. Use strict
source validation and existing cache patterns. GET/PUT /api/loot/policy; GET
/api/loot/weighted/preview; POST /api/loot/weighted/roll, /queue, /save. Stale snapshots cause
409 and unavailable points cause 503. Roll and save are separate: private per-user pending
server result, idempotent official history, guest/mobile queue without writes; Classic remains
separate. Effective RTDB access must deny clients under loot_history, including inherited grants.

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

## System diagnostics contract

- Diagnostics: POST /api/system/diagnostics accepts only fixed frontend codes from stable dev/prod origins and limits reports per worker. GET /api/system/diagnostics requires a verified Discord session and current ADMIN role. Private client_activity_v1/diagnostics stores UTC daily grouped counts for seven days; one-minute best-effort flush, no writes when idle, no raw messages or identities. Before deployment, verify effective RTDB rules deny direct client access. Shared backend events are not attributed to a frontend environment.


### Personal PWA alert state

POST `/api/push/state` reads alerts for the existing device subscription; POST `/api/push/alert` atomically changes one alert (null disables). The endpoints compare the stored device keys, return only alert settings, and preserve the five-alert limit. One-shot cleanup uses an alert revision so it cannot consume a concurrently rearmed alert; recurring PvP preferences remain armed. Legacy `/subscribe` remains unchanged for older clients. Deploy the compatible API before the matching frontend; no new Firebase rules.

## Manual loot restoration

ADMIN/CO_ADMIN can restore a missed official draw through POST /api/loot/admin/history/manual.
The full historical participant pool, actual UTC draw date, mode, explicit winners and items,
and an audit reason are required; the server records the actual save time and actor separately.
A restored weighted result has no fabricated DKP/probability snapshot. Normal weighted saves
still require a server-issued draw. A transaction prevents duplicate same-date lot results
or reuse of a draw ID, and official void and aggregate semantics remain unchanged.

## Private Firebase MCP
Optional outbound-only OpenAI tunnel on Render. A loopback stateless MCP server exposes only
two read-only aggregate checks for reborn-5f1dc; no arbitrary paths or public HTTP endpoints.
Enable with RESPAWN_MCP_TUNNEL_ID and RESPAWN_MCP_TUNNEL_API_KEY in Render secret storage.
The separate opt-in operator recovery uses the audited, idempotent manual loot save service.
Never store the recovery payload in Git, and clear RESPAWN_LOOT_RESTORE_ONCE after verification.

### Push one-shot cleanup transaction

After a successful send or expiry, the worker removes the matching alert in a transaction on the device subscription, preserving all other alerts and fields. A changed revision or missing subscription aborts without writing; the callback never returns None (Firebase Admin rejects that value). Disabling an alert on an already absent device returns an empty state without creating a subscription. Recurring or failed-delivery alerts are unchanged.

### DKP totals duplicate protection

Identical CP totals snapshots (case-insensitive trimmed name, numeric points and ratio) count once before summary and Pareto calculations. Different numerical values for the same CP are logged and retained for source reconciliation, rather than guessing which is correct. Frontend independently guards the roster against duplicate identities.
