# Experiments

Format: **hypothesis → change → result (with evidence) → decision.** Every result points at `runs.jsonl` (`run_id`), a commit, or a measured number. About ten entries is the target. Entries marked _planned_ are not done yet, so do not fill in a result until you have run them.

---

### E1. Retry budget vs. a rate-limited free image API — done
- **Hypothesis:** The keyless Pollinations endpoint can supply all 11 keyframes in one run.
- **Change:** First full run with no keys (chain `gemini_image → hf_flux → pollinations → placeholder`).
- **Result:** The character sheet succeeded (7.7 s). Every later call returned `HTTP 402 FREE_LIMIT: 1 image every 45 seconds per IP`, and 10 of 11 keyframes fell through to `placeholder`. Evidence: `runs.jsonl`, first run of 2026-11-26.
- **Decision:** Parse `Retry after Ns` into a `RateLimited` error that waits exactly that long, pace Pollinations at one call per 46 s, and treat placeholder outputs as degraded so the next run retries them (see FAILURES.md F3).

### E2. Pacing fixes the rate limit — done
- **Hypothesis:** With 46 s pacing, every keyframe comes from Pollinations, in about 9 min of wall time and with zero 402s.
- **Change:** `POLLINATIONS_MIN_INTERVAL=46`, `RateLimited` honours `Retry after Ns`, and degraded outputs are retried.
- **Result:** Run `20261126T141013Z-37b5b2`: **10/10** previously degraded keyframes replaced by real images, with 0 placeholders. Median 70 s per keyframe, 742 s total. The hypothesis was only partly right. Pacing alone was not enough: the service also returned `503 SERVICE_UNAVAILABLE "Classic API is at its limit … Retry after 10s"` (shared capacity, not my IP) on 4 of 10 shots, plus one `402` when the clock drifted by 1 s. The retry layer absorbed all of them.
- **Decision:** Keep pacing + `RateLimited`. Log retry reasons per call (`retries` field added after this run) so the next report can count them. For the final film, use an HF token or key to cut wall time.

### E2b. The cache does what ARCHITECTURE.md claims — done
- **Hypothesis:** A re-run regenerates only stale or degraded items, and `--shots s07 --force` touches only s07.
- **Result:** Run 2 hit the cache for the character sheet, the score and all 9 narration lines (`status: cache_hit`), and regenerated only the 10 degraded keyframes and their 10 shots. `--shots s07 --force` took **85 s wall time** (43 s of it the Pollinations pace, 5.6 s Ken Burns, about 25 s re-assembling both aspects). It also exposed a bug: the character sheet was force-regenerated as well. Fixed (FAILURES.md F4).

### E3. Character consistency: text-only vs. character-sheet reference — _baseline observed, comparison planned_
- **Baseline observed (FLUX via Pollinations, text-only, run `20261126T141013Z-37b5b2`):** the white netela with a coloured scarf is consistent in 6/6 character images. Apparent **age is not**: the character sheet reads as a young woman, s02 as elderly, and s05/s06 as middle-aged. s10 (the "young person's hands" shot) drifted to a non-Ethiopian-looking subject. The verbatim description fixes clothing but not identity.
- **Hypothesis:** Passing `char_grandmother.png` as a reference (Gemini image) keeps the netela, face and walking stick consistent in ≥ 4 of 5 character shots, against ≤ 2 of 5 with the verbatim description alone (FLUX).
- **Method:** Generate s02/s03/s05/s06/s08 with both chains, with seeds fixed. Count, per shot, whether three traits match the sheet. Note blind judgements from one family member.

### E4. Fixed per-shot seeds vs. one shared seed — _planned_
- **Hypothesis:** One shared seed for all shots makes compositions repetitive; seed + index keeps the style without cloning the layout.

### E5. Square master + crop vs. native 16:9 generation — _planned_
- **Hypothesis:** A square master cropped to both aspects loses less than it saves. Measure: how many shots lose a face or the key object in the 9:16 crop, and the extra cost of generating both aspects.

### E6. Wan 2.2 TI2V-5B at 704² vs. Ken Burns — _planned_
- **Hypothesis:** Wan gives believable motion for hands, walking and mist (s02, s03, s01) but warps faces in close-ups (s06). A mixed edit (Wan where motion matters, Ken Burns on faces) beats either alone in the audience test.
- **Measure:** GPU seconds per clip, failure rate, and the audience preference in DESIGN.md §4.

### E7. Retiming Wan's 5 s clips to 7–8 s shots — _planned_
- **Hypothesis:** `setpts` slow-down up to 1.6× is acceptable for slow scenes. Above that, motion looks underwater, and two generations stitched together would be better.

### E8. Ducking depth — _planned_
- **Hypothesis:** −14 dB keeps Amharic consonants intelligible on a phone speaker, −8 dB does not. Test both with two listeners on a phone; `assemble` logs `music_gain_under_voice_db`.

### E9. Gemini TTS vs. Edge TTS for Amharic — _planned_
- **Hypothesis:** Gemini TTS follows `delivery` direction ("slower on the proverb") and Edge does not, but Edge pronounces names and places more reliably. Ask a fluent elder to rate both on 3 lines.

### E10. ACE-Step score vs. procedural tizita score — _planned_
- **Hypothesis:** ACE-Step sounds richer but may drift off the tizita mode or add unwanted vocals. Measure: listener preference, and whether `[instrumental]` is respected.

### E11. Which free voices speak Amharic? — _first data point done_
- **Hypothesis:** Keyless Edge TTS has a usable Amharic voice, so narration does not depend on a Gemini key.
- **Result:** `python -m pipeline.smoke`, run `20261126T150449Z-e6c40e`: `edge-tts/am-ET-MekdesNeural` synthesised "ሰላም፣ ይህ ሙከራ ነው።" in 6.7 s (English: 4.0 s). **Not yet judged by a fluent listener.** Next: rate both Edge voices against Gemini TTS on 3 real narration lines (see E9). Extend to om-ET / ti-ET / so-SO for the ceiling work and record which ones fail and how.

### E12. Score candidates — _generated, choice pending_
- **Change:** `music.candidates = 3` → `score_c1..c3.wav` (seeds 4127–4129). Currently procedural; switch to ACE-Step once `ACESTEP_ENDPOINT` is up.
- **To record:** which one I chose (`music.chosen`), why (`music.chosen_reason`), and whether listeners agreed.
