# Dispatch outcome — gold-thb-usd-lab-fresh-data-csvs-live-on-f89-spec-gap-e1044b

Card: `gold-thb-usd-lab-fresh-data-csvs-live-on-f89-spec-gap-e1044b` (gen=2 spec-gap remainder)
Parent chain: `gold-thb-usd-lab-fresh-data-csvs-live-on-f89b27` (OPS-2707) → `…-spec-gap` (OPS-3243) → this card
Dispatch: `20261229-152501-remainder-of-gold-thb-usd-lab-` on con01 (attempt 2; prior tony-omen attempts died at session start, exit=1 in ~1-4 min — provider/route failure, no work lost)

## Verdict: item (a) already DONE in production — verification-only pass, no code change needed

The gen-1 remainder (dispatch `20261225-003424`, con01) shipped the repo side
(`scripts/gold-thb-usd-data-commit.sh` + `ExecStart[1]` wiring + rendered units,
merged `9c767863463`/`9ddc933f`) and marked (a) **partial** only because the
installed unit on tony-dell hadn't fired yet — first commit was predicted
2026-12-26 ~06:45 +07. That prediction came true and has repeated daily since.

### Evidence (all verified this session against origin/master)

- **Cadence commits landing daily:** `git log origin/master --grep="lab data: gold-thb-usd"`:
  - `ab023449862` 2026-12-26 06:39:34 +07
  - `3ad981949d8` 2026-12-27 06:43:28 +07
  - `b7baa79b598` 2026-12-28 06:44:14 +07
  - `472b7ae06d4` 2026-12-29 06:41:31 +07
  All authored `lab-data <lab-data@chaba.local>` — the exact identity
  `scripts/lab-data-commit.sh` commits with — 9-14 min after the 06:30
  `gold-thb-usd-lab.timer` elapse. 2026-12-25 has no commit: Christmas,
  markets closed, script exits 0 on "no data changes" (correct path).
- **Scope held in production:** every file in all four commits is under
  `experiments/gold-thb-usd-causality/data/` — zero paths outside, zero
  code/card churn. `git add -u -- <pathspec>` + CHABA_ROLE_COMMIT_OK=1 +
  git-safe-push.sh is exactly the spec'd mechanism.
- **Unit wiring confirmed on master:** `systemd/generated/tony_dell/
  gold-thb-usd-lab.service` carries both ExecStart lines (collect chain +
  `/bin/bash %h/CascadeProjects/chaba/scripts/gold-thb-usd-data-commit.sh`);
  `ssot.jobs.yml` `gold-thb-usd-lab` declares `on_calendar: *-*-* 06:30:00`,
  `host: tony_dell`, and the CANONICAL-FRESHNESS note for analysts.
- **Consumer proof:** the commits are on `origin/master` — kanban-commit on
  idc03 converges them to every checkout, which was the entire point (fresh
  rows no longer strand as uncommitted WIP in the exec checkout).

### Deliverable this pass

- `docs/ssot/jobs/lab/2026-12-25-gold-lab-data-commit-install-verify.yml` —
  appended `verified_live_2026-12-29` block closing watch item 1 with the
  four observed commits, scope check, and mechanism confirmation.

spec_coverage:
  - item: "(a) lab job commits data/ on a cadence from the exec checkout via CHABA_ROLE_COMMIT_OK=1 scoped to data/ paths only"
    status: done
    note: "Verified live: scripts/lab-data-commit.sh (CHABA_ROLE_COMMIT_OK=1, git add -u scoped to experiments/gold-thb-usd-causality/data, push via git-safe-push.sh) runs as ExecStart[1] of gold-thb-usd-lab on tony-dell 06:30 daily; 4 consecutive commits on origin/master 12-26..12-29 authored lab-data@chaba.local, data/-only paths. Evidence: this doc + trail-doc verified_live_2026-12-29 block."

lessons:
  - "Spec-gap 'partial' items that hinge on 'first scheduled fire hasn't happened yet' resolve themselves — before re-dispatching, check `git log origin/master --grep` for the predicted artifact; the gen-1 card predicted the 12-26 commit and it landed on schedule."
  - "tony-omen dispatch attempts on this card failed at session start (exit=1, ~1-4 min wall, executor=claude→devin fallback) — 6 consecutive provider/route failures, not work failures; the card is host-agnostic repo verification so any healthy host can close it."
  - "Holiday/no-new-bar days produce NO commit by design (script exits 0 'no data changes') — a missing daily commit on an exchange holiday is not a pipeline failure."
