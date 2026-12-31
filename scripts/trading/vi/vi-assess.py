#!/usr/bin/env python3
"""vi-assess.py — VI 5-block assessment drafter (machine half).

Card: vi-assess-automated-5-block-assessment-d-105d45. Emits the human
deep-read template for any ticker: blocks 1-4 machine-filled from the
committed caches/reports, block 5 (verdict) left blank for the human.

ADVISORY ONLY — read-only over caches; does NOT touch vi-score.py
selection, vi-paper.py gate, or any live rule. Live fetches (Yahoo
bars/meta) are cache-first and only fill gaps; --no-network disables
them entirely.

Sources (all read-only):
  - docs/reports/*vi-score*.json          latest scorecard run (run-2
    primary: score/gate/subscores/sector/industry; run-1 phase0
    supplements pb/mktcap/earnings_yield where run-2 lacks them)
  - docs/reports/vi-flags-<date>.json     forensic flags per name +
    ledger price overlay for holdings
  - docs/reports/vi-flags-backtest-*.json flag->return context
    ("interrogate, not avoid" — see vi-flags-backtest-2026-12-13.md)
  - docs/reports/vi-sector-decay-*.json   per-sector score->return
    spearman; sectors with spearman<0 are "inverted" (score
    anti-predicts there)
  - docs/reports/vi-paper-ledger.json     --holdings positions
  - docs/reports/vi-backtest*.json        latest PIT obs per sym
    (pb/pe/ey/mktcap/div_yield_ttm fallback)
  - data/vi-backtest/bars/<sym>.json      daily bars (cache-first;
    fetch_bars fills a miss exactly like vi-flags.py does)
  - data/vi-score/fundamentals/<sym>.json fundamentals meta
    (longBusinessSummary when present); else live assetProfile fetch

Blocks:
  1 BUSINESS      sector/industry + one-line description
  2 SCORECARD     latest scorecard row: subscores, gate, metrics
  3 FORENSIC      flags that fired + severity + backtest context
  4 CONFIRM/DENY   auto-metrics: ey, fcf_yield, pb/pe, div_yield_ttm,
                   div_coverage, 52w range position, 6m momentum, mktcap
  5 VERDICT       blank — buy/watch/reject + "what would change my mind"

Machine-readable verdict front-matter (line-parseable for the later
verdict-vs-returns calibration script, same method as flags backtest):

    ---
    sym: BBL.BK
    date: 2026-12-13
    verdict: ""
    ---

Usage:
    vi-assess.py BBL.BK [TOP.BK ...]        # explicit symbols
    vi-assess.py --symbols FILE             # one ticker per line
    vi-assess.py --gate                     # all gate-passers
    vi-assess.py --holdings                 # vi-paper ledger positions
    vi-assess.py --gate --holdings          # union
    vi-assess.py BBL.BK --no-network        # caches/reports only
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "reports"
OUT_DIR = REPORT_DIR / "assessments"
LEDGER_PATH = REPORT_DIR / "vi-paper-ledger.json"
FUND_DIR = ROOT / "data" / "vi-score" / "fundamentals"

# vi-sector-decay measured (TH universe, 2026-12-13): sectors whose
# score->fwd12 spearman is negative = "inverted". Fallback if the
# report JSON is absent — keep in sync with vi-sector-decay-*.json.
INVERTED_FALLBACK = {"Consumer Cyclical", "Utilities", "Real Estate"}

GATE_MIN_SCORE = 60
GATE_MAX_PIV = 0.77          # price <= 0.77 * IV (run-2 gate rule)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------- sources --

def _json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _report_date(path: Path) -> str:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    return m.group(1) if m else ""


def _newest(paths: list[Path]) -> Path | None:
    """Newest report by embedded date, then mtime."""
    def key(p: Path):
        return (_report_date(p), p.stat().st_mtime)
    return max(paths, key=key) if paths else None


def load_scorecards() -> list[dict]:
    """All *vi-score* report JSONs carrying a results[] table, newest
    first. [0] = primary (run-2), [1] = supplement (run-1)."""
    cards = []
    for p in REPORT_DIR.glob("*vi-score*.json"):
        d = _json(p)
        res = (d or {}).get("results")
        if isinstance(res, list) and res and "symbol" in (res[0] or {}):
            cards.append({"path": p, "data": d,
                          "date": _report_date(p) or
                                  str(d.get("generated_at") or "")[:10],
                          "name": p.name})
    cards.sort(key=lambda c: (c["date"], "run2" in c["name"]),
               reverse=True)
    return cards


def load_flags() -> dict | None:
    p = _newest(sorted(REPORT_DIR.glob("vi-flags-2*.json")))
    return _json(p) if p else None


def load_flags_backtest() -> dict | None:
    p = _newest(sorted(REPORT_DIR.glob("vi-flags-backtest-*.json")))
    return _json(p) if p else None


def load_sector_decay() -> dict | None:
    p = _newest(sorted(REPORT_DIR.glob("vi-sector-decay-*.json")))
    return _json(p) if p else None


def load_sanity() -> dict:
    """Newest scorer-sanity-*.json -> {sym: entry}. Post-score bounds/
    plausibility/drift flags from scripts/trading/vi/vi-score-sanity.py (card
    scorer-sanity-harness-bounds-checks-dege-8bcbfb)."""
    p = _newest(sorted(REPORT_DIR.glob("scorer-sanity-*.json")))
    d = _json(p) if p else None
    return (d or {}).get("names") or {}


def load_obs() -> dict[str, dict]:
    """sym -> latest PIT obs row, preferring the newest backtest file
    that carries it (v2 refined scorer first by generated_at order)."""
    files = sorted(REPORT_DIR.glob("vi-backtest*.json"),
                   key=lambda p: _report_date(p))
    out: dict[str, dict] = {}
    for p in files:
        d = _json(p)
        for o in (d or {}).get("obs") or []:
            sym = o.get("sym")
            if sym and (sym not in out or o.get("date", "") >=
                        out[sym].get("date", "")):
                out[sym] = o
    return out


def load_ledger_positions() -> list[str]:
    d = _json(LEDGER_PATH) or {}
    return sorted((d.get("positions") or {}).keys())


# ------------------------------------------------------- per-symbol ctx --

def _fund_path(sym: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9.]", "_", sym)
    return FUND_DIR / f"{safe}.json"


def _qs_find(node, keys):
    """First string value under any of `keys`, depth-first."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in keys and isinstance(v, str) and v.strip():
                return v.strip()
            r = _qs_find(v, keys)
            if r:
                return r
    elif isinstance(node, list):
        for v in node:
            r = _qs_find(v, keys)
            if r:
                return r
    return None


def _scan_description(qs: dict) -> tuple[str | None, str | None,
                                        str | None]:
    """Pull (longBusinessSummary, sector, industry) out of a cached
    quoteSummary blob — walks assetProfile/quoteType/defaultKeyStats."""
    desc = _qs_find(qs, {"longBusinessSummary"})
    sect = _qs_find(qs, {"sectorDisp", "sector"})
    ind = _qs_find(qs, {"industryDisp", "industry"})
    return desc, sect, ind


class MetaCache:
    """Per-run description/sector/industry resolver: fundamentals
    cache first, live assetProfile+quoteType fetch on miss (skipped
    with allow_fetch=False). Live results are NOT written back —
    vi-assess stays read-only over the cache dirs."""

    def __init__(self, allow_fetch: bool):
        self.allow_fetch = allow_fetch
        self._yahoo = None
        self._memo: dict[str, dict] = {}

    def _y(self):
        if self._yahoo is None:
            vs = _load("vi_score", ROOT / "scripts" / "trading" / "vi" / "vi-score.py")
            self._yahoo = vs.Yahoo(refresh=False)
        return self._yahoo

    def get(self, sym: str) -> dict:
        if sym in self._memo:
            return self._memo[sym]
        out = {"description": None, "sector": None, "industry": None}
        rec = _json(_fund_path(sym))
        qs = (rec or {}).get("quoteSummary") or {}
        if qs:
            d, s, i = _scan_description(qs)
            out.update(description=d, sector=s, industry=i)
            out["market_cap"] = _qs_find(qs, {"marketCap"})
        if self.allow_fetch and (not out["description"]
                                 or not out["sector"]):
            try:
                y = self._y()
                import urllib.parse
                res = None
                last_err = None
                for host in ("query2", "query1"):
                    url = (f"https://{host}.finance.yahoo.com/v10/"
                           f"finance/quoteSummary/"
                           + urllib.parse.quote(sym, safe="")
                           + "?modules=assetProfile,quoteType,"
                           "defaultKeyStatistics,price"
                           + "&crumb=" + y.crumb)
                    try:
                        data = y._get(url)
                        res = (((data.get("quoteSummary") or {})
                                .get("result")) or [None])[0]
                        break
                    except Exception as e:  # noqa: BLE001
                        last_err = e
                if res is None:
                    raise last_err or RuntimeError("no quoteSummary")
                ap = res.get("assetProfile") or {}
                qt = res.get("quoteType") or {}
                ks = res.get("defaultKeyStatistics") or {}
                sd_ = res.get("price") or {}
                mc = (sd_.get("marketCap") or ks.get("marketCap"))
                out["market_cap"] = (mc.get("raw")
                                     if isinstance(mc, dict) else mc)
                out["description"] = (ap.get("longBusinessSummary")
                                      or out["description"])
                out["sector"] = ap.get("sectorDisp") or out["sector"]
                out["industry"] = ap.get("industryDisp") or out["industry"]
                out["name"] = (ap.get("longName")
                               or qt.get("longName") or qt.get("shortName"))
                out["exchange"] = qt.get("exchange")
                out["quote_type"] = qt.get("quoteType")
            except Exception as e:  # noqa: BLE001
                out["fetch_error"] = str(e)[:120]
        self._memo[sym] = out
        return out


_BAR_CTX = {}


def bars_ctx(sym: str, allow_fetch: bool) -> dict | None:
    """Price/trend context from daily bars (adj closes): last close,
    6m/1y momentum, position in 52w range, sma200. Cache-first; a miss
    goes through vi-backtest.fetch_bars (same fetch-on-miss pattern as
    vi-flags._bars_ctx) unless allow_fetch=False."""
    if sym in _BAR_CTX:
        return _BAR_CTX[sym]
    rec = None
    vb = None
    bar_dir = ROOT / "data" / "vi-backtest" / "bars"
    safe = "".join(c if c.isalnum() or c == "." else "_" for c in sym)
    cache = bar_dir / f"{safe}.json"
    if cache.exists():
        rec = _json(cache)
    elif allow_fetch:
        try:
            vb = _load("vi_backtest", ROOT / "scripts" / "trading" / "vi" / "vi-backtest.py")
            rec = vb.fetch_bars(sym, refresh=False)
        except Exception as e:  # noqa: BLE001
            rec = {"_error": str(e)[:120]}
    if not rec or rec.get("_error") or not rec.get("bars"):
        _BAR_CTX[sym] = None
        return None
    bars = rec["bars"]
    adj = [b[6] for b in bars]
    last_px = bars[-1][4]          # [t,o,h,l,c,v,adj] — b[4]=close
    last_adj = adj[-1]

    def ret(n):
        i = len(adj) - 1 - n
        return (last_adj / adj[i] - 1.0) if i >= 0 and adj[i] else None

    win = adj[-252:]
    lo, hi = (min(win), max(win)) if win else (None, None)
    sma200 = (sum(adj[-200:]) / min(200, len(adj))
              if len(adj) >= 50 else None)
    ctx = {
        "last_close": last_px,
        "last_date": datetime.fromtimestamp(
            bars[-1][0], tz=timezone.utc).strftime("%Y-%m-%d"),
        "ret_6m": ret(126),
        "ret_1y": ret(252),
        "hi_52w": hi, "lo_52w": lo,
        "pos_52w": ((last_adj - lo) / (hi - lo)
                    if hi and lo and hi > lo else None),
        "sma200": sma200,
        "above_sma200": (last_adj > sma200) if sma200 else None,
        "n_bars": len(bars),
    }
    _BAR_CTX[sym] = ctx
    return ctx


# ------------------------------------------------------------- lookups --

def scorecard_rows(cards: list[dict]) -> dict[str, dict]:
    """sym -> {primary row+src, supplement row} across all scorecard
    runs. cards[0] is the newest (run-2)."""
    out: dict[str, dict] = {}
    for ci, card in enumerate(cards):
        for r in card["data"].get("results") or []:
            sym = r.get("symbol")
            if not sym:
                continue
            slot = out.setdefault(sym, {})
            if "primary" not in slot:
                # cards are newest-first: first card carrying this sym is
                # its newest coverage (incremental runs only hold the
                # delta names — they must not demote run-2 rows).
                slot["primary"] = r
                slot["primary_src"] = (card["name"], card["date"])
            else:
                slot.setdefault("supplement", r)
                slot.setdefault("supplement_src", (card["name"],
                                                   card["date"]))
    return out


def run1_gate(row: dict) -> bool | None:
    """phase0.json has no gate field; the published gate is
    score>=60 AND price <= 0.77*IV, which the row exposes as
    mos_flag (mos_ratio_actual = price/IV)."""
    score = row.get("score")
    mos = row.get("mos_flag")
    if score is None or mos is None:
        return None
    return bool(score >= GATE_MIN_SCORE and mos)


def gate_status(sym: str, srows: dict, cards: list[dict]) -> tuple:
    """(gate_bool|None, label) — primary scorecard gate field first,
    run-1 computed gate as fallback."""
    slot = srows.get(sym) or {}
    prim = slot.get("primary")
    prim_src = (slot.get("primary_src") or ("?", "?"))[0]
    if prim is not None:
        if prim.get("gate") is not None:
            return bool(prim["gate"]), f"scorecard {prim_src}"
        g = run1_gate(prim)
        if g is not None:
            return g, (f"scorecard {prim_src} "
                       "(computed: score>=60 & MOS)")
    supp = slot.get("supplement")
    if supp is not None:
        g = run1_gate(supp)
        if g is not None:
            supp_src = (slot.get("supplement_src") or ("?", "?"))[0]
            return g, (f"scorecard {supp_src} "
                       "(computed: score>=60 & MOS)")
    return None, "no scorecard row"


def sector_for(sym: str, srows: dict, meta: dict,
               supp: dict) -> tuple[str | None, str]:
    slot = srows.get(sym) or {}
    prim = slot.get("primary") or {}
    if prim.get("sector"):
        return prim["sector"], "scorecard"
    if supp.get(sym):
        return supp[sym], "sector-decay supplement"
    if meta.get("sector"):
        return meta["sector"], "yahoo meta"
    return None, "unknown"


def industry_for(sym: str, srows: dict, meta: dict) -> str | None:
    prim = (srows.get(sym) or {}).get("primary") or {}
    return prim.get("industry") or meta.get("industry")


def inverted_sectors(sd: dict | None) -> tuple[set, str]:
    if sd and isinstance(sd.get("sectors"), dict):
        inv = {sec for sec, v in sd["sectors"].items()
               if (v or {}).get("spearman") is not None
               and v["spearman"] < 0}
        return inv, "vi-sector-decay spearman<0"
    return set(INVERTED_FALLBACK), "fallback list (report missing)"


# ------------------------------------------------------------- drafting --

def _f(x, nd=2, pct=False):
    if x is None:
        return "—"
    return f"{x * 100:.{nd}f}%" if pct else f"{x:,.{nd}f}"


def _pick(*vals):
    for v in vals:
        if v is not None:
            return v
    return None


def confirm_metrics(sym: str, srows: dict, flags_name: dict | None,
                    bc: dict | None, obs_row: dict | None,
                    meta_d: dict | None = None) -> list[dict]:
    """Block-4 rows: (label, value_str, source)."""
    slot = srows.get(sym) or {}
    prim = slot.get("primary") or {}
    supp = slot.get("supplement") or {}
    rows = []

    def add(label, value, source):
        rows.append({"label": label, "value": value, "source": source})

    ey = _pick(supp.get("earnings_yield"),
               (1.0 / prim["trailing_pe"]
                if prim.get("trailing_pe") else None),
               obs_row and obs_row.get("earnings_yield"))
    add("earnings yield", _f(ey, pct=True),
        "run-1" if supp.get("earnings_yield") is not None else
        ("1/P-E (run-2)" if prim.get("trailing_pe") else
         "backtest obs" if obs_row else "—"))

    fy = _pick(prim.get("fcf_yield"), supp.get("fcf_yield"),
               obs_row and obs_row.get("fcf_yield"))
    add("FCF yield", _f(fy, pct=True),
        "run-2" if prim.get("fcf_yield") is not None else
        ("run-1" if supp.get("fcf_yield") is not None else
         "backtest obs" if obs_row else "—"))

    pb = _pick(supp.get("price_book"), obs_row and obs_row.get("pb"))
    pe = _pick(prim.get("trailing_pe"), supp.get("trailing_pe"),
               obs_row and obs_row.get("pe"))
    add("P/B", _f(pb), "run-1" if supp.get("price_book") is not None
        else ("backtest obs" if obs_row else "—"))
    add("P/E (ttm)", _f(pe, 1), "run-2" if prim.get("trailing_pe")
        is not None else ("run-1" if supp.get("trailing_pe") is not None
                          else "backtest obs" if obs_row else "—"))

    dy = _pick(prim.get("dividend_yield"), supp.get("dividend_yield"),
               obs_row and obs_row.get("div_yield_ttm"))
    add("div yield (ttm)", _f(dy, pct=True),
        "run-2" if prim.get("dividend_yield") is not None else
        ("run-1" if supp.get("dividend_yield") is not None else
         "backtest obs" if obs_row else "—"))

    dc = None
    if flags_name:
        f = (flags_name.get("flags") or {}).get("div_coverage") or {}
        if f.get("flag"):
            cov = f.get("coverage")
            dc = (f"FIRED ({f.get('severity')}) — "
                  + (f"FCF/div={cov:.2f}" if isinstance(cov, (int, float))
                     else (f.get("detail") or "")[:80]))
        elif f.get("coverage") is not None:
            dc = f"clean — FCF/div={f['coverage']:.2f}"
    add("div coverage (FCF/div)", dc or "—",
        "vi-flags" if flags_name else "—")

    if bc:
        if bc.get("pos_52w") is not None:
            add("vs 52w range", f"{bc['pos_52w'] * 100:.0f}% of range "
                f"(lo {_f(bc['lo_52w'], 2)} / hi {_f(bc['hi_52w'], 2)}, "
                f"last {_f(bc['last_close'], 2)})", "bars")
        if bc.get("ret_6m") is not None:
            add("6m momentum (adj)", _f(bc["ret_6m"], pct=True), "bars")
        if bc.get("above_sma200") is not None:
            add("vs sma200", "above" if bc["above_sma200"] else "below",
                "bars")
    else:
        add("price trend", "— (no bars cache/fetch)", "—")

    mc = _pick(supp.get("market_cap"),
               obs_row and obs_row.get("mktcap"),
               (meta_d or {}).get("market_cap"))
    exch = ((meta_d or {}).get("exchange") or "").upper()
    if sym.upper().endswith(".BK"):
        ccy = "THB"
    elif exch in {"NMS", "NYQ", "NGM", "PCX", "ASE", "NGO"}:
        ccy = "USD"
    else:
        ccy = "local"
    add("mkt cap", (_f(mc / 1e9, 2) + f"B {ccy}") if mc else "—",
        "run-1" if supp.get("market_cap") is not None else
        ("backtest obs" if obs_row and obs_row.get("mktcap") else
         "yahoo meta" if (meta_d or {}).get("market_cap") else "—"))
    return rows


def flags_backtest_line(bt: dict | None, worst: str | None) -> str:
    if not bt:
        return ""
    sev = (bt.get("analysis") or {}).get("by_worst_severity") or {}
    bucket = sev.get(worst or "none") or sev.get("none") or {}
    f12 = bucket.get("fwd_12") or {}
    if not f12.get("n"):
        return ""
    return (f"Backtest ({bt.get('generated_at', '')[:10]}): names with "
            f"worst-severity '{worst or 'none'}' showed fwd-12m excess "
            f"{_f(f12.get('excess_mean'), pct=True)} vs benchmark "
            f"(n={f12['n']}, hit {f12.get('hit_rate', 0) * 100:.0f}%). "
            "Flags mean 'read the statements', not 'avoid'.")


def build_draft(sym: str, *, cards, srows, flags, flags_bt, sd, obs_map,
                meta: MetaCache, supp_map, allow_fetch: bool,
                holdings: set, today: str,
                sanity_names: dict | None = None) -> tuple[str, dict]:
    slot = srows.get(sym) or {}
    prim = slot.get("primary") or {}
    supp_row = slot.get("supplement") or {}
    flags_name = ((flags or {}).get("names") or {}).get(sym)
    obs_row = obs_map.get(sym)
    meta_d = meta.get(sym)
    bc = bars_ctx(sym, allow_fetch)
    sector, sector_src = sector_for(sym, srows, meta_d, supp_map)
    industry = industry_for(sym, srows, meta_d)
    inv, inv_src = inverted_sectors(sd)
    # sector-decay is a TH-universe study — its inversion verdict does
    # not transfer to US names that share Yahoo sector labels.
    is_inverted = bool(sym.upper().endswith(".BK")
                       and sector and sector in inv)
    gate, gate_src = gate_status(sym, srows, cards)
    region = "TH" if sym.upper().endswith(".BK") else "non-TH"
    sane = (sanity_names or {}).get(sym) or {}
    sane_flags = sane.get("flags") or []
    sane_worst = sane.get("worst") or "clean"

    # run-1 fallback when no run-2 row at all
    primary_label = "run-2"
    if not prim and supp_row:
        prim = supp_row
        primary_label = "run-1"

    L = []
    L.append("---")
    L.append(f"sym: {sym}")
    L.append(f"date: {today}")
    L.append('verdict: ""')
    L.append("generated_by: scripts/trading/vi/vi-assess.py")
    if sane_flags:
        L.append("sanity_worst: " + sane_worst)
        L.append("sanity_flags: " + json.dumps(
            sorted({f["check"] for f in sane_flags})))
    L.append("---")
    L.append("")
    L.append(f"# VI assessment — {sym}")
    L.append("")
    L.append(f"Draft generated {today} from committed caches/reports. "
             "Blocks 1-4 machine-filled; block 5 is the human call. "
             "Advisory only — nothing here feeds vi-score.py or "
             "vi-paper.py.")
    if sym in holdings:
        L.append(f"**Holding**: yes (vi-paper-ledger position).")
    if is_inverted:
        L.append(f"**Sector triage**: `{sector}` is a historically "
                 f"INVERTED sector ({inv_src}) — the machine score "
                 "anti-predicts there. Extra skepticism warranted; "
                 "weight the forensic block heavier than usual.")
    L.append("")

    # ---- 1. BUSINESS ----
    L.append("## 1. BUSINESS")
    L.append("")
    L.append(f"- Sector: {sector or '—'} ({sector_src})"
             + ("  ⚠ inverted" if is_inverted else ""))
    L.append(f"- Industry: {industry or '—'}")
    L.append(f"- Region guess: {region}")
    desc = meta_d.get("description")
    if desc:
        # one-line: hard-cap (Inc./Corp. names break naive sentence splits)
        desc = " ".join(desc.split())
        if len(desc) > 400:
            desc = desc[:397].rsplit(" ", 1)[0] + "..."
        L.append(f"- Business: {desc}")
        src = "fundamentals meta"
    else:
        L.append("- Business: — (no longBusinessSummary in cache; "
                 "run with network or on a host holding "
                 "data/vi-score/fundamentals)")
        if meta_d.get("fetch_error"):
            L.append(f"  - meta fetch failed: {meta_d['fetch_error']}")
        src = "missing"
    if meta_d.get("name"):
        L.append(f"- Name: {meta_d['name']}")
    L.append("")

    # ---- 2. SCORECARD ----
    L.append("## 2. SCORECARD")
    L.append("")
    if prim:
        src_name, src_date = (slot.get("primary_src")
                              or slot.get("supplement_src")
                              or ("?", "?"))
        L.append(f"Source: `{primary_label}` scorecard "
                 f"(`{src_name}`, {src_date})")
        L.append("")
        L.append("| field | value |")
        L.append("|---|---|")
        L.append(f"| score | {prim.get('score')} |")
        L.append(f"| gate | {gate} ({gate_src}) |")
        L.append(f"| mos_flag | {prim.get('mos_flag', '—')} |")
        L.append(f"| price | {_f(prim.get('price'), 2)} |")
        L.append(f"| intrinsic value | {_f(prim.get('intrinsic_value') or prim.get('iv'), 2)} |")
        L.append(f"| FCF yield | {_f(prim.get('fcf_yield'), pct=True)} |")
        L.append(f"| P/E | {_f(prim.get('trailing_pe'), 1)} |")
        L.append(f"| ROE | {_f(prim.get('roe'), pct=True)} |")
        L.append(f"| ROIC | {_f(prim.get('roic'), pct=True)} |")
        L.append(f"| net debt/EBITDA | {_f(prim.get('net_debt_ebitda'), 1)} |")
        L.append(f"| interest coverage | {_f(prim.get('interest_coverage'), 1)} |")
        L.append(f"| insider % | {_f(prim.get('insider_pct'), pct=True)} |")
        L.append(f"| div yield | {_f(prim.get('dividend_yield'), pct=True)} |")
        L.append(f"| payout | {_f(prim.get('payout_ratio'), pct=True)} |")
        subs = prim.get("subscores")
        if subs is None and prim.get("components"):
            # run-1 stores 0-1 fractions under 'components'
            subs = {k: round(v * 100, 1)
                    for k, v in prim["components"].items()}
        if subs:
            L.append("| subscores | " +
                     " / ".join(f"{k}={_f(v, 1)}" for k, v in subs.items())
                     + " |")
        gaps = prim.get("data_gaps")
        if gaps:
            L.append(f"| data gaps | {', '.join(gaps)} |")
        L.append("")
        other = supp_row if primary_label == "run-2" else {}
        if other and other.get("score") is not None \
                and abs((other.get("score") or 0)
                        - (prim.get("score") or 0)) > 1:
            L.append(f"Note: alternate scorecard run scores this name "
                     f"{other.get('score')} (scorer versions differ — "
                     "treat deltas >5pts as noise, not signal).")
            L.append("")
    else:
        L.append("No scorecard row for this symbol in committed "
                 "reports — blocks 2-4 will be sparse.")
        L.append("")

    # ---- 3. FORENSIC FLAGS ----
    L.append("## 3. FORENSIC FLAGS")
    L.append("")
    if flags_name is None:
        L.append("- Not in the vi-flags universe (TH top-80 turnover) "
                 "or flags report predates this name.")
    elif not flags_name.get("has_data"):
        L.append("- `has_data=false` — fundamentals endpoint returned "
                 "too little to score; treat flags as absent, not "
                 "clean.")
    else:
        fired = [(k, f) for k, f in
                 (flags_name.get("flags") or {}).items()
                 if f.get("flag") and f.get("severity") != "info"]
        infos = flags_name.get("info_signals") or []
        L.append(f"- flag_count={flags_name.get('flag_count')}  "
                 f"worst_severity={flags_name.get('worst_severity')}")
        if fired:
            L.append("- Fired:")
            for k, f in fired:
                L.append(f"  - `{k}` [{f.get('severity')}] — "
                         f"{f.get('detail')}")
        else:
            L.append("- No severity flags fired.")
        if infos:
            L.append(f"- Info signals (not flags): {', '.join(infos)}")
    if sane_flags:
        noninfo = [f for f in sane_flags if f["severity"] != "info"]
        shown, n_infos = noninfo[:4], len(sane_flags) - len(noninfo)
        extra = []
        if len(noninfo) > len(shown):
            extra.append(f"+{len(noninfo) - len(shown)} more")
        if n_infos:
            extra.append(f"+{n_infos} info")
        L.append(f"- score_sanity: worst={sane_worst} — " + "; ".join(
            f"`{f['check']}`[{f['severity']}] {f['detail'][:70]}"
            for f in shown)
            + ("; " + ", ".join(extra) if extra else "")
            + " (scorer-sanity harness; degenerate = do not trust "
              "the score)")
    else:
        L.append("- score_sanity: clean — bounds/plausibility/drift "
                 "checks all pass (or name not in a committed "
                 "scorecard)")
    bt_line = flags_backtest_line(flags_bt,
                                  (flags_name or {}).get("worst_severity"))
    if bt_line:
        L.append(f"- {bt_line}")
    L.append("")

    # ---- 4. CONFIRM / DENY ----
    L.append("## 4. CONFIRM / DENY (auto-metrics)")
    L.append("")
    L.append("| metric | value | source |")
    L.append("|---|---|---|")
    for r in confirm_metrics(sym, srows, flags_name, bc, obs_row,
                             meta_d):
        L.append(f"| {r['label']} | {r['value']} | {r['source']} |")
    L.append("")
    L.append("Human reads: does cheapness (EY/FCF/PB vs own history) "
             "survive the flags? Does the dividend look funded by FCF "
             "or by hope?")
    L.append("")

    # ---- 5. VERDICT ----
    L.append("## 5. VERDICT (human)")
    L.append("")
    L.append("- Decision: `[ ] buy`  `[ ] watch`  `[ ] reject`")
    L.append("- Size / entry plan:")
    L.append("- What would change my mind:")
    L.append("")
    L.append("<!-- fill `verdict:` in the front-matter too — the "
             "aggregator reads it for the verdict-vs-returns "
             "calibration (same method as vi-flags-backtest) -->")
    L.append("")

    index_row = {
        "sym": sym, "file": None, "sector": sector or "—",
        "inverted": is_inverted, "gate": gate,
        "score": prim.get("score"),
        "worst_flag": (flags_name or {}).get("worst_severity"),
        "sanity_worst": sane_worst,
        "holding": sym in holdings,
    }
    return "\n".join(L), index_row


# ------------------------------------------------------------------ cli --

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("symbols", nargs="*", help="tickers (e.g. BBL.BK)")
    ap.add_argument("--symbols", dest="symbols_file", metavar="FILE",
                    help="file with one ticker per line")
    ap.add_argument("--gate", action="store_true",
                    help="all names passing the gate in the latest "
                         "scorecard(s)")
    ap.add_argument("--holdings", action="store_true",
                    help="positions in vi-paper-ledger.json")
    ap.add_argument("--outdir", default=str(OUT_DIR))
    ap.add_argument("--date", default=None,
                    help="YYYY-MM-DD stamp (default: today)")
    ap.add_argument("--no-network", action="store_true",
                    help="disable live Yahoo fetches (bars/meta)")
    args = ap.parse_args()

    today = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    allow_fetch = not args.no_network

    cards = load_scorecards()
    if not cards:
        print("error: no *vi-score*.json scorecard reports found",
              file=sys.stderr)
        return 2
    srows = scorecard_rows(cards)
    flags = load_flags()
    flags_bt = load_flags_backtest()
    sd = load_sector_decay()
    sanity_names = load_sanity()
    obs_map = load_obs()
    holdings = set(load_ledger_positions())

    # ---- symbol selection ----
    want: list[str] = list(args.symbols)
    if args.symbols_file:
        for line in Path(args.symbols_file).read_text().splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                want.append(s)
    if args.gate or args.holdings:
        seen = set(want)
        if args.gate:
            for sym in sorted(srows):
                g, _ = gate_status(sym, srows, cards)
                if g and sym not in seen:
                    want.append(sym)
                    seen.add(sym)
        if args.holdings:
            for sym in holdings:
                if sym not in seen:
                    want.append(sym)
                    seen.add(sym)
    if not want:
        ap.error("nothing selected — pass symbols, --symbols, --gate "
                 "and/or --holdings")

    # sector supplement map (vi-sector-decay's manual fills)
    supp_map: dict = {}
    try:
        vsd = _load("vi_sector_decay",
                    ROOT / "scripts" / "trading" / "vi" / "vi-sector-decay.py")
        supp_map = dict(vsd.SECTOR_SUPPLEMENT)
    except Exception as e:  # noqa: BLE001
        print(f"warn: sector supplement unavailable ({e})",
              file=sys.stderr)

    meta = MetaCache(allow_fetch=allow_fetch)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    index_rows = []
    for sym in want:
        text, irow = build_draft(
            sym, cards=cards, srows=srows, flags=flags,
            flags_bt=flags_bt, sd=sd, obs_map=obs_map, meta=meta,
            supp_map=supp_map, allow_fetch=allow_fetch,
            holdings=holdings, today=today, sanity_names=sanity_names)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", sym)
        fname = outdir / f"{safe}-{today}.md"
        fname.write_text(text)
        irow["file"] = fname.name
        index_rows.append(irow)
        print(f"wrote {fname}")

    # ---- index ----
    inv, inv_src = inverted_sectors(sd)
    L = []
    L.append(f"# VI assessments — {today}")
    L.append("")
    L.append(f"{len(index_rows)} draft(s). Machine-filled blocks 1-4; "
             "block 5 verdict is the human's. Inverted sectors "
             f"({inv_src}): {', '.join(sorted(inv)) or '—'}.")
    L.append("")
    L.append("| file | sym | sector | inverted? | gate | score | "
             "worst flag | holding | note |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in index_rows:
        note = ""
        if r["inverted"] and r["gate"]:
            note = "⚠ inverted-sector gated name — extra skepticism"
        elif r["inverted"]:
            note = "inverted sector"
        if r.get("sanity_worst") in ("error", "degenerate"):
            note = (note + "; " if note else "") + \
                f"⚠ sanity={r['sanity_worst']} — score untrusted"
        elif r.get("sanity_worst") == "warn" and not note:
            note = "sanity warn"
        L.append(f"| {r['file']} | {r['sym']} | {r['sector']} | "
                 f"{'YES' if r['inverted'] else 'no'} | "
                 f"{'YES' if r['gate'] else ('no' if r['gate'] is False else '—')} | "
                 f"{_f(r['score'], 1)} | {r['worst_flag'] or '—'} | "
                 f"{'yes' if r['holding'] else ''} | {note} |")
    L.append("")
    idx = outdir / f"index-{today}.md"
    idx.write_text("\n".join(L))
    print(f"wrote {idx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
