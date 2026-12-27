# Dispatch outcome — mddb-fork-cms-write-path-backpressure-spec-gap-spec-gap-spec (REMAINDER: item 3, dispatch 4)

## What changed

Item 3 (VECTOR CHECKPOINT COVERAGE) remains gated on the same two
externals as the previous three dispatches — verified again live this
run (~10:46–10:55 +07):

- Board request `item-3-vector-checkpoint-coverage-is-rea-722a4d` on
  `mddb-fork-cms-write-path-backpressure-spec-gap` is still **OPEN**
  (checked via board-api ~10:47; no answers.jsonl lines for this task).
- mddb-cms :11027 still **wedged**: unit `active` since 08:31
  (NRestarts=0) but journal silent since 09:18 (>1.5h), TCP connect to
  100.102.134.91:11027 times out, `.ann/` still only
  `chaba-glossary.ann`, idc03 load 5.2–7.5 on 4 cores. Writegate image
  `localhost/mddb:2.19.14-writegate` still staged, quadlet not flipped.

The prod PUT+restart was therefore NOT executed — it is a prod mutation
requiring Tony's approval, and no healthy window exists.

Instead this dispatch closed the last tooling gap so whichever rollout
option Tony picks is a **single command** (commit `2615a126e79` on
`dispatch/20261220-104456-remainder-of-mddb-fork-cms-wri`):

**`scripts/mddb/cms-quantization-rollout.py`**
- New `coverage` subcommand — per-collection table of quantization
  config vs `<name>.ann` checkpoint present; prints
  `coverage: N/M collections checkpoint-covered`. This is the progress
  metric for the fleet pass (rc=1 until fully covered).
- `run --all` — the "fleet now" path in one command: apply --all +
  restart + wait for EVERY non-skip collection's `.ann` (new
  `wait_checkpoints` plural poll, `--ann-wait` ceiling) + coverage
  report. `--two-step` supported (phase 2 = `run --all --yes` again).
- `apply --collection` now refuses fast on an unhealthy API instead of
  burning 3×30s config-GET retries against a wedged listener.
- Argparse: `run` takes exactly one of `--collection|--all` (validated).

**`docs/ssot/jobs/mddb/2026-12-20-mddb-write-backpressure-spill-checkpoints.yml`**
- `live_state_2026-12-20_1050` — fresh wedge/request/image state.
- Procedure step 4 rewritten: fleet = `run --all --yes` (+ `coverage`
  for progress); noted `--ann-wait ~2400` on the saturated host.
- `nature`/`followups` updated for the new subcommands.

New live-state fact recorded: primary mddb :11023 is HEALTHY but has
embeddings OFF since 2026-12-07 — no vectors, so no `.ann` is expected
there; its ssot `collection_config quantization=int8+diskOnlyVectors`
entry is moot until embeddings return. mddb-cms remains the only plane
with the vector mass this spec targets.

## Live state verified this dispatch

- `systemctl --user is-active mddb-cms.service` → active since 08:31,
  NRestarts=0; `journalctl --since 09:00` last entry 09:18 (29min-elapsed
  /v1/add write-timeout warnings — the wedge signature).
- `podman unshare ls .../mddb.db.ann/` → `chaba-glossary.ann` only.
- `podman images` → writegate + embedstorm + quantpersist all loaded;
  unit env unchanged (still embedstorm).
- Primary :11023 `/health` → healthy (contrast confirming :11027 wedge
  is service-level, not host/network).
- Tool checks: `py_compile` clean; `coverage`/`apply`/`run` refuse
  cleanly on the wedged API; `wait_checkpoints` exercised live via ssh
  (correctly reported a fake collection missing after timeout);
  trail-doc YAML valid; pre-commit SSOT gate passed.

## Result / verification

- Executed: none of the prod mutation (approval + health both missing).
- Deliverable delta vs dispatch 3: the fleet-now option no longer needs
  manual command sequencing — `run --all --yes` does apply+restart+
  wait-all-`.ann`+coverage; `coverage` gives operators/dispatchers a
  one-command progress check at any point in the rollout.
- When Tony answers the request, next steps are unchanged:
  staged → `recall --label pre-pilot` → `run --collection chaba-docs
  --yes` → `recall --label post-pilot` → `run --all --yes` + `coverage`;
  fleet-now → `recall --label pre-fleet` → `run --all --yes` →
  `recall --label post-fleet`.

## spec_coverage

```yaml
spec_coverage:
  - item: "3. VECTOR CHECKPOINT COVERAGE — persist flat indexes or per-collection quantization rollout"
    status: partial
    note: "Config path chosen + source-verified (dispatches 1-2); tooling now complete end-to-end (dispatch3: verify --expect/--wait + recall gate; dispatch4: coverage metric + run --all fleet path). Live PUT+restart on idc03 mddb-cms NOT executed — prod mutation awaits Tony's answer on request item-3-...-722a4d (still open) and the service is wedged >1.5h (journal silent since 09:18, .ann only chaba-glossary)."
```

## Follow-ups / open

- Tony's answer on `item-3-vector-checkpoint-coverage-is-rea-722a4d`
  (staged pilot / fleet now / two-step / defer; recommended: staged) →
  next dispatch or operator runs the commands above at the first
  healthy window.
- The wedge itself is items 1+2 territory: writegate image staged,
  its deploy approval likely the real unblock for BOTH the service and
  the pilot window.
- merge-sweep still fails to auto-card the grandparent's remainder
  (HTTP 400 ×10+ on `mddb-fork-cms-write-path-backpressure`) — separate
  process bug, already flagged; recurs every sweep.

lessons:
- mddb-cms :11027 binds the tailscale IP only — TCP connect timeout (not refused) + silent journal = wedged listener; cross-check a sibling instance's /health (primary :11023 was healthy) to isolate service vs host.
- ssot.services.yml collection_config quantization=int8+diskOnlyVectors on the PRIMARY mddb is moot while embeddings are OFF — no vectors means no quantized index and no .ann; don't expect checkpoint coverage there until embeddings return.
- For set-valued checkpoint waits, poll the ann dir once per tick and diff against the wanted set — per-name waits don't scale to a 20-collection fleet pass.
- A spec-gap remainder can legitimately produce only tooling/hardening when the remaining step is a gated prod mutation — declare partial honestly; the sweep re-cards and the loop re-checks after Tony answers. (4th dispatch on this item — consider whether the request needs escalation if it stays open much longer.)
