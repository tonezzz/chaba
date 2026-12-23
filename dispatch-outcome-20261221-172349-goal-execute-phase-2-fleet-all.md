# Dispatch outcome — ops-mddb-cms-quantization-fleet-all-20261221 (attempt 2)

## Summary

Phase 2 (fleet `--all`) of the mddb-cms int8+diskOnlyVectors rollout was already
executed by attempt 1 (branch merged 17:23, zero commits — the actual work is
runtime config on the live service, so there was nothing to commit). This run
re-verified the live state end-to-end, found and recovered a real service
wedge, and confirmed all spec steps.

## What was verified (live, idc03 mddb-cms :11027, v2.19.14-writegate)

- `/health` → HTTP 200 `{"status":"healthy"}` after recovery.
- `coverage`: **19/21 collections .ann-covered** — every vector-bearing
  non-skip collection has a checkpoint in `mddb.db.ann/` (verified on disk via
  `podman unshare ls` on idc03). `ssot` and `devin-kb` are quant=int8 +
  diskOnlyVectors but have 0 embedded chunks → no `.ann` possible (expected,
  matches attempt-1 note). `job-runs` absent from the rollout list
  (ALWAYS_SKIP honored — still float32). `:11023` never touched.
- `recall --label post-fleet-restart` (n=69 golden eval):
  **r@5=0.5990, r@10=0.6063, mrr=0.5971** — identical to attempt-1's
  post-`oversample=10` result. Below pre-pilot baseline
  (0.6473/0.6618/0.6454): the known int8 candidate-generation tradeoff;
  attempt 1 already applied per-collection `retrieval.oversample=10` (hot
  config, no restart) which recovered most of the gap. Result JSON:
  `data/mddb-recall/post-fleet-restart.json` (worktree, gitignored data dir).
- `/v1/search` on `ada-cms-pages` → HTTP 200 in <1s with real results.

## Incident found + handled during verification

Between ~17:14 and ~17:39 (+07) mddb-cms was fully wedged: `/health`,
`/v1/search`, and the watchdog write-canary all timed out; `mddb.db` went
read-only-scan (~50MB/s via fuse-overlayfs), 7 threads ~18% CPU each, zero
log output for 25min. Root cause: **job-runs vector rebuild** — 354,294
vectors total, job-runs (~331k docs, float32, no `.ann` persistence)
is the long pole on every restart; the 19 quantized collections reload from
checkpoints in minutes, job-runs does not.

The `mddb-cms-wedge-watchdog` detected it immediately but its auto-restart is
gated by `MDDB_CMS_MAX_RESTARTS_PER_DAY=6` — the budget was already exhausted
earlier that day (state: `restarts_today: 6`, `cap_notified: true`), so
nothing recovered the service automatically. I ran
`systemctl --user restart mddb-cms` on idc03 at ~17:38 (the documented
recovery for this incident class; bbolt is crash-safe, last DB write 17:16).
`/health` returned 200 at 17:40:48; `index_ready=true` ~17:47 after the
job-runs rebuild completed. No data loss observed; job-runs writes during
the window were rejected/retried by producers.

## Follow-ups filed

- **MEM-2937** `ops-mddb-cms-jobruns-vector-rebuild-wedge-20261221` (queued):
  every mddb-cms restart now pays a ~7-25min job-runs rebuild outage, and the
  watchdog can't auto-recover once its daily cap is spent. Options carded:
  quantize job-runs (needs sign-off — ALWAYS_SKIP was deliberate), persist
  float32 vectors, raise/rethink watchdog budget, or split job-runs vectors
  off the cms instance.
- Comms posted: this card (progress + `no-op:` close line),
  `mddb-fork-cms-write-path-backpressure-spec-gap` (coverage+recall proof +
  incident note). OPS-2836/MEM-2913 are not board cards — no card exists to
  comment on; the spec-gap card carries the audit trail.

## How to verify

```
curl -s http://100.102.134.91:11027/health            # {"status":"healthy"}
python3 scripts/mddb/cms-quantization-rollout.py coverage   # 19/21 covered
python3 scripts/mddb/cms-quantization-rollout.py recall --label verify
ssh idc03 'podman unshare ls /home/tony/.config/containers/mddb-cms/data/mddb.db.ann | wc -l'   # 19
```

spec_coverage:
  - item: "Verify :11027/health 200 + capture coverage (step 1)"
    status: done
    note: "health 200 post-recovery; coverage captured — 19/21 ann-covered, 21/21 non-skip quantized"
  - item: "Run cms-quantization-rollout.py run --all (step 2)"
    status: done
    note: "executed by attempt 1 (merged 17:23); this run verified on-disk .ann checkpoints + live config instead of re-running"
  - item: "Post-fleet coverage + recall --label post-fleet + /v1/search ada-cms-pages 200 (step 3)"
    status: done
    note: "coverage 19/21 (2 empty-embedding collections expected); recall n=69 r@5=0.5990 r@10=0.6063 mrr=0.5971 under label post-fleet-restart; search 200"
  - item: "Record coverage+recall proof in card comms; comment on OPS-2836 / spec-gap card; no-op close (step 4)"
    status: done
    note: "comms posted on this card + mddb-fork-cms-write-path-backpressure-spec-gap; OPS-2836/MEM-2913 not board cards; 'no-op:' line posted"
  - item: "Constraints: job-runs skipped, :11023 untouched"
    status: done
    note: "coverage shows job-runs absent from rollout (float32); no :11023 calls made"

lessons:
  - mddb-cms restart is NOT cheap post-rollout: job-runs (331k docs, float32, no .ann) rebuilds its full vector index every restart — ~7min minimum, and during rebuild ALL endpoints time out while /health flaps 503→200.
  - mddb-cms-wedge-watchdog auto-restart has a hard 6/day cap — once spent (cap_notified), a wedge stays down until a human restarts; check `~/.local/state/mddb-cms-wedge-watchdog/state.json` restarts_today before assuming auto-recovery.
  - After any mddb-cms restart, poll `/v1/vector-stats` `indexProgress` — index_ready=false means vector-search 503s even when /health is 200 (warmup window can exceed the watchdog's post-restart wait).
  - Attempt-1 of this card did all the real work but committed nothing → merge-sweep failed it as zero-commit; runtime-config ops tasks still need the 'no-op:' comms marker to pass the verified gate.
