# Rendering tokens for mock-ups

Measured on v0.65.6 in a full-width dashboard at a 1600×1000 viewport, DPR 1,
light mode, with `evaluate_script` reads of computed styles; tier tables from
`fe/visualizations/components/ScalarValue/sizing.ts`. Re-measure on another
version or viewport before you claim pixel fidelity.

## Grid maths for a mock-up

Full width at a 1600 px viewport:

- x = 32 + col × 64.25; card width = 58.25w + 6(w − 1).
- Row pitch 64 px (58 + 6); card height = 58h + 6(h − 1) (h=4: 250, h=8: 506).
  Rows are 57 px when the page does not scroll.
- The grid starts 8 px below the filter bar and has 40 px of bottom padding.

Fixed width:

- x = (viewport − 1048)/2 + col × 43.92; card width ≈ 43.92w − 6.
- Row pitch 46 px; card height = 46h − 6.

Mobile (viewport 801 px or less): one column, 40 px rows, 10 px gaps; heights in
constraints.md "Mobile".

## Page

| Element          | Token                                                                                                                                                                                                                                                 |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Font             | Lato, Arial, sans-serif; base 14 px                                                                                                                                                                                                                   |
| Text colours     | primary rgba(7,23,34,.84) = hsla(204,66%,8%,.84); secondary alpha .62; tertiary alpha .44                                                                                                                                                             |
| Page background  | #F9F9FA; the filter bar and card gaps sit on it                                                                                                                                                                                                       |
| Brand            | #509EE3; brand text hsla(208,68%,53%); filter colour hsla(240,65%,69%)                                                                                                                                                                                |
| Border           | #DCDFE0; subtle border rgba(7,23,34,.05)                                                                                                                                                                                                              |
| Feedback         | success hsla(89,48%,40%); error hsla(358,71%,62%); warning hsla(46,81%,52%)                                                                                                                                                                           |
| App bar          | 52 px, white, no bottom border: menu, logo, collection breadcrumb, search 240×32, "+ New" button, avatar                                                                                                                                              |
| Dashboard header | white, 84.9 px, 1 px #DCDFE0 bottom border, padding 0 32 px, inner 16 px 0 12 px; edit, share, bookmark, info and "…" icon buttons on the right (about 32 px)                                                                                         |
| Dashboard title  | Lato 20/31.4 px, weight 700, text primary                                                                                                                                                                                                             |
| Filter bar       | 49 px, padding 8 px 32 px, page background, 8 px between widgets                                                                                                                                                                                      |
| Filter widget    | 32 px high, 1 px #DCDFE0, radius 6, white, padding 0 8 px, Lato 14 weight 700, 16 px icon in text secondary. With a value: "Name: " in weight 400 text secondary, then the value in weight 700 #509EE3. Without: the name in weight 700 and a chevron |

## Card

| Element    | Token                                                                                                                                                                                                                                                                                                     |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Chrome     | white, 1 px #DCDFE0, radius 12, no shadow                                                                                                                                                                                                                                                                 |
| Title      | Lato 14/24 px, weight 700, text primary, 17 px from the left. Chart cards: 9 px from the top; table cards: 11 px                                                                                                                                                                                          |
| Chart area | ECharts SVG from 66 px below the card top to 9 px above the bottom, 16 px side padding                                                                                                                                                                                                                    |
| Legend     | 31 px below the card top (8 px under the title). Item: 8 px dot with a 2 px border in the series colour, 4 px gap, Lato 13 weight 400 label; 12 px between items. On top when every item fits at about 100 px each, otherwise a side list; a side legend is dropped when the card is narrower than 400 px |
| Menu       | "…" 24×16 at the top right, visible on hover only                                                                                                                                                                                                                                                         |

## Charts

- Axis ticks and axis names: Lato 13 weight 400, hsla(204,66%,8%,.84). The y
  name is rotated; the x name is centred below the ticks. About 7–8 y ticks.
- Gridlines: horizontal only, 1 px rgba(220,223,224,.5); a solid #DCDFE0 line at
  y = 0. No vertical gridlines.
- Lines 2 px by default (`line.size` S/M/L = 1/2/3). Area opacity 0.3.
- 6 px point markers show when a series has at most chartWidth/12 points, a
  single point, or `line.marker_enabled`.
- Default datetime ticks read like "November 27, 2026, 12:00 AM".

## Palette

- accent0–7: #509EE3 blue, #88BF4D green, #A989C5 purple, #EF8C8C red,
  #F9D45C yellow, #F2A86F orange, #98D9D9 cyan, #7172AD indigo.
- Light variants: #87BCEC, #A7D07C, #C8B4DA, #F7C4C4, #FBE499, #F7CBA9, #C7EAEA,
  #999AC4. Dark variants: #227FD2, #689636, #8A5EB0, #E75454, #F7C41F, #ED8535,
  #69C8C8, #51528D.
- With 8 or fewer series, the default colour is a hash of the series key
  (Java-style `31h + c`, absolute value, mod 8, +1 on a collision). Examples:
  `total_pnl` #F2A86F, `realized_pnl` #EF8C8C, `unrealized_pnl` #A989C5, `fees`
  #F2A86F, `gas` #88BF4D.
- Whole-key, case-insensitive name matches take preferred colours: profit and
  success get the positive feedback colour; loss, cost, error, failed and
  pending the negative one; warning yellow; count accent0, sum accent1, average
  accent2. `total_cost` does not match `cost` (`fe/ui/colors/charts.ts`,
  `groups.ts`). Pin colours with `series_settings` so the mock-up and the build
  agree. [V-high]

## Tables

| Element     | Token                                                                                                                                            |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Header row  | 36 px, white, cell padding 0 12 px, 1 px rgba(7,23,34,.05) bottom border                                                                         |
| Header chip | 12.5 px weight 700 #509EE3 on rgba(80,158,226,.08), radius 5, padding 4 × 7.8 px, 23 px high; right-aligned for numbers                          |
| Body row    | 36 px, padding 9 × 12 px, text 12.5/17 px **weight 700** text primary, 1 px rgba(7,23,34,.05) row borders; no zebra stripes, no vertical borders |
| Footer      | 30 px, 1 px #DCDFE0 top border, padding 0 8 px, "N rows" right-aligned in 12.5 px weight 600                                                     |

## Number and Trend cards

The tier is the first one whose minimum width and height both fit the
visualization box (the card size minus 2 px of border). [V-high]

| tier | min w×h | value px | x pad | gap |
| ---- | ------- | -------- | ----- | --- |
| 600  | 600×320 | 64       | 48    | 32  |
| 500  | 500×240 | 56       | 40    | 24  |
| 400  | 400×200 | 48       | 32    | 16  |
| 300  | 320×160 | 40       | 24    | 16  |
| 200  | 160×120 | 32       | 24    | 12  |
| 150  | 120×64  | 21       | 8     | 8   |
| 100  | 0×0     | 17       | 8     | 6   |

- The value is weight 700, line-height 1, centred. A value that is too wide
  shrinks, down to 17 px.
- The title is centred **below** the value, weight 700: 14 px from tier 200 up,
  12 px below that.
- Measured at 1600 px, full width: w4×h3 32 px; w6×h3, w6×h4, w8×h3 40 px;
  w8×h4, w12×h4 56 px; w12×h6 64 px; w4×h2 and w6×h2 32 px only when the page
  scrolls, otherwise 21 px. Use h3 or more for a stable headline. [V-high]
- Fixed width (40 px rows), derived from the grid and tier tables, not probed:
  w6×h3 is about 258×132 (tier 200, 32 px); w8×h4 is about 345×178 (tier 300,
  40 px); w10×h5 is about 433×224 (tier 400, 48 px). [U-medium]
- Trend card: arrow 24/20/20/16/16/12/12 px for tiers 600–100; comparison text
  12 px with line-height 115%, the date in text secondary and the change in the
  feedback colour; comparison gap 12/12/8/8/6/6/6. Tier 150 shows only the
  percentage inline with the title; tier 100 only the percentage below it. All
  comparisons are listed only when the card is at least 320/288/264/256/240 px
  high for tiers 600–200. [U-high]

## Text cards

- Markdown: h1 1.831em (25.6 px), h2 1.627em, h3 1.447em, p 1.143em (about
  16 px). Tables and code 12.64 px JetBrains Mono. Links in brand blue, opening
  in a new tab. [V-high]
- Heading card: h2, 1.375rem, weight 700, left-aligned.

## Scale

Mantine font sizes: xs 11, sm 12, md 14, lg 17, xl 21 (line heights 100%, 115%,
122%, 138%, 150%). Spacing steps: 2, 4, 6, 8, 12, 16, 24, 32, 40. [U-high]

## Dark mode

Page rgb(7,23,34); cells rgb(12,28,39) under conditional formatting. Custom
colours stay as set. Draw a dark variant when users use dark mode.
