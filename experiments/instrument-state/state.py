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
import re
import sys
import urllib.request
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
    xau_close = thb_close = None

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
        xau_close = float(xau.iloc[-1])

    thb = load_csv("usd_thb.csv", parse_dates=["date"]) \
        .set_index("date")["close"]
    thb = thb[thb.index.date <= asof]
    if len(thb) > 25:
        chg = thb.iloc[-1] / thb.iloc[-21] - 1.0
        raw = zscore(thb.pct_change().tail(252), 252)
        out["thb_fx"] = {"value": clamp(raw / 3.0),
                         "detail": f"20d={chg:+.2%} z={raw:+.2f}"}
        thb_close = float(thb.iloc[-1])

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
        flow30 = gld.diff().rolling(30).sum().dropna()
        flow30 = flow30[flow30.index.date <= asof]
        if len(flow30) > 60:
            raw = zscore(flow30, 252)
            out["etf_flow"] = {
                "value": clamp(raw / 3.0),
                "detail": f"GLD 30d={flow30.iloc[-1]:+.1f}t "
                          f"z={raw:+.2f}"}

    # live sentiment first (daily job refreshes these); _hist is a
    # static GDELT backfill that stops updating — using it pins the dim
    for sname in ("news_sentiment_xau_lexicon.csv",
                  "news_sentiment_xau.csv",
                  "news_sentiment_xau_hist.csv"):
        try:
            ns = load_csv(sname)
            datecol = ns.columns[0]
            valcol = "score" if "score" in ns.columns else \
                [c for c in ns.columns if c != datecol][0]
            ns[datecol] = pd.to_datetime(ns[datecol])
            ns = ns[ns[datecol].dt.date <= asof].sort_values(datecol)
            if len(ns):
                v = float(ns[valcol].iloc[-1])
                out["sentiment_news"] = {
                    "value": clamp(v if abs(v) <= 1 else math.tanh(v)),
                    "detail": f"lexicon={v:+.3f} @ "
                              f"{ns[datecol].iloc[-1].date()} ({sname})"}
                break
        except FileNotFoundError:
            continue
        except Exception as e:
            print(f"warn: sentiment feed {sname}: {e}", file=sys.stderr)

    out.update(domestic_premium(xau_close, thb_close, asof))
    return out


GOLDTRADERS_URL = "https://goldtraders.or.th/dailyprices"
BAHT_G = 15.244          # 1 baht-weight in grams
TROY_G = 31.1035         # 1 troy oz in grams
PREM_HIST = HERE / "out" / "premium_history.csv"


def fetch_thai_gold_bar() -> dict | None:
    """สมาคมค้าทองคำ latest fix — same scrape as portfolio_pulse.py.
    Returns bar buy/sell per baht-weight, or None (never raises)."""
    try:
        req = urllib.request.Request(
            GOLDTRADERS_URL, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=12).read().decode(
            "utf-8", "replace")
    except Exception:
        return None
    h = html.replace('\\"', '"')
    rows = re.findall(
        r'"asTime":"([^"]+)"[^{}]*?"bL_BuyPrice":(\d+),'
        r'"bL_SellPrice":(\d+)', h)
    if not rows:
        return None
    t, bb, bs = rows[-1]
    return {"as_time": t,
            "bar_buy": int(bb), "bar_sell": int(bs),
            "bar_mid": (int(bb) + int(bs)) / 2}


def domestic_premium(xau_close, thb_close, asof: date) -> dict:
    """Bangkok bar price vs XAU*USDTHB implied — the local-premium dim.
    premium% = (bar_sell/BAHT_G) / (xau*thb/TROY_G) - 1.
    Mapped: ~1% baseline -> 0, +6% -> +1 (retail bid = bullish local)."""
    if not xau_close or not thb_close:
        return {}
    fix = fetch_thai_gold_bar()
    if not fix:
        return {}
    try:  # avoid look-ahead: fix must not be newer than the snapshot date
        if date.fromisoformat(fix["as_time"][:10]) > asof:
            return {}
    except ValueError:
        pass
    implied_thb_g = xau_close * thb_close / TROY_G
    thai_thb_g = fix["bar_mid"] / BAHT_G  # midpoint: less ask-bias
    prem = thai_thb_g / implied_thb_g - 1.0
    try:
        OUT.mkdir(exist_ok=True)
        rows = []
        if PREM_HIST.exists():
            rows = [ln for ln in PREM_HIST.read_text().splitlines()
                    if ln.strip() and not ln.startswith(asof.isoformat())]
        if not rows:
            rows = ["date,premium_pct,bar_sell,implied_thb_g"]
        rows.append(f"{asof.isoformat()},{prem:.5f},"
                    f"{fix['bar_sell']},{implied_thb_g:.2f}")
        PREM_HIST.write_text("\n".join(rows) + "\n")
    except Exception as e:
        print(f"warn: premium history: {e}", file=sys.stderr)
    return {"domestic_premium": {
        "value": clamp((prem - 0.01) / 0.05),
        "detail": f"premium={prem:+.2%} bar_mid={fix['bar_mid']:.0f} "
                  f"fix@{fix['as_time'][:16]}",
        "writable": True}}


def load_catalog_events(root: Path, since: date):
    """experiments/event-*/catalog/events.jsonl -> pseudo event-store rows.
    class = 'catalog.<dir>', subtype = type, direction normalized lower."""
    import re as _re  # noqa: F401  (kept local: jsonl scan is stdlib-only)
    imps = []
    for f in sorted(root.glob("event-*/catalog/events.jsonl")):
        cls = f"catalog.{f.parent.parent.name}"
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            ad = ev.get("date") or ev.get("ann_date")
            try:
                evd = date.fromisoformat(str(ad)[:10])
            except (TypeError, ValueError):
                continue
            if evd < since:
                continue
            imps.append({
                "class": cls,
                "subtype": ev.get("type") or "",
                "direction": str(ev.get("direction") or "").lower(),
                "ann_date": evd.isoformat(),
                "entity": ev.get("id") or ev.get("entity") or "",
                "entities": ev.get("entities") or [],
            })
    return imps


def load_impulses(event_store: Path, since: date,
                  catalog_root: Path | None = None):
    """-> list of impulse dicts from event-store jsonl + event-*/catalog."""
    import re
    sigs = yaml.safe_load((HERE / "impulses.yaml").read_text())["signatures"]
    rows = []
    for f in sorted(event_store.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append((f.stem, ev))
    if catalog_root is not None:
        rows += [(None, ev) for ev in
                 load_catalog_events(catalog_root, since)]

    imps = []
    for cls, ev in rows:
        if cls is None:
            cls = ev["class"]
        ad = ev.get("ann_date") or ev.get("date")
        if not ad:
            continue
        try:
            evd = date.fromisoformat(str(ad)[:10])
        except ValueError:
            continue
        if evd < since:
            continue
        sub = str(ev.get("subtype") or ev.get("type") or "")
        direc = str(ev.get("direction") or "").lower()
        for name, sig in sigs.items():
            m = sig.get("match")
            if not m or m.get("class") != cls:
                continue
            if m.get("subtype") and not re.search(
                    m["subtype"], sub, re.I):
                continue
            if m.get("direction") and direc != m["direction"].lower():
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
                "source": f"{cls}:{sub or ev.get('entity','?')}",
                "valid_at": evd.isoformat(),
                "raw": f"{cls}/{sub or ev.get('entity','?')}",
            })
            break  # first matching signature wins per event
    return imps


def _stat_series(df: pd.DataFrame, rule: dict) -> pd.Series:
    """Derived-rule stat -> sorted datetime-indexed series."""
    dcol = rule.get("date_col", "date")
    val = df.set_index(pd.to_datetime(df[dcol]))[
        rule["value_col"]].sort_index()
    val = val[~val.index.duplicated(keep="last")]
    kind = rule.get("stat", "pct_change")
    if kind == "pct_change":
        return val.pct_change(int(rule.get("periods", 1)))
    if kind == "diff":
        return val.diff()
    if kind == "roll_sum_diff":
        return val.diff().rolling(int(rule["window"])).sum()
    raise ValueError(f"unknown derived stat: {kind}")


def derive_impulses(rules: list, asof: date, since: date) -> list:
    """OPS-3720 — synthesize impulses from extreme feed stats (impulses.yaml
    `derived:` block). Emits one impulse per firing day in [since, asof];
    dims delta = coef * sign(z)."""
    imps = []
    for rule in rules or []:
        rid = rule.get("id", "derived")
        try:
            p = (HERE / rule["path"]) if rule.get("path") \
                else (DATA / rule["csv"])
            df = pd.read_csv(p)
        except FileNotFoundError:
            continue
        except Exception as e:
            print(f"warn: derived {rid} read: {e}", file=sys.stderr)
            continue
        try:
            stat = _stat_series(df, rule)
        except Exception as e:
            print(f"warn: derived {rid} stat: {e}", file=sys.stderr)
            continue
        win = int(rule.get("sigma_window", 63))
        minp = max(10, win // 4)
        base = stat.shift(1)  # baseline excludes the event day itself
        mu = base.rolling(win, min_periods=minp).mean()
        sd = base.rolling(win, min_periods=minp).std() \
            .replace(0, float("nan"))
        z = (stat - mu) / sd
        thr = rule.get("threshold")
        abs_thr = rule.get("abs_threshold")
        for ts, zv in z.items():
            d = ts.date()
            if d < since or d > asof:
                continue
            sv = float(stat.loc[ts])
            if abs_thr is not None:
                if not (pd.notna(sv) and abs(sv) >= abs_thr):
                    continue
                sgn = 1 if sv >= 0 else -1
                ztxt = ""
            else:
                if pd.isna(zv) or abs(zv) < thr:
                    continue
                sgn = 1 if zv >= 0 else -1
                ztxt = f" z={zv:+.2f}"
            imps.append({
                "type": f"derived.{rid}",
                "dims": {dim: float(coef) * sgn
                         for dim, coef in (rule.get("dims") or {}).items()},
                "magnitude": rule.get("magnitude", 0.6),
                "confidence": rule.get("confidence", "medium"),
                "halflife_days": rule.get("halflife_days", 7),
                "source": f"derived:{rid}@{d.isoformat()}",
                "valid_at": d.isoformat(),
                "raw": f"{rule.get('csv') or rule.get('path')}{ztxt}",
            })
    return imps


IMPULSE_BLOCK_RE = re.compile(r"```impulse\s*\n(.*?)```", re.DOTALL)


def load_manual_impulses(mddb_base: str, sigs: dict) -> list:
    """OPS-3721 input contract — Tony's impulse notes.

    Notes live in the ada-memory vault under note/ (flat .md, frontmatter
    subject: instrument-impulse); hourly vault->MDDB sync lands them in
    ada-ha-bank-note-tony. Each note body carries a fenced ```impulse
    YAML block: {instrument, event_date, signature?|dims?, magnitude?,
    confidence?, halflife_days?, note?}. Never raises — returns [] on
    any failure so offline/backfill runs degrade silently."""
    try:
        payload = {"collection": "ada-ha-bank-note-tony",
                   "limit": 1000, "offset": 0}
        req = urllib.request.Request(
            mddb_base + "/search", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        page = json.loads(urllib.request.urlopen(req, timeout=30).read())
        docs = page if isinstance(page, list) else (
            page.get("results") or page.get("documents") or [])
    except Exception as e:
        print(f"warn: manual impulses mddb read: {e}", file=sys.stderr)
        return []

    imps = []
    for doc in docs:
        meta = doc.get("meta") or {}
        def _mv(k):
            v = meta.get(k)
            return v[0] if isinstance(v, list) and v else v
        if _mv("subject") != "instrument-impulse":
            continue
        if _mv("status") not in (None, "", "active"):
            continue  # retracted/expired/superseded/draft -> inert
        body = doc.get("contentMd") or doc.get("content") or ""
        m = IMPULSE_BLOCK_RE.search(body)
        if not m:
            continue
        try:
            blk = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(blk, dict):
            continue

        sig_name = blk.get("signature")
        sig = (sigs or {}).get(sig_name) or {}
        dims = dict(sig.get("dims") or {})
        dims.update(blk.get("dims") or {})  # free-form overrides/adds
        if not dims:
            continue
        key = doc.get("key") or "?"
        evd = blk.get("event_date")
        # event_date fallback: parse yyyymmdd out of the note key
        if not evd:
            km = re.search(r"(\d{4})(\d{2})(\d{2})", str(key))
            if km:
                evd = f"{km.group(1)}-{km.group(2)}-{km.group(3)}"
        if not evd:
            continue
        try:
            date.fromisoformat(str(evd)[:10])
        except ValueError:
            continue
        conf = blk.get("confidence") or sig.get("confidence", "high")
        imps.append({
            "type": f"tony.{sig_name or 'manual'}",
            "dims": {k: float(v) for k, v in dims.items()},
            "magnitude": float(blk.get("magnitude")
                               or sig.get("magnitude", 1.0)),
            "confidence": conf if conf in CONF else "medium",
            "halflife_days": float(blk.get("halflife_days")
                                   or sig.get("halflife_days", 14)),
            "source": f"tony:{key}",
            "valid_at": str(evd)[:10],
            "raw": str(blk.get("note") or key)[:120],
        })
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
        if w < 0.01:
            continue  # fully decayed — noise, not signal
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
                if (dims_cfg["dimensions"].get(n, {}).get("writable")
                        and n not in auto):
                    auto[n] = {"value": d["value"],
                               "detail": "manual carry-over"}
        except Exception:
            pass

    since = asof - timedelta(days=args.impulse_window)
    catalog_root = Path(__import__("os").environ.get(
        "INSTRUMENT_CATALOG", REPO / "experiments"))
    imps_cfg = yaml.safe_load((HERE / "impulses.yaml").read_text())
    imps = load_impulses(EVENT_STORE, since,
                         catalog_root if catalog_root.is_dir() else None)
    imps += derive_impulses(imps_cfg.get("derived"), asof, since)
    # ada-ha-bank-* live on the MDDB leader plane (:11023), NOT the
    # :11027 CMS plane where instrument-state snapshots are written.
    banks_base = __import__("os").environ.get(
        "MDDB_BANKS_URL", "http://100.102.134.91:11023/v1")
    imps += load_manual_impulses(banks_base,
                                 imps_cfg.get("signatures"))
    dims, applied = apply_impulses(auto, imps, asof)
    g = gauges(dims)

    snap = {"instrument": dims_cfg["instrument"], "as_of": asof.isoformat(),
            "dims": dims, "gauges": g,
            "impulses_seen": len(imps), "impulses_applied": len(applied),
            "impulses_detail": applied}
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
