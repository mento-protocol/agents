"""The page frame and the two cards: header, nav, the Summary card, the Results card's tiles, run line, What ran,
and the script policy."""
import base64
import copy
import hashlib
import html
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from render_report import render
from report_about import summary_warnings
from report_html import arm_labels, cases_text
from report_schema import validate
from report_summary import shared_sub, subtitle
from report_script import REPORT_SCRIPT, content_security_policy


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def results_card(output):
    """The first card of the Results section: key numbers, glossary, test case outcomes and failures."""
    start = output.index('<div class="verdict results-card">')
    ends = [i for i in (output.find(m, start) for m in ('<div class="results-group"', '<details class="methods"',
                                                         "</section>")) if i != -1]
    return output[start:min(ends)]


def row_labels(markup):
    """The label of each row of a card, in order."""
    return re.findall(r'<(?:p|span) class="label">([^<]+)<', markup)


def tile_names(summary):
    """The label of each headline tile, without its info icon."""
    tiles = summary[summary.index('<dl class="verdict-tiles">'):] if "verdict-tiles" in summary else ""
    tiles = tiles[:tiles.index("</dl>")] if tiles else ""
    return re.findall(r"<dt>([^<]+)", tiles.replace('<span class="label-end">', ""))


TIP = re.compile(r'role="tooltip" id="tip-([^"]+)">((?:<span class="tip-line[^"]*">[^<]*</span> ?)+)</span>')


def tips_in(markup):
    """Tooltip ID (without `tip-`) -> its lines, as escaped text, in order."""
    return {ident: re.findall(r'<span class="tip-line[^"]*">([^<]*)</span>', body) for ident, body in TIP.findall(markup)}


class ReportSummaryTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())
        # The demo names its own headline tiles; these tests exercise the default selection.
        self.data.pop("headline_metric_ids", None)

    def one_arm(self):
        data = copy.deepcopy(self.data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        return data

    def with_cost_metrics(self, data):
        """Add fictional tokens and seconds metrics with known summaries."""
        data["metrics"] += [
            {"id": "tokens", "label": "Tokens per trial", "definition": "Fictional mean tokens.", "unit": "tokens",
             "aggregation": "mean_per_trial", "direction": "context", "comparison_eligible": False},
            {"id": "seconds", "label": "Time per trial", "definition": "Fictional mean time.", "unit": "seconds",
             "aggregation": "mean_per_trial", "direction": "context", "comparison_eligible": False}]
        for variant in data["variants"]:
            variant["summary"] += [{"metric_id": "tokens", "value": 1200, "numerator": None, "denominator": 4},
                                   {"metric_id": "seconds", "value": 95, "numerator": None, "denominator": 4}]
        return data

    def test_header_has_no_eyebrow_or_fixed_subtitle(self):
        output = render(self.data, "digest")
        self.assertNotIn('class="eyebrow"', output)
        self.assertNotIn("The proposed change, the test cases", output)
        self.assertIsNone(re.search(r">0\d /", output))

    def test_subtitle_names_the_run_shape(self):
        # A full sentence with a verb; each label stands in quotation marks, so it reads as one name.
        self.assertIn('<p class="subtitle">This eval compares “Current /review” (the baseline) with '
                      '“Require a failure path” on 4 test cases.</p>', render(self.data, "digest"))
        data = copy.deepcopy(self.data)
        data["variants"][1]["label"] = "Rule check and one note"
        self.assertIn("with “Rule check and one note” on 4 test cases.", subtitle(data))
        data = self.one_arm()
        data["variants"][0]["label"] = "Current <b>review</b>"
        # A one-version page has no subtitle: the title and the About block say what ran. The sentence still
        # exists for the Test cases line, which leaves out the words it holds.
        output = render(data, "digest")
        self.assertNotIn('class="subtitle"', output)
        self.assertEqual(subtitle(data), "Baseline run of Current &lt;b&gt;review&lt;/b&gt; on 4 test cases.")
        header = output[output.index("<header>"):output.index("</header>")]
        self.assertRegex(header, r"^<header><h1>[^<]+</h1>\n<nav ")

    def heading_and_subtitle(self, data):
        output = render(data, "digest")
        h1 = re.search(r"<h1>(.*?)</h1>", output).group(1)
        found = re.search(r'<p class="subtitle">(.*?)</p>', output)
        sub = found.group(1) if found else None
        title = re.search(r"<title>(.*?) · Eval report</title>", output).group(1)
        return h1, sub, title

    def test_title_that_names_an_arm_falls_back_to_a_run_title(self):
        data = self.one_arm()
        data["title"] = "Results: A solved 3 of 4 graded trials"
        data["variants"][0].update(id="A", label="A plain")
        data["baseline_id"] = "A"
        for failure in data["conclusion"]["failures"]:
            failure["variant_id"] = "A"
        h1, sub, title = self.heading_and_subtitle(data)
        self.assertIsNone(sub)
        for text in (h1, subtitle(data)):
            self.assertIsNone(re.search(r"(?<!\w)A(?!\w)", text), text)
        self.assertEqual(h1, title)
        self.assertEqual(h1, "Plain passed 3 of 4 trials")
        self.assertEqual(subtitle(data), "Baseline run of plain on 4 test cases.")
        # A first headline metric that is not the outcome metric keeps its label in the title.
        data["metrics"][0]["direction"] = "lower"
        del data["conclusion"]["failures"]
        h1, _, _ = self.heading_and_subtitle(data)
        self.assertEqual(h1, "Plain: Correct test case verdicts in 3 of 4 trials")

    def test_title_says_graded_only_when_some_planned_trials_have_no_grade(self):
        data = self.with_ids(self.unfinished_one_arm(), "A")
        data["title"] = "Results: A so far"
        h1, _, _ = self.heading_and_subtitle(data)
        self.assertEqual(h1, "Current /review passed 3 of 4 graded trials")

    def unfinished_one_arm(self):
        """A fictional one-arm run with 5 planned trials, 4 of them graded."""
        data = self.one_arm()
        data["variants"][0].update(planned=5, status="incomplete")
        data["run"]["status"] = "incomplete"
        data["conclusion"]["status"] = "incomplete"
        validate(data)
        return data

    def with_ids(self, data, *ids):
        """Rename the versions to short IDs such as A and B, with labels that start with the ID."""
        old = {v["id"]: new for v, new in zip(data["variants"], ids)}
        for variant in data["variants"]:
            variant["label"] = f'{old[variant["id"]]} {variant["label"].lower()}'
            variant["id"] = old[variant["id"]]
        data["baseline_id"] = old[data["baseline_id"]]
        for failure in data["conclusion"].get("failures", []):
            failure["variant_id"] = old[failure["variant_id"]]
        validate(data)
        return data

    def test_one_arm_title_that_uses_the_id_as_a_name_becomes_a_sentence(self):
        data = self.with_ids(self.one_arm(), "A")
        data["metrics"][0]["label"] = "Solved"
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        for title in ("Results: A solved 3 of 4 graded trials", "A solved 3 of 4", "Run 2: A passed most cases"):
            data["title"] = title
            h1, _, _ = self.heading_and_subtitle(data)
            self.assertEqual(h1, "Current /review passed 3 of 4 trials; 1 test case needs repair", title)
            self.assertTrue(h1[0].isupper())

    def test_ordinary_titles_with_short_ids_are_kept(self):
        """The article A, the A/B phrase and a question that names both arms are not arm names."""
        for data in (self.with_ids(copy.deepcopy(self.data), "A", "B"), self.with_ids(self.one_arm(), "A")):
            for title in ("A faster review prompt", "Is B better than A?", "A/B test of the review prompt"):
                data["title"] = title
                h1, _, page_title = self.heading_and_subtitle(data)
                self.assertEqual(h1, title)
                self.assertEqual(page_title, title)

    def test_multi_arm_page_keeps_a_title_that_names_an_arm(self):
        data = self.with_ids(copy.deepcopy(self.data), "A", "B")
        data["title"] = "Results: A solved 3 of 4 and B solved 3 of 4"
        h1, _, _ = self.heading_and_subtitle(data)
        self.assertEqual(h1, data["title"])

    def test_every_place_names_a_version_by_one_label(self):
        """Header, tiles, table and run-total heads, strip rows, case marks and failures drop the short ID."""
        output = render(self.with_ids(copy.deepcopy(self.data), "A", "B"), "digest")
        body = output[output.index("<header>"):output.index("<script>")]
        for label in ("current /review", "require a failure path"):
            self.assertNotIn(f"A {label}", body)
            self.assertNotIn(f"B {label}", body)
        self.assertIn('<p class="subtitle">This eval compares “current /review” (the baseline) with '
                      '“require a failure path”', body)
        self.assertIn('<span class="tile-arm">require a failure path</span>', body)
        self.assertIn('<th scope="col" role="columnheader">current /review</th>', section(output, "scores"))
        self.assertIn('data-label="require a failure path"', section(output, "scores"))
        self.assertIn('current /review <span class="outcome-row-count">', body)
        self.assertIn('<span class="outcome-arm">require a failure path</span>', body)
        self.assertIn('<span class="failure-variant">current /review</span>', body)

    def test_labels_that_would_collide_stay_as_supplied(self):
        data = self.with_ids(copy.deepcopy(self.data), "A", "B")
        data["variants"][0]["label"], data["variants"][1]["label"] = "A same", "B same"
        output = render(data, "digest")
        self.assertIn('<p class="subtitle">This eval compares “A same” (the baseline) with “B same”', output)
        self.assertIn('<th scope="col" role="columnheader">B same</th>', section(output, "scores"))

    def test_model_like_ids_keep_their_full_labels(self):
        """Only one uppercase letter and at most one digit counts as a letter code ID."""
        cases = ([("o3", "o3 high effort")], [("gpt", "gpt 4.1 mini"), ("B", "B tuned prompt")],
                 [("v2", "v2 prompt")], [("B2", "B2: tuned"), ("A", "A vanilla")])
        expected = ({"o3": "o3 high effort"}, {"gpt": "gpt 4.1 mini", "B": "tuned prompt"},
                    {"v2": "v2 prompt"}, {"B2": "tuned", "A": "vanilla"})
        for pairs, want in zip(cases, expected):
            data = {"variants": [{"id": ident, "label": label} for ident, label in pairs]}
            self.assertEqual(arm_labels(data), want)

    def test_per_trial_total_tile_says_per_trial(self):
        data = self.with_cost_metrics(self.one_arm())
        data["metrics"][-2]["label"] = "Total tokens"
        output = render(data, "digest")
        self.assertIn("Tokens per trial", tile_names(results_card(output)))
        self.assertNotIn("Total tokens", output)

    def test_title_without_arm_id_or_results_prefix_is_unchanged(self):
        data = self.one_arm()
        data["title"] = "Plain model solves 3 of 4 cases"
        h1, _, title = self.heading_and_subtitle(data)
        self.assertEqual(h1, "Plain model solves 3 of 4 cases")
        self.assertEqual(title, h1)

    def test_multi_arm_demo_heading_and_subtitle_do_not_change(self):
        h1, sub, _ = self.heading_and_subtitle(self.data)
        self.assertEqual(h1, self.data["title"])
        self.assertEqual(sub, "This eval compares “Current /review” (the baseline) with “Require a failure path” "
                              "on 4 test cases.")
        self.data["title"] = "The candidate beats the baseline on 3 of 4 cases"
        h1, _, _ = self.heading_and_subtitle(self.data)
        self.assertEqual(h1, self.data["title"])

    def test_section_order_and_removed_sections(self):
        output = render(self.data, "digest")
        order = [output.index(f'id="{ident}"') for ident in ("summary", "scores", "conclusion", "dataset", "setup")]
        self.assertEqual(order, sorted(order))
        for gone in ('id="brief"', 'id="variants"', "Execution status", "Execution plan", "Current baseline ·"):
            self.assertNotIn(gone, output)

    def test_nav_and_skip_links_resolve(self):
        for data in (self.data, self.one_arm()):
            output = render(data, "digest")
            nav = output[output.index("<nav"):output.index("</nav>")]
            targets = re.findall(r'href="#([^"]+)"', nav) + ["summary"]
            for target in targets:
                self.assertIn(f'id="{target}"', output)
            self.assertIn('<a class="skip-link" href="#summary">', output)
        self.assertIn('<a href="#setup">Versions</a>', render(self.data, "digest"))
        one = render(self.one_arm(), "digest")
        self.assertNotIn('href="#setup"', one)
        self.assertNotIn('id="setup"', one)

    def test_raw_results_render_only_when_files_are_linked(self):
        """Without linked files there is no Raw results section, nav link or import provenance."""
        self.data["source"] = {"importer": "fictional"}
        output = render(self.data, "digest")
        for gone in ('id="evidence"', 'href="#evidence"', "Raw results", "Supporting evidence", "Import provenance",
                     "briefing and summary only"):
            self.assertNotIn(gone, output)
        self.data["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(self.data, "digest")
        raw = section(output, "evidence")
        self.assertIn("<h2>Raw results</h2>", raw)
        self.assertIn('<li><a href="results.json">Fictional results</a></li>', raw)
        self.assertIn("<summary>Import provenance</summary>", raw)
        self.assertIn('<a href="#evidence">Raw results</a>', output)
        self.assertLess(output.index('id="setup"'), output.index('id="evidence"'))

    def test_default_headline_metrics(self):
        tiles = results_card(render(self.data, "digest"))
        self.assertEqual(tile_names(tiles),
                         ["Known defects missed", "False findings", "Known defects found", "Time and input tokens"])
        data = self.with_cost_metrics(self.one_arm())
        validate(data)
        tiles = results_card(render(data, "digest")).split('class="run-detail"')[0]
        self.assertEqual(tile_names(tiles), ["Passed", "Tokens per trial", "Time per trial"])
        self.assertIn('<dd class="tile-value numeric"><span class="numeric" title="1,200">1.2K</span></dd>'
                      '<dd class="tile-sub">mean per trial</dd>', tiles)
        self.assertIn('<dd class="tile-value numeric"><span class="numeric" title="95 s">1 min 35 s</span></dd>', tiles)

    def set_summary(self, data, variant_index, metric_id, value):
        """Set a fictional count summary and spread it over the saved trial scores, so the comparison holds."""
        variant = data["variants"][variant_index]
        next(r for r in variant["summary"] if r["metric_id"] == metric_id)["value"] = value
        scored = [r for r in variant["results"] if metric_id in r.get("scores", {})]
        for index, result in enumerate(scored):
            result["scores"][metric_id] = value if index == 0 else 0

    def test_comparison_tiles_lead_with_the_metrics_that_changed(self):
        """No headline_metric_ids: the largest regression, the largest improvement, then other changes.

        The unchanged primary metric stays out. The fictional demo: missed 0 -> 1 (worse), unsupported 1 -> 0
        (better), found 2 -> 1 (worse, a smaller share)."""
        _, labels = self.tile_labels(self.data)
        self.assertEqual(labels[:3], ["Known defects missed", "False findings", "Known defects found"])
        self.assertNotIn("Passed", labels)
        self.assertLessEqual(len(labels), 5)

    def test_changed_primary_metric_leads_and_no_change_keeps_the_default(self):
        data = copy.deepcopy(self.data)
        for row in data["variants"][1]["results"]:
            if row["case_id"] == data["dataset"]["cases"][0]["id"]:
                row["scores"]["correct"] = 1 - row["scores"]["correct"]
        candidate = data["variants"][1]
        graded = [r["scores"]["correct"] for r in candidate["results"] if r.get("scores", {}).get("correct") is not None]
        next(r for r in candidate["summary"] if r["metric_id"] == "correct").update(
            numerator=sum(graded), value=100 * sum(graded) / len(graded))
        validate(data)
        _, labels = self.tile_labels(data)
        self.assertEqual(labels[0], "Passed")
        self.assertEqual(labels[1:3], ["Known defects missed", "False findings"])
        same = copy.deepcopy(self.data)
        for ident in ("found", "unsupported", "missed"):
            base = next(r for r in same["variants"][0]["summary"] if r["metric_id"] == ident)["value"]
            self.set_summary(same, 1, ident, base)
            self.set_summary(same, 0, ident, base)
        same["conclusion"]["status"] = "inconclusive"
        validate(same)
        self.assertEqual(self.tile_labels(same)[1], ["Passed", "Time and input tokens"])

    def test_unknown_difference_never_picks_a_tile(self):
        """A candidate that did not finish compares as unknown, so no metric counts as changed."""
        data = copy.deepcopy(self.data)
        data["variants"][1]["status"] = "incomplete"
        data["run"]["status"] = "incomplete"
        validate(data)
        summary = results_card(render(data, "digest"))
        start = summary.index('<dl class="verdict-tiles">')
        tiles = summary[start:summary.index("</dl>", start) + len("</dl>")]
        labels = tile_names(tiles)
        self.assertEqual(labels[0], "Passed")
        self.assertNotIn("Known defects missed", labels)

    def test_comparison_count_tile_states_the_shared_trial_count_once(self):
        """Count tiles say 'over 4 trials each' when both versions share it; a rate tile adds no count line."""
        summary, _ = self.tile_labels(self.data)
        start = summary.index('<dl class="verdict-tiles">')
        tiles = summary[start:summary.index("</dl>", start)]
        missed = tiles[tiles.index('<dt>Known defects <span class="label-end">missed'):]
        missed = missed[:missed.index("</div>")]
        self.assertIn('<dd class="tile-sub">over 4 trials each</dd>', missed)
        data = copy.deepcopy(self.data)
        data["headline_metric_ids"] = ["correct"]
        summary, _ = self.tile_labels(data)
        correct = summary[summary.index('<dt><span class="label-end">Passed'):]
        self.assertNotIn("trials each", correct[:correct.index("</div>")])
        metric = next(m for m in self.data["metrics"] if m["id"] == "missed")
        rows = [dict(metric_id="missed", value=0, numerator=None, denominator=4, note=""),
                dict(metric_id="missed", value=1, numerator=None, denominator=3, note="")]
        variants = self.data["variants"]
        self.assertEqual(shared_sub(variants, metric, rows), "")
        rows[1]["denominator"] = 4
        self.assertEqual(shared_sub(variants, metric, rows), '<dd class="tile-sub">over 4 trials each</dd>')

    def test_supplied_headline_metric_ids_override_the_changed_metrics(self):
        self.data["headline_metric_ids"] = ["correct"]
        self.assertEqual(self.tile_labels(self.data)[1], ["Passed", "Time and input tokens"])

    def test_supplied_headline_metrics_keep_their_order(self):
        self.data["headline_metric_ids"] = ["found", "correct"]
        self.assertEqual(tile_names(results_card(render(self.data, "digest"))),
                         ["Known defects found", "Passed", "Time and input tokens"])

    def test_one_arm_tile_shows_counts(self):
        summary = results_card(render(self.one_arm(), "digest"))
        self.assertIn('<dd class="tile-value numeric">3/4</dd><dd class="tile-sub">'
                      '<span class="band band-3" style="--fill:0.750">'
                      '<span class="visually-hidden">Midway to the best possible.</span></span>'
                      '<span class="numeric">75%</span> of 4 trials</dd>', summary)
        self.assertNotIn("tile-compare", summary)
        # "graded" appears only when some planned trials have no grade.
        summary = results_card(render(self.unfinished_one_arm(), "digest"))
        self.assertIn('<span class="numeric">75%</span> of 4 graded trials</dd>', summary)

    def test_about_block_states_subject_then_purpose_before_the_question(self):
        data = self.one_arm()
        data["subject"] = "A fictional review bot reads one pull request per test case."
        summary = section(render(data, "digest"), "summary")
        about = summary[summary.index('<div class="verdict-about">'):summary.index('<div class="verdict-question">')]
        self.assertTrue(about.startswith('<div class="verdict-about"><p class="label">Eval scope</p>'))
        first, second = data["purpose"].split("\n\n")
        self.assertLess(about.index(data["subject"]), about.index(first))
        self.assertNotIn("About this eval", render(data, "digest"))
        del data["subject"]
        about = section(render(data, "digest"), "summary")
        self.assertIn(f'<div class="about-text"><p>{first}</p><p>{second}</p></div>', about)
        # A blank line in `purpose` starts a new paragraph; a single line break does not.
        data["subject"] = "One. Two."
        data["purpose"] = "Three\nfour.\n\nFive. Six.\n \n"
        about = section(render(data, "digest"), "summary")
        self.assertIn('<div class="about-text"><p>One. Two.</p><p>Three\nfour.</p><p>Five. Six.</p></div>', about)
        self.assertEqual(summary_warnings(data), [])
        for bad in ("", "x" * 301, 7):
            data["subject"] = bad
            with self.assertRaisesRegex(ValueError, "subject"):
                validate(data)

    def test_about_block_warns_past_three_paragraphs_of_two_sentences(self):
        """The limits are warnings: a report saved before them still renders, and the author sees what to cut."""
        data = self.one_arm()
        data["subject"] = "The bot reads version 1.5 of a pull request, e.g. a small one. It reports defects."
        data["purpose"] = "One. Two? Three!\n\nFour.\n\nFive."
        self.assertEqual(summary_warnings(data), [
            '"Eval scope" has 4 paragraphs (subject, then each paragraph of purpose); use at most 3',
            '"Eval scope", paragraph 2 has 3 sentences; use at most 2, and start a new paragraph of purpose '
            "with a blank line"])
        self.assertIn("<p>One. Two? Three!</p><p>Four.</p><p>Five.</p>", render(data, "digest"))
        # A sentence that ends inside quotation marks counts, and Windows line endings split paragraphs too.
        quoted = dict(data, subject="The card says “Ready?” The grader checks it. A later run compares versions.",
                      purpose="One. Two.\r\n\r\nThree.")
        self.assertEqual(summary_warnings(quoted), [
            '"Eval scope", paragraph 1 has 3 sentences; use at most 2, and start a new paragraph of purpose '
            "with a blank line"])
        self.assertIn("<p>One. Two.</p><p>Three.</p>", render(quoted, "digest"))
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder) / "report.json", Path(folder) / "report.html"
            source.write_text(json.dumps(data), encoding="utf-8")
            done = subprocess.run([sys.executable, str(SCRIPTS / "render_report.py"), "--input", str(source),
                                   "--output", str(target)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stderr.count("render_report: warning: "), 2)
            self.assertTrue(target.exists())

    def test_question_label_comes_before_the_question(self):
        summary = section(render(self.one_arm(), "digest"), "summary")
        self.assertIn('<div class="verdict-question"><p class="label">Question</p>'
                      f'<p class="question-text">{self.data["decision"]}</p></div>', summary)
        css = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")
        rule = css[css.index(".question-text {"):]
        # The lead size, in regular weight: the size of the answer, which is semibold.
        self.assertIn("font-size: var(--fs-4);", rule[:rule.index("}")])
        self.assertIn("font-weight: 400;", rule[:rule.index("}")])

    def test_questions_replace_the_decision_one_per_line_at_full_width(self):
        data = self.one_arm()
        data["questions"] = ["Does the fictional review find the defect in missing-check?",
                             "Which fictional checks decide a pass?", "What does a later comparison compare?"]
        validate(data)
        output = render(data, "digest")
        summary = section(output, "summary")
        link = '<a class="case-ref" href="#case-missing-check">missing-check</a>'
        # Several questions are numbered, so each answer can say which question it answers.
        self.assertIn('<div class="verdict-question"><p class="label">Questions</p><ol class="question-list">'
                      '<li class="question-text">Does the fictional review find the defect in '
                      f'{link}?</li><li class="question-text">Which fictional checks decide a pass?</li>'
                      '<li class="question-text">What does a later comparison compare?</li></ol></div>', summary)
        # The decision is not shown twice.
        self.assertNotIn(data["decision"], output)
        # One question reads like the decision did: one line, the singular label.
        data["questions"] = data["questions"][1:2]
        self.assertIn('<p class="label">Question</p><ul class="question-list"><li class="question-text">Which '
                      'fictional checks decide a pass?</li></ul>', section(render(data, "digest"), "summary"))
        css = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")
        rule = css[css.index(".question-text {"):]
        self.assertNotIn("max-width", rule[:rule.index("}")])
        listing = css[css.index(".question-list {"):]
        listing = listing[:listing.index("}")]
        self.assertIn("list-style: none;", listing)
        self.assertNotIn("max-width", listing)
        for bad in ([], ["x"] * 5, ["x" * 201], [""], ["ok", 7], "One question?"):
            data["questions"] = bad
            with self.subTest(questions=bad), self.assertRaisesRegex(ValueError, r"^questions"):
                validate(data)

    def test_repair_tip_names_each_case_defect_and_its_cause_on_its_own_line(self):
        """One line per case defect, `ID: cause`, with the first sentence of the cause; six at most, then a count."""
        data = self.one_arm()
        failure = data["conclusion"]["failures"][0]
        failure.update(kind="case-defect", cause="The fictional checker rejects a correct answer. A correct "
                                                 "solution fails because the key expects one fixed spelling.")
        tip = tips_in(results_card(render(data, "digest")))["gen-repair"]
        self.assertEqual(tip[1:], [f'{failure["case_id"]}: The fictional checker rejects a correct answer.'])
        from report_summary import repair_lines
        many = {"conclusion": {"failures": [{"case_id": f"f{i}", "kind": "case-defect", "cause": f"Cause {i}."}
                                            for i in range(8)]}, "variants": [{"id": "v"}]}
        self.assertEqual(repair_lines(many, [f"f{i}" for i in range(8)]),
                         tuple(f"f{i}: Cause {i}." for i in range(6)) + ("And 2 more.",))

    def test_repair_tip_cuts_a_long_first_sentence_at_a_word(self):
        """A first sentence over 140 characters ends at a word with an ellipsis; one at 140 stays whole."""
        from report_summary import first_sentence
        long = "The fictional checker " + "word " * 40 + "ends here. Second sentence."
        cut_text = first_sentence(long)
        self.assertTrue(cut_text.startswith("The fictional checker word"), cut_text)
        self.assertTrue(cut_text.endswith("word\u2026"), cut_text)
        self.assertLessEqual(len(cut_text), 140)
        exact = "A" * 139 + "."
        self.assertEqual(first_sentence(exact + " More."), exact)
        self.assertEqual(first_sentence("No sentence end"), "No sentence end")
        self.assertEqual(first_sentence("Version 1.2 fails. More."), "Version 1.2 fails.")

    def test_repair_tip_keeps_dataset_order_and_one_line_per_test_case(self):
        """Failures listed out of dataset order still give dataset order; two versions that report the same test
        case give one line, with the first version's cause."""
        from report_summary import repair_lines
        data = {"variants": [{"id": "base"}, {"id": "cand"}], "conclusion": {"failures": [
            {"case_id": "c3", "kind": "case-defect", "variant_id": "cand", "cause": "Candidate cause."},
            {"case_id": "c1", "kind": "case-defect", "variant_id": "cand", "cause": "Late cause."},
            {"case_id": "c3", "kind": "case-defect", "variant_id": "base", "cause": "Baseline cause."},
            {"case_id": "c2", "kind": "fair-failure", "variant_id": "base", "cause": "Fair."},
        ]}}
        self.assertEqual(repair_lines(data, ["c1", "c3"]), ("c1: Late cause.", "c3: Baseline cause."))

    def test_tile_label_carries_the_metric_summary_in_an_info_tooltip(self):
        """The author's summary, else a short first sentence of the definition; a long one draws no icon."""
        data = self.one_arm()
        data["metrics"][0]["summary"] = "Share of trials whose verdict matches the fictional key."
        tiles = results_card(render(data, "digest"))
        tiles = tiles[tiles.index('<dl class="verdict-tiles">'):]
        self.assertIn('<dt><span class="label-end">Passed<span class="has-info"><button type="button" class="info" '
                      'aria-label="About Passed" '
                      'aria-describedby="tip-tile-correct">', tiles)
        # The fixture's note only repeats the tile's 3/4, so the tip is the summary and the direction, each on a
        # line of its own; the direction line is the small muted one.
        self.assertEqual(tips_in(tiles)["tile-correct"],
                         ["Share of trials whose verdict matches the fictional key.", "Higher is better."])
        self.assertIn('id="tip-tile-correct"><span class="tip-line">Share of trials whose verdict matches the '
                      'fictional key.</span> <span class="tip-line tip-direction">Higher is better.</span></span>', tiles)
        # A note that says more than the tile follows them on a third line.
        note = "One trial reran after a fictional network fault."
        data["variants"][0]["summary"][0]["note"] = note
        self.assertEqual(tips_in(render(data, "digest"))["tile-correct"],
                         ["Share of trials whose verdict matches the fictional key.", "Higher is better.", note])
        del data["metrics"][0]["summary"]
        data["metrics"][0]["definition"] = "One fictional sentence. A second sentence."
        self.assertEqual(tips_in(render(data, "digest"))["tile-correct"],
                         ["One fictional sentence.", "Higher is better.", note])
        # With no short sentence there is no icon: a note alone does not say what the number measures.
        data["metrics"][0]["definition"] = "x" * 161 + "."
        self.assertNotIn("tip-tile-correct", render(data, "digest"))
        data["metrics"][0]["summary"] = "x" * 161
        with self.assertRaisesRegex(ValueError, r"^metrics\[correct\]\.summary: expected at most 160 characters"):
            validate(data)

    def test_summary_fallback_takes_a_clean_first_sentence_of_at_most_160_characters(self):
        from report_format import metric_summary
        cases = {
            "Mean tokens, e.g. input and output, per trial. More.": "Mean tokens, e.g. input and output, per trial.",
            "Share of trials (see No. 5) that pass. More.": "Share of trials (see No. 5) that pass.",
            "Prompt A vs. prompt B, i.e. the two versions. More.": "Prompt A vs. prompt B, i.e. the two versions.",
            "Trials above 1.5 points, etc. and the rest. More.": "Trials above 1.5 points, etc. and the rest.",
        }
        for definition, expected in cases.items():
            with self.subTest(definition=definition):
                self.assertEqual(metric_summary({"definition": definition}), expected)
        # Exactly 160 characters fits; 161 does not, and then there is no icon.
        fits = "x" * 159 + "."
        self.assertEqual(metric_summary({"definition": fits + " Second sentence."}), fits)
        self.assertEqual(metric_summary({"definition": "x" + fits + " Second sentence."}), "")
        # A first sentence that only an abbreviation would have cut short is too long as a whole: no icon.
        self.assertEqual(metric_summary({"definition": "Share, e.g. " + "y" * 160 + ". More."}), "")

    def test_first_sentence_ends_only_at_a_real_sentence_end(self):
        from report_format import first_sentence
        cases = {
            "Share of passes, cf. the baseline run. More text.": "Share of passes, cf. the baseline run.",
            "Takes approx. two runs per test case. More text.": "Takes approx. two runs per test case.",
            "Share of trials (e.g. alpha) that pass. More text.": "Share of trials (e.g. alpha) that pass.",
            "Share of trials [i.e. all] that pass. More text.": "Share of trials [i.e. all] that pass.",
            "Did it say no? Then it fails. More.": "Did it say no?",
            "It passed! Then it ran again.": "It passed!",
            "The answer is no. Next sentence here.": "The answer is no.",
            "Files, tests, etc. The count of them.": "Files, tests, etc.",
            "Files, tests, etc. and the rest. More.": "Files, tests, etc. and the rest.",
            "U.S. trials only. More.": "U.S. trials only.",
            "Answer: No. Then stop.": "Answer: No.",
            "Share of trials that pass": "Share of trials that pass",
            # A closing quotation mark or bracket after the end mark stays with its sentence.
            "The card says “Ready?” The grader checks it.": "The card says “Ready?”",
            'The agent said "done." Then it stopped.': 'The agent said "done."',
            "It ran twice (once per version.) More.": "It ran twice (once per version.)",
            "Share of trials (e.g.) that pass. More text.": "Share of trials (e.g.) that pass.",
            # A quoted label or a bracket in the middle of a sentence does not end it.
            "Share of trials with the “Stop!” button pressed. More.": "Share of trials with the “Stop!” button pressed.",
            'The tool prints "Done." and exits. More.': 'The tool prints "Done." and exits.',
            "It ran (see the log.) and stopped. More.": "It ran (see the log.) and stopped.",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(first_sentence(text), expected)

    def test_definition_fallback_without_final_punctuation_or_with_code_words(self):
        from report_format import metric_summary
        # No sentence end: the whole definition, when it fits.
        self.assertEqual(metric_summary({"definition": "Share of trials that pass"}), "Share of trials that pass")
        self.assertEqual(metric_summary({"definition": "y" * 160}), "y" * 160)
        self.assertEqual(metric_summary({"definition": "y" * 161}), "")
        # A sentence written for the runner gives no tooltip: a snake_case word, a file name, a path, a backtick.
        for definition in ("Share of trials whose status is timed_out. More.",
                           "Requests counted by tally.py in one trial. More.",
                           "Priced from pricing/fictional.json per trial. More.",
                           "Read from /opt/fictional/log per trial. More.",
                           "Read from fictional/logs/ per trial. More.",
                           "The `turns` field per trial. More."):
            with self.subTest(definition=definition):
                self.assertEqual(metric_summary({"definition": definition}), "")
        # Plain words with a slash or a number stay.
        self.assertEqual(metric_summary({"definition": "Pass/fail share over 1.5 runs. More."}),
                         "Pass/fail share over 1.5 runs.")
        # The author's summary is used as written.
        self.assertEqual(metric_summary({"summary": "Uses tally.py.", "definition": "x"}), "Uses tally.py.")

    def test_one_arm_tile_tip_leaves_out_notes_that_only_repeat_coverage_or_the_tile(self):
        """Old inputs carry a note that only states coverage; a fixture note repeats the tile's counts. Neither
        reaches the tip, and with no summary either there is no icon."""
        data = self.with_cost_metrics(self.one_arm())
        data["headline_metric_ids"] = ["correct", "tokens"]
        data["metrics"][-2]["summary"] = "Fictional tokens one trial used."
        correct, tokens = (next(r for r in data["variants"][0]["summary"] if r["metric_id"] == ident)
                           for ident in ("correct", "tokens"))
        passed = ["Test cases where the review reaches the expected conclusion.", "Higher is better."]

        def tips(correct_note, tokens_note):
            for row, note in ((correct, correct_note), (tokens, tokens_note)):
                row.pop("note", None)
                row.update({"note": note} if note else {})
            tiles = results_card(render(data, "digest"))
            return {k[len("tile-"):]: v for k, v in tips_in(tiles).items()}

        # Coverage only, in the words of an old input; and the tile's own 3/4 said again.
        self.assertEqual(tips("4 of 4 trials that are completed have a value; left unknown: 1 unknown value.",
                              "4 of 4 trials that ran (finished or timed out) have a value."),
                         {"correct": passed, "tokens": ["Fictional tokens one trial used."]})
        self.assertEqual(tips("3 of 4 trials passed.", "4 of 4 trials have a value."),
                         {"correct": passed, "tokens": ["Fictional tokens one trial used."]})
        # A clause that says more than the tile stays; the coverage clause beside it goes.
        self.assertEqual(tips("3 of 4 trials passed; 1 reran after a fictional fault.",
                              "4 of 4 trials have a value. Output is a fictional lower bound."),
                         {"correct": passed + ["1 reran after a fictional fault."],
                          "tokens": ["Fictional tokens one trial used.", "Output is a fictional lower bound."]})
        # No summary and no clean definition sentence: no icon, whatever the note says.
        data["metrics"][-2].pop("summary")
        data["metrics"][-2]["definition"] = "Mean of total_tokens per trial."
        self.assertNotIn("tokens", tips(None, "Output is a fictional lower bound."))

    def test_comparison_tile_tips_are_the_summary_and_direction_only(self):
        """The shipped demo: a comparison tile never gains the baseline's note; its table shows the notes."""
        from report_format import metric_tip
        demo = json.loads((ROOT / "examples/review-demo.json").read_text())
        tiles = results_card(render(demo, "digest"))
        tips = {k[len("tile-"):]: v for k, v in tips_in(tiles).items()}
        metrics = {m["id"]: m for m in demo["metrics"] if m["id"] in tips}
        self.assertEqual(sorted(metrics), sorted(demo["headline_metric_ids"]))
        for ident, metric in metrics.items():
            with self.subTest(tile=ident):
                tip = metric_tip(metric)
                self.assertEqual(tip.lines, ())
                self.assertEqual(tips[ident], [html.escape(part) for part in (tip.summary, tip.direction) if part])
                self.assertNotIn("across 4", " ".join(tips[ident]))

    def test_mean_metric_with_trials_without_a_value_shows_the_notice(self):
        """A per-trial mean over fewer trials than completed names the trials without a value, as a rate does."""
        data = self.one_arm()
        data["metrics"].append({"id": "share", "label": "Hidden checks passed", "definition": "Fictional share.",
                                "unit": "percent", "aggregation": "mean_per_completed_trial",
                                "direction": "higher", "comparison_eligible": False})
        variant = data["variants"][0]
        completed = [r for r in variant["results"] if r["status"] == "completed"]
        for index, result in enumerate(completed):
            result.setdefault("scores", {})["share"] = None if index == 0 else 90.0
        variant["summary"].append({"metric_id": "share", "value": 90.0, "numerator": None,
                                   "denominator": len(completed) - 1})
        results = section(render(data, "digest"), "scores")
        stat = results[results.index('data-metric="share"'):]
        stat = stat[:stat.index("</div>")]
        self.assertIn(f'<span class="partial">1 trial without a value · test case '
                      f'<a href="#case-{completed[0]["case_id"]}">{completed[0]["case_id"]}</a></span>', stat)

    def test_last_metric_tile_opens_its_tip_toward_the_left(self):
        tiles = results_card(render(self.with_cost_metrics(self.one_arm()), "digest"))
        tips = re.findall(r'<span class="tip( tip-end)?" role="tooltip" id="tip-tile-', tiles)
        self.assertEqual(tips, ["", "", " tip-end"])

    def test_multi_arm_tile_names_each_version_and_its_difference(self):
        self.data["headline_metric_ids"] = ["correct"]
        summary = results_card(render(self.data, "digest"))
        tile = summary[summary.index('class="tile tile-compare"'):]
        tile = tile[:tile.index("</div>")]
        self.assertIn('<span class="tile-arm">Current /review</span>', tile)
        self.assertIn('<span class="tile-arm">Require a failure path</span>', tile)
        self.assertIn('<span class="comparison-label">Same as baseline</span>', tile)

    def test_multi_arm_tile_never_rounds_a_difference_away(self):
        """A tile beside a Better or Worse label shows values that differ, at the Results table's precision."""
        metric = next(m for m in self.data["metrics"] if m["id"] == "found")
        metric.update(unit="tokens", aggregation="mean_per_trial", direction="lower", comparison_eligible=True)
        metric.pop("best_possible", None)
        metric.pop("best_possible_note", None)
        for variant, value in zip(self.data["variants"], (2_148_050, 2_149_990)):
            next(r for r in variant["summary"] if r["metric_id"] == "found")["value"] = value
            for result in variant["results"]:
                if "found" in result.get("scores", {}):
                    result["scores"]["found"] = value
        self.data["headline_metric_ids"] = ["found"]
        output = render(self.data, "digest")
        tile = results_card(output)
        tile = tile[tile.index('<ul class="tile-arms">'):tile.index("</ul>")]
        values = re.findall(r'<strong class="numeric">(?:<span[^>]*>)?([^<]+)<', tile)
        self.assertEqual(len(values), 2)
        self.assertNotEqual(values[0], values[1])
        self.assertIn("Worse vs baseline", tile)
        row = section(output, "scores")
        row = row[row.index("<strong>Known defects found</strong>"):]
        row = row[:row.index("</tr>")]
        self.assertEqual(values, re.findall(r'<strong class="numeric"[^>]*>([^<]+)</strong>', row))

    def test_unknown_metric_tile_is_omitted(self):
        self.data.pop("conclusion")
        self.data["run"].update(status="planned", elapsed_seconds=None)
        for variant in self.data["variants"]:
            variant.update(status="planned", completed=0, results=[])
            for row in variant["summary"]:
                row.update(value=None, numerator=None, denominator=None)
        output = render(self.data, "digest")
        summary = section(output, "summary")
        self.assertNotIn("verdict-tiles", section(output, "scores"))
        self.assertNotIn('class="answer ', summary)
        self.assertIn("No trial has run yet.", summary)
        self.assertLess(summary.index("run-line"), summary.index("verdict-question"))

    def test_answer_and_next_step_sit_in_the_summary_once(self):
        output = render(self.data, "digest")
        summary = section(output, "summary")
        answer = self.data["conclusion"]["answer"]
        self.assertEqual(output.count(answer), 1)
        self.assertIn(answer, summary)
        self.assertIn('class="answer answer-regression"', summary)
        self.assertIn('<span class="answer-status">Regression</span>', summary)
        self.assertIn('<div class="verdict-next"><p class="label">Next</p>'
                      '<p class="next-text">Keep the current /review skill.'
                      ' <a href="#next-steps">Both next steps</a></p></div></div></section>', output)
        self.assertLess(summary.index("verdict-question"), summary.index('class="answer '))
        self.assertNotIn("The eval author wrote this answer.", output)
        del self.data["conclusion"]["next_steps"]
        output = render(self.data, "digest")
        self.assertNotIn(">Next<", output)
        self.assertNotIn("verdict-next", output)

    def tile_labels(self, data):
        summary = results_card(render(data, "digest"))
        return summary, tile_names(summary)

    def test_no_repair_tile_when_no_case_needs_repair(self):
        """Fair failures only: a zero repair tile would take a headline place to say nothing."""
        self.assertTrue(self.data["conclusion"]["failures"])
        for data in (self.data, self.one_arm()):
            summary, labels = self.tile_labels(data)
            self.assertNotIn("Test cases that need repair", labels)

    def test_comparison_summary_shows_cost_difference(self):
        """Fictional usage: 84 s against 110 s and 8,400 against 10,300 input tokens."""
        summary, labels = self.tile_labels(self.data)
        self.assertEqual(labels[-1], "Time and input tokens")
        tile = summary[summary.index('<dt>Time and input <span class="label-end">tokens<'):]
        tile = tile[:tile.index("</div>")]
        self.assertIn('<button type="button" class="info" aria-label="About Time and input tokens" '
                      'aria-describedby="tip-gen-cost">', tile)
        self.assertEqual(tips_in(tile)["gen-cost"], ["Each version&#x27;s trial times and input tokens, added over "
                                                     "all its trials.", "Setup and grading are not counted."])
        self.assertIn('<span class="tip tip-end" role="tooltip" id="tip-gen-cost"><span class="tip-line">', tile)
        self.assertIn('<strong class="numeric" title="110 s">1 min 50 s</strong> <span class="delta delta-worse">', tile)
        self.assertIn("Worse · 31% more</span>", tile)
        self.assertIn("10.3K</strong> input tokens <span class=\"delta delta-worse\">", tile)
        self.assertIn("Worse · 23% more</span>", tile)
        self.assertIn('<svg class="glyph"', tile)
        baseline = tile[:tile.index("</li>")]
        self.assertNotIn("delta", baseline)

    def test_cost_tile_says_unknown_and_computes_nothing_without_a_value(self):
        self.data["variants"][0]["usage"]["seconds"] = None
        self.data["variants"][1]["usage"]["input_tokens"] = None
        summary, _ = self.tile_labels(self.data)
        tile = summary[summary.index('<dt>Time and input <span class="label-end">tokens<'):]
        tile = tile[:tile.index("</div>")]
        self.assertIn('<span class="delta delta-unknown">Difference unknown</span>', tile)
        self.assertNotIn("%", tile)
        self.assertEqual(tile.count("Unknown</span>"), 2)

    def test_cost_tile_only_without_a_time_or_token_headline(self):
        data = self.with_cost_metrics(self.data)
        data["headline_metric_ids"] = ["correct", "tokens"]
        validate(data)
        _, labels = self.tile_labels(data)
        self.assertNotIn("Time and input tokens", labels)
        self.assertNotIn("Time and input tokens", self.tile_labels(self.one_arm())[1])
        for variant in self.data["variants"]:
            variant["usage"] = {key: None for key in variant["usage"]}
        self.assertNotIn("Time and input tokens", self.tile_labels(self.data)[1])

    def test_cost_and_repair_tiles_share_the_tile_cap(self):
        self.data["headline_metric_ids"] = ["correct", "found", "unsupported", "missed"]
        self.data["conclusion"]["failures"][0]["kind"] = "case-defect"
        _, labels = self.tile_labels(self.data)
        self.assertEqual(len(labels), 5)
        self.assertEqual(labels[-2:], ["Time and input tokens", "Test cases that need repair"])

    def test_generated_tiles_never_share_a_tip_id_with_a_metric(self):
        """Metrics called `cost` and `repair` beside the generated cost and repair tiles: every ID is unique and
        each `aria-describedby` names the tip of its own tile."""
        data = copy.deepcopy(self.data)
        renames = {"found": "cost", "unsupported": "repair"}
        for metric in data["metrics"]:
            metric["id"] = renames.get(metric["id"], metric["id"])
        for variant in data["variants"]:
            for row in variant["summary"]:
                row["metric_id"] = renames.get(row["metric_id"], row["metric_id"])
            for result in variant["results"]:
                result["scores"] = {renames.get(k, k): v for k, v in (result.get("scores") or {}).items()}
        data["headline_metric_ids"] = ["correct", "cost", "repair"]
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        validate(data)
        output = render(data, "digest")
        body = output[output.index("<body>"):output.index("<script>")]
        ids = re.findall(r'\sid="([^"]+)"', body)
        self.assertEqual(len(ids), len(set(ids)))
        tips = tips_in(body)
        for name, ident in (("Time and input tokens", "tip-gen-cost"),
                            ("Test cases that need repair", "tip-gen-repair")):
            self.assertIn(f'aria-label="About {name}" aria-describedby="{ident}"', body)
        self.assertTrue(tips["gen-cost"][0].startswith("Each version&#x27;s trial times"))
        self.assertTrue(tips["gen-repair"][0].startswith("These test cases are broken"))
        self.assertIn('aria-describedby="tip-tile-cost"', body)
        self.assertIn('aria-describedby="tip-tile-repair"', body)
        for ident in re.findall(r'aria-describedby="([^"]+)"', body):
            self.assertEqual(ids.count(ident), 1, ident)

    def test_repair_tile_links_each_case_defect(self):
        data = self.one_arm()
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        output = render(data, "digest")
        summary = results_card(output)
        self.assertIn('<dt>Test cases that need <span class="label-end">repair<span class="has-info">'
                      '<button type="button" class="info" '
                      'aria-label="About Test cases that need repair" aria-describedby="tip-gen-repair">', summary)
        # The tip says why in one sentence, then names each case defect and its cause on a line of its own.
        cause = data["conclusion"]["failures"][0]["cause"]
        self.assertEqual(tips_in(summary)["gen-repair"],
                         ["These test cases are broken, so their failures say nothing about the version. Repair them "
                          "before you compare versions.", f"scope-leak: {cause}"])
        self.assertIn('</span></span></span></dt><dd class="tile-value numeric">1</dd>'
                      '<dd class="tile-sub">3 of 4 test cases fit · <a href="#case-scope-leak">scope-leak</a></dd>', summary)
        self.assertIn('id="case-scope-leak"', output)
        del data["conclusion"]["failures"]
        self.assertNotIn("Test cases that need repair", render(data, "digest"))

    def stop_candidate(self):
        """The fictional candidate stops after 2 of its 4 trials, so the run is incomplete."""
        candidate = self.data["variants"][1]
        candidate.update(status="incomplete", completed=2, results=candidate["results"][:2])
        candidate["summary"][0].update(value=100, numerator=2, denominator=2)
        next(r for r in candidate["summary"] if r["metric_id"] == "missed").update(value=0)
        for row in candidate["summary"][1:]:
            row["denominator"] = 2
        self.data["run"]["status"] = "incomplete"
        self.data["conclusion"] = {"status": "incomplete", "text": "Two trials did not run."}

    def test_run_line_shows_only_for_a_run_that_is_not_complete(self):
        """A complete run shows no run line and no plan; an unfinished run leads with an alert and its details."""
        for data in (self.data, self.one_arm()):
            output = render(data, "digest")
            self.assertNotIn("run-line", output[output.index("<body>"):])
            for hidden in (data["run"]["phase"], data["budget"]["note"]):
                self.assertNotIn(hidden, output)
            for hidden in ("trials completed", "wall clock"):
                self.assertNotIn(hidden, section(output, "summary"))
        self.stop_candidate()
        summary = section(render(self.data, "digest"), "summary")
        line = summary[summary.index('<details class="run-line'):]
        self.assertTrue(line.startswith('<details class="run-line run-incomplete run-alert">'))
        self.assertIn("This run stopped before every trial finished.", line)
        self.assertIn("6 of 8 trials completed across 2 versions", line)
        self.assertIn("3 min 22 s wall clock of a 20 min limit (includes setup and grading)", line)
        detail = line[line.index('class="run-detail"'):]
        self.assertIn(self.data["run"]["phase"], detail)
        self.assertIn(self.data["budget"]["note"], detail)
        self.assertLess(summary.index("run-line"), summary.index("verdict-about"))
        self.assertNotIn("verdict-tiles", summary)

    def test_run_time_wording(self):
        self.stop_candidate()
        self.data["budget"]["max_seconds"] = 50400
        self.assertIn("3 min 22 s wall clock of a 14 h limit", render(self.data, "digest"))
        self.data["budget"]["max_seconds"] = 480
        self.assertIn("3 min 22 s wall clock of an 8 min limit", render(self.data, "digest"))
        self.data["budget"]["max_seconds"] = None
        self.data["run"]["elapsed_seconds"] = None
        output = render(self.data, "digest")
        self.assertIn('<span>Wall-clock time <span class="unknown">Unknown</span></span>', output)

    def test_setup_states_each_fact_once(self):
        output = render(self.data, "digest")
        setup = section(output, "setup")
        self.assertEqual(output.count(self.data["dataset"]["provenance"]), 1)
        self.assertIn(self.data["dataset"]["provenance"], setup)
        self.assertEqual(output.count(self.data["variants"][0]["revision"]), 1)
        # The purpose is in the summary's About block only.
        for data in (self.data, self.one_arm()):
            output = render(data, "digest")
            for paragraph in data["purpose"].split("\n\n"):
                self.assertEqual(output.count(paragraph), 1)
                self.assertIn(paragraph, section(output, "summary"))

    def run_facts(self, data):
        output = render(data, "digest")
        facts = section(output, "dataset")
        return output, facts[facts.index('<p class="hint run-facts">'):facts.index("</p>", facts.index("run-facts"))]

    def test_one_arm_run_facts_are_one_short_line_that_says_each_fact_once(self):
        """The version's changes, the runtime and the revision, once; no provenance, full hash or path."""
        one_arm = self.one_arm()
        variant = one_arm["variants"][0]
        variant["changes"] = ["Baseline of this report.", "Current /review", "plain: no project notes, no skills"]
        variant["runtime"] = "Fictional runner 2.4.1 · model-x high · measured: 2.4.1 (Fictional runner)"
        variant["revision"] = "ab" * 20
        one_arm["dataset"]["version"] = "plan sha256 " + "0123456789abcdef" * 4
        one_arm["dataset"]["provenance"] = "Written for the package; see cases/<id>/case.json and plan.json."
        output, facts = self.run_facts(one_arm)
        self.assertNotIn("What ran", output[output.index("<body>"):])
        text = re.sub(r"<[^>]+>", "", facts)
        # A revision that is a long hash shows as its first 8 characters, and never in full without a link.
        self.assertEqual(text, "Version plain: no project notes, no skills · "
                               "Runtime Fictional runner 2.4.1, model-x high · Revision abababab")
        self.assertIn('<span class="run-facts-label">Version</span> plain:', facts)
        self.assertLessEqual(len(text), 160)
        self.assertNotIn("/", text)
        self.assertIsNone(re.search(r"[0-9a-fA-F]{32,}", text))
        body = output[output.index("<body>"):]
        for gone in ("Baseline of this report", "measured:", "cases/&lt;id&gt;", "0123456789abcdef", "ab" * 20):
            self.assertNotIn(gone, body)
        for fact in ("plain: no project notes", "model-x high", "Fictional runner 2.4.1"):
            self.assertEqual(body.count(fact), 1, fact)
        # The subtitle already counts the test cases, so the facts line does not.
        self.assertNotIn("test cases", text)
        # Without changes or a runtime the line names the revision alone; with Raw results, which list the
        # revision, there is no line.
        variant["changes"], variant["runtime"] = ["Baseline of this report."], None
        self.assertEqual(re.sub(r"<[^>]+>", "", self.run_facts(one_arm)[1]), "Revision abababab")
        one_arm["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        self.assertNotIn('class="hint run-facts"', render(one_arm, "digest"))

    def test_run_facts_enforce_their_bounds_in_code(self):
        """No final period, no double colon, each entry once, no path or hash, and about 160 characters."""
        one_arm = self.one_arm()
        variant = one_arm["variants"][0]
        variant["changes"] = ["Reference version before any fictional change.",
                              "Reference version before any fictional change."]
        variant["runtime"] = "Fictional runner 2.4 · /opt/fictional/runner · sha " + "0123456789abcdef" * 3
        _, facts = self.run_facts(one_arm)
        text = re.sub(r"<[^>]+>", "", facts)
        self.assertEqual(text, "Version Reference version before any fictional change · Runtime Fictional runner 2.4"
                               " · Revision Fictional baseline revision")
        self.assertNotIn("::", text)
        for runtime in ("Runner in ~/fictional", "Runner in ./bin", "Priced from fictional/prices.json"):
            variant["runtime"] = f"Fictional runner 2.4 · {runtime}"
            with self.subTest(runtime=runtime):
                self.assertIn("Fictional runner 2.4 · <span class=\"run-facts-label\">Revision</span>",
                              self.run_facts(one_arm)[1])
        # A command name with one slash is not a path.
        variant["runtime"] = "Fictional runner 2.4 · the /review skill"
        self.assertIn("Fictional runner 2.4, the /review skill · <span class=\"run-facts-label\">Revision</span>",
                      self.run_facts(one_arm)[1])
        # A long line is cut at a word, with an ellipsis, to about 160 characters.
        variant["changes"] = [" ".join(["fictional"] * 12), " ".join(["change"] * 12)]
        variant["runtime"] = " ".join(["runtime"] * 10)
        text = re.sub(r"<[^>]+>", "", self.run_facts(one_arm)[1])
        self.assertLessEqual(len(text), 160)
        self.assertGreater(len(text), 140)
        # The cut parts end in an ellipsis; the revision keeps its place at the end of the line.
        self.assertRegex(text, r"(?:fictional|change|runtime)\u2026 · Revision Fictional baseline revision$")

    def test_a_long_change_list_never_pushes_the_revision_out(self):
        """The revision is the only line that names the version that produced the result, so the other parts share
        what it leaves, and its link stays."""
        one_arm = self.one_arm()
        variant = one_arm["variants"][0]
        variant["changes"] = [" ".join(["fictional"] * 30)]
        variant["runtime"] = " ".join(["runtime"] * 20)
        variant["revision"], variant["revision_url"] = "fictional release 3", "https://example.invalid/fictional/3"
        validate(one_arm)
        _, facts = self.run_facts(one_arm)
        text = re.sub(r"<[^>]+>", "", facts)
        self.assertIn('<a href="https://example.invalid/fictional/3" title="fictional release 3">'
                      'fictional release 3</a>', facts)
        self.assertTrue(text.endswith("Revision fictional release 3"))
        self.assertLessEqual(len(text), 160)
        self.assertIn("\u2026", text)

    def test_a_tile_of_a_scoped_metric_says_which_test_cases_it_covers(self):
        data = self.one_arm()
        metric, scoped = data["metrics"][0]["id"], "missing-check"
        for result in data["variants"][0]["results"]:
            if result["case_id"] != scoped:
                result["scores"].pop(metric, None)
        row = next(r for r in data["variants"][0]["summary"] if r["metric_id"] == metric)
        row.update(value=100, numerator=1, denominator=1, note="1 of 1 scoped test case matches.")
        data["conclusion"].pop("failures", None)
        data["metrics"][0]["case_ids"] = [scoped]
        data["headline_metric_ids"] = [metric]
        validate(data)
        summary = results_card(render(data, "digest"))
        self.assertIn(f"applies to 1 of {cases_text(len(data['dataset']['cases']))}", summary)

    def test_one_arm_run_line_names_the_revision_without_raw_results(self):
        """A started one-arm run without linked files still says which exact version produced the result."""
        one_arm = self.one_arm()
        variant = one_arm["variants"][0]
        variant["changes"], variant["runtime"] = ["Fictional change set"], "Fictional runner 2.4"
        variant["revision"] = "fictional release 3"
        variant.pop("revision_url", None)
        validate(one_arm)
        _, facts = self.run_facts(one_arm)
        self.assertEqual(re.sub(r"<[^>]+>", "", facts),
                         "Version Fictional change set · Runtime Fictional runner 2.4 · Revision fictional release 3")
        self.assertIn('<span class="run-facts-label">Revision</span> fictional release 3', facts)
        self.assertNotIn("<a ", facts)
        # A long hash with a source link: its first 8 characters link there; the title holds the full value.
        full = "0123456789abcdef" * 2 + "01234567"
        variant["revision"], variant["revision_url"] = full, "https://example.invalid/fictional/commit/1"
        validate(one_arm)
        output, facts = self.run_facts(one_arm)
        self.assertIn('<span class="run-facts-label">Revision</span> '
                      f'<a href="https://example.invalid/fictional/commit/1" title="{full}">01234567</a>', facts)
        self.assertEqual(re.sub(r"<[^>]+>", "", facts)[-17:], "Revision 01234567")
        # Neither a label nor a link to show: a revision that is a path stays in the JSON.
        variant["revision"] = "fictional/build/out.txt"
        variant.pop("revision_url")
        _, facts = self.run_facts(one_arm)
        self.assertNotIn("Revision", facts)
        self.assertNotIn("out.txt", facts)
        # A revision the line already says is not said twice.
        variant["revision"] = "Fictional change set"
        _, facts = self.run_facts(one_arm)
        self.assertNotIn("Revision", facts)
        # A long revision is cut with the rest of the line, at about 160 characters.
        variant["revision"] = " ".join(["revision"] * 30)
        text = re.sub(r"<[^>]+>", "", self.run_facts(one_arm)[1])
        self.assertLessEqual(len(text), 160)
        self.assertTrue(text.endswith("revision…"))

    def test_run_line_and_raw_results_shorten_a_revision_the_same_way(self):
        """One rule: a long hex revision shows its first 8 characters in both places; a label of digits only, such
        as a date stamp, and a short hex label show in full."""
        cases = {"0123456789abcdef" * 2 + "01234567": "01234567", "abcdef012345": "abcdef01",
                 "202612031200": "202612031200", "abcdef01234": "abcdef01234"}
        for value, shown in cases.items():
            with self.subTest(revision=value):
                one_arm = self.one_arm()
                one_arm["variants"][0]["revision"] = value
                one_arm["variants"][0].pop("revision_url", None)
                _, facts = self.run_facts(one_arm)
                self.assertTrue(re.sub(r"<[^>]+>", "", facts).endswith(f"Revision {shown}"), facts)
                one_arm["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
                raw = section(render(one_arm, "digest"), "evidence")
                self.assertIn(f"<dt>Revision</dt><dd>{shown}</dd>", raw)

    def test_one_arm_raw_results_keep_the_dataset_provenance_and_revision(self):
        one_arm = self.one_arm()
        one_arm["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(one_arm, "digest")
        raw = section(output, "evidence")
        self.assertIn('<dl class="raw-facts"><dt>Dataset</dt><dd>Review defects and clean changes, version '
                      'fictional-seed-v1</dd>', raw)
        self.assertIn(f'<dt>Provenance</dt><dd>{one_arm["dataset"]["provenance"]}</dd>', raw)
        self.assertIn("<dt>Revision</dt><dd>Fictional baseline revision</dd>", raw)
        for fact in (one_arm["dataset"]["provenance"], "Fictional baseline revision"):
            self.assertEqual(output.count(fact), 1, fact)
        # A comparison states them in its setup section, so its Raw results do not.
        self.data["artifacts"] = one_arm["artifacts"]
        self.assertNotIn('class="raw-facts"', render(self.data, "digest"))

        many = section(render(self.data, "digest"), "setup")
        self.assertIn("<h2>Versions compared</h2>", many)
        self.assertIn('Current /review <span class="role">Baseline</span>', many)
        self.assertNotIn('class="bar"', many)

    def planned(self, data):
        data.pop("conclusion", None)
        data["run"].update(status="planned", elapsed_seconds=None)
        for variant in data["variants"]:
            variant.update(status="planned", completed=0, results=[])
            for row in variant["summary"]:
                row.update(value=None, numerator=None, denominator=None)
        return data

    def test_planned_run_shows_setup_and_rules_before_results(self):
        """A briefing answers what runs, on which cases, and what must not regress before any result."""
        for data in (self.planned(copy.deepcopy(self.data)), self.planned(self.one_arm())):
            output = render(data, "digest")
            results = output.index('<section id="scores">')
            self.assertLess(output.index('<section id="summary"'), output.index('<section id="setup">'))
            self.assertLess(output.index('<section id="setup">'), results)
            setup = section(output, "setup")
            self.assertLess(output.index(data["purpose"].split("\n\n")[0]), output.index('<section id="setup">'))
            facts = [data["dataset"]["provenance"], data["guardrails"][0]]
            facts += [change for variant in data["variants"] for change in variant["changes"]]
            for fact in facts:
                self.assertIn(fact, setup)
                self.assertLess(output.index(fact), results)
            # The rules are an open list in the setup section, listed once, and not inside a disclosure.
            self.assertIn("<h3>Rules this eval follows</h3>", setup)
            self.assertNotIn("<details", setup[setup.index("Rules this eval follows"):])
            for rule in data["guardrails"]:
                self.assertEqual(output.count(rule), 1)
            self.assertNotIn("Rules this eval follows", section(output, "scores"))
            nav = output[output.index('<nav aria-label="Report sections">'):]
            nav = nav[:nav.index("</nav>")]
            self.assertLess(nav.index('href="#setup"'), nav.index('href="#scores"'))
        one = render(self.planned(self.one_arm()), "digest")
        self.assertIn("<h2>What will run</h2>", one)
        self.assertIn('<a href="#setup">What will run</a>', one)

    def test_started_run_keeps_setup_after_test_cases_and_rules_in_methods(self):
        """A started comparison keeps its setup after the test cases and its rules in the methods disclosure. A
        started one-arm run has no setup section; its rules stay in the JSON."""
        output = render(self.data, "digest")
        order = [output.index(f'<section id="{ident}"') for ident in ("summary", "scores", "conclusion", "dataset",
                                                                       "setup")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("Rules this eval follows", section(output, "setup"))
        self.assertIn("Rules this eval follows", section(output, "scores"))
        nav = output[output.index('<nav aria-label="Report sections">'):]
        nav = nav[:nav.index("</nav>")]
        self.assertLess(nav.index('href="#dataset"'), nav.index('href="#setup"'))
        one = render(self.one_arm(), "digest")
        self.assertNotIn('<section id="setup"', one)
        self.assertNotIn("Rules this eval follows", one)

    def nav_labels(self, output):
        nav = output[output.index('<nav aria-label="Report sections">'):]
        return re.findall(r'<a href="#([^"]+)">([^<]+)</a>', nav[:nav.index("</nav>")])

    def summary_labels(self, output):
        return row_labels(section(output, "summary"))

    def test_summary_card_has_a_visible_title_and_ends_with_next(self):
        """Summary: Eval scope, the questions, the answers, What we learned and Next, in that order, under a
        visible card title like the lower sections'."""
        output = render(self.data, "digest")
        summary = section(output, "summary")
        self.assertTrue(summary.startswith('<section id="summary" aria-labelledby="summary-title">'
                                           '<div class="section-heading"><h2 id="summary-title">Summary</h2></div>'
                                           '<div class="verdict">'))
        self.assertNotIn("visually-hidden", summary[:summary.index('<div class="verdict">')])
        self.assertEqual(self.summary_labels(output), ["Eval scope", "Question", "Answer", "What we learned", "Next"])
        parts = ["verdict-about", "verdict-question", 'class="answer ', "verdict-learned", "verdict-next"]
        self.assertEqual(sorted(parts, key=summary.index), parts)
        # What we learned is body text, with a link to the numbered learnings; Next follows it as a plain row.
        learned = summary[summary.index('<div class="verdict-learned">'):summary.index('<div class="verdict-next">')]
        self.assertEqual(learned, f'<div class="verdict-learned"><p class="label">What we learned</p>'
                                  f'<p class="learned-text">{html.escape(self.data["conclusion"]["text"])}'
                                  ' <a href="#conclusion">All 3 learnings</a></p></div>')
        self.assertTrue(summary.endswith('<a href="#next-steps">Both next steps</a></p></div></div>'))
        # Two learnings read "Both"; one learning has no link.
        self.data["conclusion"]["learnings"] = self.data["conclusion"]["learnings"][:2]
        self.assertIn('<a href="#conclusion">Both learnings</a>', render(self.data, "digest"))
        self.data["conclusion"]["learnings"] = self.data["conclusion"]["learnings"][:1]
        self.assertNotIn('learnings</a>', render(self.data, "digest"))
        # A run that is not complete opens the card with its run line.
        self.stop_candidate()
        self.data["conclusion"]["answer"] = "Fictional: no answer yet."
        summary = section(render(self.data, "digest"), "summary")
        self.assertLess(summary.index('<details class="run-line'), summary.index("verdict-about"))
        self.assertEqual(row_labels(summary), ["Eval scope", "Question", "Answer", "What we learned"])

    def test_results_card_rows_and_the_failures_anchor(self):
        """Results opens with one card: Key numbers, Glossary, Test case outcomes, Failures. The metric groups
        follow it. The test case rows' links to the failures land on the card's last row."""
        output = render(self.data, "digest")
        scores = section(output, "scores")
        card = results_card(output)
        self.assertTrue(scores.startswith('<section id="scores"><div class="section-heading"><h2>Results</h2></div>'
                                          '<div class="verdict results-card">'))
        self.assertEqual(row_labels(card), ["Key numbers", "Glossary", "Test case outcomes", "Failures"])
        self.assertLess(scores.index('class="verdict results-card"'), scores.index('<div class="results-group"'))
        self.assertEqual(output.count('id="failures"'), 1)
        self.assertIn('<div class="verdict-failures" id="failures"><p class="label">Failures</p>'
                      '<ul class="failure-list"><li class="failure">', card)
        self.assertIn('<a href="#failures">Read the cause and action</a>', section(output, "dataset"))
        for part in ("verdict-tiles", "verdict-terms", "outcome-strip", "failure-list"):
            self.assertNotIn(part, section(output, "summary"))
        # Without reviewed failures the card has no Failures row and no empty row.
        del self.data["conclusion"]["failures"]
        card = results_card(render(self.data, "digest"))
        self.assertEqual(row_labels(card), ["Key numbers", "Glossary", "Test case outcomes"])
        self.assertNotIn('id="failures"', card)

    def test_nav_follows_page_order_with_short_labels(self):
        self.data["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(self.data, "digest")
        self.assertEqual(self.nav_labels(output), [("scores", "Results"), ("conclusion", "Learnings"),
                                                   ("dataset", "Test cases"), ("setup", "Versions"),
                                                   ("evidence", "Raw results")])
        order = [output.index(f'<section id="{ident}"') for ident, _ in self.nav_labels(output)]
        self.assertEqual(order, sorted(order))
        self.assertNotIn(">What we learned</a>", output)
        self.assertEqual(self.nav_labels(render(self.one_arm(), "digest")),
                         [("scores", "Results"), ("conclusion", "Learnings"), ("dataset", "Test cases"),
                          ("evidence", "Raw results")])
        briefing = render(self.planned(copy.deepcopy(self.data)), "digest")
        self.assertEqual([ident for ident, _ in self.nav_labels(briefing)],
                         ["setup", "scores", "dataset", "evidence"])

    def test_page_without_a_conclusion_keeps_both_cards_short(self):
        self.data.pop("conclusion")
        output = render(self.data, "digest")
        self.assertEqual(self.summary_labels(output), ["Eval scope", "Question"])
        self.assertEqual(row_labels(results_card(output)), ["Key numbers", "Glossary", "Test case outcomes"])
        self.assertNotIn('id="conclusion"', output)
        self.assertNotIn('href="#conclusion"', output)
        self.assertNotIn("verdict-learned", output)
        self.assertNotIn("verdict-next", output)

    def test_one_version_page_uses_the_same_two_cards(self):
        output = render(self.one_arm(), "digest")
        self.assertEqual(self.summary_labels(output), ["Eval scope", "Question", "Answer", "What we learned", "Next"])
        self.assertEqual(row_labels(results_card(output)), ["Key numbers", "Glossary", "Test case outcomes",
                                                            "Failures"])
        order = [output.index(f'<section id="{ident}"') for ident in ("summary", "scores", "conclusion", "dataset")]
        self.assertEqual(order, sorted(order))
        self.assertIn('<h2 id="conclusion-title">Learnings in detail</h2>', output)

    def test_briefing_keeps_setup_first_and_a_card_without_empty_rows(self):
        output = render(self.planned(copy.deepcopy(self.data)), "digest")
        order = [output.index(f'<section id="{ident}"') for ident in ("summary", "setup", "scores", "dataset")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(self.summary_labels(output), ["Eval scope", "Question"])
        # No trial has a value, so there are no tiles; the glossary and the planned test cases still show.
        self.assertEqual(row_labels(results_card(output)), ["Glossary", "Test case outcomes"])
        self.assertNotIn('<div class="verdict-numbers">', output)

    def test_what_we_learned_warns_past_three_sentences(self):
        """The summary sums up the run in two or three sentences; a longer one renders with a warning."""
        data = self.one_arm()
        self.assertEqual(summary_warnings(data), [])
        data["conclusion"]["text"] = "One. Two. Three. Four."
        self.assertEqual(summary_warnings(data), ['"What we learned" has 4 sentences; use at most 3'])
        self.assertIn('<p class="learned-text">One. Two. Three. Four.', render(data, "digest"))
        # Text that the summary does not show as What we learned never warns.
        data["conclusion"]["answer"] = data["conclusion"]["text"]
        self.assertEqual(summary_warnings(data), [])
        del data["conclusion"]["answer"]
        self.assertEqual(summary_warnings(data), [])
        with tempfile.TemporaryDirectory() as folder:
            data["conclusion"]["answer"] = "Fictional answer."
            source, target = Path(folder) / "report.json", Path(folder) / "report.html"
            source.write_text(json.dumps(data), encoding="utf-8")
            done = subprocess.run([sys.executable, str(SCRIPTS / "render_report.py"), "--input", str(source),
                                   "--output", str(target)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('render_report: warning: "What we learned" has 4 sentences; use at most 3', done.stderr)

    def test_csp_hashes_the_constant_script(self):
        output = render(self.data, "digest")
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', output).group(1)
        self.assertEqual(policy, content_security_policy())
        for part in ("default-src 'none'", "style-src 'unsafe-inline'", "base-uri 'none'", "form-action 'none'"):
            self.assertIn(part, policy)
        script_src = re.search(r"script-src ([^;]+);", policy).group(1)
        expected = base64.b64encode(hashlib.sha256(REPORT_SCRIPT.encode("utf-8")).digest()).decode("ascii")
        self.assertEqual(script_src, f"'sha256-{expected}'")
        self.assertEqual(output.count("<script"), 1)
        self.assertEqual(output.split("<script>", 1)[1].split("</script>", 1)[0], REPORT_SCRIPT)
        for banned in ("</", "innerHTML", "eval", "fetch", "XMLHttpRequest", "localStorage", "sessionStorage", "import("):
            self.assertNotIn(banned, REPORT_SCRIPT)

    def test_untrusted_labels_stay_inert_in_the_frame(self):
        attack = '</script><script>alert(1)</script>'
        self.data["decision"] = attack
        self.data["variants"][1]["label"] = attack
        self.data["run"]["phase"] = attack
        self.data["budget"]["note"] = 'x" onmouseover="alert(1)'
        output = render(self.data, "digest")
        self.assertEqual(output.count("<script"), 1)
        self.assertNotIn('onmouseover="alert', output)
        self.assertIn("&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;", section(output, "summary"))
        self.assertIn("with “&lt;/script&gt;", output)

    def test_informative_note_drops_every_coverage_wording_and_the_tiles_own_counts(self):
        from report_format import informative_note
        row = {"numerator": 14, "denominator": 16}
        for coverage in ("1 trial has no value.", "2 trials without a value.", "3 trials lack a value.",
                         "Missing for 2 trials.", "1 trial left unknown.", "14 of 16 trials passed."):
            with self.subTest(coverage=coverage):
                self.assertEqual(informative_note(coverage, row), "")
        # A clause that explains why a value is unknown tells the reader something the counts do not.
        self.assertEqual(informative_note("Missing source traces prevented verification of these grades.", row),
                         "Missing source traces prevented verification of these grades.")
        self.assertEqual(informative_note("Counts only the 12 retried trials.", row),
                         "Counts only the 12 retried trials.")
        # Thousands separators do not hide the tile's own counts; a kept clause always ends in a period.
        self.assertEqual(informative_note("1,400 of 1,600 trials passed", {"numerator": 1400, "denominator": 1600}), "")
        self.assertEqual(informative_note("Graded by a second reviewer", row), "Graded by a second reviewer.")

    def test_overhead_time_tip_never_names_parallel_trials(self):
        from report_results import total_tip
        data = {"variants": [{"usage": {"seconds": 100}, "overhead": {"seconds": 900}}],
                "run": {"status": "complete", "elapsed_seconds": 200}}
        self.assertNotIn("parallel", total_tip(data, "overhead", "seconds"))


if __name__ == "__main__":
    unittest.main()
