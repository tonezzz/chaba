# NCM code-block exploration — learning pointer

Canonical learning: `/home/tony/CascadeProjects/chaba/docs/kb/ncm-code-blocks-learnings.md`
Education page: `Education:NCM-code-block-composer-exploration`
Cross-repo pointer: `/home/tony/CascadeProjects/ada-ocb/docs/kb/ncm-code-block-composer-pointer.md`
Board: OPS-1325 / `ncm-code-blocks-detail-composer` (parked for later review)

DevJev concept + concrete slice (2026-12-01; user-accepted T0; NOT a trained unit):
`ncm-code-blocks/devjev-concept.md` + `ncm-code-blocks/devjev/` (spec v0 + schemas + deterministic renderer + verifier + 27/27 selftest).
DevJev = JevTeam-fed sub-nest; T0; P1 `code-block-assemble` (not started). Wiki-education update prepared (honest; card-gated publish not executed).
See chaba `docs/ssot/jobs/education/2026-12-01-devjev-concept-slice.yml`.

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
