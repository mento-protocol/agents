"""Regressions from the second-model review: unknown stays unknown, units and denominators are not guessed,
case changes need matching trials, and the case scan is linear. All data is fictional."""
import copy
import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_cases import case_outcomes, group_of, legend
from report_comparison import comparison
from report_cost import percent_text
from report_format import exact_number, format_value, row_step
from report_html import arm_labels, collapse_home
from report_schema import validate


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def results_card(output):
    """The first card of the Results section: key numbers, glossary, test case outcomes and failures."""
    start = output.index('<div class="verdict results-card">')
    ends = [i for i in (output.find(m, start) for m in ('<div class="results-group"', '<details class="methods"',
                                                         "</section>")) if i != -1]
    return output[start:min(ends)]


class ReportUnknownsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())
        self.data.pop("headline_metric_ids", None)

    def one_arm(self):
        data = copy.deepcopy(self.data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        return data

    def test_versions_with_different_trial_numbers_show_no_case_change(self):
        """The Results table calls these `Different trial sets`; the strip must not mark Fixed or Regressed."""
        data = copy.deepcopy(self.data)
        data["variants"][1]["results"][0]["trial"] = 2
        data["conclusion"]["status"] = "inconclusive"
        validate(data)
        shown = {outcome["shown"] for outcome in case_outcomes(data).values()}
        self.assertFalse(shown & {"regressed", "fixed"})

    def test_a_missing_grade_anywhere_removes_every_case_change(self):
        """Same trial keys, but one trial of one case is ungraded in each version: the table says Missing grades."""
        data = copy.deepcopy(self.data)
        ungraded = {"correct": None, "found": None, "unsupported": None, "missed": None}
        for variant in data["variants"]:
            variant.update(planned=5, completed=5)
            noise = next(r for r in variant["results"] if r["case_id"] == "plausible-noise")
            spare = dict(noise, trial=2, scores=dict(ungraded))
            if variant["id"] == "candidate":
                noise["scores"], spare["scores"] = dict(ungraded), noise["scores"]
            variant["results"].append(spare)
        data["conclusion"]["status"] = "inconclusive"
        validate(data)
        metric = next(m for m in data["metrics"] if m["id"] == "correct")
        self.assertEqual(comparison(data, data["variants"][1], metric), ("neutral", "Missing grades"))
        self.assertFalse({o["shown"] for o in case_outcomes(data).values()} & {"regressed", "fixed"})

    def test_ungraded_repetitions_in_both_versions_remove_every_case_change(self):
        """A second, ungraded repetition of every case: matching partial subsets do not show a fix or a regression."""
        data = copy.deepcopy(self.data)
        for variant in data["variants"]:
            variant.update(planned=8, completed=8)
            variant["results"] += [dict(r, trial=2, scores={k: None for k in r["scores"]}) for r in variant["results"]]
        data["conclusion"]["status"] = "inconclusive"
        validate(data)
        self.assertIn("regressed", {o["shown"] for o in case_outcomes(self.data).values()})
        self.assertFalse({o["shown"] for o in case_outcomes(data).values()} & {"regressed", "fixed"})

    def test_an_outcome_metric_without_comparison_eligibility_shows_no_case_change(self):
        """The Results table says Comparison not established; the strip must not announce Fixed or Regressed."""
        data = copy.deepcopy(self.data)
        outcome = next(m for m in data["metrics"] if m["id"] == "correct")
        self.assertIn("regressed", {o["shown"] for o in case_outcomes(data).values()})
        outcome["comparison_eligible"] = False
        data["conclusion"]["status"] = "inconclusive"
        validate(data)
        shown = {key: o["shown"] for key, o in case_outcomes(data).items()}
        self.assertFalse(set(shown.values()) & {"regressed", "fixed"})
        self.assertEqual(shown["candidate", "scope-leak"], "pass")
        outcome.pop("comparison_eligible")
        validate(data)
        self.assertFalse({o["shown"] for o in case_outcomes(data).values()} & {"regressed", "fixed"})

    def test_a_rate_with_counts_and_no_value_stays_unknown_in_the_tile(self):
        data = self.one_arm()
        data["headline_metric_ids"] = ["correct"]
        next(r for r in data["variants"][0]["summary"] if r["metric_id"] == "correct")["value"] = None
        validate(data)
        summary = results_card(render(data, "digest"))
        self.assertNotIn("3/4", summary)
        self.assertNotIn("75%", summary)
        self.assertIn("Unknown", section(render(data, "digest"), "scores"))

    def test_a_custom_denominator_is_not_read_as_a_trial_count(self):
        """Two labeled items behind four scored trials: the page must not claim two trials lack a value."""
        data = self.one_arm()
        data["metrics"].append({"id": "recall", "label": "Labeled recall", "definition": "Fictional recall.",
                                "unit": "percent", "aggregation": "labeled_recall", "direction": "higher",
                                "comparison_eligible": False})
        data["variants"][0]["summary"].append({"metric_id": "recall", "value": 50, "numerator": 1, "denominator": 2})
        for row in data["variants"][0]["results"]:
            row["scores"]["recall"] = 1
        validate(data)
        self.assertNotIn("without a value", render(data, "digest"))

    def test_a_unit_the_validator_does_not_check_never_derives_a_rate(self):
        data = self.one_arm()
        data["metrics"].append({"id": "mixed", "label": "Mixed case rate", "definition": "Fictional rate.",
                                "unit": "Percent", "aggregation": "binary_mean", "direction": "higher",
                                "comparison_eligible": False})
        data["variants"][0]["summary"].append({"metric_id": "mixed", "value": 90, "numerator": 1, "denominator": 2})
        for row in data["variants"][0]["results"]:
            row["scores"]["mixed"] = 1
        validate(data)
        scores = section(render(data, "digest"), "scores")
        self.assertIn("90%", scores)
        self.assertNotIn("50%", scores)

    def test_the_repair_tile_counts_fit_cases_only_when_every_case_is_settled(self):
        data = self.one_arm()
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        tile = results_card(render(data, "digest"))
        self.assertIn("3 of 4 test cases fit", tile)
        data["variants"][0].update(status="incomplete", completed=3,
                                   results=[r for r in data["variants"][0]["results"] if r["case_id"] != "clean-change"])
        data["run"]["status"] = "incomplete"
        data["conclusion"] = {"status": "incomplete", "text": "One case did not run.",
                              "failures": data["conclusion"]["failures"]}
        for row in data["variants"][0]["summary"]:
            row["denominator"] = 3
            if row["numerator"] is not None:
                row.update(numerator=2, value=66.7)
        tile = results_card(render(data, "digest"))
        self.assertIn('<dd class="tile-sub">of 4 test cases · ', tile)
        self.assertNotIn("cases fit", tile)

    def test_a_headline_metric_without_a_value_leaves_room_for_the_cost_tile(self):
        data = copy.deepcopy(self.data)
        data["metrics"].append({"id": "tokens", "label": "Tokens per trial", "definition": "Fictional mean tokens.",
                                "unit": "tokens", "aggregation": "mean_per_trial", "direction": "context",
                                "comparison_eligible": False})
        for variant in data["variants"]:
            variant["summary"].append({"metric_id": "tokens", "value": None, "numerator": None, "denominator": 4})
        data["headline_metric_ids"] = ["correct", "tokens"]
        validate(data)
        self.assertIn("Time and input tokens", results_card(render(data, "digest")))

    def test_nonzero_values_that_round_to_zero_stay_apart(self):
        for unit in ("seconds", "usd", "ms", "percent", "custom"):
            with self.subTest(unit=unit):
                values = [0.00001, 0.00002]
                step = row_step(unit, values)
                self.assertEqual(len({format_value(unit, v, step) for v in values}), 2)
        self.assertEqual(format_value("seconds", 0.00001, 2), "0.00001 s")

    def test_a_comparison_row_never_shows_two_different_values_as_one_text(self):
        """Seeded property: for any unit and any two different finite values, the row's step tells them apart."""
        rnd = random.Random(7)
        units = ("seconds", "usd", "ms", "percent", "tokens", "count", "fraction", "points", "requests")

        def value():
            kind = rnd.choice(("int", "small", "mid", "big", "negative"))
            if kind == "int":
                return rnd.randrange(0, 10 ** rnd.randrange(1, 40))
            if kind == "small":
                return rnd.uniform(0, 1) * 10 ** -rnd.randrange(0, 25)
            if kind == "mid":
                return round(rnd.uniform(0, 5000), rnd.randrange(0, 9))
            if kind == "big":
                return rnd.uniform(1, 10) * 10 ** rnd.randrange(10, 60)
            return -rnd.uniform(0, 10) * 10 ** rnd.randrange(-8, 40)

        checked = 0
        for _ in range(3000):
            unit, first, second = rnd.choice(units), value(), value()
            if rnd.random() < 0.5:
                second = first * (1 + rnd.uniform(1e-9, 1e-3)) if isinstance(first, float) else first + 1
            if first == second:
                continue
            step = row_step(unit, [first, second])
            checked += 1
            self.assertNotEqual(format_value(unit, first, step), format_value(unit, second, step), (unit, first, second))
        self.assertGreater(checked, 2500)

    def test_a_cost_per_trial_difference_stays_visible_in_the_results_row(self):
        data = copy.deepcopy(self.data)
        data["metrics"].append({"id": "cost", "label": "Cost per trial", "definition": "Fictional dollars.",
                                "unit": "usd", "aggregation": "mean_per_trial", "direction": "lower",
                                "comparison_eligible": True})
        for variant, cost in zip(data["variants"], (0.0001, 0.000149)):
            variant["summary"].append({"metric_id": "cost", "value": cost, "numerator": None, "denominator": 4})
        validate(data)
        row = section(render(data, "digest"), "scores")
        self.assertIn("$0.000149", row)
        self.assertIn("$0.0001<", row)

    def test_the_trial_rows_are_scanned_a_fixed_number_of_times_however_many_cases_there_are(self):
        """Rows are grouped by case once per version, not scanned once per case."""
        class Counting(list):
            scans = 0

            def __iter__(self):
                type(self).scans += 1
                return super().__iter__()

        def scans(extra_cases):
            data = copy.deepcopy(self.data)
            # An ineligible outcome metric ends the comparison early, so only the grouping scans the rows.
            next(m for m in data["metrics"] if m["id"] == "correct")["comparison_eligible"] = False
            for variant in data["variants"]:
                template = variant["results"][0]
                variant["results"] += [dict(template, case_id=f"extra-{n}") for n in range(extra_cases)]
                variant["results"] = Counting(variant["results"])
            data["dataset"]["cases"] += [dict(data["dataset"]["cases"][0], id=f"extra-{n}") for n in range(extra_cases)]
            Counting.scans = 0
            case_outcomes(data)
            return Counting.scans

        self.assertEqual(scans(0), scans(40))

    def test_a_denominator_the_validator_does_not_check_is_not_called_a_trial_count(self):
        for unit in ("items", "Count"):
            for arms in (1, 2):
                with self.subTest(unit=unit, arms=arms):
                    data = self.one_arm() if arms == 1 else copy.deepcopy(self.data)
                    data["metrics"].append({"id": "items", "label": "Items checked", "definition": "Fictional.",
                                            "unit": unit, "aggregation": "mean", "direction": "context",
                                            "comparison_eligible": False})
                    for variant in data["variants"]:
                        variant["summary"].append({"metric_id": "items", "value": 0.8, "numerator": 40, "denominator": 50})
                    data["headline_metric_ids"] = ["items"]
                    validate(data)
                    output = render(data, "digest")
                    self.assertNotIn("50 trials", output)
                    self.assertNotIn("50 graded trials", output)
                    if arms == 1:
                        # A one-arm page shows a tile's metric only in the tile; move it to Results to see it.
                        data["headline_metric_ids"] = ["correct"]
                        output = render(data, "digest")
                        self.assertNotIn("50 trials", output)
                    self.assertIn("40 / 50", output)

    def test_large_negative_values_use_a_power_of_ten_like_positive_ones(self):
        for unit, value in (("points", -10 ** 20), ("seconds", -10 ** 13), ("ms", -10 ** 20), ("percent", -10 ** 8)):
            with self.subTest(unit=unit):
                text = format_value(unit, value)
                self.assertIn("\u00d7 10", text)
                self.assertLess(len(text), 20)

    def test_a_value_below_the_twelve_place_cap_still_does_not_read_zero(self):
        self.assertEqual(exact_number(1e-13), "1 \u00d7 10\u207b\u00b9\u00b3")
        step = row_step("points", [1e-13, 2e-13])
        self.assertEqual(len({format_value("points", v, step) for v in (1e-13, 2e-13)}), 2)

    def test_the_shared_folder_is_not_a_home_folder(self):
        users = "/" + "Users"
        text, count = collapse_home(f"Saved to {users}/Shared/data/x.csv and {users}/alex/x.csv, {users}/Shared2/y")
        self.assertEqual(text, f"Saved to {users}/Shared/data/x.csv and ~/x.csv, ~/y")
        self.assertEqual(count, 2)

    def test_a_dash_inside_a_name_is_not_a_version_id_separator(self):
        def labels(ident, label):
            data = copy.deepcopy(self.data)
            data["variants"][0].update(id=ident, label=label)
            data["baseline_id"] = ident
            return arm_labels(data)[ident]
        self.assertEqual(labels("A", "A-Team prompt"), "A-Team prompt")
        self.assertEqual(labels("B", "B-52 tuned"), "B-52 tuned")
        self.assertEqual(labels("A", "A\u2013Z sort"), "A\u2013Z sort")
        self.assertEqual(labels("A", "A - vanilla"), "vanilla")
        self.assertEqual(labels("B", "B: tuned"), "tuned")

    def test_an_incomplete_version_shows_no_case_change(self):
        """The Results table says Candidate incomplete; the strip must not mark Fixed or Regressed beside it."""
        data = copy.deepcopy(self.data)
        candidate = data["variants"][1]
        candidate.update(status="incomplete", completed=3, results=candidate["results"][:3])
        data["run"]["status"] = "incomplete"
        data["conclusion"] = {"status": "incomplete", "text": "One trial did not run."}
        for row in candidate["summary"]:
            row.update(numerator=None if row["numerator"] is None else 2, value=None, denominator=3)
        validate(data)
        shown = {outcome["shown"] for outcome in case_outcomes(data).values()}
        self.assertFalse(shown & {"regressed", "fixed"})

    def test_a_decrease_under_a_percent_reads_under_1_percent(self):
        self.assertEqual(percent_text(1000, 1001), "under 1%")
        self.assertEqual(percent_text(1000, 999), "under 1%")
        self.assertEqual(percent_text(1000, 2000), "100%")

    def test_group_of_puts_a_partly_graded_case_with_the_not_graded(self):
        self.assertEqual(group_of(["pass", "not-run"]), "not-run")
        self.assertEqual(group_of(["pass", "pass"]), "passed")
        self.assertEqual(group_of(["pass", "fail"]), "failed")

    def test_the_legend_keeps_pass_when_no_case_passed(self):
        outcomes = {("a", "x"): {"shown": "fail"}, ("a", "y"): {"shown": "fail"}}
        html = legend({}, outcomes, "a")
        self.assertIn("outcome-pass", html)
        self.assertIn("Pass 0", html)
        self.assertIn("Fail 2", html)


if __name__ == "__main__":
    unittest.main()
