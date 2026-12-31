#!/usr/bin/env python3
"""set_dist_climax_scan.py — daily DIST_CLIMAX scanner over the SET
manipulation catalog (card DEV-3208, study KNB-3124).

Signal (validated on 10y bars, 868 tier-2 names, n=7,009 events):

  DIST_CLIMAX : vol >= 8x trailing-20d median volume
                + close in bottom half of day's (high-low) range
                + close > 50% above the 120d closing low
  LATE variant: + runup > 100% + >=2 prior dist_climax events in 60d
                (2023+ subset: n=160, med60 -22.3%, med120 -30.0%)
  HIGH tier   : scriptless-held >= 95% (manip_catalog_enriched.csv)
                sharpens both variants (2023+ med60 -17.0% vs -13.1%;
                LATE&scriptless n=24 med60 -24.3% med120 -32.1%)

Cooldown guidance (backtest round 2): the markdown does NOT normalize
within 120 trading days in 2022/2023+ regimes (median fwd120 ~ -21%);
treat flagged names as unbuyable for ~120 trading days, regime-gated.

Regime gate (from the same study): the signal whipsaws during market-wide
climax manias (2020-21: fwd-60d median ~0%). Gate = fewer than
REGIME_MAX_EVENTS climax events across the scanned universe in the
trailing REGIME_WINDOW_DAYS — computed from accumulated state, so early
runs are cold (gate passes until state builds).

Universe: top --top N rows of
experiments/trading-strategy-eval/set_manip_catalog.csv by manip_score
(default 100 — the names that matter; 868 daily 6mo fetches would be
needless Yahoo load).

Semantics: this is an EXIT/AVOID signal, not a buy signal. Every long-side
variant of these names lost money in the backtest; the edge is recognizing
distribution early. Actions: dated report + board comment on NEW events
only (state-deduped), tracker card heartbeat every run.

Outputs:
  docs/reports/set-dist-climax-<date>.{json,md}  (committed via
     scripts/trading/set/set-dist-climax-commit.sh in the job chain)
  board-api /comment on tracker card set-dist-climax-tracker

State: data/set_dist_climax/state.json (gitignored, exec checkout only).

Usage:
  .venv/bin/python live/set_dist_climax_scan.py            # normal run
  .venv/bin/python live/set_dist_climax_scan.py --no-board # dry, no board
  .venv/bin/python live/set_dist_climax_scan.py --top 40 --root /path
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
CATALOG = (REPO / "experiments" / "trading-strategy-eval"
           / "set_manip_catalog.csv")
ENRICHED = (REPO / "experiments" / "trading-strategy-eval"
            / "set_manip_catalog_enriched.csv")

sys.path.insert(0, str(EXP / "live"))
import set_anomaly_scan as sas  # noqa: E402  (reuse board-api helpers)

ICT = timezone(timedelta(hours=7))
YH = "https://query1.finance.yahoo.com/v8/finance/chart/{}.BK"

VOLR_MIN = 8.0          # volume / 20d median
RUNUP_MIN = 0.50        # close vs 120d closing low
LATE_RUNUP_MIN = 1.00   # >100%
LATE_PRIOR_MIN = 2      # prior climaxes in 60d
PRIOR_WINDOW_D = 60
REGIME_WINDOW_DAYS = 7
REGIME_MAX_EVENTS = 15  # trailing-7d universe climax count gate
STATE_KEEP_DAYS = 90
FETCH_SLEEP_S = 0.05
SCRIPTLESS_MIN = 95.0   # sh_percent_scriptless >= this -> HIGH tier


def load_catalog(path, top):
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                rows.append((r["sym"], float(r["manip_score"])))
            except (KeyError, ValueError):
                continue
    rows.sort(key=lambda kv: -kv[1])
    return dict(rows[:top])


def load_scriptless(path):
    """sym -> sh_percent_scriptless from the enriched catalog (may be
    missing/NaN for names settfex had no shareholder data for)."""
    out = {}
    try:
        with open(path, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    v = float(r.get("sh_percent_scriptless") or "nan")
                except ValueError:
                    continue
                if v == v:  # not NaN
                    out[r["sym"]] = v
    except OSError:
        pass
    return out


def fetch_bars(symbol, rng="6mo"):
    """-> DataFrame-like list of dicts (date, open, high, low, close,
    volume) or None. Raw close, consistent with study bars."""
    url = f"{YH.format(symbol)}?range={rng}&interval=1d"
    try:
        req = urllib.request.Request(url, headers=sas.UA)
        j = json.load(urllib.request.urlopen(req, timeout=20))
        res = j["chart"]["result"][0]
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]
        rows = []
        for i, t in enumerate(ts):
            c = q["close"][i]
            if c is None:
                continue
            rows.append({
                "date": pd_ts(t),
                "open": q["open"][i], "high": q["high"][i],
                "low": q["low"][i], "close": c,
                "volume": q["volume"][i] or 0,
            })
        return rows
    except Exception:
        return None


def pd_ts(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc) \
        .astimezone(ICT).date().isoformat()


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _climax_at(rows, i):
    """Climax flag for rows[i] using only prior bars (no lookahead)."""
    r = rows[i]
    c, h, l, v = r["close"], r["high"], r["low"], r["volume"]
    if c is None or h is None or l is None or not v:
        return False
    vols = [x["volume"] for x in rows[max(0, i - 19):i + 1]
            if x["volume"]]
    if len(vols) < 15:
        return False
    med = _median(vols)
    if not med:
        return False
    pos = (c - l) / (h - l) if h and h > l else 0.5
    closes = [x["close"] for x in rows[max(0, i - 120):i + 1]
              if x["close"]]
    if len(closes) < 60:
        return False
    return (v / med >= VOLR_MIN and pos < 0.5
            and c / min(closes) - 1 > RUNUP_MIN)


def evaluate(rows):
    """rows: ascending daily bars. Return event dict or None for today."""
    if len(rows) < 25:
        return None
    i = len(rows) - 1
    today = rows[i]
    c = today["close"]
    if not _climax_at(rows, i):
        return None
    # prior climaxes inside the fetched window (last 60 sessions) — works
    # from day one, no dependence on accumulated state
    prior = sum(1 for j in range(max(0, i - PRIOR_WINDOW_D), i)
                if _climax_at(rows, j))
    vols = [x["volume"] for x in rows[i - 20:i] if x["volume"]]
    volr = today["volume"] / _median(vols) if vols else 0
    h, l = today["high"], today["low"]
    pos = (c - l) / (h - l) if h and h > l else 0.5
    closes = [x["close"] for x in rows[-120:] if x["close"]]
    runup = c / min(closes) - 1 if closes else 0
    late = runup > LATE_RUNUP_MIN and prior >= LATE_PRIOR_MIN
    return {"date": today["date"], "close": round(c, 4),
            "volume": today["volume"], "volr": round(volr, 1),
            "pos_in_range": round(pos, 2), "runup120": round(runup, 2),
            "prior_climaxes_60d": prior, "kind": "LATE" if late
            else "DIST_CLIMAX"}


def load_state(path):
    try:
        st = json.loads(Path(path).read_text())
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {"events": [], "runs": []}


def save_state(path, state):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    cutoff = (date.today() - timedelta(days=STATE_KEEP_DAYS)) \
        .isoformat()
    state["events"] = [e for e in state.get("events", [])
                       if e.get("date", "") >= cutoff]
    # dedupe by (symbol,date) — pre-fix runs appended duplicates
    dedup = {}
    for e in state["events"]:
        dedup[(e.get("symbol"), e.get("date"))] = e
    state["events"] = list(dedup.values())
    state["runs"] = state.get("runs", [])[-30:]
    p.write_text(json.dumps(state, indent=1))


def regime_ok(state, today_iso):
    """Trailing-7d climax-event count across scanned universe < max."""
    cutoff = (date.fromisoformat(today_iso)
              - timedelta(days=REGIME_WINDOW_DAYS)).isoformat()
    n = sum(1 for e in state.get("events", [])
            if e.get("date", "") >= cutoff)
    return n < REGIME_MAX_EVENTS, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(EXP))
    ap.add_argument("--top", type=int, default=100)
    ap.add_argument("--catalog", default=str(CATALOG))
    ap.add_argument("--enriched", default=str(ENRICHED))
    ap.add_argument("--state", default=None)
    ap.add_argument("--report-dir", default=None)
    ap.add_argument("--no-board", action="store_true")
    args = ap.parse_args()

    exp = Path(args.root)
    data = exp / "data"
    state_path = args.state or (data / "set_dist_climax" / "state.json")
    report_dir = args.report_dir or (REPO / "docs" / "reports")
    state = load_state(state_path)

    catalog = load_catalog(args.catalog, args.top)
    scriptless = load_scriptless(args.enriched)
    syms = sorted(catalog)
    print(f"catalog top-{args.top}: {len(syms)} symbols", file=sys.stderr)

    events, fails = [], []
    t0 = time.time()
    for i, sym in enumerate(syms):
        rows = fetch_bars(sym)
        if not rows:
            fails.append(sym)
        else:
            ev = evaluate(rows)
            if ev:
                ev["symbol"] = sym
                ev["score"] = catalog.get(sym)
                sp = scriptless.get(sym)
                if sp is not None:
                    ev["scriptless_pct"] = round(sp, 1)
                    if sp >= SCRIPTLESS_MIN:
                        ev["tier"] = "HIGH"
                events.append(ev)
        if i % 25 == 0:
            print(f"scan {i}/{len(syms)}", file=sys.stderr)
        time.sleep(FETCH_SLEEP_S)
    print(f"scan done in {time.time()-t0:.0f}s: {len(events)} events, "
          f"{len(fails)} fetch fails", file=sys.stderr)

    today = date.today().isoformat()
    ok, regime_n = regime_ok(state, today)

    # dedupe vs already-recorded events (same symbol+date)
    seen = {(e.get("symbol"), e.get("date"))
            for e in state.get("events", [])}
    new_events = [e for e in events
                  if (e["symbol"], e["date"]) not in seen]

    report = {
        "date": today, "generated_at": datetime.now(ICT).isoformat(),
        "universe": f"manip_catalog top-{args.top} by manip_score",
        "regime_gate": {"pass": ok, "trailing_7d_events": regime_n,
                        "max": REGIME_MAX_EVENTS},
        "events": events, "new_events": [e["symbol"] for e in new_events],
        "fetch_failures": fails,
    }
    rj = Path(report_dir) / f"set-dist-climax-{today}.json"
    rj.parent.mkdir(parents=True, exist_ok=True)
    rj.write_text(json.dumps(report, indent=1))
    rm = Path(report_dir) / f"set-dist-climax-{today}.md"
    rm.write_text(render_md(report))
    print(f"report -> {rj}", file=sys.stderr)

    # persist NEW events only — same (symbol,date) re-fires on weekends/
    # stale-bar days must not double-count the regime gate
    state["events"].extend(new_events)
    state["runs"].append({"date": today, "n_events": len(events),
                          "n_new": len(new_events), "regime_ok": ok})
    save_state(state_path, state)

    if args.no_board:
        return 0

    tracker = "set-dist-climax-tracker"
    col = sas._card_column(tracker)
    if col == "missing":
        body = {
            "id": tracker,
            "title": "SET dist-climax scanner — daily tracker (DEV-3208)",
            "column": "backlog",
            "note": ("Standing tracker for the set-dist-climax-scan daily "
                     "job (ssot.jobs set-dist-climax-scan, card "
                     "DEV-3208, study KNB-3124). Exit/avoid signal on the "
                     "manipulation catalog — never a buy signal. Tracker "
                     "only — do not dispatch."),
            "tags": ["trading-strategy-eval", "set", "anomaly-scan"],
            "from": "devin",
            "text": "auto-created by set-dist-climax-scan",
        }
        okc, msg = sas._post("/card", body)
        print(f"tracker create: {okc} {msg}", file=sys.stderr)
    # heartbeat comment every run
    sas._comment(tracker,
                 f"{today}: scanned {len(syms)} catalog names, "
                 f"{len(events)} climax events ({len(new_events)} new), "
                 f"regime_gate={'PASS' if ok else 'BLOCKED'} "
                 f"({regime_n} events/7d). Report: "
                 f"docs/reports/set-dist-climax-{today}.md")
    # evidence comment only for NEW events (spam guard)
    if new_events and ok:
        lines = [f"DIST_CLIMAX signals {today} "
                 f"(regime gate PASS, {regime_n}/7d events):"]
        for e in sorted(new_events, key=lambda x: -(x.get("score") or 0)):
            tier = "HIGH" if e.get("tier") == "HIGH" else "base"
            sp = e.get("scriptless_pct")
            sptxt = f" scriptless {sp:.0f}%" if sp is not None else ""
            lines.append(
                f"- {e['symbol']} [{e['kind']}/{tier}]{sptxt} close "
                f"{e['close']} volr {e['volr']}x runup120 "
                f"{e['runup120']:.0%} pos {e['pos_in_range']} prior60d "
                f"{e['prior_climaxes_60d']} score {e.get('score')}")
        lines.append("Exit/avoid signal only — backtest shows no profitable "
                     "long entry on these names (KNB-3124).")
        sas._comment(tracker, "\n".join(lines)[:3900])
    elif new_events and not ok:
        sas._comment(tracker,
                     f"{today}: {len(new_events)} climax events SUPPRESSED "
                     f"by regime gate ({regime_n} events in trailing 7d "
                     f">= {REGIME_MAX_EVENTS} — mania regime, signal "
                     "whipsaws per KNB-3124).")
    return 0


def render_md(rep):
    g = rep["regime_gate"]
    out = [f"# SET dist-climax scan — {rep['date']}", "",
           f"Universe: {rep['universe']}. Regime gate: "
           f"{'PASS' if g['pass'] else 'BLOCKED'} "
           f"({g['trailing_7d_events']}/{g['max']} events in 7d).", ""]
    if not rep["events"]:
        out.append("No climax events today.")
    for e in rep["events"]:
        tier = " [HIGH]" if e.get("tier") == "HIGH" else ""
        sp = e.get("scriptless_pct")
        sptxt = f" scriptless {sp:.0f}%" if sp is not None else ""
        out.append(f"- **{e['symbol']}** [{e['kind']}{tier}]{sptxt} "
                   f"close {e['close']} volr {e['volr']}x "
                   f"runup120 {e['runup120']:.0%} pos {e['pos_in_range']} "
                   f"prior60d {e['prior_climaxes_60d']}")
    out += ["", "Avoid window: ~120 trading days post-climax in "
                "2022/2023+ regimes (markdown does not normalize "
                "in-sample, KNB-3124 round 2)."]
    if rep["fetch_failures"]:
        out += ["", f"Fetch failures ({len(rep['fetch_failures'])}): "
                    + ", ".join(rep["fetch_failures"][:20])]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.exit(main())
