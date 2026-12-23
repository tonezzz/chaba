#!/usr/bin/env python3
"""Shared purged/embargoed walk-forward harness for book-level strategy
sims (card edge-exhaust-gate-4-tooling-shared-purge-ca0dc8, edge-exhaust
program gate 4; TRL stage-5 STRESS metric path ``walk_forward`` per
docs/ssot/trading-lifecycle.yml).

Before this module the walk-forward half of gate 4 existed only as
copy-pasted research code:

  * experiments/gold-thb-usd-causality/research/mai_dual_mom_edge_exhaust.py
    task_walkforward — trailing-5y select -> next-1y test, argmax
    (train Sharpe, train ret), cost held fixed, continuous stitched sim
    via a param_at(date) schedule.
  * experiments/gold-thb-usd-causality/research/mom6_pit_stress.py
    task 3 — trailing-3y select -> next-1y test, argmax train
    total_ret, per-fold fresh sims.

Both are "train ends the day before test starts" — disjoint windows but
no explicit purge/embargo. This module generalizes that proven pattern:
each study plugs in its own parameter-selection callback (the grid) and
its own book sim; the harness owns fold geometry, purge/embargo
enforcement, label-overlap verification, and the standard metrics
block.

Design notes (deliberate choices, see
reports/edge-exhaust/walkforward-harness-2026-12-19.md):

* Purge is expressed as a boundary gap: the last usable train date must
  sit ``purge`` (+ ``embargo``) before the test start. For daily book
  sims whose labels look forward ``label_horizon`` bars, that is exactly
  the Lopez de Prado purge — no training label interval
  ``(d, d + horizon]`` may intersect the test window. The harness
  VERIFIES the invariant per fold in index space (works for mixed
  obs/calendar units), it does not merely compare config numbers.
* ``purge`` and ``embargo`` are gap specs: int = observations on the
  provided date index (trading days — the natural unit for label
  horizons), datetime.timedelta = calendar days, str "Nd"/"Nw"/"Ny"
  calendar or bare "N" = obs.
* Embargo is applied on BOTH sides of every test window: it extends the
  pre-test separation beyond purge, AND the interval
  ``(test_end, test_end + embargo]`` of every prior fold is carved out
  of later folds' train intervals (de Prado post-test embargo; usually
  vacuous under purge >= horizon but enforced regardless).
* train_span=None gives an expanding window (all history before the
  boundary); otherwise a trailing window of train_span obs/calendar.
* Folds tile the eval range: test windows of test_span stepping step
  (default step = test_span -> contiguous, non-overlapping). Pass
  eval_start to anchor the grid (e.g. first Jan-1 for calendar-year
  tests like the reference impls); otherwise folds begin at the first
  date with a full train window.

Callbacks:

  select_params(fold) -> params            # or (params, aux_dict)
  run_test(params, fold) -> metrics_dict   # JSON-serializable

``fold`` is a FoldSpec: test_start/test_end dates, train_intervals
(list of (start, end) inclusive date pairs after purge+embargo
carve-outs), plus .train_dates()/.test_dates() helpers against the
study calendar. fold.params / fold.test / fold.baseline_test are filled
by the harness as it runs.

TRL integration::

  result = run_walk_forward(...)
  artifact["metrics"].update(result.stage5_metrics())   # metrics.walk_forward
  result.write_json("docs/reports/<study>")              # JSON artifact

Stdlib only — no pandas/numpy needed. Studies pass their trading
calendar as an iterable of date/datetime/ISO-str (e.g.
``df.index.date`` or ``[d.date() for d in df.index]``).

Usage as a library::

  from walkforward_purged import run_walk_forward

  def select(fold):
      best, best_score = None, -inf
      for k in GRID:
          m = sim(train_dates(fold), k)          # study's book sim
          if score(m) > best_score: best, best_score = k, score(m)
      return best

  def run_test(params, fold):
      return sim(test_dates(fold), params)       # -> {"sharpe":..,...}

  res = run_walk_forward(dates=cal, train_span="5y", test_span="1y",
                         purge=126, embargo=5, label_horizon=126,
                         eval_start="2021-01-01",
                         select_params=select, run_test=run_test,
                         baseline_params=CANON, label="my-study")
"""
from __future__ import annotations

import bisect
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

SCHEMA_VERSION = "walkforward-purged/v1"
_DAYS_PER_YEAR = 365.25


class PurgeViolation(ValueError):
    """Raised when purge+embargo cannot cover the declared label
    horizon — i.e. a training label interval could reach the test
    window. Increase ``purge`` (or ``embargo``) or fix
    ``label_horizon``."""


# ---------------------------------------------------------------------------
# date / span plumbing (stdlib only)
# ---------------------------------------------------------------------------

def _to_date(x) -> date:
    """Normalize date-ish input to datetime.date.

    Accepts datetime.date/datetime (pandas Timestamp is a datetime
    subclass), ISO strings, numpy.datetime64 (via str), and objects
    with to_pydatetime() (e.g. pandas NaT-safe paths handled by caller).
    """
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    if hasattr(x, "to_pydatetime"):
        try:
            return x.to_pydatetime().date()
        except Exception:
            pass
    return date.fromisoformat(str(x)[:10])


def norm_dates(dates) -> list:
    """Sorted unique list[date] from any iterable of date-ish values."""
    out = sorted({_to_date(d) for d in dates})
    if not out:
        raise ValueError("dates calendar is empty")
    return out


_SPAN_RE = re.compile(r"^\s*(\d+)\s*([dwmy]?)\s*$", re.IGNORECASE)


def _span_parts(spec, name):
    """Parse a span/gap spec -> (obs:int|None, cal:timedelta|None).

    int N        -> N observations on the provided date index
    timedelta    -> calendar days
    "Nd"/"Nw"/"Nm"/"Ny" -> N days / weeks / ~months / years calendar
    bare "N"     -> N observations
    None         -> (None, None)  (expanding window; train_span only)
    """
    if spec is None:
        return (None, None)
    if isinstance(spec, bool):
        raise TypeError(f"{name}: bool is not a span")
    if isinstance(spec, int):
        if spec < 0:
            raise ValueError(f"{name}: must be >= 0, got {spec}")
        return (spec, timedelta(0))
    if isinstance(spec, timedelta):
        if spec < timedelta(0):
            raise ValueError(f"{name}: must be >= 0")
        return (0, spec)
    if isinstance(spec, str):
        m = _SPAN_RE.match(spec)
        if not m:
            raise ValueError(f"{name}: cannot parse span {spec!r} "
                             "(use int obs, timedelta, or 'Nd'/'Nw'/'Ny')")
        n = int(m.group(1))
        unit = (m.group(2) or "").lower()
        if unit == "":
            return (n, timedelta(0))
        mult = {"d": 1, "w": 7, "m": 30.4375, "y": _DAYS_PER_YEAR}[unit]
        return (0, timedelta(days=n * mult))
    raise TypeError(f"{name}: unsupported span type {type(spec).__name__}")


# ---------------------------------------------------------------------------
# fold spec
# ---------------------------------------------------------------------------

@dataclass
class FoldSpec:
    """One walk-forward fold handed to the study callbacks.

    Date fields are datetime.date. train_intervals are inclusive
    (start, end) pairs AFTER purge/embargo carve-outs — normally a
    single trailing window; embargo zones can split it. ``calendar``
    is the full study calendar (internal, not serialized).
    """
    fold: int
    test_start: date
    test_end: date
    test_truncated: bool
    train_intervals: tuple
    train_window: tuple
    calendar: tuple = field(default=(), repr=False, compare=False)
    params: object = None
    select_info: dict = None
    test: dict = None
    baseline_test: dict = None

    def _between(self, lo, hi):
        cal = self.calendar
        a = bisect.bisect_left(cal, lo)
        b = bisect.bisect_right(cal, hi)
        return list(cal[a:b])

    def train_dates(self):
        """All calendar dates inside the allowed train intervals."""
        out = []
        for lo, hi in self.train_intervals:
            out.extend(self._between(lo, hi))
        return out

    def test_dates(self):
        return self._between(self.test_start, self.test_end)

    def to_dict(self):
        return {
            "fold": self.fold,
            "test_window": [self.test_start.isoformat(),
                            self.test_end.isoformat()],
            "test_truncated": self.test_truncated,
            "train_window": ([w.isoformat() for w in self.train_window]
                             if self.train_window else None),
            "train_intervals": [[a.isoformat(), b.isoformat()]
                                for a, b in self.train_intervals],
            "params": self.params,
            "select_info": self.select_info,
            "test_metrics": self.test,
            "baseline_test_metrics": self.baseline_test,
        }


# ---------------------------------------------------------------------------
# harness
# ---------------------------------------------------------------------------

def _window_end_pos(D, i, span):
    """Last index position covered by a test window starting at pos i.
    Returns (pos, truncated)."""
    n = len(D)
    obs, cal = span
    if obs:
        j = i + obs - 1
        return (min(j, n - 1), j >= n)
    if cal:
        bound = D[i] + cal
        j = bisect.bisect_left(D, bound) - 1
        j = min(max(j, i), n - 1)
        # truncated if the last calendar date is still < bound - 1 day
        truncated = D[-1] < bound - timedelta(days=1)
        return (j, truncated)
    raise ValueError("test_span must be > 0")


def _next_start_pos(D, i, step):
    """Position of the next fold's test_start."""
    obs, cal = step
    if obs:
        return i + obs
    if cal:
        return bisect.bisect_left(D, D[i] + cal)
    raise ValueError("step must be > 0")


def _train_end_pos(D, i, purge_obs, purge_cal, emb_obs, emb_cal):
    """Latest index position usable for training before test pos i —
    purge + embargo separation applied. obs gaps count index
    observations strictly between train end and test start; cal gaps
    require train_end_date <= test_start - cal days. Mixed units take
    the more conservative (further-back) bound."""
    pos = i - 1
    obs_gap = purge_obs + emb_obs
    if obs_gap:
        pos = min(pos, i - 1 - obs_gap)
    cal_gap = purge_cal + emb_cal
    if cal_gap:
        bound = D[i] - cal_gap
        pos = min(pos, bisect.bisect_right(D, bound) - 1)
    return pos


def _label_overlap_ok(D, train_end_pos, test_start_pos, horizon):
    """True iff no training label interval can reach the test window.

    obs horizon h: label of train pos p spans forward h observations,
    so need p + h < test_start_pos for the last train pos.
    cal horizon c: label of date d ends at d + c; need
    D[train_end] + c < D[test_start] (strict — touching is not
    overlap)."""
    if horizon is None:
        return True
    h_obs, h_cal = horizon
    if h_obs:
        return train_end_pos + h_obs < test_start_pos
    if h_cal:
        return D[train_end_pos] + h_cal < D[test_start_pos]
    return True  # horizon = 0 -> adjacent labels never overlap


def _train_lo_pos(D, train_end_pos, train_span):
    """First position of the trailing/expanding train window ending at
    train_end_pos (inclusive)."""
    if train_span is None:
        return 0
    obs, cal = train_span
    if obs:
        return max(0, train_end_pos - obs + 1)
    if cal:
        bound = D[train_end_pos] - cal + timedelta(days=1)
        return max(0, bisect.bisect_left(D, bound))
    raise ValueError("train_span must be > 0 or None (expanding)")


def _embargo_zones(D, prior_test_end_positions, emb_obs, emb_cal):
    """Inclusive position intervals (te+1 .. te+embargo) after each
    prior test window — de Prado post-test embargo, subtracted from
    later folds' train sets."""
    zones = []
    n = len(D)
    for te in prior_test_end_positions:
        z0 = te + 1
        if z0 >= n:
            continue
        if emb_obs:
            z1 = min(te + emb_obs, n - 1)
        else:
            z1 = min(bisect.bisect_right(D, D[te] + emb_cal) - 1, n - 1)
        if z1 >= z0:
            zones.append((z0, z1))
    # merge overlaps
    zones.sort()
    merged = []
    for z0, z1 in zones:
        if merged and z0 <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], z1))
        else:
            merged.append((z0, z1))
    return merged


def _subtract_zones(intervals, zones):
    """Subtract inclusive position zones from inclusive position
    intervals -> list of (p0, p1)."""
    out = list(intervals)
    for z0, z1 in zones:
        nxt = []
        for a, b in out:
            if z1 < a or z0 > b:
                nxt.append((a, b))
                continue
            if a < z0:
                nxt.append((a, z0 - 1))
            if z1 < b:
                nxt.append((z1 + 1, b))
        out = nxt
    return out


def _param_key(params):
    try:
        return json.dumps(params, sort_keys=True, default=str)
    except Exception:
        return str(params)


def _default_oos_aggregate(folds):
    """Generic OOS summary: per numeric top-level key in fold.test,
    mean/min/max across folds (only keys present in every fold)."""
    tests = [f.test for f in folds if isinstance(f.test, dict)]
    out = {"n_folds_with_metrics": len(tests)}
    if not tests:
        return out
    keys = set(tests[0])
    for t in tests[1:]:
        keys &= set(t)
    numeric = [k for k in sorted(keys)
               if all(isinstance(t.get(k), (int, float))
                      and not isinstance(t.get(k), bool) for t in tests)]
    for k in numeric:
        vals = [float(t[k]) for t in tests]
        out[f"mean_{k}"] = round(sum(vals) / len(vals), 6)
        out[f"min_{k}"] = round(min(vals), 6)
        out[f"max_{k}"] = round(max(vals), 6)
    out["_note"] = ("unweighted mean/min/max across per-fold test "
                    "metrics; for stitched equity use aggregate_fn or "
                    "the study's own continuous sim")
    return out


def _wf_vs_fixed(folds):
    """Selected-params vs fixed-baseline comparison over fold.test."""
    pairs = [(f.test, f.baseline_test) for f in folds
             if isinstance(f.test, dict)
             and isinstance(f.baseline_test, dict)]
    if not pairs:
        return None
    keys = set(pairs[0][0]) & set(pairs[0][1])
    for t, b in pairs[1:]:
        keys &= set(t) & set(b)
    numeric = [k for k in sorted(keys)
               if all(isinstance(t.get(k), (int, float))
                      and not isinstance(t.get(k), bool)
                      and isinstance(b.get(k), (int, float))
                      and not isinstance(b.get(k), bool)
                      for t, b in pairs)]
    out = {"n_folds_compared": len(pairs),
           "folds_pick_differs": sum(
               1 for f in folds
               if _param_key(getattr(f, "params", None))
               != _param_key(getattr(f, "_baseline_params", None)))}
    for k in numeric:
        diffs = [float(t[k]) - float(b[k]) for t, b in pairs]
        out[f"mean_excess_{k}"] = round(sum(diffs) / len(diffs), 6)
    return out


def run_walk_forward(dates, *, select_params, run_test,
                     train_span, test_span, step=None,
                     purge=0, embargo=0, label_horizon=None,
                     eval_start=None, eval_end=None,
                     baseline_params=None, aggregate_fn=None,
                     label="walkforward", allow_unverified_purge=False):
    """Run a purged/embargoed rolling walk-forward.

    dates           sorted-or-unsorted iterable of the study's full
                    trading calendar (date/datetime/ISO-str/pandas).
    select_params   fn(fold: FoldSpec) -> params | (params, aux_dict)
    run_test        fn(params, fold: FoldSpec) -> metrics dict
    train_span      int obs | timedelta | "Nd"/"Nw"/"Ny" | None=expanding
    test_span       same units; must be > 0
    step            spacing between test_start dates; default = test_span
    purge           train/test separation; must cover label_horizon
                    (verified per fold — PurgeViolation otherwise)
    embargo         extra separation beyond purge + post-test embargo
                    zones carved from later folds' train sets
    label_horizon   max forward label span (int obs | timedelta | str);
                    None -> purge adequacy recorded as unverified
    eval_start/end  anchor/clip the fold grid (date-ish or None)
    baseline_params fixed canonical params evaluated on the same test
                    windows via run_test (wf_vs_fixed block)
    aggregate_fn    fn(folds) -> dict replacing the default OOS
                    cross-fold mean/min/max summary
    label           study slug used in artifacts/warnings
    """
    if select_params is None or run_test is None:
        raise ValueError("select_params and run_test are required")
    D = tuple(norm_dates(dates))
    n = len(D)
    train_obs, train_cal = _span_parts(train_span, "train_span") \
        if train_span is not None else (None, None)
    test_obs, test_cal = _span_parts(test_span, "test_span")
    step_obs, step_cal = _span_parts(
        step if step is not None else test_span, "step")
    purge_obs, purge_cal = _span_parts(purge, "purge")
    emb_obs, emb_cal = _span_parts(embargo, "embargo")
    hor_obs, hor_cal = _span_parts(label_horizon, "label_horizon") \
        if label_horizon is not None else (0, timedelta(0))
    horizon = (hor_obs, hor_cal) if label_horizon is not None else None
    if not (test_obs or test_cal):
        raise ValueError("test_span must be > 0")
    if not (step_obs or step_cal):
        raise ValueError("step must be > 0")
    if train_span is not None and not (train_obs or train_cal):
        raise ValueError("train_span must be > 0 or None (expanding)")

    eval_lo = _to_date(eval_start) if eval_start is not None else None
    eval_hi = _to_date(eval_end) if eval_end is not None else D[-1]

    warnings = []
    if horizon is None:
        msg = ("label_horizon not declared — purge adequacy is "
               "UNVERIFIED for this run (set label_horizon to the max "
               "forward label span to enforce no-overlap)")
        warnings.append(msg)
        if not allow_unverified_purge:
            # still run, but make the caveat loud in the artifact
            pass

    # config-level friendly check when units are comparable — the
    # train/test separation is purge+embargo combined; the per-fold
    # _label_overlap_ok check below is the authoritative invariant and
    # also covers mixed obs/calendar units.
    if horizon is not None:
        if hor_obs and (purge_obs + emb_obs) < hor_obs:
            raise PurgeViolation(
                f"{label}: train/test gap "
                f"{purge_obs + emb_obs} obs (purge+embargo) < "
                f"label_horizon={hor_obs} obs — training labels could "
                "reach the test window; increase purge/embargo")
        if hor_cal and (purge_cal + emb_cal) < hor_cal:
            raise PurgeViolation(
                f"{label}: train/test gap {purge_cal + emb_cal} < "
                f"label_horizon={hor_cal} — increase purge/embargo")

    train_span_t = ((train_obs, train_cal)
                    if train_span is not None else None)
    test_span_t = (test_obs, test_cal)
    step_t = (step_obs, step_cal)

    folds = []
    skipped_no_train = 0
    skipped_ranges = []
    prior_te_positions = []
    i = 0
    while i < n:
        ts = D[i]
        if ts > eval_hi:
            break
        if eval_lo is not None and ts < eval_lo:
            # jump to first candidate >= eval_lo for speed
            i = bisect.bisect_left(D, eval_lo)
            continue
        te_pos, truncated = _window_end_pos(D, i, test_span_t)
        te = D[te_pos]
        if te > eval_hi:
            break
        tp1 = _train_end_pos(D, i, purge_obs, purge_cal,
                             emb_obs, emb_cal)
        tp0 = (_train_lo_pos(D, tp1, train_span_t)
               if tp1 >= 0 else -1)
        zones = _embargo_zones(D, prior_te_positions, emb_obs, emb_cal)
        pos_intervals = _subtract_zones([(tp0, tp1)], zones) \
            if tp1 >= tp0 >= 0 else []

        if not pos_intervals:
            skipped_no_train += 1
            if len(skipped_ranges) < 3:
                skipped_ranges.append([ts.isoformat(), te.isoformat()])
            prior_te_positions.append(te_pos)
            i = _next_start_pos(D, i, step_t)
            continue

        # the real invariant: no train label reaches the test window
        if horizon is not None and not _label_overlap_ok(
                D, tp1, i, horizon):
            raise PurgeViolation(
                f"{label} fold@{ts.isoformat()}: last train date "
                f"{D[tp1].isoformat()} + label_horizon reaches test "
                f"start {ts.isoformat()} — increase purge/embargo")

        fold = FoldSpec(
            fold=len(folds),
            test_start=ts, test_end=te, test_truncated=truncated,
            train_intervals=tuple((D[a], D[b]) for a, b in pos_intervals),
            train_window=(D[pos_intervals[0][0]], D[pos_intervals[-1][1]]),
            calendar=D)
        sel = select_params(fold)
        if isinstance(sel, tuple) and len(sel) == 2 \
                and isinstance(sel[1], dict):
            fold.params, fold.select_info = sel
        else:
            fold.params = sel
        fold.test = run_test(fold.params, fold)
        if baseline_params is not None:
            fold._baseline_params = baseline_params
            fold.baseline_test = run_test(baseline_params, fold)
        folds.append(fold)
        prior_te_positions.append(te_pos)
        i = _next_start_pos(D, i, step_t)

    # aggregate
    freq = Counter(_param_key(f.params) for f in folds)
    param_freq = {k: v for k, v in freq.most_common()}
    try:
        oos = aggregate_fn(folds) if aggregate_fn else \
            _default_oos_aggregate(folds)
    except Exception as e:  # never let aggregation kill the run
        oos = {"error": f"{type(e).__name__}: {e}"}
    wf_fixed = _wf_vs_fixed(folds) if baseline_params is not None else None

    block = {
        "method": (
            "rolling-origin walk-forward, purged/embargoed "
            f"({SCHEMA_VERSION}): per fold, params selected on the "
            "trailing train window by the study's select_params "
            "callback, evaluated on the next test window by "
            "run_test; train/test separated by purge+embargo with "
            "per-fold label-overlap verification"),
        "label": label,
        "config": {
            "train_span": (None if train_span is None else str(train_span)),
            "test_span": str(test_span),
            "step": str(step if step is not None else test_span),
            "purge": str(purge),
            "embargo": str(embargo),
            "label_horizon": (None if label_horizon is None
                              else str(label_horizon)),
            "eval_window": [eval_lo.isoformat() if eval_lo else None,
                            eval_hi.isoformat()],
            "n_calendar_days": n,
        },
        "n_folds": len(folds),
        "skipped_folds_no_train": {
            "count": skipped_no_train,
            "first_ranges": skipped_ranges,
        },
        "folds": [f.to_dict() for f in folds],
        "param_selection_freq": param_freq,
        "oos": oos,
        "warnings": warnings,
    }
    if wf_fixed is not None:
        block["wf_vs_fixed"] = wf_fixed

    def _block():
        return block

    def _stage5():
        return {"walk_forward": block}

    def _to_dict():
        return {
            "schema_version": SCHEMA_VERSION,
            "label": label,
            "generated": datetime.now(timezone.utc)
            .isoformat(timespec="seconds").replace("+00:00", "Z"),
            "walk_forward": block,
        }

    def _write_json(out_dir, study=None, as_of=None):
        d = Path(out_dir)
        d.mkdir(parents=True, exist_ok=True)
        slug = study or label or "study"
        if isinstance(as_of, str):
            stamp = as_of.replace("-", "")
        else:
            stamp = (as_of or datetime.now(timezone.utc).date()) \
                .strftime("%Y%m%d")
        path = d / f"walkforward-{slug}-{stamp}.json"
        path.write_text(json.dumps(_to_dict(), indent=1, default=str)
                        + "\n")
        return path

    res = SimpleNamespace(
        label=label,
        folds=folds,
        warnings=warnings,
        n_skipped_no_train=skipped_no_train,
        block=_block,
        stage5_metrics=_stage5,
        to_dict=_to_dict,
        write_json=_write_json,
    )
    return res


def check_stage5_metrics(metrics):
    """Mirror of the TRL stage-5 gate check for the walk_forward path:
    returns (ok, detail). metrics is a stage artifact's metrics dict."""
    if not isinstance(metrics, dict):
        return False, "metrics is not an object"
    wf = metrics.get("walk_forward")
    if not isinstance(wf, dict) or not wf:
        return False, "metrics.walk_forward missing or empty"
    if not wf.get("n_folds"):
        return False, "metrics.walk_forward.n_folds is 0/missing"
    return True, f"walk_forward: {wf.get('n_folds')} folds"


# ---------------------------------------------------------------------------
# demo / smoke
# ---------------------------------------------------------------------------

def _demo():
    """Synthetic smoke run — no data files needed."""
    D = []
    d = date(2015, 1, 1)
    while d <= date(2026, 1, 1):
        if d.weekday() < 5:
            D.append(d)
        d += timedelta(days=1)

    def select(fold):
        # toy "grid": pick k in {1,2,3} maximizing a deterministic
        # pseudo-score over the train window length
        best, bs = None, -1e18
        for k in (1, 2, 3):
            nd = len(fold.train_dates())
            s = (nd % 97) * k + fold.fold
            if s > bs:
                best, bs = k, s
        return {"k": best}

    def run_test(params, fold):
        k = params["k"]
        n = len(fold.test_dates())
        return {"total_ret_pct": round(1.5 * k * n / 252, 3),
                "sharpe": round(0.4 * k, 3), "n_days": n}

    res = run_walk_forward(
        D, train_span="5y", test_span="1y", step="1y",
        purge=126, embargo=5, label_horizon=126,
        eval_start="2021-01-01",
        select_params=select, run_test=run_test,
        baseline_params={"k": 2}, label="demo")
    print(json.dumps(res.stage5_metrics(), indent=1, default=str))


if __name__ == "__main__":
    _demo()
