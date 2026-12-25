#!/usr/bin/env python3
"""archive-done — daily retention sweep for verified done cards (KNB-1178).

Scans docs/ssot/kanban/cards/*.yml for cards that are column=done AND
action.verified AND updated older than ARCHIVE_DAYS (default 7), then
moves each through board-api POST /action {do: archive} — the write door
re-checks eligibility, writes the comms line, moves the file to
cards/archive/ (non-recursive glob keeps it off the board, in git) and
commits both sides of the move. This script never edits card files.

Card cap (Tony 2026-11-09; verified-only since 2026-12-25): when the
board still holds more than --cap cards (default 600) after the verified
pass, the oldest VERIFIED done cards older than --days are archived too
({do: archive, cap: true}), until the board is back under the cap —
unverified done cards are never cap-archived, so an over-cap board may
stay over cap. Only column=done is ever touched,
cards with unanswered requests are skipped, and archive is reversible
(do=unarchive; files stay in git under cards/archive/).

Archive-exempt (2026-12-18, card fixture-archive-guard-durable-flag):
cards tagged 'eval-fixture' or carrying archive_exempt:true are skipped
on BOTH passes regardless of request state — mirrors board-api
_archive_exempt. The cap path used to rely on an unanswered request for
fixture immunity, which is one answered request away from archiving a
permanent eval fixture (ada-ocb-eval-fixture rot 2026-12-14).

Run on a host with repo access; default transport is the local board-api
(BOARD_API env, default http://127.0.0.1:8787 — idc03 served checkout).

Usage: archive-done.py [--apply] [--days N] [--cap N]
  Default is dry-run: prints candidates, mutates nothing.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import yaml

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}

REPO = Path(__file__).resolve().parents[2]
CARD_DIR = Path(os.environ.get(
    "KANBAN_CARD_DIR", REPO / "docs/ssot/kanban/cards"))
API = os.environ.get("BOARD_API", "http://127.0.0.1:8787")
TZ = dt.timezone(dt.timedelta(hours=7))  # board-api now() stamp
AUTO_CARD_PREFIXES = ("timer-alert-", "job-auto-", "cms-auto-")

# Terminal-transition comms — mirrors board-api _DONE_TRANSITION_RE.
_DONE_TRANSITION_RE = re.compile(
    r"->\s*done\b|closed by\b|->\s*archive\b")


def _last_done_transition(card: dict):
    """Timestamp of the newest '-> done'/'closed by'/'-> archive' comm,
    else None. `updated` is stamped on every write incl. producer comms,
    which kept all done cards artificially fresh and starved this sweep
    (0 candidates on 2026-12-25 despite 1249 cards) — age must key on
    when the card actually entered done, matching board-api
    _done_since."""
    latest = None
    for m in card.get("comms") or []:
        if not isinstance(m, dict):
            continue
        if not _DONE_TRANSITION_RE.search(str(m.get("text") or "")):
            continue
        when, _ = _parse_updated({"updated": str(m.get("at") or "")})
        if when is not None and (latest is None or when > latest):
            latest = when
    return latest


def _exempt(c: dict) -> bool:
    """Mirror of board-api _archive_exempt — tag 'eval-fixture' or
    archive_exempt:true never archives (verified or cap pass)."""
    return ("eval-fixture" in (c.get("tags") or [])
            or bool(c.get("archive_exempt")))


def _parse_updated(card: dict, path: Path | None = None) -> tuple[dt.datetime | None, str]:
    """Parse card updated timestamp (falling back to created when updated is
    empty). Accepts '%Y-%m-%d %H:%M', '%Y-%m-%d', and ISO-8601 normalized to
    UTC+7 naive wall time so dry-run stays aligned with board-api do_archive."""
    raw = str(card.get("updated") or "").strip()
    if not raw:
        raw = str(card.get("created") or "").strip()
    if not raw:
        return None, raw
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw, fmt), raw
        except ValueError:
            pass
    try:
        iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        when = dt.datetime.fromisoformat(iso)
    except ValueError:
        return None, raw
    if when.tzinfo is not None:
        when = when.astimezone(TZ).replace(tzinfo=None)
    return when, raw


def _is_auto_card(cid: str) -> bool:
    return cid.startswith(AUTO_CARD_PREFIXES)


def _scan_all(days: float, cap_days: float | None = None,
              auto_days: float | None = None) -> tuple[int, list[dict], int]:
    """(total board cards, eligible done cards oldest-first, unparseable count)."""
    now = dt.datetime.now()
    eff_cap_days = days if cap_days is None else cap_days
    eff_auto_days = days if auto_days is None else auto_days
    min_floor = min(days, eff_cap_days, eff_auto_days)
    total, bad_dates, out = 0, 0, []
    for p in sorted(CARD_DIR.glob("*.yml")):
        try:
            c = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        if not isinstance(c, dict):
            continue
        total += 1
        if c.get("column") != "done":
            continue
        when, upd = _parse_updated(c, p)
        if when is None:
            bad_dates += 1
            continue
        done_when = _last_done_transition(c)
        if done_when is not None:
            when = done_when
        age_days = (now - when).total_seconds() / 86400.0
        if age_days < min_floor:
            continue
        open_req = any(not r.get("answer") for r in (c.get("requests") or [])
                       if isinstance(r, dict))
        out.append({"id": c.get("id") or p.stem, "file": p.name,
                    "updated": upd, "when": when, "age_days": age_days,
                    "open_req": open_req,
                    "exempt": _exempt(c),
                    "verified": bool((_act(c)).get("verified")),
                    "title": str(c.get("title") or "")[:70]})
    out.sort(key=lambda c: c["when"])
    return total, out, bad_dates


def scan(days: float, cap_days: float | None = None,
         auto_days: float | None = None) -> tuple[int, list[dict]]:
    """(total board cards, aged done cards oldest-first). Eligibility
    mirrors board-api do_archive so dry-run matches what the door accepts."""
    total, out, _ = _scan_all(days, cap_days=cap_days, auto_days=auto_days)
    return total, out


def plan(days: float, cap: int, cap_days: float | None = None,
         auto_days: float | None = None) -> tuple[int, list[dict], list[dict]]:
    eff_cap_days = days if cap_days is None else cap_days
    eff_auto_days = days if auto_days is None else auto_days
    total, aged, _ = _scan_all(days, cap_days=eff_cap_days,
                               auto_days=eff_auto_days)
    verified = []
    verified_ids = set()
    for c in aged:
        if not c["verified"] or c["exempt"]:
            continue
        floor = eff_auto_days if _is_auto_card(c["id"]) else days
        if c["age_days"] >= floor:
            entry = dict(c, min_days=floor, cap=False)
            verified.append(entry)
            verified_ids.add(c["id"])
    over = total - len(verified) - cap
    # Cap pass is verified-only too (Tony 2026-12-25): over-cap boards stay
    # over cap rather than silently archiving unverified done work.
    capped = [dict(c, min_days=eff_cap_days, cap=True)
              for c in aged
              if c["id"] not in verified_ids
              and c["verified"] and not c["open_req"] and not c["exempt"]
              and c["age_days"] >= eff_cap_days]
    return total, verified, capped[:max(over, 0)]


def archive(cid: str, cap: bool, days: float | None = None) -> dict:
    # Pass the sweep's own age threshold through to the write door.
    # Without this the API used its independent 7d service default, so
    # `--days 2` dry-runs listed cards the door then rejected as fresh.
    body = {"id": cid, "do": "archive"}
    if days is not None:
        body["min_days"] = float(days)
    if cap:
        body["cap"] = True
    req = urllib.request.Request(
        API + "/action", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or "{}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true",
                    help="actually archive (default: dry-run)")
    ap.add_argument("--days", type=float, default=7.0,
                    help="age threshold (default 7)")
    ap.add_argument("--cap", type=int, default=600,
                    help="board card cap; 0 disables (default 600)")
    ap.add_argument("--cap-days", type=float, default=1.0,
                    help="age floor for cap pass (default 1.0d)")
    ap.add_argument("--auto-days", type=float, default=2.0,
                    help="age floor for auto-alert done cards (default 2.0d)")
    args = ap.parse_args()

    total, _, bad_dates = _scan_all(args.days, cap_days=args.cap_days,
                                    auto_days=args.auto_days)
    _, verified, capped = plan(args.days, args.cap or 10**9,
                               cap_days=args.cap_days,
                               auto_days=args.auto_days)
    print(f"board: {total} cards, cap {args.cap or 'off'}")
    if bad_dates:
        print(f"unparseable done timestamps skipped: {bad_dates}")
    print(f"{len(verified)} verified candidate(s) (done+verified, "
          f">{args.days}d normal / >{args.auto_days}d auto)")
    print(f"{len(capped)} cap candidate(s) (oldest done, >{args.cap_days}d, "
          f"no open requests, not archive-exempt)")
    for c in verified + capped:
        tag = "cap" if c.get("cap", not c["verified"]) else "verified"
        print(f"  [{tag:<8}] {c['id']:<40} {c['updated']}  {c['title']}")
    left = total - len(verified) - len(capped)
    if args.cap and left > args.cap:
        print(f"note: {left} cards remain after sweep — still over cap "
              f"(not enough aged done cards)")
    if not args.apply:
        print("dry-run — pass --apply to archive")
        return 0

    ok = fail = 0
    for c in verified + capped:
        try:
            res = archive(c["id"], cap=c.get("cap", not c["verified"]),
                          days=c.get("min_days", args.days))
            print(f"  archived {c['id']}: {res.get('message') or res}")
            ok += 1
        except Exception as e:
            print(f"  FAILED {c['id']}: {e}", file=sys.stderr)
            fail += 1
    print(f"done: {ok} archived, {fail} failed")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
