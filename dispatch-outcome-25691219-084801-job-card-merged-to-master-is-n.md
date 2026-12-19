# Dispatch outcome — edge-exhaust-mai-ord100-paper (OPS-1717), attempt 2

Card: `edge-exhaust-mai-ord100-paper` — register `mai-ord100-flat` +
start forward paper accumulation (JOB card, install evidence required).
Branch: `dispatch/25691219-084801-job-card-merged-to-master-is-n`,
commit `e877b1f0636` on latest origin/master `afa5c6d4c4b` (14 files,
+513/-15). Prior attempt's work was complete but unmergeable:
`strategy-registry.json` conflicted (both sides appended at the same
anchor) and — discovered this run — the `jobs-union` merge driver had
silently clobbered same-key job entries during the cherry-pick.

## What this run did

1. **Resolved the registry conflict** — union: master's
   `mai-dual-momentum-sma200-entry` and the dispatch's
   `mai-ord100-flat` both kept (verified JSON parses, both ids present).

2. **Abandoned cherry-pick, rebuilt on fresh master.** The
   `jobs-union` driver (`scripts/merge-jobs-yaml.py`, "same (id,host)
   different content -> theirs wins") resolved the pick with the STALE
   dispatch-base versions of `mddb-cms-wedge-watchdog`,
   `nest-queue-watch`, `kanban-notify`, `devin-dispatch-tg-watch` —
   silently reverting master's same-day write-canary + batched-comms
   edits. Fix: `git reset --hard origin/master` (master had moved 31
   commits, incl. a deliberate TG-notify revert of those same jobs)
   and re-applied only the intended deltas file-by-file, then
   re-rendered committed artifacts via `render-jobs.py` +
   `render-jobs-catalog.py` (canonical flow — also absorbed
   pre-existing drift: idc03 TG-revert units, missing
   vi-score-incremental-weekly catalog entry).

3. **Repaired a second jobs-union casualty found on master:**
   commit `367cf4f888e` added the `oos-sma200entry` leg to
   `set-paper-trade` (exec + note + rendered unit + registry entry)
   but a same-day merge dropped it from `ssot.jobs.yml` while keeping
   the rendered unit — master was carrying jobs-render-drift FAIL.
   Restored the leg in `ssot.jobs.yml`; fresh render now matches the
   committed/installed 4-leg unit.

4. **Job-card install evidence (done-when):**
   - `systemd/generated/tony_dell/set-ord100-paper.{timer,service}`
     committed; content byte-identical to a fresh render.
   - Installed on tony-dell via
     `render-jobs.py --host tony_dell --ids set-ord100-paper --install`
     (08:52): `systemctl --user is-active set-ord100-paper.timer` =
     **active**; `list-timers` shows next elapse Sun 2026-12-20
     07:57:45 +07 (OnCalendar 07:55 + RandomizedDelaySec 5m).
   - First service run: timer fired at 08:52:11 via Persistent
     catch-up (missed 07:55 elapse while the earlier install was
     pruned) but the unit **skipped on ConditionPathExists** —
     `%h/CascadeProjects/chaba/.../mai_ord100_paper.py` lands only
     after merge -> chaba-repo-sync. Documented reason per done-when.
     Manual run of the identical pipeline from the worktree (exec
     checkout venv + data): build_total_return rc=0 (~2.6min TR
     rebuild), insample leg rc=0 -> `ledger_insample_ord100.csv`
     (window 2015-06-02..2026-12-18, +195.5%/SR 0.81/exp 53.0%),
     oos leg rc=0 "no rows >= --from yet" (expected — Sat activation,
     last trading day Fri 12-18; first oos row lands with the first
     trading day >= 2026-12-19, i.e. Mon 12-21 data on Tue's run).
   - `jobs-render-drift.py --repo-only`: **0 fail** (was 8 fail on
     master). `--hosts tony_dell`: **0 fail** — also installed the
     declared-but-uninstalled `vi-score-incremental-weekly` units
     (other card's gap; timer now active, next Sun 04:45).

## Verify

- `python3 scripts/ops/jobs-render-drift.py --repo-only` -> 0 fail
- `python3 scripts/ops/jobs-render-drift.py --hosts tony_dell` -> 0 fail
- `systemctl --user list-timers set-ord100-paper.timer` -> active,
  NEXT Sun 2026-12-20 07:57
- `~/set-eval/paper/{ledger,summary}_{insample,oos}_ord100.*` —
  insample populated through 2026-12-18; oos appears after first
  post-activation trading day.

## Notes for merge-sweep / next session

- The OLD branch `dispatch/25691219-045553-...` is superseded — its
  content is fully contained here (same script/registry/jobs.yml
  entry, byte-identical renders). If merge-sweep still flags it,
  resolve by taking this branch; do NOT merge both (duplicate
  `mai-ord100-flat` / `set-ord100-paper` keys — card-union-style
  dedup does not apply to registry.json and would double-insert).
- jobs-union "theirs wins" is direction-sensitive: cherry-picking an
  OLD commit onto NEWER master feeds stale entries as "theirs" and
  clobbers same-key jobs. For ssot.jobs.yml changes, prefer reset +
  re-apply + re-render over cherry-pick/merge of stale dispatch
  branches. (Same hazard class as the 2026-12-12 stale-buffer
  incident the pre-commit hook warns about.)

lessons:
- jobs-union merge driver resolves same-(id,host) conflicts "theirs
  wins" — in a cherry-pick theirs=the stale commit, silently reverting
  newer master job entries (4 jobs clobbered: wedge-watchdog,
  nest-queue-watch, kanban-notify, dispatch-tg-watch). For
  ssot.jobs.yml, reset to fresh master + re-apply + re-render instead
  of cherry-picking stale dispatch branches.
- The same driver already ate the oos-sma200entry leg on master:
  committed set-paper-trade.service had the 4th leg, ssot.jobs.yml
  didn't — jobs-render-drift --repo-only FAILed on master before this
  branch. Check `git log -S<token>` + drift gate after any jobs.yml
  merge.
- render-jobs.py without --host re-renders ALL hosts' committed
  manifests and only writes diffs — the canonical way to absorb
  unrelated committed-artifact drift in one pass.
- Timer Persistent=true fires immediately on enable --now when a
  scheduled elapse was missed while the unit was dead — expected
  catch-up, not a bug; the service still respects condition_path.
