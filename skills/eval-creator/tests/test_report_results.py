"""The Results section: stat grid or comparison table, quality and cost groups, rounding, definitions and methods."""
import copy
import json
from pathlib import Path
import re
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_format import BAND_CAPTION, format_duration, format_value, metric_group, row_step, value_html
from report_schema import validate


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def block(text, start_marker, end_marker):
    start = text.index(start_marker)
    return text[start:text.index(end_marker, start)]


def dt_labels(markup):
    """The text of each stat label, with the span that keeps its last word beside its info icon left out."""
    return re.findall(r"<dt>([^<]+)<", markup.replace('<span class="label-end">', ""))


TIP = re.compile(r'role="tooltip" id="tip-([^"]+)">((?:<span class="tip-line[^"]*">[^<]*</span> ?)+)</span>')


def tips_in(markup):
    """Tooltip ID (without `tip-`) -> its lines, as escaped text, in order."""
    return {ident: re.findall(r'<span class="tip-line[^"]*">([^<]*)</span>', body) for ident, body in TIP.findall(markup)}


class ReportResultsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())

    def one_arm(self):
        data = copy.deepcopy(self.data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        return data

    def add_tokens_metric(self, data, **extra):
        data["metrics"].append({"id": "tokens", "label": "Tokens per trial", "definition": "Fictional mean tokens.",
                                "unit": "tokens", "aggregation": "mean_per_trial", "direction": "lower",
                                "comparison_eligible": False, **extra})
        for variant in data["variants"]:
            variant["summary"].append({"metric_id": "tokens", "value": 1732419.25, "numerator": None, "denominator": 4})
        return data

    def test_one_arm_shows_stat_grid_not_comparison_table(self):
        scores = section(render(self.one_arm(), "digest"), "scores")
        self.assertIn('<dl class="stat-grid">', scores)
        self.assertNotIn("comparison-table", scores)
        self.assertNotIn(">Best possible</th>", scores)
        # A stat is a tile of the summary's kind: name, value, then a sub-line with the bar and the small words.
        self.assertIn('<div class="tile stat" data-metric=', scores)
        self.assertNotIn("stat-value", scores)
        self.assertNotIn("stat-meta", scores)
        self.assertRegex(scores, r'<dd class="tile-sub"><span class="band band-\d" style="--fill:[\d.]+">'
                                 r'<span class="visually-hidden">[^<]+</span></span>'
                                 r'<span class="tile-words">3 of 4 trials</span></dd>')
        self.assertIn('<dd class="tile-sub"><span class="tile-words">Sum over 4 trials</span></dd>', scores)
        self.assertNotIn("Each cell names its difference", scores)
        # No target text: the reader meets the direction in the tooltip, not "best 100%". The only words about
        # the best possible are the colour caption and the bars' hidden band words.
        self.assertIn(f'<p class="band-caption">{BAND_CAPTION}</p>', scores)
        plain = re.sub(r'<span class="visually-hidden">[^<]*the best possible\.</span>', "",
                       scores.replace(BAND_CAPTION, ""))
        self.assertNotRegex(plain, r"(?i)\bbest\b")
        self.assertNotIn("What these numbers mean", scores)
        self.assertNotIn("metric-definitions", scores)
        self.assertEqual(tips_in(scores)["stat-correct"],
                         ["Test cases where the review reaches the expected conclusion.", "Higher is better."])

    def test_one_arm_results_leave_out_the_headline_tiles(self):
        """The demo's tiles show missed and unsupported, so Results lists only the other two metrics."""
        output = render(self.one_arm(), "digest")
        scores = section(output, "scores")
        self.assertEqual(re.findall(r'data-metric="([^"]+)"', scores), ["correct", "found"])
        for ident in ("missed", "unsupported"):
            self.assertIn(f'id="tip-tile-{ident}"', section(output, "summary"))
        # A comparison table needs every metric, so it keeps the headline metrics too.
        rows = re.findall(r'<tr role="row"><th scope="row" role="rowheader"><strong>([^<]+)', section(
            render(self.data, "digest"), "scores"))
        self.assertEqual(rows, [m["label"] for m in self.data["metrics"]])

    def test_group_titles_say_what_the_group_counts(self):
        data = self.add_tokens_metric(self.one_arm())
        scores = section(render(data, "digest"), "scores")
        # A one-version page holds its groups in one card, and each group heading is the card's label.
        self.assertIn('<div class="results-card"><div class="results-group" id="quality">'
                      '<h3 class="label">Quality of the solutions</h3>', scores)
        self.assertIn('<div class="results-group" id="cost"><h3 class="label">Cost per trial</h3>', scores)
        self.assertIn('<div class="results-group" id="usage"><h3 class="label">Totals for the whole run</h3>', scores)
        # A cost metric that is not a per-trial mean makes the group plain "Cost".
        data["metrics"][-1]["aggregation"] = "sum"
        self.assertIn('<div class="results-group" id="cost"><h3 class="label">Cost</h3>',
                      section(render(data, "digest"), "scores"))
        # A comparison keeps a plain heading above each table and has no card.
        compared = section(render(self.data, "digest"), "scores")
        self.assertIn('<div class="results-group" id="quality"><div class="group-heading">'
                      '<h3>Quality of the solutions</h3>', compared)
        self.assertNotIn("results-card", compared)

    def test_stat_tip_says_what_is_measured_and_the_direction(self):
        data = self.one_arm()
        found = next(m for m in data["metrics"] if m["id"] == "found")
        found["summary"] = "Known defects the review reported, over all trials."
        scores = section(render(data, "digest"), "scores")
        self.assertIn('<dt>Known defects <span class="label-end">found<span class="has-info">'
                      '<button type="button" class="info" '
                      'aria-label="About Known defects found" aria-describedby="tip-stat-found">', scores)
        # The demo's note names the labeled defects, which the words under the value do not, so it stays.
        self.assertEqual(tips_in(scores)["stat-found"],
                         ["Known defects the review reported, over all trials.", "Higher is better.",
                          "Known defects found among 2 labeled defects across 4 graded trials."])
        # A context-only metric with no short summary and no note says nothing, so it has no icon.
        found.update(direction="context", definition="x" * 200)
        found.pop("summary")
        next(r for r in data["variants"][0]["summary"] if r["metric_id"] == "found").pop("note")
        data["metrics"][0]["comparison_eligible"] = False
        scores = section(render(data, "digest"), "scores")
        self.assertIn("<dt>Known defects found</dt>", scores)
        self.assertNotIn("tip-stat-found", scores)

    def test_stat_tip_keeps_a_note_that_explains_and_drops_a_coverage_note(self):
        """A one-arm stat keeps the informative clauses of its summary row's note, after the summary and the
        direction, in three sentences at most; a note that only states coverage stays out."""
        data = self.one_arm()
        found = next(m for m in data["metrics"] if m["id"] == "found")
        found["summary"] = "Known defects the review reported."
        row = next(r for r in data["variants"][0]["summary"] if r["metric_id"] == "found")
        row["note"] = "Two fictional trials were excluded because their grader timed out."
        def tip():
            return tips_in(section(render(data, "digest"), "scores"))["stat-found"]
        self.assertEqual(tip(), ["Known defects the review reported.", "Higher is better.",
                                 "Two fictional trials were excluded because their grader timed out."])
        row["note"] = "One trial has no value."
        self.assertEqual(tip(), ["Known defects the review reported.", "Higher is better."])
        # Three sentences at most: the summary, the direction and the first sentence of the note.
        row["note"] = "Fictional grader A scored this. Fictional grader B checked it. A third sentence."
        self.assertEqual(tip(), ["Known defects the review reported.", "Higher is better.",
                                 "Fictional grader A scored this."])
        # The cap holds for the whole tip: a summary of three sentences keeps two, so the direction still
        # fits, and the note has no room left.
        found["summary"] = "Fictional one. Fictional two. Fictional three."
        self.assertEqual(tip(), ["Fictional one. Fictional two.", "Higher is better."])
        # Without a direction the summary keeps all three sentences.
        found["direction"] = "context"
        self.assertEqual(tip(), ["Fictional one. Fictional two. Fictional three."])

    def test_only_per_trial_aggregations_read_as_per_trial(self):
        """`mean_per_request` is a mean over the runner's own unit: its label stays and no words say "trial"."""
        for aggregation, label, sub in (("mean_per_request", "Total input tokens", ""),
                                        ("mean_per_trial", "Input tokens per trial", "mean per trial"),
                                        ("mean_per_trial_that_ran", "Input tokens per trial", "mean per trial"),
                                        ("mean_per_completed_trial", "Input tokens per trial", "mean per trial")):
            data = self.add_tokens_metric(self.one_arm(), label="Total input tokens", aggregation=aggregation)
            for variant in data["variants"]:
                next(r for r in variant["summary"] if r["metric_id"] == "tokens")["denominator"] = 10
            validate(data)
            with self.subTest(aggregation=aggregation):
                data["headline_metric_ids"] = ["correct", "tokens"]
                summary = section(render(data, "digest"), "summary")
                tile = block(summary, 'aria-label="About ' + label + '"', "</div>")
                self.assertIn('title="1,732,419.25">1.73M</span></dd>', tile)
                if sub:
                    self.assertIn(f'<dd class="tile-sub">{sub}</dd>', tile)
                else:
                    self.assertNotIn("tile-sub", tile)
                    self.assertNotIn("trial", tile.lower())
                data["headline_metric_ids"] = ["correct"]
                stat = block(section(render(data, "digest"), "scores"), 'data-metric="tokens"', "</div>")
                self.assertIn(f'aria-label="About {label}"', stat)
                meta = block(stat, '<dd class="tile-sub">', "</dd>")
                self.assertEqual(meta, '<dd class="tile-sub"><span class="tile-words">'
                                 + ("Denominator: 10" if not sub else "mean per trial · 10 graded trials") + "</span>")

    def test_time_label_drops_unit_and_mean_stat_says_per_trial(self):
        """A seconds value reads as time words, so the label loses '(seconds)'; a mean says it is per trial."""
        data = self.add_tokens_metric(self.one_arm())
        data["metrics"].append({"id": "answer_seconds", "label": "Time to answer (seconds)",
                                "definition": "Fictional mean time.", "unit": "seconds",
                                "aggregation": "mean_per_trial", "direction": "lower", "comparison_eligible": False})
        data["variants"][0]["summary"].append(
            {"metric_id": "answer_seconds", "value": 187.4, "numerator": None, "denominator": 4})
        data["headline_metric_ids"] = ["correct", "tokens", "answer_seconds"]
        output = render(data, "digest")
        self.assertNotIn("(seconds)", output)
        self.assertIn('<dt>Time to <span class="label-end">answer<span class="has-info">', section(output, "summary"))
        self.assertIn("3 min 7 s", section(output, "summary"))
        tile = block(section(output, "summary"), '<dt>Tokens per <span class="label-end">trial', "</div>")
        self.assertIn("1.73M", tile)
        # The tiles show the three headline metrics, so Results does not repeat them.
        self.assertNotIn('data-metric="answer_seconds"', section(output, "scores"))
        data["headline_metric_ids"] = ["correct"]
        scores = section(render(data, "digest"), "scores")
        stat = block(scores, 'data-metric="answer_seconds"', "</dd>")
        self.assertIn('<dt>Time to <span class="label-end">answer<span class="has-info">', stat)
        self.assertIn("3 min 7 s", block(scores, 'data-metric="answer_seconds"', "</div>"))
        tokens = block(scores, 'data-metric="tokens"', "</div>")
        # Both cost stats share these words, so they show once under the tiles and not under each value: a tile
        # with no words of its own has no sub-line.
        cost = block(scores, 'id="cost"', '<div class="results-group" id="usage"')
        self.assertIn('</dl><p class="stat-caption">Each value: mean per trial · 4 trials</p>', cost)
        self.assertEqual(cost.count("mean per trial"), 1)
        self.assertNotIn("tile-sub", cost)
        self.assertIn("1.73M", tokens)
        counted = block(scores, 'data-metric="found"', "</dd></div>")
        self.assertNotIn("mean per trial", counted)

    def test_multi_arm_keeps_comparison_and_best_possible_column(self):
        scores = section(render(self.data, "digest"), "scores")
        self.assertIn('<table class="comparison-table metrics stack-table has-best pair" role="table"', scores)
        self.assertIn("Same as baseline", scores)
        self.assertEqual(scores.count('<th scope="col" role="columnheader" class="best-possible">Best possible</th>'), 1)
        self.assertIn("Best possible is the ideal result", scores)
        for metric in self.data["metrics"]:
            metric.pop("best_possible", None)
            metric.pop("best_possible_note", None)
        scores = section(render(self.data, "digest"), "scores")
        self.assertNotIn("best-possible", scores)
        self.assertNotIn("Best possible is the ideal result", scores)
        self.assertIn('<th scope="col" role="columnheader">Current /review</th>'
                      '<th scope="col" role="columnheader">Require a failure path</th>', scores)

    def test_metric_group_default_and_override(self):
        data = self.add_tokens_metric(self.one_arm())
        scores = section(render(data, "digest"), "scores")
        self.assertIn('data-metric="tokens"', block(scores, 'id="cost"', '<div class="results-group" id="usage"'))
        self.assertNotIn('data-metric="tokens"', block(scores, 'id="quality"', '<div class="results-group" id="cost"'))
        data["metrics"][-1]["group"] = "quality"
        scores = section(render(data, "digest"), "scores")
        self.assertNotIn('id="cost"', scores)
        self.assertIn('data-metric="tokens"', block(scores, 'id="quality"', '<div class="results-group" id="usage"'))
        self.assertEqual(metric_group({"unit": " USD "}), "cost")
        self.assertEqual(metric_group({"unit": "percent"}), "quality")
        for bad in ("speed", None, 1, ""):
            data["metrics"][-1]["group"] = bad
            with self.subTest(group=bad), self.assertRaisesRegex(ValueError, r"metrics\[tokens\]\.group: "):
                validate(data)

    def test_format_value_rounding(self):
        for unit, value, expected in (
                ("percent", 78.5714, "78.6%"), ("percent", 100.0, "100%"), ("tokens", 1732419.375, "1.73M"),
                ("tokens", 18342.642857, "18.3K"), ("tokens", 12047.25, "12K"), ("tokens", 483210, "483K"),
                ("tokens", 47381244, "47.4M"), ("tokens", 812, "812"), ("USD", 2.384272, "$2.38"),
                ("usd", 0.004, "&lt; $0.01"), ("usd", 0.009, "&lt; $0.01"), ("usd", 0.01, "$0.01"), ("usd", 0, "$0.00"), ("usd", 1.0, "$1.00"), ("usd", 2.5, "$2.50"), ("usd", 1234.5, "$1,235"),
                ("seconds", 187.462071, "3 min 7 s"), ("seconds", 4975.266, "1 h 23 min"),
                ("seconds", 4.21, "4.2 s"), ("seconds", 42.4, "42 s"), ("seconds", 1200, "20 min"),
                ("seconds", 50400, "14 h"), ("requests", 19.392857, "19.4"), ("turns", 143.6, "144"),
                ("milliseconds", 12.345, "12.3 ms"), ("ms", 1234.5, "1,235 ms"),
                ("fraction", 0.6667, "0.67"), ("count", 5, "5"), ("count", 1234, "1,234")):
            with self.subTest(unit=unit, value=value):
                self.assertEqual(format_value(unit, value), expected)
        self.assertEqual(value_html("percent", 78.5714), '<span class="numeric" title="78.5714%">78.6%</span>')
        self.assertEqual(value_html("seconds", 187.4621, "strong"),
                         '<strong class="numeric" title="187.4621 s">3 min 7 s</strong>')
        self.assertEqual(value_html("count", 5), '<span class="numeric">5</span>')
        self.assertEqual(value_html("count", None), '<span class="unknown">Unknown</span>')
        self.assertEqual(format_duration(None), '<span class="unknown">Unknown</span>')

    def test_duration_rounds_before_it_splits(self):
        """A rest never reads 60 s and a minute count never reads 60 min, at any precision step."""
        for seconds, step, expected in (
                (59.4, 0, "59 s"), (59.5, 0, "1 min"), (59.6, 0, "1 min"), (119.97, 0, "2 min"),
                (3599.6, 0, "1 h"), (3600, 0, "1 h"), (3570, 0, "59 min 30 s"),
                (59.5, 1, "59.5 s"), (59.6, 1, "59.6 s"), (59.96, 1, "1 min"), (119.97, 1, "2 min"),
                (3599.6, 1, "59 min 59.6 s"), (3599.96, 1, "1 h"), (3600, 1, "1 h"), (4975, 1, "1 h 22 min 55 s"),
                (59.5, 2, "59.5 s"), (119.97, 2, "119.97 s"), (3599.6, 2, "3,599.6 s"), (3600, 2, "3,600 s")):
            with self.subTest(seconds=seconds, step=step):
                text = format_duration(seconds, step)
                self.assertEqual(text, expected)
                self.assertIsNone(re.search(r"(?<![\d.,])60(\.0+)? (s|min)\b", text), text)

    def test_every_unit_formats_any_value_the_schema_accepts(self):
        """Huge and tiny finite values round without a decimal context error, in every unit and step."""
        units = ("tokens", "usd", "seconds", "percent", "count", "fraction", "ms", "requests")
        for unit in units:
            for value in (1e30, 10**40, 1e308, 5e-324, 1e-300):
                for step in (0, 1, 2):
                    with self.subTest(unit=unit, value=value, step=step):
                        self.assertTrue(format_value(unit, value, step))
                self.assertIn('class="numeric"', value_html(unit, value))
        self.assertEqual(format_value("tokens", 10**40), "1 \u00d7 10\u2074\u2070")
        self.assertEqual(format_value("seconds", 1e30, 2), "2.8 \u00d7 10\u00b2\u2076 h")
        self.assertEqual(format_value("percent", 2.5e6), "2.5 \u00d7 10\u2076%")
        self.assertEqual(format_value("usd", 9.96e15), "$1 \u00d7 10\u00b9\u2076")
        self.assertEqual(format_value("tokens", 10**15 - 1), "1,000,000,000M")
        self.assertIn('title="10,000,000,000,000,000,000,000,000,000,000,000,000,000"', value_html("tokens", 10**40))
        self.assertEqual(format_value("ms", 1e-300), "0 ms")

    def test_huge_values_render_through_the_whole_page(self):
        data = self.add_tokens_metric(copy.deepcopy(self.data))
        data["metrics"].append({"id": "answer_seconds", "label": "Time per trial", "definition": "Fictional time.",
                                "unit": "seconds", "aggregation": "mean_per_trial", "direction": "lower",
                                "comparison_eligible": False})
        for variant, value in zip(data["variants"], (1e30, 1e308)):
            variant["summary"].append({"metric_id": "answer_seconds", "value": value, "numerator": None,
                                       "denominator": 4})
            next(r for r in variant["summary"] if r["metric_id"] == "tokens")["value"] = 10**40
            variant.setdefault("usage", {}).update(seconds=1e30, output_tokens=10**40)
            variant.setdefault("overhead", {}).update(seconds=5e-324)
        data["run"]["elapsed_seconds"] = 1e308
        data["headline_metric_ids"] = ["correct", "tokens", "answer_seconds"]
        validate(data)
        for case in (data, self.one_arm_of(data)):
            output = render(case, "digest")
            self.assertIn("1 \u00d7 10\u2074\u2070", output)
            self.assertIn("2.8 \u00d7 10\u00b2\u2076 h", output)
            visible = re.sub(r'title="[^"]*"', "", output)
            self.assertIsNone(re.search(r"\d(?:[\d,]){24}", visible), "a long digit run shows outside a title")

    def one_arm_of(self, data):
        data = copy.deepcopy(data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        return data

    def test_comparison_row_adds_precision_when_rounding_hides_a_difference(self):
        self.assertEqual(row_step("percent", [98.86, 98.9]), 1)
        self.assertEqual(row_step("percent", [98.86, 99.4]), 0)
        self.assertEqual(row_step("percent", [98.861, 98.864]), 2)
        self.assertEqual(row_step("percent", [75, 75, None]), 0)
        self.assertEqual(format_value("seconds", 188.44, 1), "3 min 8.4 s")
        self.data.pop("conclusion")
        metric = self.data["metrics"][0]
        metric.update(comparison_eligible=False)
        metric.pop("aggregation")
        for pair in ((98.86, 98.9), (98.86, 99.4)):
            for variant, value in zip(self.data["variants"], pair):
                variant["summary"][0].update(value=value, numerator=None)
            with self.subTest(pair=pair):
                row = re.search(r'<tr role="row"><th scope="row" role="rowheader"><strong>Correct test case verdicts</strong>.*?</tr>',
                                render(self.data, "digest"), re.S).group()
                shown = re.findall(r'data-label="[^"]*"><strong class="numeric"[^>]*>(.*?)</strong>', row)
                self.assertEqual(shown[1:], ["98.86%", "98.9%"] if pair[1] == 98.9 else ["98.9%", "99.4%"])

    def test_definitions_live_in_disclosure_once(self):
        """A comparison keeps each definition once, in its disclosure; a one-arm page has no disclosure, since
        each stat's tooltip says what it measures."""
        self.assertNotIn("metric-definitions", section(render(self.one_arm(), "digest"), "scores"))
        # A headline tile's info tooltip may quote the definition's first sentence; that is not a repeat.
        output = re.sub(r'<span class="tip[^"]*" role="tooltip"[^>]*>.*?</span>', "", render(self.data, "digest"))
        for metric in self.data["metrics"]:
            with self.subTest(metric=metric["id"]):
                self.assertEqual(output.count(metric["definition"]), 1)
                position = output.index(metric["definition"])
                opened = output.rindex('<details class="metric-definitions">', 0, position)
                self.assertNotIn("</details>", output[opened:position])
        for cell in re.findall(r"<td[^>]*>.*?</td>", section(output, "scores"), re.S):
            for metric in self.data["metrics"]:
                self.assertNotIn(metric["definition"], cell)

    def test_stat_tip_is_the_summary_and_the_direction_only(self):
        """Coverage and the author's per-value note stay out of a stat's tip; the words under the value show the
        coverage."""
        output = render(self.one_arm(), "digest")
        note = self.data["variants"][0]["summary"][0]["note"]
        self.assertNotIn(note, output)
        self.assertEqual(tips_in(section(output, "scores"))["stat-correct"],
                         ["Test cases where the review reaches the expected conclusion.", "Higher is better."])

    def test_methods_disclosure_counts_rules_and_omits_an_empty_list(self):
        output = render(self.data, "digest")
        methods = block(output, '<details class="methods" id="methods">', "</details>")
        self.assertIn("How these results were measured · 3 rules</summary>", methods)
        self.assertIn("Colours repeat each cell's label.", methods)
        self.assertIn("Parallel trial times cannot be added to get elapsed time.", methods)
        # A one-arm page has no methods disclosure and no results note: the counting rule belongs in a metric summary.
        one_arm = self.one_arm()
        one_arm["results_note"] = "A fictional counting rule for scope-leak."
        output = render(one_arm, "digest")
        scores = section(output, "scores")
        self.assertNotIn('id="methods"', scores)
        self.assertNotIn("How these results were measured", scores)
        self.assertNotIn("A fictional counting rule", output)
        self.assertNotIn("results-note", output)
        self.data["guardrails"] = self.data["guardrails"][:1]
        self.assertIn("measured · 1 rule</summary>", render(self.data, "digest"))

    def test_partial_coverage_is_named_in_words(self):
        data = self.one_arm()
        row = next(r for r in data["variants"][0]["results"] if r["scores"]["unsupported"] == 0)
        row["scores"]["unsupported"] = None
        next(r for r in data["variants"][0]["summary"] if r["metric_id"] == "unsupported")["denominator"] = 3
        validate(data)
        data["headline_metric_ids"] = ["correct"]
        stat = block(render(data, "digest"), 'data-metric="unsupported"', '</dd></div>')
        self.assertIn("Sum over 3 graded trials", stat)
        self.assertIn('<span class="partial">1 trial without a value · test case '
                      '<a href="#case-missing-check">missing-check</a></span>', stat)
        # As a headline tile the metric leaves the stat grid, so the tile names the missing trial itself.
        data["headline_metric_ids"] = ["correct", "unsupported"]
        tile = block(section(render(data, "digest"), "summary"), '<dt>False <span class="label-end">findings', "</div>")
        self.assertIn('<dd class="tile-note"><span class="partial">1 trial without a value · test case '
                      '<a href="#case-missing-check">missing-check</a></span></dd>', tile)

    def test_run_totals_mark_missing_scope_once(self):
        scores = section(render(self.data, "digest"), "scores")
        totals = block(scores, '<div class="results-group" id="usage">', "</table>")
        self.assertIn('<th scope="row" role="rowheader">Summed trial time</th>', totals)
        self.assertIn('<span class="numeric" title="8,400">8.4K</span>', totals)
        self.assertNotIn("best-possible", totals)
        self.assertIn("Summed trial time adds up each trial's own time; when trials run in parallel, the summed "
                      "trial time is more than the elapsed time of the run.", scores)
        self.assertNotIn("subscription usage", scores)
        for variant in self.data["variants"]:
            del variant["overhead"]
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        self.assertEqual(totals.count("Not recorded."), 1)
        self.assertIn('<tr data-scope="overhead" role="row"><td colspan="3" role="cell" class="unknown">Not recorded.</td></tr>', totals)
        self.assertNotIn('data-scope="overhead" data-resource=', totals)

    def test_list_price_total_shows_only_when_supplied(self):
        """`list_price_usd` adds a "Cost at API list prices" total with a constant tip, in dollars; without it
        the totals show no price, and an unknown price stays Unknown."""
        data = self.one_arm()
        self.assertNotIn("API list prices", section(render(data, "digest"), "scores"))
        data["variants"][0]["usage"]["list_price_usd"] = 41
        totals = section(render(data, "digest"), "scores")
        stat = block(totals, 'data-scope="usage" data-resource="list_price_usd"', "</div>")
        self.assertIn("Cost at API list prices", stat)
        self.assertIn('<dd class="tile-value"><span class="numeric" title="$41">$41.00</span></dd>', stat)
        self.assertIn('<span class="tip-line">What all trials would cost at API list prices.</span> '
                      '<span class="tip-line tip-direction">Lower is better.</span>', stat)
        self.assertNotIn('data-scope="overhead" data-resource="list_price_usd"', totals)
        data["variants"][0]["overhead"]["list_price_usd"] = 2.5
        totals = section(render(data, "digest"), "scores")
        overhead = block(totals, 'data-scope="overhead" data-resource="list_price_usd"', "</div>")
        self.assertIn("Setup and grading cost at API list prices", overhead)
        self.assertIn("What setup and grading would cost at API list prices.", overhead)
        self.assertIn("$2.50", overhead)
        # A comparison adds a row; the candidate's higher trial price is worse, and an unknown stays Unknown.
        self.data["variants"][0]["usage"]["list_price_usd"] = 40
        self.data["variants"][1]["usage"]["list_price_usd"] = 50
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        row = block(totals, 'data-scope="usage" data-resource="list_price_usd"', "</tr>")
        self.assertIn(">Cost at API list prices</th>", row)
        self.assertIn("$40.00", row)
        self.assertIn('<span class="delta delta-worse">', row)
        self.data["variants"][1]["usage"]["list_price_usd"] = None
        row = block(block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>"),
                    'data-scope="usage" data-resource="list_price_usd"', "</tr>")
        self.assertIn("Unknown", row)
        self.assertNotIn("delta-worse", row)

    def test_usage_with_only_a_list_price_still_shows_the_price(self):
        """Usage whose only known value is `list_price_usd` still counts as recorded: the totals show the price,
        and every other resource is Unknown."""
        data = self.one_arm()
        usage = data["variants"][0]["usage"]
        for key in list(usage):
            usage[key] = None
        usage["list_price_usd"] = 12
        scores = section(render(data, "digest"), "scores")
        stat = block(scores, 'data-scope="usage" data-resource="list_price_usd"', "</div>")
        self.assertIn("Cost at API list prices", stat)
        self.assertIn("$12.00", stat)
        usage["list_price_usd"] = None
        self.assertNotIn('data-resource="list_price_usd"', section(render(data, "digest"), "scores"))

    def test_list_price_is_validated_like_the_other_resources(self):
        for scope in ("usage", "overhead"):
            for bad in (-1, "41", True, float("inf")):
                data = self.one_arm()
                data["variants"][0].setdefault(scope, {})["list_price_usd"] = bad
                with self.subTest(scope=scope, bad=bad), self.assertRaisesRegex(ValueError, "list_price_usd"):
                    render(data, "digest")
            data = self.one_arm()
            data["variants"][0].setdefault(scope, {})["list_price_usd"] = None
            render(data, "digest")

    def test_scores_section_has_no_conclusion_text_and_keeps_group_order(self):
        data = self.add_tokens_metric(self.data)
        data["grader_validation"] = [{"id": "judge", "grader": "Fictional judge", "reference": "Owner labels",
                                      "n": 40, "raw_agreement": 0.9, "majority_floor": 0.8, "kappa": 0.5,
                                      "positive_agreement": 0.7, "negative_agreement": 0.95,
                                      "positive_label": "defect"}]
        scores = section(render(data, "digest"), "scores")
        self.assertNotIn(data["conclusion"]["text"], scores)
        order = [scores.index(marker) for marker in ('id="quality"', 'id="grader-agreement"', 'id="cost"',
                                                     'id="usage"', 'id="methods"')]
        self.assertEqual(order, sorted(order))
        self.assertIn("<caption>Cost per trial for each version</caption>", scores)
        cost = block(scores, 'id="cost"', "</table>")
        self.assertNotIn("best-possible", cost)

    # Phone layout (adapt): stack tables turn into cards below 700 px through CSS and data-label.

    def grader(self):
        return {"id": "judge-a", "grader": "Fictional judge", "reference": "Owner labels", "n": 40,
                "raw_agreement": 0.9, "majority_floor": 0.8, "kappa": 0.5,
                "positive_agreement": 0.7, "negative_agreement": 0.95, "positive_label": "defect"}

    def test_comparison_cells_carry_their_column_label(self):
        self.data["grader_validation"] = [self.grader()]
        scores = section(render(self.data, "digest"), "scores")
        labels = [v["label"] for v in self.data["variants"]]
        tables = re.findall(r'<table class="[^"]*stack-table[^"]*".*?</table>', scores, re.S)
        self.assertEqual(len(tables), 3)  # quality comparison, grader agreement, run totals
        for table in tables:
            heads = re.findall(r'<th scope="col" role="columnheader"[^>]*>(.*?)</th>',
                               block(table, "<thead", "</thead>"))
            for row in re.findall(r'<tr[^>]*role="row"[^>]*>(.*?)</tr>', block(table, "<tbody", "</tbody>"), re.S):
                if row.startswith('<th colspan'):
                    continue
                self.assertTrue(row.startswith('<th scope="row" role="rowheader">'), row[:80])
                self.assertNotIn("data-label", row[:row.index("</th>")])
                cells = re.findall(r'<td role="cell"[^>]* data-label="([^"]*)">', row)
                self.assertEqual(cells, heads[1:], row[:80])
        self.assertIn(f'data-label="{labels[1]}"', tables[0])

    def test_column_label_stays_inert_in_data_label(self):
        self.data["variants"][1]["label"] = 'x" onmouseover="alert(1) <b>y</b>'
        scores = section(render(self.data, "digest"), "scores")
        self.assertIn('data-label="x&quot; onmouseover=&quot;alert(1) &lt;b&gt;y&lt;/b&gt;"', scores)
        self.assertNotIn("<b>y</b>", scores)
        self.assertNotIn('" onmouseover="', scores)

    def test_stackable_tables_keep_table_roles(self):
        self.data["grader_validation"] = [self.grader()]
        scores = section(render(self.data, "digest"), "scores")
        for table in re.findall(r'<table class="[^"]*stack-table[^"]*".*?</table>', scores, re.S):
            self.assertRegex(table, r'^<table class="[^"]*" role="table"')
            self.assertIn('<thead role="rowgroup"><tr role="row">', table)
            self.assertIn('<tbody role="rowgroup">', table)
            self.assertNotRegex(table, r"<tr(?![^>]*role=\"row\")[ >]")
            self.assertNotRegex(table, r'<th scope="col"(?! role="columnheader")')
            self.assertNotRegex(table, r"<td(?![^>]*role=\"cell\")[ >]")

    def test_run_totals_mark_each_candidate_difference(self):
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        row = block(totals, 'data-scope="usage" data-resource="seconds"', "</tr>")
        cells = row.split("<td")[1:]
        self.assertNotIn("delta", cells[0])
        self.assertIn('<span class="delta delta-worse"><svg class="glyph"', cells[1])
        self.assertIn("Worse · 31% more than baseline</span>", cells[1])
        cached = block(totals, 'data-resource="cached_input_tokens"', "</tr>")
        self.assertIn('class="delta delta-context"', cached)
        self.assertNotIn("Worse", cached)
        overhead = block(totals, 'data-scope="overhead" data-resource="seconds"', "</tr>")
        self.assertIn('<span class="delta delta-same">Same as baseline</span>', overhead)

    def test_run_totals_lower_usage_reads_better(self):
        self.data["variants"][1]["usage"]["seconds"] = 42
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        row = block(totals, 'data-scope="usage" data-resource="seconds"', "</tr>")
        self.assertIn('class="delta delta-better"', row)
        self.assertIn("Better · 50% less than baseline", row)

    def stopped_candidate(self):
        """A fictional candidate stopped after 2 of 4 trials, so its sums are lower but not comparable."""
        data = self.data
        data["run"]["status"] = "incomplete"
        data["conclusion"] = {"status": "incomplete", "text": "Fictional run stopped early."}
        candidate = data["variants"][1]
        candidate.update(status="incomplete", completed=2, results=candidate["results"][:2])
        candidate["usage"] = {key: value // 4 for key, value in candidate["usage"].items()}
        for row in candidate["summary"]:
            row.update(value=None, numerator=None, denominator=None)
            row.pop("note", None)
        return data

    def assert_no_cost_verdict(self, output):
        totals = block(section(output, "scores"), 'id="usage"', "</table>")
        start = output.index('<dt>Time and input <span class="label-end">tokens<')
        tile = output[start:output.index("</div>", start)]
        for part in (totals, tile):
            self.assertNotIn("Better", part)
            self.assertNotIn("Worse", part)
            self.assertNotIn("delta-better", part)
            self.assertNotIn("delta-worse", part)
            self.assertNotIn("% less", part)
        return totals, tile

    def test_cost_differences_need_a_complete_candidate(self):
        totals, tile = self.assert_no_cost_verdict(render(self.stopped_candidate(), "digest"))
        self.assertIn('<span class="delta delta-context delta-issue">Not comparable: candidate incomplete</span>', totals)
        self.assertIn("Not comparable: candidate incomplete", tile)

    def test_cost_differences_need_the_same_trials(self):
        candidate = self.data["variants"][1]
        candidate["results"][-1]["trial"] = 2
        candidate["usage"]["seconds"] = 42
        self.data["conclusion"] = {"status": "inconclusive", "text": "Fictional trial sets differ."}
        output = render(self.data, "digest")
        totals, _ = self.assert_no_cost_verdict(output)
        self.assertIn("Not comparable: different trial sets", totals)

    def test_seconds_suffix_drop_is_linear_and_exact(self):
        from report_format import display_label
        for label, expected in (("Time (seconds) ", "Time"), ("Time (SEC)", "Time"), ("Time  (s)", "Time"),
                                ("(seconds)", "(seconds)"), ("Time (ms)", "Time (ms)"), ("Times", "Times")):
            with self.subTest(label=label):
                self.assertEqual(display_label({"label": label, "unit": "seconds"}), expected)
        label = "x" + " " * 200_000 + "x"
        started = time.perf_counter()
        self.assertEqual(display_label({"label": label, "unit": "seconds"}), label)
        self.data["metrics"].append({"id": "spaces", "label": label + " (s)", "definition": "Fictional time.",
                                     "unit": "seconds", "aggregation": "mean_per_trial", "direction": "lower",
                                     "comparison_eligible": False})
        render(self.data, "digest")
        self.assertLess(time.perf_counter() - started, 1.0)

    def test_run_totals_never_compute_a_difference_from_an_unknown(self):
        self.data["variants"][0]["usage"]["seconds"] = None
        self.data["variants"][1]["usage"]["input_tokens"] = None
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        time = block(totals, 'data-scope="usage" data-resource="seconds"', "</tr>")
        self.assertIn('<span class="delta delta-unknown">Difference unknown</span>', time)
        self.assertNotIn("%", time)
        tokens = block(totals, 'data-scope="usage" data-resource="input_tokens"', "</tr>")
        self.assertNotIn("delta", tokens)
        self.assertIn("Unknown", tokens)

    def test_run_totals_handle_a_zero_baseline_and_huge_values(self):
        self.data["variants"][0]["usage"]["output_tokens"] = 0
        self.data["variants"][0]["usage"]["input_tokens"] = 10**40
        self.data["variants"][1]["usage"]["input_tokens"] = 3 * 10**40
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        output = block(totals, 'data-resource="output_tokens"', "</tr>")
        self.assertIn("Worse · more than baseline", output)
        self.assertIn("Worse · 200% more than baseline", block(totals, 'data-resource="input_tokens"', "</tr>"))

    def test_a_huge_difference_shows_as_a_power_of_ten(self):
        self.data["variants"][0]["usage"].update(input_tokens=5, cached_input_tokens=0)
        self.data["variants"][1]["usage"]["input_tokens"] = 10**308
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        self.assertIn("Worse \u00b7 2 \u00d7 10\u00b3\u2070\u2079% more than baseline",
                      block(totals, 'data-resource="input_tokens"', "</tr>"))

    def test_a_cut_that_leaves_a_value_never_reads_as_a_full_cut(self):
        self.data["variants"][0]["usage"].update(input_tokens=100000, cached_input_tokens=0)
        self.data["variants"][1]["usage"].update(input_tokens=100, cached_input_tokens=0)
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        row = block(totals, 'data-resource="input_tokens"', "</tr>")
        self.assertIn("Better \u00b7 over 99% less than baseline", row)
        self.assertNotIn("100% less", row)
        self.data["variants"][1]["usage"].update(input_tokens=0, cached_input_tokens=0)
        totals = block(section(render(self.data, "digest"), "scores"), 'id="usage"', "</table>")
        self.assertIn("100% less than baseline", block(totals, 'data-resource="input_tokens"', "</tr>"))

    def test_grids_size_to_their_content(self):
        """The tiles of a Results group sit on four equal tracks from 1200 px and two below that, so a line that
        wraps keeps the columns of the line above; the totals note fills the row beside the table; two versions
        pair up. The checks ignore how a formatter breaks a long value over lines."""
        css = (ROOT / "assets/report.css").read_text()
        stat_grid = " ".join(block(css, ".stat-grid {", "}").split())
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr));", stat_grid)
        self.assertIn("gap: 0 var(--space-6);", stat_grid)
        self.assertNotIn("auto-fit", stat_grid)
        self.assertNotIn("auto-fill", stat_grid)
        wide = " ".join(css[css.index(".stat-grid {"):].split())
        self.assertIn("@media (min-width: 1200px) { .stat-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }",
                      wide)
        self.assertIn(".totals-body > .note {", css)
        self.assertNotIn("#usage .table-wrap", css)
        phone = css[css.index("@media (max-width: 700px)"):]
        self.assertIn(".stack-table.pair tbody > tr {\n    display: grid;", phone)
        self.assertIn(".stat:last-child:nth-child(odd)", phone)
        output = render(self.data, "digest")
        self.assertIn('<div class="totals-body"><div class="table-wrap">', output)
        self.assertIn("comparison-table metrics stack-table has-best pair", output)
        self.assertIn('<table class="totals-table stack-table pair"', output)
        self.data["variants"].append(copy.deepcopy(self.data["variants"][1]) | {"id": "third", "label": "Third"})
        self.assertNotIn(" pair", block(render(self.data, "digest"), '<table class="comparison-table', ">"))

    def test_one_arm_totals_are_a_stat_row_without_table_scaffolding(self):
        """One version needs no version column, no group rows and no table: four totals, then one line per
        scope that has no values."""
        data = self.one_arm()
        for variant in data["variants"]:
            variant.pop("overhead", None)
        scores = section(render(data, "digest"), "scores")
        totals = scores[scores.index('id="usage"'):]
        self.assertNotIn("<table", totals)
        self.assertNotIn("scope-row", totals)
        self.assertNotIn("delta", totals)
        # One scope has values, so the group heading names the row and no caption repeats it.
        self.assertIn('<h3 class="label">Totals for the whole run</h3><dl class="stat-grid totals-grid">', totals)
        # A complete run's elapsed time opens the row, so the summed time's tip compares with a number on the page.
        self.assertEqual(dt_labels(totals),
                         ["Elapsed time", "Summed trial time", "Input tokens", "Cached input (part of input)",
                          "Output tokens"])
        self.assertIn('<dd class="tile-value"><span class="numeric" title="202 s">3 min 22 s</span></dd>', totals)
        self.assertEqual(tips_in(totals)["total-elapsed"],
                         ["Time on the clock from the start to the end of the run, including setup and grading.",
                          "The run&#x27;s time limit shows under the elapsed time."])
        # The time limit stays beside the elapsed time after a complete run.
        self.assertIn('<dd class="tile-value"><span class="numeric" title="202 s">3 min 22 s</span></dd>'
                      '<dd class="tile-sub"><span class="tile-words">of a 20 min limit</span></dd></div>', totals)
        self.assertIn('<p class="totals-missing" data-scope="overhead">Setup and grading overhead: not recorded.</p>',
                      totals)
        self.assertEqual(totals.count("not recorded"), 1)
        # Each total says what it adds up in its tooltip; no note sits under the totals. Summed trial time names
        # parallel trials only when it is more than the elapsed time on the page.
        self.assertEqual(tips_in(totals)["total-usage-seconds"], ["Each trial&#x27;s own time added together."])
        for summed, elapsed, parallel in ((84, 202, False), (202, 202, False), (500, 202, True), (500, None, False)):
            data["variants"][0]["usage"]["seconds"] = summed
            data["run"]["elapsed_seconds"] = elapsed
            with self.subTest(summed=summed, elapsed=elapsed):
                tip = tips_in(render(data, "digest"))["total-usage-seconds"]
                self.assertEqual(tip, ["Each trial&#x27;s own time added together."] + (
                    ["Trials ran in parallel, so the summed trial time is more than the elapsed time "
                     "of the run."] if parallel else []))
        data["variants"][0]["usage"]["seconds"], data["run"]["elapsed_seconds"] = 84, 202
        self.assertEqual(totals.count('role="tooltip"'), 5)
        self.assertNotIn('class="note"', totals)
        self.assertNotIn("Summed trial time adds up", scores)
        self.assertNotIn("Each candidate cell names its difference", scores)
        # With values in both scopes, each row is captioned by its scope.
        data["variants"][0]["overhead"] = {"input_tokens": 10, "output_tokens": 5}
        totals = section(render(data, "digest"), "scores")
        self.assertIn('<p class="stat-caption">Trials</p>', totals)
        self.assertNotIn("Evaluated workflow", totals)
        self.assertIn('<p class="stat-caption">Setup and grading overhead</p>', totals)
        self.assertIn('id="tip-total-overhead-input_tokens"', totals)
        # The overhead row names its own tiles and says what setup and grading used, not the trials' words.
        overhead = totals[totals.index('data-scope="overhead"'):]
        self.assertEqual(dt_labels(overhead),
                         ["Setup and grading time", "Setup and grading input tokens", "Setup and grading cached input",
                          "Setup and grading output tokens"])
        self.assertNotIn("Summed trial time", overhead)
        tips = {k[len("total-"):]: v for k, v in tips_in(totals).items() if k.startswith("total-")}
        for key in ("seconds", "input_tokens", "cached_input_tokens", "output_tokens"):
            self.assertNotEqual(tips[f"overhead-{key}"], tips[f"usage-{key}"], key)
            self.assertIn("setup and grading", tips[f"overhead-{key}"][0].lower(), key)
        # The elapsed time spans both scopes, so it gets a row of its own before the captioned rows.
        self.assertIn('<h3 class="label">Totals for the whole run</h3><dl class="stat-grid totals-grid totals-elapsed">'
                      '<div class="tile stat" data-resource="elapsed">', totals)
        self.assertLess(totals.index('data-resource="elapsed"'), totals.index('<p class="stat-caption">Trials</p>'))
        self.assertEqual(totals.count('<dt>Elapsed <span class="label-end">time<'), 1)

    def test_elapsed_total_shows_only_for_a_complete_run_with_a_known_time(self):
        data = self.one_arm()
        data["run"]["elapsed_seconds"] = 7500
        totals = section(render(data, "digest"), "scores")
        self.assertIn('<span class="numeric" title="7,500 s">2 h 5 min</span>', totals)
        data["run"]["elapsed_seconds"] = None
        self.assertNotIn("Elapsed time", render(data, "digest"))
        # A run that is not complete shows its wall clock in the run line, so the totals do not repeat it.
        data["run"].update(status="incomplete", elapsed_seconds=300)
        data["conclusion"]["status"] = "incomplete"
        output = render(data, "digest")
        self.assertNotIn('data-resource="elapsed"', output)
        self.assertIn("5 min wall clock", output)
        # With no usage values the elapsed time still shows, alone, before the line that says so.
        data = self.one_arm()
        data["variants"][0].pop("usage", None)
        data["variants"][0].pop("overhead", None)
        totals = section(render(data, "digest"), "scores")
        self.assertIn('<dl class="stat-grid totals-grid totals-elapsed"><div class="tile stat" data-resource="elapsed">',
                      totals)
        self.assertIn("Trials: not recorded.", totals)
        # A comparison's totals table states the elapsed time once, in its note.
        output = section(render(self.data, "digest"), "scores")
        self.assertIn("Elapsed time of the whole run: 3 min 22 s of a 20 min limit, including setup and grading.",
                      output)
        # Without a known limit, neither the stat nor the note names one, and the tip does not point to it.
        self.data["budget"]["max_seconds"] = None
        output = section(render(self.data, "digest"), "scores")
        self.assertIn("Elapsed time of the whole run: 3 min 22 s, including setup and grading.", output)
        data = self.one_arm()
        data["budget"]["max_seconds"] = None
        totals = section(render(data, "digest"), "scores")
        elapsed = totals[totals.index('data-resource="elapsed"'):]
        elapsed = elapsed[:elapsed.index("</div>")]
        self.assertNotIn("limit", elapsed)
        self.assertNotIn("tile-sub", elapsed)
        # An 8-hour or 11-minute limit reads with "an".
        data["budget"]["max_seconds"] = 660
        self.assertIn('<dd class="tile-sub"><span class="tile-words">of an 11 min limit</span></dd>',
                      render(data, "digest"))

    def test_viewport_allows_safe_area_padding(self):
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
                      render(self.data, "digest"))

    def test_phone_css_has_no_fixed_table_floor(self):
        # A string guard for the phone regression (values behind a sideways scroll); not a layout proof.
        css = (ROOT / "assets/report.css").read_text()
        for floor in ("min-width: 155px", "min-width: 190px", "min-width: 44rem", "min-width: 11rem"):
            self.assertNotIn(floor, css)
        self.assertEqual(css.count("@media (max-width: 700px)"), 1)
        for rule in (".stack-table td[data-label]::before", "@media (pointer: coarse)",
                     ".table-wrap > .stack-table", "env(safe-area-inset-left)"):
            self.assertIn(rule, css)
        # Phone sizes come from the redefined type-scale tokens, never from a per-rule size.
        phone = css[css.index("@media (max-width: 700px)"):]
        self.assertNotIn("clamp(", css)
        self.assertNotRegex(phone, r"font-size:\s*[\d.]")


    def test_partial_coverage_names_the_metric_when_trials_do_not_show_the_gap(self):
        from report_format import partial_text
        metric = {"id": "found", "label": "Known defects <found>", "unit": "count"}
        variant = {"results": [{"case_id": "c1", "trial": 1, "status": "completed", "scores": {"found": 1}},
                               {"case_id": "c2", "trial": 1, "status": "completed", "scores": {"found": 0}}]}
        text = partial_text(variant, metric, {"denominator": 1})
        self.assertEqual(text, '<span class="partial">1 trial without a value for Known defects &lt;found&gt;</span>')
        variant["results"][1]["scores"]["found"] = None
        self.assertIn('<a href="#case-c2">c2</a>', partial_text(variant, metric, {"denominator": 1}))
        self.assertEqual(partial_text(variant, metric, {"denominator": 2}), "")

if __name__ == "__main__":
    unittest.main()
