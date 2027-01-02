# trading-research sub-line — interim shadow eval (OPS-3954)

**Window:** 2027-01-01T19:58:13+07:00 → 2027-01-02T11:10:46+07:00 (~39.2 h)
**Ledger:** idc03 `~/.local/state/dispatch-iteration/iterations.jsonl` — 320 ticks total,
183 containing ≥1 `sub_line=trading-research` item (attribution deployed mid-window).
**Status:** INTERIM — spec calls for eval after ~7d of ticks; this report files the
measurable baseline early so recall/precision findings land while shadow data is fresh.
Full 7-day checkpoint remains open (follow-up card filed).

## What is declared (verified live)

- `lines.agent-work.sub_lines` += `trading-research` (work-kind: attribution + TRL
  gates, not executor selection) and `trading-research-producers`
  (between-iteration, weekly cadence, `jobs: [trading-lifecycle-sweep,
  trading-exploration-catalog]` emit_run-gated) — `docs/ssot/infrastructure/ssot.production-lines.yml`.
- `infra-actuation.ansible_actuation` += check-mode canary rows for
  `trading-lifecycle-sweep` / `trading-catalog-audit` / `trading-god-wave`
  (tick_offsets 6–8, `every_ticks: 168`) — read-only `--check`, apply stays manual.
- `dispatch_iteration.py`: `sub_line` + `gate_evidence` plan fields (shadow),
  `would-flag` pass (would-queue + sub_line + gate_evidence=false → flag),
  `would-run-subline` for due between-iteration sub-lines, `subline_runs`
  summary ledgered every tick.
- Prior PRs: #738 (sub-line + attribution), #741 (would-flag), #752 (canary rows),
  #743 (OPS-3819 god-wave playbook — precondition for task 5 met).

## Metrics

### Attribution volume

| metric | value |
|---|---|
| unique cards attributed | 28 |
| item-instances | 4,966 (~27/tick, stable 26–28) |
| ticks with ≥1 attributed item | 183 / 320 (all post-deploy ticks) |

Per-card verdicts are stable across ticks (cards don't change verdict hourly):
18 cards `would-hold` only (dispatch-candidates blocked on lane caps),
7 `observe` only (queued/claimed/awaiting), 1 mixed (`tg-market-brief-consolidation`:
observe + 3 would-answer on ask items), plus this card itself (observe, claimed once).

### Verdict distribution (item-instances)

| verdict | count | share |
|---|---|---|
| would-hold | 3,471 | 69.9% |
| observe | 1,492 | 30.0% |
| would-answer | 3 | 0.1% |
| would-queue | 0 | 0% |
| would-flag | 0 | 0% |

### gate_evidence

| value | count | share |
|---|---|---|
| true (TRL markers in spec/brief) | 1,797 | 36.2% |
| false | 3,169 | 63.8% |

Per-card it is binary-stable: 12 cards carry gate evidence, 16 do not.

### would-run-subline (producer cadence)

- `agent-work/trading-research-producers`: 2 proposals (2027-01-01T19:58 proposal-basis;
  2027-01-02T11:10 emit_run-basis "last producer run never").
- emit_run evidence gap confirmed: `trading-lifecycle-sweep` ran 2026-12-20 + 2026-12-27
  (rc=0) but both runs' MDDB mirror failed (`emit.mddb: error` — fleet-wide mddb
  outage windows Dec 19–21, 26–29 per job-runs.jsonl); `jobruns.fetch_runs` sees 0
  runs/30d → sub-line reads permanently due until a clean emit lands.
- `trading-exploration-catalog.timer` installed 2026-12-28; first scheduled fire
  Sun 2027-01-03 08:15 — legitimately zero runs so far.
- Expected self-correction: Sun 2027-01-03 08:00/08:15 runs with healthy MDDB →
  last_run lands → due clears for the weekly window.

## Findings

1. **Attribution precision: ~100% on observed set.** All 28 attributed cards are
   trading-domain. Two borderline inclusions are tag-driven and defensible:
   `tg-market-brief-consolidation` (trading tag; Telegram market-brief consolidation —
   reporting, not research) and `ada-trading-memory-access` (trading tag; Ada voice
   tool — infrastructure). Both carry the declared `trading` tag, so tag_match
   behaves as specified.
2. **Recall gap found + fixed this dispatch.** `vi-*`, `edge-exhaust-*`,
   `signal-geom-*` cards are inside `trl_sweep.py` SCOPE_RE (the TRL lifecycle's own
   card population) but were NOT in the sub-line's `id_prefix` list — 8 live vi-*
   cards (vi-bank-scorecard, vi-paper-daily-mark-mtm, vi-set-fcf-scorer-consumer,
   vi-gate-threshold-tune, vi-turnover-target-spec-gap, vi-us-edgar-fox-shares-*,
   vi-bank-scorecard-follow-up-*, vi-shadow-race-verdict) would have entered the
   plan unattributed. Fixed: prefixes added to `TRADING_RESEARCH_ID_PREFIXES` +
   ssot `routing.id_prefix`; `program_match` aligned to include `trading`.
   Test added (`test_trl_scope_prefixes_attribute_sub_line`); 119/119 pass.
3. **Flag precision: unmeasurable yet — 0 opportunities.** The would-flag pass
   requires a trading card to reach would-queue; the devin lane cap holds every
   dispatch-candidate at would-hold, so no card has ever been flag-eligible.
   Pass is armed and unit-tested; precision measurement needs lane headroom.
4. **decide() order vs actual outcomes: no divergence observed.** Shadow verdicts
   are strictly conservative — would-hold matches the real lane-cap stall
   (51 devin-queued blocked), observe matches in-flight cards
   (`set-news-sentiment-drift` claimed, this card claimed). No case of shadow
   proposing queue where reality differed, or vice versa.
5. **Cost mix: zero new spend.** Attributed items ride existing executor lanes;
   the declared `metered_light: [trading-research]` budget is unexercised — shadow
   attribution creates no dispatches. Producer canaries are `$0` check-mode.
6. **emit_run evidence dependency (watch item).** The producers sub-line's due-gate
   trusts MDDB job-runs; transient mddb outages silently starve evidence and read
   as "dead producer" (carried-streak grows). Self-corrects on next clean run, but
   a multi-week mddb outage would pin the sub-line due. Acceptable for shadow;
   note for promotion review.

## Promotion read (preliminary)

Shadow attribution is measurable, precise on observed data, and recall-fixed.
Remaining before any enforcement: (a) 7-day window for flag precision + cost mix
under real queue flow; (b) confirm emit_run evidence lands after Sun 2027-01-03
producer runs; (c) decide() order vs outcomes needs ticks where trading cards
actually reach would-queue.

## Artifacts

- JSON twin: `docs/reports/trading-research-subline-eval-2027-01-02.json`
- Ledger: idc03 `~/.local/state/dispatch-iteration/iterations.jsonl`
- Retro: `scripts/board/iteration_retro.py` (`sublines` block)
