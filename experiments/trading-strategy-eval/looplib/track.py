from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import hashlib
import json
from datetime import datetime, timedelta, timezone
import shadow_alerts as sa  # noqa: E402
from .bridge import _is_open_bridge
from .intraday import _eod_close_before, _intraday_session, _refresh_intraday, _yahoo_symbol
from .marks import eod_marks_for_positions
from .publish import _market_anchor, _tg_send, market_topic_id, publish_event, push_journal_wiki
from .regime import regime_postclose
from .state import load_loop_state, save_loop_state
from .util import WIKI_JOURNAL_URL, _ict_today, _now_iso, _pct
from strategies._common import _plan_is_flat

BRIDGE_MAX_PENDING_DAYS = 7
# Material-deviation thresholds (noise policy: these are the ONLY
# classes that may reach TG//publish).
TRACK_UNREALIZED_MATERIAL_PCT = 5.0   # |unrealized vs entry|
TRACK_DAY_MOVE_MATERIAL_PCT = 4.0     # |mark vs prev-session close|
TRACK_FILL_MATERIAL_PCT = 2.0         # bridge fill vs assumed (pre-fill EOD)
# Escalation bands for the throttle signature — a worsening deviation
# re-alerts, a persisting one does not (progress throttled, never a
# heartbeat).
TRACK_UNREALIZED_BANDS = (5.0, 10.0)
TRACK_DAYMOVE_BANDS = (4.0, 7.0)
# Index conditioners always refreshed for plan checks even when no
# positions are open.
TRACK_INDEX_SYMBOLS = ("^SET.BK", "^MAI.BK")


def _tracked_positions(folded: list[dict]) -> list[dict]:
    """Open plan positions — real journal positions plus open
    plan-bridge episodes (the paper executions of the day's plans).
    Same (sid,ticker) scope as collect_marks, but keeps the record so
    entry/fill/invalidation fields survive."""
    out = []
    for r in folded:
        if r.get("status") != "open":
            continue
        sid, tk = r.get("strategy_id", ""), r.get("ticker")
        if not sid or not tk:
            continue
        det = r.get("detail") or {}
        sh = det.get("shadow") or {}
        out.append({
            "journal_id": r.get("journal_id"),
            "strategy_id": sid, "god": r.get("god"), "ticker": tk,
            "kind": "bridge" if _is_open_bridge(r) else "position",
            "entry_px": det.get("entry_close") or det.get("entry_px")
                        or sh.get("entry_px"),
            "entry_date": sh.get("entry_date")
                          or det.get("entry_date") or r.get("as_of"),
            "plan_date": sh.get("plan_date"),
            "exit_rule": sh.get("exit_rule"),
            "side": sh.get("side") or "long",
        })
    return out


def _band(abs_pct: float, bands) -> int:
    return sum(1 for b in bands if abs_pct >= b)


def _position_track_row(pos: dict, sess: dict, data_dir: Path) -> dict:
    """One tracked position's intraday row: mark, unrealized P&L,
    day move, fill quality vs assumed."""
    row = dict(pos)
    row.update(sess)
    fresh = sess.get("mark") is not None
    row["fresh"] = fresh
    try:
        e = float(pos.get("entry_px"))
        if fresh and e > 0:
            row["unrealized_pct"] = round(
                (float(sess["mark"]) / e - 1) * 100, 3)
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    try:
        pc = float(sess.get("prev_close"))
        if fresh and pc > 0:
            row["day_ret_pct"] = round(
                (float(sess["mark"]) / pc - 1) * 100, 3)
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    if pos.get("kind") == "bridge" and pos.get("entry_px") \
            and pos.get("entry_date"):
        assumed = _eod_close_before(data_dir, pos["ticker"],
                                    str(pos["entry_date"]))
        row["assumed_px"] = assumed
        try:
            e = float(pos["entry_px"])
            if assumed and e > 0:
                row["fill_vs_assumed_pct"] = round(
                    (e / float(assumed) - 1) * 100, 3)
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    return row


def _deviation(kind: str, sid: str, ticker, detail: str,
               sig: str) -> dict:
    return {"kind": kind, "strategy_id": sid, "ticker": ticker,
            "detail": detail, "sig": sig}


def _position_deviations(rows: list[dict], regime: dict) -> list[dict]:
    """Material deviations from fresh position marks. Stale marks
    (mark_day != today / no bars) produce nothing — a quiet or
    non-trading check must never alert on yesterday's prices."""
    out = []
    sma200 = ((regime.get("mai") or {}).get("sma200"))
    for row in rows:
        if not row.get("fresh"):
            continue
        sid, tk = row.get("strategy_id"), row.get("ticker")
        unreal = row.get("unrealized_pct")
        if unreal is not None and abs(unreal) >= \
                TRACK_UNREALIZED_MATERIAL_PCT:
            out.append(_deviation(
                "unrealized", sid, tk,
                f"{tk} unrealized {_pct(unreal / 100)} vs entry "
                f"{row.get('entry_px')} (mark {row.get('mark')})",
                f"unreal:{sid}:{tk}:b{_band(abs(unreal), TRACK_UNREALIZED_BANDS)}"))
        dm = row.get("day_ret_pct")
        if dm is not None and abs(dm) >= TRACK_DAY_MOVE_MATERIAL_PCT:
            out.append(_deviation(
                "day-move", sid, tk,
                f"{tk} {_pct(dm / 100)} vs prev close "
                f"{row.get('prev_close')} (mark {row.get('mark')})",
                f"daymove:{sid}:{tk}:b{_band(abs(dm), TRACK_DAYMOVE_BANDS)}"))
        fqa = row.get("fill_vs_assumed_pct")
        if fqa is not None and abs(fqa) >= TRACK_FILL_MATERIAL_PCT:
            out.append(_deviation(
                "fill-quality", sid, tk,
                f"{tk} bridge fill {row.get('entry_px')} vs assumed "
                f"{row.get('assumed_px')} ({_pct(fqa / 100)})",
                f"fill:{sid}:{tk}"))
        # bridge exit rules evaluated at the fresh mark
        if row.get("exit_rule") == "px<sma200" and sma200 is not None:
            try:
                if float(row["mark"]) < float(sma200):
                    out.append(_deviation(
                        "invalidation", sid, tk,
                        f"{tk} {row['mark']} < SMA200 "
                        f"{round(float(sma200), 2)} intraday — bridge "
                        "exit rule px<sma200",
                        f"invalid:{sid}:{tk}"))
            except (TypeError, ValueError):
                pass
    return out


def _track_plan_checks(positions: list[dict], records: list[dict],
                       regime: dict, day: str) -> tuple[list, list]:
    """Re-check today's plan conditioners against the live overlay.

    Only FRESH overlays count (regime_postclose marks the overlay
    close_source=set_intraday_1h when today's bar landed) — an
    invalidation verdict on stale EOD data would be a false alert.
    Returns (checks, deviations); arm-flips stay informational — the
    17:30 reconcile makes the authoritative close call."""
    mai = regime.get("mai") or {}
    setr = regime.get("set") or {}
    mai_fresh = mai.get("close_source") == "set_intraday_1h"
    set_fresh = setr.get("close_source") == "set_intraday_1h"
    mai_breach = mai_fresh and mai.get("px") is not None \
        and mai.get("sma200") is not None and mai["px"] < mai["sma200"]
    mom6 = setr.get("mom6_126d")
    mom6_down = set_fresh and mom6 is not None and mom6 <= 0
    checks, deviations = [], []
    todays_plans = [r for r in records
                    if r.get("kind") == "plan" and r.get("as_of") == day]
    for pr in todays_plans:
        sid = pr.get("strategy_id")
        det = pr.get("detail") or {}
        what = str(det.get("what") or "")
        planned_flat = _plan_is_flat(det)
        check = {"strategy_id": sid, "planned_what": det.get("what"),
                 "invalidation_hit": False, "notes": []}
        if sid == "mai-dual-momentum":
            if not planned_flat:
                if mai_breach:
                    check["invalidation_hit"] = True
                    deviations.append(_deviation(
                        "invalidation", sid, "MAI",
                        f"MAI {mai['px']} < SMA200 "
                        f"{round(float(mai['sma200']), 2)} intraday — "
                        "plan invalidation 'MAI close < SMA200 -> "
                        "exit' breached",
                        f"invalid:{sid}:MAI"))
                elif not mai_fresh:
                    check["notes"].append("no fresh MAI bars — "
                                          "invalidation not evaluated")
            elif mai_fresh and mai.get("mom6m") is not None \
                    and mai.get("mom6m") > 0 \
                    and (mai.get("thb_mom6m") or 1) < 0:
                check["notes"].append(
                    "entry conditioners met intraday — reconcile "
                    "confirms at close")
        elif sid == "set-daily-gainer-ls":
            if not planned_flat:
                if mom6_down:
                    check["invalidation_hit"] = True
                    deviations.append(_deviation(
                        "invalidation", sid, "SET",
                        f"SET mom6 {_pct(mom6)} <= 0 intraday — plan "
                        "invalidation 'SET trailing-126d <= 0 -> flat' "
                        "breached",
                        f"invalid:{sid}:SET"))
                elif not set_fresh:
                    check["notes"].append("no fresh SET bars — "
                                          "invalidation not evaluated")
            elif set_fresh and mom6 is not None and mom6 > 0:
                check["notes"].append(
                    "SET mom6 gate armed intraday — reconcile "
                    "confirms at close")
        else:
            check["notes"].append("no intraday invalidation rule — "
                                  "month-end/selection gates only")
        checks.append(check)
    return checks, deviations


def track_record(day: str, slot: str, rows: list[dict],
                 plan_checks: list, deviations: list,
                 material: bool, refresh: dict,
                 regime_asof: str | None) -> dict:
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"daily-loop:track:{day}:{slot}",
        "strategy_id": "daily-loop",
        "god": "Daily Trading Loop",
        "horizon": "H0-day",
        "kind": "track", "as_of": day, "ticker": None,
        "action": "track",
        "detail": {"track_date": day, "slot": slot,
                   "positions": rows,
                   "plan_checks": plan_checks,
                   "deviations": deviations,
                   "material": material,
                   "refresh": refresh,
                   "regime_as_of": regime_asof},
        "status": "closed", "outcome": None, "at": _now_iso(),
    }


def track_text(day: str, slot: str, rows: list[dict],
               plan_checks: list, deviations: list,
               regime: dict) -> str:
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    n_fresh = sum(1 for r in rows if r.get("fresh"))
    lines = [f"SET intraday track — {day} {slot} ICT "
             f"({n_fresh}/{len(rows)} positions fresh)",
             f"SET {s.get('close', '—')} "
             f"(mom6 {_pct(s.get('mom6_126d'))}) | MAI {m.get('px', '—')}"
             f" vs SMA200 {_pct(m.get('dist_sma200'))}"]
    for r in rows:
        if not r.get("fresh"):
            continue
        bits = [f"{_pct(r['unrealized_pct'] / 100)} vs entry"
                if r.get("unrealized_pct") is not None else "—",
                f"day {_pct(r['day_ret_pct'] / 100)}"
                if r.get("day_ret_pct") is not None else ""]
        if r.get("kind") == "bridge":
            fqa = r.get("fill_vs_assumed_pct")
            bits.append("fill " + (_pct(fqa / 100)
                                   if fqa is not None else "n/a"))
        lines.append(
            f"• {r.get('ticker')} ({r.get('strategy_id')}) "
            f"{r.get('mark')} @ {r.get('mark_ts') or '?'} ICT — "
            + ", ".join(b for b in bits if b))
    if deviations:
        lines.append("MATERIAL DEVIATIONS:")
        for d in deviations:
            lines.append(f"• [{d['kind']}] {d['detail']}")
    else:
        inv = [c for c in plan_checks if c.get("invalidation_hit")]
        lines.append("No material deviation"
                     + (f"; {len(inv)} invalidation hit(s) pending"
                        if inv else " — quiet check"))
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


def _track_sig(deviations: list) -> str | None:
    """Episode-scoped material signature — sorted categorical sig keys
    (kind+sid+ticker+band). Same material set -> same sig -> throttled;
    any change (new/worse/resolved-then-recurring) -> new sig -> fire."""
    if not deviations:
        return None
    keys = sorted(d["sig"] for d in deviations)
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()[:12]


def run_track(a, log) -> int:
    data_dir = Path(a.data).expanduser()
    state_dir = Path(a.state_dir).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    day = _ict_today()
    now_ict = datetime.now(timezone.utc) + timedelta(hours=7)
    slot = a.slot or ("midday" if now_ict.hour < 14 else "close")

    records = sa.journal_read(state_dir)
    folded = sa._fold_journal(records)
    existing_ids = {r.get("journal_id") for r in records}
    positions = _tracked_positions(folded)
    intraday_dir = Path(data_dir) / "set_intraday"

    # top up the archive: tracked names + index conditioners
    fetch_syms = []
    for p in positions:
        ys = _yahoo_symbol(p["ticker"])
        if ys not in fetch_syms:
            fetch_syms.append(ys)
    for ys in TRACK_INDEX_SYMBOLS:
        if ys not in fetch_syms:
            fetch_syms.append(ys)
    if a.dry_run or a.no_fetch:
        refresh = {"skipped": ("dry-run" if a.dry_run else "--no-fetch")
                   + " — archive as-is"}
    else:
        refresh = _refresh_intraday(data_dir, fetch_syms, log)

    regime = regime_postclose(data_dir, day)
    rows, mark_records = [], []
    for pos in positions:
        sess = _intraday_session(intraday_dir, pos["ticker"], day)
        row = _position_track_row(pos, sess, data_dir)
        rows.append(row)
        mark_records.append({
            "date": day, "strategy_id": pos["strategy_id"],
            "ticker": pos["ticker"], "slot": slot,
            "mark_ts": sess.get("mark_ts"),
            "close": sess.get("mark"),
            "source": "set_intraday_1h" if sess.get("mark")
                      else "unmarked"})

    pos_devs = _position_deviations(rows, regime)
    plan_checks, plan_devs = _track_plan_checks(
        positions, records, regime, day)
    deviations = pos_devs + plan_devs
    material = bool(deviations)
    sig = _track_sig(deviations)

    loop = load_loop_state(state_dir)
    track_state = loop.setdefault("track", {})
    last_sig = ((track_state.get("alert") or {}).get("sig"))
    fire = material and sig != last_sig
    body = track_text(day, slot, rows, plan_checks, deviations, regime)
    title = (f"SET intraday track {day} {slot} — "
             f"{len(deviations)} material deviation(s)")
    idem = "daily-track:" + day + ":" + slot + ":" + (sig or "quiet")

    results = {"slot": slot, "n_positions": len(rows),
               "n_fresh": sum(1 for r in rows if r.get("fresh")),
               "plan_checks": len(plan_checks),
               "deviations": deviations,
               "material": material, "sig": sig,
               "alert_fire": fire}
    if not a.dry_run:
        rec = track_record(day, slot, rows, plan_checks, deviations,
                           material, refresh, regime.get("as_of"))
        if rec["journal_id"] in existing_ids:
            results["journal_appended"] = 0
            log(f"track {day}:{slot} journal record exists — "
                "first run wins (marks/publish still evaluated)")
        else:
            sa.journal_append(state_dir, rec)
            records = records + [rec]
            results["journal_appended"] = 1
        # marks.jsonl is append-only — skip rows already landed verbatim
        # (same bar -> same mark_ts) so manual reruns don't duplicate.
        seen = set()
        mp = state_dir / "marks.jsonl"
        if mp.exists():
            for ln in mp.read_text().splitlines():
                try:
                    m = json.loads(ln)
                except ValueError:
                    continue
                seen.add((m.get("date"), m.get("strategy_id"),
                          m.get("ticker"), m.get("slot"),
                          m.get("mark_ts"), m.get("close"),
                          m.get("source")))
        fresh_marks = [m for m in mark_records
                       if (m["date"], m["strategy_id"], m["ticker"],
                           m["slot"], m.get("mark_ts"), m.get("close"),
                           m.get("source")) not in seen]
        results["marks_appended"] = len(fresh_marks)
        sa.marks_append(state_dir, fresh_marks)
        if fire:
            if not a.no_tg:
                # market consolidation: reply under the day's 08:45
                # brief anchor (reply-chain; market topic when enabled)
                anch = _market_anchor(loop, day)
                results["chabagold"] = _tg_send(
                    body, reply_to=anch.get("message_id"),
                    thread_id=market_topic_id())
                log(f"chabagold: {results['chabagold']}")
            if not a.no_publish:
                try:
                    results["publish"] = publish_event(
                        title, body[:3500], idem, dry_run=False,
                        meta_extra={"deviations": [
                            d["detail"] for d in deviations[:10]],
                            "slot": slot,
                            "market_anchor":
                                (_market_anchor(loop, day)
                                 .get("message_id"))},
                        freshness={"kind": "live", "as_of": day},
                        sources=["set_intraday_1h", "yahoo-1h"],
                        parent=f"daily-brief-{day}")
                except Exception as e:
                    results["publish_error"] = str(e)
                    log(f"publish FAILED: {e}")
            track_state["alert"] = {"sig": sig, "at": _now_iso(),
                                    "day": day, "slot": slot,
                                    "n_deviations": len(deviations)}
        elif material:
            results["publish"] = ("throttled — unchanged material "
                                  "deviation set")
            results["chabagold"] = "skipped — unchanged material set"
        else:
            results["publish"] = "skipped — no material deviation"
            track_state["alert"] = None
        marks_overlay = sa.overlay_marks(
            eod_marks_for_positions(records, data_dir), state_dir,
            regime.get("as_of"))
        if not a.no_wiki:
            try:
                results["wiki"] = push_journal_wiki(records,
                                                    marks_overlay, loop)
            except Exception as e:
                results["wiki_error"] = str(e)
                log(f"wiki push FAILED: {e}")
        track_state[f"{day}:{slot}"] = {
            "at": _now_iso(), "positions": len(rows),
            "fresh": results["n_fresh"],
            "deviations": len(deviations),
            "material": material, "sig": sig,
            "refresh_errors": sum(
                1 for v in (refresh or {}).values()
                if isinstance(v, dict) and v.get("error"))}
        save_loop_state(state_dir, loop)
    else:
        log("dry-run: no journal/marks/refresh/publish/tg/wiki writes")

    print(json.dumps({"mode": "track", "date": day,
                      "regime_as_of": regime.get("as_of"),
                      "positions": rows,
                      "plan_checks": plan_checks,
                      **results}, indent=2, ensure_ascii=False))
    return 0
