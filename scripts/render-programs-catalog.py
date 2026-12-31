#!/usr/bin/env python3
"""render-programs-catalog.py — emit docs/ssot/generated/programs.yml from
ssot.programs.yml + kanban cards (P1 of epic program-catalog / KNB-3827).

Single canonical program registry is docs/ssot/ssot.programs.yml; cards stay
the work items with `program:` as the membership link. This script produces
a deterministic, read-only rollup view of program activity, card counts,
open requests, repos, and health flags.

Regenerate after registry or card changes:
    python3 scripts/render-programs-catalog.py [--out docs/ssot/generated]
Freshness check (CI / drift gate):
    python3 scripts/render-programs-catalog.py --check
"""
from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import difflib
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("needs PyYAML")

REPO = Path(__file__).resolve().parents[1]
REGISTRY = REPO / "docs/ssot/ssot.programs.yml"
CARDS_DIR = REPO / "docs/ssot/kanban/cards"
CARDS_ARCHIVE = CARDS_DIR / "archive"
DEFAULT_OUT = REPO / "docs/ssot/generated"

COLUMNS = ("backlog", "doing", "review", "done", "lab")
CLOSED_REQUEST_STATUSES = frozenset({"answered", "closed"})
STALE_DAYS = 30
REQUEST_AGING_DAYS = 7

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _yaml_load(text: str):
    return yaml.load(text, Loader=_YAML_LOADER)


def _parse_ts(val) -> dt.datetime | None:
    if not val:
        return None
    if isinstance(val, dt.datetime):
        return val.replace(tzinfo=None)
    if isinstance(val, dt.date):
        return dt.datetime(val.year, val.month, val.day)
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=None)
    except ValueError:
        return None


def _card_activity_ts(card: dict) -> dt.datetime | None:
    candidates = []
    ts = _parse_ts(card.get("updated"))
    if ts is not None:
        candidates.append(ts)
    for c in card.get("comms") or []:
        if isinstance(c, dict):
            cts = _parse_ts(c.get("at"))
            if cts is not None:
                candidates.append(cts)
    return max(candidates) if candidates else None


def _card_open_requests(card: dict, now: dt.datetime) -> tuple[int, bool]:
    """Return (open_count, has_aging_request) for card.requests[]."""
    open_count = 0
    has_aging = False
    for r in card.get("requests") or []:
        if isinstance(r, dict):
            st = str(r.get("status") or "open").strip().lower()
            if st in CLOSED_REQUEST_STATUSES:
                continue
            open_count += 1
            rts = _parse_ts(r.get("at"))
            if rts is not None and (now - rts) > dt.timedelta(days=REQUEST_AGING_DAYS):
                has_aging = True
        elif isinstance(r, str) and r.strip():
            open_count += 1
    return open_count, has_aging


def _card_repo(card: dict) -> str | None:
    action = card.get("action")
    if not isinstance(action, dict):
        return None
    repo = str(action.get("repo") or "").strip()
    if repo:
        return repo
    script = action.get("script")
    if isinstance(script, dict):
        srepo = str(script.get("repo") or "").strip()
        if srepo:
            return srepo
    target_host = str(action.get("target_host") or "").strip()
    if target_host:
        return target_host
    return None


def _load_cards(cards_dir: Path, cards_archive: Path,
                include_archive: bool) -> tuple[dict[str, dict], list[dict]]:
    """Load cards deterministically by path; live cards take precedence over archive."""
    by_id: dict[str, dict] = {}
    ordered: list[dict] = []

    def _ingest(directory: Path, archived: bool) -> None:
        if not directory.is_dir():
            return
        for p in sorted(directory.glob("*.yml")):
            try:
                data = _yaml_load(p.read_text())
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            if data.get("kind") == "card-history-archive":
                continue
            cid = str(data.get("id") or "").strip()
            if not cid or cid in by_id:
                continue
            data["_archived"] = archived
            by_id[cid] = data
            ordered.append(data)

    _ingest(cards_dir, archived=False)
    if include_archive:
        _ingest(cards_archive, archived=True)
    return by_id, ordered


def _resolve_epic(epic_id: str | None, cards_by_id: dict[str, dict],
                  cards_archive: Path) -> dict | None:
    if not epic_id:
        return None
    eid = str(epic_id).strip()
    if not eid:
        return None
    card = cards_by_id.get(eid)
    archived = bool(card.get("_archived")) if card is not None else False
    if card is None and cards_archive.is_dir():
        cand = cards_archive / f"{eid}.yml"
        if cand.is_file():
            try:
                loaded = _yaml_load(cand.read_text())
                if isinstance(loaded, dict):
                    card = loaded
                    archived = True
            except Exception:
                card = None
    if card is None:
        return {"id": eid, "column": None, "status": "missing"}
    col = str(card.get("column") or "").strip().lower() or None
    status = "archived" if archived else (col or "unknown")
    return {"id": eid, "column": col, "status": status}


def _empty_col_counts() -> dict[str, int]:
    return {c: 0 for c in COLUMNS}


def _bump_col(counts: dict[str, int], card: dict) -> None:
    col = str(card.get("column") or "").strip().lower()
    if col in counts:
        counts[col] += 1
    elif col:
        counts[col] = counts.get(col, 0) + 1


def build_catalog(
    registry_path: Path | None = None,
    cards_dir: Path | None = None,
    cards_archive: Path | None = None,
    include_archive: bool = False,
    now: dt.datetime | None = None,
) -> dict:
    registry_path = registry_path or REGISTRY
    cards_dir = cards_dir or CARDS_DIR
    cards_archive = cards_archive or CARDS_ARCHIVE
    ref_now = now or dt.datetime.now()
    if ref_now.tzinfo is not None:
        ref_now = ref_now.replace(tzinfo=None)

    reg_doc = _yaml_load(registry_path.read_text()) or {}
    reg_cfg = reg_doc.get("config") or {}
    reg_programs = reg_doc.get("programs") or {}
    if not isinstance(reg_programs, dict):
        reg_programs = {}

    cards_by_id, cards = _load_cards(cards_dir, cards_archive, include_archive)

    # Track deterministic latest input timestamp for generated_at so
    # re-running the renderer on unchanged inputs produces zero diff.
    input_timestamps: list[dt.datetime] = []
    reg_ts = _parse_ts(reg_cfg.get("last_updated"))
    if reg_ts is not None:
        input_timestamps.append(reg_ts)

    grouped: dict[str, list[dict]] = {slug: [] for slug in reg_programs}
    untagged_cards: list[dict] = []

    for c in cards:
        act = _card_activity_ts(c)
        if act is not None:
            input_timestamps.append(act)
        for r in c.get("requests") or []:
            if isinstance(r, dict):
                rts = _parse_ts(r.get("at"))
                if rts is not None:
                    input_timestamps.append(rts)

        prog = str(c.get("program") or "").strip()
        if not prog:
            untagged_cards.append(c)
        else:
            grouped.setdefault(prog, []).append(c)

    programs_out: dict[str, dict] = {}
    for slug in sorted(grouped):
        reg_entry = reg_programs.get(slug)
        is_registered = isinstance(reg_entry, dict)
        entry = reg_entry if is_registered else {}
        members = grouped[slug]

        col_counts = _empty_col_counts()
        open_requests = 0
        has_aging_req = False
        activities: list[dt.datetime] = []
        repos: set[str] = set()

        for c in members:
            _bump_col(col_counts, c)
            oq, aging = _card_open_requests(c, ref_now)
            open_requests += oq
            if aging:
                has_aging_req = True
            act = _card_activity_ts(c)
            if act is not None:
                activities.append(act)
            rp = _card_repo(c)
            if rp:
                repos.add(rp)

        last_act = max(activities) if activities else None
        status = (
            str(entry.get("status") or "unknown").strip().lower()
            if is_registered
            else "unregistered"
        )
        owner = entry.get("owner") if is_registered else None
        epic_info = _resolve_epic(entry.get("epic"), cards_by_id, cards_archive)

        flags: list[str] = []
        if not is_registered:
            flags.append("unregistered")
        if len(members) == 0:
            flags.append("no_cards")
        if (
            status == "active"
            and epic_info is not None
            and (epic_info.get("column") == "done" or epic_info.get("status") == "archived")
        ):
            flags.append("epic_done_program_active")
        if len(members) > 0 and last_act is not None and (ref_now - last_act) > dt.timedelta(days=STALE_DAYS):
            flags.append("stale")
        if has_aging_req:
            flags.append("request_aging")

        prog_block: dict = {
            "status": status,
            "owner": owner,
            "epic": epic_info,
        }
        if entry.get("epic_exempt"):
            prog_block["epic_exempt"] = True
        prog_block.update({
            "cards": col_counts,
            "open_requests": open_requests,
            "last_activity": last_act.isoformat(timespec="seconds") if last_act else None,
            "repos": sorted(repos),
            "flags": sorted(flags),
        })
        programs_out[slug] = prog_block

    untagged_cols = _empty_col_counts()
    untagged_open_reqs = 0
    untagged_acts: list[dt.datetime] = []
    prefix_counts: Counter[str] = Counter()
    for c in untagged_cards:
        _bump_col(untagged_cols, c)
        oq, _ = _card_open_requests(c, ref_now)
        untagged_open_reqs += oq
        act = _card_activity_ts(c)
        if act is not None:
            untagged_acts.append(act)
        cid = str(c.get("id") or "")
        prefix = cid.split("-")[0] if "-" in cid else cid
        if prefix:
            prefix_counts[prefix] += 1

    top_clusters = [
        {"prefix": k, "count": v}
        for k, v in sorted(prefix_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    ]

    sources = [
        "docs/ssot/ssot.programs.yml",
        "docs/ssot/kanban/cards/*.yml",
    ]
    if include_archive:
        sources.append("docs/ssot/kanban/cards/archive/*.yml")

    generated_at = (
        max(input_timestamps).isoformat(timespec="seconds")
        if input_timestamps
        else ref_now.isoformat(timespec="seconds")
    )

    live_total = len(cards)
    untagged_total = len(untagged_cards)
    return {
        "title": "Program Catalog",
        "generated": True,
        "sources": sources,
        "generated_at": generated_at,
        "totals": {
            "live_cards": live_total,
            "cards_with_program": live_total - untagged_total,
            "untagged": untagged_total,
        },
        "programs": programs_out,
        "uncataloged": {
            "count": untagged_total,
            "cards": untagged_cols,
            "open_requests": untagged_open_reqs,
            "last_activity": (
                max(untagged_acts).isoformat(timespec="seconds")
                if untagged_acts
                else None
            ),
            "top_clusters": top_clusters,
        },
    }


def render_yaml(catalog: dict) -> str:
    """Serialize catalog deterministically with render-jobs-catalog.py header style."""
    body = {k: v for k, v in catalog.items() if k not in ("title", "generated")}
    header = (
        f"title: {catalog['title']}\n"
        "generated: true  # DO NOT EDIT — rendered by "
        "scripts/render-programs-catalog.py from "
        "ssot.programs.yml + docs/ssot/kanban/cards/*.yml\n"
    )
    dumped = yaml.safe_dump(
        body,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=110,
    )
    return header + dumped


def _resolve_out_file(out_arg: str) -> Path:
    p = Path(out_arg)
    return p if p.suffix == ".yml" else p / "programs.yml"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help="output directory (default docs/ssot/generated) or .yml path")
    ap.add_argument("--include-archive", action="store_true",
                    help="include docs/ssot/kanban/cards/archive/*.yml")
    ap.add_argument("--json", action="store_true",
                    help="print catalog as JSON to stdout instead of writing YAML")
    ap.add_argument("--quiet", action="store_true",
                    help="suppress summary output")
    ap.add_argument("--check", action="store_true",
                    help="fail (exit 1) if committed programs.yml differs from a fresh render")
    ap.add_argument("--now", default=None,
                    help="ISO datetime override for deterministic age/flag evaluation")
    args = ap.parse_args()

    now_dt = _parse_ts(args.now) if args.now else None
    if args.now and now_dt is None:
        sys.exit(f"invalid --now datetime: {args.now!r}")

    catalog = build_catalog(
        include_archive=args.include_archive,
        now=now_dt,
    )

    if args.json:
        print(json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    rendered = render_yaml(catalog)
    out_file = _resolve_out_file(args.out)

    if args.check:
        if not out_file.is_file():
            print(f"MISSING: {out_file} — run python3 scripts/render-programs-catalog.py",
                  file=sys.stderr)
            return 1
        committed = out_file.read_text()
        if committed != rendered:
            diff = list(difflib.unified_diff(
                committed.splitlines(keepends=True),
                rendered.splitlines(keepends=True),
                fromfile=str(out_file),
                tofile="fresh-render",
                n=2,
            ))
            print(f"DRIFT: {out_file} differs from fresh render — "
                  "re-run python3 scripts/render-programs-catalog.py",
                  file=sys.stderr)
            sys.stderr.writelines(diff[:40])
            return 1
        if not args.quiet:
            t = catalog["totals"]
            print(f"OK: {out_file} is fresh ({len(catalog['programs'])} programs, "
                  f"{t['live_cards']} live cards)")
        return 0

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(rendered)
    if not args.quiet:
        t = catalog["totals"]
        print(
            f"wrote {out_file}: {len(catalog['programs'])} programs, "
            f"{t['live_cards']} cards "
            f"(tagged={t['cards_with_program']}, untagged={t['untagged']})"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
