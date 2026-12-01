# API recipes (probed shapes)

Verified on v0.65.6 against the source (`be/…/api.clj` files) and live probes.
The `/docs/v0.65/api` reference was not checked. Send each call with
`curl -sS -H @<header-file>` (SKILL.md "Safe access") and
`-H 'content-type: application/json' --data @body.json` for a body.

Look up instance ids first: databases `GET /api/database`, collections
`GET /api/collection`, the key's user `GET /api/user/current` (`is_superuser`,
`group_ids`; native-query and collection rights come from its groups).

## Cards

**Create: `POST /api/card`.** Required: `name`, `dataset_query`, `display`,
`visualization_settings`. The schema is closed: unknown keys are stripped, not
rejected (`be/queries_rest/api/card.clj`). [V-high]

```json
{
  "name": "Echo probe",
  "collection_id": 123,
  "display": "table",
  "visualization_settings": {},
  "dataset_query": {
    "database": 2,
    "type": "native",
    "native": {
      "query": "select {{probe_text}} as echoed",
      "template-tags": {
        "probe_text": {
          "id": "<uuid>",
          "name": "probe_text",
          "display-name": "Probe text",
          "type": "text",
          "required": false
        }
      }
    }
  }
}
```

- The example is a probe card: its variable has no tag default. For a card you
  keep, give each raw variable `required: true` and a tag default
  (filters-native-sql.md).
- Field-filter tag in a legacy `dataset_query` (the body above): `{"type":"dimension","dimension":["field",123,null],"widget-type":"date/range","alias":"events.activity_at"}`.
  The MBQL 5 form of the clause puts the options first, `["field",{…},123]`,
  and belongs only in a body with `stages`: the v0.65.6 legacy normalizer throws
  "Attempted to normalize an MBQL 5 :field clause as MBQL 4" on it (source
  `legacy_mbql/schema.cljc`; the legacy form is from the Metabase docs; neither
  probed). [U-high]
- A GET returns the query as MBQL 5 (`stages[0].native`, template tags as a
  list) plus `legacy_query`. A write accepts either form.
- `PUT /api/card/:id` takes a partial body.
- Why SKILL.md section 5 step 1 asks for a dry run before a save: the save
  handler asks for result metadata, and the default driver implementation runs
  the query with `LIMIT 1` to get it (source, `card.clj` and `metadata.clj` at
  v0.65.6; not probed on BigQuery). [U-medium]
- A card created with `dashboard_id` becomes a dashboard question: Metabase
  places it on that dashboard and archives it with the dashboard. [U-high]

## Dashboards

**Create.** `POST /api/dashboard` keeps only `name`, `description`,
`parameters`, `cache_ttl`, `collection_id` and `collection_position`; it drops
`width` and `auto_apply_filters` silently. `POST /api/dashboard/save/collection/:id`
accepts `width`, `auto_apply_filters`, `tabs` and `dashcards` as well (probe:
created `full` and `false`). [V-high]

**Update: `PUT /api/dashboard/:id`.** Keys: `name`, `description`,
`parameters`, `width` (`"fixed"|"full"`), `archived`, `auto_apply_filters`,
`collection_id`, `cache_ttl`, `dashcards`, `tabs` (`be/dashboards_rest/api.clj`).

- `dashcards` is a **full replacement**: a dashcard you leave out is deleted.
  [V-high]
- On a tabbed dashboard, **always send `tabs` with `dashcards`.** Without them
  the server tries to delete every tab, returns a 500 FK error and rolls back.
  [V-high]
- A negative `id` creates a dashcard or a tab. A dashcard can name a negative tab
  id; the server remaps it (probe: tabs -1 and -2 became 8 and 9). [V-high]
- On a tabbed dashboard every dashcard needs a tab id, or the server returns 400.
  With exactly one tab, null tab ids are filled in. [U-high]
- A GET's `dashcards` and `tabs` can be sent back unchanged: read-only keys are
  stripped and no revision is written. Edit the GET result rather than build the
  list from scratch. [U-high]
- Dashcard keys: required `id`, `size_x`, `size_y`, `row`, `col`; optional
  `card_id`, `dashboard_tab_id`, `parameter_mappings`, `visualization_settings`,
  `inline_parameters`, `series: [{id}]` (combined cards).

Recipe for a layout change:

```sh
curl -sS -H @"$HDR" "$MB/api/dashboard/$D" > before.json
jq '{dashcards: [.dashcards[] | if .id == 501 then .size_x = 8 | .size_y = 4 else . end], tabs}' before.json > body.json
curl -sS -X PUT -H @"$HDR" -H 'content-type: application/json' --data @body.json "$MB/api/dashboard/$D" \
  | jq '[.dashcards[] | {id, row, col, size_x, size_y}]'
```

## Virtual cards

Heading with an inline filter (round-tripped exactly). [V-high]

```json
{
  "id": -1,
  "card_id": null,
  "dashboard_tab_id": -1,
  "row": 0,
  "col": 0,
  "size_x": 24,
  "size_y": 1,
  "visualization_settings": {
    "virtual_card": {
      "name": null,
      "display": "heading",
      "visualization_settings": {},
      "dataset_query": {},
      "archived": false
    },
    "text": "Overview",
    "dashcard.background": false
  },
  "inline_parameters": ["p_scope"],
  "parameter_mappings": []
}
```

A text card uses `"display":"text"`, puts Markdown in `text`, and takes the
`text.align_*` keys. A transparent spacer is a text card with `"text":""` and
`"dashcard.background":false`.

## Parameters

**Parameter object** (`be/parameters/schema.cljc`) [V-high]

- Required: `id`, `type`. Optional: `name`, `slug`, `sectionId`, `default`,
  `required`, `isMultiSelect`, `values_query_type` (none, list, search),
  `values_source_type`, `values_source_config`, `filteringParameters` (linked
  parents), `temporal_units`, `position`, `display-name`, `options` (for example
  `{"case-sensitive":false}`), `value`, `target`, `mappings`,
  `hasVariableTemplateTagTarget`.
- Unknown keys are stripped with HTTP 200. A bad enum value or a missing id
  returns 400.
- Types: `string/=`, `string/!=`, `string/contains`, `number/=`,
  `number/between`, `date/single`, `date/range`, `date/relative`,
  `date/month-year`, `date/quarter-year`, `date/all-options`, `temporal-unit`,
  `boolean/=`.

The exact `value_field` shape for a card source was not recorded. Read an
existing card-sourced parameter on the instance (`GET /api/dashboard/:id`,
`parameters`) and copy its shape.

**Mapping targets** (`be/lib/schema/parameter.cljc` `::target`) [V-high]

- Raw variable: `{"parameter_id":"p1","card_id":74,"target":["variable",["template-tag","scope"]]}`
- Field filter: `["dimension",["template-tag","history_date"]]`
- Query-builder field: `["dimension",["field",106,{"base-type":"type/Text"}]]`
- Text or heading card: `{"parameter_id":"p1","target":["text-tag","scope"]}`,
  with no `card_id`.

## Run queries

- One card: `POST /api/card/:id/query` with `{"ignore_cache":true}`, plus
  `parameters` with the filter values that the dry run used. For a text
  variable each is
  `{"id":"<tag id>","type":"category","target":["variable",["template-tag","<name>"]],"value":"x"}`;
  give any other tag the parameter type that matches its `widget-type`
  (filters-native-sql.md, Backend type check). The `id` must be the id of one of
  the card's parameters, which for a native variable is the template tag's `id`.
  The server drops a parameter that carries a `target` and any other `id`,
  without an error and one parameter at a time; `json_query.parameters` in the
  response lists the ones it kept (probe, v0.65.6). Always send the `target`: a
  parameter without one is kept even with a wrong `id`, and reaches no tag
  (source). Omit `parameters` only when every filter has a
  default and no dashboard default applies; keep `ignore_cache` either way.
  `ignore_cache` defaults to false, so with result caching on, a cached result
  can answer without reaching the warehouse (source, `card.clj` at v0.65.6; not
  probed). After a PUT that changed `dataset_query`, the read-back showed the
  new SQL and an empty `result_metadata`, so it shows nothing about whether
  the SQL runs. Run the card once, check that `status` is `completed` (not the
  HTTP code), that the new columns are in `data.cols`, that
  `json_query.parameters` lists every parameter you sent, and whether
  `data.rows_truncated` is set. It bills like one card load: count it against
  the byte budget. [U-medium]
- One dashcard: `POST /api/dashboard/:d/dashcard/:dc/card/:c/query` with
  `{"parameters":[{"id":"p1","type":"string/=","value":["x"],"target":["variable",["template-tag","scope"]]}]}`.
  Here `id` is the dashboard parameter's id, not the tag's: an unknown id
  returns 400 "Dashboard does not have a parameter with ID", the card's mapping
  supplies the `target`, and a parameter with no mapping for this dashcard is
  skipped without an error (source, not probed). It returns **HTTP 202**
  (streaming): check `status` and `error` in the body, not the HTTP code.
  [U-high]
- Ad hoc SQL: `POST /api/dataset` with
  `{"database":2,"type":"native","native":{"query":"…"}}`. It bypasses the cache
  and does not report warehouse bytes. [U-high]
- Compile without running: `POST /api/dataset/native` with the same body (add
  `parameters` for filter values). It returns `query` and `params`, for a
  warehouse dry run. The endpoint asks the driver to splice values inline
  (`*compile-with-inline-parameters*`) and reformats the SQL
  (`query_processor/api.clj`); each driver decides what it does with that
  request (probe, v0.65.6). On the sample database (SQLite) a field filter's
  date values stayed as `?` in `query`, with the values in `params`. On
  BigQuery the values were inlined and `params` was `[]`: a text variable
  (`'o\'x'`), a raw date variable (`date "2026-11-01"`), a date field filter
  (`timestamp "…"` bounds) and a text variable inside `[[ ]]` (clause kept).
  Not compiled: raw variables on SQLite, number and boolean variables on
  either driver, and date widget types other than `date/range`. [V-high for
  those responses: probe, and source for BigQuery (`inline-value` methods in
  its `query_processor.clj`)]

## Result cache (instance-wide)

On the free edition only the root policy exists. Details and limits are in
[cost-and-caching.md](cost-and-caching.md). Not probed live; shapes come from
`be/cache/api.clj` at v0.65.6. [U-medium]

- Read: `GET /api/cache?model=root` (superuser).
- Write: `PUT /api/cache` with
  `{"model":"root","model_id":0,"strategy":{"type":"ttl","multiplier":N,"min_duration_ms":0}}`
  (superuser). Choose `N` as in "Size the window": every query's window is `N`
  times its own average run time. Any other `model` returns a "Granular
  Caching" feature error. A `duration` or `schedule` strategy fails validation
  ("must be one of :nocache, :ttl").
- Average run time of a card, to estimate `N`: `GET /api/card/:id`, field
  `average_query_time` (ms). It is per card; the cache uses a per-query average.
- `cache_ttl` on a dashboard create or update is accepted (see Dashboards).
  Whether it changes caching on the free edition was not probed. This file does
  not document `cache_ttl` on a card.

## Revisions, archive, delete

- List: `GET /api/revision?entity=dashboard&id=N` (`entity=card` for a card).
- Revert: `POST /api/revision/revert` with
  `{"entity":"dashboard","id":N,"revision_id":R}`. Restored dashcards get **new
  ids**; tabs keep theirs. [U-high]
- Archive: `PUT /api/dashboard/:id` or `PUT /api/card/:id` with
  `{"archived":true}`. Archiving a dashboard does not archive the collection
  cards on it; dashboard questions go with it. [U-high]
- Prefer archive to delete: `{"archived":false}` undoes an archive.
