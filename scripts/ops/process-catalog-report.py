#!/usr/bin/env python3
"""process-catalog-report.py — controller-side consolidation for the
fleet process census (card process-catalog-fleet-process-census-via-c05e70).

Reads per-host collector output from <dir>/raw/<host>.json (written by
ansible/playbooks/process-catalog.yml) plus the expected host list in
<dir>/raw/_hosts.txt, then:

  1. classifies listeners against the declared-port set extracted from
     the repo SSOT (docs/ssot/**, ansible/**, stacks/**, compose files,
     scripts/**) — ports found in repo text are 'declared'; everything
     else gets an UNDECLARED-LISTENER anomaly on the host doc. Listener
     classification lives HERE (not in the collector) because the
     declared set is repo knowledge, not host knowledge.
  2. computes per-host stats (procs, unique units, total RSS, listeners,
     anomaly counts by class) and deltas vs the previous latest.json —
     NEW/RESOLVED anomalies, listener port-set drift, unit-count drift.
  3. writes <dir>/latest.json, <dir>/<host>-<date>.json,
     <dir>/digest-<date>.md and appends one line to
     <dir>/stats.jsonl (the statistics deliverable).
  4. with --board, upserts the ada-cms-pages report `process-catalog`
     via board-api /report.

stdlib only. Run on the ansible controller after the playbook gathers
raw host docs (the playbook invokes this once via delegate_to:localhost).

Usage:
  process-catalog-report.py [--dir reports/process-catalog]
                            [--repo .] [--board]
                            [--board-api https://idc03.taila0626a.ts.net:10000]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Ports assumed to be infrastructure even when no SSOT text declares them
# (ssh, dns, ntp, mdns, cups). Everything else must appear in repo text.
SYSTEM_BASELINE_PORTS = {22, 53, 123, 5353, 631}

SCAN_DIRS = ["docs/ssot", "ansible", "stacks", "edge", "frigate", "infra",
             "scripts", "systemd", "mcp", "mcp-servers", "apps", "web"]
SCAN_FILES = ["docker-compose.yml", "docker-compose-diagram.md"]
SCAN_GLOBS = ["**/Caddyfile*", "**/docker-compose*.yml", "**/docker-compose*.yaml"]
SKIP_DIRS = {".git", "node_modules", "reports", "backups", "data",
             "__pycache__", ".venv", "venv"}

PORT_PATTERNS = [
    # host:port in URLs / endpoints — :11023, 100.1.2.3:8080, [::1]:3000
    re.compile(r"[\w.\]\-\)]:(\d{2,5})(?=[/\s'\")\]},;]|$)"),
    # port: N / ports: [N, M] / server_port: N
    re.compile(r"(?i)\bports?\b\s*[:=]\s*['\"]?(\d{2,5})\b"),
    re.compile(r"(?i)\bport\b\s*[:=]\s*['\"]?(\d{2,5})\b"),
    # -p 8080 / --port 8080 / --port=8080 / -p=8080
    re.compile(r"(?i)(?:^|\s)-{1,2}p(?:ort)?[= ]\s*['\"]?(\d{2,5})\b"),
    # ENV-style PORT=8080 / MDDB_PORT: "11023"
    re.compile(r"(?i)\b[A-Z][A-Z0-9_]*PORT[A-Z0-9_]*\b\s*[:=]\s*['\"]?(\d{2,5})\b"),
    # ss -tlnp style 'sport = :3000'
    re.compile(r"sport\s*=\s*:(\d{2,5})\b"),
]


def iter_repo_text(repo: Path):
    """Yield text from SSOT/config/code files that may declare ports."""
    seen = set()
    for d in SCAN_DIRS:
        root = repo / d
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() not in (
                        ".yml", ".yaml", ".py", ".sh", ".json", ".toml",
                        ".conf", ".service", ".timer", ".env", ".txt",
                        ".md", ".j2", ".cfg", ".ini") \
                        and not fn.startswith("Caddyfile"):
                    continue
                yield from _read(p, seen)
    for name in SCAN_FILES:
        p = repo / name
        if p.is_file():
            yield from _read(p, seen)
    for pat in SCAN_GLOBS:
        for p in repo.glob(pat):
            if p.is_file():
                yield from _read(p, seen)


def _read(p: Path, seen: set):
    try:
        rp = p.resolve()
        if rp in seen:
            return
        seen.add(rp)
        text = rp.read_text(errors="replace")
    except OSError:
        return
    yield text


def declared_ports(repo: Path) -> set[int]:
    ports = set(SYSTEM_BASELINE_PORTS)
    for text in iter_repo_text(repo):
        for rx in PORT_PATTERNS:
            for m in rx.finditer(text):
                try:
                    n = int(m.group(1))
                except (ValueError, IndexError):
                    continue
                if 1 <= n <= 65535:
                    ports.add(n)
    return ports


# --- anomaly keys / deltas ----------------------------------------------------

def anomaly_key(a: dict) -> str:
    cls = a.get("class", "?")
    if cls == "UNDECLARED-LISTENER":
        return f"{cls}:{a.get('proto')}:{a.get('port')}"
    return f"{cls}:{a.get('pid')}:{a.get('comm')}"


def anomaly_set(doc: dict) -> set[str]:
    return {anomaly_key(a) for a in doc.get("anomalies", [])}


def listener_ports(doc: dict) -> set[tuple]:
    return {(l["proto"], l["port"]) for l in doc.get("listeners", [])}


def host_stats(doc: dict) -> dict:
    procs = doc.get("procs", [])
    units = {p.get("unit") for p in procs if p.get("unit")}
    rss = sum(p.get("rss_mb") or 0 for p in procs)
    counts: dict[str, int] = {}
    for a in doc.get("anomalies", []):
        counts[a.get("class", "?")] = counts.get(a.get("class", "?"), 0) + 1
    return {
        "procs": doc.get("proc_count", len(procs)),
        "unique_units": len(units),
        "total_rss_mb": round(rss, 1),
        "listeners": len(doc.get("listeners", [])),
        "anomalies": counts,
        "anomaly_total": len(doc.get("anomalies", [])),
    }


# --- digest --------------------------------------------------------------------

CLASS_ORDER = ["ORPHAN", "NO-UNIT", "UNDECLARED-LISTENER", "LONG-RUNNING",
               "RESOURCE-OUTLIER"]


def render_digest(run_date: str, generated_at: str, declared_n: int,
                   hosts: dict, host_order: list[str],
                   prev: dict | None) -> str:
    lines = [
        f"# Process catalog — fleet digest {run_date}",
        "",
        f"Generated {generated_at} by `ansible/playbooks/process-catalog.yml` "
        f"via `scripts/ops/process-catalog.py` + "
        f"`scripts/ops/process-catalog-report.py`.",
        "",
        f"Declared-port set: {declared_n} ports extracted from repo SSOT "
        f"(docs/ssot, ansible, stacks, scripts). Listeners outside it are "
        f"flagged UNDECLARED-LISTENER — the digest ranks, it does not "
        f"verdict. cmdlines are hashed/redacted; raw args never leave "
        f"the host.",
        "",
        "| host | procs | units | RSS GiB | listeners | anomalies |",
        "|------|-------|-------|----------|-----------|------------|",
    ]
    prev_hosts = (prev or {}).get("hosts", {})
    for h in host_order:
        doc = hosts.get(h, {})
        if doc.get("unreachable") or doc.get("error"):
            lines.append(f"| {h} | — | — | — | — | unreachable/error |")
            continue
        st = host_stats(doc)
        lines.append(
            f"| {h} | {st['procs']} | {st['unique_units']} | "
            f"{st['total_rss_mb'] / 1024:.1f} | {st['listeners']} | "
            f"{st['anomaly_total']} |")
    lines.append("")

    # delta summary
    new_total = resolved_total = 0
    for h in host_order:
        cur = hosts.get(h, {})
        old = prev_hosts.get(h, {})
        if cur.get("unreachable") or old.get("unreachable"):
            continue
        new = anomaly_set(cur) - anomaly_set(old)
        gone = anomaly_set(old) - anomaly_set(cur)
        new_total += len(new)
        resolved_total += len(gone)
    lines += [
        f"**Delta vs previous snapshot:** {new_total} new anomaly "
        f"key(s), {resolved_total} resolved.",
        "",
    ]

    for h in host_order:
        doc = hosts.get(h, {})
        lines.append(f"## {h}")
        if doc.get("unreachable") or doc.get("error"):
            lines.append(f"- **unreachable / error:** "
                         f"{doc.get('error', 'host unreachable')}")
            lines.append("")
            continue
        st = host_stats(doc)
        lines.append(
            f"- {st['procs']} processes, {st['unique_units']} unique units, "
            f"{st['total_rss_mb'] / 1024:.1f} GiB RSS, "
            f"{st['listeners']} listeners, "
            f"{st['anomaly_total']} anomalies "
            f"({doc.get('at', '?')})")
        anoms = doc.get("anomalies", [])
        if not anoms:
            lines.append("- no anomalies")
        else:
            old_keys = anomaly_set(prev_hosts.get(h, {}))
            cur_keys = anomaly_set(doc)
            new_keys = cur_keys - old_keys
            # rank: NEW first, then class order
            def rank(a):
                return (0 if anomaly_key(a) in new_keys else 1,
                        CLASS_ORDER.index(a.get("class"))
                        if a.get("class") in CLASS_ORDER else 99)
            for a in sorted(anoms, key=rank):
                tag = " **NEW**" if anomaly_key(a) in new_keys else ""
                detail = a.get("detail", "")
                extra = ""
                if a.get("class") == "UNDECLARED-LISTENER":
                    extra = (f" {a.get('proto')}:{a.get('port')} "
                             f"on {a.get('bind')}"
                             f"{' (' + a['proc_comm'] + ',pid=' + str(a['pid']) + ')' if a.get('proc_comm') else ''}")
                elif a.get("pid"):
                    extra = (f" pid={a['pid']} {a.get('comm', '')}"
                             f" unit={a.get('unit') or '—'}"
                             f" etime={a.get('etime') or '—'}")
                lines.append(f"- `{a.get('class')}`{tag}{extra}"
                             f" — {detail}")
        # listener ports not previously seen
        old_ports = listener_ports(prev_hosts.get(h, {}))
        new_ports = sorted(listener_ports(doc) - old_ports)
        if new_ports:
            lines.append("- new listener ports vs previous: "
                         + ", ".join(f"{p}/{pnum}" for p, pnum in new_ports))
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
                    default=str(here.parents[2] / "reports" / "process-catalog"))
    ap.add_argument("--repo", default=str(here.parents[2]))
    ap.add_argument("--board", action="store_true")
    ap.add_argument("--board-api",
                    default="https://idc03.taila0626a.ts.net:10000")
    ap.add_argument("--slug", default="process-catalog")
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

    declared = declared_ports(repo)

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
        doc.setdefault("anomalies", [])
        # UNDECLARED-LISTENER classification (controller-side)
        for l in doc.get("listeners", []):
            if l.get("port") in declared or l.get("port") in SYSTEM_BASELINE_PORTS:
                continue
            doc["anomalies"].append({
                "class": "UNDECLARED-LISTENER",
                "proto": l.get("proto"), "port": l.get("port"),
                "bind": l.get("bind"), "proc_comm": l.get("proc_comm"),
                "pid": l.get("pid"),
                "detail": "listening socket port not found in repo "
                          "SSOT-declared services",
            })
        hosts[h] = doc
        # per-host dated artifact
        (outdir / f"{h}-{run_date}.json").write_text(
            json.dumps(doc, indent=1) + "\n")

    consolidated = {
        "generated_at": generated_at,
        "run_date": run_date,
        "declared_ports": len(declared),
        "hosts": hosts,
    }
    outdir.mkdir(parents=True, exist_ok=True)
    latest.write_text(json.dumps(consolidated, indent=1) + "\n")

    digest = render_digest(run_date, generated_at, len(declared),
                           hosts, host_order, prev)
    digest_path = outdir / f"digest-{run_date}.md"
    digest_path.write_text(digest)

    # stats.jsonl — one line per run; the longitudinal deliverable
    stats = {
        "at": generated_at, "run_date": run_date,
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
            "new_anomalies": sorted(anomaly_set(cur) - anomaly_set(old)),
            "resolved_anomalies": sorted(anomaly_set(old) - anomaly_set(cur)),
            "new_ports": sorted(listener_ports(cur) - listener_ports(old)),
            "gone_ports": sorted(listener_ports(old) - listener_ports(cur)),
            "unit_drift": (host_stats(cur)["unique_units"]
                           - host_stats(old)["unique_units"]),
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
            print(f"  {h}: {st['procs']} procs, {st['unique_units']} units, "
                  f"{st['total_rss_mb'] / 1024:.1f} GiB RSS, "
                  f"{st['listeners']} listeners, {st['anomaly_total']} anomalies")

    if args.board:
        status, resp = post_board_report(
            args.board_api, args.slug,
            f"Process catalog — fleet digest {run_date}", digest)
        print(f"board /report -> {status} {resp[:200]}")
        if status not in (200, 201):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
