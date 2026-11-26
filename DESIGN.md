# Design

> Fill this in **before** the final generation run. The evidence that counts is what real people said and what you changed because of it. Do not invent test results; an honest "only two people replied" is fine.

## 1. Who is it for, and what should they feel?

Story: *She Made Her Own Way*. My grandmother left a home that was not safe, came to Addis Ababa alone, studied, and graduated with a degree in accounting. Everything she has, she built.

- **Audience:** My family, especially the younger women and cousins abroad who know her as a strong grandmother but not the story of how she became one.
- **At the end they should feel / understand:** Proud of her and sure that her strength is something they inherited: you can leave what harms you and build your own life.
- **Where they will watch it:** forwarded on Telegram/WhatsApp and watched on a phone, so 9:16 first, subtitles burned in, −16 LUFS. _(confirm)_
- **What it must not be:** a story about her abuser, or a film that shows violence. The hardship appears only as the reason she left. The film is about what she built. Not a eulogy either. _(edit if she has passed away)_

## 2. Why each shot exists

The reason for every shot lives in `storyboard.json → shots[].purpose` and is validated as required. Summary of the arc:

| Shot | Purpose |
|---|---|
| s01 | Hook: open on the woman everyone knows today, before we learn where her strength began |
| s02 | Name the danger without showing violence: a closed door and a young woman turned away from it |
| s03 | The decision: the turning point of her life happens in one small private act |
| s04 | The escape: alone and small in a big landscape, to show the courage it took |
| s05 | Arrival: the city is both frightening and full of possibility |
| s06 | The long work: learning as daily discipline, not a montage of luck |
| s07 | She belongs: the outsider is now a student among students |
| s08 | The payoff: graduation, the emotional peak of the film |
| s09 | The life she built: return to the present to show what the courage made |
| s10 | Hand the inheritance to the viewer: her story becomes their courage |

## 3. First user test: the radio cut

`make radio` (`python -m pipeline.run --mode radio`) writes `outputs/final/radio_9x16.mp4`: narration + a placeholder score + English subtitles on black. It also writes `voice_only.wav`, which is easy to send on Telegram/WhatsApp. Show it to at least 3 people from the audience in §1, in person or on Slack.

| # | Who (relationship, not full name) | Date | Format | What they said (quote) | What I changed |
|---|---|---|---|---|---|
| 1 | | | voice_only.wav | | |
| 2 | | | | | |
| 3 | | | | | |

Questions I asked: _(e.g. "What do you remember after one listen?", "Where did you stop paying attention?", "Is the proverb clear?")_

**Changes to the storyboard because of this test** (link the commit):

- …

## 4. Near-final test

Same audience, near-final `film_9x16.mp4`.

| # | Who | Date | What they said | What I changed |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |

## 5. What I would test next
