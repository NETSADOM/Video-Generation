# Report: The Heritage Short

> **Outline, not the report.** Each heading below matches a graded section of Assignment 1. Write it in your own words, export to PDF or Word, and submit it with the repo link. Every claim should point at evidence in the repo (a `runs.jsonl` run id, an EXPERIMENTS/FAILURES entry, a DESIGN.md quote, a commit). The interview will ask about these.

## 1. What I set out to make, and for whom
- The story, and why this one. _(1 paragraph)_
- Audience and intended feeling, copied from DESIGN.md §1 and written **before** generation. Point at the commit date.

## 2. What I learned from my audience
- Radio cut (`make radio`): who listened (≥ 3), what they said in their words, and what changed in `storyboard.json`. Link the commit diff.
- Near-final cut: the same.
- The one piece of feedback that surprised me.

## 3. The hardest problem, and how I solved it
Candidates already in the logs (pick the one that was really hardest for you):
- the keyless image API rate-limiting the first run to 1/11 real images (FAILURES F3, EXPERIMENTS E1→E2)
- character age drifting across shots (EXPERIMENTS E3)
- the cache key design: two bugs found while demoing single-shot regeneration (FAILURES F4, F5)
- _GPU quota / Wan on Kaggle (fill in once run)_

## 4. Suggested practices, tested honestly
| Practice | Beat my instinct? | Evidence |
|---|---|---|
| JSON contract between stages | | e.g. `script.py` repair rounds; one-shot regeneration in 85 s (COSTS) |
| Reference sheet before keyframes | | E3 baseline vs. the reference-conditioned run |
| Log every call | | which question `runs.jsonl` answered that memory could not |
| Agent writes stage scripts, I design and review | | bugs I caught in review vs. ones the agent caught |

Name **one that beat my instinct** and **one that did not**, each with evidence.

## 5. Ceiling work
_(e.g. a second language: smoke test showed Edge TTS speaks Amharic, so test om/ti/so and document where each fails; an open-vs-frontier benchmark with ≥ 5 blind raters; the pipeline packaged as a CLI.)_ What did it teach you?

## 6. What I would build next

## Appendix: numbers
Paste `python -m pipeline.report` for the final run, and give the run ids of the radio cut, the near-final cut and the final film.
