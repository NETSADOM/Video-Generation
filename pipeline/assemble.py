"""Stage 5 - assembly: shots + narration + score -> outputs/final/film_16x9.mp4 and film_9x16.mp4

  * audio is mixed in numpy so ducking is explicit and testable: the score follows the
    storyboard cue levels and drops by music.duck_db whenever the voice is speaking
  * English subtitles are rendered with PIL and burned in (no libass dependency),
    and also shipped as a sidecar .srt
  * a visible end card states the film was made with AI
  * --mode radio: narration + placeholder score + subtitles on black (Phase 1 radio cut,
    first audience test); --mode animatic: the same over keyframe stills
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.io import wavfile

from .common import (
    EXPORTS, FPS, OUT, ROOT, SR, cached, ffmpeg, file_hash, film_duration, fingerprint, load_storyboard,
    log_call, say, shot_starts, stage_cli, write_meta,
)

DIR = OUT / "final"
SIDE = 1440
MUSIC_GAIN = 0.32
FADE = 0.5
RENDER_VERSION = 2  # bump when subtitle/segment rendering changes, to invalidate cached segments


# -------------------------------------------------------------------------- audio
def read_wav(path: Path, channels: int) -> np.ndarray:
    """Any input -> float32 [n, channels] at SR, via ffmpeg for format safety."""
    tmp = path.parent / f".{path.stem}.{channels}ch.wav"
    ffmpeg("-i", str(path), "-ar", str(SR), "-ac", str(channels), "-c:a", "pcm_s16le", str(tmp))
    _, data = wavfile.read(tmp)
    tmp.unlink()
    data = data.astype(np.float32) / 32768
    return data.reshape(-1, channels)


def smooth(x: np.ndarray, attack_s: float, release_s: float) -> np.ndarray:
    """One-pole attack/release follower (vectorised in blocks of 1 ms for speed)."""
    hop = SR // 1000
    blocks = x[: len(x) // hop * hop].reshape(-1, hop).max(axis=1)
    a_up, a_dn = np.exp(-1 / (attack_s * 1000)), np.exp(-1 / (release_s * 1000))
    out = np.empty_like(blocks)
    y = blocks[0] if len(blocks) else 0.0
    for i, v in enumerate(blocks):
        coef = a_up if v > y else a_dn
        y = coef * y + (1 - coef) * v
        out[i] = y
    env = np.repeat(out, hop)
    return np.pad(env, (0, len(x) - len(env)), mode="edge") if len(env) < len(x) else env


def duck_envelope(voice: np.ndarray, duck_db: float, lookahead_s: float = 0.2) -> np.ndarray:
    """1.0 where silent, 10^(duck_db/20) where the narrator speaks; ramps start before the voice."""
    win = int(0.05 * SR)
    rms = np.sqrt(np.convolve(voice**2, np.ones(win) / win, mode="same"))
    active = (rms > 0.01).astype(np.float32)
    shift = int(lookahead_s * SR)
    active = np.concatenate([active[shift:], np.zeros(shift, dtype=np.float32)])
    active = smooth(active, attack_s=0.12, release_s=0.6)
    floor = 10 ** (duck_db / 20)
    return 1 - (1 - floor) * np.clip(active, 0, 1)


def cue_envelope(sb: dict, n: int) -> np.ndarray:
    starts = shot_starts(sb)
    pts = sorted((starts[c["at_shot"]], c.get("level", 0.8)) for c in sb["music"]["cues"]) or [(0.0, 0.8)]
    env = np.full(n, pts[0][1], dtype=np.float32)
    ramp = int(1.5 * SR)
    for (t, lv), (_, prev) in zip(pts[1:], pts[:-1]):
        i = int(t * SR)
        j = min(n, i + ramp)
        env[i:j] = np.linspace(prev, lv, j - i)
        env[j:] = lv
    return env


def mix(sb: dict, timeline: dict, with_music: bool = True) -> tuple[Path, dict]:
    total = film_duration(sb)
    n = int(total * SR)
    voice = np.zeros(n, dtype=np.float32)
    for ln in timeline["lines"]:
        v = read_wav(OUT / "narration" / f"{ln['shot']}.wav", 1)[:, 0]
        i = int(ln["start"] * SR)
        seg = v[: max(0, n - i)]
        voice[i:i + len(seg)] += seg
    if np.abs(voice).max() > 0:
        voice *= 0.7 / np.abs(voice).max()

    stats = {"voice_lines": len(timeline["lines"])}
    out = np.stack([voice, voice], axis=1)
    score = OUT / "music" / "score.wav"
    if with_music and score.exists():
        m = read_wav(score, 2)
        if len(m) < n:  # loop with a short crossfade if the score is short
            reps = int(np.ceil(n / len(m)))
            m = np.concatenate([m] * reps)
        m = m[:n]
        duck = duck_envelope(voice, sb["music"].get("duck_db", -14))
        level = cue_envelope(sb, n)
        fade = np.ones(n, dtype=np.float32)
        fi, fo = int(1.0 * SR), int(min(3.0, sb["end_card"]["duration"]) * SR)
        fade[:fi] = np.linspace(0, 1, fi)
        fade[-fo:] = np.linspace(1, 0, fo)
        gain = MUSIC_GAIN * duck * level * fade
        out += m * gain[:, None]
        speaking = duck < 0.99
        stats.update(music_gain_under_voice_db=round(float(20 * np.log10(np.median(gain[speaking]) / MUSIC_GAIN + 1e-9)), 1) if speaking.any() else None,
                     music_gain_in_gaps_db=round(float(20 * np.log10(np.median(gain[~speaking]) / MUSIC_GAIN + 1e-9)), 1) if (~speaking).any() else None)
    peak = np.abs(out).max()
    if peak > 0.98:
        out *= 0.98 / peak
    path = DIR / ("mix.wav" if with_music else "voice_only.wav")
    wavfile.write(path, SR, (out * 32767).astype(np.int16))
    return path, stats


# -------------------------------------------------------------------------- video
def subtitle_font(size: int) -> ImageFont.FreeTypeFont:
    for cand in [ROOT / "assets/fonts/NotoSansEthiopic-Regular.ttf", ROOT / "assets/fonts/NotoSans-Regular.ttf",
                 Path("C:/Windows/Fonts/ebrima.ttf"), Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/arial.ttf"),
                 Path("/usr/share/fonts/truetype/noto/NotoSansEthiopic-Regular.ttf"),
                 Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]:
        if cand.exists():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default(size)


def render_subtitle(text: str, w: int, h: int, path: Path) -> None:
    vertical = h > w
    size = 54 if vertical else 46
    font = subtitle_font(size)
    limit = 30 if vertical else 42
    lines = textwrap.wrap(text, limit)
    if len(lines) == 2:  # balance two-line cards instead of a long line over a short one
        for width in range(len(text) // 2, limit + 1):
            cand = textwrap.wrap(text, width)
            if len(cand) == 2:
                lines = cand
                break
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    line_h = int(size * 1.3)
    # vertical: sit above the bottom ~35% that TikTok/Reels cover with captions and buttons
    # (near-final feedback: at 0.74 of the height the card was too close to the app icons)
    base = int(h * 0.62) if vertical else h - 70 - line_h * len(lines)
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=font)
        x, y = (w - tw) / 2, base + i * line_h
        d.rounded_rectangle([x - 18, y - 6, x + tw + 18, y + line_h - 2], radius=10, fill=(0, 0, 0, 150))
        d.text((x, y), ln, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
    img.save(path)


def render_end_card(lines: list[str], w: int, h: int, path: Path) -> None:
    img = Image.new("RGB", (w, h), (14, 12, 10))
    d = ImageDraw.Draw(img)
    sizes = [int(min(w, h) * 0.075)] + [int(min(w, h) * 0.034)] * (len(lines) - 1)
    wrapped = [(textwrap.wrap(t, 26 if h > w else 48), s) for t, s in zip(lines, sizes)]
    total = sum(len(wl) * s * 1.35 for wl, s in wrapped) + 40 * (len(lines) - 1)
    y = (h - total) / 2
    for idx, (wl, s) in enumerate(wrapped):
        font = subtitle_font(s)
        for ln in wl:
            tw = d.textlength(ln, font=font)
            d.text(((w - tw) / 2, y), ln, font=font, fill=(240, 226, 200) if idx == 0 else (205, 200, 190))
            y += s * 1.35
        y += 40
    img.save(path)


def crop_filter(w: int, h: int) -> str:
    if w >= h:
        ch = round(SIDE * h / w / 2) * 2
        return f"crop={SIDE}:{ch},scale={w}:{h}:flags=lanczos"
    cw = round(SIDE * w / h / 2) * 2
    return f"crop={cw}:{SIDE},scale={w}:{h}:flags=lanczos"


def render_segment(src: Path, still: bool, duration: float, shot_t0: float, cues: list[dict], fades: tuple[bool, bool],
                   w: int, h: int, work: Path, name: str) -> Path:
    out = work / f"{name}.mp4"
    inputs = ["-loop", "1", "-framerate", str(FPS), "-i", str(src)] if still else ["-i", str(src)]
    chain = f"[0:v]scale={SIDE}:{SIDE},{crop_filter(w, h)},fps={FPS},setsar=1"
    if fades[0]:
        chain += f",fade=t=in:st=0:d={FADE}"
    if fades[1]:
        chain += f",fade=t=out:st={duration - FADE:.3f}:d={FADE}"
    graph, last = [chain + "[v0]"], "v0"
    for k, c in enumerate(cues, 1):
        png = work / f"{name}_sub{k}.png"
        render_subtitle(c["text"], w, h, png)
        inputs += ["-loop", "1", "-i", str(png)]
        a, b = max(0.0, c["start"] - shot_t0), min(duration, c["end"] - shot_t0)
        graph.append(f"[{last}][{k}:v]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})'[v{k}]")
        last = f"v{k}"
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", f"[{last}]", "-t", f"{duration}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out))
    return out


def build_video(sb: dict, timeline: dict, aspect: str, mode: str, audio: Path, force: bool) -> Path:
    w, h = EXPORTS[aspect]
    work = DIR / f"work_{mode}_{aspect}"
    work.mkdir(parents=True, exist_ok=True)
    starts = shot_starts(sb)
    segs = []
    for s in sb["shots"]:
        t0, dur = starts[s["id"]], s["duration"]
        still = mode in ("animatic", "radio")
        if mode == "radio":  # Phase 1 radio cut: black screen, only words and sound
            src = work / "black.png"
            if not src.exists():
                Image.new("RGB", (SIDE, SIDE), (0, 0, 0)).save(src)
        else:
            src = OUT / ("keyframes" if still else "shots") / f"{s['id']}.{'png' if still else 'mp4'}"
        if not src.exists():
            raise SystemExit(f"missing {src}; run the earlier stages first")
        cues = [c for c in timeline["subtitles"] if c["end"] > t0 and c["start"] < t0 + dur]
        prev_fade = s.get("transition") == "fade"
        nxt = sb["shots"].index(s) + 1
        next_fade = nxt < len(sb["shots"]) and sb["shots"][nxt].get("transition") == "fade" or nxt == len(sb["shots"])
        fp = fingerprint("segment", RENDER_VERSION, file_hash(src), cues, dur, t0, prev_fade, next_fade, w, h)
        seg_out = work / f"{s['id']}.mp4"
        if force or not cached(seg_out, fp):
            render_segment(src, still, dur, t0, cues, (prev_fade, next_fade), w, h, work, s["id"])
            write_meta(seg_out, fp, provider="ffmpeg", model="libx264")
        segs.append(seg_out)
    card_png = work / "end_card.png"
    render_end_card(sb["end_card"]["lines"], w, h, card_png)
    ffmpeg("-loop", "1", "-framerate", str(FPS), "-i", str(card_png), "-vf", f"fade=t=in:st=0:d={FADE},setsar=1",
           "-t", str(sb["end_card"]["duration"]), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
           "-pix_fmt", "yuv420p", "-r", str(FPS), str(work / "end_card.mp4"))
    segs.append(work / "end_card.mp4")
    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in segs), encoding="utf-8")
    silent = work / "video.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", silent.name, cwd=work)
    final = DIR / (f"film_{aspect}.mp4" if mode == "final" else f"{mode}_{aspect}.mp4")
    # loudnorm to -16 LUFS integrated: the usual target for phones and social platforms
    ffmpeg("-i", str(silent), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-c:a", "aac", "-b:a", "192k",
           "-shortest", "-movflags", "+faststart", str(final))
    return final


def run(sb: dict, only=None, force: bool = False, mode: str = "final", aspects=("16x9", "9x16")) -> None:
    say(f"[assemble:{mode}]")
    DIR.mkdir(parents=True, exist_ok=True)
    tl_path = OUT / "narration" / "timeline.json"
    if not tl_path.exists():
        raise SystemExit("missing outputs/narration/timeline.json; run the narration stage first")
    timeline = json.loads(tl_path.read_text(encoding="utf-8"))
    import time

    t0 = time.perf_counter()
    audio, stats = mix(sb, timeline, with_music=True)
    if mode in ("animatic", "radio"):
        mix(sb, timeline, with_music=False)  # narration-only prototype for the first user test
    for aspect in aspects:
        f = build_video(sb, timeline, aspect, mode, audio, force)
        say(f"  wrote {f.relative_to(ROOT)}")
    srt = OUT / "narration" / "subtitles.en.srt"
    if srt.exists():
        (DIR / "subtitles.en.srt").write_bytes(srt.read_bytes())
    log_call(stage="assemble", item=mode, provider="ffmpeg+numpy", model="local", status="ok",
             latency_s=round(time.perf_counter() - t0, 2), cost_usd=0, params={"aspects": list(aspects), **stats})


if __name__ == "__main__":
    ap = stage_cli(__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["final", "animatic", "radio"], default="final")
    ap.add_argument("--aspects", nargs="*", default=["16x9", "9x16"], choices=list(EXPORTS))
    a = ap.parse_args()
    run(load_storyboard(a.storyboard), a.shots, a.force, a.mode, a.aspects)
