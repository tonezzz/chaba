#!/usr/bin/env python3
"""gmail-statement-index — daily incremental bank-mail metadata index -> gdrive.

Scans Gmail (tonezzzz@gmail.com) for messages from the watchlisted bank
domains (docs/ssot/apps/ssot.apps.bank-mail.yml -> gmail.domains),
appends metadata rows to the local index JSONL deduped by message id,
sorts newest-first, then syncs to
  gdrive:bank-statements/index/gmail-bank.jsonl   (rclone copyto)

First run seeds the local file from the gdrive baseline (the 2026-12-05
full-bank scan, 3144 rows) so the remote file grows in place instead of
being replaced by a 2-day slice.

State: ~/.local/state/gmail-statement-index/{bank-mail.jsonl,state.json}
Off switch: touch ~/.config/gmail-statement-index.off

Usage:
  gmail-statement-index.py [--lookback-days 2] [--dry-run]
                           [--watchlist PATH] [--index PATH] [--no-upload]
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parents[2]
DEFAULT_WATCHLIST = REPO / "docs/ssot/apps/ssot.apps.bank-mail.yml"
STATE_DIR = Path(os.environ.get(
    "GMAIL_INDEX_STATE", HOME / ".local/state/gmail-statement-index"))
INDEX_FILE = STATE_DIR / "bank-mail.jsonl"
STATE_FILE = STATE_DIR / "state.json"
OFF_FILE = HOME / ".config/gmail-statement-index.off"
GDRIVE_INDEX = "gdrive:bank-statements/index/gmail-bank.jsonl"
SCAN_SCRIPT = Path(__file__).resolve().with_name("gmail-index.py")
QUERY_TMPL = "newer_than:{days}d"


def load_domains(watchlist):
    """Extract gmail.domains list without requiring PyYAML (stdlib only)."""
    txt = Path(watchlist).read_text()
    # isolate the top-level `gmail:` block up to the next top-level key
    lines = txt.splitlines()
    out, in_gmail, in_domains = [], False, False
    for ln in lines:
        if ln and not ln.startswith((" ", "#")) and ln.rstrip().endswith(":"):
            key = ln.split(":")[0].strip()
            if key == "gmail":
                in_gmail = True
                continue
            if in_gmail:
                break  # next top-level section (hotmail:)
        if not in_gmail:
            continue
        s = ln.strip()
        if s == "domains:":
            in_domains = True
            continue
        if in_domains:
            if s.startswith("- "):
                out.append(s[2:].strip().strip('"\''))
            elif s and not s.startswith("#"):
                in_domains = False
    if not out:
        raise SystemExit(f"no gmail.domains found in {watchlist}")
    return out


def build_query(domains, days):
    clauses = " OR ".join(f"from:{d}" for d in domains)
    return f"{QUERY_TMPL.format(days=days)} ({clauses})"


def rclone(args, check=False):
    return subprocess.run(["rclone"] + args, capture_output=True,
                          text=True, timeout=600)


SEED_OK = True


def _state_seeded():
    try:
        return bool(json.loads(STATE_FILE.read_text()).get("seeded", True))
    except Exception:
        return True


def _merge_rows(paths):
    """Read JSONL rows from paths, dedupe by id, return list."""
    seen, rows = set(), []
    for p in paths:
        if not p.exists():
            continue
        with open(p) as f:
            for line in f:
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("id") not in seen:
                    seen.add(row.get("id"))
                    rows.append(row)
    return rows


def _write_rows(rows):
    dated, undated = [], []
    for row in rows:
        (dated if parse_date(row) is not None else undated).append(row)
    dated.sort(key=parse_date, reverse=True)
    tmp_out = INDEX_FILE.with_suffix(".tmp")
    with open(tmp_out, "w") as f:
        for row in dated + undated:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.replace(tmp_out, INDEX_FILE)
    return len(rows)


def seed_index():
    """Ensure the local index carries the gdrive baseline.

    First run pulls gdrive:bank-statements/index/gmail-bank.jsonl into the
    local file. If a previous run failed to seed (SEED_OK=False persisted
    in state.json), retries by merging baseline + local rows. While
    SEED_OK is False the local file holds only new rows and must NOT be
    uploaded — it would replace the full-history baseline with a slice."""
    global SEED_OK
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if INDEX_FILE.exists() and _state_seeded():
        return
    base_tmp = STATE_DIR / "baseline-pull.jsonl"
    r = rclone(["copyto", "--quiet", GDRIVE_INDEX, str(base_tmp)])
    if r.returncode == 0 and base_tmp.exists() and base_tmp.stat().st_size > 0:
        rows = _merge_rows([base_tmp, INDEX_FILE])
        base_tmp.unlink(missing_ok=True)
        _write_rows(rows)
        SEED_OK = True
        print(f"index seeded/merged from {GDRIVE_INDEX} "
              f"({len(rows)} rows)", file=sys.stderr)
        return
    base_tmp.unlink(missing_ok=True)
    if r.returncode == 0:
        # remote genuinely absent/empty — safe to build from scratch
        if not INDEX_FILE.exists():
            INDEX_FILE.write_text("")
        SEED_OK = True
        print("no gdrive baseline — starting empty index", file=sys.stderr)
        return
    SEED_OK = False
    if not INDEX_FILE.exists():
        INDEX_FILE.write_text("")
    print(f"WARN: baseline pull failed ({r.stderr.strip()[:200]}) — "
          "index stays local, upload skipped until a seed succeeds",
          file=sys.stderr)


def load_ids():
    ids = set()
    if INDEX_FILE.exists():
        with open(INDEX_FILE) as f:
            for line in f:
                try:
                    ids.add(json.loads(line)["id"])
                except Exception:
                    pass
    return ids


def parse_date(row):
    try:
        dt = parsedate_to_datetime(row.get("date", ""))
    except Exception:
        return None
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def main():
    global INDEX_FILE
    ap = argparse.ArgumentParser()
    ap.add_argument("--lookback-days", type=int,
                    default=int(os.environ.get("GMAIL_INDEX_LOOKBACK_DAYS", 2)))
    ap.add_argument("--watchlist", default=str(DEFAULT_WATCHLIST))
    ap.add_argument("--index", default=str(INDEX_FILE))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--print-query", action="store_true")
    args = ap.parse_args()

    INDEX_FILE = Path(args.index)
    STATE_DIR.mkdir(parents=True, exist_ok=True)

    if OFF_FILE.exists():
        print(f"off switch present: {OFF_FILE} — exiting 0", file=sys.stderr)
        return

    domains = load_domains(args.watchlist)
    q = build_query(domains, args.lookback_days)
    if args.print_query:
        print(q)
        return
    print(f"query: {q}", file=sys.stderr)

    if args.dry_run:
        # estimate only — no scan, no state writes
        r = subprocess.run(
            [sys.executable, str(SCAN_SCRIPT), "estimate", q],
            capture_output=True, text=True, timeout=120)
        print(f"estimate: {r.stdout.strip() or r.stderr.strip()}")
        return

    seed_index()
    seen = load_ids()
    total_before = len(seen)

    tmp = STATE_DIR / "scan-tmp.jsonl"
    r = subprocess.run(
        [sys.executable, str(SCAN_SCRIPT), "scan", q,
         "--out", str(tmp), "--max", "50000"],
        capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        print(f"scan failed: {r.stderr[-2000:]}", file=sys.stderr)
        sys.exit(r.returncode)
    print(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "",
          file=sys.stderr)

    rows = []
    with open(tmp) as f:
        for line in f:
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("id") not in seen:
                seen.add(row["id"])
                rows.append(row)
    tmp.unlink(missing_ok=True)

    # merge: existing rows + new, sorted newest-first by Date header
    # (rows with unparseable dates keep their relative order at the end)
    all_rows = _merge_rows([INDEX_FILE])
    all_rows.extend(rows)
    total = _write_rows(all_rows)

    added = len(rows)
    print(f"index: +{added} new rows (total {total}, "
          f"was {total_before})", file=sys.stderr)

    if not args.no_upload:
        if not SEED_OK:
            print("upload skipped — baseline seed failed", file=sys.stderr)
        elif INDEX_FILE.stat().st_size == 0:
            print("upload skipped — local index empty", file=sys.stderr)
        else:
            r = rclone(["copyto", "--quiet", str(INDEX_FILE), GDRIVE_INDEX])
            if r.returncode == 0:
                print(f"uploaded -> {GDRIVE_INDEX}", file=sys.stderr)
            else:
                print(f"UPLOAD FAILED: {r.stderr.strip()[:500]}",
                      file=sys.stderr)
                sys.exit(1)

    STATE_FILE.write_text(json.dumps({
        "last_run": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "lookback_days": args.lookback_days,
        "query": q,
        "added": added,
        "total": total,
        "seeded": SEED_OK,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
