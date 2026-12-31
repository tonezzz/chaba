#!/usr/bin/env python3
"""vi-flags-divstudy.py — do forensic flags predict dividend cuts / earnings
declines? (the targets the flags were actually designed for)

vi-flags-backtest showed flags do NOT predict 12m price returns. This
study tests the alternative hypothesis: flags measure financial-statement
risk, which should show up in slower-moving outcomes —

  TARGET A (primary): forward dividend behavior per obs (sym, score_date):
      prior  = sum of per-share divs in (date-365d, date]
      fwd    = sum of per-share divs in (date, date+365d]
      suspended : prior>0 and fwd==0
      cut       : prior>0 and 0 < fwd/prior < 0.7
      stable    : 0.7 <= ratio <= 1.3
      raised    : ratio > 1.3
      non-payer : prior==0 (excluded from cut-rate calcs)
    Obs whose forward window is incomplete (<300d of bars after date)
    are excluded from TARGET A.

  TARGET B (secondary): forward earnings decline —
      last NI FY published by score_date (150d lag) vs the NEXT FY's NI
      (first asOfDate after score_date): decline if ratio < 0.8.
    Uses the PIT-filtered annual timeseries already cached by
    vi-flags-backtest (data/vi-flags/timeseries/*.json).

Joins flags from docs/reports/vi-flags-backtest-*.json rows (already
point-in-time). TH universe only.

CAVEATS: per-share div amounts are as-declared — bonus issues/splits
can mimic cuts (rare in SET; flagged in report). Cut events are rare ->
small cells, wide error bars; this is directional evidence, not proof.

Usage: vi-flags-divstudy.py [--bt-json PATH]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
REPORT_DIR = ROOT / "docs" / "reports"
BAR_DIR = ROOT / "data" / "vi-backtest" / "bars"
TS_DIR = ROOT / "data" / "vi-flags" / "timeseries"
DAY = 86400

FLAG_NAMES = ["accruals_gap", "fcf_conversion", "wc_drift",
              "capex_trajectory", "div_coverage", "leverage_trend",
              "earnings_volatility"]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vb = _load("vi_backtest", SCRIPTS / "trading" / "vi" / "vi-backtest.py")


def _iso_ts(d: str) -> int:
    return int(datetime.fromisoformat(d).replace(
        tzinfo=timezone.utc).timestamp())


def div_windows(divs: list, sd: str):
    """(prior_ttm, fwd_ttm, fwd_days_covered) for score date sd."""
    s = _iso_ts(sd)
    lo_p, hi_p = s - 365 * DAY, s
    lo_f, hi_f = s, s + 365 * DAY
    prior = sum(a for t, a in divs if lo_p < t <= hi_p)
    fwd = sum(a for t, a in divs if lo_f < t <= hi_f)
    # coverage: days between sd and last bar/div observable
    return prior, fwd


def classify(prior: float, fwd: float) -> str:
    if prior <= 0:
        return "non-payer"
    if fwd <= 0:
        return "suspended"
    r = fwd / prior
    if r < 0.7:
        return "cut"
    if r > 1.3:
        return "raised"
    return "stable"


def last_bar_ts(sym: str) -> int | None:
    p = BAR_DIR / f"{sym.replace('.', '_')}.json"
    # cache filename keeps dots (AAV.BK.json) — see _cache_path
    if not p.exists():
        p = BAR_DIR / f"{sym}.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text())
        bars = d.get("bars") or []
        return int(bars[-1][0]) if bars else None
    except Exception:
        return None


def ni_decline(sym: str, sd: str) -> str | None:
    """'decline' if next-FY NI < 0.8x last-eligible-FY NI; else 'ok'/'na'."""
    p = TS_DIR / f"{sym}.json"
    if not p.exists():
        return None
    try:
        rec = json.loads(p.read_text())
    except Exception:
        return None
    ni = (rec.get("annual") or {}).get("annualNetIncome") or {}
    ni = {d: v for d, v in ni.items() if v is not None}
    if len(ni) < 2:
        return None
    sd_ts = _iso_ts(sd)
    elig = [d for d in ni if _iso_ts(d) + vb.LAG_DAYS * DAY <= sd_ts]
    future = [d for d in ni if _iso_ts(d) > sd_ts]
    if not elig or not future:
        return None
    last_e = ni[max(elig)]
    next_f = ni[min(future)]
    if last_e <= 0:
        return "na"  # was loss-making; ratio meaningless
    return "decline" if next_f / last_e < 0.8 else "ok"


def rate(rows, pred):
    """cut+suspend rate among payer obs matching pred(row)->bool."""
    sel = [r for r in rows if r.get("div_class") in ("cut", "suspended")]
    base = [r for r in rows if r.get("div_class") not in ("non-payer",)]
    hit = [r for r in base if pred(r)]
    if not hit:
        return None
    bad = sum(1 for r in hit if r["div_class"] in ("cut", "suspended"))
    return {"n": len(hit), "bad": bad,
            "rate": round(bad / len(hit), 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bt-json", default="")
    args = ap.parse_args()

    bt_path = Path(args.bt_json) if args.bt_json else \
        max(REPORT_DIR.glob("vi-flags-backtest-*.json"))
    bt = json.loads(bt_path.read_text())
    rows = [r for r in bt["rows"] if r.get("region") == "TH"]
    print(f"rows: {len(rows)} TH obs from {bt_path.name}", flush=True)

    # attach bar timestamps once per symbol
    last_ts = {}
    for r in rows:
        s = r["sym"]
        if s not in last_ts:
            last_ts[s] = last_bar_ts(s)

    n_a = n_b = 0
    for r in rows:
        s = r["sym"]
        sd = r["date"]
        # ---- TARGET A: dividends ----
        p = BAR_DIR / f"{s}.json"
        divs = []
        if p.exists():
            try:
                divs = json.loads(p.read_text()).get("divs") or []
            except Exception:
                divs = []
        sd_ts = _iso_ts(sd)
        lb = last_ts.get(s)
        covered = lb is not None and (lb - sd_ts) >= 300 * DAY
        prior, fwd = div_windows(divs, sd)
        r["div_prior"] = round(prior, 3)
        r["div_fwd"] = round(fwd, 3)
        if covered:
            r["div_class"] = classify(prior, fwd)
            n_a += 1
        else:
            r["div_class"] = "incomplete"
        # ---- TARGET B: NI decline ----
        r["ni_decline"] = ni_decline(s, sd)
        if r["ni_decline"] in ("decline", "ok"):
            n_b += 1
    print(f"target A obs: {n_a}  target B obs: {n_b}", flush=True)

    # ---------------- analysis ----------------
    payers = [r for r in rows if r.get("div_class") not in
              ("non-payer", "incomplete", None)]
    base_rate = (sum(1 for r in payers
                     if r["div_class"] in ("cut", "suspended"))
                 / len(payers)) if payers else 0

    analysis = {"base_cut_suspend_rate": round(base_rate, 3),
                "n_payer_obs": len(payers),
                "class_counts": {c: sum(1 for r in payers
                                        if r["div_class"] == c)
                                 for c in ("cut", "suspended", "stable",
                                           "raised")},
                "ni_counts": {c: sum(1 for r in rows
                                     if r.get("ni_decline") == c)
                              for c in ("decline", "ok", "na")}}

    # per-flag lift on dividend cuts
    per_flag = {}
    for fn in FLAG_NAMES:
        col = f"flag_{fn}"
        flagged = rate(payers, lambda r, c=col: bool(r.get(c)))
        clean = rate(payers, lambda r, c=col: not r.get(c))
        per_flag[fn] = {"flagged": flagged, "clean": clean}
    analysis["per_flag_divcut"] = per_flag

    # severity gradient
    sev_rows = defaultdict(list)
    for r in payers:
        sev_rows[r.get("worst_severity", "?")].append(r)
    analysis["severity_divcut"] = {
        sev: {"n": len(rs),
              "bad": sum(1 for r in rs
                         if r["div_class"] in ("cut", "suspended")),
              "rate": round(sum(1 for r in rs
                                if r["div_class"] in ("cut", "suspended"))
                            / len(rs), 3) if rs else None}
        for sev, rs in sev_rows.items()}

    # flag-count dose
    fc_rows = defaultdict(list)
    for r in payers:
        fc_rows[min(r.get("flag_count", 0), 4)].append(r)
    analysis["flagcount_divcut"] = {
        str(k): {"n": len(rs),
                 "rate": round(sum(1 for r in rs
                                   if r["div_class"] in ("cut", "suspended"))
                               / len(rs), 3) if rs else None}
        for k, rs in sorted(fc_rows.items())}

    # TARGET B: flags vs NI decline
    ni_rows = [r for r in rows if r.get("ni_decline") in ("decline", "ok")]
    ni_base = (sum(1 for r in ni_rows if r["ni_decline"] == "decline")
               / len(ni_rows)) if ni_rows else 0
    analysis["ni_base_decline_rate"] = round(ni_base, 3)
    analysis["ni_n"] = len(ni_rows)
    per_flag_ni = {}
    for fn in FLAG_NAMES:
        col = f"flag_{fn}"
        fl = [r for r in ni_rows if r.get(col)]
        cl = [r for r in ni_rows if not r.get(col)]
        per_flag_ni[fn] = {
            "flagged_rate": round(
                sum(1 for r in fl if r["ni_decline"] == "decline")
                / len(fl), 3) if fl else None,
            "flagged_n": len(fl),
            "clean_rate": round(
                sum(1 for r in cl if r["ni_decline"] == "decline")
                / len(cl), 3) if cl else None,
            "clean_n": len(cl)}
    analysis["per_flag_nidecline"] = per_flag_ni
    sev_ni = defaultdict(list)
    for r in ni_rows:
        sev_ni[r.get("worst_severity", "?")].append(r)
    analysis["severity_nidecline"] = {
        sev: {"n": len(rs),
              "rate": round(sum(1 for r in rs
                                if r["ni_decline"] == "decline")
                            / len(rs), 3) if rs else None}
        for sev, rs in sev_ni.items()}

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": ("flags from " + bt_path.name + " rows (PIT, 150d lag); "
                   "div classes from per-share div events in bars cache "
                   "(prior vs forward 365d TTM); NI decline = next-FY NI "
                   "<0.8x last-eligible-FY NI (150d pub lag)"),
        "n_rows": len(rows), "n_targetA": n_a, "n_targetB": n_b,
        "analysis": analysis,
        "rows": rows,
    }
    stamp = datetime.now().strftime("%Y-%m-%d")
    jp = REPORT_DIR / f"vi-flags-divstudy-{stamp}.json"
    mp = REPORT_DIR / f"vi-flags-divstudy-{stamp}.md"
    jp.write_text(json.dumps(payload, indent=1))
    write_md(mp, payload)
    print(f"wrote {mp} + {jp}", flush=True)
    return 0


def _pct(x):
    return f"{x*100:.1f}%" if x is not None else "—"


def write_md(path: Path, p: dict) -> None:
    a = p["analysis"]
    L = [f"# VI flags vs dividend cuts / earnings declines "
         f"({p['generated_at'][:10]})\n",
         f"{p['n_rows']} TH obs; {p['n_targetA']} with full forward-div "
         f"window, {p['n_targetB']} with forward NI.\n",
         f"Base cut+ suspend rate (dividend payers): "
         f"**{_pct(a['base_cut_suspend_rate'])}** "
         f"(n={a['n_payer_obs']}; classes {a['class_counts']}).\n",
         f"Base NI-decline rate: **{_pct(a['ni_base_decline_rate'])}** "
         f"(n={a['ni_n']}; {a['ni_counts']}).\n",
         "\n## Per-flag: dividend cut+suspend rate — flagged vs clean\n",
         "| flag | flagged n / rate | clean n / rate |",
         "|---|---|---|"]
    for fn, d in a["per_flag_divcut"].items():
        f, c = d["flagged"], d["clean"]
        L.append(f"| {fn} | {f['n'] if f else 0} / "
                 f"{_pct(f['rate'] if f else None)} | "
                 f"{c['n'] if c else 0} / "
                 f"{_pct(c['rate'] if c else None)} |")
    L += ["\n## Severity gradient — dividend cuts\n",
          "| severity | n | cut+sus rate |", "|---|---|---|"]
    for sev in ("none", "low", "medium", "high"):
        d = a["severity_divcut"].get(sev)
        if d:
            L.append(f"| {sev} | {d['n']} | {_pct(d['rate'])} |")
    L += ["\n## Flag-count dose — dividend cuts\n",
          "| flags | n | cut+sus rate |", "|---|---|---|"]
    for k in sorted(a["flagcount_divcut"], key=int):
        d = a["flagcount_divcut"][k]
        L.append(f"| {k} | {d['n']} | {_pct(d['rate'])} |")
    L += ["\n## Per-flag: NI decline rate — flagged vs clean\n",
          "| flag | flagged n / rate | clean n / rate |",
          "|---|---|---|"]
    for fn, d in a["per_flag_nidecline"].items():
        L.append(f"| {fn} | {d['flagged_n']} / {_pct(d['flagged_rate'])}"
                 f" | {d['clean_n']} / {_pct(d['clean_rate'])} |")
    L += ["\n## Severity gradient — NI decline\n",
          "| severity | n | decline rate |", "|---|---|---|"]
    for sev in ("none", "low", "medium", "high"):
        d = a["severity_nidecline"].get(sev)
        if d:
            L.append(f"| {sev} | {d['n']} | {_pct(d['rate'])} |")
    L += ["\n## Caveats\n",
          "- Per-share div amounts as-declared: bonus issues/splits can "
          "mimic cuts (rare in SET).\n",
          "- Cut/suspend events are rare — small cells, wide error bars; "
          "directional evidence only.\n",
          "- 7 flags x 2 targets = multiple comparisons; treat single "
          "flag 'wins' skeptically.\n",
          "- NI decline uses NEXT-FY NI vs last-PIT-eligible FY — "
          "captures deterioration, not guidance vs consensus.\n"]
    path.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    sys.exit(main())
