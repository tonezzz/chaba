#!/usr/bin/env python3
"""mail-finance — weekly finance-mail digest (OPS-2019 follow-up).

Card digest-engine-multi-source tenant 4 — an existing digest job
folded onto the engine envelope instead of running its own parallel
send path. Logic NOT re-implemented: this adapter loads
scripts/ops/mail-finance-digest.py and drives its proven functions
(gmail+hotmail finance-sender scan, bucket grouping, mark-read) through
the engine contract. The legacy
~/.local/state/mail-finance-digest.json moves into the engine state
dir on first run (LEGACY_STATE); the legacy off switch stays honored.

Cadence: week, gated to Monday (the legacy timer slot) with a 7d
catch-up fuse. Delivery now rides the engine's email+Telegram
envelope (the legacy job was Telegram-only — the added self-email is
the engine's standard surface, noted on the card).

Lifecycle: prepare scans both inboxes for finance senders inside
MAIL_FINANCE_DIGEST_WINDOW_D (8d, 1d overlap); undelivered rows persist
in state["pending_rows"] so a failed push retries next run instead of
silently dropping. after_run on a completed week merges the done-keys,
marks the mails read, and clears pending.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAME = "mail-finance"
TITLE = "Finance mail"
CADENCES = ("week",)
CHANNELS = ("email", "tg")
OFF_FILES = [Path.home() / ".config/mail-finance-digest.off"]
LEGACY_STATE = Path.home() / ".local/state/mail-finance-digest.json"

HERE = Path(__file__).resolve()
LEGACY_PY = HERE.parent.parent / "mail-finance-digest.py"
MAX_PENDING_ROWS = 500
ROW_TTL_D = 10

_spec = importlib.util.spec_from_file_location(
    "mail_finance_digest_impl", LEGACY_PY)
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)


def _key(r: dict) -> str:
    return f"{r.get('provider')}:{r.get('id')}"


def prepare(now: datetime, state: dict, dry_run: bool) -> None:
    cutoff = now - timedelta(days=mf.WINDOW_D)
    rows = []
    for prov, fetcher in (("gmail", mf.gmail_finance_msgs),
                          ("hotmail", mf.hotmail_finance_msgs)):
        try:
            rows += fetcher(cutoff)
        except (Exception, SystemExit) as e:
            # gmail.api raises SystemExit on HTTP/transport failure
            print(f"mail-finance: {prov} fetch failed: {e}",
                  file=sys.stderr)
            state.setdefault("errors", []).append(
                f"{now.isoformat()} {prov}: {e}")

    done = state.setdefault("done", {})
    pend = state.setdefault("pending_rows", {})
    # drop stale undelivered rows (window+grace)
    stale_before = (now - timedelta(days=ROW_TTL_D)).timestamp()
    for k in [k for k, r in pend.items()
              if float(r.get("_ts", 0)) < stale_before]:
        pend.pop(k, None)
    added = 0
    for r in rows:
        k = _key(r)
        if not r.get("id") or k in done or k in pend:
            continue
        r["_ts"] = time.time()
        pend[k] = r
        added += 1
    state["_scan"] = {"rows": len(rows), "added": added,
                      "pending": len(pend)}
    print(f"mail-finance: {len(rows)} finance rows in window, "
          f"{added} new, pending {len(pend)}")


def due(cadence: str, now: datetime, state: dict) -> bool:
    # Monday slot (legacy timer) + 7d catch-up fuse
    last = (state.get("last_sent") or {}).get(cadence)
    lag = None
    if last:
        try:
            lag = (now.date()
                   - datetime.fromisoformat(last).date()).days
        except Exception:
            lag = None
    if now.weekday() == 0:
        return True
    return lag is None or lag >= 7


def collect(cadence: str, now: datetime, state: dict, dry_run: bool):
    pend = state.get("pending_rows") or {}
    if not pend:
        return {"empty": True, "note": "no new finance mail"}
    rows = sorted(pend.values(), key=lambda r: r.get("date") or "")
    title = (f"Mail finance digest — {len(rows)} items "
             f"({mf.WINDOW_D:.0f}d, gmail+hotmail)")
    return {"subject": title, "body": mf.digest_body(rows),
            "count": len(rows)}


def after_run(now: datetime, state: dict, completed: dict,
              dry_run: bool) -> None:
    state.pop("_scan", None)
    if dry_run or "week" not in completed:
        return
    pend = state.get("pending_rows") or {}
    if not pend:
        return
    done = state.setdefault("done", {})
    gmail_ids = [r["id"] for r in pend.values()
                 if r.get("provider") == "gmail" and r.get("id")]
    hotmail_ids = [r["id"] for r in pend.values()
                   if r.get("provider") == "hotmail" and r.get("id")]
    try:
        mf.gmail_mark_read(gmail_ids)
    except SystemExit as e:
        print(f"mail-finance: gmail mark-read failed: {e}",
              file=sys.stderr)
    mf.hotmail_mark_read(hotmail_ids)
    for k in pend:
        done[k] = time.time()
    state["pending_rows"] = {}
    # bound done-state like the legacy script
    if len(done) > mf.MAX_STATE:
        keep = sorted(done.items(), key=lambda kv: -kv[1])[
            :mf.MAX_STATE]
        state["done"] = dict(keep)
    print(f"mail-finance: delivered {len(pend)} items "
          f"({len(gmail_ids)} gmail, {len(hotmail_ids)} hotmail), "
          "marked read")
