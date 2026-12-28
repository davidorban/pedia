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
        gap = means["grokipedia"] - means["wikipedia"]
        lines.append(f"| **{dimension}** | {means['grokipedia']:.1f}/5 | {means['wikipedia']:.1f}/5 | Grokipedia (+{gap:.1f}) |")
    for number, (topic, totals) in enumerate(results["topic_total"].items(), start=1):
        lines.append(
            f"{number}. **{topic}** - Grokipedia {totals['grokipedia']:g}/35 vs Wikipedia {totals['wikipedia']:g}/35"
            f" (+{totals['grokipedia'] - totals['wikipedia']:g})"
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
        # The recomputed totals are the sheets' own totals, and the README states the same.
        for topic, (wikipedia, grokipedia) in SHEET_TOTALS.items():
            self.assertEqual(self.results["topic_total"][topic], {"wikipedia": wikipedia, "grokipedia": grokipedia})
            self.assertEqual(self.claims["topic_total"][topic], {"wikipedia": wikipedia, "grokipedia": grokipedia})
        self.assertEqual(len(self.claims["topic_total"]), 7)
        self.assertEqual({c for c in cells(self.mismatches) if c.startswith("topic_total/")}, set())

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
        self.assertEqual(set(self.claims["dimension_mean"]), set(SCORES["dimensions"]))
        # Every mean the README states is the sheets' mean to one decimal place.
        for dimension in SCORES["dimensions"]:
            for platform in SCORES["platforms"]:
                self.assertEqual(
                    self.claims["dimension_mean"][dimension][platform],
                    float(f"{means[dimension][platform]:.1f}"),
                    (dimension, platform),
                )
        self.assertEqual({c for c in cells(self.mismatches) if c.startswith("dimension_mean/")}, set())

    def test_every_current_mismatch_is_listed_in_limitations_and_none_is_stale(self):
        self.assertEqual(cells(self.mismatches), listed_in_limitations())

    def test_missing_readme_claim_is_a_mismatch(self):
        claims = recompute.parse_readme_claims("# A synthetic README with no numbers\n")
        mismatches = recompute.compare_with_readme(self.results, claims)
        self.assertIn("overall_mean/grokipedia", cells(mismatches))
        self.assertIn("topic_total/Bitcoin/wikipedia", cells(mismatches))


class TestAgainstOtherSources(unittest.TestCase):
    def setUp(self):
        self.results = recompute.compute(SCORES)

    def test_other_sources_agree_with_sheets(self):
        self.assertEqual(recompute.compare_with_sources(self.results, REPO), [])

    def test_every_source_is_read(self):
        # Each listed source yields claims; a pattern that stops matching is itself a mismatch.
        for source in recompute.SOURCES:
            text = (REPO / source["file"]).read_text(encoding="utf-8")
            self.assertGreaterEqual(len(recompute.parse_source_claims(source, text)), source["claims"], source["file"])
        empty = recompute.compare_source(self.results, recompute.SOURCES[0], "nothing here\n")
        self.assertEqual(cells(empty), {recompute.SOURCES[0]["file"] + ":claims"})

    def test_wrong_value_in_a_source_is_reported(self):
        by_file = {source["file"]: source for source in recompute.SOURCES}
        cases = [
            ("report/report.tex", "Depth & 3.7/5 & 4.9/5 & +1.1", "Depth & 3.6/5 & 4.9/5 & +1.3",
             {"report/report.tex:dimension_mean/Depth/wikipedia", "report/report.tex:dimension_gap/Depth"}),
            ("report/report.tex", "Bitcoin & 27/35", "Bitcoin & 30/35", {"report/report.tex:topic_total/Bitcoin/wikipedia"}),
            ("index.html", "const grokipediaScores = [5.0, 5.0, 5.0, 4.9, 4.4, 4.6, 4.1];",
             "const grokipediaScores = [5.0, 5.0, 5.0, 4.9, 4.4, 4.6, 4.6];", {"index.html:dimension_mean/Readability/grokipedia"}),
            ("v2_analysis/quality_matrix.md", "| **Epistemic Framing** | 3.6/5 | 4.6/5 | Grokipedia | +1.0 |",
             "| **Epistemic Framing** | 3.4/5 | 4.6/5 | Grokipedia | +1.2 |",
             {"v2_analysis/quality_matrix.md:dimension_mean/Epistemic Framing/wikipedia",
              "v2_analysis/quality_matrix.md:dimension_gap/Epistemic Framing"}),
        ]
        for file, good, bad, expected in cases:
            text = (REPO / file).read_text(encoding="utf-8")
            self.assertIn(good, text, file)
            self.assertEqual(cells(recompute.compare_source(self.results, by_file[file], text.replace(good, bad))), expected)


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
        shutil.copytree(REPO / "v2_analysis", self.tmp / "v2_analysis", ignore=shutil.ignore_patterns("*.json", "BLOG*"))
        for source in recompute.SOURCES:
            (self.tmp / source["file"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / source["file"], self.tmp / source["file"])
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
        sheet.write_text(sheet.read_text(encoding="utf-8").replace("| Depth | 2/5 | 5/5 |", "| Depth | 3/5 | 5/5 |"), encoding="utf-8")

        # Synthetic disagreement 3: another text source states an old value.
        page = self.tmp / "index.html"
        page.write_text(page.read_text(encoding="utf-8").replace("<td>3.7/5 (166 avg)</td>", "<td>3.6/5 (166 avg)</td>"), encoding="utf-8")
        code, out = self.run_in_copy()
        self.assertNotEqual(code, 0)
        self.assertIn("index.html:dimension_mean/Citations/wikipedia", out)
        self.assertIn("index.html says 3.6", out)

    def test_real_repo_run_agrees_everywhere(self):
        code, out = run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("No mismatches", out)
        self.assertEqual(listed_in_limitations(), set())


if __name__ == "__main__":
    unittest.main()
