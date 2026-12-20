#!/usr/bin/env python3
"""reconcile-openrouter-keys.py -- dashboard inventory vs the secrets manifest.

Compares the OpenRouter dashboard key list (captured with the AI Hub bridge,
see docs/kb/aihub-page-capture.md) against the declared OR slots in
ssot.secrets.yml + ssot.secrets.catalog.yml. METADATA ONLY: key material is
never read; names, short ids, expiry dates, spend and limits only.

Matching is evidence-based, not guessed: each dashboard key name is searched
inside each credential's serialized manifest text. Results are bucketed:
  matched     exactly one credential mentions the name
  ambiguous   several credentials mention it
  unmatched   no credential mentions it  (declare it or retire the key)
  manifest-only slots for OR files with no dashboard key mentioning them

Usage:
  python3 scripts/ops/reconcile-openrouter-keys.py            # newest dump on tony-dell
  python3 scripts/ops/reconcile-openrouter-keys.py --dump /path/to/dump.json
  python3 scripts/ops/reconcile-openrouter-keys.py --json     # machine-readable
"""
import argparse
import glob
import json
import re
import subprocess
import sys

import yaml

REPO = "/home/tony/CascadeProjects/chaba"
MANIFEST = f"{REPO}/docs/ssot/infrastructure/ssot.secrets.yml"
CATALOG = f"{REPO}/docs/ssot/infrastructure/ssot.secrets.catalog.yml"
BRIDGE_HOST = "tony-dell"
DUMP_GLOB = "/home/tony/.local/ai-hub/page-dumps/*or_keys*.json"

ROW_RE = re.compile(r"^\s*\|\s*(?P<name>.+?)\((?P<sid>[0-9a-f]{3})\)\s*\|")
LIMIT_RE = re.compile(r"([0-9.]+)% used of \$([0-9.]+)")
RESET_RE = re.compile(r"\$([0-9.]+)\s*(Week|Total)")


def newest_dump():
    r = subprocess.run(["ssh", "-o", "BatchMode=yes", BRIDGE_HOST,
                        f"ls -t {DUMP_GLOB} 2>/dev/null | head -1"],
                       capture_output=True, text=True, timeout=60)
    path = r.stdout.strip()
    if not path:
        sys.exit("no OR keys dump found on bridge host; run: scripts/ops/aihub-cmd.py capture --url https://openrouter.ai/workspaces/default/keys --slug or-keys")
    body = subprocess.run(["ssh", "-o", "BatchMode=yes", BRIDGE_HOST, "cat", path],
                          capture_output=True, text=True, timeout=120)
    return path, json.loads(body.stdout)


def parse_dashboard(dump):
    keys = {}
    for row in dump.get("rows") or []:
        m = ROW_RE.match(str(row))
        if not m:
            continue
        name, sid = m.group("name").strip(), m.group("sid")
        fields = [f.strip() for f in str(row).split("|")]
        # fields: '', name(sid), Add tag, guardrails, expires, last used, credits, byok, total, limit...
        expires = next((f for f in fields if f in ("Never", "Expired") or re.match(r"^[A-Z][a-z]{2} \d+, \d{4}", f)), "?")
        last_used = next((f for f in fields if f.endswith("ago") or f == "Never"), "?")
        spend = next((f for f in fields if re.match(r"^\$[0-9.]+$", f)), "?")
        lim = LIMIT_RE.search(str(row)); reset = RESET_RE.search(str(row))
        keys.setdefault(sid, {
            "name": name, "short_id": sid, "expires": expires,
            "last_used": last_used, "spend": spend,
            "limit": (f"${lim.group(2)} ({lim.group(1)}% used)" if lim else "?"),
            "reset": reset.group(2) if reset else "?",
        })
    return sorted(keys.values(), key=lambda k: k["name"].lower())


def load_credentials():
    creds = []
    for path in (MANIFEST, CATALOG):
        d = yaml.safe_load(open(path)) or {}
        creds.extend(d.get("credentials") or [])
    return creds


def or_slots(creds):
    out = []
    for c in creds:
        for s in c.get("slots") or []:
            if not isinstance(s, dict):
                continue
            f = str(s.get("file") or "")
            if "openrouter" in f or "litellm" in f or "openclaw" in f or s.get("var") == "OPENROUTER_API_KEY":
                out.append({"credential": c.get("id"), "host": s.get("host"),
                            "file": f, "status": (s.get("status") or "")[:60]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.dump:
        dump_path, dump = a.dump, json.load(open(a.dump))
    else:
        dump_path, dump = newest_dump()

    creds = load_credentials()
    text_by_id = {c.get("id"): yaml.safe_dump(c, width=1000).lower() for c in creds}
    dash = parse_dashboard(dump)

    matched, ambiguous, unmatched = [], [], []
    for k in dash:
        needle = k["name"].lower()
        hits = [cid for cid, txt in text_by_id.items() if needle in txt]
        (matched if len(hits) == 1 else ambiguous if hits else unmatched).append({**k, "credentials": hits})

    referenced = {h for k in matched + ambiguous for h in k["credentials"]}
    slots = or_slots(creds)
    manifest_only = [s for s in slots if s["credential"] not in referenced]

    rep = {
        "dump": dump_path,
        "dashboard_keys": len(dash),
        "matched": matched,
        "ambiguous": [{k: v for k, v in x.items() if k != "credentials"} | {"credentials": x["credentials"]} for x in ambiguous],
        "unmatched": [{k: v for k, v in x.items() if k != "credentials"} for x in unmatched],
        "or_slots": len(slots),
        "manifest_only_slots": manifest_only,
    }
    if a.json:
        print(json.dumps(rep, indent=1))
        return 0
    print(f"dump: {dump_path}")
    print(f"dashboard keys: {len(dash)}  |  OR slots in manifest: {len(slots)}\n")
    for label, rows in (("matched", matched), ("ambiguous", ambiguous), ("unmatched", unmatched)):
        print(f"== {label} ({len(rows)}) ==")
        for k in rows:
            creds_s = ",".join(k["credentials"]) or "-"
            print(f"  {k['name']:32s} ({k['short_id']}) exp={k['expires']:14s} {k['spend']:>8s} {k['limit']:>18s} {k['reset']:5s} -> {creds_s}")
    print(f"\n== manifest-only slots ({len(manifest_only)}) ==")
    for s in manifest_only[:20]:
        print(f"  {s['host']:13s} {s['file'][:60]:60s} {s['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
