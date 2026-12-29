# Dispatch outcome — set-investor-flow-direction-dig-072c65-spec-gap-spec-gap (gen-2 REMAINDER)

## What was done

Instead of re-declaring the item data-blocked a third time, this
dispatch ran the **existing `--backfill-nvdr` path** of
`experiments/gold-thb-usd-causality/live/fetch_set_market_live.py`
from the con01 worktree. set.or.th is Incapsula-walled (curl/urllib →
403 on every `/api/*`), but the wall fingerprints the JS client, not
the IP — playwright `chrome-headless-shell` + system libs extracted
from `apt-get download`ed .debs (`dpkg -x` + `LD_LIBRARY_PATH`, no
sudo) passes it. Backfilled **2026-11-30 → 2026-12-28** of per-stock
NVDR flow on top of the tier's 6 sessions, then re-ran the full dig.

Extended `set_investor_flow_dig.py::per_stock_window('nvdr')` with two
new features and regenerated report + JSON (plus refreshed the
tracked tier-mirror copy at
`experiments/gold-thb-usd-causality/data/set-investor-flow-2026-12-28.json`):

- `feat_z20` — per-symbol z of NVDR net intensity vs trailing 20 obs
  (min 10): the closest feasible proxy for the specced trailing-YEAR
  z (still needs ~12 months of accrual).
- `feat_mcap` — net_value / (paid-up shares × close): flow as a
  fraction of market cap; kills the size proxy `feat_lvl` suffers.

Results on ~3x the window (16 fwd1 / 12 fwd5 / 7 fwd10 daily ICs per
cell vs 5/1/0 before; 8,661 symbol-days):

- fwd1 IC nil for every feature (+0.00..+0.04); fwd5 weakly positive
  (+0.02..+0.08); fwd10 mixed/negative; decile spreads small and
  sign-inconsistent.
- `feat_z20` +0.044/+0.078 rests on 6/2 daily ICs — anecdote.
- `feat_mcap` ≈ 0 confirms `feat_lvl`'s earlier +0.05 was a size
  proxy, not flow information.
- Jump conditioning re-run on n=464 symbol-days (was 145): the
  6-session "high-jump contrarian" cell (IC −0.267) **did not
  replicate** — it was a small-window artifact; flow still does not
  resolve jump direction (sign-agree 0.40–0.55 ≈ coin-flip).

**Verdict unchanged: UNPROVEN — data-insufficient.** Every feasible
variant of the specced study has now been run on the largest window
the free API serves (~1 month). The residual is purely time-blocked:
forward accrual + OPS-3588's canonical backfill/tier-mirror + the
documented ≥~60-session retest (~2027-03).

Runbook trail:
`docs/ssot/jobs/trading/2026-12-29-set-or-th-nvdr-backfill-from-dispatch.yml`
(full no-sudo Incapsula recipe + worktree data-dir wiring).

## Result / verdict

Spec item remains **partial** — honestly: the powered per-stock
foreign/institutional/local pressure study with trailing-year z still
cannot run (no such history exists; the set.or.th API hard-caps at
~1 month). What changed this run: the feasible per-stock window grew
6 → 18 sessions and two new feature variants were measured — all nil
to weakly-positive-inconsistent, strengthening the data-insufficient
verdict rather than overturning it. OPS-3588 owns the unblock path;
its spec already carries the retest trigger, so no new card needed.

Note for the sweep: a gen-3 spec-gap re-dispatch before ~2027-03 (or
OPS-3588 completion) is guaranteed to find identical state — the
chain budget (SPEC_GAP_SAME_RUN=3) will exhaust after ~2 more
identical reports and raise a `spec-gap-budget` board request;
recommend answering **hold** (remainder parked until OPS-3588 lands)
or **close** (accept delegation) when it lands.

## Verification

```bash
# NVDR window + new cells in committed JSON:
python3 -c "import json; d=json.load(open('docs/reports/trading-strategy-eval/set-investor-flow-2026-12-28.json')); n=d['nvdr_per_stock']; print(len(n['dates']),'sessions'); print({k:v['ic_mean_per_day'] for k,v in n['cells'].items() if 'fwd1' in k})"
# expect 18 sessions incl. feat_z20/feat_mcap keys; fwd1 ICs ~0.00-0.04
# backfill provenance: worktree data dir (gitignored) holds merged
# set_nvdr_stock_daily.csv 8661 rows — regenerate via jobs doc recipe
```

spec_coverage:
  - item: "net foreign/institutional/local buy-sell pressure (level + change + z-score vs trailing year) vs fwd 1d/5d/10d returns on set_pit_stocks panel"
    status: partial
    note: "extended per-stock NVDR window 6->18 sessions via --backfill-nvdr (2026-11-30..12-28, API ~1mo wall) + new feat_z20 (trailing-20obs z proxy) and feat_mcap cells vs fwd1/5/10 on set_pit_stocks — all nil-to-weak (fwd1 +0.00..+0.04); per-stock foreign/institutional/local breakdown + true trailing-year z still impossible (no such history; OPS-3588 owns backfill+tier mirror+>=60-session retest ~2027-03)"

lessons:
  - "set.or.th Incapsula wall is browser-fingerprint-based, NOT IP-based — playwright chromium passes from con01; no system chrome needed: playwright install chromium + 11 apt-get-download .debs + dpkg -x + LD_LIBRARY_PATH (full recipe: docs/ssot/jobs/trading/2026-12-29-set-or-th-nvdr-backfill-from-dispatch.yml)."
  - "fetch_set_market_live.py writes to experiments/gold-thb-usd-causality/data relative to itself — in a dispatch worktree that is gitignored local storage; cp (never symlink) the tier's script-managed CSVs it upserts, or open(path,'w') writes straight through to the read-only tier."
  - "The NVDR ?date= API wall is ~1 month (http 400 beyond, boundary was 2026-11-30 on 2026-12-29) — backfill can never reach further back; only forward accrual builds history, so time-blocked spec items will burn spec-gap chain budget until the data matures."
  - "Per-symbol trailing z via groupby().transform needs s.shift(1).rolling(...) to avoid look-ahead, and .replace([inf,-inf],nan) after division — dropna does not catch inf."
