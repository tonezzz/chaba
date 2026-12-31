# dispatch-outcome — chaba-phone-parallel-session-collisions-spec-gap (attempt 2)

Spec-gap remainder of `chaba-phone-parallel-session-collisions`. Three
uncovered items: per-session branches, adb side-installs writing channel
floor, proper fix options decision.

## What happened

- **Decision was already made**: Tony answered parent-card board request
  `card-ops-serialization-is-now-documented-f92396` (2026-12-30):
  *"Per-session branches phone/<card-id> + publish only from tony-dell
  sync point + adb side-installs write the channel floor."* This
  dispatch implements that answer — it does not re-decide.
- **Attempt 1 (con01, 2026-12-30) failed exit=1 after ~1h but its work
  survived** in the stranded worktree's `.dispatch-scratch/chaba-phone-repo`
  (branch `phone/chaba-phone-parallel-session-collisions-spec-gap`,
  uncommitted): modified `publish-apk.sh`, new `adb-install.sh`, new
  `floor-bump.py`. Salvaged via ssh before the ~3d worktree reap.
- Attempt-1's base was `0c9796b`, 10 commits behind current
  `origin/main` (`61254b7`). Upstream delta touched `publish-apk.sh`
  only in the LAN-mirror/smoke-hint tail — zero hunk overlap, patch
  applied clean.

## Changes (this worktree, commit a81c207448b)

- `docs/reports/2027-01-01-chaba-phone-parallel-collisions-floor.patch` —
  `git format-patch` of chaba-phone commit `733f083` on branch
  `phone/chaba-phone-parallel-session-collisions-spec-gap` (base
  `61254b7`). Verified: `git am` applies cleanly onto `61254b7`.
  Contents:
  - `scripts/adb-install.sh` (new): wraps `adb install -r`, reads the
    installed versionCode back from the device via dumpsys (ground
    truth), then bumps `floor.json` in the idc03 channel dir through
    `floor-bump.py` under `flock` — monotonic max, parallel side-installs
    converge. adb binary resolves via `CHABA_PHONE_ADB` → PATH →
    `~/platform-tools/adb` (idc03 keeps adb off PATH — verified).
  - `scripts/floor-bump.py` (new): runs on idc03, read-modify-write of
    `floor.json` next to `version.json`; ratchet-up only. Unit-verified
    locally: 70→134 ratchets, 68 ignored, bad input rejected.
  - `scripts/publish-apk.sh`: vc computation and the post-build refuse
    check now floor at `max(version.json, floor.json)` — closes the
    heartbeat blind window (app reports version ~every 5min).
  - `README.md`: new "Parallel-session conventions" section documenting
    `phone/<card-id>` branches, publish-only-from-tony-dell, and the
    adb-install.sh requirement.
- `.devin/skills/card-ops-sweep/SKILL.md` — shared-resource bullet now
  names the decided convention + patch path.
- `docs/ssot/jobs/kanban/2026-12-30-chaba-phone-parallel-session-
  collisions.yml` — runbook updated: decision recorded, implementation,
  verification, pending operator apply.

## Result / handoff

All three spec items are delivered to the limit of what a dispatch can
do: chaba-phone is a foreign repo — dispatch-guard blocks push and the
tony-dell checkout is dirty with the consolidated release session's WIP
(Tony directive 2026-12-31), so the change set ships as an
operator-appliable format-patch (same convention as
`docs/reports/2027-01-01-chaba-phone-status-signals-597caff.patch`).
Board request raised on this card for the apply. Until applied,
convention is procedural (SKILL.md serialization + README once merged).

Live state verified: channel `version.json` = vc134 served at
`https://idc03.taila0626a.ts.net:8447/chaba-phone/`; `floor.json` will
be served from the same dir on idc03 (publish-apk.sh already scp's
there). `~/platform-tools/adb` exists on idc03; adb not on PATH.

## How to verify

1. `git am docs/reports/2027-01-01-chaba-phone-parallel-collisions-floor.patch`
   on chaba-phone `main` (or cherry-pick `733f083` while the dispatch
   scratch clone survives) → push.
2. `bash -n scripts/publish-apk.sh scripts/adb-install.sh`;
   `python3 -m py_compile scripts/floor-bump.py`.
3. `CHABA_PHONE_FLOOR=/tmp/x.json python3 scripts/floor-bump.py 70 …`
   → ratchet behavior (already demonstrated).
4. First real `scripts/adb-install.sh` run creates
   `…/chaba-phone/floor.json` on idc03; next `publish-apk.sh` logs
   "channel floor lifted to vcN by side-install floor.json" when
   applicable.

spec_coverage:
  - item: "per-session branches"
    status: done
    note: "Convention decided (phone/<card-id>) + documented in chaba-phone README (patch) and card-ops-sweep SKILL.md; publish-apk.sh main-guard already refuses non-origin/main HEAD — merge-before-publish is enforced."
  - item: "adb side-installs writing channel floor"
    status: done
    note: "adb-install.sh + floor-bump.py + publish-apk.sh floor.json read implemented, syntax-checked, floor-bump unit-verified, git am verified on 61254b7; ships as docs/reports/2027-01-01-chaba-phone-parallel-collisions-floor.patch pending operator apply (board request raised)."
  - item: "proper fix options decision"
    status: done
    note: "Tony's answer on parent request f92396 (2026-12-30) recorded verbatim in runbook decision block; chosen option is what the patch implements."

lessons:
  - "Spec-gap attempt-1 work is salvageable: stranded dispatch worktrees keep .dispatch-scratch clones ~3d — ssh the host and git-diff/cat before re-implementing."
  - "format-patch deliverables survive worktree reaping; keep the scratch clone's commit sha in the runbook but treat the .patch file as the artifact."
  - "chaba-phone publish-apk.sh upstream moves fast (10 commits in ~1d) — always rebase salvaged phone patches onto current origin/main and re-check hunk overlap."
  - "idc03 adb lives at ~/platform-tools/adb, not PATH — any phone script wrapping adb needs a binary-resolution fallback."
