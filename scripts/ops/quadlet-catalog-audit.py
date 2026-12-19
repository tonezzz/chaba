#!/usr/bin/env python3
"""quadlet-catalog-audit — classify every live podman quadlet fleet-wide.

Classes:
  MATCH    — canonical exists and live content is identical (comments stripped)
  DRIFT    — canonical resolves but live differs (post-deploy tuning or stale canon)
  UNKNOWN  — no canonical anywhere -> genuine catalog gap -> reported

Canonical resolution order per (host, service):
  stacks/<host>/<svc>/<svc>.container
  stacks/services/<svc>/<svc>.container
  ansible/files/<host>/**/<svc>.container   # retired OPS-2071 — kept as
                                          # fallback + resurrection tripwire

Mirror check (OPS-2071): ansible/files/<host>/**/<svc>.container was the
container-quadlet-converge deploy source until the single-canonical
switch — the dirs are now deleted and the converge playbook fileglobs
stacks/ directly. Any ansible/files quadlet that reappears is reported
as MIRROR-DIVERGED, i.e. a resurrection of the dual-canonical bug.

UNKNOWN+DRIFT+MIRROR+COLLISION sets are compared against
~/var/chaba/quadlet-catalog-audit.json; a board-api /inbox note fires only
when the set changes (deduped).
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

def basename_collisions():
    """Repo-internal check mirroring container-quadlet-converge: the
    playbook fileglobs stacks/<host> (depth<=2, *.container/*.network/
    *.volume) minus quadlet_spec_only_dirs and flattens to basename dest
    ~/.config/containers/systemd/<name>. Two repo files with the same
    basename race in the copy loop — the loser is silently shadowed
    (OPS-2145: flat stacks/idc03/<svc>.container vs <svc>/<svc>.container).
    quadlet_spec_only_dirs is read from the playbook vars when PyYAML is
    available; on parse failure every stacks file counts as deployable."""
    spec = {}
    try:
        import yaml
        pb = yaml.safe_load(
            (REPO / "ansible/playbooks/container-quadlet-converge.yml")
            .read_text())
        spec = pb[0]["vars"]["quadlet_spec_only_dirs"]
    except Exception:
        pass
    quadlet_suffixes = {".container", ".network", ".volume"}
    out = []
    for host in HOSTS:
        root = REPO / "stacks" / host
        if not root.is_dir():
            continue
        specdirs = set(spec.get(host) or [])
        groups = {}
        for p in sorted(root.rglob("*")):
            if not p.is_file() or ".git" in p.parts:
                continue
            rel = p.relative_to(root)
            if len(rel.parts) > 2 or p.suffix not in quadlet_suffixes:
                continue
            if len(rel.parts) == 2 and rel.parts[0] in specdirs:
                continue
            groups.setdefault(p.name, []).append(rel.as_posix())
        for name, paths in sorted(groups.items()):
            if len(paths) > 1:
                out.append(f"stacks/{host}/ {name}: " + " vs ".join(paths))
    return out

def mirror_divergence(idx):
    """Repo-internal check: every ansible/files/<host>/**/*.container that
    has a stacks/ canonical (host dir or shared services/) must match it.
    ansible/files is the container-quadlet-converge deploy source — a
    silent disagreement means the next converge run overwrites live with
    the stale side (OPS-2071: OPS-1929 reconstructions vs OPS-1935
    live-extracted canonicals on idc03 trade-api/yomi-api/mddb/mddb-cms).
    Hosts whose quadlet exists ONLY under ansible/files are skipped —
    there the ansible copy is the single canonical, nothing to diverge
    from. Cross-host stacks copies are not canon for this host."""
    out = []
    for af in sorted(REPO.glob("ansible/files/*/**/*.container")):
        rel = af.relative_to(REPO)
        host = rel.parts[2]
        name = af.name[:-len(".container")]
        canon = None
        for pref in (f"stacks/{host}/", "stacks/services/"):
            m = [c for c in idx.get(name, []) if c.startswith(pref)]
            if m:
                canon = sorted(m, key=len)[0]
                break
        if not canon:
            continue
        try:
            if norm(af.read_text()) != norm((REPO / canon).read_text()):
                out.append(f"{rel.as_posix()} != {canon}")
        except Exception:
            continue
    return out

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

    mirror = mirror_divergence(idx)
    coll = basename_collisions()
    report["__repo_mirror__"] = {"MIRROR-DIVERGED": mirror}
    report["__repo_collisions__"] = {"COLLISION": coll}

    if as_json:
        print(json.dumps(report, indent=2)); return 0

    print(f"quadlet-catalog-audit {__import__('datetime').datetime.now().isoformat(timespec='seconds')}")
    total_u = total_d = 0
    for h, v in report.items():
        if h in ("__repo_mirror__", "__repo_collisions__"):
            continue
        if "ERROR" in v:
            print(f"  {h}: SSH ERROR {v['ERROR']}"); continue
        total_u += len(v["UNKNOWN"]); total_d += len(v["DRIFT"])
        print(f"  {h}: match={len(v['MATCH'])} drift={len(v['DRIFT'])} UNKNOWN={len(v['UNKNOWN'])}")
        for t in v["UNKNOWN"]: print(f"      ? {t}")
        for t in v["DRIFT"]:   print(f"      ~ {t}")
    print(f"TOTAL unknown={total_u} drift={total_d} mirror-diverged={len(mirror)} collisions={len(coll)}")
    for t in mirror: print(f"      ! {t}")
    for t in coll:   print(f"      # {t}")

    # deduped inbox note on UNKNOWN/MIRROR/COLLISION set change
    sig = {h: sorted(v.get("UNKNOWN", [])) for h, v in report.items()
           if isinstance(v, dict)
           and h not in ("__repo_mirror__", "__repo_collisions__")}
    sig = {h: s for h, s in sig.items() if s}
    msig = sorted(mirror)
    csig = sorted(coll)
    prev = {}
    prev_mirror = []
    prev_coll = []
    if STATE.exists():
        try:
            _prev = json.loads(STATE.read_text())
            prev = _prev.get("unknown", {})
            prev_mirror = _prev.get("mirror", [])
            prev_coll = _prev.get("collisions", [])
        except Exception: pass
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"unknown": sig, "mirror": msig,
                                 "collisions": csig,
                                 "at": __import__('datetime').datetime.now().isoformat()}, indent=2))
    lines = []
    if sig != prev:
        lines.append(f"quadlet-catalog-audit: UNKNOWN set changed ({sum(len(s) for s in sig.values())} total)")
        for h, s in sig.items(): lines.append(f"  {h}: {', '.join(s)}")
    if msig != prev_mirror:
        lines.append(f"quadlet-catalog-audit: MIRROR-DIVERGED set changed ({len(msig)} total)")
        for t in msig: lines.append(f"  {t}")
    if csig != prev_coll:
        lines.append(f"quadlet-catalog-audit: BASENAME-COLLISION set changed ({len(csig)} total)")
        for t in csig: lines.append(f"  {t}")
    if lines:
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
