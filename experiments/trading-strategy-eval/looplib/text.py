from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from .radar import RADAR_CARD_SECTORS, _jump_tag, _vi_tag
from .util import WIKI_JOURNAL_URL, _pct, _pp
from strategies._common import _plan_is_passive, _plan_sort_key


# SET session anchors (session_intraday_baseline.py verified calendar,
# ICT=UTC+7): pre-open 09:30, continuous open ~10:00, lunch 12:30-13:30,
# afternoon ~14:30, close auction 16:30-16:40.
SESSION = {"preopen": "09:30", "open": "~10:00", "lunch": "12:30-13:30",
           "pm": "~14:30", "close_auction": "16:30-16:40"}


def brief_text(day: str, plans: list[dict], regime: dict,
               n_open: int, errors: list[str],
               shadow_lines: list | None = None,
               trigger_lines_: list | None = None,
               sector: dict | None = None) -> str:
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    lines = [f"SET daily brief — {day} (pre-open {SESSION['preopen']} ICT)",
             f"Regime: SET {s.get('close', '—')} "
             f"(mom6 {_pct(s.get('mom6_126d'))}, 6m "
             f"{_pct(s.get('regime6m'))}) | USDTHB mom6m "
             f"{_pct(m.get('thb_mom6m'))} | MAI {m.get('px', '—')} vs "
             f"SMA200 {_pct(m.get('dist_sma200'))}",
             f"Plans — {len(plans)} active strategies, {n_open} open "
             "journal positions:"]
    for p in sorted(plans, key=_plan_sort_key):
        lines.append(f"• {p['god']} — {p['what']}")
        lines.append(f"  when: {p['when']}")
        lines.append(f"  why: {p['why']}")
        lines.append(f"  invalidation: {p['invalidation']}")
    if shadow_lines:
        lines.append("Shadow book (counterfactual — NOT real "
                     "positions):")
        for ln in shadow_lines:
            lines.append("• " + ln)
    if trigger_lines_:
        lines.append("Distance to trigger:")
        for ln in trigger_lines_:
            lines.append("• " + ln)
    if sector:
        lines.append("Sector radar (sector-mom12 top-tercile × "
                     f"buy-zone, screen {sector.get('screen_date')}, "
                     f"groups: {sector.get('groups_src') or '?'}):")
        if sector.get("counter_regime"):
            lines.append("• counter-regime (SET 6m "
                         f"{_pct(sector.get('regime6m'))}) — size small")
        for p in sector.get("picks") or []:
            names = " · ".join(
                f"{n['t']}{_vi_tag(n)}{_jump_tag(n)}"
                + ("" if n.get("zone") == "BUY_ZONE"
                   and n.get("src") == "screen"
                   else "[" + "·".join(
                       x for x in (
                           None if n.get("src") == "screen"
                           else n.get("src"),
                           n.get("zone")) if x) + "]")
                + f" px {n['px']} bid {n['bid_near']}"
                f"/deep {n['bid_deep']}" for n in p["names"])
            lines.append(f"• {p['sector']}: {names}")
        if sector.get("no_candidate"):
            lines.append("• no screen candidate: "
                         + ", ".join(sector["no_candidate"]))
    if errors:
        lines.append("DATA WARNINGS: " + "; ".join(errors))
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)


# --- two-tier brief: slim TG card (V2, card
# trading-tg-report-trendline-integration) ---------------------------------
#
# brief_text stays the FULL detail body (kept in loop_state + the wiki
# journal plan table carries the same 4 fields per strategy). The
# TG-facing message is brief_card_text: <=8 lines — one plain-language
# regime sentence, only actionable/non-flat plans expanded, flats
# collapsed to a count + journal link. NO-OP days still post (never
# silence); a quiet day simply renders slim.

BRIEF_CARD_MAX_ACTIONABLE = 5


def _regime_sentence(regime: dict) -> str:
    """One plain-language regime line for the slim TG card."""
    s = regime.get("set") or {}
    m = regime.get("mai") or {}
    parts = []
    r6 = s.get("regime6m")
    if r6 is not None:
        parts.append(f"SET {'uptrend' if r6 > 0 else 'downtrend'} "
                     f"(6m {_pct(r6)})")
    m6 = s.get("mom6_126d")
    if m6 is not None:
        parts.append(f"126d {_pct(m6)}")
    mai = m.get("dist_sma200")
    if mai is not None:
        parts.append("MAI " + ("above" if mai > 0 else "below")
                     + f" SMA200 ({_pct(mai)})")
    thb = m.get("thb_mom6m")
    if thb is not None:
        parts.append(f"USDTHB 6m {_pct(thb)}")
    return "; ".join(parts) if parts else "regime inputs unavailable"


def brief_card_text(day: str, plans: list[dict], regime: dict,
                    n_open: int, errors: list[str],
                    sector: dict | None = None,
                    extra_lines: list | None = None,
                    max_actionable: int = BRIEF_CARD_MAX_ACTIONABLE
                    ) -> str:
    """The <=9-line TG card. Worst case: 1 regime + 5 actionable +
    1 flats/link + 1 radar + 1 data-warning = 9 lines. extra_lines
    (market consolidation: screen + news sections) insert before the
    footer; max_actionable shrinks the plan list for the caption
    budget."""
    actionable = sorted((p for p in plans if not _plan_is_passive(p)),
                        key=lambda p: p["god"])
    passive = [p for p in plans if _plan_is_passive(p)]
    lines = [f"SET brief {day} — {_regime_sentence(regime)}"]
    shown = actionable[:max_actionable]
    for p in shown:
        tail = f" | when: {p['when']}" \
            if p.get("when") not in (None, "", "n/a") else ""
        lines.append(f"• {p['god']} — {p['what']}{tail}")
    extra = len(actionable) - len(shown)
    if extra_lines:
        lines.extend(extra_lines)
    note = f"{len(passive)} flat/passive plans, {n_open} open positions"
    if extra:
        note += f", +{extra} actionable in journal"
    lines.append(f"{note} — full detail: {WIKI_JOURNAL_URL}")
    if sector and sector.get("picks"):
        parts = []
        for p in sector["picks"][:RADAR_CARD_SECTORS]:
            n = p["names"][0]
            parts.append(f"{p['sector']} {n['t']}@{n['bid_near']}"
                         f"{_jump_tag(n)}")
        cr = " counter-regime" if sector.get("counter_regime") else ""
        lines.append("🎯 radar" + cr + ": " + " · ".join(parts))
    if errors:
        lines.append("DATA WARNINGS: " + "; ".join(errors))
    return "\n".join(lines)


def reconcile_text(day: str, marks_summary: dict, plan_checks: list,
                   closures: list, deviations: list,
                   scoreboard: dict, shadow: dict | None = None,
                   bridge_activity: dict | None = None) -> str:
    src_s = ", ".join(f"{k}×{v}" for k, v in sorted(
        (marks_summary.get("src") or {}).items()))
    lines = [f"SET daily reconcile — {day} (post-close)",
             f"Marks: {marks_summary.get('marked', 0)} positions marked "
             f"({marks_summary.get('stale', 0)} stale/unmarked"
             + (f"; src {src_s}" if src_s else "") + ")"]
    for c in closures:
        net = c.get("net_pct")
        lines.append(
            f"• closed {c.get('ticker') or c.get('journal_id')}: "
            f"{c.get('outcome_class')} net "
            f"{_pct(net / 100) if net is not None else '—'}"
            f" ({c.get('attribution')})")
    for d in deviations:
        lines.append(f"• DEVIATION {d}")
    if not closures and not deviations:
        lines.append("No closures or plan deviations — all plans held.")
    sb = scoreboard.get("strategies") or {}
    if sb:
        lines.append("Scoreboard:")
        for sid, st in sb.items():
            mean_net = st.get("mean_net_pct")
            excess = st.get("excess_mean_pp")
            lines.append(
                f"• {st.get('god') or sid}: {st.get('closed', 0)} closed "
                f"({st.get('open', 0)} open), hit "
                f"{st.get('hit_rate_pct', '—')}%, mean net "
                f"{_pct(mean_net / 100) if mean_net is not None else '—'}, "
                f"excess {_pp(excess) if excess is not None else '—'}")
    sh = shadow or {}
    if sh.get("books") or sh.get("bridges"):
        lines.append("Shadow book (counterfactual):")
        for key, b in (sh.get("books") or {}).items():
            tot = b.get("total_ret_pct")
            day_ret = b.get("day_ret_pct")
            extra = ""
            if b.get("n_groups") is not None:
                extra = f", {b['n_groups']} groups"
            lines.append(
                f"• {key}: nav {b.get('nav')} "
                f"({_pct(tot / 100) if tot is not None else '—'} "
                f"since {b.get('inception') or '?'}, day "
                f"{_pct(day_ret / 100) if day_ret is not None else '—'}"
                f"{extra})"
                + (f" [marks {b['mark_src']}]"
                   if b.get("mark_src") else ""))
        for sid, br in (sh.get("bridges") or {}).items():
            unrl = br.get("unrealized_pct") or []
            unrl_s = f", unrealized {unrl[-1]:+.2f}%" \
                if unrl else ""
            lines.append(
                f"• bridge {sid}: {br.get('open', 0)} open / "
                f"{br.get('closed', 0)} closed, hit "
                f"{br.get('hit_rate_pct', '—')}%, mean net "
                f"{_pct(br['mean_net_pct'] / 100) if br.get('mean_net_pct') is not None else '—'}"
                f"{unrl_s}")
    ba = bridge_activity or {}
    for f in ba.get("filled") or []:
        lines.append(
            f"• bridge filled {f.get('strategy_id')} "
            f"{f.get('instrument')} @ {f.get('entry_px')} "
            f"({f.get('fill')})")
    for x in ba.get("exits") or []:
        lines.append(
            f"• bridge exited {x.get('strategy_id')} "
            f"{x.get('instrument')}: {x.get('exit_reason')} net "
            f"{_pct(x['net_pct'] / 100) if x.get('net_pct') is not None else '—'}")
    lines.append(f"Journal: {WIKI_JOURNAL_URL}")
    return "\n".join(lines)
