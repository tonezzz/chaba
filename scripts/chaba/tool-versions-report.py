#!/usr/bin/env python3
"""tool-versions-report.py — assemble the fleet software-version snapshot.

Called by ansible/playbooks/tool-versions-probe.yml (delegate_to localhost,
run_once) after the remote probes land in hostvars. Also runnable by hand:

    python3 scripts/chaba/tool-versions-report.py --snapshot snap.json
    python3 scripts/chaba/tool-versions-report.py --from-hostvars-json hb.json

Input forms (auto-detected):
  {"tony-dell": {"opencode_standalone": "2.6.7", ...}, ...}     parsed dict
  {"tony-dell": "opencode_standalone=2.6.7\\n...", ...}        raw probe text

Outputs:
  reports/tool-versions/snapshot-<utc>.json   durable per-run artifact
  reports/tool-versions/latest.json           latest-known-good (consumers)
  MDDB infrastructure-ssot / software-versions-latest  (content plane)
  stdout: short summary for ansible
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sw_versions  # noqa: E402


def normalize(snapshot: dict) -> dict[str, dict[str, str]]:
    """Accept parsed dicts or raw `k=v` probe text per host."""
    out = {}
    for host, val in (snapshot or {}).items():
        if isinstance(val, dict):
            out[host] = {k: str(v) for k, v in val.items()}
        elif isinstance(val, str):
            out[host] = sw_versions.parse_probe_lines(val)
        else:
            out[host] = {}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", help="JSON file: host -> versions dict "
                                      "or raw probe text")
    ap.add_argument("--from-hostvars-json",
                    help="JSON file: {host: {'sw_probe_raw': {'stdout': ...}}} "
                         "(ansible hostvars dump)")
    ap.add_argument("--stdin", action="store_true",
                    help="read snapshot JSON from stdin")
    ap.add_argument("--no-mddb", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if args.stdin:
        raw = json.load(sys.stdin)
    elif args.snapshot:
        raw = json.loads(Path(args.snapshot).read_text())
    elif args.from_hostvars_json:
        hv = json.loads(Path(args.from_hostvars_json).read_text())
        raw = {}
        for host, vars_ in hv.items():
            probe = (vars_ or {}).get("sw_probe_raw") or {}
            raw[host] = probe.get("stdout", "") if isinstance(probe, dict) \
                else str(probe)
    else:
        ap.error("one of --snapshot/--from-hostvars-json/--stdin required")
        return 2

    snapshot = normalize(raw)
    manifest = sw_versions.load_manifest()
    latest = sw_versions.resolve_latest(manifest)
    rows = sw_versions.evaluate(snapshot, latest, manifest)
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    sw_versions.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = at.replace(":", "").replace("+", "p")
    snap_path = sw_versions.REPORTS_DIR / f"snapshot-{stamp}.json"
    snap_path.write_text(json.dumps(
        {"at": at, "snapshot": snapshot, "latest": latest,
         "rows": rows}, indent=2, default=str) + "\n")
    latest_path = sw_versions.REPORTS_DIR / "latest.json"
    latest_path.write_text(json.dumps(
        {"at": at, "snapshot": snapshot, "latest": latest,
         "rows": rows}, indent=2, default=str) + "\n")

    md = sw_versions.render_markdown(rows, latest, manifest, at)
    mddb_ok = True
    if not args.no_mddb:
        mddb_ok = sw_versions.mddb_add_document(md)

    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    summary = {"at": at, "hosts": len(snapshot), "pairs": len(rows),
               "status": counts, "mddb": "ok" if mddb_ok else "fail",
               "snapshot": str(snap_path), "latest": str(latest_path)}
    if not args.quiet:
        print(json.dumps(summary))
        actionable = [r for r in rows
                      if r["status"] in ("behind", "soaking")
                      and r.get("policy") != "report"]
        for r in actionable[:20]:
            print(f"  {r['status']:8} {r['host']:14} {r['tool']:20} "
                  f"{r['installed']} -> {r.get('latest')}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
