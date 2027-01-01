"""Daily trading loop — Phase 1: pre-open brief + post-close reconcile,
Phase 2: intraday tracking.

Card daily-trading-loop-pre-open-opportunitie-726e7d (Tony directive
2026-12-16): 'generate top investment opportunities (what, when, why,
methods) before and after each market open, analyze reality while it's
going on, summarize when closed — evaluate/benchmark our god/strategies,
close the loop as we learn.' Phase 2 card
daily-trading-loop-phase-2-intraday-trac-d39c3e (OPS-2640).

Orchestration layer ON TOP of trading-shadow-alerts (shadow_alerts.py),
which stays the single writer of signal-transition journal records
(entry/exit) and staged alerts. This script adds the daily loop:

  brief      ~08:45 ICT — after shadow-alerts' 07:45 state refresh,
             before the 09:30 SET pre-open. For every active registry
             strategy/god (status incubate-paper|candidate) emit a
             structured 'plan' record {what, when, why (which
             conditioners fired), method, invalidation} into the shared
             opportunity journal, publish the consolidated brief via
             board-api /publish (kind=milestone -> board comms +
             DevNestHA project topic + json ledger), and post ONE
             consolidated market message to the ChabaGold Telegram
             group — market_chart PNG photo-with-caption carrying the
             brief card + the 07:20 buy-zone screen digest + a news
             section from the wiki-market-news-digest leaf (card
             tg-market-brief-consolidation). The message is the day's
             market-thread anchor: track + reconcile replies chain
             under it (reply_parameters; the 'market' forum topic once
             ChabaGold Topics are enabled). NO-OP days are explicit
             plans ('flat — regime gate'), never silence.

             Two-tier brief (V2, card
             trading-tg-report-trendline-integration): the TG + /publish
             body is the <=8-line card from brief_card_text — one
             plain-language regime sentence, only actionable/non-flat
             plans expanded, flats collapsed to a count + journal
             link. The full 4-line-per-strategy detail stays in the
             wiki journal 'Daily plan' table, the reconcile body, and
             loop_state.briefs[day].full_body. Generic rule plans (V1):
             any active registry strategy declaring
             plan:{cadence,gate_inputs,entry_text,exit_text,
             review_note} gets a mechanical plan_declared record —
             no bespoke plan_<sid> needed (trendline Gods OPS-2660).

  reconcile  ~17:30 ICT — after collect_set_intraday's 17:15 run lands
             today's 1h bars. Mark open journal episodes at today's
             close (set_intraday archive -> EOD fallback -> stored
             mark), re-check each morning plan against post-close
             conditioner state (today's index closes overlaid onto the
             EOD regime inputs), append one 'reconcile' record per day
             carrying the per-strategy scoreboard snapshot (hit rate,
             mean net vs benchmark, outcome/attribution classes),
             refresh the wiki journal page, and publish a milestone
             ONLY on material deviation — quiet days stay
             journal+wiki+ChabaGold only.

  track      ~12:45 + ~16:00 ICT (Phase 2) — while the session is live,
             mark every open plan position vs plan: fill quality vs the
             assumed price (plan-bridge entries vs the pre-fill EOD
             close), unrealized P&L vs entry, and invalidation hits
             (bridge exit rules, plan conditioners that can flip
             intraday). The set_intraday archive only refreshes at
             17:15, so track tops up JUST the tracked names + SET/MAI
             through collect_set_intraday's own fetch/merge (same
             append/dedupe convention). Every check appends a
             kind=track journal record + marks.jsonl rows; ChabaGold TG
             and /publish fire ONLY on material deviation AND only when
             the material set changes (episode-scoped throttle in
             loop_state.json) — quiet checks never heartbeat.

Phase 3 (weekly learning digest) is deliberately not in this file yet —
the journal schema and state layout leave room for it.

v2 (card daily-trading-loop-v2-shadow-book-for-ga-2518e8, Phase-1
review gaps):

  shadow book  each reconcile marks what each regime-gated strategy
               WOULD hold without its gate — counterfactual books in
               loop_state.json, journal kind=shadow-position snapshots
               daily. sector-mom12 tracks the UNGATED top-tercile
               fine-sector book (ledger `groups` picks + PIT members +
               set_pit_stocks/set_intraday marks); mai-dual-momentum
               tracks always-long MAI (the opportunity cost of flat).
               kind=shadow-position stays OUTSIDE the position family
               so the real scoreboard is never contaminated.
  plan bridge  a non-flat plan registers a pending hypothetical entry
               in loop_state; the next reconcile fills it at that
               session's first 1h-bar open (set_intraday/<sym>_bk_1h.csv)
               and marks/exits it like a real position — execution
               realism vs the close-fill convention, cost 0.15%/side.
  triggers     every brief carries distance-to-trigger lines: the SET
               % move that flips mom6/regime6m, days to the next
               month-end rebalance, per-strategy gate value vs
               threshold and what would un-gate it.

Advisory/paper only — there is no order path anywhere in this file.

State (runtime, shared dir with shadow-alerts, default
~/set-eval/shadow-alerts):
  journal.jsonl   append-only trading-opportunity-journal records —
                  kind=plan (one per active strategy per day),
                  kind=reconcile (one per day, scoreboard snapshot) and
                  kind=shadow-position (v2 counterfactual book snapshots
                  + plan-bridge episodes — never real positions)
  marks.jsonl     append-only daily marks {date, strategy_id, ticker,
                  close, source} — latest mark per (sid,ticker) wins;
                  shadow_alerts overlays these onto its EOD panel marks
                  so the wiki 'last' column never regresses
  loop_state.json this job's own state — state.json remains
                  shadow-alerts-owned. v2 adds shadow_book{} (counter-
                  factual NAV/groups/member marks) and bridge_pending{}
                  (plan->paper hypothetical entries awaiting a fill);
                  Phase 2 adds track{} (per-slot summaries + the
                  episode-scoped alert throttle signature)

Run:
  .venv/bin/python experiments/trading-strategy-eval/daily_loop.py \
      brief|reconcile|track [--slot midday|close] --data <gold-lab data dir> \
      --state-dir ~/set-eval/shadow-alerts [--dry-run] [--no-publish] \
      [--no-wiki] [--no-tg]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import shadow_alerts as sa  # noqa: E402
import collect_set_intraday as csi  # noqa: E402
import registry_milestones as rm  # noqa: E402

sw = sa.sw
LIVE = sa.LIVE

# Back-compat re-exports — tests and older callers load daily_loop.py
# directly and reach these names off the module.
from strategies.trend_donchian_index import plan_trend_donchian_index  # noqa: F401,E402
from strategies._common import _plan_is_passive  # noqa: F401,E402
from looplib.util import ACTIVE_STATUSES  # noqa: F401,E402
from strategies import PLAN_BUILDERS  # noqa: F401,E402

import hashlib
import json
import pandas as pd
from datetime import datetime, timedelta, timezone
from looplib.bridge import _bridge_exit_hit, _bridge_mark, _is_open_bridge, _session_open_px, bridge_exit_record, bridge_open_record
from looplib.journal import plan_record, reconcile_record
from looplib.market import _market_chart_png, _trendlines_photo, market_brief_text, news_items, screen_summary
from looplib.marks import collect_marks, eod_marks_for_positions
from looplib.panicdip import panic_dip_block, panic_dip_card_line, panic_dip_status
from looplib.publish import _market_anchor, _market_anchor_set, _tg_send, _tg_send_photo, ensure_market_topic_id, market_topic_id, publish_event, push_journal_wiki
from looplib.radar import sector_potential_block
from looplib.regime import _close_series, regime_inputs, regime_postclose
from looplib.registry import active_strategies, sector_ledger_tail
from looplib.scoreboard import compute_scoreboard, outcome_class
from looplib.shadow import SHADOW_BOOKS, mai_shadow_step, sector_shadow_step, shadow_book_lines, shadow_scoreboard, shadow_snapshot_record, shadow_summary_for_plan
from looplib.state import load_loop_state, save_loop_state
from looplib.text import brief_text, reconcile_text
from looplib.track import BRIDGE_MAX_PENDING_DAYS, run_track
from looplib.triggers import trigger_metrics, trigger_order
from looplib.util import SHADOW_COST, _ict_today, _now_iso, _pct
from strategies._common import _open_positions, _plan, _plan_is_flat
from strategies.declared import plan_declared



# --- modes -----------------------------------------------------------------------------

def run_brief(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()

    shadow_state = sa.load_state(state_dir)
    records = sa.journal_read(state_dir)
    existing_ids = {r.get("journal_id") for r in records}
    registry = sw.load_registry()
    regime = regime_inputs(data_dir)
    folded = sa._fold_journal(records)
    ledger = sector_ledger_tail()
    loop = load_loop_state(state_dir)
    triggers = trigger_metrics(data_dir, regime, day, ledger)
    shadow_summaries = shadow_summary_for_plan(loop)

    # Registry milestone check (card trading-program-tg-milestone-events):
    # diff strategy-registry.json status/verdict signatures + declared
    # holdout windows against loop_state; when anything fires, ONE
    # aggregated /publish milestone goes out (board+telegram+json sinks)
    # — milestone-only, never a heartbeat. First run seeds silently.
    ms_events, ms_state = rm.diff(loop.get("registry_milestones"),
                                  registry, day)
    ms_summary = ([f"{e['kind']}:{e['label']}" for e in ms_events]
                  if ms_events else "quiet")

    plans, plan_recs = [], []
    for defn in active_strategies(registry):
        sid = defn["id"]
        strat_state = (shadow_state.get("strategies") or {}).get(sid) or {}
        builder = PLAN_BUILDERS.get(sid)
        try:
            if builder is None and defn.get("plan"):
                # V1 generic rule-plan: registry-declared
                # plan:{cadence,gate_inputs,entry_text,exit_text,
                # review_note} rendered mechanically — trendline Gods
                # need zero new Python.
                plan = plan_declared(defn, strat_state, regime, folded)
            elif builder is None:
                plan = _plan(sid, defn, "monitor — no daily adapter yet",
                             "n/a", "active registry strategy without a "
                             "brief adapter", "n/a",
                             {}, _open_positions(folded, sid))
            elif sid == "sector-mom12":
                plan = builder(defn, strat_state, regime, folded, ledger)
            else:
                plan = builder(defn, strat_state, regime, folded)
            plan["trigger"] = triggers.get(sid)
            plan["shadow_book"] = shadow_summaries.get(sid)
            plans.append(plan)
            rec = plan_record(plan, day)
            if rec["journal_id"] not in existing_ids:
                plan_recs.append(rec)
        except Exception as e:
            log(f"{sid}: plan build failed: {e}")
            plans.append(_plan(sid, defn, f"plan error: {e}", "n/a",
                               "builder exception", "n/a", [], []))

    n_open = sum(1 for r in folded
                 if r.get("status") == "open"
                 and r.get("kind") in ("entry", "position"))
    trig_lines = [("SET" if k == "_market" else k) + ": " + triggers[k]
                  for k in trigger_order() if triggers.get(k)]
    sh_lines = shadow_book_lines(loop, folded)
    radar = sector_potential_block(data_dir, ledger, regime)
    pdip = panic_dip_status(day)
    pdip_line = panic_dip_card_line(pdip)
    pdip_block_text = panic_dip_block(pdip)
    body_full = brief_text(day, plans, regime, n_open,
                           regime.get("errors"),
                           shadow_lines=sh_lines, trigger_lines_=trig_lines,
                           sector=radar)
    if pdip_block_text:
        body_full += "\n\n" + pdip_block_text
    # market consolidation (tg-market-brief-consolidation): the one
    # 08:45 message absorbs the 07:20 buy-zone screen card + the
    # wiki-market-news-digest items — screen card_text + sectioned
    # news links ride the long-form /publish body.
    screen = screen_summary(data_dir)
    news = news_items(day)
    if screen and screen.get("card_text"):
        body_full += "\n\n" + str(screen["card_text"])
    if news:
        body_full += "\n\nMarket news (wiki desk):\n" + "\n".join(
            f"- [{it['title']}]({it.get('link') or ''}) — "
            f"{it.get('source') or it.get('section')}"
            for it in news)
    body_full = body_full[:3400]
    # V2 two-tier brief: TG + /publish carry the consolidated market
    # card (brief + screen + news, photo-caption budget); the full
    # detail body is kept in loop_state for audit (the wiki journal
    # plan table + reconcile body carry it durably).
    body = market_brief_text(day, plans, regime, n_open,
                             regime.get("errors"), sector=radar,
                             screen=screen, news=news,
                             card_extra=[pdip_line] if pdip_line else None)
    title = f"SET daily brief {day} — pre-open"
    idem = "daily-brief:" + day + ":" + hashlib.sha256(
        body.encode()).hexdigest()[:8]

    results = {"n_plans": len(plans), "journal_appended": len(plan_recs),
               "registry_milestones": ms_summary}
    if not a.dry_run:
        for rec in plan_recs:
            sa.journal_append(state_dir, rec)
        records = records + plan_recs
        # plan->paper bridge: register hypothetical entries for non-flat
        # plans; the reconcile fills them at the next session's 1h open
        pend = loop.setdefault("bridge_pending", {})
        open_keys = {f"{r.get('strategy_id')}:{r.get('ticker')}"
                     for r in folded if _is_open_bridge(r)}
        n_pending_new = 0
        for p in plans:
            b = p.get("bridge")
            if not b:
                continue
            key = f"{p['strategy_id']}:{b['instrument']}"
            if key in pend or key in open_keys:
                continue
            pend[key] = {
                "strategy_id": p["strategy_id"],
                "instrument": b["instrument"],
                "side": b.get("side", "long"),
                "exit_rule": b.get("exit_rule"),
                "plan_date": day, "created": _now_iso(),
                "god": p.get("god")}
            n_pending_new += 1
        if n_pending_new:
            log(f"bridge: {n_pending_new} pending hypothetical "
                f"entr{'y' if n_pending_new == 1 else 'ies'} registered")
            results["bridge_pending_new"] = n_pending_new
        topic = ensure_market_topic_id()
        if not a.no_tg:
            # ONE market message: market_chart PNG as a
            # photo-with-caption; text-only fallback keeps the day's
            # thread anchor alive when the chart/photo path fails.
            chart = _market_chart_png(data_dir, day)
            resp = _tg_send_photo(chart, caption=body,
                                  thread_id=topic) if chart else None
            if not (resp and resp.get("ok")):
                resp = _tg_send(body, thread_id=topic)
            results["chabagold"] = resp
            _market_anchor_set(loop, day, resp, topic)
            log(f"chabagold: {results['chabagold']}")
        if not a.no_publish:
            try:
                photo = _trendlines_photo(regime, data_dir, day,
                                          state_dir)
                results["publish"] = publish_event(
                    title, body_full, idem, dry_run=False,
                    meta_extra=({"tg_photo_path": photo,
                                 "market_topic": topic,
                                 "market_anchor": True}
                                if photo else
                                {"market_topic": topic,
                                 "market_anchor": True}),
                    # pre-open brief: regime conditioners are the last
                    # completed daily rows — prior-session EOD marks
                    freshness={"kind": "eod",
                               "as_of": regime.get("as_of")},
                    sources=["set.csv", "mai.csv", "donchian-index",
                             "sector-ledger", "journal"])
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        # Registry milestones: ONE aggregated /publish when the diff
        # fired (holdout close / verdict flip / promote-retire). State
        # commits only on publish success (or --no-publish) so a failed
        # post retries next run instead of being swallowed.
        ms_ok = True
        if ms_events and not a.no_publish:
            try:
                mt, mb = rm.summarize(ms_events)
                results["registry_milestone_publish"] = rm.publish(
                    mt, mb, ms_events, day)
                log(f"registry milestones: {mt}")
            except Exception as e:
                ms_ok = False
                results["registry_milestone_publish_error"] = str(e)
                log(f"registry milestone publish FAILED: {e}")
        if ms_ok or a.no_publish:
            loop["registry_milestones"] = ms_state
        marks = sa.overlay_marks(
            eod_marks_for_positions(records, data_dir), state_dir,
            regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records, marks, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        loop["briefs"][day] = {"at": _now_iso(), "plans": len(plans),
                               "card_lines": len(body.splitlines()),
                               "regime_as_of": regime.get("as_of"),
                               "errors": regime.get("errors"),
                               "triggers": triggers,
                               "sector_radar": (
                                   {"screen_date": radar.get("screen_date"),
                                    "groups_src": radar.get("groups_src"),
                                    "n_picks": len(radar.get("picks") or []),
                                    "counter_regime":
                                        radar.get("counter_regime")}
                                   if radar else None),
                               "full_body": body_full,
                               "market": {"topic": topic,
                                          "screen": bool(screen),
                                          "news_items": len(news)},
                               "shadow_books": list(
                                   (loop.get("shadow_book") or {}).keys())}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/publish/tg/wiki writes")

    print(json.dumps({"mode": "brief", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "regime_errors": regime.get("errors"),
                      "plans": [{"sid": p["strategy_id"],
                                 "what": p["what"],
                                 "when": p["when"]} for p in plans],
                      **results}, indent=2, ensure_ascii=False))
    return 0


def run_reconcile(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()

    records = sa.journal_read(state_dir)
    folded = sa._fold_journal(records)
    regime = regime_postclose(data_dir, day)

    marks, mark_records = collect_marks(state_dir, records, data_dir, day)
    src_counts: dict[str, int] = {}
    for m in mark_records:
        s = str(m.get("source") or "unmarked")
        src_counts[s] = src_counts.get(s, 0) + 1
    marks_summary = {
        "marked": sum(1 for m in mark_records if m.get("close") is not None),
        "stale": sum(1 for m in mark_records if m.get("close") is None),
        "as_of": day, "src": src_counts,
    }

    # plan checks: re-evaluate each of today's plan conditioners with
    # post-close marks where possible
    plan_checks, deviations = [], []
    todays_plans = [r for r in records
                    if r.get("kind") == "plan" and r.get("as_of") == day]
    for pr in todays_plans:
        sid = pr.get("strategy_id")
        det = pr.get("detail") or {}
        check = {"strategy_id": sid,
                 "planned_what": det.get("what"),
                 "deviation": False, "note": ""}
        if sid == "mai-dual-momentum":
            mai_now = regime.get("mai") or {}
            planned_flat = "flat" in str(det.get("what") or "").lower()
            # invalidation: plan said hold/long and MAI closed < SMA200
            if not planned_flat and mai_now.get("sma200") and \
                    mai_now.get("px") is not None and \
                    mai_now["px"] < mai_now["sma200"]:
                check["deviation"] = True
                check["note"] = (f"MAI {mai_now['px']} < SMA200 "
                                 f"{mai_now['sma200']} post-close — "
                                 "invalidation likely")
                deviations.append(
                    f"{sid}: MAI {mai_now['px']} < SMA200 "
                    f"{mai_now['sma200']} — invalidation likely")
            # entry arm: plan said flat but conditioners now met
            elif planned_flat and mai_now.get("mom6m") is not None and \
                    mai_now.get("thb_mom6m") is not None and \
                    mai_now["mom6m"] > 0 and mai_now["thb_mom6m"] < 0:
                check["deviation"] = True
                check["note"] = ("dual-momentum entry conditioners met "
                                 "post-close — go-long expected at next "
                                 "signal refresh")
                deviations.append(
                    f"{sid}: MAI entry conditioners met post-close "
                    f"(mom6m {_pct(mai_now['mom6m'])}, thb "
                    f"{_pct(mai_now['thb_mom6m'])})")
            if not check["note"]:
                check["note"] = "plan conditions unchanged post-close"
        elif sid == "set-daily-gainer-ls":
            mom6 = (regime.get("set") or {}).get("mom6_126d")
            planned_flat = "flat" in str(det.get("what") or "").lower()
            now_flat = mom6 is not None and mom6 <= 0
            if mom6 is not None and planned_flat != now_flat:
                check["deviation"] = True
                check["note"] = (f"mom6 gate flipped post-close: plan "
                                 f"{'flat' if planned_flat else 'armed'}, "
                                 f"now {'flat' if now_flat else 'armed'}")
                deviations.append(
                    f"{sid}: SET mom6 {_pct(mom6)} flipped gate state")
            else:
                check["note"] = "plan conditions unchanged post-close"
        elif sid == "trend-donchian-index":
            plan_legs = ((det.get("conditioners") or {})
                         .get("donchian_legs") or {})
            now_legs = regime.get("donchian_index") or {}
            flips = [f"{leg} {pl.get('state')}->{(now_legs.get(leg) or {}).get('state')}"
                     for leg, pl in plan_legs.items()
                     if pl.get("state")
                     and (now_legs.get(leg) or {}).get("state")
                     and pl["state"] != now_legs[leg]["state"]]
            if flips:
                check["deviation"] = True
                check["note"] = ("Donchian leg state flipped post-close: "
                                 + ", ".join(flips))
                deviations.append(
                    f"{sid}: Donchian transition at today's close — "
                    + ", ".join(flips))
            else:
                check["note"] = "plan conditions unchanged post-close"
        else:
            check["note"] = "plan conditions unchanged post-close"
        plan_checks.append(check)

    # closures since last reconcile (bootstrap: last 7d on first run)
    loop = load_loop_state(state_dir)
    recon_days = sorted(loop.get("reconciles") or {})
    last_recon = recon_days[-1] if recon_days else None
    floor = (datetime.now(timezone.utc) + timedelta(hours=7)
             - timedelta(days=7)).date().isoformat()
    closures = []
    for r in folded:
        if r.get("kind") not in ("entry", "exit", "position"):
            continue
        out = r.get("outcome") or {}
        exd = out.get("exit_date")
        if not exd or exd > day:
            continue
        if last_recon:
            if exd <= last_recon:
                continue
        elif exd < floor:
            continue
        cls, attr = outcome_class(r)
        closures.append({
            "journal_id": r.get("journal_id"),
            "strategy_id": r.get("strategy_id"),
            "ticker": r.get("ticker"), "exit_date": exd,
            "outcome_class": cls,
            "net_pct": out.get("actual_net_return_pct"),
            "attribution": attr,
            "exit_reason": out.get("exit_reason")})

    # --- v2: plan->paper bridge + shadow books --------------------------
    intraday_dir = Path(data_dir) / "set_intraday"
    pend = loop.setdefault("bridge_pending", {})
    try:
        registry = sw.load_registry()
    except Exception:
        registry = {"strategies": []}

    def _defn(sid):
        try:
            return sw.strategy_def(registry, sid)
        except Exception:
            return {}

    # 1) cancel pendings whose latest plan went flat; expire stale ones;
    #    fill survivors at today's first 1h-bar open
    todays_plan_flat = {}
    for pr in records:
        if pr.get("kind") == "plan" and pr.get("as_of") == day:
            todays_plan_flat[pr.get("strategy_id")] = _plan_is_flat(
                pr.get("detail") or {})
    cancelled, filled, bridge_open_recs = [], [], []
    for key, pd_ in list(pend.items()):
        sid = pd_.get("strategy_id")
        if sid in todays_plan_flat and todays_plan_flat[sid]:
            del pend[key]
            cancelled.append(key)
            continue
        try:
            age = (pd.Timestamp(day)
                   - pd.Timestamp(pd_.get("plan_date"))).days
        except Exception:
            age = 0
        if age > BRIDGE_MAX_PENDING_DAYS:
            del pend[key]
            cancelled.append(key + " (expired)")
            continue
        px, src = _session_open_px(intraday_dir,
                                   pd_.get("instrument"), day)
        if px is None:
            continue  # not a trading day / no bars — stays pending
        rec_b = bridge_open_record(
            sid, _defn(sid), pd_.get("instrument"),
            pd_.get("side", "long"), pd_.get("plan_date"), day, px,
            src, pd_.get("exit_rule"))
        bridge_open_recs.append(rec_b)
        del pend[key]
        filled.append({"strategy_id": sid,
                       "instrument": pd_.get("instrument"),
                       "entry_px": px, "fill": src})
        log(f"bridge filled {sid} {pd_.get('instrument')} @ {px} ({src})")

    # 2) shadow books: daily counterfactual marks
    existing_jids = {r.get("journal_id") for r in records}
    shadow_recs = []
    try:
        set_cal = _close_series(Path(data_dir) / "set.csv").index
    except Exception:
        set_cal = None
    ledger = sector_ledger_tail()
    mai_px = (regime.get("mai") or {}).get("px")
    for sid in SHADOW_BOOKS:
        try:
            if sid == "sector-mom12":
                if set_cal is None:
                    continue
                _sb, det = sector_shadow_step(
                    loop, data_dir, day, set_cal, ledger,
                    intraday_dir, log)
            elif sid == "mai-dual-momentum":
                _sb, det = mai_shadow_step(loop, day, mai_px)
            else:
                continue
            rec_s = shadow_snapshot_record(sid, _defn(sid), day, det)
            if rec_s["journal_id"] not in existing_jids:
                shadow_recs.append(rec_s)
        except Exception as e:
            log(f"shadow {sid} failed: {e}")

    # 3) bridge exits: open plan-bridge positions vs their exit rules
    folded_v2 = sa._fold_journal(records + bridge_open_recs)
    bridge_exit_recs, bridge_exits = [], []
    marks_for_shadow = dict(marks)
    for r in folded_v2:
        if not _is_open_bridge(r):
            continue
        sid, tk = r.get("strategy_id"), r.get("ticker")
        sh = (r.get("detail") or {}).get("shadow") or {}
        rule = sh.get("exit_rule")
        if not rule:
            continue
        px, src = _bridge_mark(data_dir, intraday_dir, tk, day, regime)
        if px is not None:
            marks_for_shadow[(sid, tk)] = px
        if not _bridge_exit_hit(rule, regime):
            continue
        reason = {"px<sma200": "sma200/momentum-exit"}.get(
            rule, "bridge-exit")
        bridge_exit_recs.append(
            bridge_exit_record(r, day, px, src, reason))
        net_pct = None
        try:
            e = float(sh.get("entry_px"))
            if px is not None and e:
                net_pct = round(((1 + (float(px) / e - 1))
                                 * (1 - SHADOW_COST) ** 2 - 1) * 100, 4)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
        bridge_exits.append({"strategy_id": sid, "instrument": tk,
                             "exit_reason": reason,
                             "net_pct": net_pct})
        log(f"bridge exited {sid} {tk}: {reason}")

    folded_v2 = sa._fold_journal(records + bridge_open_recs
                                 + bridge_exit_recs)
    shadow = shadow_scoreboard(folded_v2, loop, marks_for_shadow)
    bridge_activity = {"filled": filled, "cancelled": cancelled,
                       "exits": bridge_exits,
                       "pending": len(pend)}

    scoreboard = compute_scoreboard(records, data_dir)
    rec = reconcile_record(day, marks_summary, plan_checks, closures,
                           deviations, scoreboard,
                           shadow=shadow, bridge_activity=bridge_activity)
    results = {"marks": marks_summary, "closures": len(closures),
               "deviations": len(deviations),
               "plan_checks": len(plan_checks),
               "shadow_books": len(shadow.get("books") or {}),
               "bridge_filled": len(filled),
               "bridge_exits": len(bridge_exits)}

    if not a.dry_run:
        sa.journal_append(state_dir, rec)
        records = records + [rec]
        for r in bridge_open_recs + shadow_recs + bridge_exit_recs:
            sa.journal_append(state_dir, r)
        records = records + bridge_open_recs + shadow_recs \
            + bridge_exit_recs
        sa.marks_append(state_dir, mark_records)
        body = reconcile_text(day, marks_summary, plan_checks, closures,
                              deviations, scoreboard, shadow=shadow,
                              bridge_activity=bridge_activity)
        if not a.no_tg:
            # market consolidation: post-close update replies under
            # the day's 08:45 brief anchor in the market thread.
            anch = _market_anchor(loop, day)
            results["chabagold"] = _tg_send(
                body, reply_to=anch.get("message_id"),
                thread_id=market_topic_id())
            log(f"chabagold: {results['chabagold']}")
        material = bool(closures or deviations)
        if material and not a.no_publish:
            title = f"SET daily reconcile {day} — {len(closures)} " \
                    f"closed, {len(deviations)} deviations"
            idem = "daily-reconcile:" + day + ":" + hashlib.sha256(
                body.encode()).hexdigest()[:8]
            try:
                results["publish"] = publish_event(
                    title, body[:3500], idem, dry_run=False,
                    meta_extra={"deviations": deviations[:10],
                                "market_anchor":
                                    (_market_anchor(loop, day)
                                     .get("message_id"))},
                    # post-close marks prefer today's set_intraday 1h
                    # bars (EOD/stored carry fallback — mark_src line
                    # in the body names the mix)
                    freshness={"kind": "live", "as_of": day},
                    sources=["set_intraday_1h", "set_pit_stocks",
                             "journal-marks"],
                    parent=f"daily-brief-{day}")
            except Exception as e:
                results["publish_error"] = str(e)
                log(f"publish FAILED: {e}")
        elif not material:
            results["publish"] = "skipped — no material deviation"
        marks_overlay = sa.overlay_marks(marks, state_dir,
                                         regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records,
                                                    marks_overlay, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        loop["reconciles"][day] = {"at": _now_iso(),
                                   "closures": len(closures),
                                   "deviations": deviations,
                                   "marks": marks_summary,
                                   "shadow_books": len(
                                       shadow.get("books") or {}),
                                   "bridge_filled": len(filled),
                                   "bridge_exits": len(bridge_exits)}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/marks/publish/tg/wiki writes")

    print(json.dumps({"mode": "reconcile", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "plan_checks": plan_checks,
                      "closures": closures,
                      "deviations": deviations,
                      **results}, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["brief", "reconcile", "track"])
    ap.add_argument("--slot", choices=["midday", "close"], default=None,
                    help="track slot label (journal_id + idem key); "
                         "default derives from ICT hour (<14 -> midday)")
    ap.add_argument("--data", required=True,
                    help="gold-lab data directory (live CSVs)")
    ap.add_argument("--state-dir", default="~/set-eval/shadow-alerts")
    ap.add_argument("--dry-run", action="store_true",
                    help="compute + print; no state/journal/marks/"
                         "publish/tg/wiki writes")
    ap.add_argument("--no-publish", action="store_true",
                    help="skip board-api /publish (tg/wiki still run)")
    ap.add_argument("--no-wiki", action="store_true",
                    help="skip the Reports journal page push")
    ap.add_argument("--no-tg", action="store_true",
                    help="skip the ChabaGold Telegram post")
    ap.add_argument("--no-fetch", action="store_true",
                    help="track only: skip the live 1h-bar top-up fetch "
                         "(marks come from the archive as-is)")
    a = ap.parse_args()

    def log(msg):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

    if a.mode == "brief":
        return run_brief(a, log)
    if a.mode == "track":
        return run_track(a, log)
    return run_reconcile(a, log)

if __name__ == "__main__":
    sys.exit(main())
