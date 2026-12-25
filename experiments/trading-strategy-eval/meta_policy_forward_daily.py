#!/usr/bin/env python3
"""meta_policy_forward_daily.py — PHASE 4 forward shadow books for the
DAILY-grid meta-policy rules (card trading-meta-policy-chess-layer,
PHASE 4; OPS-3430 scope 2).

Sibling of meta_policy_forward.py (which owns the six MONTHLY-grid
rules). This runner shadows the three rules that need daily marks:

  meta-vol-target     (d) monthly decision at each month-end close:
                       scale = min(1.0, 0.12 / vol21) on sector-mom12
                       21d realized vol (ann.); de-risk only.
  meta-dd-breaker     (e) DAILY: flat when sector-mom12 arm nav
                       drawdown <= -15% from running peak; re-enter
                       when DD recovers to >= -5%.
  meta-cadence-dual-mom (f) DAILY argmax across arms whose trailing
                       signal refreshes only at native cadence
                       (vi QE/4q, sector ME/12m, MAI+gold D/252d);
                       cash when all signals <= 0.

Rule semantics mirror meta_policy_sim.py exactly (same thresholds,
same cadence sampling); costs use the forward convention — flat
15bp/side on |dw| + 5bp sleeve-switch — identical to the monthly
shadow books so all shadow books are comparable.

Inputs:
  --marks-dir   per-arm daily nav series from
                meta_policy_daily_marks.py (marks/<arm>.nav.csv)
  --out         shadow books land here (default the same forward dir
                as the monthly runner so meta_policy_promotion.py
                picks them up unchanged)
  --state       JSON state (default <out>/state-daily.json)

Arm availability = the arm has a finite ffilled mark at d and d is
greater than its first mark and on/before its last mark — identical
to SleeveData.available() in the in-sample sim. Arms without marks
(mai-proxy-ew — proxy csv absent on the job host; see
meta_policy_daily_marks.py UNAVAILABLE) are simply never eligible;
per-arm eligible-day counts land in summary-daily.json.

Timing: identical to the in-sample sim — decisions at close of day d
earn from day d+1; the nav row at d reflects that day's arm returns
plus any switch cost charged at d's close.

First run (no state): replays the decision logic over the full marks
history to reconstruct each rule's CURRENT book/state (vol-target's
open scale, the breaker's flat flag, cadence's latest pick — the
marks carry full history so lookbacks and hysteresis are exact),
then seeds one row at the latest mark: nav = 1 - entry cost,
book = reconstructed book, last_date = latest mark. NO history is
backfilled into the nav series (forward evidence only; use
--backfill for verification replays).

Outputs (--out):
  shadow-<rule>.nav.csv   date,nav,invested,cost_bps,book,regime
  state-daily.json        per-rule {nav, book, aux} + last_date
  summary-daily.json      per-rule stats + arm coverage

Usage (on tony-dell, after meta_policy_daily_marks.py):
    cd ~/CascadeProjects/chaba && \
    experiments/gold-thb-usd-causality/.venv/bin/python \
        experiments/trading-strategy-eval/meta_policy_forward_daily.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_MARKS = (REPO / "docs" / "reports" / "trading-strategy-eval" /
                 "meta-policy" / "forward" / "marks")
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "meta-policy" / "forward")
DEFAULT_STATE = DEFAULT_OUT / "state-daily.json"
REGIME_DAILY = (REPO / "docs" / "reports" / "trading-strategy-eval" /
                "meta-policy" / "regime-map-v1-daily.csv")

SLEEVE_SWITCH_BPS = 5.0
FLAT_SIDE_BPS = 15.0
DUAL_MOM_LOOKBACK = 12          # month-ends (ME arms)
QE_LOOKBACK = 4                 # quarter-ends (QE arms)
D_LOOKBACK = 252                # trading days (D arms)
VOL_TARGET = 0.12
VOL_WINDOW = 21
VOL_CAP = 1.0
BREAKER_TRIP = -0.15
BREAKER_REENTER = -0.05

# In-sample arm set (meta_policy_sim.ALL_SLEEVES order — iteration order
# only matters for deterministic ties). Arms missing from marks/ are
# ineligible automatically.
ARM_CADENCE = {
    "vi-quality-value": "QE",
    "sector-mom12": "ME",
    "sector-mom12-ls": "ME",
    "mai-dual-mom": "D",
    "mai-dual-mom-sma200": "D",
    "gold-thb-bh": "D",
    # mai-proxy-ew intentionally absent — no forward marks possible
}
CADENCE_LOOKBACK = {"ME": DUAL_MOM_LOOKBACK, "QE": QE_LOOKBACK,
                    "D": D_LOOKBACK}

DAILY_RULES = ["meta-vol-target", "meta-dd-breaker",
               "meta-cadence-dual-mom"]
BENCH_ARM = "sector-mom12"       # required — vol/dd target + calendar


def book_of(arm, w=1.0):
    return {} if arm == "cash" else {arm: w}


def clean_book(b):
    return {k: float(v) for k, v in b.items() if abs(v) > 1e-12}


def switch_cost(old: dict, new: dict) -> float:
    cost = 0.0
    for a in set(old) | set(new):
        dw = new.get(a, 0.0) - old.get(a, 0.0)
        if dw:
            cost += abs(dw) * FLAT_SIDE_BPS / 1e4
    if old != new:
        cost += SLEEVE_SWITCH_BPS / 1e4
    return cost


def load_marks(marks_dir: Path) -> dict[str, pd.Series]:
    """arm -> daily nav series (raw, own calendar)."""
    out = {}
    for p in sorted(marks_dir.glob("*.nav.csv")):
        arm = p.name[:-len(".nav.csv")]
        df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
        df = df.drop_duplicates("date", keep="last")
        out[arm] = df.set_index("date")["nav"].astype(float)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--marks-dir", default=str(DEFAULT_MARKS))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--state", default=str(DEFAULT_STATE))
    ap.add_argument("--backfill", action="store_true",
                    help="VERIFICATION ONLY: process the full marks "
                         "history instead of forward-only from the "
                         "latest mark — never use for live shadow "
                         "books")
    a = ap.parse_args()

    marks_dir, out = Path(a.marks_dir), Path(a.out)
    state_path = Path(a.state)
    out.mkdir(parents=True, exist_ok=True)

    raw = load_marks(marks_dir)
    if BENCH_ARM not in raw or raw[BENCH_ARM].empty:
        (out / "summary-daily.json").write_text(json.dumps(
            {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(
                timespec="seconds"),
             "forward_rows": 0,
             "note": f"no {BENCH_ARM} marks under {marks_dir} — run "
                     "meta_policy_daily_marks.py first",
             "rules": DAILY_RULES}, indent=1) + "\n")
        print(f"no {BENCH_ARM} marks — run meta_policy_daily_marks.py")
        return 0

    # canonical calendar = sector-mom12 mark dates (the SET trading
    # calendar — same convention as the in-sample sim)
    cal = pd.DatetimeIndex(sorted(raw[BENCH_ARM].index))
    cal_pos = {d: i for i, d in enumerate(cal)}

    # arm navs ffilled onto cal; availability mirrors
    # SleeveData.available() in meta_policy_sim.py
    navs, rets, first_m, last_m = {}, {}, {}, {}
    for arm, s in raw.items():
        s = s[~s.index.duplicated(keep="last")].sort_index()
        first_m[arm], last_m[arm] = s.index[0], s.index[-1]
        nv = s.reindex(cal, method="ffill")
        navs[arm] = nv
        rets[arm] = nv.pct_change()

    def available(arm: str, d: pd.Timestamp) -> bool:
        return first_m[arm] <= d <= last_m[arm] \
            and np.isfinite(navs[arm].get(d, np.nan))

    # CONFIRMED month-/quarter-ends: cal[i] is a month-end iff the
    # next trading day falls in a different month. The last observed
    # day of the CURRENT (incomplete) month is NOT a month-end — the
    # decision waits for the first trading day of the next month,
    # exactly like set_sector_paper.py computing the ledger rows a
    # couple of days into the new month. (The in-sample sim's
    # groupby-max convention treats its final partial month as a
    # month-end — a known tail artifact, not a rule.)
    n = len(cal)
    is_me = np.zeros(n, dtype=bool)
    for i in range(n - 1):
        is_me[i] = (cal[i + 1].month != cal[i].month
                    or cal[i + 1].year != cal[i].year)
    me_list = list(cal[is_me])
    qe_set = {d for d in me_list if d.month in (3, 6, 9, 12)}

    # cadence-layered trailing signals — identical construction to
    # meta_policy_sim.py (native-cadence sample, ffilled to daily)
    cad_sig = {}
    for arm, cad in ARM_CADENCE.items():
        if arm not in navs:
            continue
        lb = CADENCE_LOOKBACK[cad]
        if cad == "D":
            s = navs[arm].pct_change(lb)
        elif cad == "ME":
            s = navs[arm].reindex(me_list).pct_change(lb) \
                .reindex(cal, method="ffill")
        else:
            s = navs[arm].reindex(sorted(qe_set)).pct_change(lb) \
                .reindex(cal, method="ffill")
        cad_sig[arm] = s.reindex(cal).to_numpy(dtype=float)

    # sector-mom12 daily drawdown for the breaker (arm's own nav)
    sm_nav = navs[BENCH_ARM]
    sm_dd = sm_nav / sm_nav.cummax() - 1.0

    regime = {}
    if REGIME_DAILY.exists():
        regime = pd.read_csv(REGIME_DAILY, parse_dates=["date"]) \
            .set_index("date")["regime"].to_dict()

    state = {"rules": {}, "last_date": None}
    have_state = state_path.exists() and not a.backfill
    if have_state:
        state = json.loads(state_path.read_text())
    rules_state = state.setdefault("rules", {})
    for rule in DAILY_RULES:
        rules_state.setdefault(rule, {"nav": 1.0, "book": {},
                                      "aux": {}})

    def vol_target_book_at(e: int):
        """meta-vol-target book decided AS OF cal[e] (a confirmed
        month-end) — identical math to the in-sample decide_me."""
        w = cal[max(0, e - VOL_WINDOW + 1): e + 1]
        r = rets[BENCH_ARM].reindex(w).dropna()
        vol = float(r.std() * np.sqrt(252)) \
            if len(r) > 10 else np.nan
        scale = min(VOL_CAP, VOL_TARGET / vol) \
            if np.isfinite(vol) and vol > 0 else VOL_CAP
        return {BENCH_ARM: scale} if scale > 1e-9 else {}

    def me_pending_book(i: int):
        """Book effective for day cal[i]'s accrual when cal[i-1] is a
        confirmed month-end — i.e. cal[i] is the first trading day of
        a new month. Returns the vol-target book computed AS OF
        cal[i-1] (month-end close), or None on ordinary days."""
        if i == 0:
            return None
        d, dp = cal[i], cal[i - 1]
        if d.month == dp.month and d.year == dp.year:
            return None
        return vol_target_book_at(i - 1)

    def decide(rule: str, d: pd.Timestamp, i: int):
        """Daily decision semantics -> new_book | None. Mutates rule
        aux state (breaker flat flag) exactly like the sim.
        meta-vol-target is NOT here — its month-end decision runs
        through me_pending_book on the confirmation day."""
        st = rules_state[rule]
        if rule == "meta-dd-breaker":
            aux = st.setdefault("aux", {})
            want = bool(aux.get("flat", False))
            dd = float(sm_dd.get(d, np.nan))
            if not np.isfinite(dd):
                return None
            if not want and dd <= BREAKER_TRIP:
                want = True
            elif want and dd >= BREAKER_REENTER:
                want = False
            if want == aux.get("flat", False):
                return None
            aux["flat"] = want
            return {} if want else {BENCH_ARM: 1.0}
        if rule == "meta-cadence-dual-mom":
            best, best_s = "cash", 0.0
            for arm in ARM_CADENCE:
                if arm not in cad_sig:
                    continue
                s = cad_sig[arm][i]
                if np.isfinite(s) and s > best_s \
                        and available(arm, d):
                    best, best_s = arm, float(s)
            return book_of(best)
        return None

    nav_rows = {n: [] for n in DAILY_RULES}

    def emit(rule, d, nav, book, cost):
        invested = sum(abs(v) for v in book.values())
        nav_rows[rule].append({
            "date": str(d.date()), "nav": round(nav, 8),
            "invested": round(invested, 6),
            "cost_bps": round(cost * 1e4, 2),
            "book": ";".join(f"{k}:{v:.4f}"
                             for k, v in sorted(book.items())) or "cash",
            "regime": str(regime.get(d, ""))})

    seed_mode = False
    if a.backfill:
        todo = list(cal)
    elif have_state:
        last = pd.Timestamp(state["last_date"])
        todo = [d for d in cal if d > last]
    else:
        # ---- seed: replay decisions over the full marks history
        # (book/aux only — no nav accrual, no costs, no rows) to
        # reconstruct the book each rule holds at the latest mark ---
        seed_mode = True
        for i, d in enumerate(cal):
            for rule in DAILY_RULES:
                nb = (me_pending_book(i) if rule == "meta-vol-target"
                      else decide(rule, d, i))
                if nb is not None and clean_book(nb) != \
                        clean_book(rules_state[rule]["book"]):
                    rules_state[rule]["book"] = clean_book(nb)
        todo = []

    if seed_mode:
        # one seed row per rule at the latest mark: nav = 1 - entry
        # cost into the reconstructed book (same initial-entry
        # convention as meta_policy_forward.py's first decision)
        d0 = cal[-1]
        for rule in DAILY_RULES:
            st = rules_state[rule]
            book = clean_book(st["book"])
            cost = switch_cost({}, book)
            st["nav"] = 1.0 * (1.0 - cost)
            emit(rule, d0, st["nav"], book, cost)
        state["last_date"] = str(d0.date())
    else:
        for d in todo:
            i = cal_pos[d]
            for rule in DAILY_RULES:
                st = rules_state[rule]
                book = clean_book(st["book"])
                nav = float(st["nav"])
                # meta-vol-target's month-end decision is processed
                # on the FIRST trading day of the new month (the
                # month-end is only confirmed then) but computed AS
                # OF the month-end close — so the NEW book earns
                # this day's return, matching in-sample timing.
                pend = (me_pending_book(i)
                        if rule == "meta-vol-target" else None)
                eff = clean_book(pend) if pend is not None else book
                # accrue this day's arm returns for the effective book
                pr = 0.0
                for arm, w in eff.items():
                    r = rets.get(arm, pd.Series(dtype=float)) \
                        .get(d, np.nan)
                    if np.isfinite(r):
                        pr += w * float(r)
                nav *= 1.0 + pr
                cost = 0.0
                if pend is not None:
                    if eff != book:
                        cost = switch_cost(book, eff)
                        nav *= 1.0 - cost
                    book = eff
                else:
                    new_book = decide(rule, d, i)
                    if new_book is not None \
                            and clean_book(new_book) != book:
                        cost = switch_cost(book, clean_book(new_book))
                        nav *= 1.0 - cost
                        book = clean_book(new_book)
                st["nav"], st["book"] = nav, book
                emit(rule, d, nav, book, cost)
            state["last_date"] = str(d.date())

    for rule in DAILY_RULES:
        df = pd.DataFrame(nav_rows[rule])
        if df.empty:
            continue
        p = out / f"shadow-{rule}.nav.csv"
        if p.exists() and not a.backfill:
            old = pd.read_csv(p)
            df = pd.concat([old, df]).drop_duplicates(
                "date", keep="last").sort_values("date")
        df.to_csv(p, index=False)

    if not a.backfill:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=1) + "\n")

    # arm coverage usable by the cadence rule across the marks calendar
    elig_days = {}
    for arm in ARM_CADENCE:
        if arm not in navs:
            continue
        elig_days[arm] = int(sum(
            1 for d in cal if available(arm, d)))

    summary = {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(
        timespec="seconds"),
        "marks_dir": str(marks_dir), "backfill": bool(a.backfill),
        "seed_mode": bool(seed_mode),
        "last_date": state.get("last_date"),
        "processed_days": int(len(todo)),
        "calendar": "sector-mom12 marks (SET trading days)",
        "cost_model": "flat 15bp/side |dw| + 5bp sleeve-switch "
                      "(same convention as meta_policy_forward.py)",
        "marks_arms": sorted(raw.keys()),
        "cadence_eligible_days": elig_days,
        "missing_arms": sorted(set(ARM_CADENCE) - set(raw.keys())),
        "rules": DAILY_RULES, "books": {}}
    for rule in DAILY_RULES:
        p = out / f"shadow-{rule}.nav.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p)
        eq = df["nav"].astype(float)
        dr = eq.pct_change().dropna()
        yrs = ((pd.Timestamp(df["date"].iloc[-1])
                - pd.Timestamp(df["date"].iloc[0])).days / 365.25) \
            if len(df) > 1 else 0
        summary["books"][rule] = {
            "nav": round(float(eq.iloc[-1]), 6),
            "n_marks": int(len(df)),
            "first_mark": str(df["date"].iloc[0]),
            "last_mark": str(df["date"].iloc[-1]),
            "cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1)
                              * 100, 2) if yrs else None,
            "sharpe_daily": round(float(dr.mean() / dr.std()
                                        * np.sqrt(252)), 3)
            if len(dr) > 2 and dr.std() else None,
            "maxdd_pct": round(float((eq / eq.cummax() - 1).min())
                               * 100, 2),
        }
    (out / "summary-daily.json").write_text(
        json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary["books"], indent=1))
    return 0


if __name__ == "__main__":
    main()
