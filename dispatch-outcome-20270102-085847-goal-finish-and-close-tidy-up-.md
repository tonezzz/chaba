# Dispatch Outcome: session-close-hygiene-audit-job

## Summary

Extended the existing `session-hygiene-audit` job (landed via PR #697 /
OPS-3935) to the card's full weak-point-audit scope, and completed host
coverage by adding `host: macbook` (the spec's `kk_macbook` — the
kk-macbook tailnet name is dead; the live host key is `macbook`,
hostname tony-macbook, Ubuntu 26.04 with systemd user runtime).

Prior state: the job already swept stashes, `.local-conflict-*`,
worktree count, and stale checkouts on idc02/idc03/tony_dell/tony_omen/
mn01, and was live-firing (focus-inbox entries 2026-01-02 05:10).

## Changes (commit ff40627b1e8)

- `scripts/ops/session-hygiene-audit.py` — added four check families:
  - `check_untracked_exec`: untracked non-job files in exec-role
    checkouts (`<gitdir>/chaba-role == exec`); docs/ssot strays and
    `.local-*`/`.bak-*` collision litter always flag, >25 total flags.
  - `check_gc_coverage`: session working dirs (sessions.db, 30d
    lookback) resolving to repos git-worktree-gc.sh cannot discover
    (mirrors its WT_GC_REPOS static list + dispatch-wt-* owner
    discovery); clean worktrees older than 7d retention that survived
    the 4h GC; weekly gauge for resumable session cwds in linked
    worktrees idle >24h (the WT_GC_LIVE_HOURS=24 protection gap).
  - `check_doc_drift`: verified-stamp docs under docs/kb + docs/bench —
    broken repo-path refs, or refs committed >24h after the doc's
    verified stamp. One windowed `git log --since --name-only` pass
    (~18s); stamp date is the freshness baseline (zero per-doc git
    calls). Retired/archive docs excluded.
  - `check_remote_leftovers`: sshd @notty sessions >48h, tmux >72h,
    screen sockets >48h, transient `devin-task-*`/`runner-*`/`run-r*`
    units active >24h (FragmentPath-empty discriminates true
    transients from legit units like runner-agent.service), outbound
    ssh `-N/-L/-R/-D/-w` tunnels >24h.
  - Inbox dedupe: `/inbox` never dedupes, so findings carry signatures
    in `~/.local/state/session-hygiene-audit.json` — anomalies re-emit
    on signature change or after REPEAT_DAYS=7, gauges weekly
    (GAUGE_REPEAT_DAYS). Default sig strips digits so count churn
    ("12 stashes" -> "13") is not a new alert.
- `docs/ssot/infrastructure/ssot.jobs.yml` — added
  `session-hygiene-audit` for `host: macbook` (kk_macbook in spec).
- `systemd/generated/macbook/session-hygiene-audit.{service,timer}` +
  `docs/ssot/generated/jobs.macbook.yml` — rendered and committed.

## Verification

- Full dry-run on idc02: 3 signals in ~40s total (conflicts, worktrees
  21>20, aggregated doc-drift 16 docs) — well under the 300s unit
  timeout. doc-drift alone 17.7s after optimization (per-path
  `git log -1` was ~200s; pathspec-restricted log was 195s; windowed
  unfiltered `--name-only` walk is the cheap shape on this repo).
- idc02 install evidence: `systemctl --user list-timers
  session-hygiene-audit.timer` active, next elapse 2027-01-03 05:12;
  service ran 2026-01-02 05:10 rc=0 ("3 signal(s)", job-emit ok).
  Other 4 hosts' units confirmed installed by jobs-render-drift
  host-probe and by same-morning inbox emissions.
- `python3 scripts/render-jobs.py --host macbook --check` OK (639
  jobs, 7 hosts); jobs.yml parses; SSOT validation passed in pre-commit.
- jobs-render-drift: my changes clean; remaining FAILs are
  pre-existing drift (tony_dell/dispatch-iteration-dryrun.service,
  dispatch-wt-clean.timer OnCalendar-vs-OnBootSec on tony_omen/idc03/
  mn01) unrelated to this card.

## Follow-up cards filed (recurring finding classes)

- OPS-4035 session-stash-litter-cleanup (queued) — stashes had no card.
- OPS-4036 worktree-gc-coverage-gaps (queued) — new class.
- OPS-4037 canonical-doc-drift-reverify (queued) — new class; first
  fire flagged ~16 docs on idc02.
- OPS-4038 remote-session-leftovers-sweep (queued) — new class.
- Already covered: .local-conflict-*/untracked →
  checkout-untracked-artifact-hygiene + exec-checkout-generated-output-
  commit-path; worktree count/stale worktrees → stale-dispatch-
  worktree-sweep, merge-sweep-worktree-leak, ansible-worktree-audit-
  alert; stale checkout → ansible-audit-board/audit-stale-checkouts.

## Not done / caveats

- macbook unit install: host offline (ssh timeout, "often offline"
  per ssot.host-software). Units committed; install via
  `render-jobs.py --host macbook --ids session-hygiene-audit --install`
  or the jobs-units converge path on next wake. Until then the 5
  systemd hosts carry the audit.
- con01 not added: not in the session-capable census (findings-sync
  hosts = macbook/tony_dell/tony_omen/idc03/mn01) and not in spec;
  idc02 was already covered by OPS-3935.
- The extended script reaches hosts only after merge + each host's
  chaba-repo-sync pull (exec checkouts run the script from
  ~/CascadeProjects/chaba).

```yaml
spec_coverage:
  - item: "1. Per-host sweep: stash count+age, .local-conflict-*, untracked non-job files in exec checkouts, worktree count vs live-session guard (tony_dell, idc03, tony_omen, mn01, kk_macbook)"
    status: done
    note: "stashes/conflicts/count pre-existing; untracked-exec + gc-livegap gauge added; kk_macbook=macbook host entry + units committed (install pending host wake)"
  - item: "2. worktree-gc coverage holes: repos outside WT_GC_REPOS / worktrees outside ~/CascadeProjects; WT_GC_LIVE_HOURS=24 gap — extend discovery or audit-report"
    status: done
    note: "audit-report path chosen: check_gc_coverage flags GC-invisible session repos, >7d clean worktrees that survived GC, and a weekly gauge for unprotected session cwds"
  - item: "3. Canonical-doc drift spot-check (benchnest/SSOT ref docs vs latest merged PRs)"
    status: done
    note: "check_doc_drift: verified-stamp docs/kb+docs/bench, broken refs + postdate-stamp ref changes; aggregated emit; first fire ~16 docs on idc02 -> OPS-4037"
  - item: "4. Remote-side leftovers: SSH-spawned processes/tunnels/tmux/systemd-run units"
    status: done
    note: "check_remote_leftovers: sshd @notty>48h, tmux>72h, screen>48h, transient devin-task-*/runner-*/run-r*>24h (FragmentPath-gated), ssh tunnels>24h -> OPS-4038"
  - item: "DONE WHEN: declared ssot.jobs.yml job daily/weekly zero-cost deterministic on all session-capable hosts"
    status: done
    note: "session-hygiene-audit daily 05:10 already declared; extended in place; macbook added = full census; ~40s runtime on idc02"
  - item: "DONE WHEN: emits focus-inbox/card only on anomalies (silence when clean)"
    status: done
    note: "inbox emit only on findings + new signature dedupe state (REPEAT_DAYS=7, gauges weekly) — /inbox never dedupes so this was required"
  - item: "DONE WHEN: a card exists for each recurring finding class"
    status: done
    note: "OPS-4035/4036/4037/4038 filed for stash/gc-gap/doc-drift/remote-leftover classes; other classes already carded"
  - item: "DONE WHEN: reuse git-worktree-gc.sh --report-mode, worktree-prune-audit.timer pattern, board-api /inbox"
    status: partial
    note: "board-api /inbox + declared-job/rendered-unit pattern reused; GC --report-mode not invoked literally — its discovery/age semantics mirrored in-process (WT_GC_REPOS list + dispatch-wt-* owners + retention model) for speed and because the audit needs checks the GC binary doesn't emit"
  - item: "Job-card install evidence (auto_done_when: committed timer + service_active)"
    status: partial
    note: "5 hosts verified installed+active (idc02 live-checked rc=0 today; others via drift probe + same-morning emissions); macbook units committed but host offline — service_active pending wake"
```

lessons:
- `/inbox` never dedupes — any periodic audit emitting per-finding needs a signature state file or it spams one file per anomaly per day per host.
- `git log --name-only` on chaba is expensive (~66s/60d unfiltered, 195s pathspec-filtered): one short-window unfiltered walk beats per-path `git log -1` and pathspec tricks.
- `systemctl --user list-units` transient detection needs FragmentPath-empty — `runner-*`/`devin-task-*` prefixes collide with legit units (runner-agent.service).
- sessions.db `working_directory` of finished dispatch sessions points at reaped worktrees — dead-cwd is the norm, not litter; only ALIVE dirs are signal.
- Changing a job's `name:` in ssot.jobs.yml drifts every installed unit's Description — keep names stable unless a fleet reinstall is intended.
