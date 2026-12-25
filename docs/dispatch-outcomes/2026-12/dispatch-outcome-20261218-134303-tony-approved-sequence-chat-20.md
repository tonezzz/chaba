# Dispatch outcome — lab-backtest-harness-preposition

**Date:** 2026-12-18 · **Branch:** `dispatch/20261218-134303-tony-approved-sequence-chat-20` · **Commit:** `680efb721d0` (not pushed, per dispatch rails)

## What was built

1. **`experiments/fdi-sector-impact/backtest.py`** — generic
   event-window backtester. Rule spec `{id, class, basket, market,
   entry_offset_days, exit_offset_days, direction}`; entry/exit in
   trading days from event t0; long-only v1; TH cost model
   (15+15bps/side + 10bps STT sell ≈ 0.70% RT); per-event P&L, equity
   curve vs SET50 buy-and-hold, perf stats (total/ann return, hit rate,
   maxDD, Sharpe, delta), and a 200-draw placebo pool with one-sided
   `p_beat` survival screen.
2. **`experiments/fdi-sector-impact/research/backtest_rules_scheduled.yml`**
   — pre-registered batch (committed before the run): 40 PRIMARY rules
   (4 TH classes × 5 baskets × 2 timings) + 10 SECONDARY fomc→TH
   transmission rules = 50 total.
3. **`research/event_news_study.py --rescore`** — appends a dated
   hypothesis snapshot to gitignored
   `data/event_news_study_history.jsonl` so OPS-2643 hypotheses
   auto-accumulate as the candidate pool matures.
4. **`news-event-rescore` job** declared in `ssot.jobs.yml`
   (idc03, monthly `*-*-01 07:30`, persistent, 30m) + rendered units
   committed under `systemd/generated/idc03/`.

## Verdict — honest NULL

**No pre-positioning rule survives costs + placebo.** 2/50 nominal
survivors (`bot_mpc_autos_pre` n=14 p_beat=0.063;
`motor_show_electronics_pre` n=8 p_beat=0.078) both fail scrutiny:
sub-noise benchmark excess (+0.07%/trade) and single-event-driven
(+23% 2020 event; ex-it mean +1.2%, n=7). Zero survive Bonferroni
(α=0.002). Stronger asymmetric result: **19/50 rules significantly
UNDERPERFORM placebo** (bot_mpc median p_beat ≈ 0.995) — scheduled
event windows are adversely selected for long entries after costs.
Full write-up: `docs/reports/2026-12-18-scheduled-event-preposition-backtest.md`;
idea-register `event-calendar` finding appended (stage stays
`verdict-survives` — the surviving artifact is the watch-window
infrastructure, not a tradeable edge).

## Install evidence (job card requirement)

- `news-event-rescore.timer` **active on idc03** — `systemctl --user
  list-timers` shows next fire **2027-01-01 07:33 +07**. Installed by
  scp of the rendered units to `~/.config/systemd/user/` +
  daemon-reload + enable (render-jobs `--install` is local-only and
  would have landed on tony-macbook — caught and cleaned up).
- First run hasn't fired (monthly); manual `start` confirms the
  `ConditionPathExists` gate skips cleanly until
  `research/event_news_study.py` reaches the idc03 served checkout
  (`chaba-tony-dell`, currently ~251 commits behind origin — normal
  writer-checkout lag; kanban-commit/git-safe-pull will deliver it).
- Exec self-heals: ensures `.venv` + **scipy** (served venv lacked it —
  verified during install) and probes `--rescore` so a pre-merge
  checkout degrades to a plain run.
- **tony-dell deliberately not declared**: `news_candidates.jsonl` is
  gitignored and lives only in the idc03 served checkout (verified:
  dell exec checkout has no pool — a unit there scores empty).

## Verification

- `.venv/bin/python backtest.py --rules research/backtest_rules_scheduled.yml --placebo 200 --seed 7 --out bt_sched` → 50 rules scored, outputs in gitignored `data/bt_sched_*`.
- `.venv/bin/python research/event_news_study.py --rescore` ran
  end-to-end in-worktree (pool pulled live: 7,441 candidates; 251
  events, 773 links, 20 scored) → snapshot appended to
  `data/event_news_study_history.jsonl`.
- `python3 scripts/render-jobs.py --check` → OK 513 jobs.
- YAML validation on both edited SSOT files passed; pre-commit SSOT
  gates passed.

## Notes / follow-ups

- Follow-up hypothesis if pursued: **short/underweight into scheduled
  events** (the p_beat>0.90 cluster). Needs its own pre-registration;
  SET shorting constraints apply. Not carded here — flag for Tony.
- Served checkout `chaba-tony-dell` on idc03 is ahead 1862 / behind
  251 vs origin/master — pre-existing divergence, affects all jobs
  equally; worth an ops look if pulls keep failing.

lessons:
- `render-jobs.py --install` writes to the LOCAL `~/.config/systemd/user` regardless of `--host` — on a dispatch host it installs foreign timers locally (OPS-1938 guard only forces --host, not remote install). For remote hosts, render then scp units + `systemctl --user daemon-reload && enable --now` over ssh.
- Placebo anchors must be pre-filtered to windows the basket can score AND era-matched to real events' t0 span — naive full-history draws silently die on recently-listed members (~30% loss) and are era-mismatched.
- Two-sided bootstrap p lets significantly-UNDERPERFORMING rules "survive" — use one-sided p_beat (fraction of placebo means >= real mean) plus mean>0 gate.
- The idc03 served checkout `.venv` can exist yet lack scipy — job execs that need it must check `import scipy`, not just `[ -x .venv/bin/python ]`.
- `systemctl --user start` on a ConditionPathExists-gated oneshot exits cleanly with "condition unmet" — a cheap way to verify the gate before first scheduled fire.
