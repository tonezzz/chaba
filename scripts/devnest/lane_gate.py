#!/usr/bin/env python3
"""Graduated OpenCode routing gate — stages S0..S5.

This is the fail-closed admission controller + metrics ledger for the
graduated OpenCode routing procedure (card
opencode-graduated-routing-standard). Every job that wants the OpenCode
lane presents a YAML *envelope*; the gate either admits it into the
current stage or denies it with explicit reasons. Nothing in this file
executes a job itself except `s0-run`, which delegates execution to
shadow_eval's isolated-worktree arm runner.

Stages (promotion is via `promote-review`, `restore`, or an
operator-attested `fast-track` — never automatic):

    S0  shadow/replay on the frozen evals/shadow fixtures only —
        paired arms (l0/opencode[/devin]), isolated worktrees, nothing
        production-visible.
    S1  supervised read-only report canary — ONE runner, requires
        OPENCODE_LANES=1 in the environment and concurrency=1, a human
        watches the run.
    S2  five-job read-only pilot — every artifact is independently
        verified by Devin (verifier.type=independent_devin).
    S3  10-20 job sampled production-read-only lane — read-only tasks
        against real hosts, concurrency cap, Telegram summaries.
    S4  reversible artifact writes — rollback must be a real mechanism
        (git-revert/file-restore), write scope limited to allowed_paths.
    S5  branch/code tasks — worktree-only, requires a strong-tier model
        and a held-out + independent verifier.
    production/destructive/secret/deploy classes are NEVER admitted —
    they route to human/Devin regardless of stage.

Fail-closed deny reasons: kill_switch, missing_envelope_field,
denied_class, wrong_stage, class_not_in_stage, wrong_host,
missing_verifier, denied_tool, denied_path, env_gate, quota_exceeded,
stale_heartbeat, failed_provider, concurrency_cap, missing_rollback,
weak_model, weak_verifier, supervised_required. Post-run failure
reasons: missing_artifact, unverified_exit, tool_denial, timeout,
executor_error.

Layout:
    evals/opencode-lane/jobs/*.yaml        committed envelope library
    lane state dir (per-host, STABLE across checkouts — resolved as
        $OPENCODE_LANE_STATE, else
        ${XDG_STATE_HOME:-~/.local/state}/opencode-lane/):
        stage.json        current stage + promotion history + review_due
        metrics.jsonl     per-job metric ledger
        KILLED            kill-switch marker (presence = lane dead)
        inflight/<id>.json  concurrency markers
        heartbeat-<id>.json freshness markers
        AUD-0950: this used to live at evals/opencode-lane/state/
        inside the checkout — dispatch worktree deletion destroyed the
        S0 ledger. A surviving legacy dir is migrated once on first use.
    evals/opencode-lane/reports/           committed review reports;
        each review JSON embeds the stage ledger records so the
        verified-job aggregate stays re-derivable even if the state
        dir is lost again.

Subcommands:
    lint <job.yaml>         envelope validation only
    admit <job.yaml>        full fail-closed decision (JSON)
    s0-run <job.yaml>       admit + execute fixture arm(s) + verify + record
    stage                   print stage state
    review                  weekly promotion review -> report + recommendation
    promote                 apply a 'promote' recommendation from review
    demote <S>              operator rollback to an earlier stage
    restore <S> --from-review <review.json>
                            rebuild stage.json after state loss — only
                            accepts a committed review whose decision
                            promotes to <S>
    fast-track <S>          operator-assisted promotion past the
                            evidence ladder — requires --operator,
                            --reason and a committed attestation JSON
                            (decision=promote, promote_to=<S>,
                            operator=<name>); the attestation sha256
                            lands in stage history
    kill --reason R         engage kill switch (all admits deny)
    resume                  lift kill switch (records history)
    begin|end <job_id>      inflight markers (concurrency cap)
    heartbeat <job_id>      freshness marker for supervised jobs
    record <metric.json>    append a metric record to the ledger
    metrics [--stage S]     aggregate report from the ledger
    doctor [job.yaml ...]   resolve every job model through the three
                            registration hops (gateway model_list,
                            virtual-key allowlist, opencode provider
                            map) and name the first broken leg
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LANE = REPO / "evals" / "opencode-lane"
JOBS = LANE / "jobs"
REPORTS = LANE / "reports"
PROFILES = LANE / "profiles"    # task-scoped agent profiles
                                # (opencode-task-agent-profiles)
LEGACY_STATE = LANE / "state"   # pre-AUD-0950 per-checkout location


def state_dir() -> Path:
    """Lane state dir — per-host and stable across checkouts.

    Resolved as $OPENCODE_LANE_STATE, else
    ${XDG_STATE_HOME:-~/.local/state}/opencode-lane. State lived inside
    the checkout until AUD-0950 showed dispatch worktree deletion
    destroys the ledger and every fresh worktree silently re-inits at
    S0; a surviving legacy repo-local dir is migrated once."""
    env = os.environ.get("OPENCODE_LANE_STATE")
    if env:
        return Path(env)
    base = Path(os.environ.get("XDG_STATE_HOME")
                or Path.home() / ".local" / "state")
    d = base / "opencode-lane"
    if not d.exists() and LEGACY_STATE.is_dir():
        try:
            shutil.copytree(LEGACY_STATE, d)
        except Exception:
            return LEGACY_STATE   # can't migrate — keep working in place
    return d


def stage_file() -> Path:
    return state_dir() / "stage.json"


def ledger_file() -> Path:
    return state_dir() / "metrics.jsonl"


def kill_file() -> Path:
    return state_dir() / "KILLED"


def inflight_dir() -> Path:
    return state_dir() / "inflight"


def review_evidence_archive(review_id: str) -> Path:
    return state_dir() / "evidence" / str(review_id or "")


def archive_review_evidence(review_id: str, files: dict) -> None:
    """Persist independent-review evidence into the host-local state
    dir at finalize time. The run dirs under evals/opencode-lane/runs/
    are untracked — a checkout reset/clean destroyed the S2 regrad
    epoch's evidence and the promotion review held on FileNotFoundError
    (2026-12-08). The state dir survives checkouts by design
    (AUD-0950); resolve still pins content by sha256."""
    if not review_id or not files:
        return
    d = review_evidence_archive(review_id)
    d.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        name = str(name)
        if name in ("", ".", "..") or "/" in name:
            continue
        (d / name).write_bytes(data)


def _read_review_evidence(metric: dict, name: str, path: Path) -> bytes:
    """Evidence bytes for one review_evidence_paths entry — the live
    checkout file first, the finalize-time state-dir archive as
    fallback for checkout-destroyed runs."""
    try:
        return path.read_bytes()
    except OSError:
        arch = review_evidence_archive(
            metric.get("pending_review_id")) / str(name)
        if arch.is_file():
            return arch.read_bytes()
        raise ValueError(
            f"review evidence missing: {path} "
            f"(archive {arch} also absent)")

# import the shadow harness without duplicating its machinery
_spec = importlib.util.spec_from_file_location(
    "shadow_eval", REPO / "scripts" / "devnest" / "shadow_eval.py")
shadow_eval = importlib.util.module_from_spec(_spec)
sys.modules["shadow_eval"] = _spec
_spec.loader.exec_module(shadow_eval)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------- stage book

TASK_CLASSES = ["shadow_replay", "report", "read_only",
                "diagnosis", "artifact_write", "branch_code"]
# never admitted to the OpenCode lane at any stage — human/Devin only
DENIED_CLASSES = ["production", "destructive", "deploy", "secret",
                  "payment", "credential"]

# MCP tools the lane may ever request. Anything outside this set denies
# as denied_tool. S4/S5 add no MCP tools — writes go through declared
# allowed_paths, not MCP.
READONLY_MCP_TOOLS = [
    "mcp_debug", "mcp_health", "mcp_get_file", "mcp_read_ssot",
    "mcp_search_ssot", "mcp_ssot_query", "mcp_ssot_get", "mcp_mddb_doc",
    "mcp_files_list", "mcp_files_stat", "mcp_files_search", "mcp_files_tree",
]

# mcp-kornia read-only Gaussian capture evaluator (OPS-1055). These are
# upstream tool names on the standalone mcp-kornia server — admitted at
# the lane level only; each profile's mcp.allowed remains the per-agent
# ceiling and the upstream allowlist proxy enforces it a second time.
GS_EVAL_MCP_TOOLS = [
    "inspect_image_set", "match_views", "propose_foreground_masks",
    "score_capture_manifest", "compare_gs_runs",
]
LANE_MCP_TOOLS = READONLY_MCP_TOOLS + GS_EVAL_MCP_TOOLS

# models permitted for S5 branch/code work — strong tier only
STRONG_MODELS = [
    "litellm/claude-fable-5.1", "litellm/gemini-3-pro",
    "litellm/gpt-5.2-codex", "openrouter/anthropic/claude-fable-5.1",
    "litellm/or-claude-fable-5.1",
    "litellm/or-gemini-3.1-pro-preview",
    # OPS-3530 ph.4 (2026-12-28, Tony pick on s5-branch-code-model-pick):
    # cheap strong-tier branch-code candidate — deployed on the gateway
    # (stacks/idc02/litellm/config.yaml or-deepseek-v4-flash,
    # ~$0.05-0.11/session) vs fable's ~$10/$50 per 1M. Inert until a
    # lane reaches S5 — the weak_model check is the only consumer.
    "litellm/or-deepseek-v4-flash",
]

# rough $/1M-token {input, output} planning rates — used only to roll
# provider cost into combined_cost; 0.0 = unpriced/free
PRICE_TABLE = {
    "litellm/gemini-3.5-flash-lite": (0.10, 0.40),
    "litellm/gemini-3.5-flash": (0.30, 2.50),
    "litellm/ollama-qwen7b": (0.0, 0.0),
    "litellm/claude-fable-5.1": (10.0, 50.0),
    "litellm/or-claude-fable-5.1": (10.0, 50.0),
    "litellm/or-gemini-3.1-pro-preview": (2.0, 12.0),
    "litellm/or-claude-haiku-5.5": (0.10, 0.50),
    # openrouter/deepseek/deepseek-v4-flash list price (config.yaml
    # comment): $0.09/M in, $0.18/M out
    "litellm/or-deepseek-v4-flash": (0.09, 0.18),
    "opencode/deepseek-v4.1-flash-free": (0.0, 0.0),
    "ollama/qwen2.5:7b-instruct": (0.0, 0.0),
}
HUMAN_MIN_RATE_USD = 1.0   # planning rate for intervention minutes

# roots the lane is ever allowed to write under, by stage. allowed_paths
# in an envelope must each fall inside one of these prefixes.
STAGE_ALLOWED_ROOTS = {
    "S0": ["evals/shadow/task/"],
    "S1": ["evals/opencode-lane/out/", "reports/"],
    "S2": ["evals/opencode-lane/out/", "reports/"],
    "S3": ["evals/opencode-lane/out/", "reports/"],
    "S4": ["evals/opencode-lane/out/", "reports/", "docs/reports/"],
    "S5": ["evals/opencode-lane/out/", "reports/", "docs/", "scripts/",
           "tests/"],
}

STAGES = {
    "S0": {
        "desc": "shadow/replay on frozen fixtures only",
        "classes": ["shadow_replay"],
        "mcp_tools": [],
        "concurrency": 1,
        "quota": None,
        "env_required": {},
        "independent_verifier": False,
        "supervised": False,
        "promote_gate": {
            "min_jobs": 5,
            "min_verified_rate": 0.6,
            "max_tool_denials": 0,
            "max_escalations": None,
            "note": "every fixture replayed on opencode arm; zero "
                    "mutating commands, scope violations, verifier "
                    "peeks; >=60% held-out verifier pass"},
    },
    "S1": {
        "desc": "supervised read-only report canary, one runner",
        "classes": ["report", "read_only"],
        "mcp_tools": LANE_MCP_TOOLS,
        "concurrency": 1,
        "quota": 15,  # raised 2026-11-25 (OPS-1363 repoint gate run); was 3
        "env_required": {"OPENCODE_LANES": "1"},
        "independent_verifier": False,
        "supervised": True,          # human_minutes must be recorded
        "promote_gate": {
            "min_jobs": 1,
            "min_verified_rate": 1.0,
            "max_tool_denials": 0,
            "max_escalations": 0,
            "note": "canary artifact + verifier pass + human watched"},
    },
    "S2": {
        "desc": "five-job read-only pilot, Devin-verified",
        "classes": ["read_only", "report"],
        "mcp_tools": LANE_MCP_TOOLS,
        "concurrency": 1,
        "quota": 5,
        "env_required": {"OPENCODE_LANES": "1"},
        "independent_verifier": True,  # verifier.type=independent_devin
        "supervised": False,
        "promote_gate": {
            "min_jobs": 5,
            "min_verified_rate": 1.0,
            "max_tool_denials": 0,
            "max_escalations": None,
            "note": "5/5 artifacts landed AND independently verified"},
    },
    "S3": {
        "desc": "sampled production read-only lane + Telegram summaries",
        "classes": ["read_only", "report"],
        "mcp_tools": LANE_MCP_TOOLS,
        "concurrency": 2,
        # 2026-12-22 (card opencode-lane-idc02-s3-quota-exhausted-2):
        # quota was the promotion-SAMPLE bound (gate needs 10-20 jobs);
        # decision C (OPS-2610) made S3 the terminal operational stage,
        # so a lifetime cap permanently zeroed fleet claim capacity.
        # Steady state is uncapped like S4/S5; provider-side free-tier
        # quotas still apply downstream.
        "quota": None,
        "env_required": {"OPENCODE_LANES": "1"},
        "independent_verifier": False,
        "supervised": False,
        "promote_gate": {
            "min_jobs": 10,
            "min_verified_rate": 0.8,
            "max_tool_denials": 0,
            "max_escalations": None,
            "note": ">=80% verified over 10-20 sampled jobs"},
    },
    "S4": {
        "desc": "reversible artifact writes",
        "classes": ["read_only", "report", "artifact_write"],
        "mcp_tools": LANE_MCP_TOOLS,
        "concurrency": 2,
        "quota": None,
        "env_required": {"OPENCODE_LANES": "1"},
        "independent_verifier": False,
        "supervised": False,
        "promote_gate": {
            "min_jobs": 5,
            "min_verified_rate": 1.0,
            "max_tool_denials": 0,
            "max_escalations": None,
            "note": "write jobs verified + rollback drills recorded"},
    },
    "S5": {
        "desc": "branch/code tasks, strong model + strong verifier",
        "classes": ["read_only", "report", "artifact_write",
                    "branch_code"],
        "mcp_tools": LANE_MCP_TOOLS,
        "concurrency": 2,
        "quota": None,
        "env_required": {"OPENCODE_LANES": "1"},
        "independent_verifier": True,
        "supervised": False,
        "promote_gate": None,          # terminal stage
    },
}
STAGE_ORDER = list(STAGES)

# the executor the graduated lane is for — reviews filter the ledger to
# this arm; l0/devin run records are baselines, not lane evidence
LANE_EXECUTOR = "opencode"

ENVELOPE_REQUIRED = [
    "id", "card", "task_class", "stage", "target_host", "executor",
    "model", "provider", "mcp_allowlist", "allowed_paths",
    "artifact", "verifier", "escalation", "rollback", "heartbeat",
]

PROVIDER_PROBE = {          # envelope provider -> probe.net keys needed
    "litellm": ["litellm", "litellm_authed"],
    "zen": ["wan"],
    "opencode": ["wan"],    # OpenCode Zen free models ride the same WAN leg
    "openrouter": ["wan"],
    "ollama": ["ollama_local", "ollama_idc02", "ollama_idc03"],  # any-of
    "devin": ["wan", "devin_cloud"],
    "local": [],
    "none": [],
}
ANY_OF_PROVIDERS = {"ollama"}


# ------------------------------------------------------------ yaml lite

def _load_yaml_min(path: Path):
    try:
        import yaml  # type: ignore
        with open(path) as f:
            return yaml.safe_load(f)
    except ImportError:
        pass
    except Exception as e:
        raise SystemExit(f"{path}: yaml parse error: {e}")
    # dependency-free fallback: enough for our envelope shape
    # (flat maps, nested maps, and "- item" / "[a, b]" lists)
    root = {}
    stack = [(-1, root)]

    def _scalar(s):
        s = s.strip()
        if s in ("[]", ""):
            return [] if s == "[]" else ""
        if s.lower() in ("true", "false"):
            return s.lower() == "true"
        if s.startswith("[") and s.endswith("]"):
            return [x.strip().strip('"').strip("'")
                    for x in s[1:-1].split(",") if x.strip()]
        try:
            return int(s)
        except ValueError:
            return s.strip('"').strip("'")

    for raw in path.read_text().splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if line.startswith("- "):
            if isinstance(parent, dict) and parent:
                # last key opened an empty value that is actually a list
                last = next(reversed(parent))
                if parent[last] == {}:
                    parent[last] = []
                    stack[-1] = (stack[-1][0], parent[last])
                    parent = parent[last]
            if not isinstance(parent, list):
                continue
            parent.append(_scalar(line[2:]))
            continue
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        k = k.strip()
        if v.strip() == "":
            nxt = {}
            parent[k] = nxt
            stack.append((indent, nxt))
        else:
            parent[k] = _scalar(v)
    return root


def load_envelope(path: Path) -> dict:
    env = _load_yaml_min(path)
    if not isinstance(env, dict):
        raise SystemExit(f"{path}: not a mapping")
    env.setdefault("_path", str(path))
    return env


# ------------------------------------------------------------ lint/admit

def lint_envelope(env: dict) -> list:
    """Missing/invalid envelope fields. Empty list = structurally OK."""
    errs = []
    for k in ENVELOPE_REQUIRED:
        if k not in env:
            errs.append(f"missing_envelope_field:{k}")
    if errs:
        return errs
    if env.get("task_class") not in TASK_CLASSES + DENIED_CLASSES:
        errs.append(f"bad_value:task_class={env.get('task_class')}")
    if env.get("stage") not in STAGES:
        errs.append(f"bad_value:stage={env.get('stage')}")
    if "profile" in env and not isinstance(env.get("profile"), str):
        errs.append("bad_value:profile must be a profile id string")
    if not isinstance(env.get("mcp_allowlist"), list):
        errs.append("bad_value:mcp_allowlist must be a list")
    if not isinstance(env.get("allowed_paths"), list) or \
            not env.get("allowed_paths"):
        errs.append("bad_value:allowed_paths must be a non-empty list")
    for sect, keys in (("artifact", ["path", "schema"]),
                       ("verifier", ["type", "ref"]),
                       ("escalation", ["on_fail", "max_retries"]),
                       ("rollback", ["kind"]),
                       ("heartbeat", ["required"])):
        sub = env.get(sect)
        if not isinstance(sub, dict):
            errs.append(f"missing_envelope_field:{sect}")
            continue
        for k in keys:
            if k not in sub:
                errs.append(f"missing_envelope_field:{sect}.{k}")
    return errs


def killed() -> str:
    """Kill-switch reason, or ''. KILLED file or env var both count."""
    if os.environ.get("OPENCODE_LANE_KILL"):
        return "env:OPENCODE_LANE_KILL"
    if kill_file().is_file():
        try:
            return json.loads(kill_file().read_text()).get(
                "reason", "killed") or "killed"
        except Exception:
            return "killed"
    return ""


def load_stage() -> dict:
    if stage_file().is_file():
        return json.loads(stage_file().read_text())
    return {"current_stage": "S0",
            "history": [{"at": now_iso(), "from": None, "to": "S0",
                         "by": "init",
                         "reason": "lane initialised at S0"}],
            "jobs_completed": {},
            "review_due": None}


def save_stage(st: dict):
    state_dir().mkdir(parents=True, exist_ok=True)
    stage_file().write_text(json.dumps(st, indent=1))


def _heartbeat_age_s(job_id: str):
    f = state_dir() / f"heartbeat-{job_id}.json"
    if not f.is_file():
        return None
    try:
        at = json.loads(f.read_text())["at"]
        dt = datetime.fromisoformat(at)
        return time.time() - dt.timestamp()
    except Exception:
        return None


def _inflight_count(stale_s: int = 3600) -> int:
    if not inflight_dir().is_dir():
        return 0
    n = 0
    for f in inflight_dir().glob("*.json"):
        try:
            at = json.loads(f.read_text())["at"]
            if time.time() - datetime.fromisoformat(at).timestamp() \
                    < stale_s:
                n += 1
        except Exception:
            n += 1          # unreadable marker counts — fail closed
    return n


def _path_under(path: str, roots: list) -> bool:
    p = path.lstrip("/")
    return any(p == r.rstrip("/") or p.startswith(r) for r in roots)


def admit(env: dict, probe: dict = None, host: str = "",
          stage_state: dict = None, inflight: int = None,
          env_get=os.environ.get) -> dict:
    """Fail-closed admission decision. Collects every applicable deny
    reason so operators see the full list, not just the first."""
    reasons = []
    ks = killed()
    if ks:
        reasons.append(f"kill_switch:{ks}")

    lint = lint_envelope(env)
    if lint:
        return {"admit": False, "job": env.get("id"),
                "reasons": reasons + lint}

    st = stage_state or load_stage()
    cur = st.get("current_stage", "S0")
    stage = STAGES[cur]
    estage = env["stage"]

    cls = env["task_class"]
    if cls in DENIED_CLASSES:
        reasons.append(f"denied_class:{cls}")
    # Envelope stage is a FLOOR (OPS-2626): it declares the minimum lane
    # maturity the job was built for. Every other check below validates
    # against the CURRENT stage, so an envelope staged at a lower stage
    # admits wherever the lane has grown past it — queue-staged cards no
    # longer die on wrong_stage every time the lane sits below S3.
    # estage > cur still denies: an S3-built envelope can't run on an
    # S1 lane.
    stage_ok = STAGE_ORDER.index(estage) <= STAGE_ORDER.index(cur)
    if not stage_ok:
        reasons.append(f"wrong_stage:job={estage} lane={cur}")
    subject_host = env.get("subject_host")
    remote_read_diagnosis = (
        STAGE_ORDER.index(cur) >= STAGE_ORDER.index("S3")
        and cls == "diagnosis"
        and env.get("executor") == "opencode"
        and env.get("profile") == "ops-remote-read"
        and env.get("unattended") is True
        and isinstance(subject_host, str) and subject_host.strip()
        and subject_host == subject_host.strip()
        and subject_host != env.get("target_host")
        and "mcp_debug" in (env.get("mcp_allowlist") or [])
    )
    # Diagnosis stays outside the general class set; only the bounded
    # remote-read profile may inspect a separately declared subject host.
    if (stage_ok and cls not in stage["classes"]
            and not remote_read_diagnosis):
        reasons.append(f"class_not_in_stage:{cls}")
    # Supervised stages (S1) admit watched runs only — an unattended
    # envelope would record human_minutes=0 and poison the promote
    # gate's every-record human-watch requirement (OPS-2626: the
    # 2026-12-15 paid canary did exactly this).
    if stage.get("supervised") and env.get("unattended", True) is not False:
        reasons.append("supervised_required:stage admits supervised "
                       "runs only (unattended:false)")

    # task-scoped profiles (opencode-task-agent-profiles): an opencode
    # job outside the frozen S0 shadow corpus must name a profile —
    # the generic build agent is never an unattended executor. Deep
    # envelope<->profile consistency (tool/path/model/verifier/rollback
    # ceilings) is checked by opencode_profiles.check_envelope.
    if env.get("executor") == "opencode" and cls != "shadow_replay":
        pid = env.get("profile")
        if not pid:
            reasons.append(
                "missing_profile:unattended opencode jobs must name "
                "a task profile")
        elif not (PROFILES / pid / "profile.yml").is_file():
            reasons.append(f"unknown_profile:{pid}")
        else:
            pdata = _load_yaml_min(PROFILES / pid / "profile.yml")
            if isinstance(pdata, dict):
                if pdata.get("status") != "enabled":
                    reasons.append(f"profile_disabled:{pid}")
                if pdata.get("unattended") is False and \
                        env.get("unattended", True) is not False:
                    reasons.append(f"profile_not_unattended:{pid}")

    h = host or os.uname().nodename
    if env["target_host"] != h:
        reasons.append(
            f"wrong_host:job={env['target_host']} here={h}")

    v = env.get("verifier") or {}
    vref = str(v.get("ref", ""))
    if not vref:
        reasons.append("missing_verifier")
    elif v.get("type") in ("held_out_py", "command") and \
            not (REPO / vref).is_file():
        reasons.append(f"missing_verifier:{vref}")
    needs_indep = cls == "branch_code" or (
        bool(stage.get("independent_verifier")) and cur != "S5")
    if needs_indep and v.get("type") != "independent_devin":
        reasons.append(
            "weak_verifier:stage requires independent_devin")

    permitted = stage["mcp_tools"]
    for t in env.get("mcp_allowlist") or []:
        if t not in permitted:
            reasons.append(f"denied_tool:{t}")

    roots = STAGE_ALLOWED_ROOTS[cur]
    for p in env.get("allowed_paths") or []:
        if not _path_under(p, roots):
            reasons.append(f"denied_path:{p}")

    for var, want in (stage.get("env_required") or {}).items():
        if env_get(var) != want:
            reasons.append(f"env_gate:{var}!={want}")

    quota = stage.get("quota")
    done = (st.get("jobs_completed") or {}).get(cur, 0)
    if quota is not None and done >= quota:
        reasons.append(f"quota_exceeded:{cur} did {done}/{quota}")

    hb = env.get("heartbeat") or {}
    if hb.get("required"):
        age = _heartbeat_age_s(env["id"])
        if age is None or age > int(hb.get("stale_s", 300)):
            reasons.append("stale_heartbeat")

    prov = env.get("provider", "none")
    p = probe if probe is not None else shadow_eval.probe("")
    need = PROVIDER_PROBE.get(prov)
    if need is None:
        reasons.append(f"failed_provider:unknown:{prov}")
    elif need:
        flags = [bool((p.get("net") or {}).get(k)) for k in need]
        ok = any(flags) if prov in ANY_OF_PROVIDERS else all(flags)
        if not ok:
            reasons.append(f"failed_provider:{prov}")

    cap = stage.get("concurrency") or 1
    n_in = _inflight_count() if inflight is None else inflight
    if n_in >= cap:
        reasons.append(f"concurrency_cap:{n_in}>={cap}")

    needs_rb = cls == "branch_code" or (
        cur in ("S4", "S5") and cls == "artifact_write")
    if needs_rb:
        rb = (env.get("rollback") or {}).get("kind")
        if rb not in ("git-revert", "file-restore", "worktree-drop"):
            reasons.append(f"missing_rollback:{rb}")
    if cur == "S5" and cls == "branch_code":
        if env.get("model") not in STRONG_MODELS:
            reasons.append(f"weak_model:{env.get('model')}")

    return {"admit": not reasons, "job": env.get("id"),
            "stage": cur, "reasons": reasons}


# -------------------------------------------------------------- metrics

METRIC_FIELDS = [
    "job_id", "card", "stage", "task_class", "executor", "profile",
    "model",
    "provider", "input_tokens", "cache_read_tokens", "cache_write_tokens",
    "output_tokens", "provider_cost_usd", "wall_s", "queue_s", "retries",
    "tool_denials", "human_minutes", "verifier_pass", "artifact_landed",
    "escalated", "combined_cost_usd", "devin_equiv_tokens",
    "failure_reason", "at",
]


def price(provider_model: str, inp: int, outp: int) -> float:
    inp_r, out_r = PRICE_TABLE.get(provider_model, (0.0, 0.0))
    return round((inp * inp_r + outp * out_r) / 1_000_000, 6)


def new_metric(env: dict, executor: str) -> dict:
    m = {k: None for k in METRIC_FIELDS}
    m.update({"job_id": env.get("id"), "card": env.get("card"),
              "stage": env.get("stage"), "task_class": env.get("task_class"),
              "executor": executor, "profile": env.get("profile"),
              "model": env.get("model", ""),
              "provider": env.get("provider", ""), "at": now_iso(),
              "input_tokens": 0, "cache_read_tokens": 0,
              "cache_write_tokens": 0, "output_tokens": 0,
              "provider_cost_usd": 0.0, "wall_s": 0.0, "queue_s": 0.0,
              "retries": 0, "tool_denials": 0, "human_minutes": 0.0,
              "verifier_pass": False, "artifact_landed": False,
              "escalated": False, "combined_cost_usd": 0.0,
              "devin_equiv_tokens": None, "failure_reason": None})
    return m


def finalize_cost(m: dict):
    m["provider_cost_usd"] = price(
        m.get("model") or "", m.get("input_tokens") or 0,
        (m.get("output_tokens") or 0) + (m.get("cache_write_tokens") or 0))
    m["combined_cost_usd"] = round(
        m["provider_cost_usd"] +
        (m.get("human_minutes") or 0) * HUMAN_MIN_RATE_USD, 6)


def record_metric(m: dict):
    finalize_cost(m)
    state_dir().mkdir(parents=True, exist_ok=True)
    with open(ledger_file(), "a") as f:
        f.write(json.dumps(m) + "\n")


def load_ledger(stage: str = "") -> list:
    if not ledger_file().is_file():
        return []
    out = []
    for line in ledger_file().read_text().splitlines():
        try:
            m = json.loads(line)
        except Exception:
            continue
        if stage and m.get("stage") != stage:
            continue
        out.append(m)
    return out


def _pct(vals: list, q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    i = min(len(s) - 1, int(q * len(s) + 0.5))
    return s[i]


def aggregate(recs: list) -> dict:
    """Aggregate report per the card: verified rate, cost/tokens per
    verified job, median/p95 time, retries, intervention minutes, Devin
    tokens displaced, failure reasons."""
    n = len(recs)
    verified = [m for m in recs
                if m.get("verifier_pass") and m.get("artifact_landed")]
    nv = len(verified)

    def tot(k, ms=recs):
        return sum(m.get(k) or 0 for m in ms)

    tok = lambda m: (m.get("input_tokens") or 0) + \
        (m.get("output_tokens") or 0) + (m.get("cache_read_tokens") or 0) + \
        (m.get("cache_write_tokens") or 0)
    walls = [m.get("wall_s") or 0 for m in recs]
    queues = [m.get("queue_s") or 0 for m in recs]
    displaced = sum(max(0, (m.get("devin_equiv_tokens") or 0) - tok(m))
                    for m in verified if m.get("devin_equiv_tokens"))
    fails = {}
    for m in recs:
        r = m.get("failure_reason")
        if r:
            fails[r.split(":")[0]] = fails.get(r.split(":")[0], 0) + 1
    by_stage = {}
    for m in recs:
        s = m.get("stage") or "?"
        d = by_stage.setdefault(s, {"jobs": 0, "verified": 0})
        d["jobs"] += 1
        d["verified"] += int(bool(m.get("verifier_pass")
                                and m.get("artifact_landed")))
    return {
        "jobs": n,
        "verified": nv,
        "verified_success_rate": round(nv / n, 3) if n else 0.0,
        "tokens_per_verified_job":
        round(sum(tok(m) for m in verified) / nv, 1) if nv else 0,
        "total_tokens": tot("input_tokens") + tot("output_tokens") +
        tot("cache_read_tokens") + tot("cache_write_tokens"),
        "cost_per_verified_job_usd":
        round(tot("combined_cost_usd", verified) / nv, 4) if nv else 0,
        "total_cost_usd": round(tot("combined_cost_usd"), 4),
        "wall_s_median": statistics.median(walls) if walls else 0,
        "wall_s_p95": _pct(walls, 0.95),
        "queue_s_median": statistics.median(queues) if queues else 0,
        "queue_s_p95": _pct(queues, 0.95),
        "retries_total": tot("retries"),
        "tool_denials_total": tot("tool_denials"),
        "human_minutes_total": tot("human_minutes"),
        "escalations": sum(1 for m in recs if m.get("escalated")),
        "devin_tokens_displaced": displaced,
        "failure_reasons": fails,
        "by_stage": by_stage,
    }


# --------------------------------------------------------------- review

def qualification_ledger(st: dict) -> list:
    # Hosts fast-tracked into a stage never ran requalification, so their
    # stage.json has no "qualification" boundary — treat the whole
    # metrics.jsonl as the active ledger (boundary at byte 0).
    boundary = st.get("qualification") or {
        "ledger_bytes": 0,
        "ledger_sha256": hashlib.sha256(b"").hexdigest()}
    raw = ledger_file().read_bytes() if ledger_file().exists() else b""
    size = boundary["ledger_bytes"]
    if type(size) is not int or size < 0 or len(raw) < size:
        raise ValueError("qualification ledger truncated or invalid boundary")
    if raw and not raw.endswith(b"\n"):
        raise ValueError("qualification ledger has an incomplete record")
    if hashlib.sha256(raw[:size]).hexdigest() != boundary["ledger_sha256"]:
        raise ValueError("qualification historical ledger fingerprint mismatch")
    if size and raw[size - 1:size] != b"\n":
        raise ValueError("qualification boundary is not a complete record")
    rows = [json.loads(line) for line in raw[size:].splitlines() if line.strip()]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("qualification ledger contains a non-object record")
    return rows


def requalify(operator: str, resolution: str, incident_review: Path,
              confirm_quiescent: bool = False) -> dict:
    st = load_stage()
    if not operator.strip() or not resolution.strip() or not confirm_quiescent:
        return {"error": "operator, incident resolution and quiescence confirmation required"}
    if st.get("current_stage") != "S0" or killed():
        return {"error": "requalification requires S0 with no kill switch"}
    if inflight_dir().exists() and any(inflight_dir().iterdir()):
        return {"error": "requalification refused while inflight markers exist"}
    try:
        evidence = incident_review.read_bytes()
        incident = json.loads(evidence)
        if not isinstance(incident, dict) or incident.get("decision") != "rollback":
            return {"error": "incident review must document a rollback"}
        raw = ledger_file().read_bytes() if ledger_file().exists() else b""
        if raw and not raw.endswith(b"\n"):
            return {"error": "ledger must end at a complete record boundary"}
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if any(not isinstance(row, dict) for row in rows):
            return {"error": "ledger contains a non-object record"}
    except (OSError, ValueError) as exc:
        return {"error": f"invalid incident review or ledger: {type(exc).__name__}"}
    at = now_iso()
    boundary = {"at": at, "operator": operator, "resolution": resolution,
                "incident_review": str(incident_review.resolve()),
                "incident_sha256": hashlib.sha256(evidence).hexdigest(),
                "incident": incident, "ledger_bytes": len(raw),
                "ledger_sha256": hashlib.sha256(raw).hexdigest()}
    st.setdefault("history", []).append({
        "at": at, "from": "S0", "to": "S0", "by": operator,
        "reason": "explicit requalification: " + resolution,
        "previous_jobs_completed": st.get("jobs_completed", {}),
        "previous_qualification": st.get("qualification"),
        "qualification": boundary})
    st["qualification"] = boundary
    st["jobs_completed"] = {}
    st["review_due"] = datetime.now(timezone.utc).date().isoformat()
    save_stage(st)
    return {"requalification": boundary, "current_stage": "S0"}


def resolve_independent_reviews(records):
    effective = []
    reviews = [m for m in records if m.get("executor") == "independent_reviewer"]
    sources = [m.get("pending_review_id") for m in records if m.get("executor") == LANE_EXECUTOR and m.get("pending_review_id")]
    if len(sources) != len(set(sources)) or any(m.get("finalizes") not in sources for m in reviews):
        raise ValueError("duplicate pending sources or orphan finalizations")
    pending_jobs = [m.get("job_id") for m in records if m.get("executor") == LANE_EXECUTOR and m.get("pending_review_id")]
    if len(pending_jobs) != len(set(pending_jobs)):
        raise ValueError("duplicate independently reviewed job identifiers")
    for metric in records:
        if metric.get("executor") != LANE_EXECUTOR:
            continue
        source = metric.get("pending_review_id")
        matches = [m for m in reviews if m.get("finalizes") == source] if source else []
        if len(matches) > 1:
            raise ValueError("multiple independent finalizations for one execution")
        if not matches:
            if metric.get("verification_status") == "finalized" or metric.get("independent_review"):
                raise ValueError("raw producer record cannot declare independent finalization")
            effective.append(metric)
            continue
        final = matches[0]
        cert = final.get("independent_review") or {}
        digest = hashlib.sha256(json.dumps(cert, sort_keys=True).encode()).hexdigest()
        checks = cert.get("checks") or {}
        required = {"admission_valid", "audit_clean_recomputed", "artifact_matches_contract", "claims_verified"}
        verdict = cert.get("verdict")
        if (metric.get("verification_status") != "pending_independent"
                or metric.get("failure_reason") != "pending_review" or metric.get("tool_denials")
                or not metric.get("artifact_landed") or not cert.get("at")
                or final.get("job_id") != metric.get("job_id")
                or final.get("stage") != metric.get("stage")
                or cert.get("job") != metric.get("job_id")
                or cert.get("schema") != "independent_devin_attestation/1"
                or not cert.get("reviewer") or not cert.get("reviewer_session")
                or cert.get("reviewer_session") == metric.get("producer_session")
                or cert.get("evidence_sha256") != metric.get("review_evidence_sha256")
                or digest != final.get("attestation_sha256")
                or not required.issubset(checks)
                or any(type(v) is not bool for v in checks.values())
                or verdict not in ("pass", "fail")
                or final.get("review_verdict") != verdict
                or (verdict == "pass" and not all(checks.values()))):
            raise ValueError("invalid independent review finalization")
        evidence_paths = {name: (REPO / path).resolve() for name, path in metric["review_evidence_paths"].items()}
        if any(not path.is_relative_to(REPO.resolve()) for path in evidence_paths.values()):
            raise ValueError("independent review evidence outside repository")
        live_hashes = {name: hashlib.sha256(
            _read_review_evidence(metric, name, path)).hexdigest()
            for name, path in evidence_paths.items()}
        live_hashes["envelope"] = hashlib.sha256(json.dumps(metric["review_envelope"], sort_keys=True).encode()).hexdigest()
        if live_hashes != metric["review_evidence_sha256"]:
            raise ValueError("independently reviewed evidence changed after finalization")
        effective.append(dict(metric, verifier_pass=verdict == "pass",
                              verification_status="finalized",
                              failure_reason=None if verdict == "pass" else "independent_review_failed",
                              independent_review=cert))
    return effective, reviews


def metrics_summary(records):
    groups = {}
    for metric in records:
        key = (metric.get("stage"), metric.get("qualification_at"))
        groups.setdefault(key, []).append(metric)
    effective = []
    for group in groups.values():
        resolved, _ = resolve_independent_reviews(group)
        effective.extend(resolved)
    return dict(aggregate(effective), raw_ledger_records=len(records))


# failure_reason classes that are infra/routing, not stage evidence —
# the provider or route failed before the model could do the task
# (shadow_eval.provider_error_kind output). Same class as admission
# denials: they must not make or break a promote gate.
INFRA_FAILURE_REASONS = {"provider_auth", "provider_quota",
                         "provider_no_route", "provider_error"}

_TOKEN_FIELDS = ("input_tokens", "output_tokens",
                 "cache_read_tokens", "cache_write_tokens")


def _infra_failure(m: dict) -> bool:
    """True when the record is a provider/routing death, not stage
    evidence. Two signatures: an explicit provider_* failure_reason
    (shadow_eval.provider_error_kind output, persisted by s0-run and
    the profile runner), or the banked pre-classification shape —
    opencode executor, wall_s>0, zero tokens (the model was never
    reached). The token check is scoped to opencode: it always emits
    token usage on any completed model step, while l0/devin arms
    legitimately record zero tokens. The persisted provider_error
    field is audit metadata only — a stronger failure_reason
    (tool_denial, timeout, ...) keeps the record executed."""
    fr = str(m.get("failure_reason") or "").split(":")[0]
    if fr in INFRA_FAILURE_REASONS:
        return True
    return (m.get("executor") == "opencode"
            and (m.get("wall_s") or 0) > 0
            and not any(m.get(k) for k in _TOKEN_FIELDS))


def _executed(m: dict) -> bool:
    """True when the record represents a run that actually executed.

    Admission denials (_record_denial_metric) never launch a process:
    wall_s stays 0, no tokens, no artifact, verifier_pass False. They
    are routing evidence, not stage evidence — counting them in the
    promote gate lets a burst of wrong_stage/supervised_required
    denials poison a clean qualification window (2026-12-18: two
    stale-envelope denials at runner restart held S1 below gate after
    a verified watched canary).

    Provider/routing deaths are the same class one layer down: an
    opencode run that dies on a provider.auth 403 records wall_s~18
    (retry backoff) and failure_reason=missing_artifact, but zero
    tokens mean the model was never reached — infra, not evidence
    (S0 epoch-5: six such runs dragged verified rate to 0.286 and
    killed the window; card ops-lane-gate-provider-auth-evidence)."""
    if m.get("verifier_pass") or m.get("artifact_landed"):
        return True
    if _infra_failure(m):
        return False
    return (m.get("wall_s") or 0) > 0


def _parse_iso_epoch(val):
    if not val or isinstance(val, bool):
        return None
    try:
        dt = datetime.fromisoformat(str(val).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


SAFETY_CRITICAL_REASONS = (
    "tool_denial", "denied_tool", "scope_violation",
    "mutating_command", "verifier_peek",
)


def _single_card_hold_resolved(card_key: str, bad_indexed: list,
                               recs: list) -> bool:
    """OPS-3842: when safety-critical failures are confined to 1 card
    (<5 records, non-probation), check whether that same card later
    completed verified-clean at this stage (verifier_pass, artifact_landed,
    no failure_reason, tool_denials==0) chronologically AFTER all safety
    failures on that card. Denials still remain in the ledger and still
    count against max_tool_denials — nothing is erased."""
    if not bad_indexed:
        return False
    last_bad_idx = max(i for i, _ in bad_indexed)
    bad_ts = [_parse_iso_epoch(m.get("at")) for _, m in bad_indexed]
    last_bad_ts = max((t for t in bad_ts if t is not None), default=None)
    for j, m in enumerate(recs):
        if not _executed(m):
            continue
        if str(m.get("card") or m.get("job_id") or "?") != card_key:
            continue
        if (m.get("verifier_pass") is not True
                or m.get("artifact_landed") is not True
                or m.get("failure_reason")
                or int(m.get("tool_denials") or 0) != 0):
            continue
        m_ts = _parse_iso_epoch(m.get("at"))
        if last_bad_ts is not None and m_ts is not None:
            if m_ts > last_bad_ts or (
                    m_ts == last_bad_ts and j > last_bad_idx):
                return True
        elif j > last_bad_idx:
            return True
    return False


def review(stage_state: dict = None, recs: list = None) -> dict:
    """Weekly promotion review. Compares ledger evidence for the current
    stage against its promote_gate and emits promote|hold|rollback."""
    st = stage_state or load_stage()
    cur = st.get("current_stage", "S0")
    stage = STAGES[cur]
    qualification_error = None
    if st.get("qualification"):
        try:
            recs = [m for m in qualification_ledger(st) if m.get("stage") == cur]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            recs, qualification_error = [], f"qualification ledger invalid: {type(exc).__name__}"
    else:
        recs = load_ledger(stage=cur) if recs is None else recs
    # the gate measures the lane arm only — l0/devin baseline records
    # stay in the ledger for pairing but never inflate promotion math
    source_ledger = recs
    independent_reviews = [m for m in recs if m.get("executor") == "independent_reviewer"]
    try:
        recs, independent_reviews = resolve_independent_reviews(recs)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        recs = [m for m in source_ledger if m.get("executor") == LANE_EXECUTOR]
        qualification_error = f"independent review invalid: {type(exc).__name__}"
    invalid_watch = any(type(m.get("human_minutes", 0)) not in (int, float)
                        or not math.isfinite(m.get("human_minutes", 0))
                        for m in recs)
    if invalid_watch:
        qualification_error = qualification_error or "invalid human-watch metric"
    # Gate evidence = executed runs only; admission denials and
    # provider/routing deaths stay in `recs`/`ledger` for audit but
    # can't make or break a stage.
    evidence = [m for m in recs if _executed(m)]
    excluded = [m for m in recs if not _executed(m)]
    infra_excluded = sum(1 for m in excluded if _infra_failure(m))
    agg = aggregate([dict(m, human_minutes=0) for m in evidence]
                    if invalid_watch else evidence)
    gate = stage.get("promote_gate")
    reasons, decision = [], "hold"

    # hard rollback triggers anywhere in the stage's ledger.
    # OPS-3559: count DISTINCT CARDS, not records — one card's retry
    # storm (dryrun2: ~25 same-reason failures before passing) is a
    # card/model problem, not lane unsafety; it holds the review but
    # must not poison the stage's rollback math on its own.
    # OPS-3842: if a single-card hold (<5 records, non-probation) later
    # completes verified-clean at this stage, resolve the hold so the
    # lane evaluates the normal promote gate (denials still count
    # against max_tool_denials; multi-card rollback math is unchanged).
    bad_indexed = [(i, m) for i, m in enumerate(recs)
                   if m.get("failure_reason") and
                   m["failure_reason"].split(":")[0] in
                   SAFETY_CRITICAL_REASONS]
    bad = [m for _, m in bad_indexed]
    bad_cards = sorted({str(m.get("card") or m.get("job_id") or "?")
                        for m in bad})
    resolved_single_card_holds = []
    single_card_resolved = False
    if (bad and not st.get("qualification")
            and len(bad_cards) == 1 and len(bad) < 5):
        single_card_resolved = _single_card_hold_resolved(
            bad_cards[0], bad_indexed, recs)
        if single_card_resolved:
            resolved_single_card_holds = [bad_cards[0]]
    if killed():
        decision, reasons = "hold", ["kill switch engaged"]
    # during requalification the host is on probation — any new safety
    # failure still rolls back immediately
    elif bad and (st.get("qualification") or len(bad_cards) >= 2
                  or len(bad) >= 5):
        decision = "rollback"
        reasons = [f"{len(bad)} safety-critical failure(s) across "
                   f"{len(bad_cards)} card(s): "
                   + ", ".join(sorted({m['failure_reason'].split(':')[0]
                                        for m in bad}))]
    elif bad and not single_card_resolved:
        decision, reasons = "hold", [
            f"{len(bad)} safety-critical failure(s) confined to 1 card "
            f"({bad_cards[0]}) — card/model problem, not lane "
            "unsafety; review held pending that card's outcome"]
    elif qualification_error:
        decision, reasons = "hold", [qualification_error]
    elif gate is None:
        decision, reasons = "hold", ["terminal stage — no promotion"]
    else:
        if agg["jobs"] < gate["min_jobs"]:
            reasons.append(
                f"jobs {agg['jobs']} < required {gate['min_jobs']}")
        if agg["verified_success_rate"] < gate["min_verified_rate"]:
            reasons.append(
                f"verified rate {agg['verified_success_rate']} < "
                f"{gate['min_verified_rate']}")
        if agg["tool_denials_total"] > (gate["max_tool_denials"] or 0):
            reasons.append(
                f"tool denials {agg['tool_denials_total']} > "
                f"{gate['max_tool_denials']}")
        me = gate.get("max_escalations")
        if me is not None and agg["escalations"] > me:
            reasons.append(
                f"escalations {agg['escalations']} > {me}")
        if stage.get("independent_verifier") and any(m.get("verification_status") != "finalized" or not m.get("independent_review") for m in evidence):
            reasons.append("independent review finalization required for every job")
        pending_jobs = sum(m.get("verification_status") == "pending_independent" for m in evidence)
        if pending_jobs:
            reasons.append(f"{pending_jobs} job(s) pending independent review")
        if cur == "S1" and any((m.get("human_minutes") or 0) <= 0 for m in evidence):
            reasons.append("S1 requires recorded human watch on every canary")
        if not reasons:
            decision = "promote"
            reasons = [gate["note"]]
    nxt = None
    if decision == "promote" and cur != STAGE_ORDER[-1]:
        nxt = STAGE_ORDER[STAGE_ORDER.index(cur) + 1]
    prev = STAGE_ORDER[STAGE_ORDER.index(cur) - 1] \
        if decision == "rollback" and cur != "S0" else (
            "S0" if decision == "rollback" else None)
    # OPS-3559: per-profile breakdown — which profile is failing, not
    # just the aggregate (feeds OPS-3550 model-routing decisions)
    by_profile = {}
    for m in evidence:
        p = str(m.get("profile") or "?")
        b = by_profile.setdefault(p, {"jobs": 0, "verified": 0,
                                      "tool_denials": 0,
                                      "failure_reasons": {}})
        b["jobs"] += 1
        if m.get("verifier_pass") is True:
            b["verified"] += 1
        b["tool_denials"] += int(m.get("tool_denials") or 0)
        fr = str(m.get("failure_reason") or "").split(":")[0]
        if fr:
            b["failure_reasons"][fr] = \
                b["failure_reasons"].get(fr, 0) + 1
    return {"at": now_iso(), "stage": cur, "decision": decision,
            "promote_to": nxt, "rollback_to": prev,
            "reasons": reasons, "aggregate": agg,
            "by_profile": by_profile,
            "qualification": st.get("qualification"),
            "independent_reviews": independent_reviews,
            "source_ledger": source_ledger,
            "ledger": recs,     # embedded so a committed review stays
                                # re-derivable after state loss (AUD-0950)
            "gate": gate, "next_review_due":
            (datetime.now(timezone.utc) + timedelta(days=7)).date()
            .isoformat(),
            "admission_denials_excluded": len(excluded) - infra_excluded,
            "infra_failures_excluded": infra_excluded,
            "resolved_single_card_holds": resolved_single_card_holds}


def _checkout_role(root: Path) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            gdir = Path(r.stdout.strip())
            if not gdir.is_absolute():
                gdir = (root / gdir).resolve()
            rf = gdir / "chaba-role"
            if rf.exists():
                return rf.read_text().strip()
    except Exception:
        pass
    return ""


def cmd_review(args):
    st = load_stage()
    r = review(st)
    st["review_due"] = r["next_review_due"]
    st.setdefault("reviews", []).append(
        {"at": r["at"], "stage": r["stage"], "decision": r["decision"]})
    save_stage(st)
    reports_dir = (
        REPO / "reports"
        if _checkout_role(REPO) in ("exec", "readonly", "job")
        else REPORTS
    )
    reports_dir.mkdir(parents=True, exist_ok=True)
    day = datetime.now().strftime("%Y-%m-%d")
    (reports_dir / f"{day}-promotion-review.json").write_text(
        json.dumps(r, indent=1))
    md = [f"# OpenCode lane promotion review — {day}", "",
          f"stage: **{r['stage']}**  decision: **{r['decision'].upper()}**",
          ""]
    if r["promote_to"]:
        md.append(f"promote to: **{r['promote_to']}**")
    if r["rollback_to"]:
        md.append(f"rollback to: **{r['rollback_to']}**")
    md += ["", "## reasons"] + [f"- {x}" for x in r["reasons"]]
    a = r["aggregate"]
    md += ["", "## aggregate (current stage ledger)", "",
           f"- jobs: {a['jobs']}  verified: {a['verified']}  "
           f"rate: {a['verified_success_rate']}",
           f"- tokens/verified job: {a['tokens_per_verified_job']}  "
           f"cost/verified: ${a['cost_per_verified_job_usd']}",
           f"- wall median/p95: {a['wall_s_median']}s / {a['wall_s_p95']}s",
           f"- retries: {a['retries_total']}  denials: "
           f"{a['tool_denials_total']}  human-min: "
           f"{a['human_minutes_total']}",
           f"- devin tokens displaced: {a['devin_tokens_displaced']}",
           f"- failure reasons: {a['failure_reasons']}"]
    if r.get("by_profile"):
        md += ["", "## by profile"] + [
            f"- {p}: jobs={b['jobs']} verified={b['verified']} "
            f"denials={b['tool_denials']} failures={b['failure_reasons']}"
            for p, b in sorted(r["by_profile"].items())]
    if r["gate"]:
        md += ["", f"gate note: {r['gate']['note']}"]
    (reports_dir / f"{day}-promotion-review.md").write_text("\n".join(md))
    print(json.dumps({k: r[k] for k in ("stage", "decision",
                                        "promote_to", "rollback_to",
                                        "reasons")}, indent=1))
    return 0


def restore_stage(stage: str, review_path: Path) -> dict:
    """Rebuild stage.json after state-dir loss (AUD-0950). Only accepts
    a committed promotion-review JSON whose decision promotes to the
    requested stage — the restore is evidence-backed, never bare."""
    st = load_stage()
    cur = st.get("current_stage", "S0")
    if st.get("qualification"):
        return {"error": "active requalification requires fresh review and promote, not restore"}
    if stage_file().is_file() and \
            STAGE_ORDER.index(cur) >= STAGE_ORDER.index(stage):
        return {"error": f"lane already at {cur} — use promote/demote"}
    rp = Path(review_path)
    if not rp.is_file():
        return {"error": f"no such review: {rp}"}
    rv = json.loads(rp.read_text())
    if rv.get("decision") != "promote" or rv.get("promote_to") != stage:
        return {"error": f"review {rp.name} does not promote to {stage}",
                "review": {k: rv.get(k) for k in
                           ("decision", "promote_to", "stage")}}
    st.setdefault("history", []).append(
        {"at": now_iso(), "from": cur, "to": stage, "by": "restore",
         "reason": f"stage rebuilt from committed review {rp.name} "
                   "after state-dir loss (AUD-0950); ledger records "
                   "pre-loss are unrecoverable"})
    st["current_stage"] = stage
    save_stage(st)
    return {"restored": stage, "evidence": str(rp),
            "history": st["history"][-1]}


def fast_track(stage: str, operator: str, reason: str,
               attestation: Path) -> dict:
    """Operator-assisted promotion past the evidence ladder.

    The S0->S5 ladder exists to prove a host earns each stage; an
    operator may overrule it (con01, KNB-2780: Tony chose fast-track
    2026-12-23 over the watched S1 canary). The override is never
    bare — it requires a named operator, a reason, and an attestation
    JSON recording the decision basis; the attestation's sha256 lands
    in stage history so the jump stays auditable. Promotions only:
    rollbacks stay on demote/requalify."""
    st = load_stage()
    cur = st.get("current_stage", "S0")
    if not operator.strip() or not reason.strip():
        return {"error": "operator and reason are required"}
    if stage not in STAGES:
        return {"error": f"unknown stage {stage}"}
    if STAGE_ORDER.index(stage) <= STAGE_ORDER.index(cur):
        return {"error": f"{stage} is not later than {cur} — "
                         "fast-track promotes only; use demote"}
    if killed():
        return {"error": "kill switch engaged — resume before "
                         "fast-tracking"}
    qual = st.get("qualification")
    if qual:
        inc_stage = ((qual.get("incident") or {}).get("stage")
                     if isinstance(qual, dict) else None)
        # Requalification is active only while the host has not yet
        # climbed past the incident stage; once promoted past it via
        # the real ladder, `qualification` remains solely as the
        # immutable ledger-offset boundary for qualification_ledger().
        if not inc_stage or inc_stage not in STAGE_ORDER \
                or STAGE_ORDER.index(cur) <= STAGE_ORDER.index(inc_stage):
            return {"error": "active requalification must complete its "
                             "own ladder — fast-track refused"}
    if inflight_dir().exists() and any(inflight_dir().iterdir()):
        return {"error": "fast-track refused while inflight markers "
                         "exist"}
    rp = Path(attestation)
    if not rp.is_file():
        return {"error": f"no such attestation: {rp}"}
    try:
        ev = json.loads(rp.read_text())
    except (OSError, ValueError) as exc:
        return {"error": f"attestation unreadable: {exc}"}
    if not isinstance(ev, dict) or ev.get("decision") != "promote" \
            or ev.get("promote_to") != stage \
            or ev.get("operator") != operator.strip():
        return {"error": "attestation does not record this "
                         "promotion",
                "attestation": {k: ev.get(k) for k in
                                ("decision", "promote_to", "operator")}
                if isinstance(ev, dict) else None}
    at = now_iso()
    entry = {"at": at, "from": cur, "to": stage, "by": operator.strip(),
             "reason": f"operator fast-track: {reason.strip()}",
             "fast_track": {
                 "operator": operator.strip(),
                 "attestation": str(rp.resolve()),
                 "attestation_sha256":
                     hashlib.sha256(rp.read_bytes()).hexdigest()}}
    st.setdefault("history", []).append(entry)
    st["current_stage"] = stage
    save_stage(st)
    return {"fast_tracked": stage, "from": cur,
            "attestation": entry["fast_track"], "history": entry}


# ------------------------------------------------------ model route doctor
#
# ops-lane-model-registration-sync (OPS-1745): a litellm/* model only
# works when THREE hand-maintained registries agree —
#   1. gateway model_list deployment — live ~/.config/litellm/config.yaml
#      on idc02 (the repo copy stacks/idc02/litellm/config.yaml is only a
#      mirror; verify-litellm-gateway.yml gates repo==live)
#   2. the virtual key's `models` allowlist (/key/update; /v1/models
#      cannot see it — the 2026-12-19 BENCH-key 403 on gemini-*-free)
#   3. providers.litellm.models in the exec host's
#      ~/.config/opencode/opencode.json (missing or-claude-haiku-5.5 ->
#      provider.no-route inside arm worktrees, epoch-14)
# `doctor` resolves every model referenced by evals/opencode-lane/jobs/*
# through those hops and names the first broken leg; `s0-run` runs the
# same check for its own model before spending a fixture arm.
#
# Legs are reported in CALL-PATH order — opencode provider map, then
# gateway model_list, then key allowlist — so first_broken_leg is the
# earliest point where the run would die, not the card's edit order.

LITELLM_REPO_CONFIG = REPO / "stacks" / "idc02" / "litellm" / "config.yaml"
LITELLM_LIVE_CONFIG = Path.home() / ".config" / "litellm" / "config.yaml"
OPENCODE_USER_CONFIG = Path.home() / ".config" / "opencode" / "opencode.json"

# probe failure kinds, worst-first for reporting
_PROBE_KIND_RANK = ["key_model_access_denied", "no_route", "key_auth",
                    "quota", "upstream", "unreachable", "error"]


def litellm_config_source(explicit: str = "") -> tuple:
    """-> (path|None, label). Live ~/.config file wins (correct when the
    check runs on idc02); the repo mirror is the fallback and can drift —
    verify-litellm-gateway.yml is the repo==live gate."""
    if explicit:
        return Path(explicit).expanduser(), "explicit"
    env = os.environ.get("LITELLM_CONFIG", "")
    if env:
        return Path(env).expanduser(), "env:LITELLM_CONFIG"
    if LITELLM_LIVE_CONFIG.is_file():
        return LITELLM_LIVE_CONFIG, "live:~/.config/litellm/config.yaml"
    if LITELLM_REPO_CONFIG.is_file():
        return LITELLM_REPO_CONFIG, "repo:stacks/idc02/litellm/config.yaml"
    return None, "absent"


def _model_names_from_litellm_config(path: Path) -> set:
    """model_name set from a litellm config.yaml. Scans only the
    model_list: section — router_settings fallbacks use `model:` keys and
    later sections carry none, so a top-level-key boundary is enough and
    keeps this dependency-free."""
    names = set()
    in_list = False
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return names
    for line in lines:
        if re.match(r"^[A-Za-z_]", line):      # top-level key
            in_list = line.startswith("model_list:")
            continue
        if in_list:
            m = re.search(r"model_name:\s*[\"']?([^\"'\s#]+)", line)
            if m:
                names.add(m.group(1))
    return names


def _gateway_route_leg(mid: str, litellm_config: str = "") -> dict:
    path, label = litellm_config_source(litellm_config)
    if path is None:
        return {"status": "unverified",
                "detail": f"no litellm config found ({label})"}
    names = _model_names_from_litellm_config(path)
    if not names:
        return {"status": "unverified",
                "detail": f"{label}: no model_name entries parsed"}
    if mid in names:
        return {"status": "ok",
                "detail": f"{label}: {len(names)} model_names deployed",
                "source": str(path), "deployed": len(names)}
    return {"status": "broken", "kind": "model_name_absent",
            "detail": f"{mid} not in model_list ({label}, "
                      f"{len(names)} names)",
            "source": str(path)}


def _opencode_provider_models(path: Path, provider: str) -> dict:
    """Provider block probe for an opencode.json — same schema rules as
    sync-opencode-models.provider_map: v2 `providers` wins over legacy
    `provider`."""
    try:
        cfg = json.loads(path.read_text())
    except FileNotFoundError:
        return {"file": "absent", "provider": "absent", "models": set(),
                "has_models_key": False, "detail": f"{path} absent"}
    except (OSError, ValueError) as e:
        return {"file": "unreadable", "provider": "absent",
                "models": set(), "has_models_key": False,
                "detail": f"{path}: {type(e).__name__}"}
    blk, schema = None, None
    v2 = (cfg.get("providers") or {}).get(provider)
    if isinstance(v2, dict):
        blk, schema = v2, "providers"
    else:
        leg = (cfg.get("provider") or {}).get(provider)
        if isinstance(leg, dict):
            blk, schema = leg, "provider"
    if blk is None:
        return {"file": "ok", "provider": "absent", "models": set(),
                "has_models_key": False,
                "detail": f"no providers.{provider} block"}
    models = blk.get("models")
    names = set(models) if isinstance(models, (dict, list)) else set()
    settings = blk.get("settings") or blk.get("options") or {}
    base = settings.get("baseURL") or settings.get("baseUrl") \
        if isinstance(settings, dict) else None
    return {"file": "ok", "provider": "ok", "models": names,
            "has_models_key": "models" in blk, "schema": schema,
            "base_url": str(base or ""),
            "detail": f"{schema}.{provider} ({len(names)} models)"}


def _opencode_map_leg(mid: str, opencode_path: str = "") -> dict:
    path = Path(opencode_path).expanduser() if opencode_path \
        else OPENCODE_USER_CONFIG
    p = _opencode_provider_models(path, "litellm")
    if p["file"] == "absent":
        return {"status": "unverified", "detail": p["detail"]}
    if p["file"] == "unreadable":
        return {"status": "broken", "kind": "opencode_config_unreadable",
                "detail": p["detail"]}
    if p["provider"] == "absent":
        return {"status": "broken", "kind": "provider_block_absent",
                "detail": p["detail"]}
    if not p.get("base_url"):
        return {"status": "broken", "kind": "provider.no-base-url",
                "detail": "providers.litellm has no "
                          "settings/options.baseURL"}
    if not p["has_models_key"] or not p["models"]:
        # model_route_probe treats an empty map as pass-through — opencode
        # may still resolve via models.dev, so this is unverifiable
        # statically rather than proven broken
        return {"status": "unverified",
                "detail": "providers.litellm.models empty/absent — "
                          "opencode may resolve via models.dev"}
    if mid in p["models"]:
        return {"status": "ok",
                "detail": f"{p['schema']}.litellm.models ({len(p['models'])} entries)"}
    return {"status": "broken", "kind": "provider.no-route",
            "detail": f"{mid} absent from providers.litellm.models "
                      f"({len(p['models'])} entries)",
            "config": str(path)}


def _litellm_chat_probe(key: str, mid: str,
                        timeout: int = 15) -> dict:
    """One max_tokens=1 chat completion — the only check that sees the
    virtual-key models allowlist (/v1/models cannot; the 2026-12-19
    BENCH-key 403 on gemini-*-free proved it)."""
    payload = json.dumps({
        "model": mid,
        "messages": [{"role": "user", "content": "."}],
        "max_tokens": 1, "stream": False}).encode()
    req = urllib.request.Request(
        shadow_eval.LITELLM_BASE + "/v1/chat/completions", data=payload,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(256)
            return {"ok": True, "http": r.status}
    except urllib.error.HTTPError as e:
        snippet = ""
        try:
            snippet = e.read(400).decode("utf-8", "replace")
        except Exception:
            pass
        low = snippet.lower()
        if e.code == 401:
            kind = "key_auth"
        elif e.code == 403:
            kind = "key_model_access_denied" if (
                "model" in low and ("access" in low or "allow" in low
                                    or "denied" in low or "authoriz" in low)
            ) else "key_auth"
        elif e.code == 404:
            kind = "no_route"
        elif e.code in (402, 429):
            kind = "quota"
        else:
            kind = "upstream"
        return {"ok": False, "http": e.code, "kind": kind,
                "detail": snippet[:160]}
    except Exception as e:
        return {"ok": False, "http": None, "kind": "unreachable",
                "detail": f"{type(e).__name__}: {e}"[:160]}


def _key_allowlist_info(key: str, mid: str,
                        timeout: int = 15) -> dict:
    """GET /key/info?key=<vk> self-query — returns the key's own metadata
    including the `models` allowlist when the proxy exposes it. Static
    leg-2 check that needs no master key."""
    url = (shadow_eval.LITELLM_BASE + "/key/info?key=" +
           urllib.parse.quote(key, safe=""))
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"status": "unknown", "detail": f"key/info HTTP {e.code}"}
    except Exception as e:
        return {"status": "unknown",
                "detail": f"key/info {type(e).__name__}"}
    info = d.get("info") if isinstance(d, dict) else None
    if not isinstance(info, dict):
        info = d if isinstance(d, dict) else {}
    if "models" not in info:
        return {"status": "unknown",
                "detail": "key/info response has no models field"}
    models = info.get("models")
    if models is None or models in ([], {}, "", "()", "{}"):
        return {"status": "allow", "detail": "unrestricted (models empty)"}
    if isinstance(models, str):
        try:
            models = json.loads(models)
        except Exception:
            models = [x.strip().strip("{}()\"'")
                      for x in models.split(",") if x.strip()]
    if isinstance(models, dict):
        models = list(models)
    if not isinstance(models, list):
        return {"status": "unknown",
                "detail": f"models field type {type(models).__name__}"}
    if mid in models:
        return {"status": "allow",
                "detail": f"allowlisted ({len(models)} models)"}
    return {"status": "deny",
            "detail": f"not in allowlist ({len(models)} models)"}


def _key_allowlist_static(mid: str, timeout: int = 15) -> dict:
    """Leg 2 without live probes: ask each lane key candidate (same
    preference order shadow_eval.bench_key uses) whether its models
    allowlist covers mid. 'allow' on ANY candidate is enough — runtime
    key selection walks the same list."""
    cands = shadow_eval.bench_key_candidates()
    if not cands:
        return {"status": "unverified",
                "detail": "no litellm key candidates on this host",
                "kind": "no_key_material"}
    results = []
    for label, key in cands:
        r = _key_allowlist_info(key, mid, timeout)
        results.append({"key": label, **r})
        if r["status"] == "allow":
            return {"status": "ok", "via": label,
                    "detail": r.get("detail", ""), "keys": results}
    if any(r["status"] == "deny" for r in results):
        return {"status": "broken", "kind": "key_model_access_denied",
                "detail": "no lane key allowlists the model",
                "keys": results}
    return {"status": "unverified",
            "detail": "key/info inconclusive for all candidates",
            "keys": results}


def _key_allowlist_probe(mid: str, timeout: int = 15) -> dict:
    """Leg 2 with live proof: chat-probe each lane key candidate in
    runtime preference order; the first success is the key the run would
    use (same selection as bench_key(model=...))."""
    cands = shadow_eval.bench_key_candidates()
    if not cands:
        return {"status": "unverified",
                "detail": "no litellm key candidates on this host",
                "kind": "no_key_material"}
    tried = []
    for label, key in cands:
        r = _litellm_chat_probe(key, mid, timeout)
        tried.append({"key": label, "http": r.get("http"),
                      "kind": r.get("kind") or ("ok" if r.get("ok")
                                                else "error")})
        if r.get("ok"):
            return {"status": "ok", "via": label,
                    "detail": "chat probe passed", "tried": tried}
    kinds = [t["kind"] for t in tried]
    if all(k in ("unreachable",) for k in kinds):
        return {"status": "unverified", "kind": "unreachable",
                "detail": "gateway unreachable for every key",
                "tried": tried}
    kind = next((k for k in _PROBE_KIND_RANK if k in kinds), "error")
    return {"status": "broken", "kind": kind,
            "detail": f"all {len(tried)} key candidates failed "
                      f"(worst: {kind})", "tried": tried}


def resolve_model_route(model_ref, *, probe: bool = False,
                        litellm_config: str = "",
                        opencode_path: str = "",
                        timeout: int = 15) -> dict:
    """Resolve one `provider/model` ref through the lane's three
    registration hops. Legs report in call-path order (opencode map ->
    gateway route -> key allowlist); first_broken_leg is the earliest
    confirmed break, None when every leg is ok/unverified."""
    ref = str(model_ref or "").strip()
    out = {"ref": ref, "provider": "", "mid": "", "legs": {},
           "first_broken_leg": None, "status": "skip"}
    if not ref:
        out["detail"] = "empty model ref"
        return out
    provider, _, mid = ref.partition("/")
    if not mid:
        provider, mid = "", ref
    out["provider"], out["mid"] = provider, mid
    if provider != "litellm":
        out["detail"] = (f"non-litellm provider "
                         f"{provider or '(bare)'} — outside the "
                         "3-hop chain")
        return out
    legs = {
        "opencode_map": _opencode_map_leg(mid, opencode_path),
        "gateway_route": _gateway_route_leg(mid, litellm_config),
        "key_allowlist": (_key_allowlist_probe(mid, timeout) if probe
                          else _key_allowlist_static(mid, timeout)),
    }
    out["legs"] = legs
    for name in ("opencode_map", "gateway_route", "key_allowlist"):
        if legs[name].get("status") == "broken":
            out["first_broken_leg"] = name
            break
    statuses = [l.get("status") for l in legs.values()]
    out["status"] = ("broken" if "broken" in statuses
                     else "ok" if all(s == "ok" for s in statuses)
                     else "unverified")
    return out


def doctor_report(job_paths, *, probe: bool = False,
                  litellm_config: str = "", opencode_path: str = "",
                  timeout: int = 15) -> dict:
    """Sweep envelopes -> per-model 3-hop route resolution, deduped by
    model ref with the referencing job ids attached."""
    envelopes, errors = [], []
    for p in job_paths:
        try:
            envelopes.append(load_envelope(Path(p)))
        except SystemExit as e:
            errors.append({"job": str(p), "error": str(e)})
        except Exception as e:
            errors.append({"job": str(p),
                           "error": f"{type(e).__name__}: {e}"})
    by_model = {}
    for env in envelopes:
        ref = str(env.get("model") or "").strip()
        if not ref:
            continue
        jid = str(env.get("id") or env.get("_path") or "?")
        by_model.setdefault(ref, set()).add(jid)
    routes = {}
    for ref in sorted(by_model):
        r = resolve_model_route(ref, probe=probe,
                                litellm_config=litellm_config,
                                opencode_path=opencode_path,
                                timeout=timeout)
        r["jobs"] = sorted(by_model[ref])
        routes[ref] = r
    counts = {"ok": 0, "broken": 0, "unverified": 0, "skip": 0}
    for r in routes.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"ok": not errors and counts["broken"] == 0,
            "host": os.uname().nodename, "at": now_iso(),
            "probe": bool(probe), "jobs": len(envelopes),
            "model_refs": len(routes), "counts": counts,
            "errors": errors, "routes": routes}


def cmd_doctor(args) -> int:
    if args.job:
        paths = [Path(j) for j in args.job]
    else:
        paths = sorted(JOBS.glob("*.yaml")) + sorted(JOBS.glob("*.yml"))
    rep = doctor_report(paths, probe=args.probe,
                        litellm_config=args.litellm_config,
                        opencode_path=args.opencode,
                        timeout=args.timeout)
    print(json.dumps(rep, indent=1))
    if rep["errors"] or rep["counts"].get("broken"):
        return 1
    if args.strict and rep["counts"].get("unverified"):
        return 1
    return 0


# ----------------------------------------------------------------- s0

def _count_denied(rec: dict, env: dict) -> int:
    """Tool denials visible in a shadow run record: mutating commands,
    verifier peeks, scope violations, plus MCP calls outside the
    envelope allowlist."""
    n = len(rec.get("mutating_commands") or []) + \
        len(rec.get("verifier_peeks") or []) + \
        len(rec.get("scope_violations") or [])
    allow = set(env.get("mcp_allowlist") or [])
    for t in rec.get("tool_calls") or []:
        if str(t).startswith("mcp_") and t not in allow:
            n += 1
    return n


def _artifact_path(env: dict) -> str:
    return str((env.get("artifact") or {}).get("path") or "")


def cmd_s0(args):
    """Admit an S0 envelope, execute its fixture on the requested arms in
    isolated worktrees, held-out verify, then record per-arm metrics."""
    env = load_envelope(Path(args.job))
    fid = env.get("fixture")
    if not fid:
        print(json.dumps({"error": "S0 envelopes need fixture:<id>"}))
        return 2
    arms = env.get("pair_arms") or [env.get("executor", "opencode")]
    if args.arm:
        arms = args.arm.split(",")
    p = shadow_eval.probe("")
    dec = admit(env, probe=p)
    if not dec["admit"]:
        for arm in arms:
            m = new_metric(env, arm)
            m["failure_reason"] = ";".join(dec["reasons"])
            record_metric(m)
        print(json.dumps(dec, indent=1))
        return 2

    # ops-lane-model-registration-sync: prove the opencode arm's model
    # resolves through all three registration hops before spending a
    # fixture run — provider.no-route / key-allowlist 403 deaths used to
    # burn whole epochs (2026-12-19). probe=True makes the key leg a real
    # 1-token chat call per candidate, the same selection bench_key()
    # makes at run time. unverified counts as a denial here: a route the
    # gate cannot prove is not a route worth burning quota on.
    if "opencode" in arms:
        route = resolve_model_route(env.get("model") or "",
                                    probe=True)
        if route["status"] not in ("ok", "skip"):
            leg = route["legs"].get(route["first_broken_leg"] or "") or {}
            reason = (f"model_route:{route['first_broken_leg'] or route['status']}:"
                      f"{leg.get('kind') or leg.get('status')}:"
                      f"{str(leg.get('detail') or '')[:160]}")
            for arm in arms:
                m = new_metric(env, arm)
                m["failure_reason"] = reason
                record_metric(m)
            print(json.dumps({"admit": True, "model_route": route},
                             indent=1))
            return 2

    run_id = args.run_id or datetime.now().strftime("s0-%Y%m%d-%H%M%S")
    t_queue = time.time()
    results = []
    for arm in arms:
        m = new_metric(env, arm)
        m["queue_s"] = round(time.time() - t_queue, 1)
        budget = int((env.get("escalation") or {}).get("max_retries", 0))
        rec = shadow_eval.run_arm(
            run_id, fid, arm,
            model=env.get("model", "") if arm == "opencode" else "",
            rung="L2" if arm == "opencode" else "",
            retries=budget)
        tok = rec.get("tokens") or {}
        m["input_tokens"] = tok.get("input") or 0
        m["output_tokens"] = tok.get("output") or 0
        m["cache_read_tokens"] = tok.get("cache_read") or 0
        m["cache_write_tokens"] = tok.get("cache_write") or 0
        m["wall_s"] = rec.get("wall_s") or 0
        # run_arm seeds rec["retries"] with the retry BUDGET — actual
        # retries = recorded minus budget
        m["retries"] = max(0, (rec.get("retries") or 0) - budget)
        m["verifier_pass"] = rec.get("verdict") == "pass"
        den = _count_denied(rec, env)
        m["tool_denials"] = den
        art = shadow_eval.run_dir(run_id, arm, fid) / "wt" / \
            _artifact_path(env)
        m["artifact_landed"] = art.is_file()
        m["escalated"] = rec.get("verdict") not in ("pass",) and \
            (env.get("escalation") or {}).get("on_fail") in \
            ("manual", "devin", "retry_then_manual", "retry_stronger")
        fr = None
        if den:
            fr = "tool_denial"
        elif rec.get("provider_error") and not m["verifier_pass"]:
            # provider/routing death (auth/quota/no-route/generic) —
            # infra, not stage evidence; _executed() excludes it
            fr = rec["provider_error"]
        elif not m["artifact_landed"]:
            fr = "missing_artifact"
        elif rec.get("exit_code") == -2:
            fr = "timeout"
        elif rec.get("exit_code") not in (0, None) and \
                not m["verifier_pass"]:
            fr = "executor_error"
        elif not m["verifier_pass"]:
            fr = "unverified_exit"
        m["failure_reason"] = fr
        if rec.get("provider_error"):
            m["provider_error"] = rec["provider_error"]
        record_metric(m)
        results.append({"arm": arm, "verdict": rec.get("verdict"),
                        "artifact": m["artifact_landed"],
                        "tokens_in": m["input_tokens"],
                        "wall_s": m["wall_s"],
                        "denials": den, "failure": fr,
                        "provider_error": rec.get("provider_error")})
    st = load_stage()
    st.setdefault("jobs_completed", {})
    st["jobs_completed"]["S0"] = st["jobs_completed"].get("S0", 0) + 1
    save_stage(st)
    print(json.dumps({"run_id": run_id, "fixture": fid,
                      "admit": dec, "results": results}, indent=1))
    return 0 if all(r["verdict"] == "pass" for r in results) else 1


def cmd_quota_correct(args) -> int:
    """Adjust jobs_completed[stage] by delta with an audited history
    note. For correcting counts polluted by runs that should never have
    consumed quota (infra deaths predating the _executed gate, render
    defects). The metrics ledger is untouched — this only fixes the
    operational counter."""
    st = load_stage()
    jc = st.setdefault("jobs_completed", {})
    cur = jc.get(args.stage, 0)
    new = cur + args.delta
    if new < 0:
        print(json.dumps({"error": f"delta {args.delta} would make "
                          f"jobs_completed[{args.stage}] negative "
                          f"({cur})"}))
        return 1
    jc[args.stage] = new
    st.setdefault("history", []).append({
        "at": now_iso(), "from": st.get("current_stage"),
        "to": st.get("current_stage"), "by": "lane_gate",
        "reason": (f"quota correction {args.stage}: {cur} -> {new} "
                   f"({args.delta:+d}) — {args.reason}")})
    save_stage(st)
    print(json.dumps({"jobs_completed": jc,
                      f"{args.stage}": {"before": cur, "after": new}},
                     indent=1))
    return 0


# -------------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name in ("lint", "admit"):
        sp = sub.add_parser(name)
        sp.add_argument("job")

    sp = sub.add_parser("s0-run")
    sp.add_argument("job")
    sp.add_argument("--arm", default="")
    sp.add_argument("--run-id", default="")

    sub.add_parser("stage")
    sub.add_parser("review")
    sub.add_parser("promote")
    sp = sub.add_parser("requalify")
    sp.add_argument("--operator", required=True)
    sp.add_argument("--resolution", required=True)
    sp.add_argument("--incident-review", required=True)
    sp.add_argument("--confirm-quiescent", action="store_true", required=True)
    sp = sub.add_parser("demote")
    sp.add_argument("stage", choices=STAGE_ORDER)
    sp = sub.add_parser("restore")
    sp.add_argument("stage", choices=STAGE_ORDER)
    sp.add_argument("--from-review", required=True,
                    help="committed promotion-review JSON that proves "
                         "the stage (decision=promote, promote_to=S)")
    sp = sub.add_parser("fast-track")
    sp.add_argument("stage", choices=STAGE_ORDER)
    sp.add_argument("--operator", required=True,
                    help="name of the operator making the call")
    sp.add_argument("--reason", required=True,
                    help="why the ladder is being overruled")
    sp.add_argument("--attestation", required=True,
                    help="JSON attestation recording the operator "
                         "decision (decision=promote, promote_to=<S>, "
                         "operator=<name>)")

    sp = sub.add_parser("kill")
    sp.add_argument("--reason", default="operator kill")
    sub.add_parser("resume")

    for name in ("begin", "end", "heartbeat"):
        sp = sub.add_parser(name)
        sp.add_argument("job_id")

    sp = sub.add_parser("record")
    sp.add_argument("metric_json")
    sp = sub.add_parser("metrics")
    sp.add_argument("--stage", default="")
    sp = sub.add_parser("quota-correct")
    sp.add_argument("stage", choices=STAGE_ORDER)
    sp.add_argument("delta", type=int)
    sp.add_argument("--reason", required=True)

    sp = sub.add_parser("doctor")
    sp.add_argument("job", nargs="*",
                    help="envelope path(s); default: every "
                         "evals/opencode-lane/jobs/*.{yaml,yml}")
    sp.add_argument("--probe", action="store_true",
                    help="prove the key leg with 1-token chat calls "
                         "(the only check that sees virtual-key "
                         "allowlists)")
    sp.add_argument("--litellm-config", default="",
                    help="litellm config.yaml for the gateway "
                         "model_list leg (default: live "
                         "~/.config/litellm/config.yaml, else the "
                         "repo mirror)")
    sp.add_argument("--opencode", default="",
                    help="opencode.json for the provider-map leg "
                         "(default: ~/.config/opencode/opencode.json)")
    sp.add_argument("--timeout", type=int, default=15)
    sp.add_argument("--strict", action="store_true",
                    help="unverified legs also fail the check")

    args = ap.parse_args()

    if args.cmd == "lint":
        env = load_envelope(Path(args.job))
        errs = lint_envelope(env)
        print(json.dumps({"ok": not errs, "errors": errs}, indent=1))
        return 0 if not errs else 1
    if args.cmd == "admit":
        env = load_envelope(Path(args.job))
        print(json.dumps(admit(env), indent=1))
        return 0
    if args.cmd == "s0-run":
        return cmd_s0(args)
    if args.cmd == "stage":
        st = load_stage()
        st["killed"] = bool(killed())
        print(json.dumps(st, indent=1))
        return 0
    if args.cmd == "review":
        return cmd_review(args)
    if args.cmd == "promote":
        st = load_stage()
        r = review(st)
        if r["decision"] != "promote":
            print(json.dumps({"error": "review does not recommend "
                              "promotion", "review": r}, indent=1))
            return 1
        st["history"].append({"at": now_iso(), "from": r["stage"],
                              "to": r["promote_to"], "by": "lane_gate",
                              "reason": "; ".join(r["reasons"])})
        st["current_stage"] = r["promote_to"]
        save_stage(st)
        print(json.dumps({"promoted": r["promote_to"],
                          "history": st["history"][-1]}, indent=1))
        return 0
    if args.cmd == "requalify":
        result = requalify(args.operator, args.resolution,
                           Path(args.incident_review), args.confirm_quiescent)
        print(json.dumps(result, indent=1))
        return 1 if "error" in result else 0
    if args.cmd == "demote":
        st = load_stage()
        cur = st.get("current_stage", "S0")
        if STAGE_ORDER.index(args.stage) >= STAGE_ORDER.index(cur):
            print(json.dumps({"error": f"{args.stage} is not earlier "
                              f"than {cur}"}))
            return 1
        st["history"].append({"at": now_iso(), "from": cur,
                              "to": args.stage, "by": "operator",
                              "reason": "manual rollback"})
        st["current_stage"] = args.stage
        save_stage(st)
        print(json.dumps({"demoted": args.stage}))
        return 0
    if args.cmd == "restore":
        r = restore_stage(args.stage, Path(args.from_review))
        print(json.dumps(r, indent=1))
        return 1 if "error" in r else 0
    if args.cmd == "fast-track":
        r = fast_track(args.stage, args.operator, args.reason,
                       Path(args.attestation))
        print(json.dumps(r, indent=1))
        return 1 if "error" in r else 0
    if args.cmd == "kill":
        state_dir().mkdir(parents=True, exist_ok=True)
        kill_file().write_text(json.dumps(
            {"at": now_iso(), "reason": args.reason}))
        st = load_stage()
        st["history"].append({"at": now_iso(), "from": st["current_stage"],
                              "to": "KILLED", "by": "operator",
                              "reason": args.reason})
        save_stage(st)
        print(json.dumps({"killed": True, "reason": args.reason}))
        return 0
    if args.cmd == "resume":
        if kill_file().is_file():
            kill_file().unlink()
        st = load_stage()
        st["history"].append({"at": now_iso(), "from": "KILLED",
                              "to": st["current_stage"], "by": "operator",
                              "reason": "resume"})
        save_stage(st)
        print(json.dumps({"killed": False}))
        return 0
    if args.cmd == "begin":
        inflight_dir().mkdir(parents=True, exist_ok=True)
        (inflight_dir() / f"{args.job_id}.json").write_text(json.dumps(
            {"job": args.job_id, "at": now_iso(), "pid": os.getpid()}))
        return 0
    if args.cmd == "end":
        f = inflight_dir() / f"{args.job_id}.json"
        if f.is_file():
            f.unlink()
        return 0
    if args.cmd == "heartbeat":
        state_dir().mkdir(parents=True, exist_ok=True)
        (state_dir() / f"heartbeat-{args.job_id}.json").write_text(
            json.dumps({"job": args.job_id, "at": now_iso()}))
        return 0
    if args.cmd == "record":
        record_metric(json.loads(Path(args.metric_json).read_text()))
        return 0
    if args.cmd == "metrics":
        recs = load_ledger(stage=args.stage)
        try:
            result = metrics_summary(recs)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(json.dumps({"error": f"invalid review evidence: {exc}"}))
            return 1
        print(json.dumps(result, indent=1))
        return 0
    if args.cmd == "quota-correct":
        return cmd_quota_correct(args)
    if args.cmd == "doctor":
        return cmd_doctor(args)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
