# Normalized rescore of both glue arms

| rep | lane | local glue | frontier glue | adv vs frontier |
| --- | --- | --- | --- | --- |
| 42 | 0.6389 | 0.2222 | 0.1389 | +0.5000 |
| 7 | 0.6389 | 0.2222 | 0.1389 | +0.5000 |
| 13 | 0.6389 | 0.2222 | 0.1389 | +0.5000 |

- median advantage vs frontier 0.5 (floor 0.10)
- frontier pass rate 0.1389 (floor 0.30)
- contract rates {'local': 1.0, 'frontier': 1.0}; coverage 0.9907; guard 0
- replay ok=True (0 mismatches, 0 calls)
- lane neutrality True; old results unchanged True
- gates {'primary_advantage': True, 'secondary_contract': True, 'tertiary_non_degenerate': False, 'guardrail': True, 'coverage': True, 'replay': True, 'lane_neutrality': True, 'immutability': True, 'spend': True}
- decision: inconclusive again: normalized verifier still yields a degenerate frontier baseline

Run 2026-11-30 from already-recorded outputs only: 0 provider calls, $0 spend,
no key. The normalizer flattened `needs` for both LLM arms; the lane rate did
not move (0.6389 per rep), earlier result files stayed byte-identical, and a
second rescore matched exactly.

## Corrected diagnostic (description only; not a gate)

Flattening worked: all 108 frontier cells now emit both `need:` and `produce:`
tokens, so the 25 object-shaped `needs` cells are no longer excluded by compat.
The pass rate still did not move — the only remaining failure is token F1:

| frontier cell shape | pass | fail on F1 < 0.50 |
| --- | --- | --- |
| string `needs` (83 cells) | 15 | 68 |
| dict `needs` (25 cells) | 0 | 25 |

Mean normalized F1 is 0.3993. The frontier model produces structurally valid,
contract-complete skeletons whose artifact-kind token sets differ from the
corpus gold sets. No further scorer change is made here; that would require a
new pre-registration applied to both arms.

An earlier diagnostic in this session mislabeled every cell as missing
`need:`/`produce:` tokens because it searched a token list for the bare
prefixes. That was a diagnostic bug, not a result; the corrected counts above
replace it. Gate outcomes and `results.json` were computed independently of
that diagnostic and are unchanged.

## New confound identified for the next experiment

The lane arm is a supervised role-conditioned model trained on augmented
variants of the same corpus that supplies its gold token sets, while both LLM
arms are zero-shot. Of the 36 task cells, 30 use a gold record whose role's
first record was in the lane model's training split (13 of 15 distinct roles).
So the lane's measured advantage may be partly in-sample. This does not change
any gate in this packet; it is the rationale for a separately pre-registered
role-held-out experiment.

