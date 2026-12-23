#!/usr/bin/env python3
"""vi-score-sanity.py — post-score sanity harness for VI scorecards.

Card: scorer-sanity-harness-bounds-checks-dege-8bcbfb (OPS-2486),
Tony directive 2026-12-14 weakness audit. The VI scorer silently
produces degenerate outputs on certain business models — observed:
BKNG IV=2272 vs price=155 (14x gap), FOX IV~$61B (dual-class share
count), AMATA score 87.5 (run-2) vs 74.1 (run-1). This harness is a
READ-ONLY post-score validator: it never refetches fundamentals, it
audits the committed scorecard reports under docs/reports/.

Severity tiers (worst wins per name):
  error       — score outside [0,100]; recomputation impossible
  degenerate  — output/input contradiction: IV/px outside [0.2,5],
                FCF yield outside [-50%,100%], P/E>200 or positive
                P/E on negative earnings, share-count vs market-cap
                divergence >50%, negative equity with positive IV
  warn        — plausible-but-suspect: revenue/assets >3x, YoY
                fundamental jump >5x, cross-run score drift >5pts,
                sector model-mismatch
  info        — degraded-but-accepted (utilities FCF leg) or checks
                downgraded by the sector table
  clean       — nothing fired

Checks:
  OUTPUT bounds   iv_px_band, fcf_yield_band, pe_band,
                  pe_neg_earnings, div_yield_band, score_bounds,
                  subscore_sum
  INPUT plaus.   neg_equity_iv, shares_bounds, shares_mktcap,
                 revenue_assets, yoy_jump (NI + FCF histories; no
                 employee count in the reports, so revenue/employee
                 is not checkable)
  MODEL-MISMATCH  model_may_not_fit_sector / model_fit_degraded via
                  SECTOR_RULES (financials/insurers/REITs get
                  fcf_yield_band downgraded to info — bank-style FCF
                  math mis-specified there)
  VERSION DRIFT   version_drift — max |score delta| >5pts across any
                  pair of committed scorecard runs (full pair list in
                  the top-level `drift` array)

Output:
  docs/reports/scorer-sanity-<date>.json  machine-readable
  docs/reports/scorer-sanity-<date>.md    human report
Per-name flags are consumed by vi-assess.py (forensic line
'score_sanity' + front-matter sanity_flags).

Usage:
    vi-score-sanity.py                 # audit all committed scorecards
    vi-score-sanity.py --json X --md Y # custom outputs
    vi-score-sanity.py --reports GLOB  # override report discovery
"""
from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "docs" / "reports"

SEVERITY_ORDER = {"error": 0, "degenerate": 1, "warn": 2,
                  "info": 3, "clean": 4}

# ------------------------------------------------------------------
# Sector-aware model-fit table. fit:
#   ok        — standard checks apply at full severity
#   degraded  — scored anyway but a leg is known-weak (info flag)
#   mismatch  — bank-style FCF/IV math mis-specified (warn flag)
# downgrade maps check-id -> severity override for that sector.
# ------------------------------------------------------------------
SECTOR_RULES = {
    "financial services": {
        "fit": "mismatch",
        "note": "bank/insurer: deposits fund assets, FCF & net-debt "
                "legs mis-specified; IV should use earnings leg only",
        "downgrade": {"fcf_yield_band": "info"},
    },
    "financials": {
        "fit": "mismatch",
        "note": "bank/insurer: deposits fund assets, FCF & net-debt "
                "legs mis-specified; IV should use earnings leg only",
        "downgrade": {"fcf_yield_band": "info"},
    },
    "real estate": {
        "fit": "mismatch",
        "note": "REIT/property: FFO is the right basis; book + FCF "
                "legs mis-state economics (vi-us-score excludes "
                "REITs for this reason)",
        "downgrade": {"fcf_yield_band": "info"},
    },
    "utilities": {
        "fit": "degraded",
        "note": "regulated capex under-tagged in fundamentals feeds "
                "-> FCF leg runs low; score accepted-degraded",
        "downgrade": {},
    },
}

# Pre-registered thresholds (card spec).
IV_PX_HIGH = 5.0
IV_PX_LOW = 0.2
FCF_YIELD_HIGH = 1.0     # >100%
FCF_YIELD_LOW = -0.5     # <-50%
PE_HIGH = 200.0
SHARE_TOL = 0.5          # |implied-reported|/reported
SHARE_MIN = 1e4          # no listed name has <10k shares outstanding
SHARE_MAX = 1e11         # or >100B (unit-scale bugs land outside)
DIV_YIELD_HIGH = 0.15    # >15% — special-div or broken DPS series
DIV_YIELD_LOW = -0.05
REV_ASSET_HIGH = 3.0
YOY_JUMP = 5.0
DRIFT_PTS = 5.0
SCORE_TOL = 1.5          # points, for subscore-sum recompute

WEIGHTS_RUN1 = {"profitability": 20, "earnings_consistency": 15,
                "balance_sheet": 20, "moat_proxies": 15,
                "owner_alignment": 10, "valuation": 20}


# ------------------------------------------------------------ discovery --

def _report_date(path: Path) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    return m.group(1) if m else ""


def discover_reports(pattern: str | None = None) -> list[dict]:
    """Committed scorecard JSONs: docs/reports/*.json whose `results`
    is a list of dicts carrying symbol+score. Newest first."""
    paths = sorted(glob.glob(str(pattern or REPORT_DIR / "*.json")),
                   key=lambda p: (_report_date(Path(p)),
                                  Path(p).stat().st_mtime),
                   reverse=True)
    out = []
    for p in paths:
        try:
            d = json.loads(Path(p).read_text())
        except (OSError, json.JSONDecodeError):
            continue
        res = (d or {}).get("results")
        if not (isinstance(res, list) and res
                and isinstance(res[0], dict)
                and "symbol" in res[0] and "score" in res[0]):
            continue
        name = Path(p).name
        kind = ("vi-us" if "vi-us" in name
                else "pilot" if "pilot" in name
                else "run2" if "run2" in name
                else "run1" if "phase0" in name
                else "other")
        out.append({"path": Path(p), "name": name, "data": d,
                    "kind": kind,
                    "family": "edgar" if kind in ("vi-us", "pilot")
                              else "yahoo",
                    "date": _report_date(Path(p))
                            or str(d.get("generated_at") or "")[:10],
                    "scorer": d.get("scorer")})
    return out


# ------------------------------------------------------------- helpers --

def _f(x):
    return x if isinstance(x, (int, float)) else None


def _iv(row: dict):
    return _f(row.get("iv")) or _f(row.get("intrinsic_value"))


def _score(row: dict):
    return _f(row.get("score"))


def _neg_earnings(fund: dict) -> bool | None:
    """Best available negative-earnings signal from merged fundamentals."""
    ey = _f(fund.get("earnings_yield"))
    if ey is not None:
        return ey < 0
    ni = _f(fund.get("ni_avg3"))
    if ni is not None:
        return ni < 0
    hist = fund.get("ni_history") or []
    vals = [v for v in hist if isinstance(v, (int, float))]
    if vals:
        return vals[-1] < 0
    return None


def _yoy_flags(series, label: str) -> list[str]:
    """Consecutive-year jumps >YOY_JUMP in an annual history list."""
    flags = []
    vals = [v for v in (series or []) if isinstance(v, (int, float))]
    for i in range(1, len(vals)):
        a, b = vals[i - 1], vals[i]
        if a == 0 or (a > 0) != (b > 0):
            continue
        r = abs(b / a)
        # same-sign series only: a 5x jump in magnitude is suspect
        # whether profits exploded or losses deepened; a shrinking
        # loss (r<0.2 with a<0) is good news, not bad data.
        if r > YOY_JUMP or (a > 0 and r < 1.0 / YOY_JUMP):
            flags.append(f"{label} y{i}->{i + 1} {a:.3g}->{b:.3g} "
                         f"({r:.1f}x)")
    return flags


# --------------------------------------------------------------- checks --

def check_row(sym: str, row: dict, fund: dict, sector_rule: dict | None,
              run: str) -> list[dict]:
    """All checks for one (symbol, scorecard-run) pair. `fund` is the
    merged cross-run fundamentals view (equity/shares/mktcap/histories)
    used when the row itself lacks the field."""
    flags: list[dict] = []

    def add(check, severity, detail):
        sev = severity
        if sector_rule and check in sector_rule.get("downgrade", {}):
            sev = sector_rule["downgrade"][check]
        flags.append({"check": check, "severity": sev,
                      "run": run, "detail": detail})

    px = _f(row.get("price"))
    iv = _iv(row)

    # ---- OUTPUT bounds ----
    if iv and px:
        r = iv / px
        if r > IV_PX_HIGH:
            add("iv_px_band", "degenerate",
                f"iv/px={r:.1f}x>{IV_PX_HIGH}x (iv={iv:.4g} px={px})")
        elif r < IV_PX_LOW:
            add("iv_px_band", "degenerate",
                f"iv/px={r:.2f}x<{IV_PX_LOW}x (iv={iv:.4g} px={px})")
    fy = _f(row.get("fcf_yield"))
    if fy is not None:
        if fy > FCF_YIELD_HIGH:
            add("fcf_yield_band", "degenerate",
                f"fcf_yield={fy * 100:.0f}%>{FCF_YIELD_HIGH * 100:.0f}%")
        elif fy < FCF_YIELD_LOW:
            add("fcf_yield_band", "degenerate",
                f"fcf_yield={fy * 100:.0f}%<{FCF_YIELD_LOW * 100:.0f}%")
    pe = _f(row.get("trailing_pe"))
    if pe is not None:
        if pe > PE_HIGH:
            add("pe_band", "degenerate", f"trailing_pe={pe:.0f}>{PE_HIGH:.0f}")
        if pe > 0:
            neg = _neg_earnings(fund)
            if neg:
                add("pe_neg_earnings", "degenerate",
                    f"trailing_pe={pe:.1f}>0 but earnings<0 "
                    f"(earnings_yield={_f(fund.get('earnings_yield'))}, "
                    f"ni_avg3={_f(fund.get('ni_avg3'))})")
    dy = _f(row.get("dividend_yield"))
    if dy is None:
        dy = _f(fund.get("dividend_yield"))
    if dy is not None:
        if dy > DIV_YIELD_HIGH or dy < DIV_YIELD_LOW:
            add("div_yield_band", "degenerate",
                f"dividend_yield={dy * 100:.1f}% outside "
                f"[{DIV_YIELD_LOW * 100:.0f}%,{DIV_YIELD_HIGH * 100:.0f}%]")

    sc = _score(row)
    if sc is not None and not (0.0 <= sc <= 100.0):
        add("score_bounds", "error", f"score={sc} outside [0,100]")

    subs = row.get("subscores")
    comps = row.get("components")
    if isinstance(subs, dict) and subs and sc is not None:
        total = sum(_f(v) or 0.0 for v in subs.values())
        if abs(total - sc) > SCORE_TOL:
            add("subscore_sum", "warn",
                f"subscores sum={total:.1f} != score={sc}")
        bad = [k for k, v in subs.items()
               if _f(v) is None or not (0.0 <= _f(v) <= 100.0)]
        if bad:
            add("subscore_sum", "warn",
                f"subscores out of [0,100]: {bad}")
    elif isinstance(comps, dict) and comps and sc is not None:
        bad = [k for k, v in comps.items()
               if _f(v) is None or not (0.0 <= _f(v) <= 1.0)]
        if bad:
            add("subscore_sum", "warn",
                f"components out of [0,1]: {bad}")
        elif set(comps) >= set(WEIGHTS_RUN1):
            total = sum((_f(comps.get(k)) or 0.0) * w
                        for k, w in WEIGHTS_RUN1.items())
            if abs(total - sc) > SCORE_TOL:
                add("subscore_sum", "warn",
                    f"weighted components sum={total:.1f} != "
                    f"score={sc}")

    # ---- INPUT plausibility (merged fundamentals; row value first) --
    def fg(key):
        v = _f(row.get(key))
        return v if v is not None else _f(fund.get(key))

    equity = fg("equity")
    if equity is not None and equity < 0 and iv and iv > 0:
        add("neg_equity_iv", "degenerate",
            f"equity={equity:.4g}<0 but iv={iv:.4g}>0 "
            "(DCF can't rescue negative equity)")

    shares = fg("shares")
    if shares is not None and not (SHARE_MIN <= shares <= SHARE_MAX):
        add("shares_bounds", "degenerate",
            f"shares={shares:.4g} outside [{SHARE_MIN:.0e},"
            f"{SHARE_MAX:.0e}] — unit-scale bug (FOX shares=0.421 "
            "-> IV $61B)")
    mcap = fg("market_cap")
    if shares and mcap and px:
        implied = mcap / px
        if shares > 0 and abs(implied - shares) / shares > SHARE_TOL:
            add("shares_mktcap", "degenerate",
                f"shares={shares:.4g} vs mktcap/px={implied:.4g} "
                f"({abs(implied - shares) / shares * 100:.0f}% off — "
                "dual-class/ADR count mismatch?)")

    rev = fg("revenue")
    assets = fg("assets")
    if rev and assets and assets > 0 and rev / assets > REV_ASSET_HIGH:
        add("revenue_assets", "warn",
            f"revenue/assets={rev / assets:.1f}x>{REV_ASSET_HIGH}x")

    for label, key in (("ni_history", "ni_history"),
                       ("fcf_history", "fcf_history")):
        series = row.get(key) or fund.get(key)
        for d in _yoy_flags(series, label):
            add("yoy_jump", "warn", d)

    # ---- MODEL-MISMATCH ----
    if sector_rule and sector_rule.get("flag"):
        add(sector_rule["flag"], sector_rule["severity"],
            sector_rule["note"])

    return flags


def sector_rule_for(rows: list[dict]) -> dict | None:
    """Sector rule from any run's sector/industry label."""
    for row in rows:
        for field in ("sector", "industry"):
            v = (row.get(field) or "").lower()
            if not v:
                continue
            for key, rule in SECTOR_RULES.items():
                if key in v:
                    return {"flag": "model_may_not_fit_sector"
                            if rule["fit"] == "mismatch"
                            else "model_fit_degraded",
                            "severity": ("warn" if rule["fit"]
                                         == "mismatch" else "info"),
                            "note": f"{row.get(field)}: {rule['note']}",
                            "downgrade": rule["downgrade"]}
            if "bank" in v or "insurance" in v or "reit" in v:
                return {"flag": "model_may_not_fit_sector",
                        "severity": "warn",
                        "note": f"{row.get(field)}: bank/insurer/REIT "
                                "math may not fit",
                        "downgrade": {"fcf_yield_band": "info"}}
    return None


# ----------------------------------------------------------------- main --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reports", default=None,
                    help="glob overriding docs/reports/*.json discovery")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--date", default=None,
                    help="YYYY-MM-DD stamp (default: today UTC)")
    args = ap.parse_args()

    today = args.date or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    json_out = args.json or REPORT_DIR / f"scorer-sanity-{today}.json"
    md_out = args.md or REPORT_DIR / f"scorer-sanity-{today}.md"

    reports = discover_reports(args.reports)
    if not reports:
        print("error: no scorecard reports found", file=sys.stderr)
        return 2
    print(f"reports: {len(reports)} "
          f"({', '.join(r['name'] for r in reports)})", flush=True)

    # per-symbol merged fundamentals + per-run rows
    syms: dict[str, dict] = {}
    for rep in reports:
        for row in rep["data"].get("results") or []:
            sym = row.get("symbol")
            if not sym:
                continue
            s = syms.setdefault(sym, {"runs": {}, "fund": {}})
            s["runs"][rep["name"]] = row
            for k in ("equity", "assets", "revenue", "shares",
                      "market_cap", "ni_avg3", "earnings_yield",
                      "dividend_yield", "ni_history", "fcf_history",
                      "roe", "debt", "cash"):
                if k not in s["fund"] and row.get(k) is not None:
                    s["fund"][k] = row[k]

    names = {}
    drift = []
    for sym in sorted(syms):
        s = syms[sym]
        rows = list(s["runs"].values())
        rule = sector_rule_for(rows)
        all_flags: list[dict] = []
        for rep in reports:
            row = s["runs"].get(rep["name"])
            if row is None:
                continue
            for f in check_row(sym, row, s["fund"], rule, rep["kind"]):
                f["report"] = rep["name"]
                all_flags.append(f)

        # dedupe identical (check,severity,detail) across runs
        seen, flags = set(), []
        for f in all_flags:
            key = (f["check"], f["severity"], f["detail"])
            if key not in seen:
                seen.add(key)
                flags.append(f)

        # version drift: pairwise score deltas across reports —
        # collapsed to ONE flag per symbol (max |delta|) with the full
        # pair list kept in the top-level `drift` array.
        scored = [(rep["name"], _score(s["runs"][rep["name"]]))
                  for rep in reports
                  if rep["name"] in s["runs"]
                  and _score(s["runs"][rep["name"]]) is not None]
        pairs = []
        for i in range(len(scored)):
            for j in range(i + 1, len(scored)):
                (na, sa), (nb, sb) = scored[i], scored[j]
                d = sa - sb
                if abs(d) > DRIFT_PTS:
                    pairs.append({"a": na, "b": nb,
                                  "score_a": sa, "score_b": sb,
                                  "delta": round(d, 1)})
                    drift.append({"symbol": sym, "a": na, "b": nb,
                                  "score_a": sa, "score_b": sb,
                                  "delta": round(d, 1)})
        if pairs:
            worst_p = max(pairs, key=lambda d: abs(d["delta"]))
            flags.append({
                "check": "version_drift", "severity": "warn",
                "detail": (f"max |Δ|={abs(worst_p['delta']):.1f}pts "
                           f"across {len(pairs)} run-pair(s); worst "
                           f"{worst_p['a']}={worst_p['score_a']} vs "
                           f"{worst_p['b']}={worst_p['score_b']} "
                           f"({worst_p['delta']:+.1f}) — unstable "
                           "score, do not feed gates"),
                "pairs": len(pairs)})

        worst = min((f["severity"] for f in flags),
                    key=lambda s: SEVERITY_ORDER[s],
                    default="clean")
        names[sym] = {
            "flags": flags, "worst": worst,
            "degenerate": worst in ("error", "degenerate"),
            "n_runs": len(s["runs"]),
            "sector": next((r.get("sector") for r in rows
                            if r.get("sector")), None),
            "scores": {rep["name"]: _score(s["runs"][rep["name"]])
                       for rep in reports
                       if rep["name"] in s["runs"]},
            "gated": {rep["name"] for rep in reports
                      if rep["name"] in s["runs"]
                      and (s["runs"][rep["name"]].get("gate")
                           or s["runs"][rep["name"]]
                           .get("gate_eligible"))},
        }

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "card": "scorer-sanity-harness-bounds-checks-dege-8bcbfb",
        "checks_version": 1,
        "severity_order": ["error", "degenerate", "warn", "info",
                           "clean"],
        "thresholds": {"iv_px": [IV_PX_LOW, IV_PX_HIGH],
                       "fcf_yield": [FCF_YIELD_LOW, FCF_YIELD_HIGH],
                       "pe_high": PE_HIGH, "share_tol": SHARE_TOL,
                       "share_bounds": [SHARE_MIN, SHARE_MAX],
                       "div_yield": [DIV_YIELD_LOW, DIV_YIELD_HIGH],
                       "rev_asset_high": REV_ASSET_HIGH,
                       "yoy_jump": YOY_JUMP, "drift_pts": DRIFT_PTS},
        "reports": [{"name": r["name"], "kind": r["kind"],
                     "family": r["family"], "date": r["date"],
                     "n": len(r["data"]["results"]),
                     "scorer": r["scorer"]} for r in reports],
        "sector_rules": {k: {"fit": v["fit"], "note": v["note"],
                             "downgrade": v["downgrade"]}
                         for k, v in SECTOR_RULES.items()},
        "n_names": len(names),
        "n_flagged": sum(1 for v in names.values()
                         if v["worst"] != "clean"),
        "n_error": sum(1 for v in names.values()
                       if v["worst"] == "error"),
        "n_degenerate": sum(1 for v in names.values()
                            if v["worst"] == "degenerate"),
        "n_warn": sum(1 for v in names.values()
                      if v["worst"] == "warn"),
        "n_drift": len(drift),
        "names": names,
        "drift": sorted(drift, key=lambda d: -abs(d["delta"])),
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=1, default=str))
    write_markdown(md_out, payload)
    print(f"names={payload['n_names']} flagged="
          f"{payload['n_flagged']} (degenerate={payload['n_degenerate']} "
          f"warn={payload['n_warn']} error={payload['n_error']}) "
          f"drift_pairs={payload['n_drift']}")
    print(f"wrote {json_out}\nwrote {md_out}")
    return 0


def write_markdown(path: Path, p: dict) -> None:
    names = p["names"]
    L = [
        f"# Scorer sanity audit — {p['generated_at'][:10]}",
        "",
        "Post-score validator over committed scorecard reports "
        "(card scorer-sanity-harness-bounds-checks-dege-8bcbfb / "
        "OPS-2486). Read-only — audits `docs/reports` scorecards, "
        "never refetches. Severity: **error** (score outside [0,100]) "
        "> **degenerate** (IV/px, FCF yield, P/E, share-count or "
        "negative-equity contradictions) > **warn** (plausibility, "
        "drift, model-mismatch) > **info** > clean.",
        "",
        f"Reports audited: {len(p['reports'])} — "
        + ", ".join(f"`{r['name']}` ({r['kind']}, {r['n']} names)"
                    for r in p["reports"]),
        "",
        f"**{p['n_names']} names** — {p['n_flagged']} flagged: "
        f"{p['n_error']} error, {p['n_degenerate']} degenerate, "
        f"{p['n_warn']} warn; {p['n_drift']} cross-run drift pairs "
        f">{p['thresholds']['drift_pts']}pts.",
        "",
    ]
    for tier in ("error", "degenerate", "warn"):
        rows = [(s, v) for s, v in names.items() if v["worst"] == tier]
        rows.sort(key=lambda kv: kv[0])
        L += [f"## {tier.upper()} ({len(rows)})", "",
              "| Sym | Sector | Flags |", "|---|---|---|"]
        for sym, v in rows:
            shown = [f for f in v["flags"]
                     if f["severity"] in ("error", "degenerate",
                                          "warn")][:6]
            rest = [f for f in v["flags"]
                    if f["severity"] in ("error", "degenerate",
                                         "warn")][6:]
            checks = "; ".join(
                f"`{f['check']}`[{f['severity']}] {f['detail'][:80]}"
                for f in shown)
            if rest:
                checks += f"; +{len(rest)} more"
            infos = sum(1 for f in v["flags"]
                        if f["severity"] == "info")
            if infos:
                checks += ("; " if checks else "") + f"+{infos} info"
            L.append(f"| {sym} | {v.get('sector') or '—'} "
                     f"| {checks or '—'} |")
        if not rows:
            L.append("| — | — | none |")
        L.append("")

    L += ["## Version drift (>5pts between scorecard runs)", ""]
    if p["drift"]:
        L += ["| Sym | Run A | Run B | Δ |", "|---|---|---|---|"]
        for d in p["drift"][:60]:
            L.append(f"| {d['symbol']} | {d['a']}={d['score_a']} | "
                     f"{d['b']}={d['score_b']} | {d['delta']:+.1f} |")
        if len(p["drift"]) > 60:
            L.append(f"| … | | | {len(p['drift']) - 60} more in JSON |")
    else:
        L.append("None.")

    L += ["", "## Gate-passer audit", "",
          "Names passing a scorecard gate, with their sanity verdict:",
          "", "| Sym | Gate (report) | Score(s) | Worst |",
          "|---|---|---|---|"]
    gated = sorted(((s, v) for s, v in names.items() if v["gated"]))
    for sym, v in gated:
        g = ", ".join(f"{k}={vv}" for k, vv in v["scores"].items())
        gates = ", ".join(sorted(v["gated"]))
        L.append(f"| {sym} | {gates} | {g} | {v['worst']} |")
    if not gated:
        L.append("| — | — | — | — |")

    L += ["", "## Sector model-fit", "",
          "| Sector rule | Fit | Note |", "|---|---|---|"]
    for k, v in p["sector_rules"].items():
        L.append(f"| `{k}` | {v['fit']} | {v['note']} |")
    L.append("")
    path.write_text("\n".join(L))


if __name__ == "__main__":
    raise SystemExit(main())
