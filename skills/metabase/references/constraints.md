# Constraints: what Metabase OSS renders

Verified on v0.65.6. Tags: `V` = re-checked by a second pass, `U` = one pass
only; then confidence. Source shorthand: `fe/` = `frontend/src/metabase/`,
`vc/` = `fe/viz-core/`, `be/` = `src/metabase/`, all at tag `v0.65.6`.
"Probe" means a call or a render on a live v0.65.6 instance.

The OSS edition has no paid token features: whitelabel, custom
visualizations, embedding, the embedding SDK and serialization are off. Check
`token-features` in `GET /api/session/properties` on a paid instance; this file
assumes all are false.

## Can and cannot

| Area                       | You CAN                                                                                                                                                                          | You CANNOT                                                                                                                                                               |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Layout                     | Use the 24-column grid with integer position and size per card. Use fixed width (1048 px) or full width. Use tabs, heading, text and link cards. [V-high]                        | Leave empty vertical space: cards float up (`compactType="vertical"`, `DashboardGrid.tsx`). Set an outer margin, per-card padding or custom gaps. [V-high]               |
| Card chrome                | Hide the title (`card.title: ""`). Remove border and background (`dashcard.background:false`): the UI offers it on text cards only; on chart cards it is API-only. [V-high]      | Change radius, border colour, shadow or background colour. The chrome is fixed: white, 1 px #DCDFE0, 12 px radius (`DashCard.module.css .DashCardRoot`). [V-high]        |
| Colours                    | Set any CSS colour through the API in `series_settings.<key>.color`, `scalar.segments[].color`, `table.column_formatting[].color` and the waterfall colours. [V-high]            | Change the brand colour (#509EE3), the default palette, link or filter colours, or the text colour in text cards or table cells (whitelabel is paid). [V-high]           |
| Typography                 | Use Markdown h1–h6, bold and italic in text cards. Inline code and GFM tables render in JetBrains Mono. [V-high]                                                                 | Change the font (Lato is fixed), the heading-card size or any font size. The Number-card value size follows the card size. [V-high]                                      |
| HTML and CSS               | Nothing.                                                                                                                                                                         | Use raw HTML in text cards (it is escaped) or custom CSS. [V-high]                                                                                                       |
| Charts                     | Use the 21 built-in displays and per-series line, area or bar mixing. Set goal lines, axis titles and ranges. [V-high]                                                           | Use custom visualizations. Hide or move the legend. Use a pivot table on native SQL. [V-high]                                                                            |
| Number format              | Set currency, decimals, scale, prefix, suffix and separators; use the six date presets. [V-high]                                                                                 | Show negatives in parentheses (except waterfall labels). Use compact numbers in tables. Use zero-padded ISO dates or free date-format strings. Show a timezone. [V-high] |
| Filters                    | Put filters in the dashboard header, inline in a heading card, or on a question card. Fill dropdowns from a card or a static list. Use linked filters on field filters. [V-high] | Use a non-`=` operator on a raw SQL variable. Use a linked child filter that has a card or static-list source. [V-high]                                                  |
| Theme                      | Leave dark mode to each user (a per-user setting). [V-high]                                                                                                                      | Force dark mode or a night theme for the instance or in a dashboard URL. [V-high]                                                                                        |
| Embedding and public links | Paid or admin-enabled features; out of scope here.                                                                                                                               | Embed with the SDK or interactively on OSS.                                                                                                                              |

## Grid

- 24 columns on desktop, 1 on mobile (`fe/utils/dashboard_grid.ts`
  `GRID_WIDTH`, `GRID_COLUMNS`; `be/dashboards/constants.cljc`). [V-high]
- Gaps (`GRID_MARGINS`): desktop 6 px horizontal × 6 px vertical; mobile
  6 × 10. The grid has no padding of its own. [V-high]
- Row height = `max(40, gridWidth/24/(10/9))`. It is rounded up when the page
  scrolls and down when it does not. It is computed at render time: a change of
  viewport height alone does not recompute it; a reload does
  (`DashboardGrid.tsx`). [V-high]

**Fixed width (`width:"fixed"`)**

- The grid is capped at 1048 px and centred (`DashboardComponents.tsx`
  `FIXED_WIDTH`).
- Row = 40 px; column ≈ 37.92 px.
- Card height = `46·h − 6` px; card width ≈ `43.92·w − 6` px.
- Probe: 12×6 = 521×270, 4×3 = 170×132, 2×2 = 82×86, 8×3 = 345×132. [V-high]

**Full width (`width:"full"`)**

- Page padding is 32 px per side (24 px below about 800 px). At a 1600 px
  viewport the grid is 1536 px.
- Column = 58.25 px; card width = `58.25w + 6(w−1)`: 12 columns = 765 px,
  24 columns = 1536 px.
- Rows are 57 px (no scroll) or 58 px (scroll): an 8-row card is 498 or 506 px.
- At 2400 px the grid is 2336 px and rows are 88 px (±1). Pixel heights change
  with the viewport. [V-high]
- Table rows do not scale with the grid. A table of N rows needs about
  `108 + 36N` px (title area 41, header 36, "N rows" footer 31), but grid rows
  are 46 px at 1280, 52 px at 1440 and 58 px at 1600. A table sized to show all
  its rows at 1280 px therefore has about 12 px of blank space per grid row at
  1600 px. Pick the narrowest viewport that must show every row (for example a
  Total row), size for it, and accept the blank on wider screens; or let a
  growing table scroll. A 1-row table needs 144 px, so h3 (186 px at 1600) is
  its smallest fit. [U-high, derived from the grid formula and checked in a
  mock-up]
- Use fixed width when the design needs predictable pixel sizes.

**Defaults.** `POST /api/dashboard` creates `width:"fixed"` with
`auto_apply_filters:true` and ignores both keys in its body; see
api-recipes.md. [V-high]

## Card sizes (min / default, w×h)

Source: `be/dashboards/constants.cljc` `card-size-defaults`. [V-high]

| display                                                                     | min  | default |
| --------------------------------------------------------------------------- | ---- | ------- |
| scalar, smartscalar                                                         | 2×2  | 6×3     |
| line, bar, area, row, combo, scatter, funnel, progress, gauge, map, boxplot | 4×3  | 12×6    |
| waterfall                                                                   | 4×3  | 14×6    |
| pie, iframe                                                                 | 4×3  | 12×8    |
| table, pivot, object                                                        | 4×3  | 12×9    |
| list                                                                        | 12×6 | 12×9    |
| sankey                                                                      | 4×3  | 16×10   |
| text                                                                        | 1×1  | 12×3    |
| heading                                                                     | 1×1  | 24×1    |
| link                                                                        | 1×1  | 8×1     |
| action                                                                      | 1×1  | 4×1     |
| fallback                                                                    | —    | 4×4     |

- Minimums apply only to the editor's resize handle. The API accepts any
  positive integer (`be/dashboards_rest/api.clj`). A line card at 2×1 renders a
  truncated title and no chart. [V-high]
- A card that overflows the right edge is clamped: col 20 with size_x 8 moves
  to col 16 (react-grid-layout `correctBounds`). [V-high]
- Number-card value size depends on the card size; see the tier table in
  mockup-tokens.md. Use h ≥ 3 for a stable headline. [V-high]

## Mobile

- The grid has one column when it is 753 px wide or less, which is a viewport of
  801 px or less (`GRID_BREAKPOINTS`; probe at 800, 801 and 802 px). [V-high]
- Cards stack in (row, col) order. Rows are 40 px with 10 px gaps. Drag and
  resize are off.
- Mobile heights in rows (`vc/shared/utils/sizes.ts`
  `MOBILE_HEIGHT_BY_DISPLAY_TYPE`): heading 2, text `max(2,h)`, link and action
  1, scalar 4, every other display 6 (290 px). [V-high]

## Section templates and spacers

- The editor offers three section templates, each led by a 24×1 heading:
  `kpi_grid` (four 12×5 cards), `large_chart_kpi_right` (an 18×9 card with three
  6×3 cards beside it), `kpi_chart_below` (four 6×3 cards above a 24×9 card).
  They insert placeholders only (`fe/dashboard/sections.ts`). [U-high]
- A placeholder card renders as an empty white card. For a transparent spacer,
  use a text card with `dashcard.background:false`. [U-high]

## Card visibility

- `card.hide_empty:true` hides a question card that returns 0 rows. It does not
  hide a card that errors, and the query still runs (`fe/dashboard/utils.ts`
  `shouldHideCard`). [U-high]
- A dashcard with `dashboard_tab_id:null` shows on every tab (`getVisibleCards`).
  The API refuses a null tab id on a dashboard with more than one tab
  (api-recipes.md, Dashboards), so you cannot use this for a header on every
  tab. [U-medium]
- Dashcard `visualization_settings` override the card's settings without an
  edit of the card. `column_settings` and `series_settings` merge key by key;
  `table.columns` merges by column (`vc/lib/settings/typed-utils.ts`
  `mergeSettings`). [V-high]

## Theming limits

- Whitelabel settings (`application-colors`, `application-font`,
  `application-font-files`, `application-logo-url`, `application-name`,
  `loading-message`) need the paid `whitelabel` feature. A read returns the
  default; a write returns 402 (`be/appearance/settings.clj`). [V-high; the 402
  rests on source only, medium]
- Fonts: the UI font is Lato, Arial, sans-serif. Code and tables in text cards
  use JetBrains Mono. You cannot add a font. [V-high]
- Dark mode is per user (`color-scheme` auto, light or dark; Account settings >
  Theme; Cmd/Ctrl+Shift+L). An iframe forces light mode
  (`be/users/settings.clj`). [V-high]
- Colours in dark mode: series colours, scalar segment colours and conditional
  formatting colours do not change. Conditional formatting is translucent, so it
  looks darker on dark cells (rgb 12,28,39). Each custom colour must read on the
  light page (#F9F9FA, cells #FFFFFF) and the dark page (rgb 7,23,34). #123456
  on the dark page was nearly invisible. [V-high]
- URL themes: dashboards in the app have no `#theme=night`; only `#refresh=` and
  `#fullscreen` are synced (`use-dashboard-location-sync.ts`). `theme=` works
  only in public links and static embeds. [V-high]
- Colour picker: the UI offers palette swatches only, with no hex input. The API
  accepts any CSS colour. [V-high for the API, medium for the UI]
- Images in text cards load by URL or as `data:image` when the
  `csp-img-allowed-hosts` setting allows the host; an empty value allowed any
  host on the probed instance. [U-high]
- iframe cards load only hosts in `allowed-iframe-hosts` (default: YouTube,
  Loom, Google Docs, Figma, grafana.com and others; an admin changes it). The
  iframe is sandboxed (`IFrameViz.tsx`). [U-high]
- Subscriptions and alerts need email or Slack set up by an admin.
  Per-subscription filter values are paid. [U-high]
- The instance-wide `custom-formatting` setting (default number, date and time
  formats) is admin-only (`FormattingWidget.tsx`). [U-high]

## Common asks and the closest feasible answer

| Ask                                                               | Feasible?                    | How, or the closest substitute                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| ----------------------------------------------------------------- | ---------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A KPI row of headline numbers                                     | Yes                          | `scalar` cards, at least 6×3 on full width at 1600 px (40 px value); on fixed width 6×3 gives 32 px and 8×4 gives 40 px (derived, not probed). Colour with `scalar.segments`; format with `number_style:"currency"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| "Change vs N ago" on a KPI                                        | Partial                      | `smartscalar` with an `anotherColumn` comparison. It shows a percentage and the base value, not the absolute change, and reads badly near a zero base. Or a second `scalar` with the change computed in SQL.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Negatives in parentheses                                          | No (except waterfall labels) | A signed value with segment colour.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| Red or green text in tables                                       | No                           | A background tint with `table.column_formatting`, or mini bars (red for negatives).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| A time series with fixed colours, a zero line and readable labels | Yes                          | `line` with `series_settings` per column, a goal line at 0, axis titles, and bucketing in SQL.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| Hide the chart legend                                             | No                           | Keep few series. A card under 400 px wide drops a side legend (not recommended).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| A breakdown from gross to net                                     | Yes                          | `waterfall`; not `pie`, which drops negative slices.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| Full-precision quantities                                         | Partial                      | Set `decimals`. Exact high-precision decimals need a string cast in SQL, which loses number formatting.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| Hide empty panels                                                 | Yes                          | `card.hide_empty:true`, or return one "None" row from SQL to show the state.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| Relative-date filters on SQL                                      | Partial                      | A field-filter tag with `widget-type: date/all-options`; see filters-native-sql.md.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ISO timestamps (YYYY-MM-DD HH:mm)                                 | Partial                      | Format in SQL (the column becomes text and loses date filtering), or use `YYYY/M/D` with `-` and `HH:mm` (no zero padding).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| Clickable ids or hashes with short labels                         | Yes                          | `view_as:"link"` with `link_text` and `link_url` templates; shorten the label in SQL.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Group content and cut clutter                                     | Yes                          | Tabs; header filters hide on tabs where no card maps them; heading cards with inline filters per section.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Whitespace and visual rhythm                                      | Partial                      | Transparent text spacers; gaps stay 6 px.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Borderless "hero" numbers                                         | Partial                      | `dashcard.background:false` through the API: undocumented on chart cards, and UI-edit persistence is not verified.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Status badges (health, freshness)                                 | Partial                      | `scalar` with segments, `progress` or `gauge`. Text cards cannot show query values, only filter values.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| A "Data as of" time beside the tiles                              | Partial                      | Add a text column to the query behind the tiles that names its time zone (BigQuery: `FORMAT_TIMESTAMP('%b %d, %H:%M UTC', snapshot_at) AS as_of`; Metabase does not convert text to the report timezone). Add one more `scalar` dashcard of the same card, with `scalar.field` set to that column and the same filter mappings as the tiles. A 6×1 card shows the text with its title below it. Same query and same filter values share one cache entry (cost-and-caching.md: the key is the query hash), so the time matches the tiles when both dashcard requests get that entry; a refresh between the two requests can still give them different results. A separate query that reads only the timestamp has its own entry and window, so it can show another time. [V-high for the text render: v0.65.6, 2026-12-04; U-medium for the shared entry: not probed] |
| Brand palette, custom font or dark by default                     | No                           | Explicit hex colours that read on light and dark pages.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| A good mobile view                                                | Automatic                    | Order cards by (row, col); charts and tables become 290 px tall.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
