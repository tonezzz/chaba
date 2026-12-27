# Dispatch outcome — prod-rerank-adoption-decision (2026-12-20)

## Summary

Rebuilt the lost `/tmp/embedeval` judged fixture at the declared path
`idc03:~/data/embedeval-rerank/` (queries+docs survived in
`embedeval-distill`; dense top-50 pools re-fetched live — note the
corpus is split across `:11023` ada-ha banks AND `:11027` mddb-cms —
and all 2,400 pool candidates re-judged via Gemini). Benchmarked
bge-reranker-v2-m3 and bge-reranker-base on omen GTX 1650 (fp16,
max_len=320, real doc text) across depths 5–50 for quality and
latency. **DECISION: ADOPT-ASYNC — v2-m3, depth 30 (d50 for max
quality), async-refine pattern.** Sync rerank is dead on this hardware:
v2-m3 d5 = 2.5 s p50, base d5 = 0.75 s p50 vs ~500 ms voice budget —
and the probe-2 "45 ms/pair" figure was an artifact of short probe
pairs (~10× optimistic at real 320-token docs). Quality: v2-m3 d50
nDCG@10 0.712 / MRR 0.834 vs dense 0.488 / 0.710 (+0.223 nDCG, 95% CI
[+0.14,+0.31]); depth is critical — d10 buys only +0.04, need d30+
for the real win. Follow-up implementation card
`prod-rerank-async-wire-memory-search-den-143170` (MEM-2846) filed
queued with spec_verified stamped.

## Deliverables

- `docs/reports/embed-rerank-bench-2026-12-20.md` — bench numbers +
  DECISION.
- `evals/embed-rerank-bench-2026-12-20/` — fetch_pools.py, judge.py,
  score_pairs.py, depth_score.py, debug_q28.py + pools/qrels/scores/
  latency/depth-score JSONs (docs.jsonl/queries.jsonl intentionally
  not committed — memory-bank text; canonical at idc03 path).
- Fixture canonical home: `idc03:~/data/embedeval-rerank/`.
- Card comms posted; follow-up card MEM-2846 queued.

## spec_coverage

- item: "(1) Rebuild the judged fixture — dense pools re-fetchable, qrels re-judging ~4.8k; do on idc03 or omen, declared path NOT /tmp"
  status: done
  note: "idc03:~/data/embedeval-rerank/; 2400 dense-pool candidates judged (dense-only scope — correct for rerank; no BM25 union needed since no arm surfaces non-pool docs)"
- item: "(2) Bench candidates: v2-m3 d10, base d10, depth-5 variants, async-refine pattern"
  status: done
  note: "full depth sweep 5/10/15/20/30/50 quality + latency on omen GPU; async assessed as serving pattern (zero critical-path cost, full d30/d50 quality)"
- item: "(3) DECISION doc: pick model+depth+sync/async with numbers; KEEP-DENSE-ONLY if nothing fits"
  status: done
  note: "docs/reports/embed-rerank-bench-2026-12-20.md — ADOPT-ASYNC v2-m3 d30/d50; sync rejected with measurements"
- item: "(4) If winner: wire as follow-up implementation card, no prod rerank in this card"
  status: done
  note: "MEM-2846 prod-rerank-async-wire-memory-search-den-143170 created queued + spec_verified=2026-12-20"
- item: "DONE WHEN: fixture rebuilt+persisted, bench numbers in docs/reports/embed-rerank-bench-*.md, decision recorded, impl card filed"
  status: done

## Notes for reviewer

- Fixture deviation (disclosed in report): judged dense top-50 only,
  not the original dense50+BM25 union — the rerank decision's reachable
  space is the dense pool, so coverage is complete where it matters.
- n=47 scored queries (q19 has zero judged-relevant docs, excluded per
  convention); 34 EN / 14 TH in fixture, splits in depth-score.json.
- Latency subset: 16 queries (every 3rd) × depths {5,10,20,30,50},
  reps=1 — sufficient to establish per-depth p50; per-pair cost is the
  decision-relevant number.
- bge-rerank.service on omen remains CPU-forced (untouched); the impl
  card owns the GPU-leg decision.

lessons:
- "/tmp/embedeval loss repeated-proof: eval fixtures MUST live under a declared host path (idc03:~/data/<name>/) — /tmp dies with the host session; this rebuild cost ~1h of re-fetch+re-judge."
- "GPU rerank latency probes on SHORT pairs are ~10x optimistic — real memory docs at max_len=320 cost ~490ms/pair (v2-m3) / ~140ms/pair (base) on GTX1650; always bench with production-length inputs before quoting ms/pair."
- "Prod mddb corpus is split-brain across instances: ada-ha-bank-* on :11023, ada-cms-pages/infrastructure-ssot/kb-*/documents/chaba-* on :11027 mddb-cms — cross-instance collection routing is required for any whole-corpus eval (the retired :11028 shadow used to mask this)."
- "Gemini judge occasionally returns malformed JSON mid-chunk; judge.py's per-chunk resume handles it — just rerun the script, it skips judged docs."
