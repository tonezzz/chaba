#!/usr/bin/env python3
"""vi-paper-monitor.py — weekly mark-to-market anomaly watch.

Card vi-paper-off-cycle-monitor-weekly-mark-a-da33ab. Companion to the
quarterly vi-paper-refresh job (ssot.jobs.yml): between refreshes the
ledger is only marked by hand (`vi-paper.py status`), so catastrophic
events — fraud, delisting, blown earnings — would wait up to a quarter
for the next refresh. This job runs the SAME mark-to-market math
weekly and ALERTS ONLY on anomalies. It never trades and never writes
the ledger.

Anomaly thresholds (card spec):
  * any holding ret <= -15% since entry (mark vs blended cost basis)
  * any holding <= -10% since the last weekly mark (state file)
  * any holding marked stale (no bars — delisted/halted/data gap)
  * |portfolio excess vs bench| > 10pp since last refresh
  * ledger kill state changed since the last monitor run

Normal weeks are silent: emit_run: true on the ssot.jobs.yml entry
already writes the one-line job-runs envelope, and this script prints a
single summary line for journald. On anomalies it posts ONE deduped
focus-inbox entry via board-api /inbox (re-alerts only when the anomaly
signature changes or the last alert is >28d old — a persistent -15%
holding reminds monthly, not weekly).

State: ~/var/chaba/vi-paper-monitor-state.json
(VI_PAPER_MONITOR_STATE override) — previous run's marks/kil/alert
signature. NOT committed; the job runs on the tony_dell exec checkout.
The ledger path honors VI_PAPER_LEDGER via vi-paper.py itself.

Usage:
    vi-paper-monitor.py             # weekly run (what the timer does)
    vi-paper-monitor.py --dry-run   # print findings, post nothing,
                                    # don't touch state
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"

STATE_PATH = Path(os.environ.get(
    "VI_PAPER_MONITOR_STATE",
    "~/var/chaba/vi-paper-monitor-state.json")).expanduser()
INBOX_API = os.environ.get(
    "CHABA_BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")

ENTRY_ALERT = -0.15        # holding ret vs cost basis, since entry
WEEK_ALERT = -0.10         # holding price return since last weekly mark
EXCESS_ALERT = 0.10        # |port_ret - bench_ret| since last refresh, pp
ALERT_REPEAT_D = 28        # re-alert cadence while an anomaly persists


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


vp = _load("vi_paper", SCRIPTS / "trading" / "vi" / "vi-paper.py")
vbt = _load("vi_backtest", SCRIPTS / "trading" / "vi" / "vi-backtest.py")


def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=1, default=str))


def _parse_ts(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def post_inbox(text: str) -> bool:
    """One focus-inbox entry via board-api. Best-effort, never raises."""
    body = {"text": text,
            "label": "VI paper monitor alert",
            "priority": "high",
            "tags": ["vi-paper", "monitor", "anomaly"],
            "owner": "tony"}
    req = urllib.request.Request(
        INBOX_API + "/inbox", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = 200 <= r.status < 300
    except Exception as e:  # noqa: BLE001
        print(f"inbox post failed: {e}", file=sys.stderr)
        ok = False
    if ok:
        print(f"posted inbox alert: {text[:120]}", file=sys.stderr)
    return ok


def collect_anomalies(ledger: dict, marks: dict, bars_map: dict,
                      port_ret, bench_ret, excess, today: str,
                      state: dict) -> list[str]:
    anoms = []

    stale = sorted(s for s, m in marks.items() if m.get("stale"))
    if stale:
        anoms.append("stale marks (no bars — delisted/halted/data "
                     f"gap): {', '.join(stale)}")

    deep = sorted((s, m["ret"]) for s, m in marks.items()
                  if m.get("ret") is not None and m["ret"] <= ENTRY_ALERT)
    if deep:
        anoms.append("since-entry <= "
                     f"{ENTRY_ALERT * 100:.0f}%: "
                     + ", ".join(f"{s} {r * 100:+.1f}%" for s, r in deep))

    # weekly marks — only when a previous state exists
    prev_asof = state.get("asof")
    if prev_asof and prev_asof != today:
        wk = []
        for sym in sorted(ledger.get("positions") or {}):
            r = vp.total_return_since(bars_map.get(sym), prev_asof)
            if r is not None and r <= WEEK_ALERT:
                wk.append((sym, r))
        if wk:
            anoms.append(f"weekly <= {WEEK_ALERT * 100:.0f}% since "
                         f"{prev_asof}: "
                         + ", ".join(f"{s} {r * 100:+.1f}%"
                                     for s, r in wk))

    if excess is not None and abs(excess) > EXCESS_ALERT:
        anoms.append(f"excess vs bench {excess * 100:+.1f}pp since "
                     f"{ledger.get('nav_date')} "
                     f"(>{EXCESS_ALERT * 100:.0f}pp)")

    kill = ledger.get("kill") or {}
    prev_kill = state.get("kill")
    if prev_kill is not None:
        if kill != prev_kill:
            anoms.append(f"kill state changed {prev_kill} -> {kill}")
    elif kill.get("status") not in (None, "alive"):
        anoms.append(f"kill status {kill.get('status')} at first "
                     "monitor baseline")

    return anoms


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true",
                    help="print findings; post nothing, keep no state")
    args = ap.parse_args()

    today = vp._today()
    ledger = vp.load_ledger()
    positions = (ledger or {}).get("positions") or {}
    if not positions:
        print(f"{today}: no vi-paper ledger positions — nothing to "
              "monitor")
        return 0

    # mark-to-market only: positions + benchmark names, bars always
    # refetched (adjclose re-bases on new dividends — same rule as
    # `vi-paper.py status`). No scoring, no trades, no ledger writes.
    need = set(positions)
    need |= set(((ledger.get("bench") or {}).get("names")) or [])
    bars_map = vp.fetch_bars_map(vbt, sorted(need), True)
    marks = vp.mark_positions(positions, bars_map)
    port_now = (ledger.get("cash") or 0.0) + sum(
        m["value"] for m in marks.values())
    bench_now, bench_n = vp.bench_value(ledger.get("bench") or {},
                                        bars_map, today)

    nav_prev = ledger.get("nav_post")
    bench_prev = (ledger.get("bench") or {}).get("nav_post")
    port_ret = (port_now / nav_prev - 1.0) if nav_prev else None
    bench_ret = ((bench_now / bench_prev - 1.0)
                 if bench_now is not None and bench_prev else None)
    excess = (port_ret - bench_ret
              if port_ret is not None and bench_ret is not None else None)

    state = _load_state()
    anoms = collect_anomalies(ledger, marks, bars_map, port_ret,
                              bench_ret, excess, today, state)

    kill = ledger.get("kill") or {}
    print(f"{today}: port {port_now:,.0f} THB"
          + (f" ({port_ret * 100:+.2f}% since {ledger.get('nav_date')})"
             if port_ret is not None else "")
          + (f" | bench {bench_ret * 100:+.2f}%"
             if bench_ret is not None else "")
          + (f" | excess {excess * 100:+.2f}pp"
             if excess is not None else "")
          + f" | kill={kill.get('status')}"
          + f" | anomalies={len(anoms)}")
    for a in anoms:
        print(f"  ! {a}")

    if args.dry_run:
        print("dry-run: no state write, no inbox post")
        return 0

    new_state = {
        "asof": today,
        "ran_at": vp._now(),
        "port_nav": round(port_now, 2),
        "bench_nav": (round(bench_now, 2)
                      if bench_now is not None else None),
        "nav_prev": nav_prev,
        "nav_date": ledger.get("nav_date"),
        "port_ret": port_ret,
        "bench_ret": bench_ret,
        "excess": excess,
        "bench_marks": bench_n,
        "n_positions": len(marks),
        "kill": kill,
        # carried forward; only rewritten when an alert actually posts.
        # Cleared on clean weeks so a resolved-then-recurring anomaly
        # re-alerts instead of being suppressed by the old signature.
        "alert_sig": (state.get("alert_sig") if anoms else None),
        "alert_at": (state.get("alert_at") if anoms else None),
    }

    if anoms:
        sig = "|".join(sorted(anoms))
        last_at = _parse_ts(state.get("alert_at"))
        repeat = (state.get("alert_sig") == sig
                  and last_at is not None
                  and (datetime.now(timezone.utc) - last_at)
                  < timedelta(days=ALERT_REPEAT_D))
        if not repeat:
            perf = ""
            if port_ret is not None and bench_ret is not None:
                perf = (f". Book {port_ret * 100:+.1f}% vs bench "
                        f"{bench_ret * 100:+.1f}% since "
                        f"{ledger.get('nav_date')} (excess "
                        f"{(excess or 0.0) * 100:+.1f}pp)")
            text = (f"vi-paper weekly monitor {today}: "
                    + "; ".join(anoms) + perf
                    + ". No trades — exits stay a quarterly-refresh "
                    "or manual decision.")
            if post_inbox(text):
                new_state["alert_sig"] = sig
                new_state["alert_at"] = vp._now()
        else:
            print("alert suppressed (same signature, <"
                  f"{ALERT_REPEAT_D}d since last post)")

    _save_state(new_state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
