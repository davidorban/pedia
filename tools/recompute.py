#!/usr/bin/env python3
"""Recompute the study's headline numbers from data/scores.json and check them.

Standard library only. Three steps:

1. Validate data/scores.json (7 topics x 7 dimensions x 2 platforms, 1-5 in half points).
2. Check that scores.json still equals the score tables in v2_analysis/eval_*.md.
3. Recompute topic totals, overall means, dimension means and the win count, add
   bootstrap intervals, and compare every number with the one stated in README.md.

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
    print()
    if not mismatches:
        print("No mismatches: scores.json, the eval sheets and README.md agree.")
        return 0
    print(f"MISMATCHES ({len(mismatches)}):")
    for mismatch in mismatches:
        print(f"  {mismatch['cell']}: {mismatch['detail']}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
