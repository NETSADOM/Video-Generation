"""One command for the whole film:

    python -m pipeline.run                         # every stage, cached where nothing changed
    python -m pipeline.run --shots s03 --force     # regenerate one shot end to end
    python -m pipeline.run --stages narration assemble
    python -m pipeline.run --mode radio            # Phase 1 radio cut: voice + placeholder music on black
    python -m pipeline.run --mode animatic         # the same over keyframe stills
    python -m pipeline.run --validate              # check storyboard.json and stop
"""
from __future__ import annotations

import argparse
import time

from . import assemble, keyframes, music, narration, shots
from .common import RUN_ID, film_duration, load_storyboard, say

STAGES = {"keyframes": keyframes.run, "shots": shots.run, "music": music.run, "narration": narration.run}
ORDER = ["keyframes", "shots", "music", "narration", "assemble"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--storyboard", default="storyboard.json")
    ap.add_argument("--stages", nargs="*", choices=ORDER, default=ORDER)
    ap.add_argument("--shots", nargs="*", help="limit generation stages to these shot ids")
    ap.add_argument("--force", action="store_true", help="ignore the cache for the selected shots/stages")
    ap.add_argument("--mode", choices=["final", "animatic", "radio"], default="final")
    ap.add_argument("--validate", action="store_true")
    a = ap.parse_args()

    sb = load_storyboard(a.storyboard)
    say(f"storyboard ok: '{sb['title']}', {len(sb['shots'])} shots, {film_duration(sb):.0f}s, run {RUN_ID}")
    if a.validate:
        return
    stages = [s for s in ORDER if s in a.stages]
    if a.mode == "animatic":  # the prototype needs no moving shots
        stages = [s for s in stages if s != "shots"]
    if a.mode == "radio":  # the radio cut needs no pictures at all
        stages = [s for s in stages if s not in ("keyframes", "shots")]
    t0 = time.perf_counter()
    for st in stages:
        if st == "assemble":
            # assembly always covers the whole film; its per-shot segments are cached separately
            assemble.run(sb, None, False, a.mode)
        elif st == "music":
            music.run(sb, None, a.force and not a.shots)  # the score is film-wide, not per shot
        else:
            STAGES[st](sb, a.shots, a.force)
    say(f"done in {time.perf_counter() - t0:.0f}s - see runs.jsonl (run_id={RUN_ID})")


if __name__ == "__main__":
    main()
