"""Case outcomes: row marks, failures-first groups, the outcome strip and the hidden case controls."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_cases import GLYPHS, case_outcomes, row_count
from report_schema import validate
from report_script import REPORT_SCRIPT


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def strip(output):
    start = output.index('<nav class="outcome-strip"')
    return output[start:output.index("</nav>", start)]


def group(output, key):
    dataset = section(output, "dataset")
    start = dataset.index(f'data-case-group="{key}"')
    end = dataset.find('<div class="case-group"', start)
    return dataset[start:end if end != -1 else None]


def page_body(output):
    """The rendered markup without the stylesheet and the constant script, which name the same classes."""
    return output[output.index("<body>"):output.index("<script>")]


def row_ids(html):
    return re.findall(r'<details class="case" id="case-([^"]+)">', html)


class ReportCasesTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())

    def one_arm(self, failures=False):
        """The demo's baseline alone. scope-leak is its only failed case."""
        data = copy.deepcopy(self.data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        kept = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        if failures and kept:
            data["conclusion"]["failures"] = kept
        else:
            data["conclusion"].pop("failures")
        return data

    def test_one_arm_lists_the_failure_first_then_passes_in_dataset_order(self):
        output = render(self.one_arm(), "digest")
        self.assertEqual(row_ids(group(output, "failed")), ["scope-leak"])
        self.assertEqual(row_ids(group(output, "passed")), ["missing-check", "plausible-noise", "clean-change"])
        self.assertIn('<h3 class="case-group-title">Failed · 1</h3>', output)
        self.assertIn('<h3 class="case-group-title">Passed · 3</h3>', output)
        self.assertNotIn("need repair", section(output, "dataset"))
        failed = group(output, "failed")
        self.assertRegex(failed, r'<summary><span class="outcome outcome-fail"><svg [^>]*>.*?</svg>Fail</span>'
                                 r'<strong class="case-id">scope-leak</strong>')
        self.assertNotIn('data-case-group="not-run"', output)

    def test_tags_leave_the_row_and_the_body_lists_every_tag(self):
        """Tags such as `group:` are internal labels: the collapsed row shows none; the opened row lists all."""
        data = self.one_arm()
        data["dataset"]["cases"][0]["tags"] = ["group: hard", "pattern: fictional/long-pattern-name", "time limit: 40 min"]
        data["dataset"]["cases"][1]["tags"] = ["only"]
        output = render(data, "digest")
        first = output[output.index('id="case-scope-leak"'):]
        first = first[:first.index("</details>")]
        summary = first[:first.index("</summary>")]
        self.assertNotIn("tag", summary)
        self.assertNotIn("group: hard", summary)
        body = first[first.index('<div class="case-content">'):]
        self.assertIn('<div class="case-tags"><p class="label">Tags</p><p class="tags"><span class="tag">group: hard</span>'
                      '<span class="tag">pattern: fictional/long-pattern-name</span>'
                      '<span class="tag">time limit: 40 min</span></p></div>', body)
        single = output[output.index(f'id="case-{data["dataset"]["cases"][1]["id"]}"'):]
        single = single[:single.index("</details>")]
        self.assertIn('<div class="case-tags"><p class="label">Tags</p><p class="tags"><span class="tag">only</span>'
                      '</p></div>', single)
        self.assertNotIn("tag-more", output)

    def test_strip_has_one_linked_cell_per_case_in_dataset_order(self):
        output = render(self.one_arm(), "digest")
        cells = re.findall(r'<a class="outcome-cell outcome-([a-z-]+)" href="#case-([^"]+)"', strip(output))
        self.assertEqual([c[1] for c in cells], [c["id"] for c in self.data["dataset"]["cases"]])
        self.assertEqual([c[0] for c in cells], ["fail", "pass", "pass", "pass"])
        for _, ident in cells:
            self.assertIn(f'id="case-{ident}"', output)
        legend = re.findall(r'<span class="legend-item outcome-([a-z-]+)"><svg[^>]*>.*?</svg>([^<]+)</span>', strip(output))
        self.assertEqual(legend, [("pass", "Pass 3"), ("fail", "Fail 1")])
        # A one-version strip has no caption: the legend and the terms row say what each mark means.
        self.assertNotIn("outcome-source", strip(output))
        self.assertNotIn("score.", strip(output))
        self.assertLess(output.index('class="outcome-strip"'), output.index('id="conclusion"'))
        self.assertIn('class="outcome-strip"', section(output, "scores"))

    def test_cell_tip_shows_id_outcome_title_and_reviewed_cause_without_a_title_attribute(self):
        data = self.one_arm(failures=True)
        output = strip(render(data, "digest"))
        self.assertNotIn("title=", output)
        failure = data["conclusion"]["failures"][0]
        cell = output[output.index(f'href="#case-{failure["case_id"]}"'):]
        cell = cell[:cell.index("</a>")]
        self.assertIn('aria-describedby="tip-cell-0-0"', cell)
        self.assertIn('<span class="tip cell-tip" role="tooltip" id="tip-cell-0-0">'
                      f'<span class="cell-tip-head">{failure["case_id"]} · Fair failure</span>', cell)
        self.assertIn(f'<span class="cell-tip-line">{failure["cause"]}</span></span>', cell)
        # The link's own name keeps the ID and the outcome in hidden text; the tip only describes it.
        self.assertIn(f'<span class="outcome-cell-id">{failure["case_id"]}</span>'
                      '<span class="visually-hidden">: Fair failure</span>', cell)
        passed = output[output.index('href="#case-missing-check"'):]
        passed = passed[:passed.index("</a>")]
        self.assertEqual(passed.count('class="cell-tip-line"'), 1)
        ids = re.findall(r'id="(tip-cell-[^"]+)"', strip(render(self.data, "digest")))
        self.assertEqual(len(ids), 2 * len(self.data["dataset"]["cases"]))
        self.assertEqual(len(set(ids)), len(ids))
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")
        self.assertIn(".outcome-cell:is(:hover, :focus-visible) > .cell-tip {\n  display: block;", css)

    def test_multi_arm_strip_rows_and_marks_keep_the_baseline_first(self):
        output = render(self.data, "digest")
        self.assertEqual(strip(output).count('<div class="outcome-row">'), 2)
        self.assertIn('Current /review <span class="outcome-row-count">3 of 4 pass</span>', strip(output))
        self.assertIn('Require a failure path <span class="outcome-row-count">3 of 4 pass</span>', strip(output))
        self.assertEqual(row_ids(group(output, "failed")), ["scope-leak", "plausible-noise"])
        self.assertEqual(row_ids(group(output, "passed")), ["missing-check", "clean-change"])
        summary = re.search(r'id="case-scope-leak"><summary><span class="case-marks">(.*?)</span><strong',
                            output).group(1)
        arms = re.findall(r'<span class="outcome-arm">([^<]+)</span>: ([^<]+)</span>', summary)
        # The candidate passes the case the baseline failed: that reads as Fixed, not as a plain Pass.
        self.assertEqual(arms, [("Current /review", "Fair failure"), ("Require a failure path", "Fixed")])
        legend = re.findall(r'<span class="legend-item outcome-([a-z-]+)">', strip(output))
        self.assertEqual(legend, ["pass", "fixed", "regressed", "fair-failure"])
        self.assertIn('"Fair failure" is the author\'s review of each failure.', strip(output))
        self.assertNotIn("case defect", strip(output).lower())

    def test_strip_counts_graded_cases_only(self):
        """A planned or partly graded run never reads as failures."""
        data = copy.deepcopy(self.data)
        data.pop("conclusion")
        data["run"].update(status="planned", elapsed_seconds=None)
        for variant in data["variants"]:
            variant.update(status="planned", completed=0, results=[])
            for row in variant["summary"]:
                row.update(value=None, numerator=None, denominator=None)
        validate(data)
        output = render(data, "digest")
        self.assertIn('Current /review <span class="outcome-row-count">Not graded</span>', strip(output))
        self.assertNotIn(" pass</span>", strip(output))
        one = copy.deepcopy(data)
        one["variants"] = one["variants"][:1]
        legend = re.findall(r'<span class="legend-item outcome-([a-z-]+)">', strip(render(one, "digest")))
        self.assertEqual(legend, ["not-run"])

    def test_strip_names_ungraded_cases_beside_the_pass_count(self):
        outcomes = case_outcomes(self.data)
        outcomes["candidate", "clean-change"] = dict(outcomes["candidate", "clean-change"], kind="not-run")
        self.assertEqual(row_count(self.data, outcomes, "baseline"), "3 of 4 pass")
        self.assertEqual(row_count(self.data, outcomes, "candidate"), "2 of 3 graded pass · 1 not graded")

    def test_review_turns_a_failure_into_fair_failure_or_case_defect_for_its_arm_only(self):
        data = self.one_arm(failures=True)
        output = render(data, "digest")
        self.assertIn('class="outcome-cell outcome-fair-failure" href="#case-scope-leak"', output)
        body = section(output, "dataset")
        self.assertIn('<p class="case-review">A review found a fair failure. '
                      '<a href="#failures">Read the cause and action</a></p>', body)
        # The cause shows once in the collapsed row, under the title, so the reader sees why without opening it.
        cause = data["conclusion"]["failures"][0]["cause"]
        self.assertEqual(body.count(cause), 1)
        self.assertIn(f'<span class="case-title">A valid defect outside the changed code</span>'
                      f'<span class="case-cause">{cause}</span></summary>', body)
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        output = render(data, "digest")
        self.assertIn('class="outcome-cell outcome-case-defect" href="#case-scope-leak"', output)
        self.assertRegex(group(output, "failed"), r'outcome-case-defect"><svg[^>]*>.*?</svg>Case defect</span>')
        self.assertIn("Case defect 1</span>", strip(output))
        # The opened row names the test case's `expected` the pass rule, the term the page defines.
        self.assertIn('<p class="label">Checks that decide a pass</p><pre>', body)
        self.assertNotIn("grading criteria", output)
        # On a comparison, each cause line in a collapsed row names the version that failed.
        compared = section(render(self.data, "digest"), "dataset")
        for variant_label, case_id in (("Current /review", "scope-leak"), ("Require a failure path", "plausible-noise")):
            row = compared[compared.index(f'id="case-{case_id}"'):]
            row = row[:row.index("</summary>")]
            self.assertIn(f'<span class="case-cause"><span class="outcome-arm">{variant_label}</span>: ', row)
        outcomes = case_outcomes(self.data)
        self.assertEqual(outcomes["baseline", "scope-leak"]["kind"], "fair-failure")
        self.assertEqual(outcomes["candidate", "scope-leak"]["kind"], "pass")
        self.assertEqual(outcomes["candidate", "plausible-noise"]["kind"], "fair-failure")
        self.assertEqual(outcomes["baseline", "plausible-noise"]["kind"], "pass")

    def test_unscored_trials_are_not_graded_with_the_reason(self):
        data = self.one_arm()
        rows = data["variants"][0]["results"]
        rows[1]["scores"]["correct"] = None
        rows[2]["status"] = "error"
        rows[2].pop("scores")
        data["variants"][0].update(status="incomplete", completed=3)
        data["run"]["status"] = "incomplete"
        data["conclusion"]["status"] = "incomplete"
        for summary in data["variants"][0]["summary"]:
            summary.update(value=None, numerator=None, denominator=None)
        validate(data)
        output = render(data, "digest")
        self.assertEqual(row_ids(group(output, "not-run")), ["missing-check", "plausible-noise"])
        self.assertIn("· Not graded (no Correct test case verdicts score)</li>", output)
        self.assertIn("· Not graded (error)</li>", output)
        self.assertIn("<h3 class=\"case-group-title\">Not graded · 2</h3>", output)
        self.assertIn("Not graded 2</span>", strip(output))

    def test_raw_trial_output_stays_in_the_framework_export(self):
        """Trial `evidence` and `note` can hold a provider's raw response; the page shows only status and grade."""
        marker = "RAW-PROVIDER-RESPONSE-7f3a"
        data = copy.deepcopy(self.data)
        for variant in data["variants"]:
            for row in variant["results"]:
                row["evidence"] = f"{marker} evidence"
                row["note"] = f"{marker} note"
        validate(data)
        output = render(data, "digest")
        self.assertNotIn(marker, output)
        self.assertIn("<li><strong>Trial 1</strong> · Pass</li>", section(output, "dataset"))

    def test_several_trials_show_the_passed_count(self):
        outcomes = copy.deepcopy(self.one_arm())
        extra = copy.deepcopy(outcomes["variants"][0]["results"][1])
        extra.update(trial=2, scores=dict(extra["scores"], correct=0))
        outcomes["variants"][0]["results"].append(extra)
        found = case_outcomes(outcomes)
        self.assertEqual(found["baseline", "missing-check"]["label"], "Fail · 1 of 2")
        self.assertEqual(found["baseline", "clean-change"]["label"], "Pass")

    def repeat_of_missing_check(self, score=None, status="error"):
        """The one-arm demo with a second trial of missing-check: `status` and, when graded, `score`."""
        data = self.one_arm()
        variant = data["variants"][0]
        extra = copy.deepcopy(next(r for r in variant["results"] if r["case_id"] == "missing-check"))
        extra.update(trial=2, status=status)
        if score is None:
            extra.pop("scores")
        else:
            extra["scores"] = dict(extra["scores"], correct=score)
        variant["results"].append(extra)
        done = sum(1 for r in variant["results"] if r["status"] == "completed")
        variant.update(status="incomplete", planned=len(variant["results"]), completed=done)
        data["run"]["status"] = "incomplete"
        data["conclusion"]["status"] = "incomplete"
        for summary in variant["summary"]:
            summary.update(value=None, numerator=None, denominator=None)
        validate(data)
        return data

    def test_a_pass_with_an_ungraded_repeat_is_partly_graded_not_a_pass(self):
        data = self.repeat_of_missing_check()
        found = case_outcomes(data)["baseline", "missing-check"]
        self.assertEqual(found["kind"], "not-run")
        self.assertEqual(found["label"], "Partly graded · 1 of 2")
        output = render(data, "digest")
        self.assertEqual(row_ids(group(output, "not-run")), ["missing-check"])
        self.assertNotIn("missing-check", row_ids(group(output, "passed")))
        self.assertIn('class="outcome-cell outcome-not-run" href="#case-missing-check"', strip(output))
        self.assertIn("Not graded 1</span>", strip(output))
        self.assertIn("Pass 2</span>", strip(output))
        row = group(output, "not-run")
        self.assertRegex(row, r'<span class="outcome outcome-not-run"><svg[^>]*>.*?</svg>'
                              r'Partly graded · 1 of 2</span>')
        self.assertIn("<li><strong>Trial 1</strong> · Pass</li>", row)
        self.assertIn("<li><strong>Trial 2</strong> · Not graded (error)</li>", row)

    def uneven_trials(self, status):
        """The one-arm demo with 8 planned trials spread unevenly: scope-leak 3, missing-check 1, the others 2."""
        data = self.one_arm()
        variant = data["variants"][0]
        for case_id, extra_trials in (("scope-leak", 2), ("plausible-noise", 1), ("clean-change", 1)):
            first = next(r for r in variant["results"] if r["case_id"] == case_id)
            for trial in range(2, 2 + extra_trials):
                variant["results"].append(dict(copy.deepcopy(first), trial=trial))
        done = sum(1 for r in variant["results"] if r["status"] == "completed")
        variant.update(status=status, planned=8, completed=done)
        data["run"]["status"] = status
        data["conclusion"]["status"] = "baseline-only" if status == "complete" else "incomplete"
        for summary in variant["summary"]:
            summary.update(value=None, numerator=None, denominator=None)
        validate(data)
        return data

    def test_an_uneven_plan_never_counts_a_fully_graded_test_case_as_partly_graded(self):
        """8 trials over 4 test cases divide evenly, but this plan is uneven: missing-check's one trial is all it
        has, so it passes. That holds for a complete run and for a run whose saved trials already show the plan
        is uneven (scope-leak has 3, more than the even share of 2)."""
        for status in ("complete", "incomplete"):
            with self.subTest(status=status):
                data = self.uneven_trials(status)
                found = case_outcomes(data)["baseline", "missing-check"]
                self.assertEqual((found["kind"], found["label"]), ("pass", "Pass"))
                self.assertIn("missing-check", row_ids(group(render(data, "digest"), "passed")))
                self.assertEqual(case_outcomes(data)["baseline", "clean-change"]["label"], "Pass · 2 of 2")

    def test_a_running_even_plan_counts_the_trials_still_to_come(self):
        """While a run goes on and its saved trials fit the even share, a passed test case with fewer trials
        than its share is only partly graded."""
        data = self.one_arm()
        variant = data["variants"][0]
        variant.update(status="running", planned=8)
        data["run"]["status"] = "running"
        data["conclusion"]["status"] = "incomplete"
        found = case_outcomes(data)["baseline", "missing-check"]
        self.assertEqual((found["kind"], found["label"]), ("not-run", "Partly graded · 1 of 2"))

    def test_a_running_even_plan_keeps_its_share_when_a_test_case_has_all_its_trials(self):
        """A test case that already has its full even share does not make the plan uneven: scope-leak has both of
        its 2 trials, so missing-check, with 1 of 2, is still only partly graded."""
        data = self.one_arm()
        variant = data["variants"][0]
        first = next(r for r in variant["results"] if r["case_id"] == "scope-leak")
        variant["results"].append(dict(copy.deepcopy(first), trial=2))
        variant.update(status="running", planned=8, completed=sum(1 for r in variant["results"]
                                                                  if r["status"] == "completed"))
        data["run"]["status"] = "running"
        data["conclusion"]["status"] = "incomplete"
        found = case_outcomes(data)["baseline", "missing-check"]
        self.assertEqual((found["kind"], found["label"]), ("not-run", "Partly graded · 1 of 2"))

    def test_a_fail_with_an_ungraded_repeat_stays_a_failure(self):
        data = self.repeat_of_missing_check()
        first = next(r for r in data["variants"][0]["results"] if r["case_id"] == "missing-check")
        first["scores"]["correct"] = 0
        found = case_outcomes(data)["baseline", "missing-check"]
        self.assertEqual(found["kind"], "fail")
        self.assertEqual(found["label"], "Fail")
        both = self.repeat_of_missing_check(score=0, status="completed")
        extra = copy.deepcopy(both["variants"][0]["results"][-1])
        extra.update(trial=3, status="error")
        extra.pop("scores")
        both["variants"][0]["results"].append(extra)
        found = case_outcomes(both)["baseline", "missing-check"]
        self.assertEqual(found["kind"], "fail")
        self.assertEqual(found["label"], "Fail · 1 of 2")
        self.assertIn("missing-check", row_ids(group(render(data, "digest"), "failed")))

    def test_every_trial_graded_and_passed_is_a_pass(self):
        data = self.repeat_of_missing_check(score=1, status="completed")
        found = case_outcomes(data)["baseline", "missing-check"]
        self.assertEqual(found["kind"], "pass")
        self.assertEqual(found["label"], "Pass · 2 of 2")
        self.assertIn("missing-check", row_ids(group(render(data, "digest"), "passed")))

    def test_without_an_outcome_metric_cases_keep_dataset_order_and_show_no_outcome(self):
        data = self.one_arm()
        data["metrics"] = [m for m in data["metrics"] if m["id"] != "correct"]
        data["headline_metric_ids"] = ["found"]
        for variant in data["variants"]:
            variant["summary"] = [s for s in variant["summary"] if s["metric_id"] != "correct"]
            for row in variant["results"]:
                row["scores"].pop("correct")
        validate(data)
        page = render(data, "digest")
        self.assertEqual(page.count("<script"), 1)
        output = page_body(page)
        self.assertNotIn("outcome-strip", output)
        self.assertNotIn("data-case-group", output)
        self.assertNotIn("data-case-filter", output)
        self.assertNotIn('class="outcome ', output)
        self.assertEqual(row_ids(section(output, "dataset")), [c["id"] for c in data["dataset"]["cases"]])
        self.assertIn('data-case-action="expand"', output)

    def test_controls_render_hidden_and_the_filter_needs_a_failure(self):
        output = render(self.one_arm(), "digest")
        controls = re.search(r'<div class="case-controls" data-case-controls hidden>.*?</div>', output).group(0)
        self.assertIn('data-case-action="expand">Expand all</button>', controls)
        self.assertIn('data-case-action="collapse">Collapse all</button>', controls)
        self.assertIn('<input type="checkbox" data-case-filter> Show failed test cases only', controls)
        data = self.one_arm()
        data["variants"][0]["results"][0]["scores"]["correct"] = 1
        data["variants"][0]["summary"][0].update(value=100.0, numerator=4)
        validate(data)
        output = page_body(render(data, "digest"))
        self.assertIn("data-case-controls hidden", output)
        self.assertNotIn("data-case-filter", output)
        self.assertNotIn('data-case-group="failed"', output)

    def test_glyphs_are_constant_and_carry_no_data(self):
        data = copy.deepcopy(self.data)
        data["dataset"]["cases"][0]["title"] = "Glyph probe title"
        output = render(data, "digest")
        svgs = re.findall(r"<svg[^>]*>(.*?)</svg>", output)
        self.assertTrue(svgs)
        self.assertTrue(all(body in GLYPHS.values() for body in svgs))
        self.assertFalse(any("Glyph probe" in s for s in re.findall(r"<svg.*?</svg>", output)))

    def test_case_text_is_escaped_in_rows_cells_and_the_script_stays_constant(self):
        attack = '</script><script>alert(1)</script>"x" onmouseover="y'
        data = copy.deepcopy(self.data)
        data["dataset"]["cases"][0]["title"] = attack
        data["variants"][0]["label"] = attack
        output = render(data, "digest")
        self.assertEqual(output.count("<script"), 1)
        self.assertEqual(output.split("<script>", 1)[1].split("</script>", 1)[0], REPORT_SCRIPT)
        self.assertNotIn('onmouseover="y', output)
        escaped = "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;&quot;x&quot; onmouseover=&quot;y"
        self.assertIn(f'<span class="cell-tip-head">scope-leak · Fair failure</span>'
                      f'<span class="cell-tip-line">{escaped}</span>', strip(output))
        self.assertIn(f'<span class="outcome-arm">{escaped}</span>', section(output, "dataset"))

    def test_lower_is_better_rate_never_decides_the_outcome(self):
        data = self.one_arm()
        data["metrics"].insert(0, {"id": "error_rate", "label": "Error rate", "definition": "Fictional error rate.",
                                   "unit": "percent", "aggregation": "binary_mean", "direction": "lower",
                                   "comparison_eligible": True})
        for row in data["variants"][0]["results"]:
            row["scores"]["error_rate"] = 0
        data["variants"][0]["summary"].append({"metric_id": "error_rate", "value": 0.0, "numerator": 0, "denominator": 4})
        validate(data)
        output = render(data, "digest")
        self.assertEqual(row_ids(group(output, "passed")), ["missing-check", "plausible-noise", "clean-change"])


    def test_candidate_changes_read_as_regressed_and_fixed(self):
        """A failure that the candidate adds is Regressed; a case it fixes is Fixed; the baseline row has neither."""
        output = render(self.data, "digest")
        rows = strip(output).split('<div class="outcome-row">')[1:]
        base = re.findall(r'outcome-cell outcome-([a-z-]+)" href="#case-([^"]+)"', rows[0])
        candidate = re.findall(r'outcome-cell outcome-([a-z-]+)" href="#case-([^"]+)"', rows[1])
        self.assertEqual(base, [("fair-failure", "scope-leak"), ("pass", "missing-check"),
                                ("pass", "plausible-noise"), ("pass", "clean-change")])
        self.assertEqual(candidate, [("fixed", "scope-leak"), ("pass", "missing-check"),
                                     ("regressed", "plausible-noise"), ("pass", "clean-change")])
        self.assertIn('<span class="visually-hidden">: Regressed</span>', rows[1])
        self.assertIn("Regressed: passed in the baseline, failed here.", strip(output))
        summary = re.search(r'id="case-plausible-noise"><summary>(.*?)</summary>', output).group(1)
        self.assertIn('outcome-regressed', summary)
        self.assertIn('<span class="outcome-arm">Require a failure path</span>: Regressed</span>', summary)
        learned = section(output, "scores")[section(output, "scores").index('id="failures"'):]
        head = learned.split('href="#case-plausible-noise"', 1)[1].split("</p>", 1)[0]
        self.assertIn(f'<span class="outcome outcome-regressed">', head)
        self.assertIn(GLYPHS["regressed"], head)
        self.assertIn("Regressed</span>", head)
        # Regressed fails, so the case still sorts with the failures and passes the failed-only filter.
        self.assertIn("plausible-noise", row_ids(group(output, "failed")))

    def test_one_arm_and_case_defects_never_read_as_changes(self):
        output = render(self.one_arm(failures=True), "digest")
        self.assertNotIn("outcome-regressed", page_body(output))
        self.assertNotIn("outcome-fixed", page_body(output))
        self.assertNotIn("Regressed:", strip(output))
        data = copy.deepcopy(self.data)
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        output = render(data, "digest")
        self.assertNotIn('outcome-cell outcome-regressed', strip(output))
        self.assertIn('outcome-cell outcome-case-defect" href="#case-plausible-noise"', strip(output))
        self.assertIn('"Fair failure" and "case defect" are the author\'s review of each failure.', strip(output))

    def test_outcome_cells_wrap_ids_and_case_defects_use_a_solid_border(self):
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")

        def rule(selector):
            found = re.search(r"(?m)^" + re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(found, selector)
            return found.group(1)
        ident = rule(".outcome-cell-id")
        self.assertNotIn("ellipsis", ident)
        self.assertNotIn("nowrap", ident)
        self.assertIn("overflow-wrap: anywhere", ident)
        # No clamp: an id of any length shows whole, and ids that share a long prefix stay apart.
        for clip in ("line-clamp", "overflow: hidden", "-webkit-box"):
            self.assertNotIn(clip, ident)
        cell = rule(".outcome-cell")
        self.assertIn("min-height: 44px", cell)
        self.assertNotRegex(cell, r"(?m)^\s*height:")
        self.assertIn("max-width: 20ch", cell)
        for selector in (".outcome-cell.outcome-case-defect", ".outcome.outcome-case-defect"):
            self.assertNotIn("dashed", rule(selector), selector)
            self.assertIn("solid", rule(selector), selector)
        # A 60-character id also stays whole in the markup.
        data = self.one_arm()
        longest = "case-" + "abcdefghij" * 5 + "-tail"
        self.assertEqual(len(longest), 60)
        data["variants"][0]["results"][0]["case_id"] = longest
        data["dataset"]["cases"][0]["id"] = longest
        validate(data)
        self.assertIn(f'<span class="outcome-cell-id">{longest}</span>', strip(render(data, "digest")))
        # A 30-character id stays whole in the markup and in the tip.
        data = self.one_arm()
        long_id = "renamed-keyword-caller-check-1"
        self.assertEqual(len(long_id), 30)
        data["variants"][0]["results"][0]["case_id"] = long_id
        data["dataset"]["cases"][0]["id"] = long_id
        validate(data)
        output = render(data, "digest")
        self.assertIn(f'<span class="outcome-cell-id">{long_id}</span>', strip(output))
        self.assertIn(f'<span class="cell-tip-head">{long_id} · ', strip(output))

    def test_action_outcomes_carry_the_strongest_weight(self):
        """A case defect (repair it) and an unreviewed failure or regression are solid fills; a fair failure,
        which needs no action, is a tint with a red edge. Strip, legend swatch and row badge agree."""
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")

        def rule(selector):
            found = re.search(r"(?m)^" + re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(found, selector)
            return found.group(1)
        for selector in (".outcome-cell.outcome-case-defect", ".outcome.outcome-case-defect",
                         ".legend-item.outcome-case-defect .glyph"):
            self.assertIn("background: var(--amber);", rule(selector), selector)
            self.assertIn("color: var(--on-fill);", rule(selector), selector)
        for selector in (".outcome-cell.outcome-fair-failure", ".outcome.outcome-fair-failure",
                         ".legend-item.outcome-fair-failure .glyph"):
            self.assertIn("background: var(--bad-bg);", rule(selector), selector)
            self.assertNotIn("var(--on-fill)", rule(selector), selector)
        self.assertIn("color: var(--bad);", rule(".outcome-cell.outcome-fair-failure"))
        self.assertIn("border: 2px solid var(--bad);", rule(".outcome-cell.outcome-fair-failure"))
        for selector in (".outcome-cell.outcome-fail,\n.outcome-cell.outcome-regressed",
                         ".outcome.outcome-fail,\n.outcome.outcome-regressed",
                         ".legend-item.outcome-fail .glyph,\n.legend-item.outcome-regressed .glyph"):
            self.assertIn("background: var(--bad-fill);", rule(selector), selector)
        # The glyph and the word stay in every cell and badge, so state never rests on colour alone.
        output = render(self.one_arm(), "digest")
        cells = re.findall(r'<a class="outcome-cell outcome-[a-z-]+"[^>]*>(<svg class="glyph")?', output)
        self.assertTrue(cells)
        self.assertTrue(all(cells), "every strip cell starts with its glyph")


if __name__ == "__main__":
    unittest.main()
