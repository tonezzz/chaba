# Dispatch outcome — gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27-spec-gap

Card: `gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27-spec-gap` (OPS-3243)
Parent: `gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27` (OPS-2707)
Dispatch: `20261225-003424-remainder-of-gold-thb-usd-lab-` on con01
Prior phase: dispatch `20261224-212948-experiments-gold-thb-usd-causa` (idc02), merged `9ddc933f` — repo side of option (a) already on origin/master; this pass covers only the two declared-uncovered items.

## What this dispatch did

Verification-only pass (no repo changes needed — everything was already merged; install is owned by the declared converge path, and dispatch sessions do not deploy). Live-probed tony-dell over `ssh tony-dell-m2m` (read-only) and traced the install chain end to end:

- **Repo side confirmed live-ready:** `9c767863463`/`9ddc933f` on origin/master carries `scripts/gold-thb-usd-data-commit.sh`, the `ExecStart[1]` wiring in `ssot.jobs.yml`, and both re-rendered `systemd/generated/tony_dell/` units.
- **tony-dell exec checkout synced:** `~/CascadeProjects/chaba` has the script + `git-safe-push.sh`, on `master` tracking `origin = git@github.com:tonezzz/chaba.git`; 14 git-tracked files under `experiments/gold-thb-usd-causality/data/`; `data/` currently clean; yesterday's lab run finished rc=0 (06:40 +07). chaba-repo-sync.timer healthy (15-min, last rc=0 00:28) — a transient 55-behind reading was a same-evening merge burst, self-correcting.
- **Installed-unit drift is exactly the expected delta:** of 352 tony_dell units, only `gold-thb-usd-lab.service` (missing the commit ExecStart) and `global-index-bars.service` (missing the wave2 `--only bovespa,msci_em,ftse` tail — the msci_em/ftse collector-gap fix) differ, plus 2 unrelated missing `memory-access-probe` units. ~4-6 changed tasks, all whitelist-safe copy/file/systemd.
- **Install path confirmed automatic:** `ansible-converge-check` (daily 07:17 +07 on tony_dell) includes `jobs-units-converge.yml × tony-dell` in SAFE_CONVERGE; COPY is ungated, ACTIVATE rides `jobs_units_apply=true`, auto-apply eligible (<25 tasks, no MANUAL_PATTERNS). Expected to land ~07:17-08:00 today.
- **First live commit expected 2026-12-26 ~06:45 +07:** today's 06:31 lab fire still uses the old unit (converge lands after it); tomorrow's run executes `ExecStart[1]` and should produce `lab data: gold-thb-usd-causality refresh 2026-12-26` on origin/master. Failure is loud (emit_run records rc!=0).
- **Trail doc:** `docs/ssot/jobs/lab/2026-12-25-gold-lab-data-commit-install-verify.yml` — full verification record, watch items (first-run check command, leftover stash entries, unrelated dirty file on tony-dell).

## Option (b) disposition

"(b) move lab data to a shared store" was evaluated and **rejected** — Tony's 2026-12-23 decision (parent card comms) approved (a): simplest, rides existing single-writer/kanban-commit convergence, no new infra. The stored comms text truncates at "(b) shared store stays" but approved-vs-rejected is unambiguous; the prior outcome doc records the same reading. No shared-store work is required. Marked resolved-by-decision below so the spec-gap enumerator does not re-card an adjudicated option.

spec_coverage:
  - item: "(a) lab job commits data/ on a cadence from the exec checkout via CHABA_ROLE_COMMIT_OK=1 scoped to data/ paths only"
    status: partial
    note: "Repo side merged (9ddc933f) and verified on tony-dell: script present, exec checkout synced, push path = git-safe-push.sh. Installed unit still pre-change — auto-apply eligible at today's 07:17 +07 ansible-converge-check (drift = exactly the 2 expected service diffs). First live commit expected 2026-12-26 ~06:45 +07; not yet observed. Dispatch does not deploy — install rides the declared converge path."
  - item: "(b) move lab data to a shared store (MDDB/SSOT-adjacent or a data branch)"
    status: done
    note: "Resolved by decision, not implementation: rejected alternative — Tony approved option (a) 2026-12-23 (parent card comms; prior outcome doc). No shared-store work required or wanted; recorded in docs/ssot/jobs/lab/2026-12-25-gold-lab-data-commit-install-verify.yml so the gap is not re-carded."

lessons:
  - "Spec-gap enumerators treat spec OPTIONS as requirements — a rejected alternative (b here) re-cards forever unless the outcome doc marks it resolved-by-decision with the rejection cited."
  - "Job-card 'partial' can mean 'merged but not yet fired': the honest close is naming the exact next evidence (timer fire + commit on origin/master) and the mechanism that installs it (ansible-converge-check SAFE_CONVERGE pair), not re-dispatching code."
  - "Manifest-vs-installed sweep (`cmp` each systemd/generated/<host>/* against ~/.config/systemd/user/) is a 30-second way to prove exactly which units a pending converge will touch — do it before assuming install state."
  - "tony-dell exec checkout 'behind N' during merge-sweep bursts is transient (kanban-commit + merge-sweep land commits every few minutes); check commit timestamps before calling repo-sync broken — chaba-repo-sync.timer was rc=0 throughout."
