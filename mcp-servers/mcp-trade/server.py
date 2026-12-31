#!/usr/bin/env python3
"""mcp-trade — one door into the Chaba trading system for agent lanes.

Read-first FastMCP stdio server over the trading data estate (OPS-3711):
registry, opportunity journal, shadow marks, vi-score/scoreboard, paper
books, and dated report artifacts — plus a gated trading_run that fires
systemd units (never direct script exec).

All reads are local files; no secrets, no network. Layout roots:

  CHABA_REPO     default ~/CascadeProjects/chaba   (registry, docs/reports)
  SET_EVAL_DIR   default ~/set-eval                (shadow-alerts journal,
                                                    paper ledgers/summaries)
  GOLD_EVAL_DIR  default ~/gold-eval               (gold paper summaries)
  JOB_RUNS       default ~/var/chaba/reports/job-runs.jsonl

The server is meant to run on tony-dell (where the state dirs live); on
hosts without them the tools return {"ok": false, "error": ...} rather
than crashing the lane.

Tools:
  trading_status    registry counts + job/ledger freshness rollup
  trading_strategies  query strategy-registry.json (status/asset/horizon)
  trading_journal   tail journal.jsonl (kind/strategy filters)
  trading_marks     latest shadow-position marks + reconcile mark counts
  trading_score     latest vi-scoreboard + vi-paper-ledger score/nav
  trading_paper     paper-book NAV vs benchmark per track
  trading_report    fetch docs/reports/<id>.{json,md} by basename
  trading_run       start a trading systemd unit — requires confirm=true
"""
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("trade")

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
SET_EVAL = Path(os.environ.get("SET_EVAL_DIR", HOME / "set-eval"))
GOLD_EVAL = Path(os.environ.get("GOLD_EVAL_DIR", HOME / "gold-eval"))
JOB_RUNS = Path(os.environ.get(
    "JOB_RUNS", HOME / "var/chaba/reports/job-runs.jsonl"))

REGISTRY = REPO / "experiments/trading-strategy-eval/strategy-registry.json"
JOURNAL = SET_EVAL / "shadow-alerts/journal.jsonl"
LOOP_STATE = SET_EVAL / "shadow-alerts/loop_state.json"
REPORTS = REPO / "docs/reports"
VI_LEDGER = REPORTS / "vi-paper-ledger.json"

# trading_run allowlist — systemd unit basenames agents may start.
# Verified against `systemctl --user list-unit-files` before starting;
# anything else is refused. Oneshot jobs only (no long-running services).
RUNNABLE_UNITS = {
    "trading-daily-brief",
    "trading-daily-track-midday",
    "trading-daily-track-close",
    "trading-daily-reconcile",
    "trading-shadow-alerts",
    "vi-paper-refresh",
    "vi-scoreboard-weekly",
    "vi-score-incremental-weekly",
    "vi-us-paper-refresh",
    "vi-paper-monitor",
    "gold-thb-usd-lab",
    "gold-paper-trade",
    "set-pump-watch",
    "set-anomaly-scan",
    "set-dist-climax-scan",
}

TRADING_JOB_PREFIXES = ("trading-", "vi-", "set-", "gold-", "settrade-")


def _err(msg: str) -> dict:
    return {"ok": False, "error": msg}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return _err(f"missing: {path}")
    except Exception as e:  # noqa: BLE001
        return _err(f"{path}: {e}")


def _tail_jsonl(path: Path, n: int) -> list[dict]:
    try:
        lines = path.read_text().splitlines()[-n * 4:]
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _iter_jsonl(path: Path):
    try:
        with open(path) as f:
            for line in f:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError:
        return


def _job_runs() -> dict[str, dict]:
    """job_id -> latest run record (ts_end, service_result)."""
    latest: dict[str, dict] = {}
    for rec in _iter_jsonl(JOB_RUNS):
        jid = rec.get("job_id")
        if not jid:
            continue
        ts = rec.get("ts_end") or rec.get("ts_start") or ""
        prev = latest.get(jid)
        if prev is None or ts > (prev.get("ts_end") or ""):
            latest[jid] = rec
    return latest


def _registry() -> dict:
    data = _read_json(REGISTRY)
    return data if isinstance(data, dict) else _err("registry unreadable")


def _strategies() -> list[dict]:
    reg = _registry()
    if isinstance(reg, dict) and "error" in reg:
        return []
    return reg.get("strategies", []) if isinstance(reg, dict) else []


# ---------------------------------------------------------------- status

@mcp.tool()
def trading_status() -> dict:
    """Rollup: strategy-registry counts by status, freshness of the
    trading jobs (last run + result from job-runs.jsonl), and freshness
    of the core ledgers/state (vi-paper-ledger nav_date, daily-loop
    loop_state, set/gold paper summaries)."""
    out: dict[str, Any] = {"ok": True, "repo": str(REPO)}

    reg = _registry()
    if isinstance(reg, dict) and "strategies" in reg:
        by_status: dict[str, int] = {}
        for s in reg["strategies"]:
            st = s.get("status", "?")
            by_status[st] = by_status.get(st, 0) + 1
        out["registry"] = {
            "updated": reg.get("updated"),
            "total": len(reg["strategies"]),
            "by_status": by_status,
        }
    else:
        out["registry"] = reg

    runs = _job_runs()
    jobs = {}
    for jid, rec in sorted(runs.items()):
        if not jid.startswith(TRADING_JOB_PREFIXES):
            continue
        jobs[jid] = {
            "last_run": rec.get("ts_end") or rec.get("ts_start"),
            "result": rec.get("service_result"),
        }
    out["jobs"] = jobs

    led = _read_json(VI_LEDGER)
    if isinstance(led, dict) and "nav_post" in led:
        out["vi_paper_ledger"] = {
            "nav_post": led.get("nav_post"),
            "nav_date": led.get("nav_date"),
            "currency": led.get("currency"),
        }

    loop = _read_json(LOOP_STATE)
    if isinstance(loop, dict):
        def _latest(d, period_order=None):
            keys = [k for k in (d or {})
                    if isinstance(k, str) and k[:4].isdigit()
                    and k[4] == "-"]
            if not keys:
                return None
            if period_order:
                def _k(k):
                    per = k.rsplit(":", 1)[-1]
                    return (k[:10], period_order.get(per, 0))
                return max(keys, key=_k)
            return max(keys)
        out["daily_loop"] = {
            "last_brief": _latest(loop.get("briefs")),
            "last_track": _latest(loop.get("track"),
                                  {"midday": 1, "close": 2}),
            "last_reconcile": _latest(loop.get("reconciles")),
        }

    set_paper = SET_EVAL / "paper"
    gold_paper = GOLD_EVAL / "paper"
    for name, d in (("set_paper", set_paper), ("gold_paper", gold_paper)):
        try:
            sums = sorted(d.glob("summary_*.json"))
            out[name] = {
                "dir": str(d),
                "summaries": len(sums),
                "latest": sums[-1].name if sums else None,
            }
        except OSError as e:
            out[name] = {"dir": str(d), "error": str(e)}
    return out


# ------------------------------------------------------------ strategies

@mcp.tool()
def trading_strategies(status: str = "", asset_class: str = "",
                       horizon: str = "", query: str = "",
                       strategy_id: str = "", limit: int = 50) -> dict:
    """Query the trading strategy registry
    (experiments/trading-strategy-eval/strategy-registry.json).

    Filters (all optional, ANDed): status (active/paper/shadow/retire/
    parked...), asset_class, horizon, query (substring over id/name/
    edge_hypothesis). Pass strategy_id for one full record (includes
    rules/universe/evidence blocks)."""
    strats = _strategies()
    if not strats:
        return _err("strategy registry unreadable or empty")

    if strategy_id:
        for s in strats:
            if s.get("id") == strategy_id:
                return {"ok": True, "strategy": s}
        return _err(f"no strategy id={strategy_id!r}")

    q = query.lower()
    out = []
    for s in strats:
        if status and s.get("status") != status:
            continue
        if asset_class and s.get("asset_class") != asset_class:
            continue
        if horizon and s.get("primary_horizon") != horizon:
            continue
        if q and q not in json.dumps(
                {k: s.get(k) for k in ("id", "name", "edge_hypothesis")},
                default=str).lower():
            continue
        out.append({
            "id": s.get("id"),
            "name": s.get("name"),
            "status": s.get("status"),
            "asset_class": s.get("asset_class"),
            "primary_horizon": s.get("primary_horizon"),
            "wave": s.get("wave"),
        })
        if len(out) >= max(1, min(int(limit), 200)):
            break
    return {"ok": True, "count": len(out), "strategies": out}


# ---------------------------------------------------------------- journal

@mcp.tool()
def trading_journal(strategy_id: str = "", kind: str = "",
                    limit: int = 50) -> dict:
    """Tail the trading opportunity journal
    (~/set-eval/shadow-alerts/journal.jsonl) — plan/entry/exit/track/
    reconcile/shadow-position records. Filters: strategy_id, kind
    (plan|entry|exit|track|reconcile|shadow-position). Returns the most
    recent `limit` matches, newest last."""
    n = max(1, min(int(limit), 500))
    matches = []
    for rec in _iter_jsonl(JOURNAL):
        if strategy_id and rec.get("strategy_id") != strategy_id:
            continue
        if kind and rec.get("kind") != kind:
            continue
        matches.append(rec)
    tail = matches[-n:]
    return {
        "ok": True,
        "journal": str(JOURNAL),
        "matched": len(matches),
        "returned": len(tail),
        "records": tail,
    }


# ----------------------------------------------------------------- marks

@mcp.tool()
def trading_marks() -> dict:
    """Latest shadow-position marks (kind=shadow-position journal
    records — one per strategy variant per mark date) plus the most
    recent reconcile mark counts (marked/stale positions)."""
    latest_marks: dict[str, dict] = {}
    latest_reconcile = None
    for rec in _iter_jsonl(JOURNAL):
        k = rec.get("kind")
        if k == "shadow-position":
            sid = rec.get("strategy_id", "?")
            var = (rec.get("detail") or {}).get("shadow", {}).get(
                "variant", "")
            key = f"{sid}@{var}"
            if rec.get("as_of", "") >= latest_marks.get(key, {}).get(
                    "as_of", ""):
                latest_marks[key] = rec
        elif k == "reconcile":
            if latest_reconcile is None or rec.get(
                    "as_of", "") >= latest_reconcile.get("as_of", ""):
                latest_reconcile = rec

    marks = []
    for key, rec in sorted(latest_marks.items()):
        sh = (rec.get("detail") or {}).get("shadow", {})
        marks.append({
            "key": key,
            "as_of": rec.get("as_of"),
            "nav": sh.get("nav"),
            "day_ret_pct": sh.get("day_ret_pct"),
            "rebalance_date": (sh.get("rebalance") or {}).get(
                "ledger_date"),
        })
    out: dict[str, Any] = {"ok": True, "marks": marks}
    if latest_reconcile:
        det = latest_reconcile.get("detail") or {}
        out["last_reconcile"] = {
            "as_of": latest_reconcile.get("as_of"),
            "marks": det.get("marks"),
            "deviations": [
                p.get("strategy_id") for p in det.get("plan_checks", [])
                if p.get("deviation")
            ],
        }
    return out


# ----------------------------------------------------------------- score

@mcp.tool()
def trading_score(top_n: int = 20) -> dict:
    """Latest vi-scoreboard artifact (docs/reports/vi-scoreboard-*.json)
    top-N rows plus vi-paper-ledger NAV vs benchmark. top_n capped at
    100."""
    out: dict[str, Any] = {"ok": True}
    try:
        boards = sorted(REPORTS.glob("vi-scoreboard-*.json"))
    except OSError as e:
        return _err(str(e))
    if boards:
        b = _read_json(boards[-1])
        if isinstance(b, dict):
            rows = (b.get("variants") or b.get("rows")
                    or b.get("scores") or b.get("strategies") or [])
            n = max(1, min(int(top_n), 100))
            out["scoreboard"] = {
                "file": boards[-1].name,
                "keys": list(b.keys())[:12],
                "rows_returned": min(len(rows), n),
                "rows": rows[:n],
            }
        else:
            out["scoreboard"] = b
    else:
        out["scoreboard"] = _err("no vi-scoreboard-*.json in docs/reports")

    led = _read_json(VI_LEDGER)
    if isinstance(led, dict) and "nav_post" in led:
        out["vi_paper"] = {
            "nav_post": led.get("nav_post"),
            "nav_date": led.get("nav_date"),
            "nav0": led.get("nav0"),
            "bench": led.get("bench"),
            "scores": led.get("scores"),
            "n_positions": len(led.get("positions") or {}),
        }
    return out


# ----------------------------------------------------------------- paper

@mcp.tool()
def trading_paper(track: str = "all") -> dict:
    """Paper-book NAV vs benchmark per track.

    track: 'vi' | 'set' | 'gold' | 'all' (default all).
      vi   — docs/reports/vi-paper-ledger.json nav_post vs bench
      set  — newest summary_*.json per tag under ~/set-eval/paper
             (prefers oos* tags; falls back to insample)
      gold — newest summary_*.json under ~/gold-eval/paper"""
    want = {track} if track != "all" else {"vi", "set", "gold"}
    out: dict[str, Any] = {"ok": True}

    if "vi" in want:
        led = _read_json(VI_LEDGER)
        if isinstance(led, dict) and "nav_post" in led:
            out["vi"] = {
                "nav_post": led.get("nav_post"),
                "nav_date": led.get("nav_date"),
                "bench": led.get("bench"),
                "scores": led.get("scores"),
            }
        else:
            out["vi"] = led

    if "set" in want:
        d = SET_EVAL / "paper"
        books = {}
        try:
            for f in sorted(d.glob("summary_*.json")):
                tag = f.name[len("summary_"):-len(".json")]
                books[tag] = f
        except OSError as e:
            out["set"] = _err(str(e))
        else:
            # keep the newest file per tag family: exact tag -> file
            chosen = {}
            for tag, f in books.items():
                fam = tag.split("-")[0] if tag.startswith("oos") else tag
                # prefer oos variants, else insample/test
                rank = 0 if tag.startswith("oos") else (
                    1 if tag.startswith("insample") else 2)
                cur = chosen.get(fam)
                if cur is None or rank < cur[0]:
                    chosen[fam] = (rank, f)
            summaries = {}
            for fam, (_, f) in sorted(chosen.items()):
                s = _read_json(f)
                if isinstance(s, dict):
                    summaries[fam] = {
                        k: s.get(k) for k in (
                            "window", "n_trades", "total_pnl_pct",
                            "cagr", "sharpe", "max_dd", "final_pos",
                            "tag", "buyhold_ret")
                        if k in s
                    }
                    summaries[fam]["file"] = f.name
            out["set"] = {"books": summaries}

    if "gold" in want:
        d = GOLD_EVAL / "paper"
        books = {}
        try:
            for f in sorted(d.glob("summary_*.json")):
                tag = f.name[len("summary_"):-len(".json")]
                books[tag] = f
        except OSError as e:
            out["gold"] = _err(str(e))
        else:
            chosen = {}
            for tag, f in books.items():
                fam = tag.split("-")[0] if tag.startswith("oos") else tag
                rank = 0 if tag.startswith("oos") else (
                    1 if tag.startswith("insample") else 2)
                cur = chosen.get(fam)
                if cur is None or rank < cur[0]:
                    chosen[fam] = (rank, f)
            summaries = {}
            for fam, (_, f) in sorted(chosen.items()):
                s = _read_json(f)
                if isinstance(s, dict):
                    summaries[fam] = {
                        k: s.get(k) for k in (
                            "window", "n_trades", "n_roundtrips",
                            "total_pnl_thb", "win_rate", "final_pos",
                            "tag", "buyhold_xau_thb_bg_ret")
                        if k in s
                    }
                    summaries[fam]["file"] = f.name
            out["gold"] = {"books": summaries}

    return out


# ---------------------------------------------------------------- report

@mcp.tool()
def trading_report(report_id: str, fmt: str = "json") -> dict:
    """Fetch a trading report artifact from docs/reports/ by basename —
    e.g. 'vi-scoreboard-2026-12-27' or 'vi-paper-2026-12-13'. fmt:
    'json' (default) or 'md'. report_id must be a plain basename (no
    path separators); both <id>.json and <id>.md are tried when fmt is
    'auto'."""
    rid = report_id.strip()
    if not rid or "/" in rid or "\\" in rid or rid.startswith("."):
        return _err("report_id must be a plain basename "
                    "(e.g. vi-scoreboard-2026-12-27)")
    fmt = (fmt or "json").lower()
    candidates = []
    if fmt == "auto":
        candidates = [REPORTS / f"{rid}.json", REPORTS / f"{rid}.md"]
    else:
        ext = fmt if fmt.startswith(".") else f".{fmt}"
        candidates = [REPORTS / f"{rid}{ext}"]
    for p in candidates:
        if p.is_file():
            if p.suffix == ".json":
                return {"ok": True, "file": p.name, "report": _read_json(p)}
            try:
                text = p.read_text()
            except OSError as e:
                return _err(str(e))
            return {"ok": True, "file": p.name,
                    "report": {"markdown": text[:20000],
                               "truncated": len(text) > 20000}}
    return _err(f"no report {rid} ({fmt}) under {REPORTS}")


# ------------------------------------------------------------------- run

@mcp.tool()
def trading_run(unit: str, confirm: bool = False) -> dict:
    """Start a trading systemd user unit on this host (oneshot jobs —
    daily-loop tracks, paper refreshes, scans). GATED: requires
    confirm=true. Only allowlisted units may run; the unit must exist
    in systemctl --user. Returns the systemctl result; the job's own
    job-emit records the run."""
    name = unit.strip()
    if name.endswith(".service"):
        name = name[: -len(".service")]
    if name not in RUNNABLE_UNITS:
        return _err(f"unit {name!r} not in trading_run allowlist "
                    f"({sorted(RUNNABLE_UNITS)})")
    if not confirm:
        return _err("trading_run is gated — re-call with confirm=true "
                    "after user approval")
    svc = f"{name}.service"
    chk = subprocess.run(
        ["systemctl", "--user", "list-unit-files", svc],
        capture_output=True, text=True, timeout=15)
    if svc not in chk.stdout:
        return _err(f"{svc} not installed for user systemd on this host")
    proc = subprocess.run(
        ["systemctl", "--user", "start", svc],
        capture_output=True, text=True, timeout=30)
    return {
        "ok": proc.returncode == 0,
        "unit": svc,
        "rc": proc.returncode,
        "stdout": proc.stdout[-2000:],
        "stderr": proc.stderr[-2000:],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
