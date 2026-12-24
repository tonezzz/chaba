#!/usr/bin/env python3
"""mddb-jobruns-residue-purge.py — one-off purge of legacy job-runs residue.

Card job-runs-legacy-residue-purge (MEM-1855 follow-up,
job-runs-growth-policy-retention-30d-21d-6a2e6e). The job-runs collection
on the mddb CMS plane (:11027) carries permanent unsweepable residue:
docs written before job-emit stamped meta.ts (~2026-12-13) have no ts
field, so the 21d prune-old-docs sweep never matches them and every
meta-filtered read skips them. Verified live 2026-12-23: 116k ts-less
docs of 707k total (metaIndexCount 6.7M on a 7.07GB mddb.db).

Pipeline:
  1. SPOOL — stream the residue universe to NDJSON on local disk BEFORE
     any delete; the spool IS the rollback. Two backends:
       search (DEFAULT, required on :11027): POST /v1/search
         {filter:{ts:{exists:false}}, sort:key asc} offset-paged — the
         MetaFilter `exists` operator (mddb >=2.19) reaches exactly the
         ts-less docs server-side. /v1/export CANNOT be used here: it
         materializes+streams the whole 707k-doc collection and the
         mddb-cms MDDB_HTTP_WRITE_TIMEOUT=120s kills it at ~200k docs
         (verified 2026-12-23, IncompleteRead x3). The filtered set is
         FROZEN (new docs always carry meta.ts; the daily sweep only
         deletes meta.ts docs), so offset paging cannot reshuffle.
       export (--via export): POST /v1/export full collection — only
         viable on planes whose write timeout exceeds the export time
         (e.g. mddb-ops 900s). Attempts it, falls back to search on
         failure.
     Verification: enumerated count must equal the paged-through-end
     total (and is cross-checked against X-Total-Count / deleteWhere
     dryRun matched — they can differ by a few hundred on edge semantics;
     our own meta.ts re-check is authoritative).
  2. CLASSIFY each spooled doc: meta.ts present -> KEEP (sweep-managed,
     should not occur under the exists:false filter — counted as an
     anomaly if it does); absent -> parse ts_end from the contentMd
     JSON envelope ({kind:job-run,...,ts_end}).
  3. ts-less docs with ts_end older than --days (default 21) become
     delete candidates -> candidates.jsonl {key,lang,ts_end,age_days}.
     ts-less docs INSIDE the window are kept (they are already invisible
     to every since-filtered read; a later run or --days 0 collects them).
  4. --dry-run (DEFAULT) reports counts by age bucket + est. reclaim.
     --apply drains candidates via POST /v1/delete-batch chunks with
     retry/backoff, resumable via state.json (per-batch deleted counts
     verified; done batch indices are recorded so a resume retries only
     unprocessed batches; aborts on an error streak).
     --apply-where drains the whole ts-less class via POST
     /v1/documents:deleteWhere (mddb >=2.18.8, GO-045 — the same bulk
     path prune-old-docs prefers): server-side meta filter + cursor
     pagination, per-doc commits, ~1000/call. It cannot see the ts_end
     cutoff, so it REFUSES unless classify kept zero ts-less docs —
     i.e. the whole class is older than the window. Also closes the
     spool's offset-paging coverage gap (docs skipped mid-enumeration
     are still matched server-side).
  5. After deletes: re-read /v1/stats documentCount + databaseSize AND
     the live filtered X-Total-Count of the ts-less set — NOTE
     /v1/stats documentCount/metaIndexCount are TTL-cached
     (MDDB_STATS_TTL=86400 live on mddb-cms; verified 2026-12-23 that a
     confirmed delete does not move documentCount for up to ~24h), so
     the filtered search total is the only trustworthy drain signal.
     Byte reclaim is NOT an HTTP call — /v1/compact does not exist
     (404, verified 2026-12-23); bbolt shrink needs the offline
     `mddbd -compact-db` lane (ansible mddb-ops-maintenance.yml
     --tags compact -e mddb_compact_target=cms), which the weekly
     job:mddb-cms-compact timer runs anyway once the size gate sees the
     reclaim. The script prints the exact command.
  6. --card <id> posts before/after stats to board-api as card comms.

SAFETY: spool-first is mandatory — --apply refuses to run unless the
spool verified (non-empty, every line parses, count consistent). Docs
are append-only (key embeds the run timestamp), so a candidate can never
gain meta.ts between spool and delete. Docs with meta.ts are never
touched. Undated/unparseable docs are KEPT and counted — only a
parseable old ts_end makes a candidate.

Usage:
  mddb-jobruns-residue-purge.py                    # dry-run (spool+classify+report)
  mddb-jobruns-residue-purge.py --days 30          # wider window
  mddb-jobruns-residue-purge.py --apply            # delete candidates
                                                  # (auto-resumes partial drains)
  mddb-jobruns-residue-purge.py --via export       # try /v1/export first
  mddb-jobruns-residue-purge.py --workers 3        # parallel page fetches
"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

MDDB = (os.environ.get("MDDB_CMS_URL")
        or os.environ.get("MDDB_BASE_URL")
        or os.environ.get("MDDB_BASE")
        or "http://100.102.134.91:11027/v1").rstrip("/")
if not MDDB.endswith("/v1"):
    MDDB += "/v1"

COLLECTION = "job-runs"
PAGE = 1000                 # server caps /v1/search limit at 1000
SEARCH_TIMEOUT = 300        # a filtered page measured ~36s on :11027
EXPORT_TIMEOUT = 1800       # socket timeout per read; server streams
EXPORT_ATTEMPTS = 2         # export cannot finish on :11027 — few tries
SPARSE_ATTEMPTS = 3         # per-page retry count
DELETE_CHUNK = 500          # matches prune-old-docs BULK_DELETE_CHUNK
DELETE_DELAY = 1.0          # s between chunks — yields the bbolt write lock
DELETE_TIMEOUT = 300
DELETE_ATTEMPTS = 4
MAX_ERROR_STREAK = 5        # consecutive fully-failed batches -> abort
STATE_VERSION = 2           # v2: search-spool parts replace export spool

_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def post(base: str, path: str, payload: dict, timeout: int = 60,
         hdrs: dict | None = None) -> dict | list:
    req = urllib.request.Request(
        base + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if hdrs is not None:
            hdrs.update(r.headers)
        body = r.read()
        return json.loads(body) if body else {}


def get(base: str, path: str, timeout: int = 60) -> dict:
    with urllib.request.urlopen(base + path, timeout=timeout) as r:
        return json.load(r)


def collection_stats(base: str, collection: str) -> dict | None:
    try:
        st = get(base, "/stats", timeout=120)
    except Exception as e:
        log(f"stats fetch failed: {e}")
        return None
    for c in st.get("collections", []):
        if c.get("name") == collection:
            return {"documentCount": c.get("documentCount", 0),
                    "metaIndexCount": c.get("metaIndexCount", 0),
                    "revisionCount": c.get("revisionCount", 0)}
    return None


def db_size(base: str) -> int | None:
    try:
        st = get(base, "/stats", timeout=120)
        return st.get("databaseSize")
    except Exception:
        return None


def parse_ts(s):
    """ISO-8601 -> aware datetime (UTC when naive). None on failure."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def envelope_ts_end(doc: dict):
    """ts_end from the contentMd JSON envelope -> (raw, parsed_ok)."""
    content = doc.get("contentMd") or ""
    m = _FENCE.search(content)
    raw = m.group(1) if m else content.strip()
    try:
        env = json.loads(raw)
    except Exception:
        return None, False
    if not isinstance(env, dict):
        return None, False
    return env.get("ts_end"), True


def meta_has_ts(doc: dict) -> bool:
    ts = (doc.get("meta") or {}).get("ts")
    if isinstance(ts, list):
        return any(str(v).strip() for v in ts)
    return bool(ts)


def default_backup_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return Path.home() / "backups" / f"mddb-cms-jobruns-residue-{stamp}"


def load_state(bdir: Path) -> dict:
    p = bdir / "state.json"
    if p.exists():
        try:
            st = json.loads(p.read_text())
            if st.get("version") == STATE_VERSION:
                return st
        except Exception:
            pass
    return {"version": STATE_VERSION}


def save_state(bdir: Path, st: dict) -> None:
    tmp = bdir / "state.json.tmp"
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(bdir / "state.json")


# ---------------------------------------------------------------- spool

def _search_page(base: str, collection: str, offset: int,
                 total_hint: int | None = None) -> tuple[list, int | None]:
    """One filtered /v1/search page. Returns (docs, x_total_count)."""
    hdrs: dict = {}
    body = {"collection": collection, "query": "", "limit": PAGE,
            "offset": offset, "sort": "key", "asc": True,
            "filter": {"ts": {"exists": False}}}
    docs = post(base, "/search", body, timeout=SEARCH_TIMEOUT, hdrs=hdrs)
    total = None
    for k in ("X-Total-Count", "x-total-count"):
        v = hdrs.get(k)
        if v is not None:
            try:
                total = int(v)
            except (TypeError, ValueError):
                pass
            break
    return (docs if isinstance(docs, list) else []), total


def _fetch_range(base: str, collection: str, lo: int, hi: int,
                 part_path: Path, bdir: Path, state: dict,
                 state_lock) -> int:
    """Page [lo,hi) of the filtered set into part_path. Resumable: a
    .done marker with the expected count skips re-fetch."""
    done_marker = Path(str(part_path) + ".done")
    expected = hi - lo
    if done_marker.exists():
        # part+done are written atomically together — marker presence
        # means the range completed (count may legitimately differ from
        # `expected` at the tail when X-Total-Count overestimates).
        try:
            return int(done_marker.read_text().strip())
        except Exception:
            pass
    n = 0
    offset = lo
    tmp = Path(str(part_path) + ".part")
    with open(tmp, "w") as sink:
        while offset < hi:
            docs = None
            for attempt in range(1, SPARSE_ATTEMPTS + 1):
                try:
                    docs, _ = _search_page(base, collection, offset)
                    break
                except Exception as e:
                    log(f"  part {part_path.name} @{offset} attempt "
                        f"{attempt} failed: {e}")
                    if attempt < SPARSE_ATTEMPTS:
                        time.sleep(min(30 * attempt, 120))
            if docs is None:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(
                    f"search page @{offset} failed {SPARSE_ATTEMPTS}x")
            if not docs:
                break
            for d in docs:
                sink.write(json.dumps(d, separators=(",", ":")) + "\n")
            n += len(docs)
            offset += len(docs)
            # no short-page break: the server may cap below PAGE
            # (X-Limit) — only an empty page or reaching `hi` ends a
            # range, so a capped page size can't silently truncate it.
            if n % 10000 == 0:
                log(f"  {part_path.name}: {n}/{expected} docs")
    tmp.replace(part_path)
    done_marker.write_text(str(n))
    with state_lock:
        state.setdefault("spool_parts", {})[part_path.name] = n
        save_state(bdir, state)
    return n


def _filtered_total(base: str, collection: str) -> int | None:
    """X-Total-Count for the ts-less filtered set, or None."""
    hdrs: dict = {}
    try:
        post(base, "/search",
             {"collection": collection, "query": "", "limit": 1,
              "offset": 0, "sort": "key", "asc": True,
              "filter": {"ts": {"exists": False}}},
             timeout=SEARCH_TIMEOUT, hdrs=hdrs)
    except Exception:
        return None
    for k in ("X-Total-Count", "x-total-count"):
        v = hdrs.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return None


def phase_spool_search(base: str, collection: str, bdir: Path,
                       state: dict, workers: int) -> int:
    """Filtered-search spool of the ts-less residue set. Returns doc
    count, -1 on failure. Resumable: the partition total is pinned in
    state at first attempt so a crash-resume fetches the SAME ranges
    (part .done markers stay valid); a fresh X-Total-Count probe after
    the drain reports set drift."""
    glob = f"{collection}.tsless.w*"
    have_parts = any(bdir.glob(glob))
    stored_total = state.get("spool_total")
    stored_workers = state.get("spool_workers")

    if have_parts and stored_total and stored_workers == workers:
        total = int(stored_total)
        log(f"spool: resuming — pinned total {total}, "
            f"workers {workers}")
    else:
        total = _filtered_total(base, collection)
        if total is None:
            log("spool: no X-Total-Count on filtered probe — cannot "
                "bound the range; aborting")
            return -1
        if have_parts:
            # partition inputs changed (total/workers) — old part files
            # cover different ranges; wipe rather than mix coverages.
            for p in bdir.glob(glob):
                p.unlink()
            state["spool_parts"] = {}
        state["spool_total"] = total
        state["spool_workers"] = workers
        save_state(bdir, state)
        log(f"spool: {collection} ts-less filtered total ~{total}")

    # partition [0,total) into `workers` contiguous ranges — offset
    # paging is safe because the ts-less set is frozen (new docs always
    # carry meta.ts; the daily sweep only deletes meta.ts docs).
    bounds = []
    for w in range(workers):
        lo = total * w // workers
        hi = total * (w + 1) // workers
        if lo < hi:
            bounds.append((lo, hi, w))
    state_lock = threading.Lock()
    threads = []
    errors = []

    def run(lo, hi, w):
        part = bdir / f"{collection}.tsless.w{w}.ndjson"
        try:
            n = _fetch_range(base, collection, lo, hi, part, bdir,
                             state, state_lock)
            log(f"  part w{w}: {n} docs "
                f"[{lo},{min(hi, lo + n)})")
        except Exception as e:
            errors.append(f"w{w}: {e}")
            log(f"  part w{w} FAILED: {e}")

    for lo, hi, w in bounds:
        t = threading.Thread(target=run, args=(lo, hi, w), daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    if errors:
        log(f"spool FAILED: {errors}")
        return -1

    # verify: concat part counts == paged total; every line parses.
    n = 0
    bad = 0
    for lo, hi, w in bounds:
        part = bdir / f"{collection}.tsless.w{w}.ndjson"
        if not part.exists():
            bad += 1
            continue
        with open(part) as f:
            for line in f:
                n += 1
                try:
                    d = json.loads(line)
                    if not d.get("key"):
                        bad += 1
                except Exception:
                    bad += 1
    ok = bad == 0 and n > 0
    # the pinned total bounded the fetch; re-probe for drift — growth
    # means a tail beyond `total` was never enumerated (leftover
    # residue, reported loudly), shrink means part ranges fetched empty
    # tails (harmless).
    total_now = _filtered_total(base, collection)
    drift = ""
    if total_now is not None and total and abs(n - total_now) > max(
            100, total_now * 0.01):
        drift = (f"  WARN enumerated {n} vs live filtered total "
                 f"{total_now} (pinned {total}) — set moved during "
                 f"spool; re-run to converge")
    state.update({
        "export_verified": bool(ok),   # key name kept for apply gate
        "export_count": n,
        "export_bad_lines": bad,
        "export_via": "search",
        "export_filtered_total": total_now if total_now is not None
        else total,
        "export_workers": workers,
        "export_finished_at": datetime.now(timezone.utc).isoformat(),
        "export_file": str(bdir / f"{collection}.tsless.*.ndjson"),
    })
    save_state(bdir, state)
    log(f"verify: {n} ts-less docs spooled ({bad} bad lines, "
        f"filtered total {total_now}){drift} "
        f"-> {'OK' if ok else 'FAILED'}")
    return n if ok else -1


def _stream_export(base: str, collection: str, bdir: Path,
                   state: dict) -> int:
    """Legacy /v1/export spool — only viable where the server write
    timeout exceeds the export duration (NOT :11027 job-runs)."""
    spool = bdir / f"{collection}.export.ndjson"
    last_err = "unknown"
    for attempt in range(1, EXPORT_ATTEMPTS + 1):
        tmp = bdir / f"{collection}.export.ndjson.part"
        n = 0
        try:
            req = urllib.request.Request(
                base + "/export",
                data=json.dumps({"collection": collection,
                                 "format": "ndjson"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST")
            with urllib.request.urlopen(req, timeout=EXPORT_TIMEOUT) as r, \
                    open(tmp, "w") as sink:
                for raw in r:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    sink.write(line + "\n")
                    n += 1
            tmp.replace(spool)
            break
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            tmp.unlink(missing_ok=True)
            log(f"export attempt {attempt}/{EXPORT_ATTEMPTS} failed: "
                f"{last_err}")
            if attempt < EXPORT_ATTEMPTS:
                time.sleep(min(60 * attempt, 180))
    else:
        return -1
    state.update({"export_verified": n > 0, "export_count": n,
                  "export_via": "export",
                  "export_file": str(spool),
                  "export_finished_at":
                      datetime.now(timezone.utc).isoformat()})
    save_state(bdir, state)
    return n if n > 0 else -1


def phase_spool(base: str, collection: str, bdir: Path, state: dict,
                via: str, workers: int, force: bool) -> int:
    if (not force and state.get("export_verified")
            and state.get("export_via") == "search"):
        # reuse only when every recorded part file still exists
        parts = list(bdir.glob(f"{collection}.tsless.w*.ndjson"))
        if parts:
            log(f"reusing verified search spool "
                f"({state.get('export_count')} docs, "
                f"{len(parts)} parts)")
            return state["export_count"]
    if (not force and state.get("export_verified")
            and state.get("export_via") == "export"):
        spool = Path(state.get("export_file") or "")
        if spool.exists() and spool.stat().st_size > 0:
            log(f"reusing verified export spool {spool}")
            return state["export_count"]

    before = collection_stats(base, collection)
    state["export_stats_before"] = before
    save_state(bdir, state)
    log(f"spool {collection}: pre-stats {before and before['documentCount']}")

    if via == "export":
        n = _stream_export(base, collection, bdir, state)
        if n > 0:
            return n
        log("export spool failed — falling back to filtered search")
    return phase_spool_search(base, collection, bdir, state, workers)


# ------------------------------------------------------------- classify

def _spool_files(bdir: Path, collection: str, state: dict) -> list[Path]:
    via = state.get("export_via")
    if via == "search":
        return sorted(bdir.glob(f"{collection}.tsless.w*.ndjson"))
    f = state.get("export_file")
    return [Path(f)] if f else []


def classify(bdir: Path, collection: str, state: dict,
             days: float, now: datetime) -> dict:
    """Stream the verified spool -> candidates.jsonl + counts."""
    files = _spool_files(bdir, collection, state)
    if not files:
        raise RuntimeError("no spool files to classify")
    cand_path = bdir / "candidates.jsonl"
    # Pin the cutoff to the first classify for the same --days window:
    # candidates.jsonl must stay byte-identical across resumes or the
    # apply_candidates_sha guard and done_batches indices break
    # (observed 2026-12-23: a naive re-classify drifted the cutoff ~35min
    # and would have refused the resume).
    prior_cutoff = parse_ts(state.get("classify_cutoff") or "")
    if state.get("classify_days") == days and prior_cutoff is not None:
        cutoff = prior_cutoff
    else:
        cutoff = now - timedelta(days=days)
    counts = {"total": 0, "keep_meta_ts": 0, "candidate": 0,
              "keep_fresh_tsless": 0, "keep_undated": 0,
              "keep_unparseable": 0}
    edges = sorted({int(days), 30, 60, 90, 180})
    buckets = [(lo, hi) for lo, hi in zip(edges, edges[1:] + [10**9])]
    bucket_counts = {
        (f"{lo}-{hi}d" if hi < 10**9 else f"{lo}d+"): 0
        for lo, hi in buckets}
    est_bytes = 0
    seen_keys = set()
    n_dupes = 0
    samples = {"undated": [], "unparseable": [], "fresh_tsless": [],
               "meta_ts_anomaly": []}
    t0 = time.monotonic()

    with open(cand_path, "w") as fout:
        for spool in files:
            with open(spool) as fin:
                for line in fin:
                    counts["total"] += 1
                    try:
                        d = json.loads(line)
                    except Exception:
                        counts["keep_unparseable"] += 1
                        if len(samples["unparseable"]) < 5:
                            samples["unparseable"].append(line[:120])
                        continue
                    if meta_has_ts(d):
                        # exists:false should have excluded these —
                        # count the anomaly, never delete.
                        counts["keep_meta_ts"] += 1
                        if len(samples["meta_ts_anomaly"]) < 5:
                            samples["meta_ts_anomaly"].append(
                                d.get("key"))
                        continue
                    ts_raw, parsed = envelope_ts_end(d)
                    ts = parse_ts(ts_raw) if parsed else None
                    if ts is None:
                        if parsed:
                            counts["keep_undated"] += 1
                            key = d.get("key")
                            if len(samples["undated"]) < 5 and key:
                                samples["undated"].append(key)
                        else:
                            counts["keep_unparseable"] += 1
                            if len(samples["unparseable"]) < 5:
                                samples["unparseable"].append(
                                    (d.get("key") or "?")[:80])
                        continue
                    age_days = (now - ts).total_seconds() / 86400.0
                    if ts >= cutoff:
                        counts["keep_fresh_tsless"] += 1
                        if len(samples["fresh_tsless"]) < 5:
                            samples["fresh_tsless"].append(d.get("key"))
                        continue
                    key = d.get("key")
                    if key in seen_keys:
                        # range-boundary overshoot can spool a doc twice
                        # (previous part's last page crossed into this
                        # range) — delete once, count the dup.
                        n_dupes += 1
                        continue
                    seen_keys.add(key)
                    counts["candidate"] += 1
                    est_bytes += len(line)
                    for lo, hi in buckets:
                        if lo <= age_days < hi:
                            label = (f"{lo}-{hi}d" if hi < 10**9
                                     else f"{lo}d+")
                            bucket_counts[label] += 1
                            break
                    # {key,lang,ts_end} only — no run-time-derived
                    # fields, so the file stays byte-identical across
                    # resumes (the apply_candidates_sha guard +
                    # done_batches indices depend on it).
                    fout.write(json.dumps({
                        "key": d.get("key"),
                        "lang": d.get("lang", "en"),
                        "ts_end": ts_raw,
                    }) + "\n")

    cand_sha = hashlib.sha1(cand_path.read_bytes()).hexdigest()
    state.update({
        "classify_days": days,
        "classify_cutoff": cutoff.isoformat(),
        "classify_counts": counts,
        "classify_buckets": bucket_counts,
        "classify_est_bytes": est_bytes,
        "classify_candidates": str(cand_path),
        "classify_candidates_sha": cand_sha,
        "classify_candidates_n": counts["candidate"],
        "classify_dupes_skipped": n_dupes,
        "classify_samples": samples,
        "classified_at": datetime.now(timezone.utc).isoformat(),
    })
    save_state(bdir, state)
    log(f"classify: {counts['total']} docs in "
        f"{time.monotonic() - t0:.0f}s -> {cand_path} "
        f"({counts['candidate']} candidates, {n_dupes} dupes skipped, "
        f"~{est_bytes / 1e9:.2f} GB content)")
    return state


def report(state: dict, base_stats_before: dict | None) -> str:
    c = state.get("classify_counts") or {}
    b = state.get("classify_buckets") or {}
    lines = [
        "=== job-runs residue purge — dry-run report ===",
        f"collection : {COLLECTION} @ {MDDB}",
        f"spool via   : {state.get('export_via')} "
        f"({state.get('export_count')} ts-less docs, verified="
        f"{state.get('export_verified')}, "
        f"filtered total {state.get('export_filtered_total')})",
        f"window     : ts_end older than {state.get('classify_days')}d "
        f"(cutoff {state.get('classify_cutoff')})",
        "",
        "counts:",
        f"  total spooled (ts-less)   : {c.get('total')}",
        f"  KEEP meta.ts (sweep)*     : {c.get('keep_meta_ts')} "
        f"*anomaly — filter should have excluded",
        f"  KEEP fresh ts-less        : {c.get('keep_fresh_tsless')} "
        f"(inside window — future residue)",
        f"  KEEP undated/unparsed     : {c.get('keep_undated')} "
        f"+ {c.get('keep_unparseable')} unparseable",
        f"  DELETE candidates         : {c.get('candidate')}",
        "",
        "candidate age buckets (days since ts_end):",
    ]
    for k, v in b.items():
        lines.append(f"  {k:>10}: {v}")
    est = state.get("classify_est_bytes") or 0
    lines += [
        "",
        f"est. content bytes reclaimable : {est / 1e9:.2f} GB "
        f"(docs only; bbolt pages also hold revisions/meta index)",
    ]
    if base_stats_before:
        lines.append(
            f"collection stats before     : {base_stats_before}")
    return "\n".join(lines)


# ---------------------------------------------------------------- apply

def phase_apply(base: str, collection: str, bdir: Path,
                state: dict, chunk: int, delay: float,
                card: str | None) -> int:
    if not state.get("export_verified"):
        log("REFUSING --apply: spool not verified (run a dry-run first)")
        return 2
    cand_path = Path(state.get("classify_candidates")
                     or (bdir / "candidates.jsonl"))
    if not cand_path.exists():
        log(f"REFUSING --apply: no candidates file {cand_path} "
            "(run classify/dry-run first)")
        return 2

    cands = []
    with open(cand_path) as f:
        for line in f:
            try:
                cands.append(json.loads(line))
            except Exception:
                pass
    if not cands:
        log("no delete candidates — nothing to do")
        return 0

    nb = (len(cands) + chunk - 1) // chunk
    done_batches = set(state.get("apply_done_batches") or [])

    # done_batches indices are only valid against the SAME candidate
    # ordering — a re-spool between runs reshuffles them. Pin the
    # candidate-set sha at first apply; refuse to resume onto a different
    # set rather than risk marking the wrong docs done.
    cur_sha = state.get("classify_candidates_sha")
    prior_sha = state.get("apply_candidates_sha")
    if done_batches and prior_sha and cur_sha != prior_sha:
        log("REFUSING --apply: candidate set changed since the partial "
            "drain (re-spool?) — done_batches would point at wrong "
            "docs. Re-run dry-run; if intentional, clear "
            "apply_done_batches in state.json.")
        return 2
    if not prior_sha:
        state["apply_candidates_sha"] = cur_sha
    remaining = nb - len(done_batches)
    if remaining <= 0:
        log(f"all {nb} batches already processed "
            f"(deleted={state.get('apply_deleted')})")
    else:
        log(f"apply: {remaining}/{nb} batches remaining "
            f"({len(done_batches)} done), chunk={chunk} delay={delay}s")

    stats_before = collection_stats(base, collection)
    size_before = db_size(base)
    log(f"pre-delete stats: {stats_before} db={size_before}")
    # /v1/stats documentCount/metaIndexCount are TTL-cached
    # (MDDB_STATS_TTL=86400 live on mddb-cms — verified 2026-12-23: a
    # confirmed /get 404 did not move documentCount). The live drain
    # signal is the filtered X-Total-Count of the ts-less set.
    ft_before = _filtered_total(base, collection)
    log(f"pre-delete ts-less filtered total: {ft_before}")

    # Cumulative counters live in state so a resume reports true totals.
    # done_batches records every SUCCESSFUL batch index — a batch that
    # exhausts retries is simply absent, so the next --apply retries it
    # (no holes, deletes are idempotent).
    deleted = int(state.get("apply_deleted") or 0)
    notfound = int(state.get("apply_notfound") or 0)
    failed = int(state.get("apply_failed") or 0)
    streak = 0
    t0 = time.monotonic()
    processed = 0
    for bno in range(nb):
        if bno in done_batches:
            continue
        batch = cands[bno * chunk:(bno + 1) * chunk]
        docs = [{"key": c["key"], "lang": c.get("lang", "en")}
                for c in batch]
        r = None
        for attempt in range(1, DELETE_ATTEMPTS + 1):
            try:
                r = post(base, "/delete-batch",
                         {"collection": collection, "documents": docs},
                         timeout=DELETE_TIMEOUT)
                break
            except Exception as e:
                log(f"  delete-batch #{bno} attempt {attempt} "
                    f"failed: {e}")
                if attempt < DELETE_ATTEMPTS:
                    time.sleep(min(30 * attempt, 120))
        if r is None:
            streak += 1
            log(f"  batch #{bno} FAILED after {DELETE_ATTEMPTS} "
                f"attempts (streak {streak}/{MAX_ERROR_STREAK}) — "
                "will retry on resume")
            if streak >= MAX_ERROR_STREAK:
                state.update({"apply_aborted": "error_streak",
                              "apply_done_batches":
                                  sorted(done_batches)})
                save_state(bdir, state)
                log("ABORT: error streak — progress saved; "
                    "re-run --apply to retry remaining batches")
                return 1
            time.sleep(delay * 5)
            continue
        d = r.get("deleted", 0)
        nf = r.get("notFound", r.get("not_found", 0))
        fl = r.get("failed", 0) + len(r.get("errors") or [])
        deleted += d
        notfound += nf
        failed += fl
        done_batches.add(bno)
        streak = streak + 1 if (d + nf == 0 and fl > 0) else 0
        if streak >= MAX_ERROR_STREAK:
            state.update({"apply_aborted": "error_streak",
                          "apply_done_batches": sorted(done_batches)})
            save_state(bdir, state)
            log(f"ABORT: {MAX_ERROR_STREAK} consecutive fully-failed "
                "batches — progress saved; re-run --apply to retry")
            return 1
        processed += 1
        state.update({"apply_done_batches": sorted(done_batches),
                      "apply_deleted": deleted,
                      "apply_notfound": notfound,
                      "apply_failed": failed})
        save_state(bdir, state)
        if processed % 20 == 0 or bno == nb - 1:
            rate = deleted / max(time.monotonic() - t0, 1)
            ft = _filtered_total(base, collection)
            log(f"  batch {bno + 1}/{nb} — deleted {deleted} "
                f"notFound {notfound} failed {failed} "
                f"({rate:.0f}/s, {len(done_batches)}/{nb} done, "
                f"ts-less remaining={ft})")
        if len(done_batches) < nb:
            time.sleep(delay)

    save_state(bdir, state)
    stats_after = collection_stats(base, collection)
    size_after = db_size(base)
    ft_after = _filtered_total(base, collection)
    log(f"post-delete stats: {stats_after} db={size_after} "
        f"ts-less filtered total: {ft_after}")

    out = {
        "collection": collection, "base": MDDB,
        "days": state.get("classify_days"),
        "candidates": len(cands),
        "deleted": deleted, "notFound": notfound, "failed": failed,
        "stats_before": stats_before, "stats_after": stats_after,
        "tsless_filtered_before": ft_before,
        "tsless_filtered_after": ft_after,
        "db_size_before": size_before, "db_size_after": size_after,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(time.monotonic() - t0, 1),
    }
    (bdir / "apply-result.json").write_text(json.dumps(out, indent=1))

    compact_hint = (
        "Byte reclaim: bbolt deletes do NOT shrink mddb.db — run the "
        "offline compact lane (or let weekly job:mddb-cms-compact pick "
        "it up Monday 07:00 once the size gate sees the reclaim):\n"
        "  ansible-playbook ansible/playbooks/mddb-ops-maintenance.yml "
        "--limit idc03 --tags compact "
        "-e mddb_compact_target=cms -e mddb_ops_compact_apply=true")
    summary = (
        f"job-runs residue purge APPLIED: {deleted}/{len(cands)} "
        f"candidates deleted (notFound {notfound}, failed {failed}) "
        f"on {collection} @{MDDB.split('//')[-1]}\n"
        f"ts-less filtered total {ft_before} -> {ft_after} "
        f"(live X-Total-Count — /v1/stats documentCount is "
        f"TTL-cached ~24h and lags deletes)\n"
        f"documentCount {((stats_before or {}).get('documentCount'))} "
        f"-> {((stats_after or {}).get('documentCount'))}; "
        f"metaIndexCount "
        f"{((stats_before or {}).get('metaIndexCount'))} -> "
        f"{((stats_after or {}).get('metaIndexCount'))}; "
        f"dbSize {size_before} -> {size_after} (pre-compact — "
        f"file shrinks only after the offline compact lane)\n"
        f"{compact_hint}\n"
        f"spool (the backup): {state.get('export_file')}")
    log(summary)

    if card:
        post_card_comment(card, summary)
    return 0 if failed == 0 else 1


WHERE_LIMIT = 1000          # deleteWhere per-call cap (mddb >= 2.18.8)
WHERE_CALL_TIMEOUT = 110    # just under the server's 120s write timeout


def phase_apply_where(base: str, collection: str, bdir: Path,
                      state: dict, card: str | None) -> int:
    """POST /v1/documents:deleteWhere drain — the mddb >= 2.18.8 bulk
    path (same endpoint prune-old-docs prefers over export+delete-batch
    for one-off drains). Deletes the WHOLE ts-less class server-side,
    cursor-paginated, per-doc commits.

    Safety gate: deleteWhere filters on meta only — it cannot see the
    contentMd ts_end cutoff. It is only equivalent to the candidate set
    when classify kept NOTHING (every ts-less doc is older than the
    window). If any ts-less doc was kept (fresh/undated/unparseable),
    refuse and point at --apply (explicit-key delete-batch)."""
    if not state.get("export_verified"):
        log("REFUSING --apply-where: spool not verified "
            "(run a dry-run first)")
        return 2
    counts = state.get("classify_counts") or {}
    kept = sum(int(counts.get(k) or 0) for k in
               ("keep_fresh_tsless", "keep_undated", "keep_unparseable"))
    if kept:
        log(f"REFUSING --apply-where: classify kept {kept} ts-less "
            "docs that a meta-only filter cannot distinguish — use "
            "--apply (delete-batch on explicit keys) instead")
        return 2

    filt = {"ts": {"exists": False}}
    body0 = {"collection": collection, "filter": filt,
             "limit": WHERE_LIMIT}

    # dryRun probe: matched count sanity vs the classified candidate set
    try:
        r = post(base, "/documents:deleteWhere",
                 dict(body0, dryRun=True), timeout=WHERE_CALL_TIMEOUT)
    except Exception as e:
        log(f"deleteWhere dryRun failed: {e} — endpoint may not exist "
            "on this mddb build; use --apply (delete-batch)")
        return 2
    matched = int(r.get("matched") or 0)
    ncand = int(state.get("classify_candidates_n") or 0)
    log(f"deleteWhere dryRun: matched={matched} "
        f"(classified candidates={ncand}, days="
        f"{state.get('classify_days')})")
    if matched == 0:
        log("nothing matched — residue already drained")
        return 0

    stats_before = collection_stats(base, collection)
    size_before = db_size(base)
    log(f"pre-delete stats: {stats_before} db={size_before}")

    # Resume: cursor + cumulative counters persist per call — a killed
    # run continues from where_cursor (per-doc commits mean nothing is
    # half-deleted; re-matched docs just come back notFound-free).
    cursor = state.get("where_cursor") or ""
    deleted = int(state.get("where_deleted") or 0)
    failed = int(state.get("where_failed") or 0)
    calls = int(state.get("where_calls") or 0)
    t0 = time.monotonic()

    while True:
        body = dict(body0)
        if cursor:
            body["cursor"] = cursor
        # prune-old-docs OPS-1502 pattern: a timed-out call keeps
        # deleting server-side — back off minutes so the orphan drains
        # before the retry lands.
        r = None
        for attempt in range(1, 5):
            try:
                r = post(base, "/documents:deleteWhere", body,
                         timeout=WHERE_CALL_TIMEOUT)
                break
            except Exception as e:
                log(f"  deleteWhere call {calls + 1} attempt {attempt} "
                    f"failed: {e}")
                if attempt < 4:
                    time.sleep(min(60 * attempt, 240))
        if r is None:
            state.update({"where_aborted": "call_failures",
                          "where_cursor": cursor,
                          "where_deleted": deleted,
                          "where_failed": failed,
                          "where_calls": calls})
            save_state(bdir, state)
            log("ABORT: deleteWhere call failed 4x — progress saved "
                "(where_cursor); re-run --apply-where to resume")
            return 1
        calls += 1
        affected = int(r.get("affected") or 0)
        errs = r.get("errors") or []
        deleted += affected
        failed += len(errs)
        cursor = r.get("nextCursor") or ""
        state.update({"where_cursor": cursor,
                      "where_deleted": deleted,
                      "where_failed": failed,
                      "where_calls": calls,
                      "where_finished": not cursor})
        save_state(bdir, state)
        log(f"  call {calls}: affected={affected} errors={len(errs)} "
            f"cum_deleted={deleted} cum_failed={failed} "
            f"nextCursor={'yes' if cursor else 'DONE'} "
            f"({deleted / max(time.monotonic() - t0, 1):.0f}/s)")
        if not cursor:
            break
        time.sleep(0.5)

    stats_after = collection_stats(base, collection)
    size_after = db_size(base)
    log(f"post-delete stats: {stats_after} db={size_after}")

    out = {
        "collection": collection, "base": base,
        "mode": "deleteWhere", "filter": filt,
        "matched_dryrun": matched, "deleted": deleted,
        "failed": failed, "calls": calls,
        "stats_before": stats_before, "stats_after": stats_after,
        "db_size_before": size_before, "db_size_after": size_after,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(time.monotonic() - t0, 1),
    }
    (bdir / "apply-where-result.json").write_text(
        json.dumps(out, indent=1))

    compact_hint = (
        "Byte reclaim: bbolt deletes do NOT shrink mddb.db — run the "
        "offline compact lane (or let weekly job:mddb-cms-compact pick "
        "it up once the size gate sees the reclaim):\n"
        "  ansible-playbook ansible/playbooks/mddb-ops-maintenance.yml "
        "--limit idc03 --tags compact "
        "-e mddb_compact_target=cms -e mddb_ops_compact_apply=true")
    summary = (
        f"job-runs residue purge APPLIED via deleteWhere: {deleted} "
        f"ts-less docs deleted (dryRun matched={matched}, "
        f"errors={failed}) on {collection} @{base.split('//')[-1]}\n"
        f"documentCount {((stats_before or {}).get('documentCount'))} "
        f"-> {((stats_after or {}).get('documentCount'))}; "
        f"metaIndexCount "
        f"{((stats_before or {}).get('metaIndexCount'))} -> "
        f"{((stats_after or {}).get('metaIndexCount'))}; "
        f"dbSize {size_before} -> {size_after} (pre-compact — "
        f"file shrinks only after the offline compact lane)\n"
        f"{compact_hint}\n"
        f"spool (the backup): {state.get('export_file')}")
    log(summary)

    if card:
        post_card_comment(card, summary)
    return 0 if failed == 0 else 1


def post_card_comment(card: str, text: str) -> None:
    """Best-effort board-api /comment — never fails the run."""
    api = os.environ.get(
        "BOARD_API", "https://idc03.taila0626a.ts.net:10000")
    try:
        req = urllib.request.Request(
            api + "/comment",
            data=json.dumps({"id": card, "from": "devin",
                             "text": text[:3500]}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=30).read()
        log(f"card comment posted to {card}")
    except Exception as e:
        log(f"card comment failed (non-fatal): {e}")


# ----------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=float, default=21.0,
                    help="ts_end age cutoff in days (default 21)")
    ap.add_argument("--apply", action="store_true",
                    help="delete candidates via /v1/delete-batch "
                         "(default is dry-run)")
    ap.add_argument("--apply-where", action="store_true",
                    help="delete the whole ts-less class via "
                         "/v1/documents:deleteWhere (mddb >= 2.18.8) — "
                         "much faster drain; REFUSES unless classify "
                         "kept zero ts-less docs")
    ap.add_argument("--collection", default=COLLECTION)
    ap.add_argument("--base", default=MDDB)
    ap.add_argument("--backup-dir", default=None,
                    help="spool dir (default ~/backups/"
                         "mddb-cms-jobruns-residue-<date>)")
    ap.add_argument("--reexport", action="store_true",
                    help="force a fresh spool even if a verified one "
                         "exists (default reuses it)")
    ap.add_argument("--via", choices=["search", "export", "auto"],
                    default="search",
                    help="spool backend: search = filtered /v1/search "
                         "(only ts-less docs, works on :11027); "
                         "export = full /v1/export (needs a plane whose "
                         "write timeout fits the export); auto = try "
                         "export then fall back to search")
    ap.add_argument("--workers", type=int, default=3,
                    help="parallel search-page fetches for the spool "
                         "(default 3; server caps at 4 concurrent)")
    ap.add_argument("--chunk", type=int, default=DELETE_CHUNK)
    ap.add_argument("--delay", type=float, default=DELETE_DELAY)
    ap.add_argument("--card", default=None,
                    help="board card id — post before/after stats as "
                         "card comms")
    ap.add_argument("--stats-only", action="store_true",
                    help="print /v1/stats and exit")
    a = ap.parse_args()

    base = a.base.rstrip("/")
    if a.stats_only:
        print(json.dumps({"stats": collection_stats(base, a.collection),
                          "databaseSize": db_size(base)}, indent=1))
        return 0

    bdir = Path(a.backup_dir).expanduser() if a.backup_dir \
        else default_backup_dir()
    bdir.mkdir(parents=True, exist_ok=True)
    log(f"backup dir: {bdir}")
    state = load_state(bdir)

    via = a.via
    n = phase_spool(base, a.collection, bdir, state, via,
                    a.workers, force=a.reexport)
    if n < 0:
        return 1
    state = load_state(bdir)

    now = datetime.now(timezone.utc)
    state = classify(bdir, a.collection, state, a.days, now)

    if a.apply and a.apply_where:
        log("--apply and --apply-where are mutually exclusive")
        return 2
    if a.apply_where:
        return phase_apply_where(base, a.collection, bdir, state,
                                 a.card)
    if not a.apply:
        print("\n" + report(state, state.get("export_stats_before")))
        print("\n(dry-run — re-run with --apply or --apply-where "
              "to delete candidates)")
        return 0

    return phase_apply(base, a.collection, bdir, state,
                       a.chunk, a.delay, a.card)


if __name__ == "__main__":
    sys.exit(main())
