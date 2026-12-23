#!/usr/bin/env python3
"""score_pairs.py — GPU bench for card prod-rerank-adoption-decision.

Runs on omen (GTX 1650) with ~/.local/share/chaba-ml-gpu-venv.
Scores every (query, doc) pair in the rebuilt dense pools once per
model — cross-encoder scores are per-pair independent, so depth-5/10/
20/30 quality is rescored offline (depth_score.py) without re-inference.

Modes:
  scores  — write scores-<tag>.json {qid: [score per pool position]}
            + lat-scores-<tag>.json {qid: wall seconds for depth-50 call}
  latency — time fresh requests at depths 5,10,20,30,50 (reps) ->
            lat-<tag>-d<D>.json {qid#rN: seconds}

Usage:
  score_pairs.py scores  --model BAAI/bge-reranker-v2-m3 --tag v2m3
  score_pairs.py latency --model BAAI/bge-reranker-base --tag base \
      --depths 5,10,20,30,50 --reps 3
"""
import argparse
import json
import time
from pathlib import Path

import torch
from transformers import (AutoModelForSequenceClassification,
                          AutoTokenizer)

WORK = Path(__file__).resolve().parent
MAX_LEN = 320
BATCH = 16


def load_fixture():
    queries = {q["qid"]: q for q in
               (json.loads(l) for l in open(WORK / "queries.jsonl")
                if l.strip())}
    text_of = {}
    for l in open(WORK / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = (d.get("text") or "")[:1200]
    pools = json.load(open(WORK / "pools-dense.json"))
    return queries, text_of, pools


class Reranker:
    def __init__(self, model_name):
        self.tok = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            model_name, torch_dtype=torch.float16).cuda().eval()

    @torch.no_grad()
    def score(self, query, texts):
        out = []
        for i in range(0, len(texts), BATCH):
            chunk = texts[i:i + BATCH]
            enc = self.tok([query] * len(chunk), chunk,
                           padding=True, truncation=True,
                           max_length=MAX_LEN, return_tensors="pt")
            enc = {k: v.cuda() for k, v in enc.items()}
            logits = self.model(**enc).logits.view(-1)
            out.extend(logits.float().cpu().tolist())
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["scores", "latency"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--depths", default="5,10,20,30,50")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--only", default="")
    a = ap.parse_args()

    queries, text_of, pools = load_fixture()
    rr = Reranker(a.model)
    only = set(x for x in a.only.split(",") if x)
    qids = [q for q in sorted(pools) if not only or q in only]

    # warmup
    rr.score("warmup", ["warmup document"] * 4)
    torch.cuda.synchronize()

    if a.mode == "scores":
        spath = WORK / f"scores-{a.tag}.json"
        lpath = WORK / f"lat-scores-{a.tag}.json"
        scores = json.load(open(spath)) if spath.exists() else {}
        lat = json.load(open(lpath)) if lpath.exists() else {}
        for n, qid in enumerate(qids, 1):
            if qid in scores:
                continue
            pool = [i for i, _s in pools[qid]["dense"]][:50]
            texts = [text_of.get(i, "") for i in pool]
            t0 = time.monotonic()
            scores[qid] = rr.score(queries[qid]["query"], texts)
            torch.cuda.synchronize()
            lat[qid] = round(time.monotonic() - t0, 3)
            json.dump(scores, open(spath, "w"))
            json.dump(lat, open(lpath, "w"))
            print(f"{n}/{len(qids)} {qid} {lat[qid]:.2f}s", flush=True)
        print("done scores", a.tag)

    else:
        depths = [int(x) for x in a.depths.split(",")]
        for depth in depths:
            lpath = WORK / f"lat-{a.tag}-d{depth}.json"
            lat = json.load(open(lpath)) if lpath.exists() else {}
            for rep in range(a.reps):
                for n, qid in enumerate(qids, 1):
                    key = qid if a.reps == 1 else f"{qid}#r{rep}"
                    if key in lat:
                        continue
                    pool = [i for i, _s in pools[qid]["dense"]][:depth]
                    texts = [text_of.get(i, "") for i in pool]
                    t0 = time.monotonic()
                    rr.score(queries[qid]["query"], texts)
                    torch.cuda.synchronize()
                    lat[key] = round((time.monotonic() - t0) * 1000, 1)
                    json.dump(lat, open(lpath, "w"))
                    print(f"d{depth} {n}/{len(qids)} {key} "
                          f"{lat[key]:.0f}ms", flush=True)
            print(f"done latency {a.tag} d{depth}", flush=True)


if __name__ == "__main__":
    main()
