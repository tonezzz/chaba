#!/usr/bin/env python3
"""Check freshness of the latest Devin usage dump (via AI Hub page-dump bridge on a remote host).

Finds the newest dump where URL contains "/settings/usage" (by receivedAt, fallback to filename time).
Computes age vs now (UTC). Exit codes:
  0 = ok (age < warn-hours)
  1 = warn (warn-hours <= age < crit-hours)
  2 = crit (age >= crit-hours)
  3 = error (no dump found / unreadable / ssh failure)

This script does NOT install or run timers/SSOT jobs. See "Wiring suggestion" in output.

Examples:
  python3 scripts/ops/check-aihub-devin-usage-freshness.py --host tony-dell
  python3 scripts/ops/check-aihub-devin-usage-freshness.py --host tony-dell --warn-hours 12 --crit-hours 24
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DUMPS_DIR = "~/.local/ai-hub/page-dumps"


def ssh(host: str, cmd: str) -> str:
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, cmd],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout


def _parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s or not isinstance(s, str):
        return None
    try:
        ss = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ss)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _parse_fn_ts(path: str) -> Optional[datetime]:
    base = path.rsplit("/", 1)[-1]
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2})-(\d{2})-(\d{2})(?:-(\d{3}))?Z_", base)
    if m:
        try:
            ymdh = m.group(1)
            mm = m.group(2)
            ss = m.group(3)
            ms = m.group(4) or "000"
            iso = f"{ymdh}:{mm}:{ss}.{ms}+00:00"
            return datetime.fromisoformat(iso)
        except Exception:
            pass
    return None


def _list_json_files(host: str) -> List[str]:
    out = ssh(host, f"ls -1 {DUMPS_DIR}/*.json 2>/dev/null")
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


def _load_json(host: str, path: str) -> Optional[Dict[str, Any]]:
    raw = ssh(host, f"cat {path}")
    if not raw.strip():
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _score_time(data: Dict[str, Any], path: str) -> Tuple[datetime, str]:
    dt = _parse_iso(data.get("receivedAt"))
    if dt:
        return dt, "receivedAt"
    dt2 = _parse_fn_ts(path)
    if dt2:
        return dt2, "filename"
    return datetime.fromtimestamp(0, tz=timezone.utc), "epoch_fallback"


def _extract_usage_summary(text: str) -> Dict[str, Any]:
    if not text:
        return {}
    out: Dict[str, Any] = {}
    # Examples: "Daily quota ... 47% used" / "Weekly quota ... 12% used"
    m = re.search(r"Daily quota[^\n%]{0,80}?(\d+)%\s*used", text, re.I)
    if m:
        out["daily_quota_used_pct"] = int(m.group(1))
    m = re.search(r"Weekly quota[^\n%]{0,80}?(\d+)%\s*used", text, re.I)
    if m:
        out["weekly_quota_used_pct"] = int(m.group(1))
    # "On-demand usage ... $X.XX Remaining balance $Y.YY" (best effort)
    m = re.search(r"On-demand usage[^\n$]{0,120}?\$([0-9.]+)", text, re.I)
    if m:
        out["on_demand_usage_usd"] = float(m.group(1))
    m = re.search(r"Remaining balance\s*\$([0-9.]+)", text, re.I)
    if m:
        out["remaining_balance_usd"] = float(m.group(1))
    return out


def _detect_auth_or_invalid(text: str, url: str) -> Dict[str, Any]:
    """Heuristic: detect sign-in/login pages or missing expected markers."""
    t = text or ""
    low = t.lower()
    reasons = []
    login_markers = [
        "sign in",
        "log in",
        "login",
        "sign-in",
        "create account",
        "continue with google",
        "continue with github",
        "session expired",
        "access denied",
    ]
    # Only flag login markers when they appear strongly and expected markers missing
    has_expected = ("daily quota" in low) or ("on-demand usage" in low) or ("usage & limits" in low)
    login_hits = [m for m in login_markers if m in low]
    if login_hits and not has_expected:
        reasons.append(f"login/sign-in markers present without expected usage markers: {login_hits[:4]}")
    if "/settings/usage" in (url or "") and not has_expected and len(t.strip()) < 2000:
        reasons.append("expected usage markers missing (Daily quota/On-demand usage/Usage & limits)")
    return {"invalid_auth": bool(reasons), "reasons": reasons, "has_expected_markers": has_expected}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="tony-dell", help="host running bridge (default: tony-dell)")
    ap.add_argument("--warn-hours", type=float, default=24.0, help="warn if age >= warn-hours (default: 24)")
    ap.add_argument("--crit-hours", type=float, default=48.0, help="crit if age >= crit-hours (default: 48)")
    ap.add_argument("--url-substr", default="/settings/usage", help="URL substring to select Devin usage dump")
    args = ap.parse_args()

    if args.crit_hours < args.warn_hours:
        print(json.dumps({"ok": False, "error": "crit-hours must be >= warn-hours"}, indent=2))
        return 3

    files = _list_json_files(args.host)
    candidates: List[Tuple[str, Dict[str, Any], datetime, str]] = []
    for p in files:
        data = _load_json(args.host, p)
        if not data:
            continue
        url = str(data.get("url") or "")
        if args.url_substr not in url:
            continue
        ts, ts_src = _score_time(data, p)
        candidates.append((p, data, ts, ts_src))

    if not candidates:
        out = {
            "ok": False,
            "error": "no Devin usage dump found",
            "host": args.host,
            "url_substr": args.url_substr,
            "hint": "Trigger a capture via AI Hub bridge (navigate_capture to /settings/usage) or run capture_aihub_dump.py.",
        }
        print(json.dumps(out, indent=2))
        return 3

    candidates.sort(key=lambda x: x[2], reverse=True)
    best_path, data, ts, ts_src = candidates[0]
    now = datetime.now(timezone.utc)
    age_seconds = (now - ts).total_seconds() if ts.timestamp() > 0 else None
    age_hours = (age_seconds / 3600.0) if age_seconds is not None else None

    status = "ok"
    exit_code = 0
    if age_hours is None:
        status = "unknown"
        exit_code = 3
    elif age_hours >= args.crit_hours:
        status = "crit"
        exit_code = 2
    elif age_hours >= args.warn_hours:
        status = "warn"
        exit_code = 1

    text = data.get("text") if isinstance(data.get("text"), str) else ""
    usage_summary = _extract_usage_summary(text)
    auth_check = _detect_auth_or_invalid(text, str(data.get("url") or ""))
    if auth_check.get("invalid_auth"):
        status = "invalid_auth"
        exit_code = 3

    report = {
        "ok": exit_code == 0,
        "status": status,
        "host": args.host,
        "matched_file": best_path,
        "receivedAt": data.get("receivedAt"),
        "receivedAt_source": ts_src,
        "url": data.get("url"),
        "title": data.get("title"),
        "age_hours": round(age_hours, 3) if age_hours is not None else None,
        "warn_hours": args.warn_hours,
        "crit_hours": args.crit_hours,
        "now_utc": now.isoformat(),
        "usage_summary": usage_summary or None,
        "auth_check": auth_check,
    }
    print(json.dumps(report, indent=2))

    # Wiring suggestion (do not write files)
    wiring = f"""
# Wiring suggestion (DO NOT auto-install). Review and apply manually if approved.

# Example (conceptual) SSOT/job entry — adjust to your real SSOT schema/location:
# - host: {args.host}
# - schedule: every 6h (e.g. cron: "17 */6 * * *" or systemd timer OnCalendar=0/6:00:00)
# - command (run from repo root on the controller/runner that can ssh to {args.host}):
#     python3 scripts/ops/check-aihub-devin-usage-freshness.py --host {args.host} --warn-hours {args.warn_hours} --crit-hours {args.crit_hours}
# - alerting: if exit code == 1 warn, == 2 crit (pipe JSON to your notifier), == 3 treat as error.
#
# Possible places to wire (pick one that matches your setup):
# - ansible/ playbook + systemd timer on a runner host (preferred if you already run scheduled ops there)
# - a cron entry on tony-omen/tony-dell or a dedicated automation host
# - integrate into an existing "ops checks" runner that already reads scripts/ops/*
#
# Note: this check requires SSH access to {args.host} and that the AI Hub bridge has produced a recent dump.
""".rstrip()
    print("\n" + wiring)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
