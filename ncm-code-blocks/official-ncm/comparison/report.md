# Official NCM checkpoint vs our tokenizers

| tokenizer | recon acc | mean utilization | mean entropy / max |
| --- | --- | --- | --- |
| official_sudoku_easy | 1.0 | 0.7917 | 3.2719 / 4.0 |
| our_sudoku_v2 | 0.80506 | 0.099 | 0.2921 / 4.0 |
| our_pack_toy | 0.83758 | 0.0097 | 0.0621 / 4.0 |

Per-level unique codes / codebook size:

- official_sudoku_easy: ['14/16', '3/16', '12/16', '14/16', '2/16', '15/16', '15/16', '15/16', '15/16', '15/16', '16/16', '16/16']
- our_sudoku_v2: ['1/16', '1/16', '1/16', '1/16', '1/16', '1/16', '1/16', '1/16', '1/16', '1/16', '2/16', '7/16']
- our_pack_toy: ['1/128', '1/128', '1/128', '1/128', '1/128', '1/128', '1/128', '1/128', '1/128', '1/128', '2/128', '3/128']

Generator: 25,457,600 params, checkpoint loads, 4/4 smoke boards well-formed. Separate functional check (`generator_validity.json`): 16/16 valid boards, 16/16 clues preserved, 9/16 exact match to a reference solution. See `analysis.md` for why our toy collapsed.

Conclusion: if official utilization is near the paper's 62-90% while ours stays near one code per level, the failure was our tokenizer recipe, not the NCM idea.

