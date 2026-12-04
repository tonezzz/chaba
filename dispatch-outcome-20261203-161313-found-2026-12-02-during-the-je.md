# Dispatch outcome — jev-bench-covers-wrong-lane

Card: `jev-bench-covers-wrong-lane` (BEN-1678) — jev-bench measures the
omen:8778 gemma-3-1b student, not the production jevos lane that routes
cards. Chose **option (c)**: daily student bench + hourly jevos classify
probe.

## What changed

- `scripts/board/dispatch_repos.py` — extracted `LANE_QUESTIONS`,
  `lane_state()`, `jevos_lane()` so the probe imports the exact payload
  production sends; `classify_lane` behavior unchanged (refactor only).
- `scripts/jev/lane-classify-probe.py` — NEW. Replays
  `lane-classify-cases.jsonl` against `$JEVOS_URL/v1/systemone`
  (default `dispatch_repos.JEVOS` = idc02:8017), applies the same
  `JEV_LANE_MIN_CONF=0.5` floor + lane-validity gate, emits one
  `bench/jevcls-<ts>` doc per run to `ada-ha-scenario-reports` (MDDB
  :11023) + appends `~/.local/state/jev/lane-probe.jsonl`.
- `scripts/jev/lane-classify-cases.jsonl` — NEW. 84 labeled cards:
  24 explicit (human `action.lane`), 25 rule (kw/codemod/timer-alert
  router hits), 35 jevos-baseline (production jevos-reached cards,
  expected = build-time jevos answer → drift/flips, not absolute acc).
- `scripts/jev/lane-corpus-build.py` — NEW. Rebuilds the corpus through
  real `classify_lane` with stubbed urlopen (correct gate bucketing),
  stratified per-lane sampling, live baseline capture.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `jev-bench` hourly →
  `*-*-* 05:10:00` daily (rationale in note); new `jev-lane-probe` job
  (idc02, hourly, 20m timeout, `condition_path` guard).
- `systemd/generated/con01/jev-bench.{service,timer}` +
  `systemd/generated/idc02/jev-lane-probe.{service,timer}` — re-rendered.
- `tests/jev/test_lane_classify_probe.py` — 6 offline tests.
- `docs/ssot/jobs/bench/2026-12-03-jev-lane-probe.yml` — trail doc with
  first-run reading + deploy notes + followups.

## Result / verification

- First live probe run already emitted
  `ada-ha-scenario-reports/bench/jevcls-20261203T095832Z`
  (meta.target=http://100.123.163.11:8017 — the measured lane is
  explicit): n=84, errors=0, acc=0.5833, acc_independent=0.2857
  (explicit 0.375 / rule 0.2), acc_jevos_baseline=1.0, baseline_flips=0,
  fallbacks=73, mean_conf=0.2977, p50 latency 5.3s/case (~8min/run,
  inside the 20m timeout).
- Notable finding for follow-up: jevos-v5 is chronically under-confident
  — 73/84 cases fall below the 0.5 floor so production's fallback routes
  ~87% of jevos answers to devin anyway (consistent with jevos=13 stamp
  rarity). The probe series now tracks whether that persists.
- Tests: 77 queue-time-classify + codemod-gate, 54 lane-envelope/
  runner-agent-lane, 6 new probe tests — all pass (pytest via
  /tmp/pytest-venv; mn01 has no system pytest).
- `render-jobs.py --check` → OK 216 jobs, 8 hosts.
- NOT deployed (dispatch scope): after merge, idc02 repo-sync lands the
  script and `render-jobs --host idc02 --ids jev-lane-probe --install`
  arms the timer; con01 picks up the daily cadence on the same path.

## How to verify

- `python3 scripts/jev/lane-classify-probe.py --limit 3` from any
  tailnet host with the repo.
- MDDB: `POST :11023/v1/search {"collection":"ada-ha-scenario-reports",
  "query":"jevcls"}` or get key `bench/jevcls-20261203T095832Z`.
- Stats series on idc02: `~/.local/state/jev/lane-probe.jsonl` (once the
  timer runs).

lessons:
- mn01 has no system pytest but /tmp/pytest-venv/bin/python -m pytest works (pytest 9.2.0 + yaml) — usable for dispatch verification here.
- ssot.jobs.yml notes are plain YAML scalars — a `): ` or trailing `:` inside note text breaks parsing; render-jobs.py --check catches it.
- dash-named scripts can't be imported normally — tests use importlib.util.spec_from_file_location (repo convention).
- jevos /v1/systemone lane answers run ~5s/case (openvino int8) — an 84-case hourly probe takes ~8min; size timeouts accordingly.
- For "which production backend does the bench miss" cards: check the stamp counters (kw/fallback/jevos) in the card spec before choosing probe-vs-cadence — here jevos=13 meant the hourly bench measured a lane nothing routes through.
