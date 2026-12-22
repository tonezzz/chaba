#!/usr/bin/env python3
"""netdata-mail — Netdata Cloud alert-mail digest (OPS-1733 lane).

Card digest-engine-multi-source tenant 3 — the OPS-1733 consumer,
folded onto the digest-engine envelope. The ingest / daily-bucket /
render / mark+trash logic is NOT re-implemented here: this adapter
loads scripts/ops/gmail-netdata-digest.py as a module and drives its
proven functions through the engine contract (prepare/due/collect/
after_run). Engine owns cadence state, dual-channel delivery tracking,
off switch, flock and the ~/.local/state/digest-engine/ state dir —
the legacy ~/.local/state/gmail-netdata-digest/state.json is moved in
on first run (LEGACY_STATE).

Cadences: day (every run with pending mail), week (Sun, >7d catch-up),
month (1st, >40d), year (Jan 1, >400d) — same gates as the legacy job.
Day digest delivery drains pending mail: Netdata/Digested-<cad>
markers then Trash (30d recovery). Rollups read persisted daily
buckets, not raw mail.

Env (inherited from the legacy script): NETDATA_DIGEST_STATE is
ignored — engine state wins; NETDATA_DIGEST_LABEL,
NETDATA_DIGEST_INGEST_CAP, NETDATA_DIGEST_STORM_MIN,
NETDATA_DIGEST_TO still apply inside the legacy module.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from datetime import datetime
from pathlib import Path

NAME = "netdata-mail"
TITLE = "Netdata alert mail"
CADENCES = ("day", "week", "month", "year")
CHANNELS = ("email", "tg")
OFF_FILES = [Path.home() / ".config/gmail-netdata-digest.off"]
LEGACY_STATE = Path.home() / ".local/state/gmail-netdata-digest/state.json"

HERE = Path(__file__).resolve()
LEGACY_PY = HERE.parent.parent / "gmail-netdata-digest.py"

_spec = importlib.util.spec_from_file_location(
    "gmail_netdata_digest_impl", LEGACY_PY)
nd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nd)


def prepare(now: datetime, state: dict, dry_run: bool) -> None:
    """Legacy ingest block: parse unlabeled label mail into stats +
    pending; stragglers (already Digested-*-marked) queue for trash."""
    try:
        records, stragglers = nd.ingest(state)
    except SystemExit as e:
        # gmail.api raises SystemExit on HTTP/transport failure — record
        # and let the day digest still render whatever pending exists.
        state["_ingest_error"] = str(e)
        print(f"netdata-mail: ingest failed: {e}", file=sys.stderr)
        records, stragglers = [], []
    pend = state.setdefault("pending", [])
    known = {p.get("id") for p in pend}
    added = 0
    for rec in records:
        if not rec.get("id") or rec["id"] in known:
            continue
        nd.add_to_daily(state, rec)
        pend.append({
            "id": rec["id"], "dt": rec["dt"].isoformat(),
            "host": rec["host"], "cls": rec["cls"],
            "desc": rec["desc"], "trans": rec["trans"],
            "sev": rec["sev"]})
        known.add(rec["id"])
        added += 1
    state["_stragglers"] = stragglers
    state["_ingest_added"] = added
    print(f"netdata-mail: ingest {len(records)} parsed "
          f"({added} new pending), {len(stragglers)} marked stragglers, "
          f"pending total {len(pend)}")


def due(cadence: str, now: datetime, state: dict) -> bool:
    return nd.cadence_due(cadence, now, state)


def collect(cadence: str, now: datetime, state: dict, dry_run: bool):
    title, body, _span, n = nd.build_digest(cadence, now, state)
    return {"subject": title, "body": body, "count": n,
            # day always sends when due (pending non-empty by gate);
            # empty rollups mark the window processed via count==0
            "send_empty": cadence == "day"}


def after_run(now: datetime, state: dict, completed: dict,
              dry_run: bool) -> None:
    """Legacy mark+trash lifecycle. `completed` carries only cadences
    whose full CHANNELS set landed this run — same gate as the legacy
    sent_cads list."""
    stragglers = state.pop("_stragglers", []) or []
    pend = state.get("pending") or []
    sent_cads = sorted(completed.keys())
    if dry_run:
        state.pop("_ingest_added", None)
        return

    trashed = set()
    if stragglers:
        trashed |= nd.trash_ids(stragglers)
        if len(trashed) < len(stragglers):
            print(f"netdata-mail: {len(stragglers) - len(trashed)} "
                  "stragglers failed trash — retry next run",
                  file=sys.stderr)

    if "day" in completed and pend:
        pend_ids = [p["id"] for p in pend if p.get("id")]
        by_cad = {}
        for p in pend:
            for cad in nd.markers_for(p, sent_cads, now):
                by_cad.setdefault(cad, []).append(p["id"])
        marked_ok = True
        for cad, ids in by_cad.items():
            if not nd.apply_markers(ids, [cad]):
                marked_ok = False
        trashed |= nd.trash_ids(pend_ids)
        if not marked_ok:
            print("netdata-mail: marker apply incomplete — mail still "
                  "trashed (30d recovery)", file=sys.stderr)
        remaining = [p for p in pend if p.get("id") not in trashed]
        if remaining:
            print(f"netdata-mail: {len(remaining)} pending messages "
                  "failed trash — kept for retry", file=sys.stderr)
        state["pending"] = remaining
        print(f"netdata-mail: day digest delivered — marked+trashed "
              f"{len(trashed & set(pend_ids))}/{len(pend_ids)} pending")
    elif pend:
        print(f"netdata-mail: {len(pend)} pending messages await day "
              "digest delivery before trash")

    state.pop("_ingest_added", None)
    print(f"netdata-mail: done (sent {sent_cads or 'none'}, "
          f"pending {len(state.get('pending', []))})")
