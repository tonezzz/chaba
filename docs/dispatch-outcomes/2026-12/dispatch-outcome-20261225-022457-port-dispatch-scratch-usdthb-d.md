# Dispatch outcome — port usdthb_deep.py to research/

Card: lab-land-usdthb-deep-py-per-leg-driver-d-d6527a (ref OPS-2722)
Branch: dispatch/20261225-022457-port-dispatch-scratch-usdthb-d
Commit: 6e73a85dcd5 (3 files, +552)

## What changed

- `experiments/gold-thb-usd-causality/research/usdthb_deep.py` (new,
  351 lines) — port of the 2026-12-19 session scratch
  `.dispatch-scratch/usdthb_deep.py`. **Location correction:** the card
  said "tony-dell session scratch" but the usdthb_* scratch family
  lives on **tony-macbook** `~/CascadeProjects/chaba/.dispatch-scratch/`
  (same place the sibling sentiment_legs port recovered from); tony-dell
  only held the data. The scratch's hand-copied input dir
  (`.dispatch-scratch/tony-dell-data2`) no longer exists anywhere.
- Scratch blocks kept verbatim: rolling 120d OLS beta of daily THB
  returns on DXY/XAU, 2% zigzag legs x full driver deltas
  (DXY/XAU/EUR/US10y/US2y/MSCI-EM; FTSE coverage-only as in scratch),
  intraday hour-of-day clustering of big moves from thb_x_1h/15m.
- Parameterized per spec: `--data` (default experiment `data/`),
  `--legs-since`, `--thresh`; missing optional inputs skip cleanly
  (verified on a committed-files-only dir — fresh worktrees have just
  usd_thb/usd_eur/xau_usd).
- Two port additions the spec calls for: (1) BOT policy-rate gap block
  — `bot_policy_rate.csv` (OPS-2684, merged c6e1716) vs FRED EFFR
  (fallback fedfunds.csv), reproducing report §5b; (2) hourly THB~DXY
  same-bar/lead-lag corr (thb_x_1h + dxy_1h), reproducing §5c.
- `docs/reports/usd-thb-deep-legs-analysis-2026-12-19.md` (new) — the
  actual deep-legs analysis report, recovered **verbatim** from
  tony-macbook's `usd-thb-deep-legs-2026-12-19.md.local-20261219-200444`.
  The canonical filename on master holds the *different* OPS-2684
  jump-hazard report (name collision on 2026-12-19); the real report
  existed only as a .local file — one checkout-clean from loss.
  Landing note in the file documents this; `-analysis` suffix avoids
  re-colliding.
- `docs/ssot/jobs/lab/2026-12-25-usdthb-deep-legs-port.yml` — trail
  entry with verification + followups (incl. the §5b "widest in
  sample" caveat below).

## Verification

Ran on tony-dell lab venv (pandas 3.1.2) against the live data dir
(all 14 inputs present in the tier too). Every headline number
reproduces the 2026-12-19 report:

- beta thb~dxy 0.77 / 0.78 / latest **0.34**; thb~xau −0.26 / −0.18 /
  −0.08 — exact match (scratch's `'2024':'2025'` label slice actually
  spans 2024–25; kept for comparability, relabeled honestly).
- Hourly same-bar corr **0.479**, pre-2026-08-21 **0.478** / post
  **0.498**, all ±1–6h cross-correlations ≈ 0 — exact match to §5c.
- Big-move hours cluster 0–3 + 12–15 UTC (= 07–10 + 19–22 BKK); top
  prints 2026-03-23 −1.56%/−1.24%, 2025-08-01 −0.94% — match.
- Leg table: current leg 2026-08-21→12-18 THB +4.65 / DXY +7.58 /
  XAU −21.48 / EM −14.63 / beta 0.34 — matches regime-legs table.
- Policy gap: latest **3.14pp** (= EFFR 4.14 − BOT 1.00, exact §5b
  value); corrs +0.038 / +0.003 / +0.165 vs report's −0.04 / −0.02 /
  −0.11 — same ~0 verdict, sign/magnitude drift expected (real
  bot_policy_rate.csv vs hand-reconstructed series; nonstationary
  level corr).

New-data diffs vs the report are expected and documented: thb_x_1h now
runs to 2026-12-23 (big=2033 vs report's 2031) and the current leg
extends with collect.py appends.

One refinement found while verifying: with the REAL
bot_policy_rate.csv + EFFR the sample max gap is **3.33pp @
2023-03-23** (SVB-week EFFR spike) — §5b's "widest in sample at
Dec-18" was an artifact of the reconstructed BOT series. Dec-18's
3.14pp is widest of the current episode, not the full sample. Noted
in the jobs yml followups.

## How to verify

```
ssh tony-dell
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
.venv/bin/python research/usdthb_deep.py   # after merge + repo-sync
# or anywhere with the tier:
python research/usdthb_deep.py --data "$DATA_DIR/gold-thb-usd-causality/data"
```

spec_coverage:
  - item: "Port .dispatch-scratch/usdthb_deep.py into experiments/gold-thb-usd-causality/research/ alongside usdthb_sentiment_legs.py"
    status: done
    note: "usdthb_deep.py committed 6e73a85dcd5; scratch recovered from tony-macbook (card said tony-dell — corrected in outcome)"
  - item: "2% zigzag legs x full driver deltas (DXY/XAU/EUR/US10y/US2y/MSCI-EM)"
    status: done
    note: "leg table reproduces report legs; FTSE kept coverage-only per scratch"
  - item: "rolling 120d THB~DXY and THB~XAU beta"
    status: done
    note: "0.77/0.78/0.34 and -0.26/-0.18/-0.08 — exact report match"
  - item: "intraday hour-of-day clustering of big moves from thb_x_1h/15m"
    status: done
    note: "0-3 + 12-15 UTC clusters (= 07-10 + 19-22 BKK) reproduced"
  - item: "BOT policy-rate gap series (bot_policy_rate.csv from OPS-2684 once merged)"
    status: done
    note: "OPS-2684 merged c6e1716; gap block added (not in scratch) — latest 3.14pp, corr~0 verdict holds"
  - item: "parameterize paths to data/ on landing"
    status: done
    note: "--data flag, default experiment data/; missing inputs degrade cleanly (verified sparse)"
  - item: "Report: usd-thb-deep-legs-2026-12-19"
    status: done
    note: "canonical name held OPS-2684 report (collision); real deep-legs report recovered verbatim as usd-thb-deep-legs-analysis-2026-12-19.md"

lessons:
- The card spec said "tony-dell session scratch" but the usdthb_*.py scratch family lives on tony-macbook `~/CascadeProjects/chaba/.dispatch-scratch/` — verify the originating host from the sibling port's outcome doc before searching; tony-dell only held the data dir.
- The scratch's data dir (`.dispatch-scratch/tony-dell-data2`) is deleted — canonical inputs now all live in the shared data tier (`$DATA_DIR/gold-thb-usd-causality/data/`), including bot_policy_rate.csv, thb_x_1h/15m, dxy_1h.
- Report filename collision: `usd-thb-deep-legs-2026-12-19.md` on master is the OPS-2684 report; the deep-legs analysis existed only as a `.local-*` file on tony-macbook — recovered as `-analysis` variant. `.local-*` report files are the artifact-landing gap to grep for.
- pandas label slice `s['2024':'2025']` spans 2024-01→2025-12 (end label = period end) — the scratch's "2024 avg" was really 2024-25; kept + relabeled rather than silently "fixed".
- idc02 has no pandas; lab venv with pandas 3.1.2 lives only on tony-dell (`experiments/gold-thb-usd-causality/.venv`) — scp script + run there for verification.
