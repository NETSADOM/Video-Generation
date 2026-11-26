# Failure journal

What broke, what I tried, what fixed it, newest first. Each entry points at evidence (`runs.jsonl` run id, commit, error text).

---

### F5. Overriding the provider chain invalidated the whole cache (2026-11-26)
- **Symptom:** `PROVIDERS_KEYFRAMES=pollinations python -m pipeline.run --stages keyframes`, meant as a no-op cache check, started regenerating every keyframe.
- **Root cause:** The provider *chain* was part of every fingerprint, so changing which providers *may* be tried looked like changing the inputs.
- **Fix:** The chain was removed from all fingerprints. The provider that actually made a file is still in its `.meta.json` and in `runs.jsonl`, and `--force` is the explicit way to regenerate with another provider. Documented in ARCHITECTURE.md, Caching.
- **Lesson:** A cache key should hold what determines the output, not the configuration around it.

### F4. Forcing one shot also regenerated the shared character sheet (2026-11-26)
- **Symptom:** `--shots s07 --force` (the walkthrough demo) also re-ran `char_grandmother`. Run `20261126T142749Z-c759ad`.
- **Root cause:** `--force` was passed straight to the character-sheet step. Separately, the keyframe fingerprint held the sheet's *filename*, not its bytes, so a new sheet would not have invalidated keyframes that used it as a reference.
- **Fix:** The sheet is forced only when no shot filter is given. Keyframe fingerprints include the sheet's SHA when a reference-consuming provider (`gemini_image`) is in the chain.

### F3b. Pollinations watermark despite `nologo=true` (2026-11-26)
- **Observed:** Every keyframe has a small `pollinations.ai` mark in the bottom-right corner.
- **Effect:** Both exports crop the square master centrally (16:9 keeps the middle 56 % of the height, 9:16 the middle 56 % of the width), so the mark is cropped out of the film. It remains in the keyframe PNGs, which I disclose in ETHICS.md.

### F3. Keyless image API stopped after one image (2026-11-26)
- **Symptom:** The first full run produced 1 real keyframe and 10 placeholders. Error: `HTTP 402 FREE_LIMIT … 1 image every 45 seconds per IP. Retry after 37s`. Run `20261126T140441Z-b6f416`.
- **Root cause:** Pollinations now rate-limits anonymous use. My error classifier treated an unknown 402 as a fatal error, so the pipeline fell through to the placeholder at once.
- **Fix:**
  1. `classify_http` parses `Retry after Ns` into a `RateLimited` error, and `with_retries` sleeps exactly that long.
  2. A pure 402/429 with no hint is a `QuotaError`, which trips a per-run circuit breaker (`EXHAUSTED`), so a dead provider is not called once per shot.
  3. Pollinations calls are paced at 46 s (`POLLINATIONS_MIN_INTERVAL`).
  4. Placeholder outputs are marked *degraded* and retried on the next run.
- **Lesson:** A free tier's limits are part of its API. Read the error body, because it often says exactly what to do.

### F2. No ffmpeg on the machine (2026-11-26)
- **Symptom:** `which ffmpeg` found nothing on Windows 11, and there was no admin-free installer to hand.
- **Fix:** `imageio-ffmpeg` ships a static ffmpeg binary as a pip dependency, and `common.ffmpeg_exe()` prefers the system ffmpeg, falling back to that one. That build has no `ffprobe`, so durations are parsed from `ffmpeg -i` stderr (`media_duration`). It may lack libass, so subtitles are rendered with PIL and overlaid instead of using the `subtitles=` filter.
- **Lesson:** Make the pipeline's own dependencies pip-installable, so a stranger can still run one command.

### F1. A keyword collision in the provider-call path (2026-11-26, caught before the first run)
- **Symptom:** On review, `run_chain(item=...)` consumed the `item` argument the placeholder provider needed for its label. The fallback-of-last-resort would have crashed with `TypeError` exactly when everything else had failed.
- **Fix:** Providers receive `label=` instead. The `test_run_chain_falls_back_and_logs` test now exercises the fallback path.
- **Lesson:** The last-resort fallback is the path that runs least, so it needs a test.

---

## Tool landscape changes noticed (the brief asked for these)
- _(e.g. "Gemini TTS model id in the brief → actual id in AI Studio today was …; set GEMINI_TTS_MODEL")_
- _(e.g. "ACE-Step 1.5 Python entry point differs from v1; adapted gpu/acestep_server.py::_ace_generate as follows …")_
- Pollinations anonymous image generation: 1 image / 45 s / IP, plus shared-capacity `503 Classic API is at its limit`. Paid keys at enter.pollinations.ai (observed 2026-11-26).

## Template
```
### Fn. <title> (date)
- Symptom (with error text / run id):
- What I tried (and why it did not work):
- Fix:
- Lesson:
```
