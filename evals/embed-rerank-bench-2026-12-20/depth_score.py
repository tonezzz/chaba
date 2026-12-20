#!/usr/bin/env python3
"""depth_score.py — offline depth-vs-quality rescore for the rerank bench.

Reads scores-<tag>.json (per-pair scores over the full depth-50 pool,
positions aligned with pools-dense.json order) + qrels-dense.json and
computes nDCG@10 / MRR / P@5 / rel@top10 at candidate depths
{5,10,15,20,30,50}, plus the vector (dense-order) baseline.

At depth D the candidate set is pool[:D]; reranker orders by score;
output top-10 scored against qrels — identical semantics to serving.

Usage: depth_score.py --scores scores-v2m3.json [--scores scores-base.json ...]
"""
import argparse
import json
import math
import statistics
from pathlib import Path

WORK = Path(__file__).resolve().parent
DEPTHS = [5, 10, 15, 20, 30, 50]


def ndcg(ranked, relset, k=10):
    dcg = sum((1.0 if d in relset else 0.0) / math.log2(i + 2)
              for i, d in enumerate(ranked[:k]))
    n_rel = min(len(relset), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(n_rel))
    return dcg / idcg if idcg else 0.0


def metrics_for(order_fn, pools, rel, queries, depth):
    nd, mrr, p5, n10 = [], [], [], []
    for q in queries:
        qid = q["qid"]
        relset = set(rel.get(qid) or [])
        if not relset:
            continue
        got = order_fn(qid, pools[qid]["dense"], depth)[:10]
        nd.append(ndcg(got, relset))
        first = next((i + 1 for i, d in enumerate(got) if d in relset),
                     None)
        mrr.append(1.0 / first if first else 0.0)
        p5.append(sum(1 for d in got[:5] if d in relset) / 5.0)
        n10.append(len(set(got) & relset))
    return {"n": len(nd),
            "ndcg@10": round(statistics.mean(nd), 4) if nd else None,
            "mrr": round(statistics.mean(mrr), 4) if mrr else None,
            "p@5": round(statistics.mean(p5), 4) if p5 else None,
            "rel@top10": round(statistics.mean(n10), 3) if n10 else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scores", action="append", required=True)
    a = ap.parse_args()

    queries = [json.loads(l) for l in open(WORK / "queries.jsonl")
               if l.strip()]
    pools = json.load(open(WORK / "pools-dense.json"))
    rel = json.load(open(WORK / "qrels-dense.json"))

    def dense_order(qid, dense, depth):
        return [i for i, _s in dense[:depth]][:10] if depth >= 10 else \
            [i for i, _s in dense[:10]]

    report = {"vector_baseline": {}}
    for label, sub in [("overall", queries),
                       ("english", [q for q in queries
                                    if q.get("lang") == "en"]),
                       ("thai", [q for q in queries
                                 if q.get("lang") == "th"])]:
        report["vector_baseline"][label] = metrics_for(
            dense_order, pools, rel, sub, 50)

    for spath in a.scores:
        tag = Path(spath).stem.replace("scores-", "")
        scores = json.load(open(WORK / spath))
        report[tag] = {}
        for depth in DEPTHS:
            def rerank_order(qid, dense, d, scores=scores, depth=depth):
                # serving semantic: reranker orders pool[:d]; when d<10
                # the output top-10 is the reranked head + dense tail.
                ids = [i for i, _s in dense[:50]]
                pool = ids[:d]
                sc = scores.get(qid) or []
                if len(sc) < d:
                    return ids[:10]
                order = sorted(range(d), key=lambda i: -sc[i])
                head = [pool[i] for i in order]
                tail = [i for i in ids[d:10] if i not in set(head)]
                return (head + tail)[:10]
            report[tag][f"d{depth}"] = {}
            for label, sub in [("overall", queries),
                               ("english", [q for q in queries
                                            if q.get("lang") == "en"]),
                               ("thai", [q for q in queries
                                         if q.get("lang") == "th"])]:
                report[tag][f"d{depth}"][label] = metrics_for(
                    rerank_order, pools, rel, sub, depth)

    out = WORK / "depth-score.json"
    json.dump(report, open(out, "w"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
