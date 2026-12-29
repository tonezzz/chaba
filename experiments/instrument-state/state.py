#!/usr/bin/env python3
"""instrument-state — pilot engine (gold).

Computes a daily state snapshot for instrument `goldTHB`:

  state(dim, t) = clamp( autonomous(dim, t) + impulse_sum(dim, t) )

- autonomous(dim) comes from the data source named in dimensions.yaml
  (z-scored trailing windows, polarity per transform note)
- impulse_sum decays exponentially: delta * magnitude * confidence *
  0.5**(days/halflife); sources = event-store/*.jsonl matched against
  impulses.yaml signatures + manual impulses (source: tony)

Outputs:
  out/state-<date>.json   full snapshot (dims, contributions, gauges)
  stdout                  human-readable gauge summary
  --mddb                  also store snapshot into MDDB
                          `instrument-state` collection

stdlib + pyyaml + pandas only. No network unless --mddb.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = Path(__import__("os").environ.get(
    "INSTRUMENT_DATA",
    REPO / "experiments/gold-thb-usd-causality/data"))
EVENT_STORE = Path(__import__("os").environ.get(
    "INSTRUMENT_EVENTS",
    REPO / "experiments/event-store/events"))
OUT = HERE / "out"
ICT = timezone(timedelta(hours=7))

CONF = {"low": 0.4, "medium": 0.7, "high": 1.0}


def zscore(s: pd.Series, window: int) -> float:
    s = s.dropna()
    if len(s) < window // 2 or s.std() == 0:
        return 0.0
    tail = s.tail(window)
    return float((tail.iloc[-1] - tail.mean()) / tail.std())


def clamp(v: float) -> float:
    return max(-1.0, min(1.0, v))


def load_csv(name: str, **kw) -> pd.DataFrame:
    return pd.read_csv(DATA / name, **kw)


def autonomous_dims(reg: dict, asof: date) -> dict[str, dict]:
    """-> {dim: {value, detail}} autonomous (non-impulse) contributions."""
    out = {}

    xau = load_csv("xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
    xau = xau[xau.index.date <= asof]
    if len(xau) > 64:
        r20 = math.log(xau.iloc[-1] / xau.iloc[-21])
        r63 = math.log(xau.iloc[-1] / xau.iloc[-64]) if len(xau) > 64 else r20
        vol = xau.pct_change().tail(63).std() * math.sqrt(252) or 1e-9
        # momentum spread vol-scaled, then squashed to ~[-1,1]
        raw = (r20 - 0.5 * r63) / (vol * math.sqrt(20 / 252) + 1e-9)
        out["xauusd_trend"] = {"value": clamp(raw / 3.0),
                               "detail": f"r20={r20:+.1%} r63={r63:+.1%}"}

    thb = load_csv("usd_thb.csv", parse_dates=["date"]) \
        .set_index("date")["close"]
    thb = thb[thb.index.date <= asof]
    if len(thb) > 25:
        chg = thb.iloc[-1] / thb.iloc[-21] - 1.0
        raw = zscore(thb.pct_change().tail(252), 252)
        out["thb_fx"] = {"value": clamp(raw / 3.0),
                         "detail": f"20d={chg:+.2%} z={raw:+.2f}"}

    rr = load_csv("real10y.csv", parse_dates=["date"]) \
        .set_index("date")["close"]
    rr = rr[rr.index.date <= asof]
    if len(rr) > 60:
        raw = -zscore(rr, 252)  # high real yields -> negative for gold
        out["real_rate_proxy"] = {"value": clamp(raw / 3.0),
                                  "detail": f"real10y={rr.iloc[-1]:.2f}"}

    cot = load_csv("cot_gc.csv", parse_dates=["report_date"]) \
        .set_index("report_date")
    cot = cot[cot.index.date <= asof]
    if len(cot) > 60:
        net = cot["mm_long"] - cot["mm_short"]
        raw = zscore(net, 156)
        out["positioning_cot"] = {"value": clamp(raw / 3.0),
                                  "detail": f"mm_net={int(net.iloc[-1])} "
                                            f"z={raw:+.2f}"}

    gld = load_csv("gld_flows.csv", parse_dates=["date"]) \
        .set_index("date")["tonnes"]
    gld = gld[gld.index.date <= asof].dropna()
    if len(gld) > 60:
        d30 = gld.iloc[-1] - gld.iloc[-31]
        hist = (gld.iloc[::-1].rolling(30).sum()).dropna()
        raw = (d30 - hist.tail(252).mean()) / (hist.tail(252).std() + 1e-9)
        out["etf_flow"] = {"value": clamp(raw / 3.0),
                           "detail": f"GLD 30d={d30:+.1f}t z={raw:+.2f}"}

    try:
        ns = load_csv("news_sentiment_xau_hist.csv")
        datecol = ns.columns[0]
        valcol = [c for c in ns.columns if c != datecol][0]
        ns[datecol] = pd.to_datetime(ns[datecol])
        ns = ns[ns[datecol].dt.date <= asof].sort_values(datecol)
        if len(ns):
            v = float(ns[valcol].iloc[-1])
            out["sentiment_news"] = {
                "value": clamp(v if abs(v) <= 1 else math.tanh(v)),
                "detail": f"lexicon={v:+.3f} @ {ns[datecol].iloc[-1].date()}"}
    except Exception as e:
        print(f"warn: sentiment feed: {e}", file=sys.stderr)

    return out


def load_impulses(event_store: Path, since: date):
    """-> list of {type, dims:{dim:delta}, magnitude, confidence,
    halflife_days, source, valid_at, raw} from event-store jsonl."""
    import re
    sigs = yaml.safe_load((HERE / "impulses.yaml").read_text())["signatures"]
    imps = []
    for f in sorted(event_store.glob("*.jsonl")):
        cls = f.stem
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            ad = ev.get("ann_date") or ev.get("date")
            if not ad:
                continue
            try:
                evd = date.fromisoformat(str(ad)[:10])
            except ValueError:
                continue
            if evd < since:
                continue
            for name, sig in sigs.items():
                m = sig.get("match")
                if not m or m.get("class") != cls:
                    continue
                sub = str(ev.get("subtype") or "")
                if m.get("subtype") and not re.search(
                        m["subtype"], sub, re.I):
                    continue
                if m.get("entities") and not any(
                        e in str(ev.get("entities", ""))
                        for e in m["entities"]):
                    continue
                imps.append({
                    "type": name, "dims": sig.get("dims") or {},
                    "magnitude": sig.get("magnitude", 1.0),
                    "confidence": sig.get("confidence", "medium"),
                    "halflife_days": sig.get("halflife_days", 14),
                    "source": f"event-store:{cls}",
                    "valid_at": evd.isoformat(),
                    "raw": f"{cls}/{sub or ev.get('entity','?')}",
                })
                break  # first matching signature wins per event
    return imps


def apply_impulses(auto: dict, imps: list, asof: date) -> tuple[dict, list]:
    """Add decayed impulse contributions. Returns (dims, applied)."""
    dims = {k: dict(v) for k, v in auto.items()}
    applied = []
    for imp in imps:
        try:
            evd = date.fromisoformat(str(imp["valid_at"])[:10])
        except ValueError:
            continue
        age = (asof - evd).days
        if age < 0:
            continue
        decay = 0.5 ** (age / max(imp["halflife_days"], 0.5))
        w = imp["magnitude"] * CONF.get(imp["confidence"], 0.7) * decay
        for dim, delta in (imp.get("dims") or {}).items():
            if dim not in dims:
                dims[dim] = {"value": 0.0, "detail": "impulse-only"}
            dims[dim]["value"] = clamp(
                dims[dim]["value"] + float(delta) * w)
            dims[dim].setdefault("impulses", []).append({
                "type": imp["type"], "w": round(w, 3),
                "delta": delta})
        applied.append({**imp, "weight": round(w, 3)})
    return dims, applied


def gauges(dims: dict) -> dict:
    def mean(names):
        vals = [dims[n]["value"] for n in names if n in dims]
        return round(sum(vals) / len(vals), 3) if vals else None
    flow_sent = [dims[n]["value"] for n in
                 ("etf_flow", "sentiment_news", "positioning_cot")
                 if n in dims]
    price = dims.get("xauusd_trend", {}).get("value", 0.0)
    return {
        "accumulation_pressure": mean(
            ["etf_flow", "positioning_cot", "sentiment_news"]),
        "macro_tailwind": mean(
            ["thb_fx", "real_rate_proxy", "xauusd_trend"]),
        "crowdedness": round(abs(dims.get(
            "positioning_cot", {}).get("value", 0.0)) +
            abs(price) * 0.5, 3),
        "coiled_anomaly": round(
            (sum(abs(v) for v in flow_sent) / max(len(flow_sent), 1))
            - abs(price), 3),
        "composite": round(sum(d["value"] for d in dims.values())
                           / max(len(dims), 1), 3),
    }


def render(dims: dict, g: dict, asof: date) -> str:
    L = [f"# goldTHB state — {asof.isoformat()}", ""]
    for n, d in dims.items():
        imp = d.get("impulses") or []
        imp_s = f"  impulses={imp}" if imp else ""
        L.append(f"- **{n}** {d['value']:+.2f} — {d.get('detail','')}{imp_s}")
    L += ["", "## gauges"]
    for k, v in g.items():
        L.append(f"- {k}: {v}")
    return "\n".join(L)


def mddb_add(snapshot: dict):
    import urllib.request
    base = __import__("os").environ.get(
        "MDDB_BASE_URL", "http://100.102.134.91:11027/v1")
    payload = {"collection": "instrument-state",
               "key": f"goldTHB-{snapshot['as_of']}",
               "lang": "en",
               "contentMd": snapshot["markdown"],
               "meta": {k: [str(v)] for k, v in {
                   "kind": "report", "domain": "finance",
                   "attribute": "state-snapshot", "lang": "en",
                   "title": f"goldTHB state {snapshot['as_of']}",
                   "source": "instrument-state/state.py",
                   "generated_by": "instrument-state",
                   "updated": datetime.now(timezone.utc)
                       .isoformat(timespec="seconds"),
                   "last_verified": snapshot["as_of"],
                   "written_by": "instrument-state",
               }.items()}}
    req = urllib.request.Request(
        base + "/add", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", default=date.today().isoformat())
    ap.add_argument("--mddb", action="store_true")
    ap.add_argument("--impulse-window", type=int, default=60,
                    help="days of event-store history to scan")
    args = ap.parse_args()
    asof = date.fromisoformat(args.asof)

    dims_cfg = yaml.safe_load(
        (HERE / "dimensions.yaml").read_text())
    auto = autonomous_dims(dims_cfg, asof)
    # writable manual dimensions carry over from previous snapshot
    prev = sorted(OUT.glob("state-*.json"))
    if prev:
        try:
            p = json.loads(prev[-1].read_text())
            for n, d in p.get("dims", {}).items():
                if dims_cfg["dimensions"].get(n, {}).get("writable"):
                    auto[n] = {"value": d["value"],
                               "detail": "manual carry-over"}
        except Exception:
            pass

    since = asof - timedelta(days=args.impulse_window)
    imps = load_impulses(EVENT_STORE, since)
    dims, applied = apply_impulses(auto, imps, asof)
    g = gauges(dims)

    snap = {"instrument": dims_cfg["instrument"], "as_of": asof.isoformat(),
            "dims": dims, "gauges": g,
            "impulses_seen": len(imps), "impulses_applied": len(applied)}
    snap["markdown"] = render(dims, g, asof)

    OUT.mkdir(exist_ok=True)
    (OUT / f"state-{asof.isoformat()}.json").write_text(
        json.dumps(snap, ensure_ascii=False, indent=1))
    print(snap["markdown"])
    print(f"\nimpulses: {len(applied)} applied of {len(imps)} seen")
    if args.mddb:
        print("mddb:", mddb_add(snap))
    return 0


if __name__ == "__main__":
    sys.exit(main())
