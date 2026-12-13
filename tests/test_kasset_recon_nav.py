"""kasset-recon daily-NAV consumption tests (card kasset-daily-nav-harvest).

The recon falls back to statement NAV when no kasset-nav/<FUND>.csv
series is present; when the harvest has run, order-ack units, switch
legs, STM redemption units and the daily mark all use trade/settle-date
offer/bid prices instead of month-statement NAV.
"""
import csv
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RECON = ROOT / "experiments/kasset-fund-recon/kasset-recon.py"


def load_recon():
    spec = importlib.util.spec_from_file_location("kasset_recon", RECON)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kr = load_recon()


def mk_series(rows):
    return {"dates": sorted(rows), "rows": rows}


@pytest.fixture
def nav_series():
    return {
        "K-FIXED-A": mk_series({
            "2025-09-30": (14.00, 14.01, 13.99),
            "2025-10-02": (14.10, 14.11, 14.09),
            "2025-10-31": (14.20, 14.21, 14.19),
        }),
        "K-WPBALANCED": mk_series({
            "2025-10-08": (10.00, 10.05, 9.98),
            "2025-12-29": (10.10, 10.15, 10.05),
            "2026-01-02": (10.20, 10.25, 10.15),
        }),
    }


def test_daily_nav_lookup(nav_series):
    # most recent published date <= target (weekend/holiday fallback)
    assert kr.daily_nav(nav_series, "K-FIXED-A", "2025-10-03", "bid") == 14.09
    assert kr.daily_nav(nav_series, "K-FIXED-A", "2025-10-02", "offer") == 14.11
    assert kr.daily_nav(nav_series, "K-FIXED-A", "2025-10-02") == 14.10
    assert kr.daily_nav(nav_series, "NOPE", "2025-10-02") is None
    assert kr.daily_nav(nav_series, "K-FIXED-A", "2020-01-01") is None
    assert kr.daily_nav(None, "K-FIXED-A", "2025-10-02") is None
    assert kr.daily_nav(nav_series, "K-FIXED-A", "") is None


def test_load_nav_series_prefers_live_dir(tmp_path, monkeypatch):
    live = tmp_path / "live" / "kasset-nav"
    repo = tmp_path / "repo" / "kasset-nav"
    for d, nav in ((live, "1.0"), (repo, "2.0")):
        d.mkdir(parents=True)
        with open(d / "K-FIXED-A.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "nav", "offer", "bid", "nav_total_thb"])
            w.writerow(["2026-01-02", nav, nav, nav, "1"])
    monkeypatch.setattr(kr, "HERE", tmp_path / "live")
    monkeypatch.setattr(kr, "REPO_DATA", tmp_path / "repo")
    series = kr.load_nav_series()
    assert series["K-FIXED-A"]["rows"]["2026-01-02"][0] == 1.0


def test_load_nav_series_falls_back_to_inputs(tmp_path, monkeypatch):
    repo = tmp_path / "repo" / "kasset-nav"
    repo.mkdir(parents=True)
    with open(repo / "K-TREASURY.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "nav", "offer", "bid", "nav_total_thb"])
        w.writerow(["2026-01-02", "12.5", "12.6", "12.4", "1"])
    monkeypatch.setattr(kr, "HERE", tmp_path / "empty-live")
    monkeypatch.setattr(kr, "REPO_DATA", tmp_path / "repo")
    series = kr.load_nav_series()
    assert series["K-TREASURY"]["rows"]["2026-01-02"] == (12.5, 12.6, 12.4)


def _snaps():
    return {
        "K-FIXED-A": {
            "20250829": dict(units=10000.0, cost=13.0, nav=14.0,
                             val=140000.0, nav_date="29/08/2025"),
            "20250930": dict(units=10000.0, cost=13.0, nav=14.0,
                             val=140000.0, nav_date="30/09/2025"),
            "20251031": dict(units=5000.0, cost=13.0, nav=14.2,
                             val=71000.0, nav_date="31/10/2025"),
        },
        "K-WPBALANCED": {
            "20251031": dict(units=20000.0, cost=9.5, nav=10.0,
                             val=200000.0, nav_date="31/10/2025"),
            "20251231": dict(units=20000.0, cost=9.5, nav=10.0,
                             val=200000.0, nav_date="31/12/2025"),
            "20260130": dict(units=15000.0, cost=9.5, nav=10.2,
                             val=153000.0, nav_date="30/01/2026"),
        },
    }


def test_switch_legs_use_settle_date_prices(nav_series):
    switches = [dict(date="2025-09-30", fund_out="K-FIXED-A",
                     fund_in="K-WPBALANCED", amount=100000.0,
                     type="switch", txn_no="T1")]
    _, _, _, _, _, sw = kr.era_b_recon(
        _snaps(), [], [], switches, [], nav_series=nav_series)
    s = sw[0]
    # out-leg: K-FIXED-A lag 2bd -> settle 2025-10-02, bid 14.09
    # in-leg:  K-WPBALANCED lag 6bd -> settle 2025-10-08, offer 10.05
    assert s["settle_out"] == "2025-10-02"
    assert s["settle_in"] == "2025-10-08"
    assert s["units_out"] == pytest.approx(100000 / 14.09)
    assert s["units_in"] == pytest.approx(100000 / 10.05)
    assert s["nav_out"] == 14.09 and s["nav_in"] == 10.05


def test_switch_legs_fallback_without_series():
    switches = [dict(date="2025-09-30", fund_out="K-FIXED-A",
                     fund_in="K-WPBALANCED", amount=100000.0,
                     type="switch", txn_no="T1")]
    _, _, _, _, _, sw = kr.era_b_recon(
        _snaps(), [], [], switches, [])
    s = sw[0]
    # statement NAVs: fund_out pre-month 202508 nav 14.0, fund_in
    # settle-month 202510 nav 10.0
    assert s["units_out"] == pytest.approx(100000 / 14.0)
    assert s["units_in"] == pytest.approx(100000 / 10.0)


def test_redemption_credit_uses_trade_date_bid(nav_series):
    cashflows = [dict(date="2026-01-05", dir="in", fund="K-WPBALANCED",
                      amount=214659.0, channel="auto", ref="X6376",
                      acct="1", raw="")]
    _, realB, *_ = kr.era_b_recon(
        _snaps(), cashflows, [], [], [], nav_series=nav_series)
    e = realB[0]
    # credit 2026-01-05 minus WP lag (5bd, post-2026-10 regime n/a here —
    # settle_lag uses credit date) -> est trade date; units = amt/bid
    tdate = kr.add_biz_days("2026-01-05",
                            -kr.settle_lag("K-WPBALANCED", "2026-01-05"))
    px = kr.daily_nav(nav_series, "K-WPBALANCED", tdate, "bid")
    assert e["units"] == pytest.approx(e["proceeds"] / px)


def test_order_units_prefers_daily_price(nav_series):
    snaps = _snaps()
    buy = dict(date="2025-10-02", type="buy", fund="K-FIXED-A",
               amount=20000.0)
    # offer @2025-10-02 = 14.11 -> 1417.9 units vs statement nav path
    assert kr._order_units(buy, snaps, "K-FIXED-A",
                           nav_series) == pytest.approx(20000 / 14.11)
    assert kr._order_units(buy, snaps, "K-FIXED-A") == pytest.approx(
        20000 / 14.2)  # statement NAV of order month 202510 = 14.2
    sell = dict(date="2025-10-02", type="sell", fund="K-FIXED-A",
                amount=14090.0)
    assert kr._order_units(sell, snaps, "K-FIXED-A",
                           nav_series) == pytest.approx(14090 / 14.09)
