# Dispatch outcome — settrade-api-productize-recon-depth-moni-1a8efd

Card: settrade-api-productize-recon-depth-moni-1a8efd (SYS-3715)
Date: 2026-12-30 · Host: con01 (worktree) · Bridge host: tony-dell
Commit: `485a85a7a6c` on `dispatch/20261230-102412-recon-landed-docs-reports-sett`

## What was done

Productized the SETtrade recon (docs/reports/settrade-api-recon-2026-12-30.md,
PR #522 — read from PR head, not yet on master) into reusable repo artifacts,
all verified live against the real API through the AI Hub bridge.

**Deliverables (committed):**

- `scripts/lib/settrade_api.py` — client lib wrapping every recon-verified
  endpoint (snapshot/snapshot_compact, market_summary, intraday_chart(s),
  historical_chart, historical_by_date, volume_by_price(-details),
  static_data, quote, instrument_list(_page), ranking(_types),
  fis/dgw turnover lists, client_account_info, account_summary,
  portfolios, orders, order_deals). Transport auto-detects: direct
  commands.json+status on tony-dell, `aihub-cmd.py cmd eval_js` over ssh
  elsewhere. Handles the bridge's 200KB eval cap (instrument_list
  paginates in-page) and auto-retries once with a forced tab reload on
  the wedged-renderer error (see incident).
- `scripts/ops/settrade-depth-monitor.py` — follow-up 1. Long-running
  oneshot: ~90s snapshot polls for the 11-symbol watchlist across
  09:30–16:50 ICT, appends compact bid/offer+size lines to
  `~/set-eval/depth/YYYY-MM-DD/depth.jsonl` for queue-drain timing.
  Verified: --once live poll + 3-min loop run produced lines ~107s apart.
- `scripts/ops/settrade-intraday-accumulate.py` — follow-up 2. One
  post-close eval fetches intraday-chart for all 11 symbols (~135 3-min
  bars each, whole session incl. 09:15 pre-market skeleton) and writes
  idempotent `~/set-eval/intraday/YYYY-MM-DD/<SYM>.json`. Verified live:
  11/11 symbols, 135 bars each. Untraded slots are DATATYPE_NONE/v=0 —
  documented; consumers filter on `dt==DATATYPE_NORMAL`.
- `docs/ssot/infrastructure/ssot.jobs.yml` + rendered
  `systemd/generated/tony_dell/settrade-{depth-monitor,intraday-accumulate}.{service,timer}`
  — depth monitor Mon..Fri 09:15 (timeout 8h), accumulator Mon..Fri 16:40
  (timeout 30m), both `condition_path`-guarded until repo-sync lands the
  scripts. Install happens via ansible jobs-units-converge post-merge —
  NOT installed by this dispatch (no deploy).
- `scripts/ops/aihub-cmd.py` — `cmd` passthrough gained `--reload`.
- `docs/ssot/jobs/trading/2026-12-30-settrade-api-productize.yml` — trail.

**Recon corrections found while productizing:** ranking endpoint fixed
(follow-up 5); `historical-by-date` requires `?isExtended=` (bare path
400s); snapshot `summary` has no `previousClose` field; instrument-list
is ~820KB (needs in-page pagination).

## Live incident handled (worth flagging)

~10:36–10:54 ICT the wma1.settrade.com tab wedged: ALL eval_js failed
"Cannot access contents of the page. Extension manifest must request
permission to access the respective host." — a chrome.scripting failure
on a stuck renderer, not a permission loss. It broke production
`settrade-aihub-portfolio` (10:35 run failed all 3 attempts), the other
session's `banpu-m` monitor, and my probes. Enqueueing eval_js with
`reload:true` recovered the tab at 10:54; every lane healthy since.
`settrade_api.eval_js` now auto-retries once with reload; follow-up card
SYS-3737 filed for the non-lib consumers (portfolio script, deployed
flow-capture, ad-hoc monitors).

## spec_coverage

    spec_coverage:
      - item: "(1) DEPTH MONITOR poll marketdata/v14 snapshot 60-120s in-session for watchlist -> bid/offer+size jsonl"
        status: done
        note: "scripts/ops/settrade-depth-monitor.py verified live (~107s effective cadence, spec band 60-120s); jsonl schema documented; timer declared+rendered, installs via ansible converge post-merge"
      - item: "(2) INTRADAY ACCUMULATOR poll intraday-chart near close + persist -> builds history beyond ~28d 5m panel"
        status: done
        note: "scripts/ops/settrade-intraday-accumulate.py verified live (11 syms x 135 bars, one eval); per-day JSON idempotent; 16:40 ICT timer declared — post-close availability to be confirmed by first scheduled run"
      - item: "(3) CLIENT LIB wrap verified endpoints into scripts/lib/settrade_api.py"
        status: done
        note: "all recon-verified endpoints wrapped; market_summary/intraday_charts/ranking verified live through the lib from con01 via ssh transport"
      - item: "(4) WS DEPTH full 10-level book via bidsOffers page — only if monitor proves valuable"
        status: not-done
        note: "spec-gated: monitor just shipped, needs sessions of data before WS depth is justified; deferred deliberately"
      - item: "(5) FIX ranking endpoint groupType enum from c6.js call sites"
        status: done
        note: "chunk-6 mined in-page: GroupType=equity|futures|options, RankingType=literal display strings; ranking() verified live 200"

## How to verify

- `python3 scripts/render-jobs.py --check` → OK (600 jobs).
- On tony-dell post-merge+repo-sync+converge:
  `systemctl --user list-timers | grep settrade` shows both timers;
  `python3 scripts/ops/settrade-depth-monitor.py --once` writes a line to
  `~/set-eval/depth/<date>/depth.jsonl`;
  `python3 scripts/ops/settrade-intraday-accumulate.py` writes
  `~/set-eval/intraday/<date>/<SYM>.json`.
- From any host: `python3 -c "import sys; sys.path.insert(0,'scripts');
  from lib import settrade_api as st; print(st.ranking_types())"`.

## Notes for the sweep

- Sibling card `settrade-api-productize-the-recon-depth-670dab` (SYS-3714)
  is a duplicate spec still queued — commented recommending close-as-covered.
- Units are declared but intentionally NOT installed (dispatch no-deploy);
  `condition_path` keeps them inert until the scripts reach the served
  checkout, so jobs-render-drift should not flag them prematurely —
  converge closes the gap post-merge.
- PR #522 (recon report + flow-capture) still unmerged; this work builds
  on its head — merge order doesn't matter (no file overlap).

lessons:
  - aihub eval_js "Cannot access contents of the page. Extension manifest must request permission" on a correctly-permissioned tab = wedged renderer, not permissions — enqueue with reload:true (chrome.tabs.reload+waitForComplete) to recover; settrade_api.eval_js now does this automatically.
  - ai-hub bridge eval results cap at 200KB serialized — instrument-list/equity (~820KB) MUST be sliced in-page; design evals to return compact projections, not raw payloads.
  - intraday-chart returns the FULL session template every call (09:15→17:01, DATATYPE_NONE/v=0 for untraded slots) — one post-close fetch per day is enough to build intraday history; no need to poll intrally for accumulation.
  - historical-by-date 400s without ?isExtended= — the param is required even when false/empty.
  - snapshot summary has no previousClose — don't assume field names from the SPA; probe Object.keys once before writing projections.
