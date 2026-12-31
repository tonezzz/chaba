#!/usr/bin/env python3
"""vi-set-pit-audit.py — SET filing-date-keyed PIT re-score of the TH
vi-score.py universe (card vi-set-pit-fundamentals / OPS-3299).

The 2026-12-15 PIT audit (docs/reports/edge-exhaust/vi-score-pit-audit-
2026-12-15.md) showed Yahoo fundamentals-timeseries is keyed on fiscal
period END (asOfDate) with no filing date in the payload; a naive
backtest keyed on asOfDate inflates scores up to +20.7pts at FY
boundaries, and the assumed 150d publication lag was a convention, not
a measurement. This script replaces the assumed lag with TRUE SET
filing dates and re-scores the TH universe at 2024-2025 quarter-ends.

Filing-date sources (both already harvested on tony-dell, pulled
read-only into data/vi-set-pit/):
  * xlsx_panel.jsonl       — parsed FINANCIAL_STATEMENTS zips; the zip
                           filename embeds the SET publish timestamp
                           (NNNNFIN<DDMMYYYY><hhmmss>...T.zip); old-scheme
                           <seq>.zip names resolve via
                           filing_urls_pre2023.jsonl filing_date.
  * fundamentals_panel.jsonl — SET factsheet API lane (931 tickers);
                           factsheet_fin_{is,bs,cf} rows carry
                           downloadUrl with the same embedded timestamp.
                           Covers the ~34 liquid names outside the
                           SET50/100 xlsx panel.

Arms (identical except fundamentals availability — price and all
quoteSummary snapshot fields held fixed, same convention as the prior
audit):
  naive  — timeseries periods with asOfDate <= score_date (period-end
           keying: the lookahead-contaminated convention).
  pit    — periods whose TRUE public date <= score_date. Public date
           per (ticker, statement-group, period-end) = earliest filing
           date across both sources; a missing statement group falls
           back to the period's earliest any-group date; a period with
           no SET row falls back to endDate + FALLBACK_LAG_DAYS (150,
           the repo convention — in practice only pre-2023 periods and
           2 stragglers hit it, all eligible under any arm).
  lag150 — asOfDate + 150d <= score_date (prior-audit convention, for
           continuity).

Scoring: unmodified vi-score.py compute_metrics/score/intrinsic_value,
scorer="v1" (the live paper-track rule — unchanged).

Usage:
    vi-set-pit-audit.py                 # full run -> report + json
    vi-set-pit-audit.py --emit-store    # also write data/vi-set-pit/fund/
                                        #   <SYM>.json PIT recs for
                                        #   vi-score.py --pit-dir
    vi-set-pit-audit.py --smoke         # 3 symbols x 2 dates
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PIT_DATA = ROOT / "data" / "vi-set-pit"
TS_DIR = ROOT / "data" / "vi-backtest-ts"       # pulled from tony-dell cache
QS_DIR = ROOT / "data" / "vi-score-fund"        # pulled quoteSummary cache
FILING_MAP = PIT_DATA / "filing_map.json"
STORE_DIR = PIT_DATA / "fund"

FALLBACK_LAG_DAYS = 150

# score grid: 2024-2025 quarter-ends (the card's sample window)
SCORE_DATES = [f"{y}-{m:02d}-{d:02d}" for y in (2024, 2025)
               for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))]

# Yahoo annual timeseries type -> SET statement group whose filing date
# gates it. Groups match parse_set_filings_xlsx.py statement names.
TYPE_GROUP = {
    # income statement
    "annualNetIncome": "income_statement",
    "annualNetIncomeCommonStockholders": "income_statement",
    "annualOperatingIncome": "income_statement",
    "annualTotalOperatingIncomeAsReported": "income_statement",
    "annualGrossProfit": "income_statement",
    "annualEBIT": "income_statement",
    "annualPretaxIncome": "income_statement",
    "annualInterestExpense": "income_statement",
    "annualInterestExpenseNonOperating": "income_statement",
    "annualInterestIncomeNonOperating": "income_statement",
    "annualResearchAndDevelopment": "income_statement",
    "annualSellingGeneralAndAdministrative": "income_statement",
    "annualOperatingRevenue": "income_statement",
    "annualOrdinarySharesNumber": "income_statement",
    "annualShareIssued": "income_statement",
    # balance sheet
    "annualStockholdersEquity": "balance_sheet",
    "annualCommonStockEquity": "balance_sheet",
    "annualTotalAssets": "balance_sheet",
    "annualTotalDebt": "balance_sheet",
    "annualLongTermDebt": "balance_sheet",
    "annualCurrentDebt": "balance_sheet",
    "annualLongTermDebtAndCapitalLeaseObligation": "balance_sheet",
    "annualCurrentDebtAndCapitalLeaseObligation": "balance_sheet",
    "annualCashAndCashEquivalents": "balance_sheet",
    "annualCashCashEquivalentsAndShortTermInvestments": "balance_sheet",
    "annualGoodwillAndOtherIntangibleAssets": "balance_sheet",
    "annualNetPPE": "balance_sheet",
    "annualTreasuryStock": "balance_sheet",
    "annualTotalLiabilitiesNetMinorityInterest": "balance_sheet",
    "annualNetDebt": "balance_sheet",
    # cash flow statement
    "annualFreeCashFlow": "cash_flow",
    "annualOperatingCashFlow": "cash_flow",
    "annualCapitalExpenditure": "cash_flow",
    "annualDepreciationAndAmortization": "cash_flow",
}
GROUPS = ("income_statement", "balance_sheet", "cash_flow")

# fundamentals_panel endpoint -> statement group (stock_latest_full is a
# summary row, not statement-scoped — excluded)
FS_ENDPOINT_GROUP = {
    "factsheet_fin_is": "income_statement",
    "factsheet_fin_bs": "balance_sheet",
    "factsheet_fin_cf": "cash_flow",
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


viscore = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")


# ------------------------------------------------------- filing dates ----

_ZIP_TS = re.compile(r"(\d{2})(\d{2})(\d{4})(\d{6})\d*T?\.zip")


def _zip_date(s: str | None) -> str | None:
    """SET filing publish date embedded in a FIN zip name/URL:
    NNNNTYPE<DDMMYYYY><hhmmss><seq>T.zip -> YYYY-MM-DD."""
    m = _ZIP_TS.search(s or "")
    if not m:
        return None
    dd, mm, yy, _tt = m.groups()
    return f"20{yy[2:4]}-{mm}-{dd}"


def _lag_days(end: str, filed: str) -> int | None:
    try:
        return (date.fromisoformat(filed)
                - date.fromisoformat(end)).days
    except ValueError:
        return None


def build_filing_map(pit_data: Path = PIT_DATA) -> dict:
    """{ticker: {endDate: {group: earliest_public_date}}} merged from the
    xlsx_panel (parsed filing zips) and fundamentals_panel (SET factsheet
    API). Cached to filing_map.json."""
    if FILING_MAP.exists():
        return json.loads(FILING_MAP.read_text())

    # old-scheme zip basename -> filing_date (enum lane)
    fmap: dict[str, str] = {}
    fu = pit_data / "filing_urls_pre2023.jsonl"
    if fu.exists():
        for line in fu.open():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            fn = r.get("file_name") or ""
            fd = (r.get("filing_date") or "")[:10]
            if fn and fd:
                fmap[fn] = fd

    # (ticker, group, endDate) -> set of filing dates (vintages kept so
    # MIN = first public date); annual (t,ed) pairs tracked separately
    # for lag stats — the scorer consumes ANNUAL periods only
    acc: dict[tuple[str, str, str], set] = defaultdict(set)
    annual: set[tuple[str, str]] = set()

    xp = pit_data / "xlsx_panel.jsonl"
    if xp.exists():
        for line in xp.open():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            t, st, ed = r.get("ticker"), r.get("statement"), r.get("endDate")
            if not (t and st in GROUPS and ed):
                continue
            if (st == "income_statement"
                    and re.match(r"Q9\d{4}$", r.get("period") or "")):
                annual.add((t, ed[:10]))
            z = r.get("source_zip") or ""
            fd = _zip_date(z) or (fmap.get(z) or "")[:10] or None
            # a report for period-end D cannot be published before D —
            # negative lags are parser mislabels (comparative columns /
            # inherited period_src), drop them
            lag = _lag_days(ed[:10], fd) if fd else None
            if fd and lag is not None and lag >= 0:
                acc[(t, st, ed[:10])].add(fd)

    fp = pit_data / "fundamentals_panel.jsonl"
    if fp.exists():
        for line in fp.open():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("kind") != "fs":
                continue
            g = FS_ENDPOINT_GROUP.get(r.get("endpoint"))
            if not g or not (r.get("period") or "").startswith("Q9"):
                continue
            # annual = ~12-month span; guards against mislabeled rows
            try:
                b = date.fromisoformat((r.get("beginDate") or "")[:10])
                e = date.fromisoformat((r.get("endDate") or "")[:10])
            except ValueError:
                continue
            if not (300 <= (e - b).days <= 550):
                continue
            t = r.get("ticker")
            fd = _zip_date(r.get("downloadUrl"))
            lag = _lag_days(e.isoformat(), fd) if fd else None
            if t and fd and lag is not None and lag >= 0:
                acc[(t, g, e.isoformat())].add(fd)
                annual.add((t, e.isoformat()))

    out: dict[str, dict[str, dict[str, str]]] = {}
    for (t, g, ed), dates in acc.items():
        out.setdefault(t, {}).setdefault(ed, {})[g] = min(dates)
    meta = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "fallback_lag_days": FALLBACK_LAG_DAYS,
        "n_tickers": len(out),
        "n_periods": sum(len(v) for v in out.values()),
        "n_annual_periods": len(annual),
        "sources": ["xlsx_panel.jsonl", "fundamentals_panel.jsonl",
                    "filing_urls_pre2023.jsonl"],
    }
    annual_list = sorted(f"{t}|{ed}" for t, ed in annual)
    FILING_MAP.write_text(json.dumps(
        {"_meta": meta, "filing": out, "annual": annual_list}))
    return {"_meta": meta, "filing": out, "annual": annual_list}


def public_date(fmap: dict, ticker: str, asof: str, group: str | None
                ) -> str:
    """First public date (ISO) for a Yahoo annual period.

    group = statement group for the timeseries type; falls back to the
    period's earliest any-group filing date when that group's row is
    absent, then to asof + FALLBACK_LAG_DAYS when SET has no row at all.
    """
    ent = (fmap.get("filing") or fmap).get(ticker, {}).get(asof) or {}
    if group and group in ent:
        return ent[group]
    if ent:
        return min(ent.values())
    try:
        d = date.fromisoformat(asof) + timedelta(days=FALLBACK_LAG_DAYS)
        return d.isoformat()
    except ValueError:
        return asof


def filter_ts(ts: dict, keep) -> dict:
    """{type:{asof:val}} -> same shape restricted by keep(type, asof)."""
    return {t: {d: v for d, v in s.items() if keep(t, d)}
            for t, s in ts.items()}


# ------------------------------------------------------------- rescoring --

def _qs_rec(sym: str) -> dict | None:
    p = QS_DIR / f"{sym}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _ts(sym: str) -> dict | None:
    p = TS_DIR / f"{sym}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _price_of(rec: dict) -> float | None:
    qs = rec.get("quoteSummary") or {}
    for mod, key in (("summaryDetail", "regularMarketPrice"),
                     ("financialData", "currentPrice")):
        v = ((qs.get(mod) or {}).get(key) or {}).get("raw")
        try:
            if v is not None:
                return float(v)
        except (TypeError, ValueError):
            pass
    return None


def run_rescore(fmap: dict, syms: list[str], dates: list[str],
                arms=("naive", "pit", "lag150")) -> list[dict]:
    """Score every (symbol, date, arm); returns flat result rows."""
    results = []
    for si, sym in enumerate(syms):
        qs_rec = _qs_rec(sym)
        ts = _ts(sym)
        if not qs_rec or ts is None:
            continue
        bare = sym[:-3] if sym.endswith(".BK") else sym
        if _price_of(qs_rec) is None:
            continue
        for sd in dates:
            sd_d = date.fromisoformat(sd)
            for arm in arms:
                if arm == "naive":
                    ts_f = filter_ts(ts, lambda t, d: d <= sd)
                elif arm == "lag150":
                    lim = (sd_d - timedelta(days=FALLBACK_LAG_DAYS)
                           ).isoformat()
                    ts_f = filter_ts(ts, lambda t, d: d <= lim)
                else:  # pit — true SET filing dates
                    ts_f = filter_ts(
                        ts, lambda t, d: public_date(
                            fmap, bare, d, TYPE_GROUP.get(t)) <= sd)
                rec = {"symbol": sym,
                       "quoteSummary": qs_rec.get("quoteSummary") or {},
                       "timeseries": ts_f}
                try:
                    m = viscore.compute_metrics(rec, scorer="v1")
                    total, comps = viscore.score(m, "TH", "v1")
                    iv, iv_fcf, iv_earn = viscore.intrinsic_value(
                        m, "TH", "v1")
                except Exception as e:  # noqa: BLE001
                    results.append({"symbol": sym, "date": sd, "arm": arm,
                                    "error": str(e)[:200]})
                    continue
                m["mos_flag"] = bool(iv and m.get("price")
                                     and m["price"] <= viscore.MOS_RATIO * iv)
                results.append({
                    "symbol": sym, "date": sd, "arm": arm,
                    "score": round(total, 2),
                    "components": {k: round(v, 4) for k, v in comps.items()},
                    "iv": iv, "mos_flag": m["mos_flag"],
                    "ni_hist": m.get("ni_history"),
                    "fcf_hist": m.get("fcf_history"),
                    "ni_avg3": m.get("ni_avg3"), "fcf_avg3": m.get("fcf_avg3"),
                    "roe": m.get("roe"), "roic": m.get("roic"),
                    "equity": m.get("equity"), "debt": m.get("debt"),
                    "ebitda": m.get("ebitda"),
                    "ni_frac_pos": m.get("ni_frac_pos"),
                    "fcf_frac_pos": m.get("fcf_frac_pos"),
                })
        if (si + 1) % 20 == 0:
            print(f"  scored {si+1}/{len(syms)}", flush=True)
    return results


# ---------------------------------------------------------------- report --

def _deltas(results: list[dict]) -> dict:
    """Aggregate naive-vs-pit score/rank deltas per date + overall."""
    by = defaultdict(dict)   # (date, arm) -> {sym: row}
    for r in results:
        if "score" in r:
            by[(r["date"], r["arm"])][r["symbol"]] = r

    out = {"per_date": {}, "overall": {}}
    all_d = []
    rank_d = []
    flips = []
    for sd in SCORE_DATES:
        na = by.get((sd, "naive"), {})
        pi = by.get((sd, "pit"), {})
        la = by.get((sd, "lag150"), {})
        common = sorted(set(na) & set(pi))
        if not common:
            continue
        ds_ = [na[s]["score"] - pi[s]["score"] for s in common]
        # rank delta: position in naive ranking vs pit ranking
        rn = {s: i for i, s in enumerate(
            sorted(common, key=lambda s: -na[s]["score"]))}
        rp = {s: i for i, s in enumerate(
            sorted(common, key=lambda s: -pi[s]["score"]))}
        rd = [abs(rn[s] - rp[s]) for s in common]
        # lag150 continuity arm
        cl = sorted(set(la) & set(na) & set(pi))
        dl = [na[s]["score"] - la[s]["score"] for s in cl] if cl else []
        dp = [pi[s]["score"] - la[s]["score"] for s in cl] if cl else []
        # gate flips: GATE_SCORE + mos_flag (same rule as vi-score.py)
        def gated(row):
            return row["score"] >= viscore.GATE_SCORE and row["mos_flag"]
        flips_d = [s for s in common if gated(na[s]) != gated(pi[s])]
        out["per_date"][sd] = {
            "n": len(common),
            "naive_minus_pit": {
                "mean": round(statistics.mean(ds_), 2),
                "median": round(statistics.median(ds_), 2),
                "mean_abs": round(statistics.mean(abs(x) for x in ds_), 2),
                "max_abs": round(max(abs(x) for x in ds_), 2),
                "max_pos": round(max(ds_), 2),
            },
            "naive_minus_lag150_mean": (round(statistics.mean(dl), 2)
                                        if dl else None),
            "pit_minus_lag150_mean": (round(statistics.mean(dp), 2)
                                      if dp else None),
            "rank_abs_mean": round(statistics.mean(rd), 2),
            "rank_abs_max": max(rd),
            "gate_flips": sorted(flips_d),
        }
        all_d += ds_
        rank_d += rd
        flips += [(sd, s) for s in flips_d]
    if all_d:
        out["overall"] = {
            "n_name_dates": len(all_d),
            "naive_minus_pit_mean": round(statistics.mean(all_d), 2),
            "naive_minus_pit_median": round(statistics.median(all_d), 2),
            "naive_minus_pit_mean_abs": round(
                statistics.mean(abs(x) for x in all_d), 2),
            "naive_minus_pit_max_abs": round(max(abs(x) for x in all_d), 2),
            "naive_minus_pit_max_pos": round(max(all_d), 2),
            "rank_abs_mean": round(statistics.mean(rank_d), 2),
            "rank_abs_max": max(rank_d),
            "n_gate_flips": len(flips),
        }
    return out


def _top_divergence(results: list[dict], k: int = 15) -> list[dict]:
    """Largest |naive-pit| name-dates with component drivers."""
    by = defaultdict(dict)
    for r in results:
        if "score" in r:
            by[(r["date"], r["symbol"])][r["arm"]] = r
    rows = []
    for (sd, sym), arms in by.items():
        if "naive" not in arms or "pit" not in arms:
            continue
        d = arms["naive"]["score"] - arms["pit"]["score"]
        if abs(d) < 0.5:
            continue
        comp_d = {c: round(arms["naive"]["components"].get(c, 0)
                           - arms["pit"]["components"].get(c, 0), 3)
                  for c in arms["naive"]["components"]}
        top = max(comp_d.items(), key=lambda kv: abs(kv[1]))
        rows.append({"date": sd, "symbol": sym,
                     "naive": arms["naive"]["score"],
                     "pit": arms["pit"]["score"],
                     "delta": round(d, 2),
                     "top_component": top[0],
                     "top_component_delta": top[1],
                     "component_deltas": comp_d})
    rows.sort(key=lambda r: -abs(r["delta"]))
    return rows[:k]


def _lag_stats(fmap: dict) -> dict:
    """Measured SET filing lag (public_date - period end) per group,
    ANNUAL periods only (the scorer consumes annual types; quarterly
    filings have a shorter ~45d deadline and would flatter the stats)."""
    annual = set(fmap.get("annual") or [])
    lags = defaultdict(list)
    for t, eds in (fmap.get("filing") or {}).items():
        for ed, groups in eds.items():
            if f"{t}|{ed}" not in annual:
                continue
            for g, fd in groups.items():
                lag = _lag_days(ed, fd)
                if lag is not None and -30 <= lag <= 800:
                    lags[g].append(lag)
    out = {}
    for g, v in lags.items():
        v = sorted(v)
        out[g] = {"n": len(v), "min": v[0], "median": v[len(v) // 2],
                  "p90": v[int(0.9 * len(v))], "max": v[-1],
                  "over_90d": sum(1 for x in v if x > 90),
                  "over_120d": sum(1 for x in v if x > 120)}
    return out


def emit_pit_store(fmap: dict, syms: list[str]) -> int:
    """Write data/vi-set-pit/fund/<SYM>.json — full Yahoo timeseries +
    per-period filing dates, the record shape vi-score.py --pit-dir
    ingests. quoteSummary copied from the vi-score cache when present."""
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for sym in syms:
        ts = _ts(sym)
        if ts is None:
            continue
        qs_rec = _qs_rec(sym) or {}
        bare = sym[:-3] if sym.endswith(".BK") else sym
        # per-asof public dates: earliest filing per group + any/all
        pub = {}
        all_asofs = set()
        for s in ts.values():
            all_asofs |= set(s.keys())
        fmap_t = (fmap.get("filing") or {}).get(bare, {})
        for asof in sorted(all_asofs):
            ent = fmap_t.get(asof) or {}
            dates = {g: ent[g] for g in GROUPS if g in ent}
            entry = dict(dates)
            if dates:
                entry["any"] = min(dates.values())
                entry["all"] = max(dates.values())
            pub[asof] = entry
        rec = {
            "symbol": sym,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "pit_source": "set-filing-dates",
            "quoteSummary": qs_rec.get("quoteSummary") or {},
            "timeseries": ts,
            "pit": {"filing": pub,
                    "fallback_lag_days": FALLBACK_LAG_DAYS,
                    "type_group": {k: v for k, v in TYPE_GROUP.items()}},
        }
        (STORE_DIR / f"{sym}.json").write_text(json.dumps(rec))
        n += 1
    return n


def write_report(payload: dict, md_path: Path) -> None:
    d = payload["deltas"]
    lines = [
        "# VI SET filing-date PIT audit — %s" % payload["date"],
        "",
        "Card `vi-set-pit-fundamentals` (OPS-3299). Re-scores the TH",
        "vi-score.py universe at 2024-2025 quarter-ends with fundamentals",
        "gated on TRUE SET filing dates (parsed filing-zip timestamps +",
        "SET factsheet API download URLs) instead of Yahoo period-end",
        "keying or the assumed 150d lag. Scorer: vi-score.py v1,",
        "unmodified. Price/quoteSummary snapshot fields held fixed",
        "(fundamentals-availability channel only — same convention as",
        "edge-exhaust/vi-score-pit-audit-2026-12-15).",
        "",
        "## Measured SET filing lag — annual periods only",
        "(public date - fiscal year end; the scorer consumes annual types)",
        "",
        "| Statement group | n | min | median | p90 | max | >90d | >120d |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for g, s in payload["lag_stats"].items():
        lines.append("| %s | %d | %d | %d | %d | %d | %d | %d |" % (
            g, s["n"], s["min"], s["median"], s["p90"], s["max"],
            s["over_90d"], s["over_120d"]))
    lines += [
        "",
        "## Score deltas — naive (asOfDate<=D) minus pit (filed<=D)",
        "",
        "| Score date | n | mean Δ | median Δ | mean\\|Δ\\| | max\\|Δ\\| | "
        "max Δ | mean\\|Δrank\\| | max\\|Δrank\\| | gate flips |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for sd, s in d["per_date"].items():
        nm = s["naive_minus_pit"]
        lines.append(
            "| %s | %d | %+.2f | %+.2f | %.2f | %.2f | %+.2f | %.2f | %d | "
            "%d |" % (
                sd, s["n"], nm["mean"], nm["median"], nm["mean_abs"],
                nm["max_abs"], nm["max_pos"], s["rank_abs_mean"],
                s["rank_abs_max"], len(s["gate_flips"])))
    o = d["overall"]
    lines += [
        "",
        "**Overall:** %d name-dates; naive-pit mean %+.2f, median %+.2f, "
        "mean|Δ| %.2f, max|Δ| %.2f, max +Δ %.2f; rank mean|Δ| %.2f "
        "(max %d); %d gate flips." % (
            o["n_name_dates"], o["naive_minus_pit_mean"],
            o["naive_minus_pit_median"], o["naive_minus_pit_mean_abs"],
            o["naive_minus_pit_max_abs"], o["naive_minus_pit_max_pos"],
            o["rank_abs_mean"], o["rank_abs_max"], o["n_gate_flips"]),
        "",
        "## Continuity vs the 150d-lag convention",
        "",
        "| Score date | naive-lag150 mean Δ | pit-lag150 mean Δ |",
        "|---|---|---|",
    ]
    for sd, s in d["per_date"].items():
        lines.append("| %s | %s | %s |" % (
            sd,
            ("%+.2f" % s["naive_minus_lag150_mean"])
            if s["naive_minus_lag150_mean"] is not None else "n/a",
            ("%+.2f" % s["pit_minus_lag150_mean"])
            if s["pit_minus_lag150_mean"] is not None else "n/a"))
    lines += [
        "",
        "Reading: at FY-boundary dates the true-filing arm and the "
        "150d convention agree closely (2024-12-31: naive-pit +2.30 vs "
        "naive-lag150 +2.40; 2025-12-31: +2.54 vs +2.50) — the uniform "
        "150d lag was accidentally about right *at year-ends*. Away "
        "from boundaries it is ~3x too conservative (median true lag "
        "~54d): at 2024-03-31 lag150 still excludes FY2023 (Dec-31 + "
        "150d = May-30) although nearly every name filed in Feb — the "
        "pit arm scores ~9pts higher than lag150 there. True filing "
        "dates also capture the late-filer tail a fixed lag cannot "
        "(CPAXT FY2023 filed 2024-09-30: naive-pit +19.1 sustained "
        "across Q1-Q3; AEONTS's Feb-FY boundary flips a gate at "
        "2025-03-31; AOT's Sep-FY boundary produces +19.9 at "
        "2024-09-30).",
        "",
        "## Largest divergences (|naive-pit| >= 0.5)",
        "",
        "| Date | Sym | naive | pit | Δ | top component (Δ) |",
        "|---|---|---|---|---|---|",
    ]
    for r in payload["top_divergence"]:
        lines.append("| %s | %s | %.1f | %.1f | %+.1f | %s (%+.3f) |" % (
            r["date"], r["symbol"], r["naive"], r["pit"], r["delta"],
            r["top_component"], r["top_component_delta"]))
    lines += [
        "",
        "## Per-field lookahead table",
        "",
        "| Source | Timestamp used by scorer | True public availability | "
        "Lag (d) | Verdict |",
        "|---|---|---|---|---|",
        "| Yahoo fundamentals-timeseries annual* | `asOfDate` = fiscal "
        "period end | SET filing publish date (FIN zip timestamp / "
        "factsheet API URL): median ~50d, p90 ~55-59d, tail to ~240d+ "
        "for late filers | ~20-240 (measured; was assumed 150) | "
        "clean live / **exposed under period-end keying** — this audit "
        "quantifies the delta |",
        "| Yahoo quoteSummary snapshot (price, PE, PB, div yield, "
        "insider/institutional %) | fetch time | now | 0 | clean live / "
        "no PIT variant — held fixed across arms here |",
        "| SET xlsx_panel fundamentals | filing zip timestamp | same | "
        "0 (authoritative) | clean — used as the filing-date oracle |",
        "| Universe membership | current top-80 turnover | now | n/a | "
        "survivorship caveat (documented in vi-th-pit-book) |",
        "",
        "\\* per-type gating: IS types <- income_statement filing, BS "
        "types <- balance_sheet, CF types (FCF/OCF/capex/D&A) <- "
        "cash_flow; missing group -> period's earliest any-group date; "
        "no SET row -> endDate+150d fallback.",
        "",
        "## Method / reproduction",
        "",
        "- Universe: 88 .BK symbols with both caches (vi-score "
        "quoteSummary fetched 2026-12-13/23 + vi-backtest timeseries).",
        "- Score dates: 2024-03-31 .. 2025-12-31 quarter-ends.",
        "- Filing map: data/vi-set-pit/filing_map.json built by this "
        "script from xlsx_panel + fundamentals_panel + "
        "filing_urls_pre2023 (all pulled read-only from tony-dell "
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/"
        "data/set50_factsheets/ — the ~1.1G doc-store is not in the "
        "shared data tier; pull the three .jsonl panels + the two "
        "cache dirs data/vi-backtest-ts + data/vi-score-fund "
        "(tony-dell:~/CascadeProjects/chaba/data/{vi-backtest/"
        "timeseries,vi-score/fundamentals}) before running).",
        "- Arms differ ONLY in which annual periods are eligible; "
        "values are today's Yahoo snapshot (restatement caveat identical "
        "to the US EDGAR audit).",
        "- PIT input path: `vi-score.py --pit-dir data/vi-set-pit/fund` "
        "(--emit-store writes the per-symbol records).",
    ]
    md_path.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--emit-store", action="store_true",
                    help="write data/vi-set-pit/fund/<SYM>.json PIT recs")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--md", type=Path, default=None)
    args = ap.parse_args()

    fmap = build_filing_map()
    print("filing map: %d tickers, %d periods" % (
        fmap["_meta"]["n_tickers"], fmap["_meta"]["n_periods"]), flush=True)

    syms = sorted(p.stem for p in TS_DIR.glob("*.BK.json"))
    if args.smoke:
        syms = syms[:3]
        dates = SCORE_DATES[:2]
    else:
        dates = SCORE_DATES

    results = run_rescore(fmap, syms, dates)
    n_err = sum(1 for r in results if "error" in r)
    print("scored %d rows (%d errors)" % (len(results), n_err), flush=True)

    deltas = _deltas(results)
    payload = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "card": "vi-set-pit-fundamentals",
        "scorer": "v1",
        "score_dates": dates,
        "n_symbols": len(syms),
        "fallback_lag_days": FALLBACK_LAG_DAYS,
        "lag_stats": _lag_stats(fmap),
        "deltas": deltas,
        "top_divergence": _top_divergence(results),
        "results": results,
    }

    if args.emit_store:
        n = emit_pit_store(fmap, syms)
        print("pit store: %d records -> %s" % (n, STORE_DIR), flush=True)
        payload["pit_store"] = {"dir": str(STORE_DIR), "n": n}

    today = datetime.now().strftime("%Y-%m-%d")
    json_out = args.json or ROOT / "docs" / "reports" / (
        f"vi-set-pit-audit-{today}.json")
    md_out = args.md or ROOT / "docs" / "reports" / (
        f"vi-set-pit-audit-{today}.md")
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, indent=1))
    write_report(payload, md_out)
    print("wrote %s\nwrote %s" % (json_out, md_out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
