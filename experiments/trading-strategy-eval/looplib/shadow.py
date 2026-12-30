from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import numpy as np
import pandas as pd
import shadow_alerts as sa  # noqa: E402
from .bridge import SHADOW_CARRY_DAYS, _is_open_bridge
from .intraday import _intraday_close
from .util import SHADOW_COST, _now_iso, _pct

PIT_CSV = "set_constituents_pit.csv"
SECTORS_CSV = "set_pit_sectors.csv"
PIT_STOCKS_SUB = "set_pit_stocks"

# Counterfactual books marked every reconcile. `variant` is the
# journal-visible label; the real strategy's gated ledger stays the
# scored record — these answer "what did flat cost / what would the
# ungated rule have done".
SHADOW_BOOKS = {
    "sector-mom12": {
        "variant": "ungated-regime6m",
        "desc": "top-tercile fine-sector book EW (group-balanced, "
                "members EW inside), NO regime6m gate — the ungated "
                "ledger variant of set-sector-paper",
    },
    "mai-dual-momentum": {
        "variant": "buyhold",
        "desc": "always-long MAI index — the opportunity cost of the "
                "strategy's flat periods",
    },
}


def _pit_intervals(data_dir: Path) -> dict:
    """{symbol: [(valid_from, valid_to), ...]} — union of SET50+SET100
    PIT membership intervals (set_constituents_pit.csv)."""
    p = Path(data_dir) / PIT_CSV
    out: dict[str, list] = {}
    if not p.exists():
        return out
    try:
        df = pd.read_csv(p, dtype=str)
    except Exception:
        return out
    for _, r in df.iterrows():
        if r.get("index") not in ("SET50", "SET100"):
            continue
        sym = str(r.get("symbol") or "").strip().upper()
        if not sym:
            continue
        out.setdefault(sym, []).append(
            (str(r.get("valid_from")), str(r.get("valid_to"))))
    return out


def _members_at(intervals: dict, datestr) -> set:
    ds = str(pd.Timestamp(datestr).date())
    return {s for s, ivs in intervals.items()
            if any(a <= ds <= b for a, b in ivs)}


def _sector_map(data_dir: Path) -> dict:
    """{symbol: fine sector} from set_pit_sectors.csv — current snapshot,
    the same bounded caveat the registered strategy carries."""
    p = Path(data_dir) / SECTORS_CSV
    out = {}
    if not p.exists():
        return out
    try:
        df = pd.read_csv(p, dtype=str)
    except Exception:
        return out
    for _, r in df.iterrows():
        sym = str(r.get("symbol") or "").strip().upper()
        if sym:
            out[sym] = str(r.get("sector") or "UNKNOWN").strip()
    return out


def sector_shadow_roster(data_dir: Path, groups: list,
                         asof) -> dict:
    """{group: [tickers]} — PIT members at `asof` classified into the
    top-tercile groups (fine level = set.or.th `sector` code)."""
    want = set(groups)
    if not want:
        return {}
    intervals = _pit_intervals(data_dir)
    sectors = _sector_map(data_dir)
    mem = _members_at(intervals, asof)
    roster: dict[str, list] = {g: [] for g in want}
    for t in mem:
        g = sectors.get(t)
        if g in roster:
            roster[g].append(t)
    return {g: sorted(ts) for g, ts in roster.items() if ts}


def _pit_stock_mark(data_dir: Path, intraday_dir: Path, ticker: str,
                    day: str) -> tuple[float | None, str | None]:
    """Best mark for a PIT member: today's set_intraday 1h close ->
    latest set_pit_stocks EOD close <= day (same priority as
    collect_marks)."""
    px, _src = _intraday_close(intraday_dir, ticker, day)
    if px is not None:
        return px, day
    p = Path(data_dir) / PIT_STOCKS_SUB / f"{ticker}.csv"
    if not p.exists():
        return None, None
    try:
        df = pd.read_csv(p, parse_dates=["date"])
        df = df[df["date"] <= pd.Timestamp(day)]
        if df.empty:
            return None, None
        v = float(df.iloc[-1]["close"])
        if not np.isfinite(v) or v <= 0:
            return None, None
        return v, str(df.iloc[-1]["date"].date())
    except Exception:
        return None, None


def _cal_between(cal, d0, d1) -> int:
    """Trading days in (d0, d1] on the SET calendar; huge on failure so
    callers treat unparseable dates as stale."""
    try:
        a, b = pd.Timestamp(d0), pd.Timestamp(d1)
        return int(((cal > a) & (cal <= b)).sum())
    except Exception:
        return 10 ** 6


def _drifted_weights(sb: dict) -> dict:
    """Current group weights = w0 * px/anchor (buy&hold drift between
    monthly rebalances), normalized to 1."""
    raw = {}
    for g, gs in (sb.get("groups") or {}).items():
        try:
            raw[g] = float(gs.get("w0") or 0.0) * \
                float(gs.get("px") or 1.0) / float(gs.get("anchor") or 1.0)
        except (TypeError, ValueError, ZeroDivisionError):
            raw[g] = 0.0
    tot = sum(raw.values())
    if tot <= 0:
        return {g: 0.0 for g in raw}
    return {g: v / tot for g, v in raw.items()}


def sector_shadow_step(loop: dict, data_dir: Path, day: str, cal,
                       ledger: dict | None, intraday_dir: Path,
                       log) -> tuple[dict, dict]:
    """Advance the ungated sector-mom12 shadow book to `day`'s marks.

    Holdings = the gated ledger's top-tercile `groups` (recorded even
    on regime-gated-off months — the ledger is the shared information
    set), group-balanced with members EW inside, PIT membership at the
    ledger decision date, NO regime6m gate. Rebalances when the ledger
    decision date advances; cost 0.15% x |dw| (sf.COST). Member marks:
    set_intraday today -> set_pit_stocks EOD -> carried <=
    SHADOW_CARRY_DAYS trading days (delisted names drop out of the EW
    mean, weights renormalize).
    """
    sid = "sector-mom12"
    variant = SHADOW_BOOKS[sid]["variant"]
    key = f"{sid}@{variant}"
    sb = loop.setdefault("shadow_book", {}).setdefault(key, {
        "strategy_id": sid, "variant": variant,
        "nav": 1.0, "inception": None, "as_of": None,
        "groups": {}, "member_marks": {},
        "last_ledger_date": None,
        "n_rebalances": 0, "turnover_cost_paid": 0.0,
        "last_day_ret": 0.0,
    })
    detail = {"variant": variant, "counterfactual": True,
              "desc": SHADOW_BOOKS[sid]["desc"]}
    if ledger is None:
        detail["note"] = "sector ledger missing — shadow stale"
        return sb, detail
    groups = [g for g in str(ledger.get("groups") or "").split("|") if g]
    led_date = ledger.get("date")
    first = sb.get("inception") is None
    if first:
        sb["inception"] = day
    if led_date and led_date != sb.get("last_ledger_date"):
        roster = sector_shadow_roster(data_dir, groups, led_date) \
            if groups else {}
        n = len(roster)
        old_w = _drifted_weights(sb)
        new_w = {g: 1.0 / n for g in roster} if n else {}
        to = sum(abs(new_w.get(g, 0.0) - old_w.get(g, 0.0))
                 for g in set(new_w) | set(old_w))
        if not first:
            sb["nav"] = float(sb["nav"]) * (1 - SHADOW_COST * to)
            sb["turnover_cost_paid"] = \
                float(sb.get("turnover_cost_paid") or 0.0) + to
        sb["n_rebalances"] = int(sb.get("n_rebalances") or 0) + 1
        new_groups = {}
        for g, members in roster.items():
            cur = sb["groups"].get(g) or {}
            new_groups[g] = {
                "w0": new_w[g], "anchor": cur.get("px", 1.0),
                "px": cur.get("px", 1.0), "members": members,
            }
        sb["groups"] = new_groups
        sb["last_ledger_date"] = led_date
        detail["rebalance"] = {"ledger_date": led_date, "n_groups": n,
                               "turnover": round(to, 4)}
    # daily member marks -> group returns -> NAV
    member_rets: dict[str, float] = {}
    n_marked = n_fresh = 0
    for gs in (sb.get("groups") or {}).values():
        for t in gs.get("members") or []:
            px, mdate = _pit_stock_mark(data_dir, intraday_dir, t, day)
            st = sb["member_marks"].get(t)
            fresh = bool(px) and mdate and \
                _cal_between(cal, mdate, day) <= SHADOW_CARRY_DAYS
            if not fresh:
                continue
            n_fresh += 1
            ret = 0.0
            if st and st.get("mark") and st.get("date") and \
                    mdate > st["date"]:
                try:
                    ret = px / float(st["mark"]) - 1
                except (TypeError, ValueError, ZeroDivisionError):
                    ret = 0.0
            if np.isfinite(ret):
                member_rets[t] = float(ret)
            if not st or not st.get("date") or mdate > st["date"]:
                sb["member_marks"][t] = {"mark": px, "date": mdate}
            n_marked += 1
    group_rets = {}
    for g, gs in (sb.get("groups") or {}).items():
        rets = [member_rets[t] for t in gs.get("members") or []
                if t in member_rets]
        group_rets[g] = float(np.mean(rets)) if rets else 0.0
    w = _drifted_weights(sb)
    port_ret = float(sum(w.get(g, 0.0) * group_rets.get(g, 0.0)
                         for g in (sb.get("groups") or {})))
    if not first:
        sb["nav"] = float(sb["nav"]) * (1 + port_ret)
    for g, gs in (sb.get("groups") or {}).items():
        gs["px"] = float(gs.get("px") or 1.0) * \
            (1 + group_rets.get(g, 0.0))
    # prune marks of members no longer in the roster (monthly churn)
    roster_set = {t for gs in (sb.get("groups") or {}).values()
                  for t in gs.get("members") or []}
    for t in list(sb.get("member_marks") or {}):
        if t not in roster_set:
            del sb["member_marks"][t]
    sb["last_day_ret"] = port_ret
    sb["as_of"] = day
    # persisted on the book (not just journal detail) so the TG
    # scoreboard/brief lines can surface which mark fed the NAV
    # (card tg-report-event-schema-freshness — mark_src was tracked
    # internally but never reached the text)
    sb["mark_src"] = ("set_intraday_1h -> set_pit_stocks EOD -> "
                      f"carry<={SHADOW_CARRY_DAYS}d")
    detail.update({
        "nav": round(float(sb["nav"]), 6),
        "day_ret_pct": round(port_ret * 100, 4),
        "total_ret_pct": round((float(sb["nav"]) - 1) * 100, 3),
        "inception": sb.get("inception"),
        "n_groups": len(sb.get("groups") or {}),
        "members_marked": n_marked, "members_fresh": n_fresh,
        "groups": {g: {"weight": round(w.get(g, 0.0), 4),
                       "day_ret_pct": round(group_rets.get(g, 0.0)
                                            * 100, 3),
                       "px": round(float(gs.get("px") or 1.0), 4)}
                   for g, gs in (sb.get("groups") or {}).items()},
        "n_rebalances": sb.get("n_rebalances"),
        "cost_model": "0.15% x |dw| at monthly rebalance (sf.COST)",
        "mark_src": sb["mark_src"],
    })
    return sb, detail


def mai_shadow_step(loop: dict, day: str, px) -> tuple[dict, dict]:
    """Always-long MAI shadow — marks the opportunity cost of the real
    strategy's flat periods. px = post-close MAI (intraday-overlaid)."""
    sid = "mai-dual-momentum"
    variant = SHADOW_BOOKS[sid]["variant"]
    key = f"{sid}@{variant}"
    sb = loop.setdefault("shadow_book", {}).setdefault(key, {
        "strategy_id": sid, "variant": variant,
        "nav": 1.0, "inception": None, "as_of": None,
        "last_px": None, "last_date": None, "last_day_ret": 0.0,
    })
    detail = {"variant": variant, "counterfactual": True,
              "desc": SHADOW_BOOKS[sid]["desc"],
              "instrument": "MAI index (mai.csv)", "weight": 1.0,
              "cost_model": "mark-only — no turnover"}
    first = sb.get("inception") is None
    if first:
        sb["inception"] = day
    day_ret = 0.0
    if px is not None:
        try:
            px = float(px)
        except (TypeError, ValueError):
            px = None
    if px is not None:
        if sb.get("last_px"):
            try:
                day_ret = px / float(sb["last_px"]) - 1
            except (TypeError, ValueError, ZeroDivisionError):
                day_ret = 0.0
            if not np.isfinite(day_ret):
                day_ret = 0.0
        if not first:
            sb["nav"] = float(sb["nav"]) * (1 + day_ret)
        sb["last_px"] = px
        sb["last_date"] = day
        sb["as_of"] = day
    sb["last_day_ret"] = day_ret
    # px arrives post-close intraday-overlaid when the 1h archive has
    # today's MAI bar, else the last mai.csv EOD close — name the mix
    sb["mark_src"] = "set_intraday_1h -> mai.csv EOD"
    detail.update({
        "nav": round(float(sb["nav"]), 6),
        "day_ret_pct": round(day_ret * 100, 4),
        "total_ret_pct": round((float(sb["nav"]) - 1) * 100, 3),
        "inception": sb.get("inception"),
        "last_px": sb.get("last_px"), "last_date": sb.get("last_date"),
        "mark_src": sb["mark_src"],
    })
    return sb, detail


def shadow_snapshot_record(sid: str, defn: dict | None, day: str,
                           detail: dict) -> dict:
    variant = detail.get("variant")
    return {
        "schema": sa.JOURNAL_SCHEMA,
        "journal_id": f"{sid}:{variant}:snapshot:{day}",
        "strategy_id": sid,
        "god": (defn or {}).get("name") or sid,
        "horizon": (defn or {}).get("primary_horizon"),
        "kind": "shadow-position", "as_of": day, "ticker": None,
        "action": "shadow-mark",
        "detail": {"shadow": detail},
        "status": "open", "outcome": None, "at": _now_iso(),
    }


# --- shadow scoreboard ------------------------------------------------------------

def shadow_scoreboard(folded: list, loop: dict,
                      marks: dict | None = None) -> dict:
    """Counterfactual scoreboard — book NAV snapshots + plan-bridge
    episodes. Kept OUT of compute_scoreboard on purpose."""
    books = {}
    for key in sorted(loop.get("shadow_book") or {}):
        sb = loop["shadow_book"][key]
        try:
            nav = float(sb.get("nav"))
        except (TypeError, ValueError):
            nav = None
        spec = SHADOW_BOOKS.get(sb.get("strategy_id")) or {}
        books[key] = {
            "strategy_id": sb.get("strategy_id"),
            "variant": sb.get("variant"), "desc": spec.get("desc"),
            "nav": round(nav, 6) if nav is not None else None,
            "inception": sb.get("inception"), "as_of": sb.get("as_of"),
            "total_ret_pct": round((nav - 1) * 100, 3)
            if nav is not None else None,
            "day_ret_pct": round(float(sb.get("last_day_ret") or 0)
                                 * 100, 3),
            "mark_src": sb.get("mark_src"),
        }
        if sb.get("strategy_id") == "sector-mom12":
            books[key]["n_groups"] = len(sb.get("groups") or {})
            books[key]["n_rebalances"] = sb.get("n_rebalances")
    per: dict[str, dict] = {}
    for r in folded:
        if r.get("kind") != "shadow-position":
            continue
        sh = (r.get("detail") or {}).get("shadow") or {}
        if sh.get("variant") != "plan-bridge":
            continue
        sid = r.get("strategy_id") or "?"
        st = per.setdefault(sid, {"open": 0, "closed": 0, "hits": 0,
                                  "misses": 0, "net_sum": 0.0, "n_net": 0,
                                  "unrealized": []})
        if r.get("status") == "open":
            st["open"] += 1
            try:
                ep = float(sh.get("entry_px"))
                mk = (marks or {}).get((sid, r.get("ticker")))
                if ep > 0 and mk:
                    st["unrealized"].append(
                        round((float(mk) / ep - 1) * 100, 3))
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            continue
        st["closed"] += 1
        net = (r.get("outcome") or {}).get("actual_net_return_pct")
        if net is None:
            continue
        st["n_net"] += 1
        st["net_sum"] += float(net)
        st["hits" if float(net) > 0 else "misses"] += 1
    bridges = {}
    for sid, st in per.items():
        n = st["n_net"]
        bridges[sid] = {
            "open": st["open"], "closed": st["closed"],
            "hit_rate_pct": round(st["hits"] / n * 100, 1) if n else None,
            "mean_net_pct": round(st["net_sum"] / n, 3) if n else None,
            "unrealized_pct": st["unrealized"][-3:] or None,
        }
    return {"books": books, "bridges": bridges}


def shadow_book_lines(loop: dict, folded: list) -> list:
    """One line per counterfactual book + open bridge count — the
    'FLAT days are measurement days' surface of the brief."""
    lines = []
    for key in sorted(loop.get("shadow_book") or {}):
        sb = loop["shadow_book"][key]
        try:
            nav = float(sb.get("nav"))
            nav_s = f"{nav:.4f}"
            tot = f"{(nav - 1) * 100:+.2f}%"
        except (TypeError, ValueError):
            nav_s, tot = "—", "—"
        day_s = _pct(sb.get("last_day_ret"))
        extra = ""
        if sb.get("strategy_id") == "sector-mom12":
            extra = f", {len(sb.get('groups') or {})} groups"
        lines.append(
            f"{sb.get('strategy_id')} [{sb.get('variant')}] — nav "
            f"{nav_s} ({tot} since {sb.get('inception') or '?'}, "
            f"day {day_s}{extra})"
            + (f" | marks {sb['mark_src']}"
               if sb.get("mark_src") else ""))
    n_open = sum(1 for r in folded if _is_open_bridge(r))
    if n_open:
        lines.append(f"plan-bridge positions open: {n_open} "
                     "(hypothetical next-open fills — journal "
                     "kind=shadow-position)")
    return lines


def shadow_summary_for_plan(loop: dict) -> dict:
    """{strategy_id: compact shadow snapshot} for plan detail."""
    out = {}
    for sb in (loop.get("shadow_book") or {}).values():
        sid = sb.get("strategy_id")
        try:
            nav = float(sb.get("nav"))
        except (TypeError, ValueError):
            nav = None
        out[sid] = {"variant": sb.get("variant"), "nav": nav,
                    "inception": sb.get("inception"),
                    "total_ret_pct": round((nav - 1) * 100, 3)
                    if nav is not None else None}
    return out
