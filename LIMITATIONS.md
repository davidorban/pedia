# Limitations of this study

This file states what the 7-topic comparison can and cannot support, and lists the places
where the published numbers disagree with the score sheets. Every number below is recomputed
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

1. **The topics were selected on the outcome.** The first selection criterion in
   `v2_analysis/SELECTED_TOPICS.md` is "Grokipedia has excellent coverage (33-35/35 quality)".
   Topics were chosen where one platform had already been rated near the top of the scale,
   and that platform then scored higher on all 7. The sample is not random and not
   representative of either encyclopedia. No statement about Wikipedia or Grokipedia in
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

## Where README.md disagrees with the score sheets

The overall means (33.0 and 26.7), the percentages (94% and 76%) and the 7 of 7 win count in
`README.md` match the sheets. The per-topic totals and five of the dimension means do not.
For six topics the README states the correct margin but both totals are shifted. On the
per-topic totals the sheets, `v2_analysis/quality_matrix.md`, `v2_analysis/evaluation_summary.md`
and `report/report.tex` agree with each other and only `README.md` differs. The five dimension
means are also stated as in the README in `report/report.tex`; `v2_analysis/quality_matrix.md`
gives a third set for two of them (Epistemic Framing 3.4 and 4.6, Readability 4.1). The script
checks `README.md` only.

| Cell | README.md | Recomputed from sheets |
|---|---|---|
| `topic_total/Bitcoin/wikipedia` | 30 | 27 |
| `topic_total/Bitcoin/grokipedia` | 34 | 31 |
| `topic_total/Cryptocurrency/wikipedia` | 28 | 27 |
| `topic_total/Cryptocurrency/grokipedia` | 35 | 34 |
| `topic_total/SpaceX/wikipedia` | 31 | 30 |
| `topic_total/SpaceX/grokipedia` | 33 | 32 |
| `topic_total/Robotics/wikipedia` | 26 | 25 |
| `topic_total/Robotics/grokipedia` | 35 | 34 |
| `topic_total/Entrepreneurship/wikipedia` | 19 | 23 |
| `topic_total/Entrepreneurship/grokipedia` | 30 | 34 |
| `topic_total/Elon Musk/wikipedia` | 26 | 28 |
| `topic_total/Elon Musk/grokipedia` | 30 | 32 |
| `dimension_mean/Depth/wikipedia` | 3.6 | 3.71 |
| `dimension_mean/Epistemic Framing/wikipedia` | 3.8 | 3.57 |
| `dimension_mean/Epistemic Framing/grokipedia` | 4.7 | 4.57 |
| `dimension_mean/Citations/wikipedia` | 3.6 | 3.71 |
| `dimension_mean/Readability/grokipedia` | 4.6 | 4.14 |

`README.md` has not been edited. `tools/recompute.py` exits with status 1 and prints these
17 cells until the README and the sheets agree. A test fails if this table and the script's
output differ, so a correction to the README has to be matched by removing the row here.

## Reproducing

```
python3 tools/recompute.py                      # report, intervals, mismatch list
python3 -m unittest discover -s tests -v        # checks
```
