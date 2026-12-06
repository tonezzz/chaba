#!/usr/bin/env python3
"""recall-ablation.py -- deterministic layer ablation over the recall golden set.

For every case in docs/ssot/chaba/recall-golden.yml, asks what each memory
layer alone would have surfaced:

  L0  the rendered context.md (what every session gets for free)
  L1  report.yml (the pull-only detail catalog)
  L2  keyword search over docs/ssot/**/*.yml (pull on demand)

A layer HITS a case when the expected ref (path or basename) or all
expected terms appear in that layer's payload; L2 hits when the expected
ref is in the top-k ranked files. Cost is the payload chars a reader would
have to carry (L0/L1: whole artifact; L2: the top-k files).

No LLM, no network: the same query always scores the same way, so a
regression means the memory corpus changed, not the model.

Usage:
  recall-ablation.py                      # markdown report
  recall-ablation.py --json out.json      # machine-readable
  recall-ablation.py --md out.md --top 5
Exit 0 always (it is a measurement, not a gate); use --fail-under L0=0.5
to gate a hit rate when wiring it into CI later.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
GOLDEN = REPO / "docs/ssot/chaba/recall-golden.yml"
CORPUS = REPO / "docs/ssot"
CONTEXT = Path.home() / ".local/share/chaba/context.md"
REPORT = Path.home() / ".local/share/chaba/report.yml"

STOP = set("""a an the is are was were be been of for to in on at by with from
what which who whom how where when why does do did can could should would
mean means host hosts run runs service services component declared find
use used using my we our you your it its this that these those there here
""".split())


def terms(question: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9_.-]+", question.lower())
            if t not in STOP and len(t) >= 3]


def read_text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def hit_ref(text: str, ref: str, want_terms: list[str]) -> bool:
    base = Path(ref).name
    if ref in text or base in text:
        return True
    low = text.lower()
    return all(t.lower() in low for t in want_terms)


def corpus_files() -> list[Path]:
    return sorted(p for p in CORPUS.rglob("*.yml") if p.is_file())


def rank_l2(question: str, files: list[Path]) -> list[Path]:
    qs = terms(question)
    scored = []
    for p in files:
        text = read_text(p).lower()
        if not text:
            continue
        score = 0
        name = p.name.lower()
        for t in qs:
            c = text.count(t)
            if c:
                score += min(c, 5)
            if t in name:
                score += 10
        if score:
            scored.append((score, str(p), p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [p for _, _, p in scored]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--context", default=str(CONTEXT))
    ap.add_argument("--report", default=str(REPORT))
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--json", default=None)
    ap.add_argument("--md", default=None)
    ap.add_argument("--fail-under", default=None,
                    help="e.g. L0=0.5 (arm=rate) -> exit 1 when below")
    a = ap.parse_args()

    golden = yaml.safe_load(Path(a.golden).read_text(encoding="utf-8"))
    cases = golden.get("cases") or []
    ctx = read_text(Path(a.context))
    rep = read_text(Path(a.report))
    files = corpus_files()

    rows = []
    for c in cases:
        ref = c["expect_ref"]
        want = c.get("expect_terms") or []
        ranked = rank_l2(c["question"], files)
        rank = next((i + 1 for i, p in enumerate(ranked)
                     if str(p).endswith(ref) or p.name == Path(ref).name), None)
        top = ranked[:a.top]
        rows.append({
            "id": c["id"],
            "question": c["question"],
            "expect_ref": ref,
            "L0": hit_ref(ctx, ref, want),
            "L1": hit_ref(rep, ref, want),
            "L2": rank is not None and rank <= a.top,
            "L2_rank": rank,
            "chars": {
                "L0": len(ctx),
                "L1": len(rep),
                "L2": sum(len(read_text(p)) for p in top),
            },
        })

    n = len(rows)
    summary = {
        "as_of": str(golden.get("as_of")),
        "cases": n,
        "hit_rate": {arm: (round(sum(r[arm] for r in rows) / n, 3) if n else None)
                     for arm in ("L0", "L1", "L2")},
        "median_rank_L2": sorted([r["L2_rank"] for r in rows if r["L2_rank"]])[n // 2]
        if n and any(r["L2_rank"] for r in rows) else None,
        "payload_chars": {arm: (rows[0]["chars"][arm] if rows else None)
                          for arm in ("L0", "L1", "L2")},
        "context_rendered": bool(ctx),
        "report_present": bool(rep),
    }

    md = [f"# Recall ablation ({summary['as_of']})", "",
          f"Cases: {n} | L0 rendered: {summary['context_rendered']} | "
          f"report present: {summary['report_present']}", "",
          "| case | L0 | L1 | L2 | L2 rank |", "|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['id']} | {'hit' if r['L0'] else '-'} | "
                  f"{'hit' if r['L1'] else '-'} | {'hit' if r['L2'] else '-'} | "
                  f"{r['L2_rank'] or '-'} |")
    md += ["", f"Hit rate: L0={summary['hit_rate']['L0']} "
               f"L1={summary['hit_rate']['L1']} L2={summary['hit_rate']['L2']}",
           f"Payload chars: L0={summary['payload_chars']['L0']} "
           f"L1={summary['payload_chars']['L1']} L2(top-{a.top})={summary['payload_chars']['L2']}"]
    md_text = "\n".join(md) + "\n"

    out = {"summary": summary, "cases": rows}
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(out, indent=2), encoding="utf-8")
    if a.md:
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text(md_text, encoding="utf-8")
    print(md_text, end="")

    if a.fail_under:
        arm, _, rate = a.fail_under.partition("=")
        got = summary["hit_rate"].get(arm)
        if got is None or got < float(rate):
            print(f"FAIL: {arm} hit rate {got} < {rate}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
