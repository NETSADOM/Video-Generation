"""Shared plumbing for every stage: storyboard loading/validation, caching,
retries with provider fallback, and the runs.jsonl call log.

Design rule: a stage never talks to another stage. It reads storyboard.json
(plus files an earlier stage wrote under outputs/) and writes its own outputs.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
SCHEMA = ROOT / "schema" / "storyboard.schema.json"
RUNS = ROOT / "runs.jsonl"
RUN_ID = os.environ.get("PIPELINE_RUN_ID") or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
os.environ["PIPELINE_RUN_ID"] = RUN_ID  # children share the id

try:  # secrets live in .env (git-ignored), never in the repo
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # pragma: no cover
    pass

# Film-wide constants. Keyframes are square masters composed centre-safe so that
# both 16:9 and 9:16 can be cropped from them (see ARCHITECTURE.md, "Framing").
MASTER = 1024
FPS = 24
SR = 48000
EXPORTS = {"16x9": (1920, 1080), "9x16": (1080, 1920)}

# Providers whose output is a stand-in, not the real thing. Cached outputs from
# these are retried on the next run instead of being treated as final.
DEGRADED = {"placeholder", "silent"}


# --------------------------------------------------------------------------- errors
class ProviderError(Exception):
    """Base class. `retryable` decides whether with_retries tries again."""

    retryable = True


class TransientError(ProviderError):
    """Timeouts, 5xx, busy GPU queue: worth retrying with backoff."""


class RateLimited(TransientError):
    """The provider told us how long to wait ("Retry after 37s"): wait exactly that, then retry."""

    def __init__(self, msg: str, retry_after: float):
        super().__init__(msg)
        self.retry_after = retry_after


class QuotaError(ProviderError):
    """429 / quota / billing required: retrying the same provider is pointless."""

    retryable = False


class NotConfigured(ProviderError):
    """Missing key or endpoint: skip straight to the next provider."""

    retryable = False


def classify_http(status: int, body: str = "") -> ProviderError:
    import re

    text = f"HTTP {status}: {body[:300]}"
    low = body.lower()
    m = re.search(r"retry after (\d+(?:\.\d+)?)\s*s", low)
    if m and status in (402, 429, 503):
        return RateLimited(text, float(m.group(1)) + 2)
    if status in (402, 429) or "quota" in low or "billing" in low or "resource_exhausted" in low:
        return QuotaError(text)
    if status in (401, 403):
        return NotConfigured(text)
    if status >= 500 or status == 408:
        return TransientError(text)
    err = ProviderError(text)
    err.retryable = False
    return err


# --------------------------------------------------------------------- storyboard
def load_storyboard(path: str | Path = ROOT / "storyboard.json") -> dict:
    """Load and validate. Raises SystemExit with every problem listed."""
    import jsonschema

    sb = json.loads(Path(path).read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    problems = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in validator.iter_errors(sb)]
    problems += semantic_checks(sb) if not problems else []
    if problems:
        raise SystemExit("storyboard.json is invalid:\n  - " + "\n  - ".join(problems))
    return sb


def semantic_checks(sb: dict) -> list[str]:
    """Rules JSON Schema cannot express."""
    out = []
    ids = [s["id"] for s in sb["shots"]]
    if len(ids) != len(set(ids)):
        out.append(f"shot ids must be unique, got {ids}")
    chars = {c["id"] for c in sb["characters"]}
    for s in sb["shots"]:
        for c in s.get("characters", []):
            if c not in chars:
                out.append(f"{s['id']}: unknown character '{c}'")
    m = sb["music"]
    if m.get("chosen", 1) > m.get("candidates", 1):
        out.append(f"music.chosen={m.get('chosen')} but only {m.get('candidates', 1)} candidates")
    for cue in sb["music"]["cues"]:
        if cue["at_shot"] not in ids:
            out.append(f"music cue points at unknown shot {cue['at_shot']}")
    total = film_duration(sb)
    if not 60 <= total <= 90:
        out.append(f"film is {total:.1f}s including end card; the brief asks for 60-90s")
    ethics = (ROOT / "ETHICS.md").read_text(encoding="utf-8") if (ROOT / "ETHICS.md").exists() else ""
    for c in sb["characters"]:
        # Grading gate: a real person shown or voiced without a consent record scores zero.
        if c.get("real_person"):
            cid = c.get("consent_id")
            if not cid:
                out.append(f"character {c['id']} is a real person but has no consent_id (add a row to ETHICS.md)")
            else:
                row = next((ln for ln in ethics.splitlines() if ln.startswith(f"| {cid} |")), None)
                if row is None:
                    out.append(f"character {c['id']}: consent row '{cid}' not found in ETHICS.md consent table")
                elif "TODO" in row:
                    out.append(f"character {c['id']}: consent row '{cid}' in ETHICS.md is still a TODO template")
        ref = c.get("reference_image")
        if ref and not (ROOT / ref).exists():
            out.append(f"character {c['id']}: reference_image {ref} not found")
    return out


def film_duration(sb: dict) -> float:
    return sum(s["duration"] for s in sb["shots"]) + sb["end_card"]["duration"]


def shot_starts(sb: dict) -> dict[str, float]:
    t, out = 0.0, {}
    for s in sb["shots"]:
        out[s["id"]] = t
        t += s["duration"]
    return out


def select_shots(sb: dict, only: Iterable[str] | None) -> list[dict]:
    if not only:
        return sb["shots"]
    only = set(only)
    unknown = only - {s["id"] for s in sb["shots"]}
    if unknown:
        raise SystemExit(f"unknown shot id(s): {sorted(unknown)}")
    return [s for s in sb["shots"] if s["id"] in only]


def providers_for(sb: dict, stage: str, default: list[str]) -> list[str]:
    env = os.environ.get(f"PROVIDERS_{stage.upper()}")  # e.g. PROVIDERS_KEYFRAMES=pollinations,placeholder
    if env:
        return [p.strip() for p in env.split(",") if p.strip()]
    return sb.get("providers", {}).get(stage, default)


# -------------------------------------------------------------------------- cache
def fingerprint(*parts: Any) -> str:
    """Stable hash of everything that determines an output."""
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def meta_path(out: Path) -> Path:
    return out.with_suffix(out.suffix + ".meta.json")


def cached(out: Path, fp: str) -> dict | None:
    """Return the sidecar meta if `out` is up to date and not a degraded stand-in."""
    m = meta_path(out)
    if not (out.exists() and m.exists()):
        return None
    meta = json.loads(m.read_text(encoding="utf-8"))
    if meta.get("fingerprint") != fp:
        return None
    if meta.get("provider") in DEGRADED and not os.environ.get("ACCEPT_DEGRADED"):
        return None
    return meta


def write_meta(out: Path, fp: str, **info: Any) -> None:
    meta = {"fingerprint": fp, "run_id": RUN_ID, "created": now(), **info}
    meta_path(out).write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------------ logging
def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_call(**rec: Any) -> None:
    """One JSON line per model call (and per cache hit, with status=cache_hit)."""
    line = {"ts": now(), "run_id": RUN_ID, **rec}
    with open(RUNS, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


def say(msg: str) -> None:
    print(msg, flush=True)


# ------------------------------------------------------------------ retry/fallback
def with_retries(fn: Callable[[], Any], attempts: int = 4, base: float = 4.0, tally: list | None = None) -> Any:
    """Exponential backoff with jitter for retryable errors only. `tally` collects retry reasons."""
    for i in range(attempts):
        try:
            return fn()
        except ProviderError as e:
            if not e.retryable or i == attempts - 1:
                raise
            if tally is not None:
                tally.append(type(e).__name__)
            wait = getattr(e, "retry_after", None) or base * (2**i) + random.uniform(0, base)
            say(f"    transient failure ({e}); retry {i + 2}/{attempts} in {wait:.0f}s")
            time.sleep(wait)


# Providers that hit a hard quota this run are skipped for every later item (circuit breaker),
# instead of burning one failing call per shot.
EXHAUSTED: set[str] = set()


@dataclass
class Result:
    provider: str
    model: str
    params: dict
    seed: int | None = None
    cost_usd: float = 0.0
    gpu_seconds: float = 0.0
    extra: dict | None = None


def run_chain(
    *,
    stage: str,
    item: str,
    chain: list[str],
    registry: dict[str, Callable[..., Result]],
    out: Path,
    fp: str,
    force: bool = False,
    **kwargs: Any,
) -> Result | None:
    """Try providers in order until one writes `out`. Logs every attempt."""
    if not force and (meta := cached(out, fp)):
        log_call(stage=stage, item=item, provider=meta.get("provider"), model=meta.get("model"), status="cache_hit", latency_s=0, cost_usd=0)
        say(f"  {item}: cached ({meta.get('provider')})")
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for name in chain:
        fn = registry.get(name)
        if name in EXHAUSTED:
            errors.append(f"{name}: skipped, quota exhausted earlier this run")
            continue
        if fn is None:
            errors.append(f"{name}: unknown provider")
            continue
        t0 = time.perf_counter()
        retries: list[str] = []
        try:
            res: Result = with_retries(lambda: fn(out=out, **kwargs), tally=retries)
        except Exception as e:  # noqa: BLE001 - we log and fall through to the next provider
            lat = time.perf_counter() - t0
            kind = type(e).__name__
            if isinstance(e, (QuotaError, NotConfigured)):
                EXHAUSTED.add(name)
            log_call(stage=stage, item=item, provider=name, status="error", error_type=kind, error=str(e)[:500], latency_s=round(lat, 2), retries=retries)
            if not isinstance(e, ProviderError):
                traceback.print_exc()
            say(f"  {item}: {name} failed [{kind}] {str(e)[:160]}")
            errors.append(f"{name}: {kind}: {e}")
            continue
        lat = time.perf_counter() - t0
        log_call(
            stage=stage, item=item, provider=res.provider, model=res.model, params=res.params, seed=res.seed,
            latency_s=round(lat, 2), gpu_seconds=round(res.gpu_seconds, 1), cost_usd=round(res.cost_usd, 5),
            status="degraded" if res.provider in DEGRADED else "ok", retries=retries, output=str(out.relative_to(ROOT)), **(res.extra or {}),
        )
        write_meta(out, fp, provider=res.provider, model=res.model, seed=res.seed, latency_s=round(lat, 2))
        say(f"  {item}: {res.provider} ok in {lat:.1f}s")
        return res
    raise SystemExit(f"[{stage}] every provider failed for {item}:\n  " + "\n  ".join(errors))


# ------------------------------------------------------------------------- ffmpeg
def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as e:  # pragma: no cover
        raise SystemExit("ffmpeg not found: install it or `pip install imageio-ffmpeg`") from e


def ffmpeg(*args: str, cwd: Path | None = None) -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd[:12])} ...\n{p.stderr[-2000:]}")


def media_duration(path: Path) -> float:
    """Duration via ffmpeg's stderr (no ffprobe in imageio-ffmpeg)."""
    p = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    for line in p.stderr.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            hh, mm, ss = line.split(",")[0].split()[1].split(":")
            return int(hh) * 3600 + int(mm) * 60 + float(ss)
    raise RuntimeError(f"could not read duration of {path}")


def stage_cli(description: str):
    """Shared argparse for every stage script."""
    import argparse

    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--storyboard", default=str(ROOT / "storyboard.json"))
    ap.add_argument("--shots", nargs="*", help="only these shot ids, e.g. --shots s03 s07")
    ap.add_argument("--force", action="store_true", help="ignore the cache for the selected items")
    return ap


if hasattr(sys.stdout, "reconfigure"):  # Windows consoles + Amharic text
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
