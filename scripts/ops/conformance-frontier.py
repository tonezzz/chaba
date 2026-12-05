#!/usr/bin/env python3
"""conformance-frontier — iterative SSOT-vs-code conformance audit engine.

Card conformance-sweep-ssot-vs-code-iterative-1af31c (AUD-1766), Tony-
approved design 2026-12-05. Generalizes the converge-check
detect->digest->apply pattern from ansible drift to code-vs-SSOT
conformance: SEED (inventory) -> SLICE (next unscanned unit) -> ANALYZE
(agent reads unit vs mapped ssot.*.yml) -> VERIFY -> FEED (verdict ->
card comms + frontier state + child units + drift cards).

THE LOOP (one iteration = one bounded unit):
  scan     inventory repo units, each mapped to candidate SSOT rubric
           files; persists reports/conformance/frontier.json
           {unit: {status, verdict, verdict_ref, at, children[]}}
  next N   emit next N pending units as JSON (unit path(s), mapped ssot
           refs, suggested rubric focus)
  record   agent writes a verdict back; verdicts that name NEW units
           (children) append them as pending — self-expanding crawler
  sweep    nightly job step: sync + scan + `next N` + upsert ONE dated
           dispatch card conformance-sweep-YYYYMMDD embedding the units
           and the analyze contract (queue:true, lane free_lane)
  sync     pull remote verdicts: card `conformance-frontier` comms
           (`cv|unit|verdict|ref`) + merged docs/reports/conformance/
           verdicts/*.json — converges verdicts recorded on OTHER hosts
           into this checkout's frontier.json

VERDICT SCHEMA — one JSON object per unit, written to
docs/reports/conformance/verdicts/<slug>.json (committed, survives the
dispatch worktree merge) and summarized in the frontier entry:

  {
    "unit": "scripts/ops/foo.py",          # repo-relative unit path
    "purpose": "one-line what it does",
    "ssot_refs": ["docs/ssot/infrastructure/ssot.jobs.yml"],
    "strengths": ["..."],                  # what conforms / is solid
    "drift_or_risk": ["..."],              # concrete divergences, or []
    "verdict": "conformant|drift|debt|skip",
    "followups": [                         # optional
      {"kind": "card|lesson|unit", "ref": "...", "note": "..."}
    ],
    "children": ["scripts/ops/bar.py"],    # NEW units this verdict
                                           # discovered -> appended
                                           # pending by record/scan
    "evidence": "how verified (compile/lint/test/ssot-validate/read)"
  }

verdict -> frontier status map: conformant->scanned, drift->drift,
debt->debt, skip->skipped. drift/debt verdicts MUST also file a kanban
card via board-api POST /card (drift findings are real work); reusable
knowledge goes to POST /lesson or MDDB chaba-lessons.

CROSS-HOST STATE: frontier.json is gitignored (reports/*) so it is
per-checkout. `record` therefore ALSO posts a compact comm
`cv|<unit>|<verdict>|<ref>` (<=500 chars — comms truncate at 500) to the
standing card `conformance-frontier`, and writes the full verdict JSON
under docs/reports/conformance/verdicts/ (committed via the dispatch
merge). `sync` (run automatically by scan/next/sweep) replays those comms
and any merged verdict files into the local frontier — newest `at` wins
per unit. Children discovered remotely arrive via the verdict file after
merge; `scan` also re-adds any recorded child path as a pending unit.

Env: CONFORMANCE_REPO (repo root, default: this file's repo),
CONFORMANCE_FRONTIER (state file override), BOARD_API (default
https://idc03.taila0626a.ts.net:10000), CONFORMANCE_API=0 disables all
board-api calls (offline mode — record still writes local state +
verdict file).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(os.environ.get(
    "CONFORMANCE_REPO",
    Path(__file__).resolve().parents[2])).resolve()
FRONTIER_PATH = Path(os.environ.get(
    "CONFORMANCE_FRONTIER",
    REPO / "reports" / "conformance" / "frontier.json"))
VERDICT_DIR = REPO / "docs" / "reports" / "conformance" / "verdicts"
API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
API_ON = os.environ.get("CONFORMANCE_API", "1") != "0"
FRONTIER_CARD = os.environ.get("CONFORMANCE_CARD", "conformance-frontier")
SWEEP_CARD_PREFIX = "conformance-sweep-"

STATUSES = ("pending", "scanned", "drift", "debt", "skipped")
VERDICTS = ("conformant", "drift", "debt", "skip")
VERDICT_TO_STATUS = {"conformant": "scanned", "drift": "drift",
                     "debt": "debt", "skip": "skipped"}

# Units inventory roots (repo-relative). Phase 1 = chaba only.
SCAN_ROOTS = (
    "scripts",
    "ansible/playbooks",
    "ansible/roles",
    "docs/ssot/infrastructure",
    "systemd",
    "mcp-servers",
    "tests",
)

# Extensions that count as auditable units. Data/binary/doc files are
# out — conformance applies to code, units, playbooks, schemas, templates.
UNIT_EXT = {
    ".py", ".sh", ".bash", ".mjs", ".js", ".ts", ".tsx", ".jsx",
    ".service", ".timer", ".socket", ".path", ".mount",
    ".yml", ".yaml", ".j2", ".jinja", ".tpl", ".conf", ".cfg",
    ".plist", ".toml", ".ini", ".rules", ".desktop", ".nix",
}
# Keep package.json/tsconfig-style manifests? No — data, not auditable
# surface. .json/.jsonl/.md/.txt/.lock/fixtures excluded by absence above.

# Path fragments that are vendored/generated/data — never units.
EXCLUDE_RE = re.compile(
    r"(^|/)(node_modules|\.venv|venv|__pycache__|dist|build|"
    r"\.git|fixtures|results|analytics|data|backups|archive|"
    r"generated)/|"
    r"\.(min\.(js|css)|map|pyc|png|jpg|jpeg|gif|svg|ico|woff2?|ttf|"
    r"mp[34]|wav|pdf|zip|gz|db|sqlite3?)$",
    re.IGNORECASE)

# Directory-granularity units: these roots audit as ONE unit per
# immediate child dir (roles/modules/servers are multi-file objects).
DIR_UNIT_ROOTS = ("ansible/roles", "mcp-servers")

# SSOT rubric mapping — first matching rule wins. refs are repo-relative
# paths to candidate ssot.*.yml rubric files; focus is the suggested
# rubric angle shown to the analyzing agent.
RUBRIC_RULES = [
    (r"^scripts/ada-jobs/", ["docs/ssot/infrastructure/ssot.ada-participation.yml",
                             "docs/ssot/infrastructure/ssot.jobs.yml"],
     "Ada job definitions vs declared jobs + Ada participation SSOT"),
    (r"^scripts/ada/", ["docs/ssot/infrastructure/ssot.ada-participation.yml",
                        "docs/ssot/infrastructure/ssot.ada.howto.yml"],
     "Ada tooling/scripts vs Ada participation + howto SSOT"),
    (r"^scripts/board/", ["docs/ssot/kanban/ssot.kanban.yml",
                          "docs/ssot/infrastructure/ssot.jobs.yml",
                          "docs/ssot/ssot.ci.yml"],
     "board-api/kanban/dispatch tooling vs kanban schema + jobs + CI SSOT"),
    (r"^scripts/chaba/", ["docs/ssot/infrastructure/ssot.jobs.yml",
                          "docs/ssot/ssot.git-policy.yml"],
     "chaba helper scripts vs jobs registry + git policy"),
    (r"^scripts/ops/", ["docs/ssot/infrastructure/ssot.jobs.yml",
                        "docs/ssot/infrastructure/ssot.audit.yml",
                        "docs/ssot/infrastructure/ssot.operations.yml"],
     "ops scripts vs jobs registry + audit + operations SSOT"),
    (r"^scripts/devin/", ["docs/ssot/infrastructure/ssot.devin-modes.yml",
                          "docs/ssot/infrastructure/ssot.devin-autonomy.yml"],
     "devin tooling vs devin modes/autonomy SSOT"),
    (r"^scripts/", ["docs/ssot/infrastructure/ssot.jobs.yml",
                    "docs/ssot/ssot.system-map.yml"],
     "script vs jobs registry + system map"),
    (r"^ansible/", ["docs/ssot/infrastructure/ssot.ansible-change-procedure.yml",
                    "docs/ssot/infrastructure/ssot.host-roles.yml",
                    "docs/ssot/infrastructure/ssot.host-software.yml"],
     "playbook/role vs ansible change procedure + host roles/software SSOT"),
    (r"^docs/ssot/infrastructure/", ["docs/ssot/infrastructure/ssot.docs-map.yml",
                                     "docs/ssot/ssot.system-map.yml"],
     "SSOT declaration vs docs-map + system-map (self-consistency, refs)"),
    (r"^systemd/", ["docs/ssot/infrastructure/ssot.jobs.yml",
                    "docs/ssot/infrastructure/ssot.systemd-governance.yml"],
     "unit file vs jobs registry (rendered drift) + systemd governance"),
    (r"^mcp-servers/", ["docs/ssot/infrastructure/ssot.mcp.yml",
                        "docs/ssot/infrastructure/ssot.mcp-tools.yml",
                        "docs/ssot/infrastructure/ssot.mcp-wrappers.yml"],
     "MCP server vs mcp/mcp-tools/mcp-wrappers SSOT"),
    (r"^tests/", ["docs/ssot/infrastructure/ssot.test-manifest.yml",
                  "docs/ssot/infrastructure/ssot.quality.yml"],
     "test vs test-manifest + quality SSOT"),
]
DEFAULT_RUBRIC = (["docs/ssot/ssot.system-map.yml",
                   "docs/ssot/infrastructure/ssot.docs-map.yml"],
                  "general repo conventions — AGENTS.md + system-map")

ANALYZE_CONTRACT = """\
SSOT-CONFORMANCE SWEEP — analyze contract (verbatim, do not paraphrase):
You are the conformance auditor for the chaba repo. For EACH unit below:
1. Read the unit's code/files in this worktree.
2. Load the mapped SSOT rubric file(s) listed for it (paths are
   repo-relative under docs/ssot/).
3. VERIFY where applicable: python3 -m py_compile, shellcheck-ish read,
   run the unit's own tests if cheap, ssot-validate for ssot.*.yml.
4. Write the verdict JSON (schema in scripts/ops/conformance-frontier.py
   header) to docs/reports/conformance/verdicts/<slug>.json AND record
   it: python3 scripts/ops/conformance-frontier.py record <unit>
   --verdict <conformant|drift|debt|skip> --ref <verdict-file-path>
   --actor devin [--child <new-unit-path> ...]
5. drift/debt verdicts MUST file a kanban card via
   POST {API}/card (drift findings are real work). Reusable knowledge
   -> POST {API}/lesson or MDDB chaba-lessons.
6. Budget: ~15 min per unit, max the units listed — quality over
   coverage; the frontier guarantees eventual full coverage.
Units:
{UNITS}"""


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds")


# ---------------------------------------------------------------- api ----

def api_post(path: str, body: dict, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def api_get(path: str, timeout: int = 30):
    with urllib.request.urlopen(API + path, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def post_comment(cid: str, text: str, actor: str = "chaba") -> dict:
    return api_post("/comment", {"id": cid, "from": actor,
                                 "text": text[:480]})


# ------------------------------------------------------------- state ----

def load_frontier() -> dict:
    if FRONTIER_PATH.exists():
        try:
            return json.loads(FRONTIER_PATH.read_text())
        except json.JSONDecodeError:
            pass
    return {"version": 1, "units": {}}


def save_frontier(f: dict) -> None:
    FRONTIER_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = FRONTIER_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(f, indent=1, sort_keys=True) + "\n")
    tmp.replace(FRONTIER_PATH)


def unit_slug(unit: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", unit.lower()).strip("-")[:120]


# ------------------------------------------------------------ inventory --

def _excluded(rel: str) -> bool:
    return bool(EXCLUDE_RE.search("/" + rel)) or rel.startswith(".")


def _is_unit_file(rel: str) -> bool:
    p = Path(rel)
    return (p.suffix.lower() in UNIT_EXT and not _excluded(rel)
            and p.name != "conformance-frontier.py")


def _systemd_pair(base: Path, files: set) -> str | None:
    """If <base>.service and <base>.timer both exist, the unit is the
    pair keyed 'systemd/<base>'; else None (file handled individually)."""
    stem = base.with_suffix("")
    if (str(stem) + ".service") in files and (str(stem) + ".timer") in files:
        return str(stem)
    return None


def inventory(repo: Path = REPO) -> dict:
    """Return {unit_key: {paths: [...], kind: str}}.

    unit_key is the display/audit unit: a file path, or a paired/grouped
    key for dir-units and systemd service+timer pairs."""
    units: dict[str, dict] = {}
    for root in SCAN_ROOTS:
        rdir = repo / root
        if not rdir.is_dir():
            continue
        if root in DIR_UNIT_ROOTS:
            for child in sorted(rdir.iterdir()):
                if not child.is_dir() or child.name.startswith("."):
                    continue
                rel = f"{root}/{child.name}"
                units[rel] = {"paths": [rel], "kind": "dir",
                              "focus_root": rel}
            continue
        all_files = {f for f in
                     (str(p.relative_to(repo))
                      for p in rdir.rglob("*") if p.is_file())
                     if not _excluded(f)}
        paired: set[str] = set()
        if root == "systemd":
            for f in sorted(all_files):
                pair = _systemd_pair(Path(f), all_files)
                if pair:
                    units.setdefault(pair, {"paths": [], "kind": "pair"})
                    units[pair]["paths"].append(f)
                    paired.add(f)
        for f in sorted(all_files):
            if f in paired or not _is_unit_file(f):
                continue
            units[f] = {"paths": [f], "kind": "file"}
    return units


def rubric_for(unit: str) -> tuple[list[str], str]:
    for rx, refs, focus in RUBRIC_RULES:
        if re.search(rx, unit):
            return refs, focus
    return DEFAULT_RUBRIC


# --------------------------------------------------------------- sync ----

def _comm_verdicts() -> list[dict]:
    """Parse `cv|unit|verdict|ref` comms off the standing frontier card."""
    out = []
    if not API_ON:
        return out
    try:
        res = api_get(f"/card/{FRONTIER_CARD}")
    except Exception as e:  # noqa: BLE001 — sync is best-effort
        print(f"warn: frontier card fetch failed: {e}", file=sys.stderr)
        return out
    card = res.get("card") or {}
    for c in card.get("comms") or []:
        t = str(c.get("text") or "")
        if not t.startswith("cv|"):
            continue
        parts = t.split("|")
        if len(parts) < 4:
            continue
        out.append({"unit": parts[1], "verdict": parts[2],
                    "ref": parts[3], "at": c.get("at") or now()})
    return out


def _file_verdicts() -> list[dict]:
    out = []
    if not VERDICT_DIR.is_dir():
        return out
    for p in sorted(VERDICT_DIR.glob("*.json")):
        try:
            v = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        if v.get("unit") and v.get("verdict"):
            out.append({"unit": v["unit"], "verdict": v["verdict"],
                        "ref": f"docs/reports/conformance/verdicts/{p.name}",
                        "children": v.get("children") or [],
                        "at": v.get("at") or ""})
    return out


def _ts_key(at) -> str:
    """Normalize board-api comm `at` ('YYYY-MM-DD HH:MM[:SS]') and
    isoformat timestamps to one comparable key."""
    s = str(at or "")
    return s.replace("T", " ")[:19]


def _apply_verdict(f: dict, unit: str, verdict: str, ref: str,
                   at: str, children: list | None = None) -> bool:
    """Idempotent verdict apply — newest `at` wins per unit. Returns True
    when the entry changed."""
    if verdict not in VERDICTS:
        return False
    ent = f["units"].setdefault(unit, {"status": "pending"})
    if ent.get("status") != "pending" and at and ent.get("at") \
            and _ts_key(at) <= _ts_key(ent.get("at")):
        return False
    ent.update({"status": VERDICT_TO_STATUS[verdict],
                "verdict": verdict, "verdict_ref": ref, "at": at})
    for ch in children or []:
        ch = str(ch).strip()
        if ch and ch not in (ent.get("children") or []):
            ent.setdefault("children", []).append(ch)
    return True


def sync(f: dict) -> dict:
    """Merge remote verdicts (card comms + merged verdict files) into the
    local frontier. Best-effort; returns counts."""
    changed = 0
    for v in _comm_verdicts():
        if _apply_verdict(f, v["unit"], v["verdict"], v["ref"], v["at"]):
            changed += 1
    for v in _file_verdicts():
        if _apply_verdict(f, v["unit"], v["verdict"], v["ref"],
                          v.get("at") or "", v.get("children")):
            changed += 1
    # children recorded anywhere become pending units (self-expansion)
    for unit, ent in list(f["units"].items()):
        for ch in ent.get("children") or []:
            if ch not in f["units"]:
                f["units"][ch] = {"status": "pending", "via": unit}
                changed += 1
    return {"changed": changed}


# ----------------------------------------------------------------- cmds --

def cmd_scan(args) -> int:
    f = load_frontier()
    if not args.no_sync:
        sync(f)
    inv = inventory()
    units = f.setdefault("units", {})
    added = 0
    for key, meta in inv.items():
        if key not in units:
            refs, focus = rubric_for(key)
            units[key] = {"status": "pending", "kind": meta["kind"],
                          "paths": meta["paths"], "ssot_refs": refs,
                          "focus": focus}
            added += 1
        else:
            # refresh mapping fields on existing pending entries
            ent = units[key]
            if ent.get("status") == "pending":
                refs, focus = rubric_for(key)
                ent.setdefault("ssot_refs", refs)
                ent.setdefault("focus", focus)
                ent.setdefault("paths", meta["paths"])
    if args.prune:
        gone = [u for u in units
                if units[u].get("status") == "pending" and u not in inv]
        for u in gone:
            del units[u]
    f["scanned_at"] = now()
    f["unit_count"] = len(inv)
    save_frontier(f)
    counts = {}
    for ent in units.values():
        counts[ent.get("status", "pending")] = \
            counts.get(ent.get("status", "pending"), 0) + 1
    print(json.dumps({"units": len(inv), "added": added,
                      "frontier_entries": len(units),
                      "status_counts": counts,
                      "path": str(FRONTIER_PATH)}, indent=1))
    return 0


def _pending(f: dict) -> list[str]:
    return sorted(u for u, e in f["units"].items()
                  if e.get("status") == "pending")


def cmd_next(args) -> int:
    f = load_frontier()
    if not args.no_sync:
        sync(f)
        save_frontier(f)
    pend = _pending(f)
    picked = pend[: args.n]
    out = []
    for u in picked:
        ent = f["units"][u]
        refs, focus = rubric_for(u)
        out.append({"unit": u,
                    "paths": ent.get("paths") or [u],
                    "kind": ent.get("kind", "file"),
                    "ssot_refs": ent.get("ssot_refs") or refs,
                    "focus": ent.get("focus") or focus})
    print(json.dumps({"pending_total": len(pend), "picked": len(out),
                      "units": out}, indent=1))
    return 0


def cmd_record(args) -> int:
    f = load_frontier()
    if not args.no_sync:
        sync(f)
    units = f.setdefault("units", {})
    ent = units.setdefault(args.unit, {"status": "pending"})
    changed = _apply_verdict(f, args.unit, args.verdict, args.ref,
                             now(), args.child or [])
    if not changed and ent.get("verdict"):
        # re-record same verdict: still refresh ref/children
        for ch in args.child or []:
            ent.setdefault("children", [])
            if ch not in ent["children"]:
                ent["children"].append(ch)
                changed = True
    # children become pending units immediately
    for ch in args.child or []:
        units.setdefault(ch, {"status": "pending", "via": args.unit})
    if changed or args.child:
        save_frontier(f)
    # full verdict file (committed artifact — the durable cross-host
    # copy). --verdict-file means the agent already wrote the full JSON —
    # never clobber it; the fallback below only fires for --ref-style
    # records with no file.
    vpath = None
    wrote = False
    if args.verdict_file:
        vpath = Path(args.verdict_file)
    elif args.ref and args.ref.startswith("docs/"):
        cand = REPO / args.ref
        if not cand.exists():
            vpath = cand
    if vpath and not args.verdict_file and vpath.suffix == ".json":
        vpath.parent.mkdir(parents=True, exist_ok=True)
        verdict_obj = {
            "unit": args.unit, "verdict": args.verdict, "ref": args.ref,
            "children": args.child or [], "at": now(),
            "actor": args.actor,
        }
        vpath.write_text(json.dumps(verdict_obj, indent=1,
                                    ensure_ascii=False) + "\n")
        wrote = True
    # remote transport: compact comm on the standing frontier card
    remote = "skipped"
    if API_ON and not args.no_remote:
        cv = f"cv|{args.unit}|{args.verdict}|{args.ref}"
        try:
            post_comment(FRONTIER_CARD, cv, actor=args.actor)
            remote = "posted"
        except Exception as e:  # noqa: BLE001
            remote = f"failed: {e}"
            print(f"warn: frontier comm failed: {e}", file=sys.stderr)
    print(json.dumps({"unit": args.unit, "verdict": args.verdict,
                      "status": ent.get("status"), "changed": changed,
                      "verdict_file": str(vpath) if wrote else None,
                      "remote": remote}, indent=1))
    return 0


def _units_block(units: list[dict]) -> str:
    lines = []
    for u in units:
        refs = ", ".join(u["ssot_refs"]) or "-"
        lines.append(f"- {u['unit']}\n"
                     f"    paths: {', '.join(u['paths'])}\n"
                     f"    ssot_refs: {refs}\n"
                     f"    focus: {u['focus']}")
    return "\n".join(lines)


def cmd_sweep(args) -> int:
    """Nightly job step: sync + scan + next N + upsert dated card."""
    f = load_frontier()
    sync(f)
    inv = inventory()
    units = f.setdefault("units", {})
    added = 0
    for key, meta in inv.items():
        if key not in units:
            refs, focus = rubric_for(key)
            units[key] = {"status": "pending", "kind": meta["kind"],
                          "paths": meta["paths"], "ssot_refs": refs,
                          "focus": focus}
            added += 1
    f["scanned_at"] = now()
    f["unit_count"] = len(inv)
    save_frontier(f)
    picked = [{"unit": u, "paths": units[u].get("paths") or [u],
               "kind": units[u].get("kind", "file"),
               "ssot_refs": units[u].get("ssot_refs") or
               rubric_for(u)[0],
               "focus": units[u].get("focus") or rubric_for(u)[1]}
              for u in _pending(f)[: args.n]]
    if not picked:
        print(json.dumps({"card": None, "reason": "frontier exhausted",
                          "pending_total": 0}))
        return 0
    today = datetime.now().strftime("%Y%m%d")
    cid = f"{SWEEP_CARD_PREFIX}{today}"
    spec = (ANALYZE_CONTRACT
            .replace("{API}", API)
            .replace("{UNITS}", _units_block(picked)))
    body = {
        "id": cid,
        "title": f"conformance-sweep {today}: {len(picked)} units "
                 "vs SSOT (auto-queued)",
        "brief": "Nightly SSOT-vs-code conformance slice — analyze the "
                 "listed units against their mapped ssot.*.yml rubrics, "
                 "record verdicts via conformance-frontier.py, card drift.",
        "spec": spec,
        "action": {"type": "dispatch", "repo": "chaba",
                   "executor": "devin", "lane": "free_lane"},
        "priority": "medium",
        "program": "chaba-ci",
        "tags": ["ssot", "conformance", "audit", "scheduled"],
        "queue": True,
        "on_exists": "queue",
        "column": "backlog",
        "from": "chaba",
        "text": f"auto-queued by conformance-sweep job "
                f"({len(picked)} pending of {len(_pending(f))})",
    }
    if args.dry_run:
        print(json.dumps({"dry_run": True, "card_id": cid,
                          "units": [u["unit"] for u in picked],
                          "spec_chars": len(spec)}, indent=1))
        return 0
    try:
        r = api_post("/card", body, timeout=60)
        result = {"card": cid, "resp": r.get("message", r),
                  "units": [u["unit"] for u in picked]}
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if "already exists" in msg or "already active" in msg:
            # same-day re-run: keep the units visible as a comm
            try:
                post_comment(cid, "sweep re-run — units:\n"
                             + _units_block(picked)[:450],
                             actor="chaba")
                result = {"card": cid, "resp": "exists — commented",
                          "units": [u["unit"] for u in picked]}
            except Exception as e2:  # noqa: BLE001
                result = {"card": cid, "resp": f"create failed: {msg}; "
                          f"comment failed: {e2}"}
        else:
            result = {"card": cid, "resp": f"create failed: {msg}"}
    print(json.dumps(result, indent=1))
    return 0


def cmd_sync(args) -> int:
    f = load_frontier()
    res = sync(f)
    save_frontier(f)
    print(json.dumps(res, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("scan", help="inventory units -> frontier.json")
    p.add_argument("--prune", action="store_true",
                   help="drop pending units that vanished from the tree")
    p.add_argument("--no-sync", action="store_true")
    p.set_defaults(fn=cmd_scan)

    p = sub.add_parser("next", help="emit next N pending units as JSON")
    p.add_argument("n", type=int)
    p.add_argument("--no-sync", action="store_true")
    p.set_defaults(fn=cmd_next)

    p = sub.add_parser("record", help="write a unit verdict back")
    p.add_argument("unit")
    p.add_argument("--verdict", required=True,
                   choices=VERDICTS)
    p.add_argument("--ref", required=True,
                   help="verdict detail ref (repo path or card id)")
    p.add_argument("--child", action="append", default=[],
                   help="new unit path discovered by this verdict "
                        "(repeatable)")
    p.add_argument("--verdict-file",
                   help="path to full verdict JSON to write/merge")
    p.add_argument("--actor", default="chaba",
                   choices=["devin", "ada", "chaba", "tony"])
    p.add_argument("--no-remote", action="store_true",
                   help="skip the frontier-card comm")
    p.add_argument("--no-sync", action="store_true")
    p.set_defaults(fn=cmd_record)

    p = sub.add_parser("sweep", help="nightly: sync+scan+next+upsert card")
    p.add_argument("--n", type=int, default=5)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_sweep)

    p = sub.add_parser("sync", help="pull remote verdicts only")
    p.set_defaults(fn=cmd_sync)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
