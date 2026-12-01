# Filters with native SQL, tabs and click behaviour

Verified on v0.65.6. Tags and source shorthand as in constraints.md.

## Template tag types

- `snippet card dimension number text date boolean temporal-unit table`
  (`be/lib/schema/template_tag.cljc`). [V-high]
- A raw variable (`text`, `number`, `date`, `boolean`) splices a value: write
  `WHERE x = {{v}}`.
- A field filter (`dimension`) is written bare: `WHERE {{f}}`. It needs
  `dimension` (a field id) and `widget-type`. `alias` is optional and works on a
  CTE column (probe: `"alias":"events.activity_at"`). Field ids exist only for
  synced tables and views: read them from `GET /api/table/:id/query_metadata`.
  [V-high]

## Which dashboard filter maps to which tag

Source: `metabase-lib/v1/parameters/utils/filters.ts` `tagFilterForParameter`. [V-high]

| Dashboard filter                                             | Raw tag         | Field filter                |
| ------------------------------------------------------------ | --------------- | --------------------------- |
| Text or category, `=`                                        | `text`          | a column of a matching type |
| `!=`, contains, starts-with                                  | not mappable    | yes                         |
| Number `=`                                                   | `number`        | yes (not PK or FK columns)  |
| Number between                                               | not mappable    | yes                         |
| Date: Single Date                                            | `date`          | yes                         |
| Date: Range, Relative, Month-Year, Quarter-Year, All Options | not mappable    | yes, on a temporal column   |
| Boolean                                                      | `boolean`       | —                           |
| Time grouping                                                | `temporal-unit` | —                           |

**Backend type check** (`be/lib/schema/parameter.cljc` `:allowed-for`;
`be/query_processor/card.clj`) [V-high]

- The backend checks the value type against the tag's `widget-type`. A tag with
  `widget-type date/range` rejects `date/relative` ("Invalid parameter value type
  :date/relative … widget type :date/range").
- `date/all-options` accepts range, relative, month-year, quarter-year and single.
  **For presets such as "Previous 7 days", give the tag `widget-type:
date/all-options` and use an All Options dashboard filter.**
- **A relative date leaves out the current unit unless its value ends in `~`.**
  `past7days` is the shortcut "Previous 7 days": the 7 days before today,
  without today. `past7days~` includes today, so it spans 8 calendar days;
  Metabase labels it "Previous 7 days or today". The shortcut list offers only
  the form without `~` (`DateShortcutPicker/constants.ts`). Set "include
  today" in the relative picker, or write the `~` form in the parameter
  default. Sources: `querying/parameters/utils/parsing.ts` (`~` means
  `includeCurrent`) and `src/metabase/lib/temporal_bucket.cljc`
  (`describe-temporal-interval` labels). [V-high, source @v0.65.6]
- On a live dashboard, default to `pastNdays~`. With `pastNdays`, every card
  drops today's rows, and a mock-up built from data that includes today shows
  numbers the real cards will not show.
- A raw `text` tag accepts only `string/=`, `text` and `category`. Through the
  dashcard query endpoint the value is also checked against the dashboard
  parameter's type (probe).
- A date field filter expands to `col >= <start> AND col < <end>`. The range
  includes its end date: the upper bound is exclusive and is the next midnight
  in the report timezone (probe, UTC). On BigQuery the range
  `2026-11-01~2026-11-03` on a column that Metabase types
  `type/DateTimeWithLocalTZ` (a BigQuery TIMESTAMP; a DATETIME column is
  `type/DateTime`) compiled to a lower bound
  `timestamp "2026-11-01 00:00:00 UTC"` and an upper bound
  `timestamp "2026-11-04 00:00:00 UTC"`. On SQLite the bounds stayed as `?`.
  Both probes ran with report timezone UTC. [V-high for the UTC output;
  U-medium for another report timezone: not probed]
- On BigQuery a raw `date` variable compiles to a DATE literal,
  `date "2026-11-01"` (probe, v0.65.6). BigQuery has no implicit conversion
  from DATE to TIMESTAMP (Google's conversion rules), so comparing the variable
  with a TIMESTAMP column should be rejected. Convert it: `TIMESTAMP({{since}})`
  gives midnight UTC and `TIMESTAMP({{since}}, 'Europe/Berlin')` gives midnight
  in the named zone. If the instance's report timezone is not UTC, compile the
  query and compare this cutoff with the field filter's bounds before you rely
  on them to match. A DATETIME column should accept the DATE literal as it is,
  because DATE coerces to DATETIME. [V-high for the literal: probe, and source
  (`inline-value` for `LocalDate`); U-medium for the rejection and for DATETIME:
  the query was not run, and Google's page does not state the error; U-high for
  `TIMESTAMP()`: Google's timestamp functions page]

## Optional clauses and defaults

- `[[ … ]]` drops the clause when its tag has no value: write
  `WHERE TRUE [[AND …]]`.
- `[[{{tag}} --]] default_expr` gives a default on BigQuery. [U-high]
- A raw `{{var}}` outside `[[ ]]` with no value and no tag default returns 400
  "missing required parameters", even when the tag says `required:false`. The
  server does not apply the dashboard default; the frontend sends it (probe).
  [V-high]
- **Give each raw variable outside `[[ ]]` its own `default` in its tag, and set
  `required: true`.** The server uses the tag default when a request does not
  list the variable (on `POST /api/card/:id/query` a parameter counts as listed
  only with the tag's `id`; gotchas.md item 26). A request that lists the
  variable with no value counts as sent: with `required: true` the server uses
  the tag default; with `required: false` the variable has no value and the run
  fails with the 400 above. With `required: true`, a cleared filter returns the
  default window, not all rows, so keep the default narrow. With no tag
  default, `required: true` fails with "You'll need to pick a value for '<tag>'
  before this query can run." The echo example in api-recipes.md has no tag
  default, so the probe above does not show these cases. A probe on v0.65.6
  (sample database, 2026-12-01) matched all of this. On `POST /api/dataset` and
  `POST /api/card/:id/query`: with a tag default, each of `required` true and
  false, not listed, listed with no `value` and listed with `value: null`.
  Without a tag default, on `POST /api/dataset`: each of `required` true and
  false, not listed; on the card endpoint: `required: false`, not listed and
  listed with no `value`. Source: `query_processor/parameters/values.clj`,
  `param-value-for-raw-value-tag`, and `driver/sql/parameters/substitute.clj`.
  [V-high]
- **Two exceptions to the tag default.** A Boolean tag with `default: false`
  has no usable default: the server tests the default for truthiness and skips
  `false`, so send an explicit `false`. A variable inside `[[ ]]`, including the
  `[[{{tag}} --]] default_expr` pattern above, gets no tag default (do not add
  one): with one, the clause always stays and replaces the SQL-side default. The
  probe matched both: a Boolean `default: false` with `required: true` failed
  with the "pick a value" error until `[false]` was sent, and `default: true`
  worked; inside `[[ ]]` a tag default put the clause in, and without one the
  clause dropped. [V-high]
- A field filter with `required: false` and no parameter and no tag default
  compiles to `1 = 1`. Listed with `value: null`, it also compiles to `1 = 1`,
  even when its tag has a default. With a tag default and no parameter listed,
  the default applies. [V-high: compile probe, v0.65.6]
- A field filter with `required: true` uses the tag default when it is not
  listed or is listed with `value: null`, and fails with the "pick a value"
  error when it has no tag default. [U-high: `values.clj`, not probed]

## Dropdown value sources

- `values_source_type`: `null` (connected field), `"static-list"` or `"card"`.
  `values_source_config`: `{values:[…]}` (items can be `[value, label]` pairs)
  or `{card_id, value_field, label_field}`.
- Custom sources work for string, location, category, number and id filters,
  not date or boolean (`parameter-source.ts`). [V-high]
- **A filter wired to a raw variable defaults to `values_query_type:"none"`, a
  plain input box, whatever its source.** Set `values_query_type:"list"` to get a
  dropdown. [V-high]

## Linked filters

- The child must be a string, category, id or location filter, wired to a
  **field filter**. It cannot have a static-list or card source and cannot be an
  input box.
- Links follow table metadata only (same table or a foreign key), never joins in
  SQL. The parent can be any type.
- Sources: `constants.ts`; `ParameterLinkedFilters.tsx`; docs
  `dashboards/linked-filters`. [V-high]

## Tabs and filter placement

- A header filter can map to cards on any tab. In view mode it shows only on
  tabs where a card maps it; a filter that maps to no card is hidden everywhere.
  This gives per-tab filter bars with no extra work.
- An inline filter in a heading card maps only to cards on its own tab. A
  question-card filter maps only to its own card.
- When every filter is inline, the header filter bar disappears.
- Sources: `fe/embedding/lib/tab-parameters.tsx` `getTabHiddenParameterSlugs`;
  `fe/dashboard/context/context.tsx`; `fe/parameters/utils/mapping-options.ts`;
  docs `dashboards/filters`. [V-high]

## Applying and remembering values

- `auto_apply_filters:false` shows an Apply button. [U-high]
- Each user's last-used values are restored on load
  (`dashboards-save-last-used-parameters`, default true).
- **When the URL carries any filter parameter, each filter missing from the URL
  falls back to its default, not to its last-used value.** A shared link with
  one filter resets the others (`parameter-parsing.ts`). "Reset all filters"
  exists. [V-high]

## Filter values in text and heading cards

- Text, heading, link and iframe cards take filter values through `{{tag}}` with
  a mapping target `["text-tag","tag"]`. Without the mapping the literal
  `{{tag}}` shows.
- Substituted values are Markdown-escaped. Wrap text in `[[…]]` to make it
  optional (`parameter-substitution.ts` `fillParametersInText`; probe). [V-high]

## Click behaviour

- **Native cards offer three options:** "Do nothing", "Go to a custom
  destination" and "Update a dashboard filter" (crossfilter). They have no
  drill-through menu (`ClickBehaviorSidebar/utils.ts`; `fe/dashboard/utils.ts`
  `hasActionsMenu`). [V-high]
- Custom destination: `{type:"link", linkType:"dashboard", tabId?}`,
  `"question"` (values go to its template tags) or `"url"` with `linkTemplate`
  (`{{column}}` and filter values). `linkTextTemplate` replaces the cell text
  (`metabase-types/api/click-behavior.ts`). [V-high]
- Per-column behaviour applies to `table` cards. Crossfilter is off when the
  dashboard has no parameters. [V-high]
- A saved native question opened outside a dashboard supports only Filter by
  this value, Distribution and Sort; See these records, Break out and Zoom do not
  work (docs `drill-through.md`). [U-high]
- Not probed: which result columns a native line or bar chart offers as
  crossfilter sources.
