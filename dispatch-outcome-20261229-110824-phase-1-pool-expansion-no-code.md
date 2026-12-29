# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 8

Attempt 8 (con01, 2026-12-29 ~11:10+07). All implementable spec work was
already merged by attempts 3–7; this attempt re-verified live state, found
one NEW blocker (Phase 5 keys still placeholders), and raised a board
request. No new code required.

## What this attempt did

- Read card comms + prior outcome docs (attempt 7 = dispatch/20261229-094821)
  — confirmed prior "failed" finish was a unit-exit flake; its merge
  `993e5bd6` is in origin/master.
- Live re-verify (ssh) on mn01, tony-omen, idc02, tony-dell, localhost:
  - every host `stage.json` → `current_stage=S3` (**tony-dell is now in
    the pool too** — 5 hosts).
  - every host runner-agent Environment carries
    `OPENCODE_LANES=1`, `OPENCODE_BIN`, and
    `OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen,tony-dell`
    (superset of spec's 4 — tony-dell added since attempt 7).
- Repo verify: `STAGED_LANE_PROFILES` (dispatch_repos.py:956) and
  `S3_STAGED_PROFILES` (runner-agent.py) both carry the 8-profile S3 set
  {ops-readonly, ssot-research, storage-dryrun, paid-frontier-report,
  doc-draft, info-find, mddb-sequence, gs-capture-eval}; comment documents
  why ops-remote-read/proposal-only/artifact-write/branch-code stay out.
  Phase 6 audit stands (3 executor=devin pins all legitimate).
- Phase 5 probe (NEW): `GEMINI_FREE_KEYS_07`/`_08` in
  `~/.config/secrets/mddb-gemini.env` on BOTH idc02 and idc03 are
  **commented-out empty placeholders** (len=0). Live probe: _05 returns
  200 on gemini-3.5-flash-lite / 429 on flash (quota exhausted, as
  documented); _07/_08 403 on every model because the key value is unset.
  Tony's "I'll mint the 4 keys" has not landed in the env files yet.
  → Did NOT wire config legs (litellm `os.environ/` refs would fail).
- OPS-3545 dependency for Phase 3 confirmed merged: card
  `doc-draft-agent-local-tool-denial-fails-a90740` → done, merge
  `a240b8aa` 05:25. Tony's answer was fix-then-fasttrack with Tony
  running `lane_gate` S3->S4 himself; idc02 still S3 — his action pending.
- Raised board request `phase-5-blocker-gemini-free-keys-07-08-a-20d2b3`
  covering both the empty keys and the pending S4 fast-track.

## Result

Phases 1, 2, 6 done and live-verified (pool now 5 hosts at S3). Phase 3
blocked on Tony's attested `lane_gate` S3->S4 run on idc02 (prereq fix
merged; he owns the attestation). Phase 4 blocked behind S4 evidence.
Phase 5 blocked on Tony pasting real key values into mddb-gemini.env —
then legs can be wired; the _01.._04/_09/_10 flash-free restore
additionally waits for the ~07:00Z quota reset + health probe (still
~3h out at verify time).

spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; done = staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified this attempt: stage.json=S3 on 5 hosts (idc02,con01,mn01,tony-omen,tony-dell), env live on all; pool claims recorded 2026-12-28 (merged 6f402834)"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; done = queued read-only cards stop falling back to executor=devin"
    status: done
    note: "8-profile set live in both mirrors; per-profile gate verification documented at dispatch_repos.py:939-958"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: partial
    note: "OPS-3545 poison fix merged (a240b8aa, card done); idc02 still S3 — Tony runs the attested fast-track himself per his 03:20 answer"
  - item: "Phase 4 — S5 branch-code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "model picked = litellm/or-deepseek-v4-flash (Tony's answer, merged); profile stays disabled — gated behind S4 evidence"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
    status: partial
    note: "NEW finding: _07/_08 are empty commented placeholders in mddb-gemini.env on idc02+idc03 — keys not yet landed; board request raised; leg restore also waits for ~07:00Z reset"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin"
    status: done
    note: "audit merged in prior attempts: 3 executor=devin pins all legitimate; timer-alert already routes free_lane"

## Verify

- `ssh <host> 'cat ~/.local/state/opencode-lane/stage.json'` → S3 on all 5
- `systemctl --user show runner-agent -p Environment | grep STAGED` →
  `OPENCODE_STAGED_LANE_HOSTS=idc02,con01,mn01,tony-omen,tony-dell`
- `ssh idc02 'grep -n GEMINI_FREE_KEYS_0[78] ~/.config/secrets/mddb-gemini.env'`
  → commented placeholders (the Phase 5 blocker)
- Board request `phase-5-blocker-gemini-free-keys-07-08-a-20d2b3` open

lessons:
  - "GEMINI_FREE_KEYS_NN names appearing in `grep -o` output does NOT mean keys exist — _07/_08 were commented-out placeholders; always check the line is uncommented AND non-empty before wiring os.environ legs"
  - "litellm os.environ refs to unset vars will fail deployments — verify env values live on the target host before committing config legs"
  - "tony-dell joined the staged pool since attempt 7 — the env list is now a 5-host superset; always re-read the live env rather than trusting the spec's 4-host list"
  - "a card request answered 'I'll mint the keys' can sit for a day without the secret actually landing — probe the env file, don't trust the answer timestamp"
