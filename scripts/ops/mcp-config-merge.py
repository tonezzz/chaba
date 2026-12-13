#!/usr/bin/env python3
"""mcp-config-merge — desired-state merge for devin mcp_config.json converge.

Generated configs (scripts/generate-mcp-config.py <- ssot.mcp.yml) carry
``<PRIVATE_...>`` placeholders where live configs hold real secrets (HA
private-token URL paths, mddb X-API-Key, etc). Secrets never enter git, so
the converge playbook must not write placeholders over live values.

This tool performs the merge:

  1. generate desired state for --host (or read --gen file for tests)
  2. overlay live secret values onto placeholder positions only:
       - url / implementation string fields containing '<PRIVATE_'
       - headers.* values containing '<PRIVATE_'
       - env.* values containing '<PRIVATE_'
     A placeholder with no live counterpart stays a placeholder and is
     reported (the entry would be broken — needs a human).
  3. preserve live-only servers verbatim (never delete — same
     unmanaged-never-deleted rule as deploy-mcp-scripts.yml); reported
     as extras.
  4. emit merged JSON to --out and a JSON verdict on stdout:
       {host, in_sync, drift: {server: [fields]}, extras_in_live,
        unresolved_placeholders, diff: <unified diff text>}

Exit codes: 0 = merged+verdict written (in_sync may be true or false);
1 = usage/fatal; 2 = unresolved placeholders (merged file still written —
apply should be refused by the caller).

Usage:
  mcp-config-merge.py --host tony_omen --repo /path/to/chaba \
      --live ~/.config/devin/mcp_config.json --out /tmp/merged.json
  mcp-config-merge.py --host tony_dell --gen /tmp/gen.json \
      --live /tmp/live.json --out /tmp/merged.json --pretty-diff
"""

import argparse
import difflib
import json
import subprocess
import sys
from pathlib import Path

PLACEHOLDER = "<PRIVATE_"
SECRET_FIELDS = ("url", "implementation")


def has_placeholder(value) -> bool:
    if isinstance(value, str):
        return PLACEHOLDER in value
    if isinstance(value, dict):
        return any(has_placeholder(v) for v in value.values())
    if isinstance(value, list):
        return any(has_placeholder(v) for v in value)
    return False


def merge_secret_fields(gen_server: dict, live_server: dict) -> list[str]:
    """Copy live values onto gen positions that carry placeholders.

    Returns list of field paths resolved. Only fires when the GENERATED
    side holds the placeholder — real declared values always win over
    live, so structural drift still converges.
    """
    resolved = []
    for field in SECRET_FIELDS:
        gv = gen_server.get(field)
        if isinstance(gv, str) and PLACEHOLDER in gv:
            lv = live_server.get(field)
            if isinstance(lv, str):
                gen_server[field] = lv
                resolved.append(field)
    for section in ("headers", "env"):
        gd = gen_server.get(section)
        ld = live_server.get(section)
        if not isinstance(gd, dict):
            continue
        for k, gv in gd.items():
            if isinstance(gv, str) and PLACEHOLDER in gv:
                lv = (ld or {}).get(k)
                if isinstance(lv, str):
                    gd[k] = lv
                    resolved.append(f"{section}.{k}")
    return resolved


def merge_configs(gen: dict, live: dict) -> tuple[dict, dict]:
    """Return (merged_config, report)."""
    gen_servers = gen.get("mcpServers", {})
    live_servers = live.get("mcpServers", {})
    merged_servers = {}
    drift = {}
    new_servers = []
    unresolved = []
    secret_resolved = {}

    for name, gsrv in gen_servers.items():
        lsrv = live_servers.get(name)
        srv = json.loads(json.dumps(gsrv))  # deep copy
        if lsrv is None:
            new_servers.append(name)
        if isinstance(lsrv, dict):
            resolved = merge_secret_fields(srv, lsrv)
            if resolved:
                secret_resolved[name] = resolved
        # placeholders still present after merge = unresolved secrets
        for field in SECRET_FIELDS:
            gv = srv.get(field)
            if isinstance(gv, str) and PLACEHOLDER in gv:
                unresolved.append(f"{name}.{field}")
        for section in ("headers", "env"):
            gd = srv.get(section)
            if isinstance(gd, dict):
                for k, gv in gd.items():
                    if isinstance(gv, str) and PLACEHOLDER in gv:
                        unresolved.append(f"{name}.{section}.{k}")
        if lsrv is not None and lsrv != srv:
            fields = [k for k in set(list(lsrv) + list(srv))
                      if lsrv.get(k) != srv.get(k)]
            # fields fixed purely by secret overlay aren't drift
            drift[name] = sorted(fields)
        merged_servers[name] = srv

    # Extras are preserved verbatim in the output (never deleted) and are
    # informational only — they must not hold in_sync false forever.
    extras = sorted(set(live_servers) - set(gen_servers))
    for name in extras:
        merged_servers[name] = live_servers[name]

    # preserve any non-mcpServers top-level keys from live
    merged = {k: v for k, v in live.items() if k != "mcpServers"}
    merged["mcpServers"] = merged_servers

    report = {
        "in_sync": not drift and not new_servers and not unresolved,
        "drift": drift,
        "new_servers": new_servers,
        "extras_in_live": extras,
        "unresolved_placeholders": unresolved,
        "secret_fields_resolved": secret_resolved,
    }
    return merged, report


def unified_diff(live: dict, merged: dict) -> str:
    a = json.dumps(live, indent=2, sort_keys=True).splitlines()
    b = json.dumps(merged, indent=2, sort_keys=True).splitlines()
    return "\n".join(difflib.unified_diff(
        a, b, fromfile="live", tofile="desired-merged", lineterm=""))


def generate(host: str, repo: Path, out: Path) -> None:
    gen_script = repo / "scripts" / "generate-mcp-config.py"
    # stdout is reserved for the JSON verdict — forward generator chatter
    # (Generated/Profile/Skipped lines) to stderr so it stays visible.
    proc = subprocess.run(
        [sys.executable, str(gen_script), "--host", host,
         "--ssot", str(repo / "docs/ssot/infrastructure/ssot.mcp.yml"),
         "--output", str(out)],
        check=True, capture_output=True, text=True,
    )
    if proc.stdout:
        sys.stderr.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", required=True, help="generator host id (tony_omen)")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--live", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--gen", type=Path, default=None,
                    help="skip generation, use this desired-state file")
    ap.add_argument("--pretty-diff", action="store_true")
    args = ap.parse_args()

    if args.gen:
        gen = json.loads(args.gen.read_text())
    else:
        tmp = args.out.with_suffix(".gen.json")
        generate(args.host, args.repo, tmp)
        gen = json.loads(tmp.read_text())

    live = json.loads(args.live.read_text())
    merged, report = merge_configs(gen, live)
    report["host"] = args.host
    report["diff"] = unified_diff(live, merged)

    args.out.write_text(json.dumps(merged, indent=2) + "\n")
    print(json.dumps(report))
    return 2 if report["unresolved_placeholders"] else 0


if __name__ == "__main__":
    sys.exit(main())
