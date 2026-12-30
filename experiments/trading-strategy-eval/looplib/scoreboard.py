from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import pandas as pd
import shadow_alerts as sa  # noqa: E402
sw = sa.sw
from .regime import _close_series
from .util import _now_iso


# Benchmark series per strategy for scoreboard excess-return math.
# None -> no benchmark comparison (selection/monitor strategies).
BENCH_CSV = {
    "mai-dual-momentum": "mai.csv",
    "neglect-liquidity": "set100.csv",
    "liquidity-gated-momentum": "set100.csv",
    "sector-mom12": "set.csv",
    "sector-mom12-ls": "set.csv",
    "set-daily-gainer-ls": "set.csv",
    "vi-quality-value": None,
    "session-intraday": None,
    # multi-leg index signal — no single benchmark; per-leg episodes
    # score net-of-cost without a bench overlay
    "trend-donchian-index": None,
}

# exit_reason -> (outcome class, attribution note) for the scoreboard.
ATTRIBUTION = {
    "rebalance-drop": ("signal", "signal exit per frozen rules"),
    "sma200/momentum-exit": ("signal", "signal exit per frozen rules"),
    "strategy-retired": ("invalidated", "administrative retire — "
                                    "unscored tombstone"),
    "missing-close": ("invalidated", "unmarkable series — data gap"),
    "regime-flip": ("regime-flip", "position flattened by regime gate"),
    "donchian-low-break": ("signal", "signal exit per frozen "
                                      "Donchian rules"),
}


# --- scoreboard ---------------------------------------------------------------------

def _bench_ret_pct(bench: pd.Series, entry_d, exit_d) -> float | None:
    try:
        b = bench.dropna()
        e = b.asof(pd.Timestamp(entry_d))
        x = b.asof(pd.Timestamp(exit_d))
        if e is None or x is None or float(e) <= 0:
            return None
        return (float(x) / float(e) - 1) * 100
    except Exception:
        return None


def _bench_series(data_dir: Path, sid: str):
    csv_name = BENCH_CSV.get(sid)
    if not csv_name:
        return None
    p = Path(data_dir) / csv_name
    if not p.exists():
        return None
    try:
        return _close_series(p)
    except Exception:
        return None


def outcome_class(rec: dict) -> tuple[str, str]:
    """(open|hit|miss|invalidated, attribution) for a folded position."""
    if rec.get("status") == "open":
        return "open", "—"
    out = rec.get("outcome") or {}
    reason = str(out.get("exit_reason") or "")
    cls, why = ATTRIBUTION.get(reason, ("signal", "signal exit"))
    net = out.get("actual_net_return_pct")
    if cls == "invalidated" or net is None:
        return "invalidated", why if cls == "invalidated" \
            else "unscored outcome"
    return ("hit" if float(net) > 0 else "miss"), why


def compute_scoreboard(records: list[dict], data_dir: Path) -> dict:
    """Per-strategy scoreboard from the folded journal.

    hit rate / mean net over CLOSED episodes; bench-relative excess uses
    the strategy's benchmark series over the same entry->exit window,
    cost-adjusted at the same 0.15%/side convention so the comparison is
    net-vs-net."""
    folded = sa._fold_journal(records)
    bench_cache: dict[str, pd.Series | None] = {}
    per: dict[str, dict] = {}
    for r in folded:
        if r.get("kind") not in ("entry", "exit", "position"):
            continue
        sid = r.get("strategy_id") or "?"
        st = per.setdefault(sid, {"god": r.get("god"), "closed": 0,
                                  "open": 0, "hits": 0, "misses": 0,
                                  "invalidated": 0, "net_sum": 0.0,
                                  "bench_sum": 0.0, "n_bench": 0,
                                  "attr": {}})
        cls, attr = outcome_class(r)
        st["attr"][attr] = st["attr"].get(attr, 0) + 1
        if cls == "open":
            st["open"] += 1
            continue
        st["closed"] += 1
        if cls == "hit":
            st["hits"] += 1
        elif cls == "miss":
            st["misses"] += 1
        else:
            st["invalidated"] += 1
        out = r.get("outcome") or {}
        net = out.get("actual_net_return_pct")
        if net is None:
            continue
        st["net_sum"] += float(net)
        st["n_net"] = st.get("n_net", 0) + 1
        if sid not in bench_cache:
            bench_cache[sid] = _bench_series(data_dir, sid)
        bench = bench_cache[sid]
        if bench is not None:
            bg = _bench_ret_pct(bench, out.get("entry_date"),
                                out.get("exit_date"))
            if bg is not None:
                b = ((1 + bg / 100) * (1 - sw.COST_BASKET) ** 2
                     - 1) * 100
                st["bench_sum"] += b
                st["n_bench"] += 1
    for sid, st in per.items():
        n = st.get("n_net", 0)
        st["hit_rate_pct"] = round(st["hits"] / n * 100, 1) if n else None
        st["mean_net_pct"] = round(st["net_sum"] / n, 3) if n else None
        st["mean_bench_net_pct"] = round(
            st["bench_sum"] / st["n_bench"], 3) if st["n_bench"] else None
        st["excess_mean_pp"] = round(
            st["mean_net_pct"] - st["mean_bench_net_pct"], 3) \
            if st["mean_net_pct"] is not None and \
            st["mean_bench_net_pct"] is not None else None
        for k in ("net_sum", "bench_sum", "n_net", "n_bench"):
            st.pop(k, None)
    return {"as_of": _now_iso(), "strategies": per}
