"""Gate self-test for scripts/ansible/ssot-inventory-parity.py.

The parity check IS the test: run() against the real repo must produce
zero FAIL findings (WARN purpose-group findings are report-only). A
second test pins the inventory parser's group/children resolution on a
synthetic inventory so the `all.children` inline-group convention can't
silently regress.
"""
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ansible"))

_spec = importlib.util.spec_from_file_location(
    "ssot_inventory_parity",
    REPO / "scripts" / "ansible" / "ssot-inventory-parity.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)  # noqa: E402


def test_repo_inventory_ssot_parity_clean():
    findings = m.run(REPO)
    fails = [f for f in findings if f["severity"] == "FAIL"]
    assert fails == [], "\n".join(
        f"{f['check']} {f['subject']}: {f['detail']}" for f in fails)


def test_parse_inventory_inline_all_children(tmp_path):
    inv = tmp_path / "hosts.yml"
    inv.write_text(
        "all:\n"
        "  children:\n"
        "    workstations:\n"
        "      children:\n"
        "        laptops: {}\n"
        "    purpose_group:\n"
        "      hosts:\n"
        "        host-a: {}\n"
        "    disabled: {}\n"
        "laptops:\n"
        "  hosts:\n"
        "    host-b: {}\n"
        "disabled:\n"
        "  hosts:\n"
        "    host-c:\n"
        "      enabled: false\n")
    groups, host_entries, _ = m.parse_inventory(inv)
    assert groups["purpose_group"] == {"host-a"}
    assert groups["all"] == {"host-a", "host-b", "host-c"}
    managed, universe, disabled = m.managed_hosts(groups, host_entries)
    assert managed == {"host-a", "host-b"}
    assert "host-c" in disabled
