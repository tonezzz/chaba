#!/usr/bin/env python3
"""Summarize eval_algo_arms.py outputs: recall table + per-query Jaccard
between each algorithm's top-k keys and flat's (from eval perQuery detail
and/or drift-*.json vector-search dumps)."""
import json
import sys
from pathlib import Path


def keys_of(pq_entry):
    """Extract returned keys from a perQuery entry (shape-tolerant)."""
    for k in ("returnedKeys", "keys", "results", "hits", "documents"):
        v = pq_entry.get(k)
        if isinstance(v, list) and v:
            out = []
            for it in v:
                if isinstance(it, str):
                    out.append(it)
                elif isinstance(it, dict):
                    out.append(it.get("key") or (it.get("document") or {}).get("key"))
            return [x for x in out if x]
    return []


def jaccard(a, b):
    a, b = set(a), set(b)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b) if (a | b) else 0.0


def main():
    outdirs = [Path(p) for p in sys.argv[1:]] or [Path(".")]
    # collect eval-*.json
    evals = {}
    for d in outdirs:
        for f in sorted(d.glob("eval-*.json")):
            if "summary" in f.name:
                continue
            data = json.loads(f.read_text())
            evals[(data.get("rep", 0), data["collection"])] = data

    # recall table per rep
    reps = sorted({r for r, _ in evals})
    colls = sorted({c for _, c in evals})
    for rep in reps:
        print(f"\n=== rep {rep} ===")
        for coll in colls:
            data = evals.get((rep, coll))
            if not data:
                continue
            print(f"-- {coll} ({data['queries']} queries)")
            for row in data["results"]:
                print(f"   {row['config']:22s} r@{data['k']}={row.get('recallAtK')} "
                      f"ndcg={row.get('ndcgAtK')} mrr={row.get('mrr')} "
                      f"p50={row.get('p50Ms')}ms" +
                      (f" ERR={row['error']}" if row.get("error") else ""))

    # Jaccard vs flat from perQuery
    print("\n=== top-k Jaccard vs flat (perQuery) ===")
    for (rep, coll), data in sorted(evals.items()):
        by_cfg = {r["config"]: r for r in data["results"]}
        flat = by_cfg.get("vector/flat", {}).get("perQuery") or []
        if not flat:
            continue
        flat_keys = [set(keys_of(q)) for q in flat]
        for cfg, row in by_cfg.items():
            if cfg == "vector/flat" or "perQuery" not in row:
                continue
            pqs = row["perQuery"]
            jacs = []
            for i, q in enumerate(pqs[:len(flat_keys)]):
                ks = keys_of(q)
                if ks:
                    jacs.append(jaccard(flat_keys[i], set(ks)))
            if jacs:
                print(f"rep{rep} {coll} {cfg:16s} meanJ={sum(jacs)/len(jacs):.3f} "
                      f"min={min(jacs):.3f} n={len(jacs)}")

    # drift-*.json (vector-search top-k with scores)
    for d in outdirs:
        for f in sorted(d.glob("drift-*.json")):
            print(f"\n=== {f} ===")
            data = json.loads(f.read_text())
            for qid, q in data.items():
                algos = q["algos"]
                fk = {h["key"] for h in algos.get("flat", []) if h.get("key")}
                fs = {h["key"]: h.get("score") for h in algos.get("flat", [])}
                parts = [f"{qid}:"]
                for algo, hits in algos.items():
                    if algo == "flat":
                        continue
                    keys = {h["key"] for h in hits if h.get("key")}
                    jac = jaccard(fk, keys)
                    deltas = [abs((h.get("score") or 0) - (fs.get(h["key"]) or 0))
                              for h in hits if h.get("key") in fs]
                    md = sum(deltas) / len(deltas) if deltas else None
                    parts.append(f"{algo}:J={jac:.2f}"
                                 + (f" dS={md:.4f}" if md is not None else ""))
                print("  " + " | ".join(parts))


if __name__ == "__main__":
    main()
