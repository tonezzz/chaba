#!/usr/bin/env python3
"""set_anomaly_scan.py — daily SET gainer/loser anomaly scan + hypothesis
card filer (card recurring-set-gainer-loser-anomaly-scan-823be4 / OPS-2603).

Origin: the 2026-12-15 manual top-gainer scan (/tmp/top_gainers.py
pattern) worked well as a one-off. This is the recurring version — the
"generate more speculation" layer of the trading-eval flywheel: cheap
daily surface scan -> recurring anomalies become board cards -> dispatch
runs the event study.

Each run:
  * fetches latest daily bars from Yahoo for the SET50+SET100 PIT union
    (same loaders as research/set_sector_rotation.py + live/
    fetch_set_pit_stocks.py data),
  * ranks top/bottom N (default 25) gainers/losers by 1d change,
  * tags each with fine-sector mom12 rank/tercile, stock mom6/mom12,
    the regime6m gate state and the MAI+USDTHB dual-momentum state,
  * classifies gainers into phenotypes (continuation / dead-cat /
    sector-laggard) using the OPS-2601 eval vocabulary,
  * evaluates REPEAT anomaly rules against a small state file — single-
    day noise stays in the JSON report, only repeats file cards.

ANOMALY RULES (the spam guard):
  R1 sector-momfit-cluster : same sector produces >=3 momentum-fit
     gainer-entries (stock mom6 > 0) across >=2 distinct symbols
     within a trailing 7-day window — a single runner re-qualifying
     daily is not a sector cluster
     -> card set-anomaly-sector-<sector>
  R2 deadcat-dominance     : dead-cat share >=60% of classifiable
     top-25 gainers for 2+ consecutive runs
     -> card set-anomaly-deadcat-dom
  R3 continuation-dominance: continuation share >=60% for 2+
     consecutive runs -> card set-anomaly-cont-dom

Outputs:
  docs/reports/set-anomaly-scan-<date>.{json,md}   (committed files —
     persisted by scripts/trading/set/set-anomaly-scan-commit.sh in the job chain)
  board-api /comment on the standing tracker card set-anomaly-scan-tracker
     every run (one-line heartbeat)
  board-api /card (queued for dispatch) ONLY on trigger, deterministic
     slug id = natural dedupe; open cards get an evidence comment instead
     of a duplicate.

State: data/set_anomaly_scan/state.json (gitignored, per-checkout —
the job only ever runs on the tony-dell exec checkout).

Usage:
  .venv/bin/python live/set_anomaly_scan.py            # normal run
  .venv/bin/python live/set_anomaly_scan.py --no-board # dry, no board-api
  .venv/bin/python live/set_anomaly_scan.py --root /path/to/experiment \
      --state /tmp/state.json --report-dir /tmp/reports
"""
import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

EXP = Path(__file__).resolve().parents[1]          # gold-thb-usd-causality/
REPO = EXP.parents[1]                              # repo root
DATA = EXP / "data"

sys.path.insert(0, str(EXP / "live"))
sys.path.insert(0, str(EXP / "research"))
import set_sector_rotation as sr  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-anomaly-scan"}
YH = "https://query1.finance.yahoo.com/v8/finance/chart/{}.BK"
FX = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range={}&interval=1d"

BOARD_API = ("https://idc03.taila0626a.ts.net:10000").rstrip("/")
TRACKER_CARD = "set-anomaly-scan-tracker"
CARD_PREFIX = "set-anomaly-"

MOM6_LB = 126          # ~6m trading days (matches set_daily_gainer_eval)
MOM12_LB = 252         # ~12m trading days
SEC_LOOKBACK = 252     # sector mom12 window (trading days)
SECTOR_MIN_MEMBERS = 2  # matches set_sector_rotation build_group_returns
SECTOR_MIN_COVERAGE = 0.6
DUAL_MOM_N = 126       # ~6m — same as live/set_paper_trade.py MOM_N
TOP_N = 25

# anomaly thresholds
CLUSTER_MIN_GAINERS = 3        # R1: momentum-fit gainer-entries per sector
CLUSTER_MIN_NAMES = 2          # R1: distinct symbols required — one runner
                               # re-qualifying daily is not a cluster
CLUSTER_WINDOW_DAYS = 7        # R1: trailing calendar window
DOMINANCE_SHARE = 0.60         # R2/R3: phenotype share of gainers
DOMINANCE_RUNS = 2             # R2/R3: consecutive runs required
STATE_KEEP_RUNS = 30


# ------------------------------------------------------------------ yahoo

def yh_daily(symbol, rng="3mo", fx=False):
    """symbol like 'ADVANC', '^SET' or 'THB=X' -> DataFrame(date, close).

    Uses RAW close (not adjclose) to stay consistent with the
    set_pit_stocks panel convention (siamchart EOD raw closes)."""
    url = (FX.format(symbol, rng) if fx else YH.format(symbol) +
           f"?range={rng}&interval=1d")
    try:
        req = urllib.request.Request(url, headers=UA)
        j = json.load(urllib.request.urlopen(req, timeout=20))
        res = j["chart"]["result"][0]
        ts = res["timestamp"]
        cl = res["indicators"]["quote"][0]["close"]
        rows = [(pd.Timestamp(t, unit="s", tz="UTC").tz_convert(
            "Asia/Bangkok").normalize(), c) for t, c in zip(ts, cl) if c]
        df = pd.DataFrame(rows, columns=["date", "close"])
        return df.drop_duplicates("date").set_index("date").sort_index()
    except Exception:
        return None


def fetch_panel_bars(tickers):
    """Latest daily bar per symbol -> {sym: (date_iso, close)}."""
    out, fails = {}, []
    for i, t in enumerate(tickers):
        df = yh_daily(t, "1mo")
        if df is None or df.empty:
            fails.append(t)
            continue
        last = df.iloc[-1]
        out[t] = (last.name.date().isoformat(), float(last["close"]))
        if i % 50 == 0:
            print(f"fetch {i}/{len(tickers)}", file=sys.stderr)
        time.sleep(0.03)
    return out, fails


# ------------------------------------------------------------- board-api

def _api(path, body=None, timeout=30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(
                url, headers={"User-Agent": "set-anomaly-scan/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "set-anomaly-scan/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def _post(path, body):
    msg = ""
    for attempt in range(4):
        st, payload, err = _api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if "lock saturated" not in msg and "503" not in msg:
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def _card_column(card_id):
    st, payload, _ = _api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    return (payload.get("card") or {}).get("column") or "backlog"


def _comment(card_id, text):
    ok, msg = _post("/comment", {"id": card_id, "from": "chaba",
                                 "text": text[:3900]})
    if not ok:
        print(f"set-anomaly-scan: comment {card_id} failed: {msg}",
              file=sys.stderr)
    return ok


def ensure_tracker():
    """Create the standing tracker card once; comments accumulate there."""
    col = _card_column(TRACKER_CARD)
    if col != "missing":
        return col != "error"
    body = {
        "id": TRACKER_CARD,
        "title": "SET anomaly scan — daily gainer/loser hypothesis tracker",
        "column": "backlog",
        "note": ("Standing tracker for the set-anomaly-scan daily job "
                 "(ssot.jobs set-anomaly-scan, card "
                 "recurring-set-gainer-loser-anomaly-scan-823be4). One "
                 "comment per run + evidence comments on triggered "
                 "hypothesis cards. Tracker only — do not dispatch."),
        "tags": ["trading-strategy-eval", "set", "anomaly-scan"],
        "from": "chaba",
        "text": "auto-created by set-anomaly-scan",
    }
    ok, msg = _post("/card", body)
    if not ok and "already exists" not in msg:
        print(f"set-anomaly-scan: tracker create failed: {msg}",
              file=sys.stderr)
        return False
    return True


# ------------------------------------------------------------- anomaly --

def phenotype(row):
    """Gainer phenotype per OPS-2601 eval vocabulary.

    continuation      : stock mom6 > 0 AND sector in top mom12 tercile
    dead_cat          : stock mom6 <= 0 (pop against a downtrend)
    sector_laggard    : stock mom6 > 0 but sector NOT top tercile
    unknown           : momentum data missing
    """
    m6 = row.get("stock_mom6m_pct")
    if m6 is None or not np.isfinite(m6):
        return "unknown"
    if m6 <= 0:
        return "dead_cat"
    return "continuation" if row.get("sec_top_tercile") else "sector_laggard"


def loser_kind(row):
    """Loser analogue: breakdown (mom6<0, trend-down continuation) vs
    pullback (mom6>0, reversal down)."""
    m6 = row.get("stock_mom6m_pct")
    if m6 is None or not np.isfinite(m6):
        return "unknown"
    return "breakdown" if m6 < 0 else "pullback"


def load_state(path):
    try:
        st = json.loads(Path(path).read_text())
        if isinstance(st, dict):
            return st
    except Exception:
        pass
    return {"runs": [], "cards": {}}


def save_state(path, state):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1))


def eval_anomalies(run, state, asof):
    """Return list of triggered anomaly dicts (slug/kind/evidence)."""
    trig = []
    # --- R1: sector momentum-fit cluster over trailing 7d ---
    # Must span >=2 distinct run dates — a single-day sector burst is
    # noise, the rule fires on repetition across sessions. And >=2
    # distinct symbols — one runner re-qualifying daily (SOLAR/CONS
    # 2026-12-22..24) is a single-stock story, not a sector cluster.
    cutoff = (pd.Timestamp(asof) - pd.Timedelta(days=CLUSTER_WINDOW_DAYS)) \
        .date().isoformat()
    sec_counts = {}
    sec_syms = {}
    sec_dates = {}
    for r in state.get("runs", []) + [run]:
        rd = str(r.get("date", ""))
        if rd < cutoff:
            continue
        for g in r.get("gainers", []):
            m6 = g.get("stock_mom6m_pct")
            if m6 is not None and np.isfinite(m6) and m6 > 0:
                s = g.get("sector") or "UNKNOWN"
                sec_counts[s] = sec_counts.get(s, 0) + 1
                sym = g.get("symbol")
                if sym:
                    sec_syms.setdefault(s, set()).add(sym)
                sec_dates.setdefault(s, set()).add(rd)
    for s, n in sorted(sec_counts.items(), key=lambda kv: -kv[1]):
        if s == "UNKNOWN" or n < CLUSTER_MIN_GAINERS \
                or len(sec_dates.get(s, ())) < 2 \
                or len(sec_syms.get(s, ())) < CLUSTER_MIN_NAMES:
            continue
        trig.append({
            "slug": f"sector-{s.lower()}",
            "kind": "sector-momfit-cluster",
            "evidence": (f"{n} momentum-fit (mom6>0) gainer-entries "
                         f"({len(sec_syms[s])} distinct symbols) in "
                         f"sector {s} across {len(sec_dates[s])} runs "
                         f"since {cutoff}"),
        })
    # --- R2/R3: phenotype dominance over consecutive runs ---
    runs = [r for r in (state.get("runs", []) + [run])
            if r.get("phenotype_counts")]
    tail = runs[-DOMINANCE_RUNS:]
    if len(tail) >= DOMINANCE_RUNS:
        ok = True
        for r in tail:
            pc = r["phenotype_counts"]
            cls = pc.get("classified", 0)
            if cls < TOP_N // 2:      # need a real sample to dominate
                ok = False
                break
            shares = {k: pc.get(k, 0) / cls for k in
                      ("dead_cat", "continuation")}
            if max(shares.values()) < DOMINANCE_SHARE:
                ok = False
                break
        if ok:
            pcs = tail[-1]["phenotype_counts"]
            cls = pcs.get("classified", 1)
            dead = pcs.get("dead_cat", 0) / cls
            cont = pcs.get("continuation", 0) / cls
            if dead >= cont:
                trig.append({
                    "slug": "deadcat-dom",
                    "kind": "phenotype-dominance",
                    "evidence": (f"dead-cat share {dead:.0%} of "
                                 f"{cls} gainers for {DOMINANCE_RUNS} "
                                 "consecutive runs"),
                })
            else:
                trig.append({
                    "slug": "cont-dom",
                    "kind": "phenotype-dominance",
                    "evidence": (f"continuation share {cont:.0%} of "
                                 f"{cls} gainers for {DOMINANCE_RUNS} "
                                 "consecutive runs"),
                })
    return trig


def anomaly_signature(trig):
    return "|".join(sorted(t["slug"] for t in trig))


def card_body(trig, run, asof, gainers):
    """Deterministic-id hypothesis card spec for a triggered anomaly."""
    t0 = trig[0]
    cid = CARD_PREFIX + t0["slug"]
    lines = [f"Recurring SET anomaly detected by set-anomaly-scan on "
             f"{asof}."]
    for t in trig:
        lines.append(f"- {t['kind']}: {t['evidence']}")
    lines.append("")
    lines.append("Context (regime6m gate / dual-momentum): "
                 f"{run['regime']['regime6m_gate']} "
                 f"(SET mom6 {run['regime']['set_mom6m_pct']}%), "
                 f"dual-mom long={run['dual_momentum']['long_signal']}")
    lines.append("")
    lines.append("Today's top gainers:")
    for g in gainers[:10]:
        lines.append(
            f"- {g['symbol']} {g.get('name','')} {g['chg_pct']:+.1f}% "
            f"sector={g['sector']} sec_rank={g.get('sec_rank')}/"
            f"{g.get('n_sectors')} mom6={g.get('stock_mom6m_pct')} "
            f"mom12={g.get('stock_mom12m_pct')} pheno={g['phenotype']}")
    lines.append("")
    lines.append("Full data: docs/reports/set-anomaly-scan-"
                 f"{asof}.{{json,md}}; run history in the JSON "
                 "'anomalies' block.")
    lines.append("")
    lines.append("Suggested eval: extend the OPS-2601 event-study "
                 "machinery (research/set_daily_gainer_eval.py loaders) "
                 "to this recurring pattern — does the clustered sector "
                 "or dominant phenotype carry forward-return edge net "
                 "of 0.15%/leg? If the pattern already has a verdict "
                 "(e.g. dead-cat reversion REJECTED 2026-12-18, card "
                 "dead-cat-gainer-reversion-v2), say so and close.")
    spec = "\n".join(lines)
    return {
        "id": cid,
        "title": f"SET anomaly {asof}: {t0['kind']} — {t0['evidence'][:90]}",
        "column": "backlog",
        "brief": ("Auto-filed by the daily set-anomaly-scan job: a "
                  "gainer/loser pattern REPEATED across runs (not "
                  "single-day noise). Evaluate whether it carries "
                  "forward-return edge; close with verdict if already "
                  "adjudicated."),
        "spec": spec,
        "action": {"type": "dispatch", "repo": "chaba",
                   "executor": "devin", "lane": "free_lane"},
        "queue": True,
        "priority": "low",
        "program": "chaba-ci",
        "tags": ["trading-strategy-eval", "set", "anomaly-scan",
                 "hypothesis"],
        "from": "chaba",
        "text": "auto-card from set-anomaly-scan (trigger: "
                + ", ".join(t["slug"] for t in trig) + ")",
    }


def emit_board(trig, run, asof, state, no_board, gainers):
    """Tracker comment every run; hypothesis cards on trigger only."""
    result = {"tracker": "skipped", "filed": [], "commented": [],
              "skipped_done": []}
    if no_board:
        return result
    pc = run["phenotype_counts"]
    hb = (f"[set-anomaly-scan {asof}] up={run['day_stats']['up']} "
          f"dn={run['day_stats']['down']} "
          f"med={run['day_stats']['median_chg_pct']:+.2f}% "
          f"regime={run['regime']['regime6m_gate']} "
          f"dual={run['dual_momentum']['long_signal']} "
          f"pheno cont={pc.get('continuation', 0)} "
          f"dead={pc.get('dead_cat', 0)} "
          f"lagg={pc.get('sector_laggard', 0)} "
          f"trig={anomaly_signature(trig) or 'none'}")
    if ensure_tracker():
        _comment(TRACKER_CARD, hb)
        result["tracker"] = "commented"
    for t in trig:
        cid = CARD_PREFIX + t["slug"]
        col = _card_column(cid)
        sig = f"{asof}|{t['kind']}|{t['evidence']}"
        prev = (state.get("cards") or {}).get(cid) or {}
        if col == "done":
            result["skipped_done"].append(cid)
            continue
        if col == "missing":
            body = card_body([t], run, asof, gainers)
            ok, msg = _post("/card", body)
            if ok or "already exists" in msg:
                result["filed"].append(cid)
            else:
                print(f"set-anomaly-scan: card {cid} failed: {msg}",
                      file=sys.stderr)
            state.setdefault("cards", {})[cid] = {
                "signature": sig, "last_comment": asof}
        elif col in ("backlog", "doing", "review", "lab"):
            if prev.get("signature") != sig:
                _comment(cid, f"[set-anomaly-scan {asof}] still firing — "
                              f"{t['kind']}: {t['evidence']}. Report: "
                              f"docs/reports/set-anomaly-scan-{asof}.json")
                result["commented"].append(cid)
            state.setdefault("cards", {})[cid] = {
                "signature": sig, "last_comment": asof}
        else:
            result["skipped_done"].append(f"{cid}({col})")
    return result


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=EXP,
                    help="experiment dir containing data/ "
                         "(default: this script's experiment)")
    ap.add_argument("--report-dir", type=Path,
                    default=REPO / "docs" / "reports")
    ap.add_argument("--state", type=Path,
                    default=None,
                    help="state json (default <root>/data/"
                         "set_anomaly_scan/state.json)")
    ap.add_argument("--top", type=int, default=TOP_N)
    ap.add_argument("--no-board", action="store_true",
                    help="skip all board-api writes (dry run)")
    args = ap.parse_args()

    root = args.root
    data = root / "data"
    state_path = args.state or (data / "set_anomaly_scan" / "state.json")

    uni = sr.load_symbols(data, "set_pit_stocks")
    P, L, bench, cal = sr.load_prices(data, "set_pit_stocks", set(uni))
    sectors = {}
    with open(data / "set_pit_sectors.csv") as f:
        for r in csv.DictReader(f):
            sectors[r["symbol"]] = r
    print(f"panel: {len(P.columns)} symbols, last cal {cal[-1]}",
          file=sys.stderr)

    today_px, fails = fetch_panel_bars(list(P.columns))
    dates = sorted({d for d, _ in today_px.values()})
    if not dates:
        print("set-anomaly-scan: no yahoo bars at all — abort",
              file=sys.stderr)
        return 1
    latest = dates[-1]
    prev_date = cal[-1]
    print(f"latest yahoo bar {latest}; panel prev {prev_date}; "
          f"fails={len(fails)}", file=sys.stderr)

    if pd.Timestamp(latest).date() <= prev_date.date():
        # holiday / stale feed — nothing new to scan; stay quiet so the
        # report dir only carries real sessions.
        print(f"set-anomaly-scan: no new bar (latest {latest} <= panel "
              f"{prev_date.date()}) — skip", file=sys.stderr)
        return 0

    # --- 1d changes vs panel last close ---
    rows = []
    for t, (d, c) in today_px.items():
        if t not in P.columns:
            continue
        p_prev = P[t].loc[prev_date]
        if not np.isfinite(p_prev) or p_prev == 0:
            continue
        rows.append({"symbol": t, "date": d, "close": c,
                     "chg_pct": (c / p_prev - 1) * 100,
                     "prev_close": float(p_prev)})
    chg = pd.DataFrame(rows).sort_values("chg_pct", ascending=False)
    if chg.empty:
        print("set-anomaly-scan: empty change frame — skip",
              file=sys.stderr)
        return 0

    # --- append latest bar to panel for momentum calcs ---
    d_today = pd.Timestamp(latest).tz_localize(None)
    add = pd.DataFrame({t: c for t, (d, c) in today_px.items()},
                       index=[d_today])
    P2 = pd.concat([P, add.reindex(columns=P.columns)]).sort_index()
    R = P2.pct_change()

    sec_of = {t: sectors.get(t, {}).get("sector", "UNKNOWN")
              for t in P2.columns}
    sec_th = {t: sectors.get(t, {}).get("sector_th", "")
              for t in P2.columns}

    # --- sector mom12: EW member daily returns, trailing 252d, over
    # PIT members at the latest date (same membership rule as
    # research/set_sector_rotation.py) ---
    live_syms = set(sr.members_at(uni, pd.Timestamp(latest)))
    sec_names = {}
    for t in P2.columns:
        if t not in live_syms:
            continue
        s = sec_of.get(t, "UNKNOWN")
        if s in ("UNKNOWN", "", None):
            continue
        sec_names.setdefault(s, []).append(t)
    win = R.iloc[-SEC_LOOKBACK:]
    grp_ret = {}
    for s, members in sec_names.items():
        sub = win[members]
        cnt = sub.notna().sum()
        ok = cnt[cnt >= SEC_LOOKBACK * SECTOR_MIN_COVERAGE].index
        if len(ok) < SECTOR_MIN_MEMBERS:
            continue
        g = sub[ok].mean(axis=1, skipna=True)
        grp_ret[s] = float((1 + g).prod() - 1)
    sec_rank = pd.Series(grp_ret).sort_values(ascending=False)
    n_sec = len(sec_rank)
    top_tercile = set(sec_rank.index[:max(1, round(n_sec / 3))])

    # --- regime6m gate: SET trailing ~126 trading days ---
    set_px = pd.read_csv(data / "set.csv", parse_dates=["date"]) \
        .set_index("date")["close"].astype(float).sort_index()
    set_today = yh_daily("^SET", "6mo")
    if set_today is not None and len(set_today):
        st = set_today["close"].copy()
        st.index = st.index.tz_localize(None)
        set_px = pd.concat([set_px, st]).sort_index()
        set_px = set_px[~set_px.index.duplicated(keep="last")]
    set_mom6 = float(set_px.iloc[-1] / set_px.iloc[-127] - 1) \
        if len(set_px) > MOM6_LB + 1 else np.nan
    set_mom12 = float(set_px.iloc[-1] / set_px.iloc[-253] - 1) \
        if len(set_px) > MOM12_LB + 1 else np.nan
    regime_up = bool(np.isfinite(set_mom6) and set_mom6 > 0)

    # --- reference markets + FX ---
    # Yahoo has no ^MAI (404) — MAI + USDTHB come from the same local
    # CSVs the live dual-momentum signal (live/set_paper_trade.py) uses,
    # so the reported gate state IS the traded gate state.
    refs = {}
    for name, sym in [("SET", "^SET"), ("SET50", "^SET50"),
                      ("SET100", "^SET100"), ("SETHD", "^SETHD"),
                      ("TDEX", "TDEX.BK")]:
        df = yh_daily(sym, "1y")
        if df is not None and len(df) >= 2:
            c = df["close"]
            refs[name] = {
                "last": float(c.iloc[-1]),
                "date": str(c.index[-1].date()),
                "d1_pct": float(c.iloc[-1] / c.iloc[-2] - 1) * 100,
                "d5_pct": float(c.iloc[-1] / c.iloc[-6] - 1) * 100
                if len(c) > 5 else None,
                "mom6m_pct": float(c.iloc[-1] / c.iloc[-126] - 1) * 100
                if len(c) > 126 else None,
            }
        time.sleep(0.05)
    refs["XAUUSD"] = {}
    df = yh_daily("GC=F", "6mo", fx=True)
    if df is not None and len(df) >= 2:
        c = df["close"]
        refs["XAUUSD"] = {
            "last": float(c.iloc[-1]),
            "date": str(c.index[-1].date()),
            "d1_pct": float(c.iloc[-1] / c.iloc[-2] - 1) * 100,
            "mom6m_pct": float(c.iloc[-1] / c.iloc[-126] - 1) * 100
            if len(c) > 126 else None,
        }
    else:
        refs["XAUUSD"] = {"error": "fetch failed"}

    # dual-momentum gate = live/set_paper_trade.py rule verbatim:
    # long when mom6m(mai) > 0 AND mom6m(usd_thb) < 0 (MOM_N=126 rows)
    def _local_series(fname):
        try:
            s = pd.read_csv(data / fname, parse_dates=["date"]) \
                .set_index("date")["close"].astype(float).sort_index()
            return s if len(s) else None
        except Exception:
            return None

    mai_px = _local_series("mai.csv")
    thb_px = _local_series("usd_thb.csv")
    mai_mom = (float(mai_px.iloc[-1] / mai_px.iloc[-1 - DUAL_MOM_N] - 1)
               if mai_px is not None and len(mai_px) > DUAL_MOM_N
               else None)
    fx_mom = (float(thb_px.iloc[-1] / thb_px.iloc[-1 - DUAL_MOM_N] - 1)
              if thb_px is not None and len(thb_px) > DUAL_MOM_N
              else None)
    refs["MAI"] = {"last": float(mai_px.iloc[-1]),
                   "date": str(mai_px.index[-1].date()),
                   "d1_pct": float(mai_px.iloc[-1] / mai_px.iloc[-2]
                                   - 1) * 100
                   if len(mai_px) > 1 else None,
                   "mom6m_pct": round(mai_mom * 100, 2)
                   if mai_mom is not None else None,
                   "source": "data/mai.csv (siamchart EOD)"} \
        if mai_px is not None else {"error": "mai.csv missing"}
    refs["USDTHB"] = {"last": float(thb_px.iloc[-1]),
                      "date": str(thb_px.index[-1].date()),
                      "d1_pct": float(thb_px.iloc[-1] / thb_px.iloc[-2]
                                      - 1) * 100
                      if len(thb_px) > 1 else None,
                      "mom6m_pct": round(fx_mom * 100, 2)
                      if fx_mom is not None else None,
                      "source": "data/usd_thb.csv"} \
        if thb_px is not None else {"error": "usd_thb.csv missing"}
    dual_mom_long = bool(
        mai_mom is not None and fx_mom is not None
        and mai_mom > 0 and fx_mom < 0)

    # --- annotate movers ---
    sec_rank_pos = {s: i + 1 for i, s in enumerate(sec_rank.index)}

    def annotate(r, is_gainer):
        t = r["symbol"]
        s = sec_of.get(t, "UNKNOWN")
        pxs = P2[t].dropna()
        mom6 = float(pxs.iloc[-1] / pxs.iloc[-127] - 1) * 100 \
            if len(pxs) > MOM6_LB + 1 else np.nan
        mom12 = float(pxs.iloc[-1] / pxs.iloc[-253] - 1) * 100 \
            if len(pxs) > MOM12_LB + 1 else np.nan
        row = {
            "symbol": t, "name": sectors.get(t, {}).get("name", ""),
            "chg_pct": round(float(r["chg_pct"]), 2),
            "close": float(r["close"]),
            "sector": s, "sector_th": sec_th.get(t, ""),
            "sec_mom12_pct": round(float(sec_rank[s]) * 100, 1)
            if s in sec_rank.index else None,
            "sec_rank": sec_rank_pos.get(s), "n_sectors": n_sec,
            "sec_top_tercile": s in top_tercile,
            "stock_mom6m_pct": round(mom6, 1) if np.isfinite(mom6)
            else None,
            "stock_mom12m_pct": round(mom12, 1) if np.isfinite(mom12)
            else None,
        }
        row["phenotype" if is_gainer else "loser_kind"] = (
            phenotype(row) if is_gainer else loser_kind(row))
        return row

    gainers = [annotate(r, True) for _, r in chg.head(args.top).iterrows()]
    losers = [annotate(r, False)
              for _, r in chg.tail(args.top).iloc[::-1].iterrows()]

    pc = {"continuation": 0, "dead_cat": 0, "sector_laggard": 0,
          "unknown": 0}
    for g in gainers:
        pc[g["phenotype"]] = pc.get(g["phenotype"], 0) + 1
    pc["classified"] = sum(v for k, v in pc.items()
                           if k != "unknown")

    up = int((chg["chg_pct"] > 0).sum())
    dn = int((chg["chg_pct"] < 0).sum())
    day_stats = {"up": up, "down": dn, "flat": len(chg) - up - dn,
                 "median_chg_pct": round(float(chg["chg_pct"].median()), 2),
                 "mean_chg_pct": round(float(chg["chg_pct"].mean()), 2),
                 "n_symbols": len(chg), "n_fetch_failures": len(fails)}

    run = {
        "date": latest,
        "day_stats": day_stats,
        "gainers": [{k: g[k] for k in
                     ("symbol", "sector", "chg_pct", "phenotype",
                      "stock_mom6m_pct", "sec_top_tercile")}
                    for g in gainers],
        "phenotype_counts": pc,
        "regime": {"set_mom6m_pct": round(set_mom6 * 100, 1)
                   if np.isfinite(set_mom6) else None,
                   "set_mom12m_pct": round(set_mom12 * 100, 1)
                   if np.isfinite(set_mom12) else None,
                   "regime6m_gate": "INVEST" if regime_up else "FLAT"},
        "dual_momentum": {
            "mai_mom6m_pct": round(mai_mom * 100, 2)
            if mai_mom is not None else None,
            "usdthb_mom6m_pct": round(fx_mom * 100, 2)
            if fx_mom is not None else None,
            "long_signal": dual_mom_long},
    }

    # --- anomaly engine ---
    state = load_state(state_path)
    trig = eval_anomalies(run, state, latest)

    result = {
        "meta": {
            "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "asof": latest,
            "script": "experiments/gold-thb-usd-causality/live/"
                      "set_anomaly_scan.py",
            "origin_card": "recurring-set-gainer-loser-anomaly-scan-823be4",
            "universe": f"SET50+SET100 PIT union, {len(chg)} symbols",
        },
        "day_stats": {**day_stats, "fetch_failures": fails},
        "regime": run["regime"],
        "dual_momentum": run["dual_momentum"],
        "references": refs,
        "sector_mom12_ranking": [
            {"sector": s, "mom12_pct": round(v * 100, 1),
             "rank": i + 1, "top_tercile": s in top_tercile}
            for i, (s, v) in enumerate(sec_rank.items())],
        "top_gainers": gainers,
        "top_losers": losers,
        "phenotypes": pc,
        "anomalies": {
            "rules": {
                "R1_sector_momfit_cluster":
                    f">={CLUSTER_MIN_GAINERS} momentum-fit gainer-entries "
                    f"across >={CLUSTER_MIN_NAMES} distinct symbols in "
                    f"one sector within {CLUSTER_WINDOW_DAYS}d",
                "R2_deadcat_dominance":
                    f"dead_cat >= {DOMINANCE_SHARE:.0%} of gainers for "
                    f">={DOMINANCE_RUNS} consecutive runs",
                "R3_continuation_dominance":
                    f"continuation >= {DOMINANCE_SHARE:.0%} of gainers "
                    f"for >={DOMINANCE_RUNS} consecutive runs",
            },
            "triggered": trig,
        },
    }

    # --- reports ---
    args.report_dir.mkdir(parents=True, exist_ok=True)
    jpath = args.report_dir / f"set-anomaly-scan-{latest}.json"
    mpath = args.report_dir / f"set-anomaly-scan-{latest}.md"
    jpath.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    mpath.write_text(render_md(result))
    print(f"wrote {jpath} + {mpath}", file=sys.stderr)

    # --- state + board ---
    state.setdefault("runs", []).append(run)
    state["runs"] = state["runs"][-STATE_KEEP_RUNS:]
    board = emit_board(trig, run, latest, state, args.no_board, gainers)
    result["anomalies"]["board"] = board
    jpath.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    save_state(state_path, state)
    print(json.dumps({"asof": latest, "triggers":
                      [t["slug"] for t in trig], "board": board},
                     indent=1))
    return 0


def render_md(res):
    meta = res["meta"]
    reg = res["regime"]
    dm = res["dual_momentum"]
    ds = res["day_stats"]
    pc = res["phenotypes"]
    trig = res["anomalies"]["triggered"]
    lines = [
        f"# SET anomaly scan — {meta['asof']}",
        "",
        f"Script: `{meta['script']}` — card "
        f"`{meta['origin_card']}`. JSON: "
        f"`docs/reports/set-anomaly-scan-{meta['asof']}.json`.",
        "",
        "## Market context",
        "",
        f"- regime6m gate (SET mom6): **{reg['regime6m_gate']}** "
        f"(mom6 {reg['set_mom6m_pct']}%, mom12 "
        f"{reg['set_mom12m_pct']}%)",
        f"- MAI+USDTHB dual-momentum long: **{dm['long_signal']}** "
        f"(MAI mom6m {dm['mai_mom6m_pct']}%, USDTHB mom6m "
        f"{dm['usdthb_mom6m_pct']}%)",
        f"- day stats: {ds['up']} up / {ds['down']} down / "
        f"{ds['flat']} flat, median {ds['median_chg_pct']:+.2f}%, "
        f"mean {ds['mean_chg_pct']:+.2f}% "
        f"({ds.get('fetch_failures') and len(ds['fetch_failures'])} "
        "fetch failures)",
        "",
        "## Top gainers",
        "",
        "| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | "
        "phenotype |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, g in enumerate(res["top_gainers"], 1):
        terc = "T" if g.get("sec_top_tercile") else "-"
        lines.append(
            f"| {i} | {g['symbol']} | {g['chg_pct']:+.1f} | "
            f"{g['sector']} ({g.get('sec_rank')}/{g.get('n_sectors')},"
            f"{terc}) | {g.get('stock_mom6m_pct')} | "
            f"{g.get('stock_mom12m_pct')} | {g['phenotype']} |")
    lines += [
        "",
        "## Top losers",
        "",
        "| # | sym | chg% | sector (rank/n, tercile) | mom6 | mom12 | "
        "kind |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, g in enumerate(res["top_losers"], 1):
        terc = "T" if g.get("sec_top_tercile") else "-"
        lines.append(
            f"| {i} | {g['symbol']} | {g['chg_pct']:+.1f} | "
            f"{g['sector']} ({g.get('sec_rank')}/{g.get('n_sectors')},"
            f"{terc}) | {g.get('stock_mom6m_pct')} | "
            f"{g.get('stock_mom12m_pct')} | {g['loser_kind']} |")
    lines += [
        "",
        "## Phenotype mix (top gainers)",
        "",
        f"continuation={pc.get('continuation', 0)} "
        f"dead_cat={pc.get('dead_cat', 0)} "
        f"sector_laggard={pc.get('sector_laggard', 0)} "
        f"unknown={pc.get('unknown', 0)} "
        f"(classified={pc.get('classified', 0)})",
        "",
        "## Anomaly evaluation",
        "",
    ]
    if trig:
        lines.append("**TRIGGERED:**")
        for t in trig:
            lines.append(f"- `{t['slug']}` ({t['kind']}): {t['evidence']}")
    else:
        lines.append("No repeat-pattern trigger — single-day noise "
                     "stays here.")
    board = res["anomalies"].get("board") or {}
    if board:
        lines += ["", f"board: tracker={board.get('tracker')} "
                      f"filed={board.get('filed')} "
                      f"commented={board.get('commented')}"]
    lines += [
        "",
        "## Sector mom12 ranking",
        "",
        "| rank | sector | mom12% | tercile |",
        "|---|---|---|---|",
    ]
    for s in res["sector_mom12_ranking"]:
        lines.append(f"| {s['rank']} | {s['sector']} | {s['mom12_pct']} "
                     f"| {'top' if s['top_tercile'] else '-'} |")
    lines += [
        "",
        "## References",
        "",
    ]
    for name, r in res["references"].items():
        if "error" in r:
            lines.append(f"- {name}: fetch failed")
        else:
            d1 = r.get("d1_pct")
            d1s = f"{d1:+.2f}" if d1 is not None else "n/a"
            lines.append(f"- {name}: {r['last']} ({r['date']}) "
                         f"d1 {d1s}% mom6m "
                         f"{r.get('mom6m_pct')}"
                         + (f" [{r['source']}]" if r.get("source")
                            else ""))
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
