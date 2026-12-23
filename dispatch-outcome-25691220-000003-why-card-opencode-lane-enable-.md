# dispatch-outcome — opencode-lane-generalize-staged-dispatch-91f093 (KNB-2727)

## What changed

The staged opencode dispatch window is generalized from the single
host `idc02` to a host pool `{idc02, con01}` (pool sentinel design:
envelopes keep `target_host` naming one pool member; any pool host may
claim and its own `lane_gate.admit` probe gates admission after
rebinding `target_host` to itself).

- `scripts/board/dispatch_repos.py` — `STAGED_LANE_HOSTS` pool +
  `staged_lane_hosts()`/`staged_lane_primary()` with
  `OPENCODE_STAGED_LANE_HOSTS` env override; `_lane_envelope_plan`,
  `lane_envelope_queue_staged`, `free_lane_blocked` updated. Unpinned
  pool cards no longer get `action.target_host`; pool-member pins are
  honored and narrow claims.
- `scripts/board/runner-agent.py` — `_staged_lane_hosts()` mirror;
  `_staged_lane_defer` pool semantics + admit probe; **latent bug
  fixed**: the transient-admit probe is now wired into `_claimable`
  (both executor=opencode and routed-envelope branches) so
  wrong_stage/quota_exceeded/kill_switch/supervised_required/
  weak_verifier defer WITHOUT burning an attempt;
  `prepare_profile_dispatch` rebinds `env.target_host=HOST` for pool
  members and gates on pool membership.
- `scripts/board/board-api.py` — queue comms reports `lane_pool=`;
  remote-diagnosis contract accepts any pool member with matching
  envelope/action pins.
- `evals/opencode-lane/profiles/paid-frontier-report/profile.yml` —
  `target_host.allowed: [idc02, con01]`.
- Tests updated in `test_lane_envelope_staging.py`,
  `test_executor_contract.py`, `test_lane_routing_consistency.py`
  (pool-pin staging, con01-claims-idc02-envelope, non-pool defer,
  admit-probe-at-claim coverage).
- Trail doc: `docs/ssot/jobs/ops/2026-12-20-opencode-lane-pool.yml`.

## Result / verification

`pytest tests/board/test_lane_envelope_staging.py
tests/board/test_lane_routing_consistency.py` — 80 passed.
`test_executor_contract.py -k "UnstagedOpencodeHold or KkMac or
Claude"` — all 8 UnstagedOpencodeHold tests pass; the only failures
(KkMac x2, Claude devin-path x1, StartTaskLaneTest x8 in the earlier
full run) reproduce identically on clean HEAD — live devin-lane fleet
semaphore, environmental, unrelated to this change.

Done-condition: met at code level — a pool host with OPENCODE_LANES=1
+ opencode bin + admitting stage claims a queued staged card; hosts
outside the pool or below stage defer with no attempt burned.
End-to-end con01 proof still waits for its S3 promotion (sibling
card); idc02 remains the live proof host.

Rollback: `OPENCODE_STAGED_LANE_HOSTS=idc02` env override on
runner-agent + board-api hosts restores single-host staging, no code
push.

spec_coverage:
  - item: "1. dispatch_repos.py — STAGED_LANE_HOST -> pool; decide queue staging pin semantics; fallback/unsatisfiable pin checks follow"
    status: done
    note: "STAGED_LANE_HOSTS={idc02,con01}+env override; pool sentinel chosen (envelope keeps one pool member, action.target_host dropped when unpinned); lane_envelope_queue_staged/free_lane_blocked/_lane_envelope_plan all pool-aware"
  - item: "2. runner-agent.py _claimable pins + _staged_lane_defer pool membership + rebind before admit"
    status: done
    note: "_staged_lane_hosts() mirror; _staged_lane_defer rebinds env2.target_host=HOST and probes admit; action pins still enforced in _claimable"
  - item: "3. prepare_profile_dispatch — pool membership + rebind env.target_host=HOST before expected-fields check"
    status: done
    note: "rebind at ~line 4198; admission gate _host_key() in pool; action.target_host absent-or-matching"
  - item: "4. LATENT BUG — wire transient-admit probe into _claimable so unadmittable envelopes defer without burning an attempt"
    status: done
    note: "probe wired in both ex==opencode and routed-envelope branches; tests assert claimable()=='' on transient denies"
  - item: "5. paid-frontier-report profile.yml target_host.allowed -> pool"
    status: done
    note: "allowed: [idc02, con01]; other profiles audited — branch-code-supervised-pilot/gs-capture-eval deliberately unchanged"
  - item: "6. Tests updated across the 7 listed files"
    status: done
    note: "test_lane_envelope_staging, test_executor_contract, test_lane_routing_consistency updated + new pool coverage; test_queue_starvation/test_lane_gate/test_opencode_profiles/test_runner_agent_lane needed no pin changes (remaining failures are pre-existing live devin-lane semaphore, verified on clean HEAD)"
  - item: "Done-condition: pool host with OPENCODE_LANES=1 + opencode + admitting stage claims staged card; non-pool/below-stage defer cleanly"
    status: partial
    note: "code + unit tests prove the claim path; con01 end-to-end proof blocked on its S3 promotion (sibling card) — idc02 remains live proof host"
  - item: "Trail doc docs/ssot/jobs/<domain>/<date>-<slug>.yml or reports/"
    status: done
    note: "docs/ssot/jobs/ops/2026-12-20-opencode-lane-pool.yml"

lessons:
  - "claimable() probing lane_gate.admit makes tests host-state-dependent — stub oc_profiles_module().lane_gate.admit whenever the contract is 'capable host'."
  - "The devin-lane fleet semaphore is live state: start_task tests fail with 'fleet devin concurrency cap reached' on any host with board-api reachability — verify against clean HEAD before attributing to your diff."
  - "Pool sentinel beats dropping action.target_host: keep envelope.target_host naming one member for audit, let per-host admit rebind to the serving host — mirrors how prepare_profile_dispatch already rewrote the envelope."
