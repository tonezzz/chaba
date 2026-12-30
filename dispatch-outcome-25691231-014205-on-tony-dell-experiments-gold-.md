# Dispatch outcome — gold-sell-side-mtf-cap-oos

Card: `gold-sell-side-mtf-cap-oos` — add sell-side MTF-cap paper_trade
ledger variant(s) to the daily OOS run set on tony-dell.

## What changed (commit 09a0141d6ad on dispatch branch, not pushed)

- `docs/ssot/infrastructure/ssot.jobs.yml` — `gold-paper-trade` job:
  exec line now runs six variants daily at 06:45 +07. Added:
  - `oos-sm3mh730` — `--mtf-sell-max 3 --max-hold-days 730` (card's
    primary; close fill, matching the in-sample regime_map grid and the
    `oos` baseline so the ledger diff isolates the sell-cap)
  - `oos-sm3` — `--mtf-sell-max 3` alone (pure-cap attribution arm)
  - `oos-sm3t15` — `--mtf-sell-max 3 --trail-pct 15` (bounded-giveback arm)
  - name/note updated with card ref + rationale.
- `systemd/generated/tony_dell/gold-paper-trade.{service,timer}` —
  re-rendered via `scripts/render-jobs.py --host tony_dell --ids
  gold-paper-trade`.
- `experiments/gold-thb-usd-causality/theories.json` — three shadow
  theory entries (`gold-paper-oos-sm3mh730`, `-sm3`, `-sm3t15`) so the
  forecast ledger resolves proper meta (paper_trade.py's
  `VARIANT_THEORY` fallback `gold-paper-{tag}` already maps correctly;
  no code change needed — all flags pre-existed).
- `scripts/trading/exploration-catalog.py` — gold_map extended with the
  three new summary files.
- `experiments/trading-strategy-eval/multiple_testing_census.py` —
  gold-paper-books census bumped 6→9 variants / 8→11 runs.

## Live state on tony-dell (verified, not just committed)

- `render-jobs.py --host tony_dell --ids gold-paper-trade --install`
  wrote `~/.config/systemd/user/gold-paper-trade.{service,timer}`,
  read-back identity `verified`, daemon-reload done, timer enabled.
- `systemctl --user start gold-paper-trade.service` → Result=success,
  ExecMainStatus=0, job-emit `{"ok": true, "rc": 0}` (all six variants,
  ~7s wall). First-run rc=0 evidence.
- Ledgers written 2026-12-31 01:46: `~/gold-eval/paper/
  ledger_{oos-sm3mh730,oos-sm3,oos-sm3t15}.{csv,json}` + summary/trades.
- `systemctl --user list-timers` → next fire Thu 2026-12-31 06:46:41 +07.
- mtf_score = +4.0 every OOS day → sell-cap (>3 blocks) is genuinely
  engaged; all three variants 100% LONG, exactly the hypothesis.

## 30d comparison vs ledger_oos (posted to card)

Window 2026-11-29→2026-12-29 (gold -10.4% on xau_thb_bg; wealth =
realized_cum + open_mtm rebuilt from ledger mtm_thb):

| tag | in-pos% | strat Δ | bh Δ | excess |
|---|---|---|---|---|
| oos | 66.7 | -2670.8 | -1413.0 | **-1257.8** |
| oos-vol | 62.5 | -2838.7 | -1413.0 | -1425.7 |
| oos-sm2t15mh730 | 100 | -1413.0 | -1413.0 | 0.0 |
| oos-sm3mh730 | 100 | -1413.0 | -1413.0 | 0.0 |
| oos-sm3 | 100 | -1413.0 | -1413.0 | 0.0 |
| oos-sm3t15 | 100 | -1413.0 | -1413.0 | 0.0 |

Full OOS window 2026-11-02→12-29: sm3* wealth -6441.9 (excess -324 =
entry timing + cost_rt) vs oos -7699.8 (excess -1582) vs bh-implied
-6117.6. sm3mh730==sm3==sm3t15 identical so far — mh730 cannot bind in
58d, trail-15% untriggered; divergence needs deep drawdowns/2y holds.

## How to verify

- `systemctl --user cat gold-paper-trade.service` — ExecStart has the
  three new runs.
- `ls ~/gold-eval/paper/ledger_oos-sm3*` — daily-refreshed CSVs.
- `journalctl --user -u gold-paper-trade.service --since today` after
  06:46 +07 for the scheduled run.
- Card `gold-sell-side-mtf-cap-oos` comms carry the full comparison.

spec_coverage:
  - item: "Add paper_trade.py ledger variant --mtf-sell-max 3 --max-hold-days 730 to daily OOS run set alongside existing tags"
    status: done
    note: "oos-sm3mh730 added to gold-paper-trade exec in ssot.jobs.yml; unit installed; ledger writing daily"
  - item: "optionally --mtf-sell-max 3 alone / sm3-trail15"
    status: done
    note: "both added as oos-sm3 and oos-sm3t15"
  - item: "new ledger tag(s) writing daily under ~/gold-eval/paper/"
    status: done
    note: "ledger_{oos-sm3mh730,oos-sm3,oos-sm3t15}.csv written 2026-12-31 01:46; timer next 06:46 +07"
  - item: "first run rc=0"
    status: done
    note: "systemctl --user start gold-paper-trade.service → Result=success ExecMainStatus=0; job-emit ok rc=0"
  - item: "30d comparison comment on this card vs ledger_oos baseline"
    status: done
    note: "posted via board-api /comment — sm3* excess 0.0 vs oos -1257.8 THB over 2026-11-29→12-29"

lessons:
  - "paper_trade.py needed zero code changes — --mtf-sell-max/--max-hold-days/--trail-pct already existed; new ledger variants are pure ssot.jobs.yml exec-line additions + render-jobs --install."
  - "VARIANT_THEORY fallback 'gold-paper-{tag}' means new tags need only a theories.json entry (for forecast-ledger meta), not a paper_trade.py edit."
  - "render-jobs.py --ids <job> scopes both the repo render and --install — use it to avoid re-rendering 600 unrelated units from a worktree that's behind master."
  - "Card spec's 'existing tags' list (oos-hyst, oos-mtf-verify) was stale — those ledgers are one-off artifacts, not in the daily exec; the live set was oos/oos-vol/oos-sm2t15mh730."
