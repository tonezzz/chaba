#!/usr/bin/env python3
"""My-Funds-Portfolio wiki page updater — KAsset fund reconciliation.

Renders Tony's KAsset/KBank fund history page (Education:My-Funds-Portfolio
via board-api /lesson upsert) from kasset_summary.json, written by
kasset-recon.py. Posts ONLY when the rendered content changes — the
recon is event-driven (new trade emails), so revisions land when the
underlying data actually moves.

Inputs : $BANK_HARVEST_DIR/kasset_summary.json  (default ~/bank-harvest)
State  : $BANK_HARVEST_DIR/my_funds_state.json  (last posted sha1)

Cron: every 30m alongside the other bank jobs; self-throttles to no-op
when the summary is unchanged.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
TOPIC = "My-Funds-Portfolio"
HERE = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
SUMMARY = HERE / "kasset_summary.json"
STATE = HERE / "my_funds_state.json"


def baht(v):
    return f"{v:,.0f}" if v == v else "n/a"


def bank_cash():
    """Net cash across bank accounts from cash_positions.py's
    cash_summary.json (same BANK_HARVEST_DIR). None when absent —
    the Money map then omits the bank leg."""
    try:
        d = json.loads((HERE / "cash_summary.json").read_text())
        t = d.get("totals") or {}
        v = t.get("net_cash_thb", t.get("cash_thb"))
        return float(v) if v is not None else None
    except Exception:
        return None


def render(s):
    gen = s.get("generated", "?")
    ea, eb = s.get("era_a", {}), s.get("era_b", {})
    L = []
    p = L.append
    p("KAsset / KBank fund portfolio — reconciled trading history")
    p(f"_generated {gen} · sources: trade-confirm emails "
      f"(Hotmail+Gmail), KAsset statement PDFs, KBank statements_")
    p("")
    p("== Current positions (K PLUS / Wealth PLUS, 2024-) ==")
    latest = eb.get("latest") or {}
    as_of = eb.get("as_of") or "?"
    p(f"_as of statement {as_of}_")
    order = ["K-TREASURY", "K-WPBALANCED", "K-FIXED-A", "K-FIXEDPRO"]
    tot_val = tot_mv = 0.0
    if latest:
        p("{| class='wikitable'")
        p("|-")
        p("! fund !! units !! NAV !! value (฿) !! cost (฿) !! unrealized (฿)")
        tot_cost = tot_unr = 0.0
        for f in sorted(latest, key=lambda x: (order.index(x)
                                               if x in order else 99, x)):
            d = latest[f]
            tot_val += d["value"]
            tot_cost += d["cost"]
            tot_unr += d["unrealized"]
            p("|-")
            p(f"| {f} || {d['units']:,.0f} || {d['nav']:.4f} || "
              f"{baht(d['value'])} || {baht(d['cost'])} || "
              f"{d['unrealized']:+,.0f}")
        p("|-")
        p(f"| '''TOTAL''' || || || '''{baht(tot_val)}''' || "
          f"'''{baht(tot_cost)}''' || '''{tot_unr:+,.0f}'''")
        p("|}")
    exited = eb.get("exited") or {}
    if exited:
        p("Exited: " + ", ".join(
            f"{f} (last seen {m})" for f, m in sorted(exited.items())))
    mark = eb.get("mark") or {}
    if mark:
        mark_date = max(m["date"] for m in mark.values())
        p("")
        p(f"== Daily mark ({mark_date} — latest published NAV) ==")
        p("{| class='wikitable'")
        p("|-")
        p("! fund !! NAV !! marked value (฿) !! unrealized (฿)")
        tot_mu = 0.0
        for f in sorted(mark, key=lambda x: (order.index(x)
                                             if x in order else 99, x)):
            m = mark[f]
            tot_mv += m["value"]
            tot_mu += m["unrealized"]
            p("|-")
            p(f"| {f} || {m['nav']:.4f} || {baht(m['value'])} || "
              f"{m['unrealized']:+,.0f}")
        p("|-")
        p(f"| '''TOTAL''' || || '''{baht(tot_mv)}''' || "
          f"'''{tot_mu:+,.0f}'''")
        p("|}")
        p("_Same units/cost as the statement table above, revalued at "
          "today's NAV — intramonth drift vs the month-end statement._")

    # ---- in-transit settlement watch (kasset_summary.pending_settlements)
    ps = s.get("pending_settlements") or []
    open_ps = [r for r in ps
               if r.get("status") in ("pending", "awaiting_evidence")]
    if ps:
        p("")
        p("== In transit — orders awaiting settlement ==")
        if open_ps:
            pend = sorted((r for r in open_ps
                           if r.get("status") == "pending"),
                          key=lambda x: x.get("expected_settle") or "")
            await_ = sorted((r for r in open_ps
                             if r.get("status") != "pending"),
                            key=lambda x: x.get("expected_settle") or "")
            shown = pend + await_[:15]
            p("{| class='wikitable'")
            p("|-")
            p("! ordered !! type !! route !! amount (฿) !! expected !! "
              "biz days !! status")
            for r in shown:
                route = f"{r.get('from_fund')}→{r.get('to_fund')}"
                amt = (baht(r["amount_thb"])
                       if r.get("amount_thb") is not None else "n/a")
                dr = r.get("days_remaining")
                left = f"{dr:+d}" if dr is not None else "?"
                st = {"pending": "pending",
                      "awaiting_evidence": "awaiting confirm"}.get(
                          r.get("status"), r.get("status") or "?")
                p("|-")
                p(f"| {r.get('order_date')} || {r.get('type')} || "
                  f"{route} || {amt} || {r.get('expected_settle')} || "
                  f"{left} || {st}")
            p("|}")
            if len(open_ps) > len(shown):
                p(f"_…and {len(open_ps) - len(shown)} older orders "
                  "still awaiting evidence._")
            p("_biz days = Thai business days to expected settle "
              "(negative = past due, awaiting statement/confirm "
              "evidence); 'awaiting confirm' rows are past their "
              "expected settle — the monthly statement or next "
              "harvest will resolve them._")
        else:
            p("_Nothing in flight._")
        n_settled = sum(1 for r in ps if r.get("status") == "settled")
        if n_settled:
            p(f"_{n_settled} earlier orders auto-resolved via confirm "
              "email, bank credit, or statement unit delta._")
        # Money map: marked fund value + cash committed in-flight +
        # bank cash (cash_summary.json when present)
        in_transit = sum(r.get("amount_thb") or 0 for r in open_ps
                         if r.get("status") == "pending")
        bank = bank_cash()
        funds_val = tot_mv or tot_val
        parts = [f"funds ฿{baht(funds_val)}",
                 f"in-transit ฿{baht(in_transit)}"]
        if bank is not None:
            parts.append(f"bank ฿{baht(bank)}")
            total = funds_val + in_transit + bank
        else:
            total = funds_val + in_transit
        p(f"**Money map:** {' + '.join(parts)} = **฿{baht(total)}**")
        p("_approximate — statement units and cash balances are "
          "month-stale, so pending sell/switch legs can still sit "
          "inside the fund mark (possible overlap ~order amount)._")
    p("")
    p("== Settlement lag (KAsset T+n) ==")
    p("Units and cash settle on different clocks: redemption cash "
      "pays T+0 (money market) / T+2 (fixed income) / T+5 (Wealth "
      "PLUS — fund-of-funds, the longest; KAsset moved the WP family "
      "T+6→T+5 for orders from 1-Oct-2026, announcement 25-Sep-2026) "
      "while units move around T+1–2. Orders in the last days of a "
      "month straddle two statements — e.g. the Sep-2025 K-FIXED-A "
      "redemptions (฿800k ordered Sep-26/29/30) deducted units in the "
      "Sep snapshot but paid cash in Oct; the 23-Dec-2025 "
      "K-WPBALANCED redemption (฿214,659) deducted units in Dec, "
      "paid in Jan. That timing — not missing records — explains the "
      "recon residuals; every K PLUS order sends an ack email.")
    p("")
    p("Cash flows (bank-verified):")
    p(f"* Subscriptions paid in: ฿{baht(eb.get('subscriptions_paid', 0))}")
    p(f"* Redemptions received: ฿{baht(eb.get('redemption_proceeds', 0))}")
    p(f"* Realized P&L — redemptions ~฿{eb.get('redemption_realized', 0):+,.0f}"
      f" · fund switches ~฿{eb.get('switch_realized', 0):+,.0f}"
      f" (internal transfers)")
    p("")
    p("== Archive — K-Cyber Invest era (2011-2017) ==")
    p(f"Statement-anchored realized total: "
      f"**฿{ea.get('total_realized', 0):+,.0f}**"
      f" (~฿{ea.get('est_portion', 0):+,.0f} estimated on unconfirmed "
      f"flows at snapshot NAV)")
    funds = ea.get("funds") or {}
    if funds:
        p("{| class='wikitable'")
        p("|-")
        p("! fund !! realized (฿) !! end units !! auto-out (u) !! confs")
        for f in sorted(funds):
            d = funds[f]
            p("|-")
            p(f"| {f} || {d['realized']:+,.0f} || {d['end_units']:,.0f} || "
              f"{d['auto_out_units']:,.0f} || {d['n_confs']}")
        p("|}")
    p("")
    p("_Caveats: era-A est P&L assumes unconfirmed flows cost ≈ avg pool; "
      "KFI3MAF/KFI6MAQ realized=0 means unknown (positions predate email "
      "coverage); nonzero end_units = exit never captured. Full detail: "
      "`~/bank-harvest/kasset_recon_report.txt` on tony-dell._")
    return "\n".join(L) + "\n"


def post(body):
    payload = {"topic": TOPIC, "level": "working", "source": "chat",
               "format": "wikitext", "content": body}
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:
        print(f"post failed: {e}", file=sys.stderr)
        return {}


def main():
    if not SUMMARY.exists():
        print(f"SKIP no summary at {SUMMARY} — run kasset-recon.py first")
        return
    s = json.loads(SUMMARY.read_text())
    body = render(s)
    # hash content minus the volatile _generated timestamp — otherwise
    # every 30m recon run reposts an identical page
    h = hashlib.sha1(re.sub(r"_generated [^\n]+", "",
                            body).encode()).hexdigest()
    try:
        last = json.loads(STATE.read_text()).get("sha1")
    except Exception:
        last = None
    if h == last:
        print(f"states same ({s.get('generated')})")
        return
    res = post(body)
    if res:
        STATE.write_text(json.dumps({"sha1": h,
                                     "at": datetime.now().isoformat()}) + "\n")
        print(f"posted {TOPIC} <- {res}")
    else:
        print("post failed — state not updated")


if __name__ == "__main__":
    main()
