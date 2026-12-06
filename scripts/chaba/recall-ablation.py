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
DISTILLED = Path(os.environ.get("CHABA_DISTILLED_DIR")
                 or (Path.home() / ".local/share/chaba/distilled"))
DISTILLED_REPO = REPO / "docs/ada-memory/inbox"
CONTEXT = Path.home() / ".local/share/chaba/context.md"
REPORT = Path.home() / ".local/share/chaba/report.yml"

BM25_K1 = 1.2
BM25_B = 0.75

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


_CHUNK_CACHE: dict[str, list[str]] = {}
_DF_CACHE: dict[tuple, dict[str, int]] = {}
_AVGDL: dict[str, float] = {}


def cached_chunks(p: Path) -> list[str]:
    key = str(p)
    if key not in _CHUNK_CACHE:
        _CHUNK_CACHE[key] = chunk_text(read_text(p).lower())
    return _CHUNK_CACHE[key]


def distilled_files() -> list[Path]:
    """Distilled/draft memory notes: an exported snapshot dir when present,
    else the draft inbox in this checkout."""
    base = DISTILLED if DISTILLED.is_dir() else DISTILLED_REPO
    return sorted(p for p in base.rglob("*.md") if p.is_file()) if base.is_dir() else []


def rank_l2(question: str, files: list[Path]) -> list[Path]:
    return _rank(question, files)


def _rank(question: str, files: list[Path]) -> list[Path]:
    """BM25-lite over the SSOT corpus with a filename boost.

    Deliberately simple and deterministic: this is the baseline retriever
    the layers are measured against, not a production ranker.
    """
    import math
    qs = terms(question)
<<<<<<< Updated upstream
    if not qs:
        return []
    docs = []
    for p in files:
        cs = cached_chunks(p)
        hit_chunks = [c for c in cs if any(q in c for q in qs)]
        if hit_chunks:
            docs.append((p, hit_chunks))
=======
    docs = [(p, read_text(p).lower()) for p in files]
    docs = [(p, t) for p, t in docs if t]
>>>>>>> Stashed changes
    n = len(docs)
    if not n:
        return []
<<<<<<< Updated upstream
    all_chunks = [c for _, cs in docs for c in cs]
    avgdl = _AVGDL.get("v")
    if avgdl is None:
        avgdl = sum(len(c.split()) for c in all_chunks) / len(all_chunks) or 1
        _AVGDL["v"] = avgdl
    dkey = tuple(sorted(qs))
    df = _DF_CACHE.get(dkey)
    if df is None:
        df = {q: sum(1 for c in all_chunks if q in c) for q in qs}
        _DF_CACHE[dkey] = df

    k1, b = BM25_K1, BM25_B

    def score(text: str) -> float:
=======
    avgdl = sum(len(t.split()) for _, t in docs) / n or 1
    df = {q: sum(1 for _, t in docs if q in t) for q in qs}
    scored = []
    for p, text in docs:
>>>>>>> Stashed changes
        dl = len(text.split())
        score = 0.0
        for q in qs:
            tf = text.count(q)
            if not tf:
                continue
            idf = math.log(1 + (n - df[q] + 0.5) / (df[q] + 0.5))
<<<<<<< Updated upstream
            out += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
        return out

    scored = []
    for p, chunks in docs:
        best = max(score(c) for c in chunks)
        best += 5.0 * sum(1 for q in qs if q in p.name.lower())
        if best:
            scored.append((best, str(p), p))
=======
            score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * dl / avgdl))
        name = p.name.lower()
        score += 5.0 * sum(1 for q in qs if q in name)
        if score:
            scored.append((score, str(p), p))
>>>>>>> Stashed changes
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [p for _, _, p in scored]


def validate_golden(golden: dict) -> list[str]:
    """Golden-set rot guard: every expect_ref must exist and contain every
    expect_term. Returns a list of problems (empty = healthy)."""
    problems = []
    for c in golden.get("cases") or []:
        ref = Path(c["expect_ref"])
        if not ref.is_file():
            problems.append(f"{c['id']}: ref missing: {ref}")
            continue
        text = read_text(ref).lower()
        for t in c.get("expect_terms") or []:
            if t.lower() not in text:
                problems.append(f"{c['id']}: term {t!r} not in {ref}")
    return problems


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
    ap.add_argument("--tune", action="store_true",
                    help="grid BM25 k1/b on the tune split, then report heldout")
    ap.add_argument("--validate-golden", action="store_true",
                    help="only check the golden set is not rot (refs exist, terms present)")
    a = ap.parse_args()

    golden = yaml.safe_load(Path(a.golden).read_text(encoding="utf-8"))
    if a.validate_golden:
        problems = validate_golden(golden)
        for prob in problems:
            print(f"golden: {prob}", file=sys.stderr)
        print(f"golden: {len(golden.get('cases') or [])} case(s), "
              f"{len(problems)} problem(s)")
        return 1 if problems else 0
    cases = golden.get("cases") or []
    if a.tune:
        global BM25_K1, BM25_B
        files = corpus_files()
        tune_cases = [c for c in cases if (c.get("split") or "tune") == "tune"]
        held = [c for c in cases if c.get("split") == "heldout"]

        def score_split(cs):
            hits = 0
            for c in cs:
                ranked = rank_l2(c["question"], files)
                r = next((i + 1 for i, p in enumerate(ranked)
                          if str(p).endswith(c["expect_ref"])
                          or p.name == Path(c["expect_ref"]).name), None)
                hits += 1 if (r is not None and r <= a.top) else 0
            return round(hits / max(1, len(cs)), 3)

        grid = []
        for k1 in (0.9, 1.2, 1.6, 2.0):
            for b in (0.3, 0.5, 0.75, 0.9):
                BM25_K1, BM25_B = k1, b
                grid.append(((k1, b), score_split(tune_cases)))
        grid.sort(key=lambda x: (-x[1], x[0]))
        lines = [f"tuned on {len(tune_cases)} cases, heldout {len(held)}"]
        for (k1, b), sc in grid[:5]:
            lines.append(f"  k1={k1} b={b}: tune L2 hit {sc}")
        default_sc = dict(grid).get((BM25_K1, BM25_B))
        if grid[0][1] > (default_sc or 0):
            BM25_K1, BM25_B = grid[0][0]
            lines.append(f"adopted k1={BM25_K1} b={BM25_B} (beats default {default_sc})")
        else:
            lines.append(f"kept defaults k1={BM25_K1} b={BM25_B} "
                         f"(best {grid[0][0]} ties at {grid[0][1]}, no gain)")
        lines.append(f"heldout L2 hit: {score_split(held)}")
        text = "\n".join(lines)
        print(text)
        if a.md:
            Path(a.md).parent.mkdir(parents=True, exist_ok=True)
            Path(a.md).write_text(text + "\n", encoding="utf-8")
        return 0
    ctx = read_text(Path(a.context))
    rep = read_text(Path(a.report))
    files = corpus_files()
    d_files = distilled_files()

    rows = []
    for c in cases:
        ref = c["expect_ref"]
        want = c.get("expect_terms") or []
        ranked = rank_l2(c["question"], files)
        rank = next((i + 1 for i, p in enumerate(ranked)
                     if str(p).endswith(ref) or p.name == Path(ref).name), None)
        top = ranked[:a.top]
        # snippet payload: what a real retriever would return -- the best
        # matching chunk per top-k file, not the whole file
        qs = terms(c["question"])
        snippet_chars = 0
        for p in top:
            chunks = cached_chunks(p)
            if chunks:
                snippet_chars += len(max(
                    chunks, key=lambda ch: sum(1 for q in qs if q in ch)))
        d_ranked = _rank(c["question"], d_files)
        d_hit = any(hit_ref(read_text(p), ref, want)
                    for p in d_ranked[:a.top])
        rows.append({
            "id": c["id"],
            "split": c.get("split") or "tune",
            "question": c["question"],
            "expect_ref": ref,
            "L0": hit_ref(ctx, ref, want),
            "L1": hit_ref(rep, ref, want),
            "L2": rank is not None and rank <= a.top,
            "D": d_hit,
            "L2_rank": rank,
            "router": hit_ref(ctx, ref, want) or (rank is not None and rank <= a.top),
            "chars": {
                "L0": len(ctx),
                "L1": len(rep),
                "L2": sum(len(read_text(p)) for p in top),
                "L2_snippet": snippet_chars,
            },
        })

    n = len(rows)
    summary = {
        "as_of": str(golden.get("as_of")),
        "cases": n,
        "hit_rate": {arm: (round(sum(r[arm] for r in rows) / n, 3) if n else None)
                     for arm in ("L0", "L1", "L2", "D")},
        "hit_rate_split": {
            sp: {arm: (round(sum(r[arm] for r in rows if r["split"] == sp) /
                            max(1, sum(1 for r in rows if r["split"] == sp)), 3))
                 for arm in ("L0", "L2", "router")}
            for sp in ("tune", "heldout")},
        "router_avg_chars": (round(
            sum(r["chars"]["L0"] + (0 if r["L0"] else r["chars"]["L2"]) for r in rows) / n)
            if n else None),
        "router_avg_chars_snippet": (round(
            sum(r["chars"]["L0"] + (0 if r["L0"] else r["chars"]["L2_snippet"])
                for r in rows) / n) if n else None),
        "union_L0_L1_L2_D": (round(sum(1 for r in rows
                                      if r["L0"] or r["L1"] or r["L2"] or r["D"]) / n, 3)
                             if n else None),
        "marginal_D_over_L0": (round(sum(1 for r in rows
                                        if r["D"] and not r["L0"]) / n, 3) if n else None),
        "distilled_notes": len(d_files),
        "median_rank_L2": sorted([r["L2_rank"] for r in rows if r["L2_rank"]])[n // 2]
        if n and any(r["L2_rank"] for r in rows) else None,
        "payload_chars": {arm: (rows[0]["chars"][arm] if rows else None)
                          for arm in ("L0", "L1", "L2", "L2_snippet")},
        "context_rendered": bool(ctx),
        "report_present": bool(rep),
    }

    md = [f"# Recall ablation ({summary['as_of']})", "",
          f"Cases: {n} | L0 rendered: {summary['context_rendered']} | "
          f"report present: {summary['report_present']}", "",
          "| case | L0 | L1 | L2 | D | L2 rank |", "|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['id']} | {'hit' if r['L0'] else '-'} | "
                  f"{'hit' if r['L1'] else '-'} | {'hit' if r['L2'] else '-'} | "
                  f"{'hit' if r['D'] else '-'} | {r['L2_rank'] or '-'} |")
    md += ["", f"Hit rate: L0={summary['hit_rate']['L0']} "
               f"L1={summary['hit_rate']['L1']} L2={summary['hit_rate']['L2']} "
               f"D={summary['hit_rate']['D']} (distilled notes: {summary['distilled_notes']})",
           f"Union L0+L1+L2+D: {summary['union_L0_L1_L2_D']} | "
           f"marginal D over L0: {summary['marginal_D_over_L0']}",
           f"Router (L0, L2 on miss): {summary['hit_rate_split']['tune']['router']} tune / "
           f"{summary['hit_rate_split']['heldout']['router']} heldout, "
           f"avg {summary['router_avg_chars']} chars/case "
           f"({summary['router_avg_chars_snippet']} with snippet payload)",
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
