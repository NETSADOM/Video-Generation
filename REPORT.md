# Report: She Made Her Own Way

> **DRAFT.** The factual parts are filled from evidence in this repository. Every `[YOU: …]` marker needs your own words, and the audience sections need real quotes from real people. Rewrite anything that does not sound like you: the interview checks that you can talk through every claim here. Export to PDF or Word before submitting.

Repository: https://github.com/NETSADOM/Video-Generation · one command: `make film` (or `python -m pipeline.run`)

## 1. What I set out to make, and for whom

*She Made Her Own Way* is a 76-second film about my grandmother, Shewaye. She left a home that was not safe, came to Addis Ababa alone, studied accounting and graduated. Everything she has, she built.

- **Audience:** my family, especially the younger women and the cousins abroad who know her as a strong grandmother but not the story of how she became one. They watch it on a phone, forwarded on Telegram or WhatsApp, so 9:16 is the primary export and the subtitles are burned in.
- **Intent:** at the end they feel proud of her, and sure that her strength is something they inherited: you can leave what harms you and build your own life.
- **A constraint I set before generating:** the film is about what she built, not about the person who harmed her. The hardship appears only as the reason she left (s02: a closed door, "not a safe place"), and violence is excluded in both the style text and the negative prompt (`storyboard.json → style`).

[YOU: one paragraph on why this story and not another, and what she said when you asked her.]

## 2. What I learned from my audience

[YOU: fill from DESIGN.md §3 and §4. Real people only: at least three for each test.]

| Test | Who (relationship) | What they said | What I changed in `storyboard.json` |
|---|---|---|---|
| Radio cut (`voice_only.wav` / `radio_9x16.mp4`) | | | |
| | | | |
| | | | |
| Near-final cut (`film_9x16.mp4`) | | | |
| | | | |
| | | | |

The feedback that surprised me: [YOU]

## 3. The hardest problem, and how I solved it

[YOU: choose the one that was really hardest for you. The evidence below supports this choice, but swap it if another one was harder.]

**Free providers fail in ways their documentation does not mention, and my pipeline had to survive that without losing finished work.** The first full run with no keys produced 1 real keyframe and 10 placeholders (FAILURES F3, run `20261126T140441Z-b6f416`). The keyless image service returned `HTTP 402 FREE_LIMIT … 1 image every 45 seconds per IP. Retry after 37s`, and my error classifier treated an unknown 402 as fatal, so every later shot fell straight to the placeholder.

The answer was in the error body. I changed four things:

1. Parse `Retry after Ns` into a `RateLimited` error and wait exactly that long.
2. Treat a bare 402/429 as quota exhausted, which trips a per-run circuit breaker so a dead provider is not called once per shot.
3. Pace that provider at one call every 46 s.
4. Mark placeholder outputs as *degraded*, so the next run retries them instead of caching them.

The next run (`20261126T141013Z-37b5b2`) replaced all 10 placeholders with real images (EXPERIMENTS E2). It also showed that pacing alone was not enough: 4 of the 10 calls hit shared-capacity `503`s, and the retry layer absorbed them.

Demoing single-shot regeneration then exposed two cache bugs:

- Forcing one shot also rebuilt the shared character sheet (F4).
- Changing which providers *may* be tried invalidated every cached file (F5).

Both came from putting the wrong things in the cache key. The rule I took from it: **a cache key holds what determines the output, not the configuration around it.**

## 4. Suggested practices, tested honestly

| Practice | What happened | Evidence |
|---|---|---|
| JSON contract between stages | Every stage reads only `storyboard.json`, so `--shots s07 --force` regenerated one shot end to end in 85 s while every other item was a `cache_hit`. The consent gate also lives on the contract: a `real_person` without a consent row stops every stage. | COSTS.md, E2b, `tests/test_pipeline.py::test_consent_gate_blocks_real_person_without_record` |
| Log every call | `runs.jsonl` showed that 82 % of wall time was the image provider's pace, not my code. Memory alone would have blamed ffmpeg. | COSTS.md "Where the time goes" |
| Reference sheet before keyframes | With text-only FLUX the sheet fixed clothing (the netela in 6/6 images) but not age: the character read as young, elderly and middle-aged across shots. A sheet only helps when the model can *take it as input*. | EXPERIMENTS E3 |
| Agent writes stage scripts, I design and review | In review I caught a keyword collision that would have crashed the last-resort fallback, the path that runs least. A test now covers it. | FAILURES F1, `test_run_chain_falls_back_and_logs` |

- **Beat my instinct:** [YOU: e.g. logging every call. My instinct was to print and move on, and the log is what diagnosed the rate limit and the time split.]
- **Did not beat my instinct (or not as suggested):** [YOU: e.g. the reference sheet. With a text-only free model it fixed costume but not identity (E3), so on that tier a fixed verbatim character description did most of the work.]

## 5. Ceiling work

- **A pipeline that runs with no keys and no GPU.** Each stage falls back along a provider chain down to a labelled placeholder, and `runs.jsonl` records which provider made each file. A stranger's clean clone produces a complete film. Tested on Windows 11 without a system ffmpeg (F2).
- **Amharic TTS check:** keyless Edge TTS synthesised Amharic in 6.7 s (E11, run `20261126T150449Z-e6c40e`). [YOU: a fluent listener's verdict, and whether you tested om / ti / so.]

[YOU: what this taught you. One measured insight is worth more than a list.]

## 6. What I would build next

[YOU: e.g. run Wan 2.2 on Kaggle for the motion shots and measure GPU minutes per clip (E6/E7); replace the procedural score with ACE-Step candidates (E10); an Amharic narration rated by an elder against Gemini TTS (E9); a small web form where a relative tells a story and gets a storyboard back.]

## Appendix: numbers

- Full keyless run: `20261126T143512Z-b284f8`. 632 s wall time, 0 GPU minutes, $0 (COSTS.md).
- One-shot regeneration: `20261126T142749Z-c759ad`, 85 s.
- Radio cut: `20261126T160500Z-bd7e19`, music ducked to −13.9 dB under the voice and −8.7 dB in the gaps.
- [YOU: the near-final and final run ids, plus `python -m pipeline.report --run <id>` output.]
