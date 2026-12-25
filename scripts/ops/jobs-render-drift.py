#!/usr/bin/env python3
"""jobs-render-drift — ssot.jobs.yml -> rendered-artifact drift gate
(card jobs-render-drift-gate-wiring / OPS-1813).

Closes the drift classes the existing gates do NOT cover:

  audit-fleet-services (AUD-1673) checks PRESENCE/STATE only — expected
  timers active, oneshot unit files exist and are not masked, unexpected
  running units, failed units. It never reads unit file bytes, so a stale
  OnCalendar/ExecStart inside an installed unit is invisible to it.

  gate.jobs-render inside scripts/ci-standard.sh diffs committed
  systemd/generated/ against a fresh render, but ci-standard is a manual
  pre-push gate — nothing scheduled runs it.

This script is the scheduled lane (phase-1 of
scripts/ops/ansible-audit-board.sh, daily on idc02). Read-only: it renders
in memory/temp dirs and reads remote unit files over BatchMode ssh; it
never writes on any host and never touches systemd state.

Checks (FAIL = drift, nonzero exit):

  repo:   manifest validates; committed systemd/generated/<host>/ ==
          render_host() output (file set + bytes); committed
          docs/ssot/generated/jobs.<host>.yml == render-jobs-catalog.py
          output (file set + bytes).
  host:   for every enabled job in ssot.jobs.yml config.repo, the
          installed user units under ~/.config/systemd/user that are
          job-rendered (Description marker) or the chaba-jobs dispatcher
          meta-units are byte-identical to render_host() output; no
          orphan rendered unit files remain for jobs that were removed,
          disabled, or moved; every expected .timer is enabled and
          active on the host.

FAIL (added 2026-12-13, card job-install-verify-donewhen):
  - a declared unit file absent on the host — the 'declared but never
    installed' class. audit-fleet-services expected_services only files
    a board delta (never fails the unit), so market-news-refresh +
    wp-news-retention sat merged-but-uninstalled invisibly until a
    human noticed the CMS block was stale. This lane is the FAIL-level
    gate: jobs-units-converge closes the gap.
  - an installed .timer that is not enabled/active (is-enabled /
    is-active over the same ssh probe) — file present but the schedule
    was never armed.

WARN (reported, not fatal):
  - host unreachable over ssh (portables sleep; idc01 retired) —
    consistent with the rc=4 unreachable tolerance of the audit board;
  - timer state unreadable on the host (systemctl probe failed) —
    file/content checks still ran.

Usage:
  jobs-render-drift.py [--repo-only] [--hosts idc02,idc03] [--json]
"""

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
GENERATED_DIR = REPO / "systemd/generated"
CATALOG_DIR = REPO / "docs/ssot/generated"
CATALOGLER = REPO / "scripts/render-jobs-catalog.py"

# jobs.yml host key -> ssh alias. Inventory/ssh-config names use dashes;
# the workstation pair and macbook differ beyond the separator.
SSH_ALIAS = {
    "tony_dell": "tony-dell",
    "tony_omen": "tony-omen",
    "macbook": "tony-macbook",
}

# Remote probe: emit {"units": {unit_file_name: content}, "timers":
# {timer_name: {"enabled": <is-enabled>, "active": <is-active>}}} for
# every user unit that is job-rendered. Rendered units carry the marker
# in Description; the dispatcher meta-units (chaba-jobs.{service,timer})
# are matched by name because their Description has no per-job marker.
# Timer state comes from systemctl --user over the same ssh session —
# file presence alone cannot see 'installed but never enabled'.
REMOTE_PROBE = r"""
import json, pathlib, subprocess, sys
d = pathlib.Path.home() / ".config/systemd/user"
out = {}
if d.is_dir():
    for p in sorted(d.iterdir()):
        if p.suffix not in (".service", ".timer") or not p.is_file():
            continue
        if p.name in ("chaba-jobs.service", "chaba-jobs.timer"):
            hit = True
        else:
            try:
                hit = b"rendered from ssot.jobs.yml" in p.read_bytes()
            except OSError:
                hit = False
        if not hit:
            continue
        try:
            out[p.name] = p.read_text()
        except (OSError, UnicodeDecodeError):
            out[p.name] = "\x00UNREADABLE\x00"
states = {}
for name in out:
    if not name.endswith(".timer"):
        continue
    try:
        en = subprocess.run(
            ["systemctl", "--user", "is-enabled", name],
            capture_output=True, text=True, timeout=10).stdout.strip()
        ac = subprocess.run(
            ["systemctl", "--user", "is-active", name],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        en = ac = "probe-error"
    states[name] = {"enabled": en or "unknown", "active": ac or "unknown"}
print(json.dumps({"units": out, "timers": states}))
"""

# is-enabled states that satisfy 'the schedule is armed'. Rendered
# timers carry [Install] WantedBy=timers.target so a converged unit
# reports enabled*; static/indirect/generated/alias appear on hosts
# where the unit was satisfied transitively. disabled/masked/not-found
# all mean the timer will never fire.
_ENABLED_OK = ("enabled", "static", "indirect", "generated", "alias")

# Pinned env invariants (card tg-watcher-batch-flip-reverted, 2026-12-25).
# ssot.jobs.yml env blocks are plain manifest data: a stale-branch merge
# can silently revert a decided flip — d679f5f8147 resolved the file to
# the pre-flip side 11min after 41efd42b8da landed the tg->file batching,
# and every existing check passed for 6 days because manifest, render,
# and installed units all agreed on the WRONG value. Render-drift only
# proves consistency, so decided env pins are asserted here: the
# rendered <job>.service must carry each pinned Environment= line or the
# gate FAILs. To change a pin, change the decision AND this table.
PINNED_UNIT_ENV = {
    "kanban-notify": {
        "BOARD_NOTIFY_CHANNEL": "file",
        "BOARD_NOTIFY_FILE": "%h/.local/state/kanban-notify.jsonl",
    },
    "nest-queue-watch": {
        "BOARD_NOTIFY_CHANNEL": "file",
        "BOARD_NOTIFY_FILE": "%h/.local/state/nest-queue-watch.jsonl",
    },
    "devin-dispatch-tg-watch": {
        "BOARD_NOTIFY_CHANNEL": "file",
        "BOARD_NOTIFY_FILE": "%h/.local/state/devin-dispatch-tg-watch.jsonl",
    },
}


def _load_render_jobs():
    spec = importlib.util.spec_from_file_location(
        "render_jobs", REPO / "scripts/render-jobs.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["render_jobs"] = mod
    spec.loader.exec_module(mod)
    return mod


def _finding(findings, sev, check, subject, detail):
    findings.append({"severity": sev, "check": check,
                     "subject": subject, "detail": detail})


def _diff_dir(expected: dict, committed_dir: Path, check, findings,
              pattern="*"):
    """expected: {relpath: content}. Compare file set + bytes."""
    have = {str(p.relative_to(committed_dir)): p
            for p in committed_dir.rglob(pattern) if p.is_file()} \
        if committed_dir.is_dir() else {}
    want = set(expected)
    for rel in sorted(want - set(have)):
        _finding(findings, "FAIL", check, rel, "missing committed file")
    for rel in sorted(set(have) - want):
        _finding(findings, "FAIL", check, rel,
                 "committed file not produced by render (stale)")
    for rel in sorted(want & set(have)):
        if have[rel].read_text() != expected[rel]:
            _finding(findings, "FAIL", check, rel,
                     "content drift — re-run the renderer and commit")


def check_repo(findings):
    rj = _load_render_jobs()
    man = rj.load_manifest(str(MANIFEST))
    errs = rj.validate(man)
    if errs:
        for e in errs:
            _finding(findings, "FAIL", "manifest", "ssot.jobs.yml", e)
        return None
    _finding(findings, "OK", "manifest", "ssot.jobs.yml",
             f"{len(man['jobs'])} jobs, "
             f"{len(man['config']['repo'])} hosts")

    # committed systemd/generated/<host>/ vs render_host()
    expected = {}
    for host in man["config"]["repo"]:
        for name, body in rj.render_host(man, host).items():
            expected[f"{host}/{name}"] = body
    _diff_dir(expected, GENERATED_DIR, "generated-units", findings)

    # pinned env invariants — decided env that must survive manifest
    # merges (see PINNED_UNIT_ENV). Checks the RENDER, not just the
    # committed dir, so it fires before a bad manifest can be committed.
    hosts_by_id = {j.get("id"): j.get("host") for j in man["jobs"]}
    for job_id, pins in PINNED_UNIT_ENV.items():
        host = hosts_by_id.get(job_id)
        body = expected.get(f"{host}/{job_id}.service", "")
        for key, val in pins.items():
            line = f'Environment="{key}={val}"'
            if line in body:
                _finding(findings, "OK", "env-pin", f"{host}/{job_id}.service",
                         f"{key}={val}")
            else:
                _finding(findings, "FAIL", "env-pin",
                         f"{host}/{job_id}.service",
                         f"pinned env missing: {line} — decided env "
                         "regressed in ssot.jobs.yml (update the decision "
                         "and PINNED_UNIT_ENV together)")

    # committed docs/ssot/generated/jobs.<host>.yml vs render-jobs-catalog
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run(
            [sys.executable, str(CATALOGLER), "--out", td],
            capture_output=True, text=True)
        if r.returncode != 0:
            _finding(findings, "FAIL", "catalog", "render-jobs-catalog.py",
                     f"renderer failed: {r.stderr.strip()[:200]}")
        else:
            cat_expected = {
                p.name: p.read_text()
                for p in Path(td).glob("jobs.*.yml")}
            _diff_dir(cat_expected, CATALOG_DIR, "jobs-catalog",
                      findings, pattern="jobs.*.yml")
    return man


def _probe_host(alias: str):
    """-> (units dict, timers dict, error str|None)."""
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
             alias, "python3 -"],
            input=REMOTE_PROBE, capture_output=True, text=True, timeout=45)
    except Exception as e:
        return None, None, f"ssh error: {e}"
    if r.returncode != 0:
        return None, None, f"ssh rc={r.returncode}: {r.stderr.strip()[:160]}"
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None, None, f"unparseable probe output: {r.stdout[:160]!r}"
    # tolerate a pre-timer-state probe payload (plain units dict) so a
    # stale remote python can't silently disable the state checks
    if isinstance(data, dict) and "units" in data:
        return data.get("units") or {}, data.get("timers") or {}, None
    if isinstance(data, dict):
        return data, {}, None
    return None, None, f"unexpected probe payload: {r.stdout[:160]!r}"


def _first_diff(a: str, b: str) -> str:
    al, bl = a.splitlines(), b.splitlines()
    for i, (x, y) in enumerate(zip(al, bl)):
        if x != y:
            return f"first diff line {i + 1}: installed={x.strip()!r} rendered={y.strip()!r}"
    return (f"line-count diff: installed={len(al)} rendered={len(bl)}")


def check_hosts(man, findings, only=None):
    rj = _load_render_jobs()
    repo_hosts = [h for h in man["config"]["repo"]
                  if only is None or h in only]
    for host in repo_hosts:
        expected = rj.render_host(man, host)
        alias = SSH_ALIAS.get(host, host)
        probed, timers, err = _probe_host(alias)
        if err:
            _finding(findings, "WARN", "host-probe", host,
                     f"{alias}: {err} (unreachable tolerated — portable/"
                     f"retired host or ssh down)")
            continue
        for name in sorted(set(expected) - set(probed)):
            _finding(findings, "FAIL", "host-units", f"{host}/{name}",
                     "declared but never installed — rendered unit file "
                     "absent on host (jobs-units-converge / "
                     "render-jobs.py --install has not run since merge)")
        for name in sorted(set(probed) - set(expected)):
            _finding(findings, "FAIL", "host-units", f"{host}/{name}",
                     "orphan rendered unit file — job removed/disabled/"
                     "moved but the installed unit was never deleted")
        for name in sorted(set(expected) & set(probed)):
            if probed[name] == "\x00UNREADABLE\x00":
                _finding(findings, "FAIL", "host-units", f"{host}/{name}",
                         "installed unit file unreadable")
            elif probed[name] != expected[name]:
                _finding(findings, "FAIL", "host-units", f"{host}/{name}",
                         "content drift vs render — "
                         + _first_diff(probed[name], expected[name]))
            if name.endswith(".timer") and name in timers:
                st = timers[name] or {}
                en, ac = st.get("enabled", ""), st.get("active", "")
                if en == "probe-error" or ac == "probe-error":
                    _finding(findings, "WARN", "host-timer-state",
                             f"{host}/{name}",
                             "timer state probe failed on host — "
                             "file/content checks still applied")
                elif ac != "active" or not (
                        en.startswith("enabled")
                        or en in _ENABLED_OK):
                    _finding(findings, "FAIL", "host-timer-state",
                             f"{host}/{name}",
                             f"declared timer not armed — is-enabled="
                             f"{en or 'unknown'} is-active="
                             f"{ac or 'unknown'} (needs "
                             f"systemctl --user enable --now {name})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-only", action="store_true",
                    help="skip ssh host probes (CI/local manifest+artifact "
                         "checks only)")
    ap.add_argument("--hosts", default=None,
                    help="comma-separated ssot.jobs.yml host keys to probe")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    findings = []
    man = check_repo(findings)
    if man is not None and not args.repo_only:
        only = ({s.strip() for s in args.hosts.split(",") if s.strip()}
                if args.hosts else None)
        check_hosts(man, findings, only)

    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            if f["severity"] == "OK":
                continue
            print(f"{f['severity']:4} {f['check']:12} {f['subject']}: "
                  f"{f['detail']}")
        n_fail = sum(1 for f in findings if f["severity"] == "FAIL")
        n_warn = sum(1 for f in findings if f["severity"] == "WARN")
        n_ok = sum(1 for f in findings if f["severity"] == "OK")
        print(f"=== jobs-render-drift: {n_ok} ok, {n_warn} warn, "
              f"{n_fail} fail ===")
    return 1 if any(f["severity"] == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
