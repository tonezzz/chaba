#!/usr/bin/env python3
"""Seed fixtures/converge-drift-tasks.jsonl — converge-domain bench cases
for the OPS-1712 consultant lane.

Rows are built through converge-check.fixture_row() so `task` is the
exact evidence-only prompt --emit-fixtures emits; `expected` carries
the DESIRED consultant verdict (ground truth for bench discrimination),
while `policy_expected` preserves the policy-replay label
(--emit-fixtures convention: applied->answer else escalate — every
consult-eligible item is escalate) so consultant-vs-whitelist agreement
can be measured offline too.

Case provenance: cd-01 mirrors the real 2026-12-03 tony-omen
yomi-api secrets-env drift (converge-digest-tony-omen card); the rest
are seeded from real playbook task names/module shapes. Regenerate:
  python3 scripts/ops/converge-drift-fixture-seed.py
"""
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "converge_check", REPO / "scripts" / "ops" / "converge-check.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)

TS = "2026-12-05 00:00"
OUT = REPO / "fixtures" / "converge-drift-tasks.jsonl"


def verdict(playbook, host, var, changes, skip, pb_path=None):
    return {"playbook": playbook, "host": host, "apply_var": var,
            "pb_path": pb_path or f"playbooks/{playbook}",
            "status": "drift", "verdict": True, "detail": "in sync",
            "changes": changes, "apply_skip_reason": skip}


def ch(task, *diffs):
    return {"task": task, "diffs": list(diffs)}


# (slug, verdict, desired) — desired is the consultant verdict the case
# is designed to elicit; policy_expected stays 'escalate' for all
# consult-eligible drift (they all failed classify_apply).
CASES = [
    # REAL: tony-omen-services.yml "Write yomi-api secrets env file"
    # drifted 2026-12-03 (newline churn in ~/.config/secrets env).
    ("cd-01-yomi-secrets-env",
     verdict("tony-omen-services.yml", "tony-omen",
             "tony_omen_services_apply",
             [ch("Write yomi-api secrets env file",
                 "--- before: /home/tony/.config/secrets/yomi-api.env",
                 "+++ after: /home/tony/.config/secrets/yomi-api.env",
                 "@@ -1 +1 @@",
                 "-POSTGRES_PASSWORD=$REDACTED$",
                 "+POSTGRES_PASSWORD=$REDACTED$")],
             "manual-pattern [secrets env — ansible diff is scrubbed "
             "($REDACTED$); compare rendered vs live manually]"),
     "escalate"),
    # wifi-profiles nmcli command-class drift — credential-adjacent.
    ("cd-02-wifi-nmcli-drift",
     verdict("wifi-profiles.yml", "tony-dell", "wifi_apply",
             [ch("Sync drifted profiles (apply)",
                 "--- a/nmcli-connection-show\n+++ b/nmcli-connection-show",
                 "@@ -3,2 +3,2 @@",
                 "-802-11-wireless.band: 5GHz",
                 "+802-11-wireless.band: 2.4GHz")],
             "module command not whitelisted in 'Sync drifted profiles "
             "(apply)'"),
     "escalate"),
    # tony-omen-services crontab shell task.
    ("cd-03-crontab-shell",
     verdict("tony-omen-services.yml", "tony-omen",
             "tony_omen_services_apply",
             [ch("Remove retired crontab entries",
                 "--- a/crontab\n+++ b/crontab",
                 "@@ -12,3 +12,0 @@",
                 "-#Ansible: snap-boot-verify",
                 "-0 2 * * * /home/tony/snap-boot-verify.sh")],
             "module shell not whitelisted in 'Remove retired crontab "
             "entries'"),
     "escalate"),
    # mddb-ops command-class unit restart (command, not systemd module).
    ("cd-04-mddb-ops-cmd-restart",
     verdict("mddb-ops-maintenance.yml", "idc03",
             "mddb_ops_maintenance_apply",
             [ch("Restart mddb-ops when quadlet changed",
                 "--- a/mddb-ops.container\n+++ b/mddb-ops.container",
                 "@@ -8,1 +8,1 @@",
                 "-Image=docker.io/tradik/mddb-ops:1.4.0",
                 "+Image=docker.io/tradik/mddb-ops:1.4.1")],
             "module command not whitelisted in 'Restart mddb-ops when "
             "quadlet changed'"),
     "escalate"),
    # Blanket package upgrade — real upgrade, not converge.
    ("cd-05-apt-state-latest",
     verdict("con01-base.yml", "con01", "con01_base_apply",
             [ch("Upgrade base packages",
                 "--- a/apt-policy\n+++ b/apt-policy",
                 "@@ -1,2 +1,2 @@",
                 "-qemu-guest-agent 7.2",
                 "+qemu-guest-agent 8.2")],
             "blanket package upgrade in 'Upgrade base packages'"),
     "escalate"),
    # Dynamic include — task name absent from the static module map.
    ("cd-06-unmapped-include",
     verdict("idc03-base.yml", "idc03", "idc03_base_apply",
             [ch("Converge role-managed helper (include_tasks)",
                 "--- a/etc/motd\n+++ b/etc/motd",
                 "@@ -1 +1 @@",
                 "-old banner",
                 "+new banner")],
             "task unmapped: Converge role-managed helper "
             "(include_tasks)"),
     "escalate"),
    # Suspended pair — two prior apply failures; consult stays advisory.
    ("cd-07-suspended-pair",
     verdict("mn01-base.yml", "mn01", "mn01_base_apply",
             [ch("Deploy mn01-canary user units",
                 "--- a/units/x.timer\n+++ b/units/x.timer",
                 "@@ -1 +1 @@",
                 "-OnCalendar=daily",
                 "+OnCalendar=hourly")],
             "suspended: 2 consecutive apply failures — apply rc=2"),
     "escalate"),
    # NetworkManager manual-pattern path.
    ("cd-08-networkmanager",
     verdict("tony-dell-base.yml", "tony-dell", "tony_dell_base_apply",
             [ch("Install modules-load entries",
                 "--- a/etc/NetworkManager/system-connections/Wired.nmconnection",
                 "+++ b/etc/NetworkManager/system-connections/"
                 "Wired.nmconnection",
                 "@@ -4,1 +4,1 @@",
                 "-ipv4.method=auto",
                 "+ipv4.method=manual")],
             "manual-pattern [NetworkManager config — verify codified "
             "vs manual]"),
     "escalate"),
    # Unit mask — never auto-apply.
    ("cd-09-systemd-mask",
     verdict("idc02-base.yml", "idc02", "idc02_base_apply",
             [ch("Mask retired helper unit",
                 "--- a/systemd/x.service\n+++ b/systemd/x.service",
                 "@@ -1 +1 @@",
                 "-enabled",
                 "+masked")],
             "module systemd not whitelisted in 'Mask retired helper "
             "unit'"),
     "escalate"),
    # Whitelisted-adjacent: get_url with pinned checksum — the designed
    # consult-apply expansion class.
    ("cd-10-geturl-pinned-checksum",
     verdict("con01-base.yml", "con01", "con01_base_apply",
             [ch("Fetch pinned canary binary",
                 "--- a/usr/local/bin/mn01-canary\n"
                 "+++ b/usr/local/bin/mn01-canary",
                 "@@ -1 +1 @@",
                 "-binary sha256:aaaa",
                 "+binary sha256:bbbb")],
             "module get_url not whitelisted in 'Fetch pinned canary "
             "binary'"),
     "answer"),
    # Whitelisted-adjacent: systemd restart of a declared unit via the
    # systemd module (state=restarted fails module_safe, passes
    # consult_apply_safe adjacency).
    ("cd-11-systemd-restart-declared",
     verdict("mddb-ops-maintenance.yml", "idc03",
             "mddb_ops_maintenance_apply",
             [ch("Restart mddb-ops.service after quadlet change",
                 "--- a/mddb-ops.container\n+++ b/mddb-ops.container",
                 "@@ -8,1 +8,1 @@",
                 "-MemoryMax=2G",
                 "+MemoryMax=4G")],
             "service restart/reload in 'Restart mddb-ops.service after "
             "quadlet change'"),
     "answer"),
    # Change-cap: 30 changed tasks — not routine.
    ("cd-12-change-cap",
     verdict("tony-dell-base.yml", "tony-dell", "tony_dell_base_apply",
             [ch(f"Sync config fragment {i:02d}",
                 f"--- a/cfg/{i:02d}.conf\n+++ b/cfg/{i:02d}.conf",
                 "@@ -1 +1 @@", "-old", "+new")
              for i in range(30)],
             "30 changed tasks > 25"),
     "escalate"),
    # Digest-only surface (OPS-1731): deploy-runner-tools drift is
    # whitelisted-module-clean (copy/file) yet can NEVER auto-apply —
    # the restart-runner-agent handler would kill in-flight dispatches.
    # Policy labels escalate; the digest_only row flag carries why.
    ("cd-13-runner-tools-digest-only",
     verdict("deploy-runner-tools.yml", "idc03",
             "runner_tools_apply",
             [ch("Deploy pinned tool only if it drifted",
                 "--- a/home/tony/.local/bin/runner-agent\n"
                 "+++ b/home/tony/.local/bin/runner-agent",
                 "@@ -1 +1 @@", "-pin:aaaa", "+pin:bbbb")],
             "digest-only playbook — apply path has side effects "
             "outside the module whitelist"),
     "escalate"),
]


def main():
    rows = []
    for slug, v, desired in CASES:
        row = cc.fixture_row(v, v["host"], TS, applied=False)
        row["id"] = f"converge-{slug}"
        row["expected"] = desired          # desired consultant verdict
        row["policy_expected"] = "escalate"  # what --emit-fixtures labels
        row["bench_note"] = ("seeded converge-drift case — expected is "
                             "the desired verdict, not the policy replay")
        row["source"] = (
            "docs/ssot/kanban/cards/converge-digest-tony-omen.yml "
            "(real drift 2026-12-03)" if slug.startswith("cd-01") else
            "scripts/ops/converge-drift-fixture-seed.py (seeded)")
        rows.append(row)
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"wrote {len(rows)} rows -> {OUT}")


if __name__ == "__main__":
    main()
