"""Weekly-hole guard tests (card xau-fx-weekday-coverage-guard).

collect.py's merge_series runs weekly_hole_check after writing: a
Mon-Fri weekday the series normally trades (learned from ~26 ISO
weeks older than the trailing 8) missing in >=4 consecutive of those
weeks — while sibling weekdays are present — prints a stderr WARN.
Weekend bars are out of scope (sporadic session artifacts).
"""
import datetime as dt
import importlib.util
import io
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "experiments/gold-thb-usd-causality/collect.py"

spec = importlib.util.spec_from_file_location("collect", SCRIPT)
collect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collect)

FRI = 4  # date.weekday(): Mon=0 .. Fri=4


def monday_of(weeks_ago):
    """Monday of the ISO week `weeks_ago` before the current one
    (1 = last complete ISO week)."""
    today = dt.date.today()
    return (today - dt.timedelta(days=today.weekday())
            - dt.timedelta(weeks=weeks_ago))


def fx_rows(complete_weeks=40, hole=(), hole_weekday=FRI):
    """Mon-Fri bars for `complete_weeks` ISO weeks back from last
    week, minus `hole_weekday` in the ISO weeks listed in `hole`
    (values are weeks_ago: 1 = most recent complete week)."""
    rows = {}
    for w in range(complete_weeks, 0, -1):
        monday = monday_of(w)
        for i in range(5):
            d = monday + dt.timedelta(days=i)
            if w in hole and d.weekday() == hole_weekday:
                continue
            rows[d.isoformat()] = ["1.0"]
    # current (incomplete) ISO week — the guard ignores it, but real
    # files always carry it
    monday = monday_of(0)
    for i in range(5):
        rows[(monday + dt.timedelta(days=i)).isoformat()] = ["1.0"]
    return rows


def check(rows):
    buf = io.StringIO()
    with redirect_stderr(buf):
        collect.weekly_hole_check("synthetic.csv", rows)
    return buf.getvalue()


def test_weekly_hole_warns():
    # every Friday missing for the last 6 complete weeks — the
    # 2026-08-28..10-23 FX hole class
    err = check(fx_rows(hole={1, 2, 3, 4, 5, 6}))
    assert "weekly hole suspect" in err
    assert "Fri" in err


def test_holiday_week_tolerated():
    # one isolated missing Friday (Thanksgiving-style) — below the
    # 4-consecutive-week threshold
    err = check(fx_rows(hole={1}))
    assert "weekly hole suspect" not in err
    # two consecutive (Christmas + New Year style) still quiet
    err = check(fx_rows(hole={1, 2}))
    assert "weekly hole suspect" not in err


def test_clean_series_quiet():
    err = check(fx_rows())
    assert "weekly hole suspect" not in err


def test_monday_only_series_quiet():
    # a weekly-cadence series: only Mondays for 40 weeks — baseline
    # learns Mon as the only expected weekday, so nothing warns
    rows = {}
    for w in range(40, 0, -1):
        rows[monday_of(w).isoformat()] = ["1.0"]
    err = check(rows)
    assert "weekly hole suspect" not in err


def test_short_history_skips():
    # fewer than trail+baseline_min weeks — guard stays silent rather
    # than guessing a pattern
    err = check(fx_rows(complete_weeks=10))
    assert "weekly hole suspect" not in err
