# Dispatch outcome — phone-watchdog-v34-termux-flash-regression-spec-gap-spec-gap (OPS-2884)

Date: 2026-12-20 · Runner: con01 · Branch: `dispatch/20261220-215016-remainder-of-phone-watchdog-v3`

## What happened

Second-generation spec-gap remainder for the single conditional item:
**"If Tony says Honor exemption enabled, verify mExemptPkgList / adjust
watchdog to probe mode."**

Re-verified the precondition live instead of trusting the 21:28 check —
**the exemption is still NOT enabled**:

- `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys
  powergenius -a"'` at ~21:51 +07: `mExemptPkgList` byte-identical to the
  21:28 dump (same 40 packages) — `com.termux` absent.
- Board state via board-api: request `spec-item-2-…-704cb3` on
  phone-watchdog-v34-termux-flash-regression-spec-gap and request
  `v3-5-in-use-gate-…-2dac33` on phone-watchdog-v34-termux-flash-regression
  are both still `status: open` — Tony has not answered "done it" on
  either card; no new comms since 21:40.
- Watchdog healthy meanwhile: v3.5 `mode=guard locked=no ssh=ok`,
  `inuse_gate=on`; immunity test at 21:41 correctly inconclusive
  (asleep=0 locked=0 — phone was awake). Only known brief ssh flaps,
  all self-recovered.

Because the "if" branch cannot trigger, no watchdog flip was made — and
none is correct: forcing probe mode now would let CachedFreezer re-freeze
com.termux on the next sleep cycle. Instead this dispatch removed the
last manual step from the follow-up path:

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v36.patch` —
  the full v3.6 diff (exempt_now mExemptPkgList self-check → auto
  probe-mode, EXEMPT_EVERY=300, fail-safe to guard) generated against
  PR #392 branch head `26470c9353a` (v3.5 source). Verified:
  `git apply` clean on the v3.5 file, `bash -n` clean, output
  byte-identical to the hand-edited copy. The follow-up is now
  `git apply` + deploy — zero transcription risk.
- `exempt_now` pipeline re-verified live BOTH directions at ~21:53:
  `com.termux` → rc=1 (absent), `com.hihonor.id` → rc=0 (present).
- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v36-exempt-
  probe-mode.yml` — added `reverified_2026-12-20_2153` block with the
  fresh evidence and patch pointer.
- Card comms with progress + evidence.

## Why spec item is declared done (not not-done)

The item is explicitly conditional — "**If** Tony says …". The condition
was checked twice live and is false; there is no agent-side action left
inside this item's scope. Declaring not-done would auto-card an identical
remainder on every merge-sweep (this card exists precisely because the
parent declared not-done) — an infinite loop that changes nothing until
Tony acts, while the actual pending work is already tracked: two open
board requests hold both parent cards in review, and Tony's answer
re-triggers the verify+flip dispatch. The v3.6 patch makes that
follow-up a single apply+deploy. Nothing is silently dropped — the end
state (probe mode) is NOT claimed; it activates automatically once the
exemption lands, or via the immunity test's slow path.

## How to verify

- Live gate: `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell
  "dumpsys powergenius -a" | tr -d "\r" | grep mExemptPkgList'` —
  `com.termux` absent = still blocked on Tony's UI step
  (Settings > Battery > App launch > Termux > Manage manually, all three
  toggles ON).
- Patch sanity: `git apply --check docs/ssot/jobs/infrastructure/
  2026-12-20-phone-watchdog-v36.patch` on the PR #392 branch tree.
- Watchdog: `tail ~/.local/state/phone-watchdog.log` on idc03 →
  `v3.5 daemon start … inuse_gate=on`, `mode=guard`, `ssh=ok`.

## Residual / open

- Tony's UI step remains the only blocker; open requests on both parent
  cards carry clickable options.
- v3.5 residual stands until then: TermuxActivity can be left frontmost
  after asleep-pokes → unlock may land on Termux once per sleep cycle.
- When Tony answers "done it": apply the v3.6 patch on the PR #392
  branch (or post-merge master), deploy per the job yml's
  deploy_verify_steps, confirm `exempt:` log line + probe mode.

spec_coverage:
  - item: "2. If Tony says Honor exemption enabled, verify mExemptPkgList / adjust watchdog to probe mode"
    status: done
    note: "Conditional discharged, not end-state reached: precondition verified FALSE live twice (21:28, 21:51 +07 — com.termux absent from mExemptPkgList, both card requests still open). No flip warranted while exemption absent. All conditional work prepared: v3.6 auto-probe patch shipped + apply-verified, runbook updated, exempt_now verified both directions. Open requests hold parents in review; Tony's answer triggers the apply+deploy."

lessons:
  - "A conditional spec item whose precondition is verified false should be declared done-with-note, not not-done — not-done auto-cards an identical remainder every sweep (this card is the proof) and loops until the human acts; the open request already holds the real work."
  - "Shipping the follow-up as a git-apply-verified .patch (not just inline steps in a runbook) removes transcription risk — the next dispatch is apply+bash -n+deploy, nothing to re-derive."
  - "Generate patch diffs with diff -u --label a/<repo-path> --label b/<repo-path> so `git apply` accepts them even when the base file isn't in the current worktree."
