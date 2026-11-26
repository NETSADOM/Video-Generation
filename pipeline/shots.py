"""Stage 2 - moving shots: outputs/keyframes/<shot>.png -> outputs/shots/<shot>.mp4

Providers:
  wan_gradio  Wan 2.2 TI2V-5B image-to-video running on a borrowed GPU (Colab/Kaggle/HF Space)
              behind the small Gradio server in gpu/wan_server.py. Set WAN_ENDPOINT.
  kenburns    Local ffmpeg camera move over the keyframe. Free, deterministic, always works.

Every shot is conformed to a 1440x1440 square at 24 fps and exactly the storyboard
duration, so assembly never has to care which provider made it.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from .common import (
    FPS, OUT, NotConfigured, Result, TransientError, ffmpeg, file_hash, fingerprint, load_storyboard,
    media_duration, providers_for, run_chain, say, select_shots, stage_cli,
)
from .keyframes import shot_seed

DIR = OUT / "shots"
SIDE = 1440
GPU_PRICE_PER_HOUR = float(os.environ.get("GPU_PRICE_PER_HOUR", "0.35"))  # T4 on-demand list price equivalent

MOVES = {  # zoompan expressions; `on` = output frame, N = total frames
    "push_in":   ("1+0.18*on/{N}",       "iw/2-(iw/zoom/2)",           "ih/2-(ih/zoom/2)"),
    "pull_out":  ("1.18-0.18*on/{N}",    "iw/2-(iw/zoom/2)",           "ih/2-(ih/zoom/2)"),
    "pan_left":  ("1.15",                "(iw-iw/zoom)*(1-on/{N})",    "ih/2-(ih/zoom/2)"),
    "pan_right": ("1.15",                "(iw-iw/zoom)*on/{N}",        "ih/2-(ih/zoom/2)"),
    "tilt_up":   ("1.15",                "iw/2-(iw/zoom/2)",           "(ih-ih/zoom)*(1-on/{N})"),
    "tilt_down": ("1.15",                "iw/2-(iw/zoom/2)",           "(ih-ih/zoom)*on/{N}"),
    "static":    ("1.03+0.03*on/{N}",    "iw/2-(iw/zoom/2)",           "ih/2-(ih/zoom/2)"),
}


def conform(src: Path, out: Path, duration: float) -> None:
    """Scale/crop to the square master, retime to the exact shot duration, 24 fps."""
    actual = media_duration(src)
    factor = duration / actual
    ffmpeg("-i", str(src), "-an", "-vf",
           f"setpts={factor:.5f}*PTS,scale={SIDE}:{SIDE}:force_original_aspect_ratio=increase,crop={SIDE}:{SIDE},fps={FPS}",
           "-t", f"{duration}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", str(out))


# ---------------------------------------------------------------------- providers
def wan_gradio(*, out: Path, keyframe: Path, prompt: str, negative: str, duration: float, seed: int, **_) -> Result:
    endpoint = os.environ.get("WAN_ENDPOINT")
    if not endpoint:
        raise NotConfigured("WAN_ENDPOINT not set (start gpu/wan_server.py on Colab/Kaggle and paste its URL)")
    from gradio_client import Client, handle_file

    seconds = min(duration, float(os.environ.get("WAN_MAX_SECONDS", "5")))  # 121 frames @24fps max for TI2V-5B
    size = int(os.environ.get("WAN_SIZE", "704"))
    t0 = time.perf_counter()
    try:
        client = Client(endpoint, hf_token=os.environ.get("HF_TOKEN"), verbose=False)
        res = client.predict(handle_file(str(keyframe)), prompt, negative, seconds, seed, size, api_name="/generate")
    except Exception as e:  # gradio raises plain exceptions for queue/timeouts
        msg = str(e)
        if "quota" in msg.lower() or "exceeded" in msg.lower():
            from .common import QuotaError
            raise QuotaError(msg) from e
        raise TransientError(msg) from e
    video, gpu_s = (res if isinstance(res, (list, tuple)) else (res, time.perf_counter() - t0))
    if isinstance(video, dict):
        video = video.get("video") or video.get("path")
    conform(Path(video), out, duration)
    params = {"seconds_generated": seconds, "size": size, "retimed_to": duration, "endpoint": endpoint.split("//")[-1].split("/")[0]}
    return Result("wan_gradio", os.environ.get("WAN_MODEL", "Wan-AI/Wan2.2-TI2V-5B-Diffusers"), params, seed,
                  cost_usd=float(gpu_s) / 3600 * GPU_PRICE_PER_HOUR, gpu_seconds=float(gpu_s))


def kenburns(*, out: Path, keyframe: Path, duration: float, camera: str, **_) -> Result:
    n = int(round(duration * FPS))
    z, x, y = (e.format(N=n) for e in MOVES[camera])
    # Upscale 2x before zoompan: it rounds to integer pixels, which jitters on small images.
    vf = f"scale={SIDE * 2}:{SIDE * 2},zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={SIDE}x{SIDE}:fps={FPS}"
    ffmpeg("-i", str(keyframe), "-vf", vf, "-frames:v", str(n), "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-pix_fmt", "yuv420p", str(out))
    return Result("kenburns", "ffmpeg-zoompan", {"camera": camera, "frames": n, "fps": FPS})


REGISTRY = {"wan_gradio": wan_gradio, "kenburns": kenburns}
DEFAULT_CHAIN = ["wan_gradio", "kenburns"]


def run(sb: dict, only=None, force: bool = False) -> None:
    say("[shots]")
    chain = providers_for(sb, "shots", DEFAULT_CHAIN)
    for shot in select_shots(sb, only):
        kf = OUT / "keyframes" / f"{shot['id']}.png"
        if not kf.exists():
            raise SystemExit(f"{shot['id']}: missing keyframe {kf}; run the keyframes stage first")
        camera = shot.get("camera", "push_in")
        motion = f"{shot['motion_prompt']}. Camera: {camera.replace('_', ' ')}. {sb['style']['visual']}"
        seed = shot_seed(sb, shot)
        # The keyframe's bytes are part of the fingerprint: a new keyframe invalidates its shot.
        fp = fingerprint("shot", file_hash(kf), motion, camera, shot["duration"], seed)
        run_chain(stage="shots", item=shot["id"], chain=chain, registry=REGISTRY, out=DIR / f"{shot['id']}.mp4", fp=fp,
                  force=force, keyframe=kf, prompt=motion, negative=sb["style"]["negative"], duration=shot["duration"],
                  seed=seed, camera=camera)


if __name__ == "__main__":
    a = stage_cli(__doc__.splitlines()[0]).parse_args()
    run(load_storyboard(a.storyboard), a.shots, a.force)
