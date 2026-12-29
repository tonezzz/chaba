# Dispatch outcome — mddb-cms-int8-recall-tradeoff-decision

## Finding

The "decision needed" on this card was **already answered by Tony on
2026-12-22**: board request `choose-the-retrieval-quality-tradeoff-fo-623390`
(status: answered) — "accept — keep oversample=10 fleet-wide (recommended)".
The card sat in backlog because the answer arrived with no active action
(chaba comms 2026-12-22 11:49 noted exactly that), and triage on 2026-12-29
re-queued it — which is what spawned this dispatch.

## What this dispatch did

- Re-verified the accepted state live against mddb-cms `:11027`
  (http://100.102.134.91:11027, 2026-12-29 ~18:4x +07):
  - `/health`: healthy, v2.19.14, `vectorIndexCheckpoints fromDisk=19,
    partial=0, rebuilt=0`.
  - `/v1/collection-config` spot-check on infrastructure-ssot,
    ada-cms-pages, chaba-docs: all `quantization=int8`,
    `diskOnlyVectors=true`, `retrieval.oversample=10`.
- Wrote the decision trail:
  `docs/ssot/jobs/mddb/2026-12-29-int8-recall-tradeoff-decision.yml`
  (decision-record; options considered, live verification, residual
  risks — embed-pool latency stays with MEM-2965).
- Posted progress + will post final comms to the card.

## Result

No new decision was raised — re-asking would contradict Tony's recorded
answer. The accepted configuration (int8 + diskOnlyVectors +
oversample=10 fleet-wide, job-runs float32-skipped) is live and matches
the 2026-12-22 verification. Residual recall loss ~3pt r@5 vs float32
baseline is the accepted trade for checkpoint persistence / lower RAM /
faster restarts.

## How to verify

- Card request `choose-the-retrieval-quality-tradeoff-fo-623390` shows
  `status: answered`, answer "accept — keep oversample=10 fleet-wide".
- `curl http://100.102.134.91:11027/health` → `vectorIndexCheckpoints
  fromDisk=19`.
- `curl 'http://100.102.134.91:11027/v1/collection-config?collection=infrastructure-ssot'`
  → int8 / diskOnlyVectors / oversample=10.
- Decision record: `docs/ssot/jobs/mddb/2026-12-29-int8-recall-tradeoff-decision.yml`.

## spec_coverage

- item: "Surface the int8 recall-tradeoff decision to Tony with options"
  status: done
  note: "Already answered 2026-12-22 (request ...623390, accept). Verified answer on card; no re-ask needed — re-asking a decided question would be wrong."
- item: "Record verified state (fleet int8 + checkpoints + recall numbers)"
  status: done
  note: "Re-verified live /health + collection-config; numbers cited from 2026-12-22 job trail doc."
- item: "Produce a durable decision trail"
  status: done
  note: "docs/ssot/jobs/mddb/2026-12-29-int8-recall-tradeoff-decision.yml"

## lessons

- Decision cards re-dispatched after an answered request: check the card's
  `requests:` block for `status: answered` before raising a new request —
  the answer may predate the dispatch by a week.
- mddb-cms :11027 accepts plain HTTP on the tailnet IP (100.102.134.91);
  the https://idc03.taila0626a.ts.net:11027 form returns empty.
