#!/usr/bin/env python3
"""Quick review of last Ansible control-pane run.

Provides instant summary without re-running Ansible.
Uses cached metadata and report JSONs generated during the last run.
"""

import json, sys, os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent  # infra directory


def print_section(title):
    print(f"\n=== {title} ===")


def get_latest_metadata():
    """Read the latest run metadata cache."""
    latest = BASE / "infra/docs/ssot/infrastructure/control-pane-run-latest.json"
    if latest.exists():
        return json.loads(latest.read_text())
    return None


def get_metadata_history():
    """Read the JSON Lines history of all runs."""
    history = BASE / "infra/docs/ssot/infrastructure/control-pane-run-metadata.jsonl"
    entries = []
    if history.exists():
        with open(history) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return entries


def report_web_apps():
    """Summarize web apps health."""
    wa = BASE / "infra/docs/ssot/infrastructure/web-apps-audit-report.json"
    if not wa.exists():
        print("Web apps report not found.")
        return
    data = json.loads(wa.read_text())
    reachable = sum(1 for a in data.get("apps", []) if a.get("reachable") == True)
    total = data.get("total_apps", 0)
    unreachable = total - reachable
    titles = [a["name"] for a in data.get("apps", []) if a.get("reachable") != True]
    print_section("Web Apps Health")
    print(f"  {reachable}/{total} reachable")
    if unreachable > 0:
        print(f"  ⚠ {unreachable} unreachable: {', '.join(titles)}")
    else:
        print("  ✅ All apps reachable")


def report_terraform_drift():
    """Summarize terraform drift status."""
    tf = BASE / "infra/docs/ssot/infrastructure/terraform-drift-report.json"
    if not tf.exists():
        print("Terraform drift report not found (no TF state in this env).")
        return
    data = json.loads(tf.read_text())
    if data.get("drift_detected"):
        count = len(data.get("drift_entries", []))
        print_section("Terraform Drift")
        print(f"  ⚠ Drift detected: {count} drift entries")
        for d in data.get("drift_entries", [])[:3]:
            print(f"    - {d.get('resource_name')}: {d.get('drift_type')}")
        if len(data.get("drift_entries", [])) > 3:
            print(f"    ... and {len(data['drift_entries']) - 3} more")
    else:
        print_section("Terraform Drift")
        print("  ✅ No drift detected")


def report_loki_mddb():
    """Summarize Loki→MDDB sync entries."""
    lk = BASE / "infra/docs/ssot/infrastructure/loki-mddb-sync-report.json"
    if not lk.exists():
        print("Loki→MDDB sync report not found.")
        return
    data = json.loads(lk.read_text())
    count = data.get("synced_entries", 0)
    print_section("Loki→MDDB Knowledge Sync")
    print(f"  {count} entries synced")
    for e in data.get("entries", [])[:3]:
        print(f"    - {e.get('title')}: {e.get('tags')}")
    if count > 3:
        print(f"    ... and {count - 3} more")


def run_summary():
    """Print the overall run summary."""
    meta = get_latest_metadata()
    if not meta:
        print("No run metadata found. Run Ansible control-pane first.")
        return
    print_section("Last Control Pane Run Summary")
    print(f"  Profile: {meta.get('profile', 'N/A')}")
    print(f"  OK: {meta.get('ok', 'N/A')}")
    print(f"  Changed: {meta.get('changed', 'N/A')}")
    print(f"  Failed: {meta.get('failed', 'N/A')}")
    print(f"  Skipped: {meta.get('skipped', 'N/A')}")
    print(f"  Unreachable: {meta.get('unreachable', 'N/A')}")
    print(f"  Rescued: {meta.get('rescued', 'N/A')}")
    print(f"  Ignored: {meta.get('ignored', 'N/A')}")
    print(f"  Timestamp: {int(meta.get('timestamp', 0))}")


def main():
    print("🔍 Ansible Control Pane Last Run Review")
    print("=" * 40)

    run_summary()
    report_web_apps()
    report_terraform_drift()
    report_loki_mddb()

    print("\n" + "=" * 40)
    print("End of review. Use 'ansible-playbook' for full re-run.")


if __name__ == "__main__":
    main()
