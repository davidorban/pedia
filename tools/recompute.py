#!/usr/bin/env python3
"""Recompute the study's headline numbers from data/scores.json and check them.

Standard library only. Three steps:

1. Validate data/scores.json (7 topics x 7 dimensions x 2 platforms, 1-5 in half points).
2. Check that scores.json still equals the score tables in v2_analysis/eval_*.md.
3. Recompute topic totals, overall means, dimension means and the win count, add
   bootstrap intervals, and compare every number with the one stated in README.md.
4. Compare the same numbers with the other text sources that repeat them (SOURCES below):
   the web pages, the LaTeX report, the v2_analysis summaries and the SVG charts.

Any disagreement is printed with its cell name and the exit status is 1.

Usage: python3 tools/recompute.py [--seed N] [--resamples N] [--root DIR]
"""

import argparse
import json
import math
import random
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_SEED = 20251101
DEFAULT_RESAMPLES = 10000
MAX_TOTAL = 35
README_TOLERANCE = 0.05 + 1e-9  # the README states means to one decimal place

SAMPLE_RULE = (
    "Sample rule: 7 topics chosen by the author, first criterion 'Grokipedia has excellent "
    "coverage (33-35/35 quality)' (v2_analysis/SELECTED_TOPICS.md); one evaluator, not blinded "
    "to the platform. Intervals resample these 7 topics only and say nothing about other topics."
)

SHEET_ROW = re.compile(r"^\|\s*\**([A-Za-z ]+?)\**\s*\|\s*\**([\d.]+)/(?:5|35)\**\s*\|\s*\**([\d.]+)/(?:5|35)\**\s*\|")
README_OVERALL = re.compile(r"^\|\s*\*\*(Grokipedia|Wikipedia)\*\*\s*\|\s*([\d.]+)/35 \((\d+)%\)\s*\|[^|]*\|\s*(\d+)/7\s*\|", re.M)
README_DIMENSION_HEADER = re.compile(r"^\|\s*Dimension\s*\|\s*(Grokipedia|Wikipedia)\s*\|\s*(Grokipedia|Wikipedia)\s*\|", re.M)
README_TOPIC = re.compile(r"^\d+\.\s+\*\*(.+?)\*\*\s+-\s+Grokipedia ([\d.]+)/35 vs Wikipedia ([\d.]+)/35", re.M)

DIMENSION = "Accuracy|Depth|Timeliness|Epistemic Framing|Citations|Readability|Balanced Perspective"
TOPIC = "Bitcoin|Cryptocurrency|SpaceX|Robotics|Blockchain|Entrepreneurship|Elon Musk"
NUM = r"[\d.]+"
ALIASES = {
    "citation breadth": "Citations",
    "analytical depth": "Depth",
    "depth advantage": "Depth",
    "readability differences proved minimal": "Readability",
}

# Text sources other than README.md's own tables that repeat the numbers. Each pattern names
# its captures: `dim` or `topic` for the row, then any of `w` and `g` (the Wikipedia and
# Grokipedia value), `gap` (Grokipedia mean minus Wikipedia mean for a dimension) and `margin`
# (Grokipedia total minus Wikipedia total for a topic). `js` reads the chart data arrays.
# `claims` is the number of values the source must yield, so a pattern that stops matching is
# reported instead of passing silently.
SOURCES = [
    {"file": "README.md", "claims": 13, "patterns": [
        rf"^\|\s*\*\*(?P<dim>{DIMENSION})\*\*\s*\|[^|\n]*\|[^|\n]*\|\s*Grokipedia \(\+(?P<gap>{NUM})\)",
        rf"\*\*(?P<topic>{TOPIC})\*\* - Grokipedia {NUM}/35 vs Wikipedia {NUM}/35 \(\+(?P<margin>\d+)\)",
    ]},
    {"file": "index.html", "claims": 54, "js": True, "patterns": [
        rf"<td>(?P<dim>{DIMENSION})</td>\s*<td>(?P<g>{NUM})/5[^<]*</td>\s*<td>(?P<w>{NUM})/5[^<]*</td>\s*<td[^>]*>[^<(]*(?:\(\+(?P<gap>{NUM})\))?",
    ]},
    {"file": "visualizations.html", "claims": 34, "js": True, "patterns": []},
    {"file": "report/report.tex", "claims": 46, "patterns": [
        rf"^(?P<topic>{TOPIC}) & (?P<w>\d+)/35 \(\d+\\%\) & (?P<g>\d+)/35 \(\d+\\%\) & \+(?P<margin>\d+)",
        rf"^(?P<dim>{DIMENSION}) & (?P<w>{NUM})/5 & (?P<g>{NUM})/5 & \+?(?P<gap>{NUM})",
        rf"(?P<dim>timeliness|depth advantage|epistemic framing|Readability differences proved minimal) \(\+(?P<gap>{NUM}) points\)",
    ]},
    {"file": "v2_analysis/quality_matrix.md", "claims": 42, "patterns": [
        rf"^\| \*\*(?P<topic>{TOPIC})\*\* \|\n\| Wikipedia \|[^\n]*\*\*(?P<w>\d+)/35\*\* \|\n\| Grokipedia \|[^\n]*\*\*(?P<g>\d+)/35\*\* \|\n\| Winner \|[^\n]*\*\*Grok \+(?P<margin>\d+)\*\*",
        rf"^\| \*\*(?P<dim>{DIMENSION})\*\* \| (?P<w>{NUM})/5 \| (?P<g>{NUM})/5 \| \w+ \| \+?(?P<gap>{NUM}) \|",
    ]},
    {"file": "v2_analysis/evaluation_summary.md", "claims": 40, "patterns": [
        rf"^\| (?P<topic>{TOPIC}) \| (?P<w>\d+)/35 \| (?P<g>\d+)/35 \| Grokipedia \| \+(?P<margin>\d+) \|",
        rf"^### \d\. (?P<dim>{DIMENSION}) \([^\n]*\n- \*\*Wikipedia:\*\* (?P<w>{NUM})/5[^\n]*\n- \*\*Grokipedia:\*\* (?P<g>{NUM})/5[^\n]*\n- \*\*Winner:\*\* [^\n(]*(?:\(\+(?P<gap>{NUM}) points\))?",
    ]},
    {"file": "v2_analysis/V2_SYNTHESIS_REPORT.md", "claims": 43, "patterns": [
        rf"^\| \*\*(?P<topic>{TOPIC})\*\* \| (?P<w>\d+)/35 \(\d+%\) \| (?P<g>\d+)/35 \(\d+%\) \| \+(?P<margin>\d+) \|",
        rf"^### \d\. (?P<dim>{DIMENSION}) \(Grokipedia \+(?P<gap>{NUM})\)",
        rf"^### \d\. (?P<dim>{DIMENSION}) \([^\n]*\n\n[^\n]*\n\n- \*\*Grokipedia:\*\* (?P<g>{NUM})/5[^\n]*\n- \*\*Wikipedia:\*\* (?P<w>{NUM})/5",
        rf"\((?P<g>{NUM}) vs (?P<w>{NUM}) (?P<dim>depth|readability)\)",
        rf"(?P<dim>epistemic framing) \((?P<g>{NUM}) vs (?P<w>{NUM})\)",
    ]},
    {"file": "v2_analysis/README.md", "claims": 12, "patterns": [
        rf"\*\*(?P<dim>{DIMENSION}):\*\* Grokipedia (?P<g>{NUM})/5 vs Wikipedia (?P<w>{NUM})/5 \(\+(?P<gap>{NUM}) gap\)",
    ]},
    {"file": "v2_analysis/KEY_INSIGHTS.md", "claims": 3, "patterns": [
        rf"Dimension \d: (?P<dim>Timeliness|Citation Breadth|Analytical Depth) \(\+(?P<gap>{NUM}) point",
    ]},
]
for _folder in ("images", "report/images"):
    SOURCES += [
        {"file": f"{_folder}/dimension-comparison.svg", "claims": 15, "patterns": [
            rf"<!-- Dimension \d: (?P<dim>{DIMENSION}) -->(?:(?!<!--).)*?>(?P<w>{NUM})</text>(?:(?!<!--).)*?>(?P<g>{NUM}) ✓</text>",
            rf"(?P<dim>Timeliness|Citations|Depth) \(\+(?P<gap>{NUM})\)",
        ]},
        {"file": f"{_folder}/key-findings.svg", "claims": 2, "patterns": [
            rf"^\s*\+(?P<gap>{NUM})\s*</text>\s*<text[^>]*>\s*(?P<dim>Timeliness|Analytical Depth)\s*</text>",
        ]},
    ]


def number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


def validate_scores(scores):
    """Return a list of problems with the shape and values of scores.json."""
    errors = []
    scale = scores["scale"]
    for topic in scores["topics"]:
        for platform in scores["platforms"]:
            row = topic["scores"].get(platform, {})
            for dimension in scores["dimensions"]:
                cell = f"{topic['topic']}/{platform}/{dimension}"
                if dimension not in row:
                    errors.append(f"{cell}: missing")
                    continue
                value = row[dimension]
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    errors.append(f"{cell}: {value!r} is not a number")
                elif not scale["min"] <= value <= scale["max"] or (value / scale["step"]) % 1:
                    errors.append(f"{cell}: {value!r} is not between {scale['min']} and {scale['max']} in steps of {scale['step']}")
            for extra in sorted(set(row) - set(scores["dimensions"])):
                errors.append(f"{topic['topic']}/{platform}/{extra}: unexpected dimension")
    if len(scores["topics"]) != 7 or len(scores["dimensions"]) != 7 or len(scores["platforms"]) != 2:
        errors.append("expected 7 topics, 7 dimensions and 2 platforms")
    return errors


def parse_sheet(text):
    """Read the Dimension Scores table of one eval sheet: columns are Wikipedia, Grokipedia."""
    rows = {}
    for line in text.splitlines():
        match = SHEET_ROW.match(line)
        if match:
            rows[match[1].strip()] = {"wikipedia": number(match[2]), "grokipedia": number(match[3])}
    return rows


def compute(scores):
    topics = scores["topics"]
    platforms = scores["platforms"]
    topic_total = {
        t["topic"]: {p: number(str(sum(t["scores"][p][d] for d in scores["dimensions"]))) for p in platforms}
        for t in topics
    }
    overall_mean = {p: sum(totals[p] for totals in topic_total.values()) / len(topics) for p in platforms}
    dimension_mean = {
        d: {p: sum(t["scores"][p][d] for t in topics) / len(topics) for p in platforms}
        for d in scores["dimensions"]
    }
    wins = {"grokipedia": 0, "wikipedia": 0, "tie": 0}
    for totals in topic_total.values():
        if totals["grokipedia"] > totals["wikipedia"]:
            wins["grokipedia"] += 1
        elif totals["wikipedia"] > totals["grokipedia"]:
            wins["wikipedia"] += 1
        else:
            wins["tie"] += 1
    return {"topic_total": topic_total, "overall_mean": overall_mean, "dimension_mean": dimension_mean, "wins": wins}


def bootstrap_mean_interval(values, seed, resamples=DEFAULT_RESAMPLES, level=0.95):
    """Percentile bootstrap interval for the mean of `values`, resampling with replacement."""
    rng = random.Random(seed)
    size = len(values)
    means = sorted(sum(values[rng.randrange(size)] for _ in range(size)) / size for _ in range(resamples))
    tail = (1 - level) / 2
    low = means[math.floor(tail * resamples)]
    high = means[min(resamples - 1, math.ceil((1 - tail) * resamples) - 1)]
    return (low, high)


def headline_intervals(scores, seed, resamples):
    """Intervals for both overall means and the paired difference, resampling topics."""
    totals = compute(scores)["topic_total"].values()
    series = {
        "grokipedia": [t["grokipedia"] for t in totals],
        "wikipedia": [t["wikipedia"] for t in totals],
        "difference": [t["grokipedia"] - t["wikipedia"] for t in totals],
    }
    return {name: bootstrap_mean_interval(values, seed, resamples) for name, values in series.items()}


def compare_with_sheets(scores, root):
    """Cells where scores.json and an eval sheet disagree, or a sheet's TOTAL row is not its sum."""
    mismatches = []
    for topic in scores["topics"]:
        sheet = parse_sheet((Path(root) / topic["sheet"]).read_text(encoding="utf-8"))
        for platform in scores["platforms"]:
            for dimension in scores["dimensions"]:
                in_sheet = sheet.get(dimension, {}).get(platform)
                in_json = topic["scores"][platform][dimension]
                if in_sheet != in_json:
                    mismatches.append({
                        "cell": f"sheet/{topic['topic']}/{platform}/{dimension}",
                        "detail": f"{topic['sheet']} says {in_sheet}, scores.json says {in_json}",
                    })
            stated = sheet.get("TOTAL", {}).get(platform)
            total = sum(topic["scores"][platform][d] for d in scores["dimensions"])
            if stated != total:
                mismatches.append({
                    "cell": f"sheet_total/{topic['topic']}/{platform}",
                    "detail": f"{topic['sheet']} TOTAL row says {stated}, scores.json sums to {total:g}",
                })
    return mismatches


def parse_readme_claims(text):
    """Pull the headline numbers out of README.md. Anything not found is simply absent."""
    claims = {"overall_mean": {}, "overall_percent": {}, "wins": {}, "dimension_mean": {}, "topic_total": {}}
    for platform, mean, percent, wins in README_OVERALL.findall(text):
        claims["overall_mean"][platform.lower()] = float(mean)
        claims["overall_percent"][platform.lower()] = int(percent)
        claims["wins"][platform.lower()] = int(wins)
    header = README_DIMENSION_HEADER.search(text)
    if header:
        order = [header[1].lower(), header[2].lower()]
        for line in text[header.end():].splitlines()[1:]:
            match = re.match(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*([\d.]+)/5\s*\|\s*([\d.]+)/5\s*\|", line)
            if match:
                claims["dimension_mean"][match[1]] = {order[0]: float(match[2]), order[1]: float(match[3])}
            elif not line.startswith("|"):
                break
    for topic, grokipedia, wikipedia in README_TOPIC.findall(text):
        claims["topic_total"][topic] = {"grokipedia": number(grokipedia), "wikipedia": number(wikipedia)}
    return claims


def compare_with_readme(results, claims):
    """Cells where the README's number is missing or differs from the recomputed one."""
    mismatches = []

    def check(cell, claimed, recomputed, tolerance=0.0, shown=None):
        if claimed is None or abs(claimed - recomputed) > tolerance:
            said = "has no such number" if claimed is None else f"says {claimed:g}"
            mismatches.append({"cell": cell, "detail": f"README {said}, recomputed {shown or format(recomputed, 'g')}"})

    for platform in ("grokipedia", "wikipedia"):
        mean = results["overall_mean"][platform]
        check(f"overall_mean/{platform}", claims["overall_mean"].get(platform), mean, README_TOLERANCE, f"{mean:.2f}")
        percent = mean / MAX_TOTAL * 100
        check(f"overall_percent/{platform}", claims["overall_percent"].get(platform), percent, 0.5 + 1e-9, f"{percent:.1f}")
        check(f"wins/{platform}", claims["wins"].get(platform), results["wins"][platform])
    for dimension, means in results["dimension_mean"].items():
        for platform, mean in means.items():
            claimed = claims["dimension_mean"].get(dimension, {}).get(platform)
            check(f"dimension_mean/{dimension}/{platform}", claimed, mean, README_TOLERANCE, f"{mean:.2f}")
    for topic, totals in results["topic_total"].items():
        for platform, total in totals.items():
            check(f"topic_total/{topic}/{platform}", claims["topic_total"].get(topic, {}).get(platform), total)
    return mismatches


def js_array(text, name):
    """The items of `const <name> = [...]` in a page's script, as numbers or strings."""
    match = re.search(rf"const {name} = \[([^\]]*)\]", text)
    if not match:
        return []
    items = [item.strip() for item in match[1].split(",")]
    if items and items[0].startswith("'"):
        return [item.strip("'").replace("\\n", " ") for item in items]
    return [float(item) for item in items]


def parse_js_claims(text):
    """Claims held in the chart data arrays of index.html and visualizations.html."""
    claims = []
    dimensions, topics = js_array(text, "dimensions"), js_array(text, "topics")
    for key, name in (("w", "wikipediaScores"), ("g", "grokipediaScores")):
        claims += [("dim", d, key, v) for d, v in zip(dimensions, js_array(text, name))]
    for key, name in (("w", "wikipediaTopicScores"), ("g", "grokipediaTopicScores")):
        claims += [("topic", t, key, v) for t, v in zip(topics, js_array(text, name))]
    claims += [("dim", d, "gap", v) for d, v in zip(js_array(text, "advantageLabels"), js_array(text, "advantages"))]
    return claims


def parse_source_claims(source, text):
    """Every number one source states, as (row kind, row name, column, value)."""
    claims = parse_js_claims(text) if source.get("js") else []
    for pattern in source["patterns"]:
        for match in re.finditer(pattern, text, re.M | re.S):
            groups = match.groupdict()
            kind = "dim" if groups.get("dim") else "topic"
            name = ALIASES.get(groups[kind].lower(), groups[kind])
            name = name if name in DIMENSION.split("|") + TOPIC.split("|") else name.title()
            for column in ("w", "g", "gap", "margin"):
                if groups.get(column) is not None:
                    claims.append((kind, name, column, float(groups[column])))
    return claims


def compare_source(results, source, text):
    """Cells where one source's number differs from the recomputed one, or too few were found."""
    file = source["file"]
    claims = parse_source_claims(source, text)
    mismatches = []
    if len(claims) < source["claims"]:
        mismatches.append({"cell": f"{file}:claims", "detail": f"expected {source['claims']} numbers in {file}, found {len(claims)}"})
    platform = {"w": "wikipedia", "g": "grokipedia"}
    for kind, name, column, claimed in claims:
        if kind == "dim":
            means = results["dimension_mean"][name]
            if column == "gap":
                cell, recomputed = f"dimension_gap/{name}", means["grokipedia"] - means["wikipedia"]
            else:
                cell, recomputed = f"dimension_mean/{name}/{platform[column]}", means[platform[column]]
            agrees, shown = abs(claimed - recomputed) <= README_TOLERANCE, f"{recomputed:.2f}"
        else:
            totals = results["topic_total"][name]
            if column == "margin":
                cell, recomputed = f"topic_margin/{name}", totals["grokipedia"] - totals["wikipedia"]
            else:
                cell, recomputed = f"topic_total/{name}/{platform[column]}", totals[platform[column]]
            agrees, shown = claimed == recomputed, f"{recomputed:g}"
        if not agrees:
            mismatches.append({"cell": f"{file}:{cell}", "detail": f"{file} says {claimed:g}, recomputed {shown}"})
    return mismatches


def compare_with_sources(results, root):
    """compare_source over every file in SOURCES; a missing file is a mismatch."""
    mismatches = []
    for source in SOURCES:
        file = Path(root) / source["file"]
        if not file.is_file():
            mismatches.append({"cell": f"{source['file']}:claims", "detail": f"{source['file']} is missing"})
            continue
        mismatches += compare_source(results, source, file.read_text(encoding="utf-8"))
    return mismatches


def report(scores, results, intervals, seed, resamples):
    lines = ["Recomputed from data/scores.json", "", f"{'Topic':<20}{'Wikipedia':>10}{'Grokipedia':>12}"]
    for topic, totals in results["topic_total"].items():
        lines.append(f"{topic:<20}{totals['wikipedia']:>10g}{totals['grokipedia']:>12g}")
    lines += ["", f"{'Dimension mean':<24}{'Wikipedia':>10}{'Grokipedia':>12}"]
    for dimension, means in results["dimension_mean"].items():
        lines.append(f"{dimension:<24}{means['wikipedia']:>10.2f}{means['grokipedia']:>12.2f}")
    wins = results["wins"]
    lines += ["", f"Topics won: Grokipedia {wins['grokipedia']}, Wikipedia {wins['wikipedia']}, tied {wins['tie']} (of {len(scores['topics'])})"]
    lines += ["", f"Mean total out of {MAX_TOTAL}, with 95% bootstrap interval ({resamples} resamples of the 7 topics, seed {seed}):"]
    rows = [
        ("Grokipedia", results["overall_mean"]["grokipedia"], intervals["grokipedia"]),
        ("Wikipedia", results["overall_mean"]["wikipedia"], intervals["wikipedia"]),
        ("Grokipedia minus Wikipedia", results["overall_mean"]["grokipedia"] - results["overall_mean"]["wikipedia"], intervals["difference"]),
    ]
    for label, mean, (low, high) in rows:
        lines.append(f"  {label:<28}{mean:>5.1f}  [{low:.1f}, {high:.1f}]")
    lines += ["", SAMPLE_RULE]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO, help="repository root (default: this repo)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--resamples", type=int, default=DEFAULT_RESAMPLES)
    args = parser.parse_args(argv)

    scores = json.loads((args.root / "data" / "scores.json").read_text(encoding="utf-8"))
    errors = validate_scores(scores)
    if errors:
        print("data/scores.json is invalid:")
        for error in errors:
            print(f"  {error}")
        return 1

    results = compute(scores)
    intervals = headline_intervals(scores, args.seed, args.resamples)
    print(report(scores, results, intervals, args.seed, args.resamples))

    claims = parse_readme_claims((args.root / "README.md").read_text(encoding="utf-8"))
    mismatches = compare_with_sheets(scores, args.root) + compare_with_readme(results, claims)
    mismatches += compare_with_sources(results, args.root)
    print()
    if not mismatches:
        print(f"No mismatches: scores.json, the eval sheets, README.md and {len(SOURCES) - 1} other text sources agree.")
        return 0
    print(f"MISMATCHES ({len(mismatches)}):")
    for mismatch in mismatches:
        print(f"  {mismatch['cell']}: {mismatch['detail']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
