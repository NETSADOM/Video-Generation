"""Call every provider once with a tiny input and log its latency to runs.jsonl (stage=smoke).

    python -m pipeline.smoke          # API providers (seconds, ~free)
    python -m pipeline.smoke --gpu    # also Wan + ACE-Step endpoints (uses GPU quota: 2 s clip, 10 s of music)

Run it first thing each day: free tiers change, and this tells you what works before a long run.
"""
from __future__ import annotations

import argparse
import time

from . import keyframes, music, narration, shots
from .common import OUT, RUN_ID, ProviderError, log_call, say

DIR = OUT / "smoke"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gpu", action="store_true")
    a = ap.parse_args()
    DIR.mkdir(parents=True, exist_ok=True)
    prompt = "a woven basket on a wooden table, morning light"
    checks = [
        ("keyframes", n, keyframes.REGISTRY[n], DIR / f"kf_{n}.png", dict(prompt=prompt, negative="text", seed=1, refs=[], label="smoke"))
        for n in ("gemini_image", "cloudflare", "hf_flux", "pollinations")
    ]
    checks += [
        ("narration", n, narration.REGISTRY[n], DIR / f"tts_{n}_{lang}.wav", dict(text=text, delivery="warm", lang=lang))
        for n in ("gemini_tts", "edge_tts")
        for lang, text in (("am-ET", "ሰላም፣ ይህ ሙከራ ነው።"), ("en-US", "Hello, this is a test."))
    ]
    try:
        from .script import _gemini

        def gemini_text(*, out, **_):
            text, model = _gemini('Return {"ok": true} as JSON.', 0)
            out.write_text(text, encoding="utf-8")
            from .common import Result
            return Result("gemini_text", model, {})

        checks.append(("script", "gemini_text", gemini_text, DIR / "text.json", {}))
    except ImportError:
        pass
    if a.gpu:
        kf = next((c[3] for c in checks if c[0] == "keyframes" and c[3].exists()), None) or OUT / "keyframes" / "s01.png"
        checks.append(("shots", "wan_gradio", shots.wan_gradio, DIR / "wan.mp4",
                       dict(keyframe=kf, prompt="gentle motion", negative="", duration=2, seed=1)))
        checks.append(("music", "acestep_gradio", music.acestep_gradio, DIR / "ace.wav",
                       dict(prompt="solo krar, slow", lyrics="[instrumental]", duration=10, seed=1)))

    rows = []
    for stage, name, fn, out, kw in checks:
        t0 = time.perf_counter()
        try:
            res = fn(out=out, **kw)
            lat = time.perf_counter() - t0
            log_call(stage="smoke", item=stage, provider=name, model=res.model, status="ok", latency_s=round(lat, 2), params=res.params)
            rows.append((stage, name, "ok", f"{lat:.1f}s", res.model))
        except Exception as e:  # noqa: BLE001 - the point is to see every failure
            lat = time.perf_counter() - t0
            kind = type(e).__name__ if isinstance(e, ProviderError) else f"{type(e).__name__} (unexpected)"
            log_call(stage="smoke", item=stage, provider=name, status="error", error_type=kind, error=str(e)[:300], latency_s=round(lat, 2))
            rows.append((stage, name, kind, f"{lat:.1f}s", str(e)[:70]))
    say(f"smoke run {RUN_ID}")
    say(f"{'stage':10} {'provider':15} {'result':22} {'latency':>8}  detail")
    for r in rows:
        say(f"{r[0]:10} {r[1]:15} {r[2]:22} {r[3]:>8}  {r[4]}")


if __name__ == "__main__":
    main()
