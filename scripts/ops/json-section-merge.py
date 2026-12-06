#!/usr/bin/env python3
"""json-section-merge — desired-state merge for one top-level JSON section.

Generalizes scripts/ops/mcp-config-merge.py (which is hardwired to the
devin mcp_config.json `mcpServers` key + generate-mcp-config.py) so the
NestTools converge playbook can manage ANY JSON config's top-level
section: opencode.json `mcp`, ~/.gemini/config/mcp_config.json
`mcpServers`, etc.

Inputs:
  --live     path to the live JSON file on the controller (may not
             exist — treated as {})
  --section  top-level key to manage (e.g. "mcp", "mcpServers")
  --desired  JSON file holding the desired SECTION CONTENT (the value
             that should sit under --section). Resolved per host by the
             playbook from ansible/files/<host>/<pool>/ falling back to
             ansible/files/<pool>/.
  --out      merged JSON written here (whole document: live top-level
             keys preserved verbatim, --section replaced by the merge)

Merge semantics (identical to mcp-config-merge.py):
  1. desired section entries win over live — declared state converges.
  2. '<PRIVATE_...>' placeholder strings in the desired side are filled
     from the live value at the same path (secrets never enter git).
     A placeholder with no live counterpart stays and is reported —
     apply must be refused (rc=2).
  3. live-only section entries are preserved verbatim and reported as
     extras_in_live (never deleted — same unmanaged-never-deleted rule
     as deploy-mcp-scripts.yml).
  4. all other top-level keys of the live document pass through
     untouched (e.g. opencode.json $schema/provider/agent survive; the
     models sync owns them).

Verdict on stdout (JSON):
  {in_sync, drift: {entry: [fields]}, new_keys, extras_in_live,
   unresolved_placeholders, secret_fields_resolved, diff}

Exit codes: 0 = merged+verdict written (in_sync may be true or false);
1 = usage/fatal; 2 = unresolved placeholders (merged file still written).

Usage:
  json-section-merge.py --live /tmp/live.json --section mcp \
      --desired ansible/files/idc02/opencode/mcp.json --out /tmp/merged.json
"""

import argparse
import difflib
import json
import sys
from pathlib import Path

PLACEHOLDER = "<PRIVATE_"


def has_placeholder(value) -> bool:
    if isinstance(value, str):
        return PLACEHOLDER in value
    if isinstance(value, dict):
        return any(has_placeholder(v) for v in value.values())
    if isinstance(value, list):
        return any(has_placeholder(v) for v in value)
    return False


def find_placeholders(value, path=""):
    """Yield dotted paths of strings still carrying a placeholder."""
    if isinstance(value, str):
        if PLACEHOLDER in value:
            yield path or "<root>"
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from find_placeholders(v, f"{path}.{k}" if path else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from find_placeholders(v, f"{path}[{i}]")


def overlay_secrets(desired, live, path, resolved):
    """Return desired with '<PRIVATE_...>' positions filled from live.

    Desired structure is authoritative: dicts recurse over desired keys
    only (live-only subkeys are drift, not preserved), lists recurse
    element-wise by index. Only strings containing the placeholder are
    replaced — real declared values always win over live.
    """
    if isinstance(desired, str) and PLACEHOLDER in desired:
        if live is not None:
            resolved.append(path)
            return live
        return desired
    if isinstance(desired, dict):
        live_map = live if isinstance(live, dict) else {}
        return {
            k: overlay_secrets(v, live_map.get(k),
                               f"{path}.{k}" if path else k, resolved)
            for k, v in desired.items()
        }
    if isinstance(desired, list):
        live_list = live if isinstance(live, list) else []
        return [
            overlay_secrets(v, live_list[i] if i < len(live_list) else None,
                            f"{path}[{i}]", resolved)
            for i, v in enumerate(desired)
        ]
    return desired


def top_level_fields(live_entry, merged_entry):
    """Field names where live and merged entries differ (drift detail)."""
    if not isinstance(live_entry, dict) or not isinstance(merged_entry, dict):
        return ["<value>"] if live_entry != merged_entry else []
    return sorted(
        k for k in set(list(live_entry) + list(merged_entry))
        if live_entry.get(k) != merged_entry.get(k)
    )


def merge_section(live_section: dict, desired_section: dict) -> tuple[dict, dict]:
    """Return (merged_section, report)."""
    merged = {}
    drift = {}
    new_keys = []
    extras = []
    unresolved = []
    secret_resolved = {}

    for name, dval in desired_section.items():
        lval = live_section.get(name)
        resolved = []
        mval = overlay_secrets(dval, lval, name, resolved)
        if resolved:
            secret_resolved[name] = resolved
        # placeholders still present after overlay = unresolved secrets
        for p in find_placeholders(mval, name):
            unresolved.append(p)
        if lval is None:
            new_keys.append(name)
        else:
            fields = top_level_fields(lval, mval)
            if fields:
                drift[name] = fields
        merged[name] = mval

    # live-only entries preserved verbatim — never deleted
    for name in live_section:
        if name not in desired_section:
            merged[name] = live_section[name]
            extras.append(name)

    report = {
        "in_sync": not drift and not new_keys and not unresolved,
        "drift": drift,
        "new_keys": new_keys,
        "extras_in_live": sorted(extras),
        "unresolved_placeholders": unresolved,
        "secret_fields_resolved": secret_resolved,
    }
    return merged, report


def unified_diff(live_doc: dict, merged_doc: dict) -> str:
    a = json.dumps(live_doc, indent=2, sort_keys=True).splitlines()
    b = json.dumps(merged_doc, indent=2, sort_keys=True).splitlines()
    return "\n".join(difflib.unified_diff(
        a, b, fromfile="live", tofile="desired-merged", lineterm=""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", type=Path, required=True,
                    help="live JSON file (missing = empty doc)")
    ap.add_argument("--section", required=True,
                    help="top-level key to manage (e.g. mcp, mcpServers)")
    ap.add_argument("--desired", type=Path, required=True,
                    help="JSON file with desired section content")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pretty-diff", action="store_true")
    args = ap.parse_args()

    live_doc = {}
    if args.live.exists():
        live_doc = json.loads(args.live.read_text())
    desired_section = json.loads(args.desired.read_text())
    if not isinstance(desired_section, dict):
        print(f"fatal: desired section content must be a JSON object, "
              f"got {type(desired_section).__name__}", file=sys.stderr)
        return 1

    live_section = live_doc.get(args.section)
    if live_section is None:
        live_section = {}
    if not isinstance(live_section, dict):
        print(f"fatal: live {args.section} is {type(live_section).__name__}, "
              f"expected object", file=sys.stderr)
        return 1

    merged_section, report = merge_section(live_section, desired_section)

    # preserve every other top-level key from live; if live was absent
    # the merged doc is just the managed section
    merged_doc = {k: v for k, v in live_doc.items() if k != args.section}
    merged_doc[args.section] = merged_section

    report["section"] = args.section
    report["diff"] = unified_diff(live_doc, merged_doc)

    args.out.write_text(json.dumps(merged_doc, indent=2) + "\n")
    print(json.dumps(report))
    return 2 if report["unresolved_placeholders"] else 0


if __name__ == "__main__":
    sys.exit(main())
