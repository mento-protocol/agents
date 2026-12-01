# Visualization settings and formatting

Verified on v0.65.6. Tags and source shorthand as in constraints.md; `viz/` =
`fe/visualizations/visualizations/`.

**Rule 0: only defined keys take effect.** The API stores any key, but the
renderer reads only keys that have a definition. Stored and ignored, for
example: `negativeInParentheses`, `compact` (in `column_settings`),
`markdown_template`, `date_format`. Check the render, not the
stored JSON (`vc/lib/settings.ts`, `nested.ts`; probe). [V-high]

## Display types

- Saveable: `table, bar, line, pie, scalar, row, area, combo, pivot,
  smartscalar, gauge, progress, funnel, object, map, scatter, boxplot,
  waterfall, sankey, treemap, list`. Virtual (dashcard only): `text, heading,
  link, action, iframe, placeholder` (`metabase-types/api/visualization.ts`).
  [V-high]
- `list` is hidden from the picker. [U-high]
- Every display works on native SQL **except pivot**: `viz/PivotTable/utils.ts`
  `checkRenderable` throws when a column source is native. A query-builder
  question on top of saved SQL works only when the SQL has no parameters. [V-high]
- Native results are capped at 2000 rows by default when a card, a dashcard or
  an ad hoc query runs. The cap is the unaggregated-query limit
  (`be/query_processor/middleware/constraints.clj`, `be/lib/limit.cljc`
  `max-rows-limit`); an admin can change it. Metabase adds no `LIMIT` to native
  SQL and keeps the first rows up to the cap
  (`be/query_processor/middleware/limit.clj`). A probe on v0.65.6 (sample
  database, 2026-12-01) matched this: a 5000-row query returned 2000 rows
  through `POST /api/dataset` and `POST /api/card/:id/query`, the compiled SQL
  had no `LIMIT`, and the last row kept was row 2000 of an ascending series. CSV
  exports (`POST /api/dataset/csv`, `POST /api/card/:id/query/csv`) returned all
  5000 rows, so the cap does not apply to them; their own limit was not
  checked. [V-high for card and ad hoc runs and for exports; U-high for
  dashcards, which only the source covers]
- Because Metabase adds no `LIMIT`, the cap does not limit the warehouse scan.
  [U-medium; not probed on BigQuery]
- A series sorted oldest first loses its newest points once it passes 2000
  rows. The run response sets `data.rows_truncated` to the cap (2000 in the
  probe) when the result reaches the cap, also for a query that returned exactly
  2000 rows and lost nothing
  (`be/query_processor/middleware/add_rows_truncated.clj`); below the cap the
  key is absent, and a `jq` read prints `null`. Count every row, not only the
  time buckets: one row per bucket for each series or category multiplies the
  total. Bucket the series in SQL so that the total stays under 2000 rows. For a
  balance or a cumulative total, keep the
  last row in each bucket; an average of a cumulative total is wrong.

## Number: `scalar`

- Keys: `scalar.field`, `scalar.segments: [{min, max, color, label}]`,
  `column_settings`. Segments colour the number text; open bounds are allowed
  (for example red below 0, green at or above 0). The card shows `rows[0]`.
- A value wider than the card compacts (for example "-$1M"); the full value is
  in the tooltip (`fe/visualizations/lib/scalar_utils.tsx` `compactifyValue`).
  [V-high]
- Do not use `scalar.prefix:"$"`: it renders "$-1,234.5". Use
  `number_style:"currency"` (probe). [U-medium]
- The value font size comes only from the card size tier (mockup-tokens.md).
  [V-medium]

## Trend: `smartscalar`

- Keys: `scalar.field`, `scalar.comparisons` (at most 3),
  `scalar.switch_positive_negative`, `scalar.compact_primary_number`,
  `scalar.show_comparison_value` (`viz/SmartScalar/definition.ts`). [V-high]
- Comparison shapes: `{id, type:"previousPeriod"}`,
  `{id, type:"periodsAgo", value:n}`, `{id, type:"previousValue"}`,
  `{id, type:"anotherColumn", column, label}` (label must not be empty),
  `{id, type:"staticNumber", value, label}`.
- The result needs exactly one date column, or the card throws "Group only by a
  time field…". It shows the latest non-empty row, with its date as a subtitle.
  [V-high]
- `previousPeriod` and `periodsAgo` need a backend insight unit. For native SQL
  the unit is inferred only from the spacing of the last two rows, within ±10%
  of a minute, hour, day, week, month, quarter or year. Irregular rows give no
  unit; two datetime columns give no insights
  (`be/analyze/fingerprint/insights.clj`). [V-high]
- **Prefer `anotherColumn` on native SQL:** return the current and the earlier
  value in one row with a date, for any window (`SmartScalar/compute.ts`). [V-high]
- Display limits: the label is prefixed with "vs. " (label it "24h ago"). The
  value in parentheses is the **base value**, not the delta; no setting shows the
  absolute delta. The percentage is `(curr−base)/|base|`: right sign, but huge or
  "∞%" near or at a zero base. [V-high]
- Custom colours never apply; only `scalar.switch_positive_negative` swaps the
  up and down colours. [V-high]

## Line, area, bar, combo

- Data: `graph.dimensions` (x plus an optional breakout) and `graph.metrics`.
  Several metrics or a breakout, not both. At most 100 series
  (`vc/lib/settings/graph.ts`; `vc/lib/utils.ts` `MAX_SERIES`). [V-high]
- Per series, `series_settings.<key>` takes `title`, `color`,
  `display` (line, area, bar), `axis` (null, left, right), `line.style` (solid,
  dashed, dotted), `line.size` (S, M, L), `line.interpolate` (linear, cardinal,
  step-after), `line.marker_enabled`, `line.missing` (zero, none, interpolate),
  `show_series_values`, `show_series_trendline`. [V-high]
  - `<key>` depends on the series (`vc/echarts/cartesian/model/series.ts`
    `getSeriesVizSettingsKey`; probe). A wrong key is ignored silently.
    - The only or first card, no breakout: the **exact column name**, case
      included.
    - An added card (combined on one dashcard) with one metric and no breakout:
      the card name.
    - An added card with several metrics: `"Card name: display_name"`.
    - With a breakout: the formatted breakout value, prefixed with
      `"Card name: "` when cards are combined.
- One `line` card can mix line, area and bar series through `display`. [U-high]
- Goal line: `graph.show_goal`, `graph.goal_value`, `graph.goal_label` (probe:
  a dotted line at 0 labelled "Break-even"). The line is drawn dashed with dash
  pattern [3, 4], which reads as dotted at 1 px (mock-up builder, v0.65.6
  source). [U-high]
- Axes: `graph.x_axis.scale`; `graph.x_axis.axis_enabled` (true, false,
  "compact", "rotate-45", "rotate-90"); `graph.x_axis.labels_enabled`;
  `graph.x_axis.title_text`; `graph.y_axis.scale` (linear, pow, log);
  `graph.y_axis.auto_range` (default true; `min` and `max` apply only when false);
  `graph.y_axis.unpin_from_zero` (unstacked line or scatter only);
  `graph.y_axis.auto_split` (default true); `graph.y_axis.labels_enabled`;
  `graph.y_axis.title_text`; `graph.y_axis.right.title_text`;
  `graph.y_axis.split_number` (`graph.ts`;
  `vc/shared/settings/cartesian-chart.ts`). [V-high]
- Data labels: `graph.show_values`, `graph.label_value_frequency` (fit, all),
  `graph.label_value_formatting` (auto, compact, full). [V-high]
- Stacking: `stackable.stack_type` (null, stacked, normalized) needs at least 2
  bar or area series; `graph.split_panels` forces no stacking. [U-high]
- `graph.show_trendline` appears only with backend insights and one dimension.
  [U-high]
- The "Other" grouping keys `graph.max_categories*` are disabled
  (metabase#50510). [U-high]
- Native column aliases become axis titles and legend labels as written. Always
  set the titles (probe). [V-high]
- Default series colours come from a hash of the series key; pin them. See
  mockup-tokens.md "Palette".

## Waterfall

- One metric and one dimension. Keys: `waterfall.increase_color`,
  `waterfall.decrease_color`, `waterfall.show_total` (default true),
  `waterfall.total_color`, plus axis, goal and `graph.show_values` keys. The x
  scale cannot be pow or log.
- With categorical SQL it draws bars in query order, adds a "Total" bar, and
  labels negatives in parentheses when `graph.show_values` is on (probe:
  "120, (18), (7.5), (11), 4, Total 87.5") (`viz/WaterfallChart/definition.ts`).
  [V-high]

## Row and pie

- `row` shows `floor(chartHeight/24)` bars (24 × series count when not
  stacked). It keeps the `limit−1` largest bars and collapses the rest into
  "Other (N)". The category axis is ordinal only (`RowChart.tsx`
  `MIN_BAR_HEIGHT`; `vc/shared/utils/data.ts` `trimData`). [V-high]
- **Avoid `pie` for values with mixed signs:** it drops negative slices and
  shows a warning. The default slice threshold is 2.5%
  (`vc/echarts/pie/model/index.ts`). [V-high]

## Table

- Keys: `table.columns: [{name, enabled}]` (order and visibility),
  `table.pagination` (default false), `table.row_index`,
  `table.freeze_columns(_count)`, `table.freeze_rows(_count)`,
  `table.column_widths`, `table.column_formatting` (`viz/Table/definition.ts`).
  [V-high]
- Per column (in `column_settings`): `column_title`, `text_align` (left, right,
  middle), `show_mini_bar`, `text_wrapping`, `view_as` (null, link, email_link,
  image, auto), `link_text`, `link_url`. [V-high]
- `text_wrapping` is ignored when `table.pagination` is true
  (`TableInteractive.tsx`). [V-high]
- Rows are 36 px with a 12.5 px font. Page size =
  `floor((vizHeight − 37 − 30 − scrollbar)/36)`. The footer reads "N rows",
  "Rows a–b of N", or "of first 2000" at the row cap. [V-high]
- Mini bar: 70×8 px, brand blue; negatives red, centred on zero when the column
  has negatives; the value label is bold (`MiniBarCell.tsx`). [V-high]
  The track is a color-mix of the brand #509EE3 with white at 80%, with a 3 px
  radius (mock-up builder, v0.65.6 source). [U-high]
- Links: `link_text` and `link_url` are templates with `{{col}}`,
  `{{filter:x}}` and `{{user:x}}`. The key is `link_url`, not `link_template`
  (`value-formatting/link.ts`; probe). [V-high]
- "Display as link" (`view_as`) is separate from click behaviour. [U-medium]

**Conditional formatting: `table.column_formatting`** (`vc/lib/table_format.ts`) [V-high]

- Single rule: `{columns:[…], type:"single", operator, value, color,
  highlight_row}`. Range rule: `{columns, type:"range", colors:[2–3 colours],
  min_type: null|"all"|"custom", max_type, min_value, max_value}`, numbers only.
- Operators: numbers `= != < > <= >=`; strings `= != contains
  does-not-contain starts-with ends-with`; booleans `is-true is-false`; any
  type `is-null not-null`. [U-high]
- **Rules tint the background only.** Single-rule cell alpha 0.65; rest of a
  highlighted row 0.2; range alpha at most 0.75. Text colour and weight never
  change. The first matching rule wins; a cell rule beats a row rule. The exact
  hex never shows.
- Order: column rules run before row rules and apply CELL_ALPHA 0.65 to the
  matched cell; a highlighted row's other cells use alpha 0.2
  (`vc/lib/table_format.ts`, mock-up builder, v0.65.6 source). [U-high]

## Progress and gauge

- `progress`: `progress.value`, `progress.goal` (a number or a column),
  `progress.color`. One row, no breakout. [U-high]
- `gauge`: `gauge.segments` with static ranges only; one numeric value. [U-high]
- funnel, sankey, treemap, boxplot: read `viz/*/definition.ts`. [U-high]

## Virtual cards

- `heading`: one line of plain text, h2, 1.375rem, weight 700, left-aligned, no
  Markdown, no settings. **Set `"dashcard.background":false` when you create it
  through the API**, or it renders as a bordered card. It can hold inline
  filters (`Heading.styled.tsx`; `DashCard.tsx`; probe). The inline filters sit at the
  right end of the heading row. [U-high]
- `text`: GFM Markdown. Settings: `text.align_horizontal` (left, center, right;
  default left), `text.align_vertical` (top, middle, bottom; default top),
  `dashcard.background` (default true). Padding 0.75rem. A one-row text card uses
  0.8em text with 0.3rem/0.75rem padding, except on a full-width dashboard at a
  viewport of 1920 px or wider, where it uses 1em. Tall content scrolls; wide
  content is clipped. [V-high]
- `link`: `{link:{url}}`, default 8×1. [U-medium]
- `iframe`: see constraints.md "Theming limits".
- Text, heading, link and iframe cards show filter values through `{{tag}}`; see
  filters-native-sql.md.

## Column formatting keys

`column_settings` keys are `JSON.stringify(["name","<col>"])`, for example
`"[\"name\",\"pnl\"]"`. Native results have no field ref, so the name key is the
one that applies (`metabase-lib/v1/queries/utils/column-key.ts`). [V-high]

**Numbers** (`vc/lib/settings/column.ts` `NUMBER_COLUMN_SETTINGS`) [V-high]

- `number_style`: decimal, percent, scientific, currency, duration.
- `currency`: an ISO code. `currency_style`: symbol, narrowSymbol, code, name.
- `currency_in_header`: default true, tables only; it moves the unit into the
  header ("pnl ($)") and out of the cells. [U-high]
- `number_separators`: `".,"`, `", "`, `",."`, `"."`, `".’"`.
- `decimals`: exact digits (min = max).
- `scale` (applied before formatting), `prefix`, `suffix`. [U-high]
- `duration_unit`, `duration_style`, `duration_precision`.

**Default number rendering** (`fe/utils/formatting/numbers.tsx`) [V-high]

- Locale `en`, at most 2 fraction digits.
- When |x| < 1 and `decimals` is unset: **2 significant digits** (0.000123456
  renders "0.00012"). Set `decimals` for small quantities (`decimals:8` gives
  "0.00012346").
- Negatives cannot render in parentheses.

**Dates** (`fe/lib/formatting/date.tsx`; `column.ts`) [V-high]

- `date_style` accepts only `"MMMM D, YYYY"`, `"D MMMM, YYYY"`,
  `"dddd, MMMM D, YYYY"`, `"M/D/YYYY"`, `"D/M/YYYY"`, `"YYYY/M/D"`. Any other
  value falls back to `"MMMM D, YYYY"`.
- `date_separator`: `/`, `-`, `.`. `"YYYY/M/D"` with `"-"` gives "2026-1-5", with
  no zero padding.
- `date_abbreviate`: bool.
- `time_enabled`: null, "minutes", "seconds", "milliseconds". `time_style`:
  `"h:mm A"` or `"HH:mm"`.
- No setting shows a timezone; values render in the report timezone. [U-high]
- For ISO text, format the value in SQL. The column is then a string: date
  filters and date formatting no longer apply to it.

**Precedence:** instance `custom-formatting` < field metadata < question <
dashcard (docs `data-modeling/metadata/formatting`). [U-high]

**BigQuery precision:** NUMERIC and BIGNUMERIC values arrive as JSON doubles of
about 16 significant digits. `CAST(x AS STRING)` keeps full precision and loses
number formatting (probe). [U-high]
