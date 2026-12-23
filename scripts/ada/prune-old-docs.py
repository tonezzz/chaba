#!/usr/bin/env python3
"""prune-old-docs.py — retention sweep for append-only MDDB collections.

Deletes docs whose timestamp meta is older than the collection's retention
window. Append-only collections grow forever otherwise — this is the
standing rule, run inside the export-transcripts refresh chain.

Retention policy is DECLARED in
  docs/ssot/infrastructure/ssot.mddb-retention.yml
and loaded at run time (MEM-1701 option b / card
mddb-ops-host-logs-retention). The built-in POLICY below is only a
fallback for running outside a repo checkout. Summary of the declared
policy: host-logs 3d on mddb-ops :11026 (bulk export+delete-batch) +
14d residue on the leader, ada-ha-events-*/snapshots-* 30d on both ops
bases, ada-ha-bank-devin-handoff job//answer//lesson/ ledger prefixes
30d/180d (scoped bulk rules — key_prefixes/meta_any, 2026-12-07).
Deliberately NOT pruned: ada-ha-scenario-reports and
ops-digests are authored artifacts (each doc is a report), spec/memory
keys of every bank collection, and every other ada-ha-bank-* / kb-* /
chaba-* / cms collection is bounded by maxRevisions instead.

  prune-old-docs.py             # sweep all collections in the policy
  prune-old-docs.py --dry-run   # count what would be deleted
  prune-old-docs.py --budget-seconds 540   # stop cleanly after N seconds
                                # (0 = unlimited; partial progress always
                                # resumes next run — deletes are per-doc)
"""

import json
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

MDDB = "http://100.102.134.91:11023/v1"
# ops telemetry lives on the no-embed ops DB (ssot.log-digest-standard)
OPS_MDB = os.environ.get("MDDB_OPS_URL",
                         "http://100.102.134.91:11026/v1").rstrip("/")
# ada-ha-* telemetry lives on a DIFFERENT ops store — mddb-ops on idc02
# (docs/kb/mddb-ops-split.md). Distinct env name so a host-logs
# MDDB_OPS_URL pin can't misroute the ada sweep.
ADA_OPS_MDB = os.environ.get("MDDB_ADA_OPS_URL",
                             "http://100.123.163.11:11025/v1").rstrip("/")
# CMS plane — job-runs run ledger + ada-cms-pages etc. on :11027
# (ssot.mddb-write-door.yml mddb_banks.cms; card
# job-run-distill-mddb-scan-fix added the first retention sweep here).
CMS_MDB = os.environ.get(
    "MDDB_CMS_URL",
    os.environ.get("MDDB_BASE",
                   "http://100.102.134.91:11027/v1")).rstrip("/")

# host-logs is ~260k+ docs across both DBs — 100-doc pages made the list
# phase alone take ~30min (0.7s/page). mddb 2.18.x caps /search limit at
# 1000 (X-Limit header; the loop below honors it), so PAGE_SIZE is now a
# request ceiling, not the page size. /delete-batch collapses the delete
# phase into single-transaction chunks.
PAGE_SIZE = 5000
DELETE_CHUNK = 1000
# /v1/search has no keyset/cursor (verified against deployed 2.15.3/2.18.10
# and upstream ≤2.19.13): offset is the only paging param, and the default
# sort is updatedAt — which reshuffles under every write, so concurrent
# bulk writes shift the offset window and stale docs get skipped
# (sweep-pagination-offset-keyset card). Three mitigations:
#   sort=key asc      — write-stable order (keys are immutable)
#   filter {ts: lt}   — server-side meta predicate (mddb ≥2.18; ignored by
#                       older servers, which fall back to the full scan +
#                       the same client-side check) so enumeration only
#                       touches expired docs instead of the whole collection
#   MAX_PASSES        — re-sweep until a pass deletes nothing, catching
#                       docs skipped by mid-sweep foreign inserts/deletes
MAX_PASSES = 5

# mddb ≥2.18.8 has POST /v1/documents:deleteWhere (GO-045): the server
# evaluates the meta filter once per call and deletes up to `limit`
# documents per call, returning nextCursor to continue. This replaced the
# /v1/search enumeration below on large collections — searchDocuments
# materializes EVERY matching doc per request (O(matches) per page, so
# paging 390k expired docs was ~390 requests × ~45s ≈ hours; ADA-1485,
# 2026-11-27). deleteWhere still walks the meta index per call but only
# loads/deletes `limit` docs, so a call is ~seconds not ~a minute.
# limit stays at 1000 (server max 10000) because mddb's HTTP write timeout
# is 120s — a call that deletes for longer loses its response (the deletes
# still commit server-side; the next chain restart just re-matches what is
# left, deletes are idempotent).
WHERE_LIMIT = 1000
WHERE_CALL_TIMEOUT = 110  # just under the server's 120s write timeout

# Collections whose expired set is a large fraction of the collection
# take the export->delete-batch path (sweep_bulk) instead of deleteWhere:
# deleteWhere re-evaluates the meta filter over the whole collection per
# call (~110s fixed on host-logs) — ~55 docs/min, ~120h to drain
# (mddb-ops-host-logs-400k-expired-docs-del-e01433). host-logs expires
# ~84k docs/day, which deleteWhere cannot keep up with even at steady
# state. One streaming /v1/export (~45s for 750k docs) + /v1/delete-batch
# chunks of exact keys drains in ~1-3h and stays ahead of the inflow.
BULK = {"host-logs"}

# sweep_bulk delete pacing (2026-12-06, MEM-1855 tx-storm dig): un-paced
# DELETE_CHUNK=1000 calls are the same shape that piled orphaned write
# txs onto the single bbolt lock on 2026-11-30/12-04 — a chunk that
# outlives the server write timeout still commits server-side. 500-doc
# chunks + 1s spacing keep each tx short and leave ingest slots between
# deletes; the drain-verified shape was 200 docs + 1s (~23 docs/s), so
# ~39k/day expired drains in ~30-60min, well inside the job's 3h cap.
BULK_DELETE_CHUNK = 500
BULK_DELETE_DELAY = 1.0

# collection -> (timestamp meta key, retention days)
POLICY = {"host-logs": ("ts", 3)}
ADA_INSTANCES = ("tony", "michael", "kk", "chaba", "dev",
                 "kk-dev", "tony-dev")
for _inst in ADA_INSTANCES:
    POLICY[f"ada-ha-events-{_inst}"] = ("period_end", 30)
    POLICY[f"ada-ha-snapshots-{_inst}"] = ("refreshed_at", 30)
# collections served from an ops DB instead of the leader — host-logs
# on idc03 :11026, ada-ha-* telemetry on idc02 :11025 (the mddb-ops
# split moved them; the leader copies are frozen residue — sweeping
# them is harmless but pointless, the live copies grow there).
COLLECTION_BASE = {"host-logs": OPS_MDB}
ADA_BASES = (ADA_OPS_MDB, MDDB)

# Declared retention policy — SSOT is authoritative when present.
POLICY_FILE = (Path(__file__).resolve().parents[2]
               / "docs" / "ssot" / "infrastructure"
               / "ssot.mddb-retention.yml")
# bank name (ssot.mddb-retention.yml banks:) -> resolved base URL.
# Env overrides are already baked into the constants above.
BANK_URLS = {"leader": MDDB, "ops": OPS_MDB, "ada_ops": ADA_OPS_MDB,
             "cms": CMS_MDB}


def _ssot_entries() -> list | None:
    """Load declared sweeps from ssot.mddb-retention.yml.

    Returns a list of {collection, base, ts_key, days, path} dicts, or
    None when the file is missing/unreadable (caller falls back to the
    built-in policy). `path` is 'bulk' (export+delete-batch) or 'auto'
    (deleteWhere with /v1/search fallback)."""
    try:
        import yaml
        doc = yaml.safe_load(POLICY_FILE.read_text()) or {}
    except Exception:
        return None
    out = []
    for s in doc.get("sweeps") or []:
        coll_t = s.get("collection")
        if not coll_t:
            continue
        instances = s.get("instances")
        names = ([coll_t.replace("{instance}", str(i))
                  for i in instances] if instances else [coll_t])
        days = s.get("max_age_days")
        if days is None:
            continue
        days = float(days)
        if days.is_integer():
            days = int(days)
        ts_key = s.get("ts_key") or "ts"
        path = s.get("path") or "auto"
        # Optional scoping (added 2026-12-07 for ada-ha-bank-devin-handoff
        # ledger prefixes): key_prefixes limits deletion to docs whose key
        # starts with one of the prefixes; meta_any requires the doc's
        # meta[field] list to intersect the allowed values (e.g. terminal
        # job statuses only — running docs are live state, never swept).
        # Scoped entries MUST use path=bulk: deleteWhere/search have no
        # key-prefix predicate, and an unscoped fallback would delete
        # out-of-scope docs (specs, memory) — the bulk path is the only
        # one that applies the scope client-side per doc.
        key_prefixes = s.get("key_prefixes")
        meta_any = s.get("meta_any")
        for bank in s.get("banks") or []:
            base = BANK_URLS.get(bank)
            if not base:
                print(f"prune-old-docs: unknown bank {bank!r} in "
                      f"{POLICY_FILE} — skipped", file=sys.stderr)
                continue
            for name in names:
                out.append({"collection": name, "base": base,
                            "ts_key": ts_key, "days": days,
                            "path": path,
                            "key_prefixes": key_prefixes,
                            "meta_any": meta_any})
    return out or None


def _builtin_entries() -> list:
    """Fallback policy — mirrors the pre-SSOT hardcoded behaviour."""
    out = []
    for coll, (ts_key, days) in POLICY.items():
        for base in _builtin_bases(coll):
            out.append({"collection": coll, "base": base, "ts_key": ts_key,
                        "days": float(days),
                        "path": "bulk" if coll in BULK else "auto"})
    # one-shot leader cleanup: host-logs migrated to the ops DB — the
    # stale leader copy still ages out on its own 14d window
    out.append({"collection": "host-logs", "base": MDDB, "ts_key": "ts",
                "days": 14.0, "path": "auto"})
    return out


def _builtin_bases(collection: str) -> list:
    if collection.startswith("ada-ha-"):
        return list(ADA_BASES)
    return [COLLECTION_BASE.get(collection, MDDB)]


_ENTRIES = None


def entries() -> list:
    """Effective sweep list — SSOT-declared when loadable, else built-in."""
    global _ENTRIES
    if _ENTRIES is None:
        _ENTRIES = _ssot_entries() or _builtin_entries()
    return _ENTRIES


def collection_bases(collection: str) -> list:
    bases = []
    for e in entries():
        if e["collection"] == collection and e["base"] not in bases:
            bases.append(e["base"])
    if bases:
        return bases
    return _builtin_bases(collection)


def post(path: str, body: dict, base: str = MDDB,
         timeout: int = 60, hdrs: dict | None = None) -> object:
    req = urllib.request.Request(
        f"{base}{path}", data=json.dumps(body).encode(),
        headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if hdrs is not None:
            hdrs.update(r.headers)
        return json.loads(r.read())


def sweep_where(collection: str, ts_key: str, days: int, dry: bool,
                base: str, deadline: float | None) -> str | None:
    """deleteWhere path for mddb >= 2.18.8. Returns the summary line, or
    None when the endpoint does not exist (404) so the caller can fall
    back to the /v1/search sweep. Deletes are per-document commits, so a
    budget or call timeout mid-chain loses nothing — the next run's first
    call re-matches whatever expired docs remain."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    t0 = time.monotonic()
    cursor, deleted, calls, errs = "", 0, 0, 0
    matched = 0
    while True:
        if deadline is not None and time.monotonic() > deadline:
            host = base.split("//", 1)[-1].split("/", 1)[0]
            return (f"{collection}: budget reached — deleted {deleted} "
                    f"(>{days}d on {ts_key} @{host}, {calls} calls) "
                    f"in {time.monotonic() - t0:.0f}s; resumes next run")
        body = {"collection": collection,
                "filter": {ts_key: {"lt": cutoff}},
                "limit": WHERE_LIMIT, "cursor": cursor}
        if dry:
            body["dryRun"] = True
        # A timed-out call keeps deleting server-side (mddb finishes past
        # the 120s write timeout); retrying the SAME cursor is safe — the
        # orphaned batch's already-deleted docs return as notFound errors
        # and nextCursor still advances past the window. But every retry
        # adds ANOTHER concurrent server-side handler while the orphan is
        # still running — under congestion observed orphans lived ~70min
        # (OPS-1502, 2026-11-27 deleteWhere storm starved fleet /add writes).
        # Back off minutes, not seconds, so the orphan can drain before the
        # next attempt lands.
        r = None
        for attempt in range(4):
            try:
                r = post("/documents:deleteWhere", body, base,
                         timeout=WHERE_CALL_TIMEOUT)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                return (f"{collection}: deleteWhere http {e.code} — "
                        f"deleted {deleted} before failure")
            except Exception as e:
                if attempt == 3 or (deadline is not None
                                    and time.monotonic() > deadline):
                    return (f"{collection}: deleteWhere failed — {e} "
                            f"(deleted {deleted} before failure)")
                time.sleep(min(60 * (attempt + 1), 240))
        calls += 1
        matched = r.get("matched", 0)
        if dry:
            host = base.split("//", 1)[-1].split("/", 1)[0]
            return (f"{collection}: expired {matched}, would delete "
                    f"{matched} "
                    f"(>{days}d on {ts_key} @{host}, deleteWhere) "
                    f"in {time.monotonic() - t0:.0f}s")
        affected = r.get("affected", 0)
        deleted += affected
        errs += len(r.get("errors") or [])
        cursor = r.get("nextCursor") or ""
        if not cursor:
            break
    verb = "would delete" if dry else "deleted"
    host = base.split("//", 1)[-1].split("/", 1)[0]
    tail = f", {errs} errors" if errs else ""
    return (f"{collection}: expired {matched}, {verb} {deleted} "
            f"(>{days}d on {ts_key} @{host}, deleteWhere, "
            f"{calls} calls{tail}) in {time.monotonic() - t0:.0f}s")


def _rule_hit(d: dict, rule: dict, cutoff: str) -> bool:
    """Client-side scope check for one bulk rule against an exported doc.
    key_prefixes limits to key namespaces; meta_any requires the doc's
    meta[field] to intersect the allowed values (absent field fails —
    unclassifiable docs are never deletion candidates)."""
    prefixes = rule.get("key_prefixes")
    if prefixes:
        key = d.get("key") or ""
        if not any(key.startswith(p) for p in prefixes):
            return False
    meta_any = rule.get("meta_any") or {}
    meta = d.get("meta") or {}
    for field, allowed in meta_any.items():
        vals = meta.get(field) or []
        if isinstance(vals, str):
            vals = [vals]
        allowed_s = {str(a) for a in allowed}
        if not ({str(v) for v in vals} & allowed_s):
            return False
    ts = (meta.get(rule["ts_key"]) or [""])[0]
    return bool(ts) and ts < cutoff


def sweep_bulk(collection: str, rules: list, dry: bool,
               base: str, deadline: float | None) -> str | None:
    """Export->filter->delete-batch path for BULK collections. `rules` is
    the list of sweep entries sharing this (collection, base) — one
    export serves all of them and a doc is expired when ANY rule's
    scope+cutoff matches (union deleted once). Returns the summary line,
    or None when /v1/export does not exist (404) so the caller can fall
    back. Deletes are per-chunk commits, so a budget or failure mid-drain
    loses nothing — the next run re-exports and re-matches whatever
    expired docs remain (notFound is counted, not failed)."""
    cutoffs = [(r, (datetime.now(timezone.utc)
                    - timedelta(days=r["days"])).isoformat())
               for r in rules]
    t0 = time.monotonic()
    host = base.split("//", 1)[-1].split("/", 1)[0]
    # Export is read-only and idempotent, but the server can kill a long
    # stream mid-flight ("Remote end closed connection" on the pre-compact
    # 62G DB 2026-12-04; IncompleteRead under congestion). Retry the WHOLE
    # export — each attempt rebuilds `expired` from scratch.
    expired: list[dict] = []
    per_rule = [0] * len(rules)
    n_in = 0
    export_s = 0.0
    last_err = "unknown"
    for attempt in range(3):
        expired, per_rule, n_in = [], [0] * len(rules), 0
        t_export = time.monotonic()
        try:
            req = urllib.request.Request(
                f"{base}/export",
                data=json.dumps({"collection": collection,
                                 "format": "ndjson"}).encode(),
                headers={"content-type": "application/json"},
                method="POST")
            # Client timeout must outlive the server's write deadline
            # (mddb-ops MDDB_HTTP_WRITE_TIMEOUT=900s since 2026-12-13) —
            # collectExportDocs materializes the whole collection before
            # the first byte, so a 600s client cap false-fails exports
            # the server would have delivered.
            with urllib.request.urlopen(req, timeout=1000) as resp:
                for raw in resp:
                    if (deadline is not None
                            and time.monotonic() > deadline):
                        return (f"{collection}: budget reached during "
                                f"export — {n_in} docs scanned, "
                                f"{len(expired)} expired "
                                f"(rules={len(rules)} @{host}); "
                                f"resumes next run")
                    line = raw.strip()
                    if not line:
                        continue
                    n_in += 1
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    for i, (r, cutoff) in enumerate(cutoffs):
                        if _rule_hit(d, r, cutoff):
                            per_rule[i] += 1
                            expired.append({"key": d["key"],
                                            "lang": d.get("lang", "en")})
                            break
            export_s = time.monotonic() - t_export
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last_err = f"http {e.code}"
        except Exception as e:
            last_err = str(e)
        if attempt < 2:
            if deadline is not None and time.monotonic() > deadline:
                return (f"{collection}: budget reached before export "
                        f"completed")
            time.sleep(min(60 * (attempt + 1), 180))
    else:
        return (f"{collection}: export failed — {last_err} "
                f"(bulk sweep skipped; deleteWhere not attempted at "
                f"this scale)")
    rule_note = ",".join(f"r{i}={c}" for i, c in enumerate(per_rule))
    verb = "would delete" if dry else "deleted"
    if dry:
        return (f"{collection}: expired {len(expired)}/{n_in} "
                f"({rule_note}; export+delete-batch, "
                f"export {export_s:.0f}s @{host})")
    deleted = notfound = failed = calls = 0
    i = 0
    while i < len(expired):
        if deadline is not None and time.monotonic() > deadline:
            return (f"{collection}: budget reached — deleted {deleted} "
                    f"({rule_note}; export+delete-batch, "
                    f"{i}/{len(expired)} sent) in "
                    f"{time.monotonic() - t0:.0f}s; resumes next run")
        chunk = expired[i:i + BULK_DELETE_CHUNK]
        r = None
        for attempt in range(4):
            try:
                r = post("/delete-batch",
                         {"collection": collection, "documents": chunk},
                         base, timeout=300)
                break
            except Exception as e:
                if attempt == 3:
                    return (f"{collection}: delete-batch failed at "
                            f"{i} — {e} (deleted {deleted} before "
                            f"failure)")
                time.sleep(min(30 * (attempt + 1), 120))
        calls += 1
        deleted += r.get("deleted", 0)
        notfound += r.get("notFound", r.get("not_found", 0))
        failed += r.get("failed", 0) + len(r.get("errors") or [])
        i += BULK_DELETE_CHUNK
        # yield the bbolt write lock between chunks — see BULK_DELETE_*
        if i < len(expired) and (deadline is None
                                 or time.monotonic() <= deadline):
            time.sleep(BULK_DELETE_DELAY)
    return (f"{collection}: expired {len(expired)}/{n_in}, {verb} "
            f"{deleted} (notFound {notfound}, failed {failed}, "
            f"{rule_note}; export+delete-batch, "
            f"{calls} calls, export {export_s:.0f}s @{host}) in "
            f"{time.monotonic() - t0:.0f}s")


def sweep(collection: str, ts_key: str, days: int, dry: bool,
          base: str = MDDB, deadline: float | None = None) -> str:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    t0 = time.monotonic()
    deleted, scanned, expired_seen, passes = 0, 0, 0, 0
    # server-side meta predicate — honored on mddb ≥2.18, ignored (unknown
    # JSON field) on 2.15.x, where the client-side ts check below still
    # applies to the full scan
    meta_filter = {ts_key: {"lt": cutoff}}
    for _ in range(MAX_PASSES):
        pass_start = deleted
        skip = 0
        budget_hit = False
        while True:
            if deadline is not None and time.monotonic() > deadline:
                budget_hit = True
                break
            hdrs: dict = {}
            try:
                page = post("/search", {"collection": collection,
                                        "query": "", "limit": PAGE_SIZE,
                                        "offset": skip,
                                        "sort": "key", "asc": True,
                                        "filter": meta_filter},
                            base, hdrs=hdrs)
            except Exception as e:
                return f"{collection}: list failed — {e}"
            if not page:
                break
            # the server caps limit (X-Limit, e.g. 1000 on 2.18.x) — a short
            # page only means "done" relative to the cap, not PAGE_SIZE;
            # without this the sweep stopped after the first capped page
            try:
                xlim = hdrs.get("X-Limit") or hdrs.get("x-limit")
                eff = min(PAGE_SIZE, int(xlim or PAGE_SIZE))
            except (TypeError, ValueError):
                eff = PAGE_SIZE
            scanned += len(page)
            expired, kept = [], 0
            for d in page:
                ts = ((d.get("meta") or {}).get(ts_key) or [""])[0]
                if ts and ts < cutoff:
                    expired.append(d)
                else:
                    kept += 1
            expired_seen += len(expired)
            if dry:
                deleted += len(expired)
                kept += len(expired)
            else:
                for i in range(0, len(expired), DELETE_CHUNK):
                    chunk = expired[i:i + DELETE_CHUNK]
                    try:
                        r = post("/delete-batch",
                                 {"collection": collection,
                                  "documents": [{"key": d["key"],
                                                 "lang": d.get("lang", "en")}
                                                for d in chunk]},
                                 base, timeout=180)
                        deleted += r.get("deleted", 0)
                        kept += len(chunk) - r.get("deleted", 0)
                    except Exception:
                        kept += len(chunk)
            if len(page) < eff:
                break
            # deleting shifts later docs left — advance only past kept docs
            skip += kept
        passes += 1
        # dry-run counts without deleting; a pass that deleted nothing means
        # the window stayed stable — no re-sweep needed
        if budget_hit or dry or deleted == pass_start:
            break
    verb = "would delete" if dry else "deleted"
    host = base.split("//", 1)[-1].split("/", 1)[0]
    budget_note = "; budget reached, resumes next run" if budget_hit else ""
    return (f"{collection}: expired {expired_seen}, {verb} "
            f"{deleted}/{scanned} "
            f"(>{days}d on {ts_key} @{host}, {passes} pass"
            f"{'es' if passes != 1 else ''}) "
            f"in {time.monotonic() - t0:.0f}s{budget_note}")


def main() -> int:
    dry = "--dry-run" in sys.argv
    only = None
    if "--only" in sys.argv:
        i = sys.argv.index("--only")
        if i + 1 < len(sys.argv):
            only = sys.argv[i + 1]
    budget = 540.0
    if "--budget-seconds" in sys.argv:
        i = sys.argv.index("--budget-seconds")
        if i + 1 < len(sys.argv):
            budget = float(sys.argv[i + 1])
    # monotonic deadline shared by every collection — partial progress is
    # always safe (per-doc deletes), so hitting it just means "resume next
    # run". 0 disables the cap (the idc03 standalone timer uses this).
    deadline = time.monotonic() + budget if budget > 0 else None
    no_where: set[str] = set()   # bases already proven to lack deleteWhere
    # Bulk entries sharing (collection, base) ride ONE export — added
    # 2026-12-07 when ada-ha-bank-devin-handoff got two scoped rules;
    # per-entry exports of a 250k-doc collection would triple the cost.
    bulk_groups: dict[tuple, list] = {}
    for e in entries():
        if e["path"] == "bulk":
            bulk_groups.setdefault((e["collection"], e["base"]),
                                   []).append(e)
    done_groups: set[tuple] = set()
    for e in entries():
        coll, base = e["collection"], e["base"]
        if only and only not in coll:
            continue
        host = base.split("//", 1)[-1].split("/", 1)[0]
        if e["path"] == "bulk":
            gkey = (coll, base)
            if gkey in done_groups:
                continue
            done_groups.add(gkey)
            rules = bulk_groups[gkey]
            res = sweep_bulk(coll, rules, dry, base, deadline)
            if res is not None:
                print(res)
                continue
            if any(r.get("key_prefixes") or r.get("meta_any")
                   for r in rules):
                # deleteWhere/search cannot express key-prefix or
                # meta-value scope — an unscoped fallback would delete
                # out-of-scope docs (handoff specs, memory). Skip loudly
                # instead; the next run retries the export path.
                print(f"{coll}: /v1/export unavailable — scoped bulk "
                      f"sweep skipped (no safe fallback)")
                continue
            for r in rules:
                if host not in no_where:
                    res = sweep_where(coll, r["ts_key"], r["days"], dry,
                                      base, deadline)
                    if res is not None:
                        print(res)
                        continue
                    no_where.add(host)
                print(sweep(coll, r["ts_key"], r["days"], dry, base,
                            deadline))
            continue
        if host not in no_where:
            res = sweep_where(coll, e["ts_key"], e["days"], dry, base,
                              deadline)
            if res is not None:
                print(res)
                continue
            no_where.add(host)
        print(sweep(coll, e["ts_key"], e["days"], dry, base, deadline))
    return 0


if __name__ == "__main__":
    sys.exit(main())
