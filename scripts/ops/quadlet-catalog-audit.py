#!/usr/bin/env python3
"""quadlet-catalog-audit — classify every live podman quadlet fleet-wide.

Classes:
  MATCH    — canonical exists and live content is identical (comments stripped)
  DRIFT    — canonical resolves but live differs (post-deploy tuning or stale canon)
  UNKNOWN  — no canonical anywhere -> genuine catalog gap -> reported

Canonical resolution order per (host, service):
  stacks/<host>/<svc>/<svc>.container
  stacks/services/<svc>/<svc>.container
  ansible/files/<host>/**/<svc>.container

UNKNOWN+DRIFT sets are compared against ~/var/chaba/quadlet-catalog-audit.json;
a board-api /inbox note fires only when the set changes (deduped).
Run on idc03: python3 scripts/ops/quadlet-catalog-audit.py [--json]
"""
import json, os, re, subprocess, sys, difflib, urllib.request
from pathlib import Path

REPO = Path.home() / "CascadeProjects/chaba-tony-dell"
STATE = Path.home() / "var/chaba/quadlet-catalog-audit.json"
HOSTS = ["idc02", "idc03", "con01", "tony-dell", "tony-omen", "mn01"]
# .container.parked / .retired / .bak* are deliberately dead — excluded
DEAD_SUFFIX = re.compile(r"\.(parked|retired|bak.*|old|\d{14}.*)$")

def ssh(host, cmd, timeout=25):
    try:
        r = subprocess.run(["ssh","-o","BatchMode=yes","-o","ConnectTimeout=8",host,cmd],
                           capture_output=True, text=True, timeout=timeout)
        return r.stdout
    except Exception as e:
        return f"__SSH_ERROR__ {e}"

def live_quadlets(host):
    out = ssh(host, "ls ~/.config/containers/systemd/*.container 2>/dev/null")
    if "__SSH_ERROR__" in out: return out
    names = []
    for line in out.splitlines():
        b = os.path.basename(line.strip())
        if b.endswith(".container") and not DEAD_SUFFIX.search(b):
            names.append(b[:-len(".container")])
    return sorted(set(names))

def live_content(host, name):
    return ssh(host, f"cat ~/.config/containers/systemd/{name}.container")

def canon_index():
    """basename -> [repo-relative paths] — canon layout varies:
    stacks/<host>/<svc>/<svc>.container, stacks/<host>/<file>.container,
    stacks/<host>/<group>/<file>.container, stacks/services/<group>/<file>.container,
    ansible/files/<host>/**/<file>.container"""
    idx = {}
    for p in REPO.rglob("*.container"):
        if ".git" in p.parts: continue
        idx.setdefault(p.name[:-len(".container")], []).append(
            p.relative_to(REPO).as_posix())
    return idx

def resolve(name, host, idx):
    cands = idx.get(name, [])
    if not cands: return None
    # prefer this host's own stack dir, then shared services, then ansible/files/<host>
    for pref in (f"stacks/{host}/", "stacks/services/"):
        m = [c for c in cands if c.startswith(pref)]
        if m: return sorted(m, key=len)[0]
    m = [c for c in cands if c.startswith(f"ansible/files/{host}/")]
    return sorted(m, key=len)[0] if m else sorted(cands, key=len)[0]

def norm(t):
    return "\n".join(l.strip() for l in t.splitlines()
                     if l.strip() and not l.strip().startswith("#"))

def main():
    as_json = "--json" in sys.argv
    idx = canon_index()
    report = {}
    for h in HOSTS:
        names = live_quadlets(h)
        if isinstance(names, str):
            report[h] = {"ERROR": names}; continue
        res = {"MATCH": [], "DRIFT": [], "UNKNOWN": []}
        for n in names:
            canon = resolve(n, h, idx)
            if not canon:
                res["UNKNOWN"].append(n); continue
            live = live_content(h, n)
            try:
                repo_c = (REPO / canon).read_text()
            except Exception:
                res["UNKNOWN"].append(n + " (canon unreadable)"); continue
            if norm(live) == norm(repo_c):
                res["MATCH"].append(n)
            else:
                d = sum(1 for _ in difflib.unified_diff(
                    norm(repo_c).splitlines(), norm(live).splitlines(), lineterm=""))
                res["DRIFT"].append(f"{n} ({d} diff-lines vs {canon})")
        report[h] = res

    if as_json:
        print(json.dumps(report, indent=2)); return 0

    print(f"quadlet-catalog-audit {__import__('datetime').datetime.now().isoformat(timespec='seconds')}")
    total_u = total_d = 0
    for h, v in report.items():
        if "ERROR" in v:
            print(f"  {h}: SSH ERROR {v['ERROR']}"); continue
        total_u += len(v["UNKNOWN"]); total_d += len(v["DRIFT"])
        print(f"  {h}: match={len(v['MATCH'])} drift={len(v['DRIFT'])} UNKNOWN={len(v['UNKNOWN'])}")
        for t in v["UNKNOWN"]: print(f"      ? {t}")
        for t in v["DRIFT"]:   print(f"      ~ {t}")
    print(f"TOTAL unknown={total_u} drift={total_d}")

    # deduped inbox note on UNKNOWN-set change
    sig = {h: sorted(v.get("UNKNOWN", [])) for h, v in report.items() if isinstance(v, dict)}
    sig = {h: s for h, s in sig.items() if s}
    prev = {}
    if STATE.exists():
        try: prev = json.loads(STATE.read_text()).get("unknown", {})
        except Exception: pass
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"unknown": sig, "at": __import__('datetime').datetime.now().isoformat()}, indent=2))
    if sig != prev:
        lines = [f"quadlet-catalog-audit: UNKNOWN set changed ({sum(len(s) for s in sig.values())} total)"]
        for h, s in sig.items(): lines.append(f"  {h}: {', '.join(s)}")
        body = {"text": "\n".join(lines)[:3500],
                "label": "quadlet-catalog-audit", "priority": "low",
                "tags": ["ops", "ansible", "drift"], "owner": "tony"}
        board_api = (os.environ.get("BOARD_API")
                     or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
        try:
            req = urllib.request.Request(
                board_api + "/inbox", data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=20) as r:
                print(f"inbox note posted: HTTP {r.status}")
        except Exception as e:
            print(f"inbox post failed: {e}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
