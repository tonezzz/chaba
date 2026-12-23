# Dispatch outcome — runner-admission-reject-mislabeled-invalidarg

## What changed

`scripts/board/runner-agent.py` (+51 lines):

- New `_profile_admit_reject(tid)` — reads the durable
  `~/.local/share/devin-dispatch/tasks/<tid>/profile-result.json`. When it
  parses to `admit:false` (top-level bool or nested `admit.admit`), it
  returns `"profile admission refused — reasons: <reasons joined by '; '>"`
  verbatim; `""` for admit:true, missing, malformed, or empty input.
- `finish_pass` — on a failed dispatch finish, resolves the task id
  (`ent.tid`, falling back to the `devin-task-<tid>` unit name with
  `-fuN`/`.service` stripped), calls the helper, and on a hit **prepends**
  the reasons to the finish `result` (so they survive board-api's
  `result[:300]` cap and lead `action.result`) **and** appends the same
  line to `notes`, which finish_pass posts as a `/comment` — the card
  comms now show the real rejection instead of only
  `exit=2 INVALIDARGUMENT`.

`scripts/devin/runner-tooling.manifest.json`: `runner_agent` sha256 pin
bumped to the new source hash (pre-commit blocks unpinned runner-agent
changes; sync-runner-tools.sh installs it fleet-wide).

`tests/board/test_executor_contract.py`: new `ProfileAdmitRejectTest`
(4 tests) covering verbatim reasons, admit:true, missing/malformed
file, and admit:false with no reasons.

## Claim-time stage-mismatch check (the "also worth checking" half)

Already implemented: `_staged_lane_defer` (runner-agent.py ~line 2159,
commit `0daf3756c92` "no-burn defer for unadmittable staged envelopes",
2026-12-08) runs `lane_gate.admit()` at claim time for
`executor=opencode` cards with a staged `lane_envelope` targeted at this
host, and defers (card stays queued, no attempt burned, board-visible
reason) when the only blockers are transient lane-capacity reasons:
`wrong_stage`, `quota_exceeded`, `kill_switch`. Mixed reason sets still
defer as long as at least one transient reason is present; pure
contract denials (denied_class, verifier, host, paths) intentionally
still claim and fail loudly so misconfigurations stay visible.

The evidence failure (`wrong_stage:job=S3 lane=S2` +
`weak_verifier:stage requires independent_devin` +
`quota_exceeded:S2 did 5/5`) contains transient reasons, so under
current code it would have deferred at claim. Most likely explanations
for the observed burn: the task predates the 2026-12-08 defer landing,
or idc02's runner-agent was drifted/stale at the time (a recurring
pitfall — kanban-dispatch/runner units on idc02 have run stale
scripts-only copies before). With this change, even when an admission
refusal does reach a launched unit, the board now records why.

## Verification

- `pytest tests/board/test_executor_contract.py` — 141 passed,
  17 subtests (full file, ~6.5 min).
- New tests assert the exact OPS-2200 reason strings appear verbatim.
- Commit `6a13f0d63a4` on `dispatch/25691212-171707-evidence-idc02-local-share-dev`.

## Deploy note

runner-agent is a pinned single-file tool: after merge, hosts pick it
up via `scripts/devin/sync-runner-tools.sh` (manifest pin updated in the
same commit). idc02 drift should be re-checked there per the standing
pitfall (`sha256sum ~/.local/bin/runner-agent` vs checkout copy).

lessons:
- runner-agent.py changes REQUIRE a same-commit sha256 bump in
  scripts/devin/runner-tooling.manifest.json or pre-commit blocks.
- profile-result.json lives at
  ~/.local/share/devin-dispatch/tasks/<tid>/ — it's the durable
  admission verdict when the unit exits 2 (INVALIDARGUMENT is just
  systemd's label for exit code 2, not a real error class).
- Claim-time staged-envelope defer (_staged_lane_defer) already covers
  wrong_stage/quota_exceeded/kill_switch; only non-transient contract
  denials still burn an attempt by design.
