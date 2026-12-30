#!/usr/bin/env python3
"""dedup-merge.py — reversible near-duplicate merge job for ada memory
banks (card mddb-reversible-near-dup-merge-job-for-j-f3f614, MEM-3646;
follow-up to docs/reports/2026-12-29-mddb-data-consolidation-eval.md).

Why this exists: /v1/find-duplicates cosine>=0.95 puts ~40% of a
5000-doc prefix sample of ada-ha-bank-devin-handoff into similar groups
(86k pairs on ada-ha-bank-devin-tony) — templated job/*/session-dump
families crowd the vector index and are the likely cause of vector
r@10=0.0 on the bank. This job finds near-dup groups and merges them
REVERSIBLY: losers get meta status=superseded + merge_group=<canonical
key> + merged_into=<canonical key> (+dedup_* audit fields) via
PATCH /v1/update. Nothing is ever deleted — revert restores the prior
meta exactly (Graphiti expired_at / memory-merge-proposals precedent;
note PATCH /v1/update REPLACES the whole meta map, so every write sends
the full merged meta).

Detection tiers (scan):

  exact  — sha256(contentMd) groups. FP~0. Auto-merge eligible.
  text   — client-side MinHash+LSH over word 5-shingles of contentMd,
           computed from a single streaming /v1/export pass. This is
           the scale path: server /v1/find-duplicates is O(n²) pairwise
           with NO offset/filter/shard params (verified in mddb-fork
           duplicates.go — maxDocs is a lexicographic docID prefix, not
           a window; mode=minhash is also O(n²) over signatures and
           ignores maxDocs), so the whale cannot be scanned server-side.
           LSH gives candidate pairs ~O(n); verified pairs cluster via
           union-find. Text overlap is a *same-content* signal — it does
           not chain whole topic families the way cosine does.
  vector — server /v1/find-duplicates mode=similar, ONLY for
           collections <= --vector-max docs (REST dies on the 30s write
           timeout above that; gRPC :11024 has the same O(n²) cost and
           no shard params either). REPORT/PROPOSAL ONLY — cosine
           >=0.95 demonstrably chains job families; cosine groups are
           never auto-applied.

Error budget (spec item 3): auto-merge requires a *clique*, not a
chain — after union-find, every member pair inside a group must score
>= the tier threshold (groups > --max-auto-group members or with any
sub-threshold pair drop to proposals). exact needs no clique check
(identical bytes). Default thresholds: text 0.85 shingle-Jaccard,
vector 0.98 cosine (report-only anyway).

Canonical pick: among merge-eligible members (effective status active
— absent status counts as active; superseded/pending/draft members are
never stamped and never canonical), lowest addedAt then smallest key.
Already-out docs are listed in the report but untouched.

Subcommands:

  scan    --collection C [--out DIR] [--no-text] [--vector-max N]
          [--text-threshold F] [--vector-threshold F]
          -> writes <out>/<collection>-dedup-<ts>.json (groups report)
  apply   --collection C --groups FILE [--tiers exact,text]
          [--limit N] [--delay S] [--dry-run]
          -> stamps losers (idempotent: skips docs already stamped by
             this job for the same canonical)
  revert  --collection C --groups FILE [--dry-run]
          -> removes dedup_* fields, restores status=dedup_prev_status
  gate    --collection C [--golden PATH] [--label L] [--out FILE]
          -> recall@10 on scripts/mddb/eval-golden/golden.json via
             /v1/vector-search + /v1/fts with filterMeta status=active
             (mirrors ada-voice memory_ops recall filter). Run BEFORE
             and AFTER apply; compare artifacts.
  report  --groups FILE
          -> summary stats only

Env: MDDB_OPS_URL / ADA_MEMORY_MDDB_URL (default
     http://100.102.134.91:11023/v1 — ops plane; banks live here,
     cms-plane collections do NOT).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

MDDB = os.environ.get(
    "MDDB_OPS_URL",
    os.environ.get("ADA_MEMORY_MDDB_URL",
                   "http://100.102.134.91:11023/v1")).rstrip("/")
GOLDEN = Path(__file__).resolve().parent / "eval-golden" / "golden.json"
REPO = Path(__file__).resolve().parents[2]

JOB_TAG = "mddb-dedup-merge"
STAMP_FIELDS = ("status", "merge_group", "merged_into", "superseded_by",
                "dedup_mode", "dedup_score", "dedup_prev_status",
                "dedup_at", "dedup_job")

# ---- text-LSH constants (deterministic across runs: fixed perm seed) ----
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_MH_P = (1 << 61) - 1
_MH_K = 48                 # minhash permutations
_MH_BANDS = 12
_MH_ROWS = _MH_K // _MH_BANDS
_SHINGLE_N = 5
_MAX_SHINGLES = 1200       # uniformly sampled per doc
_ROLL_B = 1000003
_MASK64 = (1 << 64) - 1
_LSH_MAX_BAND = 300        # skip mega-bands (shared boilerplate)

_rnd = random.Random(0xDED0)
_PERMS = [(_rnd.randrange(1, _MH_P), _rnd.randrange(0, _MH_P))
          for _ in range(_MH_K)]

TEXT_THRESHOLD_DEFAULT = 0.85
VECTOR_THRESHOLD_DEFAULT = 0.98
VECTOR_MAX_DEFAULT = 8000
MAX_AUTO_GROUP_DEFAULT = 50


# ------------------------------------------------------------------ http

def _post(path: str, payload: dict, timeout: int = 120,
          raw: bool = False):
    req = urllib.request.Request(
        f"{MDDB}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
    return body if raw else json.loads(body or b"{}")


def _patch(path: str, payload: dict, timeout: int = 60):
    """PATCH with bounded retry — mddb sometimes commits the write but
    drops the response under embed stress (same quirk
    memory-merge-proposals.py handles). /update is idempotent here:
    the payload is the full desired meta, so a replay is safe."""
    last = None
    for attempt in range(3):
        req = urllib.request.Request(
            f"{MDDB}{path}", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="PATCH")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            code = exc.code
            if code != 429 and code < 500:
                raise  # deterministic 4xx — do not replay
            last = exc
            time.sleep(min(15 * (attempt + 1), 45))
        except Exception as exc:
            last = exc
            time.sleep(5 * (attempt + 1))
    raise last


def get_doc(collection: str, key: str, lang: str = "en") -> dict | None:
    try:
        return _post("/get", {"collection": collection, "key": key,
                              "lang": lang}, timeout=30)
    except Exception:
        return None


def iter_export(collection: str, filter_meta: dict | None = None):
    """Stream /v1/export ndjson — one doc dict per line. Downloads via
    curl to a temp file first: mddb's chunked stream intermittently
    dies mid-body (curl 18 / http.client IncompleteRead, observed
    2026-12-31 on ada-ha-bank-devin-tony) and a truncated final line
    must not be parsed as a doc. --retry covers transient drops."""
    import subprocess
    import tempfile
    payload = {"collection": collection, "format": "ndjson"}
    if filter_meta:
        payload["filterMeta"] = filter_meta
    with tempfile.NamedTemporaryFile(
            suffix=".ndjson", delete=False) as tf:
        tmp = tf.name
    try:
        proc = subprocess.run(
            ["curl", "-sS", "--retry", "4", "--retry-all-errors",
             "--retry-delay", "5", "-m", "1800", "-o", tmp,
             "-X", "POST", f"{MDDB}/export",
             "-H", "Content-Type: application/json",
             "-d", json.dumps(payload)],
            capture_output=True, text=True, timeout=1900)
        if proc.returncode != 0:
            raise RuntimeError(
                f"export curl rc={proc.returncode}: {proc.stderr.strip()}")
        with open(tmp, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def meta_first(meta: dict, field: str) -> str:
    v = (meta or {}).get(field)
    if isinstance(v, list):
        return str(v[0]) if v and v[0] not in (None, "") else ""
    return str(v) if v not in (None, "") else ""


def effective_status(doc: dict) -> str:
    """Mirrors ada-voice doc_effective_status minus lazy expiry: absent
    status counts as active (the recall filter treats it the same)."""
    return meta_first(doc.get("meta") or {}, "status") or "active"


def merge_eligible(doc_status: str) -> bool:
    return doc_status in ("active", "")


# ------------------------------------------------------- text fingerprint

_vocab: dict[str, int] = {}


def _tok_id(tok: str) -> int:
    i = _vocab.get(tok)
    if i is None:
        i = len(_vocab)
        _vocab[tok] = i
    return i


def _shingle_hashes(text: str) -> list[int]:
    """Uniformly-sampled word 5-gram rolling hashes (mod 2^64)."""
    toks = _TOKEN_RE.findall(text.lower())
    n = len(toks)
    if n < _SHINGLE_N:
        if not toks:
            return []
        h = 0
        for t in toks:
            h = (h * _ROLL_B + _tok_id(t)) & _MASK64
        return [h]
    ids = [_tok_id(t) for t in toks]
    total = n - _SHINGLE_N + 1
    if total <= _MAX_SHINGLES:
        positions = range(total)
    else:
        step = total / _MAX_SHINGLES
        positions = [int(i * step) for i in range(_MAX_SHINGLES)]
    out = []
    for si in positions:
        h = 0
        for j in range(_SHINGLE_N):
            h = (h * _ROLL_B + ids[si + j]) & _MASK64
        out.append(h)
    return out


def _signature(hashes: list[int]) -> list[int] | None:
    hs = set(hashes)
    if not hs:
        return None
    sig = [_MH_P] * _MH_K
    for h in hs:
        for j, (a, b) in enumerate(_PERMS):
            v = (a * h + b) % _MH_P
            if v < sig[j]:
                sig[j] = v
    return sig


def text_signature(text: str) -> list[int] | None:
    return _signature(_shingle_hashes(text))


def sig_similarity(a: list[int], b: list[int]) -> float:
    return sum(1 for x, y in zip(a, b) if x == y) / _MH_K


# ------------------------------------------------------------- union-find

class _UF:
    def __init__(self, items):
        self.p = {x: x for x in items}

    def find(self, x):
        p = self.p
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


# ------------------------------------------------------------------ scan

def cmd_scan(args) -> int:
    collection = args.collection
    t0 = time.time()
    docs = {}   # (key,lang) -> record
    n = 0
    for d in iter_export(collection):
        n += 1
        key, lang = d.get("key"), d.get("lang") or "en"
        if not key:
            continue
        content = d.get("contentMd") or ""
        rec = {
            "key": key, "lang": lang,
            "status": effective_status(d),
            "addedAt": d.get("addedAt") or 0,
            "content_sha": hashlib.sha256(content.encode()).hexdigest(),
            "meta_keys": len(d.get("meta") or {}),
        }
        if not args.no_text:
            rec["sig"] = text_signature(content)
        docs[(key, lang)] = rec
        if n % 10000 == 0:
            print(f"  export {n} docs... ({time.time()-t0:.0f}s)",
                  file=sys.stderr)
    print(f"exported {n} docs ({len(docs)} keyed) in "
          f"{time.time()-t0:.0f}s; vocab={len(_vocab)}", file=sys.stderr)

    groups = []

    # ---- exact tier ----
    by_hash = defaultdict(list)
    for ident, rec in docs.items():
        by_hash[rec["content_sha"]].append(ident)
    for h, members in by_hash.items():
        if len(members) < 2:
            continue
        members.sort(key=lambda i: (docs[i]["addedAt"], docs[i]["key"]))
        groups.append(_group_record("exact", 1.0, members, docs))

    # ---- text tier (client-side MinHash+LSH) ----
    text_pairs = 0
    if not args.no_text:
        sig_docs = {i: r["sig"] for i, r in docs.items() if r.get("sig")}
        bands = defaultdict(list)
        for ident, sig in sig_docs.items():
            for b in range(_MH_BANDS):
                bands[(b, tuple(sig[b * _MH_ROWS:(b + 1) * _MH_ROWS]))
                      ].append(ident)
        cand = defaultdict(int)
        mega = 0
        for members in bands.values():
            if len(members) > _LSH_MAX_BAND:
                mega += len(members)
                continue
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    cand[(a, b) if a < b else (b, a)] += 1
        uf = _UF(list(sig_docs))
        pair_scores = {}
        for (a, b) in cand:
            s = sig_similarity(sig_docs[a], sig_docs[b])
            if s >= args.text_threshold:
                uf.union(a, b)
                pair_scores[(a, b)] = round(s, 4)
                text_pairs += 1
        comps = defaultdict(list)
        for ident in sig_docs:
            comps[uf.find(ident)].append(ident)
        for members in comps.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda i: (docs[i]["addedAt"], docs[i]["key"]))
            # clique check: min pairwise score over member pairs (bounded)
            clique, min_pair = _clique_check(members, pair_scores,
                                            sig_docs, args.text_threshold,
                                            args.max_auto_group)
            groups.append(_group_record(
                "text", min_pair if min_pair else args.text_threshold,
                members, docs, clique=clique,
                pair_scores=_member_pair_scores(members, pair_scores,
                                                sig_docs)))
        print(f"text tier: {len(cand)} candidates, {text_pairs} verified "
              f"pairs, mega-band members skipped={mega}", file=sys.stderr)

    # ---- vector tier (server find-duplicates, small collections only) ----
    vector_note = None
    if args.vector_max and len(docs) <= args.vector_max:
        try:
            resp = _post("/find-duplicates", {
                "collection": collection, "mode": "similar",
                "threshold": args.vector_threshold,
                "maxDocs": len(docs), "distanceMetric": "cosine"},
                timeout=300)
            for g in resp.get("similarGroups") or []:
                members = []
                for doc in g.get("documents") or []:
                    key = doc.get("key")
                    lang = doc.get("lang") or "en"
                    ident = (key, lang)
                    if ident not in docs:
                        continue
                    members.append({
                        "key": key, "lang": lang,
                        "score": doc.get("score"),
                        "status": docs[ident]["status"],
                        "addedAt": docs[ident]["addedAt"],
                    })
                if len(members) >= 2:
                    members.sort(key=lambda m: (m["addedAt"], m["key"]))
                    groups.append({
                        "tier": "vector", "score": g.get("score"),
                        "clique": False, "vector_only": True,
                        "members": members,
                        "note": "cosine similar — proposal only, never "
                                "auto-merged (0.95+ chains job families)",
                    })
            print(f"vector tier: {len(resp.get('similarGroups') or [])} "
                  f"groups, {resp.get('similarPairs', 0)} pairs "
                  f"(server, threshold={args.vector_threshold})",
                  file=sys.stderr)
        except Exception as exc:
            vector_note = f"vector tier skipped: {exc}"
            print(f"  ! {vector_note}", file=sys.stderr)
    elif args.vector_max:
        vector_note = (f"collection has {len(docs)} docs > "
                       f"--vector-max {args.vector_max} — server "
                       "find-duplicates skipped (O(n²), REST 30s write "
                       "timeout; use gRPC :11024 or client-side tiers)")
        print(f"  ! {vector_note}", file=sys.stderr)

    # split auto-apply vs proposal
    report = {
        "collection": collection,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "params": {
            "text_threshold": args.text_threshold,
            "vector_threshold": args.vector_threshold,
            "vector_max": args.vector_max,
            "max_auto_group": args.max_auto_group,
            "total_docs": len(docs),
        },
        "vector_note": vector_note,
        "groups": groups,
    }
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = out_dir / f"{collection}-dedup-{ts}.json"
    out.write_text(json.dumps(report, indent=1) + "\n")

    _print_scan_summary(report)
    print(f"wrote {out}", file=sys.stderr)
    return 0


def _group_record(tier, score, members, docs, clique=True,
                  pair_scores=None) -> dict:
    recs = []
    for ident in members:
        r = docs[ident]
        recs.append({
            "key": r["key"], "lang": r["lang"],
            "status": r["status"], "addedAt": r["addedAt"],
            "content_sha": r["content_sha"][:16],
        })
    return {
        "tier": tier, "score": score, "clique": clique,
        "members": recs,
        "pair_scores": pair_scores or {},
    }


def _clique_check(members, pair_scores, sig_docs, threshold,
                  max_auto) -> tuple[bool, float | None]:
    """Auto-merge requires every member pair >= threshold. Candidate
    pairs come from LSH; missing pairs are computed on demand (bounded
    by max_auto — bigger components are chain-suspect -> proposals)."""
    n = len(members)
    if n > max_auto:
        return False, None
    worst = 1.0
    for i in range(n):
        for j in range(i + 1, n):
            a, b = members[i], members[j]
            if a > b:
                a, b = b, a
            s = pair_scores.get((a, b))
            if s is None:
                s = round(sig_similarity(sig_docs[a], sig_docs[b]), 4)
            if s < worst:
                worst = s
            if s < threshold:
                return False, worst
    return True, worst


def _member_pair_scores(members, pair_scores, sig_docs) -> dict:
    """Record verified pair scores inside the group for the report."""
    out = {}
    n = len(members)
    if n > 60:
        return out
    for i in range(n):
        for j in range(i + 1, n):
            a, b = members[i], members[j]
            if a > b:
                a, b = b, a
            s = pair_scores.get((a, b))
            if s is None:
                s = round(sig_similarity(sig_docs[a], sig_docs[b]), 4)
            out[f"{a[0]}|{a[1]}~{b[0]}|{b[1]}"] = s
    return out


def _print_scan_summary(report: dict) -> None:
    groups = report["groups"]
    by_tier = defaultdict(lambda: {"groups": 0, "members": 0,
                                   "auto": 0, "proposals": 0})
    for g in groups:
        t = by_tier[g["tier"]]
        t["groups"] += 1
        t["members"] += len(g["members"])
        key = "auto" if (g["tier"] == "exact" or
                         (g["tier"] == "text" and g.get("clique"))) \
            else "proposals"
        t[key] += 1
    print(f"\n=== scan {report['collection']} "
          f"({report['params']['total_docs']} docs) ===")
    for tier, t in sorted(by_tier.items()):
        print(f"  {tier:6s}: {t['groups']} groups, {t['members']} member "
              f"docs — auto-merge {t['auto']}, proposals {t['proposals']}")
    if report.get("vector_note"):
        print(f"  note: {report['vector_note']}")


# ------------------------------------------------------------------ apply

def _stamp_meta(doc: dict, canonical_key: str, tier: str,
                score: float, now: str) -> dict:
    """Full meta for PATCH /v1/update (server replaces the whole map)."""
    meta = {k: (v if isinstance(v, list) else [str(v)])
            for k, v in (doc.get("meta") or {}).items()}
    prev = meta_first(meta, "status")
    meta["status"] = ["superseded"]
    meta["merge_group"] = [canonical_key]
    meta["merged_into"] = [canonical_key]
    meta["superseded_by"] = [canonical_key]
    meta["dedup_mode"] = [tier]
    meta["dedup_score"] = [f"{score:.4f}"]
    # "(absent)" sentinel: revert must restore meta byte-faithfully —
    # a doc that had no status key gets none back, not status=active.
    meta["dedup_prev_status"] = [prev if prev else "(absent)"]
    meta["dedup_at"] = [now]
    meta["dedup_job"] = [JOB_TAG]
    return meta


def _already_stamped(doc: dict, canonical_key: str) -> bool:
    meta = doc.get("meta") or {}
    return (meta_first(meta, "dedup_job") == JOB_TAG
            and meta_first(meta, "merged_into") == canonical_key)


def restore_meta(doc: dict) -> dict | None:
    """Inverse of _stamp_meta: drop dedup_* fields, restore status to
    dedup_prev_status. Returns None when the doc carries no dedup stamp
    (nothing to revert). Byte-faithful: '(absent)' restores a missing
    status key; pre-sentinel stamps that recorded 'active' for an
    absent status restore status=[active] — equivalent to the recall
    filter either way."""
    meta = {k: (v if isinstance(v, list) else [str(v)])
            for k, v in (doc.get("meta") or {}).items()}
    if meta_first(meta, "dedup_job") != JOB_TAG:
        return None
    prev = meta_first(meta, "dedup_prev_status")
    for f in STAMP_FIELDS:
        meta.pop(f, None)
    if prev == "(absent)":
        meta.pop("status", None)
    elif prev:
        meta["status"] = [prev]
    return meta


def cmd_apply(args) -> int:
    report = json.loads(Path(args.groups).read_text())
    collection = report["collection"]
    tiers = set(args.tiers.split(","))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stamped = skipped = failed = 0
    t0 = time.time()

    # Phase 1 — assignments. A doc can sit in several groups (exact and
    # text tiers overlap; groups are disjoint WITHIN a tier). A doc that
    # is canonical in any group must stay active, so it is removed from
    # the victim map even if another group wants to merge it away.
    # First assignment wins: groups are listed exact-then-text, the
    # higher-confidence tier first.
    assign: dict[tuple, tuple] = {}   # (key,lang) -> (ckey,tier,score)
    canon_idents: set[tuple] = set()
    for g in report["groups"]:
        tier = g["tier"]
        if tier not in tiers:
            continue
        if tier == "vector" or g.get("vector_only"):
            continue  # cosine groups are proposals only — never stamped
        if tier == "text" and not g.get("clique"):
            continue  # chain-suspect group -> human review
        members = [m for m in g["members"]
                   if merge_eligible(m.get("status") or "active")]
        if len(members) < 2:
            continue
        canonical = members[0]  # sorted by (addedAt, key) at scan time
        canon_idents.add((canonical["key"],
                          canonical.get("lang") or "en"))
        for m in members[1:]:
            ident = (m["key"], m.get("lang") or "en")
            assign.setdefault(ident, (canonical["key"], tier,
                                      g.get("score") or 0))
    for ident in list(assign):
        if ident in canon_idents:
            del assign[ident]

    # Phase 2 — stamp each assigned victim once.
    for (key, lang), (ckey, tier, score) in assign.items():
        if args.limit and stamped >= args.limit:
            print(f"--limit {args.limit} reached", file=sys.stderr)
            break
        doc = get_doc(collection, key, lang)
        if not doc:
            skipped += 1
            continue
        if _already_stamped(doc, ckey):
            skipped += 1
            continue
        if not merge_eligible(effective_status(doc)):
            skipped += 1  # status changed since scan
            continue
        meta = _stamp_meta(doc, ckey, tier, score, now)
        if args.dry_run:
            stamped += 1
            continue
        try:
            _patch("/update", {
                "collection": collection, "key": key,
                "lang": lang, "meta": meta}, timeout=60)
            stamped += 1
        except Exception as exc:
            failed += 1
            print(f"  ! stamp {key}: {exc}", file=sys.stderr)
        if args.delay:
            time.sleep(args.delay)
        if stamped % 100 == 0:
            print(f"  ... {stamped} stamped ({time.time()-t0:.0f}s)",
                  file=sys.stderr)
    return _apply_done(stamped, skipped, failed, t0, args)


def _apply_done(stamped, skipped, failed, t0, args) -> int:
    print(f"apply {'(dry) ' if args.dry_run else ''}done: "
          f"{stamped} stamped, {skipped} skipped, {failed} failed "
          f"in {time.time()-t0:.0f}s", file=sys.stderr)
    return 1 if failed else 0


# ----------------------------------------------------------------- revert

def cmd_revert(args) -> int:
    report = json.loads(Path(args.groups).read_text())
    collection = report["collection"]
    restored = skipped = failed = 0
    seen = set()   # same doc can sit in several groups (exact+text+
                   # vector overlap) — count/patch each once.
    t0 = time.time()
    for g in report["groups"]:
        for m in g["members"]:
            ident = (m["key"], m.get("lang") or "en")
            if ident in seen:
                continue
            seen.add(ident)
            doc = get_doc(collection, m["key"], ident[1])
            if not doc:
                skipped += 1
                continue
            meta = restore_meta(doc)
            if meta is None:
                skipped += 1
                continue
            if args.dry_run:
                restored += 1
                continue
            try:
                _patch("/update", {
                    "collection": collection, "key": m["key"],
                    "lang": ident[1], "meta": meta},
                    timeout=60)
                restored += 1
            except Exception as exc:
                failed += 1
                print(f"  ! revert {m['key']}: {exc}", file=sys.stderr)
    print(f"revert {'(dry) ' if args.dry_run else ''}done: "
          f"{restored} restored, {skipped} skipped, {failed} failed "
          f"in {time.time()-t0:.0f}s", file=sys.stderr)
    return 1 if failed else 0


# -------------------------------------------------------------------- gate

def _search_keys(path: str, payload: dict) -> list[str]:
    resp = _post(path, payload, timeout=120)
    results = resp.get("results") or []
    keys = []
    for item in results:
        doc = item.get("document") or item.get("doc") or {}
        keys.append(str(item.get("key") or doc.get("key") or ""))
    return keys


def cmd_gate(args) -> int:
    golden_path = Path(args.golden)
    golden = json.loads(golden_path.read_text())
    queries = golden.get(args.collection)
    if not queries:
        print(f"no golden queries for {args.collection} in {golden_path}",
              file=sys.stderr)
        return 1
    arms = {}
    for q in queries:
        expected = set(q.get("expectedKeys") or [])
        row = {"query": q.get("query"), "expected": sorted(expected)}
        for arm, path, extra in (
                ("vector", "/vector-search",
                 {"topK": 10, "filterMeta": {"status": ["active"]}}),
                ("fts", "/fts",
                 {"limit": 10, "filterMeta": {"status": ["active"]},
                  "algorithm": "bm25f"})):
            try:
                payload = {"collection": args.collection,
                           "query": q["query"], **extra}
                keys = _search_keys(path, payload)
                hit = expected & set(keys)
                row[arm] = {"recall": round(len(hit) / len(expected), 3)
                            if expected else None,
                            "hits": sorted(hit), "top": keys[:10]}
            except Exception as exc:
                row[arm] = {"error": str(exc)}
        arms[q["id"]] = row
        v = row.get("vector", {}).get("recall")
        f = row.get("fts", {}).get("recall")
        print(f"  {q['id']}: vector={v} fts={f}", file=sys.stderr)
    out = {
        "collection": args.collection,
        "label": args.label,
        "at": datetime.now(timezone.utc).isoformat(),
        "queries": arms,
        "recall": {
            arm: round(sum((r.get(arm) or {}).get("recall") or 0
                           for r in arms.values()) / len(arms), 3)
            for arm in ("vector", "fts")
        },
    }
    dest = Path(args.out) if args.out else None
    if dest:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, indent=1) + "\n")
        print(f"wrote {dest}", file=sys.stderr)
    print(json.dumps(out["recall"]))
    return 0


# ------------------------------------------------------------------ report

def cmd_report(args) -> int:
    report = json.loads(Path(args.groups).read_text())
    _print_scan_summary(report)
    # per-group one-liner for proposals review
    for i, g in enumerate(report["groups"]):
        auto = "AUTO" if (g["tier"] == "exact" or
                          (g["tier"] == "text" and g.get("clique"))) \
            else "PROPOSAL"
        keys = [m["key"] for m in g["members"][:4]]
        print(f"  [{i}] {g['tier']} {auto} n={len(g['members'])} "
              f"score={g.get('score')} e.g. {keys}")
    return 0


# -------------------------------------------------------------------- cli

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="build duplicate-group report")
    p.add_argument("--collection", required=True)
    p.add_argument("--out", default="data/dedup-merge")
    p.add_argument("--no-text", action="store_true")
    p.add_argument("--vector-max", type=int, default=VECTOR_MAX_DEFAULT,
                   help="skip server vector tier above this doc count "
                        "(0 disables the tier entirely)")
    p.add_argument("--text-threshold", type=float,
                   default=TEXT_THRESHOLD_DEFAULT)
    p.add_argument("--vector-threshold", type=float,
                   default=VECTOR_THRESHOLD_DEFAULT)
    p.add_argument("--max-auto-group", type=int,
                   default=MAX_AUTO_GROUP_DEFAULT,
                   help="text-tier groups larger than this are "
                        "chain-suspect -> proposals only")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("apply", help="stamp losers status=superseded")
    p.add_argument("--collection", required=True)
    p.add_argument("--groups", required=True)
    p.add_argument("--tiers", default="exact,text",
                   help="comma list; vector is never stamped")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--delay", type=float, default=0.0)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_apply)

    p = sub.add_parser("revert", help="restore pre-merge meta")
    p.add_argument("--collection", required=True)
    p.add_argument("--groups", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_revert)

    p = sub.add_parser("report", help="summarize a groups file")
    p.add_argument("--groups", required=True)
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("gate", help="recall@10 golden-set eval")
    p.add_argument("--collection", required=True)
    p.add_argument("--golden", default=str(GOLDEN))
    p.add_argument("--label", default="")
    p.add_argument("--out", default="")
    p.set_defaults(fn=cmd_gate)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
