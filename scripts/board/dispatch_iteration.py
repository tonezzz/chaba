#!/usr/bin/env python3
"""dispatch-iteration.py — shadow-mode iteration loop for the kanban
production-line complex.

Card: kanban-iteration-control (OPS-3866). Taxonomy:
docs/ssot/infrastructure/ssot.production-lines.yml — this script is the
phase-2 seed of the `iteration:` contract declared there.

One tick runs collect -> catalog -> decide -> ledger:

  collect  read every signal source in ONE pass (board-api GETs +
           local state files). Every source is fail-soft — a dead
           source is recorded, never fatal.
  catalog  normalize the raw payloads into deduped work items
           (dispatch-candidate / queued / failed / review-stale /
           ask / wait / stale-claim / intake / job-failure).
  decide   score each item urgency x resource-fit and emit an
           activation PLAN — ordered verdicts with reasons. Shadow
           mode: the plan is a proposal, nothing is executed.
  ledger   append the iteration record to
           ~/.local/state/dispatch-iteration/iterations.jsonl and
           refresh latest.json. Next tick's collect reads outcomes.

SHADOW MODE ONLY — by design there is no code path that POSTs.
`--activate` is reserved for phase 6 (graduated autonomy) and exits
with an error today. Diff `would_queue` vs the board's actual `queued`
set across iterations to measure agreement before any autonomy.

Usage:
  dispatch-iteration.py --once [--api URL] [--repo PATH] [--json]
  dispatch-iteration.py --activate   # refused — phase 6 gate
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import dispatch_repos as _dispatch_repos
except Exception:  # classifier unavailable — reroute pass disables
    _dispatch_repos = None

API_DEFAULT = os.environ.get("BOARD_API") or "http://127.0.0.1:8787"
STATE_DIR = Path.home() / ".local" / "state" / "dispatch-iteration"
REPO_DEFAULT = Path(__file__).resolve().parents[2]
FETCH_TIMEOUT = 30

_BANGKOK = timezone(timedelta(hours=7))

# Executor -> production line (mirrors ssot.production-lines.yml
# lines.agent-work.sub_lines; declared executor wins, absent = devin).
EXECUTOR_LINE = {
    "devin": "agent-work/devin",
    "claude": "agent-work/claude",
    "opencode": "agent-work/free-opencode",
    "antigravity": "agent-work/antigravity",
    "kk_mac_local": "agent-work/kk_mac_local",
    "nlm_batch": "agent-work/nlm_batch",
    "hermes": "agent-work/hermes",
    "manual": "manual/operator",
}
METERED_EXECUTORS = {"devin", "claude", "antigravity"}
MANUAL_EXECUTORS = {"manual"}

VERDICT_ORDER = {"would-queue": 0, "would-run-playbook": 1,
                 "would-run-subline": 1, "would-reroute": 2,
                 "would-assess-drift": 3,
                 "would-retry": 4, "would-answer": 5, "would-card": 6,
                 "would-triage": 7, "would-flag": 8, "would-hold": 9,
                 "observe": 10, "skip": 11}

# classify_lane() lane name -> production line (reroute targets).
CLASSIFY_LANE_TO_LINE = {
    "free_lane": "agent-work/free-opencode",
    "opencode": "agent-work/free-opencode",
    "antigravity": "agent-work/antigravity",
    "claude": "agent-work/claude",
    "devin": "agent-work/devin",
    "manual": "manual/operator",
}

# Work-kind sub-line attribution (OPS-3954): trading-research is a
# sub-line of agent-work that owns ATTRIBUTION + TRL gates, not
# executor selection — `line` stays the executor lane for capacity,
# `sub_line` records which research pipeline owns the card. Shadow
# only: nothing routes or gates on it until the eval metrics promote.
TRADING_RESEARCH_TAGS = {"trading", "strategy-eval", "trl",
                         "trading-lifecycle"}
TRADING_RESEARCH_PROGRAMS = {"trading-lifecycle",
                             "trading-strategy-evaluation-program",
                             "trading"}
# Prefixes mirror trl_sweep.py SCOPE_RE (the TRL lifecycle's own card
# population) plus the god/pead/set research families — a card inside
# TRL scope must never fall outside sub-line attribution (OPS-3954
# eval finding 2027-01-02: vi-*/edge-exhaust-*/signal-geom-* cards
# were unattributed).
TRADING_RESEARCH_ID_PREFIXES = ("trading-", "trl-", "god-", "pead-",
                                "set-", "vi-", "edge-exhaust-",
                                "signal-geom-")
# TRL gate evidence markers scanned in spec/brief (graveyard search is
# the IDEA-stage entry gate; scorecard/holdout mark later stages).
TRL_GATE_RE = re.compile(
    r"graveyard|scorecard|holdout|stage-\d|registry|oracle|"
    r"walk-?forward|cost model|multiple.test", re.I)


def _sub_line_for_card(card: dict) -> str | None:
    """Work-kind sub-line a card belongs to, or None. v1 covers
    trading-research only; extend the rule table as sub-lines declare
    routing blocks in ssot.production-lines.yml."""
    if not isinstance(card, dict):
        return None
    tags = {str(t).lower() for t in _as_list(card.get("tags"))}
    if tags & TRADING_RESEARCH_TAGS:
        return "trading-research"
    if str(card.get("program") or "").lower() in \
            TRADING_RESEARCH_PROGRAMS:
        return "trading-research"
    cid = str(card.get("id") or "").lower()
    if cid.startswith(TRADING_RESEARCH_ID_PREFIXES):
        return "trading-research"
    return None


def _trl_gate_evidence(card: dict) -> bool:
    """True when the card's spec/brief already carries TRL gate
    evidence (graveyard search, scorecard, holdout, stage artifact...)."""
    text = f"{card.get('spec') or ''}\n{card.get('brief') or ''}"
    return bool(TRL_GATE_RE.search(text))

PRIORITY_SCORE = {"high": 30, "medium": 20, "low": 10}
AGE_CAP_SCORE = 30          # backlog age contributes up to +30

# CI-failure signal (OPS-3930 option A): `gh run list` against this
# checkout's origin repo — failed master-branch workflow runs become
# ci-finding items. Read-only, ~3 API calls/tick (one per bad
# conclusion, server-side --status/--created filtered); gh missing or
# unauthenticated is a recorded degradation, never fatal. The shadow
# idc03 tick needs PATH to include ~/.local/bin (job env pin,
# 2026-01-02) — gh is a user-local install there.
CI_RUN_LIMIT = 50           # per conclusion status
CI_GH_TIMEOUT = 25
CI_MAX_AGE_H = 72           # older failures are archaeology, not signal
CI_BAD_CONCLUSIONS = ("failure", "timed_out", "startup_failure")
FAILED_BONUS = 15           # last action failed -> retry candidate
ATTEMPT_ESCALATION = 5      # +5 per prior attempt on failed cards (cap 15)
BLOCKED_BONUS = 10          # open requests/awaiting -> someone must act
QUEUE_FLOOR = 20            # minimum urgency to propose queueing
METERED_FLOOR_BONUS = 10    # metered lanes must clear floor+10 — spend is scarce

# Drift-remediation sub-line (OPS-3866): open infra-drift findings are
# their own work kind — assess -> converge -> verify, not agent dispatch.
# Detection = the monitor/audit cards the feedback loop already emits.
DRIFT_CARD_RES = [
    re.compile(r"^runner-auto-"),                    # bootstrap violations
    re.compile(r"^runner-tool-drift"),
    re.compile(r"^ansible-fleet-service-drift"),
    re.compile(r"^ansible-network-drift"),
    re.compile(r"^ansible-runner-tools-drift"),
    re.compile(r"^ansible-log-shipper"),
    re.compile(r"^ansible-worktree-audit"),
    re.compile(r"^ansible-host-software"),
    re.compile(r"^config-drift"),
]
# card-id prefix -> converge playbook hint for the assess report
DRIFT_CONVERGE_HINT = {
    "runner-auto-": "deploy-runner-tools.yml",
    "runner-tool-drift": "deploy-runner-tools.yml",
    "ansible-fleet-service-drift": "fleet-converge (check -> apply)",
    "ansible-network-drift": "network-drift-audit remediation playbook",
    "ansible-runner-tools-drift": "deploy-runner-tools.yml",
    "ansible-log-shipper": "log-shipper converge playbook",
    "ansible-worktree-audit": "worktree-audit remediation",
    "ansible-host-software": "host-software converge playbook",
    "config-drift": "config-drift remediation playbook",
}


def _is_drift_card(cid: str) -> bool:
    return any(r.match(cid or "") for r in DRIFT_CARD_RES)


def _drift_converge_hint(cid: str) -> str:
    for prefix, hint in DRIFT_CONVERGE_HINT.items():
        if (cid or "").startswith(prefix):
            return hint
    return "declared converge playbook for the finding class"


# Stage-1 ansible actuation (OPS-3876): dry-run only. For each
# would-assess-drift verdict, run the mapped playbook with
# --check --diff and record what ansible WOULD change. Check mode
# never mutates; the ledger entry is the Stage-2 evidence base.
# Disabled unless DISPATCH_ITERATION_DRYRUN=1 (or run_once(dry_run=True)).
DRYRUN_ENV = "DISPATCH_ITERATION_DRYRUN"
DRYRUN_MAX = int(os.environ.get("DISPATCH_ITERATION_DRYRUN_MAX", "5"))
DRYRUN_TIMEOUT = int(os.environ.get("DISPATCH_ITERATION_DRYRUN_TIMEOUT", "300"))
# Scheduled canaries get their own budget — they must not starve
# behind (or crowd out) card-driven checks; each can still hit the
# per-playbook timeout.
CANARY_MAX = int(os.environ.get("DISPATCH_ITERATION_CANARY_MAX", "3"))
AUDIT_MAX = int(os.environ.get("DISPATCH_ITERATION_AUDIT_MAX", "2"))

# runner-auto-<host> cards are per-host findings — scope the check to
# that host or a fleet playbook --check takes >10min (measured
# 2026-12-31: deploy-runner-tools fleet check exceeded 180s x5).
DRYRUN_HOST_LIMITS = {"idc03", "tony-dell", "tony-omen", "tony-macbook",
                      "mn01", "con01", "idc02", "kk-mac", "kk-macbook"}


def _bounded(cmd: list, secs: int) -> tuple[list, int]:
    """Wrap cmd in `timeout -k` so expiry kills the whole process group.

    subprocess.run(timeout=...) only signals the direct child — for
    ansible-run.sh that is the bash wrapper, so ansible-playbook and its
    forked workers survive as orphans stuck writing results to dead
    pipes (zombie playbook processes, card
    zombie-ansible-playbook-processes-on-ton-2ce972). timeout(1) puts
    the command in its own process group and signals the group,
    reaching grandchildren. Returns (argv, subprocess-timeout-backstop);
    the backstop only fires if timeout(1) itself wedges. Without a
    timeout binary (non-Linux) fall back to the unwrapped command +
    plain timeout.
    """
    t = shutil.which("timeout")
    if not t:
        return list(cmd), secs
    return [t, "-k", "30", str(secs), *cmd], secs + 90


def _dryrun_limit(cid: str) -> str | None:
    if (cid or "").startswith("runner-auto-"):
        host = cid[len("runner-auto-"):]
        if host in DRYRUN_HOST_LIMITS:
            return host
    return None

# drift-card id prefix -> repo-relative playbook for --check --diff.
# Only playbooks that exist are used; unmapped prefixes record
# skipped=no-playbook-mapped (honest coverage, not silent drops).
# Superseded by the SSOT ansible_actuation policy table (OPS-3925) —
# kept as the built-in fallback for hosts/checkouts without the table.
DRIFT_DRYRUN_PLAYBOOKS = [
    ("runner-auto-", "ansible/playbooks/deploy-runner-tools.yml"),
    ("runner-tool-drift", "ansible/playbooks/deploy-runner-tools.yml"),
    ("ansible-runner-tools-drift", "ansible/playbooks/deploy-runner-tools.yml"),
    ("ansible-log-shipper", "ansible/playbooks/log-shipper.yml"),
    ("ansible-host-software", "ansible/playbooks/software-update.yml"),
    ("ansible-network-drift", "ansible/playbooks/network-drift-audit.yml"),
    ("ansible-fleet-service-drift", "ansible/playbooks/fleet-health.yml"),
    ("ansible-worktree-audit", "ansible/playbooks/audit-worktrees.yml"),
]
_RECAP_CHANGED = re.compile(r"changed=(\d+)")
_RECAP_FAILED = re.compile(r"failed=(\d+)")
_RECAP_UNREACH = re.compile(r"unreachable=(\d+)")
# Per-host recap lines ("host : ok=N changed=N unreachable=N failed=N")
# and bare "host | UNREACHABLE!" markers — remediation needs the
# offending host set for its --limit scope (OPS-3866 sub-line).
_HOST_RECAP = re.compile(
    r"^([A-Za-z0-9_.-]+)\s*:\s*ok=\d+\s+changed=(\d+)\s+unreachable=(\d+)"
    r"\s+failed=(\d+)")
_UNREACH_MARK = re.compile(r"^([A-Za-z0-9_.-]+)\s*\|\s*UNREACHABLE!")

_POLICY_CACHE: dict = {}


def _default_actuation_policy() -> dict:
    """Built-in fallback mirroring the SSOT table: the check rows from
    DRIFT_DRYRUN_PLAYBOOKS (mode=check) + the single apply row."""
    pol = {}
    for prefix, rel in DRIFT_DRYRUN_PLAYBOOKS:
        key = Path(rel).stem
        row = pol.setdefault(key, {"playbook": rel, "mode": "check",
                                   "card_classes": []})
        row["card_classes"].append("^" + re.escape(prefix))
    pol["deploy-runner-tools"].update({
        "mode": "apply", "host_scope": "card-id", "max_changes": 50,
        "apply_env": APPLY_RUNNER_TOOLS_ENV})
    return pol


def _actuation_policy(repo: Path) -> dict:
    """Playbook-key -> policy row from
    ssot.production-lines.yml lines.infra-actuation.ansible_actuation.
    The SSOT table wins; built-in defaults keep older checkouts honest
    (same playbooks, same apply gate)."""
    key = str(repo)
    if key in _POLICY_CACHE:
        return _POLICY_CACHE[key]
    policy = None
    ssot = (repo / "docs" / "ssot" / "infrastructure"
            / "ssot.production-lines.yml")
    try:
        import yaml  # lazy — runner hosts may lack it
        data = yaml.safe_load(ssot.read_text())
        tbl = (((data or {}).get("lines") or {}).get("infra-actuation")
               or {}).get("ansible_actuation")
        if isinstance(tbl, dict) and tbl:
            policy = {str(k): dict(v) for k, v in tbl.items()
                      if isinstance(v, dict) and v.get("playbook")}
    except Exception:
        policy = None
    if not policy:
        policy = _default_actuation_policy()
    _POLICY_CACHE[key] = policy
    return policy


def _policy_rows_for_card(cid: str, policy: dict) -> list:
    """ALL policy rows whose card_classes regex matches the card id, in
    table order (first = primary/owner). A drift finding can span
    several remediation surfaces — e.g. runner-auto-<host> bootstrap
    violations split across deploy-runner-tools (installed tools),
    local-bin-repo-converge (deploys-registry drift) and fleet-repo-sync
    (checkout sha / clone staleness) — so actuation checks every mapped
    playbook instead of only the first match (OPS-3866 sensor-mismatch
    card runner-drift-sensor-mismatch-deploy-runn-cbb798)."""
    out = []
    for key, row in policy.items():
        for pat in row.get("card_classes") or []:
            try:
                if re.search(str(pat), cid or ""):
                    out.append((key, row))
                    break
            except re.error:
                continue
    return out


def _policy_for_card(cid: str, policy: dict) -> tuple[str, dict] | None:
    """First (primary) policy row whose card_classes match the card id."""
    rows = _policy_rows_for_card(cid, policy)
    return rows[0] if rows else None


def _dryrun_playbook_for(cid: str, policy: dict | None = None) -> str | None:
    if policy is not None:
        hit = _policy_for_card(cid, policy)
        return hit[1]["playbook"] if hit else None
    for prefix, rel in DRIFT_DRYRUN_PLAYBOOKS:
        if (cid or "").startswith(prefix):
            return rel
    return None


def run_playbook_check(repo: Path, playbook_rel: str,
                       timeout: int = DRYRUN_TIMEOUT,
                       limit: str | None = None,
                       apply_var: str | None = None,
                       runner=None) -> dict:
    """ansible-playbook --check --diff. Check mode is read-only by
    contract; `runner` is injectable for tests. Prefers the canonical
    scripts/ansible-run.sh wrapper (pins ansible.cfg + vault, appends
    to the ansible-runs ledger) when present. `apply_var` names the
    playbook's gate var — passed as -e <var>=true so gated tasks run
    under --check exactly as the converge census lane ran them."""
    pb = repo / playbook_rel
    if not pb.exists():
        return {"skipped": f"playbook missing: {playbook_rel}"}
    if runner is None:
        wrapper = repo / "scripts" / "ansible-run.sh"
        extra = []
        if limit:
            extra += ["--limit", limit]
        if apply_var:
            extra += ["-e", f"{apply_var}=true"]
        if wrapper.exists():
            argv = [str(wrapper), playbook_rel.removeprefix("ansible/"),
                    "--check", "--diff", *extra]
        else:
            exe = shutil.which("ansible-playbook")
            if not exe:
                return {"skipped": "ansible-playbook not on PATH"}
            argv = [exe, playbook_rel, "--check", "--diff", *extra]

        def runner():
            cargv, stimeout = _bounded(argv, timeout)
            return subprocess.run(cargv, cwd=repo, capture_output=True,
                                  text=True, timeout=stimeout)
    try:
        r = runner()
    except subprocess.TimeoutExpired:
        return {"error": f"timeout after {timeout}s"}
    except Exception as e:  # noqa: BLE001 — ledger must record, not crash
        return {"error": f"{type(e).__name__}: {e}"}
    if r.returncode == 124:
        return {"error": f"timeout after {timeout}s"}
    out = (r.stdout or "") + (r.stderr or "")
    changed = sum(int(m) for m in _RECAP_CHANGED.findall(out))
    res = {"playbook": playbook_rel, "rc": r.returncode,
           "changed": changed}
    if limit:
        res["limit"] = limit
    tail = [ln for ln in out.splitlines() if ln.strip()][-5:]
    if tail:
        res["tail"] = tail
    return res


# Stage-2 apply (OPS-3876, armed 2027-01-01): the ONLY real-mutation
# path in the loop. runner-auto-<host> drift findings whose dry-run
# check shows changed>0 get ONE real apply of deploy-runner-tools.yml
# --limit <host> with -e card_id for the ansible-runs ledger + board
# comment. The check IS the gate: next tick's --check must show
# changed=0 or the finding refires. Everything else stays dry-run.
APPLY_RUNNER_TOOLS_ENV = "DISPATCH_ITERATION_APPLY_RUNNER_TOOLS"
# Generic apply master switch (OPS-3866 sub-line): audit remediation
# rows arm per-playbook via their own apply_env, but the tick-level
# apply flag still needs a master — DISPATCH_ITERATION_APPLY=1 arms
# every declared apply row without borrowing the runner-tools name.
# APPLY_RUNNER_TOOLS_ENV stays as the legacy master for back-compat.
APPLY_MASTER_ENVS = (APPLY_RUNNER_TOOLS_ENV, "DISPATCH_ITERATION_APPLY")
# Apply escalation (OPS-3927): a real apply that keeps finding drift
# (persistent changed>0 across ticks) or keeps failing must not refire
# forever — cap consecutive applies and consecutive failures per card,
# then block + surface for human triage.
APPLY_MAX = int(os.environ.get("DISPATCH_ITERATION_APPLY_MAX", "5"))
APPLY_FAIL_MAX = int(os.environ.get("DISPATCH_ITERATION_APPLY_FAIL_MAX", "3"))
# OPS-3957: a finding whose --check stays clean while the card remains
# open is drift the mapped playbook cannot see (checkout-sha staleness,
# local-bin/manual-delivery drift, probe disagreement). After
# ASSESS_CLEAN_MAX consecutive clean checks, escalate to would-card
# instead of refiring would-assess-drift forever.
ASSESS_CLEAN_MAX = int(os.environ.get(
    "DISPATCH_ITERATION_ASSESS_CLEAN_MAX", "24"))


def _load_apply_state(state_dir: Path | None) -> dict:
    if not state_dir:
        return {}
    try:
        return json.loads((state_dir / "apply-state.json").read_text())
    except Exception:
        return {}


def _save_apply_state(state_dir: Path | None, state: dict) -> None:
    if not state_dir:
        return
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "apply-state.json").write_text(json.dumps(state))
    except Exception:
        pass


# Audit finding state (OPS-3866 sub-line): mode:audit rows persist
# their open findings here so the assess->check->apply->verify loop
# survives across ticks — audits run on cadence (hourly..weekly) but
# remediation checks run every tick. A clean audit (rc=0, findings=0)
# resolves the record; an errored/missing audit run leaves it
# untouched (never resolve on unknown state).
def _load_audit_state(state_dir: Path | None) -> dict:
    if not state_dir:
        return {}
    try:
        d = json.loads((state_dir / "audit-state.json").read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_audit_state(state_dir: Path | None, state: dict) -> None:
    if not state_dir:
        return
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "audit-state.json").write_text(json.dumps(state))
    except Exception:
        pass


def run_playbook_audit(repo: Path, playbook_rel: str,
                       timeout: int = DRYRUN_TIMEOUT,
                       runner=None) -> dict:
    """mode=audit (OPS-3930): run an audit-*.yml producer playbook —
    these are read-only by contract (COLLECT producers in the
    production-lines taxonomy). No --check: the playbook's job IS to
    look. Parses the recap for failed/unreachable/changed; findings
    become would-card plan items upstream."""
    pb = repo / playbook_rel
    if not pb.exists():
        return {"skipped": f"playbook missing: {playbook_rel}"}
    if runner is None:
        wrapper = repo / "scripts" / "ansible-run.sh"
        if wrapper.exists():
            argv = [str(wrapper), playbook_rel.removeprefix("ansible/")]
        else:
            exe = shutil.which("ansible-playbook")
            if not exe:
                return {"skipped": "ansible-playbook not on PATH"}
            argv = [exe, playbook_rel]

        def runner():
            cargv, stimeout = _bounded(argv, timeout)
            return subprocess.run(cargv, cwd=repo, capture_output=True,
                                  text=True, timeout=stimeout)
    try:
        r = runner()
    except subprocess.TimeoutExpired:
        return {"error": f"timeout after {timeout}s"}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    if r.returncode == 124:
        return {"error": f"timeout after {timeout}s"}
    out = (r.stdout or "") + (r.stderr or "")
    res = {"playbook": playbook_rel, "rc": r.returncode,
           "changed": sum(int(m) for m in _RECAP_CHANGED.findall(out)),
           "failed": sum(int(m) for m in _RECAP_FAILED.findall(out)),
           "unreachable": sum(int(m)
                              for m in _RECAP_UNREACH.findall(out))}
    res["findings"] = res["failed"] + res["unreachable"]
    # Offending-host extraction for remediation --limit scoping.
    # `changed` is deliberately NOT a finding trigger: audit playbooks
    # rewrite their report artifacts every run, so changed>0 fires on
    # report churn (including the run that resolves the drift) and a
    # finding keyed on it could never verify-clean. failed/unreachable
    # are the unambiguous signals; changed hosts are recorded for
    # context only.
    bad_hosts, changed_hosts = set(), set()
    for ln in out.splitlines():
        s = ln.strip()
        m = _UNREACH_MARK.match(s)
        if m:
            bad_hosts.add(m.group(1))
            continue
        m = _HOST_RECAP.match(s)
        if not m:
            continue
        host, chg, unreach, failed = (m.group(1), int(m.group(2)),
                                      int(m.group(3)), int(m.group(4)))
        if failed or unreach:
            bad_hosts.add(host)
        if chg:
            changed_hosts.add(host)
    res["finding_hosts"] = sorted(bad_hosts)
    res["changed_hosts"] = sorted(changed_hosts)
    tail = [ln for ln in out.splitlines() if ln.strip()][-5:]
    if tail:
        res["tail"] = tail
    return res


def _row_applyable(row: dict | None, playbook_rel: str) -> bool:
    """Stage-2 apply gate for ONE policy row: mode=apply + apply_env
    flag set + the row's playbook is the one that was checked."""
    if not isinstance(row, dict) or row.get("mode") != "apply":
        return False
    env = str(row.get("apply_env") or "")
    if env and os.environ.get(env) != "1":
        return False
    return str(row.get("playbook") or "") == playbook_rel


def _is_applyable(cid: str, playbook_rel: str,
                  policy: dict | None = None,
                  repo: Path | None = None) -> bool:
    """Stage-2 apply gate, generalized (OPS-3925): the card's primary
    policy row must be mode=apply, its apply_env flag set, and the
    check's changed count within max_changes. deploy-runner-tools stays
    the only armed row."""
    hit = _policy_for_card(cid, policy or {})
    if not hit:
        return False
    return _row_applyable(hit[1], playbook_rel)


def _row_max_changes(row: dict | None) -> int:
    try:
        return int((row or {}).get("max_changes") or 0)
    except (TypeError, ValueError):
        return 0


def _apply_max_changes(cid: str, policy: dict) -> int:
    hit = _policy_for_card(cid, policy)
    return _row_max_changes(hit[1]) if hit else 0


def run_playbook_apply(repo: Path, playbook_rel: str,
                       card_id: str, limit: str | None = None,
                       timeout: int = DRYRUN_TIMEOUT,
                       runner=None, apply_var: str | None = None) -> dict:
    """Real apply — the single Stage-2 mutation path. Only reachable
    for policy mode=apply rows via _is_applyable. `apply_var` names the
    playbook's gate var — passed as -e <var>=true so gated tasks
    actually remediate (same contract as the check side; without it a
    gated converge apply would run detect-only and report a false
    clean)."""
    pb = repo / playbook_rel
    if not pb.exists():
        return {"error": f"playbook missing: {playbook_rel}"}
    if runner is None:
        wrapper = repo / "scripts" / "ansible-run.sh"
        extra = ["-e", f"card_id={card_id}"]
        if apply_var:
            extra += ["-e", f"{apply_var}=true"]
        if limit:
            extra += ["--limit", limit]
        if wrapper.exists():
            argv = [str(wrapper), playbook_rel.removeprefix("ansible/"),
                    *extra]
        else:
            exe = shutil.which("ansible-playbook")
            if not exe:
                return {"error": "ansible-playbook not on PATH"}
            argv = [exe, playbook_rel, *extra]

        def runner():
            cargv, stimeout = _bounded(argv, timeout)
            return subprocess.run(cargv, cwd=repo, capture_output=True,
                                  text=True, timeout=stimeout)
    try:
        r = runner()
    except subprocess.TimeoutExpired:
        return {"error": f"timeout after {timeout}s"}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    if r.returncode == 124:
        return {"error": f"timeout after {timeout}s"}
    out = (r.stdout or "") + (r.stderr or "")
    changed = sum(int(m) for m in _RECAP_CHANGED.findall(out))
    res = {"playbook": playbook_rel, "rc": r.returncode,
           "changed": changed, "card_id": card_id}
    if limit:
        res["limit"] = limit
    tail = [ln for ln in out.splitlines() if ln.strip()][-5:]
    if tail:
        res["tail"] = tail
    return res


def _actuation_dryrun(plan: list, repo: Path, dry_run: bool,
                      apply: bool = False, runner=None,
                      apply_runner=None,
                      iteration: int = 0,
                      state_dir: Path | None = None) -> list | None:
    """Annotate would-assess-drift plan items with would_apply results.
    Policy-table driven (OPS-3925): each finding's card_classes match
    picks the check playbook; mode=apply rows whose check shows
    0 < changed <= max_changes get one real apply (card_id ledger).
    Rows with every_ticks also run scheduled canary checks. Returns
    the results list for the record, or None when disabled."""
    if not dry_run:
        return None
    policy = _actuation_policy(repo)
    a_state = _load_apply_state(state_dir)
    audit_state = _load_audit_state(state_dir)
    results = []
    # OPS-3956: rotate the assessment window — plan order is stable, so
    # a fixed DRYRUN_MAX starved every finding past the cap permanently.
    # Rotating by iteration gives each finding a turn within
    # ceil(n/DRYRUN_MAX) ticks.
    assess = [p for p in plan if p.get("verdict") == "would-assess-drift"]
    if len(assess) > DRYRUN_MAX and iteration:
        start = iteration % len(assess)
        assess = assess[start:] + assess[:start]
    checks_run = 0
    for p in assess:
        cid = p.get("id") or ""
        explicit_rel = p.get("playbook_rel")
        # (skey, row, rel, apply_var) per mapped check. Explicit
        # playbook_rel items (census pairs, audit-remediate) stay
        # single-playbook — their apply gate still resolves by card id.
        # Drift findings check EVERY matching policy row so a finding
        # whose violations span several remediation surfaces gets
        # evidence from each (sensor-mismatch fix).
        pairs = []
        if explicit_rel:
            pairs.append((None, None, explicit_rel, p.get("apply_var")))
        else:
            seen_pb = set()
            for key, row in _policy_rows_for_card(cid, policy):
                rel = row.get("playbook")
                if not rel or rel in seen_pb:
                    continue
                seen_pb.add(rel)
                pairs.append((key, row, rel,
                              row.get("apply_var") or p.get("apply_var")))
            if not pairs:
                fb = _dryrun_playbook_for(cid)
                if fb:
                    pairs.append((None, None, fb, p.get("apply_var")))
        if not pairs or not pairs[0][2]:
            p["would_apply"] = {"skipped": "no check-mode playbook mapped"}
            continue
        limit = p.get("host_limit") or _dryrun_limit(cid)
        item_results = []
        for skey, _row, rel, avar in pairs:
            if checks_run >= DRYRUN_MAX:
                res = {"playbook": rel,
                       "skipped": f"dry-run cap {DRYRUN_MAX}/tick"}
            else:
                res = run_playbook_check(repo, rel, limit=limit,
                                         apply_var=avar, runner=runner)
                res["id"] = cid
                if skey:
                    res["policy"] = skey
                # Only real ansible invocations consume the per-tick
                # budget — a missing-playbook skip is a repo error, not
                # a fleet probe.
                if res.get("playbook"):
                    checks_run += 1
                results.append(res)
            item_results.append((skey, _row, res))
        p["would_apply"] = item_results[0][2]
        if len(item_results) > 1:
            p["would_apply_extra"] = [r for _s, _r, r in item_results[1:]]
        # OPS-3957: consecutive clean checks on a still-open finding
        # mean every mapped playbook can't see the drift class —
        # escalate after ASSESS_CLEAN_MAX instead of refiring forever.
        # The streak only advances when ALL mapped checks produced a
        # verdict this tick; a capped/skipped check pauses it (partial
        # coverage is not evidence of clean).
        st = a_state.get(cid) or {"applies": 0, "fails": 0, "clean": 0}
        plays = st.setdefault("plays", {})
        complete = all(r.get("rc") is not None or "error" in r
                       for _s, _r, r in item_results)
        if complete:
            st["clean"] = st.get("clean", 0) + 1 \
                if all(r.get("rc") == 0 and r.get("changed", 0) == 0
                       for _s, _r, r in item_results) else 0
        a_state[cid] = st
        # audit-remediate items verify via the AUDIT cadence (up to
        # 168 ticks), not the check — post-apply clean checks are the
        # expected state, so the clean-streak escalation only applies
        # before the first apply (remediation playbook can't see the
        # drift class).
        clean_escalate = st["clean"] >= ASSESS_CLEAN_MAX and not (
            p.get("audit_finding") and st.get("applies", 0))
        if clean_escalate:
            p["would_apply"]["apply_blocked"] = (
                f"check clean {st['clean']} consecutive ticks but "
                "finding still open — drift class outside every "
                "mapped playbook's coverage (checkout-sha/local-bin/"
                "manual delivery) — needs repo-sync or manual triage")
            p["apply_blocked"] = True
        # Stage-2 gate per mapped playbook: policy mode=apply +
        # apply_env armed + check proved bounded drift -> real apply,
        # same host scope. Apply escalation (OPS-3927): streak caps
        # stop infinite refire on persistent drift or repeated
        # failure. The primary (first) check keeps the legacy
        # top-level applies/fails counters; secondary playbooks get
        # per-row slots under plays.<policy-key>.
        for idx, (skey, row, res) in enumerate(item_results):
            rel = res.get("playbook") or pairs[idx][2]
            if explicit_rel:
                applyable = apply and _is_applyable(
                    cid, rel, policy=policy, repo=repo)
                max_chg = _apply_max_changes(cid, policy)
            else:
                applyable = apply and _row_applyable(row, rel)
                max_chg = _row_max_changes(row)
            if not (applyable and res.get("rc") == 0 and max_chg > 0
                    and 0 < res.get("changed", 0) <= max_chg):
                continue
            pst = st if idx == 0 else plays.setdefault(
                skey or rel, {"applies": 0, "fails": 0})
            if pst.get("applies", 0) >= APPLY_MAX \
                    or pst.get("fails", 0) >= APPLY_FAIL_MAX:
                res["apply_blocked"] = (
                    f"apply streak cap (applies={pst.get('applies')} "
                    f"fails={pst.get('fails')}) — needs human triage")
                p["apply_blocked"] = True
                p["would_apply"].setdefault(
                    "apply_blocked",
                    f"{rel}: {res['apply_blocked']}"
                    if idx else res["apply_blocked"])
                continue
            ares = run_playbook_apply(repo, rel, card_id=cid,
                                      limit=limit,
                                      runner=apply_runner,
                                      apply_var=pairs[idx][3])
            res["applied"] = ares
            if idx == 0:
                p["applied"] = ares
            else:
                p.setdefault("applied_extra", []).append(
                    {"playbook": rel, "result": ares})
            if ares.get("rc") == 0:
                pst["applies"] = pst.get("applies", 0) + 1
                pst["fails"] = 0
            else:
                pst["fails"] = pst.get("fails", 0) + 1
    _save_apply_state(state_dir, a_state)
    # Scheduled canaries: converge playbooks double as drift detectors —
    # a --check that reports changed>0 IS the finding, card or not.
    canary_n = 0
    for key, row in policy.items():
        if row.get("mode") == "audit":
            continue  # audit rows run via run_playbook_audit below
        every = row.get("every_ticks")
        try:
            every = int(every)
        except (TypeError, ValueError):
            continue
        offset = int(row.get("tick_offset") or 0)
        if every <= 0 or iteration % every != offset % every:
            continue
        if canary_n >= CANARY_MAX:
            results.append({"id": f"canary:{key}",
                            "skipped": f"canary cap {CANARY_MAX}/tick"})
            continue
        canary_n += 1
        res = run_playbook_check(repo, row["playbook"],
                                 apply_var=row.get("apply_var"),
                                 runner=runner)
        res["id"] = f"canary:{key}"
        res["scheduled"] = True
        # OPS-3928: a canary --check reporting changed>0 IS drift
        # evidence — flag it so run_once can promote it to a finding.
        if res.get("rc") == 0 and res.get("changed", 0) > 0:
            res["drift_detected"] = True
        results.append(res)
    # mode=audit rows (OPS-3930): audit-*.yml producers run on their own
    # cadence — findings (failed/unreachable hosts) become would-card
    # candidates upstream. Separate budget: audit playbooks are slower
    # than converge checks.
    audit_n = 0
    for key, row in policy.items():
        if row.get("mode") != "audit":
            continue
        every = row.get("every_ticks")
        try:
            every = int(every)
            offset = int(row.get("tick_offset") or 0)
        except (TypeError, ValueError):
            continue
        if every <= 0 or iteration % every != offset % every:
            continue
        if audit_n >= AUDIT_MAX:
            results.append({"id": f"audit:{key}",
                            "skipped": f"audit cap {AUDIT_MAX}/tick"})
            continue
        audit_n += 1
        res = run_playbook_audit(repo, row["playbook"], runner=runner)
        res["id"] = f"audit:{key}"
        res["scheduled"] = True
        res["mode"] = "audit"
        if res.get("rc") == 0 and res.get("findings", 0) > 0:
            res["drift_detected"] = True
        # Audit finding state (OPS-3866 sub-line): findings open a
        # persisted record that run_once re-emits as would-assess-drift
        # items until a clean audit resolves it; rc!=0/error leaves the
        # record untouched — an unknown audit run is not a verdict.
        if res.get("rc") == 0:
            if res.get("findings", 0) > 0:
                st = audit_state.get(key) or {}
                st.update({
                    "open": True,
                    "findings": res.get("findings"),
                    "failed": res.get("failed"),
                    "unreachable": res.get("unreachable"),
                    "changed": res.get("changed"),
                    "hosts": res.get("finding_hosts") or [],
                    "changed_hosts": res.get("changed_hosts") or [],
                    "last_seen": now_iso(),
                })
                st.setdefault("first_seen", now_iso())
                audit_state[key] = st
            elif (audit_state.get(key) or {}).get("open"):
                audit_state[key]["open"] = False
                audit_state[key]["resolved_at"] = now_iso()
                res["resolved_finding"] = True
        results.append(res)
    _save_audit_state(state_dir, audit_state)
    return results

# Phase-3 resource model: per-line activation slots. devin is live
# (devin_lane inflight vs effective_cap); the rest are declared
# conservative capacities — shadow mode measures, phase 6 enforces.
STATIC_LINE_CAPACITY = {
    "agent-work/free-opencode": 4,   # idc02/con01/mn01/tony-omen pool
    "agent-work/antigravity": 3,     # agy runner pool: con01/mn01/omen
    "agent-work/claude": 2,
    "agent-work/kk_mac_local": 1,
    "agent-work/nlm_batch": 2,
    "agent-work/hermes": 1,
}
OPENCODE_POOL_HOSTS = ["idc02", "con01", "mn01", "tony-omen"]
HOST_LOAD_MAX = 12.0        # 1-min load above this = host not claimable
HOST_MEM_MIN_GB = 4         # mem_avail below this = host not claimable


def now_iso() -> str:
    return datetime.now(_BANGKOK).isoformat(timespec="seconds")


def fetch_json(api: str, path: str, timeout: int = FETCH_TIMEOUT):
    """GET-only client. There is intentionally no POST helper — shadow
    mode must be structurally incapable of mutating the board."""
    url = api.rstrip("/") + path
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _get(fetch, api: str, path: str, out: dict, key: str) -> dict | None:
    try:
        data = fetch(api, path)
        out[key] = {"ok": True}
        return data if isinstance(data, dict) else {"_raw": data}
    except Exception as e:
        out[key] = {"ok": False, "error": str(e)[:200]}
        return None


def _collect_ci_failures(repo: Path, run=subprocess.run) -> dict:
    """OPS-3930-A: failed master workflow runs via `gh run list`.

    One call per bad conclusion with server-side --status/--created
    filters. An unfiltered `--limit N` window only reaches ~1-2h of
    runs at current CI volume (~20 runs/h on master), so failures
    would age out of the listing long before CI_MAX_AGE_H — per-status
    queries keep the full 72h window for the signal we actually want.
    Returns {"ok": True, "repo": slug, "runs": [...]} on success,
    {"ok": True, "skipped": reason} when no GitHub origin remote exists
    (structural absence, e.g. test fixtures), or {"ok": False,
    "error": ...} when every gh call fails. Partial call failures
    still return ok with "error" summarizing them. Never raises."""
    try:
        slug = os.environ.get("ITERATION_CI_REPO", "").strip()
        if not slug:
            proc = run(["git", "-C", str(repo), "remote", "get-url",
                        "origin"], capture_output=True, text=True,
                       timeout=15)
            url = (proc.stdout or "").strip()
            m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$",
                          url)
            slug = m.group(1) if m else ""
        if not slug:
            # SSH-config host aliases (e.g. gh-chaba:tonezzz/chaba.git on
            # idc03) don't match the github.com regex — let gh resolve
            # the remote itself. gh missing/failing just falls through
            # to the recorded skip.
            proc = run(["gh", "repo", "view", "--json", "nameWithOwner"],
                       capture_output=True, text=True,
                       timeout=CI_GH_TIMEOUT, cwd=str(repo))
            if proc.returncode == 0:
                try:
                    slug = (json.loads(proc.stdout or "{}")
                            .get("nameWithOwner") or "")
                except Exception:
                    slug = ""
        if not slug:
            return {"ok": True, "skipped": "no github origin remote",
                    "runs": []}
        cutoff = time.time() - CI_MAX_AGE_H * 3600
        cutoff_iso = datetime.fromtimestamp(
            cutoff, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        merged: dict = {}
        errors = []
        for conclusion in CI_BAD_CONCLUSIONS:
            proc = run(
                ["gh", "run", "list", "--repo", slug, "--branch", "master",
                 "--status", conclusion,
                 "--created", f">={cutoff_iso}",
                 "--limit", str(CI_RUN_LIMIT),
                 "--json", "databaseId,workflowName,headSha,headBranch,"
                           "status,conclusion,url,createdAt,displayTitle"],
                capture_output=True, text=True, timeout=CI_GH_TIMEOUT)
            if proc.returncode != 0:
                errors.append(((proc.stderr or "").strip()[:200]
                                or f"gh exit {proc.returncode}"))
                continue
            try:
                rows = json.loads(proc.stdout or "[]")
            except Exception:
                rows = []
            for r in rows:
                if isinstance(r, dict) and r.get("databaseId") is not None:
                    merged[r["databaseId"]] = r
        if not merged and errors:
            return {"ok": False, "error": errors[0]}
        runs = []
        for r in sorted(merged.values(),
                        key=lambda r: str(r.get("createdAt") or ""),
                        reverse=True):
            if r.get("status") != "completed" \
                    or r.get("conclusion") not in CI_BAD_CONCLUSIONS:
                continue
            try:
                ts = datetime.fromisoformat(
                    str(r.get("createdAt") or "")
                    .replace("Z", "+00:00")).timestamp()
            except Exception:
                ts = 0.0
            if ts and ts < cutoff:
                continue
            runs.append({
                "databaseId": r.get("databaseId"),
                "workflowName": r.get("workflowName") or "",
                "displayTitle": r.get("displayTitle") or "",
                "headSha": r.get("headSha") or "",
                "headBranch": r.get("headBranch") or "",
                "conclusion": r.get("conclusion") or "",
                "url": r.get("url") or "",
                "createdAt": r.get("createdAt") or "",
            })
        out = {"ok": True, "repo": slug, "runs": runs}
        if errors:
            out["error"] = "; ".join(errors)[:200]
        return out
    except FileNotFoundError as e:
        return {"ok": False, "error": f"missing binary: {e.filename}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "gh/git timeout"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def collect(fetch, api: str, repo: Path) -> tuple[dict, dict]:
    """One pass over every signal source. Returns (payloads, health)."""
    p: dict = {}
    health: dict = {}

    p["queue"] = _get(fetch, api, "/queue", health, "queue")
    p["cards"] = _get(
        fetch, api,
        "/cards?fields=id,ref,title,column,priority,updated,action_status,"
        "awaiting_action,spec,brief,action,requests,claim,review_kind,tags,"
        "ansible,program",
        health, "cards")
    p["devin_lane"] = _get(fetch, api, "/devin-lane", health, "devin_lane")
    p["brake"] = _get(fetch, api, "/brake", health, "brake")
    p["needs_you"] = _get(fetch, api, "/board/needs-you", health, "needs_you")
    p["fleet_vitals"] = _get(fetch, api, "/fleet-vitals", health, "fleet_vitals")

    # Local state files — present only on hosts that run the producers.
    jhs = Path(os.environ.get(
        "JOB_HEALTH_STATE",
        Path.home() / ".local" / "state" / "job-health-sweep.json"))
    try:
        d = json.loads(jhs.read_text())
        jobs = d.get("jobs") or {}
        bad = {n: j for n, j in jobs.items()
               if isinstance(j, dict) and j.get("state") not in (None, "ok")}
        p["job_health"] = {"host": d.get("host"),
                           "last_run": d.get("last_run"),
                           "jobs_total": len(jobs), "jobs_bad": bad}
        health["job_health"] = {"ok": True}
    except FileNotFoundError:
        p["job_health"] = None
        health["job_health"] = {"ok": False, "error": "no local file"}
    except Exception as e:
        p["job_health"] = None
        health["job_health"] = {"ok": False, "error": str(e)[:200]}

    # converge-check census state — per-pair verdicts from the rotating
    # digest lane (OPS-3886). The state file lives on the converge-check
    # host (tony-dell); absent elsewhere -> recorded degradation, never
    # fatal. Only actionable statuses are carried forward.
    cc_state = Path(os.environ.get(
        "CONVERGE_STATE",
        Path.home() / ".local" / "state" / "converge-check.json"))
    try:
        d = json.loads(cc_state.read_text())
        cen = d.get("census") or {}
        actionable = {k: v for k, v in cen.items()
                      if isinstance(v, dict) and v.get("last_status")
                      in ("drift", "error", "unreachable")}
        p["converge_census"] = {"path": str(cc_state),
                                "pairs": actionable}
        health["converge_census"] = {"ok": True,
                                     "actionable": len(actionable),
                                     "total": len(cen)}
    except FileNotFoundError:
        p["converge_census"] = None
        health["converge_census"] = {"ok": False,
                                     "error": "no local file"}
    except Exception as e:
        p["converge_census"] = None
        health["converge_census"] = {"ok": False,
                                     "error": str(e)[:200]}

    # Opencode lane stage evidence — stage.json is per-host state, so
    # only the tick host's own stage is visible (remote pool hosts are
    # unreachable from a GET-only tick). Absent file = host doesn't run
    # the lane -> skipped-ok, never a degradation.
    oc_base = Path(os.environ.get("OPENCODE_LANE_STATE") or
                   (Path(os.environ.get("XDG_STATE_HOME") or
                         Path.home() / ".local" / "state")
                    / "opencode-lane"))
    sf = oc_base / "stage.json"
    try:
        d = json.loads(sf.read_text())
        p["opencode_stage"] = {
            "stage": d.get("current_stage"),
            "jobs_completed": d.get("jobs_completed") or {},
            "review_due": d.get("review_due"),
            "path": str(sf)}
        health["opencode_stage"] = {"ok": True}
    except FileNotFoundError:
        p["opencode_stage"] = None
        health["opencode_stage"] = {"ok": True,
                                    "skipped": "no stage.json"}
    except Exception as e:
        p["opencode_stage"] = None
        health["opencode_stage"] = {"ok": False,
                                    "error": str(e)[:200]}

    cif = _collect_ci_failures(repo)
    p["ci_failures"] = cif
    health["ci_failures"] = {
        "ok": bool(cif.get("ok")),
        "skipped": cif.get("skipped"),
        "error": cif.get("error"),
        "failed_runs": len(cif.get("runs") or []),
    }

    # Focus-inbox — newest entries only; full dir scan is the sweeps' job.
    inbox = repo / "docs" / "ssot" / "focus-inbox"
    try:
        files = sorted(inbox.glob("*.yml"), key=lambda f: f.stat().st_mtime,
                       reverse=True)[:20]
        entries = []
        for f in files:
            try:
                head = f.read_text(errors="replace")[:2000]
                entries.append({"file": f.name, "head": head})
            except Exception:
                pass
        p["focus_inbox"] = {"dir": str(inbox), "entries": entries}
        health["focus_inbox"] = {"ok": True, "count": len(entries)}
    except Exception as e:
        p["focus_inbox"] = None
        health["focus_inbox"] = {"ok": False, "error": str(e)[:200]}

    return p, health


def _act(card: dict) -> dict:
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _as_dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _as_list(v) -> list:
    return v if isinstance(v, list) else []


def _open_requests(card: dict) -> list:
    return [r for r in (card.get("requests") or [])
            if isinstance(r, dict) and r.get("status") != "answered"]


def _age_days(updated: str, now: datetime) -> float:
    try:
        t = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=_BANGKOK)
        return max(0.0, (now - t).total_seconds() / 86400)
    except Exception:
        return 0.0


def catalog(payloads: dict, now: datetime) -> list[dict]:
    """Normalize collect output into deduped work items."""
    items: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, card: dict | None, **kw):
        cid = (card or {}).get("id") or kw.get("id") or ""
        key = f"{kind}:{cid or kw.get('ref') or len(items)}"
        if key in seen:
            return
        seen.add(key)
        items.append({"kind": kind, "id": cid,
                      "ref": (card or {}).get("ref") or "",
                      "title": ((card or {}).get("title") or "")[:120],
                      "column": (card or {}).get("column") or "",
                      **kw})

    cards = _as_list(_as_dict(payloads.get("cards")).get("cards"))
    card_by_id = {c.get("id"): c for c in cards if isinstance(c, dict)}

    queue = _as_dict(payloads.get("queue"))
    for q in _as_list(queue.get("queued")):
        if not isinstance(q, dict):
            continue
        add("queued", card_by_id.get(q.get("id")), id=q.get("id"),
            eligible=_as_list(q.get("eligible")),
            blocked=sorted(_as_dict(q.get("blocked")).keys()))
    for w in _as_list(queue.get("human_waiting")):
        if not isinstance(w, dict):
            continue
        add("wait", card_by_id.get(w.get("id")), id=w.get("id"),
            wait_kind=w.get("kind"), reason=str(w.get("reason") or "")[:160],
            next_action=str(w.get("next_action") or "")[:160])
    for c in _as_list(queue.get("claimed")):
        if not isinstance(c, dict):
            continue
        add("claimed", card_by_id.get(c.get("id")), id=c.get("id"),
            host=c.get("host") or "", status=c.get("status") or "")

    # Host-pin stalls (fleet-soft-host-pin): a queued card whose
    # action.target_host hard-pins it to a host missing from the
    # claimable set is invisible starvation — the pin vetoes every
    # other host. pin_soft convenience pins and lane_envelope pool
    # pins are exempt: soft pins legitimately appear eligible
    # fleet-wide once runners honor the stamp, and envelope pins are
    # pool contracts, not executor pins.
    for q in _as_list(queue.get("queued")):
        if not isinstance(q, dict):
            continue
        qc = card_by_id.get(q.get("id"))
        if not isinstance(qc, dict):
            continue
        qa = _act(qc)
        qth = str(qa.get("target_host") or "").strip()
        if not qth:
            continue
        if isinstance(qa.get("lane_envelope"), dict):
            continue
        soft = (_dispatch_repos.pin_is_soft(qc)
                if _dispatch_repos is not None
                else qa.get("pin_soft") is True)
        if soft:
            continue
        qelig = {str(h).replace("-", "_")
                 for h in _as_list(q.get("eligible"))}
        if qelig and qth.replace("-", "_") not in qelig:
            add("pin-stuck", qc, id=q.get("id"), pin_host=qth,
                eligible=sorted(qelig)[:8],
                executor=qa.get("executor") or "",
                age_days=round(_age_days(qc.get("updated"), now), 2))

    for c in cards:
        if not isinstance(c, dict):
            continue
        cid = c.get("id") or ""
        col = c.get("column") or ""
        a = _act(c)
        status = a.get("status") or ""
        awaiting = bool(c.get("awaiting_action"))

        drift = _is_drift_card(cid) and col != "done"
        if drift:
            add("drift-finding", c,
                executor=a.get("executor") or "",
                priority=c.get("priority") or "",
                age_days=round(_age_days(c.get("updated"), now), 2))
        if col == "backlog" and (c.get("spec") or c.get("brief")) \
                and not awaiting and status not in ("queued", "failed") \
                and not drift:
            # timer-alert-* are machine-generated findings — they need
            # triage/spec work before dispatch, not blind queueing
            # (auto_dispatch_batch.py excludes them for the same reason).
            kind = ("alert-triage" if cid.startswith("timer-alert-")
                    else "dispatch-candidate")
            add(kind, c,
                executor=a.get("executor") or "devin",
                task_type=a.get("type") or "",
                priority=c.get("priority") or "",
                age_days=round(_age_days(c.get("updated"), now), 2))
        if status in ("failed", "error") and col != "done":
            add("failed", c, status=status,
                executor=a.get("executor") or "",
                priority=c.get("priority") or "",
                age_days=round(_age_days(c.get("updated"), now), 2))
        if awaiting and status not in ("queued", "running", "claimed"):
            add("awaiting", c, open_requests=len(_open_requests(c)),
                age_days=round(_age_days(c.get("updated"), now), 2))

    ny = _as_list(_as_dict(payloads.get("needs_you")).get("items"))
    for it in ny:
        if not isinstance(it, dict):
            continue
        kind = it.get("kind") or ""
        view = it.get("card") or {}
        cid = view.get("id") if isinstance(view, dict) else None
        full = card_by_id.get(cid) if cid else None
        map_kind = {"request": "ask", "ask": "ask", "wait": "wait",
                    "stale-review": "review-stale", "stale-claim": "stale-claim",
                    "failed": "failed"}.get(kind)
        if map_kind:
            add(map_kind, full or {"id": cid, "ref": view.get("ref"),
                                   "title": view.get("title"),
                                   "column": view.get("column")},
                detail=(it.get("wait") or it.get("ask") or
                        it.get("request") or {}).get("reason")
                if isinstance(it.get("wait") or it.get("ask")
                              or it.get("request"), dict) else "")

    jh = payloads.get("job_health")
    if jh:
        for name, j in (jh.get("jobs_bad") or {}).items():
            add("job-failure", None, id=f"job:{jh.get('host')}:{name}",
                title=name, host=jh.get("host"),
                state=j.get("state"), consec=j.get("consec"),
                last_error=(j.get("last_error") or "")[:160])

    # converge-census pairs (OPS-3886 feed): pair keys are
    # "playbooks/<pb>.yml@<host>" relative to ansible/ — normalized to
    # repo-relative "ansible/playbooks/<pb>.yml" for the dry-run lane.
    cc = payloads.get("converge_census")
    if cc:
        for pair, st in (cc.get("pairs") or {}).items():
            pb, _, host = str(pair).partition("@")
            rel = pb if pb.startswith("ansible/") else f"ansible/{pb}"
            if st.get("last_status") == "drift":
                add("census-drift", None, id=pair, title=pb,
                    playbook=rel, host=host,
                    tier=st.get("tier") or "",
                    apply_var=st.get("apply_var") or "",
                    clean_streak=st.get("clean_streak"),
                    last_check=st.get("last_check"))
            elif (st.get("last_status") in ("error", "unreachable")
                    and (st.get("fail_streak") or 0) >= 3):
                add("census-check-error", None, id=pair, title=pb,
                    playbook=rel, host=host,
                    tier=st.get("tier") or "",
                    apply_var=st.get("apply_var") or "",
                    fail_streak=st.get("fail_streak"),
                    last_error=(st.get("last_error") or "")[:160])

    # Opencode lane stage (local tick host only — see collect note).
    # One informational item per tick so graduation progress lands in
    # iterations.jsonl and the retro can chart jobs_completed vs the
    # stage gates without ssh fanout.
    oc = payloads.get("opencode_stage")
    if oc:
        try:
            host = os.uname().nodename.split(".")[0]
        except Exception:
            host = ""
        add("lane-stage", None, id=f"lane-stage:{host}",
            title=f"opencode lane {oc.get('stage') or '?'} on {host}",
            stage=oc.get("stage") or "",
            jobs_completed=oc.get("jobs_completed") or {},
            review_due=oc.get("review_due") or "")

    # CI failures (OPS-3930-A): failed master workflow runs -> ci-finding
    # items. The item id is the run databaseId — stable across ticks, so
    # the prior-verdict streak dedupes repeat proposals; a card already
    # referencing the run (url or id in title/spec/comms) flips the
    # verdict to observe instead of re-proposing forever.
    ci = payloads.get("ci_failures")
    if ci and ci.get("ok"):
        corpus = None
        for run in ci.get("runs") or []:
            rid = run.get("databaseId")
            if rid is None:
                continue
            carded_ref = ""
            if corpus is None:
                corpus = "\n".join(
                    json.dumps(c, default=str)
                    for c in cards if isinstance(c, dict))
            needle = str(run.get("url") or rid)
            if needle and needle in corpus:
                for c in cards:
                    if isinstance(c, dict) and \
                            needle in json.dumps(c, default=str):
                        carded_ref = str(c.get("ref") or "")
                        break
            try:
                created = datetime.fromisoformat(
                    str(run.get("createdAt") or "")
                    .replace("Z", "+00:00"))
                if created.tzinfo is None:
                    created = created.replace(tzinfo=_BANGKOK)
                age = round(max(0.0, (now - created).total_seconds()
                                / 86400), 2)
            except Exception:
                age = 0.0
            add("ci-finding", None, id=f"ci:{rid}",
                title=(f"CI {run.get('workflowName') or 'workflow'} "
                       "failed on master"),
                workflow=run.get("workflowName") or "",
                head_sha=str(run.get("headSha") or "")[:12],
                conclusion=run.get("conclusion") or "",
                url=run.get("url") or "",
                created_at=run.get("createdAt") or "",
                age_days=age,
                carded=bool(carded_ref), carded_ref=carded_ref)

    return items


# Brake family names are provider-scoped; map executors onto them.
BRAKE_FAMILY = {
    "claude": ["claude"],
    "antigravity": ["antigravity", "agy"],
    "opencode": ["opencode", "litellm", "gemini"],
    "devin": ["devin"],
    "hermes": ["hermes"],
    "kk_mac_local": ["kk_mac_local", "ollama"],
    "nlm_batch": ["nlm", "notebooklm"],
}


def _active_brake_families(brake: dict) -> dict:
    """families entries are {until, sig, by, source, ...} — active while
    until > now. Returns {family: entry} for live ones only."""
    families = (brake or {}).get("families") or {}
    now_ts = (brake or {}).get("now") or time.time()
    return {name: v for name, v in families.items()
            if isinstance(v, dict) and (v.get("until") or 0) > now_ts}


def _lane_available(executor: str, signals: dict) -> tuple[bool, str]:
    """Resource-fit check against live lane signals."""
    dl = signals.get("devin_lane") or {}
    brake = signals.get("brake") or {}
    active = _active_brake_families(brake) if brake.get("ok") else {}

    # Provider-scoped brake hits first — applies to every executor.
    wanted = BRAKE_FAMILY.get(executor, [executor])
    hits = [f for f in active if f in wanted]
    if hits:
        f = hits[0]
        e = active[f]
        return False, (f"brake {f} active sig={e.get('sig')} "
                       f"source={e.get('source')} by={e.get('by')}")

    if executor == "devin":
        if dl.get("ok") is False:
            return True, "devin-lane signal unavailable — fail open"
        deny = dl.get("would_deny")
        if deny:
            return False, f"devin-lane gate: {deny}"
        inflight = dl.get("inflight") or 0
        # claim_cap is the cap the gate enforces for NEW leases — it
        # folds in the daily-spend trickle (1 while throttled); older
        # servers only send the static/adaptive caps.
        _cc = dl.get("claim_cap")
        cap = int(_cc) if _cc is not None else int(
            dl.get("effective_cap") or dl.get("cap") or 0)
        if cap and inflight >= cap:
            return False, f"devin-lane saturated {inflight}/{cap}"
        return True, "devin-lane open"

    if executor in ("claude", "opencode", "antigravity", "hermes",
                    "kk_mac_local", "nlm_batch"):
        # Non-devin lanes have no shared semaphore on board-api; env
        # gates + per-host claim probes are the real check at dispatch.
        return True, f"{executor} lane (env-gated per host at claim)"

    if executor in MANUAL_EXECUTORS:
        return False, "manual lane — never auto-activated"
    return True, f"executor {executor!r} unclassified — fail open"


def _age_score(days: float) -> int:
    """Piecewise backlog-age urgency: slow burn early, accelerating
    once a card has waited ~3d, saturating at AGE_CAP_SCORE ~9d."""
    if days <= 3:
        return min(6, int(days * 2))
    if days <= 14:
        return min(AGE_CAP_SCORE, 6 + int((days - 3) * 4))
    return AGE_CAP_SCORE


def _urgency(item: dict, card: dict | None) -> int:
    score = PRIORITY_SCORE.get(item.get("priority") or "", 0)
    score += _age_score(item.get("age_days") or 0)
    if item.get("kind") == "failed" or \
            (_act(card or {}) or {}).get("status") in ("failed", "error"):
        score += FAILED_BONUS
        attempts = int((_act(card or {}) or {}).get("attempts") or 0)
        score += min(15, attempts * ATTEMPT_ESCALATION)
    if item.get("kind") in ("awaiting", "ask") or item.get("open_requests"):
        score += BLOCKED_BONUS
    return score


def _host_healthy(vitals_entry: dict | None) -> bool:
    """fleet_vitals host gate for pool capacity. Missing entry or
    missing vitals payload -> unhealthy (conservative)."""
    if not isinstance(vitals_entry, dict):
        return False
    try:
        if float(vitals_entry.get("load") or 0) > HOST_LOAD_MAX:
            return False
        if float(vitals_entry.get("mem_avail") or 0) < HOST_MEM_MIN_GB:
            return False
    except (TypeError, ValueError):
        return False
    return True


def _line_slots(payloads: dict, card_by_id: dict) -> dict:
    """Per-line activation capacity for this tick.

    open = capacity - claimed(running) - queued(pending): a line whose
    queue already meets/exceeds capacity has no headroom for new
    proposals, no matter the live semaphore. devin capacity comes from
    devin_lane (effective_cap vs inflight); static lines use declared
    capacities. fleet_vitals gates the opencode pool to healthy hosts;
    absent vitals -> full static pool (claim-time probe stays the real
    check — shadow just budgets)."""
    vitals = _as_dict(_as_dict(payloads.get("fleet_vitals"))
                      .get("hosts"))
    vitals_present = bool(vitals)
    healthy = [h for h in OPENCODE_POOL_HOSTS
               if (not vitals_present) or _host_healthy(vitals.get(h))]

    dl = payloads.get("devin_lane") or {}
    dl_ok = dl.get("ok") is not False
    slots: dict[str, dict] = {}
    if dl_ok:
        # claim_cap = the gate's enforced cap for NEW leases (adaptive
        # effective_cap layered under the daily-spend trickle); fall
        # back to the pre-soft-throttle fields on older servers.
        _cc = dl.get("claim_cap")
        devin_cap = int(_cc) if _cc is not None else int(
            dl.get("effective_cap") or dl.get("cap") or 0)
    else:
        devin_cap = 0
    slots["agent-work/devin"] = {
        "capacity": devin_cap,
        "claimed": int(dl.get("inflight") or 0) if dl_ok else 0,
        "queued": 0, "open": 0, "cost": "metered",
        "source": "devin_lane"}
    for line, cap in STATIC_LINE_CAPACITY.items():
        slots[line] = {"capacity": cap if line != "agent-work/free-opencode"
                       else len(healthy),
                       "claimed": 0, "queued": 0, "open": 0,
                       "cost": "metered" if line in
                       {"agent-work/antigravity", "agent-work/claude"}
                       else "free",
                       "source": "static" + ("+fleet_vitals" if line ==
                                             "agent-work/free-opencode"
                                             else "")}
    for line, s in slots.items():
        s["open"] = s["capacity"]

    # claimed = running now; queued = already-promised future work.
    # Both consume headroom; queued never drives open negative.
    queue = _as_dict(payloads.get("queue"))
    for q in _as_list(queue.get("claimed")):
        if not isinstance(q, dict):
            continue
        card = card_by_id.get(q.get("id")) or {}
        ex = _act(card).get("executor") or "devin"
        line = EXECUTOR_LINE.get(ex, "agent-work/devin")
        if line in slots:
            slots[line]["claimed"] += 1
    for q in _as_list(queue.get("queued")):
        if not isinstance(q, dict):
            continue
        card = card_by_id.get(q.get("id")) or {}
        ex = _act(card).get("executor") or "devin"
        line = EXECUTOR_LINE.get(ex, "agent-work/devin")
        if line in slots:
            slots[line]["queued"] += 1
    for s in slots.values():
        s["open"] = max(0, s["capacity"] - s["claimed"] - s["queued"])
    if vitals_present:
        slots["agent-work/free-opencode"]["healthy_hosts"] = healthy
    return slots


def _prior_pipeline(state_dir: Path) -> dict:
    """Last tick's pipeline assessment (for stall-streak hysteresis)."""
    latest = state_dir / "latest.json"
    if not latest.exists():
        return {}
    try:
        return ((json.loads(latest.read_text())
                 .get("decision") or {}).get("summary") or {}
                ).get("pipeline") or {}
    except Exception:
        return {}


PIPELINE_STALL_TICKS = 4   # sustained queued>0 & claimed==0 before would-card


def assess_pipeline(payloads: dict, card_by_id: dict,
                    prior_streak: int = 0) -> dict:
    """Board-pipeline health: is queued work actually being claimed?

    The board can look busy (44 queued) while processing zero — every
    queued card's executor lane is gated (devin daily_cap, brakes,
    holds) or no runner is claiming. This assesses the FULL pipeline:
    queue depth -> per-card lane availability -> live claims, and
    streaks the stall so a transient gap doesn't alert."""
    q = _as_dict(payloads.get("queue"))
    counts = _as_dict(q.get("counts"))
    queued_entries = _as_list(q.get("queued"))
    claimed_entries = _as_list(q.get("claimed"))
    queued_n = counts.get("queued", len(queued_entries)) or 0
    claimed_n = counts.get("claimed", len(claimed_entries)) or 0

    claimable, blocked = 0, {}
    for e in queued_entries:
        cid = e.get("id") if isinstance(e, dict) else e
        card = card_by_id.get(cid) or {}
        ex = (_act(card).get("executor")) or "devin"
        ok, why = _lane_available(ex, payloads)
        if ok:
            claimable += 1
        else:
            key = re.split(r" by=| \(", why)[0].strip()[:60]
            blocked[key] = blocked.get(key, 0) + 1

    stall = queued_n > 0 and claimed_n == 0
    streak = prior_streak + 1 if stall else 0
    top_blockers = sorted(blocked.items(), key=lambda kv: -kv[1])[:3]
    blocker_str = ", ".join(f"{k} x{v}" for k, v in top_blockers) or "none"

    if not stall:
        verdict = "observe"
        reason = (f"pipeline flowing — {claimed_n} claimed, "
                  f"{claimable} of {queued_n} queued claimable now")
    elif streak >= PIPELINE_STALL_TICKS:
        verdict = "would-card"
        reason = (f"pipeline stall x{streak}: {queued_n} queued, "
                  f"0 claimed — blockers: {blocker_str}")
    else:
        verdict = "would-flag"
        reason = (f"pipeline stall x{streak}: {queued_n} queued, "
                  f"0 claimed — blockers: {blocker_str}")

    return {"queued": queued_n, "claimed": claimed_n,
            "claimable_now": claimable, "blocked": blocked,
            "stall_streak": streak, "verdict": verdict,
            "reason": reason}


def _prior_verdicts(state_dir: Path, limit: int = 200) -> dict:
    """Hysteresis input: {card_id: {"verdict": v, "streak": n}} from
    the ledger tail — consecutive ticks ending at the newest record
    that carried the same verdict for that id."""
    seqs: dict[str, list] = {}
    for rec in _read_iterations(state_dir)[-limit:]:
        plan = ((rec.get("decision") or {}).get("plan")) or []
        seen = set()
        for p in plan:
            pid = p.get("id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            seqs.setdefault(pid, []).append(p.get("verdict"))
    out = {}
    for pid, seq in seqs.items():
        # seq is oldest->newest; streak counts the newest run of equals
        newest = seq[-1]
        streak = 0
        for v in reversed(seq):
            if v != newest:
                break
            streak += 1
        out[pid] = {"verdict": newest, "streak": streak}
    return out


# --- sub-line scheduler (OPS-3936) -------------------------------------
# ssot.production-lines.yml lines.<line>.sub_lines entries may be bare
# strings (phase:per-tick, today's behavior) or objects
# {id, phase, cadence, cost, emits, jobs?}. phase:between-iteration
# sub-lines have their own producer (systemd timer/job); DECIDE only
# decides ELIGIBILITY — it emits would-run-subline when the cadence is
# due. Two due-bases:
#   jobs: declared  -> emit_run ledger read (job-runs MDDB via
#     lib.jobruns): due when now-last_run >= cadence, where last_run is
#     the newest actual producer run. A dead/never-run producer stays
#     due every tick (carried streak grows) — the overdue signal.
#   no jobs:        -> proposal-cadence fallback: due once per cadence
#     window since last_proposed in sublines-state.json (heartbeat).
# Bare strings and dicts without phase/cadence stay silent (structural,
# never scheduled).

_SUBLINES_CACHE: dict[str, list] = {}

_CADENCE_UNITS = {"m": 60, "h": 3600, "d": 86400}
_CADENCE_NAMES = {"hourly": 3600, "daily": 86400, "weekly": 604800}


def _cadence_seconds(raw) -> int | None:
    """'30m'/'2h'/'7d' or hourly|daily|weekly -> seconds; else None."""
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in _CADENCE_NAMES:
        return _CADENCE_NAMES[s]
    m = re.fullmatch(r"(\d+)\s*([mhd])", s)
    if m:
        return int(m.group(1)) * _CADENCE_UNITS[m.group(2)]
    return None


def _sub_lines(repo: Path) -> list[dict]:
    """All declared sub-lines across production lines, normalized.

    Returns [{key, line, id, phase, cadence_s, cost, emits}] for entries
    that declare phase:between-iteration with a parseable cadence —
    the only ones DECIDE ever schedules. Everything else is ignored."""
    key = str(repo)
    if key in _SUBLINES_CACHE:
        return _SUBLINES_CACHE[key]
    out: list[dict] = []
    ssot = (repo / "docs" / "ssot" / "infrastructure"
            / "ssot.production-lines.yml")
    try:
        import yaml  # lazy — runner hosts may lack it
        data = yaml.safe_load(ssot.read_text())
        lines = (data or {}).get("lines") or {}
        for line_name, line in lines.items():
            if not isinstance(line, dict):
                continue
            for entry in line.get("sub_lines") or []:
                if isinstance(entry, str):
                    continue                      # per-tick, unscheduled
                if not isinstance(entry, dict):
                    continue
                sid = str(entry.get("id") or "").strip()
                if not sid:
                    continue
                phase = str(entry.get("phase") or "per-tick")
                cadence_s = _cadence_seconds(entry.get("cadence"))
                if phase != "between-iteration" or not cadence_s:
                    continue
                jobs = entry.get("jobs")
                if isinstance(jobs, str):
                    jobs = [jobs]
                out.append({
                    "key": f"{line_name}/{sid}",
                    "line": f"{line_name}/{sid}",
                    "id": sid,
                    "phase": phase,
                    "cadence_s": cadence_s,
                    "cadence": str(entry.get("cadence")),
                    "cost": str(entry.get("cost") or ""),
                    "emits": _as_list(entry.get("emits")),
                    "jobs": [str(j).strip() for j in _as_list(jobs)
                             if str(j).strip()],
                })
    except Exception:
        out = []
    _SUBLINES_CACHE[key] = out
    return out


def _load_sublines_state(state_dir: Path) -> dict:
    f = state_dir / "sublines-state.json"
    try:
        d = json.loads(f.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_sublines_state(state_dir: Path, state: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "sublines-state.json.tmp"
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    os.replace(tmp, state_dir / "sublines-state.json")


_JOBRUNS_MOD = None
_JOBRUNS_TRIED = False
SUBLINE_EVIDENCE_DAYS = 30   # emit_run lookback window per producer job


def _jobruns_module():
    """Lazy lib.jobruns import — scripts/ is the package parent; runner
    hosts without the lib degrade to proposal-cadence gating."""
    global _JOBRUNS_MOD, _JOBRUNS_TRIED
    if _JOBRUNS_TRIED:
        return _JOBRUNS_MOD
    _JOBRUNS_TRIED = True
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from lib import jobruns  # noqa: E402
        _JOBRUNS_MOD = jobruns
    except Exception:
        _JOBRUNS_MOD = None
    return _JOBRUNS_MOD


def _subline_run_evidence(subs: list, now: datetime) -> dict | None:
    """emit_run ledger read (COLLECT phase for between-iteration
    sub-lines): newest run envelope per declared producer job from the
    MDDB job-runs collection. Returns {job_id: {...}} — {} when no
    sub-line declares jobs — or None when the ledger can't be read
    (caller falls back to proposal-cadence gating for every sub-line)."""
    job_ids = sorted({j for s in subs for j in (s.get("jobs") or [])})
    if not job_ids:
        return {}
    jr = _jobruns_module()
    if jr is None:
        return None
    since = now - timedelta(days=SUBLINE_EVIDENCE_DAYS)
    out: dict = {}
    for jid in job_ids:
        try:
            runs = jr.fetch_runs(job_id=jid, since=since, timeout=20)
        except Exception:
            return None      # partial evidence is worse than none
        if not runs:
            continue          # job unseen in window -> no last_run
        newest = runs[-1]
        ts = jr._parse_ts(newest.get("ts_end")) \
            or jr._parse_ts(newest.get("ts_start"))
        out[jid] = {
            "job_id": jid,
            "last_ts": ts,
            "last_rc": newest.get("rc"),
            "last_host": newest.get("host"),
            "runs": len(runs),
            "failures": sum(1 for e in runs if jr.is_failure(e)),
            "hosts": sorted({str(e.get("host"))
                             for e in runs if e.get("host")}),
        }
    return out


def _cadence_due(last_iso, cadence_s: int, now: datetime) -> bool:
    """now-last >= cadence; missing/unparseable stamp -> due."""
    if not last_iso:
        return True
    try:
        dt = datetime.fromisoformat(str(last_iso))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_BANGKOK)
        return (now - dt).total_seconds() >= cadence_s
    except Exception:
        return True


def _subline_status(repo: Path, state: dict, now: datetime,
                    run_evidence: dict | None = None) -> list[dict]:
    """Per declared between-iteration sub-line: due flag + the evidence
    behind it. run_evidence None = ledger not consulted (no jobs:
    declared, or read failed) -> proposal-cadence fallback."""
    out = []
    for sl in _sub_lines(repo):
        st = state.get(sl["key"]) or {}
        rec = {"key": sl["key"], "line": sl["line"], "id": sl["id"],
               "phase": sl["phase"], "cadence": sl["cadence"],
               "cadence_s": sl["cadence_s"], "cost": sl["cost"],
               "emits": sl["emits"], "jobs": sl.get("jobs") or [],
               "due": False, "basis": "proposal",
               "last_run": None, "last_rc": None, "run_hosts": [],
               "jobs_seen": 0,
               "last_proposed": st.get("last_proposed")}
        jobs = sl.get("jobs") or []
        if jobs and run_evidence is not None:
            evs = [e for j in jobs if (e := run_evidence.get(j))]
            rec["basis"] = "emit_run"
            rec["jobs_seen"] = len(evs)
            if evs:
                newest = max(
                    evs, key=lambda e: e.get("last_ts")
                    or datetime.min.replace(tzinfo=timezone.utc))
                rec["last_run"] = (newest["last_ts"].isoformat()
                                   if newest.get("last_ts") else None)
                rec["last_rc"] = newest.get("last_rc")
                rec["run_hosts"] = sorted(
                    {h for e in evs for h in (e.get("hosts") or [])})
            rec["due"] = _cadence_due(rec["last_run"],
                                       sl["cadence_s"], now)
        else:
            rec["due"] = _cadence_due(st.get("last_proposed"),
                                       sl["cadence_s"], now)
        out.append(rec)
    return out


def _due_sublines(repo: Path, state: dict,
                  now: datetime,
                  run_evidence: dict | None = None) -> list[dict]:
    """Between-iteration sub-lines whose cadence elapsed — emit_run
    last_run when jobs: are declared and the ledger answered, else
    proposal cadence. Compat wrapper over _subline_status."""
    return [s for s in _subline_status(repo, state, now, run_evidence)
            if s["due"]]


def _subline_inbox(payloads: dict, sl: dict, limit: int = 3) -> list:
    """Recent focus-inbox entries emitted by this sub-line's producer —
    COLLECT already reads inbox heads; match on the sub-line id / job
    ids the producer stamps (session=, label=, text)."""
    fi = payloads.get("focus_inbox") or {}
    needles = {str(sl.get("id") or ""), str(sl.get("key") or "")}
    needles |= {str(j) for j in (sl.get("jobs") or [])}
    needles.discard("")
    hits = []
    for e in _as_list(fi.get("entries")):
        head = str(e.get("head") or "")
        if not any(n in head for n in needles):
            continue
        hits.append({"file": e.get("file"),
                     "text": " ".join(head.split())[:160]})
        if len(hits) >= limit:
            break
    return hits


def decide(items: list[dict], payloads: dict,
           card_by_id: dict, prior: dict | None = None,
           repo: Path | None = None,
           sublines_due: list | None = None) -> dict:
    """Score items and emit the shadow activation plan.

    Phase 3: urgency (priority + accelerating age + failure/blocked
    signals) x resource-fit (lane brake + per-line slot budget +
    metered-cost floor). would-queue proposals are capped by remaining
    line capacity, allocated highest-urgency first; overflow demotes
    to would-hold. `prior` carries last tick's verdicts for the
    carried-streak hysteresis signal."""
    prior = prior or {}
    plan = []
    for it in items:
        kind = it["kind"]
        card = card_by_id.get(it.get("id")) or {}
        executor = it.get("executor") or _act(card).get("executor") or "devin"
        line = EXECUTOR_LINE.get(executor, "agent-work/devin")
        if kind == "drift-finding":
            executor, line = "ansible", "infra-actuation/drift-remediation"
        elif kind in ("census-drift", "census-check-error"):
            executor, line = "ansible", "infra-actuation/drift-remediation"
        urgency = _urgency(it, card)
        floor = QUEUE_FLOOR + (METERED_FLOOR_BONUS
                               if executor in METERED_EXECUTORS else 0)
        # OPS-3954: work-kind sub-line attribution (shadow). `line`
        # stays the executor lane so capacity accounting is unchanged;
        # `sub_line` records research-pipeline ownership and
        # `gate_evidence` whether TRL gate markers exist in the spec.
        sub_line = _sub_line_for_card(card) if card else None
        gate_ev = _trl_gate_evidence(card) if sub_line else None

        verdict, reason = "observe", "informational — already in flight or waiting"
        if kind == "dispatch-candidate":
            ansible = str(card.get("ansible") or "")
            if ansible.startswith(("ansible/playbooks/", "playbooks/")) \
                    and ansible.endswith((".yml", ".yaml")):
                # OPS-3150 ansible= stamp: the fix is a declared
                # playbook — route to the infra-actuation line, not an
                # agent lane. Shadow only proposes; activation is the
                # gated apply path's job.
                verdict, reason = "would-run-playbook", \
                    f"ansible-stamped -> {ansible}"
            elif executor in MANUAL_EXECUTORS or line == "manual/operator":
                verdict, reason = "skip", "manual executor — human-owned"
            else:
                ok, why = _lane_available(executor, payloads)
                if not ok:
                    verdict, reason = "would-hold", why
                elif urgency < floor:
                    verdict, reason = "observe", \
                        f"urgency {urgency} < floor {floor}"
                else:
                    verdict, reason = "would-queue", \
                        f"urgency={urgency} line={line} ({why})"
        elif kind == "failed":
            ok, why = _lane_available(executor or "devin", payloads)
            verdict = "would-retry" if ok else "would-hold"
            reason = why if not ok else "failed — retry candidate"
        elif kind in ("ask", "awaiting", "wait"):
            verdict, reason = "would-answer", "open ask/wait — answer-sweep candidate"
        elif kind == "review-stale":
            verdict, reason = "would-flag", "stale review — close-assess candidate"
        elif kind == "stale-claim":
            verdict, reason = "would-flag", "stale claim — runner-fleet candidate"
        elif kind == "drift-finding":
            verdict, reason = "would-assess-drift", \
                f"open infra drift — assess via audit transcript, " \
                f"converge via {_drift_converge_hint(it.get('id') or '')}"
        elif kind == "census-drift":
            verdict, reason = "would-assess-drift", \
                (f"converge-census {it.get('tier') or '?'}-tier drift on "
                 f"{it.get('host') or '?'} — exact pair re-check via "
                 "dry-run lane")
        elif kind == "census-check-error":
            verdict, reason = "would-card", \
                (f"census check error/unreachable "
                 f"x{it.get('fail_streak')} on {it.get('host') or '?'} — "
                 "pair needs repair or re-tier")
        elif kind == "alert-triage":
            verdict, reason = "would-triage", \
                "machine alert — needs spec/triage before dispatch"
        elif kind == "job-failure":
            verdict, reason = "would-card", "job failure — intake producer candidate"
        elif kind == "pin-stuck":
            verdict, reason = "would-triage", \
                (f"hard host pin {it.get('pin_host') or '?'} not in "
                 f"claimable set — soften the pin (drop the "
                 "host-local requirement) or repair the pinned host")
        elif kind == "lane-stage":
            verdict, reason = "observe", \
                (f"opencode {it.get('stage') or '?'} — "
                 f"jobs {it.get('jobs_completed') or {}}")
        elif kind == "ci-finding":
            if it.get("carded"):
                verdict, reason = "observe", \
                    (f"ci failure already carded "
                     f"({it.get('carded_ref') or 'open card'})")
            else:
                verdict, reason = "would-card", \
                    (f"CI {it.get('workflow') or 'workflow'} "
                     f"{it.get('conclusion') or 'failed'} on master "
                     f"@{it.get('head_sha') or '?'} — intake candidate")

        pv = prior.get(it.get("id")) or {}
        carried = pv.get("streak", 0) \
            if pv.get("verdict") == verdict else 0
        census_pair = kind.startswith("census-")
        plan.append({"id": it.get("id"), "kind": kind, "ref": it.get("ref"),
                     "title": it.get("title"), "executor": executor,
                     "line": line, "urgency": urgency, "floor": floor,
                     "carried": carried,
                     # census items carry the exact playbook+host pair —
                     # the dry-run lane uses these verbatim instead of
                     # card-id prefix mapping.
                     "playbook_rel": it.get("playbook") if census_pair else None,
                     "host_limit": it.get("host") if census_pair else None,
                     # OPS-3954 shadow attribution — work-kind sub-line +
                     # TRL gate-evidence marker; sub_line is informational,
                     # gate_evidence feeds the would-flag pass below.
                     "sub_line": sub_line,
                     "gate_evidence": gate_ev,
                     # census records persist the gate var — the dry-run
                     # lane must re-check with the same -e <var>=true or
                     # gated playbooks report changed=0 (false clean).
                     "apply_var": (it.get("apply_var") or None)
                                  if census_pair else None,
                     "verdict": verdict, "reason": reason})

    # Between-iteration sub-lines (OPS-3936): DECIDE only rules on
    # eligibility — the sub-line's own producer executes between ticks.
    # Emitted proposals are recorded by run_once so cadence gates the
    # NEXT proposal, not the run itself. Carried streak tracks
    # consecutive due ticks — a dead producer stays due and the streak
    # is the escalation signal (same hysteresis as card verdicts).
    for sl in sublines_due or []:
        iid = f"__sublime__:{sl['key']}"
        pv = prior.get(iid) or {}
        carried = pv.get("streak", 0) \
            if pv.get("verdict") == "would-run-subline" else 0
        if sl.get("basis") == "emit_run":
            lr = sl.get("last_run") or "never"
            rc = (f" rc={sl['last_rc']}" if sl.get("last_rc") is not None
                  else "")
            hosts = (f" hosts={len(sl['run_hosts'])}"
                     if sl.get("run_hosts") else "")
            reason = (f"cadence {sl['cadence']} due — last producer run "
                      f"{lr}{rc}{hosts} (emit_run; executes on own "
                      "schedule between ticks)")
        else:
            reason = (f"cadence {sl['cadence']} due — "
                      f"between-iteration producer "
                      f"(phase={sl['phase']}"
                      + (f", cost={sl['cost']}" if sl["cost"] else "")
                      + "; proposal-cadence gate)")
        sub = dict(sl)
        sub["inbox"] = _subline_inbox(payloads, sl)
        plan.append({"id": iid, "kind": "subline",
                     "ref": "", "title": f"sub-line {sl['key']}",
                     "executor": "", "line": sl["line"], "urgency": 0,
                     "floor": 0, "carried": carried,
                     "verdict": "would-run-subline",
                     "reason": reason,
                     "subline": sub})

    plan.sort(key=lambda p: (VERDICT_ORDER.get(p["verdict"], 9),
                             -p["urgency"]))

    # Capacity pass: would-queue proposals are only as real as the
    # line's remaining slots. Allocate highest-urgency first; overflow
    # demotes to would-hold so the plan reflects resource reality.
    slots = _line_slots(payloads, card_by_id)
    cands = sorted((p for p in plan if p["verdict"] == "would-queue"),
                   key=lambda p: (-p["urgency"], p["id"] or ""))
    for p in cands:
        s = slots.get(p["line"])
        if s is None:
            continue                      # unclassified line — fail open
        if s["open"] > 0:
            s["open"] -= 1
            s["allocated"] = s.get("allocated", 0) + 1
        else:
            p["verdict"] = "would-hold"
            p["reason"] = (f"line {p['line']} capacity full "
                           f"({s['claimed'] + s['queued'] + s.get('allocated', 0)}"
                           f"/{s['capacity']})")

    # TRL gate flag (OPS-3954 task 3): a sub-line card cleared for
    # dispatch whose spec carries no gate evidence (graveyard search,
    # scorecard, holdout, stage artifact...) is flagged instead of
    # queued — shadow only, measures flag precision before enforcement.
    for p in plan:
        if (p["verdict"] == "would-queue" and p.get("sub_line")
                and p.get("gate_evidence") is False):
            p["verdict"] = "would-flag"
            p["reason"] = ("trl-gate: no graveyard/gate evidence in "
                           "spec — SCREEN-entry flag (shadow, OPS-3954)")

    # Reroute pass (OPS-3866 phase 4): a QUEUED card is stalled when its
    # lane is gated but the classifier would place it on a line with
    # open slots — e.g. 44 devin-pinned cards vs daily_cap while
    # free-opencode sits idle. Shadow only PROPOSES the re-route; the
    # actual executor change stays a gated board-api write.
    if _dispatch_repos is not None:
        for p in plan:
            if p["kind"] != "queued" or p["verdict"] != "observe":
                continue
            card = card_by_id.get(p.get("id")) or {}
            try:
                lane = _dispatch_repos.classify_lane(card, use_jevos=False)
            except Exception:
                continue
            lane = lane if isinstance(lane, str) else (lane or [""])[0]
            lane = str(lane).strip()
            target = CLASSIFY_LANE_TO_LINE.get(lane)
            if not target or target == p["line"]:
                continue
            reroute_executor = None
            # Queue-fidelity gate (OPS-3866): classify_lane's free_lane
            # is only half the contract — queue-time envelope staging
            # refuses mutating/code-intent cards, and
            # lane_envelope_fallback then picks the executor the card
            # would ACTUALLY get on re-queue (opencode envelope, agy
            # spillover, or devin). Simulate that fallback so the
            # proposal names a lane the queue would really use; skip
            # when the fallback lands back on the pinned line.
            if lane == "free_lane":
                try:
                    repo_root = repo or REPO_DEFAULT
                    if _dispatch_repos.lane_envelope_plan(
                            card, lane, repo_root):
                        reroute_executor = "opencode"
                    else:
                        agy_open = (slots.get("agent-work/antigravity")
                                    or {}).get("open", 0) > 0
                        fb = _dispatch_repos.lane_envelope_fallback(
                            card, lane, repo_root,
                            default_executor=(
                                "antigravity" if agy_open else "devin"))
                        if not fb:
                            continue
                        reroute_executor = fb.get("executor")
                        target = EXECUTOR_LINE.get(
                            str(reroute_executor), target)
                except Exception:
                    continue
                if not reroute_executor \
                        or target == p["line"]:
                    continue
            s = slots.get(target)
            if not s or s["open"] <= 0:
                continue
            s["open"] -= 1
            p["verdict"] = "would-reroute"
            p["reroute_to"] = lane if not reroute_executor \
                else reroute_executor
            p["reason"] = (f"classifier->{lane} but pinned "
                           f"{p['executor']} lane gated; {target} has "
                           f"open slot")

    plan.sort(key=lambda p: (VERDICT_ORDER.get(p["verdict"], 9),
                             -p["urgency"]))

    # Shadow diff: what the board actually has queued vs what we would queue.
    actual_queued = {q.get("id") for q in
                     _as_list(_as_dict(payloads.get("queue"))
                              .get("queued"))
                     if isinstance(q, dict)}
    would_queue = {p["id"] for p in plan if p["verdict"] == "would-queue"}
    backlog_ids = {p["id"] for p in plan if p["kind"] == "dispatch-candidate"}

    return {
        "at": now_iso(),
        "plan": plan,
        "summary": {
            "items": len(items),
            "by_kind": _hist(it["kind"] for it in items),
            "by_verdict": _hist(p["verdict"] for p in plan),
            "resources": {line: {"capacity": s["capacity"],
                                 "claimed": s["claimed"],
                                 "queued": s["queued"],
                                 "open": s["open"],
                                 "cost": s["cost"],
                                 "source": s["source"],
                                 **({"healthy_hosts": s["healthy_hosts"]}
                                    if "healthy_hosts" in s else {})}
                          for line, s in sorted(slots.items())},
            "carried": sum(1 for p in plan if p.get("carried")),
            "shadow_diff": {
                # Snapshot comparison only — a card can't be both a
                # backlog candidate and already-queued in one tick, so
                # real agreement is measured ACROSS iterations.jsonl
                # (plan at T vs board state at T+1).
                "would_queue": sorted(would_queue),
                "actual_queued_count": len(actual_queued),
                "backlog_candidates": len(backlog_ids),
            },
        },
    }


def _hist(values) -> dict:
    out: dict = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


_FEEDBACK_WINDOW = 500   # ledger records scanned for proposal outcomes
_FEEDBACK_ITEM_CAP = 50  # per-tick feedback detail cap
_ACTIVE_STATUSES = {"queued", "running", "claimed", "in_progress"}
_KNOWN_EXECUTORS = {"devin", "opencode", "antigravity", "manual", "jules"}


def _proposal_outcomes(iterations: list, card_by_id: dict,
                       queue_payload: dict, now: datetime) -> dict:
    """Phase-4 feedback (OPS-3931): join each card's LATEST would-*
    proposal across the ledger window to its CURRENT board state, so
    adoption is measured every tick — not only in the weekly retro.
    Long-running dispatches resolve here as their cards move
    queued->claimed->done between ticks, and the resolved set feeds
    the next tick's catalog context."""
    active_ids = set()
    for key in ("queued", "claimed", "human_waiting"):
        for e in _as_list(_as_dict(queue_payload).get(key)):
            if isinstance(e, dict) and e.get("id"):
                active_ids.add(e["id"])

    latest: dict[str, dict] = {}
    for rec in iterations[-_FEEDBACK_WINDOW:]:
        plan = _as_list(_as_dict(_as_dict(rec).get("decision"))
                        .get("plan"))
        at = rec.get("at")
        for p in plan:
            if not isinstance(p, dict):
                continue
            pid, verdict = p.get("id"), p.get("verdict")
            if not pid or not isinstance(verdict, str) \
                    or not verdict.startswith("would-"):
                continue
            if str(pid).startswith(("__", "canary", "audit")) \
                    or ":" in str(pid):
                # "__"=internal plan rows, canary*/audit*=synthetic
                # findings, "<ns>:<rest>"=non-card ids (job:host:name)
                # that can never resolve to a card — tracking them
                # would read as permanent "gone"/"pending" noise.
                continue
            e = latest.get(pid)
            if e is None:
                e = latest[pid] = {"id": pid, "verdict": verdict,
                                   "kind": p.get("kind"),
                                   "executor": p.get("executor"),
                                   "reroute_to": p.get("reroute_to"),
                                   "first_at": at, "last_at": at,
                                   "ticks": 0}
            e["verdict"], e["kind"] = verdict, p.get("kind")
            e["last_at"], e["ticks"] = at, e["ticks"] + 1
            if p.get("reroute_to"):
                e["reroute_to"] = p["reroute_to"]

    outcomes: dict[str, int] = {}
    items = []
    for pid, e in latest.items():
        card = card_by_id.get(pid)
        act = _act(card) if isinstance(card, dict) else {}
        col = card.get("column") if isinstance(card, dict) else None
        status = str(act.get("status") or "")
        executor_now = act.get("executor")
        verdict = e["verdict"]

        if not isinstance(card, dict):
            outcome = "gone"
        elif col == "done":
            outcome = "done"
        elif verdict == "would-queue" and (
                pid in active_ids or status in _ACTIVE_STATUSES):
            outcome = "adopted"
        elif verdict == "would-reroute" and executor_now \
                and executor_now != e.get("executor"):
            outcome = "adopted"
        elif verdict == "would-answer" and not _open_requests(card) \
                and not card.get("awaiting_action"):
            outcome = "adopted"
        elif pid in active_ids or status in _ACTIVE_STATUSES:
            outcome = "active"
        elif col in ("doing", "review"):
            outcome = "progressing"
        else:
            outcome = "pending"
        outcomes[outcome] = outcomes.get(outcome, 0) + 1

        try:
            age_h = round((now - datetime.fromisoformat(
                str(e["last_at"]))).total_seconds() / 3600, 1)
        except Exception:
            age_h = None
        items.append({"id": pid, "verdict": verdict, "kind": e["kind"],
                      "outcome": outcome, "ticks": e["ticks"],
                      "age_h": age_h, "last_at": e["last_at"],
                      "executor_now": executor_now,
                      "reroute_to": e.get("reroute_to")})

    items.sort(key=lambda i: (-i["ticks"], str(i["last_at"])))
    return {"window_iterations": min(len(iterations), _FEEDBACK_WINDOW),
            "proposals": len(latest),
            "outcomes": dict(sorted(outcomes.items())),
            "by_verdict": _hist(i["verdict"] for i in items),
            "items": items[:_FEEDBACK_ITEM_CAP]}


# --- Audit -> assess -> apply -> verify sub-line (OPS-3866 child) ---
#
# mode:audit policy rows may declare:
#   remediation: <playbook>   converge playbook run via the existing
#       Stage-2 machinery: findings open audit-state.json, each tick
#       re-emits a would-assess-drift item that gets a --check (with
#       the finding hosts as --limit), and changed>0 routes through
#       the apply-state streak caps into the gated apply path. A later
#       clean audit resolves the finding.
#   suggested_card: <str|dict>  for drift no playbook can converge
#       (worktrees, judgment calls): the finding becomes a would-card
#       proposal carrying a rendered spec. <date>/<host>/<playbook>
#       (plus <key>/<findings>/<failed>/<unreachable>/<changed>) are
#       substituted. Dedupe is by `signature: audit-fix:<key>` inside
#       the open-card corpus so re-runs don't re-file while a fix card
#       is open; `standing_card:` names the legacy ansible-*-alert
#       cards that already track the drift — while one is open the
#       finding reports observe, not would-card.


def _suggested_card(row: dict) -> dict | None:
    """Normalize a policy row's suggested_card (str -> spec-only)."""
    sc = row.get("suggested_card")
    if isinstance(sc, str):
        return {"spec": sc}
    if isinstance(sc, dict):
        return sc
    return None


def _render_card_template(tpl, ctx: dict) -> str:
    out = str(tpl or "")
    for k, v in ctx.items():
        out = out.replace(f"<{k}>", str(v))
    return out


def _card_carrying(cards: list, needle: str) -> str:
    """Ref/id of an open card whose serialized payload contains
    `needle` (the signature dedupe corpus — same substring approach as
    ci-finding suppression)."""
    for c in cards:
        if isinstance(c, dict) and needle in json.dumps(c, default=str):
            return str(c.get("ref") or c.get("id") or "")
    return ""


def _standing_card_open(card_by_id: dict, ids) -> str:
    """First still-open standing card id from a row's standing_card
    field (str or list)."""
    if isinstance(ids, str):
        ids = [ids]
    for sid in _as_list(ids):
        c = card_by_id.get(sid)
        if isinstance(c, dict) and c.get("column") != "done":
            return str(sid)
    return ""


def _audit_finding_ctx(key: str, res: dict, now) -> dict:
    """Template context for suggested_card rendering."""
    hosts = res.get("finding_hosts") or res.get("hosts") or []
    return {
        "key": key,
        "date": now.strftime("%Y-%m-%d"),
        "playbook": res.get("playbook") or "",
        "host": ", ".join(hosts) if hosts else "unparsed-recap",
        "hosts": ", ".join(hosts) if hosts else "unparsed-recap",
        "findings": res.get("findings"),
        "failed": res.get("failed"),
        "unreachable": res.get("unreachable"),
        "changed": res.get("changed"),
    }


def _audit_remediation_item(key: str, row: dict, policy: dict,
                            findings_src: dict, prior: dict) -> dict:
    """The would-assess-drift item that routes an open audit finding
    into the Stage-2 check/apply machinery. `findings_src` is either
    the live actuation result or the persisted audit-state record —
    both carry findings/failed/unreachable/hosts."""
    iid = f"audit-remediate-{key}"
    remediation = row.get("remediation")
    hosts = findings_src.get("finding_hosts") or findings_src.get("hosts") \
        or []
    hit = _policy_for_card(iid, policy)
    prior_p = prior.get(iid) or {}
    return {
        "id": iid, "kind": "audit-remediation", "ref": "",
        "title": f"audit remediation: {key}",
        "executor": "ansible",
        "line": "infra-actuation/drift-remediation",
        "playbook_rel": remediation,
        "host_limit": ",".join(hosts) if hosts else None,
        "apply_var": (hit[1].get("apply_var") if hit else None),
        "audit_finding": True,
        "urgency": 50, "floor": 0,
        "carried": prior_p.get("streak", 0)
        if prior_p.get("verdict") == "would-assess-drift" else 0,
        "verdict": "would-assess-drift",
        "reason": (f"audit {key} findings={findings_src.get('findings')} "
                   f"(failed={findings_src.get('failed')} "
                   f"unreachable={findings_src.get('unreachable')}"
                   + (f" changed={findings_src.get('changed')}"
                      if findings_src.get("changed") else "")
                   + f") — assess via {remediation}")}


def _audit_finding_plan_items(key: str, arow: dict, res: dict,
                              policy: dict, plan: list,
                              open_cards: list, card_by_id: dict,
                              prior: dict, now) -> list:
    """Plan items emitted when a scheduled audit reports findings.

    remediation: -> would-assess-drift item (id audit-remediate-<key>)
        so the next tick's Stage-2 check owns it (skipped here when the
        pre-actuation injection already placed it).
    suggested_card: -> would-card item (id audit-card-<key>) carrying
        the rendered spec + audit-fix signature, suppressed to observe
        when a card already carries the signature or a declared
        standing_card is still open.
    neither -> legacy audit-finding-<key> would-card, same suppressions.
    """
    items = []
    plan_ids = {p.get("id") for p in plan}
    detail = (f"audit {key} findings={res.get('findings')} (failed="
              f"{res.get('failed')} unreachable={res.get('unreachable')}"
              + (f" changed={res.get('changed')}"
                 if res.get("changed") else "") + ")")

    def streak(cid, verdict):
        pp = prior.get(cid) or {}
        return pp.get("streak", 0) if pp.get("verdict") == verdict else 0

    if arow.get("remediation"):
        iid = f"audit-remediate-{key}"
        if iid not in plan_ids:
            items.append(_audit_remediation_item(
                key, arow, policy, res, prior))

    sc = _suggested_card(arow)
    standing = _standing_card_open(card_by_id, arow.get("standing_card"))
    signature = f"audit-fix:{key}"

    if sc:
        cid = f"audit-card-{key}"
        if cid in plan_ids:
            return items
        ctx = _audit_finding_ctx(key, res, now)
        title = _render_card_template(
            sc.get("title")
            or f"audit {key} drift ({ctx['date']})", ctx)
        spec = _render_card_template(sc.get("spec") or "", ctx).rstrip()
        if "signature:" not in spec:
            spec += f"\nsignature: {signature}"
        spec = (f"{detail}\nplaybook: {res.get('playbook')}\n"
                f"{spec}\n")[:4000]
        dup_ref = _card_carrying(open_cards, signature)
        if dup_ref:
            verdict, reason = ("observe",
                               f"fix card already open ({dup_ref}) — "
                               f"signature {signature}")
        elif standing:
            verdict, reason = ("observe",
                               f"tracked by standing card {standing} — "
                               "retire after clean audit cycle")
        else:
            verdict, reason = (
                "would-card",
                f"{detail} — non-converge-able drift, file fix card")
        items.append({
            "id": cid, "kind": "audit-suggested-card", "ref": "",
            "title": title, "executor": "", "line": "",
            "signature": signature, "card_title": title,
            "card_spec": spec,
            "priority": sc.get("priority") or "medium",
            "urgency": 50, "floor": 0,
            "carried": streak(cid, "would-card"),
            "verdict": verdict, "reason": reason})
    elif not arow.get("remediation"):
        cid = f"audit-finding-{key}"
        if cid in plan_ids:
            return items
        if standing:
            verdict, reason = ("observe",
                               f"tracked by standing card {standing} — "
                               "retire after clean audit cycle")
        else:
            verdict, reason = ("would-card",
                               f"{detail} — drift finding candidate "
                               "(scheduled actuation)")
        items.append({
            "id": cid, "kind": "audit-finding", "ref": "",
            "title": f"infra finding: {key}",
            "executor": "ansible",
            "line": "infra-actuation/drift-remediation",
            "playbook_rel": res.get("playbook"),
            "urgency": 50, "floor": 0,
            "carried": streak(cid, "would-card"),
            "verdict": verdict, "reason": reason})
    return items


def run_once(api: str, repo: Path, fetch=fetch_json,
             state_dir: Path = STATE_DIR, write_ledger: bool = True,
             dry_run: bool | None = None, apply: bool | None = None,
             dry_runner=None, apply_runner=None,
             trigger: str = "cli", note: str | None = None) -> dict:
    started = time.time()
    payloads, health = collect(fetch, api, repo)
    now = datetime.now(_BANGKOK)
    items = catalog(payloads, now)
    cards = _as_list(_as_dict(payloads.get("cards")).get("cards"))
    card_by_id = {c.get("id"): c for c in cards if isinstance(c, dict)}
    prior = _prior_verdicts(state_dir) if write_ledger else {}
    sub_state = (_load_sublines_state(state_dir)
                 if write_ledger else {})
    # emit_run evidence for jobs:-mapped sub-lines (COLLECT reads the
    # job-runs ledger; a failed read degrades every sub-line to
    # proposal-cadence gating rather than declaring mass overdue).
    subs = _sub_lines(repo)
    run_ev = (_subline_run_evidence(subs, now)
              if write_ledger and any(s.get("jobs") for s in subs)
              else None)
    sl_status = _subline_status(repo, sub_state, now,
                                run_evidence=run_ev)
    sublines_due = [s for s in sl_status if s["due"]]
    decision = decide(items, payloads, card_by_id, prior=prior, repo=repo,
                      sublines_due=sublines_due)
    # last_run is ledgered every tick for EVERY declared sub-line, due
    # or not — the retro's per-sub-line run stats read this block.
    decision["summary"]["subline_runs"] = [
        {k: s.get(k) for k in ("key", "id", "line", "phase", "cadence",
                               "cadence_s", "cost", "jobs", "due",
                               "basis", "last_run", "last_rc",
                               "run_hosts", "jobs_seen",
                               "last_proposed")}
        for s in sl_status]

    # Board-pipeline assessment (OPS-3866): queued>0 with zero claims
    # is a stall, not a quiet board — streak it and surface it.
    pipe = assess_pipeline(payloads, card_by_id,
                           prior_streak=(_prior_pipeline(state_dir)
                                         .get("stall_streak", 0)
                                         if write_ledger else 0))
    decision["plan"].append(
        {"id": "__pipeline__", "kind": "pipeline", "ref": "",
         "title": "board pipeline assessment", "executor": "",
         "line": "intake-services/board-pipeline", "urgency": 0,
         "floor": 0, "carried": 0,
         "verdict": pipe["verdict"], "reason": pipe["reason"],
         "pipeline": pipe})
    decision["plan"].sort(key=lambda p: (VERDICT_ORDER.get(p["verdict"], 9),
                                         -p["urgency"]))
    decision["summary"]["pipeline"] = pipe

    if dry_run is None:
        dry_run = os.environ.get(DRYRUN_ENV) == "1"
    if apply is None:
        apply = any(os.environ.get(e) == "1" for e in APPLY_MASTER_ENVS)
    prior_iters = _read_iterations(state_dir) if write_ledger else []
    iteration_no = len(prior_iters) + 1 if write_ledger else 0

    # Audit -> assess -> apply -> verify (OPS-3866 sub-line): open
    # audit findings on rows declaring `remediation:` re-enter the
    # plan as would-assess-drift items so the Stage-2 check/apply
    # machinery owns them every tick until a clean audit resolves the
    # finding in audit-state.json.
    policy = _actuation_policy(repo)
    audit_state = (_load_audit_state(state_dir) if write_ledger else {})
    for akey, st in audit_state.items():
        if not isinstance(st, dict) or not st.get("open"):
            continue
        arow = policy.get(akey) or {}
        if not arow.get("remediation"):
            continue
        iid = f"audit-remediate-{akey}"
        if any(p.get("id") == iid for p in decision["plan"]):
            continue
        decision["plan"].append(_audit_remediation_item(
            akey, arow, policy, st, prior))
    if audit_state:
        decision["plan"].sort(key=lambda p: (
            VERDICT_ORDER.get(p["verdict"], 9), -p["urgency"]))

    actuation = _actuation_dryrun(decision["plan"], repo, dry_run,
                                  apply=apply, runner=dry_runner,
                                  apply_runner=apply_runner,
                                  iteration=iteration_no,
                                  state_dir=state_dir)

    # Apply-escalation surfacing (OPS-3927): a blocked apply is a human
    # triage item, not another silent hold.
    for p in decision["plan"]:
        if p.get("apply_blocked"):
            p["verdict"] = "would-card"
            p["reason"] = ("apply blocked — "
                           + str((p.get("would_apply") or {})
                                 .get("apply_blocked", "")))
    # Canary drift -> finding (OPS-3928): scheduled converge checks
    # that report changed>0 become would-card candidates so drift is a
    # visible plan item, not ledger-only evidence. Audit findings route
    # through the sub-line policy (remediation -> would-assess,
    # suggested_card -> would-card, standing_card/signature ->
    # observe) instead of the legacy audit-finding would-card.
    open_cards = [c for c in cards
                  if isinstance(c, dict) and c.get("column") != "done"]
    for res in (actuation or []):
        if not (res.get("scheduled") and res.get("drift_detected")):
            continue
        rid = str(res.get("id") or "")
        if rid.startswith("audit:"):
            key = rid.removeprefix("audit:")
            arow = policy.get(key) or {}
            decision["plan"].extend(_audit_finding_plan_items(
                key, arow, res, policy, decision["plan"],
                open_cards, card_by_id, prior, now))
        elif rid.startswith("canary:"):
            key = rid.removeprefix("canary:")
            cid = f"canary-drift-{key}"
            detail = (f"canary {key} --check changed="
                      f"{res.get('changed')} "
                      f"playbook={res.get('playbook')}")
            if any(p.get("id") == cid for p in decision["plan"]):
                continue
            prior_p = prior.get(cid) or {}
            decision["plan"].append({
                "id": cid, "kind": "canary-drift", "ref": "",
                "title": f"infra finding: {key}",
                "executor": "ansible",
                "line": "infra-actuation/drift-remediation",
                "playbook_rel": res.get("playbook"),
                "urgency": 50, "floor": 0,
                "carried": prior_p.get("streak", 0)
                if prior_p.get("verdict") == "would-card" else 0,
                "verdict": "would-card",
                "reason": (f"{detail} — drift finding "
                           "candidate (scheduled actuation)")})
    if actuation is not None:
        decision["plan"].sort(key=lambda p: (
            VERDICT_ORDER.get(p["verdict"], 9), -p["urgency"]))

    # Proposal-outcome feedback (OPS-3931): resolve this tick's view of
    # every past would-* proposal against current card state — live
    # precision instead of waiting for the weekly retro. Skipped when
    # the cards source is degraded: an empty card map would read every
    # open proposal as "gone" and poison the stats.
    cards_ok = bool((health.get("cards") or {}).get("ok"))
    feedback = (_proposal_outcomes(prior_iters, card_by_id,
                                   payloads.get("queue"), now)
                if write_ledger and cards_ok
                else ({"skipped": "cards source degraded"}
                      if write_ledger else None))

    record = {
        "iteration": iteration_no,
        "at": now_iso(),
        "api": api,
        "trigger": trigger,
        "duration_s": round(time.time() - started, 2),
        "mode": "shadow",
        "sources": health,
        "decision": decision,
    }
    if note:
        record["note"] = note
    if feedback is not None:
        decision["feedback"] = feedback
    if actuation is not None:
        record["actuation"] = {"mode": "dry-run" + ("+apply" if apply else ""),
                               "results": actuation}

    if write_ledger:
        state_dir.mkdir(parents=True, exist_ok=True)
        # Record sub-line proposals so cadence gates the next emission.
        for p in decision["plan"]:
            if p.get("kind") == "subline" \
                    and p.get("verdict") == "would-run-subline":
                sl = p.get("subline") or {}
                if sl.get("key"):
                    rec = {"last_proposed": now_iso()}
                    if sl.get("last_run"):
                        rec["last_run"] = sl["last_run"]
                    sub_state[sl["key"]] = rec
        if sublines_due:
            _save_sublines_state(state_dir, sub_state)
        with (state_dir / "iterations.jsonl").open("a") as f:
            f.write(json.dumps(record, separators=(",", ":")) + "\n")
        tmp = state_dir / "latest.json.tmp"
        tmp.write_text(json.dumps(record, indent=2, sort_keys=True))
        os.replace(tmp, state_dir / "latest.json")
    return record


def _read_iterations(state_dir: Path) -> list:
    f = state_dir / "iterations.jsonl"
    if not f.exists():
        return []
    out = []
    try:
        lines = f.read_text().splitlines()
    except Exception:
        return []
    for ln in lines:
        if not ln.strip():
            continue
        try:
            out.append(json.loads(ln))
        except Exception:
            continue  # one corrupt line must not nuke the ledger
    return out


def print_summary(record: dict) -> None:
    d = record["decision"]
    s = d["summary"]
    print(f"[{record['at']}] shadow iteration #{record['iteration']} "
          f"({record['duration_s']}s, api={record['api']})")
    bad = [k for k, v in record["sources"].items() if not v.get("ok")]
    print(f"  sources: {len(record['sources']) - len(bad)} ok"
          + (f", degraded: {', '.join(bad)}" if bad else ""))
    print(f"  items: {s['items']}  by_kind={s['by_kind']}")
    print(f"  verdicts: {s['by_verdict']}")
    sd = s["shadow_diff"]
    print(f"  would-queue: {len(sd['would_queue'])} of "
          f"{sd['backlog_candidates']} backlog candidates "
          f"(board queued now: {sd['actual_queued_count']})")
    pipe = s.get("pipeline") or {}
    if pipe:
        print(f"  pipeline: {pipe.get('claimed', 0)} claimed / "
              f"{pipe.get('queued', 0)} queued, "
              f"{pipe.get('claimable_now', 0)} claimable now"
              + (f" — STALL x{pipe['stall_streak']}"
                 if pipe.get("stall_streak") else ""))
    res = s.get("resources") or {}
    if res:
        print("  line slots: " + ", ".join(
            f"{line.split('/')[-1]} {r['open']}/{r['capacity']}"
            for line, r in res.items()))
    if s.get("carried"):
        print(f"  carried (same verdict as last tick): {s['carried']}")
    fb = d.get("feedback")
    if fb:
        if fb.get("skipped"):
            print(f"  feedback: skipped ({fb['skipped']})")
        else:
            print(f"  feedback: {fb['proposals']} open proposals — "
                  + ", ".join(f"{k}={v}"
                              for k, v in fb["outcomes"].items()))
    act = record.get("actuation")
    if act is not None:
        ran = [r for r in act["results"] if "skipped" not in r
               and "error" not in r]
        skipped = sum(1 for p in d["plan"]
                      if isinstance(p.get("would_apply"), dict)
                      and "skipped" in p["would_apply"])
        applied = sum(1 for r in act["results"] if r.get("applied"))
        print(f"  dry-run actuation: {len(ran)} playbook checks, "
              f"{sum(r.get('changed', 0) for r in ran)} would-change tasks"
              + (f", {applied} applied" if applied else "")
              + (f", {skipped} skipped" if skipped else ""))
    for p in d["plan"][:15]:
        print(f"    {p['verdict']:<12} {p['urgency']:>3} {p['kind']:<15} "
              f"{p['id']}  {p['reason'][:80]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true", help="run a single tick")
    ap.add_argument("--activate", action="store_true",
                    help="reserved for phase 6 — refused in shadow mode")
    ap.add_argument("--api", default=API_DEFAULT)
    ap.add_argument("--repo", default=str(REPO_DEFAULT), type=Path)
    ap.add_argument("--state-dir", default=STATE_DIR, type=Path)
    ap.add_argument("--no-ledger", action="store_true")
    ap.add_argument("--dry-run", action="store_true",
                    help="run mapped playbooks in ansible --check mode "
                         "for would-assess-drift items (read-only)")
    ap.add_argument("--apply-runner-tools", action="store_true",
                    help="stage-2: real apply of deploy-runner-tools for "
                         "runner-auto-* findings whose check shows "
                         "changed>0 (implies --dry-run)")
    ap.add_argument("--json", action="store_true", help="dump full record")
    ap.add_argument("--trigger", default=None,
                    choices=["timer", "manual", "cli"],
                    help="what fired this tick (default: env "
                         "DISPATCH_ITERATION_TRIGGER or 'cli') — "
                         "scheduled units pass 'timer'")
    ap.add_argument("--note", default=None,
                    help="free-text reason stamped into the ledger "
                         "record (e.g. 'policy table edit')")
    args = ap.parse_args(argv)

    if args.activate:
        print("dispatch-iteration is shadow-only — activation is the "
              "phase-6 graduated-autonomy gate, not implemented.",
              file=sys.stderr)
        return 2
    if not args.once:
        ap.error("nothing to do — pass --once (shadow tick)")

    record = run_once(args.api, args.repo, state_dir=args.state_dir,
                      write_ledger=not args.no_ledger,
                      dry_run=True if (args.dry_run or args.apply_runner_tools)
                      else None,
                      apply=True if args.apply_runner_tools else None,
                      trigger=args.trigger or os.environ.get(
                          "DISPATCH_ITERATION_TRIGGER", "cli"),
                      note=args.note)
    if args.json:
        print(json.dumps(record, indent=2, sort_keys=True))
    else:
        print_summary(record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
