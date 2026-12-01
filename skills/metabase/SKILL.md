---
name: metabase
description: "Design, build, change and review Metabase OSS dashboards and questions through the Metabase API, within what Metabase can actually render. Use for a Metabase dashboard redesign or mock-up, adding or editing cards, filters, tabs or visualization settings, checking whether a layout or formatting idea is possible in Metabase, safe API-key access to a Metabase instance from an agent session, the cost of a dashboard load, a BigQuery quota error in Metabase, or Metabase result caching. Excludes Metabase server administration beyond the cache policy and warehouse query tuning."
metadata:
  short-description: Metabase dashboards within real rendering limits, built through the API
---

# Metabase dashboards

Design and change Metabase dashboards that Metabase can render as designed.
Metabase fixes most of its chrome: the font, the card borders, the gaps, the
brand colour and the legend. Read the constraints before you design, build
through the API, and check the render in a real browser.

`<skill-dir>` is the directory that holds this file.

## References

| File                                                              | Read it when you                                                                                                  |
| ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| [constraints.md](references/constraints.md)                       | design or critique a layout: what you can and cannot change, grid maths, card sizes, mobile, theming, common asks |
| [visualization-settings.md](references/visualization-settings.md) | pick a display type or set `visualization_settings` and number or date formatting                                 |
| [filters-native-sql.md](references/filters-native-sql.md)         | add dashboard filters to native SQL cards, linked filters, tabs, click behaviour                                  |
| [api-recipes.md](references/api-recipes.md)                       | create or change cards, dashboards, tabs, virtual cards, parameter mappings, revisions                            |
| [mockup-tokens.md](references/mockup-tokens.md)                   | draw an HTML mock-up that looks like the real render                                                              |
| [cost-and-caching.md](references/cost-and-caching.md)             | the warehouse bills by bytes or has a quota, a card fails with a quota 403, or you set the result cache           |
| [gotchas.md](references/gotchas.md)                               | debug a render that differs from the stored settings, or before you report done                                   |

**Version.** The references were verified on Metabase OSS **v0.65.6** (source tag
`v0.65.6`, docs `/docs/v0.65/` and live probes, 2026-11-27 and 2026-12-01).
Read the instance version first: `GET /api/session/properties`, field
`version.tag`. On another
version, re-verify each fact that your change depends on against the Metabase
source at that tag (`github.com/metabase/metabase/tree/<tag>`) and one probe on
the instance. Each fact carries a tag: `V` = re-checked by a second pass, `U` =
one pass only; then `high`, `medium` or `low` confidence. Treat a `U` fact as a
claim to probe before you rely on it.

Keep instance facts (URLs, collection and database ids, data defects) in the
project's own docs or memory, not in these references.

## 1. Safe access

An API key acts as its Metabase user, with no expiry. Keep it out of every tool
call, log and transcript.

1. Store the key in a password manager. Prefer a key whose Metabase group can
   write only one drafts collection and cannot administer the instance.
2. Ask the user to write the header file in a normal terminal tab, not from the
   agent session, so that the key never passes through the session. A 1Password
   desktop-app approval prompt may also not appear for a command that the agent
   session starts. Example for the user (they adjust the item path):

   ```sh
   key=$(op read 'op://<vault>/<item>/credential') && (umask 077; rm -f ~/.metabase-header; printf 'x-api-key: %s\n' "$key" > ~/.metabase-header); unset key
   ```

   The `rm -f` makes the new file private even when an older file was
   readable, and the file is written only after `op read` succeeds.

3. Never print, `cat`, `echo` or `grep` the file or the key. Check only that it
   exists with mode `0600` (`stat -f %Lp` on macOS, `stat -c %a` on Linux).
4. Send API calls with the file as the header source:

   ```sh
   curl -sS -H @"$HOME/.metabase-header" "$MB/api/user/current" | jq '{id, is_superuser, group_ids}'
   ```

   Filter each response with `jq` to the fields you need. Never pass the key in
   a URL, an argument or an environment variable that a tool call shows.

5. For browser work, run the bundled local proxy. It binds `127.0.0.1` only,
   adds the header to each request, and strips cookies, so the key never enters
   a browser tool call:

   ```sh
   python3 <skill-dir>/scripts/mb-proxy.py ~/.metabase-header 8731 https://metabase.example.com
   ```

   Start it as a background task that you can stop. Open
   `http://127.0.0.1:8731/dashboard/<id>` in the browser. The proxy refuses a
   header file that other users can read, a plain-HTTP upstream that is not on
   loopback, and (with 403) any request whose Host, Origin or Sec-Fetch-Site
   shows another site, so a web page cannot use the key. It does not
   authenticate other local clients: any process on the machine can reach the
   port, so run it only where you trust the other users. In a sandboxed agent
   runtime, allow the Metabase host for the sandbox's outbound network before
   you start the proxy (Claude Code: the Bash call's `allowed_domains`, only
   where the tool offers it, which is auto mode; otherwise use the runtime's
   host approval or allowlist; where policy locks the allowlist and refuses the
   field, use the existing allowlist without it, and report browser
   verification as blocked if the host is not approved). Without it every
   request answers `upstream error: Tunnel connection failed: 403`. This 403
   comes from the sandbox's network filter, not from the proxy's own
   cross-site check.

6. When the work is done, stop the proxy and delete the header file
   (`rm ~/.metabase-header`). Say both in the report. If a key value appeared in
   any output, tell the user at once so that they can rotate it.

## 2. Read the current state

1. Read the version (above) and the key's user: `GET /api/user/current`
   (`is_superuser`, `group_ids`). Most settings that change the look are
   admin-only or paid; see constraints.md.
2. Save the dashboard JSON to a file before any change: `GET /api/dashboard/:id`.
   This file is your rollback reference. Note `width`, `tabs`, `parameters` and
   each dashcard's `row`, `col`, `size_x`, `size_y`, `card_id` and
   `parameter_mappings`.
3. Read each card: `GET /api/card/:id` (display, `visualization_settings`,
   native SQL and template tags).
4. Read the revision list: `GET /api/revision?entity=dashboard&id=:id`. Record
   the newest revision id.
5. Look at the render in the browser through the proxy, at the viewport the
   users have. Stored settings are not proof: Metabase stores keys it ignores.
   On a warehouse that bills by bytes or has a quota, a page load runs every
   card: dry-run the cards from step 3 first and stay inside the byte budget
   (cost-and-caching.md).

## 3. Design within the constraints

1. Read constraints.md and the "Common asks" table there. For each critique
   point, mark it feasible, partial (name the closest feasible form) or
   infeasible (say why and what replaces it).
2. Lay the cards out on the 24-column grid in whole cells. Plan each card's
   size from the minimums and the Number-card size tiers. Empty rows collapse,
   so plan spacing with transparent text cards.
3. Order cards by (row, col) so that the one-column mobile stack reads well.
4. Choose display types and settings from visualization-settings.md. Pin every
   series colour and set every axis title: the defaults are a hash of the
   column name and the raw column alias.
5. Pick colours that read on the light page and the dark page; Metabase does not
   adapt custom colours to dark mode.
6. On a warehouse that bills by bytes or has a quota, plan the bytes of one full
   load (every card plus every filter-source query) and the cache window before
   you build. See cost-and-caching.md.

## 4. Mock-up before you build

When a person must approve a design first, draw a mock-up before you write to
the instance.

1. Draw it at a stated viewport and width mode (full width at 1600 px, or fixed
   width) with the grid maths and tokens in mockup-tokens.md. Draw only what
   Metabase renders: Lato, the fixed card chrome, the 6 px gaps, the legend on
   top, the table header chips.
2. Use real or realistic data in the shape that the SQL returns. Show the exact
   values Metabase would print (for example "-$1M" when a Number card compacts).
3. Label each change with the critique point that it answers. List each point
   that Metabase cannot do and the substitute you chose.
4. Give the person a link or a file path that they can open, and wait for the
   approval before you build.

## 5. Build through the API

Follow api-recipes.md for the exact shapes.

1. Build in the drafts collection first. Prefer a new dashboard (or a copy) over
   an edit of a live one. Edit a card that other dashboards use only with the
   user's approval; otherwise copy it and override settings on the dashcard. On a
   billed or quota-limited warehouse, dry-run a new or changed query before you
   save it: a save can run it, without dashboard filter values, so estimate it
   with the card's own defaults (api-recipes.md, Cards).
   Give each raw variable outside `[[ ]]` a tag default and `required: true`
   first (filters-native-sql.md, which also lists the exceptions: a Boolean
   `false` default does not work, and a variable inside `[[ ]]` takes no tag
   default). Without them, a run with no dashboard values
   fails with the missing-parameter error described there.
2. Create cards with `POST /api/card`. Create a dashboard with
   `POST /api/dashboard/save/collection/:id` when you need `width`,
   `auto_apply_filters` or tabs at creation.
3. Change dashcards with one `PUT /api/dashboard/:id` that holds the **full**
   `dashcards` list and, on a tabbed dashboard, the full `tabs` list. A dashcard
   that you leave out is deleted.
4. After each write, read the object back and compare the fields you set.
   Unknown keys are stripped without an error. After a SQL change, run the card
   once (api-recipes.md, Run queries), after any dry run that section 6 step 5
   requires.

## 6. Verify in a real browser

Use the browser tool that the runtime has, through the proxy. In a browser that
other agents share, select your page by URL immediately before each viewport
change and check `location.href` in each script.

1. Load the dashboard with the filter values the users use. Read error-level
   console messages.
2. Check each card: value, colour, format, axis titles, legend, empty and error
   states. Check the settings that gotchas.md says fail silently.
3. Check the same at a viewport of 801 px or less (one-column mobile layout) and
   in dark mode when users have it.
4. Take a screenshot as evidence. Keep the proxy URL and any account data out
   of published images.
5. On a warehouse that bills by bytes or has a quota, dry-run each card with the
   real filter values before its first live run, and stay inside the session's
   byte budget. After you set a cache policy, pick a card whose window
   (multiplier × its average run time) is well over 20 seconds and whose result
   is under 2000 KB. Load the dashboard, wait 20 seconds and load it again within
   90% of that window: the second load must add no query for that card to the
   warehouse job history. Other cards can legitimately query again (short window,
   oversized result, window nearly over). If the chosen card still queries,
   check `min_duration_ms` and the filter values, then read cost-and-caching.md
   before you change the policy.

## 7. Revert and clean up

- Revert a dashboard: `POST /api/revision/revert` with the revision id from section 2, step 4. Restored dashcards get new ids. A card edit has its own revisions
  (`entity=card`).
- Archive probe cards and probe dashboards you created (`PUT … {"archived":true}`).
  Archiving a dashboard does not archive the collection cards on it.
- List in the report each object you created, changed or archived, by id.
- Stop the proxy and delete the header file (section 1, step 6).
