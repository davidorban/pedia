"""Tests for tools/recompute.py. Standard library only.

The study's own files (data/scores.json, README.md, v2_analysis/eval_*.md, LIMITATIONS.md)
are read, never modified. Anything altered for a test is a synthetic in-memory or
temp-directory copy.
"""

import contextlib
import copy
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import recompute  # noqa: E402

SCORES = json.loads((REPO / "data" / "scores.json").read_text(encoding="utf-8"))
README = (REPO / "README.md").read_text(encoding="utf-8")
LIMITATIONS = (REPO / "LIMITATIONS.md").read_text(encoding="utf-8")

SHEET_TOTALS = {  # (wikipedia, grokipedia), from the TOTAL row of each eval sheet
    "Bitcoin": (27, 31),
    "Cryptocurrency": (27, 34),
    "SpaceX": (30, 32),
    "Robotics": (25, 34),
    "Blockchain": (27, 34),
    "Entrepreneurship": (23, 34),
    "Elon Musk": (28, 32),
}


def consistent_readme():
    """A synthetic README in the real README's format whose numbers agree with the sheets."""
    results = recompute.compute(SCORES)
    lines = [
        "| **Grokipedia** | {:.1f}/35 ({:.0f}%) | 100% | {}/7 |".format(
            results["overall_mean"]["grokipedia"],
            results["overall_mean"]["grokipedia"] / 35 * 100,
            results["wins"]["grokipedia"],
        ),
        "| **Wikipedia** | {:.1f}/35 ({:.0f}%) | 0% | {}/7 |".format(
            results["overall_mean"]["wikipedia"],
            results["overall_mean"]["wikipedia"] / 35 * 100,
            results["wins"]["wikipedia"],
        ),
        "| Dimension | Grokipedia | Wikipedia | Advantage |",
    ]
    for dimension in SCORES["dimensions"]:
        means = results["dimension_mean"][dimension]
        lines.append(f"| **{dimension}** | {means['grokipedia']:.1f}/5 | {means['wikipedia']:.1f}/5 | x |")
    for number, (topic, totals) in enumerate(results["topic_total"].items(), start=1):
        lines.append(
            f"{number}. **{topic}** - Grokipedia {totals['grokipedia']:g}/35 vs Wikipedia {totals['wikipedia']:g}/35 (+0)"
        )
    return "\n".join(lines) + "\n"


def cells(mismatches):
    return {m["cell"] for m in mismatches}


def listed_in_limitations():
    return set(re.findall(r"`((?:topic_total|dimension_mean|overall_mean|overall_percent|wins)/[^`]+)`", LIMITATIONS))


def run_main(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = recompute.main(list(argv))
    return code, out.getvalue()


class TestScores(unittest.TestCase):
    def test_scores_cover_7_topics_7_dimensions_2_platforms(self):
        self.assertEqual(recompute.validate_scores(SCORES), [])
        self.assertEqual(len(SCORES["topics"]), 7)
        self.assertEqual(len(SCORES["dimensions"]), 7)
        self.assertEqual(SCORES["platforms"], ["wikipedia", "grokipedia"])
        values = [
            topic["scores"][platform][dimension]
            for topic in SCORES["topics"]
            for platform in SCORES["platforms"]
            for dimension in SCORES["dimensions"]
        ]
        self.assertEqual(len(values), 98)
        for value in values:
            self.assertNotIsInstance(value, bool)
            self.assertTrue(1 <= value <= 5 and (value * 2) == int(value * 2), value)

    def test_invalid_cells_are_rejected(self):
        for bad in (0, 5.5, 4.3, "5", None, True):
            broken = copy.deepcopy(SCORES)
            broken["topics"][0]["scores"]["wikipedia"]["Depth"] = bad
            errors = recompute.validate_scores(broken)
            self.assertTrue(any("Bitcoin/wikipedia/Depth" in e for e in errors), bad)
        missing = copy.deepcopy(SCORES)
        del missing["topics"][1]["scores"]["grokipedia"]["Citations"]
        self.assertTrue(any("Cryptocurrency/grokipedia/Citations" in e for e in recompute.validate_scores(missing)))

    def test_scores_match_eval_sheets(self):
        self.assertEqual(recompute.compare_with_sheets(SCORES, REPO), [])
        broken = copy.deepcopy(SCORES)
        broken["topics"][2]["scores"]["grokipedia"]["Readability"] = 4
        mismatches = recompute.compare_with_sheets(broken, REPO)
        self.assertEqual(cells(mismatches), {"sheet/SpaceX/grokipedia/Readability", "sheet_total/SpaceX/grokipedia"})


class TestAgainstReadme(unittest.TestCase):
    def setUp(self):
        self.results = recompute.compute(SCORES)
        self.claims = recompute.parse_readme_claims(README)
        self.mismatches = recompute.compare_with_readme(self.results, self.claims)

    def test_topic_totals_match_readme(self):
        # The recomputed totals are the sheets' own totals.
        for topic, (wikipedia, grokipedia) in SHEET_TOTALS.items():
            self.assertEqual(self.results["topic_total"][topic], {"wikipedia": wikipedia, "grokipedia": grokipedia})
        # The README states them as given in the plan (Bitcoin 34 v 30, Entrepreneurship 30 v 19).
        self.assertEqual(self.claims["topic_total"]["Bitcoin"], {"grokipedia": 34, "wikipedia": 30})
        self.assertEqual(self.claims["topic_total"]["Entrepreneurship"], {"grokipedia": 30, "wikipedia": 19})
        self.assertEqual(len(self.claims["topic_total"]), 7)
        # Where README and sheets agree there is no mismatch; where they do not, the cell is
        # reported and is listed in LIMITATIONS.md.
        topic_cells = {c for c in cells(self.mismatches) if c.startswith("topic_total/")}
        for topic, totals in self.results["topic_total"].items():
            for platform, total in totals.items():
                agrees = self.claims["topic_total"][topic][platform] == total
                self.assertEqual(f"topic_total/{topic}/{platform}" not in topic_cells, agrees, (topic, platform))
        self.assertLessEqual(topic_cells, listed_in_limitations())
        # With a README that agrees with the sheets, every topic total matches.
        clean = recompute.compare_with_readme(self.results, recompute.parse_readme_claims(consistent_readme()))
        self.assertEqual(clean, [])

    def test_overall_means_match_readme(self):
        self.assertAlmostEqual(self.results["overall_mean"]["grokipedia"], 33.0, places=6)
        self.assertEqual(round(self.results["overall_mean"]["wikipedia"], 1), 26.7)
        self.assertEqual(self.claims["overall_mean"], {"grokipedia": 33.0, "wikipedia": 26.7})
        self.assertEqual(self.claims["wins"], {"grokipedia": 7, "wikipedia": 0})
        self.assertEqual(self.results["wins"], {"grokipedia": 7, "wikipedia": 0, "tie": 0})
        headline = {c for c in cells(self.mismatches) if c.split("/")[0] in ("overall_mean", "overall_percent", "wins")}
        self.assertEqual(headline, set())

    def test_dimension_means_match_readme(self):
        means = self.results["dimension_mean"]
        self.assertEqual((means["Accuracy"]["grokipedia"], means["Accuracy"]["wikipedia"]), (5.0, 5.0))
        self.assertEqual(means["Timeliness"]["grokipedia"], 5.0)
        self.assertEqual(round(means["Timeliness"]["wikipedia"], 1), 3.4)
        self.assertEqual(self.claims["dimension_mean"]["Accuracy"], {"grokipedia": 5.0, "wikipedia": 5.0})
        self.assertEqual(self.claims["dimension_mean"]["Timeliness"], {"grokipedia": 5.0, "wikipedia": 3.4})
        self.assertEqual(set(self.claims["dimension_mean"]), set(SCORES["dimensions"]))
        dimension_cells = {c for c in cells(self.mismatches) if c.startswith("dimension_mean/")}
        for dimension in SCORES["dimensions"]:
            for platform in SCORES["platforms"]:
                agrees = abs(means[dimension][platform] - self.claims["dimension_mean"][dimension][platform]) <= 0.05 + 1e-9
                self.assertEqual(f"dimension_mean/{dimension}/{platform}" not in dimension_cells, agrees, (dimension, platform))
        self.assertNotIn("dimension_mean/Accuracy/wikipedia", dimension_cells)
        self.assertNotIn("dimension_mean/Timeliness/wikipedia", dimension_cells)
        self.assertLessEqual(dimension_cells, listed_in_limitations())

    def test_every_current_mismatch_is_listed_in_limitations_and_none_is_stale(self):
        self.assertEqual(cells(self.mismatches), listed_in_limitations())

    def test_missing_readme_claim_is_a_mismatch(self):
        claims = recompute.parse_readme_claims("# A synthetic README with no numbers\n")
        mismatches = recompute.compare_with_readme(self.results, claims)
        self.assertIn("overall_mean/grokipedia", cells(mismatches))
        self.assertIn("topic_total/Bitcoin/wikipedia", cells(mismatches))


class TestBootstrap(unittest.TestCase):
    def test_bootstrap_interval_is_reported_and_seeded(self):
        values = [4, 7, 2, 9, 7, 11, 4]
        first = recompute.bootstrap_mean_interval(values, seed=7, resamples=2000)
        again = recompute.bootstrap_mean_interval(values, seed=7, resamples=2000)
        self.assertEqual(first, again)
        low, high = first
        self.assertLess(low, sum(values) / len(values))
        self.assertGreater(high, sum(values) / len(values))
        self.assertGreaterEqual(low, min(values))
        self.assertLessEqual(high, max(values))
        self.assertNotEqual(first, recompute.bootstrap_mean_interval(values, seed=8, resamples=2000))
        self.assertEqual(recompute.bootstrap_mean_interval([5, 5, 5], seed=1, resamples=200), (5.0, 5.0))

        code_a, out_a = run_main("--seed", "11", "--resamples", "2000")
        code_b, out_b = run_main("--seed", "11", "--resamples", "2000")
        self.assertEqual(out_a, out_b)
        self.assertIn("95% bootstrap interval", out_a)
        self.assertIn("seed 11", out_a)
        self.assertRegex(out_a, r"Grokipedia minus Wikipedia\s+6\.3\s+\[\d+\.\d, \d+\.\d\]")
        self.assertIn("SELECTED_TOPICS.md", out_a)  # the sample rule is printed beside the intervals

    def test_limitations_quotes_the_default_run(self):
        intervals = recompute.headline_intervals(SCORES, recompute.DEFAULT_SEED, recompute.DEFAULT_RESAMPLES)
        for low, high in intervals.values():
            self.assertIn(f"[{low:.1f}, {high:.1f}]", LIMITATIONS)
        self.assertIn(f"seed {recompute.DEFAULT_SEED}", LIMITATIONS)


class TestMismatchReporting(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "data").mkdir()
        shutil.copytree(REPO / "v2_analysis", self.tmp / "v2_analysis", ignore=shutil.ignore_patterns("*.json", "V2_*", "BLOG*"))
        shutil.copy(REPO / "data" / "scores.json", self.tmp / "data" / "scores.json")
        (self.tmp / "README.md").write_text(consistent_readme(), encoding="utf-8")

    def run_in_copy(self):
        return run_main("--root", str(self.tmp), "--resamples", "500")

    def test_mismatch_is_listed_not_hidden(self):
        code, out = self.run_in_copy()
        self.assertEqual(code, 0, out)
        self.assertIn("No mismatches", out)

        # Synthetic disagreement 1: the README states a different topic total.
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        (self.tmp / "README.md").write_text(
            readme.replace("Grokipedia 31/35 vs Wikipedia 27/35", "Grokipedia 34/35 vs Wikipedia 27/35"), encoding="utf-8"
        )
        code, out = self.run_in_copy()
        self.assertNotEqual(code, 0)
        self.assertIn("topic_total/Bitcoin/grokipedia", out)
        self.assertIn("README says 34", out)
        self.assertIn("recomputed 31", out)
        self.assertNotIn("topic_total/Bitcoin/wikipedia", out)
        (self.tmp / "README.md").write_text(readme, encoding="utf-8")

        # Synthetic disagreement 2: a sheet cell differs from scores.json.
        sheet = self.tmp / "v2_analysis" / "eval_robotics.md"
        sheet.write_text(sheet.read_text(encoding="utf-8").replace("| Depth | 3/5 | 5/5 |", "| Depth | 2/5 | 5/5 |"), encoding="utf-8")
        code, out = self.run_in_copy()
        self.assertNotEqual(code, 0)
        self.assertIn("sheet/Robotics/wikipedia/Depth", out)

    def test_real_repo_run_reports_its_mismatches(self):
        code, out = run_main()
        expected = listed_in_limitations()
        self.assertEqual(code, 1 if expected else 0)
        for cell in expected:
            self.assertIn(cell, out)


if __name__ == "__main__":
    unittest.main()
