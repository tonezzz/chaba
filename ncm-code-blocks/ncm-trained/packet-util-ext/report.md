# Extended fixed-recipe NCM tokenizer

| checkpoint | mean utilisation | recon acc |
| --- | --- | --- |
| extended (500 updates) | 0.401 | 1.0 |
| fixed (250 updates) | 0.526 | 1.0 |
| official | 0.8073 | 1.0 |

- gates {"config_only_updates": true, "control_250_reproduction": true, "improvement_over_250": false, "no_provider_calls_spend": true, "primary_utilisation": false, "secondary_recon": true}
- decision: retire NCM proper with existing learning; keep ncm-v2-fixed as best known tokenizer

Run 2026-11-30 on CPU only: 500 updates, no GPU, no key, no network, $0 spend.
The config differs from `ncm-v2.yaml` only in `updates: 250 -> 500`; the
250-update control re-measured 0.526 / 1.000 exactly, so the harness is
faithful.

## Interpretation (description only; gates unchanged)

Longer training made utilisation **worse**, not better: 0.401 vs 0.526 at 250
updates, while reconstruction stayed 1.000. All five coarse levels 0–4 sat at
0.0625, versus 0.0625–0.1875 in the 250-update tokenizer. The relative
dead-code restart appears to lose its effect on the coarse levels under the
longer learning-rate schedule; this is a recipe failure, not evidence against
NCM itself (the official HazyResearch tokenizer scores 0.8073 / 1.000 on the
same slice).

Per the pre-registered decision, **NCM proper is retired** with the existing
learning. `ncm-v2-fixed` (250 updates) remains the best known tokenizer, and
the composition lane remains the reusable outcome. OPS-1325 stays in `lab`
until its 2026-12-25 review date; this packet adds no adoption or spend claim.

