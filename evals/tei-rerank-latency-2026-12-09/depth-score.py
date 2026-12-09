#!/usr/bin/env python3
"""depth-score.py — rerank-depth vs quality, rescored offline.

Uses scores-<arm>.json (full 30 per-pair scores saved by
latency-bench.py scores mode) + the same pools/qrels as the eval to
compute nDCG@10 / MRR / P@5 at candidate depths D in {5,10,15,20,25,30}.

At depth D the candidate set is dense pool[:D]; the reranker orders it
by score; output top-10 is scored against qrels — identical semantics
to the serving path, no re-inference needed (cross-encoder scores are
per-pair independent; TEI batching does not change them materially).

Usage: depth-score.py [--arm tei-con01] [--arm bge-server ...]
"""
import argparse
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVAL = HERE.parent / "tei-rerank-2026-12-08"
INP = HERE / "out" / "inputs"
DEPTHS = [5, 10, 15, 20, 25, 30]


def ndcg(ranked, relset, k=10):
    dcg = sum((1.0 if d in relset else 0.0) / math.log2(i + 2)
              for i, d in enumerate(ranked[:k]))
    n_rel = min(len(relset), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(n_rel))
    return dcg / idcg if idcg else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", action="append", required=True)
    a = ap.parse_args()

    queries = [json.loads(l) for l in open(EVAL / "queries50.jsonl")
               if l.strip()]
    hits = json.load(open(INP / "bge-hybrid-hits-20261125-144348.json"))
    pools_new = json.load(open(EVAL / "pools-new.json"))
    text_of = {}
    for l in open(INP / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = True
    qtext2old = {}
    for l in open(INP / "queries.jsonl"):
        q = json.loads(l)
        qtext2old[q["query"]] = q["qid"]
    rel_old = json.load(open(INP / "qrels-bge-hybrid.json"))
    rel_new = json.load(open(EVAL / "qrels-new-th.json"))

    pools, rel = {}, {}
    for q in queries:
        qid = q["qid"]
        if qid in pools_new:
            pools[qid] = pools_new[qid]["dense"][:50]
        else:
            old = qtext2old[q["query"]]
            pools[qid] = [i for i, _s in hits[old]["dense"][:50]
                          if i in text_of]
        if q.get("new"):
            rel[qid] = rel_new.get(qid) or []
        else:
            rel[qid] = rel_old.get(qtext2old[q["query"]]) or []

    report = {}
    for arm in a.arm:
        spath = HERE / "out" / f"scores-{arm}.json"
        if not spath.exists():
            print(f"missing {spath} — run latency-bench.py scores first")
            continue
        scores = json.load(open(spath))
        armres = {}
        for depth in DEPTHS:
            nd, mrr, p5 = [], [], []
            for qid, sc in scores.items():
                relset = set(rel.get(qid) or [])
                if not relset or len(sc) < depth:
                    continue
                pool = pools[qid][:depth]
                order = sorted(range(depth), key=lambda i: -sc[i])
                got = [pool[i] for i in order][:10]
                nd.append(ndcg(got, relset))
                first = next((i + 1 for i, d in enumerate(got)
                              if d in relset), None)
                mrr.append(1.0 / first if first else 0.0)
                p5.append(sum(1 for d in got[:5] if d in relset) / 5.0)
            armres[f"d{depth}"] = {
                "n": len(nd),
                "ndcg@10": round(statistics.mean(nd), 4) if nd else None,
                "mrr": round(statistics.mean(mrr), 4) if mrr else None,
                "p@5": round(statistics.mean(p5), 4) if p5 else None,
            }
        report[arm] = armres

    # vector baseline at each depth == depth-agnostic (dense order top-10
    # is the same set regardless of D>=10); report d30 row only for ref.
    print(json.dumps(report, ensure_ascii=False, indent=2))
    out = HERE / "out" / "depth-score.json"
    json.dump(report, open(out, "w"), ensure_ascii=False, indent=2)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
