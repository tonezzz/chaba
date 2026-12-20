# Dispatch outcome — mddb-fork-cms-write-path-backpressure-spec-gap-spec-gap (REMAINDER: item 3)

## What changed

Item 3 (VECTOR CHECKPOINT COVERAGE) is still gated on two externals —
Tony's rollout-path answer (board request
`item-3-vector-checkpoint-coverage-is-rea-722a4d` on
`mddb-fork-cms-write-path-backpressure-spec-gap`, OPEN since 09:36, no
answer in answers.jsonl or card comms as of ~10:45) and a healthy
mddb-cms window (service wedged: podman logs silent since 09:18, :11027
backlog=7634, mddbd 82% CPU, `.ann/` still only `chaba-glossary.ann`).
The prod PUT+restart was therefore NOT executed — same gate the prior
dispatch correctly identified.

Instead of re-verifying, this dispatch closed the remaining tooling gaps
in the rollout path (commit `c75e93c9388` on
`dispatch/20261220-102205-remainder-of-mddb-fork-cms-wri`):

**`scripts/mddb/cms-quantization-rollout.py`**
- `verify --expect NAME --wait SEC` — polls the `.ann` dir until
  `<name>.ann` appears (single-shot when `--wait 0`).
- `run` now waits for the pilot collection's checkpoint after restart
  (`--ann-wait`, default 1200s) instead of a single-shot verify that
  could race the boot vector load and false-negative.
- New `recall` subcommand — wraps
  `scripts/mddb/spike-cms-bge/golden_eval.py --skip-doccos` (prod-index
  arm only: recall@5/10 + mrr vs qrels, per-collection breakdown) and
  prints/saves the metrics. This is the recall gate named in the
  recommended rollout option, now one command
  (`recall --label pre-pilot` / `post-pilot`).

**`docs/ssot/jobs/mddb/2026-12-20-mddb-write-backpressure-spill-checkpoints.yml`**
- New `checkpoint_write_path` finding (source-verified on mddb-fork
  @7014ae66): `.ann` writes are NOT shutdown-only — a background
  `annLoop` ticks every 2s and `annCollection.due()` returns true
  immediately when `lastWrite` is zero, so a never-checkpointed
  collection gets its first `.ann` on the first tick after its vector
  load reports `collectionReady`. Steady-state rewrites throttle at
  `MDDB_VECTOR_INDEX_CHECKPOINT_INTERVAL_SEC` (default 300s) or
  `MDDB_VECTOR_INDEX_CHECKPOINT_CHANGES` (default 50000), min spacing
  max(10s, 20× last write); clean shutdown flushes all changed
  collections. Explains `chaba-glossary.ann` dated Dec 13 — last vector
  change, not a missed write.
- `live_state_2026-12-20_1025` refresh + procedure steps now point at
  the new flags/subcommands.

## Live state verified this dispatch

- mddb-cms container up since 08:31 but API dead: `/health` times out
  off-host (100.102.134.91:11027, backlog 7634); localhost refuses —
  port bound to tailscale IP only. Last podman log 09:18 (>1h silence).
- `.ann/` contains only `chaba-glossary.ann` (15416B, Dec 13).
- Writegate image `localhost/mddb:2.19.14-writegate 007952d3b3ad` is
  podman-loaded on idc03 (staged 09:57, inert until quadlet flip; its
  deploy approval is a separate open request — likely the real path to
  a healthy window for the pilot).
- Tool dry-run checks: `verify --expect chaba-docs --wait 0` correctly
  reports MISSING + lists only `chaba-glossary.ann`; `apply` dry-run
  correctly REFUSED on the wedged API; `run` dry-run OK; `py_compile`
  clean; trail-doc YAML valid (pre-commit SSOT gate passed).

## Result / verification

- Executed: none of the prod mutation (approval + health both missing).
- Deliverable delta vs prior dispatch: the pilot is now fully
  self-verifying — `run --collection chaba-docs --yes` ends with proof
  the `.ann` checkpoint landed, and `recall` gives the before/after
  recall gate in one command. When Tony answers the request, the next
  dispatch/operator runs: `recall --label pre-pilot` →
  `run --collection chaba-docs --yes` → `recall --label post-pilot` →
  fleet `apply --all --yes` + restart + `verify`.

## spec_coverage

```yaml
spec_coverage:
  - item: "3. VECTOR CHECKPOINT COVERAGE — persist flat indexes or per-collection quantization rollout"
    status: partial
    note: "Config path chosen + source-verified (prior dispatch); this dispatch added verify --expect/--wait, run waits for .ann, recall subcommand, and checkpoint-write-path semantics to the trail doc. Live PUT+restart on idc03 mddb-cms NOT executed — prod mutation awaits Tony's answer on request item-3-...-722a4d (still open) and the service is wedged (no healthy window; writegate deploy approval also pending)."
```

## Follow-ups / open

- Tony's answer on `item-3-vector-checkpoint-coverage-is-rea-722a4d`
  (options: staged pilot / fleet now / two-step / defer; recommended:
  staged) → next dispatch runs the pilot at the first healthy window.
- The wedge itself is items 1+2 territory: writegate image is staged
  and its deploy request is the likely unblock for BOTH the service and
  the pilot window.
- merge-sweep keeps failing to auto-card the grandparent's remainder
  (HTTP 400 ×6 on `mddb-fork-cms-write-path-backpressure`) — separate
  process bug worth a card if it recurs.

lessons:
- mddb .ann checkpoints are written by a background annLoop (2s tick), not only at shutdown — a never-checkpointed collection's first .ann lands on the first tick after collectionReady; verify-after-restart needs no second restart, just a poll.
- annCollection.due() is immediately true when lastWrite is zero — first checkpoint is prompt; steady-state rewrites throttle at 300s/50k-changes (MDDB_VECTOR_INDEX_CHECKPOINT_*), so an old .ann mtime means "vectors unchanged", not "checkpoint broken".
- mddb-cms :11027 binds the tailscale IP only — localhost curl refuses instantly; off-host timeouts + huge listen backlog (7634) = wedged API, not a dead listener.
- A spec-gap remainder can legitimately produce only tooling/hardening when the remaining step is a gated prod mutation — declare partial honestly; the sweep re-cards and the loop re-checks after Tony answers.
