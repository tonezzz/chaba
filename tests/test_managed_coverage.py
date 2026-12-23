"""Gate self-test for scripts/ops/managed-coverage.py.

The coverage check IS the test: run() against the real repo must produce
zero FAIL findings (uncovered expected_services entries are WARN by
design — the unmanaged tail is real). Seed-case assertions pin the
resolutions the card calls out: idc03 jevos.service via
ansible/files/idc03 + jevos-service.yml, and the tony-omen jev units via
tony-omen-user-services.yml / quadlets. A second test pins the
playbook hosts-pattern resolver on synthetic groups so the
all:!group exclusion idiom can't silently regress.
"""
import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "ops"))

_spec = importlib.util.spec_from_file_location(
    "managed_coverage",
    REPO / "scripts" / "ops" / "managed-coverage.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)  # noqa: E402


def _finding_for(findings, subject):
    return [f for f in findings if f["subject"] == subject]


def test_repo_managed_coverage_no_fail():
    findings = m.run(REPO)
    fails = [f for f in findings if f["severity"] == "FAIL"]
    assert fails == [], "\n".join(
        f"{f['check']} {f['subject']}: {f['detail']}" for f in fails)


def test_seed_cases_resolve():
    findings = m.run(REPO)
    by_subject = {f["subject"]: f for f in findings}

    # idc03 jevos.service — the originating gap; OPS-1825 landed
    # ansible/files/idc03/user-units/jevos.service + jevos-service.yml.
    f = by_subject.get("idc03/jevos.service")
    assert f is not None and f["severity"] == "OK", f
    assert "ansible/files" in f["detail"]

    # tony-omen jev units resolve via tony-omen-user-services.yml +
    # ansible/files/tony-omen/{user-units,containers}.
    for subj in ("tony-omen/jev-student.service",
                 "tony-omen/open-jev.service",
                 "tony-omen/openjev-student.service"):
        f = by_subject.get(subj)
        assert f is not None and f["severity"] == "OK", (subj, f)

    # jobs-rendered units resolve via (a). litellm-ledger moved
    # idc03->idc02 2026-12-06 (MEM-1879) — the idc02 pair is the live
    # ssot.jobs.yml render now.
    for subj in ("idc02/litellm-ledger.service",
                 "idc02/litellm-ledger.timer"):
        f = by_subject.get(subj)
        assert f is not None and f["severity"] == "OK", (subj, f)
        assert "ssot.jobs.yml" in f["detail"]

    # idc03 leftovers after the move: the kept stacks files still
    # resolve as managed artifacts (not job renders); moved units with
    # no leftover file land in the WARN unmanaged tail, never FAIL.
    for subj in ("idc03/litellm-ledger.service",
                 "idc03/litellm-ledger.timer"):
        f = by_subject.get(subj)
        assert f is not None and f["severity"] == "OK", (subj, f)
        assert "ssot.jobs.yml" not in f["detail"]
    for subj in ("idc03/litellm-restart.timer",
                 "idc03/litellm-budget-watch.timer",
                 "idc03/litellm-spend-hook.service"):
        f = by_subject.get(subj)
        assert f is not None and f["severity"] == "WARN", (subj, f)


def test_uncovered_is_warn_not_fail():
    findings = m.run(REPO, strict=False)
    # the gate's contract: uncovered entries exist (vendor units etc.)
    # and are WARN, never FAIL
    warns = [f for f in findings
             if f["check"] == "managed-coverage"
             and f["severity"] == "WARN"]
    assert warns, "expected a nonzero unmanaged tail"
    assert not [f for f in findings if f["severity"] == "FAIL"]


def test_resolve_play_hosts_patterns():
    groups = {
        "linux": {"host-a", "host-b"},
        "macos": {"host-c"},
        "disabled": {"host-d"},
    }
    universe = {"host-a", "host-b", "host-c", "host-d"}
    audit_map = {}

    assert m.resolve_play_hosts("linux", {}, groups, universe) == \
        {"host-a", "host-b"}
    assert m.resolve_play_hosts("all:!macos:!disabled", {}, groups,
                                universe) == {"host-a", "host-b"}
    assert m.resolve_play_hosts("host-a,host-c", {}, groups,
                                universe) == {"host-a", "host-c"}
    assert m.resolve_play_hosts("{{ x | default('host-b') }}", {},
                                groups, universe) == {"host-b"}
    # play vars beat the jinja default
    assert m.resolve_play_hosts("{{ x | default('host-b') }}",
                                {"x": "host-c"}, groups, universe) == \
        {"host-c"}
    # unresolvable runtime var -> no attribution
    assert m.resolve_play_hosts("{{ target_host | default('nope') }}",
                                {}, groups, universe) == set()
