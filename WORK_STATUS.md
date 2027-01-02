# Respawn — Backend work status

## CP roster header compatibility — 2027-01-02

- Topic `fix/cp-blank-activity-header` targets dev `3dd88ad87041fba56f16096f1f58def0bc35e215`; implementation commit `1c26ad84f42a95830393a1ed60a310b5c72daa63`; [PR #47](https://github.com/AntonOmelchuk/alliance-analytics/pull/47), open, not merged or deployed. The shared AllyActivity header detector accepts blank A1 only with Date, Window and Points / Activity in B–D; existing action labels stay supported. Both the roster and attendance paths benefit.
- Validation: 15 targeted pytest tests and 12 subtests passed, including five new regression tests; scoped Ruff checks/format, compileall and diff check passed. Full suite: 105 passed, 2 pre-existing pandas 3.1.2 dtype failures (dashboard and DKP); untouched dev: 100 passed, same 2 failures. Full Ruff: same 11 pre-existing findings. Read-only live CSVs with mocked CP directory links returned 12 members and four attendance periods each for FightClub and 333Naturi. The actual Firebase cp_list entry could not be read without authorization; verify both live endpoints after approved deployment. No frontend, live Firebase, spreadsheet, dependency or version changes.

## DKP duplicate CP rows — 2026-12-31

- Topic `fix/dkp-duplicate-cps` targets dev `e72a816c`. Identical CP totals snapshots (case-insensitive trimmed name, numeric points and ratio) count once before summary and Pareto calculations. Different numerical values for the same CP are logged and retained for source reconciliation, rather than guessing which is correct. Frontend independently guards the roster against duplicate identities.
- Validation: Three focused Python unittest cases passed using actual data processor and pandas with unused HTTP import stubbed; Python compile checks passed. Full backend suite and deployed endpoints not tested. No live data or version changes. Deploy compatible backend first; verify both ranking modes after preview is available. No merge or deployment requested.

## Push one-shot transaction cleanup — 2026-12-31

- Topic `fix/push-alert-cleanup-transaction` targets dev `bfb588b`. The prior worker attempted a null return from a child Firebase transaction, which the Admin SDK rejects. Use a parent subscription transaction with conditional revision comparison, preserving other fields and alerts; abort no-op callbacks without writes. Disable on a missing subscription returns an empty state. Existing delivery, schedule and recurring preferences are unchanged. No database rule change.
- Validation: 12 targeted unittest cases passed using actual fetched application source with mocked Firebase, requests, and Web Push SDK imports, including a fake rejecting null transactions; Python compile checks passed. SDK/runtime and real iOS/Android delivery not verified; wait for approved deployment before device testing. No live Firebase or notification writes.

## Current handoff — 2026-12-29: System diagnostics

- Branch `feat/system-diagnostics` from dev `81e19d93aeb2ae0776989e46da7e3c69c51977ba`. Proposed, not merged or deployed.
- Diagnostics: POST /api/system/diagnostics accepts only fixed frontend codes from stable dev/prod origins and limits reports per worker. GET /api/system/diagnostics requires a verified Discord session and current ADMIN role. Private client_activity_v1/diagnostics stores UTC daily grouped counts for seven days; one-minute best-effort flush, no writes when idle, no raw messages or identities. Before deployment, verify effective RTDB rules deny direct client access. Shared backend events are not attributed to a frontend environment.
- Validation: 18 focused pytest tests passed (including admin, origin and quotas); scoped Ruff passed. Full current-dev suite and live integration pending.


## Current handoff — 2026-12-28: temporary loot CP aliases

- [PR #38](https://github.com/AntonOmelchuk/alliance-analytics/pull/38), branch `fix/temporary-loot-cp-aliases` off dev `b4aa2cee2e60e487b91ebaf9df9f3d5c463c7c76`; implementation `1fc66aeb8b3b20188ad107a6ac71158484ca8da6`, tests `f7307b1826d8d7dfa5a31f8e03b59adb258e4683`. Open, not merged or deployed.
- Owner approved temporary weighted-loot-only alias lookup: AllyActivities `Arian` → roster `Aryan`, `Miki` → roster `MikiMik`. Exact matches win, exclusions remain enforced, ambiguous duplicate columns fail closed, roster and saved-history names are not rewritten. No new CPs, policy changes, version bump, frontend or bot changes.
- Validation: 71 pytest tests + 4 subtests on local backend snapshot refreshed with current loot files/dependencies from dev; scoped Ruff passed. Mocked preview/roll and five new regression tests. No live data writes.
- Next: after merge and backend deploy verify both CPs have weekly numeric DKP; threshold still applies. Once the spreadsheet names agree, remove the temporary alias fallback and its regression tests. If the roster name itself changes, separately review historical identity continuity before any migration; never rewrite old draws as a side effect.

## Content count badge API — 2026-12-30

[PR #41](https://github.com/AntonOmelchuk/alliance-analytics/pull/41), implementation `d8a76d4d`; paired frontend [#221](https://github.com/AntonOmelchuk/boss-schedule/pull/221). Ready for merge into dev; deployment not yet verified.

Proposed branch `feat/content-count-badges` based on dev 0cb6d652. GET `/api/epics/badge-count` returns only total farmed, updated_at, and stale from the existing EpicData DashboardCache, without forced sheet refresh or a new data source. Frontend uses a silent local baseline and a five-minute visible-tab cadence. Two focused Python tests and compile checks passed; full service integration/live deployment not tested. Deploy compatible API before matching frontend; no Firebase, bot, or sheet writes.

## Previous handoff — 2026-12-28: test weighted save false 500

- Backend #36 merged into dev at `e7ebc30402926e7b253f9f0e295d41608dac7ffe`. Owner reported saved history visible in Admin while the randomizer showed a 500. Render logs contain `ValueError: Value must not be none.`; Firebase Admin SDK rejects a None transaction result. Reproduced with SDK-compatible fake before fixing.
- [PR #37](https://github.com/AntonOmelchuk/alliance-analytics/pull/37), implementation commit `45aeb01a050815b25c9d377060423ae1b82e5f73`; branch `fix/test-loot-save-response`: after committing a test weighted draw, replace its pending payload with a small saved-ID marker, preserving newer drafts. A Firebase cleanup exception after commit is logged without changing the successful save response. Retries remain idempotent; official history and existing policy are unchanged.
- Validation: 66 pytest tests plus four subtests, changed-file Ruff, mocked Firebase, including temporary cleanup failure, absent/newer pending draft and repeated saves. No live writes or rule changes.
- Next: merge/deploy backend fix, retry saving the same existing test draw (if still displayed) or complete a new test and verify the Saved indicator and a single history entry. No frontend or bot changes are required. Live integration not verified.

## Previous handoff — 2026-12-28: loot administration

- [PR #36](https://github.com/AntonOmelchuk/alliance-analytics/pull/36) opened against dev; implementation commit `568304de09061bcf5ebaec3cf5fa89fd887e3665`. Branch `feat/loot-administration` targets dev base `c76fcec737d263f3cb4d4009529444beb0c3b40e`; backend #35 and frontend #207 are merged in dev. Runtime deployment is not verified.
- Private admin API, isolated Classic and Weighted test saves and audit-preserving official void.
- Admin filters by date, CP, type and official/test scope; separate analytics/history, test data removal, void with audit. No changes to 60/40 weights, minimum or DKP balances, no bot changes.
- Validation: 63 pytest tests plus four subtests, scoped Ruff; mocked auth, roster, Firebase, test isolation, delete/replay, weighted draft scope, void, filter and pagination. No live Firebase/Sheets writes or rule changes.
- Companion frontend: [PR #208](https://github.com/AntonOmelchuk/boss-schedule/pull/208), implementation commit 3a6125e5.
- Next: review companion PRs, verify effective private RTDB rules including test paths and inherited grants, deploy compatible backend first. Smoke test in shared dev with Test Mode on, then remove saved test draws. Do not test official mutations in shared dev.

## Previous handoff — 2026-12-28: integer loot minimum

- Branch `fix/loot-minimum-rounding` from dev `e70d5e69b32a03c6b46bfaea1a459daa5585ce3c` (merged #34). Owner confirmed standard whole-point rounding (half up), applied to both authoritative eligibility and preview/saved snapshot. Example: 149 × 25% = 37.25 → 37; 37 qualifies, 36.99 does not. Weekly raw totals and 60/40 chance weights remain unrounded.
- Companion frontend `fix/loot-weekly-summary` version 1.12.6; deploy compatible backend first. 59 tests + 4 subtests, scoped Ruff passed. No live writes or rule changes.
- Next: verify deployed preview, then admin history/analytics, isolated Test Mode and test-record removal separately.

## Previous handoff — 2026-12-28: weighted loot (merged into dev)

- [PR #34](https://github.com/AntonOmelchuk/alliance-analytics/pull/34), branch `feat/loot-weighted-policy`, integrates history [#33](https://github.com/AntonOmelchuk/alliance-analytics/pull/33) already merged into dev `e10d733f`. Companion [frontend #206](https://github.com/AntonOmelchuk/boss-schedule/pull/206). Both weighted PRs are merged into dev; deployed state not assumed.
- Confirmed policy: raw weekly CP points, highest active CP total as threshold reference (default 25%, editable 0–100%), fixed 60/40 and Tuesday 00:00 UTC to Tuesday 00:00 UTC exclusive. Preview, exact weighted roll/queue, per-author pending result, ID-only idempotent save and legacy classic history are implemented. No live data writes.
- Validation: 54 backend tests, 4 subtests, scoped Ruff; mocked Firebase/sheet data, including week boundary, threshold, stale snapshots, authorization and history. Existing unrelated full Ruff issues remain.
- Next: verify effective RTDB rules against inherited permissions; compare preview totals to actual AllyActivities read-only, confirm Render branch/config and deploy compatible backend first when authorized, check /api/ping and preview. Verify writes only against isolated data, validate frontend and alliance policy before release. No bot change required.


## Previous handoff — 2026-12-28: loot history (merged into dev)

- Merged PR [#33](https://github.com/AntonOmelchuk/alliance-analytics/pull/33) (implementation commit 427e4c5a); companion [#205](https://github.com/AntonOmelchuk/boss-schedule/pull/205) (48f73c07). Both merged into dev.
- Branch `feat/loot-history` off dev e41ee313. Adds private immutable draw snapshots and public CP aggregate stats. Auth verifies current role; no existing random/DKP logic changed.
- Frontend companion `feat/loot-history` off dev 6301b0cd. Deploy compatible backend first, after verifying effective RTDB rules deny direct client access to loot_history. No production Firebase operations or deployment performed.
- Validation: 46 backend tests (4 subtests), Ruff scoped checks. Mocked Firebase, no credential setup or network data access. Actual RTDB rules and runtime not verified.

## Shared checkpoint — 2026-12-27 (GitHub snapshot before these docs)

| Repo / branch | Head at audit | State |
| --- | --- | --- |
| Frontend main | [0cf1a079](https://github.com/AntonOmelchuk/boss-schedule/commit/0cf1a079b07f0502525ab2890769a3caff40b098) | #192 merged Dec 24 |
| Frontend dev | [7587ed88](https://github.com/AntonOmelchuk/boss-schedule/commit/7587ed8819fda723f8137707ea19f5e4a39a63e5) | #197 merged Dec 27; package version 1.12.0 |
| Backend main | [592fae54](https://github.com/AntonOmelchuk/alliance-analytics/commit/592fae546101f46a8baf5c3b6f27f93869ac34a7) | #21 merged Dec 23 |
| Backend dev | [3581ef7a](https://github.com/AntonOmelchuk/alliance-analytics/commit/3581ef7ac2a5125ebd923b334d235fcf35a73712) | #30 merged Dec 27 |
| Bot master | [f3305b7c](https://github.com/AntonOmelchuk/IronGatesManager/commit/f3305b7ce752757b3f2040f93c1656adbd2b52b2) | #16 merged Dec 27 |

GitHub compare (main...dev): frontend diverged, 16 ahead / 5 behind; backend diverged, 16 ahead / 10 behind. These are commit ancestry counts, not proof of missing features; review actual diffs and merge conflicts before a release. Do not reset or force-push either branch.

Open functional PRs at audit: [backend #31](https://github.com/AntonOmelchuk/alliance-analytics/pull/31) and [frontend #198](https://github.com/AntonOmelchuk/boss-schedule/pull/198), both target dev. No standalone open GitHub issues or bot PRs were returned. This does not mean there is no backlog; see below. Documentation PRs created after this snapshot are intentionally excluded.

## Resume sequence

1. Recheck the latest commits, open PRs, review comments and checks; the snapshot may be stale.
2. CP Comparison #197 is merged to dev, not pending implementation. Smoke test the shared dev UI against compatible API, including CP Details and member statistics; avoid production mutations.
3. System Status is separate from CP Comparison. Review backend #31 first, then frontend #198 rebased/merged with current dev if necessary. Prior owner requirements: aggregate launches, latest signed-in version and launch mode, nickname search, no visit history, guest aggregates only, and short Settings disclosure without mentioning the admin. The current feature-branch Settings copy was checked and omits that mention. Preserve private status authorization. Review transparency, data minimization, retention and abuse controls; do not expand telemetry without a new decision.
4. Verify the public Firebase read/admin-write rules for Clan PVP disabled dates, private telemetry paths and bot test requests in the actual deployed rules; repository code alone does not confirm them. Verify workers and API deployments before enabling the cancellation control. The stable dev rewrites currently point to the same Render API as production.
5. When authorized, coordinate release: compatible backend deployed first, matching bot deployed for alerts, then frontend. Verify exact hosts, /api/ping, version.json, API contracts, PWA update, Discord routing and UTC cancellations. Do not assume deployment just because a PR merged.

## Audit limits

Read GitHub repository metadata, branch lists, commit history, recent PRs, open issues, source trees, manifests, READMEs and selected source/feature-branch files; recovered prior owner decisions from earlier conversation context. This is not a line-by-line security audit. Runtime deployments, CI outcomes, Firebase Console rules and actual Discord/Google Sheets operations were not checked. Test counts below are quoted from existing PR reports, not re-run here. No app files, data, deployments or rules were changed by the documentation work.

## Backend-specific state

Merged into dev: [#23](https://github.com/AntonOmelchuk/alliance-analytics/pull/23) stable dev origin; [#24](https://github.com/AntonOmelchuk/alliance-analytics/pull/24) all eligible AllyActivities columns; [#25](https://github.com/AntonOmelchuk/alliance-analytics/pull/25) dashboard cache; [#26](https://github.com/AntonOmelchuk/alliance-analytics/pull/26) private System Status; [#27](https://github.com/AntonOmelchuk/alliance-analytics/pull/27) independent API totals; [#28](https://github.com/AntonOmelchuk/alliance-analytics/pull/28) UTC periods and date array; [#29](https://github.com/AntonOmelchuk/alliance-analytics/pull/29) disabled/weekend Clan PVP Web Push; [#30](https://github.com/AntonOmelchuk/alliance-analytics/pull/30) public aggregate CP member activity. #30 reported 41 tests and Ruff, plus real workbook read-only validation with mocked directory and matching Iron Gates aggregate comparison. Runtime deploy unverified.

Open: [#31](https://github.com/AntonOmelchuk/alliance-analytics/pull/31), feat/launch-and-member-versions @ 70e9bbd3 -> dev.
Adds POST /api/system/launch and /member-version; bounded atomic daily counters segregated by environment, separate verified latest member build per mobile/desktop class, server-resolved nickname, seven UTC calendar days, no per-account launch history. GET /api/system/status?scope=launches remains ADMIN-only; legacy optional profile reports separate. No new client Firebase permissions or secrets. Reported 43 Python tests, Ruff and diff check. Requires review and deployment before frontend #198.

## Backlog / verification
- Confirm Render actually runs a version supporting /api/cp-activity for frontend #195–197; verify /api/alliance-stats freshness and older fallback endpoints.
- Review launch aggregation bounds, rate/abuse protection, privacy, role validation, expired record pruning and old-client behavior before release. Verify private RTDB rules rather than relying on code.
- Confirm disabled date node and push deduplication with bot/frontend versions in controlled tests; real live sends not authorized during audit.
- AI screenshot DKP is a prior proposed workflow, not proven implemented. Current /api/ocr/parse-respawn is for respawn screenshots. Earlier analysis flagged that alliance DKP importer and member template may handle attendance markers differently; recheck exact target tab, dates, roster row, formulas and marker semantics with fixtures before any write. Use an authorized copy of the spreadsheet; do not expose raw member data.


## PWA alert reconciliation — 2026-12-30

[PR #40](https://github.com/AntonOmelchuk/alliance-analytics/pull/40), implementation `6ff30e70`; paired frontend [#218](https://github.com/AntonOmelchuk/boss-schedule/pull/218). Merged into dev at `f583dab0`; deployment not yet verified. Nine focused tests (five pure and four executing the worker with mocked dispatch/DB and stubbed unavailable external clients) passed; no real notifications or live data changes.

Proposed branch `fix/pwa-alert-reconciliation` based on dev 0cb6d652; paired frontend branch based on 5f11c201. Device-scoped read and atomic single-alert changes replace client-side whole-map updates for the new build; successful dispatch consumes one-shot alerts only, failed delivery stays eligible for retry in the existing send window, recurring PvP remains armed. Known expired one-shot alerts are cleaned by the worker. No change to notification schedules, RTDB rules or live data. Legacy clients remain compatible, but can still write their old whole-map state.
Validation: five pure Python unit tests and Python compile checks; integration dependencies and live delivery not yet verified. Deploy backend first, then matching PWA frontend. Verify on dedicated test devices before production rollout.

## Manual loot restoration — 2026-12-30

Draft branch feat/manual-loot-restoration from dev 3cfa765b. Adds an administrator-only
historical draw restore endpoint with audit metadata, duplicate protection and full pool
validation. History filters by the actual date for restored records. Three focused tests
passed using stubbed Firebase with mocked transactions; compile checks passed. Full runtime
and production write not tested. Pair with frontend feat/manual-loot-restoration; deploy
compatible backend first. Do not insert the missing December 29 result until the mode and
actual participating CPs are confirmed, or the original weighted pending draw is recovered.

## Private Firebase MCP — 2026-12-30
Branch feat/private-firebase-mcp, targeted at dev. Optional loopback-only read-only tools,
pinned verified outbound tunnel runtime; operator-only environment-gated manual loot recovery
uses the existing audit and duplicate protection. Local compile and three mocked tests passed.
No rules changed. Actual connector and deployment require verification; free Render may sleep.
