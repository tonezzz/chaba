# Param-fill run 1 pre-registration (new unit `devjev-param-fill`)

**Status:** PRE-REGISTERED before the first run. No result known when
written. No retune after results. No secrets. No spend. No adoption. No
promotion.

Created 2026-12-14. New unit `devjev-param-fill` -- the second half of the
concept loop ("add the correct parameters") as a task of its own. NEW task,
not comparable to 16a as a unit; 16a's joint predictions are the reference
baseline only.

## Task

Given the chosen block (GOLD block one-hot as input), the requirement text
and the assembled prefix, predict each typed parameter:

`gpu_gb, disk_gb, ram_gb, egress_only_ok, timeout_s, venv`

Input `XP = featurize(task) ++ one_hot(gold_block)`; one `BlockHead` per key
with the key's train-derived vocabulary (same rule as 16a: values seen in
train; boolean keys forced to both values if singleton).

## Data and splits

`p1s5` (606 examples, 73 packs), same folds and salt as every P1 run
(`devjev-p1-cv-20261205`), so rows line up 1:1 with `p1v16a/predictions.json`.

## Metrics

- **Primary:** macro exact-match across the 6 keys (mean of per-key exact
  match on OOF rows).
- Per-key exact match; for integer-valued keys also MAE and in-range rate
  (predicted value within the block catalog's [min, max]).
- Reference: 16a's per-key exact match from its joint predictions
  (timeout_s 0.399, disk_gb 0.416, macro 0.699).
- Control: shuffled labels within train (seed 42 + fold), macro exact match.

## Gates

`macro_exact >= 0.75`; `control_macro <= 0.55`; non-degeneracy (>= 2 distinct
predictions on at least one key); `no_promotion`.

## Pre-declared reading (primary)

- **Macro >= 0.75:** a usable param unit; register it and consider
  range-aware heads next.
- **0.70-0.75:** no better than the joint unit's params; weak, keep as
  diagnostic only.
- **< 0.70:** stop; parameters are not separable from the joint task.

## Artifacts (`p1v30/`)

`results.json`, `predictions.json`.

## Unit

`devjev-param-fill` `v0`. No capability claim without all gates; no
promotion without human review.
