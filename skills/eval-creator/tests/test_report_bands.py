"""The colour scale: how close a rate is to the best possible, in five bands, on one-arm stats and tiles."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from render_report import render  # noqa: E402
from report_format import BAND_CAPTION, band, band_html, closeness  # noqa: E402

CSS = (ROOT / "assets" / "report.css").read_text(encoding="utf-8")
HIGHER = {"unit": "percent", "direction": "higher"}
LOWER = {"unit": "percent", "direction": "lower"}


def demo():
    return json.loads((ROOT / "examples" / "review-demo.json").read_text(encoding="utf-8"))


def one_arm(data):
    data["variants"] = data["variants"][:1]
    data["conclusion"]["status"] = "baseline-only"
    data["conclusion"]["failures"] = [f for f in data["conclusion"]["failures"]
                                      if f["variant_id"] == data["variants"][0]["id"]]
    return data


class BandTests(unittest.TestCase):
    def test_band_boundaries_when_higher_is_better(self):
        for value, number in ((100, 1), (95, 1), (94.99, 2), (80, 2), (79.99, 3), (60, 3), (59.99, 4), (40, 4),
                              (39.99, 5), (0, 5)):
            with self.subTest(value=value):
                self.assertEqual(band(HIGHER, value)[0], number)

    def test_band_boundaries_when_lower_is_better(self):
        for value, number in ((0, 1), (5, 1), (5.01, 2), (20, 2), (20.01, 3), (40, 3), (40.01, 4), (60, 4),
                              (60.01, 5), (100, 5)):
            with self.subTest(value=value):
                self.assertEqual(band(LOWER, value)[0], number)

    def test_fraction_uses_the_same_scale(self):
        self.assertAlmostEqual(closeness({"unit": "fraction", "direction": "higher"}, 0.875), 0.875)
        self.assertAlmostEqual(closeness({"unit": "fraction", "direction": "lower"}, 0.25), 0.75)
        self.assertAlmostEqual(closeness({"unit": "fraction", "direction": "higher", "best_possible": 0.5},
                                         0.25), 0.5)

    def test_best_possible_sets_the_target_and_the_result_is_clamped(self):
        self.assertAlmostEqual(closeness({**HIGHER, "best_possible": 80}, 60), 0.75)
        self.assertEqual(closeness({**HIGHER, "best_possible": 80}, 90), 1.0)
        self.assertAlmostEqual(closeness({**LOWER, "best_possible": 20}, 60), 0.5)
        self.assertEqual(closeness({**LOWER, "best_possible": 20}, 10), 1.0)
        self.assertEqual(closeness(HIGHER, 140), 1.0)
        self.assertEqual(closeness(HIGHER, -5), 0.0)
        self.assertEqual(closeness(LOWER, 120), 0.0)

    def test_no_band_for_unknown_values_other_units_or_no_direction(self):
        self.assertIsNone(band(HIGHER, None))
        self.assertIsNone(band({**HIGHER, "best_possible": 0}, 10))
        self.assertIsNone(band({**LOWER, "best_possible": 100}, 10))
        for unit in ("count", "tokens", "seconds", "usd", "Percent", "%"):
            self.assertIsNone(band({"unit": unit, "direction": "higher"}, 50), unit)
        self.assertIsNone(band({"unit": "percent", "direction": "context"}, 50))
        self.assertEqual(band_html({"unit": "count", "direction": "lower"}, 1), "")

    def test_markup_has_the_closeness_and_hidden_words(self):
        self.assertEqual(band_html(HIGHER, 87.5),
                         '<span class="band band-2" style="--closeness:0.875">'
                         '<span class="visually-hidden">Fairly close to the best possible.</span></span>')
        words = [band(HIGHER, value)[1] for value in (100, 85, 65, 45, 10)]
        self.assertEqual(words, ["Close to the best possible.", "Fairly close to the best possible.",
                                 "Midway to the best possible.", "Far from the best possible.",
                                 "Very far from the best possible."])

    def test_each_band_has_its_own_colour(self):
        colours = [re.search(r"--band-colour:\s*([^;]+);", CSS[CSS.index(f".band-{n} {{"):]).group(1)
                   for n in range(1, 6)]
        self.assertEqual(len(set(colours)), 5)
        self.assertIn("width: calc(var(--closeness) * 100%)", CSS)


def with_style(data, value):
    """Adds a fictional percent metric that is not a binary mean, so its value can be unknown or any rate."""
    data["metrics"].append({"id": "style", "label": "Fictional style score", "summary": "A fictional score.",
                            "definition": "A fictional style score.", "unit": "percent", "direction": "higher",
                            "aggregation": "mean_per_trial", "comparison_eligible": False})
    for variant in data["variants"]:
        variant["summary"].append({"metric_id": "style", "value": value, "numerator": None, "denominator": 4})
    return data


def section(output, ident):
    start = output.index(f'<section id="{ident}"')
    return output[start:output.index("</section>", start)]


def group(scores, ident):
    start = scores.index(f'<div class="results-group" id="{ident}">')
    end = scores.find('<div class="results-group"', start + 1)
    return scores[start:end if end != -1 else len(scores)]


class BandPageTests(unittest.TestCase):
    def test_passed_tile_carries_a_bar(self):
        data = one_arm(demo())
        data["headline_metric_ids"] = ["correct"]
        summary = section(render(data, "digest"), "summary")
        passed = summary[summary.index(">Passed"):]
        self.assertIn('<dd class="tile-value numeric">3/4<span class="band band-3" style="--closeness:0.750">'
                      '<span class="visually-hidden">Midway to the best possible.</span></span></dd>', passed)
        self.assertNotIn("band-caption", summary)

    def test_rate_stats_carry_bars_and_the_group_a_caption(self):
        data = with_style(one_arm(demo()), 92.0)
        data["headline_metric_ids"] = ["missed"]
        scores = section(render(data, "digest"), "scores")
        quality = group(scores, "quality")
        self.assertIn(f'<h3>Quality of the solutions</h3><p class="band-caption">{BAND_CAPTION}</p>', quality)
        units = {m["id"]: m["unit"] for m in data["metrics"]}
        stats = re.findall(r'<div class="stat" data-metric="([^"]+)">(.*?)</div>', quality)
        self.assertTrue(stats)
        for metric, stat in stats:
            self.assertEqual("band band-" in stat, units[metric] in ("percent", "fraction"), metric)
        style = dict(stats)["style"]
        self.assertIn('<span class="band band-2" style="--closeness:0.920">', style)
        self.assertIn('<span class="visually-hidden">Fairly close to the best possible.</span>', style)
        # Counts, tokens, time and money never carry a bar, and a group without one has no caption.
        self.assertNotIn("band", group(scores, "usage"))

    def test_unknown_rate_has_no_bar_and_no_caption(self):
        data = with_style(one_arm(demo()), None)
        data["headline_metric_ids"] = ["correct"]
        quality = group(section(render(data, "digest"), "scores"), "quality")
        self.assertIn('data-metric="style"', quality)
        self.assertNotIn("band", quality)

    def test_comparison_pages_keep_their_delta_colours_and_draw_no_bars(self):
        data = with_style(demo(), 50.0)
        output = render(data, "digest")
        page = output[output.index("<body>"):]
        self.assertNotIn('class="band ', page)
        self.assertNotIn("band-caption", page)
        self.assertIn('class="comparison-', section(output, "scores"))


if __name__ == "__main__":
    unittest.main()
