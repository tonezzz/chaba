#!/usr/bin/env python3
"""ssot-inventory-parity — drift gate between ansible/inventory/hosts.yml
and the docs/ssot host declarations (card ansible-ssot-parity-loader-gates).

ansible/inventory/hosts.yml is the hand-maintained transport layer
(tailnet IPs, ansible_user, intent groups); docs/ssot/**/*.yml is the
declared truth. Playbooks bridge them at runtime through the canonical
inventory->SSOT key maps in ansible/inventory/group_vars/all/main.yml
(`ssot_key_map` -> ssot.audit.hosts.yml, `sw_key_map` ->
ssot.host-software.yml). Until this gate existed nothing asserted the
two sides agree — purpose groups (opencode_hosts, systemd_governed, ...)
hand-mirrored SSOT declarations with no parity check.

Checks (exit nonzero on any FAIL):

  a) every non-disabled inventory host resolves to a `hosts:` block in
     ssot.audit.hosts.yml via the canonical key map, and host-roles.yml
     keys stay inside the inventory host set;
  b) every ssot.audit.hosts.yml `hosts:` entry that is not retired appears
     in the inventory (INVENTORY_EXEMPT lists the declared exceptions);
  c) every `*_key_map` value used by group_vars or playbooks resolves to a
     real key in its target SSOT file's `hosts:` map.

Phase-3 purpose-group checks are WARN-only (report, never fail): group
membership carries intent comments and is not auto-edited.

Usage:
    python3 scripts/ansible/ssot-inventory-parity.py [--repo ROOT]
        [--strict-purpose] [--json]
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
ANSIBLE_DIR = "ansible"
SSOT_DIR = "docs/ssot/infrastructure"

# ---------------------------------------------------------------------------
# Canonical key-map bindings: map var name -> target SSOT file. Both the
# current names and the pre-dedup aliases are recognised so the gate keeps
# working on branches that still carry playbook-local copies.
# ---------------------------------------------------------------------------
MAP_TARGETS = {
    "ssot_key_map": "ssot.audit.hosts.yml",
    "ssot_audit_key_map": "ssot.audit.hosts.yml",
    "audit_key_map": "ssot.audit.hosts.yml",
    "sw_key_map": "ssot.host-software.yml",
    "ssot_sw_key_map": "ssot.host-software.yml",
    "host_software_key_map": "ssot.host-software.yml",
    "jobs_key_map": "ssot.jobs.yml",
    "ssot_jobs_key_map": "ssot.jobs.yml",
    "roles_key_map": "ssot.host-roles.yml",
    "ssot_roles_key_map": "ssot.host-roles.yml",
    "systemd_key_map": "ssot.systemd-governance.yml",
    "ssot_systemd_key_map": "ssot.systemd-governance.yml",
    "sshd_key_map": "ssot.sshd-hardening.yml",
    "ssot_sshd_key_map": "ssot.sshd-hardening.yml",
    "ollama_key_map": "ssot.ollama-models.yml",
    "ssot_ollama_key_map": "ssot.ollama-models.yml",
}

# Audit-SSOT keys allowed to have no inventory entry. Everything else in
# ssot.audit.hosts.yml `hosts:` must resolve to an inventory host (directly
# or through the inverse of the canonical key map).
INVENTORY_EXEMPT = {
    "michael-ha": "HAOS appliance — not ansible-managed (no ssh "
                  "inventory stanza); audited via HA MCP/health checks",
}

# Purpose-group -> declaration binding for the phase-3 checks. Each entry
# names the SSOT file (or special source) the group mirrors.
PUPROSE_GROUP_CHECKS = {
    "opencode_hosts": {"kind": "sw_capability", "cap": "opencode"},
    "devin_cli_hosts": {"kind": "sw_capability", "cap": "devin_cli"},
    "devin_desktop_hosts": {"kind": "group_mirror", "group": "ubuntu_desktops",
                            "cap": "devin_desktop"},
    "openchamber_hosts": {"kind": "audit_service", "service": "openchamber.service"},
    "systemd_governed": {"kind": "ssot_hosts", "file": "ssot.systemd-governance.yml"},
    "sshd_managed": {"kind": "sshd_managed"},
    "ollama_hosts": {"kind": "ollama"},
    "ollama_managed": {"kind": "ollama"},
    "ollama_remote": {"kind": "ollama_remote"},
    "wifi_clients": {"kind": "wifi_profiles"},
    "restic_backup": {"kind": "audit_service", "service": "fleet-restic-backup.timer"},
}


def _load_yaml(path: Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _finding(findings, severity, check, subject, detail):
    findings.append({"severity": severity, "check": check,
                     "subject": subject, "detail": detail})


# ---------------------------------------------------------------------------
# Inventory model
# ---------------------------------------------------------------------------

def parse_inventory(path: Path):
    """Return (groups, host_entries).

    groups: {group_name: set(hostnames)} — every group defined in the file,
    children resolved by name against the top-level group table (the file's
    convention: `all.children` and `*.children` entries are `{}` name refs).
    host_entries: {hostname: merged host-var dict} across all groups.
    """
    doc = _load_yaml(path)
    doc = doc if isinstance(doc, dict) else {}

    defs = {}
    for key, val in doc.items():
        if isinstance(val, dict):
            defs[key] = val

    # groups declared inline under `all.children` (session_capture,
    # opencode_hosts, ...) are not top-level keys — fold them into the
    # group table so children name-refs resolve.
    allnode = doc.get("all") or {}
    for cname, cnode in (allnode.get("children") or {}).items():
        if cname not in defs and isinstance(cnode, dict):
            defs[cname] = cnode
        # inline grandchildren (e.g. all.children.workstations.children.*)
        for gname, gnode in ((cnode or {}).get("children") or {}).items():
            if gname not in defs and isinstance(gnode, dict):
                defs[gname] = gnode

    groups = {}

    def members(name, seen):
        if name in seen or name not in defs:
            return set()
        seen = seen | {name}
        node = defs.get(name) or {}
        out = set((node.get("hosts") or {}).keys())
        for child in (node.get("children") or {}):
            out |= members(child, seen)
        return out

    for name in defs:
        groups[name] = members(name, set())

    host_entries = {}
    for node in defs.values():
        for h, hvars in (node.get("hosts") or {}).items():
            if isinstance(hvars, dict):
                host_entries.setdefault(h, {}).update(hvars)

    return groups, host_entries, defs


def managed_hosts(groups, host_entries):
    """Non-disabled inventory hosts: everything minus the `disabled` group
    and any host carrying `enabled: false`."""
    disabled = set(groups.get("disabled", set()))
    for h, hv in host_entries.items():
        if hv.get("enabled") is False:
            disabled.add(h)
    universe = set()
    for hs in groups.values():
        universe |= hs
    return universe - disabled, universe, disabled


# ---------------------------------------------------------------------------
# Key-map collection (group_vars + playbooks)
# ---------------------------------------------------------------------------

def collect_key_maps(repo: Path):
    """Yield (origin, var_name, {inv_name: ssot_key}) for every var whose
    name is a known `*_key_map` binding — from inventory/group_vars/*.yml
    and ansible/playbooks/*.yml (play/task vars blocks)."""
    maps = []

    def scan_doc(doc, origin):
        if not isinstance(doc, dict):
            return
        # play-level `vars:` blocks and bare top-level dicts
        candidates = []
        if isinstance(doc.get("vars"), dict):
            candidates.append(doc["vars"])
        candidates.append(doc)
        for cand in candidates:
            for k, v in cand.items():
                if isinstance(v, dict) and k in MAP_TARGETS:
                    maps.append((origin, k, v))

    gv_dir = repo / ANSIBLE_DIR / "inventory" / "group_vars"
    if gv_dir.is_dir():
        # rglob: the canonical ssot_key_map lives in the directory form
        # group_vars/all/main.yml — a top-level *.yml glob misses it and
        # every inventory->audit resolution silently falls back to
        # identity (2026-12-19 ansible-audit-board inv-to-audit /
        # audit-to-inv FAILs on tony-macbook->macbook).
        for f in sorted(gv_dir.rglob("*.yml")):
            try:
                scan_doc(_load_yaml(f),
                         f"group_vars/{f.relative_to(gv_dir)}")
            except yaml.YAMLError:
                continue

    pb_dir = repo / ANSIBLE_DIR / "playbooks"
    if pb_dir.is_dir():
        for f in sorted(pb_dir.glob("*.yml")):
            try:
                doc = _load_yaml(f)
            except yaml.YAMLError:
                continue
            plays = doc if isinstance(doc, list) else [doc]
            for play in plays:
                if isinstance(play, dict):
                    scan_doc(play, f"playbooks/{f.name}")
    return maps


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_inventory_to_ssot(repo: Path, findings):
    inv_path = repo / ANSIBLE_DIR / "inventory" / "hosts.yml"
    audit = _load_yaml(repo / SSOT_DIR / "ssot.audit.hosts.yml")
    roles = _load_yaml(repo / SSOT_DIR / "ssot.host-roles.yml")
    audit_hosts = audit.get("hosts") or {}
    roles_hosts = roles.get("hosts") or {}

    groups, host_entries, _ = parse_inventory(inv_path)
    managed, universe, _ = managed_hosts(groups, host_entries)

    # canonical audit map: prefer group_vars declaration, fall back to any
    # playbook-local copy (pre-dedup branches).
    audit_map = {}
    for origin, name, m in collect_key_maps(repo):
        if MAP_TARGETS.get(name) == "ssot.audit.hosts.yml":
            audit_map = m  # last wins; identical by contract

    inv_to_audit = {h: audit_map.get(h, h) for h in managed}

    for h in sorted(managed):
        key = inv_to_audit[h]
        if key not in audit_hosts:
            _finding(findings, "FAIL", "inv-to-audit", h,
                     f"inventory host resolves to ssot.audit.hosts.yml key "
                     f"'{key}' which has no hosts: block")
        else:
            _finding(findings, "OK", "inv-to-audit", h,
                     f"-> audit key '{key}'")

    # host-roles: keys are inventory names (no map). Every declared block
    # must name a real inventory host, and managed hosts with a block are
    # consistent by construction — flag stale keys only.
    for k in sorted(roles_hosts):
        if k not in universe:
            _finding(findings, "FAIL", "host-roles", k,
                     "ssot.host-roles.yml hosts: key is not an inventory "
                     "host (stale or renamed)")
        else:
            _finding(findings, "OK", "host-roles", k,
                     "inventory host")

    # reverse direction: audit hosts -> inventory
    audit_to_inv = {v: k for k, v in audit_map.items()}
    for k, block in sorted(audit_hosts.items()):
        if not isinstance(block, dict):
            continue
        if block.get("retired"):
            _finding(findings, "OK", "audit-to-inv", k,
                     "retired — exempt")
            continue
        inv_name = audit_to_inv.get(k, k)
        if inv_name in universe:
            _finding(findings, "OK", "audit-to-inv", k,
                     f"-> inventory '{inv_name}'")
        elif k in INVENTORY_EXEMPT:
            _finding(findings, "OK", "audit-to-inv", k,
                     f"exempt: {INVENTORY_EXEMPT[k]}")
        else:
            _finding(findings, "FAIL", "audit-to-inv", k,
                     f"ssot.audit.hosts.yml host has no inventory entry "
                     f"(expected '{inv_name}') and is not in "
                     f"INVENTORY_EXEMPT")

    return groups, host_entries, audit_map, audit_hosts


def check_key_maps(repo: Path, universe, findings):
    cache = {}

    def ssot_hosts(fname):
        if fname not in cache:
            cache[fname] = (_load_yaml(repo / SSOT_DIR / fname)
                            .get("hosts") or {})
        return cache[fname]

    for origin, name, m in collect_key_maps(repo):
        target = MAP_TARGETS.get(name)
        if target is None:
            _finding(findings, "WARN", "key-map", f"{origin}:{name}",
                     "key-map var name has no known SSOT target binding")
            continue
        hosts = ssot_hosts(target)
        for inv_name, ssot_key in sorted(m.items()):
            if ssot_key not in hosts:
                _finding(findings, "FAIL", "key-map",
                         f"{origin}:{name}",
                         f"{inv_name} -> '{ssot_key}' not a hosts: key "
                         f"in {target}")
            elif inv_name not in universe:
                _finding(findings, "WARN", "key-map",
                         f"{origin}:{name}",
                         f"{inv_name} -> '{ssot_key}': map key is not "
                         f"an inventory host (stale entry?)")
            else:
                _finding(findings, "OK", "key-map",
                         f"{origin}:{name}",
                         f"{inv_name} -> '{ssot_key}' ({target})")


def _audit_key(audit_map, h):
    return audit_map.get(h, h)


def check_purpose_groups(repo: Path, groups, host_entries, audit_map,
                         findings, strict=False):
    """Phase-3: purpose-group membership vs SSOT declarations.
    WARN-only by default — groups carry intent comments; --strict-purpose
    promotes them to FAIL."""

    def warn(check, subject, detail):
        sev = "FAIL" if strict else "WARN"
        _finding(findings, sev, check, subject, detail)

    sw = _load_yaml(repo / SSOT_DIR / "ssot.host-software.yml")
    sw_hosts = sw.get("hosts") or {}
    audit = _load_yaml(repo / SSOT_DIR / "ssot.audit.hosts.yml")
    audit_hosts = audit.get("hosts") or {}
    sg = _load_yaml(repo / SSOT_DIR / "ssot.systemd-governance.yml")
    sg_hosts = sg.get("hosts") or {}
    sshd = _load_yaml(repo / SSOT_DIR / "ssot.sshd-hardening.yml")
    sshd_hosts = sshd.get("hosts") or {}
    ollama = _load_yaml(repo / SSOT_DIR / "ssot.ollama-models.yml")
    ollama_hosts = ollama.get("hosts") or {}

    sw_map = {}
    for origin, name, m in collect_key_maps(repo):
        if MAP_TARGETS.get(name) == "ssot.host-software.yml":
            sw_map = m

    universe = set()
    for hs in groups.values():
        universe |= hs
    managed, _, _ = managed_hosts(groups, host_entries)

    def audit_block(h):
        return audit_hosts.get(_audit_key(audit_map, h)) or {}

    # --- capability groups vs ssot.host-software.yml ---------------------
    for gname in ("opencode_hosts", "devin_cli_hosts", "devin_desktop_hosts"):
        spec = PUPROSE_GROUP_CHECKS[gname]
        cap = spec["cap"]
        members = groups.get(gname, set()) & managed
        declared = {h for h in managed
                    if cap in ((sw_hosts.get(sw_map.get(h, h)) or {})
                               .get("capabilities") or [])}
        for h in sorted(members - declared):
            warn("purpose-group", gname,
                 f"{h} in group but ssot.host-software.yml host "
                 f"'{sw_map.get(h, h)}' lacks capability '{cap}'")
        for h in sorted(declared - members):
            warn("purpose-group", gname,
                 f"{h} declares capability '{cap}' but is not in group")
        for h in sorted(members & declared):
            _finding(findings, "OK", "purpose-group", gname, h)

    # --- devin_desktop_hosts mirrors ubuntu_desktops ----------------------
    dd = groups.get("devin_desktop_hosts", set()) & managed
    ud = groups.get("ubuntu_desktops", set()) & managed
    for h in sorted(dd ^ ud):
        warn("purpose-group", "devin_desktop_hosts",
             f"{h} membership differs from ubuntu_desktops "
             f"(group comment declares it mirrors that set)")

    # --- openchamber_hosts vs audit expected_services ---------------------
    oc = groups.get("openchamber_hosts", set()) & managed
    for h in sorted(oc):
        names = [s.get("name", "") if isinstance(s, dict) else str(s)
                 for s in (audit_block(h).get("expected_services") or [])]
        if "openchamber.service" not in names:
            warn("purpose-group", "openchamber_hosts",
                 f"{h} in group but ssot.audit.hosts.yml "
                 f"'{_audit_key(audit_map, h)}' does not expect "
                 f"openchamber.service")

    # --- systemd_governed vs ssot.systemd-governance.yml ------------------
    sg_members = groups.get("systemd_governed", set()) & managed
    sg_declared = set(sg_hosts) & managed
    for h in sorted(sg_members ^ sg_declared):
        warn("purpose-group", "systemd_governed",
             f"{h} membership differs from ssot.systemd-governance.yml "
             f"hosts: keys")

    # --- sshd_managed vs ssot.sshd-hardening.yml (managed != false) -------
    sshd_expected = {k for k, v in sshd_hosts.items()
                     if isinstance(v, dict)
                     and v.get("managed") is not False} & universe
    sshd_members = groups.get("sshd_managed", set())
    for h in sorted(sshd_members ^ sshd_expected):
        warn("purpose-group", "sshd_managed",
             f"{h} membership differs from ssot.sshd-hardening.yml "
             f"managed hosts")

    # --- ollama groups vs ssot.ollama-models.yml --------------------------
    ollama_declared = {k for k, v in ollama_hosts.items()
                       if isinstance(v, dict)
                       and v.get("enabled") is not False} & universe
    for gname in ("ollama_hosts", "ollama_managed"):
        members = groups.get(gname, set()) & managed
        for h in sorted(members - ollama_declared):
            warn("purpose-group", gname,
                 f"{h} in group but ssot.ollama-models.yml has no "
                 f"enabled hosts: block")
        for h in sorted(ollama_declared - members):
            # informational only: ollama_hosts is the tune target subset,
            # ollama_managed the ssh-managed set — a host may legitimately
            # sit in one and not the other.
            _finding(findings, "OK", "purpose-group", gname,
                     f"note: {h} declared in ollama-models but not in "
                     f"{gname} (subset relationship is intentional)")
    remote = groups.get("ollama_remote", set())
    for h in sorted(remote - set(ollama_hosts)):
        warn("purpose-group", "ollama_remote",
             f"{h} in group but has no ssot.ollama-models.yml hosts: block")

    # --- wifi_clients vs host_vars wifi_profiles --------------------------
    hv_dir = repo / ANSIBLE_DIR / "inventory" / "host_vars"

    def has_wifi(h):
        for cand in (hv_dir / h / "vars.yml", hv_dir / f"{h}.yml"):
            if cand.is_file():
                try:
                    d = _load_yaml(cand)
                except yaml.YAMLError:
                    continue
                if (d.get("wifi_profiles") or {}):
                    return True
        return False

    wifi_members = groups.get("wifi_clients", set()) & managed
    wifi_declared = {h for h in managed if has_wifi(h)}
    for h in sorted(wifi_members ^ wifi_declared):
        warn("purpose-group", "wifi_clients",
             f"{h} membership differs from host_vars wifi_profiles")

    # --- restic_backup vs audit expected_services -------------------------
    rb = groups.get("restic_backup", set()) & managed
    for h in sorted(rb):
        names = [s.get("name", "") if isinstance(s, dict) else str(s)
                 for s in (audit_block(h).get("expected_services") or [])]
        if "fleet-restic-backup.timer" not in names:
            warn("purpose-group", "restic_backup",
                 f"{h} in group but ssot.audit.hosts.yml "
                 f"'{_audit_key(audit_map, h)}' does not expect "
                 f"fleet-restic-backup.timer")


def run(repo: Path, strict_purpose=False):
    findings = []
    groups, host_entries, audit_map, _ = check_inventory_to_ssot(
        repo, findings)
    _, universe, _ = managed_hosts(groups, host_entries)
    check_key_maps(repo, universe, findings)
    check_purpose_groups(repo, groups, host_entries, audit_map,
                         findings, strict=strict_purpose)
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(REPO),
                    help="repo root (default: this script's repo)")
    ap.add_argument("--strict-purpose", action="store_true",
                    help="promote purpose-group WARN findings to FAIL")
    ap.add_argument("--json", action="store_true",
                    help="emit findings as JSON instead of text")
    args = ap.parse_args()

    findings = run(Path(args.repo), strict_purpose=args.strict_purpose)
    fails = [f for f in findings if f["severity"] == "FAIL"]
    warns = [f for f in findings if f["severity"] == "WARN"]

    if args.json:
        print(json.dumps({"findings": findings,
                          "fail": len(fails), "warn": len(warns)},
                         indent=2))
    else:
        for f in findings:
            if f["severity"] == "OK":
                continue
            print(f"{f['severity']:4} {f['check']:<18} {f['subject']}: "
                  f"{f['detail']}")
        ok = sum(1 for f in findings if f["severity"] == "OK")
        print(f"ssot-inventory-parity: {ok} ok, {len(warns)} warn, "
              f"{len(fails)} fail")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
