# Heritage Short: a storyboard-to-film studio in code

This repository turns one file, [`storyboard.json`](storyboard.json), into a 60–90 second short film. The film has narration in the family's language, English subtitles, an original score ducked under the voice, and a visible "made with AI" end card. It is exported in **9:16** and **16:9**.

```bash
pip install -r requirements.txt
cp .env.example .env      # optional: add keys/endpoints; every one is optional
make film                 # or: python -m pipeline.run
# -> outputs/final/film_9x16.mp4, film_16x9.mp4, subtitles.en.srt
```

The pipeline runs from a clean clone with **no keys and no GPU**. Each stage falls back to a free or local provider, and `runs.jsonl` records which provider made every output. Tested on Windows 11 with Python 3.12. ffmpeg comes from pip (`imageio-ffmpeg`) if none is installed.

## Stages

| # | Stage | Script | Preferred provider | Free/local fallback |
|---|---|---|---|---|
| 0 | Script: draft storyboard, translate narration | [`pipeline/script.py`](pipeline/script.py) | Gemini Flash (JSON mode, schema-checked, auto-repair) | n/a (human writes the JSON) |
| 1 | Keyframes + character sheet | [`pipeline/keyframes.py`](pipeline/keyframes.py) | Gemini image (reference-conditioned) · Cloudflare Workers AI FLUX · HF FLUX.1-schnell | Pollinations (keyless, paced) → labelled placeholder |
| 2 | Moving shots | [`pipeline/shots.py`](pipeline/shots.py) | Wan 2.2 TI2V-5B on Kaggle/Colab ([`gpu/`](gpu/README.md)) | ffmpeg camera move (push/pull/pan/tilt) |
| 3 | Music, N candidates | [`pipeline/music.py`](pipeline/music.py) | ACE-Step 1.5 on Kaggle/Colab | seeded tizita-scale synthesis in numpy |
| 4 | Narration + subtitles | [`pipeline/narration.py`](pipeline/narration.py) | Gemini Flash TTS (Amharic, 130+ languages) | Edge neural TTS (`am-ET-MekdesNeural`) → silence |
| 5 | Assembly | [`pipeline/assemble.py`](pipeline/assemble.py) | numpy mix (cue levels + ducking), burned subtitles, end card, −16 LUFS, both aspects | n/a |

How the stages connect, what is cached and how failures are handled: [ARCHITECTURE.md](ARCHITECTURE.md).

## Commands

| Make target | Equivalent | What it does |
|---|---|---|
| `make smoke` | `python -m pipeline.smoke [--gpu]` | Calls every provider once and logs latency. Run this first each day. |
| `make validate` | `python -m pipeline.run --validate` | Checks the schema, semantics and the **consent gate**. |
| `make radio` | `python -m pipeline.run --mode radio` | Phase 1 radio cut: voice + placeholder score + subtitles on black. |
| `make animatic` | `python -m pipeline.run --mode animatic` | The same over keyframe stills. |
| `make film` | `python -m pipeline.run` | The whole film, regenerating only what changed. |
| `make shot SHOT=s07` | `python -m pipeline.run --shots s07 --force` | Regenerates one shot end to end (the walkthrough demo). |
| `make report` | `python -m pipeline.report [--run ID]` | Latency, GPU minutes and cost per stage from `runs.jsonl`. |
| `make test` | `python -m pytest -q` | Contract and logic tests; no network needed. |

Script helpers:

```bash
python -m pipeline.script draft --story story.md --language am-ET   # -> storyboard.draft.json (review it first)
python -m pipeline.script translate --to am-ET                      # -> storyboard.am-ET.json + translator notes
```

**Live regeneration demo:** edit one `narration.text` or `keyframe_prompt` in `storyboard.json`, then run `make film`. Only that shot's model call appears in `runs.jsonl`; every other item is logged as `cache_hit`.

## Keys and endpoints (all optional)

| Variable | Get it from | Enables |
|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio (free, Ethiopia supported) | TTS, script drafting and translation; images only with billing |
| `GEMINI_TEXT_MODEL`, `GEMINI_TTS_MODEL` | AI Studio model list | current model ids; Google renames them often |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | Cloudflare dashboard → Workers AI | FLUX keyframes on the daily free allowance |
| `HF_TOKEN` | huggingface.co settings | FLUX.1-schnell via HF Inference |
| `WAN_ENDPOINT`, `ACESTEP_ENDPOINT` | `gpu/*_server.py` on Kaggle/Colab ([guide](gpu/README.md)) | real motion and generated score |

`.env` is git-ignored. No secret is read from anywhere else.

## Documents

- [DESIGN.md](DESIGN.md): audience, intent, both user tests
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [EXPERIMENTS.md](EXPERIMENTS.md)
- [FAILURES.md](FAILURES.md)
- [COSTS.md](COSTS.md)
- [ETHICS.md](ETHICS.md): consent, licences, labelling
- [REPORT.md](REPORT.md): source for the submitted report

> **Status:** `storyboard.json` holds the real story, *She Made Her Own Way* (10 shots, 76 s), narrated in English (`en-US`) with English subtitles. Both characters are marked `"real_person": true` and point at consent row C01 in ETHICS.md, which the validator enforces. The earlier sample story (a grandmother's walk to the market in Dessie) is kept in [`examples/market_example.storyboard.json`](examples/market_example.storyboard.json). The current film was made by the keyless chain (Pollinations FLUX keyframes, Ken Burns motion, procedural score, Edge TTS); COSTS.md has the measured run.
