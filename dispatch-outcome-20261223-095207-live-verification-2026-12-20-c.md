# Dispatch outcome — chaba-phone-find-a-non-foreground-keepal-8426bb (attempt 3 / conflict resolution)

## What changed

Merged the stranded dispatch branch `dispatch/20261223-090129-live-verification-2026-12-20-c`
(tip `028f48c3`, 2 commits held by merge-sweep after a GH013 push rejection)
into this worktree per Tony's answered `merge-conflict` request
("resolve — let devin resolve the conflict and land it").

- `docs/ssot/jobs/infrastructure/2026-12-23-phone-nonforeground-keepalive-decision.yml`
  — add/add conflict resolved as a **union document**: kept the stranded
  version's fuller structure (`decision:`, `spec_path_findings:` per-path
  evidence, `production_state:`, `residual_risks:`, `rollback:`,
  `followups:`) and grafted in the master-side (`ce509db3`) unique
  sections (`parent_cards:`, `deployed_state_verified_2026-12-23:`,
  `commands_used:`). Master's `residual_gaps` items were folded into
  `residual_risks` (locked-window soak card + uptime note) to avoid a
  duplicated section. `dispatch:` field now credits both dispatches.
- `dispatch-outcome-20261223-090129-live-verification-2026-12-20-c.md`
  — landed verbatim (new file, no conflict); it carries attempt 2's
  spec_coverage and lessons.

## Result

The keepalive question itself was already decided and deployed before
this dispatch: **done-when (a) satisfied** — Termux:Widget NoDisplay
shortcut thaw is wired as `routine_thaw=widget-helper` in phone-watchdog
v3.10 on idc03 (verified OPS-2919 34/34 invisible pokes; natural-lock
48/48). Path 1 (Honor app-launch-manual) disproven at mechanism level;
path 2 exported components exhausted; path 3 deferred to native-app /
OPS-3120; path 4 unnecessary. This dispatch's deliverable is the
**conflict resolution + landing** of that record, which is what the
card's open `merge-conflict` request asked for.

## How to verify

- `git log --oneline -3` on this branch — merge commit
  `1af16798e15` + the two stranded commits (`ecfbc498ace`, `028f48c3dc4`)
  now reachable.
- `git diff origin/master...HEAD -- docs/ssot/jobs/infrastructure/2026-12-23-phone-nonforeground-keepalive-decision.yml`
  — shows the union resolution vs master's condensed version.
- YAML parses clean (`yaml.safe_load` run before commit).
- Live state cross-check (from the decision record, not re-probed —
  con01 has no adb/phone key): `tail ~/.local/state/phone-watchdog.log`
  on idc03 for `routine_thaw=widget-helper`; OPS-3120
  (`chaba-phone-adb-tcpip-persistence`) is already `doing` on the board.

spec_coverage:
  - item: "Path 1 — verify on-device whether Honor 'App launch → Manage manually' prevents PowerGenius CachedFreezer"
    status: done
    note: "Disproven at mechanism level (mNeverOptimizeApps populated, mExemptPkgList never is) — consolidated in the landed decision record; evidence in 2026-12-20-phone-watchdog-nonui-thaw-candidates.yml."
  - item: "Path 2 — enumerate com.termux exported components for a non-UI poke target"
    status: done
    note: "All adb-reachable surfaces permission-walled; working non-UI surface is the Termux:Widget shortcut chain, deployed as v3.9+ routine_thaw."
  - item: "Path 3 — alternative keepalive topologies off the com.termux cgroup"
    status: done
    note: "Documented as deferred to native-app/OPS-3120 track in the landed record."
  - item: "Path 4 — if none work, accept/tune v3.2 foreground-poke loop"
    status: done
    note: "Condition not triggered — invisible widget path deployed; FG only fires after 120s sustained ssh failure."
  - item: "Done when: (a) verified non-UI thaw wired into phone-watchdog | (b) app-launch-manual verified | (c) documented v3.2 acceptance"
    status: done
    note: "(a) satisfied in production v3.10; this dispatch landed the stranded decision record + outcome doc that merge-sweep could not."
  - item: "Resolve merge-conflict request (Tony: 'let devin resolve the conflict and land it')"
    status: done
    note: "Union-resolved yml + landed both stranded commits in merge 1af16798e15 on dispatch/20261223-095207-*."

lessons:
  - "Dispatch branches can be stranded by GH013 push races while their content is already canonical on master in a different form — before redoing work, diff the stranded branch against origin/master; a merge-resolution dispatch may be all that's owed."
  - "Two dispatches of the same card produced two versions of the same jobs-record yml (add/add conflict) — when resolving, union the sections rather than picking a side; both versions carried unique evidence."
  - "Zero-commit dispatch failure mode is sticky: merge-sweep flags 'branch head == base tip' and stops auto-retry — a 'no-op' comms line or any landed file is required to clear it."
