# Dispatch outcome — gold-jump-hazard-bakeoff (2026-12-13)

## What was done

Ran the full 4-lane method bake-off against the gold up-jump hazard
baseline (`research/jump_hazard.py`, `B_credit_fred|lr`: h5 lift 4.08 /
Brier 0.0553), all lanes on identical monthly walk-forward OOS windows.
All compute on tony-dell exec checkout via `ssh tony-dell-m2m`
(`~/CascadeProjects/chaba`, `.venv/bin/python`); scratch at
`~/gold-jump-bakeoff/`; a CPU torch venv (`venv-dl`) was built with `uv`
for Lane C.

- **Lane A (classical)** — `research/jump_hazard_lane_a.py` (~615s):
  dthazard, Cox PH (statsmodels PHReg), EVT-GPD (conditional on
  rv20-standardized residuals + unconditional), IsolationForest, LOF,
  3-state HMM, rank ensembles.
- **Lane B (LLM judges)** — `research/jump_hazard_lane_b.py`: 339-day
  stratified sample (200 OOS h5-jump days + 139 matched controls, 59%
  enriched base rate) replayed as NL state summaries through 4
  endpoints, 339/339 scores each.
- **Lane C (DL)** — `research/jump_hazard_lane_c.py` (~1559s, CPU
  torch): CNN-1D on 60d return windows, Gramian-Angular-Field 2D CNN,
  autoencoder reconstruction anomaly; DL∥LR ensembles.
- **Lane D (data extension)** — extended `xau_usd` back to 2000-08-30
  with Yahoo GC=F (2,589 bars; spot history beyond that is
  JS-wall/403-blocked — documented, not fabricated); reran baseline on
  the 2000–2026 sample.

## Result

**evt_vol is the only winner**: EVT-GPD on gold's own rv20-standardized
residuals hits h5 lift **4.312 / Brier 0.0532** and h1 **4.76 / 0.0131**
— beats baseline on both horizons and both metrics with zero credit
features. LR+evt_vol probability-mean ensemble (0.7:0.3) reaches h5
lift ~4.64 / Brier 0.0517 — best calibrated score; recommended as
primary hazard score (paper/informational tier).

Everything else fails honestly: dthazard 3.20, cox 0.47, evt_uncond
3.15, iforest 2.47, lof 1.84, hmm_state 2.71, hmm_b_lr 3.62; DL best
GAF-CNN 2.71 (cnn1d 1.50, ae 1.73) with ensembles diluting; LLM judges
all below baseline-on-same-days (litellm qwen3-14b 1.39 vs 1.30 best,
spearman 0.42 = re-derived signal; student1b 11 unique scores =
ordinal buckets; openjev4b 1.13; jevos 1.05 flat). Lane D: baseline
replicates on doubled history — h5 lift 3.82 pooled / 4.05 pre-2011.

## Deliverables

- `docs/reports/2026-12-13-jump-hazard-bakeoff.md` — full tables,
  per-lane verdicts, ensemble sweep, reproduce commands.
- `experiments/gold-thb-usd-causality/research/jump_hazard_lane_{a,b,c}.py`
- Wiki `Education:Predictive-Maintenance-For-Market-Tail-Risk` —
  bake-off verdict section appended (lesson-a45b8a2cc105).
- Card comms posted at lane completions + final summary.
- Artifacts on tony-dell `~/gold-jump-bakeoff/`: `laneA/`, `laneC/`,
  `data-ext/`, `samples.jsonl*` (incl. `.laneB_summary.json`).

Commits on `dispatch/20261213-141055-in-experiments-gold-thb-usd-ca`:
`3011b18c3af` (lane scripts + report draft), `615bc89b70a` (lane B
results). Not pushed, per dispatch rules.

## Verify

```bash
# report
git show 615bc89b70a:docs/reports/2026-12-13-jump-hazard-bakeoff.md | less
# lane B summary (on tony-dell)
ssh tony-dell-m2m 'cat ~/gold-jump-bakeoff/samples.jsonl.laneB_summary.json'
# rerun any lane — see "Reproduce" section of the report
```

lessons:
- LLM-judge scoring loops: task lists are FIFO per endpoint — split into one process per endpoint or small endpoints starve behind the big one; error rows are NOT in the done-set, so rerun passes safely retry 429s.
- openjev4b/student1b torch endpoints saturate under ≥2-way sustained load (HTTP 429 even at workers=2); workers=1 + rerun-loop got 339/339 in ~2.5h — budget hours, not minutes, for fleet LLM judges.
- On enriched samples (59% positives) top-decile lift ceiling is ~1.7 — always compare judges against the baseline scored on the SAME days, never the full-OOS number.
- `pkill -f`/`pgrep` patterns inside an ssh remote command match the remote `bash -c` wrapper itself — use a bracket trick (`ru[n]`) and keep kill and relaunch in separate ssh calls.
- statsmodels PHReg `baseline_cumulative_hazard` returns a list of [times, cumhaz, surv] arrays, not a DataFrame — easy to misread.
