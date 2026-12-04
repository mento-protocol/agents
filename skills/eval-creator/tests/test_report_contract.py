"""Contract tests for the optional presentation fields. All data is fictional."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_schema import validate
from report_schema_extras import STRUCTURED_KEYS, outcome_metric_id


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())

    def conclusion(self):
        return self.data["conclusion"]

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            validate(self.data)

    def test_demo_validates_with_and_without_new_fields(self):
        validate(self.data)
        render(self.data, "digest")
        for key in STRUCTURED_KEYS:
            del self.conclusion()[key]
        validate(self.data)
        del self.data["conclusion"]
        validate(self.data)

    def test_long_text_without_structured_fields_has_no_limit(self):
        for key in STRUCTURED_KEYS:
            del self.conclusion()[key]
        self.conclusion()["text"] = "x" * 2000
        validate(self.data)

    def test_learnings_count_as_a_structured_key(self):
        """Learnings alone limit `text` to 600 characters, as the other structured rows do."""
        self.assertIn("learnings", STRUCTURED_KEYS)
        for key in STRUCTURED_KEYS:
            del self.conclusion()[key]
        self.conclusion()["learnings"] = ["A fictional learning."]
        self.conclusion()["text"] = "x" * 600
        validate(self.data)
        self.conclusion()["text"] = "x" * 601
        self.reject("conclusion.text: expected at most 600 characters with structured rows")

    def test_learning_length(self):
        self.conclusion()["learnings"] = ["x" * 300]
        validate(self.data)
        self.conclusion()["learnings"] = ["x" * 301]
        self.reject(r"conclusion.learnings\[0\]: expected at most 300 characters")
        self.conclusion()["learnings"] = ["   "]
        self.reject("expected nonempty text")

    def test_headline_metric_ids(self):
        for bad in ([], ["correct", "found", "missed", "unsupported", "correct"], ["nope"],
                    ["correct", "correct"], "correct", None, [1]):
            self.data["headline_metric_ids"] = bad
            self.reject("headline_metric_ids: use 1 to 4 unique metric IDs from metrics")
        self.data["headline_metric_ids"] = ["correct", "found"]
        validate(self.data)
        self.data["headline_metric_ids"] = ["correct", "found", "missed", "unsupported"]
        validate(self.data)

    def test_outcome_metric_default_and_override(self):
        self.assertEqual(outcome_metric_id(self.data), "correct")
        self.data["outcome_metric"] = "correct"
        validate(self.data)
        self.data["outcome_metric"] = "unknown"
        self.reject("outcome_metric: unknown metric")
        self.data["outcome_metric"] = 3
        self.reject("outcome_metric: unknown metric")
        for bad in ("found", "missed"):
            self.data["outcome_metric"] = bad
            self.reject("outcome_metric: use a higher-is-better binary_mean percent or fraction metric")

    def test_non_binary_percent_metric_cannot_be_the_outcome_metric(self):
        self.data["metrics"][0]["aggregation"] = "mean_per_trial"
        self.data["outcome_metric"] = "correct"
        self.reject("outcome_metric: use a higher-is-better")

    def lower_first(self):
        rate = copy.deepcopy(self.data["metrics"][0])
        rate.update(id="error_rate", label="Error rate", direction="lower")
        self.data["metrics"].insert(0, rate)
        for variant in self.data["variants"]:
            row = copy.deepcopy(variant["summary"][0])
            row["metric_id"] = "error_rate"
            variant["summary"].insert(0, row)
            for trial in variant["results"]:
                trial["scores"]["error_rate"] = 1 - trial["scores"]["correct"]
            for r in variant["summary"][:1]:
                r["numerator"] = sum(t["scores"]["error_rate"] for t in variant["results"])
                r["value"] = r["numerator"] / r["denominator"] * 100

    def test_lower_or_context_rate_is_never_the_outcome_metric(self):
        self.lower_first()
        validate(self.data)
        self.assertEqual(outcome_metric_id(self.data), "correct")
        self.data["outcome_metric"] = "error_rate"
        self.reject("outcome_metric: use a higher-is-better binary_mean percent or fraction metric")
        self.data["metrics"][0]["direction"] = "context"
        self.reject("outcome_metric: use a higher-is-better")

    def test_no_higher_binary_rate_means_no_outcome_metric(self):
        self.data["metrics"][0]["direction"] = "lower"
        self.assertIsNone(outcome_metric_id(self.data))
        self.reject("conclusion.failures: needs an outcome metric")
        del self.conclusion()["failures"]
        validate(self.data)

    def test_failure_must_name_a_failed_trial_of_the_outcome_metric(self):
        self.lower_first()
        # "clean-change" passes on the outcome metric. Its error_rate score is 0, which a naive reading would call a failure.
        self.conclusion()["failures"] = [
            {"variant_id": "baseline", "case_id": "clean-change", "kind": "fair-failure", "cause": "x"}]
        self.reject(r"conclusion.failures\[0\]: no failed trial for this case")

    def test_metric_group(self):
        for bad in ("speed", None, 1, ""):
            self.data["metrics"][1]["group"] = bad
            self.reject(rf"metrics\[{self.data['metrics'][1]['id']}\]\.group: use quality or cost")
        for good in ("quality", "cost"):
            self.data["metrics"][1]["group"] = good
            validate(self.data)

    def test_failure_references_and_kinds(self):
        failures = self.conclusion()["failures"]
        for bad in ("ghost", ["plausible-noise"], {"id": 1}, 3, None):
            failures[0]["case_id"] = bad
            self.reject(r"failures\[0\].case_id: unknown case")
        failures[0]["case_id"] = "plausible-noise"
        del failures[0]["variant_id"]
        self.reject(r"failures\[0\].variant_id: required when the report has more than one variant")
        for bad in ("ghost", ["candidate"], {"id": 1}, 3, None):
            failures[0]["variant_id"] = bad
            self.reject(r"failures\[0\].variant_id: unknown variant")
        failures[0]["variant_id"] = "candidate"
        for bad in ("fair", "defect", "fail", "pass", "", 3, None):
            failures[0]["kind"] = bad
            self.reject(r"failures\[0\].kind: expected fair-failure or case-defect")
        failures[0]["kind"] = "case-defect"
        validate(self.data)

    def test_failure_pair_must_be_unique_and_failed(self):
        failures = self.conclusion()["failures"]
        failures.append(dict(failures[0]))
        self.reject(r"failures\[2\]: duplicate variant and case")
        failures[2] = dict(failures[0], case_id="clean-change")
        self.reject(r"failures\[2\]: no failed trial for this case")
        failures[2] = dict(failures[0], case_id="scope-leak", variant_id="candidate")
        self.reject(r"failures\[2\]: no failed trial for this case")
        self.conclusion()["failures"] = []
        self.reject("conclusion.failures: expected at least 1 item")

    def test_one_arm_variant_id_is_optional_but_must_match(self):
        one = self.one_arm()
        one["conclusion"]["failures"] = [
            {"case_id": "scope-leak", "kind": "fair-failure", "cause": "The skill flagged code outside the change."}]
        validate(one)
        one["conclusion"]["failures"][0]["variant_id"] = "baseline"
        validate(one)
        one["conclusion"]["failures"][0]["variant_id"] = "candidate"
        with self.assertRaisesRegex(ValueError, "variant_id: unknown variant"):
            validate(one)

    def one_arm(self):
        one = copy.deepcopy(self.data)
        one["variants"] = one["variants"][:1]
        one["conclusion"] = {"status": "baseline-only", "text": "One run.", "limits": ["One trial per case."]}
        return one

    def test_length_limits_pass_at_the_limit_and_fail_above(self):
        failures = self.conclusion()["failures"]
        cases = [
            (lambda n: failures[0].__setitem__("cause", "c" * n), 240, r"failures\[0\].cause"),
            (lambda n: failures[0].__setitem__("action", "a" * n), 160, r"failures\[0\].action"),
            (lambda n: self.conclusion()["findings"][0].__setitem__("label", "l" * n), 40, r"findings\[0\].label"),
            (lambda n: self.conclusion()["findings"][0].__setitem__("text", "t" * n), 480, r"findings\[0\].text"),
            (lambda n: self.conclusion().__setitem__("limits", ["x" * n]), 240, r"limits\[0\]"),
            (lambda n: self.conclusion().__setitem__("next_steps", ["x" * n]), 200, r"next_steps\[0\]"),
            (lambda n: self.conclusion().__setitem__("text", "x" * n), 600, "conclusion.text"),
        ]
        for apply, limit, path in cases:
            apply(limit)
            validate(self.data)
            apply(limit + 1)
            self.reject(f"{path}: expected at most {limit} characters|conclusion.text: expected at most")
            apply(limit)
        self.assertEqual(len(self.conclusion()["text"]), 600)

    def test_item_counts(self):
        for key, top in (("learnings", 6), ("findings", 6), ("limits", 5), ("next_steps", 5)):

            def make(n):
                if key == "findings":
                    return [{"label": f"L{i}", "text": "t"} for i in range(n)]
                return [f"item {i}" for i in range(n)]
            self.conclusion()[key] = make(top)
            validate(self.data)
            for bad in (make(0), make(top + 1)):
                self.conclusion()[key] = bad
                self.reject(f"conclusion.{key}: expected 1 to {top} items")
            self.conclusion()[key] = make(1)

    def test_duplicate_finding_labels_differing_in_case_fail(self):
        self.conclusion()["findings"] = [{"label": "Cost", "text": "a"}, {"label": " cost ", "text": "b"}]
        self.reject(r"findings\[1\].label: duplicate label")

    def test_blank_and_wrong_types_fail(self):
        self.conclusion()["limits"] = ["   "]
        self.reject("expected nonempty text")
        self.conclusion()["limits"] = "one"
        self.reject("conclusion.limits: expected 1 to 5 items")
        self.conclusion()["limits"] = ["ok"]
        self.conclusion()["failures"][0]["cause"] = 5
        self.reject(r"failures\[0\].cause: expected nonempty text")


if __name__ == "__main__":
    unittest.main()
