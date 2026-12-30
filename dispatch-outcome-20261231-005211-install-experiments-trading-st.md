# Dispatch outcome — trading-meta-policy-forward-shadow-install (OPS-3430)

Date: 2026-12-31 · Host: con01 (worktree) → installed on tony-dell · Branch: dispatch/20261231-005211-install-experiments-trading-st

## What changed

Two new `ssot.jobs.yml` entries (host `tony_dell`), rendered to unit pairs under
`systemd/generated/tony_dell/` via `scripts/render-jobs.py --host tony_dell`, plus the
regenerated jobs catalog `docs/ssot/generated/jobs.tony_dell.yml`:

- **meta-policy-forward** — monthly `*-*-02 08:30:00` ICT (after set-sector-paper
  07:40 + `After=set-sector-paper.service` ordering, 10m cap, persistent).
  Runs `meta_policy_forward.py` with runner defaults that already match the
  tony-dell layout; shadows the six monthly-grid rules mark-only against the
  `~/set-eval/paper` oos ledger; idempotent via `state.json` `last_decision`.
- **meta-policy-forward-daily** — daily `*-*-* 09:40:00` ICT (after the
  06:30–07:55 data-refresh cluster, clear of the 08:10–09:15 paper-ledger jobs;
  nice=10, 1h cap). Two-step ExecStart chain: `meta_policy_daily_marks.py`
  (per-arm daily nav marks, sleeve-tapes common basis → gitignored `forward/marks/`)
  then `meta_policy_forward_daily.py` (meta-vol-target / meta-dd-breaker /
  meta-cadence-dual-mom → `shadow-<rule>.nav.csv` in the same forward dir
  `meta_policy_promotion.py` already reads).

Job doc: `docs/ssot/jobs/trading/2026-12-31-meta-policy-forward-jobs-install.yml`.

## Verification (live on tony-dell, 2026-12-31 ~01:00 ICT)

- `meta_policy_forward.py` manual run → **rc=0**, graceful empty-ledger path
  ("no forward rows yet — oos ledger empty"); expected until the 2026-12-31 oos
  decision lands in the ledger via the 2027-01-02 set-sector-paper run.
- Units scp'd to `~/.config/systemd/user/` + daemon-reload + `enable --now`:
  both `.timer` units **active/enabled**; next fires 2026-12-31 09:44 (daily,
  +rand) and 2027-01-02 08:31 (monthly, +rand).
- `systemctl --user start meta-policy-forward.service` → Result=success,
  ExecMainStatus=0, `summary.json` written; job-run envelope emitted
  (job-runs.jsonl + MDDB, emit ok).
- `systemctl --user start meta-policy-forward-daily.service` → Result=success,
  ExecMainStatus=0: full 6-arm marks rebuild through **2026-12-29**
  (sector-mom12 4867 marks, sector-mom12-ls 4867, vi-quality-value 1091,
  gold-thb-bh 9453, mai-dual-mom + sma200 2816 each) then forward_daily
  accrued the three daily shadow books — `processed_days: 3`, `last_date:
  2026-12-29`, state-daily.json updated. Flat navs are correct: sector-mom12
  arm is regime-gated flat (invested=0.0) over the mark window.
- `scripts/ops/jobs-render-drift.py --repo-only` → **0 fail** after catalog regen.
- Pre-existing host-probe drift on other units (chaba-handoff-refs,
  settrade-*, tony_omen timeouts) is unrelated to this change.

## Done-when status

- Timer active on tony-dell: **YES** — both timers enabled+active.
- First real-mark run rc=0 after January ledger rows exist: **pending by
  design** — the monthly runner's first real oos decision is the 2026-12-31
  close, written into the oos ledger by set-sector-paper on 2027-01-02 07:40;
  meta-policy-forward fires 08:31 the same morning and will produce the first
  real `shadow-*.nav.csv` marks. Documented reason it has not fired: no oos
  ledger rows exist yet (verified — `~/set-eval/paper/` has no
  `ledger_sector_sector-mom12-oos*` file). The daily books already accrued
  real forward marks (2026-12-25/28/29) with rc=0.
- Post-merge: jobs-units-converge reinstalls the identical committed manifests;
  `condition_path` keeps services inert if the exec checkout lacks the scripts.

spec_coverage:
  - item: "add ssot.jobs.yml entry + systemd unit pair under systemd/generated/tony_dell/ via the jobs render pipeline"
    status: done
    note: "Two entries (monthly + daily scope-2) rendered to 4 unit files; jobs.tony_dell.yml catalog regenerated; render-drift clean"
  - item: "first manual run to verify rc=0 — graceful empty-ledger path until the 2026-12-31 oos decision lands"
    status: done
    note: "meta_policy_forward.py rc=0 manually and via systemd unit (Result=success, ExecMainStatus=0, summary.json written)"
  - item: "done-when: timer active on tony-dell"
    status: done
    note: "meta-policy-forward.timer + meta-policy-forward-daily.timer enabled+active on tony-dell user systemd; next fires verified via list-timers"
  - item: "done-when: first real-mark run rc=0 after January ledger rows exist (or documented reason it has not fired)"
    status: partial
    note: "Not yet fired — no oos ledger rows exist until set-sector-paper writes the 2026-12-31 month-end on 2027-01-02; monthly timer fires 08:31 that morning. Daily books DID accrue real marks rc=0 (through 2026-12-29)"
  - item: "SECOND scope item: extend forward marks to DAILY granularity so meta-vol-target, meta-dd-breaker, meta-cadence-dual-mom can be shadowed"
    status: done
    note: "meta-policy-forward-daily job installed + verified rc=0: marks rebuilt for 6 arms, three daily shadow books accrued into the shared forward dir; deferred_rules in meta_policy_forward.py remains accurate documentation of where daily evidence lives"

## Lessons

- Persistent=true timers do NOT fire immediately on first enable — next fire is the next calendar elapse; verify new jobs with an explicit `systemctl --user start <job>.service` instead of waiting.
- jobs-render-drift has a second artifact: `docs/ssot/generated/jobs.<host>.yml` via `scripts/render-jobs-catalog.py` — regenerating units alone still fails the drift gate.
- meta_policy_daily_marks.py full-history rebuild is fast (~1 min for all 6 arms on tony-dell) — the 1h timeout is generous headroom, not a requirement.
- Flat shadow navs are not a bug when the underlying arm is regime-gated flat — check `invested`/`n_long` in marks/<arm>.nav.csv before suspecting accrual failure.
