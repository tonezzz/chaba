#!/usr/bin/env python3
"""Turn the catalog's declare class into ssot.secrets.yml credential entries.

Reads a triage report (metadata only: path, mode, mtime, size, key NAMES) and
emits YAML credential blocks to a STAGING file. It never edits the live
manifest: review the staged block, then merge it under `credentials:`.

Grouping: entries sharing a basename become one credential with one slot per
host. Slots already declared in ssot.secrets.yml are skipped (by file path).

Usage:
  python3 scripts/ops/declare-secrets-from-catalog.py \
      --report reports/secrets-triage-2026-12-14-v2.json \
      --out /tmp/opencode/declare-block.yml
  # merge the staged block into ssot.secrets.catalog.yml (generated half)
"""
import argparse
import json
import re
import yaml

MANIFEST = "/home/tony/CascadeProjects/chaba/docs/ssot/infrastructure/ssot.secrets.yml"
# Machine-owned generated half of the catalog (merged with MANIFEST at load).
CATALOG = "/home/tony/CascadeProjects/chaba/docs/ssot/infrastructure/ssot.secrets.catalog.yml"


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return re.sub(r"-+", "-", s)[:60]


def existing_ids_and_paths():
    import os
    ids, paths = set(), set()
    for f in (MANIFEST, CATALOG):
        if not os.path.exists(f):
            continue
        m = yaml.safe_load(open(f)) or {}
        for c in m.get("credentials", []) or []:
            ids.add(c.get("id"))
            for s in c.get("slots", []) or []:
                if isinstance(s, dict) and s.get("file"):
                    paths.add(s["file"])
    return ids, paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--date", default="2026-12-14")
    args = ap.parse_args()

    rep = json.load(open(args.report))
    ids, declared_paths = existing_ids_and_paths()

    def manifest_material(p):
        if "/.config/secrets/" in p:
            return True
        if not p.endswith((".env", ".json", ".pem", ".txt", ".key", ".yaml", ".yml")):
            return False
        for bad in ("/backups/", "/venv/", "/History/", "/.local/share/systemd/"):
            if bad in p:
                return False
        return True

    groups = {}
    for host, hd in rep["hosts"].items():
        for e in hd["classes"].get("declare", []):
            p = e["path"]
            if not manifest_material(p):
                continue
            name = p.rsplit("/", 1)[-1]
            groups.setdefault(name, []).append({"host": host, "path": p,
                                                "keys": e["keys"], "mode": e["mode"]})

    out = ["# Generated credential block from the live catalog (metadata only).",
           "# Review, then merge under `credentials:` in ssot.secrets.yml.",
           "generated_credentials:"]
    made = skipped = 0
    for name in sorted(groups):
        slots = []
        for g in groups[name]:
            tilde = g["path"].replace("/home/" + "tony", "~", 1)
            if tilde in declared_paths:
                continue
            keys = [k for k in (g["keys"] or "").split(",") if k]
            slot = {"host": g["host"], "file": tilde}
            if len(keys) == 1:
                slot["var"] = keys[0]
            if any((x["host"], x["file"]) == (slot["host"], slot["file"]) for x, _ in slots):
                continue
            slots.append((slot, keys))
        if not slots:
            skipped += 1
            continue
        cid = "catalog-" + slug(name)
        n = 2
        base = cid
        while cid in ids:
            cid = f"{base}-{n}"
            n += 1
        ids.add(cid)
        all_keys = sorted({k for _, ks in slots for k in ks})
        entry = {
            "id": cid,
            "title": f"{name} — auto-declared from live catalog {args.date}",
            "kind": "env-file" if name.endswith((".env", ".txt")) else "file",
            "sensitivity": "medium",
            "note": "Auto-declared (catalog triage). Key names only: "
                    + (", ".join(all_keys) if all_keys else "none") ,
            "slots": [s for s, _ in slots],
        }
        # compact flow style: one line per credential keeps the generated
        # catalog under the SSOT bloat thresholds
        out.append('- ' + yaml.safe_dump(entry, default_flow_style=True,
                                        width=10000, allow_unicode=True).strip())
        made += 1
    open(args.out, "w").write("\n".join(out) + "\n")
    print(f"credentials staged: {made}  (group skipped, all slots declared: {skipped}) -> {args.out}")


if __name__ == "__main__":
    main()
