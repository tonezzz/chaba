#!/usr/bin/env python3
"""One daily Devin usage report: local burn + cloud sessions + manual meter.

This is the hands-off half of the quota workflow. It combines:

  * scripts/devin/devin-usage.py --days N --json  (local dispatch burn)
  * v3 GET /organizations/{org}/sessions/<id> for each session launched by
    devin_cloud_runner (per-session ACU / PRs / on-demand)
  * --remaining-pct / --start-used-pct, the one operator-supplied meter
    reading (plan allowance remaining is NOT machine-readable on Pro)
  * --quota-from-aihub (opt-in): the newest AI Hub page dump of
    app.devin.ai/settings/usage on tony-dell, parsed for daily/weekly used %,
    on-demand usage and remaining balance. Explicit --remaining-pct wins.

It writes a single Markdown report plus a JSON artifact under docs/reports/.
It never launches sessions, spends quota, or mutates a board card.

Usage::

    python3 scripts/devnest/devin_daily_usage_report.py --days 1 --remaining-pct 4
    python3 scripts/devnest/devin_daily_usage_report.py --days 1 --quota-from-aihub
"""
from __future__ import annotations

import argparse
import collections
import importlib
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
_runner = importlib.import_module("devin_cloud_runner")

STOP_STATUSES = _runner.STOP_STATUSES
CLI_DB = Path.home() / ".local" / "share" / "devin" / "cli" / "sessions.db"
FREE_WINDOW_END = "2026-12-04 18:00 UTC"
FLEET_HOSTS = ("tony-omen", "tony-dell", "tony-macbook", "con01")
LOCAL_CONFIG = Path.home() / ".config" / "devin" / "config.json"
# Confirmed `[Free]` by `devin models list` on this account (2026-11-26).
# *-lightning variants are paid ($1/$5 per 1M) and must never match.
FREE_MODEL = re.compile(
    r"^swe-(2|2-1|2-flash)(-(medium|high|max|low|xhigh))?$")

# AI Hub page dumps of app.devin.ai/settings/usage (captured by the Chrome
# extension on tony-dell). The directory is large, so only the newest few
# files are read over ssh.
AIHUB_HOST = "tony-dell"
AIHUB_DUMPS_DIR = "~/.local/ai-hub/page-dumps"
AIHUB_MAX_DUMPS = 8
AIHUB_MARK = "===DUMP "


def fleet_model_audit() -> list[dict]:
    """Read agent.model from each dispatch host's Devin config, read-only."""
    rows = []

    def read(host: str, text: str | None) -> None:
        model = None
        error = None
        try:
            model = (json.loads(text or "{}").get("agent") or {}).get("model")
        except Exception as exc:
            error = type(exc).__name__
        if model and FREE_MODEL.fullmatch(str(model)) and "lightning" not in str(model):
            verdict = "free-now"
        elif model:
            verdict = "NOT-FREE — flag for review"
        else:
            verdict = "unverified — no pinned model"
        rows.append({"host": host, "model": model, "verdict": verdict,
                     "error": error})

    try:
        read("idc02", LOCAL_CONFIG.read_text(encoding="utf-8"))
    except Exception as exc:
        read("idc02", None)
        rows[-1]["error"] = type(exc).__name__
    for host in FLEET_HOSTS:
        try:
            p = subprocess.run(
                ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                 host, "cat /home/tony/.config/devin/config.json"],
                capture_output=True, text=True, timeout=25)
            read(host, p.stdout if p.returncode == 0 else None)
        except Exception as exc:
            read(host, None)
            rows[-1]["error"] = type(exc).__name__
    return rows


def local_cli_sessions(days: int) -> dict:
    """Interactive Devin CLI sessions from sessions.db.

    The DB stores per-message num_tokens but not a prompt/cache/output
    split, so this is an approximate burn signal, not a cost figure.
    """
    if not CLI_DB.exists():
        return {"sessions": 0, "num_tokens": 0, "rows": []}
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    con = sqlite3.connect(f"file:{CLI_DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        sessions = [dict(r) for r in con.execute(
            "select id, title, model, created_at from sessions where created_at>=?",
            (cutoff,))]
        per = collections.Counter()
        for r in con.execute(
                "select session_id, chat_message from message_nodes where created_at>=?",
                (cutoff,)):
            try:
                meta = json.loads(r["chat_message"] or "{}").get("metadata") or {}
            except Exception:
                continue
            n = meta.get("num_tokens")
            if isinstance(n, (int, float)):
                per[r["session_id"]] += n
    finally:
        con.close()
    rows = [{"id": s["id"], "title": s["title"], "model": s["model"],
             "num_tokens": int(per.get(s["id"], 0))} for s in sessions]
    rows.sort(key=lambda r: -r["num_tokens"])
    return {"sessions": len(rows),
            "num_tokens": sum(r["num_tokens"] for r in rows),
            "rows": rows[:10],
            "note": "per-message num_tokens only; no prompt/cache/output split"}


def local_burn(days: int) -> list[dict]:
    script = REPO / "scripts" / "devin" / "devin-usage.py"
    p = subprocess.run(
        [sys.executable, str(script), "--days", str(days), "--json"],
        capture_output=True, text=True, timeout=180,
    )
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    return json.loads(p.stdout or "[]")


def cloud_sessions(hours: int) -> list[dict]:
    state = _runner.load_state()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = []
    for entry in state.get("launched", []):
        try:
            at = datetime.fromisoformat(entry["at"])
        except Exception:
            continue
        if at < cutoff or not entry.get("session_id"):
            continue
        try:
            d = _runner.api("GET", f"/v3/organizations/{_runner.org_id()}/sessions/"
                            f"{entry['session_id']}")
        except Exception as exc:
            rows.append({"card_ref": entry.get("card_ref"),
                         "session_id": entry["session_id"],
                         "error": type(exc).__name__})
            continue
        detail = d.get("status_detail")
        rows.append({
            "card_ref": entry.get("card_ref"),
            "task_id": entry.get("task_id"),
            "session_id": d.get("session_id"),
            "url": d.get("url"),
            "mode": entry.get("mode"),
            "launched_at": entry.get("at"),
            "status": d.get("status"),
            "status_detail": detail,
            "acus_consumed": d.get("acus_consumed"),
            "on_demand_usage": d.get("on_demand_usage"),
            "pull_requests": d.get("pull_requests") or [],
            "stop_reason": detail if detail in STOP_STATUSES else None,
        })
    return rows


def parse_devin_usage_text(text: str) -> dict:
    """Extract the usage meters from an app.devin.ai/settings/usage page text.

    Pure: no ssh, no files. Only keys that were found are returned, so an
    empty dict means the text was not a usage page.
    """
    if not text:
        return {}
    out: dict = {}
    m = re.search(r"Daily quota[^\n%]{0,80}?([0-9]+(?:\.[0-9]+)?)%\s*used",
                  text, re.I)
    if m:
        out["daily_quota_used_pct"] = float(m.group(1))
    m = re.search(r"Weekly quota[^\n%]{0,80}?([0-9]+(?:\.[0-9]+)?)%\s*used",
                  text, re.I)
    if m:
        out["weekly_quota_used_pct"] = float(m.group(1))
    m = re.search(r"On-demand usage[^\n$]{0,120}?\$([0-9]+(?:\.[0-9]+)?)",
                  text, re.I)
    if m:
        out["on_demand_usage_usd"] = float(m.group(1))
    m = re.search(r"Remaining balance\s*\$([0-9]+(?:\.[0-9]+)?)", text, re.I)
    if m:
        out["remaining_balance_usd"] = float(m.group(1))
    return out


def _parse_iso(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _filename_time(path: str) -> datetime | None:
    """Time encoded in dump names like 2026-12-18T07-43-02-506Z_devin_usage.json."""
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2})-(\d{2})-(\d{2})(?:-(\d{3}))?Z_",
                 path.rsplit("/", 1)[-1])
    if not m:
        return None
    try:
        return datetime.fromisoformat(
            f"{m.group(1)}:{m.group(2)}:{m.group(3)}.{m.group(4) or '000'}"
            "+00:00")
    except ValueError:
        return None


def _dump_time(data: dict, path: str) -> datetime:
    return (_parse_iso(data.get("receivedAt")) or _filename_time(path)
            or datetime.fromtimestamp(0, tz=timezone.utc))


def pick_newest_dump(dumps: list[tuple[str, dict]]) -> tuple[str, dict] | None:
    """Newest Devin/usage dump by receivedAt, filename time as fallback."""
    candidates = []
    for path, data in dumps:
        if not isinstance(data, dict):
            continue
        hay = f"{data.get('url') or ''} {data.get('title') or ''}".lower()
        if "devin" not in hay and "usage" not in hay:
            continue
        candidates.append((_dump_time(data, path), path, data))
    if not candidates:
        return None
    candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
    _, path, data = candidates[0]
    return path, data


def parse_aihub_stream(stdout: str) -> list[tuple[str, dict]]:
    """Parse the NUL-separated '===DUMP <path>\\n<json>' stream from the host."""
    dumps = []
    for chunk in (stdout or "").split("\0"):
        if not chunk.startswith(AIHUB_MARK):
            continue
        head, _, body = chunk.partition("\n")
        try:
            data = json.loads(body)
        except ValueError:
            continue
        if isinstance(data, dict):
            dumps.append((head[len(AIHUB_MARK):].strip(), data))
    return dumps


def fetch_aihub_dumps(host: str = AIHUB_HOST) -> list[tuple[str, dict]]:
    """Read the newest page dumps on `host` in one bounded ssh round-trip."""
    remote = (
        f"cd {AIHUB_DUMPS_DIR} 2>/dev/null || exit 0\n"
        f"for f in $(ls -1t *.json 2>/dev/null | head -n {AIHUB_MAX_DUMPS}); do\n"
        f"  printf '{AIHUB_MARK}%s\\n' \"$f\"\n"
        "  cat -- \"$f\"\n"
        "  printf '\\0'\n"
        "done\n"
    )
    p = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, remote],
        capture_output=True, text=True, timeout=120)
    if p.returncode != 0 and not p.stdout:
        return []
    return parse_aihub_stream(p.stdout)


def aihub_quota(host: str = AIHUB_HOST) -> dict | None:
    """Newest Devin usage dump on `host`, parsed. None on any failure."""
    try:
        dumps = fetch_aihub_dumps(host)
    except Exception:
        return None
    best = pick_newest_dump(dumps)
    if not best:
        return None
    path, data = best
    meter = parse_devin_usage_text(str(data.get("text") or ""))
    if not meter:
        return None
    meter["dump"] = path.rsplit("/", 1)[-1]
    meter["received_at"] = data.get("receivedAt")
    meter["url"] = data.get("url")
    return meter


def merge_quota(remaining_pct: float | None, start_used_pct: float | None,
                dump: dict | None) -> dict:
    """Manual meter args + optional AI Hub dump; explicit remaining wins."""
    quota = {
        "remaining_pct": remaining_pct,
        "start_used_pct": start_used_pct,
        "source": "manual" if remaining_pct is not None else "not supplied",
    }
    if not dump:
        return quota
    for key in ("daily_quota_used_pct", "weekly_quota_used_pct",
                "on_demand_usage_usd", "remaining_balance_usd"):
        if dump.get(key) is not None:
            quota[key] = dump[key]
    quota["dump"] = dump.get("dump")
    quota["received_at"] = dump.get("received_at")
    quota["source"] = (f"ai-hub dump {dump.get('dump')} "
                       f"(receivedAt {dump.get('received_at')})")
    if remaining_pct is not None:
        quota["source"] += "; remaining_pct from --remaining-pct"
    elif dump.get("daily_quota_used_pct") is not None:
        quota["remaining_pct"] = round(100.0 - dump["daily_quota_used_pct"], 1)
        quota["source"] += "; remaining_pct = 100 - daily used"
    return quota


def markdown(report: dict) -> str:
    now = report["generated_at"]
    q = report["quota"]
    lines = [
        f"# Devin daily usage — {now[:10]}",
        "",
        f"Generated {now}. Source: local task transcripts + Devin v3 session API "
        "+ quota meter (manual or AI Hub dump).",
        "",
        "## Quota",
        "",
    ]
    if q.get("remaining_pct") is not None:
        lines.append(f"- Daily remaining: **{q['remaining_pct']:g}%**")
    else:
        lines.append("- Daily remaining: not supplied (read app.devin.ai/settings/usage)")
    if q.get("start_used_pct") is not None:
        lines.append(f"- Daily used at start: {q['start_used_pct']:g}%")
    else:
        lines.append("- Daily used at start: not supplied")
    if q.get("daily_quota_used_pct") is not None:
        lines.append(f"- Daily used now: {q['daily_quota_used_pct']:g}%")
    if q.get("weekly_quota_used_pct") is not None:
        lines.append(f"- Weekly used: {q['weekly_quota_used_pct']:g}%")
    if q.get("on_demand_usage_usd") is not None:
        lines.append(f"- On-demand usage: ${q['on_demand_usage_usd']:.2f}")
    if q.get("remaining_balance_usd") is not None:
        lines.append(f"- Remaining on-demand balance: ${q['remaining_balance_usd']:.2f}")
    lines.append(f"- Meter source: {q.get('source') or 'not supplied'}")
    lines.append(
        "- The AI Hub dump is scraped console text (no quota API on Pro) — "
        "treat it as the operator reading, not a billing figure."
        if q.get("dump") else
        "- Allowance remaining is **not machine-readable on Pro** — consumption API "
        "is Enterprise-only, `devin` has no usage subcommand. The percentage above "
        "is the one manual input (or pass --quota-from-aihub).")
    lines += [
        "",
        "## Local dispatch burn",
        "",
        f"- Sessions: {report['local']['sessions']}",
        f"- Prompt tokens: {report['local']['prompt']:,}",
        f"- Cached tokens: {report['local']['cached']:,}",
        f"- Output tokens: {report['local']['completion']:,}",
        f"- Models: {', '.join(report['local']['models']) or 'none'}",
        "",
        "| Task | Model | Prompt | Cached | Steps |",
        "|---|---|---:|---:|---:|",
    ]
    for r in report["local"]["rows"][:25]:
        lines.append(f"| {str(r.get('task'))[:48]} | {r.get('model') or '?'} | "
                     f"{(r.get('prompt') or 0):,} | {(r.get('cached') or 0):,} | "
                     f"{r.get('steps') or 0} |")
    cli = report["local_cli"]
    lines += [
        "",
        "## Interactive local CLI sessions",
        "",
        f"- Sessions created: {cli['sessions']}",
        f"- Sum of per-message num_tokens: {cli['num_tokens']:,} "
        "(approximate — no prompt/cache/output split in sessions.db)",
        f"- SWE-2 Flash is free in CLI/Desktop until {FREE_WINDOW_END}; "
        "after that these tokens bill at documented rates.",
        "",
        "| Session | Model | num_tokens |",
        "|---|---|---:|",
    ]
    for r in cli["rows"]:
        lines.append(f"| {str(r.get('title') or r.get('id'))[:48]} | "
                     f"{r.get('model') or '?'} | {r.get('num_tokens', 0):,} |")
    audit = report["model_audit"]
    lines += [
        "",
        "## Local model audit",
        "",
        f"Free-model window ends {FREE_WINDOW_END}; after that these models "
        "bill at documented rates.",
        "",
        "| Host | agent.model | Verdict |",
        "|---|---|---|",
    ]
    for r in audit:
        lines.append(f"| {r['host']} | {r.get('model') or 'none'} | "
                     f"{r['verdict']} |")
    lines += [
        "",
        "## Cloud handoffs",
        "",
        "| Card | Session | Status | ACU | PRs | On-demand |",
        "|---|---|---|---:|---|---|",
    ]
    for r in report["cloud"]:
        prs = ", ".join(p.get("pr_url", "") for p in r.get("pull_requests", [])) or "-"
        lines.append(f"| {r.get('card_ref') or '?'} | {str(r.get('session_id'))[:10]} | "
                     f"{r.get('status')}/{r.get('status_detail') or '-'} | "
                     f"{r.get('acus_consumed')} | {prs} | "
                     f"{r.get('on_demand_usage')} |")
    lines += [
        "",
        "## Cost per useful task",
        "",
        report["cost_note"],
        "",
        "No new sessions were launched by this report.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--hours", type=int, default=24,
                    help="how recent launched cloud sessions must be")
    ap.add_argument("--remaining-pct", type=float, default=None)
    ap.add_argument("--start-used-pct", type=float, default=None,
                    help="daily %% used at the start of the window (e.g. 4)")
    ap.add_argument("--quota-from-aihub", action="store_true",
                    help="read the quota meter from the newest Devin usage page "
                         "dump on tony-dell (falls back to the manual args)")
    ap.add_argument("--out-dir", default=str(REPO / "docs" / "reports"))
    args = ap.parse_args()

    try:
        burn = local_burn(args.days)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"local burn: {exc}"[:300]}))
        return 2

    quota = merge_quota(args.remaining_pct, args.start_used_pct,
                        aihub_quota() if args.quota_from_aihub else None)
    cloud = cloud_sessions(args.hours)
    prs = [p for r in cloud for p in r.get("pull_requests", [])
           if p.get("pr_url")]
    if quota["remaining_pct"] is not None and args.start_used_pct is not None and prs:
        used_now = 100.0 - quota["remaining_pct"]
        delta = used_now - args.start_used_pct
        if delta > 0:
            cost_note = (f"Daily used moved from {args.start_used_pct:g}% to "
                         f"{used_now:g}% (+{delta:.1f} points) for {len(prs)} PR(s) "
                         f"→ roughly {delta/len(prs):.1f} quota-points per PR. "
                         "Confirm ACU at completion before setting a hard cap.")
        else:
            cost_note = (f"Daily used is still {used_now:g}% (from "
                         f"{args.start_used_pct:g}%) — the meter has not moved yet; "
                         "both sessions are still running. Recheck after completion.")
    elif quota["remaining_pct"] is not None:
        cost_note = (f"Daily remaining {quota['remaining_pct']:g}% — supply "
                     "--start-used-pct to compute the delta per PR.")
    else:
        cost_note = "No meter reading supplied; per-task quota cost cannot be derived here."

    rows = []
    for r in burn:
        rows.append({k: r.get(k) for k in
                     ("task", "session", "model", "prompt", "cached",
                      "completion", "steps", "host", "finished_at")})
    report = {
        "ok": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "quota": quota,
        "local": {
            "sessions": len(burn),
            "prompt": sum(int(r.get("prompt") or 0) for r in burn),
            "cached": sum(int(r.get("cached") or 0) for r in burn),
            "completion": sum(int(r.get("completion") or 0) for r in burn),
            "models": sorted({r.get("model") or "?" for r in burn}),
            "rows": rows,
        },
        "local_cli": local_cli_sessions(args.days),
        "model_audit": fleet_model_audit(),
        "cloud": cloud,
        "cost_note": cost_note,
    }
    out = Path(args.out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    stem = f"devin-daily-usage-{report['generated_at'][:10]}"
    md, js = out / f"{stem}.md", out / f"{stem}.json"
    md.write_text(markdown(report), encoding="utf-8")
    js.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "markdown": str(md), "json": str(js),
                      "local_sessions": len(burn),
                      "local_cli_sessions": report["local_cli"]["sessions"],
                      "cloud_sessions": len(cloud),
                      "prs": len(prs), "cost_note": cost_note}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
