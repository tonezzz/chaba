#!/usr/bin/env python3
"""data-quality-audit — recurring completeness/accuracy audit over the
OPS-1731 asset catalog (docs/ssot/generated/data-assets.yml).

Card ops-data-quality-audit (2026-12-19 manual scan made stable): the
catalog IS the inventory — this script never hardcodes dataset paths;
it resolves each store's host/path/kind/cadence from the catalog and
gets per-series check parameters (columns, date fields, gap/freshness
thresholds, declared structural gaps) from
docs/ssot/infrastructure/ssot.data-quality.yml.

Checks per dataset:
  freshness   — last observation vs expected cadence + grace -> stale
  completeness— consecutive-date gaps > max_gap_days -> hole, unless the
                gap sits inside a declared structural_gaps window
                (index launch windows, known holidays) -> structural
  integrity   — duplicate dates, non-monotonic order, null key fields,
                non-positive price fields -> integrity findings
  schema      — expected columns / timestamp fields present -> drift

Store kinds: file/dir/db get live checks; api/feed/endpoint stores are
skipped (their freshness contract is probed by the catalog generator and
search-index-audit.yml). Stores hosted on checkout/fleet/external/gdrive
are skipped — they are not host-local datasets.

Modes:
  default (report) — write data-quality-report.{json,yml} under
    --report-dir, append a summary line to runs.jsonl. No state writes,
    no board posts. This is the ansible --check / dry-run path.
  --apply          — additionally diff findings vs the state file,
    POST NEW (never-before-seen, non-known) findings as a card comment
    on --board-card plus one /inbox entry for error-severity findings,
    then commit state. --no-post keeps state commit but skips board.

Dedupe: finding fingerprints (dataset|check|window) persist in
--state; a second run over unchanged data produces zero new comms.
Known-issue stores (spec known_stale) are reported but never posted.

Read-only on data. Exit 0 when the audit completes — findings are data,
not job failure (posting/verdicts live in the report + board).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import re
import socket
import sqlite3
import sys
import urllib.request
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a hard dep of this repo's tooling
    sys.exit("PyYAML required (python3 -c 'import yaml')")

REPO = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = REPO / "docs/ssot/generated/data-assets.yml"
DEFAULT_SPEC = REPO / "docs/ssot/infrastructure/ssot.data-quality.yml"
DEFAULT_STATE = Path.home() / ".local/state/data-quality-audit/state.json"
DEFAULT_REPORT_DIR = Path.home() / ".local/state/data-quality-audit/reports"
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
DEFAULT_BOARD_CARD = "ops-data-quality-audit"

# catalog host values that are NOT host-local datasets
SKIP_HOSTS = {"checkout", "fleet", "external", "gdrive"}
SKIP_KINDS = {"api", "feed"}

# path prefixes that name a remote/endpoint asset, not a local file —
# covers http(s)://, collection:name@plane (mddb), and any other URI
# scheme; plain relative/~/absolute paths have no leading scheme
NONLOCAL_PATH = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

# status precedence — worst wins when a dataset has several findings
STATUS_RANK = {
    "ok": 0, "structural": 1, "stale": 2, "integrity": 3,
    "schema-drift": 4, "hole": 5, "missing": 6, "error": 7,
}


def log(msg):
    print(f"[data-quality-audit] {msg}", file=sys.stderr)


def load_yaml(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def norm_host(host):
    """inventory_hostname / gethostname -> catalog+jobs host key."""
    h = (host or "").strip().lower().replace("-", "_")
    if "macbook" in h:
        return "macbook"
    return h


def auto_host():
    env = os.environ.get("DATA_QUALITY_HOST")
    if env:
        return norm_host(env)
    return norm_host(socket.gethostname())


def parse_ts(value):
    """ISO date/datetime or RFC-2822 -> aware datetime (or None)."""
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "nat"):
        return None
    try:
        d = dt.date.fromisoformat(s[:10])
        return dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc)
    except ValueError:
        pass
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        pass
    try:
        t = parsedate_to_datetime(s)
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def days_old(ts, now):
    return (now - ts).total_seconds() / 86400.0


def fingerprint(dataset, check, key):
    raw = f"{dataset}|{check}|{key}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- series I/O

def read_csv_series(path):
    """Return (header, rows) — rows as list of dicts. Raises on failure."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = list(reader.fieldnames or [])
        rows = list(reader)
    return header, rows


def read_jsonl_series(path, limit=None):
    rows, bad = [], 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if limit and i >= limit:
                break
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                bad += 1
    return rows, bad


def cell(row, field):
    if not isinstance(row, dict):
        return None
    v = row.get(field)
    if v is None:
        return None
    s = str(v).strip()
    return s if s else None


def audit_tabular(dataset_id, store_id, host, path, mspec, now,
                  structural_windows):
    """Deep checks for one csv/jsonl dataset. Returns (result, findings)."""
    fmt = mspec.get("format", "csv")
    findings = []
    metrics = {}
    result = {"id": dataset_id, "store": store_id, "host": host,
              "path": str(path), "format": fmt}

    try:
        if fmt == "csv":
            header, rows = read_csv_series(path)
            metrics["rows"] = len(rows)
            metrics["columns"] = header
            # schema check
            expected = mspec.get("columns") or []
            missing_cols = [c for c in expected if c not in header]
            if missing_cols:
                findings.append({
                    "check": "schema", "severity": "error",
                    "detail": f"missing columns: {', '.join(missing_cols)}"})
            date_field = mspec.get("date_field") or (
                header[0] if header else None)
            ts_vals = []
            for r in rows:
                raw = cell(r, date_field) if date_field else None
                ts_vals.append((raw, parse_ts(raw)))
        elif fmt == "jsonl":
            rows, bad_lines = read_jsonl_series(path)
            metrics["rows"] = len(rows)
            metrics["unparseable_lines"] = bad_lines
            if bad_lines:
                findings.append({
                    "check": "integrity", "severity": "warn",
                    "detail": f"{bad_lines} unparseable jsonl line(s)"})
            ts_field = mspec.get("ts_field")
            fb = mspec.get("fallback_ts_fields") or []
            ts_vals = []
            for r in rows:
                if not isinstance(r, dict):
                    ts_vals.append((None, None))
                    continue
                raw = cell(r, ts_field) if ts_field else None
                ts = parse_ts(raw)
                for f in fb:
                    if ts is None:
                        raw2 = cell(r, f)
                        ts2 = parse_ts(raw2)
                        if ts2 is not None:
                            raw, ts = raw2, ts2
                ts_vals.append((raw, ts))
            # dedupe_field uniqueness
            df = mspec.get("dedupe_field")
            if df:
                vals = [cell(r, df) for r in rows if isinstance(r, dict)]
                vals = [v for v in vals if v]
                dup = sum(c - 1 for c in Counter(vals).values() if c > 1)
                metrics["dedupe_field"] = df
                metrics["dedupe_duplicates"] = dup
                if dup:
                    findings.append({
                        "check": "integrity", "severity": "error",
                        "detail": f"{dup} duplicate {df} value(s)"})
        else:
            raise ValueError(f"unsupported format {fmt!r}")
    except Exception as exc:  # unreadable / parse failure
        result.update({"status": "error",
                       "detail": f"{type(exc).__name__}: {exc}"})
        return result, findings

    good_ts = sorted(t for _, t in ts_vals if t is not None)
    metrics["first_ts"] = good_ts[0].isoformat() if good_ts else None
    metrics["last_ts"] = good_ts[-1].isoformat() if good_ts else None
    metrics["ts_parsed"] = len(good_ts)
    metrics["ts_total"] = len(ts_vals)

    if not good_ts:
        findings.append({"check": "schema", "severity": "error",
                         "detail": "no parseable timestamps found"})
        result.update({"status": "schema-drift",
                       "detail": "no parseable timestamps", **metrics})
        return result, findings

    # ---- completeness: gaps between consecutive unique dates ----------
    # check_gaps: false for suspension-prone per-instrument panels —
    # a halted/delisted ticker legitimately has no bars, so per-file gap
    # detection is noise-dominated (2026-12-19: 25k findings fleet-wide
    # on 40y archives). Market-calendar completeness stays covered by
    # the index/aggregate series.
    uniq_days = sorted({t.date() for t in good_ts})
    max_gap = mspec.get("max_gap_days")
    raw_gaps, structural, holes = [], [], []
    if mspec.get("check_gaps", True):
        for a, b in zip(uniq_days, uniq_days[1:]):
            gap_days = (b - a).days
            if max_gap is not None and gap_days > float(max_gap):
                win = {"start": a.isoformat(), "end": b.isoformat(),
                       "days": gap_days}
                raw_gaps.append(win)
                covered = any(
                    a >= dt.date.fromisoformat(str(w["start"])) and
                    b <= dt.date.fromisoformat(str(w["end"]))
                    for w in structural_windows)
                if covered:
                    win["structural"] = True
                    structural.append(win)
                else:
                    holes.append(win)
    metrics["raw_gaps_over_threshold"] = raw_gaps
    metrics["structural_gaps"] = structural
    for h in holes:
        findings.append({
            "check": "completeness", "severity": "error",
            "key": f"{h['start']}..{h['end']}",
            "detail": (f"{h['days']}d gap {h['start']} -> {h['end']} "
                       f"(threshold {max_gap}d)")})

    # ---- freshness ------------------------------------------------------
    last_ts = good_ts[-1]
    age_d = days_old(last_ts, now)
    metrics["age_days"] = round(age_d, 2)
    max_age_h = mspec.get("freshness_max_age_hours")
    max_age_d = mspec.get("freshness_max_age_days")
    if max_age_h is not None:
        stale = age_d * 24 > float(max_age_h)
        bound = f"{max_age_h}h"
    elif max_age_d is not None:
        stale = age_d > float(max_age_d)
        bound = f"{max_age_d}d"
    elif max_gap is not None:
        stale = age_d > float(max_gap)
        bound = f"{max_gap}d (derived)"
    else:
        stale, bound = False, "unbounded"
    metrics["freshness_bound"] = bound
    if stale:
        findings.append({
            "check": "freshness", "severity": "error",
            "key": "last_ts",
            "detail": (f"last obs {last_ts.date()} is {age_d:.1f}d old "
                       f"> bound {bound}")})

    # ---- integrity ------------------------------------------------------
    if fmt == "csv" and rows:
        date_field = mspec.get("date_field") or (header[0] if header else None)
        # duplicates on the raw date string — only when the spec
        # declares the date axis unique (event×window study tables
        # legitimately repeat a date across rows)
        if mspec.get("date_unique", True):
            raw_dates = [cell(r, date_field) for r in rows]
            raw_dates = [d for d in raw_dates if d]
            dups = sum(c - 1 for c in Counter(raw_dates).values() if c > 1)
            metrics["duplicate_dates"] = dups
            if dups:
                findings.append({
                    "check": "integrity", "severity": "error",
                    "key": "dup-dates",
                    "detail": f"{dups} duplicate date row(s)"})
        # monotonic non-decreasing in file order
        order = [t for _, t in ts_vals]
        inversions = sum(1 for x, y in zip(order, order[1:])
                         if x is not None and y is not None and y < x)
        metrics["order_inversions"] = inversions
        if inversions:
            findings.append({
                "check": "integrity", "severity": "warn",
                "key": "non-monotonic",
                "detail": f"{inversions} out-of-order row(s)"})
        # null / non-positive key fields. A row whose value fields are
        # ALL empty is a calendar placeholder (e.g. tdex-set50 holiday
        # rows), not corruption — only count partial rows: the key field
        # empty while some sibling field carries data.
        value_fields = [f for f in header if f != date_field]
        empty_rows = sum(
            1 for r in rows
            if not any(cell(r, vf) for vf in value_fields))
        metrics["empty_rows"] = empty_rows
        for f in mspec.get("key_fields") or []:
            nulls = 0
            for r in rows:
                if cell(r, f):
                    continue
                if any(cell(r, vf) for vf in value_fields):
                    nulls += 1
            metrics[f"null_{f}"] = nulls
            if nulls:
                findings.append({
                    "check": "integrity", "severity": "error",
                    "key": f"null-{f}",
                    "detail": f"{nulls} partial row(s) with empty {f}"})
        for f in mspec.get("positive_fields") or []:
            bad = 0
            for r in rows:
                v = cell(r, f)
                if v is None:
                    continue
                try:
                    if float(v) <= 0:
                        bad += 1
                except ValueError:
                    bad += 1
            if bad:
                findings.append({
                    "check": "integrity", "severity": "error",
                    "key": f"nonpositive-{f}",
                    "detail": f"{bad} row(s) with {f} <= 0 or unparseable"})
    elif fmt == "jsonl" and rows:
        # null timestamp rate
        null_ts = sum(1 for _, t in ts_vals if t is None)
        metrics["null_ts"] = null_ts
        if null_ts:
            findings.append({
                "check": "integrity", "severity": "warn",
                "key": "null-ts",
                "detail": f"{null_ts} row(s) without parseable timestamp"})

    # ---- status ---------------------------------------------------------
    checks = {f["check"] for f in findings}
    if "schema" in checks:
        status = "schema-drift"
    elif "completeness" in checks:
        status = "hole"
    elif "integrity" in checks and any(
            f["severity"] == "error" for f in findings
            if f["check"] == "integrity"):
        status = "integrity"
    elif "freshness" in checks:
        status = "stale"
    else:
        status = "ok"
    if structural:
        status = "ok" if status == "ok" else status
        result["structural_note"] = (
            f"{len(structural)} declared structural gap(s) "
            f"(e.g. {structural[0]['start']}..{structural[0]['end']})")
    detail = "; ".join(f["detail"] for f in findings[:4]) or "clean"
    result.update({"status": status, "detail": detail, **metrics})
    return result, findings


def audit_sqlite(dataset_id, store_id, host, path, mspec, now):
    result = {"id": dataset_id, "store": store_id, "host": host,
              "path": str(path), "format": "sqlite"}
    findings = []
    try:
        st = path.stat()
        result["bytes"] = st.st_size
        age_h = (now.timestamp() - st.st_mtime) / 3600.0
        result["age_hours"] = round(age_h, 2)
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            qc = con.execute("PRAGMA quick_check").fetchone()
            result["quick_check"] = qc[0] if qc else None
            if qc and qc[0] != "ok":
                findings.append({"check": "integrity", "severity": "error",
                                 "key": "quick_check",
                                 "detail": f"sqlite quick_check: {qc[0]}"})
        finally:
            con.close()
        max_age_d = mspec.get("freshness_max_age_days")
        if max_age_d is not None and age_h / 24 > float(max_age_d):
            findings.append({
                "check": "freshness", "severity": "error",
                "key": "mtime", "detail":
                f"db file {age_h / 24:.1f}d old > {max_age_d}d"})
        status = ("integrity" if any(f["check"] == "integrity"
                                     for f in findings)
                  else "stale" if any(f["check"] == "freshness"
                                      for f in findings) else "ok")
        result.update({"status": status,
                       "detail": "; ".join(f["detail"] for f in findings[:3])
                                 or "clean"})
    except Exception as exc:
        result.update({"status": "error",
                       "detail": f"{type(exc).__name__}: {exc}"})
    return result, findings


def dir_max_mtime(path, cap=50000):
    """Newest file mtime + file count under dir (read-only walk)."""
    newest, count = 0.0, 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            count += 1
            if count > cap:
                return newest, count
            try:
                mt = os.lstat(os.path.join(root, name)).st_mtime
                if mt > newest:
                    newest = mt
            except OSError:
                continue
    return newest, count


def store_freshness_hours(store, spec_store, grace):
    """Resolve the freshness bound (hours) for store-level checks."""
    if spec_store and spec_store.get("freshness_max_age_hours") is not None:
        return float(spec_store["freshness_max_age_hours"])
    upd = store.get("update") or {}
    if store.get("stale_after_hours") is not None:
        return float(store["stale_after_hours"])
    iv = upd.get("interval_hours")
    if iv:
        return float(iv) * float(grace)
    return None


def audit_store_level(store, spec_store, path, now, grace):
    """Fallback check for stores without deep member specs."""
    kind = store.get("kind")
    result = {"id": store["id"], "store": store["id"],
              "host": store.get("host"), "path": str(path),
              "format": f"store-{kind}"}
    findings = []
    try:
        if kind == "dir":
            newest, count = dir_max_mtime(path)
            result["files"] = count
            mtime = newest
        else:
            mtime = path.stat().st_mtime
        age_h = (now.timestamp() - mtime) / 3600.0 if mtime else None
        result["age_hours"] = round(age_h, 2) if age_h is not None else None
        bound_h = store_freshness_hours(store, spec_store, grace)
        result["freshness_bound_hours"] = bound_h
        if bound_h is not None and age_h is not None and age_h > bound_h:
            findings.append({
                "check": "freshness", "severity": "error",
                "key": "mtime",
                "detail": (f"last write {age_h:.1f}h ago > "
                           f"{bound_h:.0f}h bound")})
        status = "stale" if findings else "ok"
        if spec_store and spec_store.get("known_stale") and findings:
            for f in findings:
                f["known"] = True
            result["known_issue"] = spec_store["known_stale"]
        result.update({"status": status,
                       "detail": "; ".join(f["detail"] for f in findings)
                                 or "clean"})
    except Exception as exc:
        result.update({"status": "error",
                       "detail": f"{type(exc).__name__}: {exc}"})
    return result, findings


def resolve_store_path(store, overrides):
    """Catalog path -> local Path, or None when not host-local."""
    if store["id"] in overrides:
        return Path(overrides[store["id"]]).expanduser()
    p = store.get("path") or ""
    if not p or NONLOCAL_PATH.match(p):
        return None
    return Path(p).expanduser()


def expand_members(store, spec_store, base):
    """Yield (dataset_id, member_spec, abspath) for a store."""
    out = []
    if store.get("kind") == "dir":
        for m in (spec_store or {}).get("members") or []:
            match = m.get("match")
            if not match:
                continue
            for hit in sorted(base.glob(match)):
                if hit.is_file():
                    out.append((f"{store['id']}:{hit.relative_to(base)}",
                                m, hit))
    elif store.get("kind") == "file":
        fspec = (spec_store or {}).get("file")
        if fspec:
            out.append((store["id"], fspec, base))
    return out


def audit_dataset(store, spec_store, spec_defaults, overrides, now):
    """Audit one catalog store on this host -> (result, findings)."""
    sid = store["id"]
    path = resolve_store_path(store, overrides)
    host = store.get("host")
    if path is None:
        return None, []
    if not path.exists():
        res = {"id": sid, "store": sid, "host": host, "path": str(path),
               "status": "missing", "detail": "path does not exist"}
        return res, [{"check": "existence", "severity": "error",
                      "key": "path", "dataset": sid, "store": sid,
                      "detail": f"{sid}: {path} missing"}]

    members = expand_members(store, spec_store, path)
    if members:
        all_results, all_findings = [], []
        for did, mspec, mpath in members:
            fmt = mspec.get("format", "csv")
            # structural windows are per-member — a declared gap in
            # set100.csv must not excuse a hole in set.csv
            windows = mspec.get("structural_gaps") or []
            if fmt == "sqlite":
                res, fnd = audit_sqlite(did, sid, host, mpath, mspec, now)
            else:
                res, fnd = audit_tabular(did, sid, host, mpath, mspec,
                                         now, windows)
            # known_stale propagates to freshness findings
            if spec_store and spec_store.get("known_stale"):
                for f in fnd:
                    if f.get("check") == "freshness":
                        f["known"] = True
                if fnd:
                    res["known_issue"] = spec_store["known_stale"]
            all_results.append(res)
            for f in fnd:
                f["dataset"] = did
                f["store"] = sid
            all_findings.extend(fnd)
        return {"id": sid, "store": sid, "host": host,
                "path": str(path), "kind": store.get("kind"),
                "status": "ok", "datasets": all_results,
                "detail": f"{len(all_results)} dataset(s) checked"}, \
            all_findings
    # store-level fallback
    fspec = (spec_store or {}).get("file") or {}
    if fspec.get("format") == "sqlite" or path.suffix in (".db", ".sqlite"):
        res, fnd = audit_sqlite(sid, sid, host, path, fspec or {}, now)
    else:
        res, fnd = audit_store_level(store, spec_store, path, now,
                                     float(spec_defaults.get(
                                         "freshness_grace_factor", 4.0)))
    for f in fnd:
        f.setdefault("dataset", sid)
        f.setdefault("store", sid)
    return {"id": sid, "store": sid, "host": host,
            "path": str(path), "kind": store.get("kind"),
            "status": res.get("status", "ok"),
            "datasets": [res],
            "detail": res.get("detail", "")}, fnd


def finalize_finding(f, host, now):
    f.setdefault("host", host)
    f["fingerprint"] = fingerprint(
        f.get("dataset") or f.get("store") or "?",
        f.get("check") or "?", f.get("key") or f.get("detail", "")[:60])
    f["known"] = bool(f.get("known"))
    return f


# ------------------------------------------------------------------ board

def post_comment(card, text, board_api):
    body = json.dumps({"id": card, "from": "chaba",
                       "text": text[:1800]}).encode()
    req = urllib.request.Request(
        f"{board_api}/comment", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as exc:
        log(f"  ! comment post failed: {exc}")
        return False


def post_inbox(text, board_api, label="data-quality", tags=None):
    body = json.dumps({
        "text": text[:4000], "label": label, "priority": "medium",
        "tags": tags or ["data-quality", "audit"], "owner": "tony",
        "session": "data-quality-audit"}).encode()
    req = urllib.request.Request(
        f"{board_api}/inbox", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as exc:
        log(f"  ! inbox post failed: {exc}")
        return False


# -------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    ap.add_argument("--spec", default=str(DEFAULT_SPEC))
    ap.add_argument("--host", default=None,
                    help="catalog host key (default: auto-detect)")
    ap.add_argument("--data-root", action="append", default=[],
                    metavar="STORE_ID=PATH",
                    help="override a store's resolved path (testing)")
    ap.add_argument("--store", action="append", default=[],
                    help="audit only these store ids (repeatable)")
    ap.add_argument("--state", default=str(DEFAULT_STATE))
    ap.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    ap.add_argument("--apply", action="store_true",
                    help="commit state + post NEW findings to the board")
    ap.add_argument("--no-post", action="store_true",
                    help="with --apply: update state but skip board posts")
    ap.add_argument("--board-card", default=DEFAULT_BOARD_CARD)
    ap.add_argument("--board-api", default=BOARD_API)
    args = ap.parse_args()

    host = norm_host(args.host) if args.host else auto_host()
    now = dt.datetime.now(dt.timezone.utc)

    catalog = load_yaml(args.catalog)
    spec = load_yaml(args.spec) if Path(args.spec).exists() else {}
    spec_stores = spec.get("stores") or {}
    spec_defaults = spec.get("defaults") or {}

    overrides = {}
    for kv in args.data_root:
        if "=" in kv:
            k, v = kv.split("=", 1)
            overrides[k.strip()] = v.strip()

    only = {s.strip() for v in args.store for s in v.split(",") if s.strip()}
    stores = [s for s in catalog.get("stores") or []
              if norm_host(s.get("host")) == host
              and (not only or s.get("id") in only)
              and s.get("host") not in SKIP_HOSTS
              and s.get("kind") not in SKIP_KINDS]
    skipped = [{"id": s.get("id"), "host": s.get("host"),
                "kind": s.get("kind"),
                "reason": ("non-local host" if s.get("host") in SKIP_HOSTS
                           else "api/feed — probed by catalog/search-index-audit")}
               for s in catalog.get("stores") or []
               if norm_host(s.get("host")) == host
               and (s.get("host") in SKIP_HOSTS
                    or s.get("kind") in SKIP_KINDS)]

    results, findings = [], []
    for store in stores:
        spec_store = spec_stores.get(store["id"])
        try:
            res, fnd = audit_dataset(store, spec_store, spec_defaults,
                                     overrides, now)
        except Exception as exc:
            res = {"id": store["id"], "store": store["id"],
                   "host": store.get("host"), "status": "error",
                   "detail": f"audit error: {type(exc).__name__}: {exc}"}
            fnd = [{"check": "audit", "severity": "error",
                    "key": "exception",
                    "detail": f"{store['id']}: {exc}"}]
        if res is None:
            # endpoint/remote path (http://...) — no local dataset to check
            skipped.append({"id": store.get("id"), "host": store.get("host"),
                            "kind": store.get("kind"),
                            "reason": "remote endpoint — no local path"})
            continue
        results.append(res)
        for f in fnd:
            findings.append(finalize_finding(f, host, now))

    # per-dataset status rollup for store entries
    for res in results:
        if "datasets" in res:
            ds = res["datasets"]
            worst = max((d.get("status", "ok") for d in ds),
                        key=lambda s: STATUS_RANK.get(s, 0), default="ok")
            res["status"] = worst if worst != "ok" else res.get("status", "ok")

    summary = Counter()
    for res in results:
        for d in res.get("datasets") or [res]:
            summary[d.get("status", "ok")] += 1
    summary["findings_total"] = len(findings)
    summary["findings_known"] = sum(1 for f in findings if f.get("known"))

    report = {
        "generated_at": now.isoformat(timespec="seconds"),
        "host": host,
        "mode": "apply" if args.apply else "report",
        "catalog": str(args.catalog),
        "spec": str(args.spec),
        "stores_checked": len(stores),
        "skipped": skipped,
        "summary": dict(summary),
        "stores": results,
        "findings": findings,
    }

    # ---- report artifacts (always written — the audit's product) -------
    rdir = Path(args.report_dir)
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "latest.json").write_text(json.dumps(report, indent=2,
                                               default=str))
    (rdir / "latest.yml").write_text(
        yaml.safe_dump(report, sort_keys=False, allow_unicode=True))
    ts = now.strftime("%Y%m%dT%H%M%SZ")
    (rdir / f"{ts}.json").write_text(json.dumps(report, indent=2,
                                              default=str))
    with open(rdir / "runs.jsonl", "a") as fh:
        fh.write(json.dumps({
            "ts": report["generated_at"], "host": host,
            "mode": report["mode"],
            "stores": len(stores), "summary": dict(summary)}) + "\n")

    # ---- apply: dedupe vs state, post NEW findings ----------------------
    state_path = Path(args.state)
    state = {"version": 1, "findings": {}, "runs": []}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
        except Exception:
            pass
    known_fps = set((state.get("findings") or {}).keys())
    cur_fps = {f["fingerprint"] for f in findings}
    new_findings = [f for f in findings
                    if f["fingerprint"] not in known_fps]
    postable = [f for f in new_findings if not f.get("known")]
    # resolved = prior findings gone THIS run — scoped to datasets that
    # were actually audited (a --store/--limit subset must not report
    # unaudited stores' findings as resolved)
    audited_ids = set()
    for res in results:
        audited_ids.add(res.get("id"))
        for d in res.get("datasets") or []:
            audited_ids.add(d.get("id"))
    sfind_prev = state.get("findings") or {}
    resolved = [fp for fp in known_fps - cur_fps
                if (sfind_prev.get(fp) or {}).get("dataset") in audited_ids]

    posted = {"comment": False, "inbox": False}
    if args.apply and not args.no_post and (postable or resolved):
        lines = [f"data-quality-audit [{host}] "
                 f"{now.date().isoformat()} — {len(postable)} new "
                 f"finding(s), {len(resolved)} resolved"]
        for f in postable[:12]:
            lines.append(f"- {f.get('dataset') or f.get('store')}: "
                         f"{f.get('check')} [{f.get('severity')}] "
                         f"{f.get('detail', '')[:160]}")
        if len(postable) > 12:
            lines.append(f"- ... +{len(postable) - 12} more (see report)")
        if resolved:
            lines.append(f"resolved: {len(resolved)} prior finding(s) "
                         f"no longer present")
        text = "\n".join(lines)
        posted["comment"] = post_comment(args.board_card, text,
                                         args.board_api)
        # inbox gate: error-severity findings other than freshness
        # (stale producers are card-comment material, not inbox alerts)
        serious = [f for f in postable
                   if f.get("severity") == "error"
                   and f.get("check") != "freshness"]
        if serious:
            itext = (f"data-quality-audit [{host}] — "
                     f"{len(serious)} non-freshness finding(s):\n"
                     + "\n".join(
                         f"- {f.get('dataset') or f.get('store')}: "
                         f"{f.get('check')} — {f.get('detail', '')[:140]}"
                         for f in serious[:10]))
            posted["inbox"] = post_inbox(itext, args.board_api)

    # ---- state commit (apply only) --------------------------------------
    state_written = False
    if args.apply:
        sfind = state.setdefault("findings", {})
        for f in findings:
            fp = f["fingerprint"]
            ent = sfind.get(fp) or {"first_seen": report["generated_at"]}
            ent["last_seen"] = report["generated_at"]
            ent.update({"dataset": f.get("dataset") or f.get("store"),
                        "check": f.get("check"),
                        "severity": f.get("severity"),
                        "detail": (f.get("detail") or "")[:200],
                        "known": bool(f.get("known"))})
            sfind[fp] = ent
        # prune entries unseen for >180 days
        cutoff = (now - dt.timedelta(days=180)).isoformat()
        sfind = {k: v for k, v in sfind.items()
                 if (v.get("last_seen") or "") >= cutoff}
        state["findings"] = sfind
        state.setdefault("runs", []).append({
            "ts": report["generated_at"], "host": host,
            "new": len(postable), "resolved": len(resolved),
            "summary": dict(summary)})
        state["runs"] = state["runs"][-50:]
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, indent=2))
        state_written = True

    # ---- stdout summary ---------------------------------------------------
    out = {
        "host": host, "mode": report["mode"],
        "stores_checked": len(stores),
        "datasets": sum(len(r.get("datasets") or []) for r in results),
        "summary": dict(summary),
        "new_findings": len(postable),
        "known_findings": summary.get("findings_known", 0),
        "resolved": len(resolved) if args.apply else 0,
        "posted": posted if args.apply else {},
        "state_written": state_written,
        "report": str(rdir / "latest.json"),
    }
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
