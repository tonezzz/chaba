# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 6

Attempt 6 (mn01, 2026-12-29 ~08:37+07). Prior attempt (074159) already
landed the full code/env diff — auto-merged to origin/master as
6f402834 at 08:19 after the test gate passed (320 tests). This attempt
re-verified live state, confirmed the OPS-3545 blocker fix merged, and
recorded the remaining Tony-side gates. Trail:
docs/ssot/jobs/ops/2026-12-29-opencode-lane-capacity-live-verify.yml
(commit fab4931 on this branch).

## What this attempt did

- Verified mn01 + tony-omen stage.json = S3 with operator fast-track
  attestations in history (by=tony).
- Verified OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen in
  runner-agent.service Environment on mn01 (local), con01, tony-omen
  (ssh systemctl show); host_vars codified for all four.
- Verified idc02's installed runner-agent == repo master (8-profile
  S3_STAGED_PROFILES). Found mn01/con01/tony-omen snapshots one merge
  behind (5-profile set) — self-heals via chaba-repo-sync +
  runner-agent._self_update on the next poll once the manifest pin
  matches; fail-closed until then.
- Confirmed OPS-3545 fix (doc-draft tool_denial) merged a240b8aa
  05:25 — Phase 3's code blocker is gone; the S3->S4 fast-track is
  Tony's pending action per his 08:32 answer.
- Confirmed Phase 5 state: _07/_08 slots reserved in litellm config
  comments; mddb-gemini.env on idc02 still lacks _07/_08 (Tony minting);
  flash-free leg restore waits for the ~07:00Z quota reset.
- Phase 6 audit (merged earlier): 3 executor=devin producer pins all
  legitimate; no change needed.

## Result

No new code required — the spec's implementable portions are merged
and live-verified. Remaining items are explicitly Tony-gated or
time-gated (see spec_coverage). Committed the verification trail yml.

spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 + OPENCODE_STAGED_LANE_HOSTS on 4 hosts; done = staged envelopes claimable on >=3 hosts"
    status: done
    note: "stage.json S3 + fast-track attestations live on both; env drop-in verified on all 4 hosts; pool-proof card claimed on mn01/idc02/con01 2026-12-28 (merged 6f402834)"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; done = read-only cards stop falling back to executor=devin"
    status: done
    note: "8 profiles staged (info-find/mddb-sequence/gs-capture-eval added after per-profile gate verification; ops-remote-read/proposal-only/plan-route-only/branch-code/artifact-write correctly excluded); merged + tests green"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence on idc02, then promote"
    status: partial
    note: "OPS-3545 poison fix merged (a240b8aa); Tony chose fix-then-fasttrack and owns the S3->S4 attested promote — idc02 still S3 at verify time; S4 evidence jobs exist (s4-artwrite smoke + drill envelopes)"
  - item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "model picked by Tony = litellm/or-deepseek-v4-flash, registered in STRONG_MODELS+PRICE_TABLE (merged); profile stays disabled — enable is inert below S5 and gated on promote evidence that can't exist before S4"
  - item: "Phase 5 — upstream quota: mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
    status: not-done
    note: "Tony answered 'mint — I'll mint the 4 keys' (08:35); _07/_08 absent from idc02 mddb-gemini.env at verify time; leg restore additionally waits for the daily quota reset"
  - item: "Phase 6 — producer hygiene: audit auto-queue producers pinning executor=devin"
    status: done
    note: "audit complete (merged trail): 3 pins verified legitimate, timer-alert already routes free_lane — no producer change needed"

## Verify

- `ssh <host> 'python3 -c "import json;print(json.load(open(\"/home/tony/.local/state/opencode-lane/stage.json\"))[\"current_stage\"])"'` on mn01/tony-omen -> S3
- `systemctl --user show runner-agent -p Environment | grep STAGED` on the 4 hosts
- `grep S3_STAGED_PROFILES ~/.local/bin/runner-agent` on each host (idc02 already at 8; others converge within ~1h)
- Card comms carry the full attempt trail.

lessons:
  - "runner-agent deployed path is ~/.local/bin/runner-agent (no .py); the Nov-19 runner-agent.py next to it is a stale decoy — md5 the right file before declaring drift"
  - "mn01/con01/tony-omen runner-agent snapshots lag ~1 merge until chaba-repo-sync + _self_update converge them; new-profile claim denials in that window are fail-closed, not a bug"
  - "lane_gate review decision=rollback is sticky — old poison-card ledger entries never age out, which is exactly why operator fast-track exists; don't re-run review expecting the OPS-3545 fix to flip it"
  - "multi-attempt dispatch cards: check `git log origin/master --grep=<card-ref>` and card comms before re-doing work — attempt 5 had already merged everything"
