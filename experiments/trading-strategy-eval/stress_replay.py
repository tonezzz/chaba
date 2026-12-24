#!/usr/bin/env python3
"""Stress-puzzle replay suite — frozen crisis episodes as regression tests.

Card: trading-stress-puzzle-replay-suite (OPS-2715). Promotes the
one-off god-survivor-stress-2026-12-18 batch into a reusable suite: a
FROZEN episode catalog (stress-episodes.json) plus a harness that
replays any candidate's position tape through every episode and
reports the per-episode breakdown the scorecard schema now requires
for new variants and the OPS-2712 phase-3 meta-policy oracle bound
must include.

Catalog (``--build-catalog``): six frozen episodes — three global
(2020-02/03 COVID crash, 2022 bear leg, 2015 China deval) and three
SET-specific windows extracted from the set_pit_stocks panel
(2014 coup crisis, 2020 crash, 2024-25 political volatility). Each
entry carries window bounds, expected regime labels (OPS-2712
phase-1 vocabulary: risk-on/risk-off/chop/crisis, monthly), and
benchmark stats computed once from the committed price panels —
the JSON is the artifact of record; windows/labels are hand-declared
spec, stats are generated.

Replay (default): ``--tape name=path`` (repeatable) slices each tape
to every episode window and reports net return, maxDD, turnover,
regime-label flips (whipsaw count; falls back to exposure flips when
the tape carries no regime column), and correlation-to-benchmark
inside the episode. Tape format is deliberately liberal — any CSV
with a ``date`` column plus one of ``eq``/``nav``/``equity``/``wealth``
(or a ``ret``/``ret_pct`` return column), optional ``turnover_bps``/
``turnover``/``to_long``+``to_short``, optional exposure columns
(``invested``/``pos``/``n_hold``/``weight``) and optional regime
columns (``regime``/``regime_label``/``regime_up``). All existing
candidate ledgers (wave1 ``ledger_*.csv``, sector-mom12 daily ledger,
LS-v2 monthly ledger, MAI ledger) parse as-is.

Usage:
    # regenerate the frozen catalog (needs --data with set.csv,
    # spx/us_spx, idx_sse, set100 + set_pit_stocks/ panel)
    python3 stress_replay.py build-catalog --data <lab-data> \
        --out stress-episodes.json

    # replay tapes against the catalog
    python3 stress_replay.py --data <lab-data> \
        --tape mai=docs/reports/trading-strategy-eval/ledger_mai-dual-momentum.csv \
        --tape sector-mom12=docs/reports/trading-strategy-eval/sector-mom12/ledger_sector_basket_daily.csv \
        --out docs/reports/trading-strategy-eval/stress-replay-2026-12-24.json

    # score_wave1.py imports stress_section() to fill the required
    # scorecard ``stress_episodes`` block per strategy.

    # OPS-2712 phase-3 oracle bound: emit the per-episode breakdown
    # artifact for a meta-policy NAV tape and self-check the contract
    python3 stress_replay.py oracle-bound --data <lab-data> \
        --tape oracle=path/to/meta-policy-nav.csv \
        --out meta-policy-oracle-stress-2026-12-25.json

    # validate any artifact's per-episode breakdown against the contract
    python3 stress_replay.py check-oracle-bound \
        --artifact meta-policy-oracle-stress-2026-12-25.json
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_CATALOG = HERE / "stress-episodes.json"
DEFAULT_DATA = Path.home() / "CascadeProjects" / "chaba-data" / \
    "gold-thb-usd-causality" / "data"
PANEL_SUBDIR = "set_pit_stocks"

SCHEMA_VERSION = "stress-episode-catalog/v1"
REPORT_SCHEMA = "stress-episode-replay/v1"
ORACLE_BOUND_SCHEMA = "meta-policy-oracle-stress/v1"
ORACLE_BOUND_REF = ("OPS-2712 phase 3 oracle bound "
                    "(trading-meta-policy-chess-layer)")

# Benchmark id -> (csv filename, price column). spx prefers the longer
# us_spx history (2010->) over spx.csv (2014->); both are S&P 500.
BENCH_FILES = {
    "set": ("set.csv", "close"),
    "set100": ("set100.csv", "close"),
    "spx": ("us_spx.csv", "close"),
    "sse": ("idx_sse.csv", "close"),
    "dxy": ("dxy.csv", "close"),
    "mai": ("mai.csv", "close"),
}

# ---------------------------------------------------------------------------
# Frozen episode definitions — the SPEC half of the catalog. Windows are
# calendar-date bounds snapped to each benchmark's own trading calendar at
# compute time. expected_regime_labels uses the OPS-2712 phase-1 monthly
# vocabulary; a label listed means the regime classifier is expected to emit
# it at least once inside the window.
# ---------------------------------------------------------------------------
EPISODE_SPECS = [
    {
        "id": "covid-2020-crash",
        "title": "COVID-19 global crash (Feb-Apr 2020)",
        "kind": "global",
        "window": {"start": "2020-02-03", "end": "2020-04-30"},
        "benchmarks": ["spx", "set"],
        "primary_benchmark": "spx",
        "expected_regime_labels": ["crisis", "risk-off"],
        "regime_note": "Feb-Mar 2020 = crisis; Apr partial recovery still "
                       "risk-off. Pairs/correlation books must show "
                       "correlation-to-benchmark rising toward 1; gated "
                       "books must not whipsaw on the V-recovery.",
        "panel": False,
    },
    {
        "id": "bear-2022",
        "title": "2022 global bear leg (rate-shock year)",
        "kind": "global",
        "window": {"start": "2022-01-01", "end": "2022-12-30"},
        "benchmarks": ["spx", "set"],
        "primary_benchmark": "spx",
        "expected_regime_labels": ["risk-off", "chop"],
        "regime_note": "Grinding bear, not a crash — chop/risk-off all "
                       "year. SET was resilient (~flat); a SET book that "
                       "draws down here is idiosyncratic, not beta. "
                       "Tests slow-bleed DD control, not crash response.",
        "panel": False,
    },
    {
        "id": "china-deval-2015",
        "title": "2015 China devaluation + global risk-off",
        "kind": "global",
        "window": {"start": "2015-08-03", "end": "2016-02-29"},
        "benchmarks": ["spx", "sse", "set"],
        "primary_benchmark": "spx",
        "expected_regime_labels": ["crisis", "risk-off", "chop"],
        "regime_note": "PBOC deval 2015-08-11 -> Aug-Oct selloff -> Jan-2016 "
                       "SSE circuit-breaker halt. SET slid into 2016-01 "
                       "(-24% on 252d DD). Tests EM-contagion handling and "
                       "halt/suspension staleness in tapes.",
        "panel": False,
    },
    {
        "id": "set-2014-coup",
        "title": "SET 2013-14 political crisis + May-2014 coup",
        "kind": "set",
        "window": {"start": "2013-11-01", "end": "2014-07-31"},
        "benchmarks": ["set"],
        "primary_benchmark": "set",
        "expected_regime_labels": ["chop", "risk-off", "risk-on"],
        "regime_note": "Protest shutdown Nov-2013 -> coup 2014-05-22 -> "
                       "relief rally into Jul-2014. SET's drawdown "
                       "concentrated PRE-coup (trough 2014-01-03, -25.5% "
                       "252d DD); the index rallied through the coup "
                       "itself. Tests whether gates de-risk on political "
                       "stress and re-enter on resolution — and whether "
                       "they whipsaw across the V.",
        "panel": True,
    },
    {
        "id": "set-2020-covid",
        "title": "SET COVID crash (Feb-Jun 2020)",
        "kind": "set",
        "window": {"start": "2020-02-24", "end": "2020-06-30"},
        "benchmarks": ["set"],
        "primary_benchmark": "set",
        "expected_regime_labels": ["crisis", "risk-off"],
        "regime_note": "SET-specific bounds on its own crash: -37.8% 63d "
                       "DD, trough 2020-03-23, recovery into Jun. Deeper "
                       "and slower than SPX — the domestic expression of "
                       "the global episode for SET-only books.",
        "panel": True,
    },
    {
        "id": "set-2024-25-political",
        "title": "SET 2024-25 political volatility (dissolution -> tariff crash)",
        "kind": "set",
        "window": {"start": "2024-08-01", "end": "2025-09-30"},
        "benchmarks": ["set"],
        "primary_benchmark": "set",
        "expected_regime_labels": ["chop", "risk-off", "crisis"],
        "regime_note": "Move-Forward dissolution 2024-08-07 -> slide -> "
                       "Apr-2025 tariff-leg crash (trough 2025-06-23, "
                       "-28.9% 252d DD) -> Jul-Sep recovery; Paetongtarn "
                       "removal 2025-08-29 was absorbed without a break. "
                       "Mixed political + macro drivers — the "
                       "regime classifier must stay coherent across a "
                       "year of chop with one crisis leg.",
        "panel": True,
    },
]


# ---------------------------------------------------------------------------
# Series loading / stats
# ---------------------------------------------------------------------------

def load_bench_series(data_dir: Path, bench_id: str) -> pd.Series:
    fname, col = BENCH_FILES[bench_id]
    df = pd.read_csv(Path(data_dir) / fname, parse_dates=["date"])
    s = df.set_index("date")[col].astype(float).sort_index()
    return s[~s.index.duplicated(keep="last")]


def window_slice(s: pd.Series, start: str, end: str) -> pd.Series:
    """Trading-day rows inside [start, end]; snaps bounds to the series'
    own calendar (first obs >= start, last obs <= end)."""
    return s[(s.index >= pd.Timestamp(start))
             & (s.index <= pd.Timestamp(end))]


def bench_stats(s: pd.Series, start: str, end: str) -> dict:
    """Frozen benchmark stats for one episode window."""
    w = window_slice(s, start, end)
    if len(w) < 2:
        return {"n_obs": int(len(w)), "note": "insufficient coverage"}
    ret = w.iloc[-1] / w.iloc[0] - 1
    eq = w / w.iloc[0]
    dd = eq / eq.cummax() - 1
    rets = w.pct_change().dropna()
    med_dt = w.index.to_series().diff().dt.days.median()
    freq = "daily" if (pd.notna(med_dt) and med_dt <= 4) else "monthly"
    ann = np.sqrt(252) if freq == "daily" else np.sqrt(12)
    return {
        "n_obs": int(len(w)),
        "first_date": str(w.index[0].date()),
        "last_date": str(w.index[-1].date()),
        "ret_pct": round(float(ret) * 100, 2),
        "maxdd_pct": round(float(dd.min()) * 100, 2),
        "maxdd_trough_date": str(dd.idxmin().date()),
        "vol_ann_pct": round(float(rets.std() * ann) * 100, 2)
        if len(rets) > 1 else None,
        "worst_day_pct": round(float(rets.min()) * 100, 2)
        if len(rets) else None,
        "freq": freq,
    }


def panel_stats(data_dir: Path, start: str, end: str) -> dict:
    """set_pit_stocks breadth/stress stats for a SET episode window.

    Equal-weight mean of per-name close/first-close across all panel
    names with >=2 observations in the window; breadth = share of names
    finishing below their window-open mark, measured at window end and
    at the panel EW maxDD date.
    """
    pdir = Path(data_dir) / PANEL_SUBDIR
    if not pdir.is_dir():
        return {"note": f"panel dir missing: {pdir}"}
    st, en = pd.Timestamp(start), pd.Timestamp(end)
    norm = {}
    for f in sorted(pdir.glob("*.csv")):
        try:
            df = pd.read_csv(f, usecols=["date", "close"],
                             parse_dates=["date"])
        except Exception:
            continue
        s = df.set_index("date")["close"].astype(float).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        w = s[(s.index >= st) & (s.index <= en)].dropna()
        if len(w) >= 2 and w.iloc[0] > 0:
            norm[f.stem] = w / w.iloc[0]
    if not norm:
        return {"note": "no panel coverage in window"}
    M = pd.DataFrame(norm).sort_index()
    ew = M.mean(axis=1, skipna=True)
    ew_ret = ew.iloc[-1] / ew.iloc[0] - 1
    ew_dd = ew / ew.cummax() - 1
    trough = ew_dd.idxmin()
    end_rets = M.iloc[-1]
    tr_rets = M.loc[trough] if trough in M.index else M.iloc[
        M.index.get_indexer([trough], method="nearest")[0]]
    name_rets = (M.iloc[-1] - 1)
    # M holds close/first-close ratios (~1.0); "negative" means below the
    # window-open mark, i.e. ratio < 1.
    return {
        "panel": PANEL_SUBDIR,
        "n_names": int(M.shape[1]),
        "first_date": str(M.index[0].date()),
        "last_date": str(M.index[-1].date()),
        "ew_ret_pct": round(float(ew_ret) * 100, 2),
        "ew_maxdd_pct": round(float(ew_dd.min()) * 100, 2),
        "ew_maxdd_trough_date": str(trough.date()),
        "median_name_ret_pct": round(float(name_rets.median()) * 100, 2),
        "breadth_neg_pct_end": round(
            float((end_rets < 1.0).mean()) * 100, 1),
        "breadth_neg_pct_at_ew_trough": round(
            float((tr_rets < 1.0).mean()) * 100, 1),
    }


def build_catalog(data_dir: Path) -> dict:
    cat = {
        "schema_version": SCHEMA_VERSION,
        "catalog_id": "stress-episodes",
        "frozen_at": "2026-12-24",
        "card": "trading-stress-puzzle-replay-suite",
        "program": "trading-strategy-evaluation-program",
        "regime_vocabulary": {
            "source": "OPS-2712 phase 1 — ONE monthly regime label "
                      "series (risk-on/risk-off/chop/crisis) frozen "
                      "before scoring; this catalog only names the "
                      "vocabulary, it does not define the classifier",
            "labels": ["risk-on", "risk-off", "chop", "crisis"],
            "granularity": "monthly",
        },
        "meta_policy_contract": {
            "ref": "OPS-2712 phase 3 oracle bound",
            "rule": "the meta-policy oracle bound MUST include the "
                    "per-episode breakdown: replay the combined sleeve "
                    "NAV tape (with its regime-label column) through "
                    "stress_replay.py and report episodes{} for every "
                    "catalog id — net_ret_pct, maxdd_pct, turnover, "
                    "regime_flips (whipsaw), bench_corr per episode",
            "artifact": "meta-policy-oracle-stress/v1 — emit with "
                        "`stress_replay.py oracle-bound --tape "
                        "<policy>=<nav.csv>`; the breakdown lives at "
                        "policies.<name>.episodes{<catalog-id>: metrics}",
            "enforcement": "`stress_replay.py check-oracle-bound "
                           "--artifact <path>` verifies every catalog id "
                           "is present and that ok episodes carry "
                           "non-null regime_flips — the meta-policy tape "
                           "MUST have a regime-label column",
        },
        "benchmark_files": {k: v[0] for k, v in BENCH_FILES.items()},
        "episodes": [],
    }
    bench_cache = {}
    for spec in EPISODE_SPECS:
        ep = dict(spec)
        stats = {}
        for b in spec["benchmarks"]:
            if b not in bench_cache:
                bench_cache[b] = load_bench_series(data_dir, b)
            stats[b] = bench_stats(bench_cache[b],
                                   spec["window"]["start"],
                                   spec["window"]["end"])
        if spec.get("panel"):
            stats["set_pit_stocks_panel"] = panel_stats(
                data_dir, spec["window"]["start"], spec["window"]["end"])
        ep["benchmark_stats"] = stats
        cat["episodes"].append(ep)
    return cat


# ---------------------------------------------------------------------------
# Position-tape parsing
# ---------------------------------------------------------------------------

EQ_COLS = ["eq", "nav", "equity", "wealth", "port_eq", "portfolio_eq",
           "portfolio_value"]
RET_COLS = ["ret", "daily_ret", "ret_pct", "daily_ret_pct"]
TO_BPS_COLS = ["turnover_bps", "to_bps"]
TO_FRAC_COLS = ["turnover", "turnover_frac", "to"]
TO_PCT_COLS = ["turnover_pct"]
TO_LONG_SHORT = ["to_long", "to_short"]
EXPOSURE_COLS = ["invested", "weight", "exposure", "gross", "n_hold"]
POS_COLS = ["pos", "position", "state"]
REGIME_COLS = ["regime", "regime_label", "regime_state", "regime_class"]
REGIME_BIN_COLS = ["regime_up"]
FLAT_TOKENS = {"", "flat", "FLAT", "0", "nan", "none", "cash", "CASH"}


def _first_col(df: pd.DataFrame, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


def load_tape(path: Path) -> pd.DataFrame:
    """Normalize any candidate position tape to
    date/eq/turnover_frac/exposed/regime columns."""
    df = pd.read_csv(path)
    date_col = _first_col(df, ["date", "Date", "timestamp", "day"])
    if date_col is None:
        raise ValueError(f"{path}: no date column")
    df["date"] = pd.to_datetime(df[date_col])
    df = df.sort_values("date").reset_index(drop=True)

    eq_col = _first_col(df, EQ_COLS)
    if eq_col is not None:
        eq = df[eq_col].astype(float)
    else:
        ret_col = _first_col(df, RET_COLS)
        if ret_col is None:
            raise ValueError(
                f"{path}: no equity column {EQ_COLS} and no return "
                f"column {RET_COLS}")
        r = df[ret_col].astype(float)
        if "pct" in ret_col:
            r = r / 100.0
        eq = (1.0 + r.fillna(0.0)).cumprod()
    out = pd.DataFrame({"date": df["date"], "eq": eq})

    to = None
    to_bps = _first_col(df, TO_BPS_COLS)
    to_frac = _first_col(df, TO_FRAC_COLS)
    to_pct = _first_col(df, TO_PCT_COLS)
    if to_bps is not None:
        to = df[to_bps].astype(float) / 1e4
    elif to_frac is not None:
        to = df[to_frac].astype(float)
    elif to_pct is not None:
        to = df[to_pct].astype(float) / 100.0
    elif all(c in df.columns for c in TO_LONG_SHORT):
        to = df[TO_LONG_SHORT[0]].astype(float) \
            + df[TO_LONG_SHORT[1]].astype(float)
    out["turnover_frac"] = to if to is not None else np.nan

    exposed = None
    for c in EXPOSURE_COLS:
        if c in df.columns:
            exposed = df[c].astype(float).fillna(0.0) > 0
            break
    if exposed is None:
        pos_col = _first_col(df, POS_COLS)
        if pos_col is not None:
            vals = df[pos_col].astype(str).str.strip()
            exposed = ~vals.isin(FLAT_TOKENS)
    out["exposed"] = exposed if exposed is not None else np.nan

    reg = _first_col(df, REGIME_COLS)
    if reg is not None:
        out["regime"] = df[reg].astype(str).str.strip()
    else:
        reg_bin = _first_col(df, REGIME_BIN_COLS)
        if reg_bin is not None:
            out["regime"] = df[reg_bin].map(
                {1: "up", 0: "down", 1.0: "up", 0.0: "down"})
        else:
            out["regime"] = np.nan
    # rows without a markable equity value carry no replay information
    out = out.dropna(subset=["eq"]).reset_index(drop=True)
    return out


# ---------------------------------------------------------------------------
# Replay
# ---------------------------------------------------------------------------

def _infer_freq(idx) -> str:
    """idx may be a DatetimeIndex or a Series/Index of Timestamps."""
    n = len(idx)
    if n < 2:
        return "unknown"
    s = pd.Series(pd.to_datetime(pd.Index(idx))) \
        if not isinstance(idx, pd.Series) else idx
    med = s.diff().dt.days.median()
    return "daily" if (pd.notna(med) and med <= 4) else "monthly"


def episode_metrics(tape: pd.DataFrame, ep: dict,
                    bench: pd.Series | None) -> dict:
    """Replay one tape through one catalog episode.

    Window convention: the last tape row BEFORE window.start is the
    opening mark (so the first in-window day's P&L is captured); the
    path then runs through the last row <= window.end. maxDD is
    measured on wealth relative to that opening mark.
    """
    st, en = pd.Timestamp(ep["window"]["start"]), \
        pd.Timestamp(ep["window"]["end"])
    inside = tape[(tape["date"] >= st) & (tape["date"] <= en)]
    prior = tape[tape["date"] < st]
    res = {
        "episode_id": ep["id"],
        "window": ep["window"],
        "expected_regime_labels": ep["expected_regime_labels"],
    }
    if inside.empty:
        res["status"] = "no-coverage"
        res["note"] = (f"tape has no rows inside "
                       f"{ep['window']['start']}..{ep['window']['end']}")
        return res

    base = prior.iloc[-1] if not prior.empty else inside.iloc[0]
    path = pd.concat([base.to_frame().T, inside],
                     ignore_index=True) if not prior.empty \
        else inside.reset_index(drop=True)
    eq0 = float(path["eq"].iloc[0])
    if not np.isfinite(eq0) or eq0 == 0:
        res["status"] = "bad-equity"
        return res
    wealth = path["eq"].astype(float) / eq0
    dd = wealth / wealth.cummax() - 1
    res.update({
        "status": "ok",
        "effective_window": {
            "start": str(path["date"].iloc[0].date()),
            "end": str(path["date"].iloc[-1].date()),
        },
        "n_obs": int(len(inside)),
        "freq": _infer_freq(inside["date"]),
        "coverage": ("full" if not prior.empty
                     and inside["date"].iloc[-1] >= en
                     else "partial"),
        "net_ret_pct": round(float(wealth.iloc[-1] - 1) * 100, 3),
        "maxdd_pct": round(float(dd.min()) * 100, 3),
        "maxdd_trough_date": str(
            path.loc[dd.idxmin(), "date"].date()),
    })
    to = inside["turnover_frac"].astype(float)
    if to.notna().any():
        res["turnover_frac"] = round(float(to.sum()), 4)
        res["turnover_pct"] = round(float(to.sum()) * 100, 2)
        res["turnover_note"] = "sum of per-period turnover fractions"
    else:
        res["turnover_frac"] = None
        res["turnover_pct"] = None

    reg = inside["regime"]
    reg_valid = reg.notna() & (reg.astype(str).str.len() > 0)
    if reg_valid.any():
        seq = reg[reg_valid].astype(str).tolist()
        res["regime_flips"] = int(sum(1 for a, b in zip(seq, seq[1:])
                                      if a != b))
        res["regime_label_source"] = "tape"
    else:
        res["regime_flips"] = None
        res["regime_label_source"] = "none"
    exp = inside["exposed"]
    if exp.notna().any():
        seq_e = exp.fillna(False).astype(bool).tolist()
        res["exposure_flips"] = int(sum(1 for a, b in zip(seq_e, seq_e[1:])
                                        if a != b))
    else:
        res["exposure_flips"] = None

    # correlation-to-benchmark inside the episode
    if bench is not None and len(bench) >= 2:
        bw = window_slice(bench, ep["window"]["start"],
                          ep["window"]["end"])
        if len(bw) >= 2:
            b_ret = bw.pct_change().dropna()
            t_ret = tape.set_index("date")["eq"].astype(float) \
                .pct_change()
            t_ret.index = pd.to_datetime(t_ret.index)
            joined = pd.concat([t_ret.rename("t"),
                                b_ret.rename("b")], axis=1,
                               join="inner").dropna()
            joined = joined[(joined.index > st) & (joined.index <= en)]
            if len(joined) >= 3 and joined["t"].std() > 0 \
                    and joined["b"].std() > 0:
                res["bench_corr"] = {
                    "benchmark": ep["primary_benchmark"],
                    "pearson": round(float(joined["t"].corr(joined["b"])),
                                     3),
                    "n": int(len(joined)),
                    "freq": _infer_freq(joined.index),
                }
            else:
                res["bench_corr"] = {
                    "benchmark": ep["primary_benchmark"],
                    "pearson": None,
                    "n": int(len(joined)),
                    "note": ("zero variance: tape flat or benchmark "
                             "constant inside window"),
                }
    if "bench_corr" not in res:
        res["bench_corr"] = {"benchmark": ep["primary_benchmark"],
                             "pearson": None, "n": 0,
                             "note": "benchmark series unavailable"}
    bs = (ep.get("benchmark_stats") or {}).get(
        ep["primary_benchmark"]) or {}
    res["benchmark"] = {
        "id": ep["primary_benchmark"],
        "ret_pct": bs.get("ret_pct"),
        "maxdd_pct": bs.get("maxdd_pct"),
    }
    return res


def replay_tape(tape: pd.DataFrame, catalog: dict,
                bench_cache: dict) -> dict:
    """All episodes for one tape -> {episode_id: metrics}."""
    out = {}
    for ep in catalog["episodes"]:
        pb = ep["primary_benchmark"]
        if pb not in bench_cache:
            bench_cache[pb] = load_bench_series(
                Path(catalog.get("_data_dir", DEFAULT_DATA)), pb)
        out[ep["id"]] = episode_metrics(tape, ep, bench_cache[pb])
    return out


def stress_sections(tape_map: dict, catalog_path=DEFAULT_CATALOG,
                    data_dir=DEFAULT_DATA) -> dict:
    """Batch form of stress_section: {strategy_id: tape_path} ->
    {strategy_id: stress_episodes block}. Shares one benchmark cache
    across strategies. Missing tapes get an explicit no-tape stub so the
    scorecard section is always present."""
    catalog_path = Path(catalog_path)
    if not catalog_path.exists():
        return {sid: {"catalog": SCHEMA_VERSION, "status":
                      "catalog-missing", "episodes": {}}
                for sid in tape_map}
    catalog = json.loads(catalog_path.read_text())
    catalog["_data_dir"] = str(data_dir)
    bench_cache = {}
    out = {}
    for sid, tape_path in tape_map.items():
        if not tape_path:
            out[sid] = {"catalog": f"{catalog['schema_version']} "
                                  f"({catalog['catalog_id']})",
                        "catalog_frozen_at": catalog.get("frozen_at"),
                        "status": "no-tape", "tape": None,
                        "episodes": {}}
            continue
        try:
            tape = load_tape(Path(tape_path))
        except Exception as e:
            out[sid] = {"catalog": f"{catalog['schema_version']} "
                                  f"({catalog['catalog_id']})",
                        "catalog_frozen_at": catalog.get("frozen_at"),
                        "status": "tape-error", "tape": str(tape_path),
                        "note": str(e), "episodes": {}}
            continue
        out[sid] = {
            "catalog": f"{catalog['schema_version']} "
                       f"({catalog['catalog_id']})",
            "catalog_frozen_at": catalog.get("frozen_at"),
            "tape": str(tape_path),
            "generated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds"),
            "status": "ok",
            "episodes": replay_tape(tape, catalog, bench_cache),
        }
    return out


def stress_section(tape_path, catalog_path=DEFAULT_CATALOG,
                   data_dir=DEFAULT_DATA) -> dict:
    """Scorecard-facing block: replay one tape, return the
    ``stress_episodes`` object embedded per strategy."""
    return stress_sections({"strategy": str(tape_path)},
                           catalog_path, data_dir)["strategy"]


# ---------------------------------------------------------------------------
# OPS-2712 phase-3 oracle-bound contract — per-episode breakdown is
# REQUIRED, not optional. ``oracle-bound`` emits the canonical artifact
# (meta-policy-oracle-stress/v1); ``check-oracle-bound`` validates any
# artifact's breakdown against the catalog so the phase-3 implementer
# cannot ship an oracle bound that silently drops episodes or a tape
# without a regime-label column (whipsaw would be uncountable).
# ---------------------------------------------------------------------------

def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and np.isfinite(v)


def _norm_episode_map(obj):
    """{ep_id: metrics} or [{episode_id|id: ..., ...}] -> {ep_id: entry}."""
    if isinstance(obj, dict):
        return obj
    if isinstance(obj, list):
        out = {}
        for e in obj:
            if isinstance(e, dict):
                k = e.get("episode_id") or e.get("id")
                if k is not None:
                    out[str(k)] = e
        return out or None
    return None


def find_episode_maps(obj, catalog_ids, path="$"):
    """Recursively locate dicts keyed by catalog episode ids whose
    values look like replay metrics (carry status/net_ret_pct/maxdd_pct).
    Returns [(json_path, episode_map)]."""
    found = []
    if isinstance(obj, dict):
        vals = list(obj.values())
        if (set(obj.keys()) & catalog_ids
                and vals and all(isinstance(v, dict) for v in vals)
                and any("status" in v or "net_ret_pct" in v
                        or "maxdd_pct" in v for v in vals)):
            m = _norm_episode_map(obj)
            if m:
                found.append((path, m))
        for k, v in obj.items():
            found.extend(find_episode_maps(v, catalog_ids,
                                           f"{path}.{k}"))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found.extend(find_episode_maps(v, catalog_ids,
                                           f"{path}[{i}]"))
    return found


def check_episode_map(ep_map: dict, catalog: dict):
    """Contract check for ONE per-episode breakdown.

    Violations (fail): a catalog episode id missing entirely; an ok
    episode lacking numeric net_ret_pct/maxdd_pct; regime_flips null on
    an ok episode (the meta-policy tape MUST carry a regime-label
    column so classifier whipsaw is countable); unexpected status.
    Warnings (pass): no-coverage/partial episodes, null turnover or
    bench_corr pearson (honest nulls, not missing keys).
    """
    violations, warnings = [], []
    for ep in catalog["episodes"]:
        cid = ep["id"]
        entry = ep_map.get(cid)
        if entry is None:
            violations.append(
                f"missing per-episode breakdown for '{cid}'")
            continue
        if not isinstance(entry, dict):
            violations.append(f"'{cid}': episode entry is not an object")
            continue
        status = entry.get("status")
        if status == "ok":
            for k in ("net_ret_pct", "maxdd_pct"):
                if not _is_num(entry.get(k)):
                    violations.append(
                        f"'{cid}': missing/non-numeric {k}")
            if entry.get("regime_flips") is None:
                violations.append(
                    f"'{cid}': regime_flips is null — the meta-policy "
                    "tape must carry a regime-label column so "
                    "classifier whipsaw is countable")
            if "turnover_pct" not in entry:
                violations.append(f"'{cid}': missing turnover_pct key")
            elif entry.get("turnover_pct") is None:
                warnings.append(
                    f"'{cid}': turnover unavailable (tape has no "
                    "turnover column)")
            bc = entry.get("bench_corr")
            if not isinstance(bc, dict):
                violations.append(f"'{cid}': missing bench_corr object")
            elif bc.get("pearson") is None:
                warnings.append(
                    f"'{cid}': bench_corr pearson null "
                    f"({bc.get('note', 'no note')})")
        elif status == "no-coverage":
            warnings.append(
                f"'{cid}': no-coverage — tape does not span the "
                "episode window")
        elif status == "partial":
            warnings.append(f"'{cid}': partial coverage")
        else:
            violations.append(
                f"'{cid}': unexpected status {status!r}")
    return violations, warnings


def check_oracle_bound_artifact(artifact: dict, catalog: dict) -> dict:
    """Validate an artifact's per-episode breakdown(ies) against the
    OPS-2712 phase-3 contract. Locates every episode-id-keyed map in
    the artifact (policies.<name>.episodes, top-level episodes,
    stress_episodes.episodes, tapes.<name>.episodes, ...) and checks
    each. ok = at least one map found AND zero violations."""
    cat_ids = {e["id"] for e in catalog["episodes"]}
    maps = find_episode_maps(artifact, cat_ids)
    results, violations, warnings = [], [], []
    for path, ep_map in maps:
        v, w = check_episode_map(ep_map, catalog)
        results.append({"path": path, "episodes": len(ep_map),
                        "violations": v, "warnings": w})
        violations += [f"{path}: {x}" for x in v]
        warnings += [f"{path}: {x}" for x in w]
    if not maps:
        violations.append(
            "no per-episode breakdown found — expected a dict keyed "
            "by catalog episode ids (e.g. policies.<name>.episodes)")
    return {"ok": not violations,
            "contract_ref": ORACLE_BOUND_REF,
            "catalog_episodes": sorted(cat_ids),
            "maps_checked": len(maps),
            "maps": results,
            "violations": violations,
            "warnings": warnings}


def oracle_bound_report(tapes: dict, catalog: dict,
                        data_dir) -> dict:
    """Emit the canonical OPS-2712 phase-3 artifact: per-policy
    per-episode breakdown + embedded contract_check."""
    catalog = dict(catalog)
    catalog["_data_dir"] = str(data_dir)
    bench_cache = {}
    policies = {}
    for name, path in tapes.items():
        try:
            tape = load_tape(Path(path))
        except Exception as e:
            policies[name] = {"tape": str(path), "status": "tape-error",
                              "note": str(e), "episodes": {}}
            continue
        policies[name] = {
            "tape": str(path),
            "n_rows": int(len(tape)),
            "span": [str(tape["date"].iloc[0].date()),
                     str(tape["date"].iloc[-1].date())],
            "episodes": replay_tape(tape, catalog, bench_cache),
        }
    artifact = {
        "schema_version": ORACLE_BOUND_SCHEMA,
        "contract_ref": ORACLE_BOUND_REF,
        "catalog": f"{catalog['schema_version']} "
                   f"({catalog['catalog_id']})",
        "catalog_frozen_at": catalog.get("frozen_at"),
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "method": {
            "breakdown": "per-episode metrics identical to the "
                         "stress-episode-replay/v1 harness: net_ret_pct, "
                         "maxdd_pct, turnover_pct, regime_flips "
                         "(whipsaw — requires a regime-label column on "
                         "the tape), bench_corr vs primary benchmark",
            "contract": "every catalog episode id must appear under "
                        "policies.<name>.episodes; check-oracle-bound "
                        "enforces it",
        },
        "policies": policies,
    }
    artifact["contract_check"] = check_oracle_bound_artifact(
        {"policies": {n: {"episodes": p.get("episodes", {})}
                      for n, p in policies.items()}}, catalog)
    return artifact


def _oracle_bound_md(artifact: dict, md_path: Path):
    lines = [
        f"# Meta-policy oracle-bound stress breakdown — "
        f"{artifact['generated_at'][:10]}",
        "",
        f"Schema `{artifact['schema_version']}`, contract "
        f"`{artifact['contract_ref']}`. Catalog "
        f"`{artifact['catalog']}` (frozen "
        f"{artifact.get('catalog_frozen_at')}).",
        "",
        f"Contract check: **{'PASS' if artifact['contract_check']['ok'] else 'FAIL'}**"
        f" — {len(artifact['contract_check']['violations'])} "
        f"violation(s), {len(artifact['contract_check']['warnings'])} "
        "warning(s).",
        "",
    ]
    for v in artifact["contract_check"]["violations"]:
        lines.append(f"- VIOLATION: {v}")
    for w in artifact["contract_check"]["warnings"][:20]:
        lines.append(f"- warning: {w}")
    lines.append("")
    for name, p in artifact["policies"].items():
        lines += [f"## {name}", "",
                  "| episode | status | net% | maxDD% | turnover% | "
                  "regime flips | bench corr |",
                  "|---|---|---|---|---|---|---|"]
        for eid, m in (p.get("episodes") or {}).items():
            bc = m.get("bench_corr") or {}
            lines.append(
                f"| {eid} | {m.get('status')} | {m.get('net_ret_pct')} "
                f"| {m.get('maxdd_pct')} | {m.get('turnover_pct')} | "
                f"{m.get('regime_flips')} | {bc.get('pearson')} "
                f"(n={bc.get('n')}) |")
        lines.append("")
    md_path.write_text("\n".join(lines))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _write_md(report: dict, md_path: Path):
    lines = [
        f"# Stress-episode replay — {report['generated_at'][:10]}",
        "",
        f"Catalog: `{report['catalog']}` (frozen "
        f"{report.get('catalog_frozen_at')}). Card "
        "trading-stress-puzzle-replay-suite.",
        "",
        "Per tape x episode: net return, maxDD, turnover, regime-label "
        "flips (whipsaw; `exposure_flips` is the fallback when the tape "
        "carries no regime column), and Pearson correlation of tape "
        "returns to the episode's primary benchmark inside the window.",
        "",
    ]
    for tname, tres in report["tapes"].items():
        lines += [f"## {tname}", "",
                  "| episode | status | net% | maxDD% | turnover% | "
                  "regime flips | exposure flips | bench corr |",
                  "|---|---|---|---|---|---|---|---|"]
        for eid, m in (tres.get("episodes") or {}).items():
            bc = m.get("bench_corr") or {}
            lines.append(
                f"| {eid} | {m.get('status')} | "
                f"{m.get('net_ret_pct')} | {m.get('maxdd_pct')} | "
                f"{m.get('turnover_pct')} | {m.get('regime_flips')} | "
                f"{m.get('exposure_flips')} | "
                f"{bc.get('pearson')} (n={bc.get('n')}) |")
        lines.append("")
    md_path.write_text("\n".join(lines))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    bc = sub.add_parser("build-catalog",
                        help="compute benchmark/panel stats and write "
                             "the frozen episode catalog JSON")
    bc.add_argument("--data", default=str(DEFAULT_DATA))
    bc.add_argument("--out", default=str(DEFAULT_CATALOG))
    rp = sub.add_parser("replay", help="replay position tapes")
    rp.add_argument("--data", default=str(DEFAULT_DATA))
    rp.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    rp.add_argument("--tape", action="append", default=[],
                    metavar="NAME=PATH",
                    help="position tape CSV (repeatable)")
    rp.add_argument("--tape-map", default=None,
                    help="JSON file {name: path} of tapes")
    rp.add_argument("--out", required=True)
    rp.add_argument("--md", action="store_true",
                    help="also write stress-replay.md next to --out")
    ob = sub.add_parser(
        "oracle-bound",
        help="emit the OPS-2712 phase-3 per-episode breakdown artifact "
             "(meta-policy-oracle-stress/v1) for meta-policy tape(s) "
             "and self-check the contract")
    ob.add_argument("--data", default=str(DEFAULT_DATA))
    ob.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    ob.add_argument("--tape", action="append", default=[],
                    metavar="NAME=PATH",
                    help="meta-policy NAV tape CSV (repeatable; "
                         "NAME is the policy/sleeve label)")
    ob.add_argument("--tape-map", default=None,
                    help="JSON file {name: path} of tapes")
    ob.add_argument("--out", required=True)
    ob.add_argument("--md", action="store_true",
                    help="also write a markdown summary next to --out")
    ck = sub.add_parser(
        "check-oracle-bound",
        help="validate an artifact's per-episode breakdown against the "
             "OPS-2712 phase-3 contract (exit 1 on violations)")
    ck.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    ck.add_argument("--artifact", required=True,
                    help="JSON artifact to check")
    a = ap.parse_args()

    if a.cmd == "build-catalog":
        cat = build_catalog(Path(a.data).expanduser())
        out = Path(a.out)
        out.write_text(json.dumps(cat, indent=2) + "\n")
        print(json.dumps({"ok": True, "out": str(out),
                          "episodes": [e["id"] for e in cat["episodes"]]},
                         indent=2))
        return 0

    if a.cmd == "check-oracle-bound":
        catalog = json.loads(Path(a.catalog).read_text())
        artifact = json.loads(Path(a.artifact).read_text())
        verdict = check_oracle_bound_artifact(artifact, catalog)
        verdict["artifact"] = str(a.artifact)
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["ok"] else 1

    if a.cmd not in ("replay", "oracle-bound"):
        ap.print_help()
        return 2

    catalog = json.loads(Path(a.catalog).read_text())
    data_dir = Path(a.data).expanduser()
    tapes = {}
    for spec in a.tape:
        name, _, p = spec.partition("=")
        tapes[name.strip()] = Path(p.strip())
    if a.tape_map:
        tapes.update({k: Path(v) for k, v in
                      json.loads(Path(a.tape_map).read_text()).items()})
    if not tapes:
        print("no --tape given", file=sys.stderr)
        return 2

    if a.cmd == "oracle-bound":
        artifact = oracle_bound_report(tapes, catalog, data_dir)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(artifact, indent=2) + "\n")
        if a.md:
            _oracle_bound_md(artifact, out.with_suffix(".md"))
        chk = artifact["contract_check"]
        print(json.dumps({"ok": chk["ok"], "out": str(out),
                          "policies": list(artifact["policies"]),
                          "violations": chk["violations"],
                          "warnings": len(chk["warnings"])},
                         indent=2))
        return 0 if chk["ok"] else 1

    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "catalog": f"{catalog['schema_version']} "
                   f"({catalog['catalog_id']})",
        "catalog_frozen_at": catalog.get("frozen_at"),
        "data_dir": str(data_dir),
        "method": {
            "window": "last tape row before window.start is the opening "
                      "mark; path runs to last row <= window.end; "
                      "net_ret_pct and maxdd_pct are on wealth relative "
                      "to that mark",
            "turnover": "sum of per-period turnover fractions inside "
                        "the window (turnover_bps/1e4, turnover, or "
                        "to_long+to_short)",
            "regime_flips": "count of regime-label transitions between "
                            "consecutive in-window rows; null when the "
                            "tape carries no regime column "
                            "(exposure_flips is the position-state "
                            "fallback)",
            "bench_corr": "Pearson corr of tape close-to-close returns "
                          "vs the episode primary benchmark returns, "
                          "inner-joined on dates inside the window",
        },
        "tapes": {},
    }
    bench_cache = {}
    for name, path in tapes.items():
        try:
            tape = load_tape(path)
        except Exception as e:
            report["tapes"][name] = {"status": "error",
                                     "note": str(e), "path": str(path)}
            continue
        catalog["_data_dir"] = str(data_dir)
        report["tapes"][name] = {
            "path": str(path),
            "n_rows": int(len(tape)),
            "span": [str(tape["date"].iloc[0].date()),
                     str(tape["date"].iloc[-1].date())],
            "episodes": replay_tape(tape, catalog, bench_cache),
        }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    if a.md:
        _write_md(report, out.with_suffix(".md"))
    print(json.dumps({"ok": True, "out": str(out),
                      "tapes": {k: (v.get("status") or "ok")
                                for k, v in report["tapes"].items()}},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
