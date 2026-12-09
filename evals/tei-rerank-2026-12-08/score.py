#!/usr/bin/env python3
"""score.py — metrics for tei-reranker-eval-complete.

nDCG@10 / MRR / P@5 per arm, overall + EN/TH split, plus per-arm
rerank latency p50/p95. Relevance: qrels-bge-hybrid.json for the
original 48-query corpus (mapped by query text), qrels-new-th.json
for the 11 new Thai queries (Gemini-judged union top-10).
"""
import json
import math
import statistics
from pathlib import Path

WORK = Path(__file__).resolve().parent
ARMS = ["vector", "tei-bge", "tei-gte", "bge-server"]


def ndcg(ranked, relset, k=10):
    dcg = sum((1.0 if d in relset else 0.0) / math.log2(i + 2)
              for i, d in enumerate(ranked[:k]))
    n_rel = min(len(relset), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(n_rel))
    return dcg / idcg if idcg else 0.0


def metrics(ranks, rel, queries):
    out = {}
    for arm in ARMS:
        n10, mrr, p5, nd = [], [], [], []
        for q in queries:
            relset = set(rel.get(q["qid"]) or [])
            if not relset:
                continue
            got = ranks.get(arm, {}).get(q["qid"]) or []
            nd.append(ndcg(got, relset))
            first = next((i + 1 for i, d in enumerate(got[:10])
                          if d in relset), None)
            mrr.append(1.0 / first if first else 0.0)
            p5.append(sum(1 for d in got[:5] if d in relset) / 5.0)
            n10.append(len(set(got[:10]) & relset))
        out[arm] = {
            "n": len(nd),
            "ndcg@10": round(statistics.mean(nd), 4) if nd else None,
            "mrr": round(statistics.mean(mrr), 4) if mrr else None,
            "p@5": round(statistics.mean(p5), 4) if p5 else None,
            "rel_in_top10": round(statistics.mean(n10), 3) if n10 else None,
        }
    return out


def lat_stats(lat):
    out = {}
    for arm in ARMS:
        vals = sorted(v for q, v in lat.items()
                      if arm in v and v[arm] is not None)
        # lat files are {qid: {arm: sec}} only for bge-server style;
        # tei runner writes {qid: sec} per-arm file
        out[arm] = vals
    return out


def main():
    queries = [json.loads(l) for l in open(WORK / "queries50.jsonl")
               if l.strip()]
    qtext2old = {}
    for l in open(WORK / "queries.jsonl"):
        q = json.loads(l)
        qtext2old[q["query"]] = q["qid"]
    rel_old = json.load(open(WORK / "qrels-bge-hybrid.json"))
    rel_new = {}
    p = WORK / "qrels-new-th.json"
    if p.exists():
        rel_new = json.load(open(p))
    rel = {}
    for q in queries:
        if q.get("new"):
            rel[q["qid"]] = rel_new.get(q["qid"]) or []
        else:
            rel[q["qid"]] = rel_old.get(qtext2old[q["query"]]) or []

    ranks = {}
    for arm in ARMS:
        p = WORK / f"ranks-{arm}.json"
        ranks[arm] = json.load(open(p)) if p.exists() else {}

    # per-arm latency files are {qid: seconds}
    lats = {}
    for arm in ARMS:
        p = WORK / f"lat-{arm}.json"
        lats[arm] = json.load(open(p)) if p.exists() else {}

    en = [q for q in queries if q["lang"] == "en"]
    th = [q for q in queries if q["lang"] == "th"]
    report = {"queries": len(queries),
              "en": len(en), "th": len(th),
              "arms": {}, "latency": {}, "missing_qrels": {}}
    for label, sub in [("overall", queries), ("english", en),
                       ("thai", th)]:
        report["arms"][label] = metrics(ranks, rel, sub)
    for q in queries:
        if not rel.get(q["qid"]):
            report["missing_qrels"][q["qid"]] = q["query"][:60]
    for arm in ARMS:
        vals = sorted(v for v in lats[arm].values()
                      if isinstance(v, (int, float)))
        if vals:
            report["latency"][arm] = {
                "n": len(vals),
                "p50": round(statistics.median(vals), 2),
                "p95": round(vals[min(len(vals) - 1,
                                      int(len(vals) * 0.95) - 1)], 2),
                "mean": round(statistics.mean(vals), 2),
                "max": round(max(vals), 2),
            }
    out = WORK / "score-results.json"
    json.dump(report, open(out, "w"), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
