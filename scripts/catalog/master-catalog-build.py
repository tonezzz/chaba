#!/usr/bin/env python3
"""master-catalog-build.py — generate the master capability catalog
(OPS-3808, scope B: generated-not-maintained, discovery-only).

Scans the fleet's capability surfaces IN THIS CHECKOUT and emits ONE
machine-readable registry: docs/ssot/generated/master-catalog.yml.
Because that path is inside docs/ssot/, the existing sync-ssot-to-mddb
pipeline carries it into the infrastructure-ssot MDDB collection
automatically — agents get semantic discovery with zero new infra.
scripts/chaba-find.py is the exact-match/ranked CLI over the same file.

Entry shape:
  id, kind, name, summary, location, howto, inputs, risk_class,
  examples, verified (scan date), source_scanner

Scanners (each skip-on-missing, never fatal):
  jobs        — ssot/infrastructure/ssot.jobs.yml + night-jobs
  playbooks   — ansible/playbooks/*.yml header comments
  scripts     — scripts/**/*.py first docstring line
  skills      — .agents/skills + .devin/skills SKILL.md frontmatter
  doors       — HTTP doors declared in ssot jobs + static registry below
  kb          — docs/kb/*.md first heading + first paragraph
  mddb        — live collection list from the MDDB server

Usage:
    master-catalog-build.py            # write catalog
    master-catalog-build.py --stats    # print kind counts only
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

def _find_root() -> Path:
    for up in Path(__file__).resolve().parents:
        if (up / "docs" / "ssot").is_dir():
            return up
    return Path(__file__).resolve().parents[2]
ROOT = _find_root()
OUT = ROOT / "docs" / "ssot" / "generated" / "master-catalog.yml"
SCHEMA_VERSION = 1

# Static door registry — doors are services, not discoverable from files
# alone. Each entry: id suffix, host, port, base path, summary.
STATIC_DOORS = [
    {"id": "board-api", "host": "idc03", "path": "/apps/board-api",
     "summary": "Unified mutation door: cards, comments, lessons, jobs, "
                "reports, inbox, publish — THE write path for board state",
     "howto": "python3 scripts/board/board-cli.py <cmd> (preferred) or "
              "POST https://tony-dell.taila0626a.ts.net/apps/board-api/<ep>",
     "risk": "write-governed"},
    {"id": "vi-skill-eval-door", "host": "tony-dell", "port": 8791,
     "summary": "Trading skill evaluation HTTP door — POST skill YAML, "
                "get metrics-contract verdict (single-flight)",
     "howto": "POST /eval {skill_yml|skill_id}; GET /health /skills — "
              "tailnet only; systemd vi-skill-eval-door.service",
     "risk": "read-compute"},
]


def _cal_str(oc) -> str:
    if isinstance(oc, list):
        return "; ".join(str(c) for c in oc)
    return str(oc or "")


def scan_jobs() -> list[dict]:
    out = []
    base = ROOT / "docs" / "ssot" / "infrastructure"
    for f in ["ssot.jobs.yml", "ssot.night-jobs.yml",
              "ssot.night-jobs.tony-dell.yml"]:
        p = base / f
        if not p.exists():
            continue
        try:
            data = yaml.safe_load(p.read_text()) or []
        except yaml.YAMLError:
            continue
        if isinstance(data, dict):
            data = data.get("jobs") or []
        for j in data:
            if not isinstance(j, dict) or not j.get("id"):
                continue
            note = (j.get("note") or "").strip().split(".")[0][:200]
            out.append({
                "id": f"job-{j['id']}", "kind": "job",
                "name": j.get("name") or j["id"],
                "summary": note or j.get("name", ""),
                "location": f"{j.get('host', '?')} systemd "
                            f"({_cal_str(j.get('on_calendar')) or 'manual'})",
                "howto": f"declared in docs/ssot/infrastructure/{f} "
                         f"#{j['id']}; trigger via unit or ansible",
                "risk": "declared-automation",
                "source_scanner": "jobs",
            })
    return out


def scan_playbooks() -> list[dict]:
    out = []
    pdir = ROOT / "ansible" / "playbooks"
    if not pdir.exists():
        return out
    for f in sorted(pdir.glob("*.yml")):
        try:
            head = f.read_text()[:3000]
        except OSError:
            continue
        # header comment block: first contiguous # lines after ---
        desc = []
        for line in head.splitlines():
            if line.startswith("#"):
                desc.append(line.lstrip("# ").strip())
            elif line.strip() in ("---", "") and not desc:
                continue
            elif desc:
                break
            elif line.strip().startswith("- name"):
                break
        summary = " ".join(desc)[:220] if desc else "(no header docs)"
        out.append({
            "id": f"playbook-{f.stem}", "kind": "playbook",
            "name": f.stem,
            "summary": summary,
            "location": "tony-dell controller (ansible/)",
            "howto": f"scripts/ansible-run.sh playbooks/{f.name} "
                     "[--limit host] — see header for apply vars",
            "risk": "fleet-mutation-capable",
            "source_scanner": "playbooks",
        })
    return out


def scan_scripts() -> list[dict]:
    out = []
    for f in sorted((ROOT / "scripts").rglob("*.py")):
        if "/__pycache__/" in str(f) or f.name.startswith("test_"):
            continue
        try:
            head = f.read_text()[:2500]
        except (OSError, UnicodeDecodeError):
            continue
        m = re.search(r'"""(.+?)(?:""")', head, re.S) or \
            re.search(r"'''(.+?)'''", head, re.S)
        if not m:
            continue
        doc = " ".join(m.group(1).split())
        first = doc.split(". ")[0][:200]
        rel = f.relative_to(ROOT)
        out.append({
            "id": f"script-{rel.stem.replace('_', '-')}",
            "kind": "script",
            "name": str(rel),
            "summary": first,
            "location": "repo (any synced checkout)",
            "howto": f"python3 {rel} — see docstring for usage",
            "risk": "varies-read-docstring",
            "source_scanner": "scripts",
        })
    return out


def scan_skills() -> list[dict]:
    out = []
    for base in (ROOT / ".agents" / "skills", ROOT / ".devin" / "skills"):
        if not base.exists():
            continue
        for sk in sorted(base.glob("*/SKILL.md")):
            try:
                txt = sk.read_text()[:2500]
            except OSError:
                continue
            name = sk.parent.name
            desc = ""
            m = re.search(r"^description:\s*(.+)$", txt, re.M)
            if m:
                desc = m.group(1).strip()[:200]
            elif txt.strip():
                desc = " ".join(txt.split())[:200]
            out.append({
                "id": f"skill-{name}", "kind": "agent-skill",
                "name": name,
                "summary": desc,
                "location": str(sk.parent.relative_to(ROOT)),
                "howto": "invoke via the skill tool / session skill list",
                "risk": "behavioral-instruction",
                "source_scanner": "skills",
            })
    return out


def scan_kb() -> list[dict]:
    out = []
    kbd = ROOT / "docs" / "kb"
    if not kbd.exists():
        return out
    for f in sorted(kbd.glob("*.md")):
        try:
            txt = f.read_text()[:1500]
        except (OSError, UnicodeDecodeError):
            continue
        title = f.stem
        m = re.search(r"^#\s+(.+)$", txt, re.M)
        if m:
            title = m.group(1).strip()
        body = re.sub(r"^#.*$", "", txt, flags=re.M).strip()
        first = " ".join(body.split())[:200]
        out.append({
            "id": f"kb-{f.stem}", "kind": "runbook",
            "name": title,
            "summary": first or title,
            "location": f"docs/kb/{f.name}",
            "howto": "read the runbook; linked from AGENTS.md/skills",
            "risk": "documentation",
            "source_scanner": "kb",
        })
    return out


def scan_doors() -> list[dict]:
    out = []
    for d in STATIC_DOORS:
        loc = d["host"] + (f":{d['port']}" if d.get("port") else "")
        out.append({
            "id": f"door-{d['id']}", "kind": "http-door",
            "name": d["id"],
            "summary": d["summary"],
            "location": loc,
            "howto": d["howto"],
            "risk": d["risk"],
            "source_scanner": "doors",
        })
    return out


def scan_mddb() -> list[dict]:
    out = []
    base = "http://100.102.134.91:11027/v1"
    try:
        req = urllib.request.Request(base + "/collections",
                                     headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.load(r)
        cols = data if isinstance(data, list) else data.get("collections", [])
        for c in cols:
            name = c.get("name") if isinstance(c, dict) else str(c)
            if not name:
                continue
            out.append({
                "id": f"mddb-{name}", "kind": "mddb-collection",
                "name": name,
                "summary": f"MDDB collection ({c.get('count', '?')} docs)"
                           if isinstance(c, dict) else "MDDB collection",
                "location": "mddb server 100.102.134.91:11027",
                "howto": "semantic search via mddb MCP server "
                         "or POST /v1/search",
                "risk": "read-search",
                "source_scanner": "mddb",
            })
    except Exception as e:  # noqa: BLE001
        print(f"  mddb scan skipped: {e}", file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()

    entries = []
    for scanner in (scan_jobs, scan_playbooks, scan_scripts,
                    scan_skills, scan_kb, scan_doors, scan_mddb):
        try:
            got = scanner()
            print(f"  {scanner.__name__}: {len(got)}", flush=True)
            entries.extend(got)
        except Exception as e:  # noqa: BLE001
            print(f"  {scanner.__name__} FAIL: {e}", file=sys.stderr)

    seen, deduped = set(), []
    for e in entries:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        e["verified"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        deduped.append(e)

    kinds: dict[str, int] = {}
    for e in deduped:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    if args.stats:
        print(json.dumps(kinds, indent=1))
        return 0

    catalog = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat()[:16],
        "generator": "scripts/master-catalog-build.py",
        "card": "master-catalog-unified-discovery (OPS-3808)",
        "note": "GENERATED — do not hand-edit. Rebuilt by scanner; "
                "staleness = rerun the generator. Searchable via "
                "scripts/chaba-find.py and (via sync-ssot-to-mddb) "
                "the infrastructure-ssot MDDB collection.",
        "kind_counts": kinds,
        "n_entries": len(deduped),
        "entries": deduped,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(yaml.safe_dump(catalog, sort_keys=False,
                                  allow_unicode=True, width=110))
    print(f"wrote {OUT} — {len(deduped)} entries, "
          f"{len(kinds)} kinds: {kinds}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
