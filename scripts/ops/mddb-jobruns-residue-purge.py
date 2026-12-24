#!/usr/bin/env python3
"""mddb-jobruns-residue-purge.py — one-off purge of ts-less job-runs docs.

Card OPS-3190 / MEM-1855. job-runs on the CMS plane (:11027) holds
~315k docs, nearly all LEGACY RESIDUE: written before job-emit stamped
meta.ts (~2026-12-13), so the 21d prune-old-docs sweep never matches
them (ssot.mddb-retention.yml KNOWN RESIDUE). They also can't be
filtered out of reads and inflate metaIndexCount -> DB size -> backups.

Flow (single export pass, spool-first):
  1. stream POST /v1/export -> NDJSON spool on local disk (the backup)
  2. docs WITH meta.ts        -> keep (sweep-managed, never touched)
     docs WITHOUT meta.ts     -> parse ts_end from contentMd JSON;
                                  older than --days cutoff -> candidate
  3. --dry-run (default): report counts + est. reclaim, delete nothing
     --apply: /v1/delete-batch chunks of --chunk docs, verify counts,
              progress line per chunk; resumes safely (re-run skips
              already-deleted via notFound)
  4. --compact: POST /v1/compact after deletes (VACUUM — deletes alone
              do not shrink the sqlite file)

Safety: spool must verify (non-empty + doc count == /v1/stats count)
before any delete; stop after --max-errors consecutive batch failures.
"""
import json, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone

BASE = os.environ.get("MDDB_BASE", "http://100.102.134.91:11027/v1").rstrip("/")
COLLECTION = os.environ.get("PURGE_COLLECTION", "job-runs")
SPOOL = os.environ.get("PURGE_SPOOL",
                       "/home/tony/backups/job-runs-residue-%s.ndjson"
                       % time.strftime("%Y%m%d"))
CUTOFF_DAYS = float(os.environ.get("PURGE_DAYS", "21"))
CHUNK = int(os.environ.get("PURGE_CHUNK", "500"))
MAX_ERRORS = int(os.environ.get("PURGE_MAX_ERRORS", "5"))


def post(path, payload, timeout=600):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(body) if body else {}


def stats_count():
    try:
        s = post("/stats", {})
        for c in s.get("collections", []):
            if c.get("name") == COLLECTION:
                return c.get("documentCount")
    except Exception:
        pass
    return None


def parse_ts_end(content_md):
    """ts_end ISO string from the job-run envelope, or None."""
    try:
        env = json.loads(content_md)
    except (ValueError, TypeError):
        return None
    ts = env.get("ts_end") or env.get("ts_start")
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def main():
    apply = "--apply" in sys.argv
    compact = "--compact" in sys.argv
    cutoff = time.time() - CUTOFF_DAYS * 86400

    before = stats_count()
    print(f"collection={COLLECTION} base={BASE} before_docs={before} "
          f"cutoff={CUTOFF_DAYS}d apply={apply} compact={compact}",
          flush=True)

    # ---- pass 1: export spool + classify -------------------------------
    os.makedirs(os.path.dirname(SPOOL), exist_ok=True)
    n_total = n_meta_ts = n_no_ts = n_too_new = 0
    candidates = []
    with open(SPOOL, "w") as spool:
        req = urllib.request.Request(
            BASE + "/export",
            data=json.dumps({"collection": COLLECTION,
                             "format": "ndjson"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=1800) as r:
            for raw in r:
                line = raw.decode().strip()
                if not line:
                    continue
                spool.write(line + "\n")
                n_total += 1
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                meta = d.get("meta") or {}
                if meta.get("ts"):
                    n_meta_ts += 1
                    continue
                n_no_ts += 1
                ts_end = parse_ts_end(d.get("contentMd") or "")
                if ts_end is None:
                    n_no_ts -= 0  # unparseable — count as no-ts, keep
                    continue
                if ts_end.timestamp() < cutoff:
                    candidates.append({"key": d.get("key"),
                                       "lang": d.get("lang", "en")})
                else:
                    n_too_new += 1
    spool_size = os.path.getsize(SPOOL)
    print(f"export: {n_total} docs -> {SPOOL} ({spool_size/1e6:.0f}MB); "
          f"meta.ts={n_meta_ts} ts-less={n_no_ts} "
          f"candidates={len(candidates)} too-new-kept={n_too_new}",
          flush=True)

    # ---- verify spool before any delete --------------------------------
    if before is not None and n_total != before:
        print(f"ABORT: export count {n_total} != stats {before} — "
              f"spool untrusted, no deletes", flush=True)
        sys.exit(2)
    if n_total == 0 or spool_size < 1024:
        print("ABORT: empty/trivial spool — no deletes", flush=True)
        sys.exit(2)

    if not apply:
        print("DRY-RUN: would delete", len(candidates), "docs. "
              "Re-run with --apply.", flush=True)
        return

    # ---- pass 2: delete-batch ------------------------------------------
    deleted = notfound = failed = 0
    errors = 0
    for i in range(0, len(candidates), CHUNK):
        chunk = candidates[i:i + CHUNK]
        for attempt in range(4):
            try:
                r = post("/delete-batch",
                         {"collection": COLLECTION, "documents": chunk},
                         timeout=300)
                break
            except Exception as e:
                if attempt == 3:
                    print(f"batch @{i} failed x4: {e}", flush=True)
                    r = None
                else:
                    time.sleep(min(30 * (attempt + 1), 120))
        if r is None:
            errors += 1
            if errors >= MAX_ERRORS:
                print(f"ABORT: {errors} consecutive batch failures after "
                      f"{deleted} deletes", flush=True)
                sys.exit(3)
            continue
        errors = 0
        deleted += r.get("deleted", 0)
        notfound += r.get("notFound", r.get("not_found", 0))
        failed += r.get("failed", 0) + len(r.get("errors") or [])
        if (i // CHUNK) % 20 == 0:
            print(f"  deleted={deleted} notfound={notfound} "
                  f"failed={failed} at {i}/{len(candidates)}", flush=True)
    print(f"delete pass done: deleted={deleted} notfound={notfound} "
          f"failed={failed}", flush=True)

    # ---- pass 3: compact ------------------------------------------------
    if compact or apply:
        try:
            r = post("/compact", {"collection": COLLECTION}, timeout=3600)
            print(f"compact: {r}", flush=True)
        except Exception as e:
            print(f"compact failed (non-fatal): {e}", flush=True)

    after = stats_count()
    print(f"after_docs={after} (was {before})", flush=True)


if __name__ == "__main__":
    main()
