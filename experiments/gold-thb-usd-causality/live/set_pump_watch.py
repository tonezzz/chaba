#!/usr/bin/env python3
"""set_pump_watch.py — daily pump-watch brief (KNB-3124 follow-up).

Joins three forward-accumulating feeds into one alert surface:

  1. HOLDINGS x DIST_CLIMAX — any symbol in the live TNS position file
     (~/set-eval/set_positions_live.json) that fired a dist_climax event
     in the scanner state within the last CLIMAX_LOOKBACK_DAYS gets a
     HIGH flag: "exit/avoid — distribution regime" (the only proven
     edge from the KNB-3124 backtest).
  2. BIGLOT x CATALOG — symbols in the latest settrade_flow biglot file
     (block/big-lot trades) that are also in the manipulation catalog
     top-N: whale prints on pump names are a manipulation tell.
  3. SHORTSALES x CATALOG — catalog names with shortsales
     percent_volume >= SHORTSALE_PCT_MIN in the latest flow file.

Outputs:
  docs/reports/set-pump-watch-<date>.{json,md}  (committed via
     scripts/trading/set/set-pump-watch-commit.sh)
  board-api heartbeat comment on tracker set-pump-watch-tracker every run
  Telegram (ChabaGold via live/tg_send.py) ONLY when flags fire — a daily
     all-clear TG is noise.

  4. INSIDER90 — symbols in (holdings ∪ recent climax events) with a
     Form 59 executive SELL of common shares in the prior 90d, from
     data/set_insider_sells.json (built weekly by
     experiments/trading-strategy-eval/collect_form59_sells.py).
     Weak-but-real conditioner (KNB-3124 round 2: med120 -25.6% vs
     -21.0% when present) — INFO only, never HIGH alone.

State: none (fully derived from committed/data inputs each run).

Usage:
  .venv/bin/python live/set_pump_watch.py            # normal run
  .venv/bin/python live/set_pump_watch.py --no-board --no-tg
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]          # gold-thb-usd-causality/
REPO = EXP.parents[1]
DATA = EXP / "data"
HOME = Path.home()

sys.path.insert(0, str(EXP / "live"))
import set_anomaly_scan as sas  # noqa: E402  (board-api helpers)
import tg_send  # noqa: E402

ICT = timezone(timedelta(hours=7))
POSITIONS = HOME / "set-eval" / "set_positions_live.json"
FLOW_DIR = DATA / "settrade_flow"
CLIMAX_STATE = DATA / "set_dist_climax" / "state.json"
INSIDER_MAP = DATA / "set_insider_sells.json"
CATALOG = (REPO / "experiments" / "trading-strategy-eval"
           / "set_manip_catalog.csv")

CLIMAX_LOOKBACK_DAYS = 5     # sessions+weekend slack
CATALOG_TOP_N = 100
SHORTSALE_PCT_MIN = 20.0     # percent_volume threshold
INSIDER_LOOKBACK_DAYS = 90
TRACKER = "set-pump-watch-tracker"


def load_holdings(path):
    try:
        d = json.loads(Path(path).read_text())
    except Exception as e:
        print(f"pump-watch: positions unreadable: {e}", file=sys.stderr)
        return []
    out = []
    for acc in d.get("accounts", []):
        for p in acc.get("positions", []):
            t = p.get("ticker")
            if t and p.get("qty"):
                out.append({"ticker": t, "qty": p["qty"],
                            "mkt_value": p.get("mkt_value"),
                            "avg_cost": p.get("avg_cost"),
                            "mkt_price": p.get("mkt_price")})
    # dedupe by ticker (accounts are merged anyway)
    seen, dedup = set(), []
    for p in out:
        if p["ticker"] not in seen:
            seen.add(p["ticker"])
            dedup.append(p)
    return dedup


def load_catalog(path, top):
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append((r["sym"], float(r.get("manip_score") or 0)))
            except (KeyError, ValueError):
                continue
    rows.sort(key=lambda kv: -kv[1])
    return dict(rows[:top])


def latest_flow(flow_dir, feed):
    files = sorted(Path(flow_dir).glob(f"{feed}_*.jsonl"))
    if not files:
        return None, []
    f = files[-1]
    trade_date = f.stem.rsplit("_", 1)[-1]
    rows = []
    with open(f) as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return trade_date, rows


def load_insider_sells(path):
    """sym -> [sell dates] from set_insider_sells.json (may not exist
    until the weekly collector has run)."""
    try:
        d = json.loads(Path(path).read_text())
        return {s: sorted(ds) for s, ds in d.items() if ds}
    except Exception:
        return {}


def recent_climax_events(state_path, today, lookback_days):
    try:
        st = json.loads(Path(state_path).read_text())
    except Exception:
        return []
    cutoff = (date.fromisoformat(today)
              - timedelta(days=lookback_days)).isoformat()
    return [e for e in st.get("events", []) if e.get("date", "") >= cutoff]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-board", action="store_true")
    ap.add_argument("--no-tg", action="store_true")
    ap.add_argument("--positions", default=str(POSITIONS))
    ap.add_argument("--flow-dir", default=str(FLOW_DIR))
    ap.add_argument("--climax-state", default=str(CLIMAX_STATE))
    ap.add_argument("--catalog", default=str(CATALOG))
    ap.add_argument("--insider-map", default=str(INSIDER_MAP))
    ap.add_argument("--report-dir", default=None)
    args = ap.parse_args()

    today = date.today().isoformat()
    holdings = load_holdings(args.positions)
    catalog = load_catalog(args.catalog, CATALOG_TOP_N)
    climax_events = recent_climax_events(args.climax_state, today,
                                         CLIMAX_LOOKBACK_DAYS)
    climax_by_sym = {}
    for e in climax_events:
        climax_by_sym.setdefault(e.get("symbol"), []).append(e)

    flags = []

    # 1) holdings x climax
    for h in holdings:
        evs = climax_by_sym.get(h["ticker"])
        if evs:
            worst = max(evs, key=lambda e: e.get("volr") or 0)
            flags.append({
                "level": "HIGH", "kind": "held_dist_climax",
                "symbol": h["ticker"], "qty": h["qty"],
                "mkt_value": h["mkt_value"],
                "signal": worst["kind"], "signal_date": worst["date"],
                "close": worst["close"], "volr": worst["volr"],
                "runup120": worst["runup120"],
                "note": "held position fired distribution-climax — "
                        "exit/avoid signal (KNB-3124)",
            })

    # 2) biglot x catalog
    bd, biglot = latest_flow(args.flow_dir, "biglot")
    biglot_hits = []
    for r in biglot:
        sym = r.get("symbol")
        if sym in catalog:
            biglot_hits.append({"symbol": sym,
                                "score": catalog[sym],
                                "volume": r.get("volume"),
                                "value": r.get("value"),
                                "avg_price": r.get("avg_price")})
    for h in sorted(biglot_hits, key=lambda x: -x["score"])[:10]:
        flags.append({"level": "INFO", "kind": "catalog_biglot",
                      "symbol": h["symbol"], "manip_score": h["score"],
                      "volume": h["volume"], "value": h["value"],
                      "avg_price": h["avg_price"], "flow_date": bd,
                      "note": "block/big-lot trade on catalog name"})

    # 3) shortsales x catalog
    sd, shorts = latest_flow(args.flow_dir, "shortsales")
    ss_hits = []
    for r in shorts:
        sym = r.get("symbol")
        pv = r.get("percent_volume") or 0
        if sym in catalog and pv >= SHORTSALE_PCT_MIN:
            ss_hits.append({"symbol": sym, "score": catalog[sym],
                            "percent_volume": pv,
                            "volume": r.get("volume"),
                            "value": r.get("value")})
    for h in sorted(ss_hits, key=lambda x: -x["percent_volume"])[:10]:
        flags.append({"level": "INFO", "kind": "catalog_short_sale",
                      "symbol": h["symbol"], "manip_score": h["score"],
                      "percent_volume": round(h["percent_volume"], 1),
                      "volume": h["volume"], "value": h["value"],
                      "flow_date": sd,
                      "note": "short-sale share >= "
                              f"{SHORTSALE_PCT_MIN:.0f}% vol on catalog "
                              "name"})

    # 4) insider90 x (holdings + recent climax symbols)
    insider = load_insider_sells(args.insider_map)
    insider_syms = ({h["ticker"] for h in holdings}
                    | set(climax_by_sym))
    cutoff90 = (date.fromisoformat(today)
                - timedelta(days=INSIDER_LOOKBACK_DAYS)).isoformat()
    insider_hits = []
    for sym in sorted(insider_syms):
        ds = [d for d in insider.get(sym, []) if d >= cutoff90]
        if ds:
            insider_hits.append({"symbol": sym, "n_sells": len(ds),
                                 "last_sell": ds[-1]})
    for h in insider_hits[:10]:
        flags.append({"level": "INFO", "kind": "insider_sell_90d",
                      "symbol": h["symbol"], "n_sells": h["n_sells"],
                      "last_sell": h["last_sell"],
                      "note": "Form 59 executive sell(s) in prior 90d — "
                              "weak risk flag (KNB-3124 round 2)"})

    report = {
        "date": today, "generated_at": datetime.now(ICT).isoformat(),
        "holdings": [{"ticker": h["ticker"], "qty": h["qty"],
                      "mkt_value": h["mkt_value"]} for h in holdings],
        "climax_events_5d": climax_events,
        "flow": {"biglot_date": bd, "n_biglot": len(biglot),
                 "n_catalog_biglot": len(biglot_hits),
                 "shortsales_date": sd, "n_shortsales": len(shorts),
                 "n_catalog_ss": len(ss_hits)},
        "insider": {"map_symbols": len(insider),
                    "n_flagged": len(insider_hits)},
        "flags": flags,
        "n_high": sum(1 for f in flags if f["level"] == "HIGH"),
    }
    report_dir = Path(args.report_dir) if args.report_dir \
        else REPO / "docs" / "reports"
    rj = report_dir / f"set-pump-watch-{today}.json"
    rj.parent.mkdir(parents=True, exist_ok=True)
    rj.write_text(json.dumps(report, indent=1))
    rm = report_dir / f"set-pump-watch-{today}.md"
    rm.write_text(render_md(report))
    print(f"report -> {rj} ({len(flags)} flags, "
          f"{report['n_high']} HIGH)", file=sys.stderr)

    if args.no_board and args.no_tg:
        return 0

    if not args.no_board:
        _ensure_tracker()
        sas._comment(TRACKER,
                     f"{today}: {len(holdings)} holdings checked, "
                     f"{len(climax_events)} climax events/5d, "
                     f"biglot {bd} ({len(biglot_hits)} catalog hits), "
                     f"shortsales {sd} ({len(ss_hits)} catalog hits) → "
                     f"{len(flags)} flags ({report['n_high']} HIGH). "
                     f"Report: docs/reports/set-pump-watch-{today}.md")
        if flags:
            lines = [f"Pump-watch flags {today}:"]
            for f in flags[:15]:
                lines.append(f"- [{f['level']}] {f['kind']} {f['symbol']}"
                             + (f" qty {f['qty']}" if f.get("qty") else "")
                             + f" — {f['note']}")
            sas._comment(TRACKER, "\n".join(lines)[:3900])

    if not args.no_tg and flags:
        lines = [f"🚨 pump-watch {today} — {len(flags)} flags "
                 f"({report['n_high']} HIGH)"]
        for f in flags[:10]:
            tag = "🔴" if f["level"] == "HIGH" else "🟡"
            lines.append(f"{tag} {f['symbol']} {f['kind']}: {f['note']}")
        try:
            resp = tg_send.send_gold_bot("\n".join(lines))
            if resp is None:
                tg_send.send_relay(8919, "\n".join(lines),
                                   thread_id=287,
                                   project_id="gold-trade")
        except Exception as e:  # noqa: BLE001
            print(f"pump-watch tg failed: {e}", file=sys.stderr)
    return 0


def _ensure_tracker():
    if sas._card_column(TRACKER) == "missing":
        ok, msg = sas._post("/card", {
            "id": TRACKER,
            "title": "SET pump-watch — daily holdings/flow/climax brief",
            "column": "backlog",
            "note": ("Standing tracker for set-pump-watch (KNB-3124 "
                     "follow-up): held positions x dist_climax state, "
                     "settrade biglot/shortsales x manip catalog. TG "
                     "fires only on flags. Tracker only — do not "
                     "dispatch."),
            "tags": ["trading-strategy-eval", "set", "anomaly-scan"],
            "from": "devin",
            "text": "auto-created by set-pump-watch",
        })
        print(f"tracker create: {ok} {msg}", file=sys.stderr)


def render_md(rep):
    out = [f"# SET pump-watch — {rep['date']}", "",
           f"Holdings: {len(rep['holdings'])}. Climax events (5d): "
           f"{len(rep['climax_events_5d'])}. Flow: biglot "
           f"{rep['flow']['biglot_date']} ({rep['flow']['n_catalog_biglot']}"
           f" catalog hits), shortsales {rep['flow']['shortsales_date']} "
           f"({rep['flow']['n_catalog_ss']} catalog hits).", ""]
    if not rep["flags"]:
        out.append("No flags.")
    for f in rep["flags"]:
        out.append(f"- **[{f['level']}] {f['symbol']}** {f['kind']} — "
                   f"{f['note']}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main())
