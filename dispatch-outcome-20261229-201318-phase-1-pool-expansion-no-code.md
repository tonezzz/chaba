# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 11

Attempt 11 (mn01, 2026-12-29 ~20:13+07). Prior attempt (10, con01)
verified all implementable phases done and cherry-picked the stranded
Phase 5 commits; this attempt re-verified live state, found NEW drift
between repo SSOT and the live idc02 litellm config, and reconciled it.

## What this attempt did

- Re-verified Phase 1 live (ssh, ~20:15+07): stage.json
  `current_stage=S3` on all 5 pool hosts (idc02, con01, mn01,
  tony-omen, tony-dell); mn01's entry carries the Tony fast-track
  attestation (sha256 cda6a589…). `OPENCODE_STAGED_LANE_HOSTS=
  idc02,con01,mn01,tony-omen,tony-dell` present in runner-agent
  Environment on all four remote hosts + mn01 local. lane_gate
  jobs_completed S3: idc02=51, mn01=6, con01=6, tony-omen=5,
  tony-dell=0 (promoted 03:10Z today) — staged envelopes have been
  claimed on >=3 hosts (>=4 with jobs).
- Phase 2 re-verified in repo: STAGED_LANE_PROFILES (dispatch_repos.py:956)
  and S3_STAGED_PROFILES (runner-agent.py:4571) both carry the 8-profile
  set {ops-readonly, ssot-research, storage-dryrun, paid-frontier-report,
  doc-draft, info-find, mddb-sequence, gs-capture-eval}; classes stay
  (read_only, report); code-intent guards intact.
- Phase 6 spot re-audit: only producer pinning executor=devin is
  scripts/ops/conformance-frontier.py:584 — legitimate: the sweep card
  writes docs/reports/conformance/verdicts/*.json (outside S3 staged
  roots; that is exactly what S4 artifact-write unlocks), runs
  conformance-frontier.py record (state mutation), and files kanban
  cards. timer-alert routes free_lane unpinned. No change needed.
- Phase 5 NEW WORK — repo/live drift found and fixed:
  - Live idc02 ~/.config/litellm/config.yaml (mtime ~20:09, after
    attempt 10) had been narrowed: gemini-3.5-flash-free serves only
    _05+_06+_07+_08; repo (commit 84fa8be, "restored to all 10") still
    declared all 10 keys. No branch carried the narrow.
  - Re-probed upstream: gemini-3.5-flash on _01 → HTTP 503 "high
    demand" UNAVAILABLE; _05 → 503; _07/_08 timed out at 20s (thinking
    model, inconclusive); gemini-3.5-flash-lite → HTTP 200. The whole
    flash upstream is degraded right now — the live narrow is correct
    for today and the repo's all-10 claim would re-widen into the
    failure storm on the next config sync.
  - Committed d284bd28b2c narrowing repo flash-free group to
    _05.._08 with the restore-gated comment (matches live exactly;
    yaml.safe_load + deployment-group diff verified identical).
- Phase 3 re-verified still blocked: idc02 stage.json = S3 — Tony owns
  the attested lane_gate S3->S4 fast-track (answer: fix-then-fasttrack;
  OPS-3545 fix a240b8aa merged). Remainder carried by spec-gap card
  opencode-lane-capacity-expansion-grow-ca-9b8d90-spec-gap (column
  review).
- Phase 4 stays gated behind S4 evidence; model pick on record =
  litellm/or-deepseek-v4-flash (Tony's answer).

## Result

Phases 1, 2, 6 done and live-verified. Phase 5: keys minted + legs
wired + deployed; sibling-leg restore is probe-gated and upstream
flash is still 503 — live correctly serves the narrowed _05.._08
group and repo SSOT now matches (d284bd2). Phase 3 needs Tony's
attested fast-track on idc02; Phase 4 follows S4.

spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; done = staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified: S3 on 5 hosts w/ attestation on mn01; env live fleet-wide; S3 jobs_completed on 4 hosts (idc02=51, mn01=6, con01=6, tony-omen=5)"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; done = queued read-only cards stop falling back to executor=devin"
    status: done
    note: "8-profile set in dispatch_repos.py:956 + runner-agent.py:4571; classes/guards unchanged"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "idc02 still S3 — Tony owns attested fast-track; remainder on spec-gap card (review)"
  - item: "Phase 4 — S5 branch-code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: not-done
    note: "model picked = litellm/or-deepseek-v4-flash; gated behind S4 evidence"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
    status: partial
    note: "keys minted+propagated, legs wired+deployed; all-10 restore (84fa8be) re-narrowed live to _05.._08 at ~20:09Z — repo reconciled to live in d284bd2; full sibling restore still gated: gemini-3.5-flash 503 on _01/_05 this attempt"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin"
    status: done
    note: "re-audited: sole pin = conformance-frontier.py:584, legitimate (docs/reports writes need S4); timer-alert unpinned"

## Verify

- `ssh <host> 'python3 -c "import json;print(json.load(open(\"$HOME/.local/state/opencode-lane/stage.json\"))[\"current_stage\"])"'` → S3 on all 5
- `ssh <host> 'systemctl --user show runner-agent -p Environment' | grep STAGED` → 5-host list
- `ssh idc02 'python3 - <<EOF ...'` deployment-group diff repo vs
  ~/.config/litellm/config.yaml → identical after d284bd2 merges
- Rollback for the narrow: git revert d284bd28b2c restores the
  all-10 declaration (only safe once probes show flash healthy).

lessons:
  - "live host config can be narrowed by a non-dispatch actor minutes before your claim — always diff deployed litellm/runner configs against repo SSOT, not just re-verify the last attempt's claims"
  - "gemini-3.5-flash 503 'high demand' is upstream capacity, not per-key quota — it hits every free key at once; per-key restore gating needs a healthy-model probe, and curl --max-time 20 can false-negative on this thinking model (use 75s+)"
