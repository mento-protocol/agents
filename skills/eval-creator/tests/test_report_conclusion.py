"""The author's conclusion: the answer box words, the Glossary and Failures rows of the Results card, and the
Learnings in detail section. All data is fictional."""
import copy
import json
import re
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_conclusion import CHANGE_TERMS, CHECK_TERMS, KIND_TERMS, PAGE_TERMS, STATUS_LABELS, TERMS, next_row
from report_html import prose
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


def failures_row(output):
    """The Failures row, the last row of the Results card."""
    card = results_card(output)
    return card[card.index('<div class="verdict-failures" id="failures">'):]


def results_rest(output):
    """The Results section without its first card: the metric groups, totals and methods."""
    return section(output, "scores").replace(results_card(output), "", 1)


def terms_row(output):
    """The Glossary row of the Results card."""
    card = results_card(output)
    start = card.index('<div class="verdict-terms">')
    return card[start:card.index("</dl>", start)]


def term_names(output):
    return re.findall(r"<dt>([^<]+)</dt>", terms_row(output))

class ConclusionTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "examples/review-demo.json").read_text())

    def one_arm(self):
        data = copy.deepcopy(self.data)
        data["variants"] = data["variants"][:1]
        data["conclusion"]["status"] = "baseline-only"
        data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"] if f["variant_id"] == "baseline"]
        return data

    def test_status_words_replace_the_raw_status(self):
        self.assertEqual(set(STATUS_LABELS), {"improvement", "regression", "inconclusive", "incomplete"})
        for status, word in STATUS_LABELS.items():
            with self.subTest(status=status):
                data = copy.deepcopy(self.data)
                data["conclusion"] = {"status": status, "text": "Fictional interpretation."}
                output = render(data, "digest")
                self.assertIn(f'class="answer answer-{status}"', output)
                self.assertIn(f'<span class="answer-status">{word}</span>', output)
                self.assertNotIn(f"Answer · {status}", output)

    def test_baseline_only_answer_has_no_status_chip(self):
        data = self.one_arm()
        output = render(data, "digest")
        self.assertIn('<div class="answer answer-baseline-only"><p class="answer-head">'
                      '<span class="label">Answer</span></p>', output)
        self.assertNotIn('class="answer-status"', output)
        self.assertNotIn("Baseline only", output)

    def asked_and_answered(self, questions, answers):
        data = self.one_arm()
        data["questions"] = questions
        data["conclusion"].pop("answer", None)
        data["conclusion"]["answers"] = answers
        validate(data)
        return data

    def test_each_question_gets_its_own_numbered_answer(self):
        """Several questions are numbered, and so are the answers, in the same order; the label says Answers."""
        data = self.asked_and_answered(["Fictional first question?", "Fictional second question?"],
                                       ["Fictional first answer.", "Fictional second answer."])
        summary = section(render(data, "digest"), "summary")
        self.assertIn('<ol class="question-list"><li class="question-text">Fictional first question?</li>', summary)
        box = summary[summary.index('<div class="answer '):]
        box = box[:box.index("</ol>")]
        self.assertIn('<span class="label">Answers</span>', box)
        self.assertIn('<ol class="answer-list"><li class="answer-text">Fictional first answer.</li>'
                      '<li class="answer-text">Fictional second answer.</li>', box + "</ol>")
        # The questions come first, then their answers, then What we learned and Next.
        order = [summary.index(m) for m in ('class="question-list"', 'class="answer-list"', "verdict-learned",
                                            "verdict-next")]
        self.assertEqual(order, sorted(order))
        # The explanation still shows as What we learned: it is not any one answer.
        self.assertIn(f'<p class="learned-text">{prose(data, data["conclusion"]["text"])}', summary)

    def test_one_question_and_one_answer_read_like_a_single_answer(self):
        data = self.asked_and_answered(["Fictional only question?"], ["Fictional only answer."])
        summary = section(render(data, "digest"), "summary")
        self.assertIn('<p class="label">Question</p><ul class="question-list">', summary)
        self.assertIn('<span class="label">Answer</span></p><p class="answer-text">Fictional only answer.</p>',
                      summary)
        self.assertNotIn("answer-list", summary)

    def test_answers_need_one_per_question_and_replace_answer(self):
        data = self.asked_and_answered(["Fictional first question?", "Fictional second question?"],
                                       ["Fictional first answer.", "Fictional second answer."])
        cases = {
            "too few": (lambda d: d["conclusion"].update(answers=["Only one."]), r"^conclusion.answers: give one"),
            "too many": (lambda d: d["conclusion"].update(answers=["a", "b", "c"]), r"^conclusion.answers: give one"),
            "no questions": (lambda d: d.pop("questions"), r"^conclusion.answers: give one"),
            "both forms": (lambda d: d["conclusion"].update(answer="Fictional answer."), r"not both"),
            "empty": (lambda d: d["conclusion"].update(answers=[]), r"^conclusion.answers: expected 1 to 4"),
            "too long": (lambda d: d["conclusion"].update(answers=["x" * 301, "y"]), r"answers\[0\]"),
            "not text": (lambda d: d["conclusion"].update(answers=["ok", 7]), r"answers\[1\]"),
        }
        for name, (change, message) in cases.items():
            with self.subTest(case=name):
                broken = copy.deepcopy(data)
                change(broken)
                with self.assertRaisesRegex(ValueError, message):
                    validate(broken)

    def test_answer_box_has_no_author_note(self):
        """The answer box holds the answer only; the page adds no note about who wrote it, and the next step has
        a row of its own."""
        for data in (self.data, self.one_arm()):
            answer = section(render(data, "digest"), "summary")
            answer = answer[answer.index('<div class="answer '):]
            answer = answer[:answer.index("</div>")]
            self.assertEqual(re.findall(r'<p class="([^"]+)"', answer), ["answer-head", "answer-text"])
            self.assertNotIn("eval author", answer)
            self.assertNotIn("Next", answer)

    def test_rows_follow_a_fixed_order(self):
        self.data["conclusion"]["findings"].append({"label": "Second finding", "text": "A fictional second result."})
        learned = section(render(self.data, "digest"), "conclusion")
        # Every row carries the summary card's label; the anchors stay on the rows that other parts link to. The
        # failures moved to the Results card.
        labels = re.findall(r'<div class="conclusion-row"[^>]*><dt class="label">([^<]+)</dt>', learned)
        self.assertEqual(labels, ["Learnings", "False findings", "Second finding", "Limits", "Next steps"])
        self.assertEqual(re.findall(r'<div class="conclusion-row" id="([^"]+)"', learned), ["limits", "next-steps"])
        self.assertIn('<div class="conclusion-row" id="next-steps"><dt class="label">Next steps</dt>', learned)
        self.assertIn('<ol class="next-list"><li>Keep the current /review skill.</li>', learned)
        self.assertNotIn('id="failures"', learned)

    def test_learnings_are_a_numbered_list_in_the_first_row(self):
        """The section opens with its heading, then the card; the learnings are its first row. The summary shows
        the explanation, so the section has no intro."""
        learned = section(render(self.data, "digest"), "conclusion")
        self.assertNotIn("conclusion-lead", learned)
        self.assertIn('<h2 id="conclusion-title">Learnings in detail</h2></div><dl class="conclusion-rows">'
                      '<div class="conclusion-row"><dt class="label">Learnings</dt><dd><ol class="learning-list"><li>',
                      learned)
        listing = learned.index('<ol class="learning-list">')
        items = re.findall(r"<li>(.*?)</li>", learned[listing:learned.index("</ol>", listing)])
        self.assertEqual(items, self.data["conclusion"]["learnings"])

    def test_learnings_alone_open_the_section_and_link_ids(self):
        """With no other rows, learnings still render Learnings in detail; an ID in a learning links."""
        self.data["conclusion"] = {"status": "regression", "text": "A fictional answer.",
                                   "answer": "A fictional answer.", "learnings": ["Repair scope-leak first."]}
        validate(self.data)
        output = render(self.data, "digest")
        learned = section(output, "conclusion")
        self.assertIn('<ol class="learning-list"><li>Repair <a class="case-ref" href="#case-scope-leak">'
                      'scope-leak</a> first.</li></ol>', learned)
        self.assertIn('<a href="#conclusion">Learnings</a>', output)
        # The text equals the answer, so the summary has no What we learned row.
        self.assertNotIn("verdict-learned", output)

    def test_failures_put_case_defects_first_then_dataset_order(self):
        self.data["conclusion"]["failures"][0]["kind"] = "case-defect"
        failures = failures_row(render(self.data, "digest"))
        heads = re.findall(r'href="#case-([^"]+)">[^<]+</a><span class="outcome outcome-([a-z-]+)"><svg [^>]*>.*?</svg>([^<]+)</span>',
                           failures)
        self.assertEqual(heads, [("plausible-noise", "case-defect", "Case defect"),
                                 ("scope-leak", "fair-failure", "Fair failure")])
        self.data["conclusion"]["failures"][0]["kind"] = "fair-failure"
        failures = failures_row(render(self.data, "digest"))
        self.assertLess(failures.index('href="#case-scope-leak"'), failures.index('href="#case-plausible-noise"'))

    def test_failure_shows_cause_action_and_title_once(self):
        output = render(self.data, "digest")
        failure = self.data["conclusion"]["failures"][0]
        # The strip cell's tip repeats the cause on hover, and the test case row states it as its one-line reason;
        # the Failures row states it once.
        self.assertEqual(failures_row(output).count(failure["cause"]), 1)
        self.assertNotIn(failure["cause"], section(output, "conclusion"))
        self.assertEqual(section(output, "dataset").count(f'{failure["cause"]}</span>'), 1)
        self.assertEqual(output.count(failure["action"]), 1)
        self.assertIn(f'<span class="failure-action-label">Action:</span> {failure["action"]}', output)
        no_action = failures_row(output).split('href="#case-scope-leak"', 1)[1].split("</li>", 1)[0]
        self.assertIn('<p class="failure-action failure-action-default"><span class="failure-action-label">Action:</span>'
                      ' none. The test case is fair and stays.</p>', no_action)
        self.assertIn('<p class="failure-head"><span class="failure-title">A parameter rename breaks a keyword caller'
                      '</span>', output)

    def test_variant_label_only_on_a_multi_arm_page(self):
        failures = failures_row(render(self.data, "digest"))
        self.assertIn('<span class="failure-variant">Require a failure path</span>', failures)
        self.assertIn('<span class="failure-variant">Current /review</span>', failures)
        one = self.one_arm()
        for failure in one["conclusion"]["failures"]:
            failure.pop("variant_id")
        validate(one)
        self.assertNotIn("failure-variant", failures_row(render(one, "digest")))

    def test_failure_links_resolve_to_case_rows(self):
        output = render(self.data, "digest")
        for target in re.findall(r'class="case-ref" href="#([^"]+)"', output):
            self.assertIn(f'id="{target}"', output)

    def test_next_row_and_next_steps_row(self):
        conclusion = self.data["conclusion"]
        self.assertIn('<a href="#next-steps">Both next steps</a>', next_row(self.data))
        self.assertTrue(next_row(self.data).startswith('<div class="verdict-next"><p class="label">Next</p>'
                                                       '<p class="next-text">'))
        conclusion["next_steps"].append("A third fictional step.")
        self.assertIn('<a href="#next-steps">All 3 next steps</a>', next_row(self.data))
        conclusion["next_steps"] = ["One fictional step."]
        self.assertNotIn("<a ", next_row(self.data))
        output = render(self.data, "digest")
        self.assertNotIn('id="next-steps"', output)
        self.assertEqual(output.count("One fictional step."), 1)
        del conclusion["next_steps"]
        self.assertEqual(next_row(self.data), "")
        output = render(self.data, "digest")
        self.assertNotIn("verdict-next", section(output, "summary"))
        self.assertNotIn("No next step", output)

    def test_terms_define_only_the_words_in_use(self):
        self.assertEqual(term_names(render(self.data, "digest")),
                         ["Test case", "Trial", "Fair failure", "Regressed", "Fixed"])
        # A case defect is never a version change, so the candidate's miss no longer reads as Regressed. The terms
        # read the normal case first: a fair failure, then a case defect.
        self.data["conclusion"]["failures"][0]["kind"] = "case-defect"
        self.assertEqual(term_names(render(self.data, "digest")),
                         ["Test case", "Trial", "Fair failure", "Case defect", "Fixed"])
        del self.data["conclusion"]["failures"]
        self.assertEqual(term_names(render(self.data, "digest")), ["Test case", "Trial", "Regressed", "Fixed"])
        self.setUp()
        self.assertEqual(term_names(render(self.one_arm(), "digest")), ["Test case", "Trial", "Fair failure"])
        # A page without a conclusion still explains its words.
        self.data.pop("conclusion")
        self.assertEqual(term_names(render(self.data, "digest"))[:2], ["Test case", "Trial"])

    def test_glossary_row_sits_in_the_results_card_between_tiles_and_strip(self):
        output = render(self.data, "digest")
        card = results_card(output)
        self.assertIn('<div class="verdict-terms"><p class="label">Glossary</p><dl class="terms">'
                      '<div><dt>Test case</dt><dd>', card)
        self.assertLess(card.index("verdict-tiles"), card.index("verdict-terms"))
        self.assertLess(card.index("verdict-terms"), card.index('class="outcome-strip"'))
        self.assertNotIn("How to read this</p>", output)
        self.assertNotIn("Terms used in this report", output)
        self.assertNotIn('class="terms"', section(output, "summary"))
        self.assertNotIn('class="terms"', section(output, "conclusion"))

    def test_author_terms_come_first_and_stay_inert(self):
        """The words that the eval coined lead the Glossary, in the author's order, before the page's own terms."""
        self.data["terms"] = [{"term": "Trap file", "meaning": "A planted file that scope-leak must not read."},
                              {"term": "<b>Probe</b>", "meaning": "A fictional <i>check</i> run."}]
        validate(self.data)
        output = render(self.data, "digest")
        self.assertEqual(term_names(output)[:3], ["Trap file", "&lt;b&gt;Probe&lt;/b&gt;", "Test case"])
        row = terms_row(output)
        self.assertIn('<dd>A planted file that <a class="case-ref" href="#case-scope-leak">scope-leak</a> must not '
                      'read.</dd>', row)
        self.assertIn("<dd>A fictional &lt;i&gt;check&lt;/i&gt; run.</dd>", row)
        self.assertNotIn("<b>", row)

    def test_author_terms_are_validated(self):
        good = {"term": "Trap file", "meaning": "A planted file."}
        cases = {
            "not a list": ({"term": "x", "meaning": "y"}, r"^terms: expected 1 to 6 items"),
            "empty": ([], r"^terms: expected 1 to 6 items"),
            "seven": ([{"term": f"Word {n}", "meaning": "A word."} for n in range(7)], r"^terms: expected 1 to 6"),
            "not an object": (["Trap file"], r"^terms\[0\]: expected object"),
            "no meaning": ([{"term": "Trap file"}], r"^terms\[0\]\.meaning: expected nonempty text"),
            "blank term": ([{"term": " ", "meaning": "A word."}], r"^terms\[0\]\.term: expected nonempty text"),
            "long term": ([{"term": "x" * 41, "meaning": "A word."}], r"^terms\[0\]\.term: expected at most 40"),
            "long meaning": ([{"term": "x", "meaning": "y" * 161}], r"^terms\[0\]\.meaning: expected at most 160"),
            "duplicate": ([good, {"term": "trap FILE", "meaning": "Again."}], r"^terms\[1\]\.term: duplicate term"),
            "page term": ([good, {"term": "fair failure", "meaning": "Mine."}],
                          r"^terms\[1\]\.term: the page already defines 'fair failure'"),
            # A browser shows a run of spaces as one, so these would read as a second copy of the same term.
            "page term, two spaces": ([{"term": "Test  case", "meaning": "Mine."}],
                                      r"^terms\[0\]\.term: the page already defines"),
            "duplicate, two spaces": ([good, {"term": "Trap \t file", "meaning": "Again."}],
                                      r"^terms\[1\]\.term: duplicate term"),
        }
        for name, (value, message) in cases.items():
            with self.subTest(case=name):
                broken = copy.deepcopy(self.data)
                broken["terms"] = value
                with self.assertRaisesRegex(ValueError, message):
                    validate(broken)
        # Every word the page can define is reserved, whether or not this page shows it.
        self.assertEqual(set(PAGE_TERMS), {"Test case", "Trial", "Reported check", "Fair failure", "Case defect",
                                           "Regressed", "Fixed"})
        for term in PAGE_TERMS:
            broken = copy.deepcopy(self.data)
            broken["terms"] = [{"term": term.upper(), "meaning": "Mine."}]
            with self.assertRaisesRegex(ValueError, "already defines"):
                validate(broken)
        self.data["terms"] = [good, {"term": "x" * 40, "meaning": "y" * 160}]
        validate(self.data)

    def test_each_term_definition_is_short_and_complete(self):
        """The owner's wordings: complete sentences of at most 16 words, so the row fits the first screen."""
        definitions = [m for _, m in TERMS] + [m for _, _, m in CHECK_TERMS]
        definitions += list(KIND_TERMS.values()) + list(CHANGE_TERMS.values())
        for meaning in definitions:
            self.assertLessEqual(len(meaning.split()), 16, meaning)
            self.assertTrue(meaning[0].isupper() and meaning.endswith("."), meaning)
        # The test case term already says that checks decide whether a trial passes, so no term defines a required
        # check.
        self.assertEqual(dict((t, m) for t, _, m in CHECK_TERMS), {
            "Reported check": "An extra check. Its result is a warning signal and never changes pass or fail."})
        self.assertEqual(KIND_TERMS, {
            "fair-failure": "The version really failed what the test case asks. The test case stays.",
            "case-defect": "The test case is wrong. Its failures say nothing about the version. "
                           "Repair the test case."})

    def test_old_conclusions_render_without_new_fields(self):
        self.data["conclusion"] = {"status": "regression", "text": "A fictional explanation."}
        output = render(self.data, "digest")
        self.assertNotIn('id="conclusion"', output)
        self.assertNotIn('href="#conclusion"', output)
        self.assertEqual(output.count("A fictional explanation."), 1)
        self.data["conclusion"]["answer"] = "A fictional answer."
        output = render(self.data, "digest")
        # A different explanation shows in the summary; with no rows there is no Learnings in detail section.
        self.assertIn('<div class="verdict-learned"><p class="label">What we learned</p>'
                      '<p class="learned-text">A fictional explanation.</p></div>', section(output, "summary"))
        self.assertNotIn('id="conclusion"', output)
        self.assertNotIn('href="#conclusion"', output)
        self.assertEqual(output.count("A fictional explanation."), 1)
        self.data["conclusion"]["answer"] = "A fictional explanation."
        output = render(self.data, "digest")
        self.assertNotIn('id="conclusion"', output)
        self.assertNotIn("verdict-learned", output)
        self.data.pop("conclusion")
        self.assertNotIn('id="conclusion"', render(self.data, "digest"))

    def test_supplied_text_stays_inert(self):
        attack = '<img src="x" onerror="alert(1)">'
        conclusion = self.data["conclusion"]
        conclusion["failures"][0].update(cause=attack, action=attack)
        conclusion["findings"][0].update(label="<b>x</b>", text=attack)
        conclusion["limits"] = [attack]
        conclusion["learnings"] = [attack]
        conclusion["next_steps"] = [attack, attack + " again"]
        output = render(self.data, "digest")
        self.assertNotIn("<img", output)
        self.assertNotIn("<b>x</b>", output)
        self.assertIn("&lt;img src=&quot;x&quot;", section(output, "conclusion"))
        self.assertEqual(output.count("<script"), 1)


    def required_and_reported(self, data):
        """Fictional: one count metric about required checks and one finding about reported checks."""
        metric = next(m for m in data["metrics"] if m["id"] == "unsupported")
        metric["label"] = "Failed required checks"
        data["conclusion"]["findings"] = [{"label": "Reported checks",
                                           "text": "Fictional: 3 reported checks ran and 1 failed."}]
        validate(data)
        return data

    def test_terms_define_a_reported_check_when_shown_and_never_a_required_check(self):
        output = render(self.required_and_reported(self.one_arm()), "digest")
        learned = section(output, "conclusion")
        terms = terms_row(output)
        self.assertEqual(term_names(output), ["Test case", "Trial", "Reported check", "Fair failure"])
        self.assertIn(f"<dd>{CHECK_TERMS[0][2]}</dd>", terms)
        self.assertNotIn("Required check", terms)
        # The author's labels stay as supplied.
        self.assertIn('<dt>Failed required <span class="label-end">checks<', output)
        self.assertIn('<dt class="label">Reported checks</dt>', learned)
        self.assertIn('<dd><p>Fictional: 3 reported checks ran and 1 failed.</p><p class="finding-note">'
                      'Reported checks only: they are not part of the required-check count or the grade.</p></dd>',
                      learned)
        plain = render(self.one_arm(), "digest")
        self.assertNotIn('<p class="finding-note">', plain)
        self.assertNotIn("Required check", terms_row(plain))
        self.assertNotIn("Reported check", terms_row(plain))
        # A learning alone that names both kinds of check brings the term of the reported one only.
        learned = self.one_arm()
        learned["conclusion"]["learnings"] = ["One required check and one reported check disagreed."]
        self.assertEqual(term_names(render(learned, "digest"))[2:4], ["Reported check", "Fair failure"])

    def test_required_check_count_carries_a_constant_note(self):
        note = ("Counts required checks only, the checks that decide pass or fail. "
                "Reported checks are counted apart, under Learnings in detail.")
        data = self.required_and_reported(self.one_arm())
        data["headline_metric_ids"] = ["correct", "unsupported"]
        validate(data)
        output = render(data, "digest")
        self.assertIn(f'<dd class="tile-note">{note}</dd>', results_card(output))
        # This tile has a sub-line and a note: four parts, one for each of four rows. The stylesheet gives a tile
        # five rows (test_report_harden), so the note does not land on the sub-line.
        card = results_card(output)
        tile = card[card.rindex('<div class="tile">', 0, card.index('<dd class="tile-note">')):]
        self.assertEqual(re.findall(r'<dd class="([\w-]+)', tile[:tile.index("</div>")]),
                         ["tile-value", "tile-sub", "tile-note"])
        self.assertNotIn(note, results_rest(output))
        # As a stat, it keeps a short flag under the value, so the row stays even; its tip stays two lines.
        data["headline_metric_ids"] = ["correct"]
        output = render(data, "digest")
        stat = section(output, "scores").split('data-metric="unsupported"', 1)[1].split("</dd></div>", 1)[0]
        meta = stat[stat.index('<dd class="stat-meta">'):]
        self.assertIn("required checks only", meta)
        self.assertNotIn(note, meta)
        self.assertRegex(stat[stat.index('role="tooltip"'):],
                         r'^role="tooltip" id="[^"]+"><span class="tip-line">[^<.]+\.</span> '
                         r'<span class="tip-line tip-direction">Lower is better\.</span></span>')
        self.assertNotIn("stat-note", output)
        self.assertNotIn(note, section(output, "scores"))
        multi = self.required_and_reported(copy.deepcopy(self.data))
        multi_output = render(multi, "digest")
        self.assertIn(f'<span class="check-note"> · {note}</span>', section(multi_output, "scores"))
        self.assertNotIn(note, render(self.data, "digest"))

    def test_every_failure_has_the_same_shape(self):
        data = self.one_arm()
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        data["conclusion"]["failures"][0].pop("action", None)
        validate(data)
        for output in (render(self.data, "digest"), render(data, "digest")):
            items = re.findall(r'<li class="failure">(.*?)</li>', failures_row(output))
            self.assertTrue(items)
            for item in items:
                parts = re.findall(r'<p class="([a-z -]+)"', item)
                self.assertEqual([p.split()[0] for p in parts], ["failure-head", "failure-cause", "failure-action"],
                                 item)
                # The title leads the head; the ID link and the mark follow it on the same line.
                self.assertRegex(item, r'^<p class="failure-head"><span class="failure-title">[^<]+</span>'
                                       r'<a class="case-ref" href="#case-[^"]+">[^<]+</a><span class="outcome ')
        defect = re.findall(r'<li class="failure">(.*?)</li>', failures_row(render(data, "digest")))[0]
        self.assertIn('<span class="failure-action-label">Action:</span> none supplied.</p>', defect)
        self.assertNotIn("is fair; keep it", defect)


class ProseLinkTests(unittest.TestCase):
    """Test case IDs in the author's prose become links to their rows. All IDs and text are fictional."""

    @staticmethod
    def data(*ids):
        return {"dataset": {"cases": [{"id": i} for i in ids]}}

    @staticmethod
    def link(ident):
        return f'<a class="case-ref" href="#case-{ident}">{ident}</a>'

    def test_text_is_escaped_before_ids_are_linked(self):
        self.assertEqual(prose(self.data("intake-7"), "<b>intake-7</b> & more"),
                         f"&lt;b&gt;{self.link('intake-7')}&lt;/b&gt; &amp; more")

    def test_sentence_dot_and_neighbouring_punctuation_stay_outside_the_link(self):
        self.assertEqual(prose(self.data("intake-7"), "Repair intake-7. Then (intake-7), 'intake-7'."),
                         f"Repair {self.link('intake-7')}. Then ({self.link('intake-7')}), "
                         f"&#x27;{self.link('intake-7')}&#x27;.")

    def test_longest_id_wins_and_ids_inside_other_names_stay_plain(self):
        data = self.data("H1", "H1-b", "v1.2")
        self.assertEqual(prose(data, "H1-b and H1, not AH1, H1z, x.H1, H1.5 or a-H1; v1.2 runs."),
                         f"{self.link('H1-b')} and {self.link('H1')}, not AH1, H1z, x.H1, H1.5 or a-H1; "
                         f"{self.link('v1.2')} runs.")

    def test_an_id_never_matches_inside_a_character_reference(self):
        data = self.data("x27", "amp", "quot")
        self.assertEqual(prose(data, "it's \"x27\" & amp"),
                         f"it&#x27;s &quot;{self.link('x27')}&quot; &amp; {self.link('amp')}")

    def test_an_id_that_is_a_word_links_only_when_written_exactly(self):
        self.assertEqual(prose(self.data("plain"), "Plain text, PLAIN, plain."),
                         f"Plain text, PLAIN, {self.link('plain')}.")

    def test_an_id_of_digits_only_never_links(self):
        """A dataset numbered 1..28 would otherwise link every count in the text."""
        data = self.data("1", "28", "scope-leak")
        self.assertEqual(prose(data, "Version 1 failed 1 of 28; see scope-leak."),
                         f"Version 1 failed 1 of 28; see {self.link('scope-leak')}.")

    def test_an_id_inside_an_address_path_or_query_stays_plain(self):
        data = self.data("scope-leak")
        for text in ("https://x.test/scope-leak", "a=scope-leak", "me@scope-leak", "~scope-leak", "?scope-leak",
                     "page#scope-leak", "dir\\scope-leak", "dir/scope-leak", "a/b/scope-leak.json"):
            with self.subTest(text=text):
                self.assertNotIn("case-ref", prose(data, text))
        self.assertEqual(prose(data, "scope-leak: see (scope-leak)"),
                         f"{self.link('scope-leak')}: see ({self.link('scope-leak')})")

    def test_text_without_dataset_ids_is_only_escaped(self):
        self.assertEqual(prose({}, "intake-7 <x>"), "intake-7 &lt;x&gt;")
        self.assertEqual(prose(self.data(), "intake-7"), "intake-7")

    def test_ids_in_a_slash_list_all_link(self):
        """A slash right after a linked ID joins a list; a slash after any other text starts a path."""
        data = self.data("scope-leak", "tax-id", "intake-7")
        self.assertEqual(prose(data, "See scope-leak/tax-id/intake-7."),
                         f"See {self.link('scope-leak')}/{self.link('tax-id')}/{self.link('intake-7')}.")
        self.assertEqual(prose(data, "x/tax-id and https://x.test/scope-leak/tax-id"),
                         "x/tax-id and https://x.test/scope-leak/tax-id")

    def test_a_longer_id_ending_in_a_dot_wins_over_its_prefix(self):
        """The schema allows an ID that ends in a dot; the longest ID is tried first."""
        data = self.data("H1", "H1.")
        self.assertEqual(prose(data, "See H1. now"), f"See {self.link('H1.')} now")
        self.assertEqual(prose(self.data("H1"), "See H1. now"), f"See {self.link('H1')}. now")

    def test_every_author_prose_field_links_and_each_link_resolves(self):
        """Each field's link is found inside that field's own place on the page, so a copy elsewhere (the Next
        line and the Next steps list hold the same text) cannot stand in for it."""
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        conclusion = data["conclusion"]
        data["subject"] = "The review skill, first on clean-change."
        data["decision"] = "Does missing-check pass?"
        data["purpose"] = "Probe scope-leak."
        data["results_note"] = "Counted per clean-change trial."
        conclusion["answer"] = "missing-check fails."
        conclusion["text"] = "plausible-noise is noise."
        conclusion["findings"][0]["text"] = "See clean-change."
        conclusion["limits"] = ["Only scope-leak ran twice."]
        conclusion["learnings"] = ["Check missing-check again."]
        conclusion["next_steps"] = ["Repair missing-check.", "Rerun clean-change."]
        conclusion["failures"][0]["cause"] = "Like plausible-noise."
        conclusion["failures"][0]["action"] = "Compare with clean-change."
        data["terms"] = [{"term": "Fictional probe", "meaning": "A read of scope-leak."}]
        output = render(data, "briefing")

        def region(start, end):
            """Every element that opens with `start`, each cut at its first `end`, joined by a separator."""
            found = [m.start() for m in re.finditer(re.escape(start), output)]
            self.assertTrue(found, start)
            return "\0".join(output[i:output.index(end, i + len(start))] for i in found)

        places = (
            (region('<div class="about-text">', "</div>"),
             [f"The review skill, first on {self.link('clean-change')}.", f"Probe {self.link('scope-leak')}."]),
            (region('<p class="question-text">', "</p>"), [f"Does {self.link('missing-check')} pass?"]),
            (region('<p class="answer-text">', "</p>"), [f"{self.link('missing-check')} fails."]),
            (region('<p class="next-text">', "</p>"), [f"Repair {self.link('missing-check')}."]),
            (region('<p class="learned-text">', "</p>"), [f"{self.link('plausible-noise')} is noise."]),
            (region('<dl class="terms">', "</dl>"), [f"A read of {self.link('scope-leak')}."]),
            (region('<ol class="learning-list">', "</ol>"), [f"Check {self.link('missing-check')} again."]),
            (region('<p class="failure-cause">', "</p>"), [f"Like {self.link('plausible-noise')}."]),
            (region('<p class="failure-action">', "</p>"), [f"Compare with {self.link('clean-change')}."]),
            (region('<div class="conclusion-row" id="limits">', "</div>"),
             [f"Only {self.link('scope-leak')} ran twice."]),
            (region('<div class="conclusion-row" id="next-steps">', "</div>"),
             [f"Repair {self.link('missing-check')}.", f"Rerun {self.link('clean-change')}."]),
            (region('<div class="methods-body">', "</div>"), [f"Counted per {self.link('clean-change')} trial."]),
        )
        for place, fragments in places:
            for fragment in fragments:
                with self.subTest(fragment=fragment):
                    self.assertIn(fragment, place)
        self.assertIn(f"See {self.link('clean-change')}.", section(output, "conclusion"))
        for target in re.findall(r'class="case-ref" href="#([^"]+)"', output):
            self.assertIn(f'<details class="case" id="{target}"', output)
        # No link is ever written into an attribute value.
        self.assertIsNone(re.search(r'="[^"]*<a ', output))

if __name__ == "__main__":
    unittest.main()
