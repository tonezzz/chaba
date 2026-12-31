#!/usr/bin/env python3
"""vi-verdict-report.py — human-verdict calibration + open-watch triggers.

Card vi-verdict-calibration-loop-watch-trigge-50757d. Two jobs in one
report, both ADVISORY — nothing here feeds vi-score.py, vi-paper.py,
or any live rule:

1. CALIBRATION — docs/reports/assessments/*.md carry a human verdict in
   front-matter (`verdict: "buy|watch|reject"`, cross-checked against
   the `- Decision:` checkbox line). For every logged verdict this
   script anchors on the verdict date (front-matter `verdict_date:`,
   falling back to the assessment `date:`), takes the first daily bar
   on/after that date from the vi-backtest bar cache
   (data/vi-backtest/bars/<sym>.json, fetch-on-miss like vi-assess.py),
   and reports the adjclose return to date plus the +3/+6/+12-month
   forward returns once they mature — the verdict-vs-outcome table the
   assessment template's HTML comment promises ("same method as
   vi-flags-backtest").

2. WATCH TRIGGERS — every assessment whose LATEST verdict per symbol is
   `watch` is listed with its "What would change my mind" text and any
   machine-readable triggers:
     - `watch_price_below:` / `watch_price_above:` front-matter numbers
       -> flagged when the last adjclose crosses the threshold (TOA's
       "pullback toward ~13-14 THB" becomes checkable).
     - `watch_peers:` front-matter list AND/OR `.BK` tickers named in
       the change-my-mind text -> each peer's latest scorecard row
       (score/gate/subscores from the newest *vi-score*.json) plus its
       quarterly net-income trend (YoY + TTM-vs-prior-TTM, fetched
       cache-first into data/vi-verdicts/earnings/). The peer set is
       flagged "improving" when the majority of peers with data show
       positive earnings growth — a nudge to re-read the verdict, never
       an auto-buy.

Verdict front-matter (all optional except sym/date/verdict):

    ---
    sym: SYNTEC.BK
    date: 2026-12-13
    verdict: "watch"
    verdict_date: 2026-12-14        # when the human actually decided
    watch_peers: [AMATA.BK, CPN.BK] # or "AMATA.BK, CPN.BK"
    watch_price_below: 14.0
    ---

Usage:
    vi-verdict-report.py                 # full run -> docs/reports/
                                         #   vi-verdict-report-<date>.{md,json}
    vi-verdict-report.py --no-network    # caches/reports only
    vi-verdict-report.py --refresh       # ignore all caches
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import re
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
REPORT_DIR = ROOT / "docs" / "reports"
ASSESS_DIR = REPORT_DIR / "assessments"
EARN_DIR = ROOT / "data" / "vi-verdicts" / "earnings"

VERDICTS = ("buy", "watch", "reject")
TICKER_RE = re.compile(r"\b[A-Z0-9]{1,6}\.BK\b")

# quarterly earnings fetch — same windows as vi-flags.fetch_timeseries
# (recent + legacy; the endpoint caps points per response).
EARN_TYPES = ["quarterlyNetIncomeCommonStockholders",
              "quarterlyNetIncome", "quarterlyOperatingIncome"]
EARN_LEGACY_DAYS = 300   # legacy window ends ~10mo back (vi-flags parity)
EARN_MAX_AGE_D = 100


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vb = _load("vi_backtest", SCRIPTS / "trading" / "vi" / "vi-backtest.py")
va = _load("vi_assess", SCRIPTS / "trading" / "vi" / "vi-assess.py")


# ------------------------------------------------------- assessment parse --

def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def _parse_peers(v: str) -> list[str]:
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    return [p.strip().strip("\"'") for p in v.split(",") if p.strip()]


def parse_assessment(path: Path) -> dict | None:
    """Front-matter + verdict block -> verdict record, or None when the
    file carries no verdict at all."""
    text = path.read_text()
    m = re.match(r"\s*---\n(.*?)\n---\n", text, re.S)
    fm: dict[str, str] = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            fm[k.strip()] = _unquote(v)

    # decision checkbox: `- Decision: [ ] buy  **[x] watch**  [ ] reject`
    checkbox = None
    dm = re.search(r"^-\s*Decision:.*$", text, re.M)
    if dm:
        for mm in re.finditer(r"\[x\]\s*\*{0,2}\s*([A-Za-z]+)",
                              dm.group(0), re.I):
            w = mm.group(1).lower()
            if w in VERDICTS:
                checkbox = w
                break

    # change-my-mind text: first non-empty `- What would change my mind:`
    # line (the template stub repeats the label with empty content).
    mind = ""
    for mm in re.finditer(r"^-\s*What would change my mind:\s*(.*)$",
                          text, re.M):
        if mm.group(1).strip():
            mind = mm.group(1).strip()
            break

    verdict = (fm.get("verdict") or "").strip().lower().strip("\"'")
    src = "front-matter" if verdict else None
    if not verdict and checkbox:
        verdict, src = checkbox, "checkbox"
    verdict = verdict if verdict in VERDICTS else None
    if verdict is None:
        return None

    sym = fm.get("sym") or path.name.split("-")[0]
    vdate = fm.get("verdict_date") or fm.get("date") or ""
    peers = _parse_peers(fm.get("watch_peers", "")) if fm.get(
        "watch_peers") else []
    mind_peers = TICKER_RE.findall(mind)
    for t in mind_peers:
        if t not in peers:
            peers.append(t)

    def _num(k):
        try:
            return float(fm[k])
        except (KeyError, TypeError, ValueError):
            return None

    return {
        "file": path.name, "sym": sym, "verdict": verdict,
        "verdict_src": src, "date": fm.get("date") or "",
        "verdict_date": vdate,
        "checkbox": checkbox,
        "mismatch": bool(checkbox and verdict
                         and checkbox != verdict),
        "mind": mind,
        "watch_peers": peers,
        "watch_price_below": _num("watch_price_below"),
        "watch_price_above": _num("watch_price_above"),
    }


def load_verdicts(assess_dir: Path) -> list[dict]:
    rows = []
    for p in sorted(assess_dir.glob("*.md")):
        if p.name.startswith("index-"):
            continue
        try:
            r = parse_assessment(p)
        except Exception as e:  # noqa: BLE001
            print(f"warn: {p.name}: parse failed: {e}", file=sys.stderr)
            continue
        if r:
            rows.append(r)
    rows.sort(key=lambda r: (r["verdict_date"] or r["date"], r["file"]))
    return rows


# ------------------------------------------------------- price returns --

def verdict_returns(sym: str, vdate: str,
                    allow_fetch: bool, refresh: bool = False) -> dict:
    """Adjclose returns anchored at the first bar on/after vdate."""
    out = {"px_at_verdict": None, "anchor_date": None,
           "ret_to_date": None, "fwd": {}, "last_date": None,
           "error": None}
    if not vdate:
        out["error"] = "no verdict date"
        return out
    bars_rec = None
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    bp = ROOT / "data" / "vi-backtest" / "bars" / f"{safe}.json"
    if bp.exists() and not refresh:
        try:
            bars_rec = json.loads(bp.read_text())
        except (OSError, json.JSONDecodeError):
            bars_rec = None
    elif allow_fetch:
        try:
            bars_rec = vb.fetch_bars(sym, refresh=refresh)
        except Exception as e:  # noqa: BLE001
            out["error"] = f"bars fetch: {e}"
            return out
    if bars_rec is None:
        out["error"] = "no bars (cache miss, --no-network)"
        return out
    bars = (bars_rec or {}).get("bars") or []
    if len(bars) < 30:
        out["error"] = "too few bars"
        return out
    times = [b[0] for b in bars]
    adj = [b[6] for b in bars]
    i = bisect.bisect_left(times, vb._ts(vdate))
    if i >= len(bars):
        out["error"] = "verdict date after last bar"
        return out
    out["px_at_verdict"] = bars[i][4]
    out["anchor_date"] = vb._d(times[i])
    out["last_date"] = vb._d(times[-1])
    a0 = adj[i]
    if a0:
        out["ret_to_date"] = adj[-1] / a0 - 1.0
    d0 = vb._d(times[i])
    for mo in vb.HORIZONS_MONTHS:
        tgt = vb._ts(vb.add_months(d0, mo))
        j = bisect.bisect_left(times, tgt)
        if j < len(times) and adj[i] > 0:
            out["fwd"][mo] = adj[j] / adj[i] - 1.0
    out["days"] = (times[-1] - times[i]) // 86400
    return out


# ------------------------------------------------------ peer earnings --

def _earn_cache(sym: str) -> Path:
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    return EARN_DIR / f"{safe}.json"


def fetch_peer_earnings(sym: str, refresh: bool,
                        max_age: int) -> dict:
    """{type:{asOfDate:val}} for quarterly income types, cache-first.
    Same recent+legacy window pattern as vi-flags.fetch_timeseries."""
    path = _earn_cache(sym)
    if path.exists() and not refresh:
        try:
            rec = json.loads(path.read_text())
            age = (datetime.now(timezone.utc)
                   - datetime.fromisoformat(rec["fetched_at"])).days
            if age <= max_age:
                return rec.get("quarterly") or {}
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            pass
    now = int(time.time())
    merged: dict[str, dict[str, float]] = {t: {} for t in EARN_TYPES}
    legacy_end = vb._ts((datetime.now(timezone.utc)
                         - timedelta(days=EARN_LEGACY_DAYS)
                         ).strftime("%Y-%m-%d"))
    windows = [(vb._ts("2023-01-01"), now),      # recent ~3y
               (vb._ts("2015-01-01"), legacy_end)]  # legacy depth
    for p1, p2 in windows:
        url = (vb.TS_API + urllib.parse.quote(sym, safe="")
               + f"?symbol={urllib.parse.quote(sym, safe='')}"
               + f"&type={','.join(EARN_TYPES)}"
               + f"&period1={p1}&period2={p2}")
        try:
            d = vb._get_json(url)
        except Exception as e:  # noqa: BLE001
            print(f"warn: {sym} earnings fetch: {e}", file=sys.stderr)
            break
        for r in (d.get("timeseries") or {}).get("result") or []:
            t = ((r.get("meta") or {}).get("type") or [None])[0]
            if t not in merged:
                continue
            for e in r.get(t) or []:
                aod = e.get("asOfDate")
                v = vb._raw(e.get("reportedValue"))
                if aod and v is not None:
                    merged[t][aod] = v
        time.sleep(0.3)
    if not any(merged.values()):
        return {}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        {"symbol": sym,
         "fetched_at": datetime.now(timezone.utc).isoformat(),
         "quarterly": merged}))
    return merged


def earnings_trend(q: dict) -> dict:
    """YoY + TTM deltas from {type:{date:val}}. Prefers common-stockholder
    NI, then NI, then operating income. 'improving' = latest-TTM sum
    above prior-TTM sum (sign-safe), YoY fallback."""
    series = None
    for t in EARN_TYPES:
        s = q.get(t) or {}
        if len(s) >= 4:
            series = s
            break
    if not series:
        return {"has_data": False}
    pts = sorted(series.items())
    vals = [v for _, v in pts]
    out = {"has_data": True, "n_q": len(pts),
           "latest_q": pts[-1][0], "latest_v": vals[-1]}
    if len(vals) >= 5:
        # ~year-ago quarter: the point ~4 quarters back
        out["yoy_delta"] = vals[-1] - vals[-5]
        out["yoy_pct"] = (vals[-1] / vals[-5] - 1.0
                          if vals[-5] else None)
    if len(vals) >= 8:
        ttm_now = sum(vals[-4:])
        ttm_prev = sum(vals[-8:-4])
        out["ttm_delta"] = ttm_now - ttm_prev
        out["ttm_pct"] = (ttm_now / ttm_prev - 1.0
                          if ttm_prev else None)
        out["improving"] = ttm_now > ttm_prev
    elif "yoy_delta" in out:
        out["improving"] = out["yoy_delta"] > 0
    return out


def peer_row(sym: str, srows: dict, allow_fetch: bool,
             refresh: bool, max_age: int) -> dict:
    slot = srows.get(sym) or {}
    prim = slot.get("primary") or {}
    row = {"sym": sym,
           "score": prim.get("score"),
           "gate": prim.get("gate"),
           "sector": prim.get("sector"),
           "roe": prim.get("roe"),
           "fcf_yield": prim.get("fcf_yield"),
           "earn_consistency": ((prim.get("subscores") or {})
                                .get("earnings_consistency"))}
    if not allow_fetch:
        q = {}
        ep = _earn_cache(sym)
        if ep.exists():
            try:
                q = (json.loads(ep.read_text()).get("quarterly") or {})
            except (OSError, json.JSONDecodeError):
                q = {}
        tr = earnings_trend(q) if q else {"has_data": False}
    else:
        try:
            tr = earnings_trend(fetch_peer_earnings(sym, refresh,
                                                    max_age))
        except Exception as e:  # noqa: BLE001
            tr = {"has_data": False, "error": str(e)[:120]}
    row["earn"] = tr
    return row


# ----------------------------------------------------------------- md --

def _pct(x, nd=1):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def _num(x, nd=2):
    return "—" if x is None else f"{x:,.{nd}f}"


def write_md(path: Path, p: dict) -> None:
    L = []
    L.append(f"# VI verdict report — {p['generated_at'][:10]}\n")
    L.append(f"{p['n_verdicts']} logged verdict(s) across "
             f"{p['n_symbols']} symbol(s); {p['n_open_watch']} open "
             "watch verdict(s). Advisory only — nothing here feeds "
             "vi-score.py or vi-paper.py.\n")
    L.append("Method: verdict anchored at first daily bar on/after "
             "`verdict_date` (fallback assessment `date`); returns are "
             "adjclose (total return, dividends+splits adjusted) from "
             "the vi-backtest bar cache — same convention as "
             "vi-backtest.py / vi-flags-backtest.py. Forward horizons "
             "mature at +3/+6/+12 calendar months; `ret→date` is "
             "verdict-to-latest-bar. Peer earnings = quarterly net "
             "income YoY / TTM-vs-prior-TTM from the Yahoo "
             "fundamentals-timeseries endpoint (cache "
             "data/vi-verdicts/earnings/, ~100d).\n")

    # ---- calibration table ----
    L.append("\n## Verdict vs forward returns\n")
    L.append("| file | sym | verdict | verdict date | days | "
             "px@verdict | ret→date | +3m | +6m | +12m |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in p["rows"]:
        rr = r.get("returns") or {}
        fwd = rr.get("fwd") or {}
        L.append(
            f"| {r['file']} | {r['sym']} | {r['verdict']} | "
            f"{r['verdict_date'] or '—'} | {rr.get('days', '—')} | "
            f"{_num(rr.get('px_at_verdict'))} "
            f"({rr.get('anchor_date') or '—'}) | "
            f"{_pct(rr.get('ret_to_date'))} | "
            f"{_pct(fwd.get(3))} | {_pct(fwd.get(6))} | "
            f"{_pct(fwd.get(12))} |")
    if not p["rows"]:
        L.append("| — | — | — | — | — | — | — | — | — | — |")

    # per-verdict rollup on return-to-date (elapsed days vary — read
    # alongside the days column, not as a clean cross-section)
    L.append("\n## By verdict — return to date\n")
    L.append("| verdict | n | mean days | mean ret→date | "
             "median ret→date |")
    L.append("|---|---|---|---|---|")
    for v in VERDICTS:
        rs = [r for r in p["rows"] if r["verdict"] == v
              and (r.get("returns") or {}).get("ret_to_date")
              is not None]
        if not rs:
            continue
        import statistics
        rets = [r["returns"]["ret_to_date"] for r in rs]
        days = [r["returns"].get("days") or 0 for r in rs]
        L.append(f"| {v} | {len(rs)} | {sum(days)/len(days):.0f} | "
                 f"{_pct(statistics.mean(rets))} | "
                 f"{_pct(statistics.median(rets))} |")

    # ---- open watch verdicts ----
    L.append("\n## Open watch verdicts — trigger check\n")
    L.append("Latest verdict per symbol is `watch`. Advisory surface "
             "only: flags say a named trigger MAY have fired — the "
             "human re-reads the verdict; nothing auto-acts.\n")
    if not p["open_watch"]:
        L.append("_None._\n")
    for w in p["open_watch"]:
        L.append(f"### {w['sym']} — watch ({w['verdict_date'] or w['date']})")
        L.append("")
        if w["mind"]:
            L.append(f"- Change-my-mind: {w['mind']}")
        trig = []
        last_px = w.get("last_adj")
        if w.get("watch_price_below") is not None:
            hit = (last_px is not None
                   and last_px <= w["watch_price_below"])
            trig.append(f"price<={w['watch_price_below']:g}: "
                        + ("**TRIGGERED**" if hit else
                           f"not yet (last {_num(last_px, 2)})"))
        if w.get("watch_price_above") is not None:
            hit = (last_px is not None
                   and last_px >= w["watch_price_above"])
            trig.append(f"price>={w['watch_price_above']:g}: "
                        + ("**TRIGGERED**" if hit else
                           f"not yet (last {_num(last_px, 2)})"))
        peers = w.get("peers") or []
        if peers:
            have = [p for p in peers if (p.get("earn") or {})
                    .get("has_data")]
            improv = [p for p in have
                      if (p["earn"] or {}).get("improving")]
            trig.append(f"peer earnings: {len(improv)}/{len(have)} "
                        f"improving" +
                        ("" if have else " (no earnings data)"))
        if trig:
            for t in trig:
                L.append(f"- trigger: {t}")
        else:
            L.append("- trigger: none machine-readable "
                     "(free-text condition only)")
        if peers:
            L.append("")
            L.append("| peer | score | gate | sector | NI YoY | "
                     "TTM YoY | improving |")
            L.append("|---|---|---|---|---|---|---|")
            for p in peers:
                e = p.get("earn") or {}
                yoy = e.get("yoy_pct")
                ttm = e.get("ttm_pct")
                if e.get("has_data"):
                    ni = (f"{_pct(yoy)} ({e.get('latest_q')})"
                          if yoy is not None else "—")
                    tt = _pct(ttm) if ttm is not None else "—"
                    imp = ("yes" if e.get("improving")
                           else "no" if e.get("improving") is False
                           else "?")
                else:
                    ni = tt = imp = "no data"
                L.append(f"| {p['sym']} | {_num(p.get('score'), 1)} | "
                         f"{p.get('gate')} | {p.get('sector') or '—'} "
                         f"| {ni} | {tt} | {imp} |")
        L.append("")

    L.append("\n## Caveats\n"
             "- Verdict dates are human-entered (`verdict_date:`); the "
             "t=0 bar is the first trading day on/after it, so 'days' "
             "and returns start at the next session, not the click.\n"
             "- ret→date mixes horizons — compare only rows with "
             "similar `days`; the +3m/+6m/+12m columns are the clean "
             "forward reads once matured.\n"
             "- 'watch' verdicts are open-ended; a later assessment "
             "file for the same sym supersedes (latest verdict_date "
             "wins the watch list).\n"
             "- Peer 'improving' = latest-4-quarter NI sum above "
             "prior-4 (YoY fallback); quarterly types are sparse for "
             "some names — 'no data' is absence of cache/fetch, not "
             "flat earnings.\n"
             "- Local-currency returns; no transaction costs; Yahoo "
             "restates history (same caveats as vi-backtest).\n")
    path.write_text("\n".join(L) + "\n")


# ---------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assess-dir", default=str(ASSESS_DIR))
    ap.add_argument("--out-prefix", default="vi-verdict-report")
    ap.add_argument("--date", default=None,
                    help="YYYY-MM-DD stamp (default: today)")
    ap.add_argument("--no-network", action="store_true",
                    help="caches/reports only — no bar/earnings fetch")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore caches (bars + earnings)")
    ap.add_argument("--earn-max-age", type=int, default=EARN_MAX_AGE_D)
    args = ap.parse_args()

    today = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    allow_fetch = not args.no_network

    verdicts = load_verdicts(Path(args.assess_dir))
    if not verdicts:
        print("no logged verdicts found — nothing to calibrate",
              file=sys.stderr)
        # still emit an (empty) report so the job has an artifact
    print(f"{len(verdicts)} verdict(s) from "
          f"{args.assess_dir}", flush=True)

    # ---- calibration rows ----
    rows = []
    for v in verdicts:
        row = dict(v)
        try:
            row["returns"] = verdict_returns(
                v["sym"], v["verdict_date"] or v["date"],
                allow_fetch, args.refresh)
        except Exception as e:  # noqa: BLE001
            row["returns"] = {"error": str(e)[:160]}
        if row["returns"].get("error"):
            print(f"  {v['sym']}: {row['returns']['error']}",
                  file=sys.stderr)
        rows.append(row)

    # ---- open watch verdicts: latest verdict per sym == watch ----
    latest: dict[str, dict] = {}
    for r in rows:
        key = (r["verdict_date"] or r["date"], r["file"])
        if r["sym"] not in latest or key > (
                latest[r["sym"]]["verdict_date"] or
                latest[r["sym"]]["date"],
                latest[r["sym"]]["file"]):
            latest[r["sym"]] = r
    open_watch = [r for r in latest.values() if r["verdict"] == "watch"]
    open_watch.sort(key=lambda r: r["sym"])

    # scorecard rows once (newest *vi-score*.json primary)
    srows = va.scorecard_rows(va.load_scorecards())

    watch_out = []
    for w in open_watch:
        wo = dict(w)
        # last adjclose for price triggers — reuse the verdict bars when
        # the sym was already fetched; else one bar fetch.
        last_adj = None
        try:
            safe = "".join(c if c.isalnum() or c == "." else "_"
                           for c in w["sym"])
            bp = (ROOT / "data" / "vi-backtest" / "bars"
                  / f"{safe}.json")
            rec = None
            if bp.exists() and not args.refresh:
                rec = json.loads(bp.read_text())
            elif allow_fetch:
                rec = vb.fetch_bars(w["sym"], refresh=args.refresh)
            if rec and rec.get("bars"):
                last_adj = rec["bars"][-1][6]
        except Exception:  # noqa: BLE001
            pass
        wo["last_adj"] = last_adj
        peers = [peer_row(s, srows, allow_fetch,
                          args.refresh, args.earn_max_age)
                 for s in w["watch_peers"]]
        wo["peers"] = peers
        watch_out.append(wo)
        n_imp = sum(1 for p in peers
                    if (p.get("earn") or {}).get("improving"))
        n_dat = sum(1 for p in peers
                    if (p.get("earn") or {}).get("has_data"))
        print(f"  watch {w['sym']}: {len(w['watch_peers'])} peer(s), "
              f"{n_imp}/{n_dat} improving", flush=True)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": ("verdict front-matter/checkbox parse of "
                   "docs/reports/assessments/*.md; adjclose returns vs "
                   "first bar on/after verdict_date (vi-backtest bar "
                   "cache); watch triggers = price thresholds + peer "
                   "quarterly-NI trend + scorecard context"),
        "n_verdicts": len(rows),
        "n_symbols": len({r["sym"] for r in rows}),
        "n_open_watch": len(watch_out),
        "rows": rows,
        "open_watch": watch_out,
    }

    stamp = today
    json_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.json"
    md_path = REPORT_DIR / f"{args.out_prefix}-{stamp}.md"
    json_path.write_text(json.dumps(payload, indent=1, default=str))
    write_md(md_path, payload)
    print(f"wrote {md_path} + {json_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
