# Market-Outlook → Scorecard loop (card market-calls-auto-score)

Daily falsifiable market calls, auto-scored against actuals. Built
2026-12-19 on top of the 2026-12-14 signal×horizon screen
(`docs/reports/2026-12-14-signal-horizon-screen.md`).

## Pieces

- `experiments/gold-thb-usd-causality/market_outlook.py` — stdlib-only,
  three subcommands:
  - `emit [--date D] [--out F]` — writes the canonical outlook wikitext
    skeleton (`data/market_outlook_<date>.wikitext`), including the
    licensed-cell cheat sheet from `data/signal_screen_eligible.json`.
  - `score [--data DIR] [--dry-run]` — reads every
    `Education:Market-Outlook-YYYY-MM-DD` lesson via board-api
    `/lesson op=get source=wiki`, evaluates each `CALL|` line vs the
    lab data dir, rewrites the `== Scorecard ==` +
    `== Call detail (auto-scored) ==` block of
    `Education:Market-Calls-Scorecard` through the same door.
  - `refresh-eligible [--data DIR] [--repo PATH]` — rebuilds
    `docs/reports/signal-screen-eligible.json` (committed canon) +
    `data/signal_screen_eligible.json` from the screen grid CSVs.
- Jobs (ssot.jobs.yml, host tony_dell):
  - `market-calls-score` — daily 07:25 ICT, runs `score`.
  - `signal-screen-refresh` — Sun 07:10 ICT, reruns
    `research/signal_screen.py` + `signal_screen_intraday.py`, then
    `refresh-eligible` + `scripts/trading/signal-screen-commit.sh`
    (pathspec commit + git-safe-push of the eligible JSON).

## CALL| line grammar

Inside the outlook's `<pre>` machine block, one line per call:

```
CALL|<cid>|asset=<A>|horizon=<H>|screen=<S>|conf=<C>|expr=<E>|window=<W>
```

- `horizon`: `1h` | `halfday` | `1d` | `5d` — asset trading sessions
  after the outlook date. `1h`/`halfday` read the
  `data/set_intraday/<sym>_bk_1h.csv` archive (first/last bar of the
  next ICT session); `1d`/`5d` read the daily CSV close N sessions out.
- `screen`: `cell:<ASSET>:<SIGNAL>:<1d|5d|20d|60d>` only when the call
  cites a signal-screen survivor (directional language licensed) —
  otherwise `regime` (descriptive only, flagged `regime-only` in the
  scorecard notes).
- `expr`: `band:LO-HI` | `lt:N` | `lte:N` | `gt:N` | `gte:N` |
  `trend:up|dn|mixed` | `manual:<text>` (mechanical/ledger calls —
  recorded, not scored).
- `conf`: low | low-med | med | high (recorded for calibration).

## Scoring semantics

- Result per call: `hit` | `miss` | `pending` (window not reached —
  re-evaluated each run until matured) | `no-data` (missing series or
  thin intraday archive) | `manual`.
- Matured results are frozen in `data/market_calls_state.json` on
  tony_dell; the scorecard tables are re-rendered from state every run
  (idempotent). The `== Scorecard ==` summary counts only matured
  hit/miss; pending/no-data/manual are noted per outlook date.
- The `/lesson` door re-translates the Thai section on every write —
  the scorer strips the old `=== ไทย ===` tail before re-filing so it
  is regenerated, never duplicated.

## Authoring an outlook (daily, ~18:45 ICT)

1. `cd experiments/gold-thb-usd-causality && python3 market_outlook.py emit`
   → fill `data/market_outlook_<date>.wikitext` (signal-state table +
   calls + invalidation).
2. File it: `python3 scripts/lesson-add.py --topic Market-Outlook-<date>
   --level working --source link --content-file <file> --format wikitext`
   (or the `/lesson` door directly).
3. Next morning 07:25 `market-calls-score` scores every matured call
   into `Education:Market-Calls-Scorecard` automatically.

## Eligibility canon

`docs/reports/signal-screen-eligible.json` is the machine list of
screen survivors/strong cells. `emit` prints it as the cheat sheet;
a `screen=cell:` marker should cite `<asset> <signal> <horizon>` from
it. Regenerated weekly by `signal-screen-refresh` — do not hand-edit.
The 2026-12-14 dated snapshots
(`2026-12-14-signal-screen-grid-{daily,intraday}.csv`) remain the
historical record.

## Known limits (v1)

- Horizon = sessions after the outlook *date*; a call filed ~18:45
  ICT for "tonight" and one for "tomorrow" can share `1d` — the
  `window=` text carries the human nuance. Intraday horizons exist but
  no intraday cell is licensed yet (screen: 0 strong).
- `trend:*` evaluates px-vs-SMA50/200 at the target bar — same rule
  family as portfolio_snapshot's dn/up labels.
- XAU/FX daily bars are date-indexed; overnight-session calls resolve
  to the next dated bar — off-by-one is visible in `actual=` and
  correctable by tightening `window=` conventions later.
- Units render to `systemd/generated/tony_dell/` but install via
  `jobs-units-converge` after merge + tony_dell repo-sync (standard
  job-card flow — see card comms for install evidence).
