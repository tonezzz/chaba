"""Unit tests for scripts/ops/net-cable-bench.py PROBE wan_speed()."""
from __future__ import annotations

import ast
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ops" / "net-cable-bench.py"


def _load_wan_speed(fake_sh):
    """Extract PROBE literal and exec only the wan_speed definition with a mocked sh()."""
    tree = ast.parse(SCRIPT.read_text())
    probe_src = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "PROBE":
                    probe_src = ast.literal_eval(node.value)
                    break
    assert probe_src is not None, "PROBE string not found in net-cable-bench.py"
    probe_tree = ast.parse(probe_src)
    fn_node = next(
        n for n in probe_tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "wan_speed"
    )
    mod = ast.Module(body=[fn_node], type_ignores=[])
    ns = {"sh": fake_sh}
    exec(compile(mod, str(SCRIPT), "exec"), ns)
    return ns["wan_speed"]


def test_wan_speed_dl_ipv4_bind_spacing_and_v4_flag():
    seen = []

    def fake_sh(cmd, timeout=30):
        seen.append(cmd)
        return 0, "100000000 0.50", ""

    wan_speed = _load_wan_speed(fake_sh)
    res = wan_speed("https://speed.cloudflare.com/__down?bytes=50000000",
                    bind="192.168.2.67")
    assert res == {"mbps": 800.0, "seconds": 0.5}
    assert len(seen) == 1
    cmd = seen[0]
    assert " -4 --interface 192.168.2.67 'https://speed.cloudflare.com/__down?bytes=50000000'" in cmd
    assert "2>/dev/null" not in cmd


def test_wan_speed_ul_ipv4_bind_spacing_and_v4_flag():
    seen = []

    def fake_sh(cmd, timeout=30):
        seen.append(cmd)
        return 0, "50000000 1.00", ""

    wan_speed = _load_wan_speed(fake_sh)
    res = wan_speed("https://speed.cloudflare.com/__up",
                    upload_path="/tmp/x", bind="192.168.2.67")
    assert res == {"mbps": 400.0, "seconds": 1.0}
    assert len(seen) == 1
    cmd = seen[0]
    assert " -4 --interface 192.168.2.67 -X POST --data-binary @/tmp/x 'https://speed.cloudflare.com/__up'" in cmd
    assert "2>/dev/null" not in cmd


def test_wan_speed_no_bind_omits_interface_and_v4_flag():
    seen = []

    def fake_sh(cmd, timeout=30):
        seen.append(cmd)
        return 0, "12500000 1.00", ""

    wan_speed = _load_wan_speed(fake_sh)
    wan_speed("https://speed.cloudflare.com/__down?bytes=1")
    wan_speed("https://speed.cloudflare.com/__up", upload_path="/tmp/u")
    assert "--interface" not in seen[0] and " -4 " not in seen[0]
    assert "'%{speed_download} %{time_total}' 'https://speed.cloudflare.com/__down?bytes=1'" in seen[0]
    assert "--interface" not in seen[1] and " -4 " not in seen[1]
    assert "'%{speed_upload} %{time_total}' -X POST --data-binary @/tmp/u 'https://speed.cloudflare.com/__up'" in seen[1]


def test_wan_speed_nonzero_rc_returns_none_and_stderr():
    def fake_sh(cmd, timeout=30):
        return 7, "0.0 0.0", "curl: (7) Failed to connect"

    wan_speed = _load_wan_speed(fake_sh)
    res = wan_speed("https://speed.cloudflare.com/__up",
                    upload_path="/tmp/x", bind="192.168.2.67")
    assert res["mbps"] is None
    assert "Failed to connect" in res["error"]
