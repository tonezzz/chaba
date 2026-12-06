#!/usr/bin/env python3
"""pre-upgrade-backup-prune.py — retention for MDDB upgrade/rollback snapshots.

Nightly backups (<instance>-<yyyymmdd>-<hhmm>.db.gz) are already bounded by
mddb-backup.sh (KEEP_COPIES per instance + whole-dir cap) and the weekly
offload. Upgrade/rollback snapshots named *-pre-<version>-* match NEITHER
glob — the 2.19.14 rollout left ~6.7G of them on idc03+idc02 with no prune
rule (card mddb-pre-upgrade-backup-retention-prune-b161dd / MEM-1917).

Retention rule — DECLARED in docs/ssot/infrastructure/ssot.mddb-retention.yml
(backup_files.pre_upgrade), loaded at run time; built-in DEFAULT_POLICY is
only a fallback for running outside a repo checkout:

  A *-pre-* snapshot is deletable only when ALL hold:
    1. it is NOT the newest pre-upgrade file for its bank (the name prefix
       before "-pre-", after instance_aliases) inside the same scanned
       dir — the newest per bank is always retained;
    2. every rollout card matching the file's version digits (kanban card
       id contains e.g. "21914" for 2.19.14, and id/title matches an
       mddb/upgrade/rollout keyword) is column:done — archived cards count
       as done;
    3. soak_days have elapsed since the LATER of the file's mtime and the
       newest matched card's `updated` stamp — the snapshot survives the
       rollout close plus a soak window.

  Unresolvable card state (no match, repo/board unreachable) => KEEP.
  This script only ever deletes *-pre-* backup files; nightly backups are
  untouched.

Usage:
  pre-upgrade-backup-prune.py                 # dry-run report (default)
  pre-upgrade-backup-prune.py --apply         # actually delete
  pre-upgrade-backup-prune.py --dir ~/mddb-backups [--dir ...]
  pre-upgrade-backup-prune.py --notify        # post /comment on matched
                                              # rollout cards after deletes
  pre-upgrade-backup-prune.py --soak-days 14  # override declared soak

Env: CHABA_REPO (repo root override), BOARD_API (default
http://127.0.0.1:8787, tailnet fallback), MDDB_BACKUP_PRUNE_DIRS
(colon-separated dir override).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

_CHABA_REPO = os.environ.get("CHABA_REPO")
REPO = (Path(_CHABA_REPO).resolve() if _CHABA_REPO
        else Path(__file__).resolve().parents[2])
POLICY_FILE = REPO / "docs/ssot/infrastructure/ssot.mddb-retention.yml"
CARDS_DIR = REPO / "docs/ssot/kanban/cards"

LOOPBACK_API = "http://127.0.0.1:8787"
TAILNET_API = "https://idc03.taila0626a.ts.net:10000"

DEFAULT_POLICY = {
    "soak_days": 7,
    "keep_newest_per_bank": True,
    "dirs_by_host": {
        "idc03": ["~/mddb-backups"],
        "idc02": ["~/mddb-backups", "~/mddb-backups-idc03"],
    },
    "default_dirs": ["~/mddb-backups"],
    "instance_aliases": {"mddb-leader": "mddb"},
    "closed_columns": ["done"],
    "card_keywords": ["mddb", "upgrade", "rollout"],
    "filename_extensions": [".db.gz", ".db.gz.UNVERIFIED", ".db"],
}

# <bank>-pre-<version>-<yyyymmdd>-<hhmm>.db[.gz][.UNVERIFIED]
# version is greedy up to the LAST -YYYYMMDD-HHMM stamp so dashed
# versions (2.19.14-rc1) still parse.
PRE_RE = re.compile(
    r"^(?P<bank>.+)-pre-(?P<version>.+)-(?P<stamp>\d{8}-\d{4})"
    r"(?P<ext>\.db(?:\.gz)?(?:\.UNVERIFIED)?)$")

CARD_TS_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S")


def log(msg: str) -> None:
    print(f"[{datetime.now():%F %T}] {msg}", flush=True)


def load_policy() -> dict:
    """Declared rule from ssot.mddb-retention.yml; DEFAULT_POLICY fallback."""
    pol = dict(DEFAULT_POLICY)
    pol["dirs_by_host"] = {k: list(v) for k, v in
                           DEFAULT_POLICY["dirs_by_host"].items()}
    pol["default_dirs"] = list(DEFAULT_POLICY["default_dirs"])
    pol["instance_aliases"] = dict(DEFAULT_POLICY["instance_aliases"])
    pol["closed_columns"] = list(DEFAULT_POLICY["closed_columns"])
    pol["card_keywords"] = list(DEFAULT_POLICY["card_keywords"])
    pol["filename_extensions"] = list(DEFAULT_POLICY["filename_extensions"])
    try:
        import yaml
        doc = yaml.safe_load(POLICY_FILE.read_text()) or {}
    except Exception as exc:
        log(f"policy: {POLICY_FILE} unreadable ({exc}) — built-in defaults")
        return pol
    sec = (doc.get("backup_files") or {}).get("pre_upgrade") or {}
    if sec.get("soak_days") is not None:
        pol["soak_days"] = int(sec["soak_days"])
    if sec.get("keep_newest_per_bank") is not None:
        pol["keep_newest_per_bank"] = bool(sec["keep_newest_per_bank"])
    if sec.get("dirs_by_host"):
        pol["dirs_by_host"] = {str(k): [str(x) for x in v]
                               for k, v in sec["dirs_by_host"].items()}
    if sec.get("default_dirs"):
        pol["default_dirs"] = [str(x) for x in sec["default_dirs"]]
    if sec.get("instance_aliases"):
        pol["instance_aliases"] = {str(k): str(v)
                                   for k, v in sec["instance_aliases"].items()}
    cm = sec.get("card_match") or {}
    if cm.get("closed_columns"):
        pol["closed_columns"] = [str(c) for c in cm["closed_columns"]]
    if cm.get("keywords"):
        pol["card_keywords"] = [str(k).lower() for k in cm["keywords"]]
    return pol


def parse_pre_name(name: str) -> dict | None:
    m = PRE_RE.match(name)
    if not m:
        return None
    return {"bank": m.group("bank"), "version": m.group("version"),
            "stamp": m.group("stamp"), "ext": m.group("ext")}


def version_digits(version: str) -> str:
    return re.sub(r"\D", "", version)


def bank_key(bank: str, aliases: dict) -> str:
    return aliases.get(bank, bank)


def parse_card_ts(raw) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    for fmt in CARD_TS_FORMATS:
        try:
            return datetime.strptime(s, fmt).timestamp()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _card_scalars(path: Path) -> dict:
    """Top-level column/updated/id from a card YAML without needing yaml."""
    out = {}
    try:
        for line in path.read_text(errors="replace").splitlines():
            if line.startswith(" ") or line.startswith("\t") or ":" not in line:
                continue
            k, _, v = line.partition(":")
            k = k.strip()
            if k in ("column", "updated", "id", "title"):
                out[k] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def _card_fields(card: dict, cards_dir: Path | None) -> dict:
    """Normalize a card (board-api dict or {path,fields}) to id/column/updated."""
    if "path" in card:
        f = card.get("fields") or {}
        cid = f.get("id") or card["path"].stem
        return {"id": cid, "column": f.get("column"),
                "updated": f.get("updated"), "source": "file:" + str(card["path"])}
    return {"id": card.get("id"), "column": card.get("column"),
            "updated": card.get("updated"), "source": "board-api"}


def local_card_candidates(cards_dir: Path, digits: str,
                          keywords: list[str]) -> list[dict]:
    """Cards whose id contains the version digits and looks rollout-ish."""
    if not cards_dir.is_dir():
        return []
    kw = [k.lower() for k in keywords]
    out = []
    for p in sorted(cards_dir.rglob("*.yml")):
        f = _card_scalars(p)
        cid = f.get("id") or p.stem
        if digits not in cid:
            continue
        hay = f"{cid} {f.get('title', '')}".lower()
        if not any(k in hay for k in kw):
            continue
        out.append({"path": p, "fields": f})
    return out


def board_api_candidates(api: str, digits: str,
                         keywords: list[str]) -> list[dict]:
    try:
        req = urllib.request.Request(api.rstrip("/") + "/cards")
        payload = json.loads(urllib.request.urlopen(req, timeout=20).read())
    except Exception:
        return []
    cards = payload.get("cards") if isinstance(payload, dict) else payload
    if not isinstance(cards, list):
        cards = (payload.get("data") or {}).get("cards") or []
    kw = [k.lower() for k in keywords]
    out = []
    for c in cards:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "")
        if digits not in cid:
            continue
        hay = f"{cid} {c.get('title') or ''}".lower()
        if not any(k in hay for k in kw):
            continue
        out.append(c)
    return out


def resolve_cards(digits: str, pol: dict,
                  cards_dir: Path | None = None) -> tuple[list[dict], str]:
    """Find rollout cards for a version digit string. Returns (cards, source).

    The repo checkout's kanban/cards tree (incl. archive/) is authoritative
    enough at 7d soak scale — kanban-commit keeps it current. board-api is
    only consulted when no checkout is present at all (offline runs), so a
    scheduled job never depends on board-api uptime."""
    cards_dir = cards_dir or CARDS_DIR
    if cards_dir.is_dir():
        local = local_card_candidates(cards_dir, digits, pol["card_keywords"])
        return ([_card_fields(c, cards_dir) for c in local],
                "repo-cards" if local else "repo-cards:nomatch")
    api = os.environ.get("BOARD_API") or LOOPBACK_API
    for base in dict.fromkeys([api, LOOPBACK_API, TAILNET_API]):
        remote = board_api_candidates(base, digits, pol["card_keywords"])
        if remote:
            return [_card_fields(c, None) for c in remote], f"board-api:{base}"
    return [], "unresolved"


def card_closed(card: dict, closed_columns: list[str]) -> bool:
    col = str(card.get("column") or "").strip().lower()
    if col in closed_columns:
        return True
    # archived cards live under cards/archive/ — done by definition
    src = str(card.get("source") or "")
    return "/archive/" in src and col in ("", "done")


def soak_base_ts(path: Path, cards: list[dict]) -> float:
    base = path.stat().st_mtime
    for c in cards:
        ts = parse_card_ts(c.get("updated"))
        if ts is not None:
            base = max(base, ts)
    return base


def decide(entries: list[dict], pol: dict, now: float,
           cards_dir: Path | None = None) -> list[dict]:
    """Annotate each entry with keep/prune + reason. entries carry path,
    parsed name parts, bank_key, mtime."""
    soak_s = float(pol["soak_days"]) * 86400
    closed = [c.lower() for c in pol["closed_columns"]]
    card_cache: dict[str, tuple[list[dict], str]] = {}
    for e in entries:
        e["action"] = "keep"
        e["reason"] = ""
        e["cards"] = []
        e["card_source"] = ""
    # newest per (dir, bank) is always retained
    groups: dict[tuple, list[dict]] = {}
    for e in entries:
        groups.setdefault((e["dir"], e["bank_key"]), []).append(e)
    for g in groups.values():
        g.sort(key=lambda e: (e["mtime"], e["name"]), reverse=True)
        for i, e in enumerate(g):
            if i == 0 and pol["keep_newest_per_bank"]:
                e["reason"] = "newest pre-upgrade backup for bank"
    for e in entries:
        if e["reason"]:
            continue
        digits = version_digits(e["version"])
        if not digits:
            e["reason"] = "unparseable version — no card lookup possible"
            continue
        if digits not in card_cache:
            card_cache[digits] = resolve_cards(digits, pol, cards_dir)
        cards, source = card_cache[digits]
        e["cards"], e["card_source"] = cards, source
        if not cards:
            e["reason"] = f"no rollout card matched version {e['version']}"
            continue
        open_cards = [c for c in cards if not card_closed(c, closed)]
        if open_cards:
            e["reason"] = ("rollout card(s) still open: " +
                           ",".join(str(c.get("id")) for c in open_cards))
            continue
        base = soak_base_ts(e["path"], cards)
        eligible_at = base + soak_s
        if now < eligible_at:
            e["reason"] = (f"soak: eligible {datetime.fromtimestamp(eligible_at):%F %T} "
                           f"(soak_days={pol['soak_days']})")
            continue
        e["action"] = "prune"
        e["reason"] = (f"card(s) done + soak elapsed "
                       f"({pol['soak_days']}d since {datetime.fromtimestamp(base):%F %T})")
    return entries


def scan_dirs(dirs: list[str]) -> list[dict]:
    entries = []
    for d in dirs:
        p = Path(os.path.expanduser(d))
        if not p.is_dir():
            log(f"dir {p}: absent — skipped")
            continue
        for f in sorted(p.iterdir()):
            if not f.is_file():
                continue
            parsed = parse_pre_name(f.name)
            if not parsed:
                continue
            st = f.stat()
            entries.append({"path": f, "name": f.name, "dir": str(p),
                            "mtime": st.st_mtime, **parsed})
    return entries


def post_comment(card_id: str, text: str, api: str) -> bool:
    body = json.dumps({"id": card_id, "from": "chaba", "text": text}).encode()
    try:
        req = urllib.request.Request(
            api.rstrip("/") + "/comment", data=body,
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception as exc:
        log(f"board-api /comment {card_id} failed: {exc}")
        return False


def notify_deletions(pruned: list[dict], api: str) -> None:
    """One /comment per matched rollout card listing what was removed."""
    by_card: dict[str, list[str]] = {}
    for e in pruned:
        for c in e.get("cards") or []:
            by_card.setdefault(str(c.get("id")), []).append(e["name"])
    for cid, files in sorted(by_card.items()):
        listing = "\n".join(f"  - {n}" for n in files)
        text = ("pre-upgrade-backup-prune removed expired pre-upgrade "
                f"snapshot(s) per ssot.mddb-retention.yml "
                f"backup_files.pre_upgrade (card-closed + soak + "
                f"not-newest-per-bank gates all passed):\n{listing}")
        for base in dict.fromkeys([api, LOOPBACK_API, TAILNET_API]):
            if post_comment(cid, text, base):
                break


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="delete eligible files (default is dry-run)")
    ap.add_argument("--dir", action="append", default=None,
                    help="backup dir to scan (repeatable; overrides "
                         "policy dirs_by_host/default_dirs)")
    ap.add_argument("--host", default=None,
                    help="host key for dirs_by_host lookup "
                         "(default: socket hostname)")
    ap.add_argument("--cards-dir", default=None,
                    help="kanban cards dir override (tests)")
    ap.add_argument("--soak-days", type=float, default=None,
                    help="override declared soak_days")
    ap.add_argument("--notify", action="store_true",
                    help="post /comment on matched rollout cards after deletes")
    ap.add_argument("--api", default=None,
                    help="board-api base override (default BOARD_API env, "
                         "then loopback, then tailnet)")
    args = ap.parse_args()

    pol = load_policy()
    if args.soak_days is not None:
        pol["soak_days"] = args.soak_days

    if args.dir:
        dirs = args.dir
    else:
        env_dirs = os.environ.get("MDDB_BACKUP_PRUNE_DIRS")
        if env_dirs:
            dirs = env_dirs.split(":")
        else:
            host = args.host or socket.gethostname()
            dirs = pol["dirs_by_host"].get(host, pol["default_dirs"])
    dirs = [os.path.expanduser(d) for d in dirs]

    aliases = pol["instance_aliases"]
    entries = scan_dirs(dirs)
    for e in entries:
        e["bank_key"] = bank_key(e["bank"], aliases)
    if not entries:
        log("no *-pre-* backup files found — nothing to do")
        return 0

    log(f"scanning {len(dirs)} dir(s): {', '.join(dirs)} — "
        f"{len(entries)} pre-upgrade file(s), soak={pol['soak_days']}d")
    now = time.time()
    decide(entries, pol, now,
           Path(args.cards_dir) if args.cards_dir else None)

    pruned, kept = [], []
    for e in entries:
        if e["action"] == "prune":
            pruned.append(e)
        else:
            kept.append(e)
        size = ""
        try:
            size = f" ({e['path'].stat().st_size / 2**30:.2f}G)"
        except OSError:
            pass
        verb = "PRUNE" if e["action"] == "prune" else "keep "
        log(f"{verb} {e['path']}{size} — {e['reason']} "
            f"[bank={e['bank_key']} v={e['version']} cards={e['card_source']}]")

    if not pruned:
        log("nothing eligible for prune")
        return 0
    if not args.apply:
        log(f"dry-run: {len(pruned)} file(s) would be deleted "
            f"({sum(e['path'].stat().st_size for e in pruned) / 2**30:.2f}G) — "
            "rerun with --apply to delete")
        return 0

    freed = 0
    for e in pruned:
        try:
            sz = e["path"].stat().st_size
            e["path"].unlink()
            freed += sz
            log(f"deleted {e['path']} ({sz / 2**30:.2f}G)")
        except OSError as exc:
            log(f"ERROR deleting {e['path']}: {exc}")
    log(f"pruned {len(pruned)} file(s), freed {freed / 2**30:.2f}G")
    if args.notify:
        api = args.api or os.environ.get("BOARD_API") or LOOPBACK_API
        notify_deletions(pruned, api)
    return 0


if __name__ == "__main__":
    sys.exit(main())
