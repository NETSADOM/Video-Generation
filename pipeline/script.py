"""Stage 0 - script: a story in plain words -> a draft storyboard, and English lines -> narration language.

    python -m pipeline.script draft --story story.md          # -> storyboard.draft.json (review, then copy over)
    python -m pipeline.script translate --to am-ET            # -> storyboard.am-ET.json with narration.text filled

The model writes JSON, and the schema is the judge. Invalid drafts are sent back with the
validator's exact errors, up to 3 times. Outputs never overwrite storyboard.json:
a human reads them first, especially the translation, which a fluent speaker should check.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path

from .common import (
    ROOT, SCHEMA, NotConfigured, ProviderError, Result, TransientError, classify_http, fingerprint,
    load_storyboard, run_chain, say, semantic_checks,
)

OUTDIR = ROOT / "outputs" / "script"


def _gemini(prompt: str, temperature: float = 0.7) -> tuple[str, str]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise NotConfigured("GEMINI_API_KEY not set")
    from google import genai
    from google.genai import errors, types

    model = os.environ.get("GEMINI_TEXT_MODEL", "gemini-2.5-flash")
    try:
        resp = genai.Client(api_key=key).models.generate_content(
            model=model, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=temperature))
    except errors.APIError as e:
        raise classify_http(e.code or 500, str(e)) from e
    if not resp.text:
        raise TransientError("empty response")
    return resp.text, model


def schema_errors(sb: dict) -> list[str]:
    import jsonschema

    v = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    errs = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in v.iter_errors(sb)]
    return errs or semantic_checks(sb)


# ---------------------------------------------------------------------- providers
def gemini_draft(*, out: Path, story: str, audience: str, language: str, **_) -> Result:
    schema = SCHEMA.read_text(encoding="utf-8")
    example = (ROOT / "storyboard.json").read_text(encoding="utf-8")
    base = (
        "You are a documentary director. Turn this family story into a storyboard for a 60-90 second "
        "vertical-first short film. 8-12 shots; every shot needs a concrete `purpose`. Keep the main character's "
        "physical description identical in `characters`. Narration in first person, short spoken sentences. "
        f"narration.text in {language}; subtitle_en is its English meaning. Do not invent facts that are not in the story; "
        "where a detail is missing, keep the image general.\n"
        f"Audience: {audience}\n\nJSON Schema (must validate):\n{schema}\n\nExample of a valid storyboard:\n{example}\n\n"
        f"STORY:\n{story}\n\nReturn only the JSON storyboard."
    )
    prompt, attempts, model = base, [], ""
    for i in range(3):
        text, model = _gemini(prompt)
        try:
            sb = json.loads(text)
            errs = schema_errors(sb)
        except json.JSONDecodeError as e:
            sb, errs = None, [f"not valid JSON: {e}"]
        attempts.append(len(errs))
        if not errs:
            out.write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")
            return Result("gemini_text", model, {"repair_rounds": i, "errors_per_round": attempts, "temperature": 0.7})
        say(f"    draft round {i + 1}: {len(errs)} schema errors, asking for a fix")
        prompt = base + "\n\nYour previous answer:\n" + text + "\n\nIt failed validation:\n- " + "\n- ".join(errs[:30]) + "\nReturn the corrected JSON only."
    err = ProviderError(f"draft still invalid after 3 rounds: {attempts}")
    err.retryable = False
    raise err


def gemini_translate(*, out: Path, sb: dict, target: str, **_) -> Result:
    lines = {s["id"]: s["narration"]["subtitle_en"] for s in sb["shots"] if s["narration"]["subtitle_en"].strip()}
    prompt = (
        f"Translate each line into {target} as spoken narration for a family film: natural, warm, the way an elder "
        "would say it aloud, not literal. Keep proverbs as the real proverb in that language if one exists, and "
        "say so in `notes`. Return JSON: {\"lines\": {shot_id: text}, \"notes\": {shot_id: note}}.\n\n"
        + json.dumps(lines, ensure_ascii=False, indent=1)
    )
    text, model = _gemini(prompt, temperature=0.3)
    data = json.loads(text)
    missing = set(lines) - set(data.get("lines", {}))
    if missing:
        raise TransientError(f"translation missing shots {sorted(missing)}")
    new = copy.deepcopy(sb)
    new["language"]["narration"] = target
    for s in new["shots"]:
        if s["id"] in lines:
            s["narration"]["text"] = data["lines"][s["id"]]
    out.write_text(json.dumps(new, indent=2, ensure_ascii=False), encoding="utf-8")
    (out.with_suffix(".notes.json")).write_text(json.dumps(data.get("notes", {}), indent=2, ensure_ascii=False), encoding="utf-8")
    return Result("gemini_text", model, {"target": target, "lines": len(lines), "temperature": 0.3})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draft")
    d.add_argument("--story", required=True, help="plain-text/markdown file with the story as the family tells it")
    d.add_argument("--audience", default="my family, watching on a phone")
    d.add_argument("--language", default="am-ET")
    t = sub.add_parser("translate")
    t.add_argument("--to", required=True, help="BCP-47 code, e.g. am-ET, om-ET, ti-ET, so-SO")
    t.add_argument("--storyboard", default=str(ROOT / "storyboard.json"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    OUTDIR.mkdir(parents=True, exist_ok=True)
    if a.cmd == "draft":
        story = Path(a.story).read_text(encoding="utf-8")
        out = ROOT / "storyboard.draft.json"
        fp = fingerprint("draft", story, a.audience, a.language, os.environ.get("GEMINI_TEXT_MODEL", ""))
        run_chain(stage="script", item="draft", chain=["gemini_text"], registry={"gemini_text": gemini_draft}, out=out,
                  fp=fp, force=a.force, story=story, audience=a.audience, language=a.language)
        say(f"wrote {out.name}: review it, then copy it over storyboard.json")
    else:
        sb = load_storyboard(a.storyboard)
        out = ROOT / f"storyboard.{a.to}.json"
        fp = fingerprint("translate", [s["narration"]["subtitle_en"] for s in sb["shots"]], a.to, os.environ.get("GEMINI_TEXT_MODEL", ""))
        run_chain(stage="script", item=f"translate_{a.to}", chain=["gemini_text"], registry={"gemini_text": gemini_translate},
                  out=out, fp=fp, force=a.force, sb=sb, target=a.to)
        say(f"wrote {out.name} (+ .notes.json): have a fluent speaker read every line before using it")


if __name__ == "__main__":
    main()
