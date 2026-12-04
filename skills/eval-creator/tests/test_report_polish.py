"""Polish of the report page: home folder paths, the page end, labelled times and the CSS floors."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_conclusion import TERMS
from report_html import collapse_home, esc
from report_script import REPORT_SCRIPT, content_security_policy

# Built from parts so that no file in the repository holds a literal home folder path.
MAC_HOME = "/" + "Users" + "/example-user"
LINUX_HOME = "/" + "home" + "/example-user"
CSS = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")
NOTICE = ("Offline report with no provider calls or external resources. It renders supplied evidence and does "
          "not verify it.")
HOME_META = f'<meta name="report-notice" content="{NOTICE} Paths in a home folder show as ~.">'


def demo():
    return json.loads((ROOT / "examples" / "review-demo.json").read_text(encoding="utf-8"))


def one_arm(data):
    data["variants"] = [v for v in data["variants"] if v["id"] == data["baseline_id"]]
    data["conclusion"] = {"status": "baseline-only", "text": "Fictional baseline answer."}
    return data


class HomePathTests(unittest.TestCase):
    def test_home_folders_collapse_and_urls_stay(self):
        markup, count = collapse_home(f"bin {MAC_HOME}/tools/agent and &quot;{LINUX_HOME}/out/run-1&quot;")
        self.assertEqual(markup, "bin ~/tools/agent and &quot;~/out/run-1&quot;")
        self.assertEqual(count, 2)
        url = "https://example.com" + MAC_HOME + "/x"
        self.assertEqual(collapse_home(url), (url, 0))
        self.assertEqual(collapse_home("C:/data/run"), ("C:/data/run", 0))

    def test_page_shows_no_home_folder_and_says_why(self):
        data = demo()
        data["variants"][0]["revision"] = f"Fictional build at {MAC_HOME}/bin/agent"
        data["source"] = {"plan_file": f"{LINUX_HOME}/plans/plan.json"}
        # Import provenance shows inside Raw results, which renders only when a framework file is linked.
        data["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(data, "digest")
        self.assertNotIn(MAC_HOME, output)
        self.assertNotIn(LINUX_HOME, output)
        self.assertIn("Fictional build at ~/bin/agent", output)
        self.assertIn("~/plans/plan.json", output)
        self.assertIn(HOME_META, output)

    def test_end_of_path_file_urls_and_names_with_ampersand_collapse(self):
        alice, bob = "/" + "Users" + "/alice", "/" + "home" + "/bob"
        text = esc(f"cwd was {alice} and log at file://{alice}/x.log, ({bob}). {alice}&co/x and {bob}.")
        self.assertEqual(collapse_home(text), ("cwd was ~ and log at ~/x.log, (~). ~/x and ~.", 5))
        for kept in (f"x{alice}/y", f"https://example.com{bob}/y", f"~{alice}"):
            self.assertEqual(collapse_home(kept), (kept, 0))

    def test_links_keep_their_target_and_text_collapses(self):
        alice = "/" + "Users" + "/alice"
        url = f"https://example.com/blob?path={alice}/repo/f#{alice}/g"
        markup = f'<a href="{esc(url)}" title="{alice}/r">{alice}/r</a><script>{alice}/s</script>'
        self.assertEqual(collapse_home(markup),
                         (f'<a href="{esc(url)}" title="~/r">~/r</a><script>{alice}/s</script>', 2))
        data = demo()
        data["variants"][0]["revision_url"] = url
        output = render(data, "digest")
        self.assertIn(f'href="{esc(url)}"', output)
        self.assertNotIn("Paths in a home folder show as ~.", output)

    def test_title_only_path_collapses_and_the_head_notice_says_so(self):
        data = demo()
        data["title"] = "Run of " + "/" + "Users" + "/bob/bin/agent"
        output = render(data, "digest")
        self.assertNotIn("/" + "Users" + "/bob", output)
        self.assertIn("<h1>Run of ~/bin/agent", output)
        self.assertIn(HOME_META, output)

    def test_page_without_home_paths_has_no_note_and_keeps_the_script(self):
        output = render(demo(), "digest")
        self.assertNotIn("show as ~", output)
        self.assertIn(f"<script>{REPORT_SCRIPT}</script>", output)
        self.assertIn(content_security_policy(), output)


class PageEndTests(unittest.TestCase):
    def test_page_has_no_visible_footer_and_keeps_its_facts_in_the_head(self):
        """The source digest and the notice are metadata for agents; no wall of small text ends the page."""
        output = render(demo(), "0123abcd" * 8)
        head = output[:output.index("</head>")]
        self.assertIn('<meta name="source-sha256" content="' + "0123abcd" * 8 + '">', head)
        self.assertIn(f'<meta name="report-notice" content="{NOTICE}">', head)
        page = output[output.index("<body>"):]
        self.assertNotIn("<footer", page)
        for text in ("Offline report", "Source JSON SHA-256", "renders supplied evidence", "show as ~",
                     "0123abcd"):
            self.assertNotIn(text, page)
        self.assertNotRegex(CSS, r"(?m)^footer\b")
        self.assertTrue(output.index('<nav class="page-end"') < output.index("</main>"))

    def test_page_ends_with_a_way_back(self):
        data = demo()
        data["artifacts"] = [{"label": "Fictional results", "path": "results.json"}]
        output = render(data, "digest")
        end = output[output.index('<nav class="page-end"'):output.index("</main>")]
        self.assertIn('<a href="#summary">Back to the summary</a>', end)
        self.assertLess(output.index('<section id="evidence">'), output.index('<nav class="page-end"'))

    def test_next_steps_link_only_with_a_list(self):
        data = demo()
        data.setdefault("conclusion", {"status": "inconclusive", "text": "Fictional."})
        data["conclusion"]["next_steps"] = ["Fictional step one.", "Fictional step two."]
        self.assertIn('<a href="#next-steps">Read the next steps</a>', render(data, "digest"))
        data["conclusion"]["next_steps"] = ["Fictional step one."]
        self.assertNotIn("Read the next steps", render(data, "digest"))


class LabelTests(unittest.TestCase):
    def test_summed_time_carries_its_basis(self):
        """A complete run shows no wall-clock line; the summary tests cover its basis for an unfinished run."""
        output = render(one_arm(demo()), "digest")
        self.assertNotIn("wall clock", output)
        self.assertIn('data-resource="seconds"><dt>Summed trial <span class="label-end">time<span class="has-info">',
                      output)
        # The demo's 84 s of trials took 202 s on the clock, so the tip says only what the number is.
        self.assertIn('id="tip-total-usage-seconds"><span class="tip-line">Each trial&#x27;s own time added '
                      'together.</span></span>', output)
        self.assertNotIn("parallel", output[output.index('id="usage"'):])
        self.assertNotIn("Recorded time", output)

    def test_answer_box_carries_no_author_line(self):
        output = render(one_arm(demo()), "digest")
        self.assertNotIn("The eval author wrote this answer", output)
        self.assertNotIn("Written by", output)

    def test_every_answer_status_has_its_own_tint(self):
        for status in ("baseline-only", "improvement", "regression", "inconclusive", "incomplete"):
            self.assertIn(f".answer-{status} {{\n  --answer-bg:", CSS)
        incomplete = CSS[CSS.index(".answer-incomplete {"):]
        self.assertIn("--answer-ink: var(--neutral);", incomplete[:incomplete.index("}")])

    def test_no_eyebrow_or_section_numbers(self):
        output = render(demo(), "digest")
        self.assertNotIn("eyebrow", output)
        self.assertIsNone(re.search(r">0[1-9] / ", output))


FONT_DECLARATIONS = re.findall(r"\bfont(?:-size)?:\s*([^;]+);", CSS)
SCALE = ("--fs-1", "--fs-2", "--fs-3", "--fs-4", "--fs-5", "--fs-6", "--fs-7")


def tokens(block):
    """The type-scale tokens a CSS block defines, in rem."""
    return {name: float(value) for name, value in re.findall(r"(--fs-\d):\s*([\d.]+)rem;", block)}


class CssFloorTests(unittest.TestCase):
    def test_type_scale_tokens_resolve_and_stay_ordered(self):
        root = tokens(CSS[:CSS.index("}")])
        self.assertEqual(tuple(root), SCALE)
        phone_block = CSS[CSS.index("@media (max-width: 700px)"):]
        # The phone tokens redefine the scale on :root, the first rule of the one phone block.
        self.assertRegex(phone_block, r"^@media \(max-width: 700px\) \{\s*:root \{")
        phone = {**root, **tokens(phone_block[:phone_block.index("}")])}
        for scale in (root, phone):
            values = [scale[name] for name in SCALE]
            self.assertEqual(values, sorted(values))
            self.assertGreaterEqual(min(values) * 16, 12)
        self.assertEqual(root["--fs-3"], 1.0)
        # Body text uses the body step of the scale.
        self.assertRegex(rule(CSS, "body"), r"\bfont:\s*var\(--fs-3\)/")
        self.assertLess(phone["--fs-7"], root["--fs-7"])

    def test_every_font_size_uses_a_scale_token(self):
        sizes = re.findall(r"font-size:\s*([^;]+);", CSS)
        self.assertTrue(sizes)
        for value in sizes:
            self.assertRegex(value, r"^var\(--fs-[1-7]\)$")
        used = set(re.findall(r"var\((--fs-\d)\)", CSS))
        self.assertTrue(used <= set(SCALE))

    def test_no_fixed_or_fluid_unit_in_a_font_declaration(self):
        self.assertTrue(FONT_DECLARATIONS)
        for value in FONT_DECLARATIONS:
            self.assertNotRegex(value, r"\d(?:px|vw|%|em)\b|%|clamp\(", value)
        shorthands = re.findall(r"\bfont:\s*([^;]+);", CSS)
        for value in shorthands:
            self.assertTrue(value == "inherit" or "var(--fs-" in value, value)
            self.assertNotRegex(value, r"/\s*[\d.]+[a-z%]", value)

    def test_title_is_not_capped_below_the_container(self):
        h1 = CSS[CSS.index("\nh1 {"):]
        h1 = h1[:h1.index("}")]
        self.assertIn("font-size: var(--fs-7)", h1)
        self.assertIn("max-width: 60ch", h1)
        self.assertIn("text-wrap: balance", h1)
        self.assertNotIn("32ch", h1)

    def test_skip_link_reduced_motion_and_one_print_block(self):
        self.assertIn(".skip-link:focus", CSS)
        self.assertIn("@media (prefers-reduced-motion: reduce)", CSS)
        self.assertEqual(CSS.count("@media print"), 1)

    def test_no_wide_side_stripe(self):
        for width in re.findall(r"border-(?:left|right):\s*(\d+)px", CSS):
            self.assertLessEqual(int(width), 1)

    def rule(self, selector):
        match = re.search(rf"(?m)^{re.escape(selector)} \{{([^}}]*)\}}", CSS)
        self.assertIsNotNone(match, selector)
        return match.group(1)

    def test_every_summary_shares_one_drawn_marker(self):
        """The native marker hides everywhere, one drawn triangle replaces it and turns when open; no text cue."""
        self.assertIn("list-style: none", self.rule("summary"))
        self.assertIn("display: none", self.rule("summary::-webkit-details-marker"))
        marker = self.rule("summary::before")
        self.assertIn('content: ""', marker)
        self.assertIn("border-width: 5px 0 5px 7px", marker)
        self.assertIn("rotate(90deg)", self.rule("details[open] > summary::before"))
        self.assertEqual(CSS.count("::-webkit-details-marker"), 1)
        self.assertNotIn(".run-more::after", CSS)
        self.assertNotIn("(open)", CSS)
        motion = CSS[CSS.index("@media (prefers-reduced-motion: no-preference)"):]
        self.assertIn("transition: transform", motion[:motion.index("}\n}")])

    def test_tile_difference_labels_stay_on_one_line(self):
        """'Worse vs baseline' and 'Worse · 23% more' never leave a word alone on the next line."""
        labels = self.rule(".tile-arms .comparison-label,\n.tile-arms .delta")
        self.assertIn("white-space: nowrap", labels)
        self.assertIn("display: inline-block", labels)
        self.assertIn("display: block", self.rule(".tile-arm"))

    def test_the_answer_follows_the_questions_in_the_page_itself(self):
        """The reading order is the markup order, on a phone too: an unfinished-run line, About, the questions, the
        answer, the terms, the tiles and the outcome strip. No rule reorders the card."""
        phone = CSS[CSS.index("@media (max-width: 700px)"):]
        self.assertIsNone(re.search(r"(?<![-\w])order:", phone))
        output = render(demo(), "digest")
        summary = output[output.index('<section id="summary"'):]
        parts = ["verdict-about", "verdict-question", 'class="answer ', "verdict-terms", "verdict-tiles",
                 "outcome-strip"]
        self.assertEqual(sorted(parts, key=summary.index), parts)
        self.assertIn(".demo-more {\n    display: none;", phone)
        output = render(demo(), "digest")
        self.assertIn('<span class="demo-more">All test cases, revisions, scores and usage below are fictional.', output)


def author_strings(value):
    """Every text value in the input: the author's words, which this vocabulary check does not judge."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from author_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from author_strings(item)


def renderer_words(data, mode):
    """The visible text, titles and labels of a page, with every author string removed."""
    import html as html_lib
    page = render(data, mode)
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", page[page.index("<body"):], flags=re.S)
    labels = " ".join(re.findall(r'(?:title|aria-label)="([^"]*)"', body))
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", body) + " " + labels)
    for value in sorted(set(author_strings(data)), key=len, reverse=True):
        if len(value) > 2:
            text = text.replace(value, " ")
    return re.sub(r"\s+", " ", text)


class VocabularyTests(unittest.TestCase):
    def test_renderer_names_the_dataset_item_a_test_case(self):
        data = demo()
        data["conclusion"]["failures"][0]["kind"] = "case-defect"
        pages = [renderer_words(data, mode) for mode in ("digest", "briefing")]
        pages.append(renderer_words(one_arm(demo()), "digest"))
        for words in pages:
            self.assertIn("test case", words)
            bare = re.findall(r".{0,30}(?<!test )(?<!Test )\b[Cc]ases?\b(?! defect).{0,30}", words)
            self.assertEqual(bare, [])
            self.assertIsNone(re.search(r"\b(?:task|sample|instance)s?\b", words, re.IGNORECASE))

    def test_terms_define_test_case_and_trial_without_task(self):
        self.assertEqual(TERMS, (("Test case", "One input for the agent, with the checks that decide whether a trial "
                                               "passes."),
                                 ("Trial", "One attempt at one test case.")))


def rule(css, selector):
    """The declarations of the first rule whose selector list is exactly `selector`."""
    match = re.search(r"(?:^|\n)\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    return match.group(1) if match else None


class InfoTipTests(unittest.TestCase):
    def test_markup_links_the_control_to_its_tooltip(self):
        from report_html import info
        markup = info("Counts each fictional trial.", "solved", "Passed")
        self.assertEqual(markup, '<span class="has-info"><button type="button" class="info" aria-label="About Passed" '
                                 'aria-describedby="tip-solved"><span aria-hidden="true">i</span></button>'
                                 '<span class="tip" role="tooltip" id="tip-solved"><span class="tip-line">Counts each '
                                 'fictional trial.</span></span></span>')

    def test_tip_shows_summary_direction_and_notes_on_lines_of_their_own(self):
        """A tip never runs on as one paragraph: the summary, the direction (small and muted), then each note."""
        from report_html import Tip, info
        markup = info(Tip("Counts each fictional trial.", "Higher is better.", ("One fictional note.", "")), "s", "S")
        self.assertIn('id="tip-s"><span class="tip-line">Counts each fictional trial.</span> '
                      '<span class="tip-line tip-direction">Higher is better.</span> '
                      '<span class="tip-line">One fictional note.</span></span>', markup)
        self.assertNotIn('<span class="tip-line"></span>', markup)
        self.assertIn("display: block", rule(CSS, ".tip-line"))
        direction = rule(CSS, ".tip-direction")
        self.assertIn("font-size: var(--fs-1)", direction)
        self.assertIn("color: #bccdc8", direction)

    def test_text_and_ident_are_escaped_and_end_flips_the_edge(self):
        from report_html import info
        markup = info('<b>"x"</b> & y', 'a"b', '<i>"L"</i>', end=True)
        self.assertIn('aria-label="About &lt;i&gt;&quot;L&quot;&lt;/i&gt;" aria-describedby="tip-a&quot;b"', markup)
        self.assertIn('<span class="tip tip-end" role="tooltip" id="tip-a&quot;b"><span class="tip-line">'
                      '&lt;b&gt;&quot;x&quot;&lt;/b&gt; &amp; y</span></span>', markup)
        self.assertNotIn("<b>", markup)

    def test_tip_shows_on_hover_and_focus_with_css_only(self):
        self.assertIn("display: none", rule(CSS, ".tip"))
        self.assertIn("display: block", rule(CSS, ".has-info:is(:hover, :focus-within) > .tip"))
        self.assertIn("font-size: var(--fs-2)", rule(CSS, ".tip"))
        self.assertIn("max-width: min(18rem, calc(100vw - 2rem))", rule(CSS, ".tip"))
        self.assertIn("right: 0", rule(CSS, ".tip-end"))
        # Showing a tip is CSS only; the script names the info button once, to hide its tip on Escape.
        self.assertNotRegex(REPORT_SCRIPT, r"['\"]\.tip|cell-tip|\.style")
        self.assertEqual(REPORT_SCRIPT.count("info"), 1)
        self.assertIn("matches('.info, .outcome-cell')) control.parentElement.dataset.tipHidden = '';",
                      REPORT_SCRIPT)
        self.assertNotIn("blur()", REPORT_SCRIPT)
        # The mark hides every kind of tip, over the hover, focus and phone rules.
        self.assertIn("display: none !important;", rule(CSS, ":is([data-tip-hidden], [data-tip-hover-hidden]) .tip"))

    def test_label_last_word_and_icon_never_wrap_apart(self):
        from report_html import label_info
        markup = label_info("Cached input (part of input)", "Fictional tip.", "x")
        self.assertTrue(markup.startswith(
            'Cached input (part of <span class="label-end">input)<span class="has-info">'))
        self.assertTrue(markup.endswith("</span></span></span>"))
        self.assertTrue(label_info("Passed", "Fictional tip.", "y").startswith(
            '<span class="label-end">Passed<span class="has-info">'))
        self.assertEqual(label_info("A <b> label", "", "z"), "A &lt;b&gt; label")
        self.assertIn("white-space: nowrap;", rule(CSS, ".label-end"))
        output = render(one_arm(demo()), "digest")
        self.assertIn('<dt>Summed trial <span class="label-end">time<span class="has-info">', output)

    def test_cell_tip_opens_at_its_own_cell_where_anchors_work(self):
        """A wide screen anchors each outcome cell's tip to that cell and flips it inside the viewport; without
        anchor positioning, or on a phone, the tip keeps the row-left place."""
        # A browser with position-area but no anchor-scope would open every tip at the last cell, so both guard it.
        block = CSS[CSS.index("@supports (position-area: bottom span-right) and (anchor-scope: --cell) {"):]
        block = block[:block.index("\n}\n") + 3]
        self.assertEqual(CSS.count("@supports"), 1)
        self.assertIn("@media (min-width: 701px)", block)
        self.assertIn("anchor-scope: --cell;", rule(block, ".outcome-cells > li"))
        self.assertIn("anchor-name: --cell;", rule(block, ".outcome-cell"))
        tip = rule(block, ".cell-tip")
        for declaration in ("position: fixed;", "position-anchor: --cell;", "position-area: bottom span-right;",
                            "position-try-fallbacks:"):
            self.assertIn(declaration, tip)
        # Prettier puts each fallback on its own line.
        self.assertRegex(tip, r"position-try-fallbacks:\s+flip-inline,\s+flip-block,\s+flip-block flip-inline;")
        self.assertIn("max-width: min(28rem, 100%)", rule(CSS, ".cell-tip"))

    def test_info_control_is_a_plain_button(self):
        info = rule(CSS, ".info")
        for declaration in ("padding: 0;", "background: none;", "font-family: inherit;", "cursor: help;"):
            self.assertIn(declaration, info)

    def test_info_ring_stays_round_under_the_global_button_floor(self):
        """The 24 px button floor stretched the 18 px ring into an oval. The ring drops the floor, and an invisible
        hit area of at least 24 px keeps the target size."""
        info = rule(CSS, ".info")
        self.assertIn("min-height: 0;", info)
        self.assertIn("min-width: 0;", info)
        self.assertIn("position: relative;", info)
        self.assertIn("inset: -3px;", rule(CSS, ".info::after"))

    def test_summary_card_rows_keep_one_rhythm(self):
        """Every row of the card has 24 px above and below its content and a hairline above it. The answer band has
        its own tinted edges, so the row after it has no hairline. The strip's cells and its count line are 24 px
        apart, and its label sits close to its cells."""
        self.assertIn("padding-block: var(--space-5);", rule(CSS, ".verdict > *"))
        self.assertIn("border-top: 1px solid var(--line);", rule(CSS, ".verdict > * + *"))
        self.assertIn("border-block: 1px solid color-mix(in srgb, var(--answer-ink) 30%, transparent);",
                      rule(CSS, ".verdict > .answer"))
        self.assertIn("border-top: 0;", rule(CSS, ".verdict > .answer + *"))
        self.assertNotIn("gap", rule(CSS, ".verdict"))
        self.assertIn("margin-top: var(--space-5);", rule(CSS, ".outcome-strip > * + *"))
        self.assertIn("margin-top: 0;", rule(CSS, ".outcome-strip > .label + *"))
        self.assertNotIn("margin", rule(CSS, ".outcome-legend"))
        self.assertIn("--space-5: 24px;", CSS)

    def test_summary_card_rows_share_two_columns_and_a_label_per_block(self):
        """From 960 px every row of the card, and the Next line inside the answer band, uses the same two columns:
        the label on the left, the content on the right. So the card has one label edge and one content edge. The
        numbers of the questions and answers hang to the left of the text, and the band runs from edge to edge of
        the card. No block has columns of its own except the tiles, and no term or tile has a rule above it."""
        wide = CSS[CSS.index("@media (min-width: 960px)"):]
        rows = rule(wide, "  .verdict > :not(.run-line),\n  .verdict-next")
        for declaration in ("display: grid;", "grid-template-columns: 11rem minmax(0, 1fr);", "column-gap: 2.5rem;",
                            "align-items: baseline;"):
            self.assertIn(declaration, rows)
        # Below 960 px a row is a plain block: the label sits above its content.
        for selector in (".verdict", ".verdict > *"):
            self.assertNotIn("display", rule(CSS, selector))
        self.assertIn("grid-template-columns: subgrid;", rule(CSS[CSS.index(".next-text {"):], "  .verdict-next"))
        self.assertIn("grid-column: 2;", rule(wide, "  .outcome-strip > :not(.label)"))
        self.assertNotIn("grid-template-columns", rule(CSS, ".about-text"))
        numbered = rule(CSS, "ol.question-list,\n.answer-list")
        self.assertIn("list-style: decimal outside;", numbered)
        self.assertIn("padding-left: 0;", numbered)
        answer = rule(CSS, ".answer")
        self.assertIn("margin-inline: calc(-1 * var(--pad));", answer)
        self.assertIn("padding-inline: var(--pad);", answer)
        self.assertNotIn("border-radius", answer)
        self.assertIn("grid-template-columns: max-content minmax(0, 1fr);", rule(CSS, ".terms"))
        for selector in (".tile", ".terms > div"):
            with self.subTest(selector=selector):
                self.assertNotIn("border", rule(CSS, selector))
        output = render(demo(), "digest")
        summary = output[output.index('<section id="summary"'):output.index("</section>", output.index('<section id="summary"'))]
        self.assertEqual(re.findall(r'class="label">([^<]+)<', summary),
                         ["About this eval", "Question", "Answer", "Next", "How to read this", "Key numbers",
                          "Test case outcomes"])

    def test_the_card_content_uses_three_sizes_two_weights_and_one_number_style(self):
        """The content column has three sizes on a 4 px line grid: small 14 on 20, body 16 on 24 and lead 18 on 28.
        A question and its answer share the lead size and differ by weight alone, and a tile value is the lead
        size too. The weights are regular and semibold. The label style, shared by the block labels, the Next
        label and the status word, is the only other one."""
        label = rule(CSS, ".label")
        status = rule(CSS, ".answer-status")
        for declaration in ("font-size: var(--fs-1);", "font-weight: 750;", "letter-spacing: 0.07em;",
                            "text-transform: uppercase;"):
            self.assertIn(declaration, label)
            self.assertIn(declaration, status)
        self.assertNotIn(".verdict-key", CSS)
        self.assertIn('<p class="verdict-next"><span class="label">Next</span> <span class="next-text">',
                      render(demo(), "digest"))
        card = rule(CSS, ".verdict")
        for declaration in ("--small-lh: 1.25rem;", "--body-lh: 1.5rem;", "--lead-lh: 1.75rem;"):
            self.assertIn(declaration, card)
        for name, pixels in (("--fs-2", "0.875rem"), ("--fs-3", "1rem"), ("--fs-4", "1.125rem")):
            self.assertIn(f"{name}: {pixels};", CSS)
        for selector, weight in ((".question-text", "400"), (".answer-text", "600"), (".tile-value", "600"),
                                 (".tile-arms strong", "600")):
            with self.subTest(selector=selector):
                self.assertIn("font-size: var(--fs-4);", rule(CSS, selector))
                self.assertIn(f"font-weight: {weight};", rule(CSS, selector))
                self.assertIn("line-height: var(--lead-lh);", rule(CSS, selector))
        for selector in (".terms", ".tile dt", ".tile-sub", ".tile-arms", ".outcome-legend", ".outcome-row-label",
                         ".outcome-source"):
            with self.subTest(selector=selector):
                self.assertIn("font-size: var(--fs-2);", rule(CSS, selector))
                self.assertIn("line-height: var(--small-lh);", rule(CSS, selector))
        # About and the Next line keep the page's body size and take the body line.
        for body in (rule(CSS, ".about-text p"), rule(CSS[CSS.index("\n.answer-text {"):], ".verdict-next")):
            self.assertNotIn("font-size", body)
            self.assertIn("line-height: var(--body-lh);", body)
        # No other size or weight is declared between the card's first rule and the next section's.
        block = CSS[CSS.index("/* Verdict strip, in reading order"):CSS.index("/* What we learned:")]
        self.assertEqual(set(re.findall(r"font-size: var\((--fs-\d)\)", block)), {"--fs-1", "--fs-2", "--fs-4"})
        self.assertEqual(set(re.findall(r"font-weight: (\d+)", block)), {"400", "600", "750"})
        self.assertNotIn("font-style", block)
        # One number style for the questions and the answers: the size of the text, regular, muted. The rule
        # names the ordered question list only: a single question is a `ul` and shows no number.
        marker = rule(CSS, "ol.question-list li::marker,\n.answer-list li::marker")
        self.assertNotIn("\n.question-list li::marker", CSS)
        self.assertEqual(CSS.count("answer-list li::marker"), 1)
        self.assertNotIn("font-size", marker)
        self.assertIn("font-weight: 400;", marker)
        self.assertIn("color: var(--muted);", marker)
        phone = CSS[CSS.index("@media (max-width: 700px)"):CSS.index("@media (pointer: coarse)")]
        self.assertNotIn(".answer-text", phone)
        # On a phone the two lists keep one gap between their items.
        gaps = phone[phone.index("A wrapped question takes two lines"):]
        self.assertEqual(rule(gaps, "  .answer-list").strip(), rule(gaps, "  .question-list").strip())

    def test_what_we_learned_is_one_card_built_like_the_summary_card(self):
        """The section's card has the summary card's frame, rows, columns and label, so the two read as one
        system. Its rows have no rules inside, and its text uses the same three sizes and two weights."""
        card, frame = rule(CSS, ".verdict"), rule(CSS, ".conclusion-rows")
        for declaration in ("--pad: 2.5rem;", "background: var(--white);", "border: 1px solid var(--line);",
                            "border-radius: var(--radius);", "padding: var(--space-2) var(--pad);",
                            "--small-lh: 1.25rem;", "--body-lh: 1.5rem;", "--lead-lh: 1.75rem;"):
            self.assertIn(declaration, card)
            self.assertIn(declaration, frame)
        self.assertEqual(rule(CSS, ".conclusion-row + .conclusion-row").strip(), rule(CSS, ".verdict > * + *").strip())
        self.assertIn("padding-block: var(--space-5);", rule(CSS, ".conclusion-row"))
        block = CSS[CSS.index("/* What we learned:"):CSS.index("/* How to read this:")]
        wide = block[block.index("@media (min-width: 960px)"):]
        columns = rule(CSS[CSS.index("@media (min-width: 960px)", CSS.index("\n.verdict {")):],
                       "  .verdict > :not(.run-line),\n  .verdict-next")
        self.assertEqual(rule(wide, "  .conclusion-row").strip(), columns.strip())
        # The label is the summary card's label, not a second style.
        self.assertNotIn(".conclusion-row dt", CSS)
        self.assertNotIn("font-", rule(CSS, ".conclusion-row .label"))
        # One number style on the page's two cards: the size of the text, regular and muted, hanging left of it.
        marker = rule(CSS, ".learning-list li::marker,\n.next-list li::marker")
        self.assertEqual(marker.strip(), rule(CSS, "ol.question-list li::marker,\n.answer-list li::marker").strip())
        lists = rule(CSS, ".learning-list,\n.plain-list,\n.next-list")
        self.assertIn("padding-left: 0;", lists)
        self.assertIn("gap: var(--space-2);", lists)
        self.assertIn("color: var(--muted);", rule(CSS, ".plain-list li:not(:only-child)::marker"))
        # Space parts the failures; the row has no rule inside.
        self.assertIn("gap: var(--space-5);", rule(CSS, ".failure-list"))
        self.assertNotIn(".failure + .failure", CSS)
        self.assertEqual(block.count("border-top"), 1)
        # Three sizes, two weights, no second typeface: the body size is inherited.
        self.assertEqual(set(re.findall(r"font-size: var\((--fs-\d)\)", block)), {"--fs-2", "--fs-4"})
        self.assertEqual(set(re.findall(r"font-weight: (\d+)", block)), {"400", "600"})
        self.assertNotIn("monospace", block)
        self.assertNotIn("font-size", rule(CSS, ".conclusion-lead"))
        self.assertIn("line-height: var(--lead-lh);", rule(CSS, ".learning-list"))
        self.assertIn("font-size: var(--fs-4);", rule(CSS, ".learning-list"))
        self.assertIn("font-weight: 600;", rule(CSS, ".failure-title"))
        action = rule(CSS, ".failure-action")
        self.assertIn("font-size: var(--fs-2);", action)
        self.assertIn("line-height: var(--small-lh);", action)
        phone = CSS[CSS.index("@media (max-width: 700px)"):CSS.index("@media (pointer: coarse)")]
        self.assertIn("padding-left: 1.5rem;", rule(phone, "  .learning-list,\n  .plain-list,\n  .next-list"))
        self.assertIn("--pad: var(--space-4);", rule(phone, "  .conclusion-rows"))

    def test_one_version_results_are_one_card_of_tiles_like_the_key_numbers(self):
        """The Results card of a one-version page has the summary card's frame, rows, columns and label, and its
        stats are tiles of the summary's kind on four equal tracks. A comparison has no card. The CSS checks
        ignore how a formatter breaks a rule over lines."""
        def flat(text):
            return " ".join(text.split())

        card, frame = flat(rule(CSS, ".verdict")), flat(rule(CSS, ".results-card"))
        for declaration in ("--pad: 2.5rem;", "background: var(--white);", "border: 1px solid var(--line);",
                            "border-radius: var(--radius);", "padding: var(--space-2) var(--pad);",
                            "--small-lh: 1.25rem;", "--body-lh: 1.5rem;", "--lead-lh: 1.75rem;"):
            self.assertIn(declaration, card)
            self.assertIn(declaration, frame)
        self.assertIn("padding-block: var(--space-5);", flat(rule(CSS, ".results-card > .results-group")))
        self.assertEqual(flat(rule(CSS, ".results-card > .results-group + .results-group")),
                         flat(rule(CSS, ".verdict > * + *")))
        block = CSS[CSS.index("/* One-version Results:"):CSS.index("/* Run line:")]
        columns = rule(CSS[CSS.index("@media (min-width: 960px)", CSS.index("\n.verdict {")):],
                       "  .verdict > :not(.run-line),\n  .verdict-next")
        self.assertEqual(flat(rule(block, "  .results-card > .results-group")), flat(columns))
        self.assertIn("grid-column: 2;", flat(rule(block, "  .results-card > .results-group > :not(.label)")))
        # The group heading is the summary card's label: only its size and margin are restated, because it is an h3.
        label = flat(rule(CSS, ".results-card .label"))
        self.assertIn("font-size: var(--fs-1);", label)
        self.assertNotIn("font-weight", label)
        self.assertNotIn("color", label)
        # The tiles: the summary's tile rules apply to them through the shared classes, so the block restates no
        # size or weight for a name, a value or a sub-line. The grid mirrors the summary's: no row gap, the
        # 24 px above each tile and the negative margin on the grid.
        grid, key_numbers = flat(rule(CSS, ".stat-grid")), flat(rule(CSS, ".verdict-tiles"))
        for declaration in ("display: grid;", "grid-template-columns: repeat(2, minmax(0, 1fr));",
                            "gap: 0 var(--space-6);", "margin: calc(-1 * var(--space-5)) 0 0;"):
            self.assertIn(declaration, grid)
            self.assertIn(declaration, key_numbers)
        self.assertIn("@media (min-width: 1200px) { .stat-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); } }",
                      flat(block))
        for selector in (".tile-value", ".tile-sub", ".tile dt"):
            self.assertNotIn(f"\n{selector} {{", block)
        self.assertEqual(set(re.findall(r"font-size: var\((--fs-\d)\)", block)), {"--fs-1", "--fs-2"})
        self.assertEqual(set(re.findall(r"font-weight: (\d+)", block)), {"600"})
        self.assertEqual(block.count("border-top"), 1)
        self.assertNotIn("box-shadow", block)
        # A caption that explains sits under the tiles, small and muted; a scope's caption sits above its tiles.
        caption = flat(rule(CSS, ".stat-caption,\n.band-caption,\n.totals-missing"))
        for declaration in ("margin: var(--space-4) 0 0;", "font-size: var(--fs-2);",
                            "line-height: var(--small-lh);", "color: var(--muted);"):
            self.assertIn(declaration, caption)
        self.assertIn("font-weight: 600;", flat(rule(CSS, ".stat-caption:has(+ .totals-grid)")))
        # A table keeps its label above it and has no frame inside the card.
        self.assertIn("display: block;", flat(rule(block, "  .results-card > .results-group:has(> .table-wrap)")))
        self.assertIn("border: 0;", flat(rule(CSS, ".results-card .table-wrap")))
        phone = CSS[CSS.index("@media (max-width: 700px)"):CSS.index("@media (pointer: coarse)")]
        self.assertIn("--pad: var(--space-4);", flat(rule(phone, "  .results-card")))
        # The markup: one card on a one-version page, its group headings as labels, its stats as tiles.
        output = render(one_arm(demo()), "digest")
        scores = output[output.index('<section id="scores"'):output.index("</section>", output.index('<section id="scores"'))]
        self.assertEqual(scores.count('<div class="results-card">'), 1)
        self.assertEqual(re.findall(r'<h3 class="label">([^<]+)</h3>', scores),
                         ["Quality of the solutions", "Totals for the whole run"])
        self.assertNotIn("<h3>", scores)
        tiles = re.findall(r'<div class="tile stat"[^>]*>(.*?)</div>', scores)
        self.assertTrue(tiles)
        for tile in tiles:
            parts = re.findall(r'<d[td](?: class="([\w-]+)")?', tile)
            self.assertEqual(parts[:2], ["", "tile-value"], tile[:80])
            self.assertTrue(set(parts[2:]) <= {"tile-sub", "tile-note"}, parts)
            self.assertLessEqual(len(parts), 5)
        compared = render(demo(), "digest")
        self.assertNotIn("results-card", compared[compared.index("<body"):])

    def test_phone_opens_the_tip_in_flow_and_print_hides_it(self):
        phone = CSS[CSS.index("@media (max-width: 700px)"):CSS.index("@media (pointer: coarse)")]
        shown = rule(phone, ".has-info:is(:hover, :focus-within) > .tip")
        self.assertIn("position: static", shown)
        self.assertIn("max-width: none", shown)
        printed = CSS[CSS.index("@media print"):]
        self.assertIn("display: none !important", rule(printed, ".info,\n  .tip"))

    def test_phone_spaces_questions_and_never_indents_a_wrapped_failure_part(self):
        """On a phone a wrapped question keeps at least 16px from the next one. The space in a failure head sits
        after each part, so a chip that wraps to a new line starts at the left edge."""
        phone = CSS[CSS.index("@media (max-width: 700px)"):CSS.index("@media (pointer: coarse)")]
        self.assertIn("gap: var(--space-4)", rule(phone, ".question-list"))
        self.assertIn("--space-4: 16px;", CSS)
        self.assertIn("margin-right: var(--space-2)", rule(CSS, ".failure-head > :not(:last-child)"))
        self.assertNotIn("margin-left", CSS[CSS.index(".failure-head"):CSS.index(".failure-variant {")])


if __name__ == "__main__":
    unittest.main()
