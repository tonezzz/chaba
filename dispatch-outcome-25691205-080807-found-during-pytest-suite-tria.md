# Dispatch outcome — ada-voice checkout drift on tony-omen

Card: `ada-voice-checkout-drift-on-tony-omen-st-60fe6d` (ref ADA-1648)
Host: tony-dell dispatch worktree; remote work on tony-omen over SSH.

## What was done

### 1. tony-omen `~/CascadeProjects/ada-voice` reconciled to main

- Snapshotted the drift to `/tmp/ada-voice-drift-snapshot-20261205/`
  (dirty `scripts/ops-health-report.py`, `ops-health-report.py.bak-20261129`,
  and the origin/main reference copy).
- Verified `diff -q` — the uncommitted file is **byte-identical** to
  `origin/main:scripts/ops-health-report.py`, so the hotfix was fully
  redundant.
- `git restore` the file, moved the `.bak` into the snapshot, switched
  `feat/ada-ocb-ssot-search` → `main`, fast-forwarded `aa31f29..1c9e208`
  (114 commits). Final state: `## main...origin/main`, clean tree.
- The stale local branch `feat/ada-ocb-ssot-search` was left in place —
  it is NOT merged into main (`merge-base --is-ancestor` = false), kept
  as a recovery path.
- Note: tony-omen's `origin/main` was already fresh at `1c9e208`
  (contains 04aa253) — someone fetched since the card was filed. The
  card's "stale at eaf4eba" observation was outdated by run time.

### 2. `tests/test_publisher_mddb_retry.py` made hermetic

- The ops script is no longer read from the sibling checkout's working
  tree. It is materialized from ada-voice `origin/main` into a tmp dir
  via `tests/ada/_checkout` (`materialize_main` / `materialize_ref`).
- Resolution order: `origin/main` when it contains the MEM-1507 fix
  (`merge-base --is-ancestor 04aa253`) → one bounded
  `git fetch origin +refs/heads/main:refs/remotes/origin/main`
  (60 s, `GIT_TERMINAL_PROMPT=0`) when the remote-tracking ref is stale
  → pinned `04aa253` when the object exists locally → ops pair skipped
  when nothing usable is reachable (same degradation as a missing
  checkout before).
- `backend*` is evicted from `sys.modules` around the exec and restored
  after, so the script's `from backend...` binds the materialized
  tree's backend package rather than a stale cached one.
- Checkout resolution now follows the tests/ada convention: `ADA_PI` →
  `ADA_VOICE_ROOT` → `~/CascadeProjects/ada-voice`.

### 3. Trail

- `docs/ssot/jobs/ops/2026-12-05-ada-voice-checkout-drift-tony-omen.yml`

## Verification

- `python3 -m pytest tests/test_publisher_mddb_retry.py -q` on tony-dell
  → **5 passed**. tony-dell's own ada-voice checkout sits on
  `ada-consult-pr12-edit` whose `ops-health-report.py` has zero
  `ROUTE_WAIT_S`/`/v1/stats` hits (predates the fix) — the pass proves
  the materialized tree was exercised, not the working tree.
- Stale-ref fixture (local clone with `origin/main` pinned to pre-fix
  `c95a5c1`): unreachable origin → pinned `04aa253` fallback produced a
  gated script; reachable origin → fetch refreshed `origin/main` to
  `1c9e208` and the `materialize_main` path was used.
- `ADA_PI=/nonexistent` → 5 skipped.

## Commits (dispatch branch, not pushed)

- `917d58ead73` test(publisher-mddb-retry): materialize ada-voice main, drop live-checkout read
- `1d5e8fb5802` docs(jobs): trail for tony-omen ada-voice drift reconcile + hermetic test

## How to verify

```
ssh tony-omen 'cd ~/CascadeProjects/ada-voice && git status -sb'
# expect: ## main...origin/main  (clean)
python3 -m pytest tests/test_publisher_mddb_retry.py -q   # 5 passed
```

lessons:
- Card specs age: tony-omen's origin/main was already fresh (1c9e208) by run time — always re-verify the claimed stale state before engineering around it.
- `git merge-base --is-ancestor <fix> <ref>` is a cheap, content-independent way to gate test materialization on "ref contains the fix".
- exec'ing a script that does `from backend...` binds whatever `backend*` is already in sys.modules — evict around the exec or a stale cached package silently wins over sys.path order.
- Snapshot-then-restore is safe for redundant dirty files: `diff -q` working file vs `git show origin/main:<path>` proves nothing is lost before `git restore`.
