#!/usr/bin/env python3
"""host-config-drift-report.py — classify host-config-census raw JSON.

Card host-config-drift-audit-phase3 (AUD-1874). Reads
reports/host-config-drift/raw/<host>.json (written by
ansible/playbooks/host-config-census.yml), diffs each surface against
repo declarations, and writes:

  reports/host-config-drift/<host>.json   per-host verdict + findings
  reports/host-config-drift/summary.md    fleet matrix + finding list

Surfaces and their declared baselines:

  shell_rc   customized = differs from /etc/skel (collector-computed
             diff_vs_skel). Codify candidate = customized AND the host
             has an ansible/files/<host>/ home AND no codified copy of
             the same sha256 already exists under it. Identical-to-skel
             files need nothing (skel is the baseline).
  packages   report-only. Declared-ish = name appears in the repo
             corpus (ansible/, docs/ssot/, scripts/) or in the parsed
             common_packages/common_ubuntu_packages lists. Drift flag =
             apt-mark manual package absent from both.
  ssh_keys   declared universe = default pubkey (*.pub, prefer
             id_ed25519 then id_cascade) of every reachable host in the
             census — the ssh-mesh-sync.sh model (mesh membership from
             ssot.host-capacity.yml hosts:). authorized_keys lines are
             classified mesh:<host> | self | undeclared; mesh keys the
             host is missing are reported too.
  firewall   ssot.security.<host>.yml posture file: presence, declared
             tool vs observed active tool, inbound_default vs
             /etc/default/ufw, funnel-on-vs-declared. Deep rule diff is
             audit-security.py's job — this records actual state.
  cron       any crontab/cron.d content is flagged; entries whose
             command basename never appears in the repo corpus are
             'undeclared'. systemd timers own fleet scheduling.
  logrotate  every /etc/logrotate.d entry name is grepped against
             ansible/ — declared (with referencing paths) or straggler.

Usage:
  host-config-drift-report.py --dir reports/host-config-drift \
      --repo /path/to/repo [--hosts idc03,tony-dell]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
CORPUS_EXTS = {".yml", ".yaml", ".md", ".py", ".sh", ".txt", ".json",
               ".cfg", ".conf", ".service", ".timer", ".desktop"}
CORPUS_MAX_FILE = 400_000

# Shell-rc files deliberately NOT codified into ansible/files/<host>/,
# host -> {filename: reason}. These stay 'codify_candidate' in the
# per-host JSON but get an explicit exclusion finding instead of an
# implicit gap.
CODIFY_EXCLUDE = {
    "tony-omen": {
        ".bashrc": "contains a commented-out real Anthropic API key "
                   "(sk-ant-api03-...) — codifying would commit the "
                   "secret to git; rotate + strip on host instead",
    },
}


# ------------------------------------------------------------------ repo

def build_corpus(repo: Path) -> tuple[str, dict[str, str]]:
    """Concatenated text of managed config + per-file map for ref lookup.

    Returns (corpus_text, {basename -> [repo-relpaths containing it]}).
    The basename map is only built for names we actually look up later —
    here we return the raw file list instead; callers grep per need.
    """
    parts: list[str] = []
    files: list[Path] = []
    for sub in ("ansible", "docs/ssot", "scripts/ops", "scripts/board",
                "systemd"):
        root = repo / sub
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() not in CORPUS_EXTS:
                    continue
                try:
                    if p.stat().st_size > CORPUS_MAX_FILE:
                        continue
                    txt = p.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                files.append(p)
                parts.append(txt)
    return "\n".join(parts), {str(p.relative_to(repo)): p for p in files}


def declared_packages(repo: Path) -> set[str]:
    """Explicit package lists from group_vars + host_vars."""
    names: set[str] = set()
    for rel in ("ansible/inventory/group_vars/all/main.yml",):
        p = repo / rel
        if not p.exists():
            continue
        try:
            data = yaml.safe_load(p.read_text()) or {}
        except yaml.YAMLError:
            continue
        for key in ("common_packages", "common_ubuntu_packages"):
            for item in data.get(key) or []:
                if isinstance(item, str):
                    names.add(item.split(":")[0])
    # host_vars package-ish keys
    hv = repo / "ansible/inventory/host_vars"
    if hv.is_dir():
        for p in hv.rglob("*.yml"):
            try:
                data = yaml.safe_load(p.read_text()) or {}
            except yaml.YAMLError:
                continue
            if not isinstance(data, dict):
                continue
            for key, val in data.items():
                if "package" in key.lower() and isinstance(val, list):
                    for item in val:
                        if isinstance(item, str):
                            names.add(item.split(":")[0])
    return names


def mesh_hosts(repo: Path) -> list[str]:
    """ssh-mesh-sync.sh membership: ssot.host-capacity.yml hosts: keys,
    underscore -> dash (michael-ha is not in the hosts: map)."""
    p = repo / "docs/ssot/infrastructure/ssot.host-capacity.yml"
    try:
        data = yaml.safe_load(p.read_text()) or {}
    except yaml.YAMLError:
        return []
    return sorted(str(k).replace("_", "-")
                  for k in (data.get("hosts") or {}).keys())


def default_identity(host_doc: dict) -> str | None:
    """ssh-mesh-sync.sh picks the first of id_ed25519 / id_cascade .pub;
    fall back to alphabetical for hosts with neither."""
    idents = (host_doc.get("ssh_keys") or {}).get("host_identities") or {}
    for pref in ("id_ed25519.pub", "id_cascade.pub"):
        if pref in idents:
            return idents[pref]["fingerprint"]
    if idents:
        return idents[sorted(idents)[0]]["fingerprint"]
    return None


def in_corpus(corpus: str, name: str) -> bool:
    if not name:
        return False
    if name in corpus:
        # boundary refine — cheap because plain `in` already filtered
        return re.search(r"(?<![\w.+-])" + re.escape(name)
                         + r"(?![\w.+-])", corpus) is not None
    return False


def ansible_file_texts(repo: Path) -> dict[str, str]:
    """relpath -> text for every ansible/ file (bounded size)."""
    out: dict[str, str] = {}
    root = repo / "ansible"
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                if p.stat().st_size > CORPUS_MAX_FILE:
                    continue
                out[str(p.relative_to(repo))] = p.read_text(
                    encoding="utf-8", errors="replace")
            except OSError:
                continue
    return out


def files_referencing(texts: dict[str, str], needle: str,
                      limit: int = 6) -> list[str]:
    hits = []
    for rel, txt in texts.items():
        if needle in txt:
            hits.append(rel)
            if len(hits) >= limit:
                return hits
    return hits


def ansible_files_sha(repo: Path, host: str) -> dict[str, str]:
    """sha256 of every regular file under ansible/files/<host>/."""
    root = repo / "ansible" / "files" / host
    out = {}
    if not root.is_dir():
        return out
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                out[hashlib.sha256(p.read_bytes()).hexdigest()] = \
                    str(p.relative_to(repo))
            except OSError:
                continue
    return out


# ------------------------------------------------------------- surfaces

def analyze_shell_rc(doc: dict, repo: Path) -> dict:
    home = (doc.get("shell_rc") or {}).get("home") or doc.get("home")
    files = (doc.get("shell_rc") or {}).get("files") or {}
    codify_sha = ansible_files_sha(repo, doc.get("host", ""))
    per_file = {}
    candidates = []
    for name, st in files.items():
        if not isinstance(st, dict):
            continue
        entry = {"exists": bool(st.get("exists")),
                 "size": st.get("size"), "mode": st.get("mode"),
                 "sha256": st.get("sha256")}
        if not st.get("exists"):
            per_file[name] = entry
            continue
        diff = st.get("diff_vs_skel") or {}
        customized = diff.get("identical") is False or (
            diff.get("identical") is None
            and not (st.get("skel") or {}).get("exists"))
        entry.update({
            "customized": customized,
            "added_lines": diff.get("added_lines"),
            "removed_lines": diff.get("removed_lines"),
            "added_line_text": diff.get("added_line_text"),
        })
        if st.get("sha256") in codify_sha:
            entry["codified_as"] = codify_sha[st["sha256"]]
        elif customized:
            entry["codify_candidate"] = True
            candidates.append(name)
        per_file[name] = entry
    other = (doc.get("shell_rc") or {}).get("other_homes") or {}
    return {"home": home, "files": per_file,
            "other_homes": {h: sorted(v) for h, v in other.items()},
            "etc_profile_d": (doc.get("shell_rc") or {})
            .get("etc_profile_d"),
            "codify_candidates": candidates}


def analyze_packages(doc: dict, corpus: str, declared: set[str]) -> dict:
    pkg = doc.get("packages") or {}
    if "error" in pkg:
        return {"error": pkg["error"]}
    manual = pkg.get("apt_mark_showmanual") or []
    manual_undeclared = [m for m in manual
                         if m not in declared
                         and not in_corpus(corpus, m)]
    pipx = pkg.get("pipx") or []
    pip = pkg.get("pip") or {}
    return {
        "dpkg_count": pkg.get("dpkg_count"),
        "dpkg_sha256": pkg.get("dpkg_sha256"),
        "apt_mark_manual_count": pkg.get("apt_mark_showmanual_count"),
        "apt_mark_auto_count": pkg.get("apt_mark_showauto_count"),
        "manual_not_declared_count": len(manual_undeclared),
        "manual_not_declared": manual_undeclared[:200],
        "pipx": pipx,
        "pip_user_count": len(pip.get("pip_user") or []),
        "pip_all_count": len(pip.get("pip_all") or []),
        "note": "report-only — no package state was or will be changed",
    }


def analyze_ssh_keys(doc: dict, docs: dict[str, dict],
                     corpus: str) -> dict:
    sk = doc.get("ssh_keys") or {}
    if "error" in sk:
        return {"error": sk["error"]}
    host = doc.get("host")
    home = doc.get("home") or ""
    own_fps = {v["fingerprint"]
               for v in (sk.get("host_identities") or {}).values()}
    # universe: default identity fingerprint -> mesh host name
    universe: dict[str, str] = {}
    for h, d in docs.items():
        fp = default_identity(d)
        if fp:
            universe[fp] = h
    per_file = []
    all_fps: set[str] = set()
    for f in sk.get("authorized_keys_files") or []:
        keys = []
        undeclared = []
        for k in f.get("keys") or []:
            fp = k.get("fingerprint")
            if not fp:
                continue
            all_fps.add(fp)
            if fp in universe:
                cls = f"mesh:{universe[fp]}"
            elif fp in own_fps:
                cls = "self"
            else:
                cls = "undeclared"
                undeclared.append({"fingerprint": fp, "type": k.get("type"),
                                   "comment": k.get("comment"),
                                   "options": k.get("options")})
            keys.append({"fingerprint": fp, "type": k.get("type"),
                         "comment": k.get("comment"),
                         "class": cls})
        per_file.append({"path": f.get("path"), "owner": f.get("owner"),
                         "lines": f.get("lines"), "keys": keys,
                         "undeclared": undeclared})
    missing_mesh = sorted(h for fp, h in universe.items()
                          if h != host and fp not in all_fps)
    return {"files": per_file,
            "host_identities": sk.get("host_identities"),
            "mesh_universe_size": len(universe),
            "undeclared_total": sum(len(f["undeclared"]) for f in per_file),
            "missing_mesh_keys": missing_mesh}


def analyze_firewall(doc: dict, repo: Path) -> dict:
    fw = doc.get("firewall") or {}
    if "error" in fw:
        return {"error": fw["error"]}
    host = doc.get("host")
    posture_path = repo / "docs/ssot/infrastructure" \
        / f"ssot.security.{host}.yml"
    posture = None
    if posture_path.exists():
        try:
            posture = yaml.safe_load(posture_path.read_text()) or {}
        except yaml.YAMLError as e:
            posture = {"_parse_error": str(e)}
    out = {
        "posture_file": ("docs/ssot/infrastructure/"
                         f"ssot.security.{host}.yml"
                         if posture_path.exists() else None),
        "posture_missing": posture is None,
        "tools": {k: bool(v) for k, v in (fw.get("tools") or {}).items()},
        "units": fw.get("units"),
        "ufw_enabled": (fw.get("ufw_conf") or {}).get("ENABLED"),
        "ufw_default_input": (fw.get("ufw_default") or {})
        .get("DEFAULT_INPUT_POLICY"),
        "ufw_status": (fw.get("ufw_status") or {}).get("text"),
        "ufw_status_rc": (fw.get("ufw_status") or {}).get("rc"),
        "nft_ruleset": {k: v for k, v in (fw.get("nft") or {}).items()
                        if k != "head"} if fw.get("nft") else None,
        "iptables_save": {k: v for k, v in (fw.get("iptables") or {}).items()
                          if k != "head"} if fw.get("iptables") else None,
        "tailscale_serve": fw.get("tailscale_serve"),
        "tailscale_funnel": fw.get("tailscale_funnel"),
    }
    findings = []
    if posture is None:
        findings.append("no ssot.security.<host>.yml posture file")
    else:
        decl_tool = ((posture.get("firewall") or {}).get("tool") or "")
        obs_tools = [t for t, present in out["tools"].items() if present]
        active = [u for u, s in (out["units"] or {}).items()
                  if s.get("active") == "active"]
        out["posture_tool"] = decl_tool
        out["observed_active_units"] = active
        if decl_tool == "ufw" and "ufw.service" not in active:
            findings.append("posture declares ufw but ufw.service not active")
        decl_in = ((posture.get("firewall") or {})
                   .get("inbound_default") or "")
        if decl_in == "deny" and out["ufw_default_input"] not in (
                None, "DROP", "deny"):
            findings.append(
                f"posture inbound_default=deny but ufw "
                f"DEFAULT_INPUT_POLICY={out['ufw_default_input']}")
        decl_funnel = (posture.get("tailscale") or {}).get("funnel") or []
        funnel_txt = (out["tailscale_funnel"] or "").lower()
        if not decl_funnel and "funnel on" in funnel_txt:
            findings.append("tailscale funnel ON but posture declares none")
    out["findings"] = findings
    return out


def analyze_cron(doc: dict, corpus: str) -> dict:
    cron = doc.get("cron") or {}
    if "error" in cron:
        return {"error": cron["error"]}
    entries = []
    cron_d_owners = cron.get("cron_d_pkg_owner") or {}
    for user, txt in (cron.get("user_crontabs") or {}).items():
        entries.append({"kind": "user_crontab", "owner": user,
                        "content": txt, "pkg_owner": None})
    for name, txt in (cron.get("cron_d") or {}).items():
        entries.append({"kind": "cron.d", "name": name, "content": txt,
                        "pkg_owner": cron_d_owners.get(f"/etc/cron.d/{name}")})
    undeclared = []
    for e in entries:
        txt = e.get("content") or ""
        # command-ish tokens: last field group of each non-comment line
        toks = set()
        for line in txt.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            # strip schedule prefix (5 fields) for user crontabs;
            # cron.d adds a user field — take tokens after position 5/6
            for t in parts[5:] + parts[6:]:
                base = os.path.basename(t.rstrip(";,&|))}>"))
                if base and base not in ("*", "-", "/bin/sh", "sh",
                                         "run-parts"):
                    toks.add(base)
        hit = [t for t in sorted(toks) if in_corpus(corpus, t)]
        e["command_tokens"] = sorted(toks)
        e["repo_referenced_tokens"] = hit
        # package-owned cron.d files are stock; user crontabs are always
        # host-local — only flag when no repo reference AND no pkg owner
        if toks and not hit and not e.get("pkg_owner"):
            undeclared.append({"kind": e["kind"],
                               "owner": e.get("owner") or e.get("name"),
                               "tokens": sorted(toks)})
    return {"user_crontabs": sorted((cron.get("user_crontabs") or {}).keys()),
            "etc_crontab": cron.get("etc_crontab"),
            "cron_d": sorted((cron.get("cron_d") or {}).keys()),
            "run_parts": cron.get("run_parts"),
            "anacrontab": cron.get("anacrontab"),
            "entries": entries,
            "undeclared_entries": undeclared,
            "note": "systemd timers own fleet scheduling (ssot.jobs.yml) — "
                    "any cron entry duplicating a timer is drift"}


def analyze_logrotate(doc: dict, ansible_texts: dict[str, str]) -> dict:
    lr = doc.get("logrotate") or {}
    if "error" in lr:
        return {"error": lr["error"]}
    entries = lr.get("entries") or {}
    owners = lr.get("pkg_owner") or {}
    per = {}
    stragglers = []
    for name, st in entries.items():
        refs = files_referencing(ansible_texts, name)
        owner = owners.get(f"/etc/logrotate.d/{name}")
        # also accept content-declared names (e.g. 'ansible-audit' inside
        # a playbook that writes /etc/logrotate.d/ansible-audit)
        kind = ("ansible" if refs else
                "package" if owner else "straggler")
        per[name] = {"size": st.get("size"), "sha256": st.get("sha256"),
                     "kind": kind, "pkg_owner": owner,
                     "declared_in": refs}
        if kind == "straggler":
            stragglers.append(name)
    return {"entries": per, "stragglers": stragglers,
            "kinds": {k: sum(1 for v in per.values() if v["kind"] == k)
                      for k in ("ansible", "package", "straggler")},
            "conf_head": lr.get("logrotate_conf_head")}


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", type=Path, required=True,
                    help="reports/host-config-drift dir (raw/ inside)")
    ap.add_argument("--repo", type=Path, default=REPO)
    ap.add_argument("--hosts", default="",
                    help="comma-separated subset (default: all raw/*.json)")
    args = ap.parse_args()

    repo = args.repo.resolve()
    raw_dir = args.dir / "raw"
    if not raw_dir.is_dir():
        print(f"no raw dir: {raw_dir}", file=sys.stderr)
        return 2

    wanted = {h.strip() for h in args.hosts.split(",") if h.strip()}
    docs: dict[str, dict] = {}
    for p in sorted(raw_dir.glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            d = json.loads(p.read_text())
        except json.JSONDecodeError as e:
            print(f"skip {p.name}: {e}", file=sys.stderr)
            continue
        host = d.get("host") or p.stem
        docs[host] = d
    if wanted:
        docs = {h: d for h, d in docs.items() if h in wanted}

    print("building repo corpus...", file=sys.stderr)
    corpus, _ = build_corpus(repo)
    ansible_texts = ansible_file_texts(repo)
    declared_pkgs = declared_packages(repo)
    mesh = mesh_hosts(repo)
    print(f"corpus {len(corpus)/1e6:.1f}MB, declared pkgs "
          f"{len(declared_pkgs)}, mesh {mesh}", file=sys.stderr)

    args.dir.mkdir(parents=True, exist_ok=True)
    summary_rows = []
    all_findings: list[str] = []
    for host in sorted(docs):
        doc = docs[host]
        if doc.get("unreachable") or doc.get("error"):
            analyzed = {"host": host, "unreachable": True,
                        "error": doc.get("error")}
        else:
            analyzed = {
                "host": host,
                "at": doc.get("at"),
                "collector_euid": doc.get("euid"),
                "os": doc.get("os"),
                "mesh_member": host in mesh,
                "shell_rc": analyze_shell_rc(doc, repo),
                "packages": analyze_packages(doc, corpus, declared_pkgs),
                "ssh_keys": analyze_ssh_keys(doc, docs, corpus),
                "firewall": analyze_firewall(doc, repo),
                "cron": analyze_cron(doc, corpus),
                "logrotate": analyze_logrotate(doc, ansible_texts),
            }
        out = args.dir / f"{host}.json"
        out.write_text(json.dumps(analyzed, indent=1, sort_keys=True) + "\n")

        # summary row
        def cnt(x):
            return "-" if x is None else str(x)
        fw = analyzed.get("firewall") or {}
        pk = analyzed.get("packages") or {}
        sk = analyzed.get("shell_rc") or {}
        cr = analyzed.get("cron") or {}
        lr = analyzed.get("logrotate") or {}
        ss = analyzed.get("ssh_keys") or {}
        row = {
            "host": host,
            "ok": not analyzed.get("unreachable"),
            "shell_custom": [f for f, v in (sk.get("files") or {}).items()
                             if isinstance(v, dict)
                             and v.get("customized")],
            "shell_codified": sorted(
                f for f, v in (sk.get("files") or {}).items()
                if isinstance(v, dict) and v.get("codified_as")),
            "shell_codify": sk.get("codify_candidates") or [],
            "manual_pkgs_undeclared": pk.get("manual_not_declared_count"),
            "ssh_undeclared": ss.get("undeclared_total"),
            "fw_posture": ("missing" if fw.get("posture_missing")
                           else "declared"),
            "fw_findings": len(fw.get("findings") or []),
            "cron_entries": len(cr.get("entries") or []),
            "cron_undeclared": len(cr.get("undeclared_entries") or []),
            "lr_stragglers": lr.get("stragglers") or [],
        }
        summary_rows.append(row)
        for f in (fw.get("findings") or []):
            all_findings.append(f"{host} firewall: {f}")
        for s in (lr.get("stragglers") or []):
            all_findings.append(f"{host} logrotate straggler: {s}")
        for u in (cr.get("undeclared_entries") or []):
            all_findings.append(
                f"{host} cron undeclared: {u.get('owner')} "
                f"{u.get('tokens')}")
        if ss.get("undeclared_total"):
            all_findings.append(
                f"{host} ssh_keys: {ss['undeclared_total']} undeclared "
                f"authorized_keys entr(ies)")
        if pk.get("manual_not_declared_count"):
            all_findings.append(
                f"{host} packages: {pk['manual_not_declared_count']} "
                f"manual pkgs not in repo corpus")
        if sk.get("codify_candidates"):
            all_findings.append(
                f"{host} shell_rc codify candidates: "
                f"{sk['codify_candidates']}")
        for fname, reason in (CODIFY_EXCLUDE.get(host) or {}).items():
            all_findings.append(
                f"{host} shell_rc {fname} NOT codified: {reason}")

    # summary.md
    lines = ["# Host-config drift census — summary",
             f"generated {datetime.now().astimezone().isoformat(timespec='seconds')} "
             f"by scripts/ops/host-config-drift-report.py",
             "",
             "| host | shell custom | codified | codify cand | "
             "manual pkgs !decl | ssh undecl | fw posture | fw findings | "
             "cron entries | cron !decl | logrotate strays |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in summary_rows:
        lines.append(
            f"| {r['host']} | {','.join(r['shell_custom']) or '-'} | "
            f"{','.join(r['shell_codified']) or '-'} | "
            f"{','.join(r['shell_codify']) or '-'} | "
            f"{cnt(r['manual_pkgs_undeclared'])} | "
            f"{cnt(r['ssh_undeclared'])} | {r['fw_posture']} | "
            f"{r['fw_findings']} | {r['cron_entries']} | "
            f"{r['cron_undeclared']} | "
            f"{','.join(r['lr_stragglers']) or '-'} |")
    lines += ["", "## Findings", ""]
    lines += [f"- {f}" for f in all_findings] or ["- none"]
    (args.dir / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
