"""The experiment history follows the system's light or dark setting and keeps readable contrast in both."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_history import render
from test_history import history

CSS = (ROOT / "assets" / "history.css").read_text(encoding="utf-8")
DARK_MEDIA = "@media screen and (prefers-color-scheme: dark)"

# Foreground and background tokens that meet a WCAG 2.1 minimum in both palettes.
# 4.5 is body text; 3 is large text and the borders, rings and outlines that carry meaning.
PAIRS = [
    ("--ink", "--paper", 4.5, "body text on the page"),
    ("--ink", "--surface", 4.5, "text in .panel, .table-wrap, .run"),
    ("--muted", "--paper", 4.5, ".note, footer, .hint on the page"),
    ("--muted", "--surface", 4.5, ".label, .hint, dt, .changes, caption, .digest in cards"),
    ("--teal", "--paper", 4.5, "links on the page"),
    ("--teal", "--surface", 4.5, "links and .installed in cards"),
    ("--teal", "--surface", 3.0, ".decision edge"),
    ("--focus", "--paper", 3.0, ":focus-visible ring on the page"),
    ("--focus", "--surface", 3.0, ":focus-visible ring on cards"),
    ("--target", "--paper", 3.0, ".run:target and .grade:target outline"),
    ("--header-ink", "--header-bg", 4.5, "header h1 and text"),
    ("--header-muted", "--header-bg", 4.5, "header p"),
    ("--header-counts", "--header-bg", 4.5, ".counts"),
    ("--header-link", "--header-bg", 4.5, "nav links"),
    ("--header-rule", "--header-bg", 3.0, "nav link underline"),
    ("--th-ink", "--th-bg", 4.5, "thead th"),
    ("--th-line", "--surface", 3.0, "rule under thead th (top edge of the first body row)"),
    ("--ink", "--row-hover", 4.5, "tbody row hover"),
    ("--muted", "--row-hover", 4.5, "muted text in a hovered row"),
    ("--unknown", "--surface", 4.5, ".unknown"),
    ("--neutral", "--neutral-bg", 4.5, ".state default"),
    ("--good", "--soft", 4.5, ".state-completed, .state-adopt"),
    ("--amber", "--amber-bg", 4.5, ".state-incomplete/failed/cancelled/partial/unavailable"),
    ("--info", "--info-bg", 4.5, ".state-investigate, .state-defer"),
    ("--bad", "--bad-bg", 4.5, ".state-reject"),
    ("--ink", "--grade-bg", 4.5, ".grade text"),
    ("--muted", "--grade-bg", 4.5, "muted text in .grade"),
    ("--ink", "--estimate-bg", 4.5, ".estimate text"),
    ("--ink", "--proof-bg", 4.5, ".backup-proof text"),
    ("--muted", "--proof-bg", 4.5, "muted text in .backup-proof"),
]
# Light mode must render exactly as before dark mode. Two light pairs were already under their minimum then;
# each floor pins today's ratio, so the pair cannot get worse. Raise them when the light palette may change.
# The header rule also has a second signal in light mode: the header row's fill and uppercase text.
LIGHT_FLOORS = {("--target", "--paper"): 2.86, ("--th-line", "--surface"): 1.35}
SURFACES = ["--paper", "--surface", "--th-bg", "--row-hover", "--grade-bg", "--estimate-bg", "--proof-bg",
            "--soft", "--amber-bg", "--bad-bg", "--info-bg", "--neutral-bg", "--header-bg"]
COLOUR_LITERAL = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(|"
    r"(?<![-\w])(?:white|black|gr[ae]y|silver|red|green|blue|yellow|orange|purple|navy|teal|maroon)(?![-\w])")


def block_body(text, start):
    """Return the text between the brace that opens at or after start and its matching close."""
    open_at = text.index("{", start)
    depth = 0
    for index in range(open_at, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at + 1:index], index + 1
    raise AssertionError("unbalanced braces")


def tokens(body):
    return {name: value.strip().lower() for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body)}


def root_body(media_body):
    match = re.search(r"(?m)^\s*:root\s*\{", media_body)
    assert match, "no :root block"
    return block_body(media_body, match.start())[0]


def media_body(header):
    start = CSS.index(header)
    return block_body(CSS, start)


def light_tokens():
    match = re.match(r"\s*:root\s*\{", CSS)
    assert match, "the sheet must start with the light :root block"
    return tokens(block_body(CSS, 0)[0])


def dark_tokens():
    return tokens(root_body(media_body(DARK_MEDIA)[0]))


def print_tokens():
    return tokens(root_body(media_body("@media print")[0]))


def luminance(hex_value):
    digits = hex_value.lstrip("#")
    if len(digits) == 3:
        digits = "".join(c * 2 for c in digits)
    channels = []
    for offset in (0, 2, 4):
        c = int(digits[offset:offset + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first, second):
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def resolve(palette, name):
    value = palette[name]
    while value.startswith("var("):
        value = palette[value[4:-1].strip()]
    return value


class DarkModeTest(unittest.TestCase):
    def test_every_pair_meets_its_minimum_in_both_palettes(self):
        failures = []
        for label, palette in (("light", light_tokens()), ("dark", {**light_tokens(), **dark_tokens()})):
            for fg, bg, minimum, where in PAIRS:
                if label == "light":
                    minimum = min(minimum, LIGHT_FLOORS.get((fg, bg), minimum))
                ratio = contrast(resolve(palette, fg), resolve(palette, bg))
                if ratio < minimum:
                    failures.append(f"{label}: {fg} on {bg} ({where}) is {ratio:.2f}, needs {minimum}")
        self.assertEqual([], failures)

    def test_dark_defines_every_light_colour_token(self):
        missing = sorted(set(light_tokens()) - set(dark_tokens()))
        self.assertEqual([], missing)

    def test_dark_has_no_white_or_near_white_surface(self):
        dark = {**light_tokens(), **dark_tokens()}
        bright = {name: dark[name] for name in SURFACES if luminance(resolve(dark, name)) > 0.05}
        self.assertEqual({}, bright)

    def test_print_restores_the_light_palette(self):
        self.assertEqual(light_tokens(), print_tokens())
        self.assertRegex(root_body(media_body("@media print")[0]), r"color-scheme:\s*light;")

    def test_dark_mode_applies_on_screen_only_and_declares_both_schemes(self):
        self.assertIn(DARK_MEDIA, CSS)
        self.assertNotRegex(CSS, r"@media\s*\(prefers-color-scheme")
        self.assertRegex(block_body(CSS, 0)[0], r"color-scheme:\s*light dark;")

    def test_no_colour_literal_outside_the_token_blocks(self):
        remaining = CSS
        dark_start = remaining.index(DARK_MEDIA)
        remaining = remaining[:dark_start] + re.sub(r":root\s*\{[^}]*\}", "", remaining[dark_start:])
        print_start = remaining.index("@media print")
        print_body, print_end = block_body(remaining, print_start)
        # Print keeps its own literal white and black; only the token block inside it may hold other literals.
        print_rest = re.sub(r":root\s*\{[^}]*\}", "", print_body)
        print_rest = re.sub(r"(?<![-\w])(?:white|black)(?![-\w])", "", print_rest)
        remaining = remaining[:print_start] + print_rest + remaining[print_end:]
        remaining = re.sub(r":root\s*\{[^}]*\}", "", remaining, count=1)
        remaining = re.sub(r"/\*.*?\*/", "", remaining, flags=re.S)
        found = [match.group(0) for match in COLOUR_LITERAL.finditer(remaining)]
        self.assertEqual([], found)

    def test_page_shell_declares_both_colour_schemes(self):
        output = render(history(), "digest")
        head = output.split("</head>", 1)[0]
        self.assertIn('<meta name="color-scheme" content="light dark">', head)


if __name__ == "__main__":
    unittest.main()
