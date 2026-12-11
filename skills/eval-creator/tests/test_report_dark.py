"""Light and dark: the report follows the system colour scheme, and both palettes keep their contrast.

The stylesheet holds every colour as a role token on :root (the light palette) and again in one
"@media screen and (prefers-color-scheme: dark)" block (the dark palette). Print keeps the light palette.
"""
import itertools
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render  # noqa: E402

CSS = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")
DARK_QUERY = "@media screen and (prefers-color-scheme: dark) {"

# Each text, ring, fill or meaningful edge, the background it sits on, and its WCAG 2.1 minimum: 4.5 for body
# text, 3 for large text and for the borders, rings, fills and icons that carry meaning.
PAIRS = (
    ("--ink", "--paper", 4.5, "body text on the page"),
    ("--ink", "--surface", 4.5, "text on cards, tables, verdict, case rows"),
    ("--muted", "--paper", 4.5, ".hint, .section-heading notes, footer on the page"),
    ("--muted", "--surface", 4.5, "labels, tile labels, metric notes, list markers, .info icon text"),
    ("--muted", "--surface", 3.0, ".info icon ring (border currentColor)"),
    ("--teal", "--paper", 4.5, "links on the page"),
    ("--teal", "--surface", 4.5, "links, .run-more, .outcome-all summary, .methods summary on cards"),
    ("--teal", "--surface", 3.0, ".case:target outline, case-control hover edge, checkbox accent"),
    ("--ink", "--selection", 4.5, "::selection"),
    ("--focus", "--paper", 3.0, ":focus-visible ring on the page"),
    ("--focus", "--surface", 3.0, ":focus-visible ring on cards"),
    ("--header-ink", "--header-bg", 4.5, "header h1 and text"),
    ("--header-muted", "--header-bg", 4.5, ".subtitle"),
    ("--header-link", "--header-bg", 4.5, "header nav links"),
    ("--header-rule", "--header-bg", 3.0, "header nav link underline"),
    ("--header-focus", "--header-bg", 3.0, "header :focus-visible ring"),
    ("--teal", "--surface", 4.5, ".skip-link"),
    ("--tip-ink", "--tip-bg", 4.5, ".tip text"),
    ("--tip-muted", "--tip-bg", 4.5, ".tip-direction"),
    ("--demo-ink", "--amber-bg", 4.5, ".demo banner text"),
    ("--neutral", "--pill-bg", 4.5, ".pill default"),
    ("--teal", "--soft", 4.5, ".pill.complete"),
    ("--amber", "--amber-bg", 4.5, ".pill.incomplete/error/failed"),
    ("--info", "--info-bg", 4.5, ".pill.running"),
    ("--teal", "--track", 3.0, ".bar fill on its track"),
    ("--th-ink", "--th-bg", 4.5, "table header cells"),
    ("--unknown", "--surface", 4.5, ".unknown"),
    ("--muted", "--tag-bg", 4.5, ".tag"),
    ("--ink", "--code-bg", 4.5, "pre and code blocks"),
    ("--empty-line", "--paper", 3.0, ".empty dashed edge"),
    ("--good", "--better-bg", 4.5, ".comparison-better label"),
    ("--ink", "--better-bg", 4.5, ".comparison-better cell text"),
    ("--bad", "--worse-bg", 4.5, ".comparison-worse label"),
    ("--ink", "--worse-bg", 4.5, ".comparison-worse cell text"),
    ("--muted", "--same-bg", 4.5, ".comparison-same label"),
    ("--ink", "--same-bg", 4.5, ".comparison-same cell text"),
    ("--band-1", "--surface", 3.0, "rate band 1"),
    ("--band-2", "--surface", 3.0, "rate band 2"),
    ("--band-3", "--surface", 3.0, "rate band 3"),
    ("--band-4", "--surface", 3.0, "rate band 4"),
    ("--band-5", "--surface", 3.0, "rate band 5"),
    ("--amber", "--surface", 4.5, ".partial"),
    ("--good", "--surface", 4.5, ".delta-better, comparison tile label, legend pass text"),
    ("--bad", "--surface", 4.5, ".delta-worse, comparison tile label, legend fail text"),
    ("--ink", "--neutral-bg", 4.5, "answer band text (neutral, incomplete)"),
    ("--neutral", "--neutral-bg", 4.5, ".answer-status neutral"),
    ("--muted", "--neutral-bg", 4.5, "answer list marker, neutral band"),
    ("--ink", "--info-bg", 4.5, "answer band text (baseline only), .run-alert running"),
    ("--info", "--info-bg", 4.5, ".answer-status baseline only"),
    ("--muted", "--info-bg", 4.5, "answer list marker, info band"),
    ("--ink", "--good-bg", 4.5, "answer band text (improvement)"),
    ("--good", "--good-bg", 4.5, ".answer-status improvement, outcome pass and fixed"),
    ("--muted", "--good-bg", 4.5, "answer list marker, improvement band"),
    ("--ink", "--bad-bg", 4.5, "answer band text (regression)"),
    ("--bad", "--bad-bg", 4.5, ".answer-status regression, outcome fair failure"),
    ("--muted", "--bad-bg", 4.5, "answer list marker, regression band"),
    ("--ink", "--amber-bg", 4.5, "answer band text (inconclusive), .run-alert incomplete"),
    ("--amber", "--amber-bg", 4.5, ".answer-status inconclusive"),
    ("--muted", "--amber-bg", 4.5, "answer list marker, inconclusive band"),
    ("--good-line", "--surface", 3.0, "outcome pass cell edge"),
    ("--good", "--surface", 3.0, "outcome fixed cell edge and badge outline"),
    ("--on-fill", "--bad-fill", 4.5, "outcome fail and regressed cell glyph and badge text"),
    ("--bad-fill", "--surface", 3.0, "outcome fail and regressed fill"),
    ("--bad", "--surface", 3.0, "fair-failure edge"),
    ("--ink", "--surface", 3.0, "outcome regressed edge, cell hover edge"),
    ("--on-fill", "--amber", 4.5, "outcome case-defect cell glyph and badge text"),
    ("--amber", "--surface", 3.0, "outcome case-defect fill"),
    ("--muted", "--surface", 4.5, "outcome not-run text"),
    ("--none-line", "--surface", 3.0, "outcome not-run dashed edge"),
    ("--muted", "--neutral-bg", 4.5, "outcome badge not run"),
    ("--control-line", "--surface", 3.0, ".case-control edge"),
    ("--ink", "--surface", 4.5, ".case-control text"),
    ("--th-line", "--surface", 3.0, "thead th bottom rule"),
)

# The one light edge under 3:1. The rule under the column names keeps its faint light value, because the header
# row's fill and uppercase text already mark the row; the dark palette meets 3:1 for it. The list is exact: a
# pair that reaches its minimum in light must leave it.
LIGHT_EXCEPTIONS = {
    ("--th-line", "--surface", "thead th bottom rule"),
}

NAMED_COLOURS = ("white", "black", "red", "green", "blue", "gray", "grey", "silver", "yellow", "orange",
                 "purple", "navy", "teal", "maroon", "olive", "lime", "aqua", "fuchsia", "pink", "brown")


def block_at(text, start):
    """The text of the brace block that opens at or after start, braces included, and the index after it."""
    opening = text.index("{", start)
    depth = 0
    for index in range(opening, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[start:index + 1], index + 1
    raise AssertionError(f"unbalanced block at {start}")


def tokens(block):
    return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", block))


LIGHT_ROOT, _ = block_at(CSS, CSS.index(":root {"))
DARK_BLOCK, _ = block_at(CSS, CSS.index(DARK_QUERY))
DARK_ROOT, _ = block_at(DARK_BLOCK, DARK_BLOCK.index(":root {"))
PRINT_BLOCK, _ = block_at(CSS, CSS.index("@media print {"))
LIGHT = tokens(LIGHT_ROOT)
DARK = tokens(DARK_ROOT)


def is_colour(value):
    return bool(re.search(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(", value))


def luminance(colour):
    digits = colour.strip().lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    assert re.fullmatch(r"[0-9a-fA-F]{6}", digits), colour

    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    red, green, blue = (channel(int(digits[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first, second):
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class PaletteTests(unittest.TestCase):
    def test_every_pair_meets_its_minimum_in_the_dark_palette(self):
        for fg, bg, minimum, where in PAIRS:
            ratio = contrast(DARK[fg], DARK[bg])
            with self.subTest(palette="dark", fg=fg, bg=bg, where=where):
                self.assertGreaterEqual(ratio, minimum, f"dark {fg} on {bg} ({where}): {ratio:.2f} < {minimum}")

    def test_every_pair_meets_its_minimum_in_the_light_palette_but_the_listed_old_edges(self):
        under = set()
        for fg, bg, minimum, where in PAIRS:
            ratio = contrast(LIGHT[fg], LIGHT[bg])
            if ratio < minimum:
                under.add((fg, bg, where))
                with self.subTest(palette="light", fg=fg, bg=bg, where=where):
                    self.assertIn((fg, bg, where), LIGHT_EXCEPTIONS,
                                  f"light {fg} on {bg} ({where}): {ratio:.2f} < {minimum}")
        self.assertEqual(under, LIGHT_EXCEPTIONS, "an exception that now passes leaves the list")

    def test_the_five_bands_differ_in_lightness_in_both_palettes(self):
        for name, palette in (("light", LIGHT), ("dark", DARK)):
            lums = [luminance(palette[f"--band-{n}"]) for n in range(1, 6)]
            for (a, first), (b, second) in itertools.combinations(enumerate(lums, 1), 2):
                ratio = (max(first, second) + 0.05) / (min(first, second) + 0.05)
                self.assertGreaterEqual(ratio, 1.3, f"{name} band {a} and band {b}: {ratio:.3f}")

    def test_the_dark_fail_fill_is_quieter_than_the_bad_text_colour(self):
        # A strip of solid salmon fail cells glared on the dark page; the fill is a deeper red than the text hue.
        self.assertEqual(LIGHT["--bad-fill"], LIGHT["--bad"], "light mode keeps one red for text and fill")
        self.assertLess(luminance(DARK["--bad-fill"]), 0.25, "the dark fail fill glares")
        self.assertLess(luminance(DARK["--bad-fill"]), luminance(DARK["--bad"]))

    def test_no_dark_surface_is_white_or_near_white(self):
        surfaces = [name for name in DARK if name in ("--paper", "--surface", "--track", "--soft")
                    or name.endswith("-bg")]
        self.assertIn("--paper", surfaces)
        for name in surfaces:
            self.assertLess(luminance(DARK[name]), 0.05, f"dark {name} {DARK[name]} is too light for a surface")

    def test_the_dark_block_defines_every_colour_token_of_the_light_root(self):
        colour_tokens = {name for name, value in LIGHT.items() if is_colour(value)}
        self.assertGreater(len(colour_tokens), 40)
        self.assertEqual(sorted(colour_tokens - set(DARK)), [])
        self.assertEqual(sorted(set(DARK) - set(LIGHT)), [], "a dark token with no light value")
        self.assertNotIn("--white", LIGHT, "--white played four roles; each role has its own token")


class SheetTests(unittest.TestCase):
    def test_no_colour_literal_outside_the_token_blocks(self):
        rest = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
        for opening in (":root {", DARK_QUERY, "@media print {"):
            block, _ = block_at(rest, rest.index(opening))
            rest = rest.replace(block, "")
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", rest), [])
        self.assertEqual(re.findall(r"\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", rest), [])
        values = " ".join(re.findall(r"(?<![\w-])[\w-]+:\s*([^;{}]+);", rest))
        values = re.sub(r"--[\w-]+", "", values)
        named = re.findall(r"\b(" + "|".join(NAMED_COLOURS) + r")\b", values)
        self.assertEqual(named, [], "a named colour outside the token blocks")
        # Inside the dark block only its :root holds colours; a rule there uses a token, as the header edge does.
        dark_rules = re.sub(r"/\*.*?\*/", "", DARK_BLOCK.replace(DARK_ROOT, ""), flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", dark_rules), [])
        self.assertIn("box-shadow: inset 0 -1px 0 var(--header-edge);", dark_rules)

    def test_the_page_follows_the_system_scheme_on_screen_and_prints_light(self):
        self.assertIn("color-scheme: light dark;", LIGHT_ROOT)
        # The dark palette applies on screen only, so a browser in dark mode still prints the light palette.
        self.assertEqual(CSS.count("prefers-color-scheme"), 1)
        self.assertEqual(CSS.count(DARK_QUERY), 1)
        self.assertIn(":root {\n    color-scheme: light;\n  }", PRINT_BLOCK)
        self.assertNotIn("prefers-color-scheme", PRINT_BLOCK)

    def test_the_header_and_the_tip_stay_dark_bands_in_dark_mode(self):
        self.assertIn("background: var(--header-bg);", CSS)
        self.assertIn("background-color: var(--tip-bg);", CSS)
        for name in ("--header-bg", "--tip-bg"):
            self.assertLess(luminance(DARK[name]), 0.05, name)
        self.assertGreater(luminance(DARK["--tip-bg"]), luminance(DARK["--surface"]), "the tip floats above cards")
        self.assertIn("box-shadow: inset 0 -1px 0", DARK_BLOCK, "a 1 px edge ends the header band")


class ShellTests(unittest.TestCase):
    def test_the_page_shell_declares_both_schemes(self):
        data = json.loads((ROOT / "examples" / "review-demo.json").read_text(encoding="utf-8"))
        output = render(data, "digest")
        head = output[:output.index("</head>")]
        self.assertIn('<meta name="color-scheme" content="light dark">', head)
        self.assertEqual(output.count('name="color-scheme"'), 1)


if __name__ == "__main__":
    unittest.main()
