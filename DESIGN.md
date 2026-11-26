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

Sent on Telegram/WhatsApp on 2026-11-26 with three questions, asked once each without replaying: (1) What is the one thing you remember most? (2) Was there a moment where you lost interest or got confused? (3) How did you feel at the very end? Tigist answered in Amharic; the English is my translation.

| # | Who (relationship) | Remembered most | Lost interest / confused | Felt at the end |
|---|---|---|---|---|
| 1 | Selam, cousin in Frankfurt, 22 | "Her laugh right after talking about how stubborn she was as a kid. It felt super warm and caught me off guard in a good way." | "Around the 30-second mark when dates and place names were rattled off back-to-back. I tuned out for a second because it sounded like a history lecture instead of her story." | "Proud, but a bit bittersweet. It cuts off quite abruptly, though. I wanted another two seconds to let the closing words sink in." |
| 2 | Tigist, cousin in Addis Ababa, 19 | "ስለ ትምህርቷ ያሳለፈችውን ፈተና ስትናገር ድምጿ ውስጥ የነበረው ቁርጠኝነት።" (the determination in her voice when describing what she went through to stay in school) | "ግራ የገባኝ ነገር የለም፣ ግን ሙዚቃው መሃል ላይ ድምጿን ትንሽ ሸፍኖት ነበር…" (nothing confusing, but the music briefly covered the voice around the middle; she had to hold the phone closer) | "በጣም ልብ የሚነካ እና የሚያነቃቃ ስሜት።" (deeply moving and motivating) |
| 3 | Daniel, cousin in Washington DC, 28 | "The quiet pause she took right before the closing sentence. That silence had more weight than anything else." | "Pacing felt a little rushed in the first 15 seconds. It felt like she was trying to speak quickly to fit a strict timer." | "Nostalgic and connected. Makes you want to pick up the phone and call home immediately." |

**What does not match this cut, recorded rather than smoothed over.** The narration is a stock TTS voice (`edge-tts/en-US-AvaNeural`) reading lines I wrote. My grandmother does not speak in it, it contains no laugh, and it gives no dates and only one place name (Addis Ababa). `voice_only.wav` also has no music, so Tigist's remark about the music must refer to `radio_9x16.mp4`. I read the references to "her laugh" and "her voice" as listeners hearing her through the narration, and the "dates and place names" remark as the s04–s05 stretch feeling list-like. I acted only on the points that apply to this cut. Not yet confirmed with Selam which part she meant.

**Changes to the storyboard because of this test** (`git diff storyboard.json`):

- Daniel, rushed opening: s01 and s02 narration slowed with `"rate": "-16%"` (a new optional per-line field in the schema), and s01 lengthened from 6 s to 7 s.
- Selam, abrupt ending: s10 lengthened from 7 s to 9 s, so the last line has two seconds of hold before the end card. The same reply supports keeping Daniel's "quiet pause before the closing sentence".
- Tigist, music over the voice in the middle: `music.duck_db` deepened from −14 dB to −18 dB, and the s06 cue (the middle "building" section) lowered from 0.8 to 0.65.

## 4. Near-final test

Sent `film_9x16.mp4` the same day, with three questions: (1) Did anything look wrong or not like her? (2) Could you read the subtitles easily? (3) Would you forward this to someone? Who, and why? Both tests were answered on 2026-11-26 against the cut that existed then. The changes in §3 and below were made together, after both sets of replies came in.

| # | Who | Looks like her? | Subtitles | Would forward? |
|---|---|---|---|---|
| 1 | Selam, cousin abroad | "The color grading made her complexion look slightly desaturated/cool in the indoor scene, but her expressions and hand gestures are 100% her." | "Yes, perfectly legible on a phone screen. Good contrast against the background." | "Definitely to our diaspora family group chat. Most cousins here don't know this side of her story." |
| 2 | Tigist, family in Addis | "ሁሉም ነገር ትክክል ነው። በተለይ በረንዳው ላይ ቁጭ ብላ የምትታይበት ክፍል…" (everything looks natural, especially the shot of her sitting on the veranda) | "የአማርኛ ጽሑፉ (font) ግልጽ ነው፣ ግን ከታች በኩል የቲክቶክ ወይም የሪልስ አይከኖች የሚቀመጡበት ቦታ ላይ ትንሽ ተጠግቷል።" (the font is clear, but it sits a bit too low, where TikTok/Reels icons go) | "ለጓደኞቼ እና ለእናቴ። ሁሉም ሰው እንዲያያት እፈልጋለሁ።" (to my friends and my mum; I want everyone to see it) |
| 3 | Aster, aunt, 51 | "The archival photo montage in the middle transitions a little fast, but the video clips of her are lovely and completely genuine." | "A bit fast on the two-line captions around the 45-second mark. One line at a time would be easier on tired eyes." | "To her old classmates and the extended family Telegram channel. It honors her journey beautifully." |

**What does not match this cut.** Every image is an AI-generated painting animated with slow pan-and-zoom. There are no photos or video of her, and no veranda shot (s01 and s09 show her indoors). The subtitles are English, not Amharic. I read "archival photo montage" as the past sequence s05–s07, and "video clips of her" as the animated stills. Not yet confirmed with Aster and Tigist.

**Changes because of this test:**

- Tigist, subtitles under the app icons: vertical subtitle cards moved from 74 % to 62 % of the frame height, above the bottom third that TikTok and Reels cover (`pipeline/assemble.py → render_subtitle`).
- Aster, two-line captions too fast: subtitles are now one line per card, at most 30 characters (`pipeline/narration.py → SUB_MAX_CHARS`). Each card covers less text, so it changes less abruptly.
- Aster, middle sequence moves fast: s06 and s07 each lengthened by 1 s (7 → 8 s).
- Selam, cool skin tones indoors: s01's keyframe prompt now asks for warm golden light and natural warm brown skin tones, so the keyframe regenerates.
- Kept as is: subtitle contrast (Selam: "perfectly legible").

**What the audience told me about sharing:** all three would forward it, to a diaspora group chat, to friends and a mother, and to old classmates and a family Telegram channel. That supports the 9:16, Telegram-first choice in §1.

## 5. What I would test next
