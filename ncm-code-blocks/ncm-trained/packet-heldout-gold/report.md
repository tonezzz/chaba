# Composition lane on unseen gold records

cells compared: 78/108 across 9 roles

| rep | n | lane | local glue | frontier glue | adv local | adv frontier |
| --- | --- | --- | --- | --- | --- | --- |
| 42 | 26 | 0.5385 | 0.1538 | 0.2692 | +0.3847 | +0.2693 |
| 7 | 26 | 0.5385 | 0.1538 | 0.3077 | +0.3847 | +0.2308 |
| 13 | 26 | 0.5385 | 0.1538 | 0.3077 | +0.3847 | +0.2308 |

- median advantage vs local 0.3847 (floor 0.10)
- median advantage vs frontier 0.2308 (floor 0.10)
- heldout lane rate 0.5385 (floor 0.50); frontier 0.2949 (floor 0.30)
- control reproduction True; coverage 0.9907; guard 0
- replay ok=True (0 mismatches, 0 provider calls)
- gates {'control_reproduction': True, 'primary_advantage_vs_both': True, 'secondary_lane_not_collapsed': True, 'frontier_non_degeneracy': False, 'guardrail': True, 'coverage': True, 'replay': True, 'spend': True}
- decision: gate failure; see results.json; no promotion claim

