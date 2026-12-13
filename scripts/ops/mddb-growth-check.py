#!/usr/bin/env python3
"""mddb-growth-check.py — mddb-ops bbolt growth monitor (MEM-1870).

Daily probe of mddb-ops (:11026 on idc03) /v1/stats + /metrics:

  - databaseSize      — bbolt file bytes; high-water mark, never
                        shrinks until `mddbd -compact-db` (offline)
  - per-collection doc counts
  - write-tx rate     — delta of mddb_db_write_transactions_total over
                        wall-clock between consecutive samples (counter
                        resets on restart -> rate reported null that run)
  - growth_24h        — db_size delta vs the sample closest to 24h back
                        in stats.jsonl (null until a day of history)

Writes reports/mddb-growth/{latest.json,stats.jsonl} (reports/ is
gitignored — local artifacts) and, with --emit, posts a deduped
board-api /inbox note when the threshold signature changes (state in
~/var/chaba/mddb-growth-check.json — same pattern as
timer-catalog-audit.py). mddb-ops down (e.g. mid-compaction) is recorded
as status=unreachable and never trips thresholds.

Thresholds (GiB / tx per second) — tuned from the 2026-12-06 tx-storm
(~168 tx/s sustained, 30G file, idc03 / at 93%):
  FILE_GT    15  — compact before disk pressure; the playbook's own
                    headroom gate needs ~1.2x DB size free
  GROWTH_DAY  8  — sustained regrowth worth a look
  TX_RATE   200  — write-path congestion early warning

Compaction (when thresholds trip):
  ansible-run.sh playbooks/mddb-ops-maintenance.yml --limit idc03 \
    --tags compact -e mddb_ops_compact_apply=true
(requires PR #320 merged — compact lane fixes)

Usage: mddb-growth-check.py [--dry-run] [--emit]
Env: MDDB_OPS_URL (default http://100.102.134.91:11026),
     BOARD_API   (default https://idc03.taila0626a.ts.net:10000)
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPORT_DIR = REPO / "reports" / "mddb-growth"
STATE = Path.home() / "var" / "chaba" / "mddb-growth-check.json"
MDDB_OPS_URL = (os.environ.get("MDDB_OPS_URL")
                or "http://100.102.134.91:11026").rstrip("/")
BOARD_API = (os.environ.get("BOARD_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")

FILE_GT_GIB = 15.0
GROWTH_DAY_GIB = 8.0
TX_RATE = 200.0
GIB = 1024 ** 3


def dt_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_json(path: str, timeout: int = 20):
    req = urllib.request.Request(MDDB_OPS_URL + path)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def fetch_text(path: str, timeout: int = 20) -> str:
    req = urllib.request.Request(MDDB_OPS_URL + path)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def metric_value(text: str, name: str):
    for line in text.splitlines():
        if line.startswith(name):
            try:
                return float(line.rsplit(" ", 1)[-1])
            except ValueError:
                return None
    return None


def collect():
    """-> sample dict, or {'status': 'unreachable', 'error': ...}."""
    try:
        stats = fetch_json("/v1/stats")
        metrics = fetch_text("/metrics")
    except Exception as e:
        return {"ts": dt_now(), "status": "unreachable", "error": str(e)}
    collections = {
        c.get("name"): c.get("documentCount", 0)
        for c in stats.get("collections", [])
    }
    return {
        "ts": dt_now(),
        "status": "ok",
        "databaseSize": stats.get("databaseSize"),
        "totalDocuments": stats.get("totalDocuments"),
        "collections": collections,
        "tx_total": metric_value(metrics, "mddb_db_write_transactions_total"),
        "uptime_s": metric_value(metrics, "mddb_uptime_seconds"),
    }


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text())
        except Exception:
            pass
    return {}


def growth_24h(now_size, samples):
    """db_size delta vs the sample closest to 24h old (20-36h window)."""
    if now_size is None:
        return None
    now = datetime.now(timezone.utc)
    best = None
    for s in samples:
        try:
            ts = datetime.strptime(s["ts"], "%Y-%m-%dT%H:%M:%SZ") \
                .replace(tzinfo=timezone.utc)
        except Exception:
            continue
        age_h = (now - ts).total_seconds() / 3600
        if 20 <= age_h <= 36 and s.get("databaseSize") is not None:
            if best is None or abs(age_h - 24) < abs(best[0] - 24):
                best = (age_h, s["databaseSize"])
    if best is None:
        return None
    return round((now_size - best[1]) / GIB, 2)


def evaluate(sample, state, samples):
    """-> (enriched sample, trips dict)."""
    out = dict(sample)
    trips = {}
    if sample.get("status") != "ok":
        return out, trips

    size = sample.get("databaseSize")
    out["db_size_gib"] = round(size / GIB, 2) if size else None
    out["total_documents"] = sample.get("totalDocuments")

    prev = state.get("last_sample") or {}
    tx_now, tx_prev = sample.get("tx_total"), prev.get("tx_total")
    t_now = datetime.now(timezone.utc).timestamp()
    try:
        t_prev = datetime.strptime(prev["ts"], "%Y-%m-%dT%H:%M:%SZ") \
            .replace(tzinfo=timezone.utc).timestamp()
    except Exception:
        t_prev = None
    if None not in (tx_now, tx_prev, t_prev) and tx_now >= tx_prev \
            and t_now > t_prev:
        out["tx_rate"] = round((tx_now - tx_prev) / (t_now - t_prev), 1)
    else:
        out["tx_rate"] = None  # counter reset (restart) or first sample

    out["growth_24h_gib"] = growth_24h(size, samples)

    if out["db_size_gib"] is not None and out["db_size_gib"] > FILE_GT_GIB:
        trips["file_gt"] = f"db {out['db_size_gib']}GiB > {FILE_GT_GIB}GiB"
    if out["growth_24h_gib"] is not None \
            and out["growth_24h_gib"] > GROWTH_DAY_GIB:
        trips["growth_day"] = \
            f"+{out['growth_24h_gib']}GiB/24h > {GROWTH_DAY_GIB}GiB"
    if out["tx_rate"] is not None and out["tx_rate"] > TX_RATE:
        trips["tx_rate"] = f"{out['tx_rate']} tx/s > {TX_RATE}"
    return out, trips


def post_inbox(text: str):
    body = {"text": text[:3500], "label": "mddb-growth-check",
            "priority": "medium", "tags": ["ops", "mddb", "disk"],
            "owner": "tony"}
    req = urllib.request.Request(
        BOARD_API + "/inbox", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="probe + evaluate only; no files, no posts")
    ap.add_argument("--emit", action="store_true",
                    help="post /inbox note when the threshold signature "
                         "changes (implies writes)")
    args = ap.parse_args()

    state = load_state()
    samples = []
    if not args.dry_run:
        stats_jsonl = REPORT_DIR / "stats.jsonl"
        if stats_jsonl.exists():
            for line in stats_jsonl.read_text().splitlines()[-400:]:
                try:
                    samples.append(json.loads(line))
                except Exception:
                    pass

    sample = collect()
    enriched, trips = evaluate(sample, state, samples)

    if args.dry_run:
        print(json.dumps(enriched, indent=2, default=str))
        print("trips:", trips or "none")
        return 0

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "latest.json").write_text(
        json.dumps(enriched, indent=2, default=str) + "\n")
    with open(REPORT_DIR / "stats.jsonl", "a") as f:
        f.write(json.dumps(enriched, default=str) + "\n")

    sig = hashlib.sha256(json.dumps(
        sorted(trips.items()), sort_keys=True).encode()).hexdigest()[:16]
    STATE.parent.mkdir(parents=True, exist_ok=True)

    if sample.get("status") == "ok":
        state["last_sample"] = {
            "ts": sample["ts"], "db_size": sample.get("databaseSize"),
            "tx_total": sample.get("tx_total")}

    if args.emit:
        # Post on a real transition only: a threshold trip, a change in
        # the trip set, or recovery after a trip. A quiet first run
        # (alert_sig unset, no trips) must not post "back under
        # thresholds" — that phrasing only makes sense after an alert.
        prev_sig = state.get("alert_sig")
        if prev_sig != sig and (trips or prev_sig):
            if trips:
                lines = ["mddb-growth-check: mddb-ops thresholds tripped:", ""]
                lines += [f"- {k}: {v}" for k, v in sorted(trips.items())]
                lines += ["",
                          f"db_size={enriched.get('db_size_gib')}GiB "
                          f"docs={enriched.get('total_documents')} "
                          f"tx_rate={enriched.get('tx_rate')}/s "
                          f"growth_24h={enriched.get('growth_24h_gib')}GiB",
                          "compact: ansible-run.sh "
                          "playbooks/mddb-ops-maintenance.yml --limit idc03 "
                          "--tags compact -e mddb_ops_compact_apply=true"]
            else:
                lines = ["mddb-growth-check: back under thresholds "
                         f"(was sig {state.get('alert_sig')})"]
            try:
                post_inbox("\n".join(lines))
                print(f"inbox note posted sig={sig}")
            except Exception as e:
                print(f"inbox post failed: {e}", file=sys.stderr)
                return 1
        else:
            print(f"threshold signature {sig} unchanged — no note")
        state["alert_sig"] = sig

    STATE.write_text(json.dumps(state, indent=2))
    print(f"mddb-growth-check {sample['ts']}: "
          f"status={sample.get('status')} "
          f"db={enriched.get('db_size_gib')}GiB "
          f"docs={enriched.get('total_documents')} "
          f"tx_rate={enriched.get('tx_rate')}/s "
          f"growth24h={enriched.get('growth_24h_gib')}GiB "
          f"trips={list(trips) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
