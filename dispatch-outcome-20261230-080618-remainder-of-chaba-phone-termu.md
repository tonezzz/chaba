# Dispatch outcome — chaba-phone-termux-offload item-4 spec-gap remainder (gen=2, verify_only)

Card: `chaba-phone-termux-offload-spec-gap-spec-gap`
Dispatch: `20261230-080618-remainder-of-chaba-phone-termu` on mn01
Uncovered item: `4. phoneapp.py kanban UI :8000 -> native screens or WebView`
Prior failure fixed: attempt 1 died exit=1 in ~4s (executor env crash,
same as the idc02 attempt-1 pattern) — this run executed normally.

## What this dispatch did — verified real state + produced the rebase artifact

1. **Verified nothing has landed since the 12-29 landing dispatch.**
   Via read-only ssh to tony-dell `~/CascadeProjects/chaba-phone`
   (fetched this session): `main == origin/main == 7782250` (= vc123,
   the build the phone runs). Board branch commit `bdd7c5d` is NOT an
   ancestor of origin/main, and `git ls-remote origin` shows no
   `dispatch/20261229-165006-board-webview` — the branch is local-only
   (tony-dell worktree + omen). `origin/main` ui/ has no BoardScreen.kt,
   Modules.kt has no 'board' entry → kanban UI is still Termux
   phoneapp.py :8000 only. (Main DID gain native NeedsYou/Inbox/
   Diagnostics/DcimSync screens — board-api surfaces, not the board.)

2. **Found the old patch is stale — conflicts, plus a latent test
   failure.** `git merge-tree origin/main x board-webview`: CONFLICT in
   `Modules.kt` + `ModulesTest.kt` (ChabaHome.kt clean). Worse, main's
   new `expected live modules are registered` setOf test doesn't know
   "board" — the 12-29 patch predates that test, so even a clean apply
   would fail the suite.

3. **Produced a conflict-resolved rebase** in a scratch clone
   (`.dispatch-scratch/`, gitignored) fetched from tony-dell over ssh:
   cherry-pick `bdd7c5d` onto `7782250` → resolved (ViewKanban import
   only; dropped stale Persona/Place/Settings/Monitor imports; added
   "board" to the expected set) → `git am` round-trip reproduces an
   identical tree. Artifact committed here:
   `docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-board-webview-module-rebased.patch`
   Trail: `docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-board-webview-rebase-verify.yml`

4. **Device + channel state**: phone is BACK ON-NET — board-api
   /phone-status shows vc123=7782250 heartbeating (~4min fresh), wifi,
   89% charging; watchdog tailnet_up=yes, phoneapp post-recovery ok
   (Termux sshd still fail ~1.5h). Tony's answer on gen-3 request
   `ops-3127-item4-board-module-is-now-lande-ee38b9` (2026-12-29 17:05)
   already authorizes: "Merge branch to chaba-phone main, then
   publish-apk.sh on omen". The gen-3 card
   (`chaba-phone-termux-offload-spec-gap-spec-gap-spec-gap`) is queued
   backlog — it is the executor for the remaining steps.

5. **MDDB `chaba-phone/device-state` updated** (/v1/add confirmed):
   offload row, access-path line, end-state line, and a 2026-12-30
   history entry recording the rebase artifact + executor runbook.

## Why item 4 stays `partial` (honest)

Code exists (patch + branch + compiled vc119 APK on omen), merge is
operator-authorized, but it is NOT on chaba-phone main and NOT on the
device — the kanban surface still runs on Termux phoneapp.py :8000.
Remaining steps are one dispatch on tony-dell/omen (git am → push →
publish-apk.sh → self-update → Termux-dead verify). This card is
verify_only and dispatch rules forbid committing to/pushing the default
branch, so landing it here was out of scope by design.

## How to verify

- `git am` the rebased patch onto chaba-phone main@7782250 → rc=0,
  identical tree to cherry-pick result (verified this session).
- After merge+publish: phone /phone-status version_code >123 with
  gitSha of the merge; Board tile renders board2; card action POSTs
  200 with Termux force-stopped.
- MDDB device-state history entry 2026-12-30 has the full audit trail.

spec_coverage:
  - item: "4. phoneapp.py kanban UI :8000 -> native screens or WebView"
    status: partial
    note: "WebView board module verified still unmerged: origin/main@7782250 lacks it (no BoardScreen.kt/'board' module); branch bdd7c5d local-only, never pushed. Stale patch now conflict-resolved + git-am verified as docs/ssot/jobs/infrastructure/2026-12-30-chaba-phone-board-webview-module-rebased.patch; Tony authorized merge+publish-apk on omen (request ops-3127-item4-board-module-is-now-lande-ee38b9, answered 2026-12-29); gen-3 card queued is the executor. Not on main, not on device — kanban still Termux :8000."

lessons:
  - "Spec-gap re-verify dispatches should check merge-base ancestry AND ls-remote, not just the outcome doc — the 12-29 'landed' branch was never pushed to origin, so 'landed-as-branch' ≠ reachable by the next executor."
  - "A patch artifact rots fast in a live app repo: main gained modules + a strict expected-set test in <24h, turning a clean git-am into conflicts AND a latent unit-test failure — rebase artifacts must re-run the repo's own test expectations, not just apply."
  - "git merge-tree --write-tree origin/main <branch> on the checkout host predicts conflicts without touching any worktree — cheap verify-only signal."
  - "mn01 can reach tony-dell's chaba-phone repo as a git remote over ssh (git fetch tony-dell:CascadeProjects/chaba-phone) — cross-host fetch works even when the local host lacks github creds for that private repo."
  - "chaba-phone device-state MDDB doc is the right coordination surface: /v1/search POST to read, /v1/add to upsert whole contentMd — keep edits surgical (string-replace probes) to avoid clobbering concurrent updates."
