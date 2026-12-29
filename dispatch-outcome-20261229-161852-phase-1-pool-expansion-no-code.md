# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 10 (retry of 160542)

Attempt 10 (con01, 2026-12-29 ~16:18+07). The previous run
(dispatch/20261029-160542, "attempt 9") completed the Phase 5 litellm
wiring and committed it (a447524 + outcome 35ddf98) but its unit exited
nonzero before merge-sweep could land the branch — the same finish-report
flake that hit attempts 7/8. This attempt recovered that work by
cherry-picking both commits onto this branch (clean picks, no conflicts)
and re-verified the live state it claims.

## What this attempt did

- Recovered unmerged work: `git cherry-pick a4475249bfb 35ddf98f4cd` →
  75c14d56849 (stacks/idc02/litellm/config.yaml — 6 zero-price
  GEMINI_FREE_KEYS_07/_08 legs across gemini-3.5-flash-free,
  gemini-3.5-flash-lite-free, gemini-3.1-pro-free) + 47a4c5ea856
  (attempt-9 outcome doc, kept for the trail).
- Live re-verify (ssh, ~16:25+07):
  - stage.json `current_stage=S3` on idc02, mn01, tony-omen, tony-dell
    (con01 local also S3) — 5-host pool.
  - runner-agent Environment carries
    `OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen,tony-dell`
    on all four remote hosts checked.
  - idc02 litellm: `~/.config/litellm/config.yaml` md5
    4f99ceb26c8e0b66615dc0f13e166715 == repo file; service active;
    `GEMINI_FREE_KEYS_07`/`_08` set in mddb-gemini.env (len=53).
  - `/queue` on board-api: all pool hosts reporting fresh heartbeats;
    staged-lane capacity live.
- Phase 5 sibling-restore re-probe: direct
  `gemini-3.5-flash:generateContent` with GEMINI_FREE_KEYS_01 still
  returns HTTP 503 "model is currently experiencing high demand" —
  upstream capacity, not quota. The spec's "reset proves them healthy"
  gate remains unmet → exhausted flash-free legs stay unrestored.

## Result

Everything implementable without Tony is done and merged-pending:
Phases 1, 2, 6 verified done (5-host S3 pool, 8-profile staged set,
producer audit clean); Phase 5 key-mint + leg wiring done and deployed
(a447524 → 75c14d5 here), sibling restore still gated on upstream
503s clearing. Phase 3 remains blocked on Tony running the attested
`lane_gate` S3->S4 fast-track on idc02 (stage.json still S3; OPS-3545
fix a240b8aa merged). Phase 4 stays gated behind S4 evidence.

spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; done = staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified this attempt: stage.json=S3 on 5 hosts (idc02,con01,mn01,tony-omen,tony-dell); env live on all; /queue heartbeats fresh"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; done = queued read-only cards stop falling back to executor=devin"
    status: done
    note: "8-profile set in dispatch_repos.py:956 + runner-agent.py:4571 (verified by attempts 8/9, unchanged)"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "idc02 still S3 — Tony owns the attested fast-track per his fix-then-fasttrack answer; carried by spec-gap card"
  - item: "Phase 4 — S5 branch-code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: not-done
    note: "model picked = litellm/or-deepseek-v4-flash (Tony's answer); profile stays disabled — gated behind S4 evidence"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
    status: partial
    note: "keys minted+propagated, 6 litellm legs wired/deployed/verified (75c14d5); sibling restore NOT done — gemini-3.5-flash still 503 high-demand on re-probe this attempt"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin"
    status: done
    note: "audit merged in prior attempts: 3 executor=devin pins all legitimate; timer-alert already routes free_lane"

## Verify

- `ssh <host> 'cat ~/.local/state/opencode-lane/stage.json'` → S3 on all 5
- `ssh idc02 'md5sum ~/.config/litellm/config.yaml'` →
  4f99ceb26c8e0b66615dc0f13e166715 (== repo stacks/idc02/litellm/config.yaml)
- `ssh idc02 'systemctl --user is-active litellm.service'` → active
- Rollback: `cp ~/.config/litellm/config.yaml.bak-20261229-g07g08
  ~/.config/litellm/config.yaml` on idc02 + restart litellm; repo
  revert = git revert 75c14d56849.

lessons:
  - "a dispatch unit can commit real work then die on the finish-report flake — always check `git branch -a` + `git log origin/master..<branch>` for stranded dispatch branches before assuming prior attempts were no-ops"
  - "cherry-picking the stranded branch's commits (code + its outcome doc) onto the retry branch preserves both the work and the audit trail without re-doing live verification"
