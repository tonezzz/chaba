#!/usr/bin/env python3
"""gmail-mail-census — sender census over old Gmail via systematic sample.

Phase C of card gmail-old-mail-triage-plan (OPS-2680). The SAMPLE-FIRST
backfill needs per-sender/per-domain counts, tier suggestions and sample
subjects BEFORE any bulk trash. A full metadata fetch of ~69k msgs is
quota-prohibitive; instead:

  1. messages.list pages collect EVERY message id for the query
     (id-only pages, ~5 units/call — cheap even for 70k msgs).
  2. A systematic sample takes every Nth id. List order is
     newest-first, so a fixed stride samples uniformly across the whole
     date range — no date-window bias.
  3. format=metadata GET (From/Subject/Date) per sampled id, threaded
     + paced like gmail-mail-archive.py fetch_meta.
  4. Rows land in JSONL (resumable — ids already present are skipped).

  report  aggregates the JSONL by sender address and sender domain:
     count, date span, label histogram (INBOX/TRASH/UNREAD/Archive-ish),
     up to 3 sample subjects. Extrapolation to the population uses the
     stride recorded in the file's _meta line.

Tier classification is intentionally NOT here — rules live in
docs/ssot/apps/ssot.apps.mail-triage.yml; join them in the report step.

Usage:
  gmail-mail-census.py collect "in:anywhere older_than:730d" \
      --out census-2yr.jsonl --sample-every 8
  gmail-mail-census.py report --in census-2yr.jsonl [--json]

Env: CHABA_REPO, GMAIL_PY.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("CHABA_REPO", HOME / "CascadeProjects/chaba"))
GMAIL_PY = Path(os.environ.get("GMAIL_PY", REPO / "scripts" / "gmail.py"))
LOCK_FILE = "/tmp/gmail-mail-census.lock"
WORKERS = int(os.environ.get("GMAIL_CENSUS_WORKERS", "4"))
PACE = 0.05
MAX_SUBJECTS = 3

_spec = importlib.util.spec_from_file_location("gmail_client", GMAIL_PY)
gmail = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gmail)


def headers_of(msg):
    return {h["name"].lower(): h["value"]
            for h in msg.get("payload", {}).get("headers", [])}


def sender_addr(frm):
    """'Name <a@b.c>' -> 'a@b.c' (lowercased); bare addr passes through."""
    m = re.search(r"<([^>]+)>", frm or "")
    addr = (m.group(1) if m else (frm or "")).strip().lower()
    return addr if "@" in addr else (frm or "?").strip().lower()[:80]


def sender_domain(frm):
    addr = sender_addr(frm)
    return addr.rsplit("@", 1)[1] if "@" in addr else "?"


def list_ids(query, max_ids):
    """Every message id matching query, newest-first."""
    stubs = gmail.api_list(
        "messages", {"q": query}, max_items=max_ids)
    return [s["id"] for s in stubs if s.get("id")]


def load_done(path):
    done, meta = set(), None
    if path.exists():
        with open(path, errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("_meta"):
                    meta = row["_meta"]
                elif row.get("id"):
                    done.add(row["id"])
    return done, meta


def cmd_collect(args):
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done, meta = load_done(out)
    if meta and (meta.get("query") != args.query
                 or meta.get("sample_every") != args.sample_every):
        sys.exit(f"{out} was written for query={meta.get('query')!r} "
                 f"stride={meta.get('sample_every')}; pick a new --out "
                 "or matching args")

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another census run holds the lock — exiting")
        return 0

    print(f"listing ids for: {args.query}", file=sys.stderr)
    ids = list_ids(args.query, args.max_ids)
    print(f"population ids: {len(ids)}", file=sys.stderr)
    sampled = ids[::args.sample_every]
    todo = [m for m in sampled if m not in done]
    if args.fetch_cap:
        todo = todo[:args.fetch_cap]
    if args.shuffle_seed is not None:
        # Deterministic interleave: a partial run then still covers the
        # whole date range instead of only the newest slice (list order
        # is newest-first). Seeded so resumes fetch in the same order.
        todo.sort(key=lambda m: hashlib.sha256(
            f"{args.shuffle_seed}:{m}".encode()).hexdigest())
    print(f"sampled {len(sampled)} (stride {args.sample_every}), "
          f"{len(done)} already done, {len(todo)} to fetch",
          file=sys.stderr)
    if not todo and done:
        print("nothing to do — output already complete", file=sys.stderr)
        return 0

    def one(mid):
        try:
            m = gmail.api("GET", f"messages/{mid}", {
                "format": "metadata",
                "metadataHeaders": ["From", "Subject", "Date"]})
        except SystemExit as e:
            print(f"  ! metadata fetch failed {mid}: {e}",
                  file=sys.stderr)
            return None
        time.sleep(PACE)
        h = headers_of(m)
        return {
            "id": mid,
            "from": h.get("from", ""),
            "subject": h.get("subject", "")[:200],
            "date": h.get("date", "")[:60],
            "labels": m.get("labelIds") or [],
            "snippet": (m.get("snippet") or "")[:160],
        }

    n = 0
    with open(out, "a") as f:
        if not done:
            f.write(json.dumps({"_meta": {
                "query": args.query,
                "sample_every": args.sample_every,
                "population_ids": len(ids),
                "sampled_ids": len(sampled),
                "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            }}, ensure_ascii=False) + "\n")
            f.flush()
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            for row in ex.map(one, todo):
                n += 1
                if row:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                if n % 250 == 0:
                    f.flush()
                    print(f"  fetched {n}/{len(todo)}", file=sys.stderr)
        f.flush()
    print(f"wrote {n} rows -> {out}", file=sys.stderr)
    return 0


def _iter_rows(path):
    with open(path, errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def _parse_dt(s):
    try:
        return parsedate_to_datetime(s or "")
    except Exception:
        return None


def _new_bucket():
    return {"n": 0, "first": None, "last": None,
            "labels": Counter(), "subjects": [], "senders": Counter()}


def _add(bucket, row):
    bucket["n"] += 1
    bucket["labels"].update(row.get("labels") or [])
    bucket["senders"][sender_addr(row.get("from", ""))] += 1
    dt = _parse_dt(row.get("date", ""))
    iso = dt.isoformat() if dt else (row.get("date") or "")[:16]
    if iso:
        if bucket["first"] is None or iso < bucket["first"]:
            bucket["first"] = iso
        if bucket["last"] is None or iso > bucket["last"]:
            bucket["last"] = iso
    subj = (row.get("subject") or "").strip()
    if subj and len(bucket["subjects"]) < MAX_SUBJECTS:
        bucket["subjects"].append(subj)


def _emit(bucket):
    lab = bucket["labels"]
    return {
        "n": bucket["n"],
        "first": bucket["first"], "last": bucket["last"],
        "inbox": lab.get("INBOX", 0), "unread": lab.get("UNREAD", 0),
        "trash": lab.get("TRASH", 0),
        "top_senders": bucket["senders"].most_common(5),
        "sample_subjects": bucket["subjects"],
    }


def cmd_report(args):
    by_sender, by_domain = {}, {}
    metas = []
    rows = 0
    for path in args.input:
        for row in _iter_rows(path):
            if row.get("_meta"):
                metas.append(row["_meta"])
                continue
            if not row.get("id"):
                continue
            rows += 1
            s = sender_addr(row.get("from", ""))
            d = sender_domain(row.get("from", ""))
            _add(by_sender.setdefault(s, _new_bucket()), row)
            _add(by_domain.setdefault(d, _new_bucket()), row)

    stride = metas[0].get("sample_every") if metas else None
    pop = metas[0].get("population_ids") if metas else None

    def sorted_emit(buckets):
        return {k: _emit(v) for k, v in
                sorted(buckets.items(),
                       key=lambda kv: -kv[1]["n"])}

    out = {
        "rows": rows,
        "meta": metas,
        "extrapolation": {
            "sample_every": stride,
            "population_ids": pop,
            "note": ("est = n * sample_every; valid only when the "
                     "sample is a uniform stride over the full id "
                     "frame") if stride else "no _meta — raw counts",
        },
        "by_domain": sorted_emit(by_domain),
        "by_sender": sorted_emit(by_sender),
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    print(f"rows={rows}  stride={stride}  population={pop}")
    if stride and pop:
        print(f"est population covered: ~{rows * stride:,} "
              f"(frame {pop:,})")
    print("\nTOP DOMAINS (sampled n | est | inbox | trash | span | "
          "top sender)")
    for d, b in list(out["by_domain"].items())[: args.top]:
        est = f"{b['n'] * stride:,}" if stride else "-"
        ts = b["top_senders"][0][0] if b["top_senders"] else "?"
        print(f"  {b['n']:5d} | {est:>7} | {b['inbox']:4d} | "
              f"{b['trash']:4d} | {str(b['first'])[:10]}→"
              f"{str(b['last'])[:10]} | {ts[:48]}")
    print("\nTOP SENDERS")
    for s, b in list(out["by_sender"].items())[: args.top]:
        est = f"{b['n'] * stride:,}" if stride else "-"
        print(f"  {b['n']:5d} | {est:>7} | {b['inbox']:4d} | "
              f"{b['trash']:4d} | {s[:60]}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("query")
    c.add_argument("--out", required=True)
    c.add_argument("--sample-every", type=int, default=8)
    c.add_argument("--max-ids", type=int, default=200000)
    c.add_argument("--fetch-cap", type=int, default=0)
    c.add_argument("--shuffle-seed", type=int, default=None,
                   help="interleave fetch order deterministically so a "
                        "partial run stays date-uniform")
    r = sub.add_parser("report")
    r.add_argument("--in", dest="input", action="append", required=True)
    r.add_argument("--json", action="store_true")
    r.add_argument("--top", type=int, default=60)
    args = ap.parse_args()
    if args.cmd == "collect":
        return cmd_collect(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
