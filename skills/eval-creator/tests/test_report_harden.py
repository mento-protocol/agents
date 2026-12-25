# check: serial
"""Edge cases for the report page: empty and full failure lists, unfinished runs, long and many cases, hostile text, and the one hashed script."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render
from report_cases import GLYPHS
from report_schema import validate
from report_script import REPORT_SCRIPT, content_security_policy, script_hash

PINNED_SCRIPT_HASH = "sha256-vzJIk6YdBa/BllyUNnwpd/uirOI2WNXD9irP5QnbtMc="
ATTACK = '</script><script>alert(1)</script><img src=x onerror="alert(2)">" onmouseover="alert(3)'
ESCAPED = ("&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;&lt;img src=x onerror=&quot;alert(2)&quot;&gt;"
           "&quot; onmouseover=&quot;alert(3)")


def one_arm(count, failed=(), status="complete", graded=None):
    """A fictional one-version run of `count` cases. Cases in `failed` score 0; only the first `graded` cases ran."""
    graded = count if graded is None else graded
    cases = [{"id": f"case-{i:03d}", "title": f"Fictional case {i}", "input": f"Input {i}.",
              "expected": f"Expected {i}.", "tags": ["fictional"]} for i in range(count)]
    results = [{"case_id": c["id"], "trial": 1, "status": "completed",
                "scores": {"solved": 0 if i in failed else 1}} for i, c in enumerate(cases[:graded])]
    solved = sum(r["scores"]["solved"] for r in results)
    measured = status != "planned" and bool(results)
    return {
        "schema_version": 1, "demonstration": True,
        "run": {"status": status, "phase": "Fictional phase", "elapsed_seconds": None if status == "planned" else 60},
        "title": "Fictional harness run", "purpose": "Show the page with edge-case data.",
        "decision": "None; fictional data.", "baseline_id": "base",
        "dataset": {"name": "Fictional set", "version": "v1", "provenance": "Generated in a test.", "cases": cases},
        "metrics": [{"id": "solved", "label": "Solved", "definition": "The case passed its check.",
                     "unit": "percent", "aggregation": "binary_mean", "direction": "higher",
                     "comparison_eligible": True}],
        "guardrails": ["Fictional guardrail."], "budget": {"status": "Fictional budget", "note": "Fictional note.", "max_calls": 10, "max_seconds": 600},
        "variants": [{"id": "base", "label": "Fictional agent", "revision": "fictional-rev",
                      "runtime": "Fictional runtime", "changes": [], "status": status,
                      "planned": count, "completed": len(results), "results": results,
                      "summary": [{"metric_id": "solved",
                                   "value": 100 * solved / len(results) if measured else None,
                                   "numerator": solved if measured else None,
                                   "denominator": len(results) if measured else None}]}],
    }


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def body(output):
    """The markup between <body> and the script, without the stylesheet."""
    return output[output.index("<body>"):output.index("<script>")]


def groups(output):
    return re.findall(r'data-case-group="([a-z-]+)"', body(output))


class ScriptAndPolicyTests(unittest.TestCase):
    def test_policy_allows_only_the_hash_of_the_emitted_script(self):
        data = one_arm(3, failed={1})
        validate(data)
        output = render(data, "digest")
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', output).group(1)
        self.assertEqual(policy, content_security_policy())
        directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
        self.assertEqual(directives, {"default-src": "'none'", "style-src": "'unsafe-inline'",
                                      "script-src": f"'{script_hash()}'", "base-uri": "'none'",
                                      "form-action": "'none'"})
        emitted = output.split("<script>", 1)[1].split("</script>", 1)[0]
        digest = base64.b64encode(hashlib.sha256(emitted.encode("utf-8")).digest()).decode("ascii")
        self.assertEqual(directives["script-src"], f"'sha256-{digest}'")
        self.assertTrue(output.endswith(f"<script>{REPORT_SCRIPT}</script></body></html>"))

    def test_hash_follows_the_script_text(self):
        self.assertNotEqual(script_hash(REPORT_SCRIPT + " "), script_hash())
        self.assertNotIn(script_hash(), content_security_policy(REPORT_SCRIPT + " "))

    def test_script_uses_only_constant_hooks(self):
        for banned in ("</", "<!--", "innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval",
                       "Function(", "fetch", "XMLHttpRequest", "WebSocket", "localStorage", "sessionStorage",
                       "cookie", "import(", "location", "setTimeout", "setInterval", "${"):
            self.assertNotIn(banned, REPORT_SCRIPT)
        hooks = set(re.findall(r"data-case-[a-z]+", REPORT_SCRIPT))
        self.assertEqual(hooks, {"data-case-controls", "data-case-filter", "data-case-group", "data-case-action",
                                 "data-case-status"})

    def test_script_text_is_pinned(self):
        """A change to the script must change this pin on purpose: re-read it for data, markup and network use."""
        self.assertEqual(script_hash(), PINNED_SCRIPT_HASH)
        self.assertIn(f"script-src '{PINNED_SCRIPT_HASH}'", content_security_policy())

    def test_filter_status_comes_only_from_row_counts(self):
        """The status line takes text from counts of case rows, through textContent only."""
        writes = re.findall(r"status\.(\w+) =", REPORT_SCRIPT)
        self.assertEqual(writes, ["textContent"])
        self.assertIn("'Showing ' + failed + ' failed of ' + total + ' test cases'", REPORT_SCRIPT)
        self.assertIn("'Showing all ' + total + ' test cases'", REPORT_SCRIPT)
        self.assertIn("document.querySelectorAll('details.case').length", REPORT_SCRIPT)
        self.assertIn("""document.querySelectorAll('[data-case-group="failed"] details.case').length""", REPORT_SCRIPT)

    def test_a_test_case_link_opens_its_row_without_reading_the_address(self):
        """The click handler takes the target from the link's own href and opens only a test case row."""
        handler = REPORT_SCRIPT[REPORT_SCRIPT.index("document.addEventListener('click'"):]
        handler = handler[:handler.index("});")]
        self.assertIn("closest('a[href^=\"#case-\"]')", handler)
        self.assertIn("document.getElementById(link.getAttribute('href').slice(1))", handler)
        self.assertIn("if (row.matches('details.case')) row.open = true;", handler)
        self.assertIn("filter.checked = false; apply();", handler)
        # The handler is installed before the controls check, so a page without controls still opens rows.
        self.assertLess(REPORT_SCRIPT.index("document.addEventListener('click'"), REPORT_SCRIPT.index("if (!box) return;"))

    def test_escape_hides_a_focused_tooltip_and_keeps_focus(self):
        """WCAG 1.4.13: Escape dismisses a tooltip that keyboard focus opened, without moving the page or the
        focus (WCAG 2.4.3): it marks the control's parent, and the mark goes when focus leaves the control."""
        handler = REPORT_SCRIPT[REPORT_SCRIPT.index("document.addEventListener('keydown'"):]
        handler = handler[:handler.index("});")]
        self.assertIn("if (event.key !== 'Escape') return;", handler)
        self.assertIn("control.matches('.info, .outcome-cell')) control.parentElement.dataset.tipHidden = '';",
                      handler)
        self.assertNotIn("blur", REPORT_SCRIPT)
        clear = REPORT_SCRIPT[REPORT_SCRIPT.index("document.addEventListener('focusout'"):]
        clear = clear[:clear.index("});")]
        self.assertIn("const host = event.target.parentElement;", clear)
        self.assertIn("if (host && 'tipHidden' in host.dataset) delete host.dataset.tipHidden;", clear)
        # Installed before the controls check, so a page without a case list still gets it.
        for listener in ("keydown", "focusout"):
            self.assertLess(REPORT_SCRIPT.index(f"document.addEventListener('{listener}'"),
                            REPORT_SCRIPT.index("if (!box) return;"))

    def test_escape_hides_a_hovered_tooltip_until_the_pointer_leaves(self):
        """WCAG 1.4.13: Escape also dismisses a tooltip that the pointer opened. It marks the wrapper under the
        pointer, read from `:hover` and never from the address, with a hover mark of its own; the mark goes when
        the pointer leaves that wrapper, so the tip shows again on the next hover. The pointer never clears the
        keyboard's mark: leaving one wrapper keeps a tip that Escape hid on another, focused, wrapper hidden."""
        handler = REPORT_SCRIPT[REPORT_SCRIPT.index("document.addEventListener('keydown'"):]
        handler = handler[:handler.index("});")]
        self.assertIn("const hovered = document.querySelector(':hover > .tip');", handler)
        self.assertIn("if (hovered) hovered.parentElement.dataset.tipHoverHidden = '';", handler)
        clear = REPORT_SCRIPT[REPORT_SCRIPT.index("document.addEventListener('mouseout'"):]
        clear = clear[:clear.index("});")]
        self.assertIn("const host = event.target.closest('[data-tip-hover-hidden]');", clear)
        self.assertIn("if (host && !host.contains(event.relatedTarget)) delete host.dataset.tipHoverHidden;",
                      clear)
        self.assertNotIn("tipHidden", clear)
        self.assertNotIn("data-tip-hidden", clear)
        # Only the focus handler clears the keyboard's mark.
        self.assertEqual(REPORT_SCRIPT.count("delete host.dataset.tipHidden"), 1)
        self.assertLess(REPORT_SCRIPT.index("document.addEventListener('mouseout'"),
                        REPORT_SCRIPT.index("if (!box) return;"))
        # Every tip is a direct child of the wrapper the pointer opens it from: the info icon's span and the
        # outcome cell's link. So the hovered parent of a tip is that wrapper, and one CSS rule hides both kinds.
        output = render(json.loads((ROOT / "examples/review-demo.json").read_text()), "digest")
        self.assertRegex(output, r'<span class="has-info"><button type="button" class="info"[^>]*>'
                                 r'<span aria-hidden="true">i</span></button><span class="tip[ "]')
        self.assertRegex(output, r'<a class="outcome-cell [^>]*>(?:(?!</a>).)*<span class="tip cell-tip"')
        self.assertEqual(len(re.findall(r'class="tip[ "]', output)),
                         len(re.findall(r'</button><span class="tip[ "]', output))
                         + len(re.findall(r'<span class="tip cell-tip"', output)))
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")
        self.assertIn(":is([data-tip-hidden], [data-tip-hover-hidden]) .tip {\n  display: none !important;", css)

    def test_filter_status_is_a_polite_live_region_that_starts_empty_and_hidden(self):
        markup = body(render(one_arm(6, failed={2}), "digest"))
        controls = re.search(r'<div class="case-controls" data-case-controls hidden>.*?</div>', markup).group(0)
        self.assertIn('<p class="case-filter-status" role="status" aria-live="polite" data-case-status></p>', controls)
        self.assertNotIn("data-case-status", body(render(one_arm(4), "digest")))

    def test_page_reads_in_full_without_the_script(self):
        data = one_arm(6, failed={2, 4})
        validate(data)
        markup = body(render(data, "digest"))
        self.assertIn('<div class="case-controls" data-case-controls hidden>', markup)
        self.assertEqual(markup.count(" hidden"), 1)
        self.assertEqual(groups(render(data, "digest")), ["failed", "passed"])
        self.assertEqual(len(re.findall(r'<details class="case" id=', markup)), 6)
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\[hidden\]\s*\{[^}]*display:\s*none\s*!important")
        self.assertIn("prefers-reduced-motion: reduce", css)
        printed = css[css.rindex("@media print"):]
        self.assertIn(".case-controls", printed)


class EdgeCaseTests(unittest.TestCase):
    def render(self, data):
        validate(data)
        output = render(data, "digest")
        self.assertEqual(output.count("<script"), 1)
        self.assertEqual(output.split("<script>", 1)[1].split("</script>", 1)[0], REPORT_SCRIPT)
        return output

    def test_zero_failures_has_no_failed_group_and_no_filter(self):
        output = self.render(one_arm(5))
        self.assertEqual(groups(output), ["passed"])
        self.assertIn("data-case-controls hidden", output)
        self.assertNotIn("data-case-filter", body(output))
        self.assertIn("Passed · 5<", output)
        self.assertEqual(len(re.findall(r'class="outcome-cell outcome-pass"', output)), 5)

    def test_all_failures_has_only_the_failed_group_and_no_filter(self):
        output = self.render(one_arm(4, failed={0, 1, 2, 3}))
        self.assertEqual(groups(output), ["failed"])
        self.assertNotIn("data-case-filter", body(output))
        self.assertIn("Failed · 4<", output)
        self.assertEqual(len(re.findall(r'class="outcome-cell outcome-fail"', output)), 4)

    def test_one_case_has_no_controls(self):
        output = self.render(one_arm(1, failed={0}))
        self.assertNotIn("data-case-controls", body(output))
        self.assertIn("Failed · 1<", output)

    def test_planned_run_shows_every_case_as_not_graded(self):
        output = self.render(one_arm(3, status="planned", graded=0))
        self.assertEqual(groups(output), ["not-run"])
        self.assertNotIn("data-case-filter", body(output))
        self.assertEqual(section(output, "dataset").count("<li>No trial ran.</li>"), 3)
        self.assertEqual(len(re.findall(r'class="outcome-cell outcome-not-run"', output)), 3)

    def test_incomplete_run_keeps_unrun_cases_apart_from_failures(self):
        data = one_arm(5, failed={1}, status="incomplete", graded=3)
        output = self.render(data)
        self.assertEqual(groups(output), ["failed", "not-run", "passed"])
        self.assertIn('<input type="checkbox" data-case-filter>', body(output))
        dataset = section(output, "dataset")
        self.assertLess(dataset.index('id="case-case-001"'), dataset.index('id="case-case-003"'))
        self.assertLess(dataset.index('id="case-case-003"'), dataset.index('id="case-case-000"'))

    def test_failed_run_status_renders(self):
        data = one_arm(2, failed={0}, status="failed", graded=1)
        output = self.render(data)
        self.assertEqual(groups(output), ["failed", "not-run"])

    def test_longest_id_and_a_long_title_render_whole(self):
        data = one_arm(2, failed={0})
        long_id = "a" + "b-" * 39 + "c"
        self.assertEqual(len(long_id), 80)
        title = "Word " * 400 + "Unbrokentoken" * 40
        data["dataset"]["cases"][0].update(id=long_id, title=title)
        data["variants"][0]["results"][0]["case_id"] = long_id
        output = self.render(data)
        self.assertIn(f'<details class="case" id="case-{long_id}">', output)
        self.assertIn(f'href="#case-{long_id}"', output)
        self.assertIn(title.strip(), output)
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")
        for selector in (".case-title", ".case-id", ".outcome-cell-id"):
            rule = re.search(re.escape(selector) + r"[^{]*\{[^}]*\}", css)
            self.assertIsNotNone(rule, selector)
        self.assertIn("overflow-wrap: anywhere", css)

    def test_two_hundred_cases_render_quickly_with_unique_targets(self):
        data = one_arm(200, failed=set(range(0, 200, 7)))
        start = time.monotonic()
        output = self.render(data)
        self.assertLess(time.monotonic() - start, 5)
        ids = re.findall(r'<details class="case" id="(case-[^"]+)">', output)
        self.assertEqual(len(ids), 200)
        self.assertEqual(len(set(ids)), 200)
        self.assertEqual(len(re.findall(r'class="outcome-cell outcome-', output)), 200)
        self.assertIn("Failed · 29<", output)
        self.assertIn("Passed · 171<", output)

    def test_a_large_strip_turns_compact_then_collapses(self):
        """Up to 60 cases the cells show ids; above, 24 px glyph squares; above 240 cells, behind Show all."""
        def strip(count, arms=1):
            data = one_arm(count, failed={0})
            if arms == 2:
                other = copy.deepcopy(data["variants"][0])
                other.update(id="cand", label="Fictional candidate")
                data["variants"].append(other)
            output = self.render(data)
            start = output.index('<nav class="outcome-strip"')
            return output[start:output.index("</nav>", start)]
        small = strip(60)
        self.assertIn('<ol class="outcome-cells">', small)
        self.assertEqual(small.count('class="outcome-cell-id"'), 60)
        large = strip(200)
        self.assertIn('<ol class="outcome-cells outcome-cells-compact">', large)
        self.assertNotIn("outcome-cell-id", large)
        self.assertNotIn("<details", large)
        self.assertIn('<span class="visually-hidden">case-000: Fail</span>', large)
        self.assertIn('<span class="cell-tip-head">case-000 · Fail</span>'
                      '<span class="cell-tip-line">Fictional case 0</span>', large)
        huge = strip(241)
        self.assertIn('<details class="outcome-all"><summary>Show all 241 test cases</summary>'
                      '<ol class="outcome-cells outcome-cells-compact">', huge)
        self.assertIn("Pass 240", huge)
        pair = strip(121, arms=2)
        self.assertEqual(pair.count('<details class="outcome-all">'), 2)
        self.assertIn('Show all 121 test cases<span class="visually-hidden"> for Fictional candidate</span>', pair)
        self.assertNotIn("<details", strip(120, arms=2))
        css = (ROOT / "assets/report.css").read_text(encoding="utf-8")
        compact = re.search(r"\.outcome-cells-compact \.outcome-cell \{([^}]*)\}", css).group(1)
        self.assertIn("min-width: 24px", compact)
        self.assertIn("min-height: 24px", compact)


class PhoneLayoutTests(unittest.TestCase):
    """CSS rules for the phone nav, touch targets and long criteria. The browser check measured them at 390 px."""
    css = (ROOT / "assets/report.css").read_text(encoding="utf-8")

    def block(self, start, end):
        return self.css[self.css.index(start):self.css.index(end, self.css.index(start))]

    def rule(self, text, selector):
        found = re.search(r"(?m)^\s*" + re.escape(selector) + r" \{([^}]*)\}", text)
        self.assertIsNotNone(found, selector)
        return found.group(1)

    def test_phone_nav_shows_every_link_in_two_even_rows(self):
        """No link hides behind a sideways scroll: a six-column grid puts five links three over two."""
        phone = self.block("@media (max-width: 700px)", "@media (pointer: coarse)")
        nav = self.rule(phone, "header nav")
        self.assertIn("display: grid", nav)
        self.assertIn("grid-template-columns: repeat(6, minmax(0, 1fr))", nav)
        for gone in ("overflow-x", "nowrap", "mask-image", "sticky"):
            self.assertNotIn(gone, nav)
        link = self.rule(phone, "header nav a")
        self.assertIn("min-height: 44px", link)
        self.assertIn("grid-column: span 2", link)
        self.assertNotIn("nowrap", link)
        self.assertIn("header nav a:nth-child(4):nth-last-child(2),\n  header nav a:nth-child(5):last-child {\n"
                      "    grid-column: span 3;", phone)

    def test_run_alert_text_shares_the_marker_line(self):
        """On a planned or stopped run the warning starts beside the disclosure marker, not on a line below it."""
        text = self.rule(self.css, ".run-alert-text")
        self.assertNotIn("flex-basis: 100%", text)
        self.assertIn("flex: 1 1 calc(100% - 7px - var(--space-2))", text)
        self.assertIn("border-width: 5px 0 5px 7px", self.rule(self.css, "summary::before"))

    def test_cause_links_and_the_filter_label_meet_the_target_floors(self):
        self.assertIn("min-height: 24px", self.rule(self.css, ".case-review a"))
        self.assertIn("min-height: 32px", self.rule(self.css, ".case-control"))
        phone = self.block("@media (max-width: 700px)", "@media (pointer: coarse)")
        self.assertIn("min-height: 44px", self.rule(phone, ".case-review a"))
        self.assertIn("min-height: 44px", self.rule(phone, ".case-control"))
        coarse = self.block("@media (pointer: coarse)", "/* Inline id links")
        self.assertIn(".case-review a,", coarse)
        self.assertIn(".outcome-all > summary,", coarse)
        markup = body(render(one_arm(3, failed={1}), "digest"))
        self.assertIn('<label class="case-control case-filter"><input type="checkbox" data-case-filter>', markup)

    def test_grading_criteria_wrap_near_90_characters(self):
        self.assertIn("max-width: 90ch", self.rule(self.css, ".case-content pre"))
        pre = self.rule(self.css, "pre")
        self.assertIn("white-space: pre-wrap", pre)
        # A timestamp such as 2026-01-02T03:04 breaks only when it cannot fit on a line of its own.
        self.assertIn("overflow-wrap: break-word", pre)
        self.assertNotIn("anywhere", pre)

    def test_space_marks_off_each_tile_at_every_width(self):
        """A tile has no rule of its own: the hairline above the Key numbers row and the space between tiles mark
        it off, so no rule dangles at the start of a wrapped row. The grid has no row gap, because a tile spans
        five of its rows; each tile carries the 24 px above it and the grid's negative margin takes it back from
        the first row. The phone block adds no divider style."""
        self.assertNotIn("border", self.rule(self.css, ".tile"))
        grid = self.rule(self.css, ".verdict-tiles")
        self.assertIn("gap: 0 var(--space-6);", grid)
        self.assertIn("margin: calc(-1 * var(--space-5)) 0 0;", grid)
        tile = self.rule(self.css, ".tile:not(.tile-compare)")
        self.assertIn("padding-top: var(--space-5);", tile)
        self.assertNotIn("border", tile)
        phone = self.block("@media (max-width: 700px)", "@media (pointer: coarse)")
        self.assertNotIn("border-left", phone[phone.index(".verdict-tiles"):phone.index(".run-more {")])

    def test_a_tile_note_takes_a_row_of_its_own_under_the_sub_line(self):
        """A one-version tile shares five rows with the tiles beside it: label, value, sub-line and up to two
        notes. A tile with three rows put its note on its sub-line. On a comparison every tile keeps its own flow
        and the grid has an ordinary row gap."""
        tile = self.rule(self.css, ".tile:not(.tile-compare)")
        self.assertIn("grid-row: span 5;", tile)
        self.assertIn("grid-template-rows: subgrid;", tile)
        compare = self.rule(self.css, ".verdict-tiles:has(> .tile-compare)")
        self.assertIn("gap: var(--space-5) var(--space-6);", compare)
        self.assertIn("margin-top: 0;", compare)
        wide = self.block("@media (min-width: 1200px)", "/* A comparison has fewer, wider tiles.")
        self.assertIn("grid-template-columns: repeat(4, auto);", self.rule(wide, ".verdict-tiles"))
        self.assertIn("max-width: 17rem;", self.rule(wide, ".tile:not(.tile-compare)"))
        own_flow = self.rule(self.css, ".verdict-tiles:has(> .tile-compare) > .tile")
        self.assertIn("display: block;", own_flow)
        self.assertIn("grid-row: auto;", own_flow)
        self.assertIn("padding-top: 0;", own_flow)


class HostileTextTests(unittest.TestCase):
    def test_hostile_text_in_every_supplied_field_stays_escaped(self):
        data = json.loads((ROOT / "examples/review-demo.json").read_text())
        data.update(title=ATTACK, purpose=ATTACK, decision=ATTACK, guardrails=[ATTACK], results_note=ATTACK)
        data["run"]["phase"] = ATTACK
        data["budget"]["note"] = ATTACK
        data["dataset"].update(name=ATTACK, provenance=ATTACK)
        for case in data["dataset"]["cases"]:
            case.update(title=ATTACK, input=ATTACK, expected=ATTACK, tags=[ATTACK])
        for metric in data["metrics"]:
            metric.update(label=ATTACK, definition=ATTACK)
        for variant in data["variants"]:
            variant.update(label=ATTACK, revision=ATTACK, runtime=ATTACK, changes=[ATTACK])
            for row in variant["results"]:
                row.update(evidence=ATTACK, note=ATTACK)
            for row in variant["summary"]:
                row["note"] = ATTACK
        conclusion = data["conclusion"]
        conclusion.update(answer=ATTACK, text=ATTACK[:600], limits=[ATTACK], next_steps=[ATTACK, ATTACK])
        conclusion["findings"] = [{"label": ATTACK[:40], "text": ATTACK}]
        for failure in conclusion["failures"]:
            failure.update(cause=ATTACK, action=ATTACK)
        validate(data)
        output = render(data, "digest")
        self.assertEqual(output.count("<script"), 1)
        self.assertEqual(output.split("<script>", 1)[1].split("</script>", 1)[0], REPORT_SCRIPT)
        self.assertNotIn("<img", output)
        self.assertNotIn("onerror=\"", output)
        self.assertNotIn('onmouseover="', output)
        self.assertNotIn("alert", REPORT_SCRIPT)
        markup = body(output)
        self.assertGreater(markup.count(ESCAPED), 20)
        for part in ("summary", "conclusion", "scores", "dataset", "setup"):
            self.assertIn("&lt;/script&gt;", section(output, part), part)
        for svg in re.findall(r"<svg[^>]*>(.*?)</svg>", output):
            self.assertIn(svg, GLYPHS.values())
        for attribute in re.findall(r'(?:title|data-label|aria-label)="([^"]*)"', markup):
            self.assertNotIn("<", attribute)

    def test_case_ids_cannot_carry_markup(self):
        data = one_arm(2)
        data["dataset"]["cases"][0]["id"] = 'x"><script>'
        data["variants"][0]["results"][0]["case_id"] = 'x"><script>'
        with self.assertRaises(ValueError):
            validate(copy.deepcopy(data))


if __name__ == "__main__":
    unittest.main()
