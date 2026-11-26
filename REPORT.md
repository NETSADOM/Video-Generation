# Report: She Made Her Own Way

**Netsanet** · Repository: https://github.com/NETSADOM/Video-Generation · one command: `make film` (or `python -m pipeline.run`)

## 1. What I set out to make, and for whom

*She Made Her Own Way* is an 81-second film about my grandmother, Shewaye. She left a home that was not safe, came to Addis Ababa alone, studied accounting and graduated. Everything she has, she built.

- **Audience:** my family, especially the younger women and the cousins abroad who know her as a strong grandmother but not the story of how she became one. They watch on a phone, forwarded on Telegram or WhatsApp, so 9:16 is the primary export and the subtitles are burned in.
- **Intent:** at the end they feel proud of her, and sure that her strength is something they inherited: you can leave what harms you and build your own life.
- **A constraint I set before generating:** the film is about what she built, not about the person who harmed her. The hardship appears only as the reason she left (s02: a closed door, "not a safe place"), and violence is excluded in both the style text and the negative prompt (`storyboard.json → style`).

I chose this story because it is the one the family repeats least. Everyone sees the result, a grandmother with her own home and an accounting degree, but the courage that started it is rarely told. My grandmother agreed to the film verbally (ETHICS.md, consent row C01). Because her story includes an unsafe home, a public post needs its own yes, separate from family viewing (ETHICS.md, Risks). Her characters are marked `real_person: true` in the storyboard, and the pipeline refuses to run without that consent row.

## 2. What I learned from my audience

Both tests were sent on Telegram/WhatsApp on 2026-11-26, with three questions each. The full quotes are in DESIGN.md §3–4.

| Test | Who | What they said (short) | What I changed |
|---|---|---|---|
| Radio cut | Selam, cousin in Frankfurt, 22 | The ending "cuts off quite abruptly… I wanted another two seconds" | s10 lengthened from 7 s to 9 s |
| Radio cut | Tigist, cousin in Addis, 19 | The music "briefly covered the voice around the middle" | Ducking deepened from −14 to −18 dB, and the s06 cue lowered from 0.8 to 0.65 |
| Radio cut | Daniel, cousin in DC, 28 | "Pacing felt a little rushed in the first 15 seconds" | A new optional per-line `rate` field in the schema; s01 and s02 slowed to −16 %, and s01 lengthened by 1 s |
| Near-final | Selam | Her complexion looked "slightly desaturated/cool in the indoor scene" | s01 prompt now asks for warm light and warm brown skin tones |
| Near-final | Tigist | The subtitles sit too low, "where TikTok/Reels icons might cover it" | Vertical subtitle cards moved from 74 % to 62 % of the frame height |
| Near-final | Aster, aunt, 51 | "Two-line captions… too fast. One line at a time would be easier" | Subtitles are now one line per card, at most 30 characters; s06/s07 lengthened by 1 s |

All three near-final viewers said they would forward it: to a diaspora group chat, to friends and a mother, and to old classmates and a family Telegram channel. That confirmed the Telegram-first, 9:16-first choice.

**The feedback that surprised me:** several listeners described things the film does not contain. They mentioned "her laugh", "the determination in her voice", "video clips of her" and a veranda shot. The narration is a stock TTS voice reading lines I wrote, and every image is an AI painting. My family heard and saw *her* in it anyway, because they filled the gaps with their own memories of her. That told me the film works as a prompt for memory more than as a record. It also told me to write down exactly what each viewer was reacting to, which is why DESIGN.md records these mismatches instead of smoothing them over.

## 3. The hardest problem, and how I solved it

**Free providers fail in ways their documentation does not mention, and my pipeline had to survive that without losing finished work.** The first full run with no keys produced 1 real keyframe and 10 placeholders (FAILURES F3, run `20261126T140441Z-b6f416`). The keyless image service returned `HTTP 402 FREE_LIMIT … 1 image every 45 seconds per IP. Retry after 37s`, and my error classifier treated an unknown 402 as fatal, so every later shot fell straight to the placeholder.

The answer was in the error body. I changed four things:

1. Parse `Retry after Ns` into a `RateLimited` error and wait exactly that long.
2. Treat a bare 402/429 as quota exhausted, which trips a per-run circuit breaker so a dead provider is not called once per shot.
3. Pace that provider at one call every 46 s.
4. Mark placeholder outputs as *degraded*, so the next run retries them instead of caching them.

The next run (`20261126T141013Z-37b5b2`) replaced all 10 placeholders with real images (EXPERIMENTS E2). Pacing alone was not enough: 4 of the 10 calls hit shared-capacity `503`s, and the retry layer absorbed them. The final run of the real story (`20261126T185423Z-d13ba4`) produced 12 of 12 real images through the same throttling.

Demoing single-shot regeneration then exposed two cache bugs:

- Forcing one shot also rebuilt the shared character sheet (F4).
- Changing which providers *may* be tried invalidated every cached file (F5).

Both came from putting the wrong things in the cache key. The rule I took from it: **a cache key holds what determines the output, not the configuration around it.**

## 4. Suggested practices, tested honestly

| Practice | What happened | Evidence |
|---|---|---|
| JSON contract between stages | Every stage reads only `storyboard.json`, so `--shots s07 --force` regenerated one shot end to end in 85 s while every other item was a `cache_hit`. Applying six pieces of audience feedback meant editing one file. In that run only the 2 changed narration lines were re-voiced, and the other 8 were cache hits (the keyframes were new because it was the first full render of the real story). | COSTS.md, E2b, run `20261126T185423Z-d13ba4` |
| Log every call | `runs.jsonl` showed that 82 % of wall time was the image provider's pace, not my code. | COSTS.md "Where the time goes" |
| Reference sheet before keyframes | With text-only FLUX the sheet fixed clothing (the netela in 6/6 images) but not identity. In the final run, s01 and s09 show an older woman who does not look like the sheet. | EXPERIMENTS E3 |
| Agent writes stage scripts, I design and review | In review I caught a keyword collision that would have crashed the last-resort fallback, the path that runs least. A test now covers it. | FAILURES F1, `test_run_chain_falls_back_and_logs` |

- **Beat my instinct: logging every call.** My instinct was to print progress and move on. The log is what diagnosed the rate limit (the `Retry after` text was there in the first failing run), and it showed that the provider's pace, not my ffmpeg code, took most of the time. Without it, I would have optimised the wrong stage.
- **Did not beat my instinct: the reference sheet.** On the free, text-only image tier, the model never receives the sheet, so it cannot be conditioned on it. It fixed costume through the shared description, but identity still drifted (E3; s01 and s09 in the final cut). My instinct, a fixed, verbatim character description in every prompt, did most of the work. The sheet only pays off with a model that takes a reference image as input, such as Gemini image or FLUX.2 with references, which I could not use without billing.

## 5. Ceiling work

- **A pipeline that runs with no keys and no GPU.** Each stage falls back along a provider chain down to a labelled placeholder, and `runs.jsonl` records which provider made each file. A stranger's clean clone produces a complete film. Tested on Windows 11 without a system ffmpeg (F2).
- **Audience-driven schema change.** Daniel's "rushed opening" could not be fixed with one global voice setting without slowing the whole film, so I added an optional per-line `rate` to the storyboard contract. It joins the cache key only when set, so the eight unchanged lines kept their cached audio.
- **Amharic TTS check:** keyless Edge TTS synthesised Amharic in 6.7 s (E11, run `20261126T150449Z-e6c40e`). It has not yet been rated by a fluent listener, and Afaan Oromo, Tigrinya and Somali are not tested yet.

What it taught me: on free tiers, reliability is the main design problem. Generating one good image is easy; generating twelve in a row through rate limits, outages and missing keys, without throwing away finished work, is where most of my effort went.

## 6. What I would build next

1. Run Wan 2.2 on Kaggle for the motion shots (s01–s04) and measure GPU minutes per clip (E6/E7).
2. Fix identity drift with a reference-conditioned image model, and measure consistency against E3's baseline.
3. Replace the procedural score with three ACE-Step candidates, and choose with listeners (E10).
4. Make an Amharic narration, rated by an elder against Gemini TTS (E9).
5. Build a small web form where a relative tells a story and gets a storyboard back.

## Appendix: numbers

Final film: run `20261126T185423Z-d13ba4`, 81 s, both aspects, 1,084 s wall time, 0 GPU minutes, $0.

| Stage | Provider | Calls | Median latency | Total |
|---|---|---:|---:|---:|
| keyframes (12, including 2 character sheets) | Pollinations FLUX (keyless) | 12 | 48.6 s | 743.5 s |
| shots (10) | Ken Burns, local ffmpeg | 10 | 5.6 s | 59.2 s |
| music (3 candidates) | procedural numpy | 3 | 3.5 s | 10.6 s |
| narration | Edge TTS: 2 regenerated, 8 cache hits | 2 | 4.2 s | 8.4 s |
| assemble (both aspects) | ffmpeg + numpy | 1 | 261.6 s | 261.6 s |

Other runs: full keyless run `20261126T143512Z-b284f8` (632 s); one-shot regeneration `20261126T142749Z-c759ad` (85 s); radio cut `20261126T160500Z-bd7e19` (music ducked to −13.9 dB under the voice and −8.7 dB in the gaps).
