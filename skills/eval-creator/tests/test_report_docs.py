"""The report format reference matches the renderer's script and layout contract."""
import copy
import html
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from render_report import render  # noqa: E402
from report_format import format_value  # noqa: E402
from report_schema import validate  # noqa: E402
from report_script import REPORT_SCRIPT  # noqa: E402

DOC = (ROOT / "references" / "report-format.md").read_text(encoding="utf-8")
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")


class ReportDocsTest(unittest.TestCase):
    def test_doc_does_not_claim_no_scripts(self):
        self.assertNotRegex(DOC, r"(?i)\bno scripts\b")
        self.assertIn("one fixed inline script", DOC)
        self.assertIn("SHA-256", DOC)

    def test_script_stays_inert(self):
        self.assertNotIn("fetch(", REPORT_SCRIPT)
        self.assertNotIn("eval(", REPORT_SCRIPT)

    def test_doc_describes_page_layout_and_one_arm_run(self):
        self.assertIn("## Page layout", DOC)
        self.assertRegex(DOC, r"(?i)one-arm run shows each metric group as a stat grid")

    def test_doc_names_every_new_conclusion_field(self):
        for field in ("failures", "findings", "limits", "next_steps", "headline_metric_ids", "outcome_metric"):
            self.assertRegex(DOC, rf"`[a-z_.]*{field}`", field)

    def test_skill_stays_short_and_names_next_steps(self):
        self.assertLess(len(SKILL.splitlines()), 500)
        self.assertRegex(SKILL, r"next_steps")
        self.assertIsNone(re.search(r"/Users/", DOC + SKILL))


    def test_layout_list_names_the_headings_the_renderer_prints(self):
        """Each heading the Page layout section names is one the renderer prints, in the stated order."""
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        output = render(data, "digest")
        data["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(data, "digest")
        order = [output.index(f'<section id="{ident}"') for ident in
                 ("summary", "scores", "conclusion", "dataset", "setup", "evidence")]
        self.assertEqual(order, sorted(order))
        layout = DOC[DOC.index("## Page layout"):DOC.index("## Required fields")]
        for name in ("Eval scope", "What we learned", "Results", "Learnings in detail", "Test cases",
                     "Versions compared", "What will run", "Rules this eval follows", "Glossary", "Key numbers",
                     "Test case outcomes", "Failures", "How these results were measured", "Quality of the solutions",
                     "Totals for the whole run", "Raw results", "Back to the summary",
                     "no visible footer", "colour bar", "Cost at API list prices"):
            self.assertIn(name, " ".join(layout.split()))
        for name in ("Eval scope", "What we learned", "Learnings in detail", "Versions compared", "Glossary",
                     "How these results were measured", "Quality of the solutions",
                     "Totals for the whole run", "Raw results", "Failed · 2<"):
            self.assertIn(name, output)
        for old in ("About this eval", "How to read this</p>"):
            self.assertNotIn(old, output)
            self.assertNotIn(old.replace("</p>", '"'), DOC + SKILL)
        # A one-arm run that has started prints no setup section, as the layout says.
        self.assertIn("A one-arm run that has started has no setup section", " ".join(layout.split()))
        one = copy.deepcopy(data)
        one["variants"] = one["variants"][:1]
        one["conclusion"].update(status="baseline-only")
        one["conclusion"]["failures"] = [f for f in one["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        one_output = render(one, "digest")
        self.assertNotIn("What ran", one_output[one_output.index("<body>"):])
        self.assertNotIn('<section id="setup"', one_output)
        self.assertRegex(layout, r"(?s)planned run.*directly after the summary")
        planned = copy.deepcopy(data)
        planned.pop("conclusion")
        planned["run"].update(status="planned", elapsed_seconds=None)
        for variant in planned["variants"]:
            variant.update(status="planned", completed=0, results=[])
            for row in variant["summary"]:
                row.update(value=None, numerator=None, denominator=None)
        briefing = render(planned, "digest")
        self.assertLess(briefing.index('<section id="setup">'), briefing.index('<section id="scores">'))
        self.assertIn("Rules this eval follows", briefing)

    def test_docs_name_the_terms_field_and_its_limits(self):
        """The field table and SKILL.md describe `terms` with the limits the validator enforces."""
        self.assertRegex(DOC, r"\| `terms` +\| 1 to 6 objects, each `term` \(1 to 40 characters\) and `meaning` "
                              r"\(1 to 160\)")
        self.assertIn("`terms`", SKILL)
        self.assertIn("at most six", SKILL)
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        data["terms"] = [{"term": f"Word {n}", "meaning": "A fictional word."} for n in range(6)]
        validate(data)
        data["terms"].append({"term": "Word 6", "meaning": "A fictional word."})
        with self.assertRaises(ValueError):
            validate(data)

    def test_next_step_limit_is_the_same_in_the_docs_and_the_schema(self):
        """SKILL.md, the field table and the validator all allow at most five next steps."""
        self.assertIn("at most five", SKILL)
        self.assertNotRegex(SKILL, r"(?i)one to three")
        self.assertRegex(DOC, r"`conclusion.next_steps` +\| 1 to 5 actions")
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        data["conclusion"]["next_steps"] = [f"Fictional step {n}." for n in range(1, 6)]
        validate(data)
        data["conclusion"]["next_steps"].append("Fictional step 6.")
        with self.assertRaises(ValueError):
            validate(data)

    def test_doc_dollar_examples_match_the_renderer(self):
        for value, text in ((1.0, "$1.00"), (1.4643, "$1.46"), (0.004, "&lt; $0.01")):
            self.assertEqual(format_value("usd", value), text)
            self.assertIn(f"`{html.unescape(text)}`", DOC)

    def test_docs_name_the_list_price_total(self):
        """SKILL.md asks for the list-price total as a proxy for spend; the format documents both fields."""
        self.assertNotRegex(SKILL, r"(?i)omit dollar")
        self.assertIn("`usage.list_price_usd`", SKILL)
        for field in ("`variants[].usage.list_price_usd`", "`variants[].overhead.list_price_usd`"):
            self.assertIn(field, DOC)
        self.assertIn("Cost at API list prices", DOC)

    def test_docs_give_the_author_writing_rules(self):
        """Both documents give the rules for text a reader who knows nothing can follow."""
        for text in (" ".join(SKILL.split()), " ".join(DOC.split())):
            for phrase in ("what a later comparison compares", "instead of \"it\"", "the grader scores each trial",
                           "burndown endpoint, a report of the work left in a list over time", "trial agent",
                           "a fact without a consequence is not a learning", "the challenger",
                           "at most three paragraphs of at most two sentences", "full name of a thing every time",
                           "its noun and its group in the same sentence", "a session is one trial",
                           "every sentence without a verb"):
                self.assertIn(phrase.lower(), text.lower(), phrase)

    def test_doc_answer_rules_are_present(self):
        rules = DOC[DOC.index("Write the answer so that it agrees"):DOC.index("The answer box uses")]
        for phrase in ("verdict in plain words", "Do not repeat a number", "at most one measure",
                       "same unit and", "a manual review accepted 1 more", "at most five", "Bad answer:",
                       "Good answer:"):
            self.assertIn(phrase, rules)

    def test_demo_answer_quotes_the_numbers_the_tiles_show(self):
        """Every percent in the demo's answer and text appears in a summary tile, and no undefined word is used."""
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        output = render(data, "digest")
        start = output.index('<dl class="verdict-tiles">')
        tiles = output[start:output.index("</dl>", output.index("tile-compare", start))]
        prose = data["conclusion"]["answer"] + " " + data["conclusion"]["text"]
        percents = re.findall(r"\d+%", prose)
        self.assertTrue(percents)
        for percent in percents:
            self.assertIn(percent, tiles)
        self.assertNotRegex(prose, r"(?i)\baudit|room above")
        for label in ("Known defects missed", "False findings"):
            self.assertIn(label, tiles)

    def test_demo_strip_states_each_fact_once(self):
        """'Known defects found' repeats the one miss, so the demo leaves it to the Results table."""
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        output = render(data, "digest")
        start = output.index('<dl class="verdict-tiles">')
        tiles = output[start:output.index("</dl>", output.index("tile-compare", start))]
        self.assertEqual(re.findall(r"<dt>([^<]+)", tiles.replace('<span class="label-end">', "")),
                         ["Known defects missed", "False findings", "Time and input tokens"])
        results = output[output.index('id="quality"'):]
        self.assertIn("Known defects found", results)

    def test_doc_states_the_outcome_weights_and_phone_nav_the_css_draws(self):
        css = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")

        def rule(selector):
            start = css.index(selector + " {")
            return css[start:css.index("}", start)]

        self.assertIn("background: var(--amber)", rule(".outcome-cell.outcome-case-defect"))
        self.assertIn("background: var(--bad-bg)", rule(".outcome-cell.outcome-fair-failure"))
        self.assertIn("A case defect (solid amber)", DOC)
        self.assertIn("A fair failure is a pale red", DOC)
        self.assertIn("min-height: 44px", rule("  header nav a"))
        self.assertIn("one or two rows of equal cells, each at least 44 px", DOC)

    def test_skill_leaves_the_subtitle_to_the_renderer(self):
        self.assertNotIn("title or subtitle", SKILL)
        self.assertNotRegex(SKILL, r"once above the results table")
        self.assertIn("`3 min 12 s`", SKILL)


if __name__ == "__main__":
    unittest.main()
