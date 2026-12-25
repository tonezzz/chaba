#!/usr/bin/env python3
"""regime_map.py — OPS-2712 / card trading-meta-policy-chess-layer
PHASE 1: freeze the regime map.

Emit ONE monthly regime label series (risk-on / risk-off / chop /
crisis) for the meta-policy chess layer, built from existing features
only — SET index momentum (the regime6m convention used by the
sector sleeves), rolling DFA Hurst (hurst.py, card OPS-2476), and
realized vol/drawdown. The classifier is itself a bet: the frozen
rules below are registered in strategy-registry.json as
``meta-regime-map-v1`` BEFORE any switching rule is scored.

FROZEN RULE v1 (meta-regime-map-v1) — evaluated at each SET month-end
close on features known at that close; the label governs the FOLLOWING
month:

    crisis   : mom1 <= -0.10                       (fast crash month)
            or mom3 <= -0.18                       (deep 3m leg)
            or (vol63 >= 0.40 and mom1 <= -0.03)   (vol spike + red month)
            or (dd252 <= -0.20 and mom3 <= -0.05)  (deep DD + weak tape)
    risk-off : mom6 <= 0                           (the regime6m gate
                                                   convention: SET
                                                   trailing-6m <= 0)
    risk-on  : mom6 > 0 and mom12 > 0
               and h252 >= 0.50                    (DFA Hurst above the
                                                   random-walk midpoint —
                                                   persistence confirmed)
               and vol63 < 0.35                    (not a fragile rally)
    chop     : everything else (mom6 > 0 but the
               confirmation legs fail — early recovery /
               low-persistence / elevated vol)

Features (all causal, sampled at month-end):
  mom1/mom3/mom6/mom12 : compound return over trailing 1/3/6/12
                         month-end closes of set.csv (raw close —
                         same convention as the sector regime6m gate)
  vol63                : std of last 63 daily close-to-close returns
                         x sqrt(252), annualized
  dd252                : month-end close / trailing-252-obs max - 1
  h126 / h252          : DFA Hurst exponent (hurst.py rolling_hurst,
                         methods=('dfa',)) on daily log returns of
                         the SET close; h_dfa is the calibrated
                         estimator per the OPS-2476 report

Thresholds were set from regime semantics and feature-tail inspection
(~1-5% tails of the 2005+ month-end distribution), NOT tuned on
strategy outcomes. Label sanity vs the stress-episode catalog's
expected_regime_labels is reported in the JSON artifact.

Timing: label decided at month-end t governs days (t, next ME]. The
daily series emits the label in effect on each date (latest month-end
STRICTLY before that date — the month-end day's own close-to-close
return was earned under the previous label).

Usage:
    python3 experiments/trading-strategy-eval/regime_map.py \
        --data experiments/gold-thb-usd-causality/data \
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
DEFAULT_DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"
DEFAULT_OUT = (REPO / "docs" / "reports" / "trading-strategy-eval" /
               "meta-policy")
CATALOG = HERE / "stress-episodes.json"

SCHEMA = "meta-regime-map/v1"
REGIME_ID = "meta-regime-map-v1"

# ---- frozen rule parameters (registered BEFORE scoring) -------------
P = {
    "crisis_mom1": -0.10,
    "crisis_mom3": -0.18,
    "crisis_vol63": 0.40,
    "crisis_vol_mom1": -0.03,
    "crisis_dd252": -0.20,
    "crisis_dd_mom3": -0.05,
    "risk_on_h252": 0.50,
    "risk_on_vol63": 0.35,
}
LABELS = ["risk-on", "risk-off", "chop", "crisis"]


def _load_hurst():
    spec = importlib.util.spec_from_file_location(
        "hurst", HERE / "hurst.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def classify(r: pd.Series) -> str:
    """Frozen meta-regime-map-v1 decision tree (see module docstring)."""
    if (r["mom1"] <= P["crisis_mom1"]
            or r["mom3"] <= P["crisis_mom3"]
            or (r["vol63"] >= P["crisis_vol63"]
                and r["mom1"] <= P["crisis_vol_mom1"])
            or (r["dd252"] <= P["crisis_dd252"]
                and r["mom3"] <= P["crisis_dd_mom3"])):
        return "crisis"
    if r["mom6"] <= 0:
        return "risk-off"
    if (r["mom12"] > 0 and r["h252"] >= P["risk_on_h252"]
            and r["vol63"] < P["risk_on_vol63"]):
        return "risk-on"
    return "chop"


def build(data: Path, start: str = "2005-01-01") -> tuple[
        pd.DataFrame, pd.DataFrame]:
    """Return (monthly feature+label frame, daily regime-label frame)."""
    px = pd.read_csv(data / "set.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    px = px[~px.index.duplicated(keep="last")]

    hurst = _load_hurst()
    h = hurst.rolling_hurst(px, window=252, methods=("dfa",))[
        "h_dfa"]
    h126 = hurst.rolling_hurst(px, window=126, methods=("dfa",))[
        "h_dfa"]

    me = px.resample("ME").last().dropna()
    feat = pd.DataFrame({
        "mom1": me.pct_change(1),
        "mom3": me.pct_change(3),
        "mom6": me.pct_change(6),
        "mom12": me.pct_change(12),
        "vol63": (px.pct_change().rolling(63).std()
                  * np.sqrt(252)).reindex(me.index, method="ffill"),
        "dd252": (px / px.rolling(252, min_periods=126).max() - 1)
        .reindex(me.index, method="ffill"),
        "h126": h126.reindex(me.index, method="ffill"),
        "h252": h.reindex(me.index, method="ffill"),
    })
    feat = feat[feat.index >= pd.Timestamp(start)]
    feat["regime"] = [classify(r) for _, r in feat.iterrows()]
    feat.index.name = "month_end"

    # daily series: label decided at latest month-end STRICTLY before d
    mes = feat.index
    daily = pd.DataFrame({"date": px.index})
    pos = np.searchsorted(mes.values, px.index.values, side="left") - 1
    lab = np.where(pos >= 0, feat["regime"].values[np.clip(pos, 0, None)],
                   "unlabeled")
    daily["regime"] = lab
    return feat, daily.set_index("date")


def episode_coverage(feat: pd.DataFrame) -> dict:
    """Which catalog-expected labels appear inside each episode's
    month-end span (labels decided inside the window)."""
    if not CATALOG.exists():
        return {"note": f"catalog missing: {CATALOG}"}
    cat = json.loads(CATALOG.read_text())
    out = {}
    for ep in cat["episodes"]:
        st, en = pd.Timestamp(ep["window"]["start"]), \
            pd.Timestamp(ep["window"]["end"])
        w = feat[(feat.index >= st) & (feat.index <= en)]
        got = sorted(set(w["regime"]))
        want = set(ep.get("expected_regime_labels") or [])
        out[ep["id"]] = {
            "expected": sorted(want),
            "observed": got,
            "missing": sorted(want - set(got)),
            "n_month_ends": int(len(w)),
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--start", default="2005-01-01")
    a = ap.parse_args()

    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    feat, daily = build(data, a.start)
    feat_out = feat.reset_index()
    feat_out.to_csv(out / "regime-map-v1-monthly.csv", index=False)
    daily.to_csv(out / "regime-map-v1-daily.csv")

    counts = feat["regime"].value_counts().to_dict()
    art = {
        "schema_version": SCHEMA,
        "regime_id": REGIME_ID,
        "card": "trading-meta-policy-chess-layer",
        "phase": 1,
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "frozen": True,
        "rule": {
            "text": ("crisis: mom1<=-0.10 | mom3<=-0.18 | "
                     "(vol63>=0.40 & mom1<=-0.03) | "
                     "(dd252<=-0.20 & mom3<=-0.05); "
                     "elif mom6<=0 -> risk-off; "
                     "elif mom12>0 & h252>=0.50 & vol63<0.35 -> risk-on; "
                     "else chop"),
            "params": P,
            "labels": LABELS,
            "granularity": "monthly (label at month-end governs next "
                           "month)",
            "features": {
                "mom1/3/6/12": "SET close compound return over trailing "
                               "1/3/6/12 month-end closes (raw price, "
                               "regime6m convention)",
                "vol63": "63d daily-return std x sqrt(252)",
                "dd252": "close / 252-obs rolling max - 1",
                "h126/h252": "DFA Hurst (hurst.py) on daily log "
                             "returns; h_dfa calibrated estimator",
            },
            "threshold_provenance": "set from regime semantics + "
                                    "feature-tail inspection "
                                    "(2005+ month-end distribution), "
                                    "NOT tuned on strategy outcomes",
        },
        "label_counts": counts,
        "window": [str(feat.index[0].date()),
                   str(feat.index[-1].date())],
        "n_month_ends": int(len(feat)),
        "episode_coverage": episode_coverage(feat),
        "files": {
            "monthly": "regime-map-v1-monthly.csv",
            "daily": "regime-map-v1-daily.csv",
        },
    }
    (out / "regime-map-v1.json").write_text(
        json.dumps(art, indent=1) + "\n")

    lines = [
        "# Meta-policy regime map v1 — frozen monthly labels",
        "",
        f"Card `trading-meta-policy-chess-layer` phase 1 "
        f"({art['generated_at'][:10]}). Schema `{SCHEMA}`, id "
        f"`{REGIME_ID}` — registered in strategy-registry.json before "
        "any switching rule is scored.",
        "",
        "## Frozen rule",
        "",
        "```",
        art["rule"]["text"],
        "```",
        "",
        f"Labels over {art['window'][0]} -> {art['window'][1]} "
        f"({art['n_month_ends']} month-ends): "
        + ", ".join(f"{k}={v}" for k, v in
                    sorted(counts.items(), key=lambda x: -x[1])),
        "",
        "## Episode coverage vs stress-catalog expectations",
        "",
        "| episode | expected | observed | missing |",
        "|---|---|---|---|",
    ]
    for eid, c in art["episode_coverage"].items():
        lines.append(f"| {eid} | {','.join(c['expected'])} | "
                     f"{','.join(c['observed'])} | "
                     f"{','.join(c['missing']) or '—'} |")
    (out / "regime-map-v1.md").write_text("\n".join(lines) + "\n")

    print(json.dumps({"counts": counts,
                      "window": art["window"]}, indent=1))
    print(f"wrote {out}/regime-map-v1.*", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
