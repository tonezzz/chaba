#!/usr/bin/env python3
"""Fetch a dump from the AI Hub page-dump bridge (remote host) and print a summary.

Robust selection:
- Finds candidates in ~/.local/ai-hub/page-dumps (on --host).
- When multiple candidates match, selects the newest by parsed receivedAt (ISO8601).
  If receivedAt is missing/unparseable, falls back to filename timestamp, then mtime.
- Filtering: --pattern is a shell glob (default keeps GCP quotas behavior).
  You can also filter by --url-contains, --slug-contains, --title-contains (scans
  matching set / all *.json as needed).

Examples:
  python3 read_gcp_quota_dump.py
  python3 read_gcp_quota_dump.py --host tony-dell
  python3 read_gcp_quota_dump.py --pattern '*_gcp_quotas.json'
  python3 read_gcp_quota_dump.py --host tony-dell --url-contains '/settings/usage'
  python3 read_gcp_quota_dump.py --host tony-dell --title-contains 'Devin'
  python3 read_gcp_quota_dump.py --host tony-dell --any-newest

No host state is changed. The extension writes dumps via the bridge /page-dump.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DUMPS_DIR = "~/.local/ai-hub/page-dumps"
DEFAULT_PATTERN = "*_gcp_quotas.json"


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
        # Handle ...Z
        ss = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ss)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _parse_fn_ts(path: str) -> Optional[datetime]:
    # Filename like 2026-12-02T08-42-14-055Z_....json (':' replaced by '-' in time part commonly)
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
    # Fallback: try to find YYYY-MM-DDTHH-MM-SS
    m2 = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})", base)
    if m2:
        try:
            iso = m2.group(1).replace("-", ":", 2).replace("T", "T", 1)
            # crude: already did replace on first two dashes after T? easier rebuild
            core = m2.group(1)  # 2026-12-02T08-42-14
            parts = core.split("T", 1)
            if len(parts) == 2:
                hhmmss = parts[1].replace("-", ":")
                iso2 = f"{parts[0]}T{hhmmss}+00:00"
                return datetime.fromisoformat(iso2)
        except Exception:
            pass
    return None


def _list_files(host: str, pattern: str) -> List[str]:
    # pattern can be a glob relative to dumps dir or absolute-ish containing /
    if "/" in pattern or pattern.startswith("~"):
        globp = pattern
    else:
        globp = f"{DUMPS_DIR}/{pattern}"
    out = ssh(host, f"ls -1 {globp} 2>/dev/null")
    paths = [ln.strip() for ln in out.splitlines() if ln.strip()]
    return paths


def _load_json(host: str, path: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    raw = ssh(host, f"cat {path}")
    if not raw.strip():
        return None, "empty file"
    try:
        return json.loads(raw), None
    except Exception as exc:
        return None, str(exc)


def _score_time(data: Dict[str, Any], path: str) -> datetime:
    dt = _parse_iso(data.get("receivedAt"))
    if dt:
        return dt
    dt2 = _parse_fn_ts(path)
    if dt2:
        return dt2
    # last resort: epoch
    return datetime.fromtimestamp(0, tz=timezone.utc)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="tony-omen", help="host running the bridge (default: tony-omen)")
    ap.add_argument(
        "--pattern",
        default=DEFAULT_PATTERN,
        help="dump glob (default: *_gcp_quotas.json). If it contains '/', used as-is.",
    )
    ap.add_argument("--url-contains", default=None, help="filter: substring match on data.url")
    ap.add_argument("--slug-contains", default=None, help="filter: substring match on filename (slug-ish) or data.slug if present")
    ap.add_argument("--title-contains", default=None, help="filter: substring match on data.title")
    ap.add_argument("--any-newest", action="store_true", help="scan all *.json in dumps dir and pick newest (overrides pattern filter intent)")
    ap.add_argument("--text-chars", type=int, default=0, help="print this many leading characters of page text")
    ap.add_argument("--save", help="also write the raw dump JSON here (local path)")
    args = ap.parse_args()

    # Determine candidate listing strategy
    if args.any_newest:
        candidates = _list_files(args.host, "*.json")
    elif args.url_contains or args.slug_contains or args.title_contains:
        # If user also gave a non-default pattern, respect it; else scan all
        if args.pattern and args.pattern != DEFAULT_PATTERN and "/" not in args.pattern:
            candidates = _list_files(args.host, args.pattern)
        else:
            candidates = _list_files(args.host, "*.json")
    else:
        candidates = _list_files(args.host, args.pattern)

    if not candidates:
        print(f"no dump matching pattern on {args.host} — use the AI Hub sidepanel Dump button while the page is active")
        return 1

    # Load and filter
    loaded: List[Tuple[str, Dict[str, Any]]] = []
    errors: List[str] = []
    for p in candidates:
        data, err = _load_json(args.host, p)
        if err or data is None:
            errors.append(f"{p}: {err}")
            continue
        url = str(data.get("url") or "")
        title = str(data.get("title") or "")
        slug_field = str(data.get("slug") or "")
        fname = p.rsplit("/", 1)[-1]
        if args.url_contains and args.url_contains not in url:
            continue
        if args.title_contains and args.title_contains not in title:
            continue
        if args.slug_contains:
            if (args.slug_contains not in fname) and (args.slug_contains not in slug_field):
                continue
        loaded.append((p, data))

    if not loaded:
        msg = f"no dump matched filters on {args.host} (scanned {len(candidates)} file(s))"
        if errors:
            msg += f"; {len(errors)} unreadable (e.g. {errors[0]})"
        print(msg)
        return 1

    # Pick newest by receivedAt then filename-ts then mtime not directly available; use score
    loaded.sort(key=lambda t: _score_time(t[1], t[0]), reverse=True)
    best_path, data = loaded[0]

    out = {
        "host": args.host,
        "matched_file": best_path,
        "receivedAt": data.get("receivedAt"),
        "url": data.get("url"),
        "title": data.get("title"),
        "project": data.get("project"),
        "service": data.get("service"),
        "row_count": len(data.get("rows") or []) if isinstance(data.get("rows"), list) else None,
        "text_chars": len(data.get("text") or "") if isinstance(data.get("text"), str) else (len(data.get("text") or []) if data.get("text") is not None else 0),
    }
    # include slug if present
    if data.get("slug"):
        out["slug"] = data.get("slug")

    print(json.dumps(out, indent=2))

    for row in data.get("rows") or []:
        print("  ", row)
    if args.text_chars:
        print("--- page text ---")
        print((data.get("text") or "")[: args.text_chars])
    if args.save:
        raw = ssh(args.host, f"cat {best_path}")
        with open(args.save, "w", encoding="utf-8") as f:
            f.write(raw)
        print("saved:", args.save)
    if errors:
        print(f"# note: {len(errors)} candidate file(s) were unreadable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
