# jev-retrain.service failure on idc02 — root cause + fix (2026-12-19)

Card: `timer-alert-idc02-jev-retrain` (OPS-1526). Timer fires Sun 05:00 +07.

## Root cause

`jev-retrain.service` on idc02 runs `~/CascadeProjects/ada-voice/scripts/jev-retrain.sh`.
The deployed script still targeted **idc01**, which was retired 2026-11-14
(OPS-0096). Every run died at `[4/5] deploy to idc01` with `scp`/ssh exit 255
after ~40 min of corpus harvest + CPU training — pure waste each week.

- 2026-11-29 05:20 run: exit-code (the card's original alert; journal rotated).
- 2026-12-13 05:00→05:40 run: same failure, `ExecMainStatus=255`; `ckpt` dir
  timestamped 05:38 confirms training completed before the deploy step died.
- idc02 journal only retains the current boot (since 2026-12-17); the failure
  mode was confirmed from the script contents + unit state + CMS
  `timer-timeline-idc02`, matching the 11-29/12-13 pattern.

## Fix (landed 2026-12-19)

ada-voice PR #29 `fix(jev-retrain): harvest from idc03, deploy to tony-omen`:

- Corpus harvest: idc01 → **idc03** (`~/.local/share/ada/jev-corpus*.jsonl`
  lives there now; missing mined/reviewed files are tolerated).
- Deploy target: idc01 → **tony-omen** (`jev-student.service` serves
  `http://tony-omen.taila0626a.ts.net:8780`, bound to the tailscale IP —
  localhost is refused by design; FQDN required).
- Keeps newest 2 `ckpt-bak-*` dirs (deploy host disk pressure).

PR #29 had been open since 2026-12-06 with a red CI check — the failure was an
unrelated `test_tool_runner.py::DevinMergeAliasTests` assertion already fixed
on main. Merged `origin/main` into the PR branch (no force-push), CI went
green, squash-merged as ada-voice `435ef40`, then `git pull --ff-only` on
idc02's staging checkout. tony-dell edit checkout also fast-forwarded.

## Verification

- `ssh` paths from idc02: `idc03`, `tony-omen`, `idc02` (self) — all OK.
- idc03 corpus present: `jev-corpus.jsonl` 4,636 lines (12-10); mined/reviewed
  absent → script creates empty files, merge tolerates.
- tony-omen: `~/jev-student` + `jev-student.service` active; `/health` returns
  `{"ok":true,"model":"jev-student-distilmulti","thr":0.7}` via FQDN:8780;
  bench script + `.venv` present in its ada-voice checkout; disk 82% (76G free).
- idc02 prereqs: `open-jev` venv python, `~/jev-student/ckpt`, `scripts/jev/`
  merge/augment tooling — all present.
- **Smoke run** `scripts/jev-retrain.sh --no-deploy` on idc02 (13:46→15:39
  +07): step 1 corpus merge OK (582 live rows → 1,877 train rows after
  augment), step 2 training completed (~113 min wall — box at load ~11 with
  `aide --update` + `mddbd` competing; the ~20 min estimate assumes an idle
  box), step 3 checkpoint pulled (502 MB `ckpt.tgz`). Trainer's own output is
  `tail -6`'d by the script, so only the last golden-set lines were captured:
  5 ok / 1 borderline MISS ("confirm delete the old page", p=0.403); the val
  accuracy line scrolled past — the checkpoint itself is what deploys.
- Deploy + bench steps (4/5, 5/5) verified component-wise but not executed —
  they restart prod `jev-student` on tony-omen; left for the scheduled
  Sun 2026-12-20 05:00 +07 timer run, which is the sanctioned deploy path.

## Watch item

Next scheduled run: **Sun 2026-12-20 05:00 +07**. If it still fails, the new
deploy target is the suspect — check `journalctl --user -u jev-retrain.service`
on idc02 and `jev-student` health on tony-omen.

Note: training wall-time (~113 min under load) is fine for a weekly 05:00
timer but worth knowing if the corpus grows.
