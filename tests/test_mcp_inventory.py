"""Contract tests for the MCP fleet scope / status / finding-ID standard (OPS-0025)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

_spec = importlib.util.spec_from_file_location(
    "mcp_inventory", REPO / "scripts" / "mcp-inventory.py")
mcp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mcp)


FLEET = {
    "scope_model": {"default": "agent-lanes",
                    "agent_lane_hosts": ["tony_omen", "tony_dell"]},
    "expected_statuses": ["operational"],
    "finding_states": ["open", "carded", "suppressed"],
    "finding_triage": {},
}


def test_scope_agent_lanes_and_named_hosts():
    assert mcp.in_scope(FLEET, "github", {"scope": "agent-lanes"}, "tony_omen")
    assert not mcp.in_scope(FLEET, "github", {"scope": "agent-lanes"}, "idc02")
    assert mcp.in_scope(FLEET, "x", {"scope": "fleet"}, "idc02")
    assert mcp.in_scope(FLEET, "x", {"scope": ["mn01"]}, "mn01")
    assert not mcp.in_scope(FLEET, "x", {"scope": ["mn01"]}, "tony_dell")


def test_per_host_is_override_not_inclusion_filter():
    # A single-host implementation override must not drop other agent lanes
    # (the 2026-11-20 false-delta bug for mcp-gpu/llama/weaviate on omen).
    spec = {"scope": "agent-lanes", "per_host": {"tony_dell": {}}}
    assert mcp.in_scope(FLEET, "x", spec, "tony_dell")
    assert mcp.in_scope(FLEET, "x", spec, "tony_omen")
    assert not mcp.in_scope(FLEET, "x", spec, "idc02")


def test_named_host_scope_is_the_way_to_restrict():
    assert mcp.in_scope(FLEET, "x", {"scope": ["mn01"]}, "mn01")
    assert not mcp.in_scope(FLEET, "x", {"scope": ["mn01"]}, "tony_omen")


@pytest.mark.parametrize("spec", [{}, {"scope": "everywhere"}])
def test_bad_scope_fails_loud(spec):
    with pytest.raises(ValueError, match="scope"):
        mcp.in_scope(FLEET, "x", spec, "tony_omen")


def test_finding_id_is_stable_across_server_sets():
    assert mcp.finding_id("tony_omen", "missing-active") == \
        mcp.finding_id("tony_omen", "missing-active")
    assert mcp.finding_id("tony_omen", "missing-active") != \
        mcp.finding_id("tony_dell", "missing-active")


def test_triage_defaults_and_human_states():
    fid = mcp.finding_id("tony_omen", "missing-active")
    fleet = dict(FLEET)
    fleet["finding_triage"] = {
        fid: {"state": "carded", "card": "OPS-0025", "by": "tony"}}
    t = mcp.triage_for(fleet, fid, "2026-11-20")
    assert t["state"] == "carded" and t["card"] == "OPS-0025"
    assert mcp.triage_for(FLEET, fid, "2026-11-20")["state"] == "open"


def test_suppression_needs_reason_and_expires():
    fid = mcp.finding_id("idc02", "undeclared-configured")
    fleet = dict(FLEET)
    fleet["finding_triage"] = {fid: {"state": "suppressed"}}
    with pytest.raises(ValueError, match="reason"):
        mcp.triage_for(fleet, fid, "2026-11-20")
    fleet["finding_triage"][fid]["reason"] = "job host has no agent lane"
    fleet["finding_triage"][fid]["until"] = "2026-11-19"
    expired = mcp.triage_for(fleet, fid, "2026-11-20")
    assert expired["state"] == "open" and expired["expired"]
    fleet["finding_triage"][fid]["until"] = "2026-11-30"
    assert mcp.triage_for(fleet, fid, "2026-11-20")["state"] == "suppressed"


def test_no_config_is_in_report_contract():
    from lib.report import STATUSES
    assert "no-config" in STATUSES


# --- lane coverage (nesttools-lane-coverage-metric) -------------------------

def test_norm_tool_name_unifies_key_styles():
    assert mcp.norm_tool_name("ada-control") == "ada_control"
    assert mcp.norm_tool_name("mcp-kornia") == mcp.norm_tool_name("mcp_kornia")
    assert mcp.norm_tool_name("Docs-Trade") == "docs_trade"


def test_surface_candidates_parses_joined_and_pathed_surfaces():
    cands = mcp.surface_candidates("ada_a+ada_b")
    assert cands == [("name", "ada_a"), ("name", "ada_b")]
    cands = mcp.surface_candidates(
        "host_status (staged drop integrations/ada-voice)")
    assert cands == [("name", "host_status")]
    cands = mcp.surface_candidates(
        "scripts/board/host_status.py <host> (CLI) or HTTP")
    assert cands == [("path", "scripts/board/host_status.py")]


def test_row_verdict_observed_missing_no_surface():
    row = {"name": "x", "agents": ["devin"],
           "surfaces": {"devin": "mcp-gpu"}}
    assert mcp._row_verdict(row, "devin", {"mcp_gpu"})[0] == "observed"
    assert mcp._row_verdict(row, "devin", {"other"})[0] == "missing"
    # lane in agents but no surfaces entry -> registry gap, not a miss
    gap = {"name": "y", "agents": ["devin"], "surfaces": {}}
    assert mcp._row_verdict(gap, "devin", {"mcp_gpu"})[0] == "no-surface"
    # every '+'-joined part must be observed
    both = {"name": "z", "agents": ["ada-ocb"],
            "surfaces": {"ada-ocb": "ada_a+ada_b"}}
    assert mcp._row_verdict(both, "ada-ocb", {"ada_a"})[0] == "missing"
    assert mcp._row_verdict(both, "ada-ocb", {"ada_a", "ada_b"})[0] == "observed"


def test_row_expected_exempts_disabled_status():
    assert mcp._row_expected({"name": "a"})
    assert mcp._row_expected({"name": "a", "status": "operational"})
    assert not mcp._row_expected({"name": "a", "status": "disabled"})


def _devin_ssot():
    return {
        "fleet_observation": {"scope_model": {
            "default": "agent-lanes",
            "agent_lane_hosts": ["tony_omen", "tony_dell"]}},
        "servers": {
            "omen-only": {"scope": ["tony_omen"]},
            "mn01-omen": {"scope": ["mn01", "tony_omen"]},
            "both": {"scope": "agent-lanes"},
            "no-scope": {},
        },
    }


def _devin_row(surface):
    return {"name": "x", "agents": ["devin"], "surfaces": {"devin": surface}}


def test_row_verdict_devin_unobserved_when_scope_host_down():
    gmc = mcp._load_gen_mcp_config()
    ssot = _devin_ssot()
    row = _devin_row("omen-only")
    # only tony_dell answered; omen-only is scoped to the dead host
    assert mcp._row_verdict_devin(
        row, "devin", {"whatever"}, {"tony_dell"}, ssot, gmc)[0] == "unobserved"
    # both hosts answered -> verifiable again, still missing
    assert mcp._row_verdict_devin(
        row, "devin", {"whatever"},
        {"tony_dell", "tony_omen"}, ssot, gmc)[0] == "missing"
    # and observed when the name shows up
    assert mcp._row_verdict_devin(
        row, "devin", {"omen_only"},
        {"tony_dell", "tony_omen"}, ssot, gmc)[0] == "observed"


def test_row_verdict_devin_agent_lanes_stays_verifiable():
    gmc = mcp._load_gen_mcp_config()
    ssot = _devin_ssot()
    # agent-lanes scope expects the surface on BOTH hosts — one live
    # host keeps the row verifiable (union semantics preserved)
    row = _devin_row("both")
    assert mcp._row_verdict_devin(
        row, "devin", {"other"}, {"tony_dell"}, ssot, gmc)[0] == "missing"
    assert mcp._row_verdict_devin(
        row, "devin", {"both"}, {"tony_dell"}, ssot, gmc)[0] == "observed"


def test_row_verdict_devin_mixed_scope_counts_lane_hosts_only():
    gmc = mcp._load_gen_mcp_config()
    ssot = _devin_ssot()
    # mn01-omen scope includes a non-lane host; within the lane only
    # tony_omen can satisfy it -> dell answering alone is unobserved
    row = _devin_row("mn01-omen")
    assert mcp._row_verdict_devin(
        row, "devin", {"x"}, {"tony_dell"}, ssot, gmc)[0] == "unobserved"
    assert mcp._row_verdict_devin(
        row, "devin", {"mn01_omen"},
        {"tony_dell", "tony_omen"}, ssot, gmc)[0] == "observed"


def test_row_verdict_devin_unknown_surface_defaults_to_all_lane_hosts():
    gmc = mcp._load_gen_mcp_config()
    ssot = _devin_ssot()
    row = _devin_row("no-scope")  # servers entry with no scope key
    assert mcp._row_verdict_devin(
        row, "devin", {"x"}, {"tony_dell"}, ssot, gmc)[0] == "missing"
    row2 = {"name": "y", "agents": ["devin"], "surfaces": {"devin": "ghost"}}
    assert mcp._row_verdict_devin(
        row2, "devin", {"x"}, {"tony_dell"}, ssot, gmc)[0] == "missing"


def test_ada_mcp_tool_names_reads_decorated_defs():
    text = ('@mcp.tool()\ndef ada_plan(x: str) -> str:\n    ...\n'
            'def helper():\n    pass\n'
            '@mcp.tool()\nasync def ada_status() -> str:\n    ...\n')
    assert mcp.ada_mcp_tool_names(text) == {"ada_plan", "ada_status"}


def test_ada_voice_names_splits_builtin_guest_tools_d():
    provider = '''
CHABA_TOOLS = {"ada_remember"}
CHABA_ALLOW = CHABA_TOOLS | {"get_home_state", "home_status"}
CHABA_DECLARATIONS = [
    {"name": "ada_remember", "description": "guest-scoped remember"},
]
def _builtin_declarations():
    return [
        {"name": "get_home_state", "description": "read home"},
        {"name": "kanban", "description": "board tool"},
    ]
'''
    manifest = "tools:\n  kanban:\n    module: kanban\n  voice_fx:\n    module: voice_fx\n"
    builtin, guest, tools_d = mcp.ada_voice_names(provider, manifest)
    assert {"get_home_state", "kanban"} <= builtin
    assert {"ada_remember", "get_home_state", "home_status"} <= guest
    assert tools_d == {"kanban", "voice_fx"}


# --- live-call probe (nesttools-mcp-health-verdict) -------------------------

def _live(servers, **kw):
    base = {"ran": True, "skipped": None, "ok": None, "ok_count": 0,
            "total": len(servers), "disabled": [], "servers": servers,
            "error": None}
    base.update(kw)
    return base


def test_probe_failures_only_in_scope_expected_declared():
    declared = {"github": {"status": "operational"},
                "old": {"status": "retired-2026-10-01"}}
    expected = {"operational"}
    live = _live({"github": {"ok": False, "error": "timeout"},
                  "old": {"ok": False},
                  "undeclared": {"ok": False}})
    assert mcp.probe_failures(live, declared, expected) == ["github"]


def test_probe_failures_empty_when_skipped_or_errored():
    declared = {"github": {"status": "operational"}}
    expected = {"operational"}
    assert mcp.probe_failures(
        _live({}, skipped="no chaba checkout"), declared, expected) == []
    assert mcp.probe_failures(
        {"ran": False, "error": "timeout"}, declared, expected) == []
    assert mcp.probe_failures(None, declared, expected) == []


def test_live_probe_findings_stable_id_and_error_kind():
    fleet = dict(FLEET)
    declared = {"github": {"status": "operational"}}
    live = _live({"github": {"ok": False, "error": "no initialize response"}})
    findings = mcp.live_probe_findings(fleet, "tony_dell", live,
                                       declared, {"operational"},
                                       "2026-12-07")
    assert len(findings) == 1
    f = findings[0]
    assert f["kind"] == "live-probe-fail" and f["severity"] == "warn"
    assert f["id"] == "mcp-tony-dell-live-probe-fail"
    assert f["servers"] == ["github"]
    assert f["triage"]["state"] == "open"
    # same host+kind -> same finding id on the next run
    again = mcp.live_probe_findings(fleet, "tony_dell", live, declared,
                                    {"operational"}, "2026-12-08")
    assert again[0]["id"] == f["id"]


def test_live_probe_findings_error_and_clean_runs():
    fleet = dict(FLEET)
    declared = {"github": {"status": "operational"}}
    err = mcp.live_probe_findings(fleet, "idc02",
                                  {"ran": False, "error": "boom"},
                                  declared, {"operational"}, "2026-12-07")
    assert [f["kind"] for f in err] == ["live-probe-error"]
    clean = mcp.live_probe_findings(
        fleet, "idc02", _live({"github": {"ok": True, "tool_count": 9}}),
        declared, {"operational"}, "2026-12-07")
    assert clean == []
    skipped = mcp.live_probe_findings(
        fleet, "idc02", _live({}, skipped="no MCP config on this host"),
        declared, {"operational"}, "2026-12-07")
    assert skipped == []


def test_parse_probe_json_tolerates_stray_lines():
    assert mcp._parse_probe_json("") is None
    assert mcp._parse_probe_json("not json") is None
    assert mcp._parse_probe_json(
        'noise\n{"ok": true, "servers": {}}\n') == {"ok": True, "servers": {}}


# --- antigravity lane -------------------------------------------------------

def test_observe_antigravity_lane_uses_user_bin_path_and_normalizes_servers(
        monkeypatch):
    seen = []
    probe_calls = []

    def fake_run_remote(host, command, timeout=8):
        seen.append((host, command))
        assert "$HOME/.local/bin" in command
        assert "$HOME/.gemini/antigravity/bin" in command
        return (0, "") if host == "tony_dell" else (1, "")

    def fake_live_probe(host, config_path=None):
        probe_calls.append((host, config_path))
        return {
            "ran": True,
            "ok": True,
            "ok_count": 4,
            "total": 4,
            "servers": {
                k: {"ok": True}
                for k in ("ada-control", "mcp-health", "postgres", "mcp-debug")
            },
            "error": None,
        }

    monkeypatch.setattr(mcp, "is_local", lambda _h: False)
    monkeypatch.setattr(mcp, "run_remote", fake_run_remote)
    monkeypatch.setattr(mcp, "live_probe", fake_live_probe)
    monkeypatch.setattr(
        mcp, "config_servers_detail",
        lambda host, path: (True, {
            "ada-control": True,
            "mcp-health": True,
            "postgres": True,
            "mcp-debug": True,
            "disabled-one": False,
        }))

    ssot = {
        "fleet_observation": {
            "lane_coverage": {"antigravity_probe_hosts": ["tony_dell", "mn01"]}
        }
    }
    obs = mcp.observe_antigravity_lane(ssot)
    assert [h for h, _ in seen] == ["tony_dell", "mn01"]
    assert probe_calls == [("tony_dell", "~/.gemini/config/mcp_config.json")]
    assert obs["status"] == "ok"
    assert obs["installed_hosts"] == ["tony_dell"]
    assert obs["observed"] == {
        "ada_control", "mcp_health", "postgres", "mcp_debug"}
    assert obs["live_probe_failing"] == {}
    assert obs["live_probe_errors"] == {}


def test_observe_antigravity_lane_records_live_probe_failures(monkeypatch):
    monkeypatch.setattr(mcp, "is_local", lambda _h: False)
    monkeypatch.setattr(mcp, "run_remote", lambda h, cmd, timeout=8: (0, ""))
    monkeypatch.setattr(
        mcp, "config_servers_detail",
        lambda host, path: (True, {
            "ada-control": True,
            "mcp-health": True,
        }))
    monkeypatch.setattr(
        mcp, "live_probe",
        lambda host, config_path=None: {
            "ran": True,
            "ok": False,
            "ok_count": 1,
            "total": 2,
            "servers": {
                "ada-control": {"ok": False, "error": "import error"},
                "mcp-health": {"ok": True},
            },
            "error": None,
        })
    ssot = {
        "fleet_observation": {
            "lane_coverage": {"antigravity_probe_hosts": ["tony_dell"]}
        }
    }
    obs = mcp.observe_antigravity_lane(ssot)
    assert obs["live_probe_failing"] == {"tony_dell": ["ada-control"]}
    assert obs["per_host"]["tony_dell"]["live_probe"]["failing"] == ["ada-control"]


def test_antigravity_registry_rows_match_tier1_surface():
    import yaml

    reg = yaml.safe_load(
        (REPO / "docs/ssot/infrastructure/ssot.tools.yml").read_text(
            encoding="utf-8"))
    rows = [
        r for r in (reg.get("tools") or [])
        if "antigravity" in (r.get("agents") or [])
        or "antigravity" in (r.get("surfaces") or {})
    ]
    assert sorted(r["name"] for r in rows) == [
        "mcp.ada_control", "mcp.debug", "mcp.health", "mcp.kanban",
        "mcp.postgres"]
    observed = {"ada_control", "mcp_debug", "mcp_health", "kanban",
                "postgres"}
    for row in rows:
        assert mcp._row_verdict(row, "antigravity", observed)[0] == "observed"
