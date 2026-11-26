"""Stage 3 - music: storyboard music block -> outputs/music/score.wav

Providers:
  acestep_gradio  ACE-Step 1.5 on a borrowed GPU behind gpu/acestep_server.py. Set ACESTEP_ENDPOINT.
  procedural      Seeded numpy synthesis in the tizita minor pentatonic: plucked krar-like
                  voice, bowed drone, kebero-like hand drum. Original, licence-clean, offline.

Cue *levels* and ducking are applied at assembly, so they work the same for either provider.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .common import (
    OUT, SR, NotConfigured, QuotaError, Result, TransientError, ffmpeg, film_duration, fingerprint,
    load_storyboard, providers_for, run_chain, say, shot_starts, stage_cli,
)

DIR = OUT / "music"
GPU_PRICE_PER_HOUR = float(os.environ.get("GPU_PRICE_PER_HOUR", "0.35"))


def structured_lyrics(sb: dict) -> str:
    """ACE-Step reads section tags in the lyrics field; we derive them from the cues."""
    if sb["music"].get("lyrics", "[instrumental]") != "[instrumental]":
        return sb["music"]["lyrics"]
    return "\n".join(f"[{c['intent']}]\n[instrumental]" for c in sb["music"]["cues"]) or "[instrumental]"


# ---------------------------------------------------------------------- providers
def acestep_gradio(*, out: Path, prompt: str, lyrics: str, duration: float, seed: int, **_) -> Result:
    endpoint = os.environ.get("ACESTEP_ENDPOINT")
    if not endpoint:
        raise NotConfigured("ACESTEP_ENDPOINT not set (start gpu/acestep_server.py and paste its URL)")
    from gradio_client import Client

    t0 = time.perf_counter()
    try:
        client = Client(endpoint, hf_token=os.environ.get("HF_TOKEN"), verbose=False)
        res = client.predict(prompt, lyrics, duration, seed, api_name="/generate")
    except Exception as e:
        if "quota" in str(e).lower():
            raise QuotaError(str(e)) from e
        raise TransientError(str(e)) from e
    wav, gpu_s = (res if isinstance(res, (list, tuple)) else (res, time.perf_counter() - t0))
    ffmpeg("-i", str(wav), "-ar", str(SR), "-ac", "2", str(out))
    return Result("acestep_gradio", os.environ.get("ACESTEP_MODEL", "ACE-Step/ACE-Step-v1.5"),
                  {"duration": duration, "lyrics_lines": lyrics.count("\n") + 1}, seed,
                  cost_usd=float(gpu_s) / 3600 * GPU_PRICE_PER_HOUR, gpu_seconds=float(gpu_s))


TIZITA_MINOR = [0, 2, 3, 7, 8]  # C D Eb G Ab


def _pluck(freq: float, dur: float, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    sig = np.zeros_like(t)
    for k in range(1, 9):
        inharm = 1 + 0.0007 * k * k
        sig += (1 / k) * np.exp(-t * (2.2 + 1.6 * k)) * np.sin(2 * np.pi * freq * k * inharm * t + rng.uniform(0, 6.28))
    attack = np.minimum(1, t / 0.004)
    return sig * attack


def _drone(freq: float, n: int) -> np.ndarray:
    t = np.arange(n) / SR
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.2 * t)
    phase = 2 * np.pi * np.cumsum(freq * vib) / SR
    sig = sum((0.5 ** k) * np.sin((k + 1) * phase) for k in range(6))
    swell = 0.6 + 0.4 * np.sin(2 * np.pi * t / 11.0) ** 2
    return sig * swell


def _drum(n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * (95 * np.exp(-t * 9) + 60) * t) * np.exp(-t * 11)
    slap = rng.normal(0, 1, n) * np.exp(-t * 60) * 0.25
    return body + slap


def procedural(*, out: Path, duration: float, seed: int, bpm: int, cue_times: list[tuple[float, float]], **_) -> Result:
    rng = np.random.default_rng(seed)
    n = int((duration + 1) * SR)
    left, right = np.zeros(n), np.zeros(n)
    beat = 60 / bpm
    root = 130.81  # C3

    def level_at(t: float) -> float:
        lv = cue_times[0][1] if cue_times else 0.8
        for ct, cl in cue_times:
            if t >= ct:
                lv = cl
        return lv

    # bowed drone on root + fifth, quietly throughout
    d = _drone(root / 2, n) * 0.05 + _drone(root * 0.75, n) * 0.025
    left += d
    right += d

    # melody: random walk on the scale, density follows the cue level
    step = 0
    t = 0.5
    while t < duration - 1:
        lv = level_at(t)
        if rng.random() < 0.35 + 0.5 * lv:
            step = int(np.clip(step + rng.choice([-2, -1, -1, 0, 1, 1, 2]), -3, 9))
            octave, idx = divmod(step, len(TIZITA_MINOR))
            freq = root * 2 * 2 ** ((TIZITA_MINOR[idx] + 12 * octave) / 12)
            note = _pluck(freq, min(3.0, duration - t + 0.5), rng) * 0.22
            i = int(t * SR)
            pan = rng.uniform(0.3, 0.7)
            seg = note[: n - i]
            left[i:i + len(seg)] += seg * (1 - pan)
            right[i:i + len(seg)] += seg * pan
        t += beat * rng.choice([0.5, 1, 1, 1.5, 2], p=[0.2, 0.35, 0.2, 0.15, 0.1])

    # hand drum enters only in sections whose cue level is >= 0.85 (the "market lift")
    t = 0.0
    pattern = [1, 0, 0.5, 0, 1, 0.5, 0, 0.3]
    k = 0
    while t < duration - 1:
        if level_at(t) >= 0.85 and pattern[k % 8]:
            i = int(t * SR)
            hit = _drum(int(0.5 * SR), rng)[: n - i] * 0.18 * pattern[k % 8]
            left[i:i + len(hit)] += hit
            right[i:i + len(hit)] += hit
        t += beat / 2
        k += 1

    # gentle room: two short feedback delays
    for delay, g in ((0.083, 0.25), (0.191, 0.18)):
        dsm = int(delay * SR)
        left[dsm:] += right[:-dsm] * g
        right[dsm:] += left[:-dsm] * g

    stereo = np.stack([left, right], axis=1)
    stereo /= np.max(np.abs(stereo)) + 1e-9
    stereo *= 0.8
    wavfile.write(out, SR, (stereo * 32767).astype(np.int16))
    return Result("procedural", "numpy-tizita-synth", {"bpm": bpm, "scale": "tizita minor", "duration": duration}, seed)


REGISTRY = {"acestep_gradio": acestep_gradio, "procedural": procedural}
DEFAULT_CHAIN = ["acestep_gradio", "procedural"]


def run(sb: dict, only=None, force: bool = False) -> None:
    say("[music]")
    chain = providers_for(sb, "music", DEFAULT_CHAIN)
    m = sb["music"]
    duration = film_duration(sb)
    starts = shot_starts(sb)
    cue_times = [(starts[c["at_shot"]], c.get("level", 0.8)) for c in m["cues"]]
    prompt = f"{m['prompt']}. {m.get('bpm', 72)} bpm. Key: {m.get('key', 'any')}."
    lyrics = structured_lyrics(sb)
    base_seed = sb["style"].get("seed", 0)
    n = m.get("candidates", 1)
    # Generate N candidates (seed, seed+1, ...); each is cached on its own, so changing
    # `chosen` costs nothing and adding a 4th candidate generates only that one.
    for i in range(1, n + 1):
        seed = base_seed + i - 1
        fp = fingerprint("music", prompt, lyrics, round(duration, 2), seed, cue_times)
        run_chain(stage="music", item=f"score_c{i}", chain=chain, registry=REGISTRY, out=DIR / f"score_c{i}.wav", fp=fp,
                  force=force, prompt=prompt, lyrics=lyrics, duration=duration, seed=seed, bpm=m.get("bpm", 72),
                  cue_times=cue_times)
    chosen = m.get("chosen", 1)
    shutil.copyfile(DIR / f"score_c{chosen}.wav", DIR / "score.wav")
    say(f"  score.wav <- candidate {chosen} of {n}" + (f" ({m['chosen_reason']})" if m.get("chosen_reason") else ""))


if __name__ == "__main__":
    a = stage_cli(__doc__.splitlines()[0]).parse_args()
    run(load_storyboard(a.storyboard), a.shots, a.force)
