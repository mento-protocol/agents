"""Regressions from the second-model review: unknown stays unknown, units and denominators are not guessed,
case changes need matching trials, and the case scan is linear. All data is fictional."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_cases import case_outcomes, group_of, legend
from report_cost import percent_text
from report_format import format_value, row_step
from report_schema import validate


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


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

    def test_a_case_change_needs_the_same_graded_trials(self):
        """The Results table calls these `Different trial sets`; the strip must not mark Fixed from them."""
        data = copy.deepcopy(self.data)
        data["variants"][1]["results"][0]["trial"] = 2
        data["conclusion"]["status"] = "inconclusive"
        validate(data)
        shown = {key: outcome["shown"] for key, outcome in case_outcomes(data).items()}
        self.assertEqual(shown["candidate", "scope-leak"], "pass")
        self.assertEqual(shown["candidate", "plausible-noise"], "regressed")

    def test_a_rate_with_counts_and_no_value_stays_unknown_in_the_tile(self):
        data = self.one_arm()
        data["headline_metric_ids"] = ["correct"]
        next(r for r in data["variants"][0]["summary"] if r["metric_id"] == "correct")["value"] = None
        validate(data)
        summary = section(render(data, "digest"), "summary")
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
        tile = section(render(data, "digest"), "summary")
        self.assertIn("3 of 4 cases fit", tile)
        data["variants"][0].update(status="incomplete", completed=3,
                                   results=[r for r in data["variants"][0]["results"] if r["case_id"] != "clean-change"])
        data["run"]["status"] = "incomplete"
        data["conclusion"] = {"status": "incomplete", "text": "One case did not run.",
                              "failures": data["conclusion"]["failures"]}
        for row in data["variants"][0]["summary"]:
            row["denominator"] = 3
            if row["numerator"] is not None:
                row.update(numerator=2, value=66.7)
        tile = section(render(data, "digest"), "summary")
        self.assertIn('<dd class="tile-sub">of 4 cases · ', tile)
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
        self.assertIn("Time and input tokens", section(render(data, "digest"), "summary"))

    def test_nonzero_values_that_round_to_zero_stay_apart(self):
        for unit in ("seconds", "usd", "ms", "percent", "custom"):
            with self.subTest(unit=unit):
                values = [0.00001, 0.00002]
                step = row_step(unit, values)
                self.assertEqual(len({format_value(unit, v, step) for v in values}), 2)
        self.assertEqual(format_value("seconds", 0.00001, 2), "0.00001 s")

    def test_one_scan_of_the_trial_rows_per_version(self):
        """Each version's rows are grouped by case once, not scanned once per case."""
        class Counting(list):
            scans = 0

            def __iter__(self):
                type(self).scans += 1
                return super().__iter__()

        data = copy.deepcopy(self.data)
        for variant in data["variants"]:
            variant["results"] = Counting(variant["results"])
        case_outcomes(data)
        self.assertLessEqual(Counting.scans, len(data["variants"]))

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
