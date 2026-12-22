#!/usr/bin/env python3
"""Compile rolling digest-<target>-<ISOweek> docs + backfill abstract meta.

MEM-3002 digest tier (card ada-memory-read-path-payload-budget-dist):
ada_memory_search surfaces kind=digest hits flagged digest/digest_of so
the model drills into the member keys a digest lists instead of
injecting N full docs. Derived/regenerable — never authoritative.

Targets:
  sessions  -> ada-ha-recall-summary-<instance> (ops plane) — digests
               the session/daily/weekly/monthly summary docs that
               scope=sessions recall reads; digest_of=sessions.
  <bank>    -> the bank's mddb_collection (leader plane) — digests its
               active docs; digest_of=<bank>. Default: general; repeat
               --bank to add more (e.g. --bank home).

Digest doc: key digest-<target>-<YYYY>W<ww>, kind=digest, status=active,
meta period/source_keys/generated_at/digest_of/abstract. Regenerated
only when the source-key set changed (same rollup_needed pattern as
rollup-summaries.py). Runs after ada-memory-rollup so the sessions
digest sees that night's fresh dailies.

Also backfills meta.abstract (~200 chars) on docs missing it — the same
field ada-voice memory_meta() stamps at write time — so older docs gain
the gist hits now carry. Bounded per run by --backfill-limit.

Usage:
  bank-digest.py [--instance tony ...] [--bank general ...]
                 [--dry-run] [--no-abstract-backfill]
                 [--backfill-limit N] [--max-sources N]
Env: GEMINI_API_KEY (LLM compile; extractive fallback without it),
     MDDB_BASE_URL / MDDB_OPS_URL (plane overrides),
     ADA_MEMORY_DIGEST_MODEL (default gemini-3.5-flash-lite).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location(
    "ada_sync", Path(__file__).with_name("sync-ada-memory-to-mddb.py")
)
ada_sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ada_sync)

import gemini_rest

MODEL = os.environ.get("ADA_MEMORY_DIGEST_MODEL", "gemini-3.5-flash-lite")

# Mirror of ada-voice backend/memory_ops._doc_abstract /
# ADA_ABSTRACT_MAX_CHARS — keep the cap and the boundary rule in sync;
# the field contract lives in ssot.apps.ada-memory-schema.yml.
ABSTRACT_MAX_CHARS = int(os.environ.get("ADA_MEMORY_ABSTRACT_CHARS", "200"))

DIGEST_MAX_SOURCES = int(os.environ.get("ADA_MEMORY_DIGEST_MAX_SOURCES", "150"))

# Kinds that count as sessions-tier sources (same set _session_hits can
# surface). Digest/rollup kinds are excluded — a digest of digests
# drifts.
SESSION_SOURCE_KINDS = {
    "session-summary", "daily-summary", "weekly-summary",
    "monthly-summary",
}


def doc_abstract(text) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= ABSTRACT_MAX_CHARS:
        return s
    cut = s[:ABSTRACT_MAX_CHARS]
    for sep in (". ", "! ", "? ", "; ", " — ", " | ", " • "):
        idx = cut.rfind(sep)
        if idx >= ABSTRACT_MAX_CHARS // 2:
            return cut[: idx + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "…"


def _meta_first(doc: dict, name: str) -> str:
    v = (doc.get("meta") or {}).get(name)
    if isinstance(v, list) and v:
        return str(v[0])
    return str(v) if isinstance(v, str) else ""


def _meta_get(doc: dict, name: str) -> list[str]:
    v = (doc.get("meta") or {}).get(name)
    if isinstance(v, list):
        return [str(x) for x in v]
    return [str(v)] if v not in (None, "") else []


def _is_digest_doc(doc: dict) -> bool:
    return (_meta_first(doc, "kind") == "digest"
            or str(doc.get("key") or "").startswith("digest-"))


def backfill_abstracts(
    mddb: "ada_sync.Mddb", collection: str, docs: list[dict],
    limit: int, dry: bool,
) -> int:
    """Stamp meta.abstract on docs that lack it. Re-adds the doc with
    merged meta (mddb /add upserts and re-embeds — bounded by limit).
    Returns the number of docs updated."""
    updated = 0
    for d in docs:
        if updated >= limit:
            break
        key = d.get("key")
        content = d.get("contentMd") or d.get("content_md") or ""
        if not key or not str(content).strip():
            continue
        if _meta_get(d, "abstract"):
            continue
        abstract = doc_abstract(content)
        if not abstract:
            continue
        meta = dict(d.get("meta") or {})
        meta["abstract"] = [abstract]
        print(f"  {'(dry) ' if dry else ''}abstract {collection}/{key}")
        if not dry:
            mddb.add(collection, str(key), str(content), meta,
                     lang=str(d.get("lang") or "en"))
        updated += 1
    return updated


def _sources_for_sessions(docs: list[dict]) -> list[dict]:
    return [d for d in docs
            if _meta_first(d, "kind") in SESSION_SOURCE_KINDS
            and not _is_digest_doc(d)]


def _sources_for_bank(docs: list[dict]) -> list[dict]:
    out = []
    for d in docs:
        if _is_digest_doc(d):
            continue
        status = _meta_first(d, "status")
        # Bank recall only surfaces active docs (missing status is
        # treated as active by _doc_to_hit).
        if status and status != "active":
            continue
        if not str(d.get("contentMd") or d.get("content_md") or "").strip():
            continue
        out.append(d)
    return out


def compile_digest(sources: list[dict], label: str) -> str | None:
    """LLM digest over source abstracts+keys; extractive fallback keeps
    the job useful without a model key."""
    lines = []
    for d in sources:
        abstract = (_meta_get(d, "abstract") or [""])[0] \
            or doc_abstract(d.get("contentMd") or "")
        lines.append(f"- {d.get('key')}: {abstract}")
    joined = "\n".join(lines)
    prompt = (
        f"Memory-bank digest for {label} — {len(sources)} source docs.\n"
        f"{joined}\n\n"
        "Write a compact rolling digest of this memory bank: the main "
        "topics/themes currently covered, then a 'Keys:' section listing "
        "the source doc keys grouped under each theme. Keep it under "
        "1200 characters. This digest is a derived index — facts live "
        "in the member docs, so name keys precisely."
    )
    text = gemini_rest.generate(prompt, MODEL)
    if text:
        return text.strip()
    # Extractive fallback: abstracts in source order + the key list —
    # still a usable pointer index when the model is unavailable.
    head = "\n".join(lines[:40])
    keys = ", ".join(str(d.get("key")) for d in sources[:80])
    return (f"Extractive digest of {label} ({len(sources)} docs — "
            f"LLM compile unavailable):\n{head}\n\nKeys: {keys}")


def digest_needed(existing: dict | None, source_keys: list[str]) -> bool:
    if existing is None:
        return True
    # An extractive-fallback digest (written when no model key was
    # available) regenerates even with unchanged sources — the LLM
    # compile is strictly better and costs one call.
    if str(existing.get("contentMd") or "").startswith(
            "Extractive digest of"):
        return True
    return (_meta_get(existing, "source_keys") or []) != source_keys


def write_digest(
    mddb: "ada_sync.Mddb", collection: str, key: str, target: str,
    period: str, source_keys: list[str], sources: list[dict],
    label: str, dry: bool,
) -> None:
    text = compile_digest(sources, label)
    if not text:
        print(f"  ! {key}: compile produced nothing — skipped")
        return
    meta = {
        "kind": ["digest"],
        "status": ["active"],
        "source": ["extract"],
        "written_by": ["bank-digest"],
        "digest_of": [target],
        "period": [period],
        "source_keys": source_keys,
        "abstract": [doc_abstract(text)],
        "generated_at": [datetime.now(timezone.utc).isoformat()],
        "valid_from": [date.today().isoformat()],
        "last_verified": [date.today().isoformat()],
    }
    print(f"  {'(dry) ' if dry else ''}w {collection}/{key} "
          f"({len(source_keys)} sources, {len(text)} chars)")
    if not dry:
        mddb.add(collection, key, text, meta, lang="en")


def process_collection(
    mddb: "ada_sync.Mddb", collection: str, target: str, label: str,
    source_picker, dry: bool, backfill_limit: int, max_sources: int,
) -> None:
    print(f"{collection} (digest_of={target}):")
    docs = mddb.list_docs(collection)
    print(f"  {len(docs)} docs listed")
    n = backfill_abstracts(mddb, collection, docs, backfill_limit, dry)
    if n:
        print(f"  abstract backfilled on {n} doc(s)")
        if not dry:
            docs = mddb.list_docs(collection)
    sources = source_picker(docs)
    sources = sorted(sources, key=lambda d: str(d.get("key") or ""))
    if len(sources) > max_sources:
        # Deterministic tail slice of the key-sorted sources — for the
        # dated session keys that's the newest window; bank slug keys
        # have no reliable recency order, so this is a stable subset,
        # not a recency claim.
        print(f"  ! {len(sources)} sources > {max_sources} — keeping "
              "the last key-sorted slice")
        sources = sources[-max_sources:]
    if not sources:
        print("  no sources — skipped")
        return
    skeys = sorted(str(d.get("key") or "") for d in sources)
    iso = date.today().isocalendar()
    week = f"{iso[0]}W{iso[1]:02d}"
    key = f"digest-{target}-{week}"
    existing = next((d for d in docs if d.get("key") == key), None)
    if not digest_needed(existing, skeys):
        print(f"  = {key} (unchanged)")
        return
    write_digest(mddb, collection, key, target, week, skeys, sources,
                 label, dry)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mddb", default=os.environ.get(
        "MDDB_BASE_URL", "http://100.102.134.91:11023/v1"),
        help="leader-plane base (bank collections)")
    ap.add_argument("--mddb-ops", default=os.environ.get(
        "MDDB_OPS_URL", "http://100.123.163.11:11025/v1"),
        help="ops-plane base (recall-summary collections)")
    ap.add_argument("--instance", action="append",
                    help="sessions digest per instance; default = all "
                         "from bank registry")
    ap.add_argument("--bank", action="append", default=None,
                    help="bank name to digest (repeatable); default "
                         "general only")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-abstract-backfill", action="store_true")
    ap.add_argument("--backfill-limit", type=int, default=300)
    ap.add_argument("--max-sources", type=int, default=DIGEST_MAX_SOURCES)
    args = ap.parse_args()

    banks = (yaml_banks() or {})
    bank_names = args.bank if args.bank is not None else ["general"]

    leader = ada_sync.Mddb(args.mddb)
    ops = ada_sync.Mddb(args.mddb_ops)

    # --- sessions tier: one digest per recall-summary collection ---
    all_instances = sorted({i for spec in banks.values()
                            for i in (spec.get("instances") or [])})
    instances = args.instance or all_instances or ["tony", "michael"]
    for inst in instances:
        process_collection(
            ops, f"ada-ha-recall-summary-{inst}", "sessions",
            f"Ada sessions ({inst})", _sources_for_sessions,
            args.dry_run,
            0 if args.no_abstract_backfill else args.backfill_limit,
            args.max_sources)

    # --- bank tier ---
    for name in bank_names:
        spec = banks.get(name) or {}
        coll = spec.get("mddb_collection") or f"ada-ha-bank-{name}"
        if "{instance}" in str(coll):
            print(f"bank {name}: instance-scoped collection {coll} — "
                  "skipped (per-instance digests not supported yet)")
            continue
        process_collection(
            leader, coll, name, f"Ada memory bank '{name}'",
            _sources_for_bank, args.dry_run,
            0 if args.no_abstract_backfill else args.backfill_limit,
            args.max_sources)
    return 0


def yaml_banks() -> dict:
    try:
        import yaml
        return yaml.safe_load(
            ada_sync.SSOT.read_text()).get("banks") or {}
    except Exception as exc:
        print(f"warning: bank registry unreadable ({exc}) — "
              "falling back to collection-name defaults", file=sys.stderr)
        return {}


if __name__ == "__main__":
    sys.exit(main())
