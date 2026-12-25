#!/usr/bin/env python3
"""meta_policy_forward.py — PHASE 4 forward shadow books for the
meta-policy chess layer (card trading-meta-policy-chess-layer,
PHASE 4: "paper promotion: winner gets forward ledger, same TRL
gates").

Why this exists: the 2026-12-26 in-sample sim found NO registered
switching rule beating the always-sector-mom12 incumbent on Sharpe,
so there is no single winner to promote. The program ledger
(docs/reports/edge-exhaust/program-ledger-2026-12-18.md) is explicit
that in-sample results cannot promote anyway — forward-OOS calendar
time is the binding constraint and the arbiter. This runner therefore
shadows ALL monthly-grid candidates mark-only in parallel: every
month of calendar time accrues forward evidence for every rule, and
the first rule to separate forward gets the TRL promotion path.

Mark-only: no orders, no promotion, no registry status change. The
shadow books are observation ledgers, exactly like the vi-paper
shadow variants.

Coverage (monthly decision grid — matches the in-sample sim's
grid for these rules):
  always-sector-mom12, always-gold-thb-bh, ew3-sector-gold-cash,
  meta-regime-gate-flat, meta-regime-gate-gold, meta-dual-momentum.

NOT shadowed HERE (need DAILY sleeve marks — this runner's inputs
are monthly): meta-vol-target, meta-dd-breaker,
meta-cadence-dual-mom. They ARE shadowed by the sibling daily
pipeline built 2026-12-26 (OPS-3430 scope 2):
meta_policy_daily_marks.py emits per-arm daily nav marks
(sleeve-tapes common basis, extended by new data) and
meta_policy_forward_daily.py accrues the three daily-grid shadow
books into this same --out dir (shadow-<rule>.nav.csv), so
meta_policy_promotion.py picks them up unchanged.

Inputs (tony-dell job host layout; all paths overridable):
  --set-eval-dir  ~/set-eval/paper — forward ledgers written by
                  live/set_sector_paper.py (job set-sector-paper,
                  monthly 2nd-of-month 07:40)
  --data-dir      lab data dir with set.csv, xau_usd_spliced.csv,
                  xau_usd.csv, usd_thb_extended.csv, usd_thb.csv
                  (gold marks + regime features; default
                  experiments/gold-thb-usd-causality/data)

Rule semantics mirror meta_policy_sim.py exactly (same thresholds,
same 5bp sleeve-switch fee); costs are FLAT 15bp/side on |dw| for
equity+gold arms — the in-sample cost-v2 per-name panel is not
reproducible forward, flat-15bp is the registry convention and is
applied identically to every book so relative comparisons hold.

Ledger timing (set_sector_paper.py run()): row dated d (month-end
close) decides the book that earns over (d, next-month-end] and
stores eq AFTER that month's return under earn_month=next month-end.
So the monthly return keyed at month-end M is the return earned by
the book decided at the PREVIOUS month-end — this runner credits the
persisted book with the return keyed at each new decision date, then
decides the next book. Identical alignment to the in-sample sim
(decide at month-end close, earn from next trading day).

State: --state JSON persists each book's {nav, book, started} plus
last_decision between monthly runs; first run seeds flat.

Outputs (--out, default
docs/reports/trading-strategy-eval/meta-policy/forward/):
  shadow-<rule>.nav.csv   date,nav,invested,cost_bps,book,regime
  state.json              running book/nav per rule (also --state)
  summary.json            latest cross-book stats

Usage (on tony-dell, after set-sector-paper has run):
    cd ~/CascadeProjects/chaba && \
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/meta_policy_forward.py
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_SET_EVAL = Path.home() / "set-eval" / "paper"
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "meta-policy" / "forward")
DEFAULT_STATE = DEFAULT_OUT / "state.json"

SLEEVE_SWITCH_BPS = 5.0
FLAT_SIDE_BPS = 15.0
DUAL_MOM_LOOKBACK = 12

# shadow books (monthly decision grid — same rules as the in-sample
# sim minus the daily-granularity ones listed in DEFERRED_RULES)
SHADOW_RULES = [
    "always-sector-mom12", "always-gold-thb-bh", "ew3-sector-gold-cash",
    "meta-regime-gate-flat", "meta-regime-gate-gold",
    "meta-dual-momentum",
]
# daily-grid rules — NOT covered by this monthly runner; shadowed by
# meta_policy_forward_daily.py + meta_policy_daily_marks.py into the
# same forward dir (see module docstring). Kept here so summary.json
# records where each rule's forward evidence lives.
DEFERRED_RULES = {
    "meta-vol-target": "daily-grid — shadowed by "
                        "meta_policy_forward_daily.py (marks from "
                        "meta_policy_daily_marks.py)",
    "meta-dd-breaker": "daily-grid — shadowed by "
                        "meta_policy_forward_daily.py (marks from "
                        "meta_policy_daily_marks.py)",
    "meta-cadence-dual-mom": "daily-grid — shadowed by "
                             "meta_policy_forward_daily.py (marks "
                             "from meta_policy_daily_marks.py; "
                             "mai-proxy-ew arm unavailable forward)",
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_ledger(set_eval: Path, *patterns: str) -> Path | None:
    for pat in patterns:
        hits = sorted(set_eval.glob(pat))
        if hits:
            return hits[-1]
    return None


def load_sector_ledger(set_eval: Path, tag: str) -> pd.DataFrame | None:
    p = find_ledger(
        set_eval,
        f"ledger_sector_sector-mom12{tag}_mom12_regime6m*.csv")
    if p is None:
        return None
    df = pd.read_csv(p, parse_dates=["date", "earn_month"])
    df = df.sort_values("date").drop_duplicates("date", keep="last")
    return df.set_index("date")


def gold_thb_nav(data: Path) -> pd.Series:
    """Daily gold-thb-bh nav — same construction as
    sleeve_tapes.sleeve_gold_thb_bh (spliced XAU x USDTHB)."""
    sp = pd.read_csv(data / "xau_usd_spliced.csv",
                     parse_dates=["date"]).set_index("date")["close"]
    fut = pd.read_csv(data / "xau_usd.csv",
                      parse_dates=["date"]).set_index("date")["close"]
    ov = pd.concat([sp, fut], axis=1, keys=["sp", "fu"]).dropna()
    ov = ov[ov.index > ov.index.max() - pd.Timedelta(days=120)]
    ratio = float((ov["fu"] / ov["sp"]).median()) if len(ov) else 1.0
    tail = fut[fut.index > sp.index.max()] * ratio
    xau = pd.concat([sp, tail]).sort_index()
    xau = xau[~xau.index.duplicated(keep="last")]
    thb_ext = pd.read_csv(data / "usd_thb_extended.csv",
                          parse_dates=["date"]).set_index("date")["close"]
    thb_cur = pd.read_csv(data / "usd_thb.csv",
                          parse_dates=["date"]).set_index("date")["close"]
    thb = pd.concat(
        [thb_ext, thb_cur[thb_cur.index > thb_ext.index.max()]])
    thb = thb[~thb.index.duplicated(keep="last")].sort_index()
    gold = (xau * thb.reindex(xau.index).ffill()).dropna().sort_index()
    return gold / gold.iloc[0]


def regime_labels(data: Path) -> pd.Series:
    """Frozen regime map through the latest month-end (regime_map.py
    build() — same features/rules as the in-sample classifier)."""
    st = _load("regime_map", HERE / "regime_map.py")
    feat, _daily = st.build(data)
    return feat["regime"]


def book_of(arm, w=1.0):
    return {} if arm == "cash" else {arm: w}


def switch_cost(old: dict, new: dict) -> float:
    cost = 0.0
    for a in set(old) | set(new):
        dw = new.get(a, 0.0) - old.get(a, 0.0)
        if dw:
            cost += abs(dw) * FLAT_SIDE_BPS / 1e4
    if old != new:
        cost += SLEEVE_SWITCH_BPS / 1e4
    return cost


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--set-eval-dir", default=str(DEFAULT_SET_EVAL))
    ap.add_argument("--data-dir", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--state", default=str(DEFAULT_STATE))
    a = ap.parse_args()

    set_eval, data, out = (Path(a.set_eval_dir), Path(a.data_dir),
                           Path(a.out))
    state_path = Path(a.state)
    out.mkdir(parents=True, exist_ok=True)

    oos = load_sector_ledger(set_eval, "-oos")
    if oos is None or oos.empty:
        (out / "summary.json").write_text(json.dumps(
            {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(
                timespec="seconds"),
             "forward_rows": 0,
             "note": "no forward rows yet — oos ledger empty; shadow "
                     "books arm after the first month-end decision "
                     "(2026-12-31 close, earns January)",
             "deferred_rules": DEFERRED_RULES}, indent=1) + "\n")
        print("no forward rows yet — oos ledger empty")
        return
    full = load_sector_ledger(set_eval, "")
    if full is None:
        full = oos

    dec = oos.index.sort_values()          # decision dates (month-ends)

    # Monthly returns keyed by the month-end they are realized AT:
    # eq.pct_change() at row i = return over (d_i, d_{i+1}] stored under
    # earn_month=d_{i+1}; rekey onto earn_month so ret[M] = the return
    # earned during the month ending at M by the book decided at M-1.
    def monthly_returns(df: pd.DataFrame) -> pd.Series:
        eq = df["eq"].astype(float)
        r = eq.pct_change()
        s = pd.Series(r.values, index=pd.DatetimeIndex(df["earn_month"]))
        return s[~s.index.duplicated(keep="last")].sort_index()

    sec_ret = monthly_returns(oos)

    # gold daily nav -> month-end marks on the decision calendar
    gold_nav = gold_thb_nav(data)
    gold_m = gold_nav.reindex(
        pd.DatetimeIndex(sorted(set(dec) | set(oos["earn_month"])))) \
        .ffill()
    gold_ret = gold_m.pct_change()

    # dual-momentum signals at each decision date (trailing-12 rows):
    # sector from the FULL-history ledger (all past data is knowable),
    # gold from the daily nav resampled on the same decision grid.
    full_eq = full["eq"].astype(float)  # index already = decision date
    sig_sec = full_eq.pct_change(DUAL_MOM_LOOKBACK)
    gold_dec = gold_nav.reindex(dec, method="ffill")
    sig_gold = gold_dec.pct_change(DUAL_MOM_LOOKBACK)

    reg = regime_labels(data)
    # tolerant lookup: exact month-end match preferred, else the most
    # recent labeled month-end (the two calendars can differ by a day)
    reg_on_dec = reg.reindex(dec).fillna(
        reg.reindex(dec, method="ffill"))

    state = {"rules": {}, "last_decision": None}
    if state_path.exists():
        state = json.loads(state_path.read_text())
    rules_state = state.setdefault("rules", {})
    nav_rows = {n: [] for n in SHADOW_RULES}

    for d, lab in zip(dec, reg_on_dec):
        if state.get("last_decision") and d <= pd.Timestamp(
                state["last_decision"]):
            continue
        lab = str(lab) if pd.notna(lab) else "unknown"
        # returns realized over the month ending at d — earned by the
        # book decided at the previous month-end (persisted state)
        sr = sec_ret.get(d, np.nan)
        gr = gold_ret.get(d, np.nan)
        sr = float(sr) if np.isfinite(sr) else 0.0
        gr = float(gr) if np.isfinite(gr) else 0.0
        s_sec = sig_sec.get(d, np.nan)
        s_gold = sig_gold.get(d, np.nan)

        for name in SHADOW_RULES:
            st = rules_state.setdefault(name, {
                "nav": 1.0, "book": {}, "started": str(d.date())})
            book = {k: float(v) for k, v in st["book"].items()}
            nav = float(st["nav"])
            port = sum(w * (sr if arm == "sector-mom12" else gr)
                       for arm, w in book.items())
            nav *= 1.0 + port
            # decide the next book at d close — earns from next month
            if name == "always-sector-mom12":
                new_book = book_of("sector-mom12")
            elif name == "always-gold-thb-bh":
                new_book = book_of("gold-thb-bh")
            elif name == "ew3-sector-gold-cash":
                new_book = {"sector-mom12": 1 / 3, "gold-thb-bh": 1 / 3}
            elif name == "meta-regime-gate-flat":
                new_book = (book_of("sector-mom12")
                            if lab == "risk-on" else {})
            elif name == "meta-regime-gate-gold":
                if lab == "risk-on":
                    new_book = book_of("sector-mom12")
                elif lab in ("chop", "risk-off"):
                    new_book = book_of("gold-thb-bh")
                else:
                    new_book = {}
            elif name == "meta-dual-momentum":
                best, best_r = "cash", 0.0
                for arm, s in (("sector-mom12", s_sec),
                               ("gold-thb-bh", s_gold)):
                    if np.isfinite(s) and s > best_r:
                        best, best_r = arm, float(s)
                new_book = book_of(best)
            c = switch_cost(book, new_book)
            nav *= 1.0 - c
            book = {k: v for k, v in new_book.items() if abs(v) > 1e-12}
            st["nav"], st["book"] = nav, book
            nav_rows[name].append({
                "date": str(d.date()), "nav": round(nav, 8),
                "invested": round(sum(abs(v) for v in book.values()), 6),
                "cost_bps": round(c * 1e4, 2),
                "book": ";".join(f"{k}:{v:.4f}"
                                 for k, v in sorted(book.items()))
                or "cash",
                "regime": lab})
        state["last_decision"] = str(d.date())

    for name in SHADOW_RULES:
        df = pd.DataFrame(nav_rows[name])
        if df.empty:
            continue
        p = out / f"shadow-{name}.nav.csv"
        if p.exists():
            old = pd.read_csv(p)
            df = pd.concat([old, df]).drop_duplicates(
                "date", keep="last").sort_values("date")
        df.to_csv(p, index=False)

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=1) + "\n")

    summary = {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(
        timespec="seconds"),
        "oos_decision_rows": int(len(dec)),
        "last_decision": state["last_decision"],
        "deferred_rules": DEFERRED_RULES,
        "cost_model": "flat 15bp/side |dw| + 5bp sleeve-switch (registry "
                      "convention; in-sample used cost-v2 per-name)",
        "books": {}}
    for name in SHADOW_RULES:
        p = out / f"shadow-{name}.nav.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p)
        eq = df["nav"].astype(float)
        dr = eq.pct_change().dropna()
        yrs = ((pd.Timestamp(df["date"].iloc[-1])
                - pd.Timestamp(df["date"].iloc[0])).days / 365.25) \
            if len(df) > 1 else 0
        summary["books"][name] = {
            "nav": round(float(eq.iloc[-1]), 6),
            "n_marks": int(len(df)),
            "cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1)
                              * 100, 2) if yrs else None,
            "sharpe_daily": round(float(dr.mean() / dr.std()
                                        * np.sqrt(252)), 3)
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": round(float((eq / eq.cummax() - 1).min())
                               * 100, 2),
        }
    (out / "summary.json").write_text(json.dumps(summary, indent=1)
                                    + "\n")
    print(json.dumps(summary["books"], indent=1))


if __name__ == "__main__":
    main()
