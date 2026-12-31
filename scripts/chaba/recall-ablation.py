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
import time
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

# Canonical-doc prior (OPS-3812, 2026-12-31): the corpus is dominated by
# thousands of small kanban card files that are keyword-dense and win the
# filename boost, so canonical SSOT declarations (ssot.jobs.yml,
# ssot.kanban.yml, ...) rank 40-1000+ on "where is X documented" questions
# while the answer file sits in the corpus. Golden-set audit: ZERO cases
# expect a card/archive file — cards are ephemeral workflow state, SSOT
# files are the durable answer. Prior multiplies the file score.
PRIOR_CANONICAL = 4.0     # ssot.*.yml anywhere + infrastructure/
PRIOR_DEFAULT = 1.0
PRIOR_JOBS = 0.5          # dated job reports under */jobs/
PRIOR_EPHEMERAL = 0.10    # kanban cards, card-archive, */archive/*


def _path_prior(p) -> float:
    s = str(p)
    name = p.name.lower()
    if "/kanban/cards" in s or "card-archive" in s or "/archive/" in s:
        return PRIOR_EPHEMERAL
    if name.startswith("ssot.") or "/infrastructure/" in s:
        return PRIOR_CANONICAL
    if "/jobs/" in s:
        return PRIOR_JOBS
    return PRIOR_DEFAULT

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


def _norm_token(t: str) -> str:
    """Hyphen/underscore equivalence: YAML keys use underscores
    (board_api:) while questions use hyphens (board-api) — without
    normalization the substring match silently misses key hits
    (MEM-3346, 2026-12-25)."""
    return t.replace("-", "_")


def cached_chunks(p: Path) -> list[str]:
    key = str(p)
    if key not in _CHUNK_CACHE:
        _CHUNK_CACHE[key] = chunk_text(
            read_text(p).lower().replace("-", "_"))
    return _CHUNK_CACHE[key]


def distilled_files() -> list[Path]:
    """Distilled/draft memory notes: an exported snapshot dir when present,
    else the draft inbox in this checkout."""
    base = DISTILLED if DISTILLED.is_dir() else DISTILLED_REPO
    return sorted(p for p in base.rglob("*.md") if p.is_file()) if base.is_dir() else []


def rank_l2(question: str, files: list[Path]) -> list[Path]:
    return _rank(question, files)


def chunk_text(text: str) -> list[str]:
    """Split a document into retrieval chunks: YAML at top-level keys,
    markdown at headings, anything else at blank lines. Chunk-level scoring
    measurably beats whole-file scoring on the golden set (2026-12-06:
    L2 top-5 0.222 -> 0.389, top-1 0.111 -> 0.167) because one long file
    dilutes a term that is concentrated in one section."""
    parts = re.split(r"\n(?=[A-Za-z_][\w.-]*:)", text)
    if len(parts) < 2:
        parts = re.split(r"\n(?=#{1,3} )", text)
    if len(parts) < 2:
        parts = re.split(r"\n\s*\n", text)
    return [p for p in parts if p.strip()]


def _rank(question: str, files: list[Path]) -> list[Path]:
    """BM25-lite, chunk-level, with a filename boost.

    Deliberately simple and deterministic: this is the baseline retriever
    the layers are measured against, not a production ranker.
    """
    import math
    qs = [_norm_token(t) for t in terms(question)]
    if not qs:
        return []
    docs = []
    for p in files:
        cs = cached_chunks(p)
        hit_chunks = [c for c in cs if any(q in c for q in qs)]
        if hit_chunks:
            docs.append((p, hit_chunks))
    n = len(docs)
    if not n:
        return []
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
        dl = len(text.split())
        out = 0.0
        for q in qs:
            tf = text.count(q)
            if not tf:
                continue
            idf = math.log(1 + (n - df[q] + 0.5) / (df[q] + 0.5))
            out += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
        return out

    scored = []
    for p, chunks in docs:
        best = max(score(c) for c in chunks)
        best += 5.0 * sum(1 for q in qs
                          if q in _norm_token(p.name.lower()))
        best *= _path_prior(p)
        if best:
            scored.append((best, str(p), p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [p for _, _, p in scored]


def validate_golden(golden: dict) -> list[str]:
    """Golden-set rot guard: every expect_ref must exist and contain every
    expect_term. no_answer cases carry expect_ref: null + distractor_terms
    instead. Returns a list of problems (empty = healthy)."""
    problems = []
    for c in golden.get("cases") or []:
        if c.get("no_answer"):
            if not c.get("distractor_terms"):
                problems.append(f"{c['id']}: no_answer case needs distractor_terms")
            continue
        ref = Path(c["expect_ref"])
        if not ref.is_file():
            problems.append(f"{c['id']}: ref missing: {ref}")
            continue
        text = read_text(ref).lower()
        for t in c.get("expect_terms") or []:
            if t.lower() not in text:
                problems.append(f"{c['id']}: term {t!r} not in {ref}")
    return problems


def mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return round(s[i], 3)


def bootstrap_ci(rows: list[dict], arm: str, metric: str,
                 iters: int, seed: int) -> list[float] | None:
    """Percentile bootstrap CI over cases for one arm metric.
    Deterministic: fixed seed, so the same golden set always yields the
    same interval (no LLM anywhere in this harness)."""
    import random
    vals = []
    n = len(rows)
    if not n or iters <= 0:
        return None
    rng = random.Random(seed)

    def val(r):
        m = r.get("arms", {}).get(arm) or {}
        if metric == "recall5":
            return m.get("r5") or 0.0
        if metric == "mrr":
            return m.get("mrr") or 0.0
        if metric == "fcr":
            return 1.0 if m.get("confident") else 0.0
        return 0.0

    for _ in range(iters):
        sample = [rows[rng.randrange(n)] for _ in range(n)]
        vals.append(sum(val(r) for r in sample) / n)
    vals.sort()
    return [round(vals[int(0.025 * iters)], 3), round(vals[int(0.975 * iters)], 3)]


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
    ap.add_argument("--candidate-context", default=None,
                    help="alternate rendered L0 (candidate arm C) — e.g. a "
                         "render-memory.py output under a candidate config")
    ap.add_argument("--boot", type=int, default=2000,
                    help="bootstrap iterations for CIs (0 disables; deterministic seed)")
    ap.add_argument("--boot-seed", type=int, default=20261208)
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
    answerable = [c for c in cases if not c.get("no_answer")]
    unanswerable = [c for c in cases if c.get("no_answer")]
    if a.tune:
        global BM25_K1, BM25_B
        files = corpus_files()
        tune_cases = [c for c in answerable
                      if (c.get("split") or "tune") == "tune"]
        held = [c for c in answerable if c.get("split") == "heldout"]

        def score_split(cs):
            hits = 0
            for c in cs:
                ranked = rank_l2(c["question"], files)
                r = next((i + 1 for i, p in enumerate(ranked)
                          if str(p).endswith(c["expect_ref"])
                          or p.name == Path(c["expect_ref"]).name), None)
                hits += 1 if (r is not None and r <= a.top) else 0
            return round(hits / max(1, len(cs)), 3)

        def_k1, def_b = BM25_K1, BM25_B
        grid = []
        for k1 in (0.9, 1.2, 1.6, 2.0):
            for b in (0.3, 0.5, 0.75, 0.9):
                BM25_K1, BM25_B = k1, b
                grid.append(((k1, b), score_split(tune_cases)))
        grid.sort(key=lambda x: (-x[1], x[0]))
        lines = [f"tuned on {len(tune_cases)} cases, heldout {len(held)}"]
        for (k1, b), sc in grid[:5]:
            lines.append(f"  k1={k1} b={b}: tune L2 hit {sc}")
        default_sc = dict(grid).get((def_k1, def_b))
        if grid[0][1] > (default_sc or 0):
            BM25_K1, BM25_B = grid[0][0]
            lines.append(f"adopted k1={BM25_K1} b={BM25_B} "
                         f"(beats default k1={def_k1} b={def_b} at {default_sc})")
        else:
            BM25_K1, BM25_B = def_k1, def_b
            lines.append(f"kept defaults k1={BM25_K1} b={BM25_B} "
                         f"(best {grid[0][0]} ties at {grid[0][1]}, no gain)")
        lines.append(f"heldout L2 hit: {score_split(held)}")
        text = "\n".join(lines)
        print(text)
        if a.md:
            Path(a.md).parent.mkdir(parents=True, exist_ok=True)
            Path(a.md).write_text(text + "\n", encoding="utf-8")
        return 0
    ctx_path = Path(a.context)
    rep_path = Path(a.report)
    cand_path = Path(a.candidate_context) if a.candidate_context else None
    ctx = read_text(ctx_path)
    rep = read_text(rep_path)
    cand_ctx = read_text(cand_path) if cand_path else ""
    files = corpus_files()
    d_files = distilled_files()

    def arm_metrics(hit, rank, chars, lat_ms, stale, confident=None):
        """hit/rank are None on no_answer cases (confident used instead)."""
        m = {"hit": hit, "rank": rank, "chars": chars,
             "lat_ms": round(lat_ms, 3), "stale": stale,
             "confident": confident}
        if hit is None:
            return m
        m["r1"] = 1.0 if (rank is not None and rank <= 1) or (
            rank is None and hit) else 0.0
        m["r5"] = 1.0 if (rank is not None and rank <= a.top) or (
            rank is None and hit) else 0.0
        m["mrr"] = round(1.0 / rank, 4) if (rank is not None and rank <= a.top) \
            else (1.0 if (rank is None and hit) else 0.0)
        return m

    rows = []
    for c in cases:
        noans = bool(c.get("no_answer"))
        ref = c.get("expect_ref")
        want = c.get("expect_terms") or []
        dt = [t.lower() for t in (c.get("distractor_terms") or [])]
        ref_mt = mtime(REPO / ref) if ref else 0.0

        t = time.perf_counter()
        ranked = rank_l2(c["question"], files)
        t_l2 = (time.perf_counter() - t) * 1000
        rank = None
        hit_files = []
        if ref:
            rank = next((i + 1 for i, p in enumerate(ranked)
                         if str(p).endswith(ref)
                         or p.name == Path(ref).name), None)
            hit_files = [ranked[rank - 1]] if (rank and rank <= a.top) else []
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
        l2_chars = sum(len(read_text(p)) for p in top)

        t = time.perf_counter()
        d_ranked = _rank(c["question"], d_files)
        d_top = d_ranked[:a.top]
        d_hit_files = [p for p in d_top
                       if ref and hit_ref(read_text(p), ref, want)]
        d_rank = next((i + 1 for i, p in enumerate(d_top)
                        if ref and hit_ref(read_text(p), ref, want)), None)
        t_d = (time.perf_counter() - t) * 1000
        d_chars = sum(len(read_text(p)) for p in d_top)

        t = time.perf_counter()
        l0_hit = bool(ctx) and (not noans) and hit_ref(ctx, ref, want)
        t_l0 = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        l1_hit = bool(rep) and (not noans) and hit_ref(rep, ref, want)
        t_l1 = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        c_hit = bool(cand_ctx) and (not noans) and hit_ref(cand_ctx, ref, want)
        t_c = (time.perf_counter() - t) * 1000

        # staleness: an arm's hit is stale when every artifact that could
        # have answered it is older than the canonical ref's last edit.
        # L2 is n/a — the surfaced file IS the canonical ref (fresh by
        # construction); report None so it is excluded from the rate.
        def stale_of(hits_paths):
            if not hits_paths:
                return None
            return all(mtime(p) < ref_mt for p in hits_paths)

        arms = {}
        if noans:
            arms["L0"] = {"confident": bool(ctx) and bool(dt)
                          and all(t_ in ctx.lower() for t_ in dt)}
            arms["L1"] = {"confident": bool(rep) and bool(dt)
                          and all(t_ in rep.lower() for t_ in dt)}
            if cand_path:
                arms["C"] = {"confident": bool(cand_ctx) and bool(dt)
                             and all(t_ in cand_ctx.lower() for t_ in dt)}
            arms["L2"] = {"confident": bool(top) and bool(dt)
                          and all(t_ in read_text(top[0]).lower() for t_ in dt)}
            arms["D"] = {"confident": bool(d_top) and bool(dt)
                         and all(t_ in read_text(d_top[0]).lower()
                                 for t_ in dt)}
        else:
            l2_hit = rank is not None and rank <= a.top
            arms["L0"] = arm_metrics(
                l0_hit, None, len(ctx), t_l0,
                stale_of([ctx_path]) if l0_hit else None)
            arms["L1"] = arm_metrics(
                l1_hit, None, len(rep), t_l1,
                stale_of([rep_path]) if l1_hit else None)
            if cand_path:
                arms["C"] = arm_metrics(
                    c_hit, None, len(cand_ctx), t_c,
                    stale_of([cand_path]) if c_hit else None)
            arms["L2"] = arm_metrics(
                l2_hit, rank, l2_chars, t_l2,
                False if l2_hit else None)   # corpus file == canonical ref
            arms["D"] = arm_metrics(
                bool(d_hit_files), d_rank, d_chars, t_d,
                stale_of(d_hit_files) if d_hit_files else None)
            # per-combo hitter paths: staleness = every artifact that could
            # have answered is older than the canonical ref's last edit
            # (L2 hit files ARE the ref -> fresh by construction).
            def combo_paths(name):
                paths = []
                if name in ("L01", "L012", "L012D"):
                    if l0_hit:
                        paths.append(ctx_path)
                    if l1_hit:
                        paths.append(rep_path)
                if name in ("L012", "L012D", "router") and l2_hit:
                    paths.extend(hit_files)
                if name == "L012D":
                    paths.extend(d_hit_files)
                return paths

            combo_hits = {
                "L01": l0_hit or l1_hit,
                "L012": l0_hit or l1_hit or l2_hit,
                "L012D": l0_hit or l1_hit or l2_hit or bool(d_hit_files),
                "router": l0_hit or l2_hit,
            }
            for name, hit in combo_hits.items():
                crank = None
                if name == "router":
                    crank = 1 if l0_hit else rank
                elif name == "L012":
                    cands = [r for r in (1 if l0_hit else None,
                                         1 if l1_hit else None, rank) if r]
                    crank = min(cands) if cands else None
                elif name == "L012D":
                    cands = [r for r in (1 if l0_hit else None,
                                         1 if l1_hit else None,
                                         rank, d_rank) if r]
                    crank = min(cands) if cands else None
                elif name == "L01":
                    crank = 1 if (l0_hit or l1_hit) else None
                combo_chars = {"L01": len(ctx) + len(rep),
                               "L012": len(ctx) + len(rep) + snippet_chars,
                               "L012D": len(ctx) + len(rep) + snippet_chars + d_chars,
                               "router": len(ctx) + (0 if l0_hit else snippet_chars)}[name]
                arms[name] = arm_metrics(
                    hit, crank, combo_chars, 0.001,
                    stale_of(combo_paths(name)) if hit else None)
        if noans:
            base_conf = {k: arms[k]["confident"] for k in ("L0", "L1", "L2", "D")}
            if "C" in arms:
                base_conf["C"] = arms["C"]["confident"]
            arms["L01"] = {"confident": base_conf["L0"] or base_conf["L1"]}
            arms["L012"] = {"confident": (base_conf["L0"] or base_conf["L1"]
                                          or base_conf["L2"])}
            arms["L012D"] = {"confident": (base_conf["L0"] or base_conf["L1"]
                                           or base_conf["L2"] or base_conf["D"])}
            arms["router"] = {"confident": base_conf["L2"]}

        rows.append({
            "id": c["id"],
            "split": c.get("split") or "tune",
            "no_answer": noans,
            "question": c["question"],
            "expect_ref": ref,
            "arms": arms,
            # backward-compatible flat view used by older consumers
            "L0": bool(arms.get("L0", {}).get("hit")),
            "L1": bool(arms.get("L1", {}).get("hit")),
            "L2": bool(arms.get("L2", {}).get("hit")),
            "D": bool(arms.get("D", {}).get("hit")),
            "L2_rank": rank,
            "router": bool(arms.get("router", {}).get("hit")),
            "chars": {"L0": len(ctx), "L1": len(rep), "L2": l2_chars,
                      "L2_snippet": snippet_chars},
        })

    ans_rows = [r for r in rows if not r["no_answer"]]
    unans_rows = [r for r in rows if r["no_answer"]]
    arm_names = sorted({a for r in rows for a in r["arms"]})

    def agg_arm(arm):
        hits = [r["arms"][arm] for r in ans_rows if arm in r["arms"]]
        unc = [r["arms"][arm] for r in unans_rows if arm in r["arms"]]
        n = len(hits)
        lat = [m["lat_ms"] for m in hits]
        stale_hits = [m for m in hits if m.get("stale")]
        out = {
            "n": n,
            "recall_at_1": round(sum(m["r1"] for m in hits) / n, 3) if n else None,
            "recall_at_5": round(sum(m["r5"] for m in hits) / n, 3) if n else None,
            "mrr": round(sum(m["mrr"] for m in hits) / n, 3) if n else None,
            "avg_chars": round(sum(m["chars"] for m in hits) / n) if n else None,
            "chars_per_hit": (round(sum(m["chars"] for m in hits) /
                                     max(1, sum(m["hit"] for m in hits)))
                              if n and any(m["hit"] for m in hits) else None),
            "latency_ms_p50": _pct(lat, 0.5),
            "latency_ms_p95": _pct(lat, 0.95),
            "stale_rate": (round(sum(1 for m in stale_hits) /
                                 max(1, sum(1 for m in hits if m.get("stale") is not None)), 3)
                           if any(m.get("stale") is not None for m in hits) else None),
            "unanswerable_n": len(unc),
            "false_confident_rate": (round(sum(1 for m in unc if m.get("confident")) /
                                           len(unc), 3) if unc else None),
        }
        if a.boot and n:
            out["recall5_ci95"] = bootstrap_ci(ans_rows, arm, "recall5",
                                               a.boot, a.boot_seed)
            out["mrr_ci95"] = bootstrap_ci(ans_rows, arm, "mrr",
                                           a.boot, a.boot_seed)
        if a.boot and unc:
            out["fcr_ci95"] = bootstrap_ci(unans_rows, arm, "fcr",
                                           a.boot, a.boot_seed)
        return out

    arm_stats = {arm: agg_arm(arm) for arm in arm_names}

    n = len(ans_rows)
    summary = {
        "as_of": str(golden.get("as_of")),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cases": len(rows),
        "answerable": n,
        "unanswerable": len(unans_rows),
        "splits": {sp: sum(1 for r in ans_rows if r["split"] == sp)
                   for sp in ("tune", "heldout")},
        "arms": arm_stats,
        "hit_rate": {arm: arm_stats[arm]["recall_at_5"]
                     for arm in ("L0", "L1", "L2", "D") if arm in arm_stats},
        "hit_rate_split": {
            sp: {arm: (round(sum(r["arms"][arm]["r5"] for r in ans_rows
                                 if r["split"] == sp and arm in r["arms"]) /
                            max(1, sum(1 for r in ans_rows
                                       if r["split"] == sp)), 3))
                 for arm in ("L0", "L2", "router") if arm in arm_stats}
            for sp in ("tune", "heldout")},
        "router_avg_chars": (round(
            sum(r["arms"]["router"]["chars"] for r in ans_rows) / n) if n else None),
        "union_L0_L1_L2_D": (round(sum(1 for r in ans_rows
                                      if r["arms"].get("L012D", {}).get("hit")) / n, 3)
                             if n else None),
        "marginal_D_over_L0": (round(sum(1 for r in ans_rows
                                        if r["arms"].get("D", {}).get("hit")
                                        and not r["arms"].get("L0", {}).get("hit")) / n, 3)
                               if n else None),
        "distilled_notes": len(d_files),
        "median_rank_L2": (lambda rs: rs[len(rs) // 2] if rs else None)(
            sorted(r["L2_rank"] for r in ans_rows if r["L2_rank"])),
        "payload_chars": {arm: (rows[0]["chars"][arm] if rows else None)
                          for arm in ("L0", "L1", "L2", "L2_snippet")},
        "context_rendered": bool(ctx),
        "report_present": bool(rep),
        "candidate_rendered": bool(cand_ctx),
        "llm_arms": "none — all arms are deterministic retrievers; "
                    "seeds apply only to LLM-judge runs (recall-judge.py)",
    }

    md = [f"# Recall ablation ({summary['as_of']})", "",
          f"Cases: {len(rows)} ({n} answerable, {len(unans_rows)} no-answer) | "
          f"L0 rendered: {summary['context_rendered']} | "
          f"report present: {summary['report_present']} | "
          f"candidate: {summary['candidate_rendered']}", "",
          "| arm | n | R@1 | R@5 [CI95] | MRR | avg chars | chars/hit | "
          "p50 ms | stale | FCR |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for arm in arm_names:
        s = arm_stats[arm]
        ci = f"[{s['recall5_ci95'][0]}–{s['recall5_ci95'][1]}]" \
            if s.get("recall5_ci95") else "-"
        md.append(
            f"| {arm} | {s['n']} | {s['recall_at_1']} | {s['recall_at_5']} {ci} | "
            f"{s['mrr']} | {s['avg_chars']} | {s['chars_per_hit']} | "
            f"{s['latency_ms_p50']} | {s['stale_rate']} | "
            f"{s['false_confident_rate']} |")
    md += ["",
           f"Union L0+L1+L2+D: {summary['union_L0_L1_L2_D']} | "
           f"marginal D over L0: {summary['marginal_D_over_L0']} | "
           f"distilled notes: {summary['distilled_notes']}",
           f"Payload chars: L0={summary['payload_chars']['L0']} "
           f"L1={summary['payload_chars']['L1']} "
           f"L2(top-{a.top})={summary['payload_chars']['L2']} "
           f"snippet={summary['payload_chars']['L2_snippet']}",
           "",
           "| case | L0 | L1 | L2 | D | C | L2 rank |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["no_answer"]:
            marks = " ".join(f"{arm}=conf" for arm, m in r["arms"].items()
                             if m.get("confident")) or "all abstain"
            md.append(f"| {r['id']} (no-answer) | {marks} | - | - | - | - | - |")
        else:
            md.append(f"| {r['id']} | {'hit' if r['L0'] else '-'} | "
                      f"{'hit' if r['L1'] else '-'} | {'hit' if r['L2'] else '-'} | "
                      f"{'hit' if r['D'] else '-'} | "
                      f"{'hit' if r['arms'].get('C', {}).get('hit') else '-'} | "
                      f"{r['L2_rank'] or '-'} |")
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
