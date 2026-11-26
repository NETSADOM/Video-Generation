"""Fast tests for the contract and the pure logic (no network, no GPU).  Run: python -m pytest -q"""
import copy
import json

import numpy as np
import pytest

from pipeline import common
from pipeline.assemble import cue_envelope, duck_envelope
from pipeline.common import SR, QuotaError, TransientError, fingerprint, load_storyboard, semantic_checks, with_retries
from pipeline.keyframes import build_prompt, shot_seed
from pipeline.narration import build_timeline, split_subtitle, srt_time, subtitle_cues


EXAMPLE = common.ROOT / "examples" / "market_example.storyboard.json"


@pytest.fixture
def sb():
    # A fixed, fictional example: tests must not depend on (or be blocked by) the real story's consent gate.
    return load_storyboard(EXAMPLE)


def test_storyboard_validates(sb):
    assert 60 <= common.film_duration(sb) <= 90


def test_schema_rejects_bad_shot(tmp_path, sb):
    bad = copy.deepcopy(sb)
    bad["shots"][0]["id"] = "shot-one"
    p = tmp_path / "sb.json"
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(SystemExit, match="shots/0/id"):
        load_storyboard(p)


def test_semantic_checks_catch_unknown_character_and_length(sb):
    bad = copy.deepcopy(sb)
    bad["shots"][1]["characters"] = ["grandfather"]
    bad["shots"][0]["duration"] = 15
    bad["shots"][2]["duration"] = 15
    problems = semantic_checks(bad)
    assert any("grandfather" in p for p in problems)
    assert any("60-90s" in p for p in problems)


def test_character_description_injected_verbatim(sb):
    shot = next(s for s in sb["shots"] if "grandmother" in s.get("characters", []))
    assert sb["characters"][0]["description"] in build_prompt(sb, shot)


def test_seeds_are_stable_and_distinct(sb):
    seeds = [shot_seed(sb, s) for s in sb["shots"]]
    assert len(set(seeds)) == len(seeds)
    assert seeds == [shot_seed(sb, s) for s in sb["shots"]]


def test_fingerprint_changes_only_with_inputs():
    assert fingerprint("a", 1) == fingerprint("a", 1)
    assert fingerprint("a", 1) != fingerprint("a", 2)


def test_cache_reuses_and_rejects_degraded(tmp_path, monkeypatch):
    monkeypatch.delenv("ACCEPT_DEGRADED", raising=False)
    out = tmp_path / "x.png"
    out.write_bytes(b"img")
    common.write_meta(out, "fp1", provider="pollinations")
    assert common.cached(out, "fp1")
    assert not common.cached(out, "fp2")
    common.write_meta(out, "fp1", provider="placeholder")
    assert not common.cached(out, "fp1"), "placeholder output must be retried next run"


def test_retries_transient_but_not_quota(monkeypatch):
    monkeypatch.setattr(common.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransientError("503")
        return "ok"

    assert with_retries(flaky, attempts=3, base=0) == "ok"
    calls["n"] = 0

    def quota():
        calls["n"] += 1
        raise QuotaError("429")

    with pytest.raises(QuotaError):
        with_retries(quota, attempts=3, base=0)
    assert calls["n"] == 1


def test_run_chain_falls_back_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "RUNS", tmp_path / "runs.jsonl")
    monkeypatch.setattr(common, "ROOT", tmp_path)

    def broken(**_):
        raise QuotaError("429 quota")

    def good(*, out, **_):
        out.write_bytes(b"ok")
        return common.Result("good", "m", {"a": 1}, seed=7)

    out = tmp_path / "o.bin"
    res = common.run_chain(stage="t", item="s01", chain=["broken", "good"], registry={"broken": broken, "good": good}, out=out, fp="f")
    assert res.provider == "good"
    lines = [json.loads(l) for l in (tmp_path / "runs.jsonl").read_text().splitlines()]
    assert [l["status"] for l in lines] == ["error", "ok"]
    assert lines[1]["seed"] == 7 and "latency_s" in lines[1]
    assert common.run_chain(stage="t", item="s01", chain=["good"], registry={"good": good}, out=out, fp="f") is None  # cached


def test_timeline_never_overlaps(sb):
    durations = {s["id"]: s["duration"] + 1.0 for s in sb["shots"] if s["narration"]["text"]}  # deliberately too long
    lines, warnings = build_timeline(sb, durations)
    for a, b in zip(lines, lines[1:]):
        assert b["start"] >= a["end"]
    assert warnings, "over-long lines must be reported"


def test_subtitles_split_and_cover_line():
    text = "She walked that road for forty years. Patience was not something she preached. It was something she did."
    chunks = split_subtitle(text)
    assert all(len(c) <= 30 for c in chunks) and " ".join(chunks) == text  # one line per card
    cues = subtitle_cues([{"start": 1.0, "end": 7.0, "subtitle_en": text}])
    assert cues[0]["start"] == 1.0 and abs(cues[-1]["end"] - 7.0) < 1e-6
    assert srt_time(3723.5) == "01:02:03,500"


def test_ducking_lowers_music_only_under_voice():
    n = SR * 4
    voice = np.zeros(n, dtype=np.float32)
    voice[SR:2 * SR] = 0.3 * np.sin(np.linspace(0, 2000, SR))
    env = duck_envelope(voice, -14)
    assert env[int(0.3 * SR)] > 0.95          # before the voice: full level
    assert env[int(1.5 * SR)] < 0.25          # during: about -14 dB (0.2)
    assert env[int(3.8 * SR)] > 0.9           # recovered after release


def test_cue_envelope_follows_levels(sb):
    n = int(common.film_duration(sb) * SR)
    env = cue_envelope(sb, n)
    starts = common.shot_starts(sb)
    for c in sb["music"]["cues"]:
        i = int((starts[c["at_shot"]] + 2.0) * SR)
        assert abs(env[i] - c["level"]) < 1e-3


def test_consent_gate_blocks_real_person_without_record(sb, tmp_path, monkeypatch):
    bad = copy.deepcopy(sb)
    bad["characters"][0]["real_person"] = True
    assert any("no consent_id" in p for p in semantic_checks(bad))
    bad["characters"][0]["consent_id"] = "C07"
    ethics = tmp_path / "ETHICS.md"
    monkeypatch.setattr(common, "ROOT", tmp_path)
    ethics.write_text("| C07 | TODO grandmother |\n", encoding="utf-8")
    assert any("TODO template" in p for p in semantic_checks(bad))
    ethics.write_text("| C07 | my grandmother, via my mother | story + likeness | voice note | 2026-11-24 | post | ask me |\n", encoding="utf-8")
    assert not semantic_checks(bad)


def test_music_chosen_must_exist(sb):
    bad = copy.deepcopy(sb)
    bad["music"]["candidates"], bad["music"]["chosen"] = 2, 3
    assert any("music.chosen" in p for p in semantic_checks(bad))


def test_cloudflare_base64_response(tmp_path, monkeypatch):
    import base64
    import io

    from PIL import Image

    from pipeline import keyframes

    buf = io.BytesIO()
    Image.new("RGB", (512, 512), "red").save(buf, "JPEG")

    class R:
        status_code = 200
        headers = {"content-type": "application/json"}

        def json(self):
            return {"result": {"image": base64.b64encode(buf.getvalue()).decode()}}

    monkeypatch.setenv("CF_ACCOUNT_ID", "a")
    monkeypatch.setenv("CF_API_TOKEN", "t")
    monkeypatch.setattr(keyframes.requests, "post", lambda *a, **k: R())
    out = tmp_path / "k.png"
    res = keyframes.cloudflare(out=out, prompt="p", seed=3)
    assert res.provider == "cloudflare" and Image.open(out).size == (keyframes.MASTER, keyframes.MASTER)


def test_rate_limit_hint_is_honoured():
    err = common.classify_http(402, "Free limit reached. Retry after 37s, or get a key")
    assert isinstance(err, common.RateLimited) and err.retry_after >= 37
    assert isinstance(common.classify_http(429, "quota exceeded"), QuotaError)


def test_script_schema_errors_detects_bad_draft(sb):
    from pipeline.script import schema_errors

    assert schema_errors(sb) == []
    bad = copy.deepcopy(sb)
    del bad["shots"][0]["purpose"]
    assert any("purpose" in e for e in schema_errors(bad))
