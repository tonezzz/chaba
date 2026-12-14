# DevJev — concrete slice (P0b + skeleton; not a trained unit)

Concept: `ncm-code-blocks/devjev-concept.md`. **No DevJev unit is trained.**
This directory is **§17 steps 1 + 2** only: capability spec + schemas +
**deterministic renderer + verifier skeleton** with **injected bad-case tests**.
**No code execution, no network, no secrets, no adoption, no promotion.**

**Accepted by user 2026-12-01 ("very good plan, let's proceed"):**
- **T0** baseline (deterministic render + verified params; not free-form code)
- **DevJev** = JevTeam-fed **sub-nest** under DevNest (JevNest-style)
- **P1 first task family** = `code-block-assemble` on the 71-pack corpus
  (concept §17 step 4 — **not started**; no training run; no gates pre-registered
  into a live run yet)

## Files

- `devjev.spec.yml` — **capability spec v0** (honest; what current DevJev can /
  cannot do; measured substrate vs no DevJev-unit numbers; gates).
- `requirement.schema.json` — designer **requirement** schema (§9).
- `parameter.schema.json` — typed **parameter** schema (§5).
- `block.schema.json` — prepared **block** schema (§4).
- `renderer.py` — **deterministic renderer** `render(block, params) -> pack.yml`
  (§6.3): two-phase structure→content; `{{slot}}` (+ `{slot}` alias); source
  precedence (§5.2); `dest` routing; `timeout`/`needs`; **no authority keys;
  no secrets; non-executing until verified**; same input → byte-identical output.
- `verifier.py` — **ordered verifier** (§6.4): schema → compat → guard →
  static → contract; `verify_sequence` cross-block; **never runs**; contract
  success ≠ executable.
- `selftest.py` — **27 checks**: clean render+verify, **clean replay**,
  determinism, secret-reference, **injected bad cases** (unknown/missing param,
  type, range, enum, secret value, unresolved placeholder, empty produces,
  missing contract key, authority key, secret in output, timeout unset, invalid
  shell, compat requires/cycle, sequence ordering).
- `devjev.py` — tiny CLI (`render` / `verify`; renders + verdict; no execution).
- `preregistration-p0-p1.md` — **pre-registered** P0 reproduce + P1 first-unit
  gates/floors **before any training/promotion**.
- `p0-run-manifest.draft.yml` — P0 run manifest: host/quiet gate, pins, the two
  no-spend live attempts, measured results and deviations (all appended before
  or after the run, never rewritten).
- `p0_replay.py` / `p0_live.py` / `p0_verify.py` — provider-free replay wrapper,
  live-run wrapper (pins the corpus; glue transport/model only) and the P0
  pre-registered gate checker (never executes generated packs).
- `con01-p0-provision-sync.yml` — Ansible playbook provisioning con01
  (rolecond model, 108 packs, scripts, data-pack, venv, corpus pin, wrappers).
- `p0-run-con01-20261205b/` — fetched artifacts of the completed no-spend live
  run (`results.json`, `live.json`, `replay-check.json`, `report.md`,
  `manifest.json`, `pre-registration.json`).
- `preregistration-p1-v2.md` — P1 pre-registration: P0 lessons (no retune),
  anchored gates, mandatory machine-checkable split + in-sample artifacts.
- `p1_dataset.py` / `p1_train.py` / `p1_blocks.py` — P1 dataset + split builder,
  the first DevJev unit (hashed frozen encoder + small MLP heads, one per
  task, calibrated on val), and the block-catalog builder (renders + verifies
  every block with catalog defaults; never executes).
- `preregistration-p1-run2.md` / `p1_run2.py` / `p1v2/` — run 2 (assemble
  loop, catalog-aligned parameters): pre-registration written before the run,
  runner, and artifacts (`results.json`, `predictions.json`, `replay-check.json`,
  `assembled/*-pack.yml`; rendered packs are never executed).
- `preregistration-p1-run3.md` / `p1_run3.py` / `p1v3/` — run 3 (grouped
  5-fold CV, nested calibration, same unit): pre-registration, runner,
  artifacts (`results.json`, `per-fold.json`, `predictions.json`,
  `split-declaration.json`, `assembled/*-pack.yml`; never executed).
- `preregistration-p1-run4.md` / `p1_run4.py` / `p1v4/` — run 4 (run 3 +
  label smoothing 0.1): pre-registration, runner, artifacts.
- `preregistration-p1-run5.md` / `p1_run5.py` / `p1v5/` — run 5 (run 3 +
  task-masking augmentation for the block head): pre-registration, runner,
  artifacts.
- `p1_stages.py` / `p1s/` / `p1_run6.py` / `p1v6/` / `preregistration-p1-run6-stage.md`
  — dataset v3 (376 next-stage examples from the same 73 packs, 13 stage
  blocks, own skeleton catalog 13/13 render+verify), its pre-registration and
  run 6 artifacts.
- `preregistration-p1-run7-stage-v4.md` / `p1_run7.py` / `p1v7/` and
  `p1s4/` (dataset v4: masked stages + richer params, 606 examples).
- `preregistration-p1-run8-isotonic.md` / `p1_run8.py` / `p1v8/` (run 8:
  isotonic calibration on inner-val, one declared change vs run 7).
- `diagnostics.py` / `diagnostics-ece-correction.json` /
  `diagnostics-per-block.json` (read-only diagnostics on saved predictions;
  the ECE measurement correction and the per-block error analysis) and
  `.venv/` (project-local: statsmodels 0.15.0, torchmetrics 1.9.0,
  lightgbm 4.7.0, mapie 1.6.0).
- `preregistration-p1-run9-ece-fix.md` / `p1_run9.py` / `p1v9/` (run 9: run 8
  replicated with the corrected top-1 ECE measurement).
- `preregistration-p1-run10-lgbm.md` / `p1_run10.py` / `p1v10/` (run 10:
  LightGBM block head, same features/folds/gates) and
  `preregistration-p1-run11-conformal.md` (run 11: conformal escalation with
  mapie, pre-registered, not yet run).
- `preregistration-p1-run11-conformal.md` / `p1_run11.py` / `p1v11/` (run 11:
  conformal escalation exploration with mapie 1.6.0).
- `preregistration-p1-run12-ensemble.md` / `p1_run12.py` / `p1v12/` (run 12:
  MLP + LightGBM ensemble block head).
- `preregistration-p1-run13-ssl-encoder.md` / `p1_run13.py` / `p1v13/`
  (run 13: self-supervised encoder, train-split text only).
- `preregistration-p1-run14-context.md` / `p1_run14.py` / `p1v14/` and
  `p1s5/` (run 14: same 606 examples/gold/splits as p1s4, task text enriched
  with pack totals + prefix family counts). Note: `p1v14/` was regenerated on
  2026-12-06 after an accidental overwrite; fold 0's head init is
  nondeterministic (folds 1-4 bitwise identical), so the regenerated numbers
  are acc 0.6898 / ECE 0.1104 vs the original 0.6848 / 0.1020.
- `preregistration-p1-run15-reg-calibration.md` / `p1_run15.py` / `p1v15/`
  (run 15: dropout 0.5, weight decay 1e-2, temperature calibration).
- `preregistration-p1-run16-ablation.md` / `p1_run16a.py` / `p1v16a/` /
  `p1_run16b.py` / `p1v16b/` (run 16 ablation: temperature only vs
  regularization only).
- `preregistration-p1-run17-grammar-decode.md` / `p1_run17.py` / `p1v17/` /
  `p1_run17_eval.py` (run 17: grammar-constrained decode variants).
- `preregistration-p1-run18-nested-masked.md` / `p1_run18.py` / `p1v18/`
  (run 18: nested masked decode, grammar from training folds only, masked
  calibration).
- `preregistration-p1-run19-data-v6.md` / `p1_run19.py` / `p1v19/` and
  `p1s6/` (run 19: dataset v6, masked-all boundary examples).
- `preregistration-p1-run20-whole-pack.md` / `p1_run20.py` / `p1v20/`
  (run 20: whole-pack assembly walk with retry/escalation).
- `preregistration-p1-run21-beam-walk.md` / `p1_run21.py` / `p1v21/`
  (run 21: beam search over the walk, widths 3 and 5).
- `preregistration-p1-run22-self-prefix.md` / `p1_run22.py` / `p1v22/`
  (run 22: self-prefix augmentation from the unit's own train-pack walk).
- `preregistration-p1-run23-perturbed-prefix.md` / `p1_run23.py` / `p1v23/`
  (run 23: powered perturbed-prefix augmentation).
- `preregistration-p1-run24-candidate-score.md` / `p1_run24.py` / `p1v24/`
  (run 24: SECOND unit, candidate scorer).
- `devjev-units.yml` (unit registry: assemble@v0r16a-temp-only, watch;
  candidate-score@v0r24, stop).
- `colab/` (Colab packaging: notebook + exploratory sweep script; the sweep is
  NOT a result -- any winner needs a new pre-registered run against 16a).
- `preregistration-p1-run25-synth-rare-gold.md` / `p1_run25.py` / `p1v25/`
  (run 25: first data-scaling experiment, rare-block synthetic gold).
- `preregistration-p1-run26-requirement-paraphrases.md` / `p1_run26.py` /
  `p1v26/` (run 26: requirement paraphrases).
- `preregistration-p1-run27-minilm-encoder.md` / `p1_run27.py` / `p1v27/`
  (run 27: frozen pretrained encoder).
- `pipeline-task-spec.md` / `pipeline_corpus.py` / `pipeline_train.py` /
  `preregistration-pipeline-run1.md` / `pipeline-v1/` (new unit
  `devjev-pipeline-next-step` on silver workflow-YAML pipelines).
- `needs_corpus.py` / `needs_train.py` / `preregistration-needs-run1.md` /
  `needs-v1/` (new unit `devjev-needs-graph`).
- `p1_run28.py` / `preregistration-p1-run28-designer-consistency.md` /
  `p1v28/` (new unit `devjev-requirement-validate`).
- `designer_corpus.py` / `designer-corpus.jsonl` / `designer-corpus/`
  (73 designer requirement docs written from real pack facts; aggregates
  only, no gold sequence).
- `p1_run29.py` / `preregistration-p1-run29-designer-text.md` / `p1v29/`
  (run 29: designer-doc text augmentation).
- `p1_run30.py` / `preregistration-p1-run30-param-unit.md` / `p1v30/`
  (new unit `devjev-param-fill`).
- `runio.py` / `tests/` (run-dir immutability convention; metric conformance
  tests -- run `python3 -m pytest tests/ -q`).
- `p1/` — P1 artifacts: `p1.jsonl`, `split-declaration.json`,
  `nondegeneracy.json`, `results.json`, `in-sample.json`,
  `shuffled-control.json`, `ece.json`, `guard-scan.json`,
  `replay-check.json`, `predictions.json`, `block-catalog.v0.json`,
  `render-verify.json`, `rendered/`.

## Run

```bash
python3 selftest.py                 # 27/27
python3 devjev.py render BLOCK.json --params P.json --out OUTDIR
```

## Honest scope / not done

- **P0** (2026-12-05): provider-free replay on con01 reproduced the fair
  baseline exactly (lane 0.6389 / glue 0.1389 / advantage 0.5 per rep,
  0 provider calls). A no-spend live run (`p0-run-con01-20261205b`, weak glue
  `qwen3:4b` on tony-macbook over ssh) gave lane **0.6389** per rep (exact
  published value), glue 0.1944, median advantage **+0.4444**, contract
  **1.000**, coverage 0.991, guard 0, replay 0 mismatches and 0 provider
  calls in replay. `schema_valid` was 0.6389 < 0.99 (the lane's own recall
  ceiling limits the rendered skeleton), so by the prereg letter P0 is
  **PARTIAL / INCONCLUSIVE**; the frontier-glue comparison remains
  spend-gated and was not run.
- **P1 first unit** (2026-12-05): dataset 73 examples (splits 58/9/6, no
  leakage), first unit trained. Held-out test (n=6): block choice 0.8333
  (chance 0.0417, shuffled control 0.0), param F1 0.5614, **ECE 0.6519 (fails)**;
  val block choice 0.3333 -> overfitting signal. Verdict **stop**, no capability
  claim, no promotion.
- **P1 run 2** (2026-12-05): assemble loop measured end-to-end (choose ->
  fill -> render -> verify). Test (n=6): schema_valid **1.0**, contract
  **1.0**, guard 0, replay 0 mismatches, param F1 0.6667, block choice 0.6667
  (chance 0.0417, control 0.0). **ECE 0.5608 fails**; val block choice 0.3333
  -> verdict **stop**. Loop is measurable; no capability claim, no promotion.
- **P1 run 3** (2026-12-05, grouped 5-fold CV, n=73 out-of-fold): block
  choice **0.5342** (fold mean 0.5257, std 0.1150; chance 0.0417, control
  0.0411), param F1 **0.7945**, schema 1.0, contract 1.0, guard 0, replay 0,
  retries 7, escalated 0. **ECE 0.2592 fails** -> verdict **stop**. Honest
  read: block choice is barely above its floor and highly variable; parameter
  fill is the strong head; calibration is unsolved. No capability claim, no
  promotion.
- **P1 run 4** (2026-12-05, label smoothing 0.1, same CV): block choice
  0.5479 (fold mean 0.5368 ± 0.1146), param F1 0.7945, schema/contract 1.0,
  guard 0, replay 0, **ECE 0.2950 (worse than run 3's 0.2592)** -> verdict
  **stop**. Label smoothing did not fix calibration; no capability claim, no
  promotion.
- **P1 run 5** (2026-12-05, task-masking augmentation): block choice 0.5479
  (fold mean 0.5326 ± 0.1086), param F1 0.79, schema/contract 1.0, guard 0,
  replay 0, ECE 0.2345 (best of runs 3-5, still fails) -> verdict **stop**.
  Calibration has resisted three targeted changes; the P1 gate set is not
  reachable with 73 examples under this unit. Modeling loop paused.
- **P1 run 6** (2026-12-05, stage-level dataset v3, 376 examples): block
  choice **0.5984** (fold mean 0.6139 ± 0.0657; chance 0.0769, majority
  baseline 0.4229), param F1 **0.6986**, schema/contract 1.0, guard 0,
  replay 0, **ECE 0.1444 (fails; closest yet)** and **shuffled control 0.3218
  fails its pre-registered gate** (uniform chance is the wrong control floor
  for 13 imbalanced classes; against the 0.4229 majority baseline the control
  is 0.3218 <= 0.4729). Verdict **stop**, no capability claim, no promotion.
- **P1 run 7** (2026-12-05, dataset v4, 606 examples): block choice
  **0.6073** (fold mean 0.6337 ± 0.0871; majority 0.4554), param F1 0.6917
  (8 params; not comparable to run 6), schema/contract 1.0, guard 0,
  replay 0, control 0.4010 **passes** the majority-anchored gate, **ECE
  0.2349 fails** -> verdict **stop**. Data scale keeps helping block choice
  modestly; calibration is unstable and remains the blocker. No capability
  claim, no promotion.
- **P1 run 8** (2026-12-05, isotonic calibration on inner-val, dataset v4):
  block choice **0.6040** (fold mean 0.6276 ± 0.0765; majority 0.4554),
  param F1 0.6917, schema/contract 1.0, guard 0, replay 0, control 0.4010
  passes, **ECE 0.1323 fails** (best yet; mean conf 0.6047 vs acc 0.6040) ->
  verdict **stop**. Isotonic fixed the average overconfidence but per-fold
  ECE stays noisy (0.106-0.224); the pre-registered reading is that
  probability quality, not calibration capacity, is the remaining limit.
  NOTE: block choice did not reproduce run 7 exactly (0.6073 -> 0.6040)
  because `train_head` seeds torch AFTER head construction, so head init is
  nondeterministic across processes; runs 7/8 differ by init noise only
  (all other metrics identical). No capability claim, no promotion. NOTE:
  ECE values for runs 1-8 use the pre-2026-12-05 buggy measurement; see
  `diagnostics-ece-correction.json` for the corrected values.
- **P1 run 9** (2026-12-05, corrected top-1 ECE, isotonic, dataset v4):
  block choice 0.6040 (fold mean 0.6276 ± 0.0765; majority 0.4554), param F1
  0.6917, schema/contract 1.0, guard 0, replay 0, control 0.4010 passes,
  **ECE 0.0723 -> ALL GATES PASS, verdict watch** (no promotion without human
  review). The ECE measurement bug was found by cross-checking against
  torchmetrics: runs 1-8 measured `max(conf, 1-conf)`; corrected values are
  0.31-0.39 for runs 3-7 and 0.0527/0.0723 for runs 8/9. Aggregate pass is
  robust across two runs; fold 0's ECE is init-sensitive (0.10-0.20).
- **P1 run 10** (2026-12-06, LightGBM block head): block choice **0.5990**
  (fold mean 0.6295 ± 0.1194; majority 0.4554), param F1 0.6909,
  schema/contract 1.0, guard 0, replay 0, control 0.4010 passes, **ECE 0.1043
  fails** (barely) -> verdict **stop**. McNemar vs run 9: 61 vs 58 discordant,
  p=0.8546 -> no accuracy difference, so the block head is NOT the bottleneck
  (features/labels are). But ~119 discordant pairs: the MLP and LightGBM
  errors are largely decorrelated, making a two-head ensemble the next open
  lever.
- **P1 run 11** (2026-12-06, conformal exploration, mapie 1.6.0): gates
  unchanged and all pass (block 0.6040, param F1 0.6917, schema/contract 1.0,
  guard 0, replay 0, control passes, ECE 0.0637) -> verdict **watch**.
  Conformal 90% sets (`lac`, conformalized on inner-val): coverage **0.8812**
  (95% CI 0.8527-0.9059; target 0.90), mean set size **3.995 / 13**, escalation
  rate **0.8416** -> by the pre-declared reading, **NOT a usable escalation
  trigger** (coverage >= 0.85 but it would escalate 84% of examples). Per-fold
  coverage 0.855-0.970. Better probabilities are needed before conformal
  escalation is worth building.
- **P1 run 12** (2026-12-06, ensemble block head = mean of MLP softmax and
  LightGBM predict_proba): block choice **0.6271** (fold mean 0.6522 ± 0.0837;
  majority 0.4554; **+0.023 over run 9**), param F1 0.6917, schema/contract
  1.0, guard 0, replay 0, control passes, **ECE 0.0884 passes** -> all gates
  pass, verdict **watch**. McNemar vs run 9: 20 vs 34 discordant,
  **p=0.0759 -> not significant** (bootstrap CI [0.0, 0.0479]). Per the
  pre-declared reading the ensemble gain is not proven at this data size;
  the next lever is the encoder, not more heads. No promotion.
- **P1 run 13** (2026-12-06, SSL encoder): block choice **0.5149** (fold mean
  0.5316 ± 0.0833; majority 0.4554), param F1 0.6895, control 0.4406,
  **ECE 0.1247 fails** -> verdict **stop**. McNemar vs run 9: 99 vs 45
  discordant, **p < 0.0001 -> significantly worse**. The denoising
  autoencoder reconstructed the hashed input almost perfectly (loss 0.00017)
  yet lost task-relevant detail (in-sample accuracy only 0.7609 vs ~0.91):
  a reconstruction objective is not a discriminative one. Honest negative;
  per the pre-declared reading the encoder line stops.
- **P1 run 14** (2026-12-06, structural context in the task text): block
  choice **0.6848** (fold mean 0.7180 ± 0.1067; majority 0.4554; **+0.081
  over run 9, McNemar p < 0.0001 -> significant**), param F1 0.6994, control
  0.3614 passes, fetch-family accuracy **0.4483** (run 9: 0.3017), **ECE
  0.1020 fails by 0.002** -> verdict **stop**. The structural context was the
  missing signal for the fetch/emit confusion; only the calibration gate
  blocks. In-sample 0.9989 vs OOF 0.6848 = large generalization gap; next
  levers are calibration and regularization/data, not more features.
- **P1 run 15** (2026-12-06, stronger regularization + temperature
  calibration): block choice **0.6865** (fold mean 0.7231 ± 0.1180; majority
  0.4554), param F1 0.7024, control 0.4109 passes, fetch-family 0.4310,
  in-sample 0.9956, **ECE 0.0839 passes** -> **all gates pass, verdict
  `watch`**. McNemar vs run 9: 37 vs 87, p < 0.0001 (significant, same gain
  as run 14); McNemar vs run 14 (regenerated): 10 vs 8, **p = 0.8145 -> no
  accuracy difference**. Temperature scaling (`T` = 0.65 in every fold) fixed
  the aggregate calibration gate at no accuracy cost; per-fold ECE still
  ranges 0.0702-0.3261, so the aggregate pass is not per-fold calibration.
  Two changes were made together: no per-change attribution until the
  pre-registered run 16 ablation (A only vs B only). No promotion.
- **P1 run 16 ablation** (2026-12-06, each arm one change vs run 14):
  - **16a temperature only**: block **0.6898**, param F1 0.6994, control
    0.3614, fetch 0.4569, in-sample 0.9984, **ECE 0.0718 passes** -> all
    gates pass, `watch`. McNemar vs run 14: 1 vs 1, p = 1.0000 (prediction
    argmax unchanged; only fold-0 init noise differs).
  - **16b regularization only**: block **0.6832**, param F1 0.7024, control
    0.4109, fetch 0.4310, in-sample 0.9956, **ECE 0.1226 fails** -> `stop`.
    McNemar vs run 14: 11 vs 7, p = 0.4807 (no accuracy change).
  - **Reading:** the calibration fix is temperature scaling alone; the
    stronger-regularization change added nothing measurable and is dropped.
    The simplified unit is run 14 + temperature (`v0r16a-temp-only`). Per-fold
    ECE still ranges 0.0474-0.3418, so the aggregate pass is not per-fold
    calibration. No promotion.
- **P1 run 17** (2026-12-06, grammar-constrained decode): V0 0.6848 /
  **V1 0.8201** (exact-prefix grammar, bigram backoff) / V2 0.7079 (bigram
  only). McNemar V1 vs V0: **89 vs 7, p ~ 0 -> significant**; V2 vs V0: 17 vs
  3, p=0.0026. Fetch family 0.4483 -> 0.5517. V1 assemble: schema 1.0,
  contract 1.0, guard 0, retries 8, replay 0. **ECE gate not certified**:
  recovered V1 ECE ~0.096 (borderline vs 0.10) after recovering each fold's
  true T from saved confidences. **Reporting bug**: the `temperature` field in
  `per_fold.json` of runs 15-17 was written after the fold loop and shows the
  last fold's T for every fold (the calibration itself used the correct T);
  per-fold T/ECE columns of those runs are unreliable. The accuracy gain is
  exact and kept as a decode rule; a full-gate claim waits for a run that
  fits masked-decode calibration inside the fold loop.
- **P1 run 18** (2026-12-07, nested masked decode + masked calibration):
  block **0.698** (fold mean 0.7255 ± 0.0928; majority 0.4554), param F1
  0.6994, control 0.3614, fetch 0.4569, in-sample 0.9984, **ECE 0.2321
  fails** -> verdict **stop**. McNemar vs run 17 V1: **4 vs 78, p < 0.0001
  -> significantly worse** (the leakage is removed); vs run 17 V0: 27 vs 19,
  **p=0.3020 -> no significant grammar gain**. Masked temperature = 1.0 in
  every fold: the masked confidence is miscalibrated beyond what a single
  temperature can fix. The decode rule reverts to plain argmax; the
  calibration line stops.
- **P1 run 19** (2026-12-07, dataset v6 boundary masks): block **0.7272**
  overall (fold mean 0.7568 ± 0.1071; majority 0.4256), param F1 0.7145,
  control 0.3211, fetch 0.5203, **ECE 0.0587 passes** -> all gates,
  `watch`. Paired McNemar on the **606 shared ids** vs 16a: 0.6898 ->
  0.6832, 15 vs 11 discordant, **p=0.5572 -> no significant difference**;
  the 160 new boundary examples score 0.8938 (easier). Per the pre-declared
  reading the **data line stops**: the 71-pack corpus is at its ceiling
  from this source.
- **P1 run 20** (2026-12-07, whole-pack assembly walk): 73 held-out packs
  walked with the unit's OWN choices (376 stages). **exact sequence 0.5616**
  (41/73), walk stage accuracy 0.7685, **independence estimate 0.1458**,
  packs fully valid 1.0, retries 1, escalations 0, guard 0. Per-fold exact:
  0.7273 / 0.6667 / 0.5385 / 0.4615 / 0.4444. Gates pass (measurement
  floors), `watch`. The walk is ~4x the independence estimate: errors are
  correlated, so per-stage^n understates assembly quality. Failures
  concentrate on long packs (8-19 stages) and rare fetch kinds, drifting
  into repeated run/emit stages after an early mistake. The lever is stage
  accuracy on rare blocks and a repair loop, not compounding per se.
- **P1 run 21** (2026-12-07, beam search over the walk): same unit and
  folds as run 20; greedy, beam3 and beam5 walked each held-out pack on
  the same fold models. **Exact sequence rate identical for all three:
  0.5616** -- paired 41 both / 32 neither / **0 beam-only / 0 greedy-only,
  McNemar p=1.0**. Stage accuracy 0.7657 greedy vs 0.763 beam5; all packs
  valid, guard 0, retries 1 vs 617. Per the pre-declared reading the block
  head's sequence score cannot tell the right prefix from the wrong one:
  **search is not the lever**; the next experiment is training robustness
  to the unit's own prefixes (self-prefix augmentation). No promotion.
- **P1 run 22** (2026-12-09, self-prefix augmentation): wrong-prefix states
  from the unit's own train-pack walk added to training, heads retrained on
  the union. block **0.6914** (16a 0.6898), F1 0.6999, fetch 0.4569,
  control 0.3746, **ECE 0.0511** -> all gates, `watch`. **Primary paired
  McNemar on 606 ids: 10 vs 11, p=1.0 -> no significant difference.**
  Secondary walk exact 0.5479 vs 0.5616 (1 lost, 0 gained, p=1.0). Cause
  visible in `augmentation.json`: the pass-1 unit is near-perfect on its own
  training packs (in-sample 0.998), so only **9 augmented examples** were
  produced (fold 0: 8, fold 4: 1, folds 1-3: 0) -- the intervention was
  nearly empty, so this run does not cleanly test the robustness
  hypothesis. Per the letter of the prereg the robustness line stops; a
  properly-powered version would need perturbed or held-out prefixes, as a
  NEW pre-registered experiment.
- **P1 run 23** (2026-12-09, powered perturbed-prefix augmentation): 723
  corrupted-prefix examples across folds (each prefix position replaced
  p=0.5). block **0.6749** (16a 0.6898), F1 0.7079, fetch 0.4310, control
  0.3597, **ECE 0.0795** -> all gates, `watch`. **Primary paired McNemar
  on 606 ids: 39 vs 30, p=0.3356 -> no significant difference.** Secondary
  walk exact **0.5753** vs 0.5616 (3 lost, 4 gained, p=1.0) -> no
  significant difference. The intervention was substantial this time, so
  the hypothesis is tested: robustness to corrupted prefixes does not
  significantly help. Per the pre-declared reading the **robustness line
  stops for good**; remaining plan items are a second DevJev unit or
  packaging the Colab sweep.
- **P1 run 24, SECOND UNIT `devjev-candidate-score`** (2026-12-10,
  prefix-candidate-ranking): binary scorer over requirement + prefix +
  candidate block, 1 pos : 2 neg pairs, same folds. 376 held-out
  positions: **AUC 0.904** (CI95 0.883-0.924), but **top-1 0.5665 vs the
  choice head's 0.6995 on the same positions** (72 chooser-only vs 22
  scorer-only, McNemar p=0.0 -> significantly WORSE), repair top-1 0.1947
  / top-3 0.5487 on the 113 chooser-error positions, ECE 0.0828,
  **shuffled-control AUC 0.5689 FAILS the 0.55 bound** -> gates fail,
  verdict **stop**. The scorer ranks the gold block well in expectation but
  is not a better decision-maker, and part of the AUC is block-frequency
  prior (control > 0.5). No capability claim; registered with measured
  numbers in `devjev-units.yml`.
- **P1 run 25** (2026-12-10, data-scaling: rare-block synthetic gold): ~740
  verified synthetic masked examples across folds (3 rarest blocks per
  fold, real pack context, catalog-range param retry). block **0.6155**
  (16a 0.6898), F1 0.6972, fetch 0.4138, control 0.3680, ECE 0.0437 ->
  gates pass, `watch`. **Primary paired McNemar on 606 ids: 56 vs 11,
  p=0.0000 -> SIGNIFICANTLY WORSE.** The rare-block targets were
  over-predicted and the targeted blocks did not improve (fetch-embeds
  0.556 -> 0.333; fetch-final stays 0); walk unchanged 0.5616. Per the
  pre-declared reading: **revert; rare-block over-sampling hurts.** The
  data-scaling line's first move is a negative; next candidates are silver
  workflow-YAML data or requirement paraphrases.
- **P1 run 26** (2026-12-10, data-scaling: requirement paraphrases): every
  fold-train example rewritten into 3 fact-preserving surface variants
  (900-1206 extra rows per fold; held-out text untouched). block **0.6848**
  (16a 0.6898), F1 0.6977, fetch 0.4483, control 0.3597, ECE 0.0821 ->
  gates pass, `watch`. **Primary paired McNemar on 606 ids: 16 vs 13,
  p=0.7111 -> NO significant difference.** Walk 0.5753 vs 0.5616 (0 vs 1
  discordant, p=1.0). Per the pre-declared reading: phrasing does not
  transfer; the text side is not the bottleneck. Next move is the encoder
  (frozen pretrained embeddings) or stopping the line.
- **P1 run 27** (2026-12-13, feature-space: frozen MiniLM encoder): hashed
  bag-of-words replaced by `all-MiniLM-L6-v2` embeddings (384-d, CPU, no
  grad; snapshot + weight hash in `p1v27/encoder.json`). block **0.5726**
  (16a 0.6898), F1 0.6975, fetch 0.1552, control 0.4472, ECE 0.0776 ->
  gates pass, `watch`. **Primary paired McNemar on 606 ids: 108 vs 37,
  p=0.0000 -> SIGNIFICANTLY WORSE.** The general English encoder does not
  capture YAML/tool vocabulary better than the hashed bag; fetch family
  collapses 0.457 -> 0.155. Per the pre-declared reading: **revert; hashed
  features stay the baseline.** The encoder line stops at this model.
- **Pipeline-next-step v0** (2026-12-14, NEW task, not comparable to 16a):
  given a CI job's requirement facts and the steps assembled so far, choose
  the next step block (prefix-only). Silver corpus: 690 examples / 110
  workflow files / 83 repos from permissively licensed GitHub Actions YAML
  plus our own workflows (provenance per row, repo-level splits, derived
  examples only). OOF accuracy **0.3768** (majority 0.2931, shuffled control
  0.2072, chance 0.0588), per-fold 0.31-0.42 -> the pre-registered accuracy
  gate (>= 0.50) FAILS, verdict `stop`. Signal above majority is real but the
  unit is weak; per pre-registration no retune. Next candidate: job-level
  `needs`-graph prediction as a new pre-registration.
- **Needs-graph v0** (2026-12-14, NEW task): given two jobs' profiles from one
  workflow, does A depend on B. 268 pairs (73 edges, 18 repos with real
  edges; negatives capped at 3 per positive, provenance per row,
  repo-split). Pooled OOF **AUC 0.6335** (control 0.5756), accuracy 0.6082
  vs majority 0.7276 -> the pre-registered AUC gate (>= 0.70) FAILS, verdict
  `stop`. Per the pre-declared reading this is the weak band: the pipeline
  task family stops here unless a clearly different target reopens it.
  **Correction (2026-12-14):** the AUC was computed with naive tie ranks;
  with average ranks the pooled AUC is 0.6403 (control 0.5545), still below
  the 0.70 gate -- verdict unchanged, no artifact edited
  (`needs-v1/auc-tie-correction.json`).
- **Designer-consistency v0** (2026-12-14, new unit
  `devjev-requirement-validate`): per pack, two candidate requirement lines
  (the real one and one with exactly one mutated fact, 4 mutations per
  pack), choose A or B -- balanced by construction. 292 examples / 73
  packs, pack-split. Accuracy **0.5719** (chance 0.5000; control 0.5000),
  per-fold 0.50-0.69 -> the pre-registered accuracy gate (>= 0.60) FAILS,
  verdict `stop`. Weak band: only a different formulation reopens it.
- **P1 run 29** (2026-12-14, designer-doc text augmentation): one designer
  paragraph variant per fold-train example, evaluated on real held-out
  text. block **0.6782** (16a 0.6898), F1 0.6961, fetch 0.4138, control
  0.3696, ECE 0.0780 -> gates pass, `watch`. **Primary paired McNemar on
  606 ids: 19 vs 12, p=0.2810 -> NO significant difference**; walk 0.5479
  vs 0.5616 (p=1.0). Per the pre-declared reading: the text line is
  definitively closed; the designer corpus stays an artifact only.
- **Param-fill v0** (2026-12-14, new unit `devjev-param-fill`): gold block
  given, one head per key, same folds. Macro exact match **0.6944** (16a's
  joint params 0.6994), control 0.4645 -> the pre-registered gate (>= 0.75)
  FAILS, verdict `stop`. Per key: timeout_s 0.3944 (16a 0.3993), disk_gb
  0.4125 (0.4158), gpu 0.7426 (0.7624), ram 0.8003 (0.7772), venv 0.8531
  (0.8812), egress 0.9637 (0.9604). Knowing the gold block does NOT improve
  parameters: the errors are intrinsic to the text, not caused by block
  mistakes.
  **Correction (2026-12-07, run 18):** the grammar was built from the dataset
  train split, which overlaps most CV test folds, so part of this gain was
  leakage. With the grammar built per fold from training packs only
  (run 18), block choice is 0.698 -- not significantly different from plain
  argmax (McNemar p=0.30). The honest grammar gain is not proven.
- **Block catalog v0** built (`p1/block-catalog.v0.json`, 24 skeleton blocks
  derived from the real corpus). All 24 render+verify with catalog defaults:
  schema 1.0, contract 1.0, guard 0, static 0, replay identical 24/24. These
  are catalog-default renders, **NOT** model-predicted artifacts; templates are
  non-executing skeletons, not the packs' real commands.
- **T1/T2/T3** not built; T3 separate pre-registered research.
- P1 spec floors in `devjev.spec.yml` are **placeholder floors to pre-register
  before training**, not measured results.
- Wiki-education update **prepared**; publish is card-gated (see LEARNING.md).

No secrets. No authority keys. No adoption. No spend.
