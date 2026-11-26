# Costs and latency

All numbers come from `runs.jsonl` via `python -m pipeline.report --run <id>`. Machine: Windows 11 laptop, CPU only, home connection in Ethiopia. Rows marked _not yet measured_ need a run with that provider enabled.

## Measured: full keyless run, 75 s film (run `20261126T143512Z-b284f8`, 2026-11-26)

| Stage | Provider that produced output | Calls | Median latency | Total | GPU min | Cash cost |
|---|---|---:|---:|---:|---:|---:|
| keyframes (11 incl. char sheet) | Pollinations FLUX (keyless) | 11 | 46.1 s | 518 s | 0 | $0 |
| shots (10) | Ken Burns, local ffmpeg | 10 | 6.2 s | 64 s | 0 | $0 |
| music | procedural numpy | 1 | 4.2 s | 4 s | 0 | $0 |
| narration (9 lines) | Edge TTS | 9 | 3.1 s | 29 s | 0 | $0 |
| assemble (both aspects) | ffmpeg + numpy | 1 | 16 s* | 16 s | 0 | $0 |
| **whole pipeline** | | | | **632 s wall** | **0** | **$0** |

\* Every segment was a cache hit. A cold assembly of both aspects measured **150–169 s** (runs `…141013Z-37b5b2`, `…140441Z-b6f416`).

**Where the time goes:** 82 % of wall time is the anonymous Pollinations pace (1 image / 45 s / IP). The pipeline's own CPU work (shots + music + assembly) is under 4 minutes from cold.

**Regenerating one shot** (`--shots s07 --force`, run `…142749Z-c759ad`): **85 s** wall time.

## Reliability, same day

| Run | Keyframe errors absorbed by retries | Placeholders left |
|---|---|---:|
| `…140441Z-b6f416` (no pacing, 402 treated as fatal) | 0 (10 × 402 fell through) | 10 / 11 |
| `…141013Z-37b5b2` (pacing + `Retry after`) | 4 × 503 shared-capacity, 1 × 402 | 0 / 10 |
| `…143512Z-b284f8` (clean) | 0 | 0 / 11 |

## List-price equivalents (the same film on paid or borrowed providers)

| Stage | Provider | Unit price used | Units for this film | Equivalent |
|---|---|---|---:|---:|
| keyframes | Gemini 2.5 Flash Image | $0.039 / image (`keyframes.PRICE`; verify on the pricing page) | 11 | $0.43 |
| shots | Wan 2.2 TI2V-5B on a T4 | $0.35 / GPU-hour (`GPU_PRICE_PER_HOUR`) | _not yet measured_: logged as `gpu_seconds` per clip | _measure_ |
| music | ACE-Step 1.5 on a T4 | same | _not yet measured_ | _measure_ |
| narration | Gemini Flash TTS | free tier; check the paid per-token price | ~900 chars | ~$0 |
| assemble | local CPU | n/a | | $0 |

Once Wan and ACE-Step have run, fill the GPU rows from `python -m pipeline.report`. The `GPU min` and `cost USD` columns are computed from the `gpu_seconds` each server returns.

## Free-tier access as found (fill in from `make smoke` when each key is added)

| Service | Advertised in the brief | What I found | Date / run |
|---|---|---|---|
| Pollinations (keyless) | n/a (my fallback) | 1 image / 45 s / IP; shared-capacity 503s with `Retry after 10s` | 2026-11-26, `…141013Z-37b5b2` |
| Edge TTS (keyless) | n/a (my fallback) | Amharic voice works, 6.7 s for one sentence | 2026-11-26, `…150449Z-e6c40e` |
| Cloudflare Workers AI FLUX | roughly 50–170 images/day | _not yet measured_ | |
| Gemini Flash TTS / text | free tier | _not yet measured_ | |
| Kaggle T4 ×2 | about 30 GPU h/week | _not yet measured: minutes per 5 s Wan clip at 480 and 704_ | |

## Storage
`outputs/` after a full run is about 155 MB (two 18 MB films, a 14 MB mix, 10 shots at 1440²). Per-segment work folders are git-ignored.
