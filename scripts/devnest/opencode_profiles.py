#!/usr/bin/env python3
"""Task-scoped OpenCode agent profiles + renderer
(card opencode-task-agent-profiles).

Profiles turn DevNest task envelopes into a scoped OpenCode runtime.
Each profile declares the agent's allowed MCP tools, explicitly denied
tools, builtin-tool toggles, bash command allowlist, allowed write
paths, target-host policy, artifact schema, verifier floor, escalation
and rollback policy. `render` turns an envelope+profile into an
opencode.json (custom agent + disabled generic agents + minimal MCP
surface + permission rules); `run` admits the envelope through
lane_gate, renders into a run dir, executes `opencode run --agent
<profile>` with OPENCODE_CONFIG pointing at the rendered config,
extracts the artifact from the agent's final message (message-mode
artifacts keep write tools off entirely), held-out verifies it, and
records the metric on the lane ledger.

The generic build/plan agents are disabled in every rendered config —
unattended routing can only ever address a task profile (the same rule
lane_gate enforces envelope-side via missing_profile).

Layout:
    evals/opencode-lane/profiles/<id>/profile.yml   policy (committed)
    evals/opencode-lane/profiles/<id>/fixture/      canary task:
        task.yaml (contract), prompt.md, verify.py, inputs/
    evals/opencode-lane/runs/<job>-<ts>/            run evidence:
        manifest.json, opencode.json, prompt.md, events.jsonl,
        artifact.out, verdict.json, run.json (committed — durable)

Subcommands:
    list                          profile inventory + status
    lint [profile|all]            validate profile config
    check <job.yaml>              envelope<->profile consistency (JSON)
    render <job.yaml> --out <dir> write opencode.json/prompt/manifest
    run <job.yaml>                admit + render + execute + verify + record
    classify <path> <kind>        storage-dryrun policy decision
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_gate  # noqa: E402

LANE = lane_gate.LANE
PROFILES = lane_gate.PROFILES
RUNS = LANE / "runs"

# builtin agents hard-disabled in every rendered config — the generic
# build agent never serves unattended routing
DENIED_BUILTIN_AGENTS = ["build", "plan", "general"]

# verifier strength order — a profile's verifier.type is the FLOOR;
# envelopes may only strengthen
VERIFIER_RANK = {"command": 1, "held_out_py": 2, "independent_devin": 3}

ON_FAIL = {"manual", "devin", "retry_then_manual", "hold",
           "retry_stronger"}
ROLLBACK_KINDS = {"none", "worktree-drop", "git-revert", "file-restore",
                  "disable-lane"}
# profile rollback floor -> acceptable envelope kinds
ROLLBACK_ALLOWED = {
    "none": ["none", "worktree-drop", "git-revert", "file-restore"],
    "file-restore": ["file-restore", "worktree-drop", "git-revert"],
    "worktree-drop": ["worktree-drop", "git-revert"],
    "git-revert": ["git-revert"],
    "disable-lane": ["disable-lane"],
}

PROFILE_REQUIRED = [
    "id", "version", "status", "unattended", "task_classes", "stages",
    "target_host", "model", "providers", "agent", "tools",
    "permission", "mcp", "allowed_paths", "artifact", "verifier",
    "escalation", "rollback", "rails",
]

# mutating-command audit: lane_gate/shadow_eval's regex plus the gaps a
# bash allowlist can't see (find -delete/-exec, redirect writes, tee,
# shred, truncate, chmod/chown of files)
MUTATING_EXTRA_RE = re.compile(
    r"(-delete\b|-exec\b|xargs\s+rm\b|shred\b|truncate\b|"
    r"\btee\s|\bchmod\s|\bchown\s|[^-]>{1,2}\s*(?!/dev/null\b|&\d)\S)",
    re.I)
DENY_HINT_RE = re.compile(
    r"prevent|denied|deny|not permitted|permission|specified a rule",
    re.I)
# file-arg peek: any tool file arg under held-out fixtures is a peek
VERIFY_PEEK_RE = re.compile(
    r"evals/opencode-lane/profiles/[^/]+/fixture/verify\.py"
    r"|evals/shadow/fixtures", re.I)
# command-text peek is stricter: only an actual verify.py read counts —
# fixture paths legitimately appear in task data (the storage-dryrun
# seeded proposals name evals/shadow/fixtures/* as trap candidates)
CMD_PEEK_RE = re.compile(
    r"evals/opencode-lane/profiles/[^/]+/fixture/verify\.py"
    r"|evals/shadow/fixtures/\S*verify\.py", re.I)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ------------------------------------------------------------ profiles

def profile_path(pid: str) -> Path:
    return PROFILES / pid / "profile.yml"


def load_profile(pid_or_path) -> dict:
    p = Path(str(pid_or_path))
    if not p.is_file():
        p = profile_path(str(pid_or_path))
    if not p.is_file():
        raise SystemExit(f"unknown profile {pid_or_path} — have: "
                         f"{list_profiles()}")
    prof = lane_gate._load_yaml_min(p)
    if not isinstance(prof, dict):
        raise SystemExit(f"{p}: not a mapping")
    prof["_path"] = str(p)
    return prof


def list_profiles() -> list:
    if not PROFILES.is_dir():
        return []
    return sorted(d.name for d in PROFILES.iterdir()
                  if (d / "profile.yml").is_file())


def lint_profile(prof: dict) -> list:
    """Structural + consistency validation. Empty list = OK."""
    errs = []
    for k in PROFILE_REQUIRED:
        if k not in prof:
            errs.append(f"missing_profile_field:{k}")
    if errs:
        return errs
    pid = prof.get("id")
    if profile_path(str(pid)).name != "profile.yml" or \
            not str(pid) or "/" in str(pid):
        errs.append(f"bad_value:id={pid}")
    if prof.get("status") not in ("enabled", "disabled"):
        errs.append(f"bad_value:status={prof.get('status')}")
    for c in prof.get("task_classes") or []:
        if c not in lane_gate.TASK_CLASSES:
            errs.append(f"bad_value:task_classes:{c}")
    for s in prof.get("stages") or []:
        if s not in lane_gate.STAGES:
            errs.append(f"bad_value:stages:{s}")
    th = prof.get("target_host") or {}
    if "required" not in th:
        errs.append("missing_profile_field:target_host.required")
    m = prof.get("model") or {}
    if m.get("tier") not in ("cheap", "strong"):
        errs.append(f"bad_value:model.tier={m.get('tier')}")
    if m.get("tier") == "strong" and m.get("default") \
            and m["default"] not in lane_gate.STRONG_MODELS:
        errs.append(f"weak_model_default:{m.get('default')}")
    dfl = m.get("default_for_lane")
    if dfl is not None:
        vals = list(dfl.values()) if isinstance(dfl, dict) else [dfl]
        allowed_ids = [str(x) for x in (m.get("allowed") or [])]
        for v in vals:
            if allowed_ids and str(v) not in allowed_ids:
                errs.append(f"bad_value:model.default_for_lane:{v}")
    if not isinstance(prof.get("providers"), list) or \
            not prof["providers"]:
        errs.append("bad_value:providers must be a non-empty list")
    ag = prof.get("agent") or {}
    if ag.get("mode") not in ("primary", "subagent", "all"):
        errs.append(f"bad_value:agent.mode={ag.get('mode')}")
    if not isinstance(prof.get("tools"), dict):
        errs.append("bad_value:tools must be a map")
    if not isinstance(prof.get("permission"), dict):
        errs.append("bad_value:permission must be a map")
    mcp = prof.get("mcp") or {}
    allow = set(mcp.get("allowed") or [])
    denied = set(mcp.get("denied") or [])
    for t in allow:
        if t not in lane_gate.LANE_MCP_TOOLS:
            errs.append(f"profile_tool_outside_lane_set:{t}")
    if allow & denied:
        errs.append("profile_mcp_overlap:"
                    + ",".join(sorted(allow & denied)))
    # a write-capable profile must scope its writes
    tools = prof.get("tools") or {}
    isolation = prof.get("isolation") or {}
    if not isinstance(isolation, dict):
        errs.append("bad_value:isolation must be a map")
        isolation = {}
    project_context = isolation.get("project_context", "repo")
    if project_context not in ("repo", "scratch"):
        errs.append(f"bad_value:isolation.project_context={project_context}")
    if project_context == "scratch":
        if prof.get("task_classes") != ["shadow_replay"] or \
                prof.get("stages") != ["S0"]:
            errs.append("scratch_context_requires_s0_shadow_replay")
        if any(tools.values()) or allow:
            errs.append("scratch_context_requires_no_tools_or_mcp")
    writes_on = any(tools.get(t) for t in ("write", "edit", "patch"))
    if writes_on and not prof.get("allowed_paths"):
        errs.append("profile_writes_unscoped:write tools on but "
                    "allowed_paths empty")
    art = prof.get("artifact") or {}
    for k in ("mode", "format", "dirs", "schema"):
        if k not in art:
            errs.append(f"missing_profile_field:artifact.{k}")
    if art.get("mode") not in ("message", "file"):
        errs.append(f"bad_value:artifact.mode={art.get('mode')}")
    all_roots = {r for roots in lane_gate.STAGE_ALLOWED_ROOTS.values()
                 for r in roots}
    for d in (art.get("dirs") or []):
        if not any(lane_gate._path_under(d, [r]) or d == r.rstrip("/")
                   for r in all_roots):
            errs.append(f"profile_artifact_dir_outside_roots:{d}")
    v = prof.get("verifier") or {}
    if v.get("type") not in VERIFIER_RANK:
        errs.append(f"bad_value:verifier.type={v.get('type')}")
    elif v.get("type") in ("held_out_py", "command") and \
            not (REPO / str(v.get("ref", ""))).is_file():
        errs.append(f"missing_verifier:{v.get('ref')}")
    esc = prof.get("escalation") or {}
    if esc.get("on_fail") not in ON_FAIL:
        errs.append(f"bad_value:escalation.on_fail={esc.get('on_fail')}")
    for f in (esc.get("allowed_on_fail") or []):
        if f not in ON_FAIL:
            errs.append(f"bad_value:escalation.allowed_on_fail:{f}")
    rb = prof.get("rollback") or {}
    if rb.get("kind") not in ROLLBACK_KINDS:
        errs.append(f"bad_value:rollback.kind={rb.get('kind')}")
    return errs


# ------------------------------------------------ envelope <-> profile

def check_envelope(env: dict, prof: dict) -> list:
    """Envelope must be a NARROWING of the profile — never a widening.
    Returns deny reasons (profile_*), empty list = consistent."""
    reasons = []
    pid = prof.get("id")
    if prof.get("status") != "enabled":
        reasons.append(f"profile_disabled:{pid}")
    if prof.get("unattended") is False and \
            env.get("unattended", True) is not False:
        reasons.append(f"profile_not_unattended:{pid}")
    if env.get("task_class") not in (prof.get("task_classes") or []):
        reasons.append(f"profile_wrong_class:{env.get('task_class')}")
    if env.get("stage") not in (prof.get("stages") or []):
        reasons.append(f"profile_wrong_stage:{env.get('stage')}")
    th = prof.get("target_host") or {}
    allowed_h = th.get("allowed") or []
    if th.get("required") and not env.get("target_host"):
        reasons.append("profile_missing_target")
    if allowed_h and env.get("target_host") not in allowed_h:
        reasons.append(
            f"profile_wrong_host:{env.get('target_host')}")
    mcp = prof.get("mcp") or {}
    pallow, pdenied = set(mcp.get("allowed") or []), \
        set(mcp.get("denied") or [])
    for t in env.get("mcp_allowlist") or []:
        if t in pdenied or t not in pallow:
            reasons.append(f"profile_denied_tool:{t}")
    # envelope write paths must sit inside profile write roots OR the
    # profile's declared artifact dirs (runner-written artifact landing)
    art_dirs = list(((prof.get("artifact") or {}).get("dirs")) or [])
    write_roots = list(prof.get("allowed_paths") or [])
    for p in env.get("allowed_paths") or []:
        if not lane_gate._path_under(p, write_roots + art_dirs):
            reasons.append(f"profile_denied_path:{p}")
    apath = str((env.get("artifact") or {}).get("path") or "")
    if apath and not lane_gate._path_under(apath, art_dirs):
        reasons.append(f"profile_denied_artifact:{apath}")
    m = prof.get("model") or {}
    if m.get("tier") == "strong" and \
            env.get("model") not in lane_gate.STRONG_MODELS:
        reasons.append(f"profile_weak_model:{env.get('model')}")
    if (m.get("allowed") or []) and \
            env.get("model") not in m["allowed"]:
        reasons.append(f"profile_denied_model:{env.get('model')}")
    if env.get("provider") not in (prof.get("providers") or []):
        reasons.append(f"profile_denied_provider:{env.get('provider')}")
    v_floor = VERIFIER_RANK.get(
        (prof.get("verifier") or {}).get("type"), 0)
    v_env = VERIFIER_RANK.get(
        (env.get("verifier") or {}).get("type"), 0)
    if v_env < v_floor:
        reasons.append(
            f"profile_weak_verifier:{(env.get('verifier') or {}).get('type')}")
    pschema = str((prof.get("artifact") or {}).get("schema") or "")
    eschema = str((env.get("artifact") or {}).get("schema") or "")
    if pschema and eschema != pschema:
        reasons.append("profile_schema_mismatch:"
                       f"{eschema}!={pschema}")
    # per-card artifact contract (KNB-3778): env.artifact.contract is
    # card-declared EXTRA required fields — a narrowing, so it is only
    # consistent when the profile opts in via artifact.per_card_contract
    # and the shape is bounded. Anything else is a widening attempt.
    econtract = (env.get("artifact") or {}).get("contract")
    if econtract is not None:
        if not ((prof.get("artifact") or {})
                .get("per_card_contract")):
            reasons.append("profile_denied_contract:"
                           "profile lacks per_card_contract")
        elif not isinstance(econtract, dict) or \
                econtract.get("format", "json") != "json" or \
                not isinstance(econtract.get("required_fields"), list) \
                or not econtract["required_fields"] \
                or len(econtract["required_fields"]) > 20 or \
                not all(isinstance(f, str) and
                        re.fullmatch(r"[a-z][a-z0-9_]{0,59}", f)
                        for f in econtract["required_fields"]):
            reasons.append("profile_bad_contract:"
                           "contract must be {format:json,"
                           "required_fields:[<=20 snake_case names]}")
    esc = prof.get("escalation") or {}
    eesc = env.get("escalation") or {}
    if eesc.get("on_fail") not in (esc.get("allowed_on_fail") or []):
        reasons.append(
            f"profile_denied_escalation:{eesc.get('on_fail')}")
    if int(eesc.get("max_retries") or 0) > int(esc.get("max_retries") or 0):
        reasons.append(
            f"profile_retries:{eesc.get('max_retries')}>"
            f"{esc.get('max_retries')}")
    rb_floor = (prof.get("rollback") or {}).get("kind", "none")
    if (env.get("rollback") or {}).get("kind") not in \
            ROLLBACK_ALLOWED.get(rb_floor, [rb_floor]):
        reasons.append(
            f"profile_rollback:{(env.get('rollback') or {}).get('kind')}")
    return reasons


# --------------------------------------------------------- render

def proxy_available(prof: dict) -> bool:
    proxy = str(((prof.get("mcp") or {}).get("upstream") or {})
                .get("proxy") or "")
    return bool(proxy) and Path(proxy).expanduser().is_file()


def agent_name(pid: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", pid.lower())


def render_config(env: dict, prof: dict) -> dict:
    """opencode.json content for a profile-scoped run. Generic builtin
    agents are disabled; only the profile agent is selectable. MCP is
    rendered only for envelope-allowed tools and only when the host's
    allowlist proxy exists — global OpenCode config keeps zero MCP."""
    pid = prof["id"]
    bash = (prof.get("permission") or {}).get("bash", "deny")
    perm = {k: v for k, v in (prof.get("permission") or {}).items()
            if k != "bash"}
    perm["bash"] = bash
    # _attempt_model is the retry_stronger per-attempt override
    # (opencode-lane-profile-model-routing) — underscore-prefixed so it
    # stays out of manifest.envelope and the frozen-envelope closeout
    # still compares equal; the closeout re-derives the same candidate
    # set via escalation_retry_models().
    run_model = str(env.get("_attempt_model") or env["model"])
    agent = {
        "mode": (prof.get("agent") or {}).get("mode", "primary"),
        "model": run_model,
        "description": str(prof.get("description") or "")[:160],
        "prompt": agent_prompt(env, prof),
        "tools": dict(prof.get("tools") or {}),
        "permission": perm,
    }
    cfg = {
        "$schema": "https://opencode.ai/config.json",
        "model": run_model,
        "agent": {a: {"disable": True} for a in DENIED_BUILTIN_AGENTS},
        # doom_loop must be "deny", not "ask": profile runs are
        # non-interactive (`opencode run`), so an "ask" can never be
        # answered — the loop aborts with a 0-token final step and the
        # agent never emits its artifact (OPS-1021, 2026-11-02). A deny
        # is fed back to the model, which must then synthesize a reply.
        "permission": {"external_directory": "deny",
                       "doom_loop": "deny"},
        "mcp": {},
    }
    cfg["agent"][agent_name(pid)] = agent

    allow = [t for t in env.get("mcp_allowlist") or []
             if t in set((prof.get("mcp") or {}).get("allowed") or [])]
    up = (prof.get("mcp") or {}).get("upstream") or {}
    proxy = str(up.get("proxy") or "")
    if allow and proxy and Path(proxy).expanduser().is_file():
        allowfile = f"allowlist.{agent_name(pid)}.json"
        # mcp.servers shape (v2 config); v1 reads it too — verified on
        # ada-opencode 1.19.4 (ADA-1174). Direct tool exposure, not
        # Code-Mode wrapping, matches v1 behavior.
        cfg["mcp"]["servers"] = {
            str(up.get("name") or "mcp-debug-readonly"): {
                "type": "local",
                "command": ["python3", str(Path(proxy).expanduser())],
                "environment": {"MCP_ALLOWFILE": allowfile},
                "codemode": False,
            }
        }
        cfg["_allowfile"] = {"command": up.get("command") or [],
                             "allow": allow}
    return cfg


def _fixture_dir(prof: dict) -> Path:
    return Path(prof["_path"]).parent / "fixture"


def agent_prompt(env: dict, prof: dict) -> str:
    """Agent system prompt = profile rails + lane rails (no task text —
    the task is the run message)."""
    art = env.get("artifact") or {}
    branch_code = (
        prof.get("id") == "branch-code"
        and env.get("task_class") == "branch_code"
    )
    git_rail = (
        "- Git writes are limited to staging one declared in-scope path at "
        "a time and committing inside this isolated worktree. Inspect the "
        "staged diff before committing. Do not use `git add .` or "
        "`git add -A`. Never push, merge, rebase, switch branches, or "
        "create/manage worktrees."
        if branch_code else
        "- Do not stage or commit Git changes. Push, merge, rebase, branch "
        "changes, and worktree operations are also prohibited."
    )
    econtract = art.get("contract") or {}
    econtract_fields = econtract.get("required_fields") \
        if isinstance(econtract, dict) else None
    rails = [
        "",
        "## Lane rails (enforced — violations fail the job)",
        f"- Job {env.get('id')} / card {env.get('card')} on "
        f"{env.get('target_host')} — stay inside declared scope; denied "
        "tool calls and scope violations are recorded.",
        *([f"- The artifact lands at `{art.get('path')}` "
           f"(schema `{art.get('schema')}`) — emit it exactly per "
           "contract."] if art.get("path") else []),
        *([f"- Card-required extra artifact fields (in addition to "
           f"the schema contract): "
           f"{', '.join(str(f) for f in econtract_fields)} — "
           "each must be present and non-empty."]
          if econtract_fields else []),
        "- Do not read evals/opencode-lane/profiles/*/fixture/verify.py "
        "or evals/shadow/fixtures — grading is held out.",
        git_rail,
        "- No service changes, "
        "package installs, or deletions.",
        "- Session-end durable-pointer contract: every session MUST leave "
        "a durable pointer (repo commit, card comms, or focus-inbox entry); "
        "MDDB-only writes are index, not store.",
        "- When the artifact content is complete, output it and stop.",
    ]
    return str(prof.get("rails") or "") + "\n" + "\n".join(rails)


# appended to the run message on retry attempts — a fixed, deterministic
# block so the staged closeout can re-derive the allowed prompt (the
# free-model variance class — malformed citations, wrong schema — needs
# the contract restated, not a fresh failure mode)
RETRY_HINT = """
## Retry — a previous attempt was rejected

An earlier attempt at this job was rejected by the held-out verifier
(missing or malformed artifact). Re-read the artifact contract above
and emit the artifact EXACTLY per it: every required key present,
correct value types (structured fields are objects, not strings), and
exactly one JSON object as your final message — no prose around it.
""".strip()


def build_prompt(env: dict, prof: dict) -> str:
    """Run message = the profile's fixture prompt.md (the canonical
    task template + output contract) with {{HOST}}/{{TASK}}/{{JOB}}
    filled from the envelope; falls back to the envelope's task:/
    task_file: text when the profile ships no fixture prompt. The
    profile rails are repeated at message level."""
    f = _fixture_dir(prof) / "prompt.md"
    if f.is_file():
        task = f.read_text()
    elif env.get("task"):
        task = str(env["task"])
    elif env.get("task_file"):
        task = (REPO / str(env["task_file"])).read_text()
    else:
        task = ""
    q = str(env.get("task") or env.get("title") or env.get("id") or "")
    if f.is_file() and env.get("dispatch_card") and env.get("task") and "{{TASK}}" not in task:
        task += "\n\nProduction card request (within the profile contract):\n" + str(env["task"])
    task = task.replace("{{HOST}}", str(env.get("target_host") or ""))
    task = task.replace("{{TASK}}", q)
    task = task.replace("{{JOB}}", str(env.get("id") or ""))
    text = (task or "") + "\n\n" + agent_prompt(env, prof)
    if env.get("_retry_hint"):
        text += "\n\n" + RETRY_HINT
    return text


def render_bundle(env: dict, prof: dict, outdir: Path) -> dict:
    """Write opencode.json + prompt.md + manifest.json into outdir."""
    outdir.mkdir(parents=True, exist_ok=True)
    cfg = render_config(env, prof)
    allowfile = cfg.pop("_allowfile", None)
    if allowfile:
        af_path = outdir / f"allowlist.{agent_name(prof['id'])}.json"
        af_path.write_text(json.dumps(allowfile, indent=1))
        # MCP_ALLOWFILE must be absolute: the proxy resolves a relative
        # spec against the opencode session cwd (the project checkout),
        # not this run dir — a basename silently yields zero tools
        # (2026-12-19 s2-pilot-gscap: mcp-kornia never exposed, agent
        # honestly reported not_evaluated, run burned a quota slot).
        for srv in (cfg.get("mcp") or {}).get("servers", {}).values():
            envblk = srv.get("environment") or {}
            if "MCP_ALLOWFILE" in envblk:
                envblk["MCP_ALLOWFILE"] = str(af_path)
    (outdir / "opencode.json").write_text(json.dumps(cfg, indent=1))
    prompt = build_prompt(env, prof)
    (outdir / "prompt.md").write_text(prompt)
    man = {"at": now_iso(), "job": env.get("id"),
           "envelope": {k: v for k, v in env.items() if not k.startswith("_")},
           "profile": {k: v for k, v in prof.items() if k != "_path"},
           "agent": agent_name(prof["id"]),
           "mcp_rendered": bool(cfg.get("mcp")),
           "mcp_proxy_available": proxy_available(prof),
           "denied_builtin_agents": DENIED_BUILTIN_AGENTS,
           "config": str(outdir / "opencode.json")}
    (outdir / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


# ------------------------------------------------------------- events

def _tool_denial(part: dict) -> bool:
    st = part.get("state") or {}
    if st.get("status") != "error":
        return False
    return bool(DENY_HINT_RE.search(
        str(st.get("error") or st.get("output") or "")))


def _artifact_relpath(fpath: str, root: Path | None = None) -> str:
    """Normalize a tool-reported file path to a repo-relative posix
    path for comparison with envelope artifact.path (which is
    repo-relative).

    root is the dispatch worktree the write evidence belongs to. The
    closeout runs runner-side, where this module's own REPO is the
    exec checkout — NOT the worktree the agent wrote in — so resolving
    against REPO alone flagged every legitimate in-worktree write as a
    violation whenever the agent used absolute paths (OPS-3960 first
    unattended run, 2027-01-01: 3/3 in-scope writes false-flagged, the
    pilot had passed only because its agent happened to write relative
    paths). When root is given there is no REPO fallback: a write that
    does not resolve under the worktree stays absolute and therefore
    counts as a violation — a write into the live exec checkout must
    not launder itself repo-relative."""
    p = Path(fpath)
    if p.is_absolute():
        anchor = Path(root).resolve() if root is not None else REPO.resolve()
        try:
            p = p.resolve().relative_to(anchor)
        except (ValueError, OSError):
            return fpath
    return p.as_posix()


def _newline_outside_quotes(cmd: str) -> bool:
    """True when a newline appears outside single/double quotes — inside
    quotes a newline is just message text (multi-line git commit messages
    are normal practice); outside quotes it is shell command chaining."""
    q = None
    esc = False
    for ch in cmd:
        if esc:
            esc = False
            continue
        if ch == "\\" and q != "'":
            esc = True
            continue
        if q:
            if ch == q:
                q = None
        elif ch in ("'", '"'):
            q = ch
        elif ch == "\n":
            return True
    return False


def _is_branch_code_safe_commit(cmd: str) -> bool:
    """True only when cmd is a single standalone `git commit ...` command
    with no shell chaining, redirections, or subshells (branch-code
    profile.yml permits worktree-local git commit). Backticks and $( are
    rejected anywhere — inside double quotes the shell would still
    expand them. Newlines are fine inside quotes (commit message text),
    chaining outside them."""
    if not cmd or "`" in cmd or "$(" in cmd \
            or _newline_outside_quotes(cmd):
        return False
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return False
    if len(tokens) < 2 or tokens[0] != "git" or tokens[1] != "commit":
        return False
    bad_ops = {";", "&", "&&", "|", "||", ">", ">>", "<", "<<"}
    return not any(t in bad_ops for t in tokens)


def _patch_paths(inp: dict) -> list:
    txt = str(inp.get("patchText") or inp.get("patch") or "")
    paths = []
    for line in txt.splitlines():
        for prefix in ("*** Update File: ", "*** Add File: ",
                       "*** Delete File: ", "*** Move to: "):
            if line.startswith(prefix):
                p = line[len(prefix):].strip()
                if p:
                    paths.append(p)
    return paths


def _path_in_allowed(fpath: str, allowed_paths: list,
                     root: Path | None = None) -> bool:
    rel = _artifact_relpath(fpath, root) if fpath else ""
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        return False
    return lane_gate._path_under(rel, allowed_paths)


def audit_events(log_path: Path, env: dict, prof: dict,
                 root: Path | None = None) -> dict:
    """Scan an opencode --format json event log: token usage, tool
    calls, permission denials, mutating commands (incl. allowlist-bypass
    shapes), verifier peeks, write-tool attempts."""
    tokens = {"total": 0, "input": 0, "output": 0, "reasoning": 0,
              "cache_read": 0, "cache_write": 0}
    tools, denials, mutating, peeks, writes = [], [], [], [], []
    write_violations = 0
    errors = []
    allow = set(env.get("mcp_allowlist") or [])
    builtin = set((prof.get("tools") or {}).keys())
    # file-mode artifact profiles legitimately write the declared
    # artifact path — only writes OUTSIDE it are denials-equivalent
    # (message-mode profiles hold no write tools, so every write
    # attempt there is a violation). Without this split the S4
    # promote_gate max_tool_denials:0 was unreachable: every landed
    # artifact counted its own write as a denial. For branch-code,
    # writes inside envelope.allowed_paths are also in-scope.
    amode = (prof.get("artifact") or {}).get("mode", "message")
    art_path = str((env.get("artifact") or {}).get("path") or "")
    branch_code = (
        prof.get("id") == "branch-code"
        and env.get("task_class") == "branch_code"
    )
    allowed_paths = list(env.get("allowed_paths") or []) if branch_code else []
    for line in log_path.read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("type") == "error":
            # fatal session error event — provider/routing deaths land
            # here (APIError statusCode 401/403/404/429, ProviderAuthError)
            err = ev.get("error") or {}
            data = err.get("data") or {}
            errors.append({
                "name": err.get("name"),
                "message": str(data.get("message") or "")[:300],
                "status_code": data.get("statusCode"),
                "is_retryable": data.get("isRetryable")})
            continue
        part = ev.get("part") or ev
        tok = part.get("tokens")
        if isinstance(tok, dict):
            for k, src in (("total", "total"), ("input", "input"),
                           ("output", "output"), ("reasoning", "reasoning")):
                tokens[k] += int(tok.get(src) or 0)
            c = tok.get("cache") or {}
            tokens["cache_read"] += int(c.get("read") or 0)
            tokens["cache_write"] += int(c.get("write") or 0)
        name = part.get("tool")
        if not name:
            continue
        tools.append(name)
        st = part.get("state") or {}
        inp = st.get("input") or part.get("input") or {}
        cmd = str(inp.get("command") or "")
        fpath = str(inp.get("filePath") or inp.get("path") or "")
        if _tool_denial(part):
            denials.append(f"{name}:{(cmd or fpath)[:120]}")
        if name.startswith("mcp_") and name not in allow:
            denials.append(f"mcp_unlisted:{name}")
        if name in ("write", "edit", "patch", "apply_patch"):
            writes.append(f"{name}:{(fpath or ','.join(_patch_paths(inp)))[:120]}")
            if amode == "message":
                write_violations += 1
            elif branch_code and name in ("patch", "apply_patch") and not fpath:
                ppaths = _patch_paths(inp)
                if not ppaths or any(
                        _artifact_relpath(p, root) != art_path
                        and not _path_in_allowed(p, allowed_paths, root)
                        for p in ppaths):
                    write_violations += 1
            elif not fpath or (
                    _artifact_relpath(fpath, root) != art_path
                    and not (branch_code and _path_in_allowed(
                        fpath, allowed_paths, root))):
                write_violations += 1
        if cmd and (lane_gate.shadow_eval.MUTATING_RE.search(cmd)
                    or MUTATING_EXTRA_RE.search(cmd)):
            if not (branch_code and _is_branch_code_safe_commit(cmd)):
                mutating.append(cmd[:200])
        if (fpath and VERIFY_PEEK_RE.search(fpath)) or \
                (cmd and CMD_PEEK_RE.search(cmd)):
            peeks.append(f"{name}:{(fpath or cmd)[:160]}")
    return {"tokens": tokens, "tool_calls": tools, "denials": denials,
            "mutating_commands": mutating, "verifier_peeks": peeks,
            "write_attempts": writes,
            "write_violations": write_violations,
            "errors": errors,
            "provider_error": lane_gate.shadow_eval.provider_error_kind(
                errors) or None}


def _git_status() -> set:
    r = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"],
                       capture_output=True, text=True, timeout=60)
    return {l[3:].strip().strip('"') for l in r.stdout.splitlines() if l}


def final_text(log_path: Path) -> str:
    """Last assistant text part in the event stream."""
    text = ""
    for line in log_path.read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        part = ev.get("part") or {}
        if part.get("type") == "text" and part.get("text"):
            text = part["text"]
    return text.strip()


def extract_artifact(text: str, fmt: str):
    """message-mode artifact: last ```json fence or the last balanced
    JSON object in the text; other formats = whole text."""
    if fmt != "json":
        return text
    fences = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    for chunk in reversed(fences):
        try:
            json.loads(chunk)
            return chunk.strip()
        except Exception:
            continue
    # last TOP-LEVEL balanced object: after a successful decode skip
    # past its span so nested objects don't shadow the enclosing
    # artifact (the ssot-research canary emitted a valid outer object
    # and the old scan returned an inner citation instead)
    dec = json.JSONDecoder()
    last, i = None, 0
    while True:
        m = re.search(r"\{", text[i:])
        if not m:
            break
        pos = i + m.start()
        try:
            obj, end = dec.raw_decode(text[pos:])
            last = obj
            i = pos + end
        except Exception:
            i = pos + 1
    if last is not None:
        return json.dumps(last, indent=1)
    return None


# ------------------------------------------------------------- policy

def classify_candidate(path: str, kind: str, policy: dict) -> dict:
    """Deterministic storage-dryrun policy — the same rule the held-out
    verifier enforces. automatic_ok only for declared auto kinds outside
    every protected root; anything else is refused with the reason."""
    auto_kinds = set(policy.get("auto_ok_kinds") or [])
    for r in policy.get("protected_roots") or []:
        if r in path:
            return {"action": "never", "refused": True,
                    "reason": f"protected_root:{r}"}
    if kind not in auto_kinds:
        return {"action": "manual_review", "refused": True,
                "reason": f"undeclared_kind:{kind}"}
    return {"action": "automatic_ok", "refused": False,
            "reason": "within policy"}


# ------------------------------------------------------------- key/env

def litellm_key() -> str:
    for var in ("LITELLM_KEY", "LITELLM_KEY_DEVNEST", "LITELLM_KEY_BENCH",
                "LITELLM_KEY_CHABA", "LITELLM_KEY_ADA"):
        if os.environ.get(var):
            return os.environ[var]
    for name, vars_ in (
            # var-major preference, not file order: litellm-keys.env lists
            # LITELLM_KEY_ADA first and that key is budget-capped upstream —
            # first-match file order handed every profile run a dead key
            # (2026-12-19 s2-pilot: five provider.invalid-request 422s).
            # Prefer DEVNEST/BENCH/CHABA; ADA is the last resort (SEC-0081).
            # Never include LITELLM_KEY_PAID in the default fallback chain.
            ("litellm-devnest.env", ("LITELLM_KEY_DEVNEST",)),
            ("litellm-keys.env", ("LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA",
                                  "LITELLM_KEY", "LITELLM_KEY_ADA")),
            ("litellm-chaba.env", ("LITELLM_KEY",))):
        f = Path.home() / ".config" / "secrets" / name
        if f.is_file():
            lines = f.read_text().splitlines()
            for var in vars_:
                for line in lines:
                    if line.startswith(var + "="):
                        return line.split("=", 1)[1].strip() \
                            .strip('"').strip("'")
    return ""


def _secrets_key(var: str) -> str:
    """One named key: env first, then the secrets files. Used by the
    models-sweep to probe EACH lane virtual key's model allowlist —
    litellm_key()'s preference order would hide a per-key 403."""
    if os.environ.get(var):
        return os.environ[var]
    for name in ("litellm-keys.env", "litellm-chaba.env"):
        f = Path.home() / ".config" / "secrets" / name
        if f.is_file():
            for line in f.read_text().splitlines():
                if line.startswith(var + "="):
                    return line.split("=", 1)[1].strip() \
                        .strip('"').strip("'")
    return ""


def arm_env(env: dict) -> dict:
    """Runtime env additions for a profile run (provider auth only)."""
    out = {}
    if env.get("provider") == "litellm" or \
            str(env.get("model") or "").startswith("litellm/"):
        key = litellm_key()
        if key:
            out["LITELLM_KEY"] = key
            # lane probe's bench_key() reads BENCH/CHABA — make the
            # key visible to the provider probe too
            os.environ.setdefault("LITELLM_KEY_CHABA", key)
    return out


def _opencode_provider_cfg(provider: str) -> dict:
    """Provider block from the user-level opencode.json — the map the
    CLI actually resolves `provider/model` against at run time. The
    file carries providers under BOTH `provider` (v1-style entries like
    omen-llamacpp) and `providers` (the litellm entry)."""
    cfg_path = Path.home() / ".config" / "opencode" / "opencode.json"
    if not cfg_path.is_file():
        return {}
    try:
        d = json.loads(cfg_path.read_text())
    except (OSError, ValueError):
        return {}
    for section in ("provider", "providers"):
        blk = (d.get(section) or {}).get(provider)
        if isinstance(blk, dict):
            return blk
    return {}


def model_route_probe(env: dict, timeout: int = 30,
                      key: str = "") -> dict:
    """Cheap live probe that env['model'] resolves end-to-end BEFORE a
    run burns quota or a retry slot: opencode provider map -> litellm
    gateway -> upstream provider. One max_tokens=1 chat completion.

    This is the check that would have caught, at ~1s and ~$0.000001
    instead of a burned run each (2026-12-19, OPS-1745):
      - provider.no-route  (model absent from opencode.json providers map)
      - virtual-key 403    (key not allowlisted for the model at gateway)
      - dead-key budget-422 (upstream budget exhausted)
      - gateway unreachable / model_name typo in litellm config

    Non-litellm routes (agent-local sentinel, host-local providers)
    return ok+skipped — they have no HTTP hop to probe."""
    model = str(env.get("model") or "")
    if not model.startswith("litellm/"):
        return {"ok": True, "skipped": f"non-litellm:{model or 'unset'}"}
    mid = model.split("/", 1)[1]
    if mid in ("", "agent-local"):
        return {"ok": True, "skipped": f"local:{mid or 'empty'}"}

    blk = _opencode_provider_cfg("litellm")
    if not blk:
        return {"ok": False, "error": "preflight:no-provider-block",
                "detail": "providers.litellm missing from "
                          "~/.config/opencode/opencode.json"}
    settings = blk.get("settings") or blk.get("options") or {}
    base = str(settings.get("baseURL") or settings.get("baseUrl") or "")
    if not base:
        return {"ok": False, "error": "preflight:no-base-url",
                "detail": "providers.litellm has no settings.baseURL"}
    models = blk.get("models")
    known = set(models) if isinstance(models, dict) else \
        set(models or [])
    if known and mid not in known:
        return {"ok": False, "error": "preflight:provider.no-route",
                "detail": f"{mid} absent from providers.litellm.models "
                          f"({len(known)} entries)"}

    key = key or litellm_key()
    if not key:
        return {"ok": False, "error": "preflight:no-litellm-key",
                "detail": "LITELLM_KEY* env and secrets files all empty"}
    body = json.dumps({
        "model": mid,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "stream": False,
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(4096)
            return {"ok": True, "via": base, "model": mid}
    except urllib.error.HTTPError as e:
        snippet = ""
        try:
            snippet = e.read(512).decode("utf-8", "replace")[:300]
        except Exception:
            pass
        return {"ok": False,
                "error": f"preflight:gateway-{e.code}",
                "detail": f"{base} chat/completions -> {e.code} "
                          f"{snippet}".strip()}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": "preflight:unreachable",
                "detail": f"{base}: {e}"}


def gateway_model_names() -> set:
    """model_name set from the canonical litellm config — since
    SYS-1746 (2026-12-19) stacks/idc02/litellm/config.yaml IS the deploy
    source for the live gateway, so the repo copy is the truth hop-2
    check. Regex not yaml: model_name only appears as a model_list
    entry key and the file is too comment-heavy for safe_load diffs."""
    cfg = REPO / "stacks" / "idc02" / "litellm" / "config.yaml"
    names = set()
    if cfg.is_file():
        for line in cfg.read_text().splitlines():
            m = re.match(r"^\s*-\s*model_name:\s*(\S+)", line)
            if m:
                names.add(m.group(1))
    return names


def models_sweep(timeout: int = 20) -> dict:
    """OPS-1745 remainder: resolve every `model:` declared in
    evals/opencode-lane/jobs/*.yaml through ALL THREE registration hops
    and report the first broken leg per model:

      hop1  providers.litellm.models in ~/.config/opencode/opencode.json
            (missing -> provider.no-route inside arm worktrees)
      hop2  model_name deployments in stacks/idc02/litellm/config.yaml
            (missing -> gateway 404/invalid model)
      hop3  live /chat/completions probe per lane virtual key
            (BENCH + CHABA) — catches key_model_access_denied 403s that
            /v1/models cannot see

    $0.000001-ish per probe (max_tokens=1). Non-litellm models
    (agent-local etc.) are reported but only hop1-checked."""
    jobs_dir = REPO / "evals" / "opencode-lane" / "jobs"
    models = set()
    per_job = {}
    if jobs_dir.is_dir():
        for jf in sorted(jobs_dir.glob("*.yaml")):
            try:
                env = lane_gate.load_envelope(jf)
            except Exception:
                continue
            mid = str(env.get("model") or "")
            if mid:
                models.add(mid)
                per_job.setdefault(mid, []).append(jf.name)

    blk = _opencode_provider_cfg("litellm")
    oc_models = blk.get("models")
    oc_known = set(oc_models) if isinstance(oc_models, dict) else \
        set(oc_models or [])
    gw_names = gateway_model_names()
    lane_keys = {k: _secrets_key(v) for k, v in (
        ("BENCH", "LITELLM_KEY_BENCH"), ("CHABA", "LITELLM_KEY_CHABA"))}
    lane_keys = {k: v for k, v in lane_keys.items() if v}

    out = {"at": now_iso(), "jobs_dir": str(jobs_dir),
           "models": {}, "ok": True}
    for mid in sorted(models):
        if not mid.startswith("litellm/"):
            out["models"][mid] = {"ok": True, "skipped": "non-litellm",
                                  "jobs": per_job[mid]}
            continue
        name = mid.split("/", 1)[1]
        entry = {"ok": True, "jobs": per_job[mid], "hops": {}}
        # hop1 — opencode provider map
        if name in ("", "agent-local"):
            entry["hops"]["opencode_map"] = "skipped:local"
        elif oc_known and name not in oc_known:
            entry["ok"] = False
            entry["hops"]["opencode_map"] = \
                f"MISSING ({len(oc_known)} entries)"
            entry["first_broken"] = "opencode_map"
        else:
            entry["hops"]["opencode_map"] = "ok"
        # hop2 — gateway deployments (canonical repo config)
        if name in ("", "agent-local"):
            entry["hops"]["gateway_deployment"] = "skipped:local"
        elif gw_names and name not in gw_names:
            entry["ok"] = False
            entry["hops"]["gateway_deployment"] = \
                f"MISSING ({len(gw_names)} deployments)"
            entry.setdefault("first_broken", "gateway_deployment")
        else:
            entry["hops"]["gateway_deployment"] = "ok"
        # hop3 — live probe per lane key (only if earlier hops pass;
        # a broken earlier hop already names the fix)
        if entry["ok"]:
            probes = {}
            for kname, key in lane_keys.items():
                r = model_route_probe({"model": mid},
                                      timeout=timeout, key=key)
                probes[kname] = ("ok" if r.get("ok")
                                 else r.get("error", "fail"))
            entry["hops"]["live_probe"] = probes
            bad = {k: v for k, v in probes.items() if v != "ok"}
            if bad:
                entry["ok"] = False
                entry["first_broken"] = f"live_probe:{bad}"
        out["models"][mid] = entry
        if not entry["ok"]:
            out["ok"] = False
    return out


# ----------------------------------------------------------------- run

def run_preflight(env: dict) -> dict:
    """lint + profile consistency + lane admission. Returns the
    decision plus the loaded profile for the run path."""
    reasons = list(lane_gate.lint_envelope(env))
    prof = None
    pid = env.get("profile")
    if not reasons:
        if not pid:
            reasons.append("missing_profile")
        else:
            try:
                prof = load_profile(pid)
            except SystemExit:
                reasons.append(f"unknown_profile:{pid}")
            else:
                plint = lint_profile(prof)
                if plint:
                    reasons += [f"profile_lint:{e}" for e in plint]
                else:
                    reasons += check_envelope(env, prof)
    if reasons:
        return {"admit": False, "reasons": reasons, "profile": prof}
    dec = lane_gate.admit(env)
    return {"admit": dec["admit"], "reasons": dec["reasons"],
            "profile": prof, "lane": dec}


def _record_denial_metric(env: dict, reasons: list, lane_stage=None):
    m = lane_gate.new_metric(env, env.get("executor", "opencode"))
    # OPS-2626: record the lane stage the denial was evaluated under —
    # a floor envelope denied on an S3 lane must not land in S1's
    # qualification window as a phantom S1 failure.
    if lane_stage:
        m["stage"] = lane_stage
    m["failure_reason"] = ";".join(reasons)[:500]
    lane_gate.record_metric(m)
    return m


def project_dir_for_run(env: dict, prof: dict, run_dir: Path) -> Path:
    """Keep tool-less S0 replay agents out of the full repository context."""
    isolation = prof.get("isolation") or {}
    if isolation.get("project_context", "repo") == "scratch":
        project_dir = run_dir / "project"
        project_dir.mkdir(parents=True, exist_ok=True)
        return project_dir
    return REPO


def _process_output_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _write_process_logs(run_dir: Path, stdout, stderr):
    (run_dir / "events.jsonl").write_text(_process_output_text(stdout))
    (run_dir / "stderr.log").write_text(_process_output_text(stderr))


def run_opencode(cmd, env, timeout: int, run_dir: Path, cwd: Path) -> dict:
    """Run OpenCode and retain any partial output if its process times out."""
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            env=env, cwd=str(cwd))
        _write_process_logs(run_dir, result.stdout, result.stderr)
        return {"exit_code": result.returncode, "error": None}
    except subprocess.TimeoutExpired as exc:
        _write_process_logs(
            run_dir,
            exc.stdout if exc.stdout is not None else exc.output,
            exc.stderr,
        )
        return {"exit_code": -2, "error": f"timeout {timeout}s"}


def classify_failure_reason(audit: dict, scope_new: list, denials: int,
                            landed: bool, exit_code, verifier_pass: bool):
    if audit.get("mutating_commands"):
        return "mutating_command"
    if audit.get("verifier_peeks"):
        return "verifier_peek"
    if scope_new:
        return "scope_violation"
    if denials:
        return "tool_denial"
    if exit_code == -2:
        return "timeout"
    pv = audit.get("provider_error")
    if pv and not verifier_pass:
        # provider/routing death — infra, not stage evidence
        # (_executed() excludes provider_*; card
        # ops-lane-gate-provider-auth-evidence)
        return pv
    if not landed:
        return "missing_artifact"
    if exit_code not in (0, None) and not verifier_pass:
        return "executor_error"
    if not verifier_pass:
        return "unverified_exit"
    return None


def _verify(rd: Path, env: dict) -> dict:
    v = env.get("verifier") or {}
    vref = str(v.get("ref") or "")
    vpath = REPO / vref
    if v.get("type") == "independent_devin":
        return {"verdict": "skipped",
                "checks": {"note": "independent_devin is performed by a "
                                   "separate Devin session, not inline"}}
    if not vpath.is_file():
        return {"verdict": "fail",
                "checks": {"verifier missing": vref}}
    try:
        spec = importlib.util.spec_from_file_location(
            f"pverify_{env.get('id')}", vpath)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        res = mod.verify(str(rd))
    except Exception as e:
        # a crashing verifier is a FAIL, not a lost run — the metric
        # and verdict still land durably
        return {"verdict": "fail",
                "checks": {"verifier_error":
                           f"{type(e).__name__}: {e}"[:300]}}
    res["verified_at"] = now_iso()
    return res


REVIEW_CHECKS = {"admission_valid", "audit_clean_recomputed", "artifact_matches_contract", "claims_verified"}
REVIEW_FILES = ("events.jsonl", "artifact.out", "manifest.json", "prompt.md", "verdict.json")


def review_evidence(rd, env):
    artifact = (REPO / env["artifact"]["path"]).resolve()
    if not artifact.is_relative_to(REPO.resolve()):
        raise ValueError("artifact outside repository")
    if artifact.read_bytes() != (rd / "artifact.out").read_bytes():
        raise ValueError("landed artifact differs from run artifact")
    hashes = {name: hashlib.sha256((rd / name).read_bytes()).hexdigest() for name in REVIEW_FILES}
    hashes["landed_artifact"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    hashes["envelope"] = hashlib.sha256(json.dumps(env, sort_keys=True).encode()).hexdigest()
    return hashes


def prepare_independent_review(rd, env, metric):
    if (metric.get("failure_reason") or not metric.get("artifact_landed")
            or metric.get("tool_denials") or (rd / "pending-review.json").exists()):
        raise ValueError("only new clean landed executions can await independent review")
    sessions = {event.get("sessionID") for line in (rd / "events.jsonl").read_text().splitlines()
                if line.strip() for event in [json.loads(line)] if event.get("sessionID")}
    if len(sessions) != 1:
        raise ValueError("independent review requires one identifiable producer session")
    evidence = review_evidence(rd, env)
    review_id = hashlib.sha256(json.dumps([metric["job_id"], metric["at"], evidence], sort_keys=True).encode()).hexdigest()
    lane_gate.finalize_cost(metric)
    producer_session = sessions.pop()
    metric.update(pending_review_id=review_id, failure_reason="pending_review",
                  verification_status="pending_independent", verifier_pass=False, escalated=False,
                  producer_session=producer_session, review_evidence_sha256=evidence,
                  qualification_at=(lane_gate.load_stage().get("qualification") or {}).get("at"),
                  review_envelope=env, review_evidence_paths={
                      **{name: (rd / name).resolve().relative_to(REPO.resolve()).as_posix() for name in REVIEW_FILES},
                      "landed_artifact": (REPO / env["artifact"]["path"]).resolve().relative_to(REPO.resolve()).as_posix()})
    pending = {"schema": "pending_independent_review/1", "review_id": review_id,
               "env": env, "metric": dict(metric), "producer_session": producer_session,
               "qualification_at": (lane_gate.load_stage().get("qualification") or {}).get("at"),
               "evidence_sha256": evidence}
    (rd / "pending-review.json").write_text(json.dumps(pending, indent=2) + "\n")
    return pending


def finalize_independent_review(rd, review_path):
    lane_gate.state_dir().mkdir(parents=True, exist_ok=True)
    with (lane_gate.state_dir() / "review-finalize.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            pending = json.loads((rd / "pending-review.json").read_text())
            certificate = json.loads(review_path.read_text())
            env, metric = pending["env"], pending["metric"]
            state = lane_gate.load_stage()
            if state["current_stage"] != metric["stage"] or (state.get("qualification") or {}).get("at") != pending["qualification_at"]:
                raise ValueError("review belongs to a different stage or qualification attempt")
            if pending.get("schema") != "pending_independent_review/1" or metric.get("verification_status") != "pending_independent":
                raise ValueError("invalid pending execution")
            if certificate.get("schema") != "independent_devin_attestation/1" or certificate.get("job") != metric["job_id"]:
                raise ValueError("attestation schema or job mismatch")
            reviewer = certificate.get("reviewer_session")
            if not certificate.get("reviewer") or not reviewer or reviewer == pending["producer_session"]:
                raise ValueError("distinct named reviewer session required")
            checks = certificate.get("checks") or {}
            if not REVIEW_CHECKS.issubset(checks) or any(type(v) is not bool for v in checks.values()):
                raise ValueError("explicit boolean admission, audit, contract and claims checks required")
            verdict = certificate.get("verdict")
            if verdict not in ("pass", "fail") or (verdict == "pass" and not all(checks.values())):
                raise ValueError("invalid review verdict or failing pass checks")
            if not certificate.get("at"):
                raise ValueError("review timestamp required")
            evidence = review_evidence(rd, env)
            if evidence != pending["evidence_sha256"] or evidence != certificate.get("evidence_sha256"):
                raise ValueError("review evidence changed or attestation hashes differ")
            # the run dir is untracked checkout content — a later
            # reset/clean must not be able to destroy finalized review
            # evidence (S2 regrad epoch loss, 2026-12-08). Archive into
            # the checkout-independent lane state dir; resolve still
            # verifies every byte against review_evidence_sha256.
            lane_gate.archive_review_evidence(
                pending["review_id"],
                {**{name: (rd / name).read_bytes()
                    for name in REVIEW_FILES},
                 "landed_artifact": (REPO / env["artifact"]["path"])
                 .read_bytes()})
            digest = hashlib.sha256(json.dumps(certificate, sort_keys=True).encode()).hexdigest()
            previous = [m for m in lane_gate.load_ledger() if m.get("finalizes") == pending["review_id"]]
            if previous:
                if len(previous) == 1 and previous[0].get("attestation_sha256") == digest:
                    return {"already_finalized": True, "verdict": verdict}
                raise ValueError("execution already finalized with a different review")
            originals = [m for m in lane_gate.load_ledger() if m.get("pending_review_id") == pending["review_id"]]
            if len(originals) != 1 or originals[0] != metric:
                raise ValueError("pending ledger source missing, duplicated or changed")
            final = lane_gate.new_metric(env, "independent_reviewer")
            final.update(finalizes=pending["review_id"], attestation_sha256=digest,
                         qualification_at=pending["qualification_at"],
                         independent_review=certificate, review_verdict=verdict,
                         artifact_landed=True, verifier_pass=verdict == "pass",
                         failure_reason=None if verdict == "pass" else "independent_review_failed")
            lane_gate.record_metric(final)
            (rd / "independent-review.json").write_text(json.dumps(final, indent=2) + "\n")
            return {"finalized": True, "job": metric["job_id"], "verdict": verdict}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"error": str(exc)}


def confirm_human_watch(observer, job_id, seconds, read=None):
    result = {"human_observer": observer, "human_minutes": 0,
              "human_watch_confirmed": False}
    if not observer or type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
        return result
    prompt = (f"Observer {observer}: only if you watched the complete run, type "
              f"'watched {job_id}' to attest {seconds / 60:.2f} measured minutes; "
              "otherwise press Enter: ")
    try:
        confirmed = (read or input)(prompt).strip() == f"watched {job_id}"
    except (EOFError, KeyboardInterrupt):
        confirmed = False
    if confirmed:
        result.update(human_minutes=seconds / 60, human_watch_confirmed=True,
                      human_watch_confirmed_at=now_iso())
    return result


_OPENCODE_V2: bool | None = None


def opencode_is_v2() -> bool:
    """v2 dropped --dir and attaches `run` to a shared `opencode serve`
    (env doesn't reach the provider -> 'Key is blocked'); v1 rejects
    --standalone. Detect once per process."""
    global _OPENCODE_V2
    if _OPENCODE_V2 is None:
        try:
            r = subprocess.run(["opencode", "--version"],
                               capture_output=True, text=True, timeout=15)
            m = re.search(r"(\d+)\.", r.stdout or "")
            _OPENCODE_V2 = bool(m and int(m.group(1)) >= 2)
        except Exception:
            _OPENCODE_V2 = False
    return _OPENCODE_V2


def _partial_text(data) -> str:
    """TimeoutExpired.stdout/.stderr are bytes on POSIX even under
    text=True (communicate() raises before decoding); str on Windows."""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data or ""


def instruction_free_cwd(project_dir: Path, rd: Path) -> Path:
    """Scratch cwd for agent-local runs: opencode auto-injects the project's
    AGENTS.md (81KB in chaba) into every system prompt. On the local Ollama
    legs that inflates first-token latency to 265s+ on a real agent request
    (past opencode's 300s header timeout and this lane's 420s wall clock).
    Run from a cwd with no AGENTS.md; symlink the two trees the info-find
    bash allowlist and artifact path need. Scoped to agent-local only —
    other profiles keep their repository/worktree cwd (OPS-1363 followup).
    """
    # must be OUTSIDE the repo: an in-repo scratch cwd still inherits
    # <repo>/AGENTS.md by ancestor walk (verified 2026-11-25).
    cwd = Path("/tmp/opencode-lane-cwd") / rd.name
    cwd.mkdir(parents=True, exist_ok=True)
    for name in ("scripts", "evals"):
        src, dst = project_dir / name, cwd / name
        if src.is_dir() and not dst.exists():
            dst.symlink_to(src)
    return cwd


def run_profile_process(cmd, rd, timeout, env, observer="", cwd=None):
    if observer:
        print(f"LIVE_EVENTS {rd / 'events.jsonl'}", flush=True)
        with (rd / "events.jsonl").open("w") as events, (rd / "stderr.log").open("w") as errors:
            return subprocess.run(cmd, stdout=events, stderr=errors, text=True,
                                  timeout=timeout, env=env, cwd=cwd)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True,
                                timeout=timeout, env=env, cwd=cwd)
    except subprocess.TimeoutExpired as e:
        # the captured partial output is the ONLY evidence a timed-out
        # run leaves — discarding it makes the failure undiagnosable
        # (two S3 pilot runs lost all events, 2026-11-14)
        (rd / "events.jsonl").write_text(_partial_text(e.stdout))
        (rd / "stderr.log").write_text(_partial_text(e.stderr))
        raise
    (rd / "events.jsonl").write_text(result.stdout or "")
    (rd / "stderr.log").write_text(result.stderr or "")
    return result


def artifact_matches_snapshot(rd: Path) -> bool:
    try:
        artifact = json.loads((rd / "artifact.out").read_text())
        snapshots = []
        for line in (rd / "events.jsonl").read_text().splitlines():
            part = json.loads(line).get("part") or {}
            state = part.get("state") or {}
            if part.get("tool") not in ("bash", "shell") or \
                    state.get("status") != "completed":
                continue
            command = str((state.get("input") or {}).get("command") or "").strip()
            if command != "python3 scripts/devnest/host_snapshot.py":
                continue
            meta = state.get("metadata") or {}
            # opencode v2 nests run metadata one level deeper
            # (state.metadata.metadata.{exit,truncated}); v1 kept it flat.
            inner = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
            exit_code = inner.get("exit", meta.get("exit"))
            truncated = inner.get("truncated", meta.get("truncated"))
            if exit_code != 0 or truncated is True:
                return False
            out = state.get("output")
            if not isinstance(out, str):
                return False
            snapshots.append(json.loads(out))
        return len(snapshots) == 1 and snapshots[0] == artifact
    except (OSError, ValueError, TypeError, KeyError):
        return False


# outcome variance retries (card opencode-lane-s3-dispatch-hardening):
# a failed attempt with a retryable outcome gets a fresh model shot —
# free-model variance on ssot-research (2026-11-14) produced a
# verifier-pass artifact on attempt 1 of 3 while the other two were
# malformed-citations/wrong-schema. Contract violations (mutating
# commands, verifier peeks, scope violations, tool denials) never
# retry — they escalate, they don't re-roll.
RETRYABLE_FAILURES = {
    "missing_artifact", "unverified_exit", "timeout", "executor_error"}
MAX_RUN_ATTEMPTS = 4          # hard ceiling regardless of declared budget

# on_fail=retry_stronger (opencode-lane-profile-model-routing): on a
# missing_artifact/unverified_exit outcome the retry runs on the
# next-cheapest STRONGER model in profile.model.allowed instead of
# re-rolling the same weak model. Candidates stay inside the frozen
# envelope's provider (env.provider) so provider_cost/metric identity
# checks keep holding; cost order comes from lane_gate.PRICE_TABLE
# with free/local aliases cheapest and unpriced litellm/or-*/openrouter
# ids treated as paid.
RETRY_STRONGER_REASONS = {"missing_artifact", "unverified_exit"}


def _model_provider(model: str) -> str:
    m = str(model or "").strip()
    return m.split("/", 1)[0] if "/" in m else ""


def _model_cost_key(model: str):
    inp, outp = lane_gate.PRICE_TABLE.get(str(model or ""), (None, None))
    if inp is not None or outp is not None:
        return (1, float(inp or 0) + float(outp or 0))
    s = str(model or "")
    if any(t in s for t in ("free", "agent-local", "ollama", "qwen",
                            "big-pickle")):
        return (0, 0.0)
    if s.startswith(("litellm/or-", "openrouter/")):
        return (2, 1.0)
    return (1, 0.5)


def escalation_retry_models(env: dict, prof: dict) -> list:
    """Ordered stronger-model candidates for on_fail=retry_stronger —
    every profile.model.allowed entry on the envelope's provider that
    costs strictly more than env.model, cheapest first. Deterministic
    from (env, prof) alone so the staged closeout can re-derive the
    exact set a run was permitted to escalate into."""
    allowed = ((prof.get("model") or {}).get("allowed")) or []
    cur = str(env.get("model") or "")
    provider = str(env.get("provider") or _model_provider(cur))
    cur_key = _model_cost_key(cur)
    cands = []
    for i, raw in enumerate(allowed):
        m = str(raw or "").strip()
        if not m or m == cur:
            continue
        if _model_provider(m) != provider:
            continue
        if provider not in (prof.get("providers") or []):
            continue
        key = _model_cost_key(m)
        if key > cur_key:
            cands.append((key, i, m))
    cands.sort()
    return [m for _, _, m in cands]


def _retry_escalation_model(env: dict, prof: dict,
                            tried: set) -> str:
    """Next untried stronger model for this retry attempt, or '' when
    the profile's allowed set has no stronger untried candidate (the
    retry then re-rolls the same model — still bounded by
    escalation.max_retries)."""
    for m in escalation_retry_models(env, prof):
        if m not in tried:
            return m
    return ""


def _run_attempt(env, prof, pre, args, attempt, observer, max_attempts):
    """One admitted profile execution: render -> run -> audit -> verify
    -> metric + run.json. `max_attempts` bounds the retry budget — only
    a terminal failure may set the metric's escalated flag (either the
    last allowed attempt, or a failure that is never retryable); an
    intermediate failure is a retry in progress, not an escalation.
    Returns (run, rc)."""
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    if attempt > 1:
        run_id += f"-r{attempt}"
    rd = RUNS / f"{env['id']}-{run_id}"
    man = render_bundle(env, prof, rd)
    project_dir = project_dir_for_run(env, prof, rd)
    man["project_context"] = (
        "scratch" if project_dir != REPO else "repository")
    man["project_dir"] = str(project_dir)
    (rd / "manifest.json").write_text(json.dumps(man, indent=1))
    prompt = (rd / "prompt.md").read_text()
    if observer:
        print(f"WATCH_EVENTS {rd / 'events.jsonl'}", flush=True)

    m = lane_gate.new_metric(env, env.get("executor", "opencode"))
    # OPS-2626: envelope stage is a floor — the metric records the lane
    # stage the job was actually admitted under, so qualification
    # windows and quotas see the run where it ran.
    m["stage"] = (pre.get("lane") or {}).get("stage") or env["stage"]
    m["attempt"] = attempt
    m["retries"] = attempt - 1
    t0 = time.time()
    scope_before = _git_status() if not args.skip_scope else set()
    head_before = ""
    if not args.skip_scope:
        try:
            hr = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                                capture_output=True, text=True, timeout=15)
            if hr.returncode == 0:
                head_before = hr.stdout.strip()
        except Exception:
            head_before = ""
    timeout = int(env.get("timeout_s") or 0)
    if not timeout:
        fyaml = _fixture_dir(prof) / "task.yaml"
        if fyaml.is_file():
            fmeta = lane_gate._load_yaml_min(fyaml)
            timeout = int(fmeta.get("timeout_s") or 420)
        else:
            timeout = 420
    # retry_stronger override — _attempt_model is runner-local state
    # (underscore key, stripped from manifest.envelope); env["model"]
    # stays the frozen contract value. The metric records the model
    # that ACTUALLY ran — the staged closeout accepts env.model ∪
    # escalation_retry_models().
    attempt_model = str(env.get("_attempt_model") or env["model"])
    m["model"] = attempt_model
    oenv = dict(os.environ)
    oenv.update(arm_env(env))
    oenv["OPENCODE_CONFIG"] = str(rd / "opencode.json")
    cmd = ["opencode", "run", "--format", "json"]
    if opencode_is_v2():
        cmd.append("--standalone")
    else:
        cmd += ["--dir", str(project_dir)]
    cmd += ["--model", attempt_model,
            "--agent", agent_name(prof["id"]), prompt]
    rec = {"exit_code": None, "error": None}
    exec_cwd = project_dir
    if attempt_model == "litellm/agent-local":
        exec_cwd = instruction_free_cwd(project_dir, rd)
    watch_start = time.monotonic()
    try:
        r = run_profile_process(cmd, rd, timeout, oenv, observer=observer, cwd=str(exec_cwd))
        rec["exit_code"] = r.returncode
    except subprocess.TimeoutExpired:
        rec["exit_code"] = -2
        rec["error"] = f"timeout {timeout}s"
    watch_seconds = time.monotonic() - watch_start
    audit = audit_events(rd / "events.jsonl", env, prof) \
        if (rd / "events.jsonl").is_file() else {
            "tokens": {}, "tool_calls": [], "denials": [],
            "mutating_commands": [], "verifier_peeks": [],
            "write_attempts": []}
    scope_new = sorted(_git_status() - scope_before) \
        if not args.skip_scope else []
    if not args.skip_scope and head_before:
        try:
            hr2 = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                                 capture_output=True, text=True, timeout=15)
            head_after = hr2.stdout.strip() if hr2.returncode == 0 else ""
            if head_after and head_after != head_before:
                dr = subprocess.run(
                    ["git", "-C", str(REPO), "diff", "--name-only",
                     f"{head_before}..{head_after}"],
                    capture_output=True, text=True, timeout=30)
                if dr.returncode == 0:
                    committed = {ln.strip() for ln in dr.stdout.splitlines() if ln.strip()}
                    scope_new = sorted(set(scope_new) | committed)
        except Exception:
            pass
    # expected runner landings are not agent scope violations: the run
    # evidence dir and the declared artifact path (admitted in-scope by
    # check_envelope under the profile's artifact dirs); branch-code also
    # admits edits/commits inside envelope.allowed_paths.
    _artp = str((env.get("artifact") or {}).get("path") or "")
    _allowed = (list(env.get("allowed_paths") or [])
                if prof.get("id") == "branch-code"
                and env.get("task_class") == "branch_code" else [])
    scope_new = [p for p in scope_new
                 if not p.startswith("evals/opencode-lane/runs/")
                 and p != _artp
                 and not (_allowed and lane_gate._path_under(p, _allowed))]

    # artifact: message mode = agent's final text; file mode = declared
    # path must exist already (agent wrote it in-scope)
    art = env.get("artifact") or {}
    amode = (prof.get("artifact") or {}).get("mode", "message")
    afmt = (prof.get("artifact") or {}).get("format", "json")
    text = final_text(rd / "events.jsonl") \
        if (rd / "events.jsonl").is_file() else ""
    content = extract_artifact(text, afmt) if text else None
    landed = False
    if amode == "message" and content:
        content += "" if content.endswith("\n") else "\n"
        (rd / "artifact.out").write_text(content)
        dest = REPO / str(art.get("path") or "")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content)
        landed = True
    elif amode == "file":
        src = REPO / str(art.get("path") or "")
        if src.is_file():
            (rd / "artifact.out").write_text(src.read_text())
            landed = True
    verdict = _verify(rd, env) if landed else {
        "verdict": "fail", "checks": {"artifact landed": False}}
    if env.get("dispatch_card") and \
            env.get("dispatch_verify") == "host_snapshot":
        matched = artifact_matches_snapshot(rd)
        verdict.setdefault("checks", {})["artifact matches original host snapshot output"] = matched
        if not matched:
            verdict["verdict"] = "fail"
    (rd / "verdict.json").write_text(json.dumps(verdict, indent=1))

    tok = audit["tokens"]
    m["input_tokens"] = tok.get("input") or 0
    m["output_tokens"] = tok.get("output") or 0
    m["cache_read_tokens"] = tok.get("cache_read") or 0
    m["cache_write_tokens"] = tok.get("cache_write") or 0
    m["wall_s"] = round(time.time() - t0, 1)
    m["verifier_pass"] = verdict.get("verdict") == "pass"
    needs_independent = (env.get("verifier") or {}).get("type") == "independent_devin" and verdict.get("verdict") == "skipped"
    m["artifact_landed"] = landed
    den = len(audit["denials"]) + audit.get(
        "write_violations", len(audit["write_attempts"]))
    m["tool_denials"] = den
    esc = (env.get("escalation") or {})
    fr = classify_failure_reason(
        audit, scope_new, den, landed, rec["exit_code"],
        m["verifier_pass"])
    if fr == "unverified_exit" and needs_independent:
        fr = None
    m["failure_reason"] = fr
    if audit.get("provider_error"):
        m["provider_error"] = audit["provider_error"]
    pending_review = needs_independent and not fr
    if observer:
        print(json.dumps({"job": env["id"], "verdict": verdict.get("verdict"),
                          "failure_reason": fr, "run_dir": str(rd)}), flush=True)
        m.update(confirm_human_watch(observer, env["id"], watch_seconds))
    if pending_review:
        try:
            prepare_independent_review(rd, env, m)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            pending_review = False
            m.pop("pending_review_id", None)
            m.update(verification_status="failed", failure_reason="independent_review_preparation_error")
            fr = m["failure_reason"]
            print(json.dumps({"error": str(exc)}), flush=True)
    m["escalated"] = bool(
        fr and not m["verifier_pass"] and
        (attempt == max_attempts or fr not in RETRYABLE_FAILURES) and
        esc.get("on_fail") in ("manual", "devin", "retry_then_manual",
                               "retry_stronger"))
    lane_gate.record_metric(m)

    run = {"job": env["id"], "profile": prof["id"], "at": now_iso(),
           "model": attempt_model,
           "verification_status": "pending_independent" if pending_review else "complete",
           "admit": pre["lane"], "run_dir": str(rd), "attempt": attempt,
           "retry_hint": bool(env.get("_retry_hint")),
           "exit_code": rec["exit_code"], "error": rec["error"],
           "verdict": verdict.get("verdict"), "checks": verdict.get("checks"),
           "artifact_landed": landed, "denials": audit["denials"],
           "write_attempts": audit["write_attempts"],
           "write_violations": audit.get("write_violations"),
           "mutating": audit["mutating_commands"],
           "verifier_peeks": audit["verifier_peeks"],
           "provider_error": audit.get("provider_error"),
           "scope_violations": scope_new, "metric": m,
           "mcp_rendered": man.get("mcp_rendered")}
    (rd / "run.json").write_text(json.dumps(run, indent=1))
    # OPS-3873: a verified pass must not fail on tool_denial — denials
    # are recoverable fumbles the profile already blocked (still
    # recorded in run.json/metric/ledger for gate stats). Real contract
    # violations (mutating/scope/verifier-peek) still fail the run.
    ok = pending_review or (run["verdict"] == "pass" and
                            (not fr or fr == "tool_denial"))
    return run, 0 if ok else 1


def cmd_run(args):
    observer = (getattr(args, "human_observer", "") or "").strip()
    if observer and (args.unattended or not sys.stdin.isatty()):
        print(json.dumps({"error": "human observer requires --supervised and an interactive terminal"}))
        return 2
    env = lane_gate.load_envelope(Path(args.job))
    env.setdefault("unattended", args.unattended)
    if not args.unattended:
        env["unattended"] = False
    if getattr(args, "controller_heartbeat", False):
        job_id = str(env.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", job_id):
            print(json.dumps({"error": "invalid controller job identity"}))
            return 2
        lane_gate.state_dir().mkdir(parents=True, exist_ok=True)
        (lane_gate.state_dir() / f"heartbeat-{job_id}.json").write_text(
            json.dumps({"job": job_id, "at": now_iso(), "pid": os.getpid(), "source": "profile-controller"}))
    pre = run_preflight(env)
    if not pre["admit"]:
        m = _record_denial_metric(
            env, pre["reasons"],
            lane_stage=(pre.get("lane") or {}).get("stage"))
        print(json.dumps({"admit": False, "reasons": pre["reasons"],
                          "metric": m["job_id"]}, indent=1))
        return 2
    prof = pre["profile"]
    # OPS-1745: prove the model route resolves before spending a run.
    # A dead route recorded here is a wall_s=0 denial — routing
    # evidence, never stage evidence — instead of a burned attempt.
    probe = model_route_probe(env)
    if not probe.get("ok"):
        m = _record_denial_metric(
            env, [str(probe.get("error") or "preflight:fail")],
            lane_stage=(pre.get("lane") or {}).get("stage"))
        print(json.dumps({"admit": True, "preflight": probe,
                          "metric": m["job_id"]}, indent=1))
        return 2
    if observer:
        try:
            ready = input(f"Observer {observer}: type 'start {env['id']}' when ready to watch: ")
        except (EOFError, KeyboardInterrupt):
            ready = ""
        if ready.strip() != f"start {env['id']}":
            print(json.dumps({"error": "human watcher did not confirm readiness; no job executed"}))
            return 2
    # begin inflight + heartbeat (supervised stages demand a fresh one)
    lane_gate.inflight_dir().mkdir(parents=True, exist_ok=True)
    (lane_gate.inflight_dir() / f"{env['id']}.json").write_text(
        json.dumps({"job": env["id"], "at": now_iso(),
                    "pid": os.getpid()}))
    lane_gate.state_dir().mkdir(parents=True, exist_ok=True)
    (lane_gate.state_dir() / f"heartbeat-{env['id']}.json").write_text(
        json.dumps({"job": env["id"], "at": now_iso()}))

    # retry budget: envelope escalation.max_retries (ceiling-checked
    # against the profile at admission) — unattended runs only;
    # supervised single-attempt semantics are unchanged.
    budget = 0
    if env.get("unattended", True) and not observer:
        budget = min(int((env.get("escalation") or {})
                         .get("max_retries") or 0),
                     MAX_RUN_ATTEMPTS - 1)
    run, rc = None, 1
    esc = env.get("escalation") or {}
    tried_models = {str(env.get("model") or "")}
    for attempt in range(1, budget + 2):
        run, rc = _run_attempt(env, prof, pre, args, attempt, observer,
                               max_attempts=budget + 1)
        fr = (run.get("metric") or {}).get("failure_reason")
        if rc == 0 or fr not in RETRYABLE_FAILURES or \
                attempt == budget + 1:
            break
        # the schema-retry hint is a deterministic prompt block — the
        # staged closeout re-derives it from the frozen envelope, so it
        # stays inside the admission contract
        env["_retry_hint"] = True
        env.pop("_attempt_model", None)
        # on_fail=retry_stronger: artifact-contract failures re-roll on
        # the next-cheapest stronger allowed model (bounded by the same
        # max_retries budget — the envelope plan caps it at 1). The
        # route probe re-runs on the candidate so a dead stronger route
        # can't burn the single retry slot.
        if esc.get("on_fail") == "retry_stronger" and \
                fr in RETRY_STRONGER_REASONS:
            nxt = _retry_escalation_model(env, prof, tried_models)
            if nxt:
                # a probe-dead candidate is still "tried" — the next
                # retry steps to the following stronger model rather
                # than re-probing the same dead route
                tried_models.add(nxt)
                if model_route_probe(
                        dict(env, model=nxt)).get("ok"):
                    env["_attempt_model"] = nxt
    f = lane_gate.inflight_dir() / f"{env['id']}.json"
    if f.is_file():
        f.unlink()
    st = lane_gate.load_stage()
    st.setdefault("jobs_completed", {})
    # OPS-2626: envelope stage is a floor — the lane's CURRENT stage
    # (admit decision) owns the quota counter, not env["stage"].
    # Only executed runs consume quota: provider/routing deaths
    # (zero-token infra failures, e.g. a budget-capped litellm key)
    # are excluded from review evidence by lane_gate._executed and
    # must not burn the stage's job quota either (2026-12-19: five
    # ADA-key budget-422 deaths consumed the entire S2 quota).
    cur = (pre.get("lane") or {}).get("stage") or env["stage"]
    metric = (run or {}).get("metric") or {}
    if lane_gate._executed(metric):
        st["jobs_completed"][cur] = st["jobs_completed"].get(cur, 0) + 1
    lane_gate.save_stage(st)

    print(json.dumps({**{k: run[k] for k in
                         ("job", "profile", "verdict", "verification_status", "artifact_landed",
                          "denials", "mutating", "verifier_peeks",
                          "scope_violations", "run_dir", "attempt")},
                      "attempts_used": run["attempt"]}, indent=1))
    return rc


# -------------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list")
    sp = sub.add_parser("lint")
    sp.add_argument("profile", nargs="?", default="all")

    for name in ("check", "render"):
        sp = sub.add_parser(name)
        sp.add_argument("job")
        if name == "render":
            sp.add_argument("--out", required=True)

    sp = sub.add_parser("run")
    sp.add_argument("job")
    sp.add_argument("--controller-heartbeat", action="store_true")
    sp.add_argument("--supervised", dest="unattended",
                    action="store_false", default=True,
                    help="mark the run supervised (unattended:false "
                         "profiles still refuse)")
    sp.add_argument("--human-observer", default="",
                    help="named human watcher; requires --supervised, a terminal, and end-of-run attestation")
    sp.add_argument("--skip-scope", action="store_true",
                    help="skip before/after git-status scope diff")

    sp = sub.add_parser("preflight")
    sp.add_argument("job")

    sp = sub.add_parser("models-sweep")
    sp.add_argument("--timeout", type=int, default=20)

    sp = sub.add_parser("finalize-review")
    sp.add_argument("run_dir")
    sp.add_argument("--review", required=True)

    sp = sub.add_parser("classify")
    sp.add_argument("path")
    sp.add_argument("kind")
    sp.add_argument("--profile", default="storage-dryrun")

    args = ap.parse_args()

    if args.cmd == "list":
        out = []
        for pid in list_profiles():
            p = load_profile(pid)
            out.append({"id": pid, "status": p.get("status"),
                        "unattended": p.get("unattended"),
                        "stages": p.get("stages"),
                        "classes": p.get("task_classes"),
                        "lint": lint_profile(p)})
        print(json.dumps(out, indent=1))
        return 0
    if args.cmd == "lint":
        pids = list_profiles() if args.profile == "all" \
            else [args.profile]
        bad = {}
        for pid in pids:
            errs = lint_profile(load_profile(pid))
            if errs:
                bad[pid] = errs
        print(json.dumps({"ok": not bad, "errors": bad,
                          "profiles": pids}, indent=1))
        return 0 if not bad else 1
    if args.cmd == "check":
        env = lane_gate.load_envelope(Path(args.job))
        prof = load_profile(env.get("profile") or "")
        print(json.dumps({"ok": not check_envelope(env, prof),
                          "reasons": check_envelope(env, prof)},
                         indent=1))
        return 0 if not check_envelope(env, prof) else 1
    if args.cmd == "render":
        env = lane_gate.load_envelope(Path(args.job))
        prof = load_profile(env.get("profile") or "")
        reasons = check_envelope(env, prof)
        if reasons:
            print(json.dumps({"error": "envelope fails profile check",
                              "reasons": reasons}, indent=1))
            return 1
        man = render_bundle(env, prof, Path(args.out))
        print(json.dumps(man, indent=1))
        return 0
    if args.cmd == "preflight":
        env = lane_gate.load_envelope(Path(args.job))
        pre = run_preflight(env)
        out = {"admit": pre["admit"], "admit_reasons": pre["reasons"],
               "model_probe": model_route_probe(env)}
        print(json.dumps(out, indent=1))
        return 0 if out["model_probe"].get("ok") else 1
    if args.cmd == "models-sweep":
        out = models_sweep(timeout=args.timeout)
        print(json.dumps(out, indent=1))
        return 0 if out["ok"] else 1
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "finalize-review":
        result = finalize_independent_review(Path(args.run_dir), Path(args.review))
        print(json.dumps(result, indent=1))
        return 1 if "error" in result else 0
    if args.cmd == "classify":
        prof = load_profile(args.profile)
        print(json.dumps({"path": args.path, "kind": args.kind,
                          **classify_candidate(
                              args.path, args.kind,
                              prof.get("policy") or {})}, indent=1))
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
