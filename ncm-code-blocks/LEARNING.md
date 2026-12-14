# NCM code-block exploration — learning pointer

Canonical learning: `/home/tony/CascadeProjects/chaba/docs/kb/ncm-code-blocks-learnings.md`
Education page: `Education:NCM-code-block-composer-exploration`
Cross-repo pointer: `/home/tony/CascadeProjects/ada-ocb/docs/kb/ncm-code-block-composer-pointer.md`
Board: OPS-1325 / `ncm-code-blocks-detail-composer` (parked for later review)

DevJev concept + concrete slice (2026-12-01; user-accepted T0; NOT a trained unit):
`ncm-code-blocks/devjev-concept.md` + `ncm-code-blocks/devjev/` (spec v0 + schemas + deterministic renderer + verifier + 27/27 selftest).
DevJev = JevTeam-fed sub-nest; T0; P1 `code-block-assemble` (not started). Wiki-education update prepared (honest; card-gated publish not executed).
See chaba `docs/ssot/jobs/education/2026-12-01-devjev-concept-slice.yml`.
DevJev P1 (2026-12-05): prereg v2 + run 2 (assemble loop, catalog-aligned params) + run 3 (grouped 5-fold CV) + run 4 (label smoothing) under `ncm-code-blocks/devjev/`. Out-of-fold n=73: block choice 0.5342 (run 3) / 0.5479 (run 4), fold std ~0.115; param F1 0.7945; schema/contract 1.0; guard 0; replay 0; ECE 0.2592 (run 3) / 0.2950 (run 4) / 0.2345 (run 5, task-masking augmentation) FAILS -> verdict stop on all. Neither label smoothing nor augmentation fixes calibration; block choice stays ~0.55 with 73 examples.
Dataset v3 (2026-12-05, stage-level: 376 next-stage examples from the same packs, 13 blocks) lifted block choice to 0.5984 (fold mean 0.6139 +- 0.0657 vs majority 0.4229) but ECE stayed 0.1444 (fail) and the shuffled control (0.3218) failed its uniform-chance gate though it passes against the majority baseline -- lesson: controls on imbalanced classes must be anchored to the majority rate, not uniform chance. Verdict stop; no promotion.
ECE measurement bug (found 2026-12-05 by cross-checking with torchmetrics 1.9.0): `p1_train.ece` takes max(axis=1); runs passed [conf, 1-conf], so conf<0.5 was measured as 1-conf and all earlier calibration readings (0.14-0.30) were wrong. On the true top-1 confidence (identical to torchmetrics BinaryCalibrationError on every saved run) runs 3-7 are 0.31-0.39, while the isotonic unit is calibrated: run 8 = 0.0527, run 9 = 0.0723 (gate <= 0.10, all gates pass, verdict watch, no promotion). Lesson: cross-check a hand-rolled metric against a standard implementation BEFORE gating on it.
LightGBM as the block head (2026-12-06, run 10) did not beat the tiny MLP: 0.5990 vs 0.6040, McNemar p=0.8546, ECE 0.1043 (barely fails) -- so the block head is not the bottleneck, the features/labels are. But the two heads disagree on ~119 of 606 examples with the same accuracy, so a two-head ensemble is a promising next lever.
Conformal exploration (2026-12-06, run 11, mapie 1.6.0, 90% lac sets conformalized on inner-val): coverage 0.8812 (CI 0.8527-0.9059) but mean set 3.995 of 13 and escalation 0.8416 -- coverage is roughly valid yet the sets are too large to be a useful escalation trigger. Lesson: conformal escalation only pays off after the underlying probabilities improve; at ~0.60 accuracy the 90% set covers half the label space.
Ensemble (2026-12-06, run 12): averaging MLP and LightGBM block probabilities gave 0.6271 vs 0.6040 (+2.3 pts, fold mean 0.6522) with all gates passing (ECE 0.0884), but McNemar vs run 9 is p=0.0759 -- suggestive, not significant. Lesson: decorrelated errors are a real signal, but 606 examples cannot certify the gain yet; improve the data/encoder before adding more heads.
SSL encoder (2026-12-06, run 13): a 256-d denoising autoencoder over the hashed text reconstructed it almost perfectly (MSE 0.00017) yet dropped downstream block choice to 0.5149 (vs 0.6040, McNemar p<0.0001) and in-sample accuracy to 0.76. Lesson: near-perfect reconstruction does not imply a useful representation -- an unsupervised bottleneck can discard exactly the task-relevant detail, so an SSL encoder must be validated downstream, never by its reconstruction loss.
Structural context (2026-12-06, run 14): adding pack stage totals and prefix family counts to the task text lifted block choice from 0.6040 to 0.6848 (McNemar p<0.0001) and fetch-family accuracy from 0.30 to 0.45 -- the fetch/emit confusion was an information gap, not a capacity limit. ECE 0.1020 still fails by 0.002, and in-sample 0.9989 vs OOF 0.6848 shows a large gap: next levers are calibration and regularization/data, not more features. Dataset v4 (2026-12-05, masked-stage examples + count params, 606 examples) gave block 0.6073 (fold mean 0.6337 +- 0.0871, majority 0.4554), control 0.4010 (passes a majority-anchored gate), but ECE 0.2349 -- calibration is unstable across data sizes (0.14-0.26) and remains the blocker; no promotion.
Calibration vs regularization (2026-12-06, run 15): temperature scaling fit on inner-val brought aggregate ECE under the gate (0.0839 vs 0.1020) with block choice unchanged (0.6865 vs 0.6848; McNemar p=0.81) -- yet per-fold ECE still spans 0.07-0.33, so an aggregate calibration pass does not mean per-fold calibration. Stronger regularization (dropout 0.5, WD 1e-2) barely moved in-sample accuracy (0.9989 -> 0.9956): the overfit is not mainly a dropout/weight-decay problem at this capacity. Ablation pending before attributing either change. Process lesson: a run script derived from the previous run must assert its output path, not just its model/data edits -- run 15 overwrote run 14's artifacts because the path edit was missing from an otherwise asserted patch.
Ablation (2026-12-06, run 16): temperature-only reproduced the ECE pass (0.0718) with predictions identical to run 14 (McNemar p=1.0), while regularization-only left ECE failing (0.1226) and accuracy unchanged (p=0.48). Lesson: attribute combined fixes with an ablation before keeping any of them -- the calibration gain came entirely from temperature scaling, and dropout 0.5 / WD 1e-2 bought nothing at this data size. The simplified recipe is run 14 + temperature.
Grammar decode (2026-12-06, run 17): masking the block head to the stage grammar observed in train packs lifted block choice from 0.6848 to 0.8201 (McNemar 89 vs 7, p~0) and fetch-family accuracy from 0.45 to 0.55 -- the biggest single P1 gain, and it needed no retraining, only a structural prior at decode. Bigram-only masking gives 0.7079. Caveat: masked renormalization leaves the confidence miscalibrated (ECE ~0.096, borderline), so the gate is not certified. Process lesson: a per-fold report field must be captured inside the fold loop -- a post-loop variable silently gave every fold the last fold's temperature.
Leakage check (2026-12-07, run 18): run 17's grammar decode looked like +13 points, but the grammar was built from the dataset train split while the CV folds mix that split, so test packs' own gold stages fed the mask. Rebuilt per fold from training packs only, the gain collapses to 0.698 vs 0.6848 plain argmax (McNemar p=0.30, not significant), and masked calibration picks T=1.0 with ECE 0.2321. Lesson: every label-derived prior (mask, feature, grammar) must be rebuilt inside the fold, and fold/split independence must be checked before believing a structural gain.
Data expansion v6 (2026-12-07, run 19): adding boundary masked examples raised the headline accuracy to 0.7272, but only because the new examples are easier (0.89): on the 606 shared ids the paired comparison is flat (0.6832 vs 0.6898, McNemar p=0.56). Lesson: compare on shared ids -- a larger, easier dataset can look like progress while the model has not changed.
Whole-pack walk (2026-12-07, run 20): assembling 73 packs with the unit's own choices gives 56.2% exact sequences and 76.9% walk-stage accuracy against 14.6% expected under independence -- errors are correlated, so per-stage^N badly understates real assembly quality. Every walked pack rendered valid (guard 0, 1 retry). Failures concentrate in long packs and rare fetch kinds. Lesson: measure whole-pack success directly; the compounding worry is real only for long packs.
Beam search over the walk (2026-12-07, run 21): keeping alternatives alive and choosing the whole sequence by cumulative log-prob changes nothing -- beam3 and beam5 reproduce greedy's exact set (41 both, 32 neither, 0 either way, McNemar p=1.0) despite 617 verify retries. Lesson: when beam agrees with greedy on every pack, the search is not the bottleneck; the model's score ranks the greedy sequence best even when wrong, so the lever is making the model robust to its own prefixes (training), not a wider beam.
Self-prefix augmentation (2026-12-09, run 22): walking the unit's own TRAINING packs to harvest wrong-prefix states produces almost nothing (9 examples) because an overfit unit barely errs in-sample (0.998) -- the augmentation set must come from states the unit actually gets wrong, i.e. held-out-like prefixes or synthetic perturbations, not its own training walk. Result was a no-op (0.6914 vs 0.6898, McNemar p=1.0; walk 0.5479 vs 0.5616), which says nothing about whether robustness would help.
Perturbed-prefix augmentation (2026-12-09, run 23): with the augmentation actually populated (723 corrupted-prefix examples), retraining gives no significant change (0.6749 vs 0.6898, McNemar p=0.34; walk 0.5753 vs 0.5616, p=1.0). Lesson: making the unit robust to corrupted prefixes is not where the remaining errors are won -- the walk failures are choice errors the model makes confidently, not brittleness to prefix corruption.
Candidate scorer, second unit (2026-12-10, run 24): a dedicated binary scorer reaches AUC 0.904 ranking the gold next block, yet its top-1 (0.5665) is significantly WORSE than the existing choice head (0.6995) and it repairs only 19% of the chooser's errors (top-3 55%). Its shuffled-label control AUC is 0.5689, not 0.5, so part of the ranking is block-frequency prior. Lesson: high AUC does not mean a better decision -- always read a ranking score against (a) the existing decider's top-1 and (b) a shuffled-label control AUC, and judge a repair signal on the actual error states, not on average ranking.
Synthetic rare-block gold (2026-12-10, run 25): mutating training sequences to the rarest blocks with real requirement text made the held-out result significantly WORSE (0.6155 vs 0.6898, McNemar 56 vs 11, p~0) and did not help the targeted blocks at all. Lesson: oversampling a rare class with synthetic context teaches the model to over-predict that class; rarity in the corpus is a symptom, not the cause -- attack it with real/silver data or better features, and always keep the paired held-out test as the arbiter.
Requirement paraphrases (2026-12-10, run 26): tripling the training set with 3 fact-preserving rewrites of each requirement sentence changed nothing (0.6848 vs 0.6898, McNemar 16 vs 13, p=0.71). Lesson: with hashed bag-of-words features, surface phrasing is not the bottleneck -- the unit already generalizes across the wording it has. Stop spending on text augmentation; the ceiling is in the feature space or the task itself.
Frozen pretrained encoder (2026-12-13, run 27): swapping the hashed bag for all-MiniLM-L6-v2 made block choice significantly worse (0.5726 vs 0.6898, McNemar 108 vs 37, p~0; fetch family 0.457 -> 0.155). Lesson: a general English sentence encoder is not a free upgrade on a domain-specific vocabulary (block ids, need keys, YAML words) with only 606 examples -- the hashed bag was already a strong baseline. Revert; the encoder line stops at this model.
Pipeline next-step, first run (2026-12-14): a new task on silver workflow YAML (690 examples, 83 repos, repo-split) reached 0.3768 vs majority 0.2931 and control 0.2072 -- learnable signal, but far below the 0.50 gate. Lesson: step-sequence next-block prediction from a prefix is only weakly learnable at this corpus size; a DAG-level target (which job runs next given needs) carries more structure per example than step order, which is mostly boilerplate (checkout -> setup -> install -> test).
Needs-graph, first run (2026-12-14): binary edge prediction over 268 job pairs reached AUC 0.6335 (control 0.5756) -- weak, below the 0.70 gate. Lesson: with ~70 positive edges spread over 18 repos, job profiles (runner, step counts, families) carry little dependency signal; needs edges are mostly conventional (test needs build), so the useful question is probably which edges violate convention, not whether an edge exists.
Designer consistency, first run (2026-12-14): picking the real requirement line out of a real/mutated pair reached 0.5719 (chance 0.5, control 0.5) -- weak, below the 0.60 gate. Lesson: single-fact numeric mismatches between a requirement and a pack sequence are only barely detectable by a bag-of-words matcher; a designer validator needs a formulation that forces structured comparison (e.g. field-by-field checking) rather than free-text bag matching.
Designer-doc text augmentation (2026-12-14, run 29): replacing each training example's terse requirement with a rich designer paragraph changed nothing (0.6782 vs 0.6898, McNemar 19 vs 12, p=0.28; walk p=1.0). Together with runs 26 and 27 this closes the text line for good: on this task, no text surface tested (paraphrase, pretrained encoder, designer prose) moves block choice -- the remaining errors are structural, not linguistic.
Param-fill unit, first run (2026-12-14): predicting parameters with the GOLD block given reached macro 0.6944 -- no better than the joint unit's 0.6994, and per key essentially identical (timeout_s 0.394 vs 0.399; disk_gb 0.413 vs 0.416). Lesson: parameter errors are not downstream of block errors; they are intrinsic to the requirement text (timeout_s and disk_gb are barely inferable from it). Fixing them needs a different input (e.g. the rendered artifact's own constraints), not a cleaner block.
Isotonic calibration on inner-val (2026-12-05, run 8, one declared change vs run 7) brought ECE to 0.1323 (best yet) and mean confidence to 0.6047 vs accuracy 0.6040, but per-fold ECE stays noisy (0.106-0.224) and still fails <= 0.10: calibration capacity was not the main limit, so the next lever is probability quality (ensemble or better encoder), not another calibrator. Also learned (corrected 2026-12-05 by diffing run 8 vs run 9 predictions): `train_head` calls torch.manual_seed AFTER the head is constructed, so ONLY the first head (fold 0) gets a nondeterministic init -- every later head is built after a manual_seed, so folds 1-4 are bitwise reproducible across processes and fold 0 alone explains the ~0.01 accuracy differences between runs. Recorded, not retuned; a fully reproducible run needs seeding before construction. Block catalog v0 (24 skeleton blocks) renders+verifies 24/24. No capability claim, no promotion, no spend. Lesson: with 73 real packs and 24 role labels a single 6-pack test split is meaningless; grouped CV is required; parameter fill is learnable, block choice is near its data ceiling, and ECE is the hard gate.

Summary (updated 2026-11-30): composition lane positive (JevTeam choice +
role-conditioned detail + deterministic compat, +0.4167 median advantage on
36×3 with strict contract and clean replay). Our tokenizer collapse is now
understood as a *training-recipe failure*, not a refutation of NCM: the
official `hazyresearch/ncm-checkpoints` sudoku/easy tokenizer reaches 0.7917
mean codebook utilisation / 1.000 recon on the same 200 boards vs our 0.0990 /
0.805 (pack toy 0.0097 / 0.838), with a byte-identical tokenizer config. Its
generator yields 16/16 valid boards with all clues preserved. Evidence:
`official-ncm/comparison/` (report.md, results.json, analysis.md,
generator_validity.json); scripts `compare_official_util.py` and
`check_official_generator.py` under `ncm-trained/`. No adoption, paid spend,
or GPU rental. The pre-registered CPU retrain (`ncm-trained/packet-util-fix/`,
k-means init + relative dead-code restart) then PASSED both gates on genuinely
unseen boards: utilisation 0.5000 (knife-edge at the 0.50 floor) and
pad-excluded recon 1.000; official is 0.7969 on the same slice. Coarse levels
still sparse. A pre-registered confirmation on 2000 fresh boards
(`ncm-trained/packet-util-confirm/`) then reproduced 0.5260 / 1.000 vs official
0.8073 / 1.000, so the recovery is real but MISSED the >=0.55 margin gate:
NCM proper stays parked, no adoption. Deficit is coarse levels 0-4 (0.1125 vs
0.5875 official — corrected from an earlier 0.5625 arithmetic slip); fine
levels near parity. A pre-registered coarse-restart intervention
(`ncm-trained/packet-util-coarse/`, 2026-11-30) then passed both utilisation
gates (0.6250 overall, 0.2500 coarse) but **recon collapsed to 0.57016**, so
the pre-registered decision was to revert to the `ncm-v2-fixed` recipe as best
known. A final pre-registered longer-training test
(`ncm-trained/packet-util-ext/`, 2026-11-30, 500 updates, $0 CPU) then made
utilisation **worse** (0.401 vs 0.526) with recon still 1.000, so the frozen
decision **retires NCM proper**; `ncm-v2-fixed` stays best known. A fair
frontier-model baseline ran 2026-11-30
(`ncm-trained/packet-fair-baseline/`): pinned
`anthropic/claude-sonnet-4.5` under a $2.00 cap, 108 cells, ~$0.28 estimated
cost, 0 guard violations, clean replay. The lane scored 0.6389 vs 0.1389 for
the frontier arm (median advantage +0.5000), but the frontier arm missed the
pre-registered 0.30 non-degeneracy floor, so the registered outcome is
**inconclusive** — no promotion claim. A separately pre-registered normalized
rescore (`ncm-trained/packet-rescore-normalized/`, 2026-11-30, 0 calls/$0)
flattened `needs` for both arms: the frontier pass rate stayed 0.1389 and the
lane stayed 0.6389, so the outcome remains **inconclusive**; the residual
failure is token F1 (mean 0.3993), not contract shape. New confound for the
next experiment: the lane model is supervised on the same corpus that supplies
its gold tokens (30/36 task gold records come from its training split), while
the LLM arms are zero-shot — so the lane's advantage may be partly in-sample.
A pre-registered unseen-gold-record test
(`ncm-trained/packet-heldout-gold/`, 2026-11-30, 0 calls/$0) then scored all
three arms against real same-role records from the lane model's held-out split
(26 cells/rep, 9 roles). Control reproduced 0.6389/0.2222/0.1389 exactly; on
unseen gold the lane fell to 0.5385 but still beat local by +0.3847 and
frontier by +0.2308. The frontier arm rose to 0.2949, just under the registered
0.30 floor, so the only failed gate blocks a win claim: the in-sample confound
is real but partial, and the advantage is bounded, not refuted. OPS-1325 stays
in `lab` until 2026-12-25 with NCM proper retired and the composition lane
bounded; no adoption or promotion claim follows from any of these packets.

Board-ready consolidation: `ncm-trained/packet-review-20261225/` (`review.md`,
`evidence.json`), prepared 2026-11-30 for the 2026-12-25 review. It records the
retired NCM hypothesis, the bounded lane, $0.2837 total paid spend, zero guard
violations and the board asks; preparing it used no new runs.

This file is a pointer; the canonical note and the packets under `ncm-trained/`
are the evidence trail. Refresh by reading those, not by copying state here.
