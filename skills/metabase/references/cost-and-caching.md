# Cost and caching

Read this when the warehouse bills by bytes scanned or enforces a daily quota,
when a dashboard load must stay inside a byte budget, or when you set Metabase's
result cache. Checked against the v0.65.6 source and Google's BigQuery docs on
2026-11-27 and 2026-12-01. Tags are as in SKILL.md. Keep instance facts
(project names, ids, measured bytes of one dashboard) in the project's own
docs, not here.

## What one dashboard load costs

- A load runs every card query. A card-backed filter list can run a
  filter-source query too. Whether that happens on page load or when the widget
  opens was not probed, so count it in the estimate. Each distinct filter value
  is a new query. [U-high for cards, U-low for filter sources]
- A filter cuts the scan only when the warehouse can prune on it (a partition or
  cluster column). A view that deduplicates or picks the latest row across all
  rows scans every partition. Measured once: a one-day filter and the
  all-history query dry-ran to the same bytes. [U-high]
- Dry-run each card with the real filter values before its first live run. Add
  the card and filter-source estimates for one load. Set a byte budget for the
  session. Size it from the daily quota that remains for the project, not from
  the full quota: other users, scheduled checks and agent sessions draw on the
  same quota. When the per-user limit has less left, size it from that
  allowance. Count every live run and dashboard load against the budget,
  including a reviewer's loads, and stop before a load would exceed it. A page
  load runs the cards, so the budget also applies to looking at a dashboard.
  [U-high]
- Native SQL with `{{tags}}` does not run as stored. `POST /api/dataset/native`
  with the card's query and parameters returns `query` and `params` and does not
  run it. On BigQuery the values came back inlined in `query` and `params` was
  `[]`, so the dry run needs only `query` (probed: a text variable, a raw date
  variable, a date field filter and a text variable inside `[[ ]]`; number and
  boolean variables and other date widget types were not compiled). On the
  sample database (SQLite) a field filter's date values stayed as `?`, with the
  values in `params`; raw variables there were not compiled. When `query` holds
  `?`, the dry run needs the `params` values too. Dry-run with
  `bq query --dry_run --nouse_legacy_sql`: the compiled query is GoogleSQL, and
  the `bq` tool runs legacy SQL unless told otherwise or configured.
  `POST /api/dataset` runs the query and does not report bytes. [V-high for
  both responses: probe, and source for BigQuery; U-medium for the legacy
  default: Google's `bq` reference; U-high for the rest:
  `query_processor/api.clj`]
- A dry run is not a ceiling. Google says it reports 0 bytes for tables under
  row-level security and can report a lower bound of 0 for federated queries.
  BigQuery also bills at least 10 MB for each table a query references. Treat 0
  or a lower bound as unknown, not as safe. [U-high; the 10 MB minimum is
  U-medium]
- BigQuery on-demand list price when checked: 6.25 USD per TiB after the first
  1 TiB each month, per billing account. The EU rate was not confirmed. A 2 GiB
  load costs about 0.012 USD at that price (bytes ÷ 2^40 × 6.25). The daily
  quota, not the money, is often the limit that people hit first. [U-medium]
- Metabase also queries the warehouse on its own. Schema sync, fingerprinting and
  field-value scans (`SELECT DISTINCT`) follow each database's schedule. A
  dashboard with auto-refresh reruns its cards every interval in every open tab.
  Subscriptions and alerts run their cards on a schedule. Check these first when
  spend has no other explanation. Not probed. [U-medium]

## When the quota blocks queries

- Symptom in the Metabase UI: `403 Forbidden` on
  `GET .../bigquery/v2/projects/<project>/queries/<job>?...&maxResults=0`, with
  `reason: quotaExceeded` and "Custom quota exceeded ... QueryUsagePerDay". This
  is a Google Cloud cost control. It is not a Metabase limit. [U-high]
- Google enforces the quota up front: it refuses a query whose estimated scan
  exceeds the remaining quota ("you can't run an 11 TB query if you have a 10 TB
  quota"), and once the quota is used up it refuses every query in the project.
  Google's example implies that a smaller query can still run while quota
  remains; its page does not say so. Before you call the failure a
  connection-wide outage, check the remaining usage and each card's dry-run
  estimate: the cards whose estimate exceeds what remains fail first. A card
  that Metabase serves from a fresh cache entry still renders.
  [V-high for the up-front refusal and the full block; U-medium for the
  smaller-query inference]
- Two limits exist: the project-wide `QueryUsagePerDay` and the per-user
  `QueryUsagePerUserPerDay`. The error names the one that tripped. The project
  limit counts every on-demand query that the project pays for: dashboards,
  scheduled checks, agents and people. The per-user limit counts one user's
  queries. [V-high: Google's custom-quota error page]
- The quota day resets at midnight Pacific Time (08:00 UTC in winter, 07:00 UTC
  in summer). Google's custom-quota page states this. [V-high]
- Find the spender after the reset: sum `total_bytes_billed` by `user_email` in
  `INFORMATION_SCHEMA.JOBS_BY_PROJECT`, for the region and the Pacific quota
  day, with `statement_type != 'SCRIPT'`. A script parent row repeats the
  billing of its child jobs. Not run here. [U-medium]
- Check whether the quota is managed as code before you change it. A console
  edit drifts from the declared value. Raising the quota is a spending decision:
  ask the person who owns the budget.
- BigQuery's own result cache does not rescue a dashboard. It is skipped when a
  referenced table recently received streaming inserts, when the SQL uses a
  non-deterministic function such as `CURRENT_DATE`, and when the query text
  changes. A hit is not charged. Google says hits stay subject to quota policies
  and does not say whether they count toward a daily bytes quota. [U-high]

## Metabase result cache on the free edition (v0.65.6)

- The free edition accepts one instance-wide policy: `nocache` or Adaptive
  (`ttl`). A policy on a database, dashboard or question, and the fixed-duration
  and schedule policies, need the `cache-granular-controls` premium feature.
  Automatic cache refresh (pre-warming) needs a separate feature,
  `cache-preemptive`. It is not dashboard auto-refresh. The API answers a
  non-root model with a "Granular Caching" feature error, and a `duration` or
  `schedule` strategy with a validation error ("must be one of :nocache, :ttl").
  [V-high: `cache/api.clj`, `premium_features/settings.clj` and the v0.65
  caching docs agree]
- Adaptive keeps a result for `multiplier × average execution time`. Metabase
  stores the average per query hash, so each filter-value combination has its
  own. A hash that never ran has an average of 0: its first run is a miss, and
  a later load can hit. Metabase writes timing rows in batches every 20 seconds,
  and cache hits do not change the stored average. [U-high: `enrich-strategy` in
  `query_processor/card.clj`, `process_userland_query.clj`]
- One multiplier covers every query on every database, so each query's window is
  the multiplier times its own average. A 1 s query caches for a sixtieth of the
  time of a 60 s query. [U-high]
- `min_duration_ms`: Metabase stores a result only when the query took longer
  than this. Set 0 for warehouse queries that finish in seconds. The UI default
  was not probed. [U-high]
- Read the policy with `GET /api/cache?model=root`. Write it with
  `PUT /api/cache` and
  `{"model":"root","model_id":0,"strategy":{"type":"ttl","multiplier":N,"min_duration_ms":0}}`.
  Both need a superuser. `multiplier` is a positive integer with no upper bound
  in the schema. Not probed live. [U-medium]
- The cache key is the query hash, so each filter combination is its own entry.
  [U-medium]
- Metabase caches a query only when it carries a cache strategy, which card
  queries get. The filter-value query for a card-backed filter builds none, so it
  can still reach the warehouse when every card hits the cache. [U-medium: read
  in `custom_values.clj` and `middleware/cache.clj`, not run]
- A result over `query-caching-max-kb` (default 2000) is not stored. Entries
  older than `query-caching-max-ttl` (default 35 days) are purged. Entries live
  in the application database. [U-high]
- A request inside the last 10% of an entry's window refreshes it while other
  requests still get the old entry. Nothing refreshes without a viewer, and the
  free edition has no pre-warm. [U-high]
- Not probed: whether `cache_ttl` on a dashboard changes caching on the free
  edition.

## Size the window

- Worst case a day = (floor(open hours ÷ (0.9 × window hours)) + 1) × bytes per
  full load, for each default filter set. The 0.9 is the early refresh in the
  last 10% of the window. Take the open hours as the time from the first load
  of the day to the last, gaps between visits included, and count every hour
  that a tab stays open with auto-refresh: a wall screen is 24 hours. Adding up
  only the hours when people look undercounts, because an entry ages while the
  dashboard is closed: with a 1-hour window, four 10-minute visits more than an
  hour apart run the query four times, and the sum of the visits predicts one.
  A new filter value adds one uncached load. Add the filter-source queries on
  top, because the cache does not cover them.
- Example: four dashboards dry-run to 6.1 GiB for one pass, open for 10 hours. A
  1-hour window allows 12 × 6.1 = 73 GiB, over a 50 GiB quota. A 4-hour window
  allows 3 × 6.1 = 18 GiB. This is a forecast, not a ceiling.
- The multiplier sets a different window for each query (multiplier × its own
  average run time). Choose it for the card that scans the most bytes, then
  compute the window of every other card and check the shortest and the longest.
  Example: the big card averages 3 s and the target is 4 h, so 4 h ÷ 3 s = 4800.
  A 1 s card then caches for 80 minutes and a 60 s card for 80 hours.
- Read an average from `GET /api/card/:id`, field `average_query_time` (ms). It
  is per card across all filter values, and the window uses the per-query
  average, so treat it as an estimate. [U-medium]
- Choose the window from how stale the page may be, then check the arithmetic
  against the quota. Caching limits repeat loads. It does not limit exploration.
- After the change, test one card whose window (multiplier × its average run
  time) is well over 20 seconds and whose result is under `query-caching-max-kb`.
  Load the dashboard, wait at least 20 seconds, and load it again before 90% of
  that window has passed. The second load must add no query for that card in the
  warehouse job history. A card with a shorter window, an oversized result, or a
  load in the last 10% of the window legitimately queries again, and
  filter-source queries can still appear. Not probed here. [U-high: `cache.clj`
  recomputes expired entries and refuses oversized results]

## Apply the policy

- The root policy changes every database and dashboard on the instance. A
  request about one dashboard does not authorize it: get the instance owner's
  approval first.
- Setting the policy needs a superuser. The drafts-only key that SKILL.md
  recommends cannot do it. Prefer a human admin in the UI to an admin key in
  the agent session. The page is Admin > Performance > Database caching
  (`/admin/performance/databases`). Its fields are "Cache invalidation policy"
  (Adaptive), "Minimum query duration" in seconds (the API's `min_duration_ms`
  is in milliseconds) and "Multiplier" in times. [U-high: read in the UI on
  v0.65.6, 2026-12-03]
- If an agent drives the admin UI in the user's own browser, re-read the window
  title and the address bar's origin and path right before each action. The
  active tab can change between two snapshots. A changed title or URL means
  someone is using the window or a different instance is open: stop and hand
  over the values.
- The policy lives in Metabase's database, not in git. Record the values and
  the reason in the project's docs.
