# Limitations of this study

This file states what the 7-topic comparison can and cannot support, and records the
correction of the published numbers to the score sheets. Every number below is recomputed
by `python3 tools/recompute.py` from `data/scores.json`, which is a transcription of the
score tables in `v2_analysis/eval_*.md`.

## What the numbers are

| Quantity | Value | 95% bootstrap interval |
|---|---|---|
| Grokipedia mean total, out of 35 | 33.0 | [32.1, 33.7] |
| Wikipedia mean total, out of 35 | 26.7 | [25.1, 28.1] |
| Grokipedia minus Wikipedia | 6.3 | [4.1, 8.4] |

Intervals are percentile bootstrap intervals from 10000 resamples of the 7 topics, seed 20251101.
They describe how much the means move when these same 7 topics are resampled. They do not
describe topics outside the sample, for the reasons in the next section.

Grokipedia has the higher total on 7 of 7 topics.

## Limits on what can be concluded

1. **The topics were selected on a prior rating of one platform's quality.** The first
   selection criterion in `v2_analysis/SELECTED_TOPICS.md` is "Grokipedia has excellent
   coverage (33-35/35 quality)", and its table gives each of the 7 topics a "Grokipedia
   Quality" of 33/35 to 35/35. `archive/v2_grokipedia_coverage_map.md` rates 17 Grokipedia
   articles out of 35 and recommends these 7, which are the 7 it rated 33/35 or higher; the
   other 10 are rated 29/35 to 32/35. No file records a rating of the Wikipedia articles at
   selection. The platform rated near the top of the scale at selection then scored higher
   on all 7 topics. `README.md` and `report/report.tex` describe the first criterion as
   coverage on both platforms and do not mention the rating. The sample is not random and
   not representative of either encyclopedia. No statement about Wikipedia or Grokipedia in
   general follows from it.

2. **One evaluator, not blinded.** `v2_analysis/V2_SYNTHESIS_REPORT.md` records
   "Evaluator: David Orban (expertise in evaluated topics)". The same evaluator scored both
   articles for every topic and knew which platform each came from. There is no second
   rater, no agreement statistic and no repeat run.

3. **Accuracy rests on 3 claims per article.** The retrieval step in `eval.yaml` extracts the
   "top 3 factual claims (with references)" from each article, and each `wiki_*.json` and
   `grok_*.json` extract holds exactly 3. The accuracy score of 5/5 for all 14 articles
   means that no error was found among those 3 claims per article. It is not a
   measurement of error rates across the articles.

4. **Seven topics.** With 7 paired observations on a 1-5 scale, a dimension mean moves by
   0.14 when one score changes by one point.

5. **One of the 7 topics is a biography of a living person.** Its scores describe the two
   articles as the evaluator read them on 2025-11-01, and nothing about the person.

## Correction

2026-12-29: 17 cells in `README.md` (12 topic totals, 5 dimension means) and the dimension means and gaps repeated from it in 12 other text sources were corrected to the score sheets; every topic winner, every topic margin and the overall means (33.0, 26.7, +6.3) are unchanged, `tools/recompute.py` now checks all 13 files and exits with status 0, and `report/pedia-article.pdf` with its two changed figures (`report/images/dimension-comparison.pdf`, `report/images/key-findings.pdf`) was rebuilt from the corrected sources on the same day (13 pages; the first build had 14).

## Reproducing

```
python3 tools/recompute.py                      # report, intervals, mismatch list
python3 -m unittest discover -s tests -v        # checks
```
