# Gotchas

Verified on v0.65.6 unless marked. Each item names the fix.

1. **Heading cards through the API** render as bordered boxes without
   `"dashcard.background":false`. [V-high]
2. **Empty rows collapse.** Use transparent text spacers for whitespace. [V-high]
3. **`PUT /api/dashboard/:id` replaces `dashcards`.** A dashcard you leave out
   is deleted; leaving out `tabs` on a tabbed dashboard returns a 500. Start from
   the GET result. [V-high]
4. **`POST /api/dashboard` ignores `width` and `auto_apply_filters`.** Use a
   PUT or `POST /api/dashboard/save/collection/:id`. [V-high]
5. **Stored keys are not proof.** Undefined keys are stored and ignored; check
   the render. [V-high]
6. **`series_settings` keys are exact and case-sensitive** for one card without
   a breakout. A wrong key is ignored silently. [V-high]
7. **Native aliases show as raw snake_case** in axis titles and legends. Set
   the titles. [V-high]
8. **Small numbers need `decimals`:** |x| < 1 gets 2 significant digits when it
   is unset. [V-high]
9. **Trend card display:** "vs. " plus the label, the base value in parentheses
   (not the delta), ∞% at a zero base. [V-high]
10. **Trend periods on native SQL** need regular row spacing on a standard unit
    and exactly one datetime column; use `anotherColumn`. [V-high]
11. **Pivot does not work on native SQL with parameters.** [V-high]
12. **Pie drops negative slices.** [V-high]
13. **Row charts collapse overflow** into "Other (N)" by card height. [V-high]
14. **Raw-variable filters show an input box** unless `values_query_type:"list"`
    is set. [V-high]
15. **Relative date presets need `widget-type: date/all-options`** on a field
    filter tag. [V-high]
16. **A shared URL with one filter resets the other filters** to their defaults.
    [V-high]
17. **A raw `{{var}}` outside `[[ ]]` is required**, whatever `required:false`
    says, unless its tag has a default and either the request does not list it
    or the tag says `required: true` (filters-native-sql.md). [V-high]
18. **Row height depends on scroll state** (57 or 58 px at 1600 px) and is fixed
    at render time; reload after a viewport change. [V-high]
19. **Dashcard query endpoints return HTTP 202** even when the query fails;
    read `status` and `error` in the body. [U-high]
20. **`scalar.prefix:"$"` renders "$-1,234.5".** Use currency formatting. [U-medium]
21. **`dashcard.background:false` on chart cards is API-only and undocumented.**
    Borders return in edit mode. Not verified: whether a UI edit keeps it, and
    whether a UI edit keeps API hex series colours. [V-high for the behaviour]
22. **A shared browser causes cross-tab mistakes.** Select your page by URL
    immediately before each viewport emulation, and check `location.href` in
    each script. Several agents once changed another agent's tab. A user's own
    browser window also changes its active tab between two snapshots (seen once
    through an accessibility-driven browser tool: the title switched from
    Metabase to another page). Re-read the title and the address bar's URL
    before each action and stop when either changes.
23. **Docs and Metabase's own references are wrong in places** (v0.65):
    - The `theme` URL option in `docs/dashboards/introduction.md` is ignored in
      the app; it works only in public links and static embeds.
    - Metabase's bundled `native-parameters` agent skill says "never alias the
      filtered table", but `alias` works.
    - Its bundled `visualization-settings/references/settings.md` is partly wrong
      on `date_style`.
    - The v0.65.6 `filters.md` lacks the "remembers last values" text that
      master has; the behaviour exists.
24. **A BigQuery "403 ... Custom quota exceeded ... QueryUsagePerDay" in a
    card** is a Google Cloud cost control, not a Metabase limit. It is the
    project-wide quota. Google refuses a query up front when its estimated scan
    exceeds the remaining quota, and refuses every query once the quota is used
    up (reset at midnight Pacific). Check the remaining usage and each card's
    dry-run estimate before you call it an outage. A card served from the
    Metabase cache still renders. Dry-run before live runs; see
    cost-and-caching.md. [U-high for the error; V-high for the up-front refusal
    and the reset time]
25. **The free edition caches only with one instance-wide policy** (`nocache` or
    Adaptive). Per-dashboard, fixed-duration and scheduled caching are paid.
    Adaptive stores a result only when the query ran longer than
    `min_duration_ms`, so use 0 for warehouse queries that finish in seconds.
    Each query's window is the multiplier × its own average run time, so one
    multiplier gives different windows. [V-high for the policy levels; U-high
    for the rest]
26. **`POST /api/card/:id/query` drops a parameter whose `id` is not the
    template tag's `id`, without an error.** The card then runs as if the
    variable was not listed (the tag default, or the 400), and
    `json_query.parameters` in the response is `null` when it dropped the only
    one. The server drops each parameter on its own, so check that every
    parameter you sent appears in that field. Use the tag's `id` (the UUID in
    `template-tags.<name>.id`) and always send the `target`: a parameter with no
    `target` is kept even with a wrong `id`, and reaches no tag. The dashcard
    endpoint uses the dashboard parameter's id instead (api-recipes.md).
    [V-high for the drop; U-high for the rest: `query_processor/card.clj`]
27. **Not probed:** crossfilter sources on native line and bar charts; Number
    card sizes on fixed-width dashboards (derived only); the row cap and tag
    defaults on dashcard runs (source only); the 2000-row limit setting itself
    (admin-only to read; its effect was probed at 2000); the compile output
    for raw variables on SQLite, for number and boolean variables, for date
    widget types other than `date/range`, and for a date field filter under a
    report timezone other than UTC; `cache_ttl` on a dashboard (free edition);
    whether a card-backed filter loads its values on page load or when the
    widget opens; the Admin > Performance labels and the default
    `min_duration_ms`.
