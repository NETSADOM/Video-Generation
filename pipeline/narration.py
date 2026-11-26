"""Stage 4 - narration: shot narration text -> outputs/narration/<shot>.wav,
timeline.json (when each line plays) and subtitles.srt (English).

Providers:
  gemini_tts  Gemini Flash TTS (free tier, 130+ languages incl. Amharic). Set GEMINI_API_KEY;
              override the model id with GEMINI_TTS_MODEL when Google renames it.
  edge_tts    Microsoft Edge neural voices, keyless (am-ET-MekdesNeural / am-ET-AmehaNeural).
  silent      Silence of the estimated reading length, so the edit can still be checked. Degraded.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import wave
from pathlib import Path

from .common import (
    OUT, SR, NotConfigured, Result, TransientError, classify_http, ffmpeg, fingerprint, load_storyboard,
    media_duration, providers_for, run_chain, say, select_shots, shot_starts, stage_cli,
)

DIR = OUT / "narration"
LEAD_IN = 0.35     # seconds after the cut before the voice starts
GAP = 0.25         # minimum breath between two lines
MAX_OVERHANG = 1.5  # a line may run into the next shot by this much (a J/L cut), not more

EDGE_VOICES = {"am": "am-ET-MekdesNeural", "en": "en-US-AvaNeural", "so": "so-SO-UbaxNeural", "sw": "sw-KE-ZuriNeural",
               "fr": "fr-FR-DeniseNeural", "ar": "ar-EG-SalmaNeural"}


def to_wav48(src: Path, out: Path) -> None:
    ffmpeg("-i", str(src), "-ar", str(SR), "-ac", "1", str(out))


# ---------------------------------------------------------------------- providers
def gemini_tts(*, out: Path, text: str, delivery: str, lang: str, **_) -> Result:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise NotConfigured("GEMINI_API_KEY not set")
    from google import genai
    from google.genai import errors, types

    model = os.environ.get("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts")
    voice = os.environ.get("GEMINI_TTS_VOICE", "Kore")
    prompt = f"Read this {lang} text aloud{', ' + delivery if delivery else ''}. Do not translate it:\n{text}"
    try:
        resp = genai.Client(api_key=key).models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))),
        )
    except errors.APIError as e:
        raise classify_http(e.code or 500, str(e)) from e
    pcm = resp.candidates[0].content.parts[0].inline_data.data  # s16le mono 24 kHz
    raw = out.with_suffix(".24k.wav")
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000), w.writeframes(pcm)
    to_wav48(raw, out)
    raw.unlink()
    return Result("gemini_tts", model, {"voice": voice, "lang": lang, "delivery": delivery, "chars": len(text)})


def edge_tts(*, out: Path, text: str, lang: str, rate: str = "", **_) -> Result:
    try:
        import edge_tts as et
    except ImportError as e:
        raise NotConfigured("pip install edge-tts") from e
    voice = os.environ.get("EDGE_VOICE") or EDGE_VOICES.get(lang.split("-")[0])
    if not voice:
        raise NotConfigured(f"no Edge voice mapped for {lang}; set EDGE_VOICE")
    rate = rate or os.environ.get("EDGE_RATE", "-8%")  # per-line narration.rate wins over the global default
    mp3 = out.with_suffix(".mp3")
    try:
        asyncio.run(et.Communicate(text, voice, rate=rate).save(str(mp3)))
    except Exception as e:  # network / service errors
        raise TransientError(str(e)) from e
    to_wav48(mp3, out)
    mp3.unlink()
    return Result("edge_tts", f"edge-tts/{voice}", {"voice": voice, "rate": rate, "lang": lang, "chars": len(text)})


def silent(*, out: Path, text: str, **_) -> Result:
    seconds = max(1.0, len(text.split()) / 2.3)
    ffmpeg("-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=mono", "-t", f"{seconds:.2f}", str(out))
    return Result("silent", "anullsrc", {"estimated_seconds": round(seconds, 2)})


REGISTRY = {"gemini_tts": gemini_tts, "edge_tts": edge_tts, "silent": silent}
DEFAULT_CHAIN = ["gemini_tts", "edge_tts", "silent"]


# ----------------------------------------------------------------- timeline + subs
def build_timeline(sb: dict, durations: dict[str, float]) -> tuple[list[dict], list[str]]:
    """Place each line: LEAD_IN after its cut, never overlapping the previous line."""
    starts = shot_starts(sb)
    lines, warnings, prev_end = [], [], 0.0
    for s in sb["shots"]:
        if s["id"] not in durations:
            continue
        start = max(starts[s["id"]] + LEAD_IN, prev_end + GAP)
        end = start + durations[s["id"]]
        shot_end = starts[s["id"]] + s["duration"]
        if end > shot_end + MAX_OVERHANG:
            warnings.append(f"{s['id']}: narration ends {end - shot_end:.1f}s after its shot; lengthen the shot or trim the line")
        lines.append({"shot": s["id"], "start": round(start, 3), "end": round(end, 3), "subtitle_en": s["narration"]["subtitle_en"]})
        prev_end = end
    return lines, warnings


SUB_MAX_CHARS = 30  # one line per card on a 9:16 phone (radio/near-final feedback: two-line cards were too fast)


def split_subtitle(text: str, max_chars: int = SUB_MAX_CHARS) -> list[str]:
    """Break at sentence then clause boundaries so each card is a single line of <= max_chars."""
    parts = re.split(r"(?<=[.!?:;])\s+", text.strip())
    chunks: list[str] = []
    for p in parts:
        while len(p) > max_chars:
            cut = p.rfind(", ", 0, max_chars)
            cut = cut + 1 if cut > 20 else p.rfind(" ", 0, max_chars)
            chunks.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            chunks.append(p)
    merged: list[str] = []
    for c in chunks:  # re-join very short fragments
        if merged and len(merged[-1]) + len(c) + 1 <= max_chars and len(c) < max_chars // 3:
            merged[-1] += " " + c
        else:
            merged.append(c)
    return merged


def subtitle_cues(lines: list[dict]) -> list[dict]:
    cues = []
    for ln in lines:
        chunks = split_subtitle(ln["subtitle_en"])
        total = sum(len(c) for c in chunks) or 1
        t = ln["start"]
        span = ln["end"] - ln["start"]
        for c in chunks:
            d = span * len(c) / total
            cues.append({"start": round(t, 3), "end": round(t + d, 3), "text": c})
            t += d
    return cues


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(cues: list[dict], path: Path) -> None:
    body = "\n".join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n" for i, c in enumerate(cues, 1))
    path.write_text(body, encoding="utf-8")


def run(sb: dict, only=None, force: bool = False) -> None:
    say("[narration]")
    chain = providers_for(sb, "narration", DEFAULT_CHAIN)
    lang = sb["language"]["narration"]
    voice_env = [os.environ.get(k, "") for k in ("GEMINI_TTS_MODEL", "GEMINI_TTS_VOICE", "EDGE_VOICE", "EDGE_RATE")]
    for s in select_shots(sb, only):
        n = s["narration"]
        out = DIR / f"{s['id']}.wav"
        if not n["text"].strip():
            for stale in (out, out.with_suffix(".wav.meta.json")):
                stale.unlink(missing_ok=True)
            continue
        # rate joins the key only when set, so lines without one keep their cached audio
        fp = fingerprint("narration", n["text"], n.get("delivery", ""), lang, voice_env, *([n["rate"]] if n.get("rate") else []))
        run_chain(stage="narration", item=s["id"], chain=chain, registry=REGISTRY, out=out, fp=fp, force=force,
                  text=n["text"], delivery=n.get("delivery", ""), lang=lang, rate=n.get("rate", ""))

    # Timeline + subtitles are always rebuilt from whatever audio exists (cheap, no model call).
    durations = {s["id"]: media_duration(DIR / f"{s['id']}.wav") for s in sb["shots"]
                 if s["narration"]["text"].strip() and (DIR / f"{s['id']}.wav").exists()}
    lines, warnings = build_timeline(sb, durations)
    cues = subtitle_cues(lines)
    (DIR / "timeline.json").write_text(json.dumps({"lines": lines, "subtitles": cues, "warnings": warnings}, indent=2, ensure_ascii=False), encoding="utf-8")
    write_srt(cues, DIR / "subtitles.en.srt")
    for w in warnings:
        say(f"  WARNING {w}")
    say(f"  timeline: {len(lines)} lines, {len(cues)} subtitle cards")


if __name__ == "__main__":
    a = stage_cli(__doc__.splitlines()[0]).parse_args()
    run(load_storyboard(a.storyboard), a.shots, a.force)
