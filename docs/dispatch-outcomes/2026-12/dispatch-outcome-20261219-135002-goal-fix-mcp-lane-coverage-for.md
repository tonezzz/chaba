# dispatch outcome — mcp-devin-lane-coverage (attempt 3)

## Result: no-op — work already landed and verified

This card's goal was already satisfied by the prior dispatch before this
attempt started:

- Commit `3a6aba6fe7c` (`fix(mcp-inventory): devin lane coverage treats
  unreachable scope hosts as unobserved`) is an ancestor of this
  worktree's HEAD (branched from `origin/master`).
- Merge-sweep merged `2cba3937` (dispatch/25691219-130436-...) ->
  `origin/master` at 2026-12-19 13:20 and auto-closed the card as
  `verified: true` with `auto_close.note: verified — exit_code=0`.
- Card comms (2026-12-19 13:09/13:14) record the fix: `_row_verdict_devin`
  in `scripts/mcp-inventory.py` marks expected servers scoped only to
  unreachable `agent_lane_hosts` as `unobserved` (excluded from the
  coverage denominator, never `missing`) — fixing the false 90.9%/
  missing `mcp.colab_upstream` + `mcp.ha_mn_ha_dev` findings caused by
  the union observer dropping unreachable hosts (e.g. tony-omen down).
- The 2026-12-18 mcp-fleet report already shows the devin lane at 100%
  coverage — the named finding had cleared; this fix addressed the
  recurrence mode.

## Verification performed in this run

- `git merge-base --is-ancestor 3a6aba6fe7c HEAD` → true; `2cba3937` → true.
- `grep` confirms `_row_verdict_devin` + `unobserved` logic present in
  `scripts/mcp-inventory.py` (lines ~980–1164).
- `uv run --with pytest --with pyyaml python3 -m pytest
  tests/test_mcp_inventory.py -x -q` → **24 passed**.

## Notes

- Attempt 3 was queued before the prior dispatch's close-out propagated;
  nothing new to implement.
- Card comms post failed: board-api (`http://127.0.0.1:8787`) is not
  reachable from this host (connection refused). The 'no-op' marker is
  recorded here and in the card's existing verified comms trail.

## How to verify

```
uv run --with pytest --with pyyaml python3 -m pytest tests/test_mcp_inventory.py -q
```

## lessons:

- A card re-dispatched after its fix already merged is a no-op: check `git merge-base --is-ancestor` for the prior outcome's commit before re-implementing.
- board-api is not reachable from tony-macbook dispatch hosts — card comms via 127.0.0.1:8787 fail there; record no-op status in the outcome doc instead.
