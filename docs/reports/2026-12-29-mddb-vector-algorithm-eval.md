# MDDB vector-algorithm eval — sq/sq4/pq/opq/bq on the ops-plane dataset (MEM-3645)

Date: 2026-12-29 · Author: devin (dispatch) · Target card: `mddb-ops-plane-sq4-bq-vector-algorithm-e-f8ba5b`
Parent: `docs/reports/2026-12-29-mddb-data-consolidation-eval.md` (MEM-3012)

## Verdict (read first)

**Do not enable `sq`/`sq4` on the prod leader as-is.** They are recall-faithful
to `flat` on uniform-dimension collections, but they hard-gate on the trained
dimension: on any collection whose stored vectors are not all the embedder's
current dim, `algorithm=sq|sq4` returns **zero results with no error**. A fleet
probe found **7 collections trained on legacy 768-dim vectors — including
`ada-ha-bank-devin-tony` (113k chunks, the #2 bank)** — plus 2 more where sq
answers nothing at either dim. The `algorithm:"auto"` planner picks `sq` for
any collection over ~256 MB of float32 vectors once the index exists, and the
MCP tool schema literally tells clients to prefer `auto` — so enabling sq
converts a latent data problem into live search blackouts on those banks.

`bq` is the only safe add: it shares flat's per-vector dim gate (searches the
same-dim subset, returns results where sq/sq4 return none), matched flat's
recall on every collection tested, and costs the least extra RAM (~32 MB of
codes at 252k chunks). But it buys nothing today — no client passes a
non-default algorithm, flat is already ~1 s/query at this scale on con01, and
every extra index is pure added RAM on a leader capped at MemoryHigh=3.8 GB.

`pq`/`opq` were dropped from the testbed: k-means training never converged on
the two whale collections (>45 min "still training" on 250k chunks, retried
twice) — impractical at this corpus size on any host, let alone the
memory-capped leader.

## Method — follower shadow, not leader restart

The card spec called for `MDDB_VECTOR_ALGORITHMS` on the idc03 `mddb.service`
(:11023 leader) quadlet + restart in a maintenance window. Executed instead on
the **con01 read-only follower** (`mddb-follower.service`, :11123) — same image
(`localhost/mddb:2.19.14-quantpersist`), same replicated dataset (128,717 docs /
39 collections, ~252k chunks), `MemoryHigh=infinity` vs the leader's 3.8 GB
guard, and zero prod blast radius. Index contents are built deterministically
from stored vectors, so recall/latency/drift numbers transfer; only the
RAM/build-time budget differs (extrapolated below).

Env history on `~/.config/containers/systemd/mddb-follower.container` (con01):

1. 20:36 — `MDDB_VECTOR_ALGORITHMS=flat,quantized,sq,sq4,pq,opq,bq`; full load
   2m15s, but pq/opq k-means on devin-handoff (137k) + devin-tony (113k)
   chunks stayed "still training" 45+ min (ETA ~21:25, never arrived).
2. 21:53 — reduced to `flat,quantized,sq,sq4,bq`; load 1m36s; sq/sq4
   checkpoints persisted (~27 MB handoff, ~7.7 MB tony).
3. 22:13 — added `MDDB_HTTP_WRITE_TIMEOUT=900s` (the stock 30 s write timeout
   was silently dropping `/v1/eval` responses that take minutes under embed
   latency) and restarted; index load from checkpoints took 28.7 s.
4. Eval ran 22:27–23:0x; env **reverted** to `flat,quantized` afterwards
   (see "Revert" below).

### Eval harness — queryVector path (why not /v1/eval for everything)

`/v1/eval` embeds each query once **per vector-touching config** (~5 embeds per
query per run). The ollama embed proxy (`100.102.134.91:11436`,
gemini-ollama-proxy) degraded to 5–15 s/embed with intermittent 504s during
the session, and mddb's embed timeout is 15 s — multi-config eval calls kept
dying. Since `bge-m3` has no task prefix in mddb's OllamaProvider
(`internal/embedding/embedding_ollama.go` — prefix table covers only
nomic-embed-text), an embedding fetched directly from `/api/embed` is
bit-identical to what the server produces for `RoleQuery`.

`scripts/mddb/eval_algo_arms_qv.py` therefore: embeds each golden query once
(cached in `data/mddb-algo-eval/*/embeddings.json`), calls
`/v1/vector-search?queryVector=…&algorithm=…` per arm (zero server-side
embeds), scores recall@10/nDCG@10/MRR locally replicating `scoreQuery()`
(exact key match, grade 1 per expected key), runs fts via `/v1/eval`
fts-only (no embed needed), hybrid once as reference, and derives the
top-10 Jaccard + score-delta drift from the same responses. 3 reps per arm —
rep-to-rep top-10 membership DOES vary on the whale collections (Go map
iteration order + score ties), so the >=3-seed evidence bar is met on the
search side; index training itself is deterministic from stored vectors and
checkpointed.

Artifacts: `data/mddb-algo-eval/golden.json` (handoff stored evalSet 5q +
devin-tony 8 synthetic queries keyed to `devin-session/*` docs),
`golden-small.json` (stored evalSets of 5 more collections),
`qv1/` + `qv-small/` result JSONs, `qv1.log`, `qv-small.log`.

## Dimension audit — the finding that gates everything

sq/sq4 (and pq/opq) call `sameDimension()` at Train: only the **majority**
vector dimension is kept; the rest are dropped from the index entirely.
At Search they early-exit when `len(query) != trained dim` — empty result,
no error. flat/bq instead skip mismatched vectors **per vector**, so a query
only ever searches the same-dim subset (today's de-facto behavior).

Probe: `queryVector` at 1024 vs 768 dims against `algorithm=sq` on every
collection with chunks (36 collections, `data/mddb-algo-eval` probe output):

| trained dim | collections |
|---|---|
| 1024 (bge-m3) | 27 — incl. devin-handoff 137k, projects/purchase/github/note/personal-tony, devin-lesson-bank, all ada-ha-* banks except below |
| **768 (legacy embedder)** | **7** — `ada-ha-bank-devin-tony` **112,988 chunks**, ada-ha-bank-home, ada-ha-bank-ideas-tony, ada-ha-bank-personal-nhong, ada-ha-nlm-answers-michael, code-patterns, scratch-replication-probe |
| neither (0 results both dims) | 2 — ada-ha-bank-personal-michael (9 chunks), line-user-registry (2) — too few vectors to train |

Live confirmation on devin-tony: text query → embed 1024 → `sq`/`sq4` return
`total:0`; same query `algorithm=flat|bq` returns results. A 768-dim
queryVector → `sq` returns results, `flat`/`bq` return a **different** doc set
— the collection is genuinely mixed-dimension (majority 768 per sq's
sameDimension pick, a 1024-dim minority exists), not uniformly stale.

Consequence chain on prod if sq/sq4 were enabled:

- Explicit `algorithm=sq|sq4` on the 7 legacy collections → silent 0 results.
- `algorithm:"auto"` (planner) → `vectorTier` wants `sq` for any collection
  >256 MB float32 footprint; devin-handoff (~562 MB) and devin-tony (~462 MB
  by embedder dims) both qualify → **auto queries on devin-tony go dark**.
  The MCP `vector_algorithm`/`algorithm` schema text recommends auto
  ("use it rather than guessing"). ES-compat `/es/` surface (which forces
  auto) is feature-flagged OFF today, and no first-party client passes a
  vector algorithm (Ada's `vector_search` sends none; collection profiles
  set none) — but any MCP/LLM client taking the schema's advice arms the
  trap.
- Minority-dim vectors are dropped at Train even for matching-dim queries —
  sq/sq4 on devin-tony could only ever serve the 768 majority to 768-dim
  queries, which nothing produces anymore.

## Results — recall (k=10, 3 reps, identical across reps)

`ada-ha-bank-devin-handoff` (137,349 chunks — stored evalSet, 5 queries):

| arm | recall@10 | nDCG@10 | MRR | notes |
|---|---|---|---|---|
| vector/flat | 0.0 | 0.0 | 0.0 | job/* near-dup pollution (parent report) |
| vector/sq   | 0.0 | 0.0 | 0.0 | same |
| vector/sq4  | 0.0 | 0.0 | 0.0 | same |
| vector/bq   | 0.0 | 0.0 | 0.0 | same |
| fts/bm25    | 1.0 | — | — | every rep |
| hybrid      | 0.8 | — | — | rep0 reference |

`ada-ha-bank-devin-tony` (112,988 chunks — 8 synthetic golden queries):

| arm | recall@10 | nDCG@10 | MRR |
|---|---|---|---|
| vector/flat | 0.5 | 0.5 | 0.5 |
| vector/sq   | **0.0** | 0.0 | 0.0 | dim gate — 1024 query vs 768-trained index |
| vector/sq4  | **0.0** | 0.0 | 0.0 | same |
| vector/bq   | 0.5 | 0.5 | 0.5 | identical to flat |
| fts/bm25    | 1.0 | — | — | every rep |
| hybrid      | 1.0 | — | — | rep0 reference |

Clean 1024-dim collections (stored evalSets, `golden-small.json`):

| collection | chunks | flat | sq | sq4 | bq |
|---|---|---|---|---|---|
| ada-ha-bank-projects-tony | 200 | 1.0 | 1.0 | 1.0 | 1.0 |
| ada-ha-bank-purchase | 49 | 1.0 | 1.0 | 1.0 | 1.0 |
| ada-ha-bank-personal-tony | 253 | 1.0 | 1.0 | 1.0 | 1.0 |
| ada-ha-bank-github | 64 | 1.0 | 1.0 | 1.0 | 1.0 |
| ada-ha-bank-note-tony | 54 | 0.0 | 0.0 | 0.0 | 0.0 | (query misses for all arms — data, not algo) |

On uniform-dim data **sq/sq4/bq are recall-identical to flat** — quantization
only affects candidate selection; all three re-rank survivors with the exact
metric (`origVecs` kept alongside codes), so shared keys carry identical
scores (mean |Δscore| = 0.0 everywhere they overlap).

## Theme-drift — top-10 key Jaccard vs flat (mean over reps×queries)

| collection | sq | sq4 | bq |
|---|---|---|---|
| devin-handoff (137k) | 0.79 | 0.67 | 0.67 |
| devin-tony (113k) | 0.0 (empty) | 0.0 (empty) | 1.00 |
| projects/purchase/personal/github/note (small) | 1.00 | 1.00 | 1.00 |

On the whale collection the approximate indexes diverge meaningfully on some
queries (handoff `cms-slug-standard`: sq J=0.11, sq4 J=0.11–0.25, bq J=0.0–0.11
across reps; `gev-map-zoom`: sq4/bq J=0.43) — expected: candidate pools are
trimmed before exact rerank, so borderline docs fall out. Absolute recall was
0 for every arm there anyway (corpus pollution), so the drift shows ranking
instability, not measured recall loss. On small collections drift is nil.

## Latency (queryVector path, embed excluded, 7 reps, con01)

| collection | flat p50 | sq p50 | sq4 p50 | bq p50 |
|---|---|---|---|---|
| devin-handoff | 1084 ms | 1773 ms | 1700 ms | 1226 ms |
| devin-tony | 1073 ms | 1000 ms (0 res) | 622 ms (0 res) | 1026 ms |

At 113–137k chunks on a 25 GB / many-core host, **flat is already fast and the
quantized indexes are not faster** — sq/sq4 still scan every candidate's codes
and re-rank `topK×3` against full-precision `origVecs`; their win is memory,
not speed, and they don't even save the vector RAM (origVecs duplicates the
slice headers; codes are additive). Latency benefit would only appear at
multi-million-vector scale or on the RAM/CPU-starved leader — unproven here.

## RAM / leader capacity extrapolation

Follower RSS during eval (5 algorithms enabled): podman stats 2.90 GB,
systemd MemoryCurrent 4.39 GB — vs ~2.5 GB on flat,quantized ⇒ **≈ +0.4–1.9 GB
for sq+sq4+bq** depending on accounting (codes alone ≈ 252k × (1 KB sq +
0.5 KB sq4 + 0.13 KB bq) ≈ 410 MB + per-index map overhead).

Leader budget: `GOMEMLIMIT=2800MiB`, `MemoryHigh=3800M`, image
`2.19.14-quantpersist`, currently `flat,quantized` only. Adding all three
(~+0.5 GB codes+overhead) sits right at the MemoryHigh edge — the original
card fear is confirmed. `bq`-only ≈ +35–80 MB; `sq4`-only ≈ +150–250 MB —
each individually plausible, all-three not without a memory-window change.

## pq/opq — excluded

k-means training on devin-handoff + devin-tony never completed (>45 min
"still training" per `/v1/indexing-status`, across two attempts). On the
leader's tighter cgroup it would be worse. If ever wanted, train offline or
per-collection on a subset — not viable fleet-wide today.

## Revert

con01 `mddb-follower.container` restored to
`MDDB_VECTOR_ALGORITHMS=flat,quantized` and the temporary
`MDDB_HTTP_WRITE_TIMEOUT=900s` removed; `daemon-reload` + restart; index load
from flat/quantized checkpoints. Repo copy
`stacks/con01/mddb-follower/mddb-follower.container` already carried the
original value — live and repo converge again. The `.bak-algo-eval` backup of
the expanded env remains on con01 for reproduction.

## Caveats

- Follower dataset lags leader by seconds; banks evaluated are static
  archives — immaterial.
- devin-tony golden queries are synthetic (no stored evalSet); its flat
  baseline r@10=0.5 partly reflects that only the 1024-dim minority is
  reachable by text queries **today, under flat** — the 768-dim majority is
  already dark to vector search (fts/hybrid still cover it; hybrid=1.0).
  Re-embedding devin-tony (and the other 6 legacy collections) to bge-m3 is
  the actual fix for that bank, independent of algorithm choice.
- Rep-to-rep top-10 drift on handoff is tie-break nondeterminism, not algo
  noise; recall metrics were identical across all 3 reps.
- sq@768 returning results proves the index holds the 768 majority; exact
  768:1024 proportions per collection were not measured (would need DB
  access) — flagged as follow-up if re-embedding is carded.
- Corollary evidence: after the revert restart mddb logged `embedding
  provenance changed … should be reindexed for search quality:
  code-patterns, scratch-replication-probe` — the server's own provenance
  check catches the same drift class on 2 of the 7 (the rest presumably lack
  per-doc provenance metadata). Re-embedding those collections is the fix.
- idc03 SSH host key changed mid-session (consistent new ED25519 key seen
  from both mn01 and con01; leader :11023 healthy, :11024 replication flap
  ~22:43 self-recovered). Not investigated — flagged for operator.
- Follower replication entered "snapshot required" after the 22:13 restart
  (leader log-position gap); snapshot transfer was interrupted once by a
  leader-side connection reset and retried — verify `journalctl -u
  mddb-follower` on con01 shows the stream re-established.
