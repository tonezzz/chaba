# Codebook utilisation: Sudoku v2 vs pack tokenizer

Card **OPS-1325**. Same diagnostic (600 examples, 12 levels, 128-entry
codebooks) on both trained tokenizers, no spend.

| levels | Sudoku unique codes | Pack unique codes |
|---|---|---|
| 0–9 | 1 each | 1 each |
| 10 | 2 | 2 |
| 11 | 7 | 3 |

**Collapse is common to both tokenizers**, not pack-specific. The pack data is
not the culprit; the training recipe/budget is.

## Implications

- Our "real NCM" Stage 2 on Sudoku produced well-formed boards but 0 valid and
  0 solved — consistent with collapsed codes carrying almost no structure.
- The pack-token pipeline's failures (pad-inflated recon, failed Stage 2) are
  the same underlying issue, not a pack-specific defect.
- Earlier claims of "first end-to-end trained NCM evidence" must be weakened:
  both learned stages ran, but the tokenizer did not learn a useful discrete
  hierarchy. That is the open problem.

Fixing it requires a NEW pre-registered tokenizer experiment aimed at codebook
usage (e.g., training budget, commitment cost, nested-dropout settings, or an
explicit anti-collapse loss) and a pad-excluded reconstruction metric.
