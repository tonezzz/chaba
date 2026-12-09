# tei-rerank-2026-12-08 — reranker eval artifacts (card tei-reranker-eval-complete)

Report: `reports/tei-rerank-eval-2026-12-08.md`

## Layout

- `queries50.jsonl` — 50 eval queries (25 EN / 25 TH; `new: true` = the
  11 Thai queries added this run, q39–q49)
- `pools-new.json` — dense top-50 pools fetched live for the new
  queries (`fetch_pools.py`)
- `qrels-new-th.json` / `qrels-new-th-seen.json` — Gemini-judged
  relevance + judged-doc coverage for the new queries (`judge-new.py`,
  run on idc03 where `~/.config/secrets/gemini-keys.env` lives)
- `ranks-<arm>.json`, `lat-<arm>.json` — top-15 rankings + per-query
  rerank seconds for arms `vector`, `tei-bge`, `tei-gte`, `bge-server`
  (`tei-rerank-eval.py --arm <arm>`)
- `score-results.json` — computed metrics (`score.py`)

## Inputs NOT committed (live on idc03)

- `/tmp/embedeval/docs.jsonl` — 5,738-doc judged snapshot
- `/tmp/embedeval/out/bge-hybrid-hits-20261125-144348.json` — dense
  top-N + BM25 hit lists for the original 48 queries
- `/tmp/embedeval/qrels-bge-hybrid.json` — prior judged qrels
- `/tmp/embedeval/queries.jsonl` — original 48 queries (qid map)
- `/tmp/tei-rerank-eval/` — this run's judge working dir

To re-score locally: copy the four input files above into this
directory, then `python3 score.py`.

Arms served from: TEI quadlets `stacks/con01/tei-rerank-{bge,gte}`
(:11441/:11442 on con01 tailnet), `scripts/ada/bge-rerank-server.py`
on omen :11555 (auth token in omen's `~/.config/secrets/bge-rerank.env`).
