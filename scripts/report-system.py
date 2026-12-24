#!/usr/bin/env python3
"""Render the L3 system overview from the layered reporting registry.

Walks every node declared in docs/ssot/infrastructure/ssot.reports.yml,
resolves observed state (meta.yml -> artifacts -> missing) via
scripts/lib/report.py, and writes:

  reports/SYSTEM-REPORT.md   human digest — the single overview
  reports/system-report.yml  machine summary of node states
  reports/meta.system-report.yml  this node's own meta
  ~/var/chaba/reports/timeline.jsonl  one appended event

Missing and stale nodes are first-class output — the overview's job is to
make absence loud.

Usage:
  python3 scripts/report-system.py            # render
  python3 scripts/report-system.py --print    # render to stdout only
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import yaml  # noqa: E402

from lib.bounded import (  # noqa: E402
    cap_entry, dedupe_consecutive, drop_patterns, enforce_surface,
)
from lib.report import (  # noqa: E402
    REGISTRY_PATH, TIMELINE_PATH, append_timeline, load_registry,
    now_iso, resolve_all, write_meta,
)

OUT_MD = REPO / "reports" / "SYSTEM-REPORT.md"
OUT_YML = REPO / "reports" / "system-report.yml"
CMS_SLUG = "system-report"
MDDB = os.environ.get(
    "MDDB_BASE_URL", "http://100.102.134.91:11027/v1").rstrip("/")
META = REPO / "reports" / "meta.system-report.yml"
FOCUS_META = REPO / "reports" / "meta.focus-inbox.yml"
FOCUS_DIR = REPO / "docs" / "ssot" / "focus-inbox"
TIMELINE_TAIL = 20

_LAYER_ORDER = ["L0-raw", "L1-producer", "L2-domain", "L3-overview"]
_BADGE = {
    "ok": "OK", "delta": "DELTA", "stale": "STALE", "error": "ERROR",
    "unreachable": "UNREACH",
    "missing": "MISSING", "untracked": "untracked", "remote": "remote",
    "planned": "planned", "dormant": "dormant",
}
_WORST = {"ok": 0, "remote": 0, "untracked": 1, "planned": 1,
          "dormant": 1,
          "delta": 2, "stale": 2, "missing": 3, "error": 4,
          "unreachable": 4}


def _fmt_ts(iso: str | None) -> str:
    if not iso:
        return "-"
    try:
        dt = datetime.datetime.fromisoformat(str(iso))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(iso)[:16]


def _fmt_age(iso: str | None) -> str:
    if not iso:
        return "-"
    try:
        dt = datetime.datetime.fromisoformat(str(iso))
        secs = max(0, int((datetime.datetime.now(
            datetime.timezone.utc) - dt).total_seconds()))
    except ValueError:
        return "-"
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h{(secs % 3600) // 60}m"
    return f"{secs // 86400}d{(secs % 86400) // 3600}h"


AUDIT_HOSTS_DIR = REPO / "reports" / "audit-hosts"
DEPLOY_MAP_META = (REPO / "reports" / "deploy-map-audit"
                   / "meta.deploy-map-audit.yml")
HOST_LOADS_YML = REPO / "reports" / "host-loads" / "host-loads.yml"
HOST_LOADS_YML_SERVED = (Path("/home/tony/CascadeProjects/chaba-tony-dell")
                       / "reports" / "host-loads" / "host-loads.yml")
HOST_LOADS_MAX_AGE_H = 4


def _host_loads_path() -> Path:
    """tony-dell-monitor.sh runs the sampler from the served checkout
    (chaba-tony-dell) first — prefer whichever copy is freshest so the
    report never falls back while the sampler is alive."""
    best = HOST_LOADS_YML
    best_ts = None
    for p in (HOST_LOADS_YML, HOST_LOADS_YML_SERVED):
        try:
            ts = p.stat().st_mtime
        except OSError:
            continue
        if best_ts is None or ts > best_ts:
            best, best_ts = p, ts
    return best


def _mb_human(mb) -> str | None:
    if mb is None:
        return None
    return f"{mb / 1024:.1f}Gi" if mb >= 1024 else f"{int(mb)}Mi"


def _host_loads() -> list[dict]:
    """Per-host load view. Prefers the 5-min host-loads sampler output;
    falls back to the 24h audit-hosts snapshots when the sampler is dark."""
    try:
        live = yaml.safe_load(
            _host_loads_path().read_text(encoding="utf-8")) or {}
        gen = live.get("generated_at")
        age_ok = _fmt_age(gen) != "-" and (
            datetime.datetime.now(datetime.timezone.utc)
            - datetime.datetime.fromisoformat(str(gen))
        ).total_seconds() < HOST_LOADS_MAX_AGE_H * 3600
    except Exception:
        live, gen, age_ok = {}, None, False
    if age_ok:
        rows = []
        for h in live.get("hosts") or []:
            load = h.get("load") or {}
            rows.append({
                "host": h.get("host"),
                "unreachable": bool(h.get("unreachable")),
                "load_1m": load.get("1m"), "load_5m": load.get("5m"),
                "load_15m": load.get("15m"),
                "mem_used": _mb_human(h.get("mem_used_mb")),
                "mem_avail": _mb_human(h.get("mem_avail_mb")),
                "disk_pct": h.get("disk_pct"),
                "oom_24h": None,
                "snapshot_ts": h.get("ts"),
                "snapshot_age": _fmt_age(h.get("ts")),
            })
        return sorted(rows, key=lambda r: r["host"] or "")

    latest: dict[str, Path] = {}
    for p in sorted(AUDIT_HOSTS_DIR.glob("*-????????-??????.yml")):
        host = p.stem.rsplit("-", 2)[0]
        latest[host] = p
    rows = []
    for host, path in sorted(latest.items()):
        try:
            d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        load = d.get("load") or {}
        mem = d.get("memory") or {}
        disk = d.get("disk") or {}
        oom = d.get("oom_kills_24h") or {}
        rows.append({
            "host": host,
            "unreachable": bool(d.get("unreachable")),
            "load_1m": load.get("1m"), "load_5m": load.get("5m"),
            "load_15m": load.get("15m"),
            "mem_used": mem.get("used"), "mem_avail": mem.get("available"),
            "disk_pct": disk.get("percent"),
            "oom_24h": (oom.get("user", 0) or 0) + (oom.get("system", 0) or 0),
            "uptime": d.get("uptime"),
            "snapshot_ts": d.get("timestamp"),
            "snapshot_age": _fmt_age(d.get("timestamp")),
        })
    return rows


def _load_timeline_tail(path: Path, n: int) -> list[dict]:
    if not path.is_file():
        return []
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    events = []
    for line in lines[-n:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def render_markdown(doc: dict, states: list[dict], timeline_path: Path,
                    node: dict | None = None) -> tuple[str, dict]:
    """Render the overview through the bounded_surfaces knobs declared on
    the node's own registry entry (ssot.reports.yml): suppress/dedupe/
    finding_max_chars per section body, `empty: marker|hide` for
    contentless sections (reports default to marker — absence must be
    distinguishable from never-ran), and limits + overflow_order over the
    whole surface. Returns (markdown, info) — info feeds meta.extra."""
    node = node or {}
    by_id = {s["id"]: s for s in states}
    counts = {}
    for s in states:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    overall = "OK" if not any(
        s["status"] in ("missing", "stale", "error", "delta", "unreachable") for s in states
    ) else "ATTENTION"

    preamble = "\n".join([
        "# System Report",
        "",
        f"- Generated: {now_iso()} by `scripts/report-system.py`",
        f"- Registry: `{REGISTRY_PATH.relative_to(REPO)}`",
        f"- Overall: **{overall}** — " + ", ".join(
            f"{_BADGE.get(k, k)} {v}" for k, v in sorted(
                counts.items(), key=lambda kv: -_WORST.get(kv[0], 0))),
        "",
        "Layered reporting standard: L0 raw -> L1 producer -> L2 domain -> L3 "
        "overview. Each node's `meta.yml` is observed state; the registry is "
        "declared intent. See `docs/ssot/infrastructure/ssot.reports.yml`.",
    ])

    rendered = set()

    def node_row(s: dict) -> str:
        rendered.add(s["id"])
        bits = [f"| `{s['id']}` | {s['layer']} | {_BADGE.get(s['status'], s['status'])}",
                f"| {_fmt_ts(s['last_run'])} | {_fmt_age(s['last_run'])}",
                f"| {s['summary'] or s['purpose'] or ''} |"]
        return " ".join(bits)

    def table(rows: list[str]) -> list[str]:
        return [
            "| Node | Layer | Status | Last run | Age | Summary |",
            "|------|-------|--------|----------|-----|---------|",
            *rows,
            "",
        ]

    sections = []

    def add(sid: str, title: str, body: list[str],
            intro: list[str] | None = None):
        sections.append({"id": sid, "title": title,
                         "intro": intro or [], "body": body})

    # L3 node first
    l3 = [s for s in states if s["layer"] == "L3-overview"]
    add("overview", "Overview",
        table([node_row(s) for s in l3]) if l3 else [])

    # Host loads — from the latest audit-hosts snapshots
    loads = _host_loads()
    hbody = []
    if loads:
        hbody = [
            "| Host | Load 1/5/15m | Mem used/avail | Disk % | OOM 24h | "
            "Snapshot age |",
            "|------|---------------|----------------|--------|---------|"
            "---------------|",
        ]
        for r in loads:
            if r["unreachable"]:
                hbody.append(f"| `{r['host']}` | - | - | - | - | "
                             f"unreachable ({r['snapshot_age']}) |")
            else:
                hbody.append(
                    f"| `{r['host']}` | {r['load_1m']} / {r['load_5m']} / "
                    f"{r['load_15m']} | {r['mem_used'] or '-'} / "
                    f"{r['mem_avail'] or '-'} | {r['disk_pct']}% | "
                    f"{r['oom_24h'] if r['oom_24h'] is not None else '-'} | "
                    f"{r['snapshot_age']} |")
        hbody.append("")
    add("host-loads", "Host loads", hbody, intro=[
        "From `reports/host-loads/host-loads.yml` (5-min sampler via "
        "tony-dell-monitor) when fresh, else the 24h "
        "`reports/audit-hosts/<host>-*.yml` snapshots. "
        "*Age* = how stale each host's data is.",
        "",
    ])

    # Deploy-map conformance — would a deploy silently skip a service?
    # Read from the deploy-map-audit node's meta (pulled via
    # pull-report-metas when the producer runs on another checkout).
    dbody = []
    try:
        dmeta = yaml.safe_load(DEPLOY_MAP_META.read_text(
            encoding="utf-8")) or {}
    except Exception:
        dmeta = {}
    if dmeta:
        dextra = dmeta.get("extra") or {}
        dbody.append(f"_{dmeta.get('summary') or ''}_")
        dbody.append("")
        for h, hd in sorted((dextra.get("hosts") or {}).items()):
            if hd.get("unreachable"):
                dbody.append(f"- `{h}`: unreachable — {hd['unreachable']}")
                continue
            for u in hd.get("mapped_missing") or []:
                dbody.append(f"- `{h}` MAPPED-MISSING: {u}")
            for u in hd.get("live_unmapped") or []:
                dbody.append(f"- `{h}` LIVE-UNMAPPED: {u}")
        for u in dextra.get("map_unparseable") or []:
            dbody.append(f"- MAP-UNPARSEABLE: {u}")
        if not (dextra.get("hosts") or dextra.get("map_unparseable")):
            dbody.append("All deploy-target hosts clean.")
        dbody += ["",
                  "Producer: `scripts/deploy/deploy-map-audit.py` "
                  "(job deploy-map-audit). Live-vs-SSOT drift is owned "
                  "by audit-hosts — see `reports/audit-hosts/`.",
                  ""]
    add("deploy-map-audit", "Deploy-map conformance", dbody, intro=[
        "Would a deploy silently skip or corrupt a service? Compares "
        "each deploy path's declared unit map (deploy-ada.sh, "
        "deploy-diff.sh, deploy-mn-ha-dev.sh, promote-lane lanes, "
        "ssot.jobs rendered units) against `systemctl --user` reality. "
        "Read-only; per-host cards `deploymap-auto-<host>` on drift.",
        "",
    ])

    # L2 domains with their children
    dbody = []
    for s in states:
        if s["layer"] != "L2-domain":
            continue
        entry = next(n for n in doc.get("nodes", []) if n.get("id") == s["id"])
        dbody += [f"### {s['id']}", "", f"_{s['purpose'] or ''}_", ""]
        rows = [node_row(s)]
        for child_id in entry.get("children") or []:
            if child_id in by_id:
                rows.append(node_row(by_id[child_id]))
        dbody += table(rows)
    add("domains", "Domains", dbody)

    # L1 producers not claimed by any L2
    orphan = [s for s in states
              if s["layer"] == "L1-producer" and s["id"] not in rendered]
    add("producers", "Producers (ungrouped)",
        table([node_row(s) for s in orphan]) if orphan else [])

    # Timeline tail
    events = _load_timeline_tail(timeline_path, TIMELINE_TAIL)
    tbody = []
    if events:
        tbody = [
            "| Time | Node | Status | Summary |",
            "|------|------|--------|---------|",
            *[f"| {_fmt_ts(e.get('ts'))} | `{e.get('node')}` | "
              f"{e.get('status')} | {e.get('summary', '')} |"
              for e in reversed(events)],
            "",
        ]
    add("recent-timeline", "Recent timeline", tbody, intro=[
        f"Last {len(events)} of `{timeline_path}` "
        "(append-only, full history):",
        "",
    ])

    add("raw-data", "Raw data", [
        "- `reports/audit-hosts/` — per-host snapshots",
        "- `reports/audits/` — audit suite outputs",
        "- `~/var/chaba/health/` — monitor snapshots",
        f"- `{timeline_path}` — full event history",
        "",
    ])

    # --- bounded surface: per-section noise knobs, then surface budget ---
    suppress = node.get("suppress") or []
    dedupe = bool(node.get("dedupe"))
    fmax = node.get("finding_max_chars")
    empty_mode = node.get("empty") or "marker"
    suppressed = 0
    blocks = [{"id": "preamble", "text": preamble}]
    for s in sections:
        body = s["body"]
        if suppress:
            body, n = drop_patterns(body, suppress)
            suppressed += n
            if n:
                body += [f"…({n} routine findings suppressed)", ""]
        if dedupe:
            body = dedupe_consecutive(body, mark_plain=True)
        if fmax:
            body = [cap_entry(l, fmax) for l in body]
        if not any(l.strip() for l in body):
            if empty_mode == "hide":
                continue
            block = f"## {s['title']}\n\n_(empty — ran clean)_"
        else:
            block = (f"## {s['title']}\n\n"
                     + "\n".join(s["intro"] + body).rstrip())
        blocks.append({"id": s["id"], "title": s["title"], "text": block})

    text, shed, over_hard = enforce_surface(
        blocks, node.get("limits"), node.get("overflow_order"),
        shed_text=lambda b: (f"## {b.get('title') or b['id']}\n\n"
                             "_(shed — surface over soft budget)_"))
    text += "\n\n_Generated file — do not hand-edit._\n"
    info = {"chars": len(text), "shed": shed,
            "over_hard": over_hard, "suppressed": suppressed}
    return text, info


def write_focus_inbox_meta() -> None:
    """focus-inbox has no single generator — the L3 renderer observes the
    inbox dir itself and writes the node's meta before resolution."""
    try:
        items = [p.name for p in FOCUS_DIR.iterdir()
                 if p.is_file() and p.suffix in (".yml", ".yaml")
                 and not p.name.startswith("TEMPLATE")]
    except OSError:
        return
    n = len(items)
    write_meta(
        FOCUS_META,
        node="focus-inbox",
        layer="L1-producer",
        purpose="Unprocessed attention items — alert ymls written by audits/monitors",
        generated_by="scripts/report-system.py (inbox observation)",
        status="delta" if n else "ok",
        summary=f"{n} open item(s)" if n else "inbox clear",
        children=[],
        extra={"open_items": sorted(items)},
    )


def _mddb_post(path: str, payload: dict, timeout: int = 30) -> object:
    req = urllib.request.Request(
        f"{MDDB}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def publish_cms_page(md: str, summary: str) -> bool:
    """Upsert the rendered report into Ada's CMS (ada-cms-pages) so the
    tony-ha/cms surface and cast displays can show it. Best-effort — an
    MDDB outage must not fail the report."""
    now = now_iso()
    # Merge meta/timeline like cms_publish_page so the page keeps its
    # append-only audit trail across daily refreshes.
    existing = {}
    try:
        # /v1/search ignores 'query' — fetch the known key directly
        # (card mddb-search-query-param-ignored).
        existing = _mddb_post("get", {"collection": "ada-cms-pages",
                                      "key": CMS_SLUG, "lang": "en"}) or {}
    except Exception:
        pass
    meta = {
        k: (v if isinstance(v, list) else [v])
        for k, v in ((existing.get("meta") or {})).items()}
    meta.setdefault("bank", ["cms"])
    meta.setdefault("scope", ["tony"])
    meta.setdefault("status", ["active"])
    meta.setdefault("source", ["api"])
    meta.setdefault("subject", [CMS_SLUG])
    meta.setdefault("attribute", ["page"])
    meta.update({
        "kind": ["report"], "slug": [CMS_SLUG],
        "title": [f"System Report — {now[:10]}"],
        "format": ["markdown"], "lang": ["en"],
        "updated": [now], "last_verified": [now[:10]],
        "domain": ["monitoring"], "summary": [summary[:240]],
        "fresh_for": ["30h"], "written_by": ["report-system.py"],
    })
    tl = [x for x in meta.get("timeline", []) if isinstance(x, str)]
    tl.append(f"{now[:16]} published: {meta['title'][0][:80]}")
    meta["timeline"] = tl[-40:]
    _mddb_post("add", {"collection": "ada-cms-pages", "key": CMS_SLUG,
                       "lang": "en", "contentMd": md, "meta": meta},
               timeout=60)
    return True


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--registry", type=Path, default=REGISTRY_PATH)
    p.add_argument("--output", type=Path, default=OUT_MD)
    p.add_argument("--yml-output", type=Path, default=OUT_YML)
    p.add_argument("--meta", type=Path, default=META)
    p.add_argument("--timeline", type=Path, default=TIMELINE_PATH)
    p.add_argument("--print", dest="print_only", action="store_true",
                   help="Render to stdout; write no files")
    args = p.parse_args()

    write_focus_inbox_meta()
    doc = load_registry(args.registry)
    nodes = doc.get("nodes") or []
    states = resolve_all(nodes)
    node_cfg = next((n for n in nodes if n.get("id") == "system-report"), {})
    md, render_info = render_markdown(doc, states, args.timeline, node_cfg)

    if args.print_only:
        print(md)
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(md, encoding="utf-8")

    counts = {}
    for s in states:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    args.yml_output.write_text(yaml.safe_dump({
        "generated_at": now_iso(),
        "registry": str(args.registry),
        "node_count": len(states),
        "status_counts": counts,
        "nodes": states,
        "host_loads": _host_loads(),
    }, sort_keys=False, allow_unicode=True), encoding="utf-8")

    # Publish to the web app (same pattern as audits/run.mjs -> apps/audit/data).
    # The caddy `web` container serves chaba-tony-dell/stacks/web/public until
    # checkout convergence lands — write to both roots when it exists.
    import shutil
    for root in (REPO, Path("/home/tony/CascadeProjects/chaba-tony-dell")):
        web_data = root / "stacks" / "web" / "public" / "apps" / "system-report" / "data"
        if not web_data.parent.parent.exists():
            continue
        web_data.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.output, web_data / "SYSTEM-REPORT.md")
        shutil.copyfile(args.yml_output, web_data / "system-report.yml")

    bad = [s["id"] for s in states
           if s["status"] in ("missing", "stale", "error", "delta", "unreachable")]
    status = "delta" if bad else "ok"
    summary = (f"{len(states)} nodes; " +
               (", ".join(f"{s['id']}={s['status']}" for s in states
                          if s["status"] in ("missing", "stale", "error"))
                or "all healthy"))
    extra = {"chars": render_info["chars"]}
    if render_info["shed"]:
        extra["shed"] = render_info["shed"]
    if render_info["over_hard"]:
        extra["over_hard"] = True
    if render_info["suppressed"]:
        extra["suppressed"] = render_info["suppressed"]
    write_meta(args.meta, node="system-report", layer="L3-overview",
               generated_by="scripts/report-system.py",
               purpose="Single human digest across all domains; makes absence loud",
               status=status, summary=summary,
               sources=[str(args.output), str(args.yml_output)],
               children=[s["id"] for s in states
                          if s["layer"] == "L2-domain"],
               extra=extra)
    append_timeline("system-report", "L3", status, summary,
                    ref=args.output, timeline=args.timeline)

    try:
        if publish_cms_page(md, summary):
            print(f"Published CMS page: {CMS_SLUG}")
    except Exception as e:
        print(f"warn: CMS publish failed ({e})", file=sys.stderr)

    print(f"Wrote {args.output}")
    print(f"Wrote {args.yml_output}")
    print(f"Status: {status} — {summary}")
    if bad:
        print("Attention:", ", ".join(bad))
    return 0


if __name__ == "__main__":
    sys.exit(main())
