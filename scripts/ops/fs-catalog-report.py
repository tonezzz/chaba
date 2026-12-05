#!/usr/bin/env python3
"""fs-catalog-report.py — controller-side consolidation for the fleet
filesystem catalog (card fs-catalog-phase-2-system-dirs-var-opt-e-0ca2c0).

Reads per-host collector output from <dir>/raw/<host>.json (written by
ansible/playbooks/fs-catalog.yml) plus the expected host list in
<dir>/raw/_hosts.txt, then:

  1. refines each entry's `tier` against the data paths DECLARED in
     repo SSOT — ssot.storage.yml categories[].paths and
     ssot.cleanup.yml protected_paths (plus gdrive-roots). Repo
     declarations beat name heuristics: a path SSOT calls data is
     never-touch for the phase-2 tidy pass. Classification lives HERE
     (not in the collector) because declarations are repo knowledge,
     not host knowledge — same split as process-catalog's
     UNDECLARED-LISTENER.
  2. computes per-host stats (disk use% per mount, cataloged bytes,
     bytes per tier, residue-candidate list) and deltas vs the
     previous latest.json — per-path growth/shrink, new+gone paths,
     disk-% drift. This is the statistics deliverable: week-over-week
     growth surfaces here (omen hit 83% before anyone noticed).
  3. writes <dir>/latest.json, <dir>/<host>-<date>.json,
     <dir>/digest-<date>.md and appends one line to
     <dir>/stats.jsonl.
  4. with --board, upserts the ada-cms-pages report `fs-catalog`
     via board-api /report.

stdlib only. Run on the ansible controller after the playbook gathers
raw host docs (the playbook invokes this once via delegate_to:localhost).

Usage:
  fs-catalog-report.py [--dir reports/fs-catalog]
                       [--repo .] [--board]
                       [--board-api https://idc03.taila0626a.ts.net:10000]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# SSOT files whose path lists count as data-tier declarations.
DECLARED_FILES = [
    "docs/ssot/infrastructure/ssot.storage.yml",
    "docs/ssot/infrastructure/ssot.cleanup.yml",
    "docs/ssot/infrastructure/ssot.gdrive-roots.yml",
]

PATH_TOKEN = re.compile(r"^\s*-\s*[\"']?([~/][^\s\"'#]+)[\"']?\s*$")
HOME_PREFIX = re.compile(r"^/(?:home/[^/]+|root)/")


def declared_paths(repo: Path) -> dict[str, str]:
    """{declared_path: source_file} from SSOT path lists.

    Accepts absolute paths and ~ paths. ~ expands per-host at match
    time (any /home/<user> or /root prefix)."""
    out: dict[str, str] = {}
    for rel in DECLARED_FILES:
        p = repo / rel
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            m = PATH_TOKEN.match(line)
            if not m:
                continue
            tok = m.group(1).rstrip(",")
            # skip obvious non-paths (urls, globs without a real root)
            if tok.startswith("http") or "*" in tok:
                continue
            out.setdefault(tok, rel)
    return out


def path_matches(decl: str, entry_path: str) -> bool:
    """True when entry_path is the declared path or under it.
    ~ decls match under any home dir (/home/<u> or /root)."""
    if decl.startswith("~/"):
        suffix = decl[2:]
        m = HOME_PREFIX.match(entry_path)
        if not m:
            return False
        rest = entry_path[m.end():]
        return rest == suffix or rest.startswith(suffix + "/")
    return (entry_path == decl
            or entry_path.startswith(decl.rstrip("/") + "/"))


def refine_tiers(doc: dict, decls: dict[str, str]) -> int:
    """Upgrade entries whose path is SSOT-declared to declared-data.
    Returns count of upgrades."""
    upgraded = 0
    groups = [doc.get("depth1", {}), doc.get("depth2", {}),
              doc.get("whales", {})]
    for group in groups:
        for entries in group.values():
            for e in entries:
                p = e.get("path") or ""
                for decl, src in decls.items():
                    if path_matches(decl, p):
                        if e.get("tier") != "declared-data":
                            e["tier"] = "declared-data"
                            e["declared_ref"] = f"{src}:{decl}"
                            upgraded += 1
                        break
    return upgraded


# --- stats / deltas ------------------------------------------------------------

def iter_entries(doc: dict):
    for group in (doc.get("depth1", {}), doc.get("depth2", {}),
                  doc.get("whales", {})):
        for entries in group.values():
            yield from entries


def entry_map(doc: dict) -> dict[str, int | None]:
    return {e["path"]: e.get("size_bytes") for e in iter_entries(doc)
            if e.get("path")}


def host_stats(doc: dict) -> dict:
    # Byte sums use depth-1 entries only — the non-overlapping view
    # (depth2/whales are children already counted inside their parent).
    # Residue candidates scan every level (distinct paths, no overlap).
    by_tier: dict[str, int] = {}
    residue: list[dict] = []
    total = 0
    sized = 0
    for e in doc.get("depth1", {}).values():
        for e2 in e:
            sz = e2.get("size_bytes")
            if sz is None:
                continue
            sized += 1
            total += sz
            tier = e2.get("tier", "unknown")
            by_tier[tier] = by_tier.get(tier, 0) + sz
    seen = set()
    for e in iter_entries(doc):
        p = e.get("path")
        if p in seen:
            continue
        seen.add(p)
        sz = e.get("size_bytes")
        if e.get("tier") == "residue-candidate" and sz is not None and sz > 0:
            residue.append({"path": p, "size_bytes": sz})
    residue.sort(key=lambda r: -(r["size_bytes"] or 0))
    fs = doc.get("filesystems", [])
    root_fs = next((f for f in fs if f.get("mount") == "/"), None)
    hot = [f for f in fs if (f.get("use_pct") or 0) >= 80
           and f.get("mount") != "/"]
    return {
        "cataloged_bytes": total if sized else None,
        "entries_sized": sized,
        "by_tier_bytes": by_tier,
        "residue_candidates": residue[:10],
        "residue_total_bytes": sum(r["size_bytes"] for r in residue),
        "disk_root_pct": root_fs.get("use_pct") if root_fs else None,
        "disk_root_avail_bytes": (root_fs.get("avail_bytes")
                                  if root_fs else None),
        "disks_ge_80pct": [{"mount": f["mount"], "use_pct": f["use_pct"]}
                           for f in hot],
        "elapsed_s": doc.get("elapsed_s"),
    }


def path_deltas(cur: dict, old: dict) -> dict:
    cm, om = entry_map(cur), entry_map(old)
    new = sorted(set(cm) - set(om))
    gone = sorted(set(om) - set(cm))
    growers = []
    for p in set(cm) & set(om):
        a, b = om[p], cm[p]
        if a is None or b is None:
            continue
        d = b - a
        if d:
            growers.append({"path": p, "delta_bytes": d,
                            "was": a, "now": b})
    growers.sort(key=lambda g: -abs(g["delta_bytes"]))
    shrinkers = sorted((g for g in growers if g["delta_bytes"] < 0),
                       key=lambda g: g["delta_bytes"])
    return {
        "new_paths": new[:50], "gone_paths": gone[:50],
        "top_growers": growers[:10],
        "top_shrinkers": shrinkers[:5],
    }


# --- digest --------------------------------------------------------------------

def gib(n) -> str:
    if n is None:
        return "—"
    return f"{n / (1024 ** 3):.1f}"


def render_digest(run_date: str, generated_at: str, n_declared: int,
                   hosts: dict, host_order: list[str],
                   prev: dict | None) -> str:
    lines = [
        f"# FS catalog — fleet digest {run_date}",
        "",
        f"Generated {generated_at} by `ansible/playbooks/fs-catalog.yml` "
        f"via `scripts/ops/fs-catalog.py` + "
        f"`scripts/ops/fs-catalog-report.py`.",
        "",
        f"Declared data paths: {n_declared} extracted from repo SSOT "
        f"(ssot.storage.yml, ssot.cleanup.yml, ssot.gdrive-roots.yml). "
        f"Entries matching them are tagged `declared-data` — never-touch "
        f"for the phase-2 tidy pass. Tiers: declared-data | cache | "
        f"app-data | residue-candidate | unknown.",
        "",
        "| host | / use% | cataloged GiB | residue GiB | residue items |",
        "|------|---------|---------------|-------------|--------------|",
    ]
    prev_hosts = (prev or {}).get("hosts", {})
    for h in host_order:
        doc = hosts.get(h, {})
        if doc.get("unreachable") or doc.get("error"):
            lines.append(f"| {h} | — | — | — | unreachable/error |")
            continue
        st = host_stats(doc)
        lines.append(
            f"| {h} | {st['disk_root_pct'] if st['disk_root_pct'] is not None else '—'}"
            f" | {gib(st['cataloged_bytes'])}"
            f" | {gib(st['residue_total_bytes'])}"
            f" | {len(st['residue_candidates'])} |")
    lines.append("")

    for h in host_order:
        doc = hosts.get(h, {})
        lines.append(f"## {h}")
        if doc.get("unreachable") or doc.get("error"):
            lines.append(f"- **unreachable / error:** "
                         f"{doc.get('error', 'host unreachable')}")
            lines.append("")
            continue
        st = host_stats(doc)
        pct = st['disk_root_pct'] if st['disk_root_pct'] is not None else '—'
        lines.append(
            f"- / at {pct}% "
            f"({gib(st['disk_root_avail_bytes'])} GiB free), "
            f"cataloged {gib(st['cataloged_bytes'])} GiB across "
            f"{st['entries_sized']} sized entries "
            f"({doc.get('elapsed_s', '?')}s)")
        if st["disks_ge_80pct"]:
            lines.append("- **disks ≥80%:** " + ", ".join(
                f"{d['mount']} {d['use_pct']}%"
                for d in st["disks_ge_80pct"]))
        bt = st["by_tier_bytes"]
        if bt:
            lines.append("- bytes by tier: " + ", ".join(
                f"{k}={gib(v)}" for k, v in
                sorted(bt.items(), key=lambda kv: -kv[1])))
        rc = st["residue_candidates"][:5]
        if rc:
            lines.append("- top residue candidates:")
            for r in rc:
                lines.append(f"  - `{r['path']}` — {gib(r['size_bytes'])} GiB")
        # /var depth-2 highlight
        d2 = doc.get("depth2", {})
        var_bits = []
        for parent in ("/var/lib", "/var/log", "/var/cache", "/var/tmp"):
            items = d2.get(parent) or []
            if items:
                top = items[0]
                var_bits.append(
                    f"{parent}: {len(items)} entries, top "
                    f"`{top['name']}` {gib(top.get('size_bytes'))} GiB "
                    f"({top.get('tier', '?')})")
        if var_bits:
            lines.append("- /var depth-2: " + "; ".join(var_bits))
        # age profiles
        for p, prof in (doc.get("age_profiles") or {}).items():
            if prof.get("files"):
                old = next((b for b in prof["buckets"]
                            if b["label"] == ">90d"), {})
                lines.append(
                    f"- age profile `{p}`: {prof['files']} files, "
                    f">90d bucket {old.get('files', 0)} files / "
                    f"{gib(old.get('bytes'))} GiB")
        # whales highlight (top 3 largest)
        wh = []
        for wpath, items in (doc.get("whales") or {}).items():
            if items:
                wh.append((sum(i.get("size_bytes") or 0 for i in items),
                           wpath, items[0]["name"]))
        wh.sort(reverse=True)
        for _tot, wpath, topname in wh[:3]:
            lines.append(f"- whale `{wpath}` top child `{topname}`")
        # deltas vs previous
        old = prev_hosts.get(h, {})
        if old and not old.get("unreachable") and not old.get("error"):
            d = path_deltas(doc, old)
            if d["top_growers"]:
                lines.append("- growth vs previous:")
                for g in d["top_growers"][:5]:
                    lines.append(
                        f"  - `{g['path']}` {g['delta_bytes'] / (1024**3):+.1f} GiB")
            if d["new_paths"]:
                lines.append(f"- {len(d['new_paths'])} new path(s) vs previous")
        lines.append("")
    return "\n".join(lines) + "\n"


# --- board report ---------------------------------------------------------------

def post_board_report(api: str, slug: str, title: str, content_md: str):
    body = json.dumps({"mode": "create", "slug": slug, "title": title,
                       "content_md": content_md}).encode()
    req = urllib.request.Request(
        api.rstrip("/") + "/report", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode()[:500]


# --- main ------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    here = Path(__file__).resolve()
    ap.add_argument("--dir",
                    default=str(here.parents[2] / "reports" / "fs-catalog"))
    ap.add_argument("--repo", default=str(here.parents[2]))
    ap.add_argument("--board", action="store_true")
    ap.add_argument("--board-api",
                    default="https://idc03.taila0626a.ts.net:10000")
    ap.add_argument("--slug", default="fs-catalog")
    args = ap.parse_args()

    outdir = Path(args.dir)
    rawdir = outdir / "raw"
    repo = Path(args.repo)

    hosts_file = rawdir / "_hosts.txt"
    if hosts_file.is_file():
        host_order = [l.strip() for l in
                      hosts_file.read_text().splitlines() if l.strip()]
    else:
        host_order = sorted(p.stem for p in rawdir.glob("*.json"))

    prev = None
    latest = outdir / "latest.json"
    if latest.is_file():
        try:
            prev = json.loads(latest.read_text())
        except json.JSONDecodeError:
            prev = None

    decls = declared_paths(repo)

    hosts: dict[str, dict] = {}
    run_date = datetime.now().strftime("%Y-%m-%d")
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for h in host_order:
        raw = rawdir / f"{h}.json"
        if not raw.is_file():
            hosts[h] = {"host": h, "unreachable": True}
            continue
        try:
            doc = json.loads(raw.read_text())
        except json.JSONDecodeError as e:
            hosts[h] = {"host": h, "error": f"bad json: {e}"}
            continue
        if doc.get("error"):
            hosts[h] = doc
            continue
        n_up = refine_tiers(doc, decls)
        doc["declared_upgrades"] = n_up
        hosts[h] = doc
        (outdir / f"{h}-{run_date}.json").write_text(
            json.dumps(doc, indent=1) + "\n")

    consolidated = {
        "generated_at": generated_at,
        "run_date": run_date,
        "declared_paths": len(decls),
        "hosts": hosts,
    }
    outdir.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps(consolidated, indent=1) + "\n")

    digest = render_digest(run_date, generated_at, len(decls),
                           hosts, host_order, prev)
    digest_path = outdir / f"digest-{run_date}.md"
    digest_path.write_text(digest)

    # stats.jsonl — one line per run; the longitudinal deliverable
    stats = {
        "at": generated_at, "run_date": run_date,
        "declared_paths": len(decls),
        "hosts": {h: ({"unreachable": True}
                      if hosts[h].get("unreachable") or hosts[h].get("error")
                      else host_stats(hosts[h])) for h in host_order},
    }
    prev_hosts = (prev or {}).get("hosts", {})
    deltas = {}
    for h in host_order:
        cur, old = hosts.get(h, {}), prev_hosts.get(h, {})
        if cur.get("unreachable") or old.get("unreachable"):
            continue
        deltas[h] = {
            "disk_root_pct_delta": (
                (host_stats(cur)["disk_root_pct"] or 0)
                - (host_stats(old)["disk_root_pct"] or 0)),
            **{k: v for k, v in path_deltas(cur, old).items()
               if k in ("top_growers", "top_shrinkers")},
        }
    stats["delta"] = deltas
    with (outdir / "stats.jsonl").open("a") as f:
        f.write(json.dumps(stats) + "\n")

    print(f"wrote {latest} + {len(host_order)} host files + "
          f"{digest_path} + stats.jsonl line")
    for h in host_order:
        doc = hosts[h]
        if doc.get("unreachable") or doc.get("error"):
            print(f"  {h}: unreachable/error")
        else:
            st = host_stats(doc)
            print(f"  {h}: / {st['disk_root_pct']}%, "
                  f"{gib(st['cataloged_bytes'])} GiB cataloged, "
                  f"{len(st['residue_candidates'])} residue candidates")

    if args.board:
        status, resp = post_board_report(
            args.board_api, args.slug,
            f"FS catalog — fleet digest {run_date}", digest)
        print(f"board /report -> {status} {resp[:200]}")
        if status not in (200, 201):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
