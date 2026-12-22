#!/usr/bin/env python3
"""Triage the secrets catalog into declare / protect / retire classes.

Reads METADATA ONLY from each host over ssh (mode, mtime, size, path, env key
NAMES). Never reads or prints a secret value. Classification rules:

  declared  already in ssot.secrets.yml (governed -- not triaged)
  retire    empty file, OR backup/attic copy untouched >180d, OR stale
            (>180d) file not referenced by any systemd unit
  protect   backup/attic copy that is recent (holds secret material; keep,
            tighten mode to 0600 / age-encrypt later)
  declare   active secret file (referenced by a unit or touched <90d)
  review    everything else (recent-ish, unreferenced, not a backup)

Usage:
  python3 scripts/ops/triage-secret-catalog.py [--hosts h1,h2] [--out report.yml]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOTS = [".config", ".local/share"]
NAME_RE = re.compile(r"(secret|token|credential|passwd|passphrase|auth|key|env)", re.I)
EXCLUDE_RE = re.compile(
    r"/(\.?venv|site-packages|__pycache__|node_modules|dist|Partitions|logs?|Cache|cache|"
    r"CacheStorage|GPUCache|Code Cache|Service Worker|Local Storage|Session Storage|"
    r"IndexedDB|blob_storage|Crashpad|DawnGraphiteCache|DawnWebGPUCache|Shared Dictionary|"
    r"google-chrome[^/]*|chromium[^/]*|BraveSoftware|mozilla|firefox[^/]*|snap|\.git|"
    r"\.cache|gev-cast-profile|playlive-chrome)/|Trust Tokens|Local State|"
    r"\.(service|timer|socket|target|path|log|pyc|js|mjs|css|html|map|ts|tsx|woff2?|ttf|"
    r"png|jpe?g|svg|ico|node|so|dylib|py|gz|tgz|zip|tar|whl)$"
)
BACKUP_RE = re.compile(
    r"(/_attic|/from-dell|/archive-|\.bak|\.old|\.orig|\.swp|\.trash|~$|\.save)", re.I
)
IGNORE_TREES = re.compile(
    r"/containers/|/waydroid/|/_versions/|/(\.?venv|virtualenv)/|/runner-agent/|/pipx/|/uv/|/figma/|/systemd/(user|system)/|/go/telemetry/|/\.local/share/opencode/|"
    r"/docs/|/man/|\.mdx?$|\.1$", re.I)
DATA_EXT = re.compile(r"\.(json|pem|txt|key|ya?ml|db|sqlite|sqlite3|age|gpg|kdbx|crt|p12|pfx)$", re.I)
APP_STORES = [
    # (prefix regex, store name) — app-owned state, cataloged as ONE asset in
    # ssot.data-catalog.yml, never per-file as secrets.
    (r"/devin-dispatch/tasks/", "devin-dispatch task registry"),
    (r"/esphome/", "esphome build trees"),
    (r"/caddy/public", "caddy public assets"),
    (r"/mn-ha-dev/", "mn-ha-dev config"),
    (r"/home-assistant/\.storage/", "home-assistant storage"),
    (r"/notebooklm/", "notebooklm data"),
    (r"/ada-pi/", "ada-pi data"),
    (r"/opencode/(worktree|shell|log)/", "opencode runtime"),
]
APP_STORE_RE = [(re.compile(rx), name) for rx, name in APP_STORES]
MANIFEST = "/home/tony/CascadeProjects/chaba/docs/ssot/infrastructure/ssot.secrets.yml"
DEFAULT_HOSTS = ["tony-omen", "tony-dell", "idc02", "idc03", "tony-macbook", "mn01"]

PROBE = r"""
HOME_DIR=$HOME
for root in .config .local/share; do
  [ -d "$HOME_DIR/$root" ] || continue
  find "$HOME_DIR/$root" -type f 2>/dev/null
done | grep -Ei '%(name)s' | grep -Ev '%(exclude)s' | head -n 20000 | while IFS= read -r f; do
  st=$(stat -c '%%a\t%%Y\t%%s' "$f" 2>/dev/null) || continue
  k=$(grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' "$f" 2>/dev/null | cut -d= -f1 | sort -u | paste -sd, -)
  printf 'F\t%%s\t%%s\t%%s\n' "$st" "$f"
  [ -n "$k" ] && printf 'K\t%%s\n' "$k"
done
echo '===REFS==='
grep -rhoE '(EnvironmentFile|ExecStart|source|\. )[^ ,"]*|/[A-Za-z0-9_./@-]+' \
  "$HOME_DIR/.config/systemd/user" 2>/dev/null | grep -E '^/' | sort -u
"""


def run_probe(host):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
           "bash -s"]
    probe = PROBE % {"name": NAME_RE.pattern.replace("\\", "\\\\"),
                     "exclude": EXCLUDE_RE.pattern.replace("\\", "\\\\")}
    try:
        out = subprocess.run(cmd, input=probe, capture_output=True, text=True,
                             timeout=600)
    except subprocess.TimeoutExpired:
        return [], [], "timeout"
    if out.returncode != 0 and not out.stdout:
        return [], [], (out.stderr.strip().splitlines() or ["ssh failed"])[-1]
    files, refs, in_refs, last_path = [], set(), False, None
    for line in out.stdout.splitlines():
        if line == "===REFS===":
            in_refs = True
            continue
        if in_refs:
            refs.add(line.strip())
            continue
        # remote printf may emit literal backslash-t instead of real tabs
        parts = re.split(r"\\t|\t", line)
        if parts[0] == "F" and len(parts) >= 5:
            last_path = parts[4]
            files.append({"mode": parts[1], "mtime": int(parts[2]),
                          "size": int(parts[3]), "path": parts[4], "keys": ""})
        elif parts[0] == "K" and last_path and len(parts) >= 2:
            files[-1]["keys"] = parts[1]
    return files, refs, None


def manifest_paths():
    import yaml
    m = yaml.safe_load(open(MANIFEST))
    paths = set()
    for c in m.get("credentials", []) or []:
        for s in c.get("slots", []) or []:
            if isinstance(s, dict) and s.get("file"):
                paths.add(s["file"])
    return paths


def is_declared(path, declared):
    for d in declared:
        if d.startswith("~/"):
            if path == os.path.expanduser(d) or path.startswith(os.path.expanduser(d).rstrip("/") + "/"):
                return True
        elif path == d:
            return True
    return False


def referenced(path, refs):
    if path in refs:
        return True
    for r in refs:
        if r and r.count("/") >= 3 and path.endswith(r):
            return True
    return False


def classify(entry, declared, refs, now):
    p, age_days = entry["path"], (now - entry["mtime"]) / 86400
    if is_declared(p, declared):
        return "declared", "in ssot.secrets.yml"
    if IGNORE_TREES.search(p):
        return "ignore", "vendor/app storage or docs, not a secret file"
    for rx, store in APP_STORE_RE:
        if rx.search(p):
            return "app-store", f"inside app store: {store}"
    if p.endswith(".env.example") or p.endswith(".env.template"):
        return "ignore", "env template, not a secret"
    if entry["size"] == 0:
        if BACKUP_RE.search(p):
            return "retire", "empty backup/attic file"
        return "review", "empty placeholder (app-managed; not deleted)"
    if BACKUP_RE.search(p):
        if age_days > 180:
            return "retire", f"backup/attic copy untouched {age_days:.0f}d"
        return "protect", f"backup/attic copy ({age_days:.0f}d old) holds secret material"
    if referenced(p, refs):
        return "declare", "referenced by a systemd unit"
    if "/.config/secrets/" in p:
        if age_days > 180:
            return "retire", f"secrets-root file untouched {age_days:.0f}d and unreferenced"
        return "declare", f"active secrets-root file ({age_days:.0f}d old, keys: {entry['keys'] or 'none'})"
    if entry["keys"]:
        return "declare", f"env-style file with keys ({age_days:.0f}d old)"
    if DATA_EXT.search(p):
        return "protect", f"app-managed data file, keyless ({age_days:.0f}d old)"
    if age_days > 365:
        return "retire", f"untouched {age_days:.0f}d, unreferenced, no secret signal"
    return "ignore", f"no secret signal ({age_days:.0f}d old, keyless)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hosts", default=",".join(DEFAULT_HOSTS))
    ap.add_argument("--out", default="/home/tony/CascadeProjects/chaba/reports/secrets-triage.json")
    args = ap.parse_args()
    hosts = args.hosts.split(",")
    declared = manifest_paths()
    now = time.time()
    report = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "hosts": {}}
    for h in hosts:
        files, refs, err = run_probe(h)
        if err:
            print(f"{h}: SKIP ({err})", file=sys.stderr)
            continue
        classes = {}
        for e in files:
            c, why = classify(e, declared, refs, now)
            classes.setdefault(c, []).append({**e, "why": why})
        report["hosts"][h] = {"counts": {k: len(v) for k, v in classes.items()},
                             "classes": classes}
        print(f"{h}: " + "  ".join(f"{k}={len(v)}" for k, v in sorted(classes.items())),
              file=sys.stderr)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(report, open(args.out, "w"), indent=1)
    print(f"report -> {args.out}", file=sys.stderr)
    total = {}
    for h in report["hosts"].values():
        for k, v in h["counts"].items():
            total[k] = total.get(k, 0) + v
    print("TOTAL: " + "  ".join(f"{k}={v}" for k, v in sorted(total.items())), file=sys.stderr)


if __name__ == "__main__":
    main()
