# Dispatch outcome — staged-profile-closeout-lifecycle-mismatch

Card: `staged-profile-closeout-lifecycle-mismatch`
Branch: `dispatch/20261230-033829-found-by-ops-2747-lane-pilot-2`
Result: **no source changes required — both reported defects are already fixed on master and verified live.** This dispatch adds only this outcome doc.

## What I verified

1. **Stage-floor closeout defect — already fixed.**
   - `finish_profile_dispatch` no longer compares `metric.stage`/`run.admit.stage` to `env.stage` by equality. It treats `env.stage` as the profile's minimum declared stage and requires the admitted/executed stage to be `>=` that floor via `lane_gate.STAGE_ORDER` (`scripts/board/runner-agent.py` ~L1887-1907).
   - Landed as `5c4f1cd480e` (`fix(opencode-lane): staged closeout treats env.stage as floor, not equality (OPS-3553)`) with regression test `test_staged_closeout_accepts_min_stage_floor`.
   - Related held-closeout recovery also landed: `f3a9529be32` (`reverify_pass` for held `opencode:profile-run` closeouts, KNB-3558).

2. **Zero-commit merge-sweep defect — already fixed.**
   - `merge-sweep.py` has `profile_run_gate()`: for `executor=opencode:profile-run`, complete taskdir closeout evidence (`profile-verified.json` + `artifact_landed` + verifier pass + `artifact.out`) satisfies the verified gate without requiring a branch diff; incomplete evidence holds instead of failing/requeueing (`scripts/board/merge-sweep.py` ~L444-455, L1407-1455, L1517-1561).
   - Landed as `5c22dd720c6` (`merge-sweep: recognize gitignored-artifact profile-run lanes in verified gate`, card `ops-merge-gate-gitignored-artifact`).
   - Additional hardening landed as `9eb3700c70e`: `finish_profile_dispatch` force-adds/commits the verified artifact into the session branch when possible; commit failure downgrades to a note and does not unverify.

3. **Live proof the success path now works.**
   - `timer-alert-idc02-litellm-ledger` (2026-12-29): envelope `stage: S1`, lane executed at S3, comms show `S3 read-only report verified ... artifact committed to session branch` / `artifact commit failed`, then `merge-sweep: verified — auto-closed (column -> done)`. This is exactly the S1-floor/S3-executed + gitignored-artifact path the card described.
   - `opencode-doc-draft-pool-proof-20261228-b` also reached `profile-run artifact verified` through the same gate.

4. **Tests run in this worktree.**
   - `python3 -m pytest tests/board/test_executor_contract.py -q` → **163 passed, 19 subtests passed**
   - `python3 -m pytest tests/board/test_merge_sweep.py -q` → **122 passed**

## Spec coverage

```yaml
spec_coverage:
  - item: "Fix finish_profile_dispatch closeout stage comparison (env.stage floor vs admitted lane stage)"
    status: done
    note: "Already on master in 5c4f1cd480e; admit/metric stage must be >= env.stage floor, regression test present"
  - item: "Make verifier-passed staged runs satisfy merge-sweep without requiring branch diff / provide mergeable evidence convention"
    status: done
    note: "Already on master: profile_run_gate 5c22dd720c6 + artifact commit 9eb3700c70e; live card timer-alert-idc02-litellm-ledger auto-closed verified 2026-12-29"
```

## Notes for the board

- This card duplicates/umbrella-covers `staged-closeout-min-stage-envelope-mismatch` (OPS-3553, stage floor) and `ops-merge-gate-gitignored-artifact` (merge-sweep zero-commit gate). Both are fixed; this card can close as verified-noop once the outcome doc lands.
- No runner/merge-sweep code was changed in this dispatch.

lessons:
- Staged lane `env.stage` is a floor (OPS-2626), not the executed stage — closeout must accept admitted/metric stage >= floor, never equality to env.stage.
- `opencode:profile-run` deliverables are gitignored `evals/` artifacts; merge-sweep verifies from taskdir `profile-verified.json`/`artifact.out`, not commit delta.
- Before re-implementing a dispatch card, `git log -S` plus live card comms can show it was already fixed by a sibling card; this one was fully covered upstream.
