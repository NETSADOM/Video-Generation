# Ethics, consent and licences

## Consent record

Real people appear in this film as a likeness, a voice or a story. Record consent **before** generating, especially before using a family photo as a `reference_image`.

**The gate is enforced in code.** A character with `"real_person": true` in `storyboard.json` must carry a `consent_id` whose row exists here and contains no `TODO`. Otherwise `load_storyboard` refuses to run any stage (`common.semantic_checks`).

| ID | Person (relationship) | What is used (story / name / photo / likeness / words) | Asked by, how (recorded: voice note, message, signed) | Date | Consent given for | Can withdraw by |
|---|---|---|---|---|---|---|
| C01 | Shewaye, my grandmother (living); consents for herself | her life story as told in storyboard.json (leaving an unsafe home, coming to Addis, her accounting degree), her first name, two AI-generated likenesses (young and today; no photo used), narration written in my voice, not hers | asked by me; she agreed (verbal; a voice note of her consent is to be added and kept privately) | 2026-11-26 | the film, family viewing and a public post with the AI label (confirm with her that the public post is included) | telling me; I remove the post and the repository's outputs |

Rules I follow:
- I don't use the photo or voice of a living person without their explicit yes, and I don't clone anyone's voice. The narration uses stock TTS voices, so nobody is impersonated.
- Generated likenesses are described as **interpretations**, not records. Nothing in the film is presented as archival footage.
- Private family details (illness, disputes, addresses) stay out unless the family asked for them.

## Labelling plan
- **In the film:** the end card (`storyboard.json → end_card.lines`) states which parts are AI-generated. The schema requires an end card.
- **In the post:** the first line says "made with AI" and names the tools.
- **In the files:** Gemini outputs carry Google's SynthID watermark. Other outputs are unwatermarked, which is why the visible end card matters.

## Licences of models, services and outputs

Check each one at submission time, because terms change. The pipeline logs which model made each output in `runs.jsonl`.

| Component | Used for | Licence / terms | Output use |
|---|---|---|---|
| Wan 2.2 TI2V-5B (Wan-AI) | moving shots | Apache-2.0 weights | allowed, incl. commercial; responsibility for content stays with the user |
| ACE-Step 1.5 | score | Apache-2.0 | allowed |
| FLUX.1-schnell (Black Forest Labs) | keyframes via HF / Pollinations | Apache-2.0 | allowed |
| Pollinations.ai | hosted FLUX | service terms at pollinations.ai | check the terms; free tier rate-limited; adds a `pollinations.ai` corner mark (cropped out of the exports, still in the raw PNGs) |
| Gemini API (image, TTS) | keyframes, narration | Gemini API Additional Terms; free tier data may be used to improve Google products | allowed, SynthID-watermarked; **don't send private family photos on the free tier** |
| edge-tts | fallback narration | MIT library over Microsoft's Edge Read Aloud service, which is not an official public API | fine for a personal film, a risk for anything commercial |
| Procedural score (`pipeline/music.py`) | fallback score | my own code, no samples | fully mine |
| ffmpeg (imageio-ffmpeg build) | encoding | LGPL/GPL | tooling only |
| Fonts (Ebrima/Segoe on Windows; Noto if added under `assets/fonts`) | subtitles, end card | system font licence / SIL OFL | embedded as rendered pixels |

## Risks I considered
- **Abuse is part of her story.** She decides how much of it is told. The film says only "not a safe place", never depicts violence (the style and negative prompts exclude it), and names nobody from that household. Before posting publicly, ask her (or the next of kin) specifically about the public post, not just family viewing, because relatives from that household may see it.
- **Her likeness is generated, not photographed.** Two descriptions (young and today) are AI interpretations. Show her the keyframes, and change any she doesn't recognise herself in.
- **Cultural accuracy:** Generated "Ethiopian market" images can fall back on stereotypes. A family member checks every keyframe before motion is generated (see DESIGN.md).
- **Misreading as documentary:** Mitigated by the end card and by narration in the first person ("I remember").
- **Data:** Family photos are only used with local or paid providers that don't train on inputs, or not at all.
