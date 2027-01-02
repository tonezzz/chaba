# Dispatch outcome — colab-pack-llm-scored-thb-set-news-senti-6ef514-spec-gap (OPS-3898)

**TL;DR**: All three uncovered items resolved this session. The v2
pack had already run clean on the T4 lane (2008/2008 articles, 738
days, 670s, verdict pass) — outputs pulled from Drive and validated:
same-day corr vs USD/THB returns **-0.105** (n≈790, p≈0.003, correct
sign) vs GDELT hist ~0, per-leg direction agreement **65% vs 50%**.
Beats context-only modestly but is coincident-weighted. Step-5
adoption proposal raised to Tony as board request
`llm-thb-news-sentiment-backfill-validate-c14afc` (recommend: third
construct, not live scorer).

## What changed (commit `2dd70d11840`)

| file | what |
|---|---|
| `experiments/gold-thb-usd-causality/research/usdthb_sentiment_llm_eval.py` | new eval — reuses `usdthb_sentiment_legs.py` zigzag/sent_mean/div_flag/corr math on the LLM series as a separate third construct; adds a `fresh<=5d` corr variant for the sparse corpus |
| `docs/reports/usd-thb-llm-news-sentiment-validation-2027-01-02.md` | full validation report: corr table, 22-leg table, construct independence, verdict, reproduce steps |
| `docs/ssot/jobs/lab/2027-01-02-thb-news-sentiment-llm-v2-validation.yml` | job record / decision trail |

## What was found

- **Pack run (item 3)**: `gdrive:ada-nest/packs/thb-news-sentiment-llm-v2/`
  has `done` + `out/` — metrics.json: scored=2008 failed=0 days=738
  wall_s=669.6 device=Tesla T4 model=Qwen3-8B. Article scores ternary
  {-1,0,+1} (573 bear / 1104 neutral / 331 bull). Coverage 2024: 211d,
  2025: 240d, 2026: 287d.
- **Corr (item 4)**: LLM same-day **-0.105** (ffill n=795; fresh≤5d
  -0.110 n=791), lag-1 -0.094, lag+1 -0.044, lag±2 ≈0/+0.06. GDELT
  hist same script: all lags ≈-0.02 (n=1576). ~6.5x magnitude,
  t≈-3.0, p≈0.003 — statistically real, ~1.1% variance explained.
- **Per-leg**: 22 zigzag legs since 2024-01 — LLM 13 aligned / 7 DIV /
  2 no-signal (65% on signal legs) vs GDELT 11/11 (50% noise). LLM
  sent_mean amplitude -0.47..+0.27 vs GDELT ±0.05.
- **Honest caveat**: lag asymmetry — returns predict next-day
  sentiment (-0.094) better than sentiment predicts next-day returns
  (-0.044): coincident/nowcast construct, not a predictor.
- **Independence**: corr(LLM, GDELT hist) = -0.058 on 705 shared days
  — orthogonal to the old construct.
- OPS-3896 (`validate-thb-news-sentiment-llm-v2-outpu-d54e33`)
  satisfied by this work — commented on the card.

## Step 5 — decision delegated to Tony

Board request `llm-thb-news-sentiment-backfill-validate-c14afc` on
the spec-gap card, options: adopt-as-third-construct (suggested) /
park / reject. Rationale for the suggestion: the live-scorer slot is
already owned by the gemini-2.5-flash-lite construct in
`news_sentiment_thb.csv` (OPS-2827) and this is a batch backfill
lane; the value is the 2024→present historical LLM series for
research/overlay evals. If adopted, `daily_sentiment_thb.csv` needs
copying to `experiments/gold-thb-usd-causality/data/
news_sentiment_thb_llm.csv` on the canonical host (data/ gitignored,
tier read-only — could not land from this worktree).

## How to verify

```bash
rclone lsf gdrive:ada-nest/packs/thb-news-sentiment-llm-v2/   # done + out/
cd experiments/gold-thb-usd-causality
uv run --with pandas --with numpy python \
  research/usdthb_sentiment_llm_eval.py --data <dir-with-4-csvs> --since 2024-01-01
```

## spec_coverage

```yaml
spec_coverage:
  - item: "(3) full backfill"
    status: done
    note: "v2 pack ran DONE on Drive: 2008/2008 scored, 738 days 2024-01->2026-12, 670s T4, verdict pass; outputs pulled + inspected"
  - item: "(4) validate: corr vs USD/THB returns + per-leg table vs GDELT/lexicon verdicts"
    status: done
    note: "usdthb_sentiment_llm_eval.py + docs/reports/usd-thb-llm-news-sentiment-validation-2027-01-02.md: same-day corr -0.105 (n~790, p~0.003) vs GDELT ~0; 13/20 leg agreement vs 50%; beats context-only modestly"
  - item: "(5) if it beats context-only, propose as live scorer / third construct — decision for Tony"
    status: done
    note: "Proposal made per spec: board request llm-thb-news-sentiment-backfill-validate-c14afc (suggested: third construct, not live scorer — gemini construct owns live slot per OPS-2827); adoption decision delegated to Tony"
```

## lessons

- Spec-gap remainders for Colab packs: check Drive `done`/`out/` FIRST — the lane arbiter had already run v2 ~35h after submit; the "queued" state in the prior outcome doc was stale.
- `colab_pack_submit` uploads pack.yml + inputs/ only — run_*.py must be rclone-copied separately or the pack fails at run_sh (re-confirmed).
- mn01 has no pandas in system python — `uv run --with pandas --with numpy` runs the lab research scripts fine.
- `usdthb_sentiment_legs.py` builds its return index as strings; pandas reindex coerces via DatetimeIndex, but custom freshness masking needs `pd.to_datetime(ret.index)` first.
- Before calling a sentiment construct "predictive", check lead-lag asymmetry: here |corr(ret_t→sent_{t+1})|=0.094 beat |corr(sent_{t-1}→ret_t)|=0.044 — coincident signal, honest framing matters for the Tony decision.
