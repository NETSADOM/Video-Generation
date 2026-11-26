# Architecture

```
                    storyboard.json  ──validate──▶  schema/storyboard.schema.json + semantic checks
                          │                          (unique ids, known characters, cues point at real shots, 60–90 s)
     ┌──────────────┬─────┴────────┬───────────────┐
     ▼              ▼              ▼               ▼
 1 keyframes     3 music       4 narration         │
 (+ char sheet)  score.wav     sXX.wav             │
 sXX.png            │          timeline.json       │
     │              │          subtitles.en.srt    │
     ▼              │              │               │
 2 shots            │              │               │
 sXX.mp4            │              │               │
     └──────────────┴──────┬───────┴───────────────┘
                           ▼
                      5 assemble  ──▶ outputs/final/film_16x9.mp4, film_9x16.mp4, subtitles.en.srt
                                      (or animatic_*.mp4 + voice_only.wav with --mode animatic)
```

Upstream of this graph sits **stage 0, `pipeline/script.py`**. It drafts `storyboard.draft.json` from a plain-text story, or writes `storyboard.<lang>.json` with translated narration. It never overwrites `storyboard.json`: a person reviews the draft and copies it over. The model's draft is validated against the same schema, and the exact validator errors are sent back for up to 3 repair rounds. The number of rounds is logged as `params.repair_rounds`.

Every arrow is a file on disk. A stage reads `storyboard.json` plus the files the earlier stages wrote, and writes only its own folder under `outputs/`. No stage imports another stage's state. The one exception is `shots`, which reuses the seed function from `keyframes` so both stages agree on the seed.

## Stage contracts

| Stage | Reads | Writes | Providers, in fallback order |
|---|---|---|---|
| keyframes | `shots[].keyframe_prompt`, `characters`, `style` | `outputs/keyframes/char_<id>.png`, `sXX.png` (1024² master) | `gemini_image` → `hf_flux` → `pollinations` → `placeholder` |
| shots | keyframe PNG, `motion_prompt`, `camera`, `duration` | `outputs/shots/sXX.mp4` (1440², 24 fps, exact duration) | `wan_gradio` → `kenburns` |
| music | `music`, cue shot start times, film length | `outputs/music/score_c1..cN.wav`; `score.wav` = copy of `music.chosen` | `acestep_gradio` → `procedural` |
| narration | `shots[].narration`, `language.narration` | `outputs/narration/sXX.wav`, `timeline.json`, `subtitles.en.srt` | `gemini_tts` → `edge_tts` → `silent` |
| assemble | all of the above | `outputs/final/film_{16x9,9x16}.mp4`, `mix.wav` | local ffmpeg + numpy |

The fallback chain can be set per storyboard (`providers`) or per run with an env var (`PROVIDERS_SHOTS=kenburns`).

## Validation and the consent gate

`load_storyboard` runs before any stage. It applies JSON Schema (draft 2020-12), then checks that JSON Schema can't express: unique shot ids, known characters, cues pointing at real shots, `music.chosen ≤ candidates`, a total length of 60–90 s, and **consent**. A character with `"real_person": true` needs a `consent_id` whose row exists in ETHICS.md and contains no `TODO`. Otherwise nothing is generated, which matches the brief's rule that a real person without a consent record scores zero.

## Cuts

| Mode | Picture | Sound | Purpose |
|---|---|---|---|
| `--mode radio` | black + subtitles | narration + score candidate | Phase 1 user test: does the story land in words alone? |
| `--mode animatic` | keyframe stills | same | style/consistency check before spending GPU on motion |
| `--mode final` (default) | moving shots | same | the film |

All three share the narration timeline, subtitles and mix code, so what was tested is what ships.

## Framing: one square master, two crops

Keyframes are generated **square**, with every prompt telling the model to keep the subject in the middle third. Assembly crops 16:9 (full width, 56 % of the height) and 9:16 (full height, 56 % of the width) from the same 1440² shot. The alternative is generating each shot twice, once per aspect. That doubles the image and video cost and gives two shots that no longer match. The price of the square approach is a 1.33× upscale at export, recorded in EXPERIMENTS.md.

## Caching: re-run only what changed

Every output has a sidecar `<file>.meta.json` holding a **fingerprint**: a hash of exactly the inputs that determine it.

| Output | Fingerprint includes |
|---|---|
| keyframe | full prompt (shot + character text + style), negative, seed, SHA of the character sheet (when a reference-using provider is in the chain) |
| shot | **SHA of the keyframe bytes**, motion prompt, camera, duration, seed |
| score | prompt, structured lyrics, film duration, seed, cue times |
| narration line | text, delivery, language, voice env vars |
| assembled segment | render version, SHA of the source clip, its subtitle cues, timing, fades, export size |

The keyframe hash is part of the shot fingerprint, so editing one keyframe prompt regenerates that keyframe, then its shot, then only that shot's segment in the edit. Everything else is a cache hit and is logged as `status: cache_hit`.

The provider chain is deliberately **not** in the fingerprint. Switching providers for one run should not silently throw away good outputs, so use `--force` to regenerate with a different provider. The provider that made each file is in its meta and in `runs.jsonl`.

Outputs from **degraded** providers (`placeholder`, `silent`) are never treated as final: the next run tries the real providers again. Set `ACCEPT_DEGRADED=1` to keep them.

## Failure handling

```
provider call ─▶ TransientError (timeout, 5xx, busy queue)  ─▶ retry ×3, exponential backoff + jitter
              ─▶ QuotaError (429, quota, billing)             ─▶ no retry, next provider
              ─▶ NotConfigured (no key / endpoint)            ─▶ no retry, next provider
              ─▶ any other exception                          ─▶ traceback printed, next provider
every provider failed                                         ─▶ stage stops with the list of reasons
```

HTTP status codes and Gemini `APIError`s are mapped to these classes in `common.classify_http`. Gradio errors containing "quota" (for example, ZeroGPU quota) become `QuotaError`.

## Logging: `runs.jsonl`

There is one JSON line per provider attempt (success, error or cache hit):

```json
{"ts": "...", "run_id": "20261126T...-ab12cd", "stage": "keyframes", "item": "s03",
 "provider": "pollinations", "model": "pollinations/flux", "params": {"width": 1024, ...},
 "seed": 4129, "latency_s": 14.2, "gpu_seconds": 0, "cost_usd": 0, "status": "ok",
 "output": "outputs/keyframes/s03.png"}
```

`python -m pipeline.report` turns this into the table in COSTS.md.

## Audio

Mixing happens in numpy (`assemble.mix`) rather than through an ffmpeg filter graph, so the ducking logic can be read and tested (`tests/test_pipeline.py::test_ducking_lowers_music_only_under_voice`):

1. Narration lines are placed on the timeline from `timeline.json`. Each line starts 0.35 s after its cut, never overlaps the previous line, and may run up to 1.5 s into the next shot (a J/L cut). Longer overhangs are reported as warnings.
2. The score is multiplied by the **cue envelope**, with 1.5 s ramps between the cue levels in the storyboard.
3. A **duck envelope** comes from the voice: 50 ms RMS, gated, shifted 200 ms *earlier* (lookahead, so the music dips before the first syllable), with a 120 ms attack and 600 ms release, down to `music.duck_db`.
4. The score fades in over 1 s and out over the end card. The mix is then loudness-normalised to −16 LUFS / −1.5 dBTP at mux.

## Subtitles

English cards are split at sentence and then clause boundaries (≤ 84 chars, at most 2 lines), timed in proportion to their length within the line's audio span, written as SRT, and **burned in** as PIL-rendered overlays. That avoids depending on libass, which bundled ffmpeg builds often lack. On 9:16 the cards sit at 74 % of the height, above the area social apps cover with their own UI.

## Borrowed GPUs

`gpu/wan_server.py` and `gpu/acestep_server.py` run in a Colab or Kaggle notebook and expose one Gradio endpoint each, with a fixed contract: `(inputs) -> (file, gpu_seconds)`. The local pipeline never imports torch. If the notebook dies, the endpoint 404s, the provider raises `TransientError`, and after three retries the chain moves on to the local fallback.
