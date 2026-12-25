#!/usr/bin/env python3
"""meta_policy_sim.py — OPS-2712 / card trading-meta-policy-chess-layer
PHASES 2+3: pre-registered switching rules + portfolio sim + oracle
bound.

Consumes the Phase-0 sleeve tapes (docs/reports/trading-strategy-eval/
sleeve-tapes/) and the Phase-1 frozen regime map
(meta-policy/regime-map-v1-*) and combines them into ONE NAV per
pre-registered meta-policy, with switching costs, plus the hindsight
oracle bound that quantifies headroom BEFORE spending trials.

Move set (spec, small + pre-registered — each rule is ONE trial):

  meta-regime-gate-flat   (a) regime gate -> sector-mom12 book else
                          flat: risk-on -> book; risk-off/chop/crisis
                          -> cash.
  meta-regime-gate-gold   (b) regime gate -> book else gold:
                          risk-on -> sector-mom12; chop/risk-off ->
                          gold-thb-bh; crisis -> cash.
  meta-dual-momentum      (c) dual momentum equity-vs-gold-vs-cash:
                          at each month-end hold the leg with the
                          best trailing-12m return; cash when all <= 0.
                          Legs: sector-mom12, gold-thb-bh, cash.
  meta-vol-target         (d) vol-targeting overlay on sector-mom12:
                          monthly scale = min(1.0, 0.12 / vol21) where
                          vol21 = 21d realized vol (ann.) of the
                          sector-mom12 sleeve; de-risk only (cap 1.0).
  meta-dd-breaker         (e) drawdown circuit-breaker on
                          sector-mom12, evaluated DAILY: flat when the
                          sleeve NAV drawdown <= -15% from its running
                          peak; re-enter when DD recovers to >= -5%.
  meta-cadence-dual-mom   (f) EXPANSION cadence layering: dual
                          momentum tournament where each arm's signal
                          refreshes ONLY at its native decision
                          cadence — vi-quality-value quarterly,
                          sector-mom12/-ls monthly, mai-*/gold daily
                          (gold has no internal book). Daily at close
                          hold the arm with the best positive
                          trailing-12m signal (sampled at its own
                          cadence, ffilled); cash when all <= 0.

Baselines (not trials — reference only): always-sector-mom12,
always-gold-thb-bh, ew3 (equal-weight sector-mom12/gold/cash,
monthly reset), oracle (hindsight best arm per month = perfect-play
ceiling, NOT a candidate).

Costs (spec: cost-v2 per-name + sleeve-switch):
  * equity arms (sector-mom12, sector-mom12-ls, vi-quality-value):
    per-name net turnover |w_new*pw_new(sym) - w_old*pw_old(sym)|
    x cost_model_v2 per-side rate(sym, date) — positions from the
    sleeve positions.csv tapes.
  * non-equity arms (gold-thb-bh, mai-*): flat 15bp/side proxy
    (cost-v2 models SET names only; MAI registry convention is
    0.15%/side; gold B&H leg gets the same flat proxy — documented).
  * cash: free.
  * plus a flat SLEEVE_SWITCH_BPS=5bp operational fee on every book
    change. Sleeve-internal trading costs are already inside each
    sleeve nav — these are only the meta-policy's incremental
    liquidation/entry costs.

Conventions: canonical calendar = sector-mom12 tape dates (the SET
trading calendar, 2007-01->). Other sleeves are ffilled onto it
(mark-only: no row -> 0% that day). Decisions at each month-end
close; the new book earns from the next trading day. The oracle
re-picks every month-end using realized next-month sleeve returns
minus the same switch-cost model — the perfect-play ceiling.

Outputs (--out, default docs/reports/trading-strategy-eval/
meta-policy/):
  policies/<name>.nav.csv   date,nav,invested,cost_bps,turnover_bps,
                            regime,book
  meta-policy-sim-<date>.json / .md   stats, oracle headroom,
                            survivor-correlation refresh, config.

Usage:
    python3 experiments/trading-strategy-eval/meta_policy_sim.py \
        --tapes docs/reports/trading-strategy-eval/sleeve-tapes \
        --regime-dir docs/reports/trading-strategy-eval/meta-policy \
        --cost-panel data/cost-model-v2/cost_panel.pkl \
        --out docs/reports/trading-strategy-eval/meta-policy
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_TAPES = (REPO / "docs" / "reports" / "trading-strategy-eval" /
                 "sleeve-tapes")
DEFAULT_REGIME = DEFAULT_TAPES.parent / "meta-policy"
DEFAULT_COST = REPO / "data" / "cost-model-v2" / "cost_panel.pkl"
DEFAULT_OUT = DEFAULT_REGIME

START = "2007-01-01"
SLEEVE_SWITCH_BPS = 5.0        # flat operational fee per book change
NON_EQUITY_SIDE_BPS = 15.0     # gold / MAI flat per-side proxy
DUAL_MOM_LOOKBACK = 12         # month-ends
VOL_TARGET = 0.12              # annualized vol target
VOL_WINDOW = 21                # trading days
VOL_CAP = 1.0                  # de-risk only, no leverage
BREAKER_TRIP = -0.15           # sleeve NAV DD -> flat
BREAKER_REENTER = -0.05        # DD recovered to -> re-enter

EQUITY_ARMS = {"sector-mom12", "sector-mom12-ls", "vi-quality-value"}
FLAT_ARMS = {"gold-thb-bh", "mai-dual-mom", "mai-dual-mom-sma200",
             "mai-proxy-ew"}
ALL_SLEEVES = ["sector-mom12", "sector-mom12-ls", "vi-quality-value",
               "mai-dual-mom", "mai-dual-mom-sma200", "gold-thb-bh",
               "mai-proxy-ew"]
CASH = "cash"

# Native decision cadence of each sleeve's internal book (EXPANSION
# cadence layering): the meta-policy may switch daily, but an arm's
# momentum signal only refreshes when its own book re-decides.
#   QE = quarter-ends (VI selections are quarterly)
#   ME = month-ends  (sector-mom12 / LS monthly decisions)
#   D  = every day   (MAI dual-mom signal is daily; gold/cash legs
#                    have no internal book so their signal is a pure
#                    price series — daily refresh)
ARM_CADENCE = {
    "vi-quality-value": "QE",
    "sector-mom12": "ME",
    "sector-mom12-ls": "ME",
    "mai-dual-mom": "D",
    "mai-dual-mom-sma200": "D",
    "mai-proxy-ew": "D",
    "gold-thb-bh": "D",
}
CADENCE_LOOKBACK = {"ME": DUAL_MOM_LOOKBACK, "QE": 4, "D": 252}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- data --

class SleeveData:
    """All sleeve tapes on one calendar."""

    def __init__(self, tapes_dir: Path, cal: pd.DatetimeIndex):
        self.cal = cal
        self.nav = {}
        self.ret = {}
        self.first = {}
        self.last = {}
        self.pos = {}          # equity arms: date -> {sym: weight}
        for s in ALL_SLEEVES:
            d = tapes_dir / s
            nv = pd.read_csv(d / "nav.csv", parse_dates=["date"]) \
                .set_index("date")["nav"].astype(float).sort_index()
            nv = nv[~nv.index.duplicated(keep="last")]
            self.first[s] = nv.index[0]
            self.last[s] = nv.index[-1]
            nvv = nv.reindex(cal, method="ffill")
            r = nvv.pct_change()
            r[cal < self.first[s]] = np.nan
            self.nav[s] = nvv
            self.ret[s] = r
            if s in EQUITY_ARMS:
                pf = pd.read_csv(d / "positions.csv",
                                 parse_dates=["date"])
                dd = {}
                for dt, g in pf.groupby("date"):
                    dd[pd.Timestamp(dt)] = dict(
                        zip(g["symbol"], g["weight"]))
                self.pos[s] = dd

    def available(self, arm: str, d: pd.Timestamp) -> bool:
        """Arm has a mark at d (on/after its tape start, on/before end)."""
        if arm == CASH:
            return True
        return self.first[arm] <= d <= self.last[arm] \
            and np.isfinite(self.nav[arm].get(d, np.nan))

    def fwd_ret(self, arm: str, d0: pd.Timestamp,
                d1: pd.Timestamp) -> float | None:
        """Simple return of arm's nav from close d0 to close d1."""
        if arm == CASH:
            return 0.0
        n0 = self.nav[arm].get(d0, np.nan)
        n1 = self.nav[arm].get(d1, np.nan)
        if not (np.isfinite(n0) and np.isfinite(n1)) or n0 == 0:
            return None
        return float(n1 / n0 - 1.0)


# ------------------------------------------------------------- costs ----

class SwitchCosts:
    """Meta-policy switch cost: per-name cost-v2 on equity arms +
    flat proxy on non-equity arms + flat sleeve-switch fee."""

    def __init__(self, cost_panel_path: Path, cal: pd.DatetimeIndex):
        st = _load("sleeve_tapes", HERE / "sleeve_tapes.py")
        self.cp = st.CostPanel(cost_panel_path, cal)

    def book_cost(self, old: dict, new: dict, d: pd.Timestamp,
                  sd: SleeveData) -> tuple[float, float]:
        """(cost_frac, turnover_frac) to move book old -> new at close
        of d. Per-name NET delta on equity arms (overlapping names
        net out); flat rate on single-instrument arms."""
        cost = 0.0
        turnover = 0.0
        arms = set(old) | set(new)
        for a in arms:
            wo = old.get(a, 0.0)
            wn = new.get(a, 0.0)
            dw = wn - wo
            if dw == 0.0:
                continue
            turnover += abs(dw)
            if a in EQUITY_ARMS:
                po = sd.pos.get(a, {}).get(d, {})
                pn = sd.pos.get(a, {}).get(d, {})
                # net per-name delta of portfolio weight
                syms = set(po) | set(pn)
                for sym in syms:
                    cur = wo * po.get(sym, 0.0)
                    tgt = wn * pn.get(sym, 0.0)
                    cost += abs(tgt - cur) * self.cp.rate(sym, d)
            elif a != CASH:
                cost += abs(dw) * NON_EQUITY_SIDE_BPS / 1e4
        if old != new:
            cost += SLEEVE_SWITCH_BPS / 1e4
        return cost, turnover


# ------------------------------------------------------------- sim ------

def run_policy_full(name, sd, costs, regime_daily, me_set,
                    decide_me, decide_day, cal, me_index):
    """Daily loop with correct per-day cost/turnover attribution."""
    book: dict[str, float] = {}
    nav = 1.0
    nav_pre = nav
    rows = []
    n_switch = 0
    for i, d in enumerate(cal):
        day_cost = day_to = 0.0
        if i > 0:
            pr = 0.0
            for a, w in book.items():
                r = sd.ret[a].get(d, np.nan)
                if np.isfinite(r):
                    pr += w * float(r)
            nav *= 1.0 + pr
        new_book = None
        if decide_day is not None:
            new_book = decide_day(d, book)
        if d in me_set:
            mb = decide_me(d)
            new_book = mb if mb is not None else new_book
        if new_book is not None and new_book != book:
            c, to = costs.book_cost(book, new_book, d, sd)
            nav_pre = nav
            nav *= 1.0 - c
            day_cost = c
            day_to = to
            n_switch += 1
            book = {a: w for a, w in new_book.items()
                    if abs(w) > 1e-12}
        invested = sum(abs(w) for w in book.values())
        rows.append({
            "date": str(d.date()),
            "nav": round(nav, 8),
            "invested": round(invested, 6),
            "cost_bps": round(day_cost / nav_pre * 1e4, 2)
            if day_cost else 0.0,
            "turnover_bps": round(day_to * 1e4, 1) if day_to else 0.0,
            "regime": regime_daily.get(d, "unlabeled"),
            "book": ";".join(f"{a}:{w:.4f}" for a, w in
                             sorted(book.items())) or "cash",
        })
    return pd.DataFrame(rows), {"n_switches": n_switch}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tapes", default=str(DEFAULT_TAPES))
    ap.add_argument("--regime-dir", default=str(DEFAULT_REGIME))
    ap.add_argument("--cost-panel", default=str(DEFAULT_COST))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--start", default=START)
    a = ap.parse_args()

    tapes, regime_dir, out = (Path(a.tapes), Path(a.regime_dir),
                              Path(a.out))
    out.mkdir(parents=True, exist_ok=True)
    (out / "policies").mkdir(exist_ok=True)

    # canonical calendar = sector-mom12 tape dates >= start
    sm = pd.read_csv(tapes / "sector-mom12" / "nav.csv",
                     parse_dates=["date"])
    cal = pd.DatetimeIndex(sorted(sm["date"].unique()))
    cal = cal[cal >= pd.Timestamp(a.start)]
    cal.name = "date"

    sd = SleeveData(tapes, cal)

    regime_monthly = pd.read_csv(
        regime_dir / "regime-map-v1-monthly.csv",
        parse_dates=["month_end"]).set_index("month_end")
    regime_daily = pd.read_csv(
        regime_dir / "regime-map-v1-daily.csv",
        parse_dates=["date"]).set_index("date")["regime"]

    me_dates = cal.to_series().groupby(
        [cal.year, cal.month]).max()
    me_set = set(me_dates)
    me_list = list(me_dates)
    me_index = {d: i for i, d in enumerate(me_list)}

    costs = SwitchCosts(Path(a.cost_panel), cal)

    # per-arm month-end nav for dual momentum
    me_nav = {s: sd.nav[s].reindex(me_list) for s in ALL_SLEEVES}
    me_ret12 = {s: me_nav[s].pct_change(DUAL_MOM_LOOKBACK)
                for s in ALL_SLEEVES}

    # sector-mom12 daily dd for the breaker (sleeve's own nav)
    sm_nav = sd.nav["sector-mom12"]
    sm_dd = sm_nav / sm_nav.cummax() - 1.0

    # ---- cadence-layered signals (EXPANSION) -------------------
    # Each arm's trailing-12m signal sampled ONLY at its native
    # decision cadence, then ffilled to the daily calendar. Arms with
    # stale signals keep their last native-cadence opinion — that IS
    # the layering: VI opines quarterly, sector monthly, MAI/gold daily.
    qe_dates = [d for d in me_list if d.month in (3, 6, 9, 12)]
    cal_pos = {d: i for i, d in enumerate(cal)}
    cad_sig = {}
    arm_calendars = {}
    for arm, cad in ARM_CADENCE.items():
        lb = CADENCE_LOOKBACK[cad]
        if cad == "D":
            s = sd.nav[arm].pct_change(lb)
            sig_dates = cal
        elif cad == "ME":
            s = sd.nav[arm].reindex(me_list).pct_change(lb) \
                .reindex(cal, method="ffill")
            sig_dates = me_list
        else:  # QE
            s = sd.nav[arm].reindex(qe_dates).pct_change(lb) \
                .reindex(cal, method="ffill")
            sig_dates = qe_dates
        s = s.reindex(cal)
        cad_sig[arm] = s.to_numpy(dtype=float)
        fv = s.first_valid_index()
        arm_calendars[arm] = {
            "cadence": cad,
            "lookback_periods": lb,
            "lookback_span": ("12m" if cad != "D" else "252 trading days"),
            "n_decision_dates": int(len(sig_dates)),
            "first_signal_date": (str(fv.date())
                                  if fv is not None else None),
        }
    (out / "arm-calendars.json").write_text(json.dumps(
        {"schema_version": "meta-policy-arm-calendars/v1",
         "card": "trading-meta-policy-chess-layer",
         "note": "native decision cadence per sleeve arm; signals "
                 "refresh only on these dates (meta-cadence-dual-mom)",
         "arms": arm_calendars}, indent=1) + "\n")

    def label_at(d):
        return regime_monthly["regime"].get(d, "unknown")

    def book_of(arm, w=1.0):
        return {} if arm == CASH else {arm: w}

    # ---------------- policy decision functions --------------------
    def pol_gate_flat(d):
        return book_of("sector-mom12") if label_at(d) == "risk-on" \
            else {}

    def pol_gate_gold(d):
        lab = label_at(d)
        if lab == "risk-on":
            return book_of("sector-mom12")
        if lab in ("chop", "risk-off"):
            return book_of("gold-thb-bh")
        return {}

    def pol_dual_mom(d):
        best, best_r = CASH, 0.0
        for s in ("sector-mom12", "gold-thb-bh"):
            r = me_ret12[s].get(d, np.nan)
            if np.isfinite(r) and r > best_r \
                    and sd.available(s, d):
                best, best_r = s, float(r)
        return book_of(best)

    def pol_vol_target(d):
        i = cal.get_loc(d)
        w = cal[max(0, i - VOL_WINDOW + 1): i + 1]
        r = sd.ret["sector-mom12"].reindex(w).dropna()
        vol = float(r.std() * np.sqrt(252)) if len(r) > 10 else np.nan
        scale = min(VOL_CAP, VOL_TARGET / vol) \
            if np.isfinite(vol) and vol > 0 else VOL_CAP
        return {"sector-mom12": scale} if scale > 1e-9 else {}

    breaker_state = {"flat": False}

    def pol_breaker_day(d, book):
        dd = float(sm_dd.get(d, np.nan))
        if not np.isfinite(dd):
            return None
        want = breaker_state["flat"]
        if not want and dd <= BREAKER_TRIP:
            want = True
        elif want and dd >= BREAKER_REENTER:
            want = False
        if want == breaker_state["flat"]:
            return None
        breaker_state["flat"] = want
        return {} if want else {"sector-mom12": 1.0}

    def pol_breaker_me(d):
        return None  # daily hook owns transitions

    def pol_cadence_dual_mom_day(d, book):
        """Cadence-layered dual momentum: daily re-pick among arms
        whose latest native-cadence trailing-12m signal is positive;
        each arm's signal only refreshes on its own decision dates."""
        i = cal_pos[d]
        best, best_s = CASH, 0.0
        for arm in ARM_CADENCE:
            s = cad_sig[arm][i]
            if np.isfinite(s) and s > best_s \
                    and sd.available(arm, d):
                best, best_s = arm, float(s)
        return book_of(best)

    # oracle: hindsight best arm per month
    oracle_state = {"book": {}}

    def pol_oracle_me(d):
        mi = me_index[d]
        nxt = me_list[mi + 1] if mi + 1 < len(me_list) else None
        if nxt is None:
            return oracle_state["book"]
        cur = oracle_state["book"]
        best_book, best_val = cur, -np.inf
        for arm in [CASH] + ALL_SLEEVES:
            if not sd.available(arm, d):
                continue
            fwd = sd.fwd_ret(arm, d, nxt)
            if fwd is None:
                continue
            tgt = book_of(arm)
            c, _to = costs.book_cost(cur, tgt, d, sd)
            val = fwd - c
            if val > best_val + 1e-12:
                best_val, best_book = val, tgt
        oracle_state["book"] = best_book
        return best_book

    def pol_ew3(d):
        return {"sector-mom12": 1 / 3, "gold-thb-bh": 1 / 3}

    def pol_always(arm):
        return lambda d: book_of(arm)

    policies = {
        "always-sector-mom12": (pol_always("sector-mom12"), None),
        "always-gold-thb-bh": (pol_always("gold-thb-bh"), None),
        "ew3-sector-gold-cash": (pol_ew3, None),
        "meta-regime-gate-flat": (pol_gate_flat, None),
        "meta-regime-gate-gold": (pol_gate_gold, None),
        "meta-dual-momentum": (pol_dual_mom, None),
        "meta-vol-target": (pol_vol_target, None),
        "meta-dd-breaker": (pol_breaker_me, pol_breaker_day),
        "meta-cadence-dual-mom": (lambda d: None,
                                  pol_cadence_dual_mom_day),
        "oracle": (pol_oracle_me, None),
    }

    # ---------------- run ------------------------------------------
    stats = {}
    for name, (dme, ddy) in policies.items():
        df, meta = run_policy_full(
            name, sd, costs, regime_daily, me_set, dme, ddy, cal,
            me_index)
        pdir = out / "policies"
        df.to_csv(pdir / f"{name}.nav.csv", index=False)
        stats[name] = {**policy_stats(df, sd, name),
                       "n_switches": meta["n_switches"]}
        print(f"{name}: nav={df['nav'].iloc[-1]:.3f} "
              f"switches={meta['n_switches']}", flush=True)

    # survivor-correlation refresh on common window (monthly rets)
    surv = survivor_corr(sd, me_list)

    # verdict block: headroom + honest winner read (in-sample only —
    # promotion still needs forward OOS per the program ledger)
    rules = ["meta-regime-gate-flat", "meta-regime-gate-gold",
             "meta-dual-momentum", "meta-vol-target",
             "meta-dd-breaker", "meta-cadence-dual-mom"]
    best_sharpe_rule = max(rules, key=lambda n:
                           stats[n]["sharpe_daily"] or -9)
    best_cagr_rule = max(rules, key=lambda n: stats[n]["cagr_pct"]
                         or -9)
    incumbent = stats["always-sector-mom12"]
    sharpe_beats = [n for n in rules
                    if (stats[n].get("sharpe_daily") or -9)
                    > (incumbent["sharpe_daily"] or -9)]
    if sharpe_beats:
        read = ("in-sample: " + ", ".join(sharpe_beats)
                + " beat the always-sector-mom12 incumbent on "
                  "Sharpe")
    else:
        read = ("in-sample: no registered rule beats the "
                "always-sector-mom12 incumbent on Sharpe")
    verdict = {
        "best_rule_by_sharpe": best_sharpe_rule,
        "best_rule_by_cagr": best_cagr_rule,
        "incumbent_always_sector_mom12": {
            "sharpe_daily": incumbent["sharpe_daily"],
            "cagr_pct": incumbent["cagr_pct"],
            "maxdd_pct": incumbent["maxdd_pct"]},
        "oracle": {"cagr_pct": stats["oracle"]["cagr_pct"],
                   "sharpe_daily": stats["oracle"]["sharpe_daily"]},
        "headroom_cagr_pp_vs_best_rule": round(
            stats["oracle"]["cagr_pct"]
            - stats[best_cagr_rule]["cagr_pct"], 2),
        "rules_beat_incumbent_on_sharpe": sharpe_beats,
        "note": (read + f"; {best_cagr_rule} leads rules on CAGR "
                 f"({stats[best_cagr_rule]['cagr_pct']}% vs "
                 f"incumbent {incumbent['cagr_pct']}%). Phase-4 "
                 "promotion gate is forward-OOS calendar time plus "
                 "the DSR trial-count bar — this sim is selection "
                 "evidence only, not a promotion."),
    }

    report = {
        "schema_version": "meta-policy-sim/v1",
        "card": "trading-meta-policy-chess-layer",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "window": [str(cal[0].date()), str(cal[-1].date())],
        "config": {
            "sleeve_switch_bps": SLEEVE_SWITCH_BPS,
            "non_equity_side_bps": NON_EQUITY_SIDE_BPS,
            "dual_mom_lookback_months": DUAL_MOM_LOOKBACK,
            "vol_target_ann": VOL_TARGET,
            "vol_window_days": VOL_WINDOW,
            "vol_cap": VOL_CAP,
            "breaker_trip_dd": BREAKER_TRIP,
            "breaker_reenter_dd": BREAKER_REENTER,
            "calendar": "sector-mom12 tape dates (SET trading days), "
                        "other sleeves ffilled (mark-only)",
            "arm_cadence": ARM_CADENCE,
            "cadence_lookback": {k: str(v) for k, v in
                                 CADENCE_LOOKBACK.items()},
        },
        "policies": stats,
        "verdict": verdict,
        "survivor_correlation_monthly": surv,
    }
    (out / f"meta-policy-sim-{pd.Timestamp.now():%Y-%m-%d}.json") \
        .write_text(json.dumps(report, indent=1) + "\n")
    write_report_md(report, out)
    print(f"wrote {out}/meta-policy-sim-*.json/.md", flush=True)


def policy_stats(df: pd.DataFrame, sd: SleeveData, name: str) -> dict:
    eq = df["nav"].astype(float)
    dr = eq.pct_change().dropna()
    yrs = (pd.Timestamp(df["date"].iloc[-1])
           - pd.Timestamp(df["date"].iloc[0])).days / 365.25
    reg = df["regime"].astype(str)
    reg_valid = reg[reg != "unlabeled"]
    flips = int(sum(1 for x, y in zip(reg_valid, reg_valid.iloc[1:])
                    if x != y)) if len(reg_valid) > 1 else 0
    return {
        "nav_final": round(float(eq.iloc[-1]), 4),
        "total_ret_pct": round(float(eq.iloc[-1] - 1) * 100, 2),
        "cagr_pct": round(float(eq.iloc[-1] ** (1 / yrs) - 1) * 100, 2)
        if yrs else None,
        "sharpe_daily": round(float(dr.mean() / dr.std()
                                    * np.sqrt(252)), 3)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((eq / eq.cummax() - 1).min()) * 100, 2),
        "total_cost_bps": round(float(df["cost_bps"].sum()), 1),
        "total_turnover_bps": round(float(df["turnover_bps"].sum()), 1),
        "regime_flips": flips,
    }


def survivor_corr(sd: SleeveData, me_list) -> dict:
    """Monthly-return correlation across sleeve tapes on the common
    window — refresh of a4_survivor-correlation.json on the unified
    basis (gates whether switching can add value)."""
    me_nav = {s: sd.nav[s].reindex(me_list) for s in ALL_SLEEVES}
    rets = {}
    for s in ALL_SLEEVES:
        nv = me_nav[s]
        ok = nv.first_valid_index()
        r = nv.pct_change()
        if ok is not None:
            r[nv.index < ok] = np.nan
        rets[s] = r
    df = pd.DataFrame(rets)
    df = df.loc[df.index >= pd.Timestamp("2015-08-01")]
    c = df.corr(min_periods=12)
    return {"window_month_ends": [str(df.index[0].date()),
                                  str(df.index[-1].date())],
            "n_months": int(df.notna().sum().min()),
            "corr": {s: {t: (round(float(c.loc[s, t]), 3)
                             if np.isfinite(c.loc[s, t]) else None)
                         for t in ALL_SLEEVES}
                     for s in ALL_SLEEVES}}


def write_report_md(report: dict, out: Path):
    lines = [
        "# Meta-policy sim — pre-registered switching rules + oracle",
        "",
        f"Card `trading-meta-policy-chess-layer` phases 2-3 + "
        f"expansion ({report['generated_at'][:10]}). Window "
        f"{report['window'][0]} -> {report['window'][1]} on the "
        "Phase-0 sleeve tapes.",
        "",
        "## Policies",
        "",
        "| policy | nav | tot% | CAGR% | Sharpe(d) | maxDD% | "
        "cost_bps | switches | regime flips |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for n, s in report["policies"].items():
        lines.append(
            f"| {n} | {s['nav_final']} | {s['total_ret_pct']} | "
            f"{s['cagr_pct']} | {s['sharpe_daily']} | "
            f"{s['maxdd_pct']} | {s['total_cost_bps']} | "
            f"{s.get('n_switches', '—')} | {s['regime_flips']} |")
    v = report["verdict"]
    lines += [
        "",
        "## Verdict (in-sample)",
        "",
        f"- best rule by Sharpe: `{v['best_rule_by_sharpe']}`; by "
        f"CAGR: `{v['best_rule_by_cagr']}`",
        f"- incumbent always-sector-mom12: Sharpe "
        f"{v['incumbent_always_sector_mom12']['sharpe_daily']}, CAGR "
        f"{v['incumbent_always_sector_mom12']['cagr_pct']}%, maxDD "
        f"{v['incumbent_always_sector_mom12']['maxdd_pct']}%",
        f"- oracle ceiling: CAGR {v['oracle']['cagr_pct']}% — "
        f"headroom vs best rule "
        f"{v['headroom_cagr_pp_vs_best_rule']}pp",
        f"- note: {v['note']}",
        "",
        "## Survivor correlation (monthly, common window)", ""]
    sc = report["survivor_correlation_monthly"]
    lines.append("n_months=" + str(sc["n_months"]))
    lines.append("")
    hdr = "| sleeve |" + "|".join(ALL_SLEEVES) + "|"
    lines.append(hdr)
    lines.append("|" + "---|" * (len(ALL_SLEEVES) + 1))
    for s in ALL_SLEEVES:
        row = f"| {s} |"
        for t in ALL_SLEEVES:
            v = sc["corr"][s][t]
            row += f" {'' if v is None else v} |"
        lines.append(row)
    (out / f"meta-policy-sim-{pd.Timestamp.now():%Y-%m-%d}.md") \
        .write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
