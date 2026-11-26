"""Summarise runs.jsonl into the per-stage table used in COSTS.md.

    python -m pipeline.report              # all runs
    python -m pipeline.report --run <id>   # one run
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict

from .common import RUNS


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run")
    a = ap.parse_args()
    rows = [json.loads(l) for l in RUNS.read_text(encoding="utf-8").splitlines() if l.strip()] if RUNS.exists() else []
    if a.run:
        rows = [r for r in rows if r.get("run_id") == a.run]
    groups: dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[(r.get("stage"), r.get("provider"), r.get("status"))].append(r)
    print("| stage | provider | status | calls | median latency s | total latency s | GPU min | cost USD (list-price equiv.) |")
    print("|---|---|---|---:|---:|---:|---:|---:|")
    for (stage, prov, status), rs in sorted(groups.items(), key=lambda kv: [str(x) for x in kv[0]]):
        lat = [r.get("latency_s", 0) or 0 for r in rs]
        gpu = sum(r.get("gpu_seconds", 0) or 0 for r in rs) / 60
        cost = sum(r.get("cost_usd", 0) or 0 for r in rs)
        print(f"| {stage} | {prov} | {status} | {len(rs)} | {statistics.median(lat):.1f} | {sum(lat):.1f} | {gpu:.1f} | {cost:.3f} |")
    errs = defaultdict(int)
    for r in rows:
        if r.get("status") == "error":
            errs[(r.get("provider"), r.get("error_type"))] += 1
    if errs:
        print("\nErrors by provider/type:")
        for (p, t), n in sorted(errs.items(), key=lambda kv: -kv[1]):
            print(f"  {p:16} {t:18} x{n}")


if __name__ == "__main__":
    main()
