"""Stage 1 - keyframes: storyboard shot prompts -> outputs/keyframes/<shot>.png

Consistency strategy (see EXPERIMENTS.md):
  1. every prompt = shot prompt + verbatim character descriptions + one shared style suffix
  2. a character sheet is generated first and passed as a reference image to
     providers that accept one (gemini_image)
  3. a fixed per-shot seed (style.seed + shot index) so re-runs are reproducible
"""
from __future__ import annotations

import io
import os
import textwrap
import urllib.parse
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .common import (
    MASTER, OUT, ROOT, NotConfigured, Result, TransientError, classify_http, file_hash, fingerprint,
    load_storyboard, providers_for, run_chain, say, select_shots, stage_cli,
)

DIR = OUT / "keyframes"
FRAMING = "square composition, main subject centred in the middle third, nothing important near the edges"
# List-price equivalents in USD per image; verify against the provider pages (COSTS.md).
PRICE = {"gemini_image": 0.039, "cloudflare": 0.0, "hf_flux": 0.0, "pollinations": 0.0, "placeholder": 0.0}


def build_prompt(sb: dict, shot: dict) -> str:
    chars = {c["id"]: c["description"] for c in sb["characters"]}
    who = [f"{cid.replace('_', ' ')}: {chars[cid]}" for cid in shot.get("characters", [])]
    parts = [shot["keyframe_prompt"]]
    if who:
        parts.append("Character - " + "; ".join(who))
    parts += [sb["style"]["visual"], FRAMING]
    return ". ".join(parts)


def shot_seed(sb: dict, shot: dict) -> int:
    if "seed" in shot:
        return shot["seed"]
    idx = [s["id"] for s in sb["shots"]].index(shot["id"])
    return sb["style"].get("seed", 0) + idx


def save_png(data: bytes, out: Path) -> None:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    if img.size != (MASTER, MASTER):  # centre-crop then resize to the square master
        side = min(img.size)
        left, top = (img.width - side) // 2, (img.height - side) // 2
        img = img.crop((left, top, left + side, top + side)).resize((MASTER, MASTER), Image.LANCZOS)
    img.save(out)


# ---------------------------------------------------------------------- providers
def gemini_image(*, out: Path, prompt: str, negative: str, seed: int, refs: list[Path], **_) -> Result:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise NotConfigured("GEMINI_API_KEY not set")
    from google import genai
    from google.genai import errors, types

    model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    client = genai.Client(api_key=key)
    contents: list = [f"{prompt}. Avoid: {negative}."]
    for r in refs:
        contents += ["Keep this character's face, clothing and proportions identical:", Image.open(r)]
    try:
        resp = client.models.generate_content(
            model=model, contents=contents,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"], seed=seed,
                                               image_config=types.ImageConfig(aspect_ratio="1:1")),
        )
    except errors.APIError as e:
        raise classify_http(e.code or 500, str(e)) from e
    for part in resp.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            save_png(part.inline_data.data, out)
            return Result("gemini_image", model, {"refs": [str(r.name) for r in refs], "aspect": "1:1"}, seed, PRICE["gemini_image"])
    raise TransientError("no image in response (possibly safety-filtered)")


def cloudflare(*, out: Path, prompt: str, seed: int, **_) -> Result:
    """Cloudflare Workers AI FLUX (daily free allowance, ~50-170 images). Needs CF_ACCOUNT_ID + CF_API_TOKEN.
    The default is flux-1-schnell (JSON in, base64 JPEG out). For FLUX.2 klein, set CF_IMAGE_MODEL and
    check its input format on the model page: some FLUX.2 models take multipart form data instead."""
    import base64

    acct, token = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    if not (acct and token):
        raise NotConfigured("CF_ACCOUNT_ID / CF_API_TOKEN not set")
    model = os.environ.get("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    params = {"steps": int(os.environ.get("CF_STEPS", "8")), "seed": seed}
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    try:
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, json={"prompt": prompt[:2048], **params}, timeout=180)
    except requests.RequestException as e:
        raise TransientError(str(e)) from e
    if r.status_code != 200:
        raise classify_http(r.status_code, r.text)
    if r.headers.get("content-type", "").startswith("image"):
        data = r.content
    else:
        body = r.json()
        img = (body.get("result") or {}).get("image")
        if not img:
            raise TransientError(f"no image in response: {str(body)[:200]}")
        data = base64.b64decode(img)
    save_png(data, out)
    return Result("cloudflare", model, params, seed, PRICE["cloudflare"])


def hf_flux(*, out: Path, prompt: str, seed: int, **_) -> Result:
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise NotConfigured("HF_TOKEN not set")
    model = os.environ.get("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
    url = f"https://router.huggingface.co/hf-inference/models/{model}"
    params = {"width": MASTER, "height": MASTER, "seed": seed, "num_inference_steps": 4}
    try:
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"}, json={"inputs": prompt, "parameters": params}, timeout=180)
    except requests.RequestException as e:
        raise TransientError(str(e)) from e
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
        raise classify_http(r.status_code, r.text)
    save_png(r.content, out)
    return Result("hf_flux", model, params, seed, PRICE["hf_flux"])


_last_pollinations = 0.0


def pollinations(*, out: Path, prompt: str, negative: str, seed: int, **_) -> Result:
    """Free, keyless FLUX endpoint. Good fallback; no reference-image support.
    Anonymous tier allows 1 image / 45 s per IP (measured 2026-11-26, see FAILURES.md), so we pace calls."""
    import time

    global _last_pollinations
    gap = float(os.environ.get("POLLINATIONS_MIN_INTERVAL", "46"))
    wait = _last_pollinations + gap - time.time()
    if wait > 0:
        say(f"    pacing pollinations: waiting {wait:.0f}s (anonymous rate limit)")
        time.sleep(wait)
    _last_pollinations = time.time()
    model = os.environ.get("POLLINATIONS_MODEL", "flux")
    params = {"width": MASTER, "height": MASTER, "seed": seed, "model": model, "nologo": "true", "negative": negative}
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:1500]) + "?" + urllib.parse.urlencode(params)
    try:
        r = requests.get(url, timeout=240)
    except requests.RequestException as e:
        raise TransientError(str(e)) from e
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
        raise classify_http(r.status_code, r.text)
    save_png(r.content, out)
    return Result("pollinations", f"pollinations/{model}", {k: v for k, v in params.items() if k != "negative"}, seed, PRICE["pollinations"])


def placeholder(*, out: Path, prompt: str, seed: int, label: str = "", **_) -> Result:
    """Offline stand-in so the rest of the pipeline can run. Marked degraded and retried next run."""
    import random

    rng = random.Random(seed)
    a, b = [tuple(rng.randint(40, 170) for _ in range(3)) for _ in range(2)]
    img = Image.new("RGB", (MASTER, MASTER))
    d = ImageDraw.Draw(img)
    for y in range(MASTER):
        t = y / MASTER
        d.line([(0, y), (MASTER, y)], fill=tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3)))
    img = img.filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(img)
    font = load_font(34)
    d.text((60, 60), f"PLACEHOLDER {label}", fill="white", font=load_font(56))
    d.multiline_text((60, 160), "\n".join(textwrap.wrap(prompt, 48)[:14]), fill=(240, 240, 240), font=font, spacing=10)
    img.save(out)
    return Result("placeholder", "pil-gradient", {}, seed)


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for cand in [ROOT / "assets" / "fonts" / "NotoSans-Regular.ttf", Path("C:/Windows/Fonts/segoeui.ttf"),
                 Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                 Path("/System/Library/Fonts/Supplemental/Arial.ttf")]:
        if cand.exists():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default(size)


REGISTRY = {"gemini_image": gemini_image, "cloudflare": cloudflare, "hf_flux": hf_flux, "pollinations": pollinations, "placeholder": placeholder}
DEFAULT_CHAIN = ["gemini_image", "cloudflare", "hf_flux", "pollinations", "placeholder"]


# -------------------------------------------------------------------------- stage
def character_sheets(sb: dict, chain: list[str], force: bool) -> dict[str, Path]:
    """One reference image per character: the user's own consented photo if given, else generated."""
    refs = {}
    for c in sb["characters"]:
        if c.get("reference_image"):
            refs[c["id"]] = ROOT / c["reference_image"]
            continue
        out = DIR / f"char_{c['id']}.png"
        prompt = f"character reference portrait, full body and face clearly visible, plain neutral background: {c['description']}. {sb['style']['visual']}"
        seed = sb["style"].get("seed", 0)
        fp = fingerprint("charsheet", prompt, seed)
        run_chain(stage="keyframes", item=f"char_{c['id']}", chain=chain, registry=REGISTRY, out=out, fp=fp, force=force,
                  prompt=prompt, negative=sb["style"]["negative"], seed=seed, refs=[], label=f"char_{c['id']}")
        refs[c["id"]] = out
    return refs


def run(sb: dict, only=None, force: bool = False) -> None:
    say("[keyframes]")
    chain = providers_for(sb, "keyframes", DEFAULT_CHAIN)
    # Forcing one shot must not regenerate the character sheet every other shot depends on.
    refs = character_sheets(sb, chain, force and not only)
    for shot in select_shots(sb, only):
        prompt = build_prompt(sb, shot)
        seed = shot_seed(sb, shot)
        shot_refs = [refs[c] for c in shot.get("characters", []) if c in refs]
        # Only providers that consume the reference depend on its bytes.
        ref_hashes = [file_hash(p) for p in shot_refs] if "gemini_image" in chain else []
        fp = fingerprint("keyframe", prompt, sb["style"]["negative"], seed, ref_hashes)
        run_chain(stage="keyframes", item=shot["id"], chain=chain, registry=REGISTRY, out=DIR / f"{shot['id']}.png", fp=fp,
                  force=force, prompt=prompt, negative=sb["style"]["negative"], seed=seed, refs=shot_refs, label=shot["id"])


if __name__ == "__main__":
    a = stage_cli(__doc__.splitlines()[0]).parse_args()
    run(load_storyboard(a.storyboard), a.shots, a.force)
