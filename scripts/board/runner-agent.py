#!/usr/bin/env python3
"""runner-agent — remote kanban executor.

Runs oneshot (timer-driven, e.g. every 60s) on any tailnet host. Each
pass:
  1. poll claimed tasks (state.json: card_id -> unit) — when the systemd
     unit leaves active state, collect exit status + journal tail and
     POST /action {do:finish, host, ok, result}
  2. if under cap, GET /cards and claim queued cards matching this host:
     - action.host absent or == RUNNER_HOST
     - action.runner absent
     - every action.labels[] entry is in RUNNER_LABELS
     - an executor exists for action.type
     Claimable cards drain in the shared priority order
     (dispatch_repos.claim_sort_key — card dispatch-priority-order):
     starved (>=RUNNER_STARVE_HOURS old) first, then priority
     high > medium > absent > low, then oldest `updated`. A host whose
     chaba checkout can't resolve dispatch_repos falls back to API
     order — the queue still drains (fleet-health flags that host).
  3. POST /action {do:claim, host} (atomic first-wins under the api
     flock), then start the task under systemd-run and record the unit.

Task types (card `action` block):
  dispatch   (default) — `devin-dispatch start <repo> <spec+rails>`;
             needs the devin CLI + repos.conf on this host.
  container  — `podman run --rm <env> <image> <cmd...>` under
             systemd-run; card supplies action.container:
             {image, cmd (str|list), env: {K: V}, pull: missing|always}
  script     — sync a git repo to a local scratch clone and run a shell
             command in it under systemd-run; card supplies
             action.script: {cmd (str|list), repo (default "chaba"),
             repo_url (override), ref (default master), workdir,
             env: {K: V}, timeout (RuntimeMaxSec, default 1800)}.
             Repo lands in <state>/repos/<name> (clone --depth 50,
             fetch+reset on each claim — always origin-fresh, host's
             own clone so local edits there are disposable).

Env:
  RUNNER_API     board api base — default the tailnet serve route on the
                 canonical writer host (idc03) so the same value works on
                 every host
  RUNNER_HOST    hostname claim identity (default: uname nodename)
  RUNNER_CAP     max concurrent LOCAL-executor claims (default 2) —
                 devin/opencode/claude/script/container lanes that do
                 real work on this host
  RUNNER_REMOTE_CAP  max concurrent REMOTE-executor claims (default 6)
                 — executors in RUNNER_REMOTE_EXECUTORS (default
                 jules,nlm_batch,kk_mac_local) hold a claim slot while
                 the actual work waits on a remote service (~zero local
                 load), so they count separately: a host holds
                 RUNNER_CAP local + RUNNER_REMOTE_CAP remote claims
                 concurrently (runner-per-executor-caps, OPS-1284).
                 0 disables remote claims.
  RUNNER_REMOTE_MAX_LOAD_PC  optional per-core load ceiling for the
                 remote class (default 0 = load-independent — remote
                 claims are exempt from RUNNER_MAX_LOAD_PC like the
                 OPS-1182 script split, still bounded by their own
                 lane quotas e.g. JULES_LANE_DAILY_CAP)
  RUNNER_REMOTE_EXECUTORS  comma-separated executor names counted
                 against RUNNER_REMOTE_CAP (default
                 jules,nlm_batch,kk_mac_local)
  RUNNER_MAX_LOAD_PC  stop claiming when 5-min load per core exceeds
                 this (default 1.0; 0 disables — protects the host and
                 yields the queue to idle runners). Heavyweight
                 (local) claims defer here; script claims use
                 RUNNER_SCRIPT_MAX_LOAD_PC and remote-executor claims
                 use RUNNER_REMOTE_MAX_LOAD_PC instead.
  RUNNER_LABELS  comma-separated capability labels (e.g. "gpu,ssd";
                 "desktop" marks an interactive host and arms the
                 guards below; "push:<repo>" declares push credentials
                 for that dispatch repo — see RUNNER_PUSH_GUARD)
  RUNNER_PUSH_GUARD   0 disables the push-credential claim guard
                 (runner-push-cred-gap): a dispatch card is only
                 claimable when this host can actually push the card's
                 repo — `push:<repo>` label fast-path, else a live
                 `git push --dry-run` probe against the host checkout
                 (a git@ remote is no proof — the 2026-10-14 ADA-0673
                 failure was a chaba-only deploy key on an ssh-looking
                 ada-voice clone). Cards this host can't push stay
                 queued for a host that can, with a debounced comms
                 note.
  RUNNER_PUSH_PROBE_TTL  probe-cache seconds (default 300)
  RUNNER_STATE   state dir (default ~/.local/share/runner-agent)
  RUNNER_STARVE_HOURS  queued-card age that outranks fresh higher-
                 priority cards (default 12; 0 disables — priority is a
                 bias, not a ban)
  RUNNER_RETRY_MAX   consecutive per-card failures before this host
                 stops claiming the card (default 3; 0 disables the
                 whole retry gate). Re-arm is a deliberate act — the
                 retry/queue verbs leave a comms marker that forgives
                 the ledger. Producer re-arms ('re-spawned from
                 report page', sentinel re-opens) do NOT forgive.
  RUNNER_RETRY_BACKOFF_S  first backoff after a failure (default
                 1800 — the Nov 8-9 flood re-dispatched every
                 ~15-30min; 30m+ breaks that cadence)
  RUNNER_RETRY_BACKOFF_MAX_S  backoff ceiling (default 21600)
  RUNNER_RETRY_TTL_S   ledger entries idle this long are dropped
                 (default 30d — a stale fail must not shadow a card
                 re-queued months later)
  RUNNER_RATELIMIT_COOLDOWN_S  hold ALL new claims this long after a
                 finished unit's output shows a provider rate-limit
                 signature (default 1800). The lane model is shared —
                 re-claiming into a 429 burns card attempts across the
                 whole queue, not just the card that hit it.
  RUNNER_WT_SWEEP_S    stale dispatch-worktree sweep interval —
                 wt_sweep_pass runs dispatch-wt-sweep.py --apply once
                 per interval (default 86400 = daily; 0 disables).
                 The reaper keeps failed-run trees for
                 RUNNER_WT_SWEEP_DAYS (default 3) and only removes
                 ones whose task evidence is captured and no
                 devin-task-<tid> unit is live. DISPATCH_WT_SWEEP=0
                 disables inside the sweep itself.

Interactive-host guards (card omen-gpu-display-wedge — on when the host
carries the "desktop" label, or forced via RUNNER_TASK_LIMITS /
RUNNER_GPU_WATCHDOG = 1; =0 force-off):
  - task units run deprioritized + capped so benches can't starve the
    desktop: Nice/IOSchedulingClass (ionice) + CPUQuota/CPUWeight/
    MemoryMax/IOWeight on the systemd-run argv for container/script
    units; dispatch units get the same via DISPATCH_UNIT_PROPS
    (devin-dispatch splices it into its own systemd-run) plus a
    post-start set-property/renice pass covering stale dispatchers.
  - gpu-labeled cards get a VRAM pre-flight BEFORE claiming: free VRAM
    (nvidia-smi) must cover max(card need, host floor). Card need:
    action.gpu.min_free_mb (bare int or action.min_vram_mb also read).
    Shortfall defers the claim with a debounced comms note; a need that
    exceeds total VRAM is refused (fix the spec — it can never fit).
  - presentation watchdog: each pass while a gpu task runs, a
    GetVSyncParametersIfAvailable journal/Xorg-log flood (the wedge
    signature) or a hung `xrandr --verbose` deprioritizes the unit
    (strike 1) then SIGSTOPs it (strike >=2); sustained healthy probes
    SIGCONT it. Manual unstick stays `chvt 3; sleep 2; chvt 2`.

  RUNNER_TASK_LIMITS     auto|0|1 — task unit caps (default auto)
  RUNNER_TASK_NICE       nice for task units (default 10)
  RUNNER_TASK_CPU_QUOTA  e.g. "600%" (default: 75% of online CPUs)
  RUNNER_TASK_MEM_MAX    e.g. "12G" (default: 75% of MemTotal)
  RUNNER_TASK_CPU_WEIGHT / RUNNER_TASK_IO_WEIGHT (default 50)
  RUNNER_TASK_IO_CLASS   ionice class: idle|best-effort|realtime|none
                         (default best-effort)
  RUNNER_TASK_IO_PRIO    ionice priority 0-7 (default 6)
  RUNNER_GPU_MIN_FREE_MB host floor for gpu cards (default 512)
  RUNNER_GPU_WATCHDOG    auto|0|1 — presentation watchdog (default auto)
  RUNNER_WATCHDOG_CPU_QUOTA / RUNNER_WATCHDOG_NICE — stall throttle
                         (default "30%" / 19)
  RUNNER_WATCHDOG_PAUSE_STRIKES / RUNNER_WATCHDOG_RESUME_HEALTHY —
                         strike/resume hysteresis (default 2 / 2)
  RUNNER_VSYNC_FLOOD_MIN stall-signature hits per ~2min log window that
                         count as a flood (default 150)
  RUNNER_XRANDR_TIMEOUT  xrandr probe timeout s (default 8)

Task runtime (card kk-mac-launchd-runner-port — kk-mac approved for
full fleet use 2026-10-30):
  RUNNER_TASK_RUNTIME  auto|systemd|launchd — which executor serves
                         task units (default auto: darwin->launchd,
                         else systemd when systemctl exists)
  RUNNER_LAUNCHD_DOMAIN  gui|user — the launchd domain task jobs
                         register in (default gui/<uid>, needs the
                         runner user logged in; "user" is the headless
                         domain)
  The launchd path is the systemd-run equivalent: every task —
  devin-task-* and runner-* alike — becomes a gui/<uid>/<unit> job
  bootstrapped from a generated plist + bash wrapper under
  RUNNER_STATE/launchd/ (deliberately NOT ~/Library/LaunchAgents —
  login-scanned agents would re-run finished tasks). The wrapper
  supplies what launchd lacks next to systemd-run: a pgrp watchdog
  for the wall-clock bound (no RuntimeMaxSec), a recorded payload
  pgrp for renice/signals, an EXIT trap so a bootout drops the whole
  tree (launchd kills the leader only), and it always writes the exit
  code to RUNNER_STATE/exit/<unit>.code — `launchctl print`'s
  `last exit code` drops with the job record, the same loss class as
  --collect (OPS-1181). collect() keeps the systemd evidence
  precedence: task-dir exit_code (devin-task-*) > .code file >
  registered-job `last exit code` > unproven (never ok). Payloads are
  authored once in systemd ExecStart form (`$$` = literal `$`); the
  launchd seam strips one escape layer. Resource limits map to
  Nice/ProcessType=Background/LowPriorityIO in the plist plus
  `ulimit -v` in the wrapper (no cgroup v2 — CPUQuota/MemoryMax have
  no direct equivalent). Logs redirect to
  RUNNER_STATE/logs/<unit>.log; `log show --predicate 'process ==
  "runner-agent"'` stays available as a second surface. The overload
  gate reads `sysctl vm.loadavg` on darwin. devin-dispatch itself
  stays systemd-only (its port is a separate job) — a launchd runner
  serves executor=opencode|script|container|nlm_batch|
  kk_mac_local and the opencode lane route, while plain devin cards
  wait for a Linux runner.

State is just unit names — a restart re-polls systemctl, so an agent
crash loses at most bookkeeping, not running work. All API calls are
idempotent-ish: finish on a card that was moved/reset returns 400 and
the state entry is dropped on the next pass ("not running" errors are
treated as terminal for the entry).

Close-out (card dispatch-auto-merge): a dispatch claim that finishes ok
runs dispatch_repos.close_out locally BEFORE reporting finish — commit
leftover worktree files as a checkpoint, push the session branch to
origin (always — work left local-only strands), gate on the card's
expected_goals, then merge --no-ff into origin/<default_branch>. The
merge outcome rides the finish body (verified flag) and lands in comms;
conflicts or failed goals leave the card in review for a human.
KANBAN_AUTOMERGE=0 disables. dispatch_repos.py is imported from a local
chaba checkout (this agent deploys as a single file).

Worktree GC (card dispatch-worktree-gc): when the close-out result
leaves a session worktree whose head is provably on origin, the
worktree+branch are removed locally (dr.gc_session — never dirty trees,
never unmerged branches; KANBAN_WTGC=0 disables). Merge-sweep runs the
same cleanup on this host over ssh when it salvaged the merge from
dell's side. The lane START side has the mirror problem
(opencode-retry-stale-worktree): a held/failed lane run leaves
dispatch-wt-<tid> behind and the tid is stable across retries, so
_stale_worktree_gate reaps the tree when the previous attempt is
provably over (taskdir exit_code/verdict.json, or a dead lane-family
run) and defers while a devin-task-<tid> unit is live or the tree
can't be attributed — the prior run's evidence stays in the taskdir.
"""

import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get(
    "RUNNER_API",
    "https://idc03.taila0626a.ts.net:10000").rstrip("/")
# dispatch_repos.board_api_base() reads BOARD_API/RUNNER_API — export the
# resolved base so the close-out patch-relay posts to the same api.
os.environ.setdefault("BOARD_API", API)


def _canon_host(name) -> str:
    """Canonical host key — SSOT/card pins use `tony_omen` while
    nodename/RUNNER_HOST use `tony-omen`; compare in one form."""
    return str(name or "").strip().lower().replace("-", "_")


HOST = os.environ.get("RUNNER_HOST") or os.uname().nodename
HOST_KEY = _canon_host(HOST)


def _pin_soft(card: dict) -> bool:
    """Mirror of dispatch_repos.pin_is_soft (fleet-soft-host-pin):
    action.pin_soft is stamped at queue time only for spec-derived
    'Runs on: <host>' pins with no host-local data signal — a
    convenience pin any capable host may serve when the pinned host
    can't. lane_envelope cards keep absolute pins (pool membership is
    a contract, not a preference)."""
    a = _act(card)
    return (a.get("pin_soft") is True
            and not isinstance(a.get("lane_envelope"), dict)
            and bool(str(a.get("target_host") or "").strip()))


def _host_key() -> str:
    """Call-time canonical host key — reads the (stubbable) module HOST
    rather than the import-time HOST_KEY constant so tests and
    RUNNER_HOST overrides stay consistent."""
    return _canon_host(HOST)


def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _ensure_act(card: dict) -> dict:
    """Write-path twin of _act: materializes action as a dict (scalar
    marker replaced) so mutations persist."""
    a = _act(card)
    if a is not card.get("action"):
        card["action"] = a
    return a
CAP = int(os.environ.get("RUNNER_CAP", "2"))
MAX_LOAD_PC = float(os.environ.get("RUNNER_MAX_LOAD_PC", "1.0"))
# OPS-1182: script-type claims are near-free (a 2s probe) and should not
# starve behind the heavyweight cap — they claim under a separate higher
# ceiling while dispatch/container claims still defer.
SCRIPT_MAX_LOAD_PC = float(
    os.environ.get("RUNNER_SCRIPT_MAX_LOAD_PC", "2.0"))
# OPS-1284 / runner-per-executor-caps: remote-async executors hold a
# claim slot while doing ~zero local work (jules waited ~1h Google-side,
# nlm_batch polls NotebookLM, kk_mac_local waits on the KK-Mac) — under
# one shared RUNNER_CAP, 3/3 jules claims meant zero local dispatch
# capacity. They now count against RUNNER_REMOTE_CAP separately and are
# exempt from the RUNNER_MAX_LOAD_PC claim gate (the OPS-1182
# RUNNER_SCRIPT_MAX_LOAD_PC pattern, applied per class). jules stays in
# the default set for contract completeness — the lane is retired and a
# stale pin fails closed at claimable() long before this matters.
REMOTE_CAP = int(os.environ.get("RUNNER_REMOTE_CAP", "6"))
REMOTE_MAX_LOAD_PC = float(
    os.environ.get("RUNNER_REMOTE_MAX_LOAD_PC", "0"))
REMOTE_EXECUTORS = {x.strip() for x in os.environ.get(
    "RUNNER_REMOTE_EXECUTORS",
    "jules,nlm_batch,kk_mac_local").split(",") if x.strip()}
LABELS = {x.strip() for x in os.environ.get("RUNNER_LABELS", "").split(",")
          if x.strip()}
STATE_DIR = Path(os.environ.get(
    "RUNNER_STATE", str(Path.home() / ".local/share/runner-agent")))
STATE_FILE = STATE_DIR / "state.json"
READY_REPORT = STATE_DIR / "ready-verdicts.json"
# /ready reports are debounced by payload hash; a forced refresh every
# READY_FORCE_S keeps 'stale' detection honest on quiet boards.
READY_FORCE_S = int(os.environ.get("RUNNER_READY_FORCE_S", "900"))
# Starvation guard for the shared claim order (dispatch_repos).
STARVE_HOURS = float(os.environ.get("RUNNER_STARVE_HOURS", "12"))
DISPATCH = os.environ.get(
    "DEVIN_DISPATCH", str(Path.home() / ".local/bin/devin-dispatch"))
CLAUDE_DISPATCH = os.environ.get(
    "CLAUDE_DISPATCH", str(Path.home() / ".local/bin/claude-dispatch"))
AGY_DISPATCH = os.environ.get(
    "AGY_DISPATCH", str(Path.home() / ".local/bin/agy-dispatch"))

# --- ADA-0024: dispatch job-lifecycle parity -------------------------
# The board runner is the ada-ocb pane's remote executor. Devin-console
# jobs emit a job/<id> doc into the shared MDDB bank so Ada's devin_pending
# can surface them by voice and the Report Dispatch layer can render them.
# The runner never had that emitter, nor a needs-input terminal state:
# a task that stopped to ask Tony was either reported as a crash (retry
# burn / auto-requeue) or vanished from the ledger. These knobs add an
# ADVISORY lifecycle layer — every write is best-effort and warn-only,
# so a dead MDDB/board-api can never stop claim or finish (the unattended
# lane standard: advisory components degrade, never block).
JOB_LIFECYCLE_ON = os.environ.get("RUNNER_JOB_LIFECYCLE", "1") != "0"
DISPATCH_JOB_MDDB = os.environ.get(
    "DISPATCH_JOB_MDDB_URL",
    "http://100.102.134.91:11023/v1").rstrip("/")
DISPATCH_JOB_COLLECTION = os.environ.get(
    "DISPATCH_JOBS_COLLECTION", "ada-ha-bank-devin-handoff")
NEEDS_INPUT_EXIT = 42
NEEDS_INPUT_MARK = "NEEDS-INPUT:"

# Lane -> cheapest model (jev-pilot Phase 2). Mirrors kanban-dispatch.
# Executor-aware split (devin-executor-model-routing, DEV-0958):
# LANE_MODELS ids are LiteLLM-proxy aliases — they resolve ONLY on the
# opencode executor; DEVIN_LANE_MODELS holds the devin-native ids
# `devin --model` accepts (every entry MUST appear in `devin models
# list` — devin-dispatch.sh's preflight re-validates at launch).
# paid_frontier has no devin pick: the paid route requires explicit
# budget approval, so the lane keeps the devin default rather than
# silently mapping to a billable model. Keep both tables in lockstep
# with dispatch_repos.
LANE_MODELS = {
    # OPS-1363 2026-11-26: free_lane offloaded to the $0 agent-local
    # alias (S1 gate PASS 16/16, $0.00) — mirrors dispatch_repos.
    # Was litellm/gemini-3.5-flash-lite; before that or-claude-fable-5.1
    # (never deployed — OPS-1021). The queue-staged lane_envelope's
    # model must equal this pick (prepare_profile_dispatch compares).
    "free_lane": "litellm/agent-local",
    # was litellm/gemini-2.5-flash — repointed 2026-12-01 off the
    # retired 2.5 family (ssot.llm-gateway.yml: DEAD upstream
    # 2026-10-11, route only 200s via fallback and is not in
    # STRONG_MODELS). or-claude-fable-5.1 is now deployed on the
    # gateway (the OPS-1021 gap is stale), in STRONG_MODELS, and
    # allowed by branch-code-supervised-pilot — mirrors
    # dispatch_repos.
    "paid_frontier": "litellm/or-claude-fable-5.1",
}
DEVIN_LANE_MODELS = {
    "free_lane": "swe-2-flash-medium",
}
OPENCODE_LANES = os.environ.get("OPENCODE_LANES", "0") == "1"


def _staged_lane_hosts() -> set:
    """Canon host keys allowed to serve a staged lane_envelope —
    mirrors dispatch_repos.staged_lane_hosts (KNB-2727 /
    opencode-lane-generalize-staged-dispatch): the queue-time staging
    window is a POOL, not a single host — idc02 + con01 serving at S3,
    mn01 + tony-omen added 2026-12-28 (OPS-3530), tony-dell added
    2026-12-29 (operator fast-track S0->S3).
    OPENCODE_STAGED_LANE_HOSTS (comma-separated) overrides the
    compiled pool so rollback to idc02-only is env-only."""
    raw = os.environ.get("OPENCODE_STAGED_LANE_HOSTS", "")
    hosts = {_canon_host(h) for h in raw.split(",") if str(h).strip()}
    # canon the compiled defaults too — probes (_host_key, envelope
    # target_host) are always canon form, so raw hyphenated ids made
    # tony-dell/tony-omen/tony-macbook unmatchable on hosts without the
    # staged-lane-pool.conf env override (mirrors dispatch_repos fix).
    return hosts or {_canon_host(h) for h in
                     ("idc02", "con01", "mn01", "tony-omen",
                      "tony-dell", "tony-macbook", "idc03")}


# claude executor gate (claude-dispatch lane, 2026-11-18 eval):
# CLAUDE_LANES=1 marks a host that can serve executor=claude cards —
# needs ~/.local/bin/claude-dispatch + an authed claude install.
# Off by default until the pilot cards prove out (eval: sonnet lane was
# best tokens-per-verified-fix on runner-dispatch-no-timeout).
CLAUDE_LANES = os.environ.get("CLAUDE_LANES", "0") == "1"
# antigravity executor gate (agy-dispatch sibling lane):
# AGY_LANES=1 marks a host that can serve executor=antigravity cards —
# needs ~/.local/bin/agy-dispatch + an installed `agy` CLI + auth
# (GEMINI_API_KEY file in api_key mode, or cached login in account mode).
AGY_LANES = os.environ.get("AGY_LANES", "0") == "1"
# lane -> task-scoped opencode profile (opencode-task-agent-profiles).
# The generic build agent is NEVER an unattended executor: a lane only
# reaches opencode when a profile resolves (action.profile wins, else
# this map). Unmapped lanes keep the devin path. free_lane = cheap
# single-step chores -> ops-readonly (read-only reports only; write-
# needing work stays on devin). branch-code is deliberately unmapped —
# it is disabled until its own card enables it.
LANE_PROFILES = {
    "free_lane": "ops-readonly",
    # OPS-2555 mirror of dispatch_repos.LANE_PROFILES — billable
    # report lane, explicit action.lane=paid_frontier pin +
    # action.paid_approved only; never auto-classified.
    "paid_frontier": "paid-frontier-report",
}
# Executor contract (opencode-explicit-executor-routing). Mirrors
# dispatch_repos.EXECUTORS — kept local because this file deploys as a
# single file and may run where dispatch_repos isn't importable.
EXECUTORS = {"opencode", "devin", "script", "manual", "kk_mac_local",
            "nlm_batch", "claude", "antigravity", "hermes"}
# kk_mac_local executor contract (kk-mac-jev-adapter-integration):
# bounded read-only LLM lane on KKs-Mac-Studio. Try-first, not strict —
# the admitted task classes mirror kk_mac_llm.ALLOWED_TASKS; a card the
# lane can't serve falls back to the next lane under the same claim.
# KK_MAC_LANES=1 marks this host as able to serve it — off by default
# until the supervised live dispatch passes.
KK_MAC_LANES = os.environ.get("KK_MAC_LANES", "0") == "1"
# mirrors kk_mac_llm.ALLOWED_TASKS — operator_brief/safe_route held
# unadmitted pending re-eval (card kk-mac-admitted-classes-narrow)
KK_MAC_TASK_CLASSES = {
    "summary", "structured_extract"}
KK_MAC_FALLBACK = "__kk_mac_fallback__"
# claude auto-route contract (auto-route-bounded-card-classes-to-execu,
# PR #187 follow-up): bounded card classes self-route to
# executor=claude at queue/claim time. Mirrors
# dispatch_repos.CLAUDE_TASK_CLASSES — admission lives in the
# classifier (dr.claude_route); the set is the contract check for a
# pin this host is asked to serve.
CLAUDE_TASK_CLASSES = {
    "verify_only", "repo_fix", "report_triage"}
# nlm_batch executor (OPS-1048 finding #3): NotebookLM batch lane on
# Google AI Pro quota (500 notebooks / 500 chats-day / 20 audio-day).
# NLM_LANES=1 on hosts with `nlm` installed + authed profile
# (~/.local/bin/nlm + ~/.notebooklm). Output is an artifact file — no
# repo write, no push creds, so push_capable() does not gate it.
NLM_LANES = os.environ.get("NLM_LANES", "0") == "1"
# hermes executor (OPS-1477 shadow pilot v2 18/18, 2026-12-29):
# bounded non-git Hermes Agent runner for R0/R1 MCP tasks. Disabled by
# default; HERMES_LIVE_UPSERT=0 defaults the runner to shadow-only.
HERMES_LANES = os.environ.get("HERMES_LANES", "0") == "1"
HERMES_BIN = Path(os.environ.get("HERMES_BIN",
                                 str(Path.home() / ".local/bin/hermes")))
# mirrors dispatch_repos.HERMES_TASK_CLASSES — lesson_polish is the
# original MCP-tool class; summary/structured_extract are the bounded
# zero-toolset text classes admitted by
# hermes-lane-expansion-eval-admit-bounded-e4923a.
HERMES_TASK_CLASSES = {
    "lesson_polish", "summary", "structured_extract"}
HERMES_BOUNDED_TASK_CLASSES = {"summary", "structured_extract"}
# repo-relative roots a bounded hermes artifact may mirror under —
# mirrors hermes_lesson_polish_runner.BOUNDED_ARTIFACT_ROOTS.
HERMES_ARTIFACT_ROOTS = ("evals/hermes-lane/out/",
                         "evals/kk-mac-lane/out/",
                         "reports/", "docs/reports/")
HERMES_MAX_PROMPT_CHARS = 6000
NLM_BIN = Path(os.environ.get("NLM_BIN",
                              str(Path.home() / ".local/bin/nlm")))
NLM_PROFILE = Path.home() / ".notebooklm"


def card_profile(card: dict) -> str:
    """Declared OpenCode profile: action.agent_profile (contract name)
    wins; action.profile is the pre-contract alias."""
    a = _act(card)
    return str(a.get("agent_profile") or a.get("profile") or "").strip()


def model_provider(model: str) -> str:
    """'litellm/x' -> 'litellm'; a bare model id -> 'devin'."""
    m = (model or "").strip()
    if not m:
        return ""
    return m.split("/", 1)[0] if "/" in m else "devin"


def model_valid_for_executor(model: str, executor: str) -> bool:
    """Mirror of dispatch_repos.model_valid_for_executor — kept local
    because this file deploys standalone (may run where dispatch_repos
    isn't importable). Provider/executor namespaces must match
    (dispatch-model-pick-executor-mismatch 2026-11-08 +
    devin-executor-model-routing 2026-11-24): the devin CLI accepts
    only its own bare ids — a 'litellm/...' pick exits 'Unknown model';
    opencode takes provider/model ids. `executor` is the RESOLVED
    executor; '' resolves to devin. Empty model = the executor
    default, always valid."""
    m = (model or "").strip()
    if not m:
        return True
    if (executor or "devin") == "opencode":
        return "/" in m
    return model_provider(m) == "devin"


def _profile_lane_model(prof: dict, lane: str) -> str:
    """profile.yml model.default_for_lane — a per-lane model pick that
    outranks the lane table (opencode-lane-profile-model-routing): a
    profile whose lane-table model is too weak for its artifact
    contract (doc-draft on free_lane: agent-local -> missing_artifact)
    declares the stronger lane pick here instead of making every card
    pin action.model. Accepts a {lane: model} map or a bare model id
    applying to every lane. Mirror of dispatch_repos._profile_lane_model —
    keep the two in lockstep."""
    dl = ((prof or {}).get("model") or {}).get("default_for_lane")
    if isinstance(dl, dict):
        return str(dl.get(lane) or "").strip()
    return str(dl or "").strip()


def lane_model(lane: str, executor: str) -> str:
    """Mirror of dispatch_repos.lane_model — lane pick constrained to
    the executor's model namespace ('' = no pick, executor default
    applies). opencode gets LANE_MODELS (litellm ids); devin gets
    DEVIN_LANE_MODELS (devin-native ids — free_lane only;
    paid_frontier stays gated on explicit budget approval)."""
    ex = executor or "devin"
    if ex == "opencode":
        return LANE_MODELS.get(lane or "", "")
    if ex == "devin":
        return DEVIN_LANE_MODELS.get(lane or "", "")
    return ""


LANE_KW = {
    # Keep in lockstep with dispatch_repos.LANE_KW — this vendored copy
    # runs on remote hosts where dispatch_repos is absent, and
    # tests/board/test_codemod_lane_gate.py asserts the two dicts are
    # identical. Bare "spend" removed 2026-11-17
    # (dispatch-lane-classifier-spend-false-manual): context-free spend
    # mentions in spec bodies forced manual. Word-boundary matching +
    # research-tag exemption since ops-loop-closure-batch FIX 3 /
    # OPS-2691 — see dispatch_repos for the rationale.
    "manual": ["hardware", "buy", "usb cam", "camera", "cameras",
               "physical", "spend money", "paid compute", "real spend",
               "costs money", "order the", "blocked on tony", "rotation",
               "rekey", "lease teardown", "sudo-gated",
               "restore.*macbook", "enroll.*macbook",
               "macbook.*restore", "macbook.*enroll"],
    # codemod = deterministic pattern change, known transform, no
    # judgment (OPS-0028, 2026-11-20). Entries are TITLE-scoped
    # word-boundary matches — 'lock' no longer substring-hits
    # block/clock/unlock (ADA-1285 routed codemod on "tools block" in
    # its spec). Bare 'config'/'lock'/'script'/'raise ' dropped or
    # qualified: any spec discussing a script or config matched.
    # "codemod_body" holds the strong multi-word phrases that may also
    # match the spec body; classify_lane picks codemod only on a title
    # hit OR >=2 distinct hits — a lone body mention is context, not a
    # known transform.
    "codemod": ["retire", "remove", "bump", "deprecate", "purge",
                "cap", "flag", "inject", "drift", "parallelism",
                "raise", "schedule", "recurring", "change the"],
    "codemod_body": ["delete old", "copies task tests", "nest job"],
    # DEV-0045 reroute: lockstep with dispatch_repos.LANE_KW (host
    # keyword removed — see the rationale there).
    "devin": ["shims", "wiring", "multi-repo", "backfill*", "re-embed*",
              "roster*", "protocol*", "provision*", "feature*",
              "automation*", "experiment*", "pipeline*",
              "end-to-end", "quadlet*", "warm standby", "repoint*",
              "failing", "dep fix", "dependency"],
    # free_lane/devin entries match via _kw_hit (word-boundary) since
    # ops-loop-closure-batch FIX 3 — bare substrings used to hit inside
    # unrelated words ('gui'->guide, 'plan'->airplane/explanation,
    # 'try'->country/poetry, 'install'->installed). A trailing '*'
    # keeps deliberate word-prefix stems ('diagnos*' -> diagnose/
    # diagnosis); exact words stay exact so 'install' no longer hits
    # 'installed' (the same FP class the manual fix closed).
    "free_lane": ["install", "installs", "installing", "installation",
                  "try*", "launch*", "write the", "design doc",
                  "docs-only", "documentation", "docs/", "checklist*",
                  "testable", "unit test", "unit tests", "python helper",
                  "small code", "plan*", "evaluat*", "gui", "probe*",
                  "report*", "fixture*"],
}
# Research-tag exemption — lockstep with dispatch_repos
# (ops-loop-closure-batch FIX 3 / OPS-2691): lab|research|event-study|
# anomaly cards can't spend; manual keywords are subject matter.
RESEARCH_LANE_EXEMPT_TAGS = frozenset(
    {"lab", "research", "event-study", "anomaly"})
LANE_COMPARE = r"\b(vs|versus)\s+(\w+\s+)?(lane|option|choice|path|approach)\b"

# Read-only audit-class lead-in — lockstep with dispatch_repos
# (classifier-readonly-audit-class-reroute): titles that LEAD with an
# audit/assessment/review/investigate/sweep marker are bounded
# read-only triage -> free_lane. Title-scoped ONLY; a mutation verb in
# the TITLE vetoes; the hyphenated-slug form needs >=2 hyphens so
# component names like 'audit-cast' don't match. See dispatch_repos
# for the full rationale.
_AUDIT_RO_STEM = r"(?:audit|assess|review|investigat|sweep)"
AUDIT_RO_TITLE_RE = re.compile(
    r"^\s*(?:\[[^\]\n]*\]\s*)*(?:"
    r"\[[^\]\n]*\b" + _AUDIT_RO_STEM + r"\w*\b[^\]\n]*\]"
    r"|\b" + _AUDIT_RO_STEM + r"\w*(?=[\s:;,.!?)\]]|$)"
    r"|\b" + _AUDIT_RO_STEM + r"\w*(?:-\w+){2,}(?=[\s:;,.!?)\]]|$))",
    re.I)
AUDIT_RO_MUTATION_RE = re.compile(
    r"\b(?:fix(?:es|ed|ing)?|implement\w*|deploy\w*|migrat\w*|"
    r"merg\w*|repair\w*|patch\w*|clean[\s-]?up\w*|build\w*|creat\w*)\b",
    re.I)


def _kw_hit(kw: str, text: str) -> bool:
    """Word-boundary keyword match — 'lock' hits 'lock' but not
    block/clock/unlock; phrase words may span any whitespace run.
    A trailing '*' marks a deliberate word-prefix stem; a kw ending in
    a non-word char drops the trailing boundary. Lockstep with
    dispatch_repos._kw_hit."""
    stem = kw.endswith("*")
    body = kw[:-1] if stem else kw
    pat = r"\b" + r"\s+".join(re.escape(w) for w in body.split())
    if stem:
        pat += r"\w*"
    elif re.search(r"\w$", kw):
        pat += r"\b"
    return re.search(pat, text) is not None


def _manual_kw_hit(kw: str, title: str) -> bool:
    """Manual-lane keyword match — word-boundary via _kw_hit so 'buy'
    can't substring-hit 'buying'/'buyback' (OPS-2691); entries with
    regex wildcards ('restore.*macbook') keep pattern semantics.
    Lockstep with dispatch_repos._manual_kw_hit."""
    if re.search(r"[\\.^$*+?{}\[\]|()]", kw):
        return re.search(r"\b" + kw + r"\b", title) is not None
    return _kw_hit(kw, title)


def _codemod_hit(title: str, text: str):
    """Codemod gate (OPS-0028), lockstep with dispatch_repos._codemod_hit:
    a TITLE hit on any codemod keyword is decisive; the spec body counts
    only through the LANE_KW['codemod_body'] multi-word phrases, and
    codemod still needs >=2 distinct hits when the title says nothing —
    a lone body mention is context, not a known transform. Returns the
    first matched keyword (LANE_KW order) or None."""
    title_hits = [k for k in LANE_KW["codemod"] + LANE_KW["codemod_body"]
                  if _kw_hit(k, title)]
    body_hits = [k for k in LANE_KW["codemod_body"]
                 if k not in title_hits and _kw_hit(k, text)]
    hits = title_hits + body_hits
    return hits[0] if title_hits or len(hits) >= 2 else None


def classify_lane(card: dict) -> str:
    """Cheapest lane for this card (keyword-first, devin-safe fallback).
    Lockstep with dispatch_repos.classify_lane: an explicit action.lane
    (no lane_source provenance) wins; manual keywords match the TITLE
    only so spec-body spend/hardware discussion can't force Tony's
    hands (dispatch-lane-classifier-spend-false-manual, 2026-11-17),
    word-boundary via _manual_kw_hit plus the lab|research|event-study|
    anomaly tag exemption (ops-loop-closure-batch FIX 3 / OPS-2691);
    codemod needs a title hit or >=2 distinct hits via _codemod_hit
    (OPS-0028). free_lane/devin keywords match via _kw_hit
    word-boundary with '*' stems — same FIX 3 sweep. Audit-class
    lead-in titles route to free_lane at the free_lane slot unless the
    title carries a mutation verb — lockstep with
    dispatch_repos.classify_lane (classifier-readonly-audit-class-
    reroute)."""
    a = card.get("action") or {}
    declared = str(a.get("lane") or "").strip()
    if declared and not a.get("lane_source"):
        return declared
    # DEV-0045 chosen slice — lockstep with dispatch_repos.classify_lane:
    # timer-sentinel alerts are bounded diagnoses, pin them to free_lane
    # before the generic "failing" keyword sends them to devin.
    tags = {str(t) for t in (card.get("tags") or [])}
    if {"timer-alert", "by:timer-sentinel"} <= tags:
        return "free_lane"
    title = card.get("title", "").lower()
    text = (card.get("title", "") + " " +
            (card.get("brief") or card.get("spec") or "")).lower()
    # research-tag exemption — lockstep with dispatch_repos.classify_lane
    # (OPS-2691): lab|research|event-study|anomaly cards can't spend;
    # manual keywords are subject matter, not purchase intent.
    kw = None if tags & RESEARCH_LANE_EXEMPT_TAGS else next(
        (k for k in LANE_KW["manual"] if _manual_kw_hit(k, title)),
        None)
    if kw:
        return "manual"
    codemod_kw = _codemod_hit(title, text)
    # audit-ro — lockstep: evaluated at the free_lane slot, after
    # manual/compare/paid_frontier/codemod, before devin.
    audit_ro = bool(AUDIT_RO_TITLE_RE.search(title)
                    and not AUDIT_RO_MUTATION_RE.search(title))
    # data-locality veto — lockstep with dispatch_repos.classify_lane
    # (OPS-2612): spec Runs-on host pin away from idc02, or host-local
    # repo data / repo-code compute, keeps free_lane from winning.
    fl_block = _free_lane_blocked(card)
    # DEV-0045 reroute — lockstep: free_lane before devin.
    # OPS-2555 lockstep: paid_frontier removed from auto
    # classification — explicit action.lane pin + paid_approved only.
    for lane, kws in (("codemod", LANE_KW["codemod"]),
                      ("free_lane", LANE_KW["free_lane"]),
                      ("devin", LANE_KW["devin"])):
        if lane == "free_lane" and fl_block:
            continue
        if lane == "free_lane" and audit_ro:
            return "free_lane"
        kw = codemod_kw if lane == "codemod" else next(
            (k for k in kws if _kw_hit(k, text)), None)
        if kw:
            return lane
    if re.search(LANE_COMPARE, text):
        return "devin"
    return "devin"

# Parity with kanban-dispatch: unattended sessions die on permission
# rejection — 'smart' auto-rejects curl/systemctl and the rails ask
# agents to curl /comment.
os.environ.setdefault("DISPATCH_PERMISSION_MODE", "dangerous")

# script-type repo name -> clone url. Extend here or pass
# action.script.repo_url on the card for anything else.
REPO_URLS = {"chaba": "https://github.com/tonezzz/chaba.git"}

# --- interactive-host guards (omen-gpu-display-wedge) ----------------
# "desktop" in RUNNER_LABELS marks the host as interactive; both guards
# default on there and stay off on headless runners (idc*, mn01).
def _env_on(name: str, default: str = "auto") -> bool:
    v = os.environ.get(name, default).strip().lower()
    if v in ("1", "on", "true", "yes", "always"):
        return True
    if v in ("0", "off", "false", "no", "never"):
        return False
    return "desktop" in LABELS

LIMITS_ON = _env_on("RUNNER_TASK_LIMITS")
TASK_NICE = int(os.environ.get("RUNNER_TASK_NICE", "10"))
TASK_CPU_QUOTA = os.environ.get("RUNNER_TASK_CPU_QUOTA", "")
TASK_CPU_WEIGHT = os.environ.get("RUNNER_TASK_CPU_WEIGHT", "50")
TASK_MEM_MAX = os.environ.get("RUNNER_TASK_MEM_MAX", "")
TASK_IO_CLASS = os.environ.get("RUNNER_TASK_IO_CLASS", "best-effort")
TASK_IO_PRIO = os.environ.get("RUNNER_TASK_IO_PRIO", "6")
TASK_IO_WEIGHT = os.environ.get("RUNNER_TASK_IO_WEIGHT", "50")
GPU_MIN_FREE_MB = int(os.environ.get("RUNNER_GPU_MIN_FREE_MB", "512"))
GPU_DEFER_SECS = int(os.environ.get("RUNNER_GPU_DEFER_SECS", "21600"))
DEFER_FILE = STATE_DIR / "gpu-defer.json"
# --- per-card retry backoff + cap (dispatch-retry-storm-worktree-flood)
# A failed claim used to requeue instantly: producers re-arm failed
# cards (on_exists=queue 're-spawned from report page', sentinel
# re-opens) on ~15-30min cadence and every claim spawned a fresh
# worktree — ~130 accumulated on tony-omen Nov 8-9. The runner keeps
# a per-card failure ledger in RETRY_FILE: consecutive fails back off
# exponentially (RETRY_BASE_S * 2^(n-1), capped at RETRY_MAX_S), and at
# RETRY_MAX consecutive fails the card is held on THIS host until a
# deliberate re-arm (see retry_gate). The ledger is per-host — another
# runner may still claim; a hold here never pins the card.
RETRY_FILE = STATE_DIR / "retry-ledger.json"
RETRY_MAX = int(os.environ.get("RUNNER_RETRY_MAX", "3"))
RETRY_BASE_S = int(os.environ.get("RUNNER_RETRY_BACKOFF_S", "1800"))
RETRY_MAX_S = int(os.environ.get("RUNNER_RETRY_BACKOFF_MAX_S", "21600"))
RETRY_TTL_S = int(os.environ.get("RUNNER_RETRY_TTL_S",
                                str(30 * 86400)))
# Bounded auto re-arm (OPS-2463 evidence 2026-12-15): at RETRY_MAX the
# card used to be held on this host until a human noticed — OPS-2463
# froze ~11h. After RETRY_REARM_COOLDOWN_S the gate forgives the
# ledger (the same fresh slate a deliberate re-arm comms produces)
# up to RETRY_REARM_MAX times; past that it escalates once —
# awaiting_action comms + lifecycle alert — and keeps holding. A
# manual ↺ retry still re-arms instantly and refreshes the budget.
RETRY_REARM_COOLDOWN_S = int(os.environ.get(
    "RUNNER_RETRY_REARM_COOLDOWN_S", "10800"))
RETRY_REARM_MAX = int(os.environ.get("RUNNER_RETRY_REARM_MAX", "2"))

# --- per-card lane circuit breaker (opencode-lane-card-circuit-breaker)
# dryrun2 retry-stormed ~25 same-reason opencode failures before
# passing; the records fed lane_gate review's safety-critical counts
# and each claim burned an attempt. The lane metric ledger
# (lane_gate metrics.jsonl) is the durable record — the same rows
# review() counts — so LANE_BREAKER_N consecutive same-reason
# executor failures on ONE card opens the breaker: the claim defers
# board-visibly instead of spending another attempt. A verifier_pass
# record breaks the streak; a deliberate re-arm (RETRY_REARM_TEXTS
# comms) forgives the pre-rearm tail via a tip watermark, so a manual
# retry resets the counter. The watermark file is per-host like the
# retry ledger — the hold never pins the card fleet-wide.
LANE_BREAKER_N = int(os.environ.get("RUNNER_LANE_BREAKER_N", "3"))
LANE_BREAKER_FILE = STATE_DIR / "lane-breaker.json"
LANE_BREAKER_REASONS = frozenset({
    "missing_artifact", "unverified_exit", "tool_denial",
    "mutating_command", "verifier_peek"})

# --- provider rate-limit claim cooldown (dispatch-runner-resilience) --
# Keep in lockstep with dispatch_repos.RATE_LIMIT_PAT — this vendored
# copy runs where dispatch_repos can't be imported. A lane model that
# 429s is a FLEET-shared resource: a failed unit whose output carries a
# throttle signature arms a host-local cooldown so this runner stops
# claiming into the same wall (each fresh hit re-arms the window).
RATELIMIT_FILE = STATE_DIR / "ratelimit.json"
RATELIMIT_COOLDOWN_S = int(os.environ.get(
    "RUNNER_RATELIMIT_COOLDOWN_S", "1800"))
CLAIM_REJECT_FILE = STATE_DIR / "claim-rejects.json"
CLAIM_REJECT_TTL_S = int(os.environ.get(
    "RUNNER_CLAIM_REJECT_TTL_S", "900"))
RATE_LIMIT_PAT = re.compile(
    r"(rate[ _-]?limit(?:ed|_error| error)?|too many requests|"
    r"\b429\b|\b529\b|resource.?exhaust|quota (?:exceeded|exhausted)|"
    r"exceed\w*.{0,25}quota|insufficient.?quota|overloaded_error|"
    r"throttl)", re.I)
# Quota-exhaustion subset: the provider's daily/window budget is spent,
# not a transient 429 — retrying in 30min just re-trips the wall. These
# signatures earn a hold until the provider's reset window instead of
# the standard cooldown (agy-quota-meter: Gemini API keys reset at
# midnight Pacific, ~15:00-16:00 ICT).
QUOTA_PAT = re.compile(
    r"(quota (?:exceeded|exhausted)|insufficient.?quota|"
    r"resource.?exhaust|exceed\w*.{0,25}quota|daily quota)", re.I)
# Families whose quota holds run to the provider reset, not the
# transient cooldown — agy shares one GEMINI_API_KEY across the pool
# so one host's exhaustion is fleet exhaustion.
QUOTA_HOLD_FAMILIES = {"antigravity"}

# --- fleet-shared rate-limit brake (KNB-2301, proposed) ---------------
# Advisory shared signal via board-api /brake. A local 429 POSTs the
# family so other runners stop probing; runners read (cached) and
# merge with the local brake. Unreachable => behave exactly as today
# (local-only) — never block claims on a dead advisory. Max TTL is
# capped server-side; manual clear: POST /brake {host,family,clear:true}.
FLEET_BRAKE_CACHE = STATE_DIR / "fleet-brake-cache.json"
FLEET_BRAKE_CACHE_S = int(os.environ.get(
    "RUNNER_FLEET_BRAKE_CACHE_S", "60"))
FLEET_BRAKE_TIMEOUT_S = int(os.environ.get(
    "RUNNER_FLEET_BRAKE_TIMEOUT_S", "10"))
FLEET_BRAKE_ENABLED = os.environ.get(
    "RUNNER_FLEET_BRAKE", "1") != "0"

# --- fleet devin-lane semaphore (OPS-2527, card
# devins-lane-serialization-global-concurr-9b0ff1) -------------------
# Tony directive 2026-12-15: 'test by doing devin lane one by one, and
# hold out when hit the limit.' The fleet-shared Devin API quota trips
# ~30min holds; every host's LOCAL cooldown expires independently and
# the whole queued board claims at once -> thundering herd -> quota
# trips again. board-api /devin-lane is the authority: a global cap on
# live devin sessions, the mirrored devin brake (a host whose local
# cooldown already expired still waits out the fleet window), and a
# deterministic per-host staggered release so the queue drains one
# host at a time. Same advisory contract as /brake — unreachable,
# error, or a pre-endpoint board-api fails OPEN (today's behavior);
# RUNNER_DEVIN_LANE=0 opts this host out entirely. Non-devin lanes
# (opencode/claude/script/container/kk_mac/nlm) never call the door.
DEVIN_LANE_ON = os.environ.get("RUNNER_DEVIN_LANE", "1") != "0"
DEVIN_LANE_TIMEOUT_S = int(os.environ.get(
    "RUNNER_DEVIN_LANE_TIMEOUT_S", "10"))
DEVIN_LANE_TTL_S = int(os.environ.get(
    "RUNNER_DEVIN_LANE_TTL_S", "900"))
WD_ON = _env_on("RUNNER_GPU_WATCHDOG")
WD_NICE = int(os.environ.get("RUNNER_WATCHDOG_NICE", "19"))
WD_CPU_QUOTA = os.environ.get("RUNNER_WATCHDOG_CPU_QUOTA", "30%")
WD_STRIKES = int(os.environ.get("RUNNER_WATCHDOG_PAUSE_STRIKES", "2"))
WD_HEALTHY = int(os.environ.get("RUNNER_WATCHDOG_RESUME_HEALTHY", "2"))
VSYNC_FLOOD_MIN = int(os.environ.get("RUNNER_VSYNC_FLOOD_MIN", "150"))
XRANDR_TIMEOUT = int(os.environ.get("RUNNER_XRANDR_TIMEOUT", "8"))
# The wedge signature (2026-10-08): the nvidia presentation engine stops
# getting vblank and callers spam this failure thousands of times a
# second while the desktop picture stays frozen.
VSYNC_PAT = "GetVSyncParametersIfAvailable"
UNSTICK = ("display unstick: ssh in, `sudo chvt 3`, sleep 2, "
           "`sudo chvt 2` (modeset reset — session survives)")

# --- jev stagnation gate (card jev-stagnation-gate-...-a70f74) --------
# Semantic stall detection over each running job's progress: heartbeat
# (freshest taskdir/journal write) + recent outputs -> the Jev
# loop-gate probe (scripts/jev/loop-gate.py) answers CONTINUE/WARN/
# REPLAN/HALT. WARN/REPLAN post a debounced comms note; HALT needs
# GATE_HALT_STRIKES consecutive halt verdicts, then the unit is
# SIGTERMed and the finish result names the gate. Advisory by
# contract: no probe module/backend -> the pass is a no-op, and a
# gate error never blocks claims or finishes. The 4.4h colibri-bench
# stall (2026-10-24) is the motivating replay — see
# docs/ssot/jobs/bench/2026-11-24-jev-stagnation-gate.yml.
GATE_ON = os.environ.get("RUNNER_STAGNATION_GATE", "auto")
GATE_MIN_AGE_S = int(os.environ.get("RUNNER_GATE_MIN_AGE_S", "2700"))
GATE_INTERVAL_S = int(os.environ.get("RUNNER_GATE_INTERVAL_S", "900"))
GATE_HALT_STRIKES = int(os.environ.get("RUNNER_GATE_HALT_STRIKES", "2"))
GATE_HALT_P = float(os.environ.get("RUNNER_GATE_HALT_P", "0.7"))
GATE_WARN_P = float(os.environ.get("RUNNER_GATE_WARN_P", "0.5"))
GATE_TYPES = {t.strip() for t in os.environ.get(
    "RUNNER_GATE_TYPES", "dispatch").split(",") if t.strip()}

# --- push-credential claim guard (runner-push-cred-gap) ---------------
# A runner must only claim dispatch cards for repos it can push. The
# ADA-0673 failure (2026-10-14): tony-macbook's ada-voice clone looked
# ssh-capable but its deploy key was chaba-only — it claimed, finished,
# checkpointed, and pushed nothing, stranding the branch while the card
# read done. Declare `push:<repo>` in RUNNER_LABELS only after a real
# `git push --dry-run` passes — the label is the fast path, the probe
# is the ground truth (run once per TTL, not per card).
PUSH_GUARD = os.environ.get("RUNNER_PUSH_GUARD", "1") != "0"
PUSH_PROBE_TTL = int(os.environ.get("RUNNER_PUSH_PROBE_TTL", "300"))
PUSH_PROBE_REF = "refs/heads/__runner-push-probe"
_PUSH_PROBE_CACHE: dict = {}
REPO_ALIASES = {"ada-pi": "ada-voice"}  # one repo, one credential

# --- hands-off waiting-card gate (KNB-0928, single-file twin of
# scripts/board/waiting_cards.py — this agent deploys standalone, so the
# contract is mirrored here rather than imported) ---------------
# RUNNER_WAITING_GATE=off|warn|strict. Declared R3/R4 cards are NEVER
# claimed unattended in any mode; strict additionally defers cards
# missing the eligibility fields.
WAITING_GATE = os.environ.get("RUNNER_WAITING_GATE", "warn")
WAITING_DISK_MIN_MB = int(os.environ.get("WAITING_DISK_MIN_MB", "2048"))
WAITING_NEVER = {"R3", "R4"}
WAITING_KILL = "/tmp/no-kanban-dispatch"


def _card_rec(card: dict) -> str:
    a = _act(card)
    return str(card.get("recoverability")
               or a.get("recoverability") or "").strip().upper()


def _waiting_hold_reason(card: dict) -> str:
    """Strict-mode eligibility mirror of waiting_cards.evaluate —
    returns the first unmet requirement or ''."""
    a = _act(card)
    if str(a.get("type") or "dispatch") not in ("dispatch", "script",
                                              "container"):
        return f"action.type={a.get('type')!r} has no executor"
    if not (a.get("target_host") or a.get("host")):
        return "no explicit action.target_host/host"
    env = a.get("lane_envelope")
    env = env if isinstance(env, dict) else {}
    if not (a.get("artifact") or env.get("artifact")
            or card.get("report")
            or (card.get("pipeline") or {}).get("goals")):
        return "no declared artifact"
    if not (card.get("auto_done_when") or a.get("verifier")
            or a.get("verify") or env.get("verifier")
            or (card.get("pipeline") or {}).get("goals")):
        return "no declared verifier"
    for r in card.get("requests") or []:
        if isinstance(r, dict) \
                and (r.get("status") or "open") != "answered":
            return "open request on card"
    ask = card.get("ask") or {}
    if isinstance(ask, dict) and ask.get("question") \
            and (ask.get("status") or "open") != "answered":
        return "unanswered ask on card"
    if not _card_rec(card):
        return "recoverability class undeclared (R0-R4)"
    return ""


def _publish(card_id: str, kind: str, title: str, body: str = "") -> None:
    """Lifecycle summary via board-api /publish — the server-side noise
    policy debounces; a dead api never blocks the claim loop."""
    api("/publish", {"kind": kind, "title": title[:240],
                     "body": body[:2000], "source": "runner-lifecycle",
                     "confidence": "observed", "visibility": "members",
                     "card": card_id, "project": "chaba",
                     "meta": {"lane": "unattended", "host": HOST}})


def _notify(cid: str, event: str, detail: str = "") -> None:
    kind = {"start": "progress", "finish": "milestone",
            "fail": "alert", "stalled": "alert"}.get(event)
    if not kind:
        return
    _publish(cid, kind, f"card {event}: {cid} on {HOST}"
             + (f" — {detail[:100]}" if detail else ""), detail)


def _repo_checkout(repo: str) -> Path | None:
    """This host's checkout of a dispatch repo — the same table
    devin-dispatch dispatches against ($DISPATCH_DIR/repos.conf), then
    the chaba copy of dispatch_repos when importable."""
    conf = Path(os.environ.get(
        "DISPATCH_DIR",
        str(Path.home() / ".local/share/devin-dispatch"))) / "repos.conf"
    paths = {}
    try:
        for ln in conf.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            p = ln.split()
            if p:
                paths[p[0]] = Path(p[1]).expanduser()
    except OSError:
        pass
    canon = REPO_ALIASES.get(repo, repo)
    p = paths.get(repo) or paths.get(canon)
    if p:
        return p
    dr = dr_module()
    if dr:
        ent = (dr.repos().get(repo) or dr.repos().get(canon) or {})
        if ent.get("path"):
            return Path(ent["path"])
    return None


def push_capable(repo: str) -> bool:
    """May this host claim dispatch cards for repo? Declared push:<repo>
    label wins; otherwise a live `git push --dry-run` probe — only the
    auth path knows whether the key actually covers the repo."""
    if not PUSH_GUARD:
        return True
    canon = REPO_ALIASES.get(repo, repo)
    if f"push:{canon}" in LABELS or f"push:{repo}" in LABELS:
        return True
    now = time.time()
    hit = _PUSH_PROBE_CACHE.get(canon)
    if hit and now - hit[0] < PUSH_PROBE_TTL:
        return hit[1]
    p = _repo_checkout(canon)
    try:
        ok = bool(p) and (p / ".git").exists() and \
            sh(["git", "-C", str(p), "push", "--dry-run", "origin",
                f"HEAD:{PUSH_PROBE_REF}"], timeout=45).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        # A hung/unreachable push path (e.g. tony-omen's github route
        # down 2026-12-28) must read as "cannot push", not crash the
        # poll loop — the agent exited status=1 every ~60s for hours.
        ok = False
    _PUSH_PROBE_CACHE[canon] = (now, ok)
    return ok


def push_guard_reason(card: dict) -> str:
    """Why this host declines an otherwise-claimable dispatch card —
    "" when N/A (not dispatch, not claimable anyway, or push works)."""
    a = _act(card)
    if (a.get("type") or "dispatch") != "dispatch" \
            or a.get("status") != "queued" \
            or (a.get("runner") and _canon_host(a["runner"]) != _host_key()) \
            or (a.get("host") and _canon_host(a["host"]) != _host_key()) \
            or not set(a.get("labels") or []) <= LABELS \
            or not Path(DISPATCH).exists():
        return ""
    repo = str(a.get("repo") or "chaba")
    if push_capable(repo):
        return ""
    canon = REPO_ALIASES.get(repo, repo)
    return (f"push guard: no push:{canon} label and `git push --dry-run` "
            f"fails in {_repo_checkout(canon) or '(no checkout)'} — this "
            "host can't land the branch, so the card stays queued for a "
            "host with push creds (card runner-push-cred-gap)")


def sync_repo(name: str, url: str, ref: str) -> Path:
    """Clone-or-refresh <state>/repos/<name> pinned to origin/<ref>."""
    d = STATE_DIR / "repos" / name
    if not (d / ".git").exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        r = sh(["git", "clone", "--depth", "50", "--branch", ref,
                url, str(d)], timeout=300)
        if r.returncode != 0:
            raise RuntimeError(
                f"clone {name}: {(r.stderr or r.stdout).strip()[:200]}")
        return d
    r = sh(["git", "-C", str(d), "fetch", "--depth", "50",
            "origin", ref], timeout=300)
    if r.returncode == 0:
        r = sh(["git", "-C", str(d), "reset", "--hard", "FETCH_HEAD"],
               timeout=60)
    if r.returncode != 0:
        raise RuntimeError(
            f"sync {name}: {(r.stderr or r.stdout).strip()[:200]}")
    return d

RAILS = """
---
Rails: you are processing kanban card '{id}' on runner '{host}'.
- Post progress so the board stays live:
    curl -s -X POST {api}/comment -H 'Content-Type: application/json' \\
      -d '{{"id":"{id}","from":"devin","text":"<short status>"}}'
- Do NOT push to git remotes unless the card spec explicitly says to.
- If you need Tony to answer something, raise a board request instead of
  stalling — pass options (click-able choices) and suggested (your
  recommendation, must match an option; the ssot-optimize gate flags
  open requests without it — a recommended:true dict option or ★ in the
  label auto-fills suggested):
    curl -s -X POST {api}/request -H 'Content-Type: application/json' \\
      -d '{{"id":"{id}","from":"devin","ask":"<question>","options":["<choice A>","<choice B>"],"suggested":"<choice A>"}}'
- If you raised a request and kept working, the answer may arrive while
  you run: board-api appends it to $TASK_DIR/answers.jsonl (one JSON
  object per line: {{"at","card","from","request_id","answer"}}). Check
  that file before finishing; newest line wins per request_id.
""".strip()

# OpenCode profile agents hold no board-api write path — the read-only
# bash allowlist denies curl/python POSTs, and a denied call counts as a
# contract violation at closeout. Their rails must not instruct the
# progress/request posts the devin executor uses; the runner itself
# writes claim/start/finish comms.
RAILS_OPENCODE = """
---
Rails: you are processing kanban card '{id}' on runner '{host}'.
- Do NOT push to git remotes unless the card spec explicitly says to.
- Do NOT call board-api or any network endpoint — the runner records
  progress and verdicts itself. Emit only what the task contract asks
  as your final message.
- If {answerfile} exists, its newest line with kind:"answer" is Tony's
  authoritative reply to a question you previously raised — read it
  locally before you start and act on it.
""".strip()


def sh(cmd: list, timeout: int = 60,
       **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, **kw)


def api(path: str, body: dict | None = None) -> dict:
    url = API + path
    try:
        if body is None:
            with urllib.request.urlopen(url, timeout=20) as r:
                return json.loads(r.read())
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        # write path serializes under the api flock + render and has been
        # observed at 30-60s+ under load; a client timeout leaves the
        # committed write looking lost (OPS-1071 zombie). 75s still
        # bounds a truly hung connection.
        with urllib.request.urlopen(req, timeout=75) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:300] or str(e)}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, indent=1))


# --- task runtime seam (kk-mac-launchd-runner-port) -------------------
# systemd-run on Linux, launchctl bootstrap/kickstart/print on macOS.
# Every task unit — devin-task-* and runner-* alike — starts through
# rt_launch, polls through unit_active()/units_for_card(), and closes
# out through collect(); the runtime branch lives in these helpers so
# the claim/finish/reconcile passes stay platform-agnostic. The `$$`
# payloads keep ONE authoring contract: systemd ExecStart form, where
# `$$` -> literal `$`; the launchd side strips that escape layer when
# writing the wrapper (launchd argv is literal, no substitution).

_RT: str | None = None


def _detect_runtime() -> str:
    """RUNNER_TASK_RUNTIME=auto|systemd|launchd — auto picks launchd
    on darwin, systemd where systemctl exists (the fleet default)."""
    want = os.environ.get("RUNNER_TASK_RUNTIME", "auto").strip().lower()
    if want in ("systemd", "launchd"):
        return want
    if sys.platform == "darwin":
        return "launchd" if shutil_which("launchctl") else "systemd"
    if shutil_which("systemctl"):
        return "systemd"
    return "launchd" if shutil_which("launchctl") else "systemd"


def task_runtime() -> str:
    global _RT
    if _RT is None:
        _RT = _detect_runtime()
    return _RT


def _launchd_domain() -> str:
    """Domain task jobs register in — gui/<uid> per the card contract
    (an Aqua session must exist for the runner user).
    RUNNER_LAUNCHD_DOMAIN=user swaps to the headless domain for
    ssh-driven installs."""
    d = os.environ.get("RUNNER_LAUNCHD_DOMAIN", "gui").strip().lower()
    if d not in ("gui", "user"):
        d = "gui"
    return f"{d}/{os.getuid()}"


def _launchd_target(unit: str) -> str:
    return f"{_launchd_domain()}/{unit.removesuffix('.service')}"


def _launchd_dir() -> Path:
    """Generated launchd artifacts — plists, wrappers, pgrp files —
    under RUNNER_STATE/launchd. Deliberately NOT ~/Library/LaunchAgents:
    agents there are scanned at login and would re-run finished tasks."""
    d = STATE_DIR / "launchd"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def _exit_dir() -> Path:
    """Dir for <unit>.code exit files — /run/user tmpfs on systemd
    (OPS-1181), the durable state dir on launchd (macOS has no
    /run/user)."""
    if task_runtime() == "launchd":
        d = STATE_DIR / "exit"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return d
    return Path(f"/run/user/{os.getuid()}/runner-exit")


def _launchd_log(unit: str) -> Path:
    d = STATE_DIR / "logs"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d / f"{unit}.log"


def _mem_kb(spec: str) -> int:
    """'12G' -> KiB for ulimit -v; 0 when unparseable."""
    m = re.fullmatch(r"\s*(\d+)\s*([KMGTkmgt]?)\s*", spec or "")
    if not m:
        return 0
    mult = {"": 1, "K": 1, "M": 1024, "G": 1048576,
            "T": 1073741824}[m.group(2).upper()]
    return int(m.group(1)) * mult


def _launchd_wrapper(unit: str, shell: str, timeout_s: int) -> str:
    """bash body the plist's ProgramArguments runs — supplies what
    launchd lacks next to systemd-run:

    - RuntimeMaxSec: `set -m` puts the payload in its own pgrp so the
      watchdog can kill the whole tree at the bound (TERM, KILL after
      15s). Killing the pgrp — never the leader alone — matches
      systemd's cgroup kill.
    - exit-code durability: always writes RUNNER_STATE/exit/<unit>.code
      — `last exit code` in `launchctl print` drops with the job
      record (bootout/reboot), the same loss class as --collect.
    - pgrp record: <unit>.pid holds the payload's pgrp leader so
      unit_pids/signals find the tree — launchctl only prints the
      wrapper's pid.
    - orphan guard: the EXIT trap kills the payload pgrp if the
      wrapper itself is booted out (launchd kills the leader only;
      systemd kills the cgroup).
    - resource limits: `ulimit -v` approximates MemoryMax when the
      desktop-limits profile arms; Nice/LowPriorityIO live in the
      plist — there is no cgroup on macOS.
    """
    code = _exit_dir() / f"{unit}.code"
    pidf = _launchd_dir() / f"{unit}.pid"
    lines = ["set -m",
             "cpid=''",
             'trap \'[ -n "$cpid" ] && kill -KILL -"$cpid" '
             '2>/dev/null\' EXIT']
    if LIMITS_ON:
        kb = _mem_kb(task_mem_max())
        if kb:
            lines.append(f"ulimit -v {kb} 2>/dev/null || true")
    lines += [f"( {shell} ) &",
              "cpid=$!",
              f'echo "$cpid" > {shlex.quote(str(pidf))}']
    if timeout_s and int(timeout_s) > 0:
        lines.append(
            f'( sleep {int(timeout_s)}; kill -TERM -"$cpid" '
            '2>/dev/null; sleep 15; kill -KILL -"$cpid" 2>/dev/null ) '
            '& wdog=$!')
    lines += ['wait "$cpid"',
              'rc=$?',
              '[ -n "${wdog:-}" ] && kill "$wdog" 2>/dev/null',
              'rm -f ' + shlex.quote(str(pidf)),
              f'mkdir -p {shlex.quote(str(code.parent))}',
              'printf \'%s\\n\' "$rc" > ' + shlex.quote(str(code)),
              'exit "$rc"']
    return "\n".join(lines)


def _xml(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _launchd_launch(unit: str, shell: str, timeout_s: int = 0,
                    env: dict | None = None) -> str:
    """Empty string on success, else the launch error — the launchd equivalent
    of `systemd-run --user --unit=<u> --collect`. Writes the wrapper +
    plist under RUNNER_STATE/launchd/ and bootstraps
    gui/<uid>/<unit> (RunAtLoad starts it). A stale same-label
    registration is booted out and re-strapped — kickstart would
    re-run the config cached at bootstrap time, not the plist on
    disk. `shell` arrives in systemd ExecStart form (`$$` = literal
    `$`); the seam strips one escape layer before writing the file."""
    ldir = _launchd_dir()
    wrapper = ldir / f"{unit}.sh"
    plist = ldir / f"{unit}.plist"
    try:
        wrapper.write_text(
            "#!/bin/bash\n" + _launchd_wrapper(
                unit, shell.replace("$$", "$"), timeout_s))
        wrapper.chmod(0o700)
        envd = {"HOME": str(Path.home()),
                "PATH": (str(Path.home() / ".local/bin") +
                         ":/opt/homebrew/bin:/usr/local/bin:"
                         "/usr/bin:/bin:/usr/sbin:/sbin")}
        envd.update({str(k): str(v) for k, v in (env or {}).items()})
        envxml = "".join(
            f"    <key>{_xml(k)}</key>\n"
            f"    <string>{_xml(v)}</string>\n"
            for k, v in envd.items())
        limits = ""
        if LIMITS_ON:
            limits = (f"  <key>Nice</key>\n  <integer>{TASK_NICE}</integer>\n"
                      "  <key>LowPriorityIO</key>\n  <true/>\n")
        logp = _launchd_log(unit)
        plist.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n'
            f'  <key>Label</key>\n  <string>{_xml(unit)}</string>\n'
            '  <key>ProgramArguments</key>\n  <array>\n'
            '    <string>/bin/bash</string>\n'
            f'    <string>{_xml(str(wrapper))}</string>\n'
            '  </array>\n'
            '  <key>RunAtLoad</key>\n  <true/>\n'
            '  <key>ProcessType</key>\n'
            '  <string>Background</string>\n'
            f'{limits}'
            '  <key>WorkingDirectory</key>\n'
            f'  <string>{_xml(str(Path.home()))}</string>\n'
            '  <key>StandardOutPath</key>\n'
            f'  <string>{_xml(str(logp))}</string>\n'
            '  <key>StandardErrorPath</key>\n'
            f'  <string>{_xml(str(logp))}</string>\n'
            '  <key>EnvironmentVariables</key>\n  <dict>\n'
            f'{envxml}  </dict>\n'
            '</dict>\n</plist>\n')
    except OSError as e:
        return f"launchd artifact write: {e}"
    r = sh(["plutil", "-lint", str(plist)], timeout=15)
    if r.returncode != 0:
        return ("generated plist invalid: "
                f"{(r.stderr or r.stdout).strip()[:200]}")
    tgt = _launchd_target(unit)
    r = sh(["launchctl", "print", tgt], timeout=15)
    if r.returncode == 0 and _launchd_state(r.stdout) == "running":
        return f"launchd job {unit} already running"
    if r.returncode == 0:
        sh(["launchctl", "bootout", tgt], timeout=15)
    r = sh(["launchctl", "bootstrap", _launchd_domain(), str(plist)],
           timeout=60)
    if r.returncode != 0:
        return (r.stderr or r.stdout).strip()[:240]
    return ""


def _launchd_state(out: str) -> str:
    m = re.search(r"(?m)^\s*state\s*=\s*(.+?)\s*$", out or "")
    return m.group(1) if m else ""


def _launchd_active(unit: str) -> bool:
    r = sh(["launchctl", "print", _launchd_target(unit)], timeout=15)
    if r.returncode != 0:
        return False
    out = r.stdout or ""
    m = re.search(r"(?m)^\s*pid\s*=\s*(\d+)", out)
    if m:
        return int(m.group(1)) > 0
    return _launchd_state(out) == "running"


def _launchd_gc(unit: str) -> None:
    """Drop a finished job's registration + generated artifacts —
    the `systemd-run --collect` equivalent (the log file stays, in
    journal parity)."""
    sh(["launchctl", "bootout", _launchd_target(unit)], timeout=15)
    ldir = _launchd_dir()
    for p in (ldir / f"{unit}.plist", ldir / f"{unit}.sh",
              ldir / f"{unit}.pid"):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _collect_launchd(unit: str) -> tuple[bool, str]:
    """launchd twin of collect()'s evidence precedence: task-dir
    exit_code (devin-task-*) > wrapper <unit>.code > `launchctl
    print` last exit code while still registered. No usable record
    -> NOT ok: an unproven exit never reports success."""
    tail = ""
    logp = _launchd_log(unit)
    try:
        if logp.is_file():
            lines = [x for x in logp.read_text(
                errors="replace").splitlines() if x.strip()]
            tail = " | ".join(lines[-40:])[-240:]
    except OSError:
        pass
    if unit.startswith("devin-task-"):
        base = re.sub(r"-fu\d+$", "",
                      unit.removeprefix("devin-task-")
                      .removesuffix(".service"))
        try:
            ecp = (Path.home() / ".local/share/devin-dispatch/tasks"
                   / base / "exit_code")
            ec = ecp.read_text().strip() if ecp.is_file() else ""
        except Exception:
            ec = ""
        if ec:
            _launchd_gc(unit)
            return ec == "0", f"exit={ec} {tail}".strip()
    try:
        ecp = (_exit_dir()
               / f"{unit.removesuffix('.service')}.code")
        if ecp.is_file():
            ec = ecp.read_text().strip()
            ecp.unlink(missing_ok=True)
            _launchd_gc(unit)
            return ec == "0", f"exit={ec} {tail}".strip()
    except OSError:
        pass
    r = sh(["launchctl", "print", _launchd_target(unit)], timeout=15)
    if r.returncode == 0:
        m = re.search(r"(?m)^\s*last exit code\s*=\s*(-?\d+)",
                      r.stdout or "")
        if m:
            ec = m.group(1)
            _launchd_gc(unit)
            return ec == "0", f"exit={ec} {tail}".strip()
    return False, ("no exit record — job unregistered and no .code "
                   f"file (unproven, not ok) {tail}").strip()


def _launchd_pids(unit: str) -> list:
    """Live pids of the job's payload tree — the .pid pgrp file the
    wrapper writes, else the job's own pid from launchctl print."""
    try:
        pg = (_launchd_dir() / f"{unit}.pid").read_text().strip()
    except OSError:
        pg = ""
    if pg.isdigit():
        r = sh(["pgrep", "-g", pg], timeout=10)
        pids = [x for x in (r.stdout or "").split() if x.isdigit()]
        if pids:
            return pids
    r = sh(["launchctl", "print", _launchd_target(unit)], timeout=15)
    m = re.search(r"(?m)^\s*pid\s*=\s*(\d+)", r.stdout or "")
    return [m.group(1)] if m and m.group(1) != "0" else []


def _launchd_signal(unit: str, sig: str) -> None:
    """Signal the payload's whole pgrp — `systemctl --kill-whom=all`
    parity (launchctl kill only reaches the job leader)."""
    try:
        pg = (_launchd_dir() / f"{unit}.pid").read_text().strip()
    except OSError:
        pg = ""
    if pg.isdigit():
        sh(["kill", f"-{sig}", f"-{pg}"], timeout=10)
        return
    for p in _launchd_pids(unit):
        sh(["kill", f"-{sig}", p], timeout=10)


def _launchd_units_for_card(cid: str) -> list:
    """devin-task-<cid>-* job labels — generated plists plus labels
    still registered in the domain (a bootstrapped job outlives its
    plist file until _launchd_gc)."""
    out = set()
    try:
        for p in _launchd_dir().glob(f"devin-task-{cid}-*.plist"):
            out.add(p.name[:-len(".plist")])
    except OSError:
        pass
    r = sh(["launchctl", "print", _launchd_domain()], timeout=20)
    if r.returncode == 0:
        out.update(x for x in re.findall(
            r"devin-task-[A-Za-z0-9_-]+", r.stdout or "")
            if x.startswith(f"devin-task-{cid}-"))
    return sorted(out)


def rt_launch(unit: str, description: str, shell: str,
              timeout_s: int = 0, env: dict | None = None) -> str:
    """Start a transient task unit — "" on success, else the error.

    THE executor seam: `systemd-run --user --collect` on Linux,
    `launchctl bootstrap` on macOS. `shell` is authored once in
    systemd ExecStart form (`$$` -> literal `$`); the launchd side
    strips one escape layer. `env` becomes --setenv /
    EnvironmentVariables. `timeout_s` becomes RuntimeMaxSec / the
    wrapper watchdog."""
    if task_runtime() == "launchd":
        return _launchd_launch(unit, shell, timeout_s=timeout_s,
                               env=env)
    argv = ["systemd-run", "--user", f"--unit={unit}", "--collect"]
    if timeout_s:
        argv.append(f"--property=RuntimeMaxSec={int(timeout_s)}")
    argv += ["--description", description] + task_run_props()
    for k, v in (env or {}).items():
        argv += ["--setenv", f"{k}={v}"]
    argv += ["bash", "-lc", shell]
    r = sh(argv, timeout=180)
    return "" if r.returncode == 0 else \
        (r.stderr or r.stdout).strip()[:240]


def unit_active(unit: str) -> bool:
    if task_runtime() == "launchd":
        return _launchd_active(unit)
    r = sh(["systemctl", "--user", "is-active", unit], timeout=15)
    return r.stdout.strip() in ("active", "activating")


def _profile_admit_reject(tid: str) -> str:
    """Admission-refusal text from the task dir's profile-result.json,
    else "". A staged-profile unit that dies at lane_gate.admit()
    exits 2 before any work runs — the journal tail only shows
    systemd's 'status=2/INVALIDARGUMENT', which reads like an infra
    failure and hides the real reasons (OPS-2200: S3 job vs S2 lane,
    weak_verifier, quota_exceeded all collapsed into INVALIDARGUMENT).
    admit:false with a reasons list is durable evidence — surface it
    verbatim instead of the exit-code label."""
    if not tid:
        return ""
    try:
        res = json.loads(
            (Path.home() / ".local/share/devin-dispatch/tasks" / tid
             / "profile-result.json").read_text())
    except (OSError, ValueError):
        return ""
    if not isinstance(res, dict):
        return ""
    admit = res.get("admit")
    refused = admit is False or (isinstance(admit, dict)
                                 and admit.get("admit") is False)
    if not refused:
        return ""
    reasons = res.get("reasons")
    if not isinstance(reasons, list) or not reasons:
        reasons = (admit.get("reasons") if isinstance(admit, dict)
                   else None) or []
    if not reasons:
        return ("profile admission refused "
                "(profile-result.json admit:false, no reasons recorded)")
    return ("profile admission refused — reasons: "
            + "; ".join(str(r) for r in reasons))


# Runtime lane-admission refusals whose causes are time/state-dependent
# — a retry later can succeed, and the refusal is the lane's state, not
# the card's fault (KNB: opencode-lane-runtime-admission-refusal-burns-
# attempts; observed 2026-12-31 concurrency_cap:2>=2 burning the claim
# + tripping the circular reverify loop). Everything NOT in this set
# (wrong_stage, denied_tool, weak_verifier, missing_rollback,
# quota_exceeded, ...) is a deterministic contract problem where a
# burned attempt is the correct throttle.
TRANSIENT_ADMIT_REASONS = ("concurrency_cap", "stale_heartbeat",
                           "failed_provider")


def _profile_admit_transient(tid: str) -> str:
    """Defer reason when the task's profile run was refused at runtime
    lane_gate.admit() for ONLY transient causes — "" otherwise (not a
    refusal, not transient, or no evidence). The run never started, so
    no attempt should be spent: the finish path reports deferred=true
    and board-api refunds the claim."""
    if not tid:
        return ""
    try:
        res = json.loads(
            (Path.home() / ".local/share/devin-dispatch/tasks" / tid
             / "profile-result.json").read_text())
    except (OSError, ValueError):
        return ""
    if not isinstance(res, dict):
        return ""
    admit = res.get("admit")
    refused = admit is False or (isinstance(admit, dict)
                                 and admit.get("admit") is False)
    if not refused:
        return ""
    reasons = res.get("reasons")
    if not isinstance(reasons, list) or not reasons:
        reasons = (admit.get("reasons") if isinstance(admit, dict)
                   else None) or []
    if not reasons:
        return ""
    heads = {str(r).split(":")[0] for r in reasons}
    if heads and heads <= set(TRANSIENT_ADMIT_REASONS):
        return ("lane admission refused transiently ("
                + "; ".join(str(r) for r in reasons) + ")")
    return ""


def _exit_capture(unit: str, workdir: str | None, cmd: list) -> str:
    """bash -lc body for runner-* units: run the cmd, then write its
    exit code to _exit_dir()/<unit>.code before exiting.

    --collect can reap the transient unit record before the next finish
    pass reads it (OPS-1181 — a <2s script probe false-failed
    "unit not-found"). The code file is the durable verdict collect()
    reads first; a `cd` failure skips the cmd and still records nonzero.
    launchd loses the job record the same way on bootout/reboot — the
    file contract is identical there.
    """
    run_dir = _exit_dir()
    code = run_dir / f"{unit.removesuffix('.service')}.code"
    head = f"cd {shlex.quote(workdir)} && " if workdir else ""
    return (f"{head}{shlex.join([str(x) for x in cmd])}; "
            f"ec=$?; mkdir -p {shlex.quote(str(run_dir))} && "
            f"printf '%s\\n' \"$ec\" > {shlex.quote(str(code))}; "
            f"exit \"$ec\"")


def collect(unit: str) -> tuple[bool, str]:
    """(ok, result-text) from the finished unit's exit evidence.

    Precedence (mirrors dispatch_repos.unit_exit_evidence and
    merge-sweep's verified gate): the task dir's exit_code file (the
    devin-dispatch wrapper writes it every run; survives systemd
    --collect) > the unit's own fields while it is still loaded (a
    --collect'ed unit reports ExecMainStatus=0/Result=success DEFAULTS
    — the 2026-10-25/26 'Failed with result exit-code' sessions that
    still reported 'finished (ok)') > journal Succeeded/Failed lines.
    No usable record -> NOT ok: an unproven exit must never report
    success, or dead sessions close as clean work again."""
    if task_runtime() == "launchd":
        return _collect_launchd(unit)
    r = sh(["systemctl", "--user", "show", unit,
            "-p", "ExecMainStatus", "-p", "Result", "-p", "LoadState"],
           timeout=15)
    kv = dict(ln.split("=", 1) for ln in r.stdout.splitlines()
              if "=" in ln)
    j = sh(["journalctl", "--user", "-u", unit, "-n", "60",
            "--no-pager", "-o", "cat"], timeout=15)
    jout = j.stdout or ""
    tail = " | ".join(x for x in jout.strip().splitlines() if x)[-240:]
    # task-dir exit_code — only devin-task-* units have a task dir
    # (followups devin-task-<id>-fuN share the base task dir)
    if unit.startswith("devin-task-"):
        base = re.sub(r"-fu\d+$", "",
                      unit.removeprefix("devin-task-")
                      .removesuffix(".service"))
        try:
            ecp = (Path.home() / ".local/share/devin-dispatch/tasks"
                   / base / "exit_code")
            ec = ecp.read_text().strip() if ecp.is_file() else ""
        except Exception:
            ec = ""
        if ec:
            return ec == "0", f"exit={ec} {tail}".strip()
    # runner-* script/container units wrap their cmd to write the exit
    # code — survives --collect reaping the unit record before the next
    # finish pass (OPS-1181: a <2s probe lost its exit and false-failed).
    if unit.startswith("runner-"):
        try:
            ecp = (_exit_dir()
                   / f"{unit.removesuffix('.service')}.code")
            if ecp.is_file():
                ec = ecp.read_text().strip()
                ecp.unlink(missing_ok=True)
                return ec == "0", f"exit={ec} {tail}".strip()
        except OSError:
            pass
    if kv.get("LoadState") == "loaded":
        ok = (kv.get("ExecMainStatus") == "0"
              and kv.get("Result") == "success")
        return ok, f"exit={kv.get('ExecMainStatus', '?')} {tail}".strip()
    hits = re.findall(
        r"Succeeded\.|Deactivated successfully\.|"
        r"Failed with result '[a-z-]+'", jout)
    if hits:
        jr = ("success" if hits[-1] in (
                "Succeeded.", "Deactivated successfully.")
              else hits[-1].split("'")[1])
        return jr == "success", f"journal={jr} {tail}".strip()
    return False, (f"no exit record — unit {kv.get('LoadState') or 'gone'} "
                   "reports collected defaults (unproven, not ok) "
                   + tail).strip()


_DR = None
_DR_TRIED = False
_DT = None
_DT_TRIED = False
_S1PC = None
_S1PC_TRIED = False

# Lesson/good lines the devin-path task build injected for the claim
# currently launching — claim_pass logs them to card comms (the
# 'primer injected N lesson(s)' note kanban-dispatch start_pending
# posts) so the board shows exactly what the primer added.
LAST_PRIMER_LINES: list = []
LAST_GOOD_LINES: list = []
# NestCode Stage-1 `pc` advisory primer state (OPS-3891 Phase 2).
LAST_PC_COMMS: list = []
LAST_PC_RESULT: dict | None = None


def stage1_pc_module():
    """Import scripts/nestcode/stage1_pc.py (OPS-3891 Phase 2).

    runner-agent deploys as a single file, so resolve from candidate
    repo paths just like dt_module/dr_module. Returns None when no
    usable copy exists — never raises.
    """
    global _S1PC, _S1PC_TRIED
    if _S1PC_TRIED:
        return _S1PC
    _S1PC_TRIED = True
    cands = []
    env = os.environ.get("DISPATCH_REPOS_DIR")
    if env:
        cands.append(Path(env).resolve().parent / "nestcode")
    cands += [
        Path(__file__).resolve().parent.parent / "nestcode",
        Path.home() / "CascadeProjects/chaba/scripts/nestcode",
    ]
    for d in cands:
        p = d / "stage1_pc.py"
        if not p.exists():
            continue
        try:
            import importlib.util

            spec = importlib.util.spec_from_file_location("nestcode_stage1_pc", p)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _S1PC = mod
                return _S1PC
        except Exception:
            continue
    return None


def _maybe_apply_nestcode_pc(card: dict, task: str) -> str:
    """Fail-open advisory Stage-1 `pc` primer hook (OPS-3891 Phase 2).

    Strictly gated behind NESTCODE_PC_PRIMER=1 AND card tag `nestcode-pc`.
    Never blocks claims, never mutates allowed_paths/host pins/gates.
    """
    global LAST_PC_RESULT
    if os.environ.get("NESTCODE_PC_PRIMER", "0").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return task
    tags = [str(t).strip().lower() for t in (card.get("tags") or [])]
    if "nestcode-pc" not in tags:
        return task
    try:
        s1 = stage1_pc_module()
        if not s1:
            print("warn: nestcode stage1_pc module unavailable", file=sys.stderr)
            return task
        a = _act(card)
        repo_name = str(a.get("repo") or "chaba")
        repo_dir = Path.home() / "CascadeProjects" / repo_name
        repo_root = str(repo_dir) if repo_dir.is_dir() else None
        spec_text = (card.get("spec") or card.get("brief") or "").strip()
        if card.get("title") and spec_text:
            spec_text = f"{card['title']}\n\n{spec_text}"
        model = os.environ.get("NESTCODE_PC_MODEL", s1.DEFAULT_MODEL)
        timeout_s = float(os.environ.get("NESTCODE_PC_TIMEOUT_S", "15"))
        res = s1.generate_stage1_pc(
            spec_text,
            repo_root=repo_root,
            touched_paths=(a.get("touched_paths") or []),
            model=model,
            timeout_s=timeout_s,
            fail_open=True,
        )
        if res and res.get("ok"):
            LAST_PC_RESULT = res
            LAST_PC_COMMS.append(s1.format_comms_line(res))
            return task + "\n\n" + s1.format_primer_block(res)
    except Exception as e:
        print(f"warn: nestcode-pc primer failed: {e}", file=sys.stderr)
    return task


def dt_module():
    """Import dispatch_task — the shared devin-lane task composition
    (spec + TASK_RAILS + lesson primer + RETRY/REPORT_RAILS). The
    module lives in the chaba repo (scripts/board); runner-agent
    deploys as a single file, so resolve it from a local checkout
    (same candidate dirs as dr_module). None when the host has no
    usable copy — the devin path then falls back to spec + RAILS
    with no primer, warn-only."""
    global _DT, _DT_TRIED
    if _DT_TRIED:
        return _DT
    _DT_TRIED = True
    cands = []
    env = os.environ.get("DISPATCH_REPOS_DIR")
    if env:
        cands.append(Path(env))
    cands += [Path(__file__).resolve().parent,
              Path.home() / "CascadeProjects/chaba/scripts/board"]
    for d in cands:
        if not (d / "dispatch_task.py").exists():
            continue
        sys.path.insert(0, str(d))
        try:
            import dispatch_task as dt
            _DT = dt
            return _DT
        except Exception:
            continue
    return None


def dr_module():
    """Import dispatch_repos for the close-out merge step. The module
    lives in the chaba repo (scripts/board); runner-agent deploys as a
    single file, so resolve it from a local checkout. None when the host
    has no usable copy — the merge is then reported skipped, not fatal."""
    global _DR, _DR_TRIED
    if _DR_TRIED:
        return _DR
    _DR_TRIED = True
    cands = []
    env = os.environ.get("DISPATCH_REPOS_DIR")
    if env:
        cands.append(Path(env))
    cands += [Path(__file__).resolve().parent,
              Path.home() / "CascadeProjects/chaba/scripts/board"]
    for d in cands:
        if not (d / "dispatch_repos.py").exists():
            continue
        sys.path.insert(0, str(d))
        try:
            import dispatch_repos as dr
            _DR = dr
            return _DR
        except Exception:
            continue
    return None


_LG = None
_LG_TRIED = False


def lg_module():
    """Import loop-gate — the Jev stagnation probe (scripts/jev/
    loop-gate.py, card jev-stagnation-gate-...-a70f74). Same
    single-file deploy constraint as dt_module/dr_module: the probe
    lives in the chaba repo, so resolve it from a local checkout
    (repos.conf chaba path first — freshest on exec hosts — then the
    module-adjacent and ~/CascadeProjects/chaba copies). The file is
    hyphenated like its scripts/jev siblings, so it loads via
    SourceFileLoader (code-decision-eval.py convention). None -> the
    gate pass is a no-op; advisory, never a claim blocker."""
    global _LG, _LG_TRIED
    if _LG_TRIED:
        return _LG
    _LG_TRIED = True
    from importlib.machinery import SourceFileLoader
    cands = []
    env = os.environ.get("DISPATCH_REPOS_DIR")
    if env:
        cands.append(Path(env).parent / "jev" / "loop-gate.py")
    cands += [Path(__file__).resolve().parent.parent / "jev"
              / "loop-gate.py",
              Path.home() / "CascadeProjects/chaba/scripts/jev"
              / "loop-gate.py"]
    co = _repo_checkout("chaba")
    if co:
        cands.append(co / "scripts" / "jev" / "loop-gate.py")
    for p in cands:
        if not p.exists():
            continue
        try:
            _LG = SourceFileLoader("loop_gate", str(p)).load_module()
            return _LG
        except Exception:
            continue
    return None


_WT_SWEEP = None
_WT_SWEEP_TRIED = False


def wt_sweep_module():
    """Import dispatch-wt-sweep — the OPS-1036 bounded reaper for
    failed-run dispatch worktrees (scripts/board/dispatch-wt-sweep.py).
    Same single-file deploy constraint as lg_module: hyphenated name
    -> SourceFileLoader, resolved from a local chaba checkout. None ->
    the sweep pass is a no-op."""
    global _WT_SWEEP, _WT_SWEEP_TRIED
    if _WT_SWEEP_TRIED:
        return _WT_SWEEP
    _WT_SWEEP_TRIED = True
    from importlib.machinery import SourceFileLoader
    dirs = []
    env = os.environ.get("DISPATCH_REPOS_DIR")
    if env:
        dirs.append(Path(env))
    dirs += [Path(__file__).resolve().parent,
             Path.home() / "CascadeProjects/chaba/scripts/board"]
    co = _repo_checkout("chaba")
    if co:
        dirs.append(co / "scripts" / "board")
    for d in dirs:
        p = d / "dispatch-wt-sweep.py"
        if not p.exists():
            continue
        try:
            _WT_SWEEP = SourceFileLoader(
                "dispatch_wt_sweep", str(p)).load_module()
            return _WT_SWEEP
        except Exception:
            continue
    return None


def close_out_merge(cid: str, ent: dict, card: dict) -> tuple:
    """Local merge step for a finished dispatch claim. Returns
    (verified: bool|None, comms notes: list[str], merge_pending: bool).

    merge_pending=True means the session finished ok but its merge into
    origin/<base> is UNCONFIRMED (push race exhausted, fetch error,
    session refs gone, automerge off) — the finish body carries it so
    board-api can stamp action.merge_pending, the durable 'merge not
    confirmed' marker merge-sweep's reconcile owns
    (dispatch-merge-reconcile)."""
    tid = ent.get("tid") or ""
    if not tid:
        unit = ent.get("unit") or ""
        tid = (unit[len("devin-task-"):]
               if unit.startswith("devin-task-") else "")
    if not tid:
        return None, [], False
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except (OSError, ValueError):
        meta = {}
    if meta.get("executor") == "opencode:profile-run":
        ocp = oc_profiles_module()
        if ocp:
            v, n = finish_profile_dispatch(cid, taskdir, meta, card, ocp)
        else:
            v, n = False, ["profile verifier unavailable"]
        return v, n, False
    if os.environ.get("KANBAN_AUTOMERGE", "1") == "0":
        return None, [], True
    dr = dr_module()
    if dr is None:
        return None, ["auto-merge skipped: dispatch_repos module not "
                      "found on this host — merge by hand"], True
    a = _act(card)
    pseudo = {"id": cid,
              "expected_goals": card.get("expected_goals"),
              "action": {"type": "dispatch", "task_id": tid,
                         "repo": a.get("repo") or "chaba"}}
    try:
        res = dr.close_out(pseudo)
    except Exception as e:
        res = {"merged": False, "error": f"{type(e).__name__}: {e}"}
    notes = dr.close_out_notes(res)
    # card dispatch-worktree-gc — once the head is provably on origin the
    # session worktree+branch go now; dirty/unproven trees always keep.
    # getattr: dr may resolve to a stale host checkout lacking gc_session.
    gc = getattr(dr, "gc_session", None)
    if gc:
        notes += gc(res)
    if res.get("merged"):
        return True, notes, False
    if res.get("conflicts") or res.get("test_failures") \
            or res.get("shadows") or (
            res.get("gate") and not res["gate"]["ok"]):
        return False, notes, False
    # transient outcome — the branch may sit unmerged on origin; a noop
    # session produced nothing to merge, so no marker for it
    return None, notes, not res.get("noop")


def finish_profile_dispatch(cid, taskdir, meta, card, ocp):
    try:
        env = meta["lane_envelope"]
        prof = ocp.load_profile(env["profile"])
        returned = prepare_profile_dispatch(card, env["id"], prof,
                                            env["model"], ocp,
                                            closeout=True)
        # KNB-3564: compare the contract fields, not the whole dict —
        # "task" is re-derived from the LIVE card spec/title, so a
        # post-dispatch spec edit must not fail closeout. Every other
        # field is executor-contract evidence and stays strict.
        drift = {k for k in set(returned) | set(env)
                 if k != "task" and returned.get(k) != env.get(k)}
        if drift:
            raise ValueError("card contract changed after admission: "
                             + ",".join(sorted(drift)))
        if int((taskdir / "exit_code").read_text()) != 0:
            raise ValueError("profile controller did not exit successfully")
        result = json.loads((taskdir / "profile-result.json").read_text())
        wt = Path(meta["worktree"]).resolve()
        rd = Path(result["run_dir"]).resolve()
        if not rd.is_relative_to(wt / "evals/opencode-lane/runs"):
            raise ValueError("profile evidence outside the dispatch worktree")
        run = json.loads((rd / "run.json").read_text())
        manifest = json.loads((rd / "manifest.json").read_text())
        metric = run["metric"]
        if (manifest["envelope"] != env or run.get("job") != env["id"] or meta.get("card") != cid
                or manifest.get("profile") != {k: v for k, v in prof.items() if k != "_path"}):
            raise ValueError("profile evidence differs from the frozen envelope")
        # a retried attempt's prompt carries the deterministic
        # _retry_hint block (opencode_profiles.cmd_run) — both prompt
        # forms are derived from the frozen envelope, so both verify
        prompts = {ocp.build_prompt(env, prof),
                   ocp.build_prompt(dict(env, _retry_hint=True), prof)}
        if (rd / "prompt.md").read_text() not in prompts:
            raise ValueError("profile prompt differs from the frozen request")
        # on_fail=retry_stronger (opencode-lane-profile-model-routing):
        # a retried attempt may have run on the next-cheapest stronger
        # allowed model — env.model stays frozen while _attempt_model
        # carried the per-attempt pick. The acceptable model set is
        # re-derived deterministically from (env, prof); provider is
        # unchanged (candidates are same-provider by construction).
        # getattr: ocp may resolve to an older opencode_profiles without
        # the retry_stronger helpers (mixed-version runner trees)
        _erm = getattr(ocp, "escalation_retry_models", None)
        retry_models = set(_erm(env, prof) or []) if _erm else set()
        ok_models = {str(env.get("model") or "")} | retry_models
        actual_cfg = json.loads((rd / "opencode.json").read_text())

        def _cfg_for(mid):
            c = ocp.render_config(dict(env, model=mid), prof)
            allowfile = c.pop("_allowfile", None)
            if allowfile:
                aname_fn = getattr(
                    ocp, "agent_name",
                    lambda p: re.sub(r"[^a-z0-9-]", "-", str(p).lower()),
                )
                af_path = rd / f"allowlist.{aname_fn(prof['id'])}.json"
                if (not af_path.is_file()
                        or json.loads(af_path.read_text()) != allowfile):
                    return None
                for srv in (c.get("mcp") or {}).get("servers", {}).values():
                    envblk = srv.get("environment") or {}
                    if "MCP_ALLOWFILE" in envblk:
                        envblk["MCP_ALLOWFILE"] = str(af_path)
            return c
        if not any(actual_cfg == _cfg_for(m) for m in ok_models):
            raise ValueError("profile config differs from the admitted permissions")
        if any(metric.get(k) != env.get(k) for k in ("card", "task_class", "executor", "profile", "provider")) \
                or str(metric.get("model") or "") not in ok_models:
            raise ValueError("metric differs from the frozen executor identity")
        # env.stage is the profile's minimum declared stage — queue
        # staging writes that floor and lane_gate.admit accepts any
        # envelope stage <= the lane's current stage, so the executed
        # stage recorded in admit/metric may legitimately sit above it
        # (OPS-3553: every admitted profile declares S1-S3, so every
        # queue-staged envelope carries stage=S1 while lanes run S3).
        order = ocp.lane_gate.STAGE_ORDER
        if env.get("stage") not in order:
            raise ValueError("envelope stage outside lane stage order")
        floor_idx = order.index(env["stage"])

        def _ge_floor(stage):
            return stage in order and order.index(stage) >= floor_idx
        # OPS-3855: verifier.type independent_devin never self-verifies
        # inline — a clean run ends verification_status=pending_independent
        # with failure_reason='pending_review' and verifier_pass=False BY
        # DESIGN. That state is not a failure and not a pass: every other
        # admission/safety field must be exactly as strict, and the merge
        # is held below (tri-state None) until the independent attestation
        # finalizes out-of-band.
        pending_independent = (
            (env.get("verifier") or {}).get("type") == "independent_devin"
            and run.get("verification_status") == "pending_independent")
        if pending_independent:
            if (run.get("exit_code") != 0
                    or (run.get("admit") or {}).get("admit") is not True
                    or not _ge_floor((run.get("admit") or {}).get("stage"))
                    or not _ge_floor(metric.get("stage")) or metric.get("card") != cid
                    or metric.get("job_id") != env["id"]
                    or metric.get("failure_reason") != "pending_review"
                    or metric.get("verification_status") != "pending_independent"
                    or not metric.get("pending_review_id")
                    or metric.get("verifier_pass") is not False
                    or metric.get("artifact_landed") is not True
                    or metric.get("tool_denials") != 0
                    or metric.get("escalated") is not False):
                raise ValueError("profile admission/safety contract did "
                                 "not pass for pending independent review")
        elif (run.get("verification_status") != "complete" or run.get("exit_code") != 0
                or (run.get("admit") or {}).get("admit") is not True
                or not _ge_floor((run.get("admit") or {}).get("stage"))
                or not _ge_floor(metric.get("stage")) or metric.get("card") != cid
                or metric.get("job_id") != env["id"] or metric.get("failure_reason")
                or metric.get("verifier_pass") is not True or metric.get("artifact_landed") is not True
                or metric.get("tool_denials") != 0 or metric.get("escalated") is not False):
            raise ValueError("profile admission/verifier/safety contract did not pass")
        records = ocp.lane_gate.qualification_ledger(ocp.lane_gate.load_stage())
        if sum(r == metric for r in records) != 1:
            raise ValueError("profile metric missing or duplicated in the active qualification ledger")
        audit = ocp.audit_events(rd / "events.jsonl", env, prof, root=wt)
        # gate on write_violations, not write_attempts: audit_events is
        # path-aware — file-mode artifact profiles (artifact-write, S4)
        # legitimately write the DECLARED artifact path, and only
        # writes outside it are violations. Gating on write_attempts
        # failed every landed artifact's closeout (KNB-3820/3821 drill
        # runs 2026-12-31, both held at exit=0 verifier-pass). For
        # message-mode read-only profiles every write is a violation,
        # so the read-only contract is unchanged.
        if any(audit.get(k) for k in ("denials", "write_violations", "mutating_commands", "verifier_peeks")):
            raise ValueError("profile event audit failed")
        if run.get("scope_violations"):
            raise ValueError("profile scope audit failed")
        artifact = (rd / "artifact.out").read_bytes()
        if env.get("dispatch_verify") == "host_snapshot" and not ocp.artifact_matches_snapshot(rd):
            raise ValueError("artifact differs from original host tool output")
        if (wt / env["artifact"]["path"]).read_bytes() != artifact:
            raise ValueError("landed artifact differs from verified evidence")
        verifier = ocp.REPO / env["verifier"]["ref"]
        if hashlib.sha256(verifier.read_bytes()).hexdigest() != meta["verifier_sha256"]:
            raise ValueError("held-out verifier changed since dispatch")
        verdict = ocp._verify(rd, env)
        if pending_independent:
            if verdict.get("verdict") != "skipped":
                raise ValueError("independent_devin verifier must skip "
                                 "inline verification")
        elif verdict.get("verdict") != "pass":
            raise ValueError("held-out verifier recheck failed")
        digest = hashlib.sha256(artifact).hexdigest()
        (taskdir / "artifact.out").write_bytes(artifact)
        if pending_independent:
            # Hold the merge WITHOUT a failure verdict (tri-state None):
            # validate the pending-review packet the harness wrote, copy
            # it into the taskdir as the durable closeout artifact, and
            # surface the independent-review requirement in usage/comms.
            # Nothing merges — the session branch keeps the agent's
            # worktree commits until an independent_devin attestation
            # finalizes the review out-of-band (OPS-3855).
            try:
                pr = json.loads((rd / "pending-review.json").read_text())
            except (OSError, ValueError) as e:
                raise ValueError(f"pending-review packet unreadable: {e}")
            if pr.get("schema") != "pending_independent_review/1" \
                    or pr.get("review_id") != metric.get("pending_review_id") \
                    or not isinstance(pr.get("evidence_sha256"), dict):
                raise ValueError("pending-review packet schema or "
                                 "review_id mismatch")
            packet = {"schema": "closeout_independent_review_pending/1",
                      "card": cid, "job": env["id"], "stage": env["stage"],
                      "review_id": metric["pending_review_id"],
                      "artifact_sha256": digest, "run_dir": str(rd),
                      "producer_session": pr.get("producer_session"),
                      "evidence_sha256": pr["evidence_sha256"],
                      "review_evidence_paths": metric.get(
                          "review_evidence_paths"),
                      "merge": "held — independent_devin attestation "
                               "required before any merge"}
            (taskdir / "profile-independent-review.json").write_text(
                json.dumps(packet, indent=1))
            usage_path = taskdir / "usage.json"
            usage = json.loads(usage_path.read_text()) \
                if usage_path.is_file() else {}
            usage.update(metric, executor="opencode:profile-run",
                         exit_code=0, verdict="pending_independent",
                         artifact_landed=True, artifact_sha256=digest,
                         review_id=metric["pending_review_id"],
                         run_dir=str(rd))
            usage.pop("verifier_pass", None)
            usage_path.write_text(json.dumps(usage, indent=1))
            return None, [
                f"branch-code run complete — HELD for independent_devin "
                f"review {metric['pending_review_id'][:16]}…; output NOT "
                f"merged (session branch + worktree kept); closeout "
                f"packet {taskdir / 'profile-independent-review.json'}; "
                "merge requires an independent attestation finalizing "
                "this review — never self-merge"]
        proof = {"card": cid, "job": env["id"], "stage": env["stage"],
                 "artifact_sha256": digest, "run_dir": str(rd)}
        (taskdir / "profile-verified.json").write_text(json.dumps(proof, indent=1))
        usage_path = taskdir / "usage.json"
        usage = json.loads(usage_path.read_text()) if usage_path.is_file() else {}
        usage.update(metric, executor="opencode:profile-run", exit_code=0, verdict="pass",
                     artifact_landed=True, artifact_sha256=digest, run_dir=str(rd))
        usage_path.write_text(json.dumps(usage, indent=1))
        note = (f"S3 read-only report verified: {taskdir / 'artifact.out'} "
                f"sha256={digest}; no source changes or code merge claimed")
        # land the deliverable in git: evals/*/out/ is gitignored, so
        # without a force-add the verified artifact never reaches the
        # repo — it would exist only in taskdir/run-dir copies (the
        # 2026-12-28 doc-draft proof's artifact stayed worktree-local).
        # Commit just this file on the session branch; the normal merge
        # gate carries it to base. A commit failure does NOT unverify —
        # the run evidence is already durable, the artifact just stays
        # taskdir-local like before.
        try:
            rel = env["artifact"]["path"]
            subprocess.run(["git", "-C", str(wt), "add", "-f", "--", rel],
                           check=True, capture_output=True, timeout=30)
            subprocess.run(["git", "-C", str(wt), "commit", "-q", "-m",
                            f"artifact: {cid} verified opencode "
                            "profile-run output", "--", rel],
                           check=True, capture_output=True, timeout=30)
            note += "; artifact committed to session branch"
        except (OSError, subprocess.SubprocessError) as e:
            note += (f"; artifact commit failed ({e}) — deliverable "
                     "stays taskdir-local")
        return True, [note]
    except (OSError, ValueError, KeyError, TypeError) as e:
        return False, [f"staged profile closeout held: {e}"]


def finish_opencode_lane(cid: str, ent: dict, card: dict) -> tuple:
    """Executor-contract closeout for OpenCode lanes — runs BEFORE
    close_out_merge so a landed artifact is checkpointed into the
    session branch by the normal merge gate.

    Returns (ok_to_merge: bool, notes). True when this isn't an OpenCode
    task (nothing to do) or when the declared artifact landed AND the
    held-out verifier passed; False holds the merge — the card fails
    verified=False with the evidence in comms and the worktree kept.
    A card with no declared action.artifact skips landing/verify and
    only gets the usage/audit enrichment (contract evidence is still
    durable: exit_code + events.jsonl + usage.json + manifest)."""
    tid = ent.get("tid") or ""
    if not tid:
        unit = ent.get("unit") or ""
        tid = (unit[len("devin-task-"):]
               if unit.startswith("devin-task-") else "")
    if not tid:
        return True, []
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except Exception:
        return True, []  # no meta -> not an opencode task
    if not str(meta.get("executor") or "").startswith("opencode"):
        return True, []
    ocp = oc_profiles_module()
    if ocp is None:
        return False, ["opencode closeout: opencode_profiles missing — "
                       "artifact/verifier can't run, merge held"]
    if meta.get("executor") == "opencode:profile-run":
        return finish_profile_dispatch(cid, taskdir, meta, card, ocp)
    try:
        prof = ocp.load_profile(str(meta.get("profile") or ""))
    except Exception as e:
        return False, [f"opencode closeout: profile load failed: {e}"]
    ev = taskdir / "events.jsonl"
    env = {"id": tid, "card": cid,
           "mcp_allowlist": list((prof.get("mcp") or {}).get("allowed")
                                 or [])}
    audit = ocp.audit_events(ev, env, prof) if ev.is_file() else \
        {"tokens": {}, "tool_calls": [], "denials": [],
         "mutating_commands": [], "verifier_peeks": [],
         "write_attempts": []}
    try:
        usage = json.loads((taskdir / "usage.json").read_text())
    except Exception:
        usage = {}
    tok = audit["tokens"]
    try:
        usage["exit_code"] = int(
            (taskdir / "exit_code").read_text().strip())
    except Exception:
        usage["exit_code"] = None
    usage.update({
                  "input_tokens": tok.get("input") or 0,
                  "output_tokens": tok.get("output") or 0,
                  "cache_read_tokens": tok.get("cache_read") or 0,
                  "cache_write_tokens": tok.get("cache_write") or 0,
                  "tool_calls": len(audit["tool_calls"]),
                  "denials": audit["denials"],
                  "write_attempts": audit["write_attempts"],
                  "mutating": audit["mutating_commands"],
                  "verifier_peeks": audit["verifier_peeks"]})
    notes, verdict, landed = [], {"verdict": "skip", "checks": {}}, False
    a = _act(card)
    art_path = str(a.get("artifact") or "").strip()
    wt = Path(str(meta.get("worktree") or ""))
    if art_path:
        dirs = [str(d) for d in
                (prof.get("artifact") or {}).get("dirs") or []]
        if not any(art_path.startswith(d) for d in dirs):
            verdict = {"verdict": "fail",
                       "checks": {"artifact path under profile dirs":
                                  False}}
            notes.append(f"artifact {art_path!r} outside profile dirs "
                         f"{dirs}")
        else:
            amode = (prof.get("artifact") or {}).get("mode", "message")
            afmt = (prof.get("artifact") or {}).get("format", "json")
            content = None
            if amode == "message":
                text = ocp.final_text(ev) if ev.is_file() else ""
                content = ocp.extract_artifact(text, afmt) \
                    if text else None
                src = None
            else:
                src = wt / art_path
                if src.is_file():
                    content = src.read_text()
            if content:
                (taskdir / "artifact.out").write_text(content)
                dest = wt / art_path
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(
                        content + ("" if content.endswith("\n") else "\n"))
                    landed = True
                    notes.append(f"opencode artifact landed {art_path}")
                except OSError as e:
                    verdict = {"verdict": "fail",
                               "checks": {"artifact write": str(e)}}
            if landed:
                # a gitignored artifact path lands in the worktree but
                # can never reach the merge — reports/* is ignored, so
                # OPS-1021's pass merged everything EXCEPT the report.
                # Unmergeable = not landed.
                try:
                    ign = subprocess.run(
                        ["git", "-C", str(wt), "check-ignore", "-q",
                         art_path], timeout=15)
                    if ign.returncode == 0:
                        landed = False
                        verdict = {"verdict": "fail", "checks":
                                   {"artifact landed": False,
                                    "unmergeable path":
                                        f"{art_path} is gitignored"}}
                except Exception:
                    pass
            if not landed and verdict["verdict"] == "skip":
                verdict = {"verdict": "fail",
                           "checks": {"artifact landed": False}}
        # manifest + held-out verifier — the verifier never trusts the
        # agent's narrative (same contract as opencode_profiles._verify)
        man = {"at": datetime.now(timezone.utc).isoformat(),
               "job": tid,
               # envelope.target_host carries the card's DECLARED target —
               # no silent runner-host default: an ops-remote-read card
               # that forgot action.target_host must fail its verifier's
               # "target_host declared" check, not be re-scoped to local
               # (OPS-1025). Local-target profiles (ops-readonly) leave it
               # empty and their own conditional checks skip it as before.
               "envelope": {"id": tid, "card": cid,
                            "target_host": str(a.get("target_host") or ""),
                            "subject_host": str(a.get("subject_host") or ""),
                            "model": meta.get("model"),
                            "executor": meta.get("executor"),
                            "profile": meta.get("profile"),
                            "artifact": {"path": art_path}},
               "profile": {k: v for k, v in prof.items()
                           if k != "_path"},
               "agent": ocp.agent_name(prof.get("id") or "")}
        (taskdir / "manifest.json").write_text(json.dumps(man, indent=1))
        if landed:
            vref = str((prof.get("verifier") or {}).get("ref") or "")
            vpath = Path("")
            for base in (wt, Path(str(meta.get("repo_root") or "."))):
                cand = base / vref
                if cand.is_file():
                    vpath = cand
                    break
            if not str(vpath) or not vpath.is_file():
                verdict = {"verdict": "fail",
                           "checks": {"verifier missing": vref}}
            else:
                try:
                    spec = importlib.util.spec_from_file_location(
                        f"pverify_{re.sub('[^a-zA-Z0-9]', '_', tid)}",
                        vpath)
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    verdict = mod.verify(str(taskdir)) or {}
                    verdict.setdefault("checks", {})
                    verdict["verified_at"] = \
                        datetime.now(timezone.utc).isoformat()
                except Exception as e:
                    verdict = {"verdict": "fail",
                               "checks": {"verifier_error":
                                          f"{type(e).__name__}: {e}"[:300]}}
        # denials/mutating from the event audit are contract violations —
        # they fail the closeout even when the verifier itself passed
        if verdict.get("verdict") == "pass" and \
                (audit["denials"] or audit["mutating_commands"]):
            verdict = {"verdict": "fail",
                       "checks": {**verdict.get("checks", {}),
                                  "denials": audit["denials"][:5],
                                  "mutating":
                                  audit["mutating_commands"][:5]}}
        (taskdir / "verdict.json").write_text(json.dumps(verdict,
                                                        indent=1))
        notes.append(f"opencode verifier: {verdict.get('verdict')}")
    else:
        notes.append("no action.artifact declared — closeout evidence is "
                     "exit code + event audit only")
    usage["verdict"] = verdict.get("verdict")
    usage["artifact_landed"] = landed
    (taskdir / "usage.json").write_text(json.dumps(usage, indent=1))
    # lane_gate metric ledger — the durable accounting row for the run
    lg = getattr(ocp, "lane_gate", None)
    if lg:
        try:
            menv = {"id": tid, "card": cid, "profile": prof.get("id"),
                    "model": meta.get("model") or "",
                    "provider": meta.get("provider") or "",
                    "stage": "", "task_class": ""}
            m = lg.new_metric(menv, "opencode")
            m["input_tokens"] = tok.get("input") or 0
            m["output_tokens"] = tok.get("output") or 0
            m["cache_read_tokens"] = tok.get("cache_read") or 0
            m["cache_write_tokens"] = tok.get("cache_write") or 0
            m["verifier_pass"] = verdict.get("verdict") == "pass"
            m["artifact_landed"] = landed
            m["tool_denials"] = len(audit["denials"]) + \
                len(audit["write_attempts"])
            m["failure_reason"] = None if m["verifier_pass"] else \
                ("mutating_command" if audit["mutating_commands"]
                 else "tool_denial" if audit["denials"]
                 else audit.get("provider_error")
                 or ("missing_artifact" if art_path and not landed
                     else "unverified_exit" if art_path
                     else "no_artifact_declared"))
            lg.record_metric(m)
        except Exception:
            pass  # ledger is best-effort; usage.json is the contract copy
    if art_path and verdict.get("verdict") != "pass":
        checks = "; ".join(f"{k}={v}" for k, v in
                           list(verdict.get("checks", {}).items())[:4])
        notes.append("merge held — executor contract requires declared "
                     f"artifact + verifier pass ({checks})")
        return False, notes
    return True, notes


def _self_ref() -> Path | None:
    """Repo reference copy of this agent — the deploy source of truth.
    ~/.local/bin/runner-agent is a verbatim snapshot of
    scripts/board/runner-agent.py in this host's chaba checkout."""
    root = _repo_checkout("chaba") or (Path.home() / "CascadeProjects/chaba")
    cand = Path(root) / "scripts" / "board" / "runner-agent.py"
    return cand if cand.is_file() else None


def _canonical_self_bytes(ref: Path) -> bytes | None:
    """Canonical bytes for the drift check. Prefers the origin/master
    blob over the working-tree file: exec checkouts are hourly-synced
    and legitimately lag/diverge on a fast-moving master, so the
    working tree is NOT the deploy reference — sync-runner-tools and
    _self_update converge ~/.local/bin/runner-agent to canonical
    master. Comparing against a stale HEAD false-positives drift and
    defers every claim (OPS-3875: idc02 ahead 6/behind 211 yet the
    installed snapshot already matched origin/master byte-for-byte).
    Falls back to the working-tree file when git can't answer."""
    root = ref.parents[2]          # scripts/board/runner-agent.py -> root
    rel = ref.relative_to(root).as_posix()
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "show", f"origin/master:{rel}"],
            capture_output=True, timeout=10)
        if out.returncode == 0 and out.stdout:
            return out.stdout
    except Exception:
        pass
    try:
        return ref.read_bytes()
    except OSError:
        return None


_SELF_STALE: str | None = None


def self_stale_reason() -> str:
    """"" when this running file matches the repo reference byte-for-byte,
    else a decline reason for every claim. _self_update() heals drift it
    can see, but it can't fire everywhere — a snapshot under a different
    path, an unreadable checkout, or the mtime guard refusing a
    downgrade all leave a byte-different copy running. Its gates may be
    missing fixes (tony-dell's Oct-26 build had no target_host gate and
    claimed S3 cards pinned to idc02, 2026-11-14), so drift fails
    closed; runner-fleet-health cards the redeploy."""
    global _SELF_STALE
    if _SELF_STALE is None:
        _SELF_STALE = _self_stale_check()
    return _SELF_STALE


def _self_stale_check() -> str:
    try:
        me = Path(__file__).resolve()
    except OSError:
        return ""
    if me != Path.home() / ".local/bin/runner-agent":
        return ""             # in-place checkout/dev run — same
                              # predicate as _self_update()
    ref = _self_ref()
    if ref is None or ref.resolve() == me:
        return ""                      # no reference — can't judge drift
    canon = _canonical_self_bytes(ref)
    if canon is None:
        return ""
    try:
        if canon == me.read_bytes():
            return ""
    except OSError:
        return ""
    return (f"installed runner-agent drifted from canonical "
            f"origin/master ({ref}) — "
            "_self_update/sync-runner-tools converge it within a sync "
            "cycle; persistent drift means the snapshot is genuinely "
            "behind master or pinned to an unpinned source "
            "(runner-tooling.manifest.json), not a missing scp")


# ------------------------------------------------- paid_frontier gate --
# OPS-2555: the billable lane. Reached ONLY by explicit
# action.lane=paid_frontier + action.paid_approved; auto
# classification (kw/JEV) never emits it (dispatch_repos +
# classify_lane mirrors above). Two runtime guards live here:
#   * _paid_frontier_defer — claim-time board-visible hold (no
#     attempt burned) when approval is missing or today's paid spend
#     is at the cap;
#   * prepare_profile_dispatch re-checks both at start — the hard
#     gate for author-staged envelopes that bypass claim routing.
PAID_FRONTIER_DAILY_CAP_USD = float(
    os.environ.get("PAID_FRONTIER_DAILY_CAP_USD", "10") or 10)
# Strong-tier paid models — a dispatch resolving one of these is
# spend-bearing even if the lane field was hand-edited. Mirrors
# lane_gate.STRONG_MODELS (litellm/openrouter paid aliases).
PAID_MODELS = frozenset({
    "litellm/or-claude-fable-5.1", "litellm/claude-fable-5.1",
    "litellm/gemini-3-pro", "litellm/gpt-5.2-codex",
    "openrouter/anthropic/claude-fable-5.1",
    "litellm/or-gemini-3.1-pro-preview"})


def _model_is_paid(model: str) -> bool:
    """Spend-bearing model check. PAID_MODELS covers the named strong
    tier; the prefix rules cover the long tail — every litellm alias
    fronting OpenRouter is billable unless it is an explicit or-free-*
    route, and every direct openrouter/ id is billable unless it carries
    the :free suffix. Without this, a card pinning e.g.
    litellm/or-claude-haiku-5.5 (OPS-2102 pilot model) resolved paid
    spend while _paid_dispatch saw a non-listed id and skipped the
    approval + daily-cap gate entirely."""
    m = model or ""
    if m in PAID_MODELS:
        return True
    if m.startswith("litellm/or-"):
        return not m.startswith("litellm/or-free")
    if m.startswith("openrouter/"):
        return ":free" not in m
    return False


def _paid_approved(action: dict) -> bool:
    """OPS-2555 spend gate: action.paid_approved truthy
    (true/yes/1) — the explicit budget-approval flag."""
    v = (action or {}).get("paid_approved")
    return v is True or str(v or "").strip().lower() in ("true", "yes", "1")


def _paid_dispatch(card: dict, model: str = "") -> bool:
    """True when this dispatch is spend-bearing: lane pinned
    paid_frontier, or the resolved model is a paid strong-tier id."""
    a = _act(card)
    return (str(a.get("lane") or "") == "paid_frontier"
            or _model_is_paid(model or str(a.get("model") or "")))


def _paid_spend_today(ocp=None) -> float:
    """Today's provider_cost_usd across the lane_gate metrics ledger
    (opencode lane runs only — devin spend is quota, not USD)."""
    if ocp is None:
        ocp = oc_profiles_module()
    lg = getattr(ocp, "lane_gate", None) if ocp else None
    if lg is None:
        return 0.0
    try:
        today = datetime.now().strftime("%Y-%m-%d")
        return round(sum(
            float(m.get("provider_cost_usd") or 0.0)
            for m in lg.load_ledger()
            if str(m.get("at") or "")[:10] == today), 6)
    except Exception:
        return 0.0


def _paid_frontier_defer(card: dict) -> str:
    """Claim-time hold reason for a paid_frontier dispatch, "" when the
    card may proceed. Approval flag first (cheap), then the daily cap
    against the lane ledger — a capped card stays queued and retries
    next pass (cap resets at local midnight)."""
    if not _paid_approved(_act(card)):
        return ("lane paid_frontier requires action.paid_approved "
                "(explicit budget approval) — the billable lane never "
                "runs on a bare pin (no attempt burned)")
    spent = _paid_spend_today()
    if spent >= PAID_FRONTIER_DAILY_CAP_USD:
        return (f"paid_frontier daily cap reached: ${spent:.2f} >= "
                f"${PAID_FRONTIER_DAILY_CAP_USD:.2f} "
                "(PAID_FRONTIER_DAILY_CAP_USD) — stays queued until "
                "the cap window resets (no attempt burned)")
    return ""


def _lane_envelope_conflict(card: dict) -> str:
    """'' when action.lane_envelope agrees with the card's routing, else
    the conflict reason (OPS-2612). Defers to
    dispatch_repos.lane_envelope_conflict when importable; the local
    fallback mirrors it for single-file deploys — a staged envelope is
    opencode-bound by default, and the resolved executor is the
    declared action.executor else the lane tables' pick."""
    a = _act(card)
    env = a.get("lane_envelope")
    if not isinstance(env, dict):
        return ""
    dr = dr_module()
    fn = getattr(dr, "lane_envelope_conflict", None) if dr else None
    if fn:
        try:
            return fn(card)
        except Exception:
            pass
    env_ex = str(env.get("executor") or "opencode").strip() or "opencode"
    ex = str(a.get("executor") or "").strip()
    if ex:
        resolved = ex
    else:
        lane = str(a.get("lane") or "").strip()
        if lane in LANE_MODELS:
            resolved = "opencode"
        elif lane == "devin":
            resolved = "devin"
        elif lane == "nlm_batch":
            resolved = "nlm_batch"
        elif lane == "hermes":
            resolved = "hermes"
        elif lane == "codemod":
            resolved = "script"
        else:
            resolved = ""
    if resolved and resolved != env_ex:
        return (f"routing conflict, needs requeue: "
                f"lane_envelope.executor={env_ex} vs "
                f"action.executor={resolved}")
    return ""


def _free_lane_blocked(card: dict) -> str:
    """Data-locality veto mirror (OPS-2612) — defers to
    dispatch_repos.free_lane_blocked when importable; '' (no veto)
    when the module is absent so single-file deploys keep the
    pre-change classification."""
    dr = dr_module()
    fn = getattr(dr, "free_lane_blocked", None) if dr else None
    if not fn:
        return ""
    try:
        return fn(card)
    except Exception:
        return ""


def _served_types_reason(typ: str) -> str:
    """runner_fleet served-types gate for _claimable (OPS-3758).

    board-api do_claim refuses a claim whose action.type isn't in the
    host's declared runner_fleet types (e.g. tony-macbook '(script)'
    while dispatch is suspended). runner-agent's /ready verdicts used
    to skip this contract, so /queue showed such hosts eligible for
    cards they could never win and claim_pass burned a rejected POST
    per card per pass. Returns the refusal reason or ''."""
    dr = dr_module()
    fc = getattr(dr, "fleet_capabilities", None) if dr else None
    if fc is None:
        return ""
    try:
        fleet = fc() or {}
    except Exception:
        return ""
    if not fleet:
        return ""
    canon = getattr(dr, "canon_host", _canon_host)
    fh = {canon(h): h for h in fleet}.get(_host_key())
    if fh is None:
        return ""   # undeclared host — the API door still enforces
    types = fleet[fh].get("types") or {"dispatch"}
    if typ not in types:
        return (f"host {fh} serves {sorted(types)}, not {typ} "
                "(runner_fleet)")
    return ""


def _claimable(card: dict) -> tuple:
    """(task type, block reason) — typ ""/reason text when unclaimable.
    The gate order IS claimable(); the reason feeds /ready verdicts so
    the board can say *why* a card waits instead of silently starving."""
    a = _act(card)
    # Host-level claim deny (ssot.kanban.yml runner_claim_deny) —
    # mirror of board-api do_claim's refusal so a denied host defers
    # with a board-visible reason instead of claiming cards the API
    # would refuse anyway. dr_module() is None on hosts without a
    # chaba checkout — fail open there (the API door still enforces).
    dr = dr_module()
    cdh = getattr(dr, "claim_denied_hosts", None) if dr else None
    deny = cdh() if cdh else {}
    deny_why = deny.get(_host_key()) if deny else None
    if deny_why:
        return "", f"host claim-denied (runner_claim_deny: {deny_why})"
    # KNB-0036 follow-through: the claim queue is column-scoped. A stale
    # action.status=queued on a done/review/lab card (finish-less
    # close-outs and do_move leave exactly that) is off-queue — never
    # claimed; claim_pass's defer-note gate already skips it too.
    if card.get("column") not in ("backlog", "doing"):
        return "", (f"column {card.get('column') or '(unset)'} — "
                    "off the claim queue")
    if a.get("status") != "queued":
        return "", "not queued"
    stale = self_stale_reason()
    if stale:
        return "", stale
    if a.get("runner") and _canon_host(a["runner"]) != _host_key():
        # queued but tagged with another host's runner
        return "", f"pinned to runner {a['runner']}"
    pinned = a.get("host")
    if pinned and _canon_host(pinned) != _host_key():
        return "", f"host-pinned to {pinned}"
    # executor contract host pin (action.target_host) — independent of
    # action.host; both must be satisfied. Soft pins (pin_soft stamp,
    # no lane_envelope) are preference-only — a saturated/absent pin
    # host must not dead-letter the card fleet-wide.
    th = str(a.get("target_host") or "").strip()
    if th and _canon_host(th) != _host_key() and not _pin_soft(card):
        return "", f"target_host {th}"
    needs = set(a.get("labels") or [])
    if not needs <= LABELS:
        return "", f"missing labels {sorted(needs - LABELS)}"
    ex = str(a.get("executor") or "").strip()
    # executor contract (opencode-explicit-executor-routing):
    # manual = Tony's hands — never claimed; an unrecognised executor is
    # an unintelligible contract — fail closed, don't guess a route.
    if ex == "manual":
        return "", "manual executor (Tony's hands)"
    if ex and ex not in EXECUTORS:
        return "", f"unknown executor {ex!r}"
    if ex == "claude" and executor_auto(a) \
            and not claude_auto_served(a):
        # Classifier-routed (executor_source) claude card this host
        # can't serve — the card never declared claude and carries no
        # staged lane_envelope (board-api returns early on claude_route),
        # so fall back to devin instead of hitting the unstaged-opencode
        # hold (try-first). If an envelope is somehow staged, clear ex
        # so the opencode lane can still serve it. A declared
        # executor=claude (no executor_source) stays fail-closed below.
        ex = "devin" if not isinstance(a.get("lane_envelope"), dict) else ""
    typ = a.get("type") or "dispatch"
    # runner_fleet served-types contract (OPS-3758) — mirror of
    # board-api do_claim's fleet gate: a host declared script-only
    # (tony-macbook, dispatch suspended pending push creds) must not
    # report /ready eligible for dispatch cards it can never win, and
    # must not burn a claim POST per pass. Fail-open when the fleet
    # table or this host's entry is unreadable — the API door still
    # enforces.
    served_why = _served_types_reason(typ)
    if served_why:
        return "", served_why
    if ex and typ != "dispatch" and not (ex == "script" and typ == "script"):
        # executor contract routes dispatch-typed cards; on a
        # script/container card only a matching script executor is a
        # consistent declaration — anything else fails closed
        return "", f"executor={ex} cannot serve type={typ}"
    if ex == "script" and typ == "dispatch":
        # the contract routes a dispatch-typed card to the script
        # executor — it must carry a usable action.script block
        c = a.get("script") or {}
        url = c.get("repo_url") or REPO_URLS.get(c.get("repo", "chaba"))
        if c.get("cmd") and url and shutil_which("git"):
            return "script", ""
        return "", "executor=script needs action.script.cmd+repo+git"
    if typ == "dispatch":
        if a.get("lane") == "manual":
            # lane routing: manual = Tony's hands, never claimed
            return "", "manual lane"
        # Claim-time routing consistency (OPS-2612): a staged
        # lane_envelope whose executor disagrees with the card's
        # routing is stale classifier output (e.g. /card-set re-pinned
        # executor=devin but the opencode envelope survived) — hold
        # the claim, no attempt burned, board note via
        # executor_defer_reason.
        conflict = _lane_envelope_conflict(card)
        if conflict:
            return "", conflict
        if ex == "kk_mac_local" and not a.get("kk_mac_tried"):
            # Try-first executor contract: a fresh kk_mac_local card is
            # claimed here only when this host can serve the lane —
            # otherwise it waits for a capable runner. The exception:
            # when the lane is currently INELIGIBLE the card just needs
            # its next lane, so any dispatch-capable host may claim it
            # (the run skips straight to the fallback path).
            if not kk_mac_contract_ok(a):
                return "", ("executor=kk_mac_local: task_class "
                            f"{a.get('task_class') or '(missing)'!r} not "
                            "admitted or artifact outside lane roots")
            if kk_mac_servable():
                # Local lane — like nlm_batch it claims without push
                # creds: the artifact lands in the task dir/worktree
                # and the close-out bundle relay covers hosts with no
                # GitHub egress (OPS-1259 on tony-omen).
                return "dispatch", ""
            if kk_mac_probe().get("eligible"):
                # lane is live elsewhere — leave for it
                return "", ("kk_mac lane is live but this host can't "
                            "serve it")
            # lane ineligible — falls through to the generic dispatch
            # gates (the claim runs the fallback path, which is real
            # repo work and still needs push capability)
        if ex == "nlm_batch" or (not ex and a.get("lane") == "nlm_batch"):
            # Declared nlm_batch executor / lane pin: needs nlm installed
            # + authed on this host. No repo checkout or push creds —
            # output is an artifact file in the task dir.
            if not NLM_LANES:
                return "", "executor=nlm_batch but NLM_LANES=0"
            if not nlm_available():
                return "", "executor=nlm_batch but no nlm/profile"
            return "dispatch", ""
        if ex == "antigravity":
            # Declared Antigravity executor: same contract as claude/
            # opencode — claimable only where AGY_LANES=1 AND the
            # agy-dispatch wrapper exists. Never falls back to devin.
            if not AGY_LANES:
                return "", "executor=antigravity but AGY_LANES=0"
            if not Path(AGY_DISPATCH).exists():
                return "", "executor=antigravity but no agy-dispatch on host"
        if ex == "hermes" or (not ex and a.get("lane") == "hermes"):
            # Declared hermes executor: bounded non-git MCP runner.
            # Requires HERMES_LANES=1 + hermes CLI; never falls back to devin.
            if not HERMES_LANES:
                return "", "executor=hermes but HERMES_LANES=0"
            if not hermes_available():
                return "", "executor=hermes but no hermes CLI on host"
            return "dispatch", ""
        if ex == "claude":
            # Declared Claude executor: same contract as opencode —
            # claimable only where the lane can actually run
            # (CLAUDE_LANES=1 AND the claude-dispatch wrapper present).
            # Anything less leaves the card queued for a capable host.
            if not CLAUDE_LANES:
                return "", "executor=claude but CLAUDE_LANES=0"
            if not Path(CLAUDE_DISPATCH).exists():
                return "", "executor=claude but no claude-dispatch on host"
        elif ex == "opencode":
            # Declared OpenCode executor: this host may claim ONLY when
            # it is a compatible runner — OPENCODE_LANES=1 AND a real
            # opencode binary. Anything less leaves the card queued for
            # a host that qualifies (the defer note says why) — claiming
            # it for a devin run would silently break the contract.
            if not OPENCODE_LANES:
                return "", "executor=opencode but OPENCODE_LANES=0"
            if not opencode_bin():
                return "", "executor=opencode but no opencode binary"
            # Staged-admission hold at CLAIM (ada-card-runner 2026-11-19):
            # start_opencode_lane hard-requires a complete
            # action.lane_envelope — claiming without one guarantees a
            # start failure that burns the card's attempt budget.
            # Deterministic ineligibility gates here (DEV-0253: gate at
            # claim, not mid-run); the card stays queued for the staging
            # edit, no attempt spent.
            if not isinstance(a.get("lane_envelope"), dict):
                return "", ("executor=opencode declared but no "
                            "action.lane_envelope staged — admission "
                            "holds at start; stage the envelope")
            # Profile-resolution hold at CLAIM — mirrors
            # _start_opencode_lane: action.agent_profile wins, else
            # LANE_PROFILES[action.lane] (explicit executor forwards
            # the card's own lane since OPS-1021). A card that resolves
            # neither can never start — claiming it burns a failed
            # attempt (ops-1244d-janitor-merge: 'no task profile for
            # lane paid_frontier').
            if not (card_profile(card)
                    or LANE_PROFILES.get(str(a.get("lane") or ""))):
                return "", ("executor=opencode declared but no task "
                            "profile resolves — set action.agent_profile "
                            "or a lane mapped in LANE_PROFILES")
            if str(a.get("lane") or "") == "paid_frontier":
                paid_why = _paid_frontier_defer(card)
                if paid_why:
                    return "", paid_why
            # Transient lane-admission probe AT CLAIM (KNB-2727):
            # claimable() used to never probe lane admission, so an
            # envelope this host's lane can't admit (wrong_stage /
            # quota_exceeded / kill_switch / supervised_required /
            # weak_verifier) was claimed and burned an attempt at
            # /action. Defer here instead — no attempt spent; contract
            # denials still claim and fail loudly at start.
            staged = _staged_lane_defer(a.get("lane_envelope"))
            if staged:
                return "", staged
            # deterministic admission-contract probe (KNB-3781): a
            # mismatch the start-time contract would reject costs the
            # card an attempt on every pool host for zero information —
            # defer instead; re-staging clears it.
            contract = _lane_contract_defer(card)
            if contract:
                return "", contract
            # per-card circuit breaker: a card that already burned
            # LANE_BREAKER_N consecutive same-reason lane failures is
            # held for review instead of spending another attempt
            # (opencode-lane-card-circuit-breaker — the dryrun2 storm)
            br = _lane_circuit_reason(card)
            if br:
                return "", br
        elif ex in ("", "devin", "kk_mac_local"):
            # the devin path launches devin-dispatch, which drives
            # systemd-run itself — outside the launchd seam's reach. On
            # a launchd runner it is servable only when the card still
            # routes to the opencode lane (unset/fallback executor +
            # classified LANE_MODELS lane + profile + binary);
            # otherwise it waits for a Linux runner. kk_mac_local with
            # kk_mac_tried reaches here on the next-lane fallback —
            # start_task re-routes it through the same opencode check.
            if task_runtime() != "systemd":
                lane0 = str(a.get("lane") or "") or classify_lane(card)
                if not (ex != "devin" and OPENCODE_LANES
                        and opencode_bin()
                        and lane0 in LANE_MODELS
                        and (card_profile(card)
                             or LANE_PROFILES.get(lane0))):
                    return "", ("devin executor is systemd-only on "
                                "this launchd runner and no opencode "
                                "lane resolves — waits for a Linux "
                                "runner (declare executor=opencode/"
                                "script to serve it here)")
            elif not Path(DISPATCH).exists():
                return "", "no devin-dispatch on host"
            # Unstaged-opencode hold at claim (ada-card-runner,
            # 2026-11-19): an executor-unset card whose start path would
            # resolve to the opencode lane (classified/pinned lane in
            # LANE_MODELS + this host serves opencode + a profile
            # resolves) is GUARANTEED to fail admission at
            # start_opencode_lane when it carries no
            # action.lane_envelope — the old flow claimed it and burned
            # one attempt per scan (idc02 'free_lane (kw:launch)'
            # admission fail). Hold it here instead: stays queued for a
            # staged envelope or an executor=devin pin, no attempt
            # burned. executor=devin pins lane="" at start so it can
            # never hit this branch; kk_mac_local reaches it only on
            # the try-first fallback, where the same guarantee applies.
            if ex != "devin" and OPENCODE_LANES and opencode_bin():
                lane0 = str(a.get("lane") or "") or classify_lane(card)
                if lane0 == "paid_frontier":
                    paid_why = _paid_frontier_defer(card)
                    if paid_why:
                        return "", paid_why
                if lane0 in LANE_MODELS and \
                        (card_profile(card) or LANE_PROFILES.get(lane0)):
                    if not isinstance(a.get("lane_envelope"), dict):
                        return "", (f"lane {lane0} routes to the "
                                    "opencode executor but "
                                    "action.lane_envelope is not staged "
                                    "— held for staging or an "
                                    "executor=devin pin")
                    # staged envelope present — same transient-admit
                    # probe as the declared-executor branch (KNB-2727)
                    staged = _staged_lane_defer(a["lane_envelope"])
                    if staged:
                        return "", staged
                    # same deterministic-contract probe as the
                    # declared-executor branch (KNB-3781)
                    contract = _lane_contract_defer(card)
                    if contract:
                        return "", contract
                    # same circuit breaker as the declared-executor
                    # branch — this claim would run on the lane
                    br = _lane_circuit_reason(card)
                    if br:
                        return "", br
        # runner-push-cred-gap: never claim a repo this host can't push
        # — finishing here strands the branch (ADA-0673). Applies to the
        # OpenCode lane too: its close-out pushes the session branch.
        if not push_capable(str(a.get("repo") or "chaba")):
            return "", push_guard_reason(card) or "cannot push repo"
    if typ == "container":
        c = a.get("container") or {}
        if not c.get("image") or not shutil_which("podman"):
            return "", "container task needs image+podman"
    elif typ == "script":
        c = a.get("script") or {}
        url = c.get("repo_url") or REPO_URLS.get(c.get("repo", "chaba"))
        if not c.get("cmd") or not url or not shutil_which("git"):
            return "", "script task needs cmd+repo+git"
    elif typ != "dispatch":
        return "", f"unknown type {typ!r}"
    # OPS-3150 ansible-first gate: strict mode only — warn-mode
    # visibility lives on the kanban-dispatch/board-api surfaces (the
    # claim still proceeds during burn-in). A spec citing live infra
    # with no `ansible:` disposition is not claimable; the reason
    # feeds /ready verdicts like every other gate here. Fail-open when
    # dispatch_repos/card_schema can't be resolved on this host.
    if os.environ.get("KANBAN_ANSIBLE_GATE", "warn") == "strict":
        dr = dr_module()
        if dr is not None:
            agap = dr.ansible_disposition_gap(card)
            if agap:
                return "", f"ansible-first gate: {agap}"
    return typ, ""


def claimable(card: dict) -> str:
    """task type the card wants if this host may claim it, else ""."""
    return _claimable(card)[0]


_LANE_LEDGER_CACHE = {"key": None, "recs": []}


def _lane_ledger(lg) -> list:
    """lane_gate.load_ledger() memoized on (module, ledger mtime) — the
    claim pass evaluates every queued card, so re-reading a multi-MB
    metrics.jsonl per card per pass would dominate the loop."""
    try:
        lf = getattr(lg, "ledger_file", None)
        f = lf() if callable(lf) else None
        key = (id(lg), f.stat().st_mtime_ns if f and f.is_file() else 0)
    except Exception:
        key = (id(lg), 0)
    if _LANE_LEDGER_CACHE["key"] != key:
        try:
            recs = lg.load_ledger()
        except Exception:
            recs = []
        _LANE_LEDGER_CACHE["key"] = key
        _LANE_LEDGER_CACHE["recs"] = recs if isinstance(recs, list) else []
    return _LANE_LEDGER_CACHE["recs"]


def _breaker_load() -> dict:
    try:
        log = json.loads(LANE_BREAKER_FILE.read_text())
    except Exception:
        return {}
    return log if isinstance(log, dict) else {}


def _breaker_save(log: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        LANE_BREAKER_FILE.write_text(json.dumps(log, indent=1))
    except OSError:
        pass


def _lane_breaker_streak(card: dict) -> tuple:
    """(reason, n) of the card's current consecutive same-reason
    opencode-lane failure streak — ("", 0) when clean or N/A.

    Only LANE_EXECUTOR records count: devin/other-executor runs are a
    different lane's evidence. A verifier_pass / artifact_landed record
    or any different/absent failure_reason breaks the streak. Manual
    retry forgiveness is a watermark, not a timestamp compare: the
    entry records the rearm count and the `at` tip of the newest streak
    record seen; when _rearm_count grows past it, every record at-or-
    before the tip is forgiven (post-rearm failures stamp later `at`s)."""
    lg = getattr(oc_profiles_module(), "lane_gate", None)
    if lg is None or LANE_BREAKER_N <= 0:
        return "", 0
    cid = str(card.get("id") or "")
    if not cid:
        return "", 0
    lane_ex = getattr(lg, "LANE_EXECUTOR", "opencode")
    recs = [m for m in _lane_ledger(lg)
            if isinstance(m, dict)
            and str(m.get("card") or "") == cid
            and m.get("executor") == lane_ex]
    log = _breaker_load()
    ent = dict(log.get(cid) or {})
    rearms = _rearm_count(card)
    forgiven = str(ent.get("forgiven") or "")
    if ent.get("rearms") is not None \
            and rearms > int(ent.get("rearms") or 0):
        forgiven = str(ent.get("tip") or "") or forgiven
    reason, n, tip = "", 0, ""
    for m in reversed(recs):
        at = str(m.get("at") or "")
        if not at or (forgiven and at <= forgiven):
            break  # unordered/forgiven records can't extend a streak
        base = str(m.get("failure_reason") or "").split(":", 1)[0]
        if m.get("verifier_pass") or m.get("artifact_landed") \
                or base not in LANE_BREAKER_REASONS \
                or (reason and base != reason):
            break
        reason = reason or base
        n += 1
        tip = tip or at
    if reason or ent.get("rearms") != rearms \
            or forgiven != str(ent.get("forgiven") or ""):
        ent.update({"rearms": rearms, "reason": reason, "n": n,
                    "tip": tip or str(ent.get("tip") or ""),
                    "forgiven": forgiven})
        log[cid] = ent
        _breaker_save(log)
    return reason, n


def _lane_breaker_serves(card: dict) -> bool:
    """True only when THIS host's claim would actually run the card on
    the staged lane — the sole case the breaker may hold. Mirrors the
    pool boundary _staged_lane_defer draws: a foreign/self-pinned
    envelope target_host is decided loudly by the start-time contract
    checks, so the breaker must not mask that path (and a non-pool
    host never serves staged envelopes at all)."""
    env = _act(card).get("lane_envelope")
    if not isinstance(env, dict):
        return False
    if _host_key() not in _staged_lane_hosts():
        return False
    eth = _canon_host(env.get("target_host"))
    return not eth or eth in _staged_lane_hosts()


def _lane_circuit_reason(card: dict) -> str:
    """"" when the card's lane failure streak is below the breaker
    threshold or N/A, else the board-visible hold reason — the claim
    defers without burning an attempt (transient-defer pattern)."""
    if not _lane_breaker_serves(card):
        return ""
    reason, n = _lane_breaker_streak(card)
    if not reason or n < LANE_BREAKER_N:
        return ""
    return (f"lane circuit breaker: {n} consecutive {reason} "
            "failures — held for review (a verifier pass or manual "
            "retry resets the counter; no attempt burned)")


def _staged_lane_defer(env: dict) -> str:
    """Board-visible defer (no attempt burned) when THIS host's lane
    cannot admit the staged envelope right now — or when the envelope
    is pool-routed and this host isn't in the pool.

    Queue-time staging pins the approved S3 sampling window, but the
    lane only reaches S3 via promotion and every stage carries a job
    quota — while the lane sits below the staged stage (or its quota
    is spent) each claim launched a unit whose admit() denied
    wrong_stage/quota_exceeded and burned a retry until fail 3/3
    (OPS-1925/MEM-1900/OPS-2054 idc02 fails, 2026-12-08; lane stuck at
    S2 pending promotion). Only transient lane-capacity reasons defer —
    contract denials (class/host/verifier/paths/provider) still fail
    loudly at claim so real misconfigurations stay visible.

    Pool semantics (KNB-2727): envelope.target_host names a member of
    the staged-lane pool (_staged_lane_hosts), not necessarily this
    host — any pool host may claim it. The admit probe rebinds
    target_host to THIS host first, exactly like
    prepare_profile_dispatch does before writing lane-envelope.json,
    so per-host stage/quota state decides admission. A foreign or
    self-pinned envelope target_host is not pool-routed: '' here and
    the claim/prepare contract checks decide loudly."""
    if not isinstance(env, dict):
        return ""
    pool = _staged_lane_hosts()
    hk = _host_key()
    eth = _canon_host(env.get("target_host"))
    if hk not in pool:
        if eth in pool or eth == hk:
            return ("lane_envelope dispatch is served only by the "
                    "opencode lane pool ("
                    + ", ".join(sorted(pool)) + ") — this host is not "
                    "a member (no attempt burned)")
        return ""
    if eth not in pool:
        return ""
    env2 = dict(env)
    env2["target_host"] = HOST
    try:
        lg = getattr(oc_profiles_module(), "lane_gate", None)
        if lg is None:
            return ""
        dec = lg.admit(env2, probe={"net": {}}, inflight=0, host=HOST)
    except Exception:
        return ""
    transient = [r for r in (dec.get("reasons") or [])
                 if str(r).split(":", 1)[0] in
                 ("wrong_stage", "quota_exceeded", "kill_switch",
                  # stage-capability gaps that promotion resolves:
                  # S1 admits supervised runs only, S2 demands
                  # independent_devin verifiers lane envelopes don't
                  # carry — both clear at S3 (OPS-2626)
                  "supervised_required", "weak_verifier")]
    if dec.get("admit") or not transient:
        return ""
    return ("staged lane_envelope cannot be admitted by this host's "
            "lane right now (" + ", ".join(transient) + ") — the card "
            "stays queued until the lane stage/quota admits it "
            "(promotion or requalification); no attempt burned")


def _lane_contract_defer(card: dict) -> str:
    """'' when THIS host's start-time admission contract
    (prepare_profile_dispatch) would accept the staged envelope, else
    a board-visible defer reason — the check is deterministic pure
    validation (all writes happen later, in launch_profile_dispatch),
    so a claim that ignores it burns an attempt on a guaranteed start
    failure.

    KNB-3781: opencode-doc-draft-pool-proof-20261228 was staged with
    litellm/agent-local the same day the doc-draft profile banned that
    model (scratch-cwd tool denials) — every pool host then claimed it
    and failed start with the identical host-invariant contract error,
    burning the whole attempt budget into a human-review cap without
    one real run. Unlike transient stage/quota denials
    (_staged_lane_defer), a contract mismatch never heals with time —
    but it also never heals by retrying: the only cure is re-staging
    or editing the envelope/card, which clears this defer. The defer
    note keeps the misconfiguration board-visible (KNB-3574 starvation
    surfacing covers chronic cases) at zero attempt cost — visibly
    queued beats loudly failed-and-capped for a card nobody can run
    as staged. Host-specific mismatches (stale checkout resolving a
    different model table, a foreign target_host pin) defer the same
    way and the card waits for a host that satisfies the contract."""
    a = _act(card)
    env = a.get("lane_envelope")
    if not isinstance(env, dict):
        return ""
    lane = str(a.get("lane") or "") or classify_lane(card)
    prof_id = str(card_profile(card) or LANE_PROFILES.get(lane) or "")
    if not prof_id:
        return ""           # the claimable() profile hold decides
    ocp = oc_profiles_module()
    if ocp is None:
        return ""           # start fails loudly on the missing module
    try:
        prof = ocp.load_profile(prof_id)
    except SystemExit:
        return ""           # bad profile refs stay loud at start
    # model resolution mirrors _start_opencode_lane exactly:
    # action.model > profile default_for_lane > lane table > profile
    # default, skipping ids the opencode executor can't validate.
    model = ""
    for cand in (str(a.get("model") or "").strip(),
                 _profile_lane_model(prof, lane),
                 str(LANE_MODELS.get(lane) or ""),
                 str(((prof.get("model") or {}).get("default")) or "")):
        if cand and model_valid_for_executor(cand, "opencode"):
            model = cand
            break
    if not model:
        return ""           # start's own loud error covers this
    try:
        prepare_profile_dispatch(card, "probe", prof, model, ocp)
    except (ValueError, TypeError, KeyError) as e:
        return ("staged lane_envelope fails this host's admission "
                "contract deterministically (" + str(e)[:180] + ") — "
                "retrying cannot help; re-stage or edit the envelope/"
                "card to clear (no attempt burned)")
    return ""


def executor_defer_reason(card: dict) -> str:
    """Why this host declines an executor=opencode card it otherwise
    could claim — "" when N/A. The note goes to the board so the card
    visibly waits for an OpenCode-capable runner instead of silently
    starving (or worse, silently falling back to devin)."""
    a = _act(card)
    ex = str(a.get("executor") or "").strip()
    if a.get("status") != "queued" \
            or (a.get("runner") and _canon_host(a["runner"]) != _host_key()) \
            or (a.get("host") and _canon_host(a["host"]) != _host_key()) \
            or (a.get("target_host") and _canon_host(a["target_host"]) != _host_key()
                and not _pin_soft(card)) \
            or not set(a.get("labels") or []) <= LABELS:
        return ""
    if (a.get("type") or "dispatch") == "dispatch":
        # mirror of the _claimable conflict hold (OPS-2612) — surface
        # the routing conflict on the board instead of looking like
        # silent starvation
        conflict = _lane_envelope_conflict(card)
        if conflict:
            return conflict + " (no attempt burned)"
    if ex == "claude" and executor_auto(a) \
            and not claude_auto_served(a):
        # auto-routed claude this host can't serve — fall back to devin
        # when no lane_envelope is staged so it never deadlocks in the
        # unstaged-opencode hold
        ex = "devin" if not isinstance(a.get("lane_envelope"), dict) else ""
    if ex == "opencode":
        missing = []
        if not OPENCODE_LANES:
            missing.append("OPENCODE_LANES=0")
        if not opencode_bin():
            missing.append("no opencode binary")
        if missing:
            return (f"executor=opencode declared but this runner can't "
                    f"serve it ({', '.join(missing)}) — the card stays "
                    "queued for an OpenCode-capable runner; it will "
                    "never silently fall back to devin")
        if not isinstance(a.get("lane_envelope"), dict):
            return ("executor=opencode declared but action."
                    "lane_envelope is not staged — admission would "
                    "hold at start, so the claim is held too: stage "
                    "the envelope or pin executor=devin (no attempt "
                    "burned)")
        staged = _staged_lane_defer(a["lane_envelope"])
        if staged:
            return staged
        # Mirror of the _claimable profile hold — a card that resolves
        # no task profile can never start; surface the reason on the
        # board instead of letting it look like silent starvation.
        if not (card_profile(card)
                or LANE_PROFILES.get(str(a.get("lane") or ""))):
            lane = str(a.get("lane") or "")
            return ("executor=opencode declared but no task profile "
                    f"resolves (action.agent_profile unset, action.lane "
                    f"{lane or '(none)'!r} unmapped) — the card stays "
                    "queued for a profile pin or a LANE_PROFILES-mapped "
                    "lane rather than failing 'no task profile' at "
                    "start (no attempt burned)")
        if str(a.get("lane") or "") == "paid_frontier":
            paid_why = _paid_frontier_defer(card)
            if paid_why:
                return paid_why
        # Mirror of the _claimable circuit breaker — surface the hold
        # on the board instead of looking like silent starvation.
        br = _lane_circuit_reason(card)
        if br:
            return br
    if ex == "antigravity":
        missing = []
        if not AGY_LANES:
            missing.append("AGY_LANES=0")
        if not Path(AGY_DISPATCH).exists():
            missing.append("no agy-dispatch on host")
        if missing:
            return (f"executor=antigravity declared but this runner can't "
                    f"serve it ({', '.join(missing)}) — the card stays "
                    "queued for an Antigravity-capable runner; it will "
                    "never silently fall back to devin")
    if ex == "claude":
        missing = []
        if not CLAUDE_LANES:
            missing.append("CLAUDE_LANES=0")
        if not Path(CLAUDE_DISPATCH).exists():
            missing.append("no claude-dispatch on host")
        hold = claude_billing_hold()
        if hold:
            missing.append(hold)
        if missing:
            return (f"executor=claude declared but this runner can't "
                    f"serve it ({', '.join(missing)}) — the card stays "
                    "queued for a Claude-capable runner; it will "
                    "never silently fall back to devin")
    if ex == "kk_mac_local" and not a.get("kk_mac_tried"):
        if not kk_mac_contract_ok(a):
            return (f"executor=kk_mac_local but action.task_class "
                    f"{a.get('task_class') or '(missing)'!r} is not "
                    f"admitted ({', '.join(sorted(KK_MAC_TASK_CLASSES))}"
                    ") or action.artifact is outside the lane roots — "
                    "fix the card; fail closed rather than guess")
        if not kk_mac_servable():
            missing = []
            if not KK_MAC_LANES:
                missing.append("KK_MAC_LANES=0")
            if kk_mac_module() is None:
                missing.append("no kk_mac_executor.py")
            gate = kk_mac_probe()
            if gate.get("eligible"):
                return (f"executor=kk_mac_local declared and the lane is "
                        f"live, but this runner can't serve it "
                        f"({', '.join(missing)}) — the card stays queued "
                        "for a kk_mac-capable runner")
            # lane ineligible — this host claims it as a next-lane run,
            # so no defer note (nothing is actually waiting on kk_mac)
    if ex == "nlm_batch" or (not ex and a.get("lane") == "nlm_batch"):
        if (a.get("type") or "dispatch") == "dispatch" and not nlm_available():
            return ("executor=nlm_batch declared but this runner lacks "
                    "nlm — the card stays queued for a NotebookLM-capable "
                    "runner; it will never silently fall back to devin")
    if ex == "hermes" or (not ex and a.get("lane") == "hermes"):
        if (a.get("type") or "dispatch") == "dispatch" and not hermes_available():
            return ("executor=hermes declared but this runner lacks "
                    "hermes — the card stays queued for a Hermes-capable "
                    "runner; it will never silently fall back to devin")
    if ex == "devin" and task_runtime() != "systemd" \
            and (a.get("type") or "dispatch") == "dispatch":
        return ("executor=devin declared but this runner is launchd — "
                "devin-dispatch drives systemd-run internally; the card "
                "stays queued for a Linux runner (executor=opencode/"
                "script serve here)")
    if ex and ex not in EXECUTORS:
        return (f"executor={ex!r} is not a known executor "
                f"({', '.join(sorted(EXECUTORS))}) — fix the card; "
                "fail closed rather than guess a route")
    if ex == "script" and (a.get("type") or "dispatch") == "dispatch" \
            and not (a.get("script") or {}).get("cmd"):
        return ("executor=script declared but action.script.cmd is "
                "missing — the card can't be served; fix the card")
    # Unstaged-opencode hold — mirror of the _claimable gate so the
    # skip surfaces on the board instead of looking like silent
    # starvation: an executor-unset dispatch card this host would route
    # to the opencode lane is held when no action.lane_envelope is
    # staged (the claim can only fail admission after burning an
    # attempt — ada-card-runner idc02 fail, 2026-11-19). kk_mac_tried
    # cards fall back through the same lane resolution and are covered
    # the same way; executor=devin never routes there by construction.
    if (not ex or (ex == "kk_mac_local" and a.get("kk_mac_tried"))) \
            and (a.get("type") or "dispatch") == "dispatch" \
            and OPENCODE_LANES and opencode_bin():
        lane0 = str(a.get("lane") or "") or classify_lane(card)
        if lane0 in LANE_MODELS and \
                (card_profile(card) or LANE_PROFILES.get(lane0)) \
                and not isinstance(a.get("lane_envelope"), dict):
            return (f"lane {lane0} resolves to the opencode executor "
                    "but action.lane_envelope is not staged — the card "
                    "stays queued for a staged envelope or an "
                    "executor=devin pin (unstaged dispatch is held, "
                    "not attempt-burned)")
        # Staged-envelope mirror of the _claimable circuit breaker —
        # the claim would run on the lane, so the open breaker is the
        # reason this host declines it.
        if lane0 in LANE_MODELS and \
                (card_profile(card) or LANE_PROFILES.get(lane0)) and \
                isinstance(a.get("lane_envelope"), dict):
            br = _lane_circuit_reason(card)
            if br:
                return br
    return ""


def shutil_which(name: str) -> bool:
    return any((Path(p) / name).exists()
               for p in os.environ.get("PATH", "").split(":"))


def opencode_bin() -> str:
    """Resolve the opencode binary — $OPENCODE_BIN, PATH, then the
    install locations the systemd user manager PATH never carries
    (~/.opencode/bin only enters PATH via ~/.bashrc, ~/.npm-global/bin
    only via per-unit drop-ins, so shutil_which alone misses both
    under the timer unit)."""
    env = os.environ.get("OPENCODE_BIN") or ""
    if env and Path(env).is_file():
        return env
    for p in os.environ.get("PATH", "").split(":"):
        c = Path(p) / "opencode"
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    for c in (Path.home() / ".opencode/bin/opencode",
              Path.home() / ".local/bin/opencode",
              Path.home() / ".npm-global/bin/opencode"):
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return ""


_OPENCODE_V2: bool | None = None


def opencode_needs_standalone(oc_bin: str) -> bool:
    """opencode v2 `run` attaches to a shared `opencode serve` when one
    is up — that server keeps its own env, so a card's LITELLM_KEY never
    reaches the provider ("Key is blocked" on idc02, 2026-11-13). v2
    needs --standalone; v1.x rejects the flag."""
    global _OPENCODE_V2
    if _OPENCODE_V2 is None:
        try:
            r = subprocess.run([oc_bin, "--version"], capture_output=True,
                               text=True, timeout=15)
            m = re.search(r"(\d+)\.", r.stdout or "")
            _OPENCODE_V2 = bool(m and int(m.group(1)) >= 2)
        except Exception:
            _OPENCODE_V2 = False
    return _OPENCODE_V2


def nlm_available() -> bool:
    """nlm CLI installed and an auth profile exists."""
    return NLM_BIN.is_file() and NLM_PROFILE.is_dir()


def hermes_available() -> bool:
    """Hermes CLI binary present (HERMES_BIN or PATH)."""
    return HERMES_BIN.is_file() or bool(shutil.which("hermes"))


def claude_bin() -> str:
    """Resolve the claude binary the way claude-dispatch does —
    $CLAUDE_BIN, PATH, ~/.local/bin/claude, then the node_modules
    install under ~/CascadeProjects. "" when absent."""
    env = os.environ.get("CLAUDE_BIN") or ""
    if env and Path(env).is_file():
        return env
    for p in os.environ.get("PATH", "").split(":"):
        c = Path(p) / "claude"
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    home = Path.home()
    for c in (home / ".local/bin/claude",
              home / "CascadeProjects/tony-projects/"
                   "tony-claude-code-00/node_modules/.bin/claude"):
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return ""


_CLAUDE_AUTH = [0.0, None]


def claude_auth_ok() -> bool:
    """Cheap auth probe for the claude lane — `claude auth status`
    exits 0 when the install is authed (a local check; no tokens
    burned). Cached ~60s like kk_mac_probe: _claimable runs per
    queued card per pass and must not fork a probe each time. Any
    failure reads as unauthed — the auto-route stays off and cards
    keep their normal lanes."""
    now = time.time()
    if now - _CLAUDE_AUTH[0] < 60 and _CLAUDE_AUTH[1] is not None:
        return _CLAUDE_AUTH[1]
    ok = False
    b = claude_bin()
    if b:
        try:
            ok = subprocess.run(
                [b, "auth", "status"], capture_output=True,
                timeout=20).returncode == 0
        except Exception:
            ok = False
    _CLAUDE_AUTH[0], _CLAUDE_AUTH[1] = now, ok
    return ok


CLAUDE_BILLING_HOLD = Path(os.environ.get(
    "CLAUDE_BILLING_HOLD",
    str(Path.home() / ".local/state/chaba/claude-billing-hold")))
CLAUDE_BILLING_HOLD_S = float(os.environ.get(
    "CLAUDE_BILLING_HOLD_S", "21600"))  # 6h — claude-dispatch stamps
# the file on billing_error; a clean run clears it, TTL is the backstop


_CLAUDE_HOLD_POSTED: list[float] = [0.0]


def _publish_claude_billing_hold(ts: float) -> None:
    """Best-effort fleet /brake broadcast for claude billing_hold so
    board-api and lane-reclass-sweep stop routing new cards onto an
    exhausted Claude pool (OPS-3768). Sent once per hold timestamp."""
    if not FLEET_BRAKE_ENABLED or ts <= 0 or _CLAUDE_HOLD_POSTED[0] == ts:
        return
    rem = int((ts + CLAUDE_BILLING_HOLD_S) - time.time())
    if rem <= 0:
        return
    body = {"host": HOST, "family": "claude", "sig": "BillingHold",
            "ttl_s": rem, "source": "quota", "escalate": False}
    try:
        req = urllib.request.Request(
            API + "/brake", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=FLEET_BRAKE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        if res.get("ok"):
            _CLAUDE_HOLD_POSTED[0] = ts
            fams = res.get("families")
            if isinstance(fams, dict):
                _fleet_brake_cache_write(fams)
            print(f"fleet brake armed: family=claude host={HOST} "
                  f"sig='BillingHold' ttl={rem}s (board-api)")
    except Exception as e:
        print(f"warn: claude billing brake POST failed: {e}")


def claude_billing_hold() -> str:
    """Board-visible hold reason while a fresh billing-dead stamp sits
    in CLAUDE_BILLING_HOLD, else "". claude auth status stays green
    with empty credits (OPS-3768) — the stamp is the only honest
    signal, written by claude-dispatch from the run transcript."""
    try:
        ts = float(CLAUDE_BILLING_HOLD.read_text().split()[0])
    except Exception:
        return ""
    age = time.time() - ts
    if age < 0 or age > CLAUDE_BILLING_HOLD_S:
        return ""
    _publish_claude_billing_hold(ts)
    left = int((CLAUDE_BILLING_HOLD_S - age) / 3600)
    return (f"claude billing hold ({int(age / 3600)}h old — credits "
            f"exhausted, auto-lifts in ~{left}h or on a clean run; "
            f"rm {CLAUDE_BILLING_HOLD} to clear early)")


def agy_bin() -> str:
    """Resolve the agy binary the way agy-dispatch does —
    $AGY_BIN, PATH, then ~/.local/bin/agy. "" when absent."""
    env = os.environ.get("AGY_BIN") or ""
    if env and Path(env).is_file():
        return env
    for p in os.environ.get("PATH", "").split(":"):
        c = Path(p) / "agy"
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    c = Path.home() / ".local/bin/agy"
    if c.is_file() and os.access(c, os.X_OK):
        return str(c)
    return ""


_AGY_AUTH = [0.0, None]


def _agy_key_file_ok(path: Path) -> bool:
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if line.startswith("GEMINI_API_KEY="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                return bool(val) and not val.startswith("sk-")
    except OSError:
        return False
    return False


def agy_auth_ok() -> bool:
    """Cheap local auth probe for the antigravity lane (zero tokens,
    cached ~60s). Returns True when agy_bin() resolves AND either
    AGY_AUTH_MODE=account, GEMINI_API_KEY is non-empty in env, or a
    resolved key file contains a non-empty GEMINI_API_KEY= line."""
    now = time.time()
    if now - _AGY_AUTH[0] < 60 and _AGY_AUTH[1] is not None:
        return _AGY_AUTH[1]
    ok = False
    if agy_bin():
        mode = (os.environ.get("AGY_AUTH_MODE") or "api_key").strip()
        if mode == "account":
            ok = True
        elif (os.environ.get("GEMINI_API_KEY") or "").strip():
            ok = True
        else:
            explicit = (os.environ.get("AGY_API_KEY_FILE") or "").strip()
            candidates = ([Path(explicit)] if explicit else
                          [Path.home() / ".config/secrets/agy-gemini.env",
                           Path.home() / ".config/secrets/ada-pi-pwa.env"])
            ok = any(p.is_file() and _agy_key_file_ok(p) for p in candidates)
    _AGY_AUTH[0], _AGY_AUTH[1] = now, ok
    return ok


def agy_lane_ready() -> bool:
    """May this host serve executor=antigravity RIGHT NOW:
    AGY_LANES=1 + agy-dispatch wrapper + agy binary + auth check."""
    return bool(AGY_LANES) and Path(AGY_DISPATCH).exists() and agy_auth_ok()


def claude_lane_ready() -> bool:
    """May this host serve executor=claude RIGHT NOW — the full gate
    the auto-route needs: CLAUDE_LANES=1 + the claude-dispatch
    wrapper + a resolvable authed claude install + no fresh billing
    hold. Stricter than the declared-executor claim gate (env+wrapper
    only): an auto-routed card declared nothing, so it must not burn
    a claim on a host whose claude can't authenticate — it takes the
    normal lanes."""
    return bool(CLAUDE_LANES) and Path(CLAUDE_DISPATCH).exists() \
        and claude_auth_ok() and not claude_billing_hold()


def executor_auto(a: dict) -> bool:
    """Is this executor pin classifier-owned (auto-route) rather than
    author-declared? action.executor_source is stamped by
    board-api/the claim pass when the classifier pins
    executor=claude — absent = declared, fail-closed. Mirrors
    lane_source semantics."""
    return str(a.get("executor_source") or "").strip() in \
        ("queue", "claim")


def claude_auto_served(a: dict) -> bool:
    """May THIS host serve an auto-routed claude card — lane ready
    AND the pinned task_class still admitted (defense against a
    stale or hand-edited pin: an invalid class falls back to the
    normal lanes, never runs claude)."""
    return executor_auto(a) \
        and str(a.get("task_class") or "").strip() \
        in CLAUDE_TASK_CLASSES \
        and claude_lane_ready()


# --- task unit resource limits ---------------------------------------

def _mem_total_gb() -> float:
    if sys.platform == "darwin":
        try:
            r = sh(["sysctl", "-n", "hw.memsize"], timeout=10)
            return int(r.stdout.strip()) / 1073741824
        except (ValueError, AttributeError):
            return 0.0
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemTotal:"):
                return float(ln.split()[1]) / 1048576
    except (OSError, ValueError):
        pass
    return 0.0


def task_cpu_quota() -> str:
    """Explicit env wins; default leaves ~25% of CPU for the desktop."""
    if TASK_CPU_QUOTA:
        return TASK_CPU_QUOTA
    return f"{max(100, (os.cpu_count() or 2) * 75)}%"


def task_mem_max() -> str:
    if TASK_MEM_MAX:
        return TASK_MEM_MAX
    gb = _mem_total_gb()
    return f"{max(1, int(gb * 0.75))}G" if gb else ""


def task_run_props() -> list:
    """--property= args for systemd-run when task limits are armed."""
    if not LIMITS_ON:
        return []
    props = [f"--property=Nice={TASK_NICE}",
             f"--property=CPUWeight={TASK_CPU_WEIGHT}",
             f"--property=CPUQuota={task_cpu_quota()}"]
    mm = task_mem_max()
    if mm:
        props.append(f"--property=MemoryMax={mm}")
    if TASK_IO_CLASS.lower() not in ("", "none"):
        props += [f"--property=IOSchedulingClass={TASK_IO_CLASS}",
                  f"--property=IOSchedulingPriority={TASK_IO_PRIO}"]
    if TASK_IO_WEIGHT:
        props.append(f"--property=IOWeight={TASK_IO_WEIGHT}")
    return props


def unit_pids(unit: str) -> list:
    """PIDs in the unit's cgroup (cgroup v2), MainPID fallback — the
    payload pgrp on launchd (no cgroups on macOS)."""
    if task_runtime() == "launchd":
        return _launchd_pids(unit)
    r = sh(["systemctl", "--user", "show", unit,
            "-p", "ControlGroup", "--value"], timeout=15)
    cg = r.stdout.strip()
    if cg:
        try:
            pids = ((Path("/sys/fs/cgroup") / cg.lstrip("/"))
                    / "cgroup.procs").read_text().split()
            if pids:
                return pids
        except OSError:
            pass
    r = sh(["systemctl", "--user", "show", unit,
            "-p", "MainPID", "--value"], timeout=15)
    pid = r.stdout.strip()
    return [pid] if pid.isdigit() and pid != "0" else []


def renice_unit(unit: str, nice: int) -> None:
    """nice + ionice a running unit's processes; children inherit."""
    pids = unit_pids(unit)
    if not pids:
        return
    sh(["renice", "-n", str(nice), "-p"] + pids, timeout=15)
    cls = TASK_IO_CLASS.lower()
    if shutil_which("ionice") and cls not in ("", "none"):
        cid = {"realtime": "1", "best-effort": "2", "idle": "3"}.get(cls)
        if cid:
            sh(["ionice", "-c", cid, "-n", str(TASK_IO_PRIO),
                "-p"] + pids, timeout=15)


def enforce_task_limits(unit: str) -> None:
    """Apply the cgroup props to a RUNNING unit — the dispatch path's
    unit is created inside devin-dispatch, so this covers hosts whose
    devin-dispatch predates DISPATCH_UNIT_PROPS. Nice isn't a cgroup
    property, hence the renice."""
    if not LIMITS_ON:
        return
    if task_runtime() == "launchd":
        # the plist already carries Nice/LowPriorityIO at bootstrap;
        # renice covers a unit launched before the limit env landed.
        # CPUQuota/MemoryMax/IOWeight have no launchd equivalent.
        renice_unit(unit, TASK_NICE)
        return
    props = [f"CPUQuota={task_cpu_quota()}",
             f"CPUWeight={TASK_CPU_WEIGHT}"]
    if TASK_IO_WEIGHT:
        props.append(f"IOWeight={TASK_IO_WEIGHT}")
    mm = task_mem_max()
    if mm:
        props.append(f"MemoryMax={mm}")
    sh(["systemctl", "--user", "set-property", unit] + props, timeout=20)
    renice_unit(unit, TASK_NICE)


def _deprioritize_unit(unit: str, cpu_quota: str, nice: int) -> None:
    """Watchdog strike-1 throttle — cgroup quota + renice on systemd;
    renice-only on launchd (Nice/LowPriorityIO are baked into the
    plist and there is no cgroup quota to tighten)."""
    if task_runtime() == "launchd":
        renice_unit(unit, nice)
        return
    sh(["systemctl", "--user", "set-property", unit,
        f"CPUQuota={cpu_quota}"], timeout=15)
    renice_unit(unit, nice)


def _signal_job(unit: str, sig: str) -> None:
    """Signal every process of a task unit — systemctl
    --kill-whom=all on systemd, kill -<pgrp> on launchd."""
    if task_runtime() == "launchd":
        _launchd_signal(unit, sig)
        return
    sh(["systemctl", "--user", "kill", "--kill-whom=all",
        "--signal", sig, unit], timeout=15)


def _resume_hint(unit: str) -> str:
    """Comms hint for manually unpausing a watchdog-stopped task."""
    if task_runtime() == "launchd":
        return (f"`kill -CONT -$(cat "
                f"{_launchd_dir() / (unit + '.pid')})` "
                "(the payload pgrp — launchctl kill only reaches the "
                "job leader)")
    return f"`systemctl --user kill -s SIGCONT {unit}`"


# --- gpu card pre-flight ----------------------------------------------

def card_gpu_need_mb(card: dict) -> int:
    """VRAM the card wants free before claiming: action.gpu.min_free_mb
    (bare int accepted), action.min_vram_mb / gpu_min_free_mb / vram_mb."""
    a = _act(card)
    g = a.get("gpu")
    need = 0
    if isinstance(g, dict):
        need = g.get("min_free_mb") or g.get("vram_mb") or 0
    elif isinstance(g, (int, float)):
        need = g
    for k in ("min_vram_mb", "gpu_min_free_mb", "vram_mb"):
        need = need or a.get(k) or 0
    try:
        return int(need)
    except (TypeError, ValueError):
        return 0


_GPU_PROBE = [0.0, None]  # [ts, result] — nvidia-smi per card per pass
                         # is wasteful; cache for a minute


def gpu_free_mb() -> tuple:
    """(free_mb, total_mb) of the emptiest NVIDIA GPU, or None when
    nvidia-smi is missing/failed. Cached 60s — preflight calls it once
    per queued gpu card."""
    now = time.time()
    if now - _GPU_PROBE[0] < 60:
        return _GPU_PROBE[1]
    best = None
    if shutil_which("nvidia-smi"):
        try:
            r = sh(["nvidia-smi",
                    "--query-gpu=memory.free,memory.total",
                    "--format=csv,noheader,nounits"], timeout=20)
            if r.returncode == 0:
                for ln in r.stdout.splitlines():
                    parts = [p.strip() for p in ln.split(",")]
                    if len(parts) >= 2 and parts[0].isdigit() \
                            and parts[1].isdigit():
                        free, tot = int(parts[0]), int(parts[1])
                        if best is None or free > best[0]:
                            best = (free, tot)
        except subprocess.TimeoutExpired:
            pass
    _GPU_PROBE[0], _GPU_PROBE[1] = now, best
    return best


def gpu_preflight(card: dict) -> str:
    """'' when a card may be claimed, else the defer/refuse reason —
    evaluated BEFORE the claim POST so a deferred card stays queued."""
    labels = set((_act(card)).get("labels") or [])
    if "gpu" not in labels:
        return ""
    need = max(card_gpu_need_mb(card), GPU_MIN_FREE_MB)
    if need <= 0:
        return ""
    probe = gpu_free_mb()
    if probe is None:
        return ("nvidia-smi unavailable — can't verify VRAM for a "
                "gpu-labeled card")
    free, total = probe
    if need > total:
        return (f"needs {need}MB free VRAM but the GPU only has "
                f"{total}MB total — it can never fit; fix the spec "
                f"(smaller model) or drop the gpu label")
    if free < need:
        return f"free VRAM {free}MB < need {need}MB — deferred"
    return ""


def _defer_norm(reason: str) -> str:
    """Volatile metrics stripped for the debounce compare — 'load/core
    1.38' vs '2.76' is the same defer, not a new one (OPS-1314: the
    exact-match check never fired and one queued card collected ~12k
    defer comms)."""
    return re.sub(r"\d+(?:\.\d+)?", "#", reason)


# KNB-3574 starvation dead-letter: deterministic defer kinds counted
# across runner passes (DEFER_FILE persists between oneshot runs).
# After STARVE_N consecutive observations of the SAME normalized reason
# the card gets awaiting_action + a one-time starvation comms marker —
# claim-time starvation on hand-edited/legacy cards stops being silent
# (the OPS-3521 executor-without-envelope incident). Transient kinds
# (cap, ratelimit, stale, gpu, devin-lane, waiting, blocked-by) never
# escalate — they resolve themselves.
STARVE_N = int(os.environ.get("RUNNER_STARVE_N", "30"))
STARVE_KINDS = {k.strip() for k in os.environ.get(
    "RUNNER_STARVE_KINDS",
    "executor,unclaimable,ansible-gate,push").split(",") if k.strip()}


def _defer_load() -> dict:
    try:
        return json.loads(DEFER_FILE.read_text())
    except Exception:
        return {}


def _defer_save(log: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        DEFER_FILE.write_text(json.dumps(log, indent=1))
    except OSError:
        pass


def defer_clear(cid: str) -> None:
    """Drop all defer counters for a card — call on successful claim so a
    recovered-then-requeued card earns a fresh starvation window."""
    if not cid:
        return
    log = _defer_load()
    keys = [k for k in log if k == cid or k.startswith(f"{cid}:")]
    if not keys:
        return
    for k in keys:
        log.pop(k, None)
    _defer_save(log)


def note_defer(card: dict, kind: str, reason: str,
               awaiting: bool = False, verb: str = "defers") -> None:
    """Comment a defer/refuse — at most once per GPU_DEFER_SECS per
    distinct reason per kind (gpu preflight, push guard, executor,
    fleet-unclaimable). `awaiting` also raises the card's triage flag —
    reserved for deterministic gaps a human must fix (a card no
    declared runner can serve), never for per-host refusals. `verb`
    is the comms prefix — 'defers' for refusals, 'notes' for gate
    explanations where the claim still proceeds. Deterministic kinds
    (STARVE_KINDS) self-escalate to awaiting after STARVE_N consecutive
    same-reason observations — once per starvation episode."""
    cid = card.get("id") or ""
    # Suppress repetitive comms spam from claim-denied hosts or when
    # launchd skips systemd-only executor=devin cards (still reported in
    # /ready verdicts so operators retain visibility).
    if kind == "executor" and "this runner is launchd" in str(reason):
        return
    try:
        _dr_mod = dr_module()
        if _dr_mod is not None and HOST in (_dr_mod.claim_denied_hosts() or {}):
            return
    except Exception:
        pass
    key = f"{cid}:{kind}"
    log = _defer_load()
    ent = log.get(key) or {}
    now = int(time.time())
    nreason = _defer_norm(reason)
    same = _defer_norm(str(ent.get("reason") or "")) == nreason \
        and ent.get("reason") is not None
    if not same:
        ent = {"at": 0, "reason": nreason, "n": 0, "starved": 0}
    n = int(ent.get("n") or 0) + 1
    starve = (kind in STARVE_KINDS and n >= STARVE_N
              and not ent.get("starved"))
    if same and now - int(ent.get("at", 0)) < GPU_DEFER_SECS:
        ent["n"] = n
        log[key] = ent
        _defer_save(log)
        return
    body = {"id": cid, "from": "chaba",
            "text": f"{HOST} {verb}: {reason}"}
    if starve:
        body["text"] += (f" [starvation: {n} consecutive defers — "
                         "needs a human look]")
    if awaiting or starve:
        body["awaiting_action"] = True
    api("/comment", body)
    ent.update({"at": now, "reason": nreason, "n": n,
                "starved": 1 if (ent.get("starved") or starve) else 0})
    log[key] = ent
    _defer_save(log)


# --- ADA-0024: needs-input / job-ledger helpers -----------------------
# Kept beside note_defer because both are the runner's "human must act"
# surface. None of these raise into the lane: MDDB and board-api are
# advisory here (warn-only), so a dead dependency never stops a claim or
# a finish.

def _job_taskdir(ent: dict) -> Path:
    return (Path.home() / ".local/share/devin-dispatch/tasks"
            / str(ent.get("tid") or ""))


def _task_exit_code(ent: dict) -> int | None:
    try:
        return int((_job_taskdir(ent) / "exit_code").read_text().strip())
    except (OSError, ValueError):
        return None


def needs_input_question(ent: dict, unit: str = "") -> str:
    """The one-line question when a finished dispatch task stopped to ask
    Tony, else ''. job-run.sh precedence: needs-input.txt first, then the
    last NEEDS-INPUT: line in events.jsonl / output.log, then exit 42.
    An ordinary non-zero exit is never treated as needs-input."""
    td = _job_taskdir(ent)
    marker = td / "needs-input.txt"
    if marker.is_file():
        try:
            line = marker.read_text(errors="replace").splitlines()[0].strip()
            if line:
                return line[:300]
        except OSError:
            pass
    for name in ("events.jsonl", "output.log"):
        try:
            lines = (td / name).read_text(errors="replace").splitlines()
        except OSError:
            continue
        hits = []
        for ln in lines:
            text = ln
            if ln.lstrip().startswith("{"):
                try:
                    ev = json.loads(ln)
                except json.JSONDecodeError:
                    ev = {}
                if isinstance(ev, dict):
                    text = str(ev.get("text") or ev.get("content")
                               or ev.get("message") or "")
            if NEEDS_INPUT_MARK in text:
                hits.append(text.split(NEEDS_INPUT_MARK, 1)[1].strip())
        if hits:
            q = hits[-1][:300]
            # Persist it so Ada and answer delivery see the same text as
            # job-run.sh's _needs_input (which writes needs-input.txt).
            try:
                td.mkdir(parents=True, exist_ok=True)
                marker.write_text(q + "\n")
            except OSError:
                pass
            return q
    if _task_exit_code(ent) == NEEDS_INPUT_EXIT:
        return "Job needs direction — reply with the next step."
    return ""


def _job_doc(job_id: str, status: str, question: str = "",
             detail: str = "") -> dict:
    """Ledger doc fields (collection/key/lang/contentMd/meta) — the
    shape job-run.sh's mddb_job produces; posted through the board-api
    /memory write door (SEC-2236). Every meta value is a list; the
    bank's schema expects that shape."""
    now = datetime.now(timezone.utc).isoformat()
    meta = {"kind": ["job"], "status": [status], "job_id": [job_id],
            "host": [HOST], "ts": [now], "subject": ["job-" + job_id],
            "source": ["runner-agent"], "written_by": ["runner-agent"],
            "scope": ["tony"], "bank": ["devin-handoff"]}
    if question:
        meta["question"] = [question]
    body = f"Job {job_id} on {HOST}: {status}."
    if question:
        body += f"\n\nNeeds input: {question}"
    if detail:
        body += f"\n\n{detail[:2000]}"
    return {"collection": DISPATCH_JOB_COLLECTION, "key": "job/" + job_id,
            "lang": "en", "contentMd": body, "meta": meta}


def job_ledger_write(job_id: str, status: str, question: str = "",
                     detail: str = "") -> bool:
    """Best-effort upsert of job/<id> in the dispatch bank via the
    board-api /memory write door (migrate-agent-lane-mddb-writes,
    SEC-2236 — ada-ha-bank-devin-handoff is registry-governed
    write_policy=confirmed, so the service writer asserts confirmed).
    Returns False on failure — never raises, never blocks the lane."""
    if not JOB_LIFECYCLE_ON or not job_id:
        return False
    try:
        doc = _job_doc(job_id, status, question, detail)
        body = {"op": "put", "collection": doc["collection"],
                "key": doc["key"], "lang": doc["lang"],
                "contentMd": doc["contentMd"], "meta": doc["meta"],
                "confirmed": True, "tool": "runner-agent",
                "from": "chaba"}
        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            API + "/memory", data=payload,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except Exception as e:
        print(f"{job_id}: job ledger {status} write failed: {e}")
        return False


# Cross-host clock-skew allowance for answer freshness: an answer stamped
# slightly before job_awaiting.at still counts (NTP skew between the
# runner host and board-api/MDDB writers). Stale answers are never this
# close — they predate a whole task run.
ANSWER_FRESH_GRACE_S = 300


def _parse_ts(value) -> float | None:
    """epoch seconds from an ISO-8601 string, numeric epoch, or numeric
    string; None when unparseable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _answer_is_fresh(ts_value, since_iso: str) -> bool:
    """True when the answer's timestamp parses and is not older than the
    park it claims to resolve. An unparseable park `since` disables the
    gate (legacy/corrupt state — keep the old behavior); an unparseable
    answer timestamp fails closed so an undated stale line can never
    resume a job."""
    park = _parse_ts(since_iso)
    if park is None:
        return True
    ans = _parse_ts(ts_value)
    return ans is not None and ans > park - ANSWER_FRESH_GRACE_S


def _last_answer(ent: dict, since: str = "") -> str:
    """Newest authoritative answer delivered by board-api /respond to
    the task dir (kind:answer wins over review kind:comment lines).
    `since` is the job_awaiting.at park stamp — answers recorded before
    it (e.g. the line _job_answer_tick carries into each resumed task
    dir) are stale and must not re-resolve the next park."""
    try:
        lines = (_job_taskdir(ent) / "answers.jsonl").read_text(
            errors="replace").splitlines()
    except OSError:
        return ""
    for raw in reversed(lines):
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("kind") != "answer":
            continue
        answer = str(row.get("answer") or "").strip()
        if not answer:
            continue
        if not _answer_is_fresh(row.get("at"), since):
            continue
        return answer[:1000]
    return ""


def _request_answer(card: dict, cid: str, rid: str = "") -> str:
    """Answer recorded on the board request we raised. Runner claims
    don't carry action.task_id, so board-api's answers.jsonl delivery
    can't reach these task dirs — the card's own requests[] is the
    authoritative board-side channel. `rid` is the per-park request id
    stored in job_awaiting; without it (legacy parks) fall back to the
    original stable id job-input-<cid>."""
    want = rid or f"job-input-{cid}"
    for r in card.get("requests") or []:
        if not isinstance(r, dict) or r.get("id") != want:
            continue
        if r.get("status") == "answered":
            answer = str(r.get("answer") or "").strip()
            if answer:
                return answer[:1000]
    return ""


def _mddb_answer_ts(doc: dict, txt: str):
    """Best answer-time candidate from an answer/<id> doc: meta.ts (the
    writer's stamp), then updatedAt epoch, then the (<ts>) embedded in
    the contentMd header."""
    meta = doc.get("meta") or {}
    ts = meta.get("ts")
    if isinstance(ts, list) and ts:
        ts = ts[0]
    if _parse_ts(ts) is not None:
        return ts
    if _parse_ts(doc.get("updatedAt")) is not None:
        return doc.get("updatedAt")
    m = re.search(r"\(([^()\n]{10,40})\)\s*:", txt)
    if m and _parse_ts(m.group(1)) is not None:
        return m.group(1)
    return None


def _mddb_answer(cid: str, since: str = "") -> str:
    """Ada voice answers (devin_answer) land as answer/<id> in the same
    bank; they never touch the board request. Read the doc by key so the
    voice channel works without a task_id/answers.jsonl path. `since` is
    the job_awaiting.at park stamp — the doc is upserted per answer, so
    an old voice reply must not resolve a later park."""
    if not JOB_LIFECYCLE_ON:
        return ""
    try:
        payload = json.dumps({
            "collection": DISPATCH_JOB_COLLECTION,
            "key": f"answer/{cid}", "lang": "en"}).encode()
        req = urllib.request.Request(
            DISPATCH_JOB_MDDB + "/get", data=payload,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            doc = json.loads(resp.read())
        txt = str((doc or {}).get("contentMd") or "")
        # devin_answer writes "Answer for job <id> (<ts>):\n\n<message>"
        answer = txt.partition(":\n\n")[2].strip()
        if not answer:
            return ""
        if not _answer_is_fresh(_mddb_answer_ts(doc or {}, txt), since):
            return ""
        return answer[:1000]
    except Exception:
        return ""


def _raise_input_request(cid: str, question: str, rid: str) -> None:
    """Ask on the card so the normal answer path (board /respond, or a
    voice reply written into the requests[] entry) reaches the blocked
    task. The request id is per-park (job-input-<cid>-<epoch>): a stable
    id deduped against the already-answered entry, so a NEW question
    never got an open request and the OLD answer kept resolving every
    later park (the stale-answer resume churn). Still-open requests
    from earlier parks are superseded after the raise so the board
    shows exactly one live ask per blocked job."""
    prefix = f"job-input-{cid}"
    raised = False
    try:
        resp = api("/request", {
            "id": cid, "from": "chaba",
            "request_id": rid,
            "ask": f"Job needs your input: {question}",
            "options": [
                {"id": "answer", "label": "Answer — reply in chat",
                 "action": "none"},
                {"id": "hold", "label": "Hold — leave blocked",
                 "action": "hold"}],
            # the blocked job's way forward is the answer — record it as
            # the recommendation (ssot-optimize flags suggested-less
            # open requests)
            "suggested": "answer"})
        err = str((resp or {}).get("error") or "")
        if err and "duplicate" not in err.lower():
            print(f"{cid}: board input request failed: {err}")
        else:
            raised = True
    except Exception as e:
        print(f"{cid}: board input request failed: {e}")
    if not raised:
        return
    try:
        card = (api(f"/card/{cid}") or {}).get("card") or {}
        for r in card.get("requests") or []:
            if not isinstance(r, dict):
                continue
            old = str(r.get("id") or "")
            if old == rid or r.get("status") in ("answered", "closed"):
                continue
            if old != prefix and not old.startswith(prefix + "-"):
                continue
            api("/respond", {"id": cid, "from": "chaba",
                             "request_id": old,
                             "answer": "superseded — newer needs-input"})
    except Exception as e:
        print(f"{cid}: stale job-input sweep failed: {e}")


def _enter_awaiting(cid: str, ent: dict, question: str,
                    detail: str = "") -> None:
    """Park a finished task on Tony. Deliberately does NOT post
    /action finish — do_finish(ok=False) burns retries and auto-requeues,
    and a blocked job is not a failed job."""
    rid = f"job-input-{cid}-{int(time.time())}"
    # OPS-2527: the devin session ended when it parked — free the fleet
    # lease now instead of holding the cap slot until presence stops
    # refreshing it. Checked BEFORE job_awaiting is stamped (the flag
    # excludes parked claims from presence). A resume re-acquires
    # inside start_task.
    if _st_uses_devin(ent):
        devin_lane_release(cid)
    ent["job_awaiting"] = {
        "question": question,
        "at": datetime.now(timezone.utc).isoformat(),
        "rid": rid,
        "tid": ent.get("tid") or "", "unit": ent.get("unit") or ""}
    job_ledger_write(cid, "awaiting-user", question=question, detail=detail)
    _raise_input_request(cid, question, rid)
    api("/comment", {"id": cid, "from": "chaba",
                     "text": f"needs input: {question}",
                     "awaiting_action": True})
    _notify(cid, "needs-input", question[:160])


def _job_answer_tick(cid: str, ent: dict, cards_get) -> bool:
    """If Tony answered a blocked job, record it and resume the task.
    Returns True when a new unit is running on ent."""
    aw = ent.get("job_awaiting") or {}
    if aw.get("resume_failed"):
        return False  # a failed resume holds for a human — no silent loop
    card = cards_get().get(cid) or {}
    # Three answer channels, in authority order: a live answers.jsonl
    # (if a task_id was stamped), the board request we raised, or Ada's
    # voice-written MDDB answer doc. All three are freshness-gated
    # against the park stamp — an answer recorded before this park
    # resolved an earlier question and must not resume this one.
    since = str(aw.get("at") or "")
    answer = (_last_answer(ent, since)
              or _request_answer(card, cid, str(aw.get("rid") or ""))
              or _mddb_answer(cid, since))
    if not answer:
        return False
    job_ledger_write(cid, "answered", question=aw.get("question", ""),
                     detail=answer)
    api("/comment", {"id": cid, "from": "ada",
                     "text": f"answer received — resuming: {answer[:200]}"})
    if not card:
        aw["resume_failed"] = True
        api("/comment", {"id": cid, "from": "chaba",
                         "text": "answer recorded but card vanished — "
                                 "cannot resume; job holds for a human",
                         "awaiting_action": True})
        return False
    try:
        (_ensure_act(card))["last_answer"] = answer
    except Exception:
        pass
    u2, t2, e2 = start_task(card, "dispatch")
    if e2 or not u2:
        aw["resume_failed"] = True
        job_ledger_write(cid, "failed", detail=f"resume failed: {e2 or 'no unit'}")
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"resume failed: {e2 or 'no unit'} — "
                                 "job holds for a human",
                         "awaiting_action": True})
        return False
    # The resumed lane reads a fresh task dir; carry the authoritative
    # answer across so RAILS_OPENCODE's answers.jsonl line is actionable.
    try:
        newtd = _job_taskdir({"tid": t2})
        newtd.mkdir(parents=True, exist_ok=True)
        with (newtd / "answers.jsonl").open("a") as fh:
            fh.write(json.dumps({
                "at": datetime.now(timezone.utc).isoformat(),
                "card": cid, "from": "ada", "kind": "answer",
                "answer": answer}) + "\n")
    except OSError:
        pass
    ent.pop("job_awaiting", None)
    ent.update({"unit": u2, "tid": t2})
    return True


def note_gpu_defer(card: dict, reason: str) -> None:
    note_defer(card, "gpu", f"gpu preflight: {reason}")


# --- per-card retry ledger --------------------------------------------
# Comms texts that count as a deliberate re-arm. 'retry requested' and
# 're-queued' come from the retry verb (board button / answer-sweep),
# 'queued for processing' from the queue verb. action.attempts is NOT
# a forgive signal: it also bumps on kanban-dispatch's automated
# mark_start claim, so an interleaving sibling dispatcher would keep
# 'forgiving' the ledger and the flood would ping-pong between hosts.
# The producer re-arm 're-spawned from report page' (on_exists=queue)
# is deliberately absent too — that path IS the flood driver.
RETRY_REARM_TEXTS = ("retry requested", "queued for processing",
                     "re-queued")


def _retry_ledger() -> dict:
    try:
        log = json.loads(RETRY_FILE.read_text())
    except Exception:
        return {}
    if not isinstance(log, dict):
        return {}
    cutoff = time.time() - RETRY_TTL_S
    return {k: v for k, v in log.items()
            if isinstance(v, dict)
            and float(v.get("last_fail") or 0) > cutoff}


def _retry_save(log: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        RETRY_FILE.write_text(json.dumps(log, indent=1))
    except OSError:
        pass


def _rearm_count(card: dict) -> int:
    """Deliberate re-arms visible in comms — timestamp-free, so board
    clock skew never enters the compare."""
    return sum(1 for c in (card.get("comms") or [])
               if str((c or {}).get("text") or "") in RETRY_REARM_TEXTS)


def retry_record_failure(cid: str, card: dict | None = None) -> None:
    """Bump the consecutive-failure count and set next_ok (exponential,
    capped). One comms note per failure — bounded by RETRY_MAX, so the
    note stream can't flood the way the worktrees did."""
    if RETRY_MAX <= 0 or not cid:
        return
    log = _retry_ledger()
    ent = log.get(cid) or {}
    fails = int(ent.get("fails") or 0) + 1
    now = time.time()
    ent["fails"] = fails
    ent["last_fail"] = int(now)
    ent["next_ok"] = int(now + min(RETRY_MAX_S,
                                  RETRY_BASE_S * (2 ** (fails - 1))))
    if fails >= RETRY_MAX:
        ent["cap_at"] = int(now)  # auto re-arm cooldown anchor
    if card is not None:
        ent["rearms"] = _rearm_count(card)
    log[cid] = ent
    _retry_save(log)
    if fails >= RETRY_MAX:
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"{HOST} retry cap: {fails} "
                                 "consecutive failures — held on this "
                                 "host; a manual ↺ retry re-arms "
                                 "(RUNNER_RETRY_MAX)",
                         "awaiting_action": True})
    else:
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"{HOST} retry backoff: fail "
                                 f"{fails}/{RETRY_MAX} — next claim "
                                 "not before "
                                 f"{datetime.fromtimestamp(ent['next_ok']):%m-%d %H:%M}"})


def retry_record_success(cid: str) -> None:
    log = _retry_ledger()
    if cid in log:
        log.pop(cid)
        _retry_save(log)


def retry_gate(card: dict) -> str:
    """"" when this host may claim now, else the hold reason —
    'retry backoff until …' below RETRY_MAX fails, 'retry cap' at it.
    A deliberate re-arm since the last recorded failure forgives the
    ledger (a fresh re-arm comms note — see RETRY_REARM_TEXTS);
    producer re-arms do not. Called from claim_pass AND verdict_pass
    so /ready reports the real reason a queued card waits."""
    if RETRY_MAX <= 0:
        return ""
    cid = card.get("id") or ""
    ent = _retry_ledger().get(cid)
    if not ent:
        return ""
    rearms = _rearm_count(card)
    erms = ent.get("rearms")
    # A missing baseline means the entry was recorded before the card
    # was visible — establish it below without forgiving (an old
    # 'queued for processing' comms must not count as a fresh re-arm).
    if erms is not None and rearms > int(erms):
        log = _retry_ledger()
        log.pop(cid, None)
        _retry_save(log)
        return ""                      # deliberate re-arm — fresh slate
    fails = int(ent.get("fails") or 0)
    if fails >= RETRY_MAX:
        # bounded auto re-arm (OPS-2463): hold for the cooldown, then
        # forgive the ledger up to RETRY_REARM_MAX times; exhausted ->
        # escalate once (awaiting_action + alert) and keep holding.
        cap_at = int(ent.get("cap_at") or ent.get("last_fail") or 0)
        if RETRY_REARM_COOLDOWN_S > 0 and \
                time.time() - cap_at < RETRY_REARM_COOLDOWN_S:
            note_defer(card, "retry-cap",
                       f"retry cap: {fails} consecutive failures on this "
                       "host — held; a manual ↺ retry re-arms",
                       awaiting=True)
            return f"retry cap ({fails} fails)"
        auto = int(ent.get("auto_rearms") or 0)
        if auto >= RETRY_REARM_MAX:
            if not ent.get("cap_escalated"):
                ent["cap_escalated"] = True
                log = _retry_ledger()
                log[cid] = ent
                _retry_save(log)
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": f"{HOST} retry-cap auto re-arms "
                                         f"exhausted ({auto}/"
                                         f"{RETRY_REARM_MAX}) — the card "
                                         "keeps failing on this host; "
                                         "needs human review",
                                 "awaiting_action": True})
                _notify(cid, "fail",
                        f"retry-cap auto re-arms exhausted "
                        f"({auto}/{RETRY_REARM_MAX}) on {HOST} — "
                        "needs human review")
            note_defer(card, "retry-cap",
                       f"retry cap: {fails} consecutive failures on this "
                       "host — auto re-arms exhausted; a manual ↺ "
                       "retry re-arms", awaiting=True)
            return f"retry cap ({fails} fails — auto re-arms exhausted)"
        # auto re-arm — forgive the ledger: the identical fresh slate a
        # deliberate re-arm comms produces, bounded by auto_rearms.
        ent["fails"] = 0
        ent["auto_rearms"] = auto + 1
        ent["next_ok"] = 0
        ent.pop("cap_at", None)
        ent.pop("cap_escalated", None)
        ent["rearms"] = _rearm_count(card)
        log = _retry_ledger()
        log[cid] = ent
        _retry_save(log)
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"{HOST} auto re-arm "
                                 f"{auto + 1}/{RETRY_REARM_MAX} after "
                                 f"{RETRY_REARM_COOLDOWN_S // 3600}h "
                                 "retry-cap cooldown — failure ledger "
                                 "forgiven on this host (a manual ↺ "
                                 "retry still re-arms)"})
        return ""
    nxt = int(ent.get("next_ok") or 0)
    if time.time() < nxt:
        return (f"retry backoff until "
                f"{datetime.fromtimestamp(nxt):%m-%d %H:%M} "
                f"(fail {fails}/{RETRY_MAX})")
    # eligible again — establish/refresh the re-arm baseline so the
    # NEXT forgive still needs a re-arm after this point
    if erms != rearms:
        log = _retry_ledger()
        e2 = log.get(cid)
        if e2 is not None:
            e2["rearms"] = rearms
            _retry_save(log)
    return ""


# --- presentation watchdog --------------------------------------------

def _x_displays() -> list:
    """':N' for each live X socket."""
    try:
        return [f":{s.name[1:]}"
                for s in sorted(Path("/tmp/.X11-unix").glob("X*"))
                if s.name[1:].isdigit()]
    except OSError:
        return []


def _xauthority() -> str:
    for p in (os.environ.get("XAUTHORITY"),
              f"/run/user/{os.getuid()}/gdm/Xauthority",
              str(Path.home() / ".Xauthority")):
        if p and Path(p).exists():
            return p
    return ""


def vsync_flood_hits() -> int:
    """Stall-signature count in the last ~2min of journal + Xorg logs.
    A healthy desktop logs this never; the wedge floods it."""
    hits = 0
    try:
        r = sh(["journalctl", "-o", "cat",
                "--since", f"@{int(time.time()) - 120}",
                "-n", "4000", "--no-pager"], timeout=25)
        if r.returncode == 0:
            hits += sum(1 for ln in r.stdout.splitlines()
                        if VSYNC_PAT in ln)
    except subprocess.TimeoutExpired:
        pass
    for name in (Path.home() / ".local/share/xorg/Xorg.0.log",
                 Path("/var/log/Xorg.0.log")):
        try:
            r = sh(["tail", "-c", "1048576", str(name)], timeout=10)
            if r.returncode == 0:
                hits += sum(1 for ln in r.stdout.splitlines()
                            if VSYNC_PAT in ln)
        except subprocess.TimeoutExpired:
            pass
    return hits


def xrandr_probe() -> str:
    """'' when every live X display answers `xrandr --verbose` quickly —
    a wedged presentation path stalls or fails the query. Only failures
    count: a plain answer doesn't prove vblank flows."""
    if not shutil_which("xrandr"):
        return ""
    xa = _xauthority()
    for disp in _x_displays():
        env = dict(os.environ, DISPLAY=disp)
        if xa:
            env["XAUTHORITY"] = xa
        try:
            r = sh(["xrandr", "--verbose"], timeout=XRANDR_TIMEOUT,
                   env=env)
        except subprocess.TimeoutExpired:
            return f"xrandr {disp} timed out ({XRANDR_TIMEOUT}s)"
        if r.returncode != 0:
            err = (r.stderr or "") + (r.stdout or "")
            if "Can't open display" in err or "uthorization" in err:
                continue  # auth/perm issue — not a wedge signal
            return f"xrandr {disp} rc={r.returncode}"
    return ""


def display_stalled() -> tuple:
    """(stalled, detail) — either signal alone is enough."""
    hits = vsync_flood_hits()
    if hits >= VSYNC_FLOOD_MIN:
        return True, f"vsync stall signature x{hits} in ~2min of logs"
    xr = xrandr_probe()
    if xr:
        return True, xr
    return False, ""


def watchdog_pass(st: dict) -> bool:
    """Guard the desktop while a gpu task runs. Stall strikes: 1 =
    deprioritize (renice + tight CPUQuota), >=WD_STRIKES = SIGSTOP the
    unit. WD_HEALTHY consecutive healthy probes SIGCONT a task we
    paused. State lives in the entry's `wd` dict."""
    if not WD_ON:
        return False
    entries = {cid: e for cid, e in st.items()
               if e.get("gpu") and e.get("unit")}
    if not entries:
        return False
    if not any(unit_active(e["unit"]) for e in entries.values()):
        return False
    stalled, detail = display_stalled()
    changed = False
    for cid, e in entries.items():
        unit = e["unit"]
        wd = e.setdefault("wd", {})
        if stalled:
            if not unit_active(unit):
                continue  # exited mid-stall — finish_pass reports it
            wd["healthy"] = 0
            wd["strikes"] = wd.get("strikes", 0) + 1
            changed = True
            if wd["strikes"] == 1:
                _deprioritize_unit(unit, WD_CPU_QUOTA, WD_NICE)
                api("/comment", {"id": cid, "from": "chaba",
                    "text": f"display watchdog: {detail} — deprioritized "
                            f"{unit} (nice {WD_NICE}, CPUQuota "
                            f"{WD_CPU_QUOTA}); will pause if the stall "
                            f"persists"})
            elif wd["strikes"] >= WD_STRIKES and not wd.get("paused"):
                _signal_job(unit, "SIGSTOP")
                wd["paused"] = True
                api("/comment", {"id": cid, "from": "chaba",
                    "text": f"display watchdog: still stalled ({detail}) "
                            f"— PAUSED {unit} (SIGSTOP). " + UNSTICK +
                            f"; resume the task with {_resume_hint(unit)} "
                            f"(or wait — the "
                            f"watchdog auto-resumes on healthy probes)"})
            elif wd.get("paused") and wd["strikes"] == WD_STRIKES + 8:
                api("/comment", {"id": cid, "from": "chaba",
                    "text": f"display watchdog: {unit} still paused, "
                            f"display still stalled ~10min on — "
                            + UNSTICK})
        else:
            wd["strikes"] = 0
            if wd.get("paused"):
                wd["healthy"] = wd.get("healthy", 0) + 1
                changed = True
                if wd["healthy"] >= WD_HEALTHY:
                    _signal_job(unit, "SIGCONT")
                    wd["paused"] = False
                    wd["healthy"] = 0
                    enforce_task_limits(unit)  # undo the throttle
                    api("/comment", {"id": cid, "from": "chaba",
                        "text": f"display watchdog: probes healthy — "
                                f"resumed {unit} (SIGCONT)"})
    return changed


def _devnest_script(name: str) -> Path | None:
    """scripts/devnest/<name> resolver — works both in-checkout
    (scripts/board/runner-agent.py) and deployed to ~/.local/bin
    (single-file install; parents[2] then points at ~/)."""
    cands = [Path(__file__).resolve().parents[2] / "scripts" / "devnest"
             / name,
             Path.home() / "CascadeProjects/chaba/scripts/devnest" / name]
    env = os.environ.get("DEVNEST_SCRIPTS_DIR")
    if env:
        cands.insert(0, Path(env) / name)
    for p in cands:
        if p.is_file():
            return p
    return None


def oc_profiles_module():
    """Import scripts/devnest/opencode_profiles.py from this checkout —
    same lazy pattern as dr_module(); None when unavailable."""
    p = _devnest_script("opencode_profiles.py")
    if p is None:
        return None
    spec = importlib.util.spec_from_file_location("opencode_profiles", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_KK_MAC = None
_KK_MAC_TRIED = False
_KK_ADM = None
_KK_ADM_TRIED = False


def kk_mac_admission_module():
    """Load kk_mac_admission.py directly — the runner's claim path must
    gate on the SAME thermal thresholds/state as the shim and the on-host
    worker, without duplicating them here. Same lazy pattern as
    kk_mac_module(); None when unavailable."""
    global _KK_ADM, _KK_ADM_TRIED
    if _KK_ADM_TRIED:
        return _KK_ADM
    _KK_ADM_TRIED = True
    p = _devnest_script("kk_mac_admission.py")
    if p is None:
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "kk_mac_admission", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _KK_ADM = m
    except Exception:
        _KK_ADM = None
    return _KK_ADM


def kk_mac_thermal_gate(snap: dict | None = None) -> dict:
    """Claim-time thermal projection of kk_mac_admission.thermal_gate().
    Pass the snapshot already taken by kk_mac_probe() so the claim path
    does ONE MDDB search and cannot race the sticky-state transition.
    A missing module or a failed probe fails CLOSED (lane treated as
    ineligible) so a hot/unknown node is never claimed. Only thermal
    reasons are reported — every other claim gate stays untouched."""
    adm = kk_mac_admission_module()
    if adm is None:
        return {"eligible": False, "reasons": ["thermal_probe_failed"],
                "thermal_source": "admission_missing"}
    try:
        res = (adm.thermal_gate(snap=snap) if snap is not None
               else adm.thermal_gate())
        res["thermal_source"] = "kk_mac_admission"
        return res
    except Exception as exc:
        return {"eligible": False,
                "reasons": [f"thermal_probe_failed:{type(exc).__name__}"],
                "thermal_source": "probe_error"}


def kk_mac_module():
    """Import scripts/devnest/kk_mac_executor.py — same lazy pattern as
    dr_module(); None when unavailable."""
    global _KK_MAC, _KK_MAC_TRIED
    if _KK_MAC_TRIED:
        return _KK_MAC
    _KK_MAC_TRIED = True
    p = _devnest_script("kk_mac_executor.py")
    if p is None:
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "kk_mac_executor", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _KK_MAC = m
    except Exception:
        _KK_MAC = None
    return _KK_MAC


def kk_mac_servable() -> bool:
    """May this host RUN the kk_mac_local executor — the env gate plus a
    resolvable executor module."""
    return bool(KK_MAC_LANES) and kk_mac_module() is not None


_KK_PROBE = [0.0, None]


def kk_mac_probe() -> dict:
    """Heartbeat liveness for the KK-Mac lane, cached ~60s — used at
    claim time by hosts that can't serve the lane themselves: a live
    eligible lane means leave the card for a capable runner; anything
    else means the card just needs its next lane. Probe failure reads
    as ineligible (the lane is effectively unavailable)."""
    now = time.time()
    if now - _KK_PROBE[0] < 60 and _KK_PROBE[1] is not None:
        return _KK_PROBE[1]
    kme = kk_mac_module()
    adm = kk_mac_admission_module()
    snap = None
    probe_error = ""
    if adm is not None:
        # ONE admission probe feeds both the liveness result and the
        # thermal gate. kme.probe() is a thin wrapper over this same
        # snapshot(); calling it as well would double the MDDB search and
        # let the sticky thermal state change between the two reads.
        try:
            snap = adm.snapshot()
        except Exception as exc:
            probe_error = f"probe_failed:{type(exc).__name__}"
            snap = {"eligible": False, "reasons": [probe_error]}
    if snap is not None:
        res = dict(snap)
        res.setdefault("lane", "kk_mac_local")
        if kme is None:
            res["eligible"] = False
            res["reasons"] = list(dict.fromkeys(
                list(res.get("reasons") or []) + ["executor_missing"]))
    else:
        try:
            res = (kme.probe() if kme is not None
                   else {"eligible": False, "reasons": ["executor_missing"]})
        except Exception:
            res = {"eligible": False, "reasons": ["probe_failed"]}
    # Thermal claim gate (kk-mac thermal control): reuse the SAME snapshot
    # so thresholds and sticky state live only in kk_mac_admission. A hot,
    # cooling, or unmeasurable node makes the lane ineligible here — the
    # existing try-first fallback still carries the card to the next lane.
    if probe_error:
        thermal = {"eligible": False, "reasons": [probe_error],
                   "thermal_source": "probe_error"}
    else:
        thermal = kk_mac_thermal_gate(snap=snap)
    res = dict(res)
    if not thermal.get("eligible"):
        reasons = list(dict.fromkeys(
            list(res.get("reasons") or [])
            + list(thermal.get("reasons") or [])))
        res["eligible"] = False
        res["reasons"] = reasons
    res["thermal"] = thermal
    _KK_PROBE[0], _KK_PROBE[1] = now, res
    return res


def kk_mac_contract_ok(a: dict) -> bool:
    """Is the action block a servable kk_mac_local contract — admitted
    task class and (when declared) an artifact path inside the lane's
    roots. Prompt size is an admission question, checked at start."""
    if str(a.get("task_class") or "").strip() not in KK_MAC_TASK_CLASSES:
        return False
    kme = kk_mac_module()
    art = str(a.get("artifact") or "").strip()
    if art and kme is not None and not kme.artifact_allowed(art):
        return False
    return True


def start_kk_mac_lane(card: dict, unit: str) -> tuple:
    """Run the bounded kk_mac_local executor in a dispatch worktree.

    Same lifecycle as start_opencode_lane: worktree + taskdir meta/
    usage, a devin-task-<tid> unit running kk_mac_executor.py, and the
    finish pass gates the merge on the verdict. Admission is probed
    HERE (fresh, right before the unit launches): an ineligible lane
    returns (KK_MAC_FALLBACK, "", reason) so the caller continues the
    card on the next lane under the same claim — never a silent devin
    run and never a starved card."""
    a = _act(card)
    kme = kk_mac_module()
    if kme is None:
        return "", "", ("kk_mac_executor.py missing in this checkout — "
                        "can't serve the contract")
    cid = card["id"]
    task_class = str(a.get("task_class") or "").strip()
    if task_class not in KK_MAC_TASK_CLASSES:
        return "", "", (f"executor=kk_mac_local needs action.task_class "
                        f"in {sorted(KK_MAC_TASK_CLASSES)} — fail closed")
    prompt = str(a.get("prompt") or "").strip() or \
        (card.get("spec") or "").strip() or \
        f"{card.get('title', '')}\n\n{card.get('note', '')}".strip()
    expect = a.get("expect") if isinstance(a.get("expect"), dict) else {}
    art = str(a.get("artifact") or "").strip() or \
        f"evals/kk-mac-lane/out/{cid}.json"
    if not kme.artifact_allowed(art):
        return "", "", (f"artifact {art!r} outside the kk_mac roots — "
                        "fail closed")
    # Fresh admission probe BEFORE the worktree spend — the contract
    # says a stale/unavailable/overloaded KK-Mac falls back, and the
    # fallback is cheaper than an isolated worktree.
    try:
        gate = kme.admission_gate(task_class, prompt)
    except Exception as e:
        return KK_MAC_FALLBACK, "", \
            f"admission probe failed: {type(e).__name__}"
    if not gate.get("eligible"):
        return KK_MAC_FALLBACK, "", \
            "ineligible: " + ",".join(gate.get("reasons") or ["?"])
    repo_name = str(a.get("repo") or "chaba")
    dr = dr_module()
    ent = (dr.repos().get(repo_name) if dr else None) or {}
    root = Path(ent.get("path") or "")
    if not root.is_dir():
        return "", "", f"no dispatch repo checkout for {repo_name}"
    tid = unit.removeprefix("runner-")
    branch = f"dispatch/{tid}"
    worktree = Path.home() / f"CascadeProjects/dispatch-wt-{tid}"
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        taskdir.mkdir(parents=True, exist_ok=True)
        wterr = _stale_worktree_gate(root, worktree, taskdir, tid)
        if wterr:
            return "", "", wterr
        base = f"origin/{ent.get('default_branch') or 'master'}"
        fr = sh(["git", "-C", str(root), "fetch", "-q", "origin",
                 ent.get('default_branch') or 'master'], timeout=300)
        if fr.returncode:
            # an unchecked fetch failure used to cut the worktree from a
            # STALE origin/master silently — the run then diffs/merges
            # against a base the repo moved past (OPS-3865 retro)
            return "", "", ("worktree base fetch failed — refusing to "
                            "cut from a possibly-stale origin ref: "
                            + (fr.stderr or fr.stdout).strip()[:200])
        r = sh(["git", "-C", str(root), "worktree", "add", "-B", branch,
                str(worktree), base], timeout=120)
        if r.returncode:
            return "", "", (r.stderr or r.stdout).strip()[:240]
        dbranch = ent.get('default_branch') or 'master'
        started = datetime.now(timezone.utc).isoformat()
        model = os.environ.get("KK_MAC_MODEL", "qwen3:8b")
        meta = {"repo": repo_name, "branch": branch,
                "worktree": str(worktree), "repo_root": str(root),
                "default_branch": dbranch,
                "base": f"origin/{dbranch}",
                "executor": "kk_mac_local", "card": cid,
                "provider": "ollama", "model": model,
                "task_class": task_class, "unit": unit,
                "task_id": tid, "started_at": started}
        (taskdir / "meta.json").write_text(json.dumps(meta, indent=1))
        usage = {"task_id": tid, "card": cid, "unit": unit,
                 "host": HOST, "executor": "kk_mac_local",
                 "provider": "ollama", "model": model,
                 "task_class": task_class, "artifact": art,
                 "started_at": started}
        (taskdir / "usage.json").write_text(json.dumps(usage, indent=1))
        (taskdir / "prompt.txt").write_text(prompt)
        (taskdir / "expect.json").write_text(json.dumps(expect, indent=1))
    except Exception as e:
        return "", "", f"kk_mac worktree setup: {e}"
    shell = (
        f"cd {shlex.quote(str(worktree))} && "
        f"python3 scripts/devnest/kk_mac_executor.py run "
        f"--card {shlex.quote(cid)} --task-id {shlex.quote(tid)} "
        f"--task-class {shlex.quote(task_class)} "
        f"--worktree {shlex.quote(str(worktree))} "
        f"--taskdir {shlex.quote(str(taskdir))} "
        f"--artifact {shlex.quote(art)} "
        f"--model {shlex.quote(model)} "
        f"--prompt-file {shlex.quote(str(taskdir / 'prompt.txt'))} "
        f"--expect-file {shlex.quote(str(taskdir / 'expect.json'))} "
        f"2>&1 | tee {shlex.quote(str(taskdir / 'kk_mac.log'))}; "
        "rc=$${PIPESTATUS[0]}; "
        f"echo \"$$rc\" > {shlex.quote(str(taskdir / 'exit_code'))}; "
        "exit $$rc"
    )
    # Outer runtime bound (OPS-0999): the executor's own urlopen/ssh
    # timeouts bound each call, but a stuck probe/monitor could still
    # hold the unit forever — arm RuntimeMaxSec from the card's
    # action.timeout_s, default 900s (one bounded generate + memory
    # sampling fits comfortably).
    try:
        tmax = int(a.get("timeout_s") or 0) or 900
    except (TypeError, ValueError):
        tmax = 900
    err = rt_launch(f"devin-task-{tid}",
                    f"runner {cid} kk_mac {task_class}", shell,
                    timeout_s=tmax)
    if err:
        return "", "", err
    return f"devin-task-{tid}", tid, ""


def _kk_mac_tokens_fragment(usage: dict) -> str:
    """lane-savings TOKENS_RE-compatible usage fragment for a finished
    kk_mac_local run (card kk-mac-usage-to-lane-savings). Compact JSON —
    lane-savings matches the literal `"tokens":{"total":N,"input":N,
    "output":N}` inside action.result, which board-api stores as
    result[:300], so finish_pass PREPENDS this to the finish result.
    Ollama counts: prompt_eval_count = input, eval_count = output."""
    try:
        inp = int(usage.get("prompt_eval_count") or 0)
        out = int(usage.get("eval_count") or 0)
    except (TypeError, ValueError):
        return ""
    if not (inp or out):
        return ""
    return (f'{{"tokens":{{"total":{inp + out},"input":{inp},'
            f'"output":{out}}}}} ')


def finish_kk_mac_lane(cid: str, ent: dict, card: dict) -> tuple:
    """kk_mac_local closeout — runs BEFORE close_out_merge like
    finish_opencode_lane. Returns (may_merge, notes, fallback_reason):

    - verdict pass AND the declared artifact landed in the worktree ->
      may_merge=True; the merge gate stamps verified.
    - verdict fallback (lane declined mid-run or invalid output) ->
      may_merge=False + fallback_reason set; the caller runs the next
      lane under the same claim and the stale worktree is cleaned up.
    - verdict fail/missing (contract violation, crashed unit) ->
      may_merge=False, no fallback — the card is held for a human."""
    tid = ent.get("tid") or ""
    if not tid:
        unit = ent.get("unit") or ""
        tid = (unit[len("devin-task-"):]
               if unit.startswith("devin-task-") else "")
    if not tid:
        return True, [], ""
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except Exception:
        return True, [], ""  # no meta -> not a kk_mac task
    if str(meta.get("executor") or "") != "kk_mac_local":
        return True, [], ""
    notes = []
    try:
        usage = json.loads((taskdir / "usage.json").read_text())
    except Exception:
        usage = {}
    try:
        verdict = json.loads((taskdir / "verdict.json").read_text())
    except Exception:
        verdict = {}
    try:
        result = json.loads(
            (taskdir / "kk_mac_result.json").read_text())
    except Exception:
        result = {}
    frag = _kk_mac_tokens_fragment(result.get("usage") or {})
    if frag:
        # finish_pass prepends this to its /action result so the
        # TOKENS_RE fragment lands inside board-api's result[:300]
        # cap -> action.result -> lane-savings token evidence.
        ent["result_extra"] = frag
    art = str(verdict.get("artifact")
              or (_act(card)).get("artifact") or "")
    wt = Path(str(meta.get("worktree") or ""))
    landed = bool(art) and (wt / art).is_file()
    if landed:
        try:  # durable copy for the task record
            (taskdir / "artifact.out").write_text(
                (wt / art).read_text())
        except OSError:
            pass
    v = str(verdict.get("verdict") or "")
    usage.update({"verdict": v or "missing",
                  "artifact_landed": landed,
                  "checks": verdict.get("checks") or {},
                  "reasons": verdict.get("reasons") or [],
                  "usage": result.get("usage") or {}})
    try:
        (taskdir / "usage.json").write_text(json.dumps(usage, indent=1))
    except OSError:
        pass
    if v == "pass" and landed:
        u = result.get("usage") or {}
        notes.append(f"kk_mac_local artifact landed {art} — verifier "
                     f"pass (eval_tokens={u.get('eval_count')})")
        return True, notes, ""
    fb = ""
    if v == "fallback" or (not v and result):
        reasons = ";".join(verdict.get("reasons")
                           or result.get("reasons") or ["unknown"])
        fb = reasons[:240]
        notes.append(f"kk_mac_local fell back: {fb}")
        # the declared artifact evidence stays in the taskdir; the
        # stale kk_mac worktree/branch is cleaned up so the next lane's
        # dispatch worktree machinery runs clean
        root = Path(str(meta.get("repo_root") or ""))
        if wt.is_dir() and root.is_dir():
            sh(["git", "-C", str(root), "worktree", "remove", "--force",
                str(wt)], timeout=60)
            sh(["git", "-C", str(root), "branch", "-D",
                str(meta.get("branch") or "")], timeout=30)
    elif v == "pass" and not landed:
        notes.append("merge held — verifier passed but the declared "
                     f"artifact {art or '(none)'} did not land")
    else:
        checks = "; ".join(f"{k}={x}" for k, x in
                           list((verdict.get("checks") or {}).items())[:4])
        detail = checks or v or "no verdict"
        notes.append("merge held — kk_mac_local contract requires "
                     f"artifact + verifier pass ({detail})")
    return False, notes, fb


# S3 staged-dispatch admission (OPS-1255): the read-only profiles Tony
# approved for the sampling window. ssot-research + storage-dryrun were
# added 2026-11-12 (option A on the S3-source request); paid-frontier-
# report via OPS-2555. doc-draft joined 2026-12-28 under OPS-3530 —
# empty mcp allowlist + cheap tier + artifact dirs inside the staged
# roots, so it satisfies the queue-staged envelope contract as-is.
# info-find / mddb-sequence / gs-capture-eval joined the same day under
# the OPS-3530 capacity-expansion card after per-profile verification
# against every admit() + check_envelope gate (mirror of
# dispatch_repos.STAGED_LANE_PROFILES — keep in lockstep). gs-capture-
# eval's target_host.allowed=[idc02] is honored by queue staging's
# profile-host pin, so only idc02 claims its envelopes.
# ops-remote-read stays on its own bounds (S3_REMOTE_READ_PROFILES —
# declared remote subject_host + mcp_debug allowlist); proposal-only /
# plan-route-only are S0 shadow pilots, branch-code disabled below S5,
# artifact-write is S4-only.
S3_STAGED_PROFILES = {"ops-readonly", "ssot-research", "storage-dryrun",
                      "paid-frontier-report", "doc-draft", "info-find",
                      "mddb-sequence", "gs-capture-eval",
                      "ops-bounded-run", "ops-bounded-report"}
# OPS-1025: ops-remote-read is admitted under its own bounds — the
# subject may be a declared REMOTE host and the envelope MUST
# allowlist the mcp_debug read surface (an empty allowlist renders no
# MCP servers, so remote facts would be impossible/fabricated).
S3_REMOTE_READ_PROFILES = {"ops-remote-read"}
S3_REMOTE_READ_MCP = "mcp_debug"


def prepare_profile_dispatch(card, tid, prof, model, ocp,
                             closeout=False):
    a = _act(card)
    raw = a.get("lane_envelope")
    if not isinstance(raw, dict):
        raise ValueError("lane_envelope must be a complete job object")
    env = json.loads(json.dumps(raw))
    env.pop("_path", None)
    errs = ocp.lane_gate.lint_envelope(env)
    if errs:
        raise ValueError("; ".join(errs))
    # Staged-lane pool (KNB-2727): envelope.target_host names a pool
    # member, not necessarily THIS host — any pool host may serve the
    # card. Rebind to the serving host before the expected-fields
    # check so lane-envelope.json records who actually ran it. A
    # foreign pin stays put and fails the check loudly.
    if _canon_host(env.get("target_host")) in _staged_lane_hosts():
        env["target_host"] = HOST
    # env.task_class is the LANE class — a profile class_map translates
    # the author's queue class at staging (OPS-3770) while
    # action.task_class keeps the queue class as provenance. Compare
    # the envelope against the RESOLVED class or every mapped card
    # fails start with 'lane envelope differs'.
    _tcd = str(a.get("task_class") or "").strip()
    if _tcd:
        _dr = dr_module()
        _exp_tc = (_dr.lane_class_for(prof, _tcd) if _dr is not None
                   else str((prof.get("class_map") or {}).get(_tcd, _tcd)))
    else:
        _exp_tc = str(env.get("task_class") or "")
    expected = {"card": card["id"], "profile": prof["id"], "model": model,
                "provider": model_provider(model), "executor": "opencode",
                "target_host": HOST, "task_class": _exp_tc}
    if any(env.get(k) != v for k, v in expected.items()):
        raise ValueError("lane envelope differs from the declared executor/card/host/model/class")
    remote_read = prof["id"] in S3_REMOTE_READ_PROFILES
    mcp_allow = env.get("mcp_allowlist")
    if remote_read:
        mcp_ok = (isinstance(mcp_allow, list) and bool(mcp_allow)
                  and S3_REMOTE_READ_MCP in mcp_allow)
    else:
        # OPS-3530 ph.3: the envelope may carry any subset of the
        # profile's own mcp.allowed ceiling — queue staging writes
        # prof.mcp.allowed ∩ stage-permitted tools (was hardcoded []).
        # check_envelope below re-verifies the same profile bound and
        # lane_gate.admit() the stage bound at claim.
        prof_mcp = set((prof.get("mcp") or {}).get("allowed") or [])
        mcp_ok = (isinstance(mcp_allow, list)
                  and all(t in prof_mcp for t in mcp_allow))
    env_subj = _canon_host(env.get("subject_host"))
    act_subj = _canon_host(a.get("subject_host"))
    subject_ok = ((env_subj in ("", _host_key())
                   and act_subj in ("", _host_key()))
                  if not remote_read else
                  bool(env_subj) and env_subj == act_subj)
    # S4 widening (KNB-3805): when THIS host's lane has reached S4 the
    # reversible-write window opens — the artifact-write profile and
    # the artifact_write class join the admitted set. lane_gate.admit()
    # re-decides stage/quota/rollback at claim-probe and run time; this
    # gate only mirrors the class/profile window so a write envelope
    # staged for an S4 host isn't refused by a compiled-for-S3 check.
    # Hosts below S4 keep the read-only window verbatim — their
    # claim-probe defers wrong_stage transiently, so a pool card
    # pinned to an S4 host waits for it instead of failing here.
    lane_stage = ""
    try:
        lane_stage = str((ocp.lane_gate.load_stage() or {})
                         .get("current_stage") or "")
    except Exception:
        lane_stage = ""
    s4_open = lane_stage in ("S4", "S5")
    # S5 widening (OPS-3855): at the terminal stage the branch-code
    # profile + branch_code class join the admitted set. Supervised-only
    # until the 2027-01-01 unattended flip (Tony directive after the
    # OPS-3865 pilot): branch-code now admits EITHER supervision mode —
    # watched and unwatched runs both end pending_independent and never
    # self-merge. lane_gate.admit() re-decides stage/rollback/
    # strong-model/independent-verifier at claim-probe and run time.
    s5_open = lane_stage == "S5"
    classes = (("read_only", "report", "diagnosis") if remote_read
               else (("read_only", "report")
                     + (("artifact_write",) if s4_open else ())
                     + (("branch_code",) if s5_open else ())))
    admitted = ((S3_STAGED_PROFILES | ({"artifact-write"} if s4_open
                                       else set())
                 | ({"branch-code"} if s5_open else set()))
                if not remote_read else S3_REMOTE_READ_PROFILES)
    branch_code_sup = (prof["id"] == "branch-code"
                       and env.get("task_class") == "branch_code")
    unattended_ok = (True
                     if branch_code_sup
                     else env.get("unattended", True) is True)
    prof_stages = prof.get("stages") or ["S3"]
    if (_host_key() not in _staged_lane_hosts()
            or env.get("stage") not in prof_stages
            or prof["id"] not in admitted
            or not mcp_ok
            or env.get("task_class") not in classes
            # action.target_host may be absent on pool-staged cards
            # (any pool host claims); a declared pin must still name
            # THIS host
            or (str(a.get("target_host") or "").strip()
                and _canon_host(a["target_host"]) != _host_key()) \
            or not unattended_ok
            or not subject_ok):
        raise ValueError("staged dispatch currently admits only unattended "
                         + "/".join(sorted(_staged_lane_hosts()))
                         + " read-only reports "
                         "(" + "/".join(sorted(S3_STAGED_PROFILES)) + ")"
                         + (" plus S4 artifact-write reversible writes "
                            if s4_open else "")
                         + (" plus S5 branch-code worktree tasks "
                            "(merge held for independent review) "
                            if s5_open else "")
                         + ("(this host's lane is " + lane_stage + ")"
                            if s4_open else "")
                         + " and ops-remote-read remote diagnoses with a "
                         "declared matching subject_host + mcp_debug "
                         "allowlist; non-remote mcp_allowlist entries "
                         "must stay within the profile's mcp.allowed")
    # OPS-2555 hard gate — author-staged envelopes bypass claim
    # routing, so approval + daily cap re-check here at start.
    if _paid_dispatch(card, model):
        if not _paid_approved(a):
            raise ValueError("paid_frontier dispatch requires "
                             "action.paid_approved (explicit budget "
                             "approval) — refusing billable run")
        # Closeout re-runs this contract to catch post-admission card
        # edits — but the spend is already sunk, so the daily cap must
        # not hold verification/merge of a completed run (OPS-2558
        # canary: $11.60 run crossed the $10 cap mid-flight and its
        # closeout was held until midnight).
        if not closeout:
            spent = _paid_spend_today(ocp)
            if spent >= PAID_FRONTIER_DAILY_CAP_USD:
                raise ValueError(f"paid_frontier daily cap reached: "
                                 f"${spent:.2f} >= "
                                 f"${PAID_FRONTIER_DAILY_CAP_USD:.2f} "
                                 "(PAID_FRONTIER_DAILY_CAP_USD)")
    art = str((env.get("artifact") or {}).get("path") or "")
    if not art or Path(art).is_absolute() or ".." in Path(art).parts or art != a.get("artifact"):
        raise ValueError("lane artifact must match the declared relative artifact path")
    if (env.get("verifier") or {}) != prof.get("verifier"):
        raise ValueError("staged closeout requires the profile's held-out verifier")
    errs = ocp.lane_gate.lint_envelope(env) + ocp.check_envelope(env, prof)
    if errs:
        raise ValueError("; ".join(errs))
    env.update(id=tid, dispatch_card=True,
               task=str(card.get("spec") or card.get("title") or ""))
    # the unattended forcing is a safety rail for the unattended lane;
    # the S5 branch-code window above already validated the exact
    # required value per class, so a supervised envelope keeps its
    # unattended:false instead of being silently flipped into a mode
    # the human-watch evidence can't support (OPS-3855).
    if not branch_code_sup:
        env["unattended"] = True
    return env


def _opencode_key_shell(raw_alias, *, paid: bool = False) -> tuple[str, str]:
    """Return (shell_prefix, err) resolving LITELLM_KEY for OpenCode runs.
    Empty alias defaults to DEVNEST with ADA -> CHABA -> LITELLM_KEY fallback
    for free/non-paid runs, and strictly to LITELLM_KEY_PAID for paid_frontier
    runs (SEC-0081 — never starve DEVNEST/ADA/CHABA). Explicit aliases stay
    strict so a misconfigured pin fails loudly."""
    raw = str(raw_alias or "").strip()
    alias = (raw or ("paid" if paid else "devnest")).upper()
    if alias not in ("ADA", "CHABA", "BENCH", "KK", "MICHAEL", "CLINE",
                     "DEVNEST", "OCB", "PAID"):
        return "", "unknown profile credential alias"
    if not raw and paid:
        key_expr = "${LITELLM_KEY_PAID:-}"
    elif not raw:
        key_expr = "${LITELLM_KEY_DEVNEST:-${LITELLM_KEY_ADA:-${LITELLM_KEY_CHABA:-${LITELLM_KEY:-}}}}"
    else:
        key_expr = "${LITELLM_KEY_" + alias + ":-}"
    return (
        "set -a; "
        "[ -f $$HOME/.config/secrets/litellm-chaba.env ] && . $$HOME/.config/secrets/litellm-chaba.env; "
        "[ -f $$HOME/.config/secrets/litellm-keys.env ] && . $$HOME/.config/secrets/litellm-keys.env; "
        "[ -f $$HOME/.config/secrets/litellm-devnest.env ] && . $$HOME/.config/secrets/litellm-devnest.env; "
        "[ -f $$HOME/.config/secrets/litellm-paid.env ] && . $$HOME/.config/secrets/litellm-paid.env; "
        f"export LITELLM_KEY={key_expr}; ",
        "",
    )


def launch_profile_dispatch(card, env, taskdir, worktree, tid):
    # resolve through opencode_bin() — the same $OPENCODE_BIN/PATH/install-
    # location chain the claim gates use; bare shutil.which misses
    # ~/.opencode/bin when the unit PATH doesn't carry it (con01's first
    # staged claim died 'opencode on PATH' 2026-12-23, OPS-3061 fail 1/3)
    oc_bin = opencode_bin()
    if not oc_bin:
        return "", "", "stage-aware profile controller requires opencode on PATH"
    timeout = env.get("timeout_s", 420)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 0 < timeout <= 420:
        return "", "", "profile dispatch timeout_s must be 1..420"
    job = taskdir / "lane-envelope.json"
    job.write_text(json.dumps(env, indent=1))
    meta_path = taskdir / "meta.json"
    meta = json.loads(meta_path.read_text())
    verifier = worktree / env["verifier"]["ref"]
    meta.update(executor="opencode:profile-run", lane_envelope=env, opencode_binary=oc_bin,
                verifier_sha256=hashlib.sha256(verifier.read_bytes()).hexdigest())
    meta_path.write_text(json.dumps(meta, indent=1))
    key_shell, key_err = _opencode_key_shell(
        (_act(card)).get("llm_key_alias"),
        paid=_paid_dispatch(card, str(env.get("model") or "")))
    if key_err:
        return "", "", key_err
    shell = (
        key_shell
        + "export LITELLM_KEY_BENCH=$$LITELLM_KEY; "
        # transient devin-task-* units don't inherit runner-agent.service
        # drop-in env — admit()'s S1+ env_gate needs OPENCODE_LANES=1 in
        # the unit's own env (idc02 staged-dispatch failure, 2026-11-14)
        "export OPENCODE_LANES=1; "
        f"export PATH={shlex.quote(str(Path(oc_bin).parent))}:$$PATH; "
        f"cd {shlex.quote(str(worktree))} && python3 scripts/devnest/opencode_profiles.py run "
        f"{shlex.quote(str(job))} --controller-heartbeat "
        f"> {shlex.quote(str(taskdir / 'profile-result.json'))} "
        f"2> {shlex.quote(str(taskdir / 'profile-stderr.log'))}; "
        f"rc=$$?; echo $$rc > {shlex.quote(str(taskdir / 'exit_code'))}; exit $$rc"
    )
    err = rt_launch(f"devin-task-{tid}",
                    f"runner {card['id']} staged read-only profile",
                    shell, timeout_s=timeout + 60)
    return ("", "", err) if err else (f"devin-task-{tid}", tid, "")


def _task_units_active(tid: str) -> bool:
    """True while a devin-task-<tid> unit — the base unit or a -fuN
    followup, which shares the taskdir/worktree — is still running.
    The stale-worktree gate must never pull a live tree."""
    base = f"devin-task-{tid}"
    if unit_active(base):
        return True
    fu = re.compile(re.escape(base) + r"-fu\d+$")
    if task_runtime() == "launchd":
        try:
            cands = [p.name[:-len(".plist")]
                     for p in _launchd_dir().glob(f"{base}-fu*.plist")]
        except OSError:
            cands = []
    else:
        r = sh(["systemctl", "--user", "list-units", "--all",
                "--no-legend", "--plain", f"{base}*"], timeout=15)
        cands = []
        for ln in (r.stdout or "").splitlines():
            parts = ln.split()
            if parts:
                u = parts[0].removesuffix(".service")
                if fu.fullmatch(u):
                    cands.append(u)
    return any(unit_active(u) for u in cands)


def _stale_worktree_reapable(taskdir: Path) -> bool:
    """Whether the previous attempt behind a leftover dispatch-wt-<tid>
    is provably over. The payload shell writes taskdir/exit_code at
    exit and the lane closeout writes verdict.json — either is durable
    finish evidence (OPS-1039). A meta.json naming a lane-family
    executor (opencode*/kk_mac_local) proves this machinery launched
    the dead run — the caller already proved no devin-task-<tid> unit
    is live, so SIGKILL/RuntimeMaxSec/failed-launch residue is safe to
    reap. A foreign executor, a meta with no executor, or no meta at
    all defers unless finish evidence exists — never reap what we
    can't attribute."""
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
        ex = meta.get("executor")
        if ex is not None:
            ex = str(ex)
            return ex.startswith("opencode") or ex == "kk_mac_local"
    except Exception:
        pass
    return (taskdir / "exit_code").is_file() or \
        (taskdir / "verdict.json").is_file()


def _remove_dispatch_worktree(root: Path, worktree: Path) -> str:
    """"" when the stale dispatch worktree is gone, else the reason it
    had to stay. The tree's own git context names the repo that owns
    it — action.repo can change between retries, so the caller's
    checkout isn't guaranteed to be the owner. A tree git still
    registers (locked or otherwise unremovable) stays and the caller
    defers; an unregistered leftover is plain directory residue."""
    repo = root
    r = sh(["git", "-C", str(worktree), "rev-parse",
            "--git-common-dir"], timeout=15)
    if r.returncode == 0:
        common = Path(r.stdout.strip())
        if not common.is_absolute():
            common = (worktree / common).resolve()
        repo = common.parent
    r = sh(["git", "-C", str(repo), "worktree", "remove",
            "--force", str(worktree)], timeout=60)
    if r.returncode == 0:
        sh(["git", "-C", str(repo), "worktree", "prune"], timeout=30)
        return ""
    chk = sh(["git", "-C", str(repo), "worktree", "list",
              "--porcelain"], timeout=15)
    registered = any(ln.strip() == f"worktree {worktree}"
                     for ln in (chk.stdout or "").splitlines())
    if registered:
        return (r.stderr or r.stdout).strip()[:200]
    try:
        shutil.rmtree(worktree)
    except OSError as e:
        return f"{(r.stderr or r.stdout).strip()[:160]}; rmtree: {e}"
    sh(["git", "-C", str(repo), "worktree", "prune"], timeout=30)
    return ""


def _stale_worktree_gate(root: Path, worktree: Path,
                         taskdir: Path, tid: str) -> str:
    """"" when the dispatch worktree path is free for a fresh
    `git worktree add`, else the reason this start must defer
    (opencode-retry-stale-worktree / OPS-1039). A held or failed lane
    run leaves dispatch-wt-<tid> behind; the tid is stable across
    retries — runner-* unit names truncate the epoch for long card
    ids — so every retry used to die on "worktree already exists"
    until a human removed the dir. Order matters: a live
    devin-task-<tid> unit defers even when a stale exit_code from a
    prior attempt is present; only a provably-over previous run is
    reaped."""
    if not worktree.exists():
        return ""
    if _task_units_active(tid):
        return ("worktree already exists and the previous run is "
                f"still active: {worktree}")
    if not _stale_worktree_reapable(taskdir):
        return ("worktree already exists and the previous run left "
                f"no usable finish evidence: {worktree}")
    err = _remove_dispatch_worktree(root, worktree)
    if err:
        return f"stale worktree kept — removal failed: {err}"
    return ""


def start_opencode_lane(card: dict, lane: str, unit: str) -> tuple:
    if not isinstance((_act(card)).get("lane_envelope"), dict):
        return "", "", "OpenCode admission requires a complete action.lane_envelope; unstaged dispatch is held"
    return _start_opencode_lane(card, lane, unit)


def _start_opencode_lane(card: dict, lane: str, unit: str) -> tuple:
    """Run a profile-scoped opencode lane in a dispatch worktree.

    The generic build agent is kept out of unattended routing
    (opencode-task-agent-profiles): the lane must resolve a task-scoped
    profile (action.agent_profile — action.profile as the pre-contract
    alias — else LANE_PROFILES), which is rendered into a worktree-local
    opencode config — custom agent + builtin agents disabled + minimal
    MCP + permission rules — and the run addresses it via --agent.

    Executor contract (opencode-explicit-executor-routing): this path
    requires OPENCODE_LANES=1 AND a real opencode binary — the caller
    normally gates on both at claim time, but the check repeats here so
    no route reaches devin-free OpenCode execution silently. The run
    stamps executor/provider/model/profile into taskdir meta.json AND
    usage.json, and tees the opencode event stream to events.jsonl so
    the finish pass can land the declared artifact and the close-out
    can prove who ran the work."""
    if not OPENCODE_LANES:
        return "", "", ("OPENCODE_LANES=0 on this runner — the opencode "
                        "executor is disabled; the card needs an "
                        "OpenCode-capable runner, not a devin run")
    oc_bin = opencode_bin()
    if not oc_bin:
        return "", "", "opencode is not installed on this runner"
    a = _act(card)
    prof_id = str(card_profile(card) or LANE_PROFILES.get(lane) or "")
    if not prof_id:
        return "", "", f"no task profile for lane {lane or '(none)'} — " \
                       "the opencode executor requires " \
                       "action.agent_profile or a mapped lane (generic " \
                       "build agent is not an unattended executor)"
    ocp = oc_profiles_module()
    if ocp is None:
        return "", "", "opencode_profiles.py missing in this " \
                       "checkout — profile render impossible"
    try:
        prof = ocp.load_profile(prof_id)
    except SystemExit as e:
        return "", "", f"profile {prof_id}: {e}"
    # model precedence: explicit action.model > profile
    # default_for_lane > lane table > the profile's declared default —
    # identical to dispatch_repos._lane_envelope_plan so the staged
    # envelope's env.model always equals what the claim resolves.
    # Provider/executor namespaces must match
    # (devin-executor-model-routing): opencode takes provider/model
    # ids, so a bare devin id (e.g. a devin lane pick persisted by an
    # earlier claim) is skipped for the next candidate rather than
    # launched into an unknown-model failure.
    model = ""
    for cand in (str(a.get("model") or "").strip(),
                 _profile_lane_model(prof, lane),
                 str(LANE_MODELS.get(lane) or ""),
                 str(((prof.get("model") or {}).get("default")) or "")):
        if cand and model_valid_for_executor(cand, "opencode"):
            model = cand
            break
    if not model:
        return "", "", (f"no model resolvable for profile {prof_id} — "
                        "set action.model or a lane")
    provider = model_provider(model)
    repo_name = str(a.get("repo") or "chaba")
    dr = dr_module()
    ent = (dr.repos().get(repo_name) if dr else None) or {}
    root = Path(ent.get("path") or "")
    if not root.is_dir():
        return "", "", f"no dispatch repo checkout for {repo_name}"
    tid = unit.removeprefix("runner-")
    staged_env = None
    if "lane_envelope" in a:
        try:
            staged_env = prepare_profile_dispatch(card, tid, prof, model, ocp)
        except (ValueError, TypeError, KeyError) as e:
            return "", "", f"staged profile admission contract: {e}"
    branch = f"dispatch/{tid}"
    worktree = Path.home() / f"CascadeProjects/dispatch-wt-{tid}"
    # Match devin-dispatch's task metadata so the existing closeout/merge
    # gate can discover this OpenCode session after the unit exits —
    # plus the executor contract fields (provider/model/profile/card)
    # and usage.json so the trail proves who ran the work.
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        taskdir.mkdir(parents=True, exist_ok=True)
        wterr = _stale_worktree_gate(root, worktree, taskdir, tid)
        if wterr:
            return "", "", wterr
        base = f"origin/{ent.get('default_branch') or 'master'}"
        fr = sh(["git", "-C", str(root), "fetch", "-q", "origin",
                 ent.get('default_branch') or 'master'], timeout=300)
        if fr.returncode:
            # an unchecked fetch failure used to cut the worktree from a
            # STALE origin/master silently — the run then diffs/merges
            # against a base the repo moved past (OPS-3865 retro)
            return "", "", ("worktree base fetch failed — refusing to "
                            "cut from a possibly-stale origin ref: "
                            + (fr.stderr or fr.stdout).strip()[:200])
        r = sh(["git", "-C", str(root), "worktree", "add", "-B", branch,
                str(worktree), base], timeout=120)
        if r.returncode:
            return "", "", (r.stderr or r.stdout).strip()[:240]
        dbranch = ent.get('default_branch') or 'master'
        started = datetime.now(timezone.utc).isoformat()
        meta = {"repo": repo_name, "branch": branch,
                "worktree": str(worktree), "repo_root": str(root),
                "default_branch": dbranch,
                "base": f"origin/{dbranch}",
                "executor": f"opencode:{lane or prof_id}",
                "card": card["id"], "provider": provider,
                "model": model, "profile": prof_id, "lane": lane,
                "unit": unit, "task_id": tid,
                "started_at": started}
        (taskdir / "meta.json").write_text(json.dumps(meta, indent=1))
        usage = {"task_id": tid, "card": card["id"], "unit": unit,
                 "host": HOST, "executor": "opencode",
                 "provider": provider, "model": model,
                 "profile": prof_id, "lane": lane,
                 "artifact": str(a.get("artifact") or ""),
                 "started_at": started}
        (taskdir / "usage.json").write_text(json.dumps(usage, indent=1))
    except Exception as e:
        return "", "", f"OpenCode worktree setup: {e}"
    if staged_env is not None:
        try:
            return launch_profile_dispatch(card, staged_env, taskdir, worktree, tid)
        except (OSError, ValueError, KeyError) as e:
            return "", "", f"staged profile launch: {e}"
    spec = (card.get("spec") or "").strip() or \
        f"{card.get('title', '')}\n\n{card.get('note', '')}"
    task = spec + "\n\n" + RAILS_OPENCODE.format(
        id=card["id"], host=HOST, api=API,
        answerfile=str(_job_taskdir({"tid": tid}) / "answers.jsonl"))
    # Render the task-scoped profile into a worktree-local opencode
    # config: profile agent only, builtin agents disabled, MCP surface
    # minimal (proxy-only, only when present), permission rules from
    # the profile. Render failure = the lane can't start.
    confdir = worktree / ".opencode-profile"
    try:
        synth = {"id": tid, "card": card["id"],
                 # the prompt's target is the declared SUBJECT first —
                 # remote-read profiles diagnose a host they don't run
                 # on (OPS-1021: hardcoding HOST told the agent to
                 # diagnose idc02, so it never reached for mcp_debug)
                 "target_host": str(a.get("subject_host") or
                                    a.get("target_host") or HOST),
                 "subject_host": str(a.get("subject_host") or ""),
                 "model": model, "mcp_allowlist":
                     list((prof.get("mcp") or {}).get("allowed") or []),
                 "artifact": {"path": str(a.get("artifact") or ""),
                              "schema": ""}}
        cfg = ocp.render_config(synth, prof)
        allowfile_spec = cfg.pop("_allowfile", None)
        confdir.mkdir(parents=True, exist_ok=True)
        if allowfile_spec:
            # the allowlist proxy spawns the upstream command FROM the
            # allowfile — rendered then discarded meant the mcp server
            # could never launch and the agent had no remote tools at
            # all (OPS-1021 remote-read run, 2026-11-02)
            af = confdir / f"allowlist.{ocp.agent_name(prof_id)}.json"
            # the proxy Popen's the command without a shell — expand ~
            # in the profile's upstream command here
            if isinstance(allowfile_spec.get("command"), list):
                allowfile_spec = dict(allowfile_spec)
                allowfile_spec["command"] = [
                    os.path.expanduser(str(x))
                    for x in allowfile_spec["command"]]
            af.write_text(json.dumps(allowfile_spec, indent=1))
            # v2 nests servers under mcp.servers; fall back to the flat
            # v1 shape for configs rendered before the migration.
            _mcp = cfg.get("mcp") or {}
            for srv in (mcp_s if isinstance(mcp_s := _mcp.get("servers"), dict)
                        else _mcp).values():
                srv.setdefault("environment", {})["MCP_ALLOWFILE"] = str(af)
        (confdir / "opencode.json").write_text(json.dumps(cfg, indent=1))
    except SystemExit as e:
        return "", "", f"profile {prof_id}: {e}"
    except Exception as e:
        return "", "", f"profile render: {e}"
    # The event stream tees to events.jsonl — durable proof for the
    # finish pass (artifact extraction, tool-call audit) that also
    # survives journal rotation.
    key_shell, key_err = _opencode_key_shell(
        a.get("llm_key_alias"),
        paid=_paid_dispatch(card, model))
    if key_err:
        return "", "", key_err
    oc_argv = [oc_bin, "run", "--format", "json"]
    if opencode_needs_standalone(oc_bin):
        oc_argv.append("--standalone")
    oc_argv += ["--model", model,
                "--agent", ocp.agent_name(prof_id), task]
    events = taskdir / "events.jsonl"
    # Denial-streak circuit breaker (OPS-0999 follow-up): headless
    # doom_loop can't escalate, so N consecutive permission denials
    # trip the guard — it kills the child, writes
    # taskdir/denial-breaker.json, and the unit exits nonzero instead
    # of burning the whole RuntimeMaxSec budget in a retry loop.
    # action.denial_streak_max / OPENCODE_DENIAL_STREAK_MAX override
    # the default; 0 disables. Missing guard script = plain tee
    # (RuntimeMaxSec still bounds the run).
    try:
        streak = int(a.get("denial_streak_max")
                     or os.environ.get("OPENCODE_DENIAL_STREAK_MAX")
                     or 10)
    except (TypeError, ValueError):
        streak = 10
    guard = _devnest_script("opencode_stream_guard.py") \
        if streak > 0 else None
    if guard is not None:
        inner = (f"python3 -u {shlex.quote(str(guard))} "
                 f"--events {shlex.quote(str(events))} "
                 f"--max-streak {streak} "
                 f"--marker {shlex.quote(str(taskdir / 'denial-breaker.json'))} "
                 f"-- {shlex.join(oc_argv)}")
        rc_expr = "$$?"
    else:
        inner = (f"{shlex.join(oc_argv)} 2>&1 | "
                 f"tee {shlex.quote(str(events))}")
        rc_expr = "$${PIPESTATUS[0]}"
    shell = (
        key_shell +
        f"export OPENCODE_CONFIG={shlex.quote(str(confdir / 'opencode.json'))}; "
        f"cd {shlex.quote(str(worktree))} && "
        f"{inner}; "
        f"rc={rc_expr}; "
        f"echo \"$$rc\" > {shlex.quote(str(taskdir / 'exit_code'))}; "
        "exit $$rc"
    )
    # Outer runtime bound (OPS-0999): a looping agent must die with the
    # unit — the subprocess timeout in opencode_profiles.run() does not
    # apply to this direct systemd-run shell. Same chain as the lane:
    # card action.timeout_s -> profile fixture timeout_s -> 420s.
    tmax = 0
    try:
        tmax = int(a.get("timeout_s") or 0)
        if not tmax:
            fyaml = ocp._fixture_dir(prof) / "task.yaml"
            m = re.search(r"(?m)^timeout_s:\s*(\d+)",
                          fyaml.read_text() if fyaml.is_file() else "")
            tmax = int(m.group(1)) if m else 420
    except Exception:
        tmax = 420
    err = rt_launch(f"devin-task-{tid}",
                    f"runner {card['id']} OpenCode {lane or prof_id}",
                    shell, timeout_s=tmax)
    if err:
        return "", "", err
    return f"devin-task-{tid}", tid, ""


def start_nlm_lane(card: dict, unit: str) -> tuple:
    """Run a NotebookLM batch task as a dispatch executor (OPS-1048 #3).

    Shells scripts/nlm/nlm_batch.py inside the task dir: create/reuse a
    notebook, optional source add, one query, answer -> artifact file.
    The artifact is the evidence (finish_nlm_lane)."""
    if not NLM_LANES:
        return "", "", ("NLM_LANES=0 on this runner — the nlm_batch "
                        "executor is disabled; the card needs an "
                        "nlm-capable runner, not a devin run")
    if not nlm_available():
        return "", "", ("nlm_batch lane needs ~/.local/bin/nlm + "
                        "~/.notebooklm profile")
    a = _act(card)
    cid = card.get("id") or ""
    repo = str(a.get("repo") or "chaba")
    dr = dr_module()
    ent = (dr.repos().get(repo) if dr else None) or {}
    root = Path(ent.get("path") or "")
    script = root / "scripts" / "nlm" / "nlm_batch.py"
    if not script.is_file():
        return "", "", f"scripts/nlm/nlm_batch.py missing in {root}"
    spec = (card.get("spec") or "").strip() or card.get("title", "")
    tid = unit.removeprefix("runner-")
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        taskdir.mkdir(parents=True, exist_ok=True)
        (taskdir / "prompt.txt").write_text(spec)
        (taskdir / "meta.json").write_text(json.dumps({
            "card": cid, "task": tid, "host": HOST,
            "executor": "nlm_batch", "repo": repo,
            "model": "notebooklm (Google AI Pro)"}, indent=1))
    except OSError as e:
        return "", "", f"taskdir: {e}"
    out = str(a.get("artifact") or "result.md")
    if "/" in out or out.startswith(".."):
        return "", "", f"action.artifact {out!r} must be a bare filename"
    argv_n = (["python3", str(script), "--prompt-file", "prompt.txt",
               "--out", out,
               "--title", str(card.get("title") or "")[:80]])
    nb = str(a.get("nlm_notebook") or "").strip()
    if nb:
        argv_n += ["--notebook", nb]
    for k, flag in (("nlm_source_file", "--source-file"),
                    ("nlm_source_text", "--source-text"),
                    ("nlm_source_url", "--source-url")):
        v = str(a.get(k) or "").strip()
        if v:
            argv_n += [flag, v]
    shell = (f"cd {shlex.quote(str(taskdir))} && "
             f"{shlex.join(argv_n)} > run.log 2>&1")
    u2 = f"devin-task-{tid}"
    # Same OPS-0999 bound as the other lanes: action.timeout_s or the
    # script-lane default — an nlm_batch hang must not hold the unit.
    try:
        ntmax = int(a.get("timeout_s") or 0) or 1800
    except (TypeError, ValueError):
        ntmax = 1800
    err = rt_launch(u2, f"runner {cid} nlm {repo}", shell,
                    timeout_s=ntmax)
    if err:
        return "", "", err
    return u2, tid, ""


def finish_nlm_lane(cid: str, ent: dict, card: dict) -> tuple:
    """nlm_batch closeout: artifact file in the task dir is the
    evidence. Returns (may_merge, notes) — always False (no merge
    exists) so finish posts verified=False review with the artifact
    path + first lines in comms."""
    tid = ent.get("tid") or ""
    if not tid:
        u = ent.get("unit") or ""
        tid = (u[len("devin-task-"):]
               if u.startswith("devin-task-") else "")
    if not tid:
        return True, []
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except Exception:
        return True, []
    if str(meta.get("executor") or "") != "nlm_batch":
        return True, []
    out = str((_act(card)).get("artifact") or "result.md")
    art = taskdir / out
    if art.is_file() and art.stat().st_size:
        head = art.read_text()[:400].replace("\n", " ")
        return False, [f"nlm_batch artifact {art} "
                       f"({art.stat().st_size}B): {head[:300]}"]
    log = ""
    try:
        log = (taskdir / "run.log").read_text()[-300:]
    except OSError:
        pass
    return False, [f"nlm_batch produced no artifact {out} — "
                   f"run.log tail: {log or '(none)'}"]


def start_nlm_lane(card: dict, unit: str) -> tuple:
    """Run a NotebookLM batch task as a dispatch executor (OPS-1048 #3).

    Shells scripts/nlm/nlm_batch.py inside the task dir: create/reuse a
    notebook, optional source add, one query, answer -> artifact file.
    The artifact is the evidence (finish_nlm_lane)."""
    if not NLM_LANES:
        return "", "", ("NLM_LANES=0 on this runner — the nlm_batch "
                        "executor is disabled; the card needs an "
                        "nlm-capable runner, not a devin run")
    if not nlm_available():
        return "", "", ("nlm_batch lane needs ~/.local/bin/nlm + "
                        "~/.notebooklm profile")
    a = _act(card)
    cid = card.get("id") or ""
    repo = str(a.get("repo") or "chaba")
    dr = dr_module()
    ent = (dr.repos().get(repo) if dr else None) or {}
    root = Path(ent.get("path") or "")
    script = root / "scripts" / "nlm" / "nlm_batch.py"
    if not script.is_file():
        return "", "", f"scripts/nlm/nlm_batch.py missing in {root}"
    spec = (card.get("spec") or "").strip() or card.get("title", "")
    tid = unit.removeprefix("runner-")
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        taskdir.mkdir(parents=True, exist_ok=True)
        (taskdir / "prompt.txt").write_text(spec)
        (taskdir / "meta.json").write_text(json.dumps({
            "card": cid, "task": tid, "host": HOST,
            "executor": "nlm_batch", "repo": repo,
            "model": "notebooklm (Google AI Pro)"}, indent=1))
    except OSError as e:
        return "", "", f"taskdir: {e}"
    out = str(a.get("artifact") or "result.md")
    if "/" in out or out.startswith(".."):
        return "", "", f"action.artifact {out!r} must be a bare filename"
    argv_n = (["python3", str(script), "--prompt-file", "prompt.txt",
               "--out", out,
               "--title", str(card.get("title") or "")[:80]])
    nb = str(a.get("nlm_notebook") or "").strip()
    if nb:
        argv_n += ["--notebook", nb]
    for k, flag in (("nlm_source_file", "--source-file"),
                    ("nlm_source_text", "--source-text"),
                    ("nlm_source_url", "--source-url")):
        v = str(a.get(k) or "").strip()
        if v:
            argv_n += [flag, v]
    shell = (f"cd {shlex.quote(str(taskdir))} && "
             f"{shlex.join(argv_n)} > run.log 2>&1")
    u2 = f"devin-task-{tid}"
    # Same OPS-0999 bound as the other lanes: action.timeout_s or the
    # script-lane default — an nlm_batch hang must not hold the unit.
    try:
        ntmax = int(a.get("timeout_s") or 0) or 1800
    except (TypeError, ValueError):
        ntmax = 1800
    err = rt_launch(u2, f"runner {cid} nlm {repo}", shell,
                    timeout_s=ntmax)
    if err:
        return "", "", err
    return u2, tid, ""


def finish_nlm_lane(cid: str, ent: dict, card: dict) -> tuple:
    """nlm_batch closeout: artifact file in the task dir is the
    evidence. Returns (may_merge, notes) — always False (no merge
    exists) so finish posts verified=False review with the artifact
    path + first lines in comms."""
    tid = ent.get("tid") or ""
    if not tid:
        u = ent.get("unit") or ""
        tid = (u[len("devin-task-"):]
               if u.startswith("devin-task-") else "")
    if not tid:
        return True, []
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except Exception:
        return True, []
    if str(meta.get("executor") or "") != "nlm_batch":
        return True, []
    out = str((_act(card)).get("artifact") or "result.md")
    art = taskdir / out
    if art.is_file() and art.stat().st_size:
        head = art.read_text()[:400].replace("\n", " ")
        return False, [f"nlm_batch artifact {art} "
                       f"({art.stat().st_size}B): {head[:300]}"]
    log = ""
    try:
        log = (taskdir / "run.log").read_text()[-300:]
    except OSError:
        pass
    return False, [f"nlm_batch produced no artifact {out} — "
                   f"run.log tail: {log or '(none)'}"]


def start_hermes_lane(card: dict, unit: str) -> tuple:
    """Run a bounded non-git Hermes Agent task (OPS-1477 v2).

    Shells scripts/hermes/hermes_lesson_polish_runner.py inside an
    isolated per-task HERMES_HOME under the task dir; never touches
    ~/.hermes/config.yaml or ~/.hermes/kanban.db. Defaults to shadow-only
    unless HERMES_LIVE_UPSERT=1."""
    if not HERMES_LANES:
        return "", "", ("HERMES_LANES=0 on this runner — the hermes "
                        "executor is disabled; it will never fall back "
                        "to devin")
    if not hermes_available():
        return "", "", ("hermes lane needs ~/.local/bin/hermes or "
                        "hermes on PATH")
    a = _act(card)
    cid = card.get("id") or ""
    repo = str(a.get("repo") or "chaba")
    dr = dr_module()
    ent = (dr.repos().get(repo) if dr else None) or {}
    root = Path(ent.get("path") or "")
    script = root / "scripts" / "hermes" / "hermes_lesson_polish_runner.py"
    if not script.is_file():
        return "", "", f"scripts/hermes/hermes_lesson_polish_runner.py missing in {root}"
    tc = str(a.get("task_class") or "lesson_polish").strip()
    if tc not in HERMES_TASK_CLASSES:
        return "", "", (f"executor=hermes needs action.task_class in "
                        f"{sorted(HERMES_TASK_CLASSES)} — fail closed")
    bounded = tc in HERMES_BOUNDED_TASK_CLASSES
    model = str(a.get("model") or os.environ.get("HERMES_MODEL",
                                                 "gemini-3.5-flash-lite")).strip()
    seed_rel = a.get("hermes_seed_file")
    if seed_rel is not None:
        if (not isinstance(seed_rel, str) or len(seed_rel) > 200
                or seed_rel.startswith("/") or ".." in seed_rel.split("/")
                or not seed_rel.startswith("evals/hermes-lesson-polish/")):
            return "", "", (f"hermes_seed_file {seed_rel!r} must be a safe "
                            "repo-relative path under evals/hermes-lesson-polish/")
    max_l = a.get("hermes_max_lessons")
    if max_l is not None:
        if (not isinstance(max_l, int) or isinstance(max_l, bool)
                or not (1 <= max_l <= 20)):
            return "", "", f"hermes_max_lessons {max_l!r} must be int 1..20"
    tid = unit.removeprefix("runner-")
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    # Bounded classes (summary/structured_extract): build the same
    # prompt/expect/artifact contract kk_mac_local gets — prompt falls
    # back action.prompt -> spec -> title+note, artifact defaults under
    # the hermes lane roots. Fail closed on contract violations.
    bounded_files = {}
    if bounded:
        prompt = str(a.get("prompt") or "").strip() or \
            str(card.get("spec") or "").strip() or \
            f"{card.get('title', '')}\n\n{card.get('note', '')}".strip()
        if not prompt:
            return "", "", ("executor=hermes bounded task has no prompt "
                            "(action.prompt/spec/title all empty)")
        if len(prompt) > HERMES_MAX_PROMPT_CHARS:
            return "", "", (f"hermes bounded prompt exceeds "
                            f"{HERMES_MAX_PROMPT_CHARS} chars — fail closed")
        expect = a.get("expect") if isinstance(a.get("expect"), dict) else {}
        art = str(a.get("artifact") or "").strip() or \
            f"evals/hermes-lane/out/{cid}.json"
        if not any(art == r.rstrip("/") or art.startswith(r)
                   for r in HERMES_ARTIFACT_ROOTS):
            return "", "", (f"artifact {art!r} outside the hermes bounded "
                            f"roots {HERMES_ARTIFACT_ROOTS} — fail closed")
        bounded_files = {"prompt": prompt, "expect": expect,
                         "artifact": art}
    try:
        taskdir.mkdir(parents=True, exist_ok=True)
        (taskdir / "meta.json").write_text(json.dumps({
            "card": cid, "task": tid, "host": HOST,
            "executor": "hermes", "repo": repo,
            "task_class": tc, "model": model}, indent=1))
        if bounded:
            (taskdir / "prompt.txt").write_text(bounded_files["prompt"])
            (taskdir / "expect.json").write_text(
                json.dumps(bounded_files["expect"], indent=1))
    except OSError as e:
        return "", "", f"taskdir: {e}"
    argv_h = [
        "python3", str(script),
        "--task-class", tc,
        "--card-id", cid,
        "--board-api", API,
        "--out-dir", str(taskdir),
        "--repo-root", str(root),
        "--model", model,
    ]
    if bounded:
        argv_h += [
            "--prompt-file", str(taskdir / "prompt.txt"),
            "--expect-file", str(taskdir / "expect.json"),
            "--artifact", bounded_files["artifact"],
        ]
    if seed_rel:
        argv_h += ["--seed-file", seed_rel]
    if max_l is not None:
        argv_h += ["--max-lessons", str(max_l)]
    shell = (
        f"cd {shlex.quote(str(taskdir))} && "
        f"{shlex.join(argv_h)} > run.log 2>&1; "
        f"rc=$$?; echo $$rc > {shlex.quote(str(taskdir / 'exit_code'))}; "
        f"exit $$rc"
    )
    u2 = f"devin-task-{tid}"
    try:
        htmax = int(a.get("timeout_s") or 0) or 900
    except (TypeError, ValueError):
        htmax = 900
    live_upsert = (
        "1"
        if (os.environ.get("HERMES_LIVE_UPSERT", "0") == "1" and not seed_rel)
        else "0"
    )
    hermes_env = {"HERMES_LIVE_UPSERT": live_upsert}
    err = rt_launch(u2, f"runner {cid} hermes {tc}", shell,
                    timeout_s=htmax, env=hermes_env)
    if err:
        return "", "", err
    return u2, tid, ""


def finish_hermes_lane(cid: str, ent: dict, card: dict) -> tuple:
    """hermes closeout: verdict.json in the task dir is the evidence.
    Returns (may_merge, notes) — always False (non-git executor, no
    branch merge) so finish posts review with pass/fail counts."""
    tid = ent.get("tid") or ""
    if not tid:
        u = ent.get("unit") or ""
        tid = (u[len("devin-task-"):]
               if u.startswith("devin-task-") else "")
    if not tid:
        return True, []
    taskdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    try:
        meta = json.loads((taskdir / "meta.json").read_text())
    except Exception:
        return True, []
    if str(meta.get("executor") or "") != "hermes":
        return True, []
    vpath = taskdir / "verdict.json"
    if vpath.is_file() and vpath.stat().st_size:
        try:
            v = json.loads(vpath.read_text())
        except Exception as e:
            return False, [f"hermes verdict.json unreadable: {e}"]
        status = "pass" if v.get("ok") else "fail"
        notes = [
            f"hermes {status} ({v.get('mode', 'shadow')}): "
            f"{v.get('passed', 0)}/{v.get('total', 0)} passed, "
            f"{v.get('upserted', 0)} upserted, "
            f"model={v.get('model', '?')} "
            f"({vpath})"
        ]
        # Bounded classes (summary/structured_extract): the response IS
        # the deliverable — surface it on the card (truncated) since the
        # non-git lane has no worktree merge to carry it.
        if (v.get("ok") and
                str(meta.get("task_class") or "") in
                HERMES_BOUNDED_TASK_CLASSES):
            try:
                res = json.loads(
                    (taskdir / "hermes_bounded_result.json").read_text())
                text = str(res.get("response") or "").strip()
                if text:
                    cap = 3000
                    body = text if len(text) <= cap else \
                        text[:cap] + f"… [+{len(text) - cap} chars]"
                    notes.append(
                        f"hermes {meta.get('task_class')} result:\n{body}")
            except Exception:
                pass
        return False, notes
    log = ""
    try:
        log = (taskdir / "run.log").read_text()[-300:]
    except OSError:
        pass
    return False, [f"hermes produced no verdict.json — "
                   f"run.log tail: {log or '(none)'}"]


def start_task(card: dict, typ: str) -> tuple:
    """Kick off the claimed card; returns (unit_name, task_id, error)."""
    cid = card["id"]
    a = _act(card)
    # Drop any leftover primer lines from a previous claim — only lines
    # the devin-path build below injects may ride this card's comms.
    global LAST_PC_RESULT
    LAST_PRIMER_LINES.clear()
    LAST_GOOD_LINES.clear()
    LAST_PC_COMMS.clear()
    LAST_PC_RESULT = None
    unit = re.sub(r"[^a-zA-Z0-9_-]", "-",
                  f"runner-{cid}-{int(time.time())}")[:60]
    if typ == "container":
        c = a.get("container") or {}
        cmd = c.get("cmd")
        cmd = (["sh", "-c", cmd] if isinstance(cmd, str)
               else [str(x) for x in (cmd or [])])
        env = []
        for k, v in (c.get("env") or {}).items():
            env += ["-e", f"{k}={v}"]
        err = rt_launch(
            unit, f"runner {cid}",
            _exit_capture(unit, workdir=None,
                          cmd=["podman", "run", "--rm",
                               f"--pull={c.get('pull', 'missing')}",
                               f"--name={unit}"] + env +
                              [str(c["image"])] + cmd))
        return ("", "", err) if err else (unit, "", "")
    elif typ == "script":
        c = a.get("script") or {}
        url = c.get("repo_url") or REPO_URLS.get(c.get("repo", "chaba"))
        try:
            path = sync_repo(c.get("repo", "chaba"), url,
                             c.get("ref") or "master")
        except RuntimeError as e:
            return "", "", str(e)[:240]
        workdir = str(path / (c.get("workdir") or "."))
        cmd = c.get("cmd")
        cmd = (["bash", "-lc", cmd] if isinstance(cmd, str)
               else [str(x) for x in cmd])
        senv = {str(k): str(v)
                for k, v in (c.get("env") or {}).items()}
        err = rt_launch(unit, f"runner {cid}",
                        _exit_capture(unit, workdir, cmd),
                        timeout_s=int(c.get("timeout", 1800)), env=senv)
        return ("", "", err) if err else (unit, "", "")
    else:  # dispatch
        # Executor contract (opencode-explicit-executor-routing): an
        # explicit action.executor decides the route BEFORE any lane
        # classification, and never silently re-routes to a different
        # executor.
        ex = str(a.get("executor") or "").strip()
        if ex == "claude" and executor_auto(a) \
                and not claude_auto_served(a):
            # Classifier-routed claude this host can't serve — fall back
            # to devin when no lane_envelope is staged so it never hits
            # the unstaged-opencode hold (the card never declared claude,
            # so no contract breaks).
            fallback = ("devin" if not isinstance(a.get("lane_envelope"), dict)
                        else "")
            api("/comment", {"id": cid, "from": "chaba",
                             "text": f"claude auto-route not servable "
                                     f"on this host — falling back to "
                                     f"{fallback or 'next lane'}"})
            ex = fallback
        if ex == "kk_mac_local":
            # Try-first contract (kk-mac-jev-adapter-integration): the
            # bounded lane gets one shot; every decline falls back to
            # the normal lane cascade under THIS claim — the card never
            # starves and never silently skips the contract.
            if not a.get("kk_mac_tried") and kk_mac_servable():
                kunit, ktid, kerr = start_kk_mac_lane(card, unit)
                if kunit != KK_MAC_FALLBACK:
                    return kunit, ktid, kerr
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": f"kk_mac_local declined "
                                         f"({kerr or 'ineligible'}) — "
                                         "running the next lane"})
            elif not a.get("kk_mac_tried"):
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": "kk_mac_local not servable on "
                                         "this host — running the next "
                                         "lane"})
            a["kk_mac_tried"] = True   # consumed for this claim (local
            ex = ""                    # copy — the board keeps the
        if ex == "opencode":
            try:
                # an explicit action.lane maps through LANE_PROFILES
                # (executor=opencode + lane=free_lane -> ops-readonly);
                # the error below promised this route but the lane was
                # blinded here (OPS-1021 first claim, 2026-10-30)
                return start_opencode_lane(card, str(a.get("lane") or ""), unit)
            except Exception as e:
                # contract failures fail the task — never a devin fallback
                return "", "", f"opencode executor: {e}"
        if ex == "nlm_batch" or (not ex and
                                 str(a.get("lane") or "") == "nlm_batch"):
            try:
                return start_nlm_lane(card, unit)
            except Exception as e:
                return "", "", f"nlm_batch executor: {e}"
        if ex == "hermes" or (not ex and
                              str(a.get("lane") or "") == "hermes"):
            try:
                return start_hermes_lane(card, unit)
            except Exception as e:
                return "", "", f"hermes executor: {e}"
        if ex == "manual" or (ex and ex not in EXECUTORS):
            return "", "", (f"action.executor={ex or '?'!r} cannot be "
                            "auto-claimed — fail closed")
        if ex == "script":
            # claimable() routes dispatch-typed executor=script cards to
            # typ=script; reaching the dispatch branch means the card is
            # inconsistent — fail closed rather than improvise a route.
            return "", "", ("executor=script on a dispatch card needs "
                            "action.script — fail closed")
        if ex == "devin":
            # pinned to the devin path — lane classification stays out;
            # action.model (a native devin id) maps via DISPATCH_MODEL
            lane = ""
        else:
            # Claim-time lane routing (jev-pilot Phase 2): classify when the
            # card has no lane yet, persist it, map to the cheapest model.
            # `lane` must be bound even when the card already carries
            # action.lane (explicit lane or the JEV_LANE claim-classify that
            # persisted it) — reading it unbound crashed every such claim
            # with UnboundLocalError (OPS-0846 review 2026-10-25).
            lane = str(a.get("lane") or "")
            if not lane:
                lane = classify_lane(card)
                if lane and lane != "manual":
                    a["lane"] = lane
            # lane->model is NOT persisted here: the pick is
            # executor-aware and resolves in the env block below via
            # lane_model() — a litellm alias must never land on a
            # devin-bound claim (devin-executor-model-routing).
        if lane == "manual":
            return "", "", "manual lane — not dispatched (Tony's hands)"
        if not ex and lane in LANE_MODELS and OPENCODE_LANES and \
                (card_profile(card) or LANE_PROFILES.get(lane)):
            # executor-unset cards only — a declared/auto claude pin
            # must never be hijacked onto the opencode lane (the
            # lane classify above is model context, not a route)
            return start_opencode_lane(card, lane, unit)
        # no resolvable task profile -> generic build agent stays out
        # of unattended routing; the card takes the devin path.
        # Task text is shared with kanban-dispatch (dispatch_task.py —
        # runner-agent-primer-coverage): spec + TASK_RAILS +
        # KNOWN_PITFALLS/KNOWN_GOOD primer + RETRY_RAILS + REPORT_RAILS.
        # The module ships with the repo, not this single-file agent —
        # when no checkout resolves it the prompt falls back to plain
        # spec + RAILS (primer is advisory, never a claim blocker).
        # Deliberately devin-path only: opencode/kk_mac lanes keep
        # their bounded profile contracts — no extra prompt blocks.
        dt = dt_module()
        if dt:
            try:
                task, primer, good = dt.build_task_text(card, HOST, API)
                LAST_PRIMER_LINES.extend(primer)
                LAST_GOOD_LINES.extend(good)
            except Exception as e:
                print(f"warn: dispatch_task build failed: {e}",
                      file=sys.stderr)
                dt = None
        if not dt:
            spec = (card.get("spec") or "").strip() or \
                f"{card.get('title', '')}\n\n{card.get('note', '')}"
            task = spec + "\n\n" + RAILS.format(id=cid, host=HOST,
                                                api=API)
        task = _maybe_apply_nestcode_pc(card, task)
        if task_runtime() != "systemd":
            # claimable() already declines; double-guard so a forced
            # claim can never invoke the systemd-run-based launcher.
            return "", "", ("devin executor unavailable — "
                            "devin-dispatch drives systemd-run "
                            "internally; this launchd runner serves "
                            "opencode/script/container lanes only")
        # executor=claude routes to the claude-dispatch sibling — same
        # start contract, same devin-task-<id> unit/taskdir naming so
        # finish_pass + merge-sweep work unchanged. action.model passes
        # through DISPATCH_MODEL; claude-dispatch validates it against
        # claude ids (sonnet|opus|haiku|claude-*) and falls back to its
        # own default — litellm/lane ids never reach --model.
        if ex == "antigravity":
            dispatch_bin = AGY_DISPATCH
        elif ex == "claude":
            dispatch_bin = CLAUDE_DISPATCH
        else:
            dispatch_bin = DISPATCH
        argv = [dispatch_bin, "start", a.get("repo", "chaba"), task]
    env = dict(os.environ)
    # Executor-aware model resolution
    # (devin-executor-model-routing, DEV-0958): action.model is the
    # card's DECLARED pin; a lane pick resolves through lane_model()
    # for the executor this claim actually runs — litellm/* aliases
    # only reach the opencode/proxy executor, devin gets
    # DEVIN_LANE_MODELS (free_lane only; paid_frontier stays gated on
    # explicit budget approval -> executor default). Captured before
    # lane classification so the drop-guard below can tell a declared
    # pin from a routine lane pick.
    declared_model = str(a.get("model") or "")
    model = declared_model
    if typ == "dispatch":
        # executor contract context — devin-dispatch._meta_write stamps
        # it into meta.json + usage.json so the close-out can prove who
        # ran the work.
        env["DISPATCH_CARD"] = cid
        env["DISPATCH_EXECUTOR"] = ex or "devin"
        if card_profile(card):
            env["DISPATCH_PROFILE"] = card_profile(card)
        if a.get("target_host"):
            env["DISPATCH_TARGET_HOST"] = str(a["target_host"])
        dr = dr_module()
        lane_model_fn = getattr(dr, "lane_model", None) if dr \
            else lane_model
        valid_fn = getattr(dr, "model_valid_for_executor", None) if dr \
            else model_valid_for_executor
        if not model:
            # lane -> executor-aware model (jev-pilot Phase 2). Parity
            # with kanban-dispatch start_pending — whichever claimer
            # wins applies the same routing: an explicit action.lane
            # always maps through the lane tables. `lane` was bound
            # above for every dispatch path — "" for executor=devin
            # pins (lane classification stays out), the resolved lane
            # otherwise. jev-model-chain-probe found this missing
            # here: runner claims silently launched on the devin
            # default model.
            if lane == "manual":
                return "", "", ("manual lane — not dispatched "
                                "(Tony's hands)")
            # executor=devin pins lane="" above so the opencode route
            # stays closed — but a persisted action.lane still picks
            # the devin-native model, matching kanban-dispatch's
            # resolution for the same card.
            mlane = lane or (str(a.get("lane") or "")
                             if (ex or "devin") == "devin" else "")
            model = lane_model_fn(mlane, ex or "devin")
        if model and not valid_fn(model, ex or "devin"):
            # Provider/executor namespaces must match
            # (dispatch-model-pick-executor-mismatch + this card): the
            # devin CLI only accepts its own ids — a litellm/* lane pick
            # or stale pin on a devin-bound claim drops to the executor
            # default instead of launching into a guaranteed
            # 'Unknown model' exit. A card-declared pin earns a comms
            # note (the bad pin stays visible); a routine lane-table
            # pick stays quiet.
            if declared_model and model == declared_model:
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": f"model {model} dropped — "
                                         "provider namespace doesn't "
                                         f"match executor={ex or 'devin'}"
                                         "; running the executor "
                                         "default"})
            model = ""
    if model:
        env["DISPATCH_MODEL"] = model
    if typ == "dispatch":
        # provider follows the RESOLVED model (declared pin or the
        # executor-aware lane pick) — computed after the guard so a
        # dropped id never misreports.
        if (env.get("DISPATCH_EXECUTOR") or "") == "claude":
            env["DISPATCH_PROVIDER"] = "claude"
            # claude-dispatch accepts --effort; action.effort is the
            # card-level knob (eval-tuned: low skipped tests on a code
            # card, so default stays unset = claude's own default).
            if a.get("effort"):
                env["DISPATCH_EFFORT"] = str(a["effort"])
        elif (env.get("DISPATCH_EXECUTOR") or "") == "antigravity":
            env["DISPATCH_PROVIDER"] = "antigravity"
            if a.get("effort"):
                env["DISPATCH_EFFORT"] = str(a["effort"])
        else:
            env["DISPATCH_PROVIDER"] = model_provider(model) or "devin"
    if typ == "dispatch":
        # devin-dispatch splices this into its systemd-run call;
        # enforce_task_limits below re-applies the cgroup props on the
        # live unit for hosts with a stale devin-dispatch.
        # OPS-0999: a card-declared action.timeout_s also arms
        # RuntimeMaxSec — opt-in only, devin sessions legitimately
        # run long so there is no default bound on this path.
        props = list(task_run_props()) if LIMITS_ON else []
        try:
            dmax = int(a.get("timeout_s") or 0)
        except (TypeError, ValueError):
            dmax = 0
        if dmax > 0:
            props.append(f"--property=RuntimeMaxSec={dmax}")
        if props:
            env["DISPATCH_UNIT_PROPS"] = " ".join(props)
    if typ == "dispatch" and dispatch_bin == DISPATCH:
        # OPS-2527 fleet semaphore, second gate: claims that reach the
        # devin-dispatch launch WITHOUT a pre-acquired lease — kk_mac/
        # claude try-first fallbacks, awaiting-input resumes, zombie
        # restarts — still pass here. The common path pre-acquired in
        # claim_pass and this call is an idempotent refresh on the same
        # (host, owner, cid) lease; a deny fails the start and the
        # caller's finish path reports it like any start failure.
        # claude-dispatch (dispatch_bin == CLAUDE_DISPATCH) is a
        # different provider pool and never calls the door.
        granted, why = devin_lane_acquire(cid)
        if not granted:
            return "", "", f"devin-lane gate: {why}"
    r = sh(argv, timeout=180, env=env)
    if r.returncode != 0:
        return "", "", (r.stderr or r.stdout).strip()[:240]
    tid = ""
    if typ == "dispatch":
        # devin-dispatch prints the task id (unit is devin-task-<id>)
        tid = r.stdout.strip().splitlines()[-1].strip()
        unit = f"devin-task-{tid}"
        enforce_task_limits(unit)
        if LAST_PC_RESULT and tid:
            try:
                td = Path.home() / ".local/share/devin-dispatch/tasks" / tid
                if td.is_dir():
                    (td / "stage1-pc.json").write_text(
                        json.dumps(LAST_PC_RESULT, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
            except Exception as e:
                print(f"warn: could not persist stage1-pc.json: {e}", file=sys.stderr)
    return unit, tid, ""


def reverify_pass(st: dict) -> bool:
    """Re-run held opencode:profile-run closeouts (KNB-3558).

    finish_profile_dispatch only fires inside the claim/finish path —
    a closeout held on a verify ValueError leaves profile-verified.json
    unwritten and merge-sweep holds 'pending' forever (the 2026-12-28
    OPS-3553 card sat ~35min until re-invoked by hand). Scan local
    taskdirs for profile-run metas lacking the receipt and re-run the
    closeout; merge-sweep stamps verified off the evidence written.

    Bounded: skips tasks still running (no profile-result.json), cards
    already verified/done, and cids still claimed in state. At most
    REVERIFY_MAX attempts per taskdir (counter file), then one comm
    and silence — persistent holds are OPS-3551 circuit-breaker
    territory, not a hot loop."""
    troot = Path.home() / ".local/share/devin-dispatch/tasks"
    if not troot.is_dir():
        return False
    ocp = oc_profiles_module()
    if ocp is None:
        return False
    cards = None
    for tdir in sorted(troot.iterdir()):
        if not tdir.is_dir() or (tdir / "profile-verified.json").exists() \
                or (tdir / "profile-independent-review.json").exists() \
                or not (tdir / "profile-result.json").is_file():
            continue
        try:
            meta = json.loads((tdir / "meta.json").read_text())
        except Exception:
            continue
        if meta.get("executor") != "opencode:profile-run":
            continue
        cid = str(meta.get("card") or "").strip()
        if not cid or cid in st:
            continue
        if cards is None:
            cards = {c.get("id"): c for c in
                     (api("/cards") or {}).get("cards") or []}
        card = cards.get(cid)
        if not card:
            continue
        if _act(card).get("verified") is True \
                or str(card.get("column") or "") in ("done", "archive"):
            continue
        att_p = tdir / "reverify-attempts"
        try:
            attempts = int(att_p.read_text().strip() or "0")
        except Exception:
            attempts = 0
        if attempts >= 3:
            continue
        att_p.write_text(str(attempts + 1))
        if _profile_admit_reject(tdir.name):
            # lane_gate.admit() refused this run — it never started, so
            # no closeout can ever pass (KNB: runtime-admission refusals
            # looped the reverify 3x on exit-code alone 2026-12-31).
            # The finish path now reports these deferred; a taskdir
            # that still reaches here belongs to a pre-fix failure and
            # is left for the card's manual retry, not the hot loop.
            continue
        try:
            v, notes = finish_profile_dispatch(cid, tdir, meta, card, ocp)
        except Exception as e:
            v, notes = False, [f"reverify error: {e}"]
        if v or attempts + 1 >= 3:
            api("/comment", {"id": cid, "from": "chaba",
                             "text": ("closeout reverify passed: "
                                      if v else
                                      f"closeout reverify failed "
                                      f"{attempts + 1}x, holding: ")
                             + "; ".join(notes)[:300]})
    return False


def finish_pass(st: dict) -> bool:
    """Report claimed tasks whose units exited. Returns state changed."""
    changed = False
    cards = None  # lazy /cards fetch — only the close-out needs it

    def _cards_map():
        nonlocal cards
        if cards is None:
            cards = {c.get("id"): c for c in
                     (api("/cards") or {}).get("cards") or []}
        return cards

    for cid, ent in list(st.items()):
        # ADA-0024: a job parked on Tony stays claimed but is NEVER
        # finished — do_finish(ok=False) burns retries and auto-requeues.
        if ent.get("job_awaiting"):
            card_now = _cards_map().get(cid) or {}
            if card_now and _act(card_now).get("status") != "running":
                # A human moved the card on (hold/retry/close) — release
                # the local claim instead of polling a stale answer.
                ent.pop("job_awaiting", None)
                if _st_uses_devin(ent):
                    devin_lane_release(cid)
                del st[cid]
                changed = True
                continue
            if _job_answer_tick(cid, ent, _cards_map):
                changed = True
            continue
        unit = ent.get("unit") or ""
        if not unit or unit_active(unit):
            # Emit the running ledger doc once, on first observation.
            if (JOB_LIFECYCLE_ON and unit and ent.get("type") == "dispatch"
                    and not ent.get("job_started_emitted")):
                ent["job_started_emitted"] = True
                job_ledger_write(cid, "running",
                                 detail=f"claimed on {HOST} as {unit}")
                changed = True
            continue
        ok, result = collect(unit)
        # Stagnation-gate halt (gate_pass SIGTERMed the unit): name the
        # gate in the finish result so the board/retry ledger sees WHY
        # it died — prepended so it survives result truncation.
        gh = ent.pop("gate_halt", None)
        if gh and not ok:
            result = ("stagnation-gate HALT "
                      f"(noul p={(gh.get('noul') or {}).get('p')}, "
                      f"choice={(gh.get('choice') or {}).get('action')}, "
                      f"streak={gh.get('streak')}): " + result)[:2000]
        # ADA-0024: needs-input is a blocked state, not a failure. This
        # runs before the rate-limit scan and the executor merge gates so
        # "stopped to ask" never turns into a crash/retry or a bogus merge.
        if JOB_LIFECYCLE_ON and ent.get("type") == "dispatch":
            question = needs_input_question(ent, unit)
            if question:
                _enter_awaiting(cid, ent, question, result[:400])
                changed = True
                continue
        # `systemd-run --collect` can remove the transient unit before the
        # next runner pass observes it. The kk_mac executor persists its
        # exit code and verifier evidence in the task directory, so use that
        # durable evidence instead of treating a missing collected unit as
        # an execution failure.
        if not ok and ent.get("type") == "dispatch":
            tid = ent.get("tid") or ""
            taskdir = (Path.home() / ".local/share/devin-dispatch/tasks"
                       / tid)
            # A legacy runner state can lose tid while the executor's
            # durable task directory remains. Recover by card id before
            # treating a reaped unit as an execution failure.
            if not taskdir.is_dir():
                tasks_root = Path.home() / ".local/share/devin-dispatch/tasks"
                for candidate in tasks_root.glob("*/meta.json"):
                    try:
                        meta_probe = json.loads(candidate.read_text())
                    except (OSError, json.JSONDecodeError):
                        continue
                    if (meta_probe.get("card") == cid and
                            meta_probe.get("executor") == "kk_mac_local"):
                        taskdir = candidate.parent
                        break
            try:
                meta = json.loads((taskdir / "meta.json").read_text())
                exit_code = int((taskdir / "exit_code").read_text().strip())
            except (OSError, ValueError, json.JSONDecodeError):
                meta, exit_code = {}, None
            if meta.get("executor") == "kk_mac_local" and exit_code == 0:
                ok = True
                result = ("kk_mac executor exited 0; collected unit was "
                          "already reaped; using durable verdict evidence")
        verified, notes, merge_pending = None, [], False
        independent_pending = False
        if not ok and ent.get("type") == "dispatch":
            # OPS-2200: a staged-profile unit refused by lane_gate.admit()
            # exits 2 and collect() can only see systemd's
            # 'status=2/INVALIDARGUMENT' — the durable
            # profile-result.json reasons are the real verdict. Lead
            # with them so they survive board-api's result cap, and
            # post them as a comm so the card shows why it bounced.
            rej_tid = ent.get("tid") or ""
            if not rej_tid and unit.startswith("devin-task-"):
                rej_tid = re.sub(r"-fu\d+$", "",
                                 unit.removeprefix("devin-task-")
                                 .removesuffix(".service"))
            rej = _profile_admit_reject(rej_tid)
            if rej:
                result = (rej + " | " + result)[:2000]
                notes.append(rej)
        if not ok:
            # Provider throttle gate (dispatch-runner-resilience): a
            # unit that died on a lane-model 429 arms the host claim
            # cooldown BEFORE the claim pass below can burn the next
            # card's attempts into the same wall. The comms line rides
            # the finish notes so the board sees why claims paused.
            sig = rate_limit_scan(unit, result)
            if sig:
                fam = _rl_family(str(ent.get("ex") or ""))
                # Quota-exhaustion (daily budget spent) holds until the
                # provider's reset window — a 30min cooldown just
                # re-trips the wall. Scoped to families that share one
                # provider budget (agy = one GEMINI_API_KEY fleet-wide).
                qsig = quota_scan(unit, result) \
                    if fam in QUOTA_HOLD_FAMILIES else ""
                hold_s = _quota_hold_ttl_s() if qsig else None
                ratelimit_record(unit, sig, fam, ttl_s=hold_s,
                                 source="quota" if qsig else "ratelimit")
                if qsig:
                    notes.append(
                        f"provider quota exhausted on {unit} "
                        f"({qsig}) — {fam} lane held until the daily "
                        "quota reset; other lanes keep flowing")
                    print(f"{cid}: quota signature ({qsig}) — "
                          f"{fam} lane held ~{hold_s // 3600}h")
                else:
                    notes.append(
                        f"provider rate-limit signature on {unit} "
                        f"({sig}) — {HOST} holds {fam}-lane claims "
                        f"~{max(1, RATELIMIT_COOLDOWN_S // 60)}m; "
                        "other lanes keep flowing")
                    print(f"{cid}: rate-limit signature ({sig}) — "
                          f"claim cooldown armed for {fam} lane")
        if ok and ent.get("type") == "dispatch":
            if cards is None:
                cards = {c.get("id"): c for c in
                         (api("/cards") or {}).get("cards") or []}
            card = cards.get(cid) or {}
            # Executor contract: the OpenCode closeout lands the declared
            # artifact + runs the verifier BEFORE the merge gate; a
            # contract failure holds the merge (verified=False) with the
            # evidence in comms — never merges on exit code alone.
            may_merge, oc_notes = finish_opencode_lane(cid, ent, card)
            notes = oc_notes
            kk_fb = ""
            if may_merge is None:
                # OPS-3855 tri-state: the opencode profile closeout
                # verified admission+safety but the verifier is
                # independent_devin — the run awaits an out-of-band
                # independent attestation. Hold the merge WITHOUT a
                # failure verdict and without a verified stamp; the
                # finish body carries the explicit pending marker.
                independent_pending = True
            elif may_merge:
                # kk_mac_local closeout: verdict pass + landed artifact
                # or the merge is held; a fallback verdict hands the
                # card to the next lane under the same claim.
                may_merge, kk_notes, kk_fb = \
                    finish_kk_mac_lane(cid, ent, card)
                notes += kk_notes
            if kk_fb:
                # In-claim fallback (kk-mac-jev-adapter-integration):
                # the bounded lane declined after starting — mark the
                # executor consumed on the local copy and run the next
                # lane now; the card never requeues for it. Drop the
                # kk_mac token fragment so the next lane's own finish
                # result doesn't carry a stale usage claim.
                (_ensure_act(card))["kk_mac_tried"] = True
                ent.pop("result_extra", None)
                u2, t2, e2 = start_task(card, "dispatch")
                if e2 or not u2:
                    notes.append(f"kk_mac_local fell back ({kk_fb}) but "
                                 f"the next lane failed to start: "
                                 f"{e2 or 'no unit'}")
                    verified = False
                else:
                    # the claim continues on a LOCAL lane — flip the
                    # recorded executor so _cap_counts stops drawing
                    # this claim from the remote class (OPS-1284)
                    st[cid].update({"unit": u2, "tid": t2,
                                    "ex": claim_executor(card)})
                    notes.append(f"kk_mac_local fell back ({kk_fb}) — "
                                 f"next lane running as {u2}")
                    for n in notes:
                        api("/comment", {"id": cid, "from": "chaba",
                                         "text": n})
                    changed = True
                    continue  # still claimed — no finish post yet
            elif may_merge:
                if may_merge:
                    may_merge, hermes_notes = finish_hermes_lane(cid, ent, card)
                    notes += hermes_notes
                if may_merge:
                    may_merge, nlm_notes = finish_nlm_lane(cid, ent, card)
                    notes += nlm_notes
                if may_merge:
                    may_merge, nlm_notes = finish_nlm_lane(cid, ent, card)
                    notes += nlm_notes
                if may_merge:
                    verified, merge_notes, merge_pending = \
                        close_out_merge(cid, ent, card)
                    notes += merge_notes
                else:
                    verified = False
            else:
                verified = False
        # agy-quota-meter: fold this run's token usage into the fleet
        # daily meter so the lane gate can enforce a consumption budget
        # (best-effort — runs for ok and failed finishes alike).
        if ent.get("ex") == "antigravity" and ent.get("tid"):
            agy_meter_post(_agy_usage_tokens(str(ent["tid"])))
        # Lane-usage evidence (kk-mac-usage-to-lane-savings): a lane
        # closeout may stash a compact token fragment on the state entry
        # (ent["result_extra"]). Prepend so it survives board-api's
        # result[:300] -> action.result cap where lane-savings reads it.
        extra = str(ent.pop("result_extra", "") or "")
        # Transient runtime lane-admission refusal (KNB-3781 follow-up —
        # opencode-lane-runtime-admission-refusal-burns-attempts): a
        # staged-profile unit refused by lane_gate.admit() at RUNTIME
        # for time/state-dependent causes only (concurrency_cap,
        # stale_heartbeat, failed_provider) never started — the refusal
        # is the lane's transient state, not the card's fault. Report
        # deferred instead of failed: board-api refunds the claim
        # attempt and requeues; deterministic refusals keep burning
        # attempts as the correct throttle. Observed 2026-12-31:
        # concurrency_cap:2>=2 burned a claim AND looped the closeout
        # reverify 3x (exit!=0 can never pass closeout — circular).
        lane_defer = ""
        if not ok:
            lane_defer = _profile_admit_transient(str(ent.get("tid") or ""))
        body = {"id": cid, "do": "finish", "host": HOST,
                "ok": ok, "result": extra + result}
        if lane_defer:
            body["deferred"] = True
            body["result"] = lane_defer[:280]
            notes = notes + [lane_defer + " — claim refunded, card "
                             "requeued without a failure record"]
        if verified is not None:
            body["verified"] = verified
        if merge_pending:
            body["merge_pending"] = True
        if independent_pending:
            body["independent_review_pending"] = True
        if JOB_LIFECYCLE_ON and ent.get("type") == "dispatch" \
                and not lane_defer:
            # Close the ledger too — otherwise the Report Dispatch layer
            # and Ada's devin_jobs show a stale 'running' doc forever.
            # verified=False (held merge) is a checked-and-failed job,
            # never a 'done'. A deferred claim never ran — no ledger
            # verdict exists for it.
            job_ledger_write(cid,
                             "done" if (ok and verified is not False)
                             else "failed", detail=result[:400])
        resp = api("/action", body)
        for n in notes:
            api("/comment", {"id": cid, "from": "chaba", "text": n})
        err = resp.get("error") or ""
        if not err or "not running" in err or "claimed by" in err \
                or "no card" in err:
            if _st_uses_devin(ent):
                devin_lane_release(cid, ok=bool(ok))
            del st[cid]  # reported, or card moved on — stop tracking
            changed = True
            if ok:
                retry_record_success(cid)
            elif not lane_defer:
                # fetch the card once for the re-arm baseline — the
                # ledger records the comms marker count so a later
                # manual retry is distinguishable from a re-spawn. A
                # deferred claim is not a failure: no backoff, no
                # failure baseline, no fail-notification.
                if cards is None:
                    cards = {c.get("id"): c for c in
                             (api("/cards") or {}).get("cards") or []}
                retry_record_failure(cid, cards.get(cid))
            if not lane_defer:
                _notify(cid, "finish" if ok else "fail",
                        result[:160] if not ok else "")
            print(f"{cid}: finish {'ok' if ok else 'failed'} — {err or 'reported'}")
    return changed


# cards.json renders lag the YAML writes by tens of seconds: a card
# mutated inside that window can still read 'running' after its finish
# already committed — restarting it as a 'zombie' ran the whole task a
# second time (OPS-1114, 2026-11-07). A claim older than the settle
# window is a real zombie; a fresh `updated` just means the render
# hasn't caught up, so leave it for the next pass.
RENDER_SETTLE_S = int(os.environ.get("RUNNER_RENDER_SETTLE_S", "150"))


def _card_age_s(card: dict) -> float:
    """Seconds since the card's last board mutation (minute-resolution
    `updated` stamp, server-local time). +inf when unparseable — a card
    we can't date is treated as settled rather than never healed."""
    u = str(card.get("updated") or "").strip()
    try:
        return max(0.0, time.time() -
                   datetime.strptime(u, "%Y-%m-%d %H:%M").timestamp())
    except (ValueError, TypeError):
        return float("inf")


def units_for_card(cid: str) -> list:
    """devin-task-* units whose tid starts with this card id — the unit
    name embeds the tid (<cid>-<epoch>[-fuN]), so the prefix match is
    exact. Returns unit names without the .service suffix, newest
    first isn't guaranteed — callers take [0]."""
    if task_runtime() == "launchd":
        return _launchd_units_for_card(cid)
    r = sh(["systemctl", "--user", "list-units", "--all", "--no-legend",
            "--plain", "devin-task-*"], timeout=15)
    out = []
    for line in (r.stdout or "").splitlines():
        parts = line.split()
        if not parts:
            continue
        unit = parts[0].removesuffix(".service")
        if unit.startswith(f"devin-task-{cid}-"):
            out.append(unit)
    return out


def reconcile_pass(st: dict) -> bool:
    """Adopt or restart 'running' claims this host owns but doesn't track.

    Zombie claims (OPS-1071): the claim POST commits server-side
    (status=running, runner=HOST, comms 'claimed') but the response is
    lost to a timeout — api() returns {'error': ...}, claim_pass moves
    on, no unit is ever started, and nothing tracks the card. It sits
    'running' forever because claimable() only looks at queued cards
    and the dead-runner sweep only fires for unreachable hosts.

    Each pass, any card with action.status=running AND
    action.runner=HOST that is absent from state is reconciled:

      - a devin-task-<cid>-* unit exists (active or just exited) ->
        adopt it into state; finish_pass closes it out normally, which
        also covers runner restarts that lost state.json.
      - no unit exists -> the task never started; start_task now under
        the same claim (CAP permitting) and track it. If the restart
        itself fails the claim is finished ok:false so the card
        doesn't zombie a second time.

    Runs regardless of CAP/overload for ADOPTION (free — the unit is
    already running); restarts respect CAP. Other hosts' claims,
    kanban-dispatch claims (action.task_id / claim.session — tracked
    by that process), and cards already in state are untouched."""
    changed = False
    cards = (api("/cards") or {}).get("cards") or []
    for c in cards:
        cid = c.get("id") or ""
        a = _act(c)
        if not cid or cid in st:
            continue
        if a.get("status") != "running" or a.get("runner") != HOST:
            continue
        # kanban-dispatch claims carry action.task_id + claim.session
        # and are tracked by that process, not this one — adopting them
        # would double-report finishes on hosts running both.
        if a.get("task_id") or (c.get("claim") or {}).get("session"):
            continue
        if _card_age_s(c) < RENDER_SETTLE_S:
            continue  # render may lag a just-committed finish/move —
                      # re-check next pass rather than rerun the task
        units = units_for_card(cid)
        if units:
            unit = units[0]
            # base tid — followup units (-fuN) share the base task dir
            tid = re.sub(r"-fu\d+$", "",
                         unit.removeprefix("devin-task-")
                         .removesuffix(".service"))
            st[cid] = {"unit": unit,
                       "type": a.get("type") or "dispatch",
                       "tid": tid, "at": int(time.time()),
                       "ex": claim_executor(c),
                       "adopted": True}
            api("/comment", {"id": cid, "from": "chaba",
                             "text": f"adopted running claim {unit} on "
                                     f"{HOST} — runner state was lost "
                                     "(OPS-1071 reconcile)"})
            changed = True
            print(f"{cid}: adopted {unit}")
            continue
        # per-class slot check (OPS-1284) — a zombie remote claim
        # draws REMOTE_CAP, everything else RUNNER_CAP
        local_n, remote_n = _cap_counts(st)
        ex = claim_executor(c)
        if (ex in REMOTE_EXECUTORS and remote_n >= REMOTE_CAP) or \
                (ex not in REMOTE_EXECUTORS and local_n >= CAP):
            continue  # no free slot in this class — next pass retries
        typ = a.get("type") or "dispatch"
        unit, tid, err = start_task(c, typ)
        if err or not unit:
            api("/action", {"id": cid, "do": "finish", "host": HOST,
                            "ok": False,
                            "result": "zombie claim: restart failed: "
                                      f"{err or 'no unit'}"})
            retry_record_failure(cid, c)
            api("/comment", {"id": cid, "from": "chaba",
                             "text": "zombie claim released — task "
                                     "restart failed"})
            changed = True
            print(f"{cid}: zombie claim released ({err or 'no unit'})")
            continue
        st[cid] = {"unit": unit, "type": typ, "tid": tid,
                   "at": int(time.time()), "restarted": True,
                   "ex": claim_executor(c)}
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"restarted zombie claim as {unit} on "
                                 f"{HOST} — claim committed but the "
                                 "response was lost (OPS-1071)"})
        changed = True
        print(f"{cid}: restarted zombie claim as {unit}")
    return changed


def rate_limit_hit(text: str, pat: "re.Pattern" = RATE_LIMIT_PAT) -> str:
    """Provider throttle signature found in `text`, else ''."""
    if not text:
        return ""
    m = pat.search(text)
    return (m.group(0)[:80] if m else "")


def _rl_scan(unit: str, result: str, pat: "re.Pattern") -> str:
    """Signature from a finished unit's output — the collect() result
    tail first, then the dispatch taskdir's lane logs (opencode/profile
    runs redirect provider errors to stderr.log/events.jsonl, not the
    unit journal), then a wider journal/log read (the 240-char result
    tail can truncate the throttle line out of view)."""
    sig = rate_limit_hit(result, pat)
    if sig:
        return sig
    tid = unit[len("devin-task-"):] \
        if unit.startswith("devin-task-") else ""
    if tid:
        tdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
        for name in ("stderr.log", "events.jsonl", "run.json",
                     "usage.json", "verdict.json", "transcript.jsonl"):
            try:
                tail = (tdir / name).read_text(
                    errors="replace")[-8000:]
            except OSError:
                continue
            sig = rate_limit_hit(tail, pat)
            if sig:
                return sig
    if task_runtime() == "launchd":
        try:
            tail = _launchd_log(unit).read_text()[-8000:]
        except OSError:
            tail = ""
    else:
        tail = (sh(["journalctl", "--user", "-u", unit, "-n", "80",
                    "--no-pager", "-o", "cat"], timeout=15).stdout
                or "")[-8000:]
    return rate_limit_hit(tail, pat)


def rate_limit_scan(unit: str, result: str) -> str:
    return _rl_scan(unit, result, RATE_LIMIT_PAT)


def quota_scan(unit: str, result: str) -> str:
    """Quota-exhaustion signature (subset of the throttle patterns) —
    distinguishes 'budget spent, hold until reset' from a transient
    429 that clears in minutes."""
    return _rl_scan(unit, result, QUOTA_PAT)


def _quota_hold_ttl_s() -> int:
    """Seconds until the next provider daily-quota reset. Gemini API
    keys reset at midnight Pacific — approximated as the next 08:00 UTC
    boundary (PST wall clock; during PDT the real reset is an hour
    earlier, so this errs on holding longer, never shorter)."""
    now = time.time()
    day = 86400
    base = int(now) // day * day
    for cand in (base + 8 * 3600, base + day + 8 * 3600):
        if cand > now:
            return max(300, cand - int(now))
    return day


def _agy_usage_tokens(tid: str) -> int:
    """Sum stream-json usage.total_tokens across an agy taskdir's
    transcript.jsonl step events. 0 when absent/unparseable — the
    meter is best-effort evidence, never a gate on the finish path."""
    tdir = Path.home() / ".local/share/devin-dispatch/tasks" / tid
    total = 0
    try:
        fh = (tdir / "transcript.jsonl").open(errors="replace")
    except OSError:
        return 0
    with fh:
        for line in fh:
            if '"usage"' not in line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            su = ((ev.get("step_update") or {}).get("usage") or {})
            try:
                total += int(su.get("total_tokens") or 0)
            except (TypeError, ValueError):
                continue
    return total


def agy_meter_post(tokens: int) -> None:
    """Report an agy run's token usage to board-api's daily meter.
    Best-effort — a dead door must never break the finish path."""
    if tokens <= 0:
        return
    try:
        api("/agy-usage", {"tokens": int(tokens)})
    except Exception:
        pass


def _rl_family(ex: str) -> str:
    """Cooldown family for a resolved executor — the devin cloud API is
    one shared pool: '' (executor-unset, resolves to the devin path)
    and explicit devin are the same family. Lane executors key by
    their own name so a lane-model 429 freezes only the provider pool
    that actually throttled (devin-lane-rate-limit-governance)."""
    return str(ex or "").strip() or "devin"


def ratelimit_record(unit: str, sig: str, family: str = "devin",
                     ttl_s: int | None = None,
                     source: str = "ratelimit") -> None:
    """Arm/extend the claim cooldown — best-effort, a state-dir write
    failure must never break the finish path. Family-attributed: the
    per-family windows let the brake hold only the throttled provider's
    lane while opencode/claude/script keep flowing. ttl_s overrides the
    standard cooldown (quota-exhaustion holds run to provider reset)."""
    try:
        log = json.loads(RATELIMIT_FILE.read_text())
    except Exception:
        log = {}
    hold = int(ttl_s) if ttl_s else RATELIMIT_COOLDOWN_S
    until = time.time() + hold
    log.update(until=until,
               hits=int(log.get("hits") or 0) + 1, last=unit, sig=sig,
               at=int(time.time()))
    fams = log.get("families")
    if not isinstance(fams, dict):
        fams = {}
    fams[family] = {"until": until, "sig": sig, "last": unit}
    log["families"] = fams
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        RATELIMIT_FILE.write_text(json.dumps(log))
    except OSError:
        pass
    # Fleet-shared signal (KNB-2301, advisory): best-effort POST so other
    # runners slow this family without probing the wall. Failure degrades
    # to local-only (today's behavior) — never blocks the finish path.
    fleet_brake_post(family, sig, unit, source=source, ttl_s=hold)


def ratelimit_blocked() -> set:
    """Executor families with an active cooldown. {'*'} = everything —
    the legacy pre-attribution window behaviour, kept for cooldown
    files written before family attribution so a deployed-old-runner's
    record stays conservative. Family-attributed logs scope the brake
    to the provider pool that throttled."""
    try:
        log = json.loads(RATELIMIT_FILE.read_text())
    except Exception:
        return set()
    now = time.time()
    fams = log.get("families")
    if isinstance(fams, dict) and fams:
        out = set()
        for f, e in fams.items():
            try:
                if now < float((e or {}).get("until") or 0):
                    out.add(f)
            except (TypeError, ValueError):
                continue
        return out
    try:
        if now < float(log.get("until") or 0):
            return {"*"}
    except (TypeError, ValueError):
        pass
    return set()


def ratelimit_reason() -> str:
    """'' when claims may proceed, else the cooldown reason for
    _capacity_reason / /ready verdicts."""
    try:
        log = json.loads(RATELIMIT_FILE.read_text())
    except Exception:
        return ""
    until = float(log.get("until") or 0)
    if time.time() >= until:
        return ""
    mins = max(1, int((until - time.time()) / 60))
    return (f"provider rate-limited ({log.get('sig') or '?'} on "
            f"{log.get('last') or '?'}) — claims held ~{mins}m")


def _fleet_brake_cache_read() -> dict:
    try:
        return json.loads(FLEET_BRAKE_CACHE.read_text())
    except Exception:
        return {}


def _fleet_brake_cache_write(families: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        FLEET_BRAKE_CACHE.write_text(json.dumps({
            "fetched_at": time.time(), "families": families,
            "source": "board-api",
        }))
    except OSError:
        pass


def _claim_reject_load() -> dict:
    try:
        data = json.loads(CLAIM_REJECT_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _claim_reject_skip(card: dict) -> bool:
    """True if this card's last claim POST failed and neither its
    `updated` timestamp nor CLAIM_REJECT_TTL_S has changed."""
    cid = str(card.get("id") or "")
    if not cid:
        return False
    ent = _claim_reject_load().get(cid)
    if not isinstance(ent, dict):
        return False
    try:
        until = float(ent.get("until") or 0)
    except (TypeError, ValueError):
        return False
    if time.time() >= until:
        return False
    return str(ent.get("updated") or "") == str(card.get("updated") or "")


def _claim_reject_record(card: dict, reason: str) -> None:
    cid = str(card.get("id") or "")
    if not cid:
        return
    now = time.time()
    data = _claim_reject_load()
    # Prune expired entries opportunistically.
    data = {k: v for k, v in data.items()
            if isinstance(v, dict) and float(v.get("until") or 0) > now}
    data[cid] = {
        "until": now + CLAIM_REJECT_TTL_S,
        "updated": str(card.get("updated") or ""),
        "reason": str(reason)[:140],
    }
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        CLAIM_REJECT_FILE.write_text(json.dumps(data))
    except OSError:
        pass


def fleet_brake_post(family: str, sig: str, unit: str,
                     source: str = "ratelimit",
                     ttl_s: int | None = None) -> None:
    """Best-effort POST to board-api /brake (advisory). Never raises,
    never blocks the finish path. Outside the card flock. source=quota
    asks the server for its long quota-hold TTL ceiling."""
    if not FLEET_BRAKE_ENABLED:
        return
    body = {"host": HOST, "family": family, "sig": str(sig)[:120],
            "ttl_s": int(ttl_s) if ttl_s else RATELIMIT_COOLDOWN_S,
            "escalate": source != "quota"}
    if source == "quota":
        body["source"] = "quota"
    try:
        req = urllib.request.Request(
            API + "/brake", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=FLEET_BRAKE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        if res.get("ok"):
            # refresh local cache so this host sees its own signal fast
            fams = res.get("families")
            if isinstance(fams, dict):
                _fleet_brake_cache_write(fams)
            print(f"fleet brake armed: family={family} host={HOST} "
                  f"sig={sig!r} (board-api)")
        else:
            print(f"warn: fleet brake POST rejected: "
                  f"{str(res.get('error') or res)[:200]}")
    except Exception as e:
        print(f"warn: fleet brake POST failed ({type(e).__name__}: {e}) "
              f"— local brake still active, behaving local-only")


def fleet_brake_read() -> dict:
    """Active fleet brake families from board-api (cached). On any
    failure returns {} so callers behave exactly as today (local-only).
    Never uses a stale/failed-refresh cache to block — dead advisory
    must not stall claims."""
    if not FLEET_BRAKE_ENABLED:
        return {}
    cache = _fleet_brake_cache_read()
    fetched = float(cache.get("fetched_at") or 0)
    if time.time() - fetched < FLEET_BRAKE_CACHE_S:
        fams = cache.get("families")
        return fams if isinstance(fams, dict) else {}
    try:
        req = urllib.request.Request(API + "/brake")
        with urllib.request.urlopen(req, timeout=FLEET_BRAKE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        fams = res.get("families")
        if not isinstance(fams, dict):
            fams = {}
        _fleet_brake_cache_write(fams)
        return fams
    except Exception as e:
        print(f"warn: fleet brake read failed ({type(e).__name__}: {e}) "
              f"— behaving local-only")
        return {}


def fleet_brake_blocked() -> set:
    """Executor families blocked by an active fleet brake signal."""
    now = time.time()
    out = set()
    for f, e in fleet_brake_read().items():
        try:
            if now < float((e or {}).get("until") or 0):
                out.add(str(f))
        except (TypeError, ValueError):
            continue
    return out


def ratelimit_blocked_merged() -> tuple[set, set, set]:
    """(merged, local, fleet) active blocked families. Fleet read is
    cached/best-effort; on failure fleet is empty (local-only)."""
    local = ratelimit_blocked()
    fleet = fleet_brake_blocked()
    return local | fleet, local, fleet


# --- fleet devin-lane semaphore client (OPS-2527) --------------------

DEVIN_LANE_DENY_CACHE_MAX_S = int(os.environ.get(
    "RUNNER_DEVIN_LANE_DENY_CACHE_MAX_S", "300"))
_DEVIN_LANE_LAST_POST_FN = None


def _devin_lane_cache_path() -> Path:
    return STATE_DIR / "devin-lane-cache.json"


def _devin_lane_cache_load() -> dict:
    global _DEVIN_LANE_LAST_POST_FN
    if _devin_lane_post is not _DEVIN_LANE_LAST_POST_FN:
        _DEVIN_LANE_LAST_POST_FN = _devin_lane_post
        try:
            _devin_lane_cache_path().unlink()
        except OSError:
            pass
        return {}
    try:
        d = json.loads(_devin_lane_cache_path().read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _devin_lane_cache_save(cache: dict) -> None:
    try:
        p = _devin_lane_cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(cache))
        tmp.replace(p)
    except Exception:
        pass


def devin_lane_cache_clear(only_reason: str | None = None) -> None:
    cache = _devin_lane_cache_load()
    ent = cache.get(HOST)
    if not isinstance(ent, dict):
        return
    if only_reason is not None and ent.get("reason") != only_reason:
        return
    cache.pop(HOST, None)
    _devin_lane_cache_save(cache)


def _devin_lane_deny_msg(reason: str, retry: int) -> str:
    return {"rate_limit_hold":
            f"fleet devin rate-limit hold active "
            f"(~{max(1, retry // 60)}m left)",
            "stagger":
            f"staggered release window (~{max(1, retry)}s left)",
            "daily_cap":
            f"fleet devin daily completed cap reached — lane "
            f"trickles 1 session, slot busy "
            f"(~{max(1, retry)}s)",
            "day_cap":
            f"fleet devin daily claim budget reached "
            f"(~{max(1, retry // 60)}m until ICT reset)",
            "cap": "fleet devin concurrency cap reached — "
                   "another host's session holds the slot"}.get(
                       reason, f"devin-lane gate: {reason}")


def _devin_lane_post(op: str, body: dict | None = None) -> dict | None:
    """Best-effort POST to board-api /devin-lane. Never raises, never
    blocks the lane: transport error, non-200, or a pre-endpoint
    board-api (404) returns None and the caller behaves exactly as
    today. The endpoint is advisory — a dead semaphore must not stall
    the fleet."""
    if not DEVIN_LANE_ON:
        return None
    payload = {"op": op, "host": HOST, "owner": "runner-agent"}
    payload.update(body or {})
    try:
        req = urllib.request.Request(
            API + "/devin-lane", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(
                req, timeout=DEVIN_LANE_TIMEOUT_S) as r:
            res = json.loads(r.read())
        if not isinstance(res, dict):
            return None
        if res.get("error"):
            print(f"warn: devin-lane {op} rejected: "
                  f"{str(res['error'])[:160]}")
            return None
        return res
    except Exception as e:
        if "404" not in str(e):
            print(f"warn: devin-lane {op} failed "
                  f"({type(e).__name__}: {e}) — lane ungated")
        return None


def devin_lane_acquire(cid: str) -> tuple[bool, str]:
    """Atomic grant for a NEW devin claim before /action do=claim.
    (True, '') = proceed — granted, idempotent refresh, gate disabled,
    or fail-open. (False, reason) = the fleet semaphore denied; the
    caller holds the card queued with the reason on the board."""
    now_ts = time.time()
    cache = _devin_lane_cache_load()
    ent = cache.get(HOST)
    if isinstance(ent, dict):
        try:
            not_before = float(ent.get("not_before") or 0)
            raw_until = float(ent.get("raw_until") or not_before)
        except (TypeError, ValueError):
            not_before = raw_until = 0.0
        cached_reason = str(ent.get("reason") or "cap")
        if not_before > now_ts:
            if (cached_reason in ("rate_limit_hold", "stagger")
                    and FLEET_BRAKE_ENABLED):
                try:
                    if "devin" not in fleet_brake_blocked():
                        devin_lane_cache_clear()
                        ent = None
                except Exception:
                    pass
            if isinstance(ent, dict):
                rem = max(1, int(raw_until - now_ts))
                return False, _devin_lane_deny_msg(cached_reason, rem)
    res = _devin_lane_post("acquire",
                           {"key": cid, "ttl_s": DEVIN_LANE_TTL_S,
                            "card": cid})
    if res is None:
        devin_lane_cache_clear()
        return True, ""
    if res.get("granted"):
        devin_lane_cache_clear()
        return True, ""
    reason = str(res.get("reason") or "cap")
    retry = int(res.get("retry_after_s") or 0)
    if retry > 0 and DEVIN_LANE_DENY_CACHE_MAX_S > 0:
        cache[HOST] = {
            "not_before": now_ts + min(retry, DEVIN_LANE_DENY_CACHE_MAX_S),
            "raw_until": now_ts + retry,
            "reason": reason,
            "at": now_ts,
        }
        _devin_lane_cache_save(cache)
    return False, _devin_lane_deny_msg(reason, retry)


def devin_lane_release(cid: str, ok: bool | None = None) -> None:
    """Free this host's lease for a finished/abandoned devin claim.
    ok feeds the server's completed/failed counters; None = ended
    without a verdict (claim moved on, parked awaiting input)."""
    devin_lane_cache_clear(only_reason="cap")
    _devin_lane_post("release", {"key": cid, "ok": ok})


def _st_uses_devin(ent: dict) -> bool:
    """True when a tracked claim is (or was) a devin-dispatch session —
    the devin_lane flag set at claim time is authoritative; state
    written before the gate falls back to executor+unit shape
    (claude-dispatch units share the devin-task- name, so ex must not
    be 'claude'). Parked awaiting-input claims hold no session and are
    never reported."""
    if not isinstance(ent, dict) or ent.get("job_awaiting"):
        return False
    if "devin_lane" in ent:
        return bool(ent.get("devin_lane"))
    ex = str(ent.get("ex") or "")
    if ex and ex != "devin":
        return False
    return str(ent.get("unit") or "").startswith("devin-task-")


def devin_lane_presence(st: dict) -> None:
    """Reconcile this host's devin leases with the claims actually
    tracked — refreshes TTLs, adopts pre-gate sessions the cap should
    still count, drops finished ones. One small POST per pass;
    fail-open like every advisory write here."""
    if not DEVIN_LANE_ON:
        return
    active = [{"key": cid, "card": cid,
               "unit": str(ent.get("unit") or "")[:160]}
              for cid, ent in st.items() if _st_uses_devin(ent)]
    _devin_lane_post("presence",
                     {"active": active, "ttl_s": DEVIN_LANE_TTL_S})


def overloaded(pc: float | None = None) -> bool:
    """5-min load per core above the cap → don't claim new work.

    `pc` overrides the default heavyweight cap (MAX_LOAD_PC) — the
    script-claim exception (OPS-1182) probes the higher script ceiling."""
    cap = MAX_LOAD_PC if pc is None else pc
    if cap <= 0:
        return False
    l = _load5_per_core()
    return bool(l is not None and l > cap)


def _sysctl_load5() -> float | None:
    """5-min loadavg via `sysctl -n vm.loadavg` (output like
    '{ 1.90 2.05 3.10 }') — the darwin probe the kk-mac contract
    names. getloadavg(3) reports the same numbers and stays the
    fallback."""
    try:
        r = sh(["sysctl", "-n", "vm.loadavg"], timeout=10)
    except Exception:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+"
                  r"(\d+(?:\.\d+)?)", r.stdout or "")
    return float(m.group(2)) if m else None


def _load5_per_core() -> float | None:
    """5-min load per core — `sysctl vm.loadavg` first on darwin,
    getloadavg(3) elsewhere and as fallback."""
    if sys.platform == "darwin":
        l = _sysctl_load5()
        if l is not None:
            return l / (os.cpu_count() or 1)
    try:
        return os.getloadavg()[1] / (os.cpu_count() or 1)
    except (OSError, AttributeError):
        return None


def blocker_released(blocker: dict) -> bool:
    """blocked_by releases when the blocker finished AND its merge
    didn't fail verification (dependents need its code on origin).
    Manual blockers release on column=done (closed by a human).
    A missing blocker releases too (KNB-2104): kanban-dispatch's gate
    already treats an absent file as released, and a ref that can
    never resolve must not starve the dependent forever — claim_pass
    posts a rate-limited note so the release stays auditable."""
    if not blocker:
        return True
    ba = _act(blocker)
    if blocker.get("column") == "done":
        return True
    return ba.get("status") == "done" and ba.get("verified") is not False


_CLAIM_ORDER_WARNED = False


def _claim_order(cards: list) -> list:
    """Shared priority drain order (dispatch_repos.claim_sort_key, card
    dispatch-priority-order). The module is resolved like the close-out
    import; a host that can't resolve it keeps API order — the queue
    still drains, and runner-fleet-health already flags the drift."""
    global _CLAIM_ORDER_WARNED
    dr = dr_module()
    sorter = getattr(dr, "sort_claimable", None) if dr else None
    if sorter is None:
        if not _CLAIM_ORDER_WARNED:
            _CLAIM_ORDER_WARNED = True
            print("warn: dispatch_repos.sort_claimable unavailable — "
                  "claiming in API order (stale/missing host checkout)")
        return cards
    return sorter(cards, starve_hours=STARVE_HOURS)


def claim_executor(card: dict) -> str:
    """Executor a claim on this card runs under — mirrors claim_pass's
    ex_decl/JEV kk-route resolution and start_task's kk_mac fallback.
    '' = the default devin path (a local executor)."""
    a = _act(card)
    typ = a.get("type") or "dispatch"
    if typ != "dispatch":
        return str(typ)
    declared = str(a.get("executor") or "").strip()
    ex = declared
    if ex == "kk_mac_local" and \
            (a.get("kk_mac_tried") or not kk_mac_servable()):
        # try-first consumed, or this host can't serve the lane — the
        # claim falls back to the normal (local) lane cascade
        ex = ""
    if ex == "claude" and executor_auto(a) \
            and not claude_auto_served(a):
        # same try-first fallback for classifier-routed claude pins —
        # fall back to devin when no lane_envelope is staged so quota
        # gating matches _claimable/start_task
        ex = "devin" if not isinstance(a.get("lane_envelope"), dict) else ""
    if ex == "nlm_batch" or \
            (not ex and str(a.get("lane") or "") == "nlm_batch"):
        return "nlm_batch"
    if ex == "hermes" or \
            (not ex and str(a.get("lane") or "") == "hermes"):
        return "hermes"
    if ex:
        return ex
    if not declared and os.environ.get("JEV_LANE", "0") == "1":
        # claim_pass's kk-route: an executor-unset dispatch card whose
        # task class kk_mac_route admits is claimed AS kk_mac_local —
        # remote only when this host can actually serve the lane
        # (otherwise start_task falls back to local work)
        if not str(a.get("lane") or ""):
            dr = dr_module()
            kk_tc = ""
            if dr and getattr(dr, "kk_mac_route", None):
                try:
                    kk_tc = dr.kk_mac_route(card)
                except Exception:
                    kk_tc = ""
            if kk_tc:
                return "kk_mac_local" if kk_mac_servable() else ""
    return ""


def _claim_uses_devin(card: dict, typ: str) -> bool:
    """True when this claim's start_task will launch devin-dispatch —
    the fleet-shared Devin API quota OPS-2527 serializes. Mirrors
    claim_executor + start_task's route resolution: a resolved
    non-devin executor (opencode/claude/nlm/script/kk_mac served)
    never touches it; '' and 'devin' do. The kk_mac/claude try-firsts
    that fall back resolve to '' here and are gated like any devin
    claim — a servable kk_mac_local claim stays ungated (remote lane)
    and any mid-start fallback is caught by start_task's own acquire.
    The opencode lane check mirrors start_task's `not ex` branch so a
    litellm-routed claim doesn't hold a devin slot it never uses."""
    if typ != "dispatch":
        return False
    ex = claim_executor(card)
    if ex == "devin":
        return True
    if ex:
        return False
    a = _act(card)
    lane = str(a.get("lane") or "")
    if not lane:
        lane = classify_lane(card)
    if lane in LANE_MODELS and OPENCODE_LANES and \
            (card_profile(card) or LANE_PROFILES.get(lane)):
        return False
    return True


def _cap_counts(st: dict) -> tuple:
    """(local, remote) in-flight claim counts. State entries carry
    'ex' — the executor resolved at claim time; entries without it
    (state written before the split, adopted claims) count local —
    conservative: unknown load is assumed to be host load."""
    local = remote = 0
    for ent in st.values():
        ex = ent.get("ex") if isinstance(ent, dict) else ""
        if str(ex or "") in REMOTE_EXECUTORS:
            remote += 1
        else:
            local += 1
    return local, remote


def _claim_gate(typ: str, ex: str) -> str:
    """'remote' | 'script' | 'heavy' — which load gate a claimable card
    answers to. Remote executors are exempt from RUNNER_MAX_LOAD_PC;
    script claims keep their OPS-1182 ceiling; everything else is
    heavyweight."""
    if ex in REMOTE_EXECUTORS:
        return "remote"
    return "script" if typ == "script" else "heavy"


def _gate_hint(a: dict) -> str:
    """_claim_gate from DECLARED action fields only — the cheap read
    _note_capacity_skip uses so hostgate defer notes skip cards that
    would still claim under the relaxed pass. claim_executor is the
    authoritative per-claim resolution."""
    ex = str(a.get("executor") or "").strip()
    if ex in REMOTE_EXECUTORS and \
            not (ex == "kk_mac_local" and a.get("kk_mac_tried")):
        return "remote"
    if not ex and str(a.get("lane") or "") == "nlm_batch":
        return "remote"
    if ex == "script" or (a.get("type") or "dispatch") == "script":
        return "script"
    return "heavy"


def _load_gate_classes(cap: str) -> set | None:
    """Gate classes allowed to claim under a _capacity_reason result:
    None = unrestricted pass; a set = only those classes proceed
    (the OPS-1182 script ceiling plus the remote-lane load exemption —
    remote claims are bounded by REMOTE_MAX_LOAD_PC, default 0 =
    load-independent, and by their own lane quotas)."""
    if not cap:
        return None
    if not cap.startswith("host overloaded"):
        return set()
    allowed = set()
    if not overloaded(SCRIPT_MAX_LOAD_PC):
        allowed.add("script")
    if not overloaded(REMOTE_MAX_LOAD_PC):
        allowed.add("remote")
    return allowed


def _capacity_reason(st: dict) -> str:
    """"" when this host may claim now, else the refusal reason —
    shared by claim_pass (journal line) and verdict_pass (/ready
    projection) so a capacity-blocked card stops reporting 'eligible'
    while the runner silently skips it (OPS-1107). The cap reason fires
    only when BOTH classes are full — a local-saturated host still
    claims remote work and vice versa (OPS-1284); per-class fullness is
    enforced per card in claim_pass/verdict_pass."""
    local_n, remote_n = _cap_counts(st)
    if local_n >= CAP and remote_n >= REMOTE_CAP:
        return (f"runner at cap ({local_n}/{CAP} local, "
                f"{remote_n}/{REMOTE_CAP} remote)")
    rl = ratelimit_reason()
    if rl:
        return rl
    if Path(WAITING_KILL).exists():
        return f"kill switch {WAITING_KILL} present"
    try:
        free_mb = shutil.disk_usage(str(STATE_DIR)).free / (1024 * 1024)
        if free_mb < WAITING_DISK_MIN_MB:
            return (f"disk headroom {free_mb:.0f}MB < "
                    f"{WAITING_DISK_MIN_MB}MB floor")
    except OSError:
        pass
    if overloaded():
        lp = _load5_per_core()
        lp = lp if lp is not None else -1
        return (f"host overloaded (5m load/core {lp:.2f} > "
                f"{MAX_LOAD_PC})")
    return ""


def _note_capacity_skip(cap: str, exempt: set | None = None) -> None:
    """Host-level gate fired before per-card eval (KNB-1183): write a
    rate-limited defer note on each card this host would otherwise
    evaluate, so the board shows why it waits — 'claim pass skipped'
    in a journal nobody greps is silent starvation.

    Only pins compatible with this host get the note (other hosts' pins
    write their own). `exempt` gate classes (script/remote/heavy — see
    _gate_hint) are skipped — the OPS-1182 script-claim exception and
    the OPS-1284 remote-lane exemption still let those run under the
    same pass."""
    try:
        cards = (api("/cards") or {}).get("cards") or []
    except Exception:
        return
    for card in cards:
        a = _act(card)
        # same claim-queue scope as claim_pass's defer block (KNB-0036):
        # a stale queued flag on a done/review card earns no hostgate
        # note either — otherwise capacity skips re-create the spam.
        if card.get("column") not in ("backlog", "doing") \
                or a.get("status") != "queued":
            continue
        if exempt and _gate_hint(a) in exempt:
            continue
        if (a.get("host") and a["host"] != HOST) or \
           (a.get("target_host") and a["target_host"] != HOST) or \
           (a.get("runner") and a["runner"] != HOST):
            continue
        if not set(a.get("labels") or []) <= LABELS:
            continue
        note_defer(card, "hostgate", cap)


def claim_pass(st: dict) -> bool:
    cap = _capacity_reason(st)
    local_rl = bool(cap and cap == ratelimit_reason())
    merged, local_fams, fleet_fams = (ratelimit_blocked_merged()
                                      if (local_rl or FLEET_BRAKE_ENABLED)
                                      else (set(), set(), set()))
    rl_active = local_rl or bool(local_fams) or bool(fleet_fams)
    if rl_active:
        src = "+".join([s for s, on in (("local", bool(local_fams)),
                                        ("fleet", bool(fleet_fams)))
                        if on]) or "local"
        detail_parts = []
        if fleet_fams:
            details = _fleet_brake_cache_read().get("families") or {}
            for fam in sorted(fleet_fams):
                e = (details.get(fam) or {}) if isinstance(details, dict) else {}
                by = str((e or {}).get("by") or "?")
                until = float((e or {}).get("until") or 0)
                mins = max(0, int((until - time.time()) / 60))
                exp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)) if until else "?"
                detail_parts.append(f"{fam}:host={by} expires={exp} (~{mins}m)")
        if local_fams:
            try:
                log = json.loads(RATELIMIT_FILE.read_text())
            except Exception:
                log = {}
            lfams = log.get("families") if isinstance(log.get("families"), dict) else {}
            for fam in sorted(local_fams):
                e = (lfams.get(fam) or {}) if fam != "*" else {}
                until = float((e or {}).get("until") or log.get("until") or 0)
                mins = max(0, int((until - time.time()) / 60))
                exp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)) if until else "?"
                detail_parts.append(f"{fam}:host={HOST}(local) expires={exp} (~{mins}m)")
        detail = (" " + "; ".join(detail_parts)) if detail_parts else ""
        print(f"claim pass: rate-limit brake active "
              f"({sorted(merged)}) source={src}{detail} — non-blocked "
              "lanes proceed")
        if local_rl:
            cap = ""  # local global-cap -> per-card family filter
        # fleet-only brake: keep other capacity caps, filter per-card.
    allowed = _load_gate_classes(cap)
    if allowed is not None and not allowed:
        # every capacity reason that isn't the overload gate (cap,
        # ratelimit, kill switch, disk) — and an overload too deep for
        # even the script/remote ceilings — skips the whole pass
        print(f"claim pass skipped: {cap}")
        _note_capacity_skip(cap)
        return False
    if allowed:
        # OPS-1182 + OPS-1284: the load gate is per-class — script
        # claims answer to RUNNER_SCRIPT_MAX_LOAD_PC, remote-executor
        # claims to RUNNER_REMOTE_MAX_LOAD_PC (default 0 =
        # load-independent), heavyweight claims to RUNNER_MAX_LOAD_PC.
        print(f"claim pass: gated claims only ({cap}; "
              f"allowed={'+'.join(sorted(allowed))})")
        _note_capacity_skip(cap, exempt=allowed)
    cards = _claim_order((api("/cards") or {}).get("cards") or [])
    by_id = {c.get("id"): c for c in cards}
    local_n, remote_n = _cap_counts(st)
    changed = False
    ansible_warn = os.environ.get("KANBAN_ANSIBLE_GATE", "warn") == "warn"
    for card in cards:
        if local_n >= CAP and remote_n >= REMOTE_CAP:
            break  # both classes full — nothing left to claim
        cid = card.get("id") or ""
        typ = claimable(card)
        if typ and ansible_warn:
            # OPS-3150 warn-mode visibility on runner hosts — the claim
            # proceeds; the debounced note is the burn-in pressure
            # (kanban-dispatch logs its own warn; strict mode holds in
            # _claimable instead).
            drw = dr_module()
            if drw is not None:
                try:
                    agap = drw.ansible_disposition_gap(card)
                except Exception:
                    agap = ""
                if agap:
                    note_defer(card, "ansible-gate",
                               f"ansible-first warn: {agap}",
                               verb="notes")
        if not typ:
            # KNB-0036: defer notes explain why a QUEUED card in an
            # actionable column was not claimed. A done/review card with
            # a stale action.runner still lands here — the fleet-gap
            # check below doesn't look at column/status — so every
            # runner wrote a fresh comms + awaiting_action on it on
            # every pass (154+ notes grew one done lab card past the
            # CI hard-bloat threshold). Nothing to defer off-queue.
            if card.get("column") not in ("backlog", "doing") or \
                    _act(card).get("status") != "queued":
                continue
            stale = self_stale_reason()
            if stale:
                note_defer(card, "stale", stale)
                continue
            # distinguish "not for me" from "would claim but can't push"
            # — the latter wants a board note so the gap is visible
            pg = push_guard_reason(card)
            if pg:
                note_defer(card, "push", pg)
            # executor-contract defer: an executor=opencode card this
            # host can't serve, or an unrecognised executor, gets a
            # visible reason instead of silently starving
            xr = executor_defer_reason(card)
            if xr:
                note_defer(card, "executor", xr)
            # fleet-level starvation flag (OPS-1097): a card no declared
            # runner can serve gets the reason + awaiting_action on the
            # board instead of sitting queued invisibly
            dr = dr_module()
            agap = ""
            if dr is not None:
                try:
                    gap = dr.unsatisfiable_reasons(
                        card, local_host=HOST, push_probe=push_capable)
                    agap = dr.ansible_disposition_gap(card)
                except Exception:
                    gap = []
                strict = os.environ.get(
                    "KANBAN_ANSIBLE_GATE", "warn") == "strict"
                if agap:
                    # OPS-3150: a spec-contract gap, not a fleet gap —
                    # its own note with the fix, not the
                    # labels/capability suffix. awaiting_action only in
                    # strict; warn burn-in stays a soft note.
                    note_defer(
                        card, "ansible-gate",
                        f"ansible-first gate: {agap} — set ansible: "
                        "<playbook path> or `na: <reason>`",
                        awaiting=strict,
                        verb="defers" if strict else "notes")
                rest = [r for r in gap if r != agap]
                if rest:
                    note_defer(
                        card, "unclaimable",
                        "unclaimable by the declared runner fleet: "
                        + "; ".join(rest)
                        + " — fix action.labels/host pins or teach a "
                          "runner the capability",
                        awaiting=True)
            continue
        ex = claim_executor(card)
        cls = "remote" if ex in REMOTE_EXECUTORS else "local"
        if rl_active:
            fams = merged
            if "*" in fams or _rl_family(ex) in fams:
                fam = _rl_family(ex)
                src = "fleet+local" if (fam in local_fams and fam in fleet_fams) \
                    else ("fleet" if fam in fleet_fams else "local")
                who = ""
                if fam in fleet_fams:
                    details = _fleet_brake_cache_read().get("families") or {}
                    e = (details.get(fam) or {}) if isinstance(details, dict) else {}
                    by = str((e or {}).get("by") or "?")
                    until = float((e or {}).get("until") or 0)
                    exp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)) if until else "?"
                    who = f" host={by} expires={exp}"
                note_defer(
                    card, "ratelimit",
                    f"provider rate-limited — {fam} lane "
                    f"claims held (source={src}{who}) while the cooldown "
                    "runs; lanes on other providers keep flowing "
                    "(devin-lane-rate-limit-governance)")
                continue
        if allowed is not None and _claim_gate(typ, ex) not in allowed:
            continue  # this class's load gate holds for the card
        # per-executor caps (OPS-1284): local claims draw RUNNER_CAP,
        # remote-executor claims draw RUNNER_REMOTE_CAP — a saturated
        # remote lane never starves local work and vice versa. The
        # decline is noted per card so the board shows which cap held.
        if cls == "remote":
            if remote_n >= REMOTE_CAP:
                note_defer(card, "cap",
                           f"remote executor cap ({remote_n}/"
                           f"{REMOTE_CAP}) — local slots unaffected")
                continue
        elif local_n >= CAP:
            note_defer(card, "cap",
                       f"runner at local cap ({local_n}/{CAP}) — "
                       f"remote slots unaffected")
            continue
        rg = retry_gate(card)
        if rg:
            print(f"{cid}: {rg}")
            continue  # failed-card backoff/cap — see comms note
        bid = card.get("blocked_by")
        if bid:
            blocker = by_id.get(str(bid).strip()) or {}
            if not blocker:
                # KNB-2104: dangling ref — deleted, archive-GC'd, or
                # free text. The gate releases (blocker_released({})
                # is True, same as kanban-dispatch's missing-file
                # rule); the note keeps the release auditable — the
                # old silent `continue` starved cards ~30h.
                note_defer(card, "blocked-by",
                           f"blocked_by {bid} resolves to no card on "
                           "the board — releasing the gate",
                           verb="notes")
            if not blocker_released(blocker):
                continue  # gate holds — try again next pass
        # waiting-cards gate (KNB-0928): R3/R4 declared cards are never
        # claimed unattended; strict mode additionally requires the
        # full eligibility envelope.
        rec = _card_rec(card)
        if rec in WAITING_NEVER:
            note_defer(card, "waiting",
                       f"recoverability {rec} — never autonomous "
                       "(human-gated); staying queued")
            continue
        if WAITING_GATE == "strict":
            hold = _waiting_hold_reason(card)
            if hold:
                note_defer(card, "waiting",
                           f"waiting-cards gate: {hold}")
                continue
        elif WAITING_GATE == "warn":
            hold = _waiting_hold_reason(card)
            if hold:
                print(f"{cid}: waiting-cards warn — {hold}")
        if not cid:
            continue
        if _claim_reject_skip(card):
            continue
        reason = gpu_preflight(card)
        if reason:
            note_gpu_defer(card, reason)
            continue  # stays queued — a later pass or spec fix picks it up
        claim_body = {"id": cid, "do": "claim", "host": HOST}
        a0 = _act(card)
        ex_decl = str(a0.get("executor") or "").strip()
        if ex_decl:
            # The declared executor rides the atomic claim so the board
            # record carries the contract that served it.
            claim_body["executor"] = ex_decl
            if card_profile(card):
                claim_body["agent_profile"] = card_profile(card)
        # Classify BEFORE the atomic claim and persist the lane/model in the
        # claim request. The previous start_task-only classification could
        # not write action fields back to the board and remote runners lost
        # the model chain (OPS-0836..0844). An explicit executor is itself
        # the routing decision — classification stays out of it.
        if typ == "dispatch" and not ex_decl \
                and os.environ.get("JEV_LANE", "0") == "1":
            a = _ensure_act(card)
            # An explicit action.lane (pinned in the card YAML, e.g. the
            # OPS-0885 pilot cards) wins over claim-time classification —
            # re-classifying here clobbered pinned free_lane cards into
            # codemod/paid_frontier lanes (OPS-0885 miss class).
            lane = str(a.get("lane") or "")
            kk_tc = ""
            claude_tc = ""
            lane_src = ""
            if not lane:
                # Bounded read-only classes self-route to the kk_mac
                # executor (kk-mac-auto-lane-classifier) — the same rule
                # board-api applies at queue time, for cards that missed
                # it; the pin persists atomically with the claim.
                dr = dr_module()
                if dr and getattr(dr, "kk_mac_route", None):
                    kk_tc = dr.kk_mac_route(card)
                if not kk_tc:
                    # claude auto-route backstop
                    # (auto-route-bounded-card-classes-to-execu): same
                    # queue-time rule for cards that missed it — but
                    # only on a host that can actually serve the lane;
                    # elsewhere the card takes normal classification
                    # and never pins claude.
                    if claude_lane_ready() and dr and \
                            getattr(dr, "claude_route", None):
                        try:
                            claude_tc = dr.claude_route(card)
                        except Exception:
                            claude_tc = ""
                if not kk_tc and not claude_tc:
                    lane = classify_lane(card)
                    # classifier output, not an author pin — flag it so
                    # board-api stamps lane_source and the next queue
                    # re-evaluates (devin-lane-cheap-ops-reroute)
                    lane_src = "claim"
            if lane == "manual":
                continue
            if kk_tc:
                a["executor"] = "kk_mac_local"
                a["task_class"] = kk_tc
                ex_decl = "kk_mac_local"   # started-comms reports it
                claim_body["executor"] = "kk_mac_local"
                claim_body["task_class"] = kk_tc
            elif claude_tc:
                a["executor"] = "claude"
                a["task_class"] = claude_tc
                a["executor_source"] = "claim"
                ex_decl = "claude"   # started-comms reports it
                claim_body["executor"] = "claude"
                claim_body["task_class"] = claude_tc
                claim_body["executor_source"] = "claim"
            else:
                a["lane"] = lane
                # Executor-aware lane pick
                # (devin-executor-model-routing): persist the model the
                # route THIS claim resolves to will actually use —
                # opencode gets the litellm alias, devin gets the
                # devin-native id (free_lane only; paid_frontier has no
                # devin pick -> stays gated, executor default). A stale
                # action.model is never overwritten.
                svc = "opencode" if (lane in LANE_MODELS and OPENCODE_LANES
                                     and (card_profile(card)
                                          or LANE_PROFILES.get(lane))) \
                    else "devin"
                pick = lane_model(lane, svc)
                if pick and not a.get("model"):
                    a["model"] = pick
                claim_body["lane"] = lane
                claim_body["model"] = a.get("model", "")
                if lane_src:
                    claim_body["lane_source"] = lane_src
        # OPS-2527 fleet devin semaphore: a NEW devin claim must hold a
        # lease BEFORE the atomic /action claim — acquiring after the
        # claim would leave a won-but-unlaunchable card to fail (and
        # burn a retry) when the cap is full. Deny keeps the card
        # queued with the gate reason on the board; the semaphore is
        # advisory so api errors fail open. lane_held tracks whether
        # THIS claim took a lease (release on claim/start failure).
        lane_held = False
        if DEVIN_LANE_ON and _claim_uses_devin(card, typ):
            lane_held, lane_why = devin_lane_acquire(cid)
            if not lane_held:
                note_defer(card, "devin-lane", lane_why)
                continue
        resp = api("/action", claim_body)
        if resp.get("error"):
            # rejections (lost race, already running on a stale view)
            # and lost responses were previously invisible in the journal
            err_msg = str(resp["error"])
            print(f"{cid}: claim POST failed: {err_msg[:160]}")
            # ANY claim-POST failure backs the card off for
            # CLAIM_REJECT_TTL_S — not just 'not claimable'. A transient
            # board-api error (timeout/flock convoy/500) used to retry
            # every pass: acquire grant -> POST fail -> release = one
            # devin-lane claims++/ended++ per card per pass with zero
            # sessions launched (the 2026-12-23/24 39k-claims/day churn).
            # The skip self-clears when the winner's write bumps
            # card.updated, so lost races still retry promptly.
            _claim_reject_record(card, err_msg)
            if "not claimable" in err_msg.lower():
                note_defer(card, "claim-rejected", err_msg[:160])
            else:
                note_defer(card, "claim-error", err_msg[:160])
            if lane_held:
                devin_lane_release(cid)
            continue  # lost the race or rejected — next card
        defer_clear(cid)  # KNB-3574: fresh starvation window if re-queued
        unit, tid, err = start_task(card, typ)
        if err:
            if lane_held:
                devin_lane_release(cid)
            api("/action", {"id": cid, "do": "finish", "host": HOST,
                            "ok": False, "result": f"start failed: {err}"})
            retry_record_failure(cid, card)
            continue
        if tid:
            # board-api-session-delivery-task-id: stamp the session
            # binding at claim — action.task_id + claim.session are
            # what _deliver_to_session and merge-sweep.task_id_for
            # resolve first; without them every mid-flight answer
            # skipped delivery. Best-effort: the comms/state.json
            # fallbacks still cover a lost stamp, so a failed POST
            # never fails an already-launched claim.
            sresp = api("/action", {"id": cid, "do": "session",
                                    "host": HOST, "task_id": tid})
            if sresp.get("error"):
                print(f"{cid}: session stamp failed: "
                      f"{sresp['error'][:160]}")
        detail = typ
        if ex_decl:
            # comms carry the executor contract that ran the card
            detail += f" executor={ex_decl}"
            if card_profile(card):
                detail += f" profile={card_profile(card)}"
            if a0.get("model"):
                detail += f" model={a0['model']}"
        api("/comment", {"id": cid, "from": "chaba",
                         "text": f"started {unit} on {HOST} ({detail})"})
        if LAST_PRIMER_LINES or LAST_GOOD_LINES:
            # kanban-dispatch start_pending parity — the board shows
            # exactly what the devin-path primer injected.
            msg = f"primer injected {len(LAST_PRIMER_LINES)} lesson(s)"
            if LAST_PRIMER_LINES:
                msg += ": " + "; ".join(
                    l[:80] for l in LAST_PRIMER_LINES)
            if LAST_GOOD_LINES:
                msg += (" | good: " + "; ".join(
                    l[:80] for l in LAST_GOOD_LINES))
            api("/comment", {"id": cid, "from": "chaba", "text": msg})
            LAST_PRIMER_LINES.clear()
            LAST_GOOD_LINES.clear()
        if LAST_PC_COMMS:
            for pc_msg in LAST_PC_COMMS:
                api("/comment", {"id": cid, "from": "chaba", "text": pc_msg})
            LAST_PC_COMMS.clear()
        _notify(cid, "start", f"claimed {typ} — {unit}")
        # Re-resolve AFTER start_task: a kk_mac_local claim whose lane
        # declined at admission fell back to a local lane under this
        # same claim (kk_mac_tried consumed) — the state entry must
        # carry the executor that ACTUALLY runs so _cap_counts draws
        # from the right class next pass.
        ex_actual = claim_executor(card)
        # OPS-2527: the lease/presence flag follows what ACTUALLY
        # launched — a devin-task- unit on the devin executor path.
        # claude-dispatch shares the devin-task- name but ex_actual is
        # 'claude'; opencode/script/container units never match. A
        # speculative acquire that routed elsewhere releases now
        # instead of holding the fleet slot until TTL.
        uses_devin = unit.startswith("devin-task-") and \
            ex_actual in ("", "devin")
        if lane_held and not uses_devin:
            devin_lane_release(cid)
        st[cid] = {"unit": unit, "type": typ, "tid": tid,
                   "at": int(time.time()), "ex": ex_actual,
                   "devin_lane": uses_devin,
                   "gpu": "gpu" in set((_act(card))
                                      .get("labels") or [])}
        if ex_actual in REMOTE_EXECUTORS:
            remote_n += 1
        else:
            local_n += 1
        changed = True
        print(f"{cid}: claimed + started {unit}")
    return changed


# --- jev stagnation gate pass -----------------------------------------

def _job_loop_state(cid: str, ent: dict, card: dict):
    """Loop-state for the stagnation probe: heartbeat (freshest
    taskdir/journal write AND the task unit's live devin CLI process
    logs — process liveness, so a quiet-but-alive runner can't read
    as dead; MEM-1884 false-stale 2026-12-06) + recent outputs.
    Dispatch jobs sample the devin-dispatch taskdir; other unit types
    fall back to the unit journal tail. Returns the probe's
    normalized state dict, or None when nothing is sampleable."""
    lg = lg_module()
    if lg is None:
        return None
    task = ""
    if card:
        task = str(card.get("title") or "")[:160]
        spec = str(card.get("spec") or card.get("brief") or "")
        if spec:
            task = (task + " — " + spec.strip())[:500]
    if (ent.get("type") or "dispatch") == "dispatch":
        td = _job_taskdir(ent)
        if td.is_dir():
            st = lg.state_from_taskdir(td, task=task or cid)
            if st:
                return st
    unit = ent.get("unit") or ""
    recent = []
    if task_runtime() == "launchd":
        try:
            recent = _launchd_log(unit).read_text()[-8000:] \
                .splitlines()[-15:]
        except OSError:
            recent = []
    else:
        r = sh(["journalctl", "--user", "-u", unit, "-n", "15",
                "--no-pager", "-o", "cat"], timeout=10)
        recent = [l for l in (r.stdout or "").splitlines() if l.strip()]
    recent = [l.strip()[:200] for l in recent[-15:] if l.strip()]
    if not recent:
        return None
    return lg.normalize_state({
        "loop": "job", "task": task or cid,
        "iterations": 0,
        "elapsed_s": round(time.time() - float(ent.get("at") or
                                              time.time()), 1),
        "heartbeat_age_s": None,
        "recent": recent,
        "signals": {"unit": unit, "type": ent.get("type") or ""}})


def gate_pass(st: dict) -> bool:
    """Jev stagnation gate over this host's running jobs (card
    jev-stagnation-gate-...-a70f74). WARN/REPLAN post a debounced
    comms note; HALT needs GATE_HALT_STRIKES consecutive verdicts
    before the unit is SIGTERMed — the finish pass then reports it as
    a failed run with the gate evidence in the result. Advisory by
    contract: GATE_ON=0, no probe module, or any probe error is a
    no-op — the gate never blocks the claim loop."""
    if GATE_ON in ("0", "false", "no") or not GATE_TYPES:
        return False
    lg = lg_module()
    if lg is None:
        return False
    now = time.time()
    changed = False
    cards = None
    for cid, ent in list(st.items()):
        unit = ent.get("unit") or ""
        if not unit or not unit_active(unit):
            continue
        if ent.get("job_awaiting"):
            continue
        if (ent.get("type") or "dispatch") not in GATE_TYPES:
            continue
        g = ent.setdefault("gate", {})
        if now - float(g.get("last") or 0) < GATE_INTERVAL_S:
            continue
        if now - float(ent.get("at") or now) < GATE_MIN_AGE_S:
            continue
        if cards is None:
            cards = {c.get("id"): c for c in
                     (api("/cards") or {}).get("cards") or []}
        try:
            state = _job_loop_state(cid, ent, cards.get(cid) or {})
        except Exception as e:
            print(f"{cid}: stagnation gate sample failed: {e}")
            continue
        if not state:
            continue
        g["last"] = now
        try:
            v = lg.gate(state, halt_p=GATE_HALT_P, warn_p=GATE_WARN_P)
        except Exception as e:
            print(f"{cid}: stagnation gate probe failed: {e}")
            continue
        verdict = str(v.get("verdict") or "unknown")
        g["verdict"] = verdict
        g["noul_p"] = (v.get("noul") or {}).get("p")
        g["backends"] = v.get("backends")
        if verdict == "halt":
            g["halt_streak"] = int(g.get("halt_streak") or 0) + 1
        else:
            g["halt_streak"] = 0
        ev = (f"noul p={g['noul_p']} "
              f"choice={(v.get('choice') or {}).get('action')} "
              f"backends={g['backends']}")
        if verdict in ("warn", "replan") and g.get("noted") != verdict:
            g["noted"] = verdict
            api("/comment", {"id": cid, "from": "chaba",
                             "text": f"stagnation gate: {verdict} "
                                     f"({ev}) — job still running, "
                                     "watching"})
            changed = True
        elif verdict == "halt":
            streak = int(g.get("halt_streak") or 0)
            if streak >= GATE_HALT_STRIKES and not ent.get("gate_halt"):
                ent["gate_halt"] = {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "verdict": verdict, "noul": v.get("noul"),
                    "choice": v.get("choice"),
                    "streak": streak}
                _signal_job(unit, "TERM")
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": f"stagnation gate: HALT after "
                                         f"{streak} consecutive verdicts "
                                         f"({ev}) — SIGTERM to {unit}; "
                                         "finish pass reports it failed"})
                _notify(cid, "stalled",
                        f"gate halt p={g['noul_p']} on {unit}")
                changed = True
            elif not ent.get("gate_halt"):
                api("/comment", {"id": cid, "from": "chaba",
                                 "text": f"stagnation gate: halt verdict "
                                         f"{streak}/{GATE_HALT_STRIKES} "
                                         f"({ev}) — one more interval "
                                         "before killing"})
                changed = True
    return changed


# --- stale dispatch-worktree sweep (OPS-1036) -------------------------
# gc_worktree/gc_session only reap provably-merged trees; failed runs
# leak dispatch-wt-<tid> dirs forever (idc02 held 68 ~= 14GB). The
# bounded reaper lives in the repo (scripts/board/dispatch-wt-sweep.py)
# and runs here once per WT_SWEEP_S — in-process so its unit_active()
# sees this host's real systemd/launchd task units. Throttled by a
# stamp file so the 60s claim tick pays ~nothing; a missing module or
# any sweep failure is warn-only and never holds the claim pass.
WT_SWEEP = os.environ.get("RUNNER_WT_SWEEP", "1") != "0"
WT_SWEEP_S = int(os.environ.get("RUNNER_WT_SWEEP_S", "86400"))
WT_SWEEP_DAYS = float(os.environ.get("RUNNER_WT_SWEEP_DAYS", "3"))
WT_SWEEP_STAMP = STATE_DIR / "wt-sweep.ts"


def wt_sweep_pass() -> None:
    """Run dispatch-wt-sweep --apply when the interval elapsed.
    Never raises, never touches state.json — maintenance, not claims."""
    if not WT_SWEEP or WT_SWEEP_S <= 0:
        return
    try:
        last = float(WT_SWEEP_STAMP.read_text().strip())
    except Exception:
        last = 0.0
    if time.time() - last < WT_SWEEP_S:
        return
    mod = wt_sweep_module()
    if mod is None:
        return                     # no local checkout copy yet — retry next pass
    try:
        rc = mod.sweep(Path.home() / "CascadeProjects", WT_SWEEP_DAYS,
                       None, True)
        if rc:
            print(f"warn: wt-sweep finished rc={rc}")
    except Exception as e:
        print(f"warn: wt-sweep failed: {type(e).__name__}: {e}")
    try:                            # stamp even on failure — a broken
        STATE_DIR.mkdir(parents=True, exist_ok=True)   # sweep must not
        WT_SWEEP_STAMP.write_text(str(time.time()))    # hot-loop the pass
    except OSError:
        pass


def verdict_pass(st: dict) -> None:
    """/ready report — runner-observed claimability for every queued card
    plus this host's in-flight claims (KNB-1007). Runs every pass, even
    at cap/overload: the projection needs 'why waiting' exactly when the
    host is busiest. Debounced by payload hash, forced every
    READY_FORCE_S; never fails the claim pass."""
    try:
        cards = (api("/cards") or {}).get("cards") or []
        by_id = {c.get("id"): c for c in cards}
        verdicts = {}
        # mirror claim_pass's capacity resolution once per pass — the
        # load gate is per-class (OPS-1182 script + OPS-1284 remote)
        # and the slot caps are per executor class
        cap = _capacity_reason(st)
        local_rl = bool(cap and cap == ratelimit_reason())
        merged, local_fams, fleet_fams = (ratelimit_blocked_merged()
                                          if (local_rl or FLEET_BRAKE_ENABLED)
                                          else (set(), set(), set()))
        rl_active = local_rl or bool(local_fams) or bool(fleet_fams)
        if local_rl:
            cap = ""  # per-card family filter below, mirroring claim_pass
        # fleet-only brake keeps other capacity caps; filter per-card.
        allowed = _load_gate_classes(cap)
        local_n, remote_n = _cap_counts(st)
        rl_fams = merged if rl_active else set()
        for c in cards:
            cid = c.get("id")
            if not cid or (_act(c)).get("status") != "queued":
                continue
            typ, reason = _claimable(c)
            if not typ:
                verdicts[cid] = {"ok": False, "reason": reason}
                continue
            # verdicts mirror claim_pass's real gate order so /queue's
            # eligible/blocked projection matches what a pass would do:
            # capacity -> class gate -> per-class cap -> blocked_by ->
            # gpu preflight
            ex = claim_executor(c)
            if rl_active and ("*" in rl_fams or _rl_family(ex) in rl_fams):
                fam = _rl_family(ex)
                if fam in fleet_fams and fam not in local_fams:
                    details = _fleet_brake_cache_read().get("families") or {}
                    e = (details.get(fam) or {}) if isinstance(details, dict) else {}
                    by = str((e or {}).get("by") or "?")
                    until = float((e or {}).get("until") or 0)
                    exp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(until)) if until else "?"
                    reason = (f"provider rate-limited ({fam} lane, "
                              f"fleet brake host={by} expires={exp}) — "
                              f"claims held while the cooldown runs")
                else:
                    reason = ratelimit_reason() or (
                        f"provider rate-limited ({fam} lane, "
                        f"fleet brake) — claims held while the "
                        f"cooldown runs")
                verdicts[cid] = {"ok": False, "reason": reason}
                continue
            if allowed is not None and \
                    (not allowed or
                     _claim_gate(typ, ex) not in allowed):
                verdicts[cid] = {"ok": False, "reason": cap}
                continue
            if ex in REMOTE_EXECUTORS:
                if remote_n >= REMOTE_CAP:
                    verdicts[cid] = {"ok": False, "reason":
                                     f"remote executor cap "
                                     f"({remote_n}/{REMOTE_CAP})"}
                    continue
            elif local_n >= CAP:
                verdicts[cid] = {"ok": False, "reason":
                                 f"runner at local cap "
                                 f"({local_n}/{CAP})"}
                continue
            # retry gate mirrors claim_pass position (before blocked_by)
            # so /queue shows a held card's real reason, not 'eligible'
            rg = retry_gate(c)
            if rg:
                verdicts[cid] = {"ok": False, "reason": rg}
                continue
            blocker = by_id.get(
                str(c.get("blocked_by") or "").strip()) or {}
            if c.get("blocked_by") and not blocker_released(blocker):
                verdicts[cid] = {"ok": False,
                                 "reason": f"blocked_by {c['blocked_by']}"}
                continue
            g = gpu_preflight(c)
            verdicts[cid] = {"ok": not g, "reason": g or ""}
        active = [{"id": cid, "unit": v.get("unit", ""),
                   "at": v.get("at", 0),
                   "ex": str(v.get("ex") or "")} for cid, v in st.items()]
        meta = {
            "cap": int(CAP),
            "remote_cap": int(REMOTE_CAP),
            "lanes": {
                "devin": {"ok": Path(DISPATCH).exists()},
                "opencode": {"ok": bool(OPENCODE_LANES and opencode_bin())},
                "antigravity": {
                    "ok": bool(agy_lane_ready()),
                    "enabled": bool(AGY_LANES),
                    "auth": (os.environ.get("AGY_AUTH_MODE") or "api_key").strip()[:24],
                    "model": (os.environ.get("AGY_MODEL") or "gemini-4-hydrogen-high").strip()[:64],
                },
                "claude": {
                    "ok": bool(claude_lane_ready()),
                    "enabled": bool(CLAUDE_LANES),
                    "hold": bool(claude_billing_hold()),
                },
                "nlm_batch": {"ok": bool(NLM_LANES and nlm_available())},
            },
        }
        h = hashlib.sha1(json.dumps(
            {"v": verdicts, "a": sorted(x["id"] for x in active), "m": meta},
            sort_keys=True).encode()).hexdigest()
        last = {}
        try:
            last = json.loads(READY_REPORT.read_text())
        except Exception:
            pass
        if last.get("hash") == h and \
                time.time() - (last.get("at") or 0) < READY_FORCE_S:
            return
        resp = api("/ready",
                   {"host": HOST, "verdicts": verdicts, "active": active,
                    "meta": meta})
        if resp.get("error"):
            print(f"warn: /ready report failed: {resp['error']}")
            return
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        READY_REPORT.write_text(
            json.dumps({"hash": h, "at": time.time()}))
    except Exception as e:
        print(f"warn: verdict_pass failed: {e}")


def _self_pin_ok(src: Path, data: bytes) -> bool:
    """True when the repo copy's bytes match the runner_agent pin in
    scripts/devin/runner-tooling.manifest.json — the same fail-closed
    gate sync-runner-tools.sh applies. Without it the fast path
    propagates whatever the checkout happens to hold: an unpinned tool
    change, a dirty local edit, or a half-landed pin bump — states the
    pin contract (and fleet-health's tool-pin audit) considers invalid.
    2026-11-24: commit 7dc2187b7d changed this file without bumping the
    pin; sync-runner-tools refused installs while _self_update happily
    installed the unpinned build — the two paths disagreed about what
    'current' means."""
    manifest = (src.parents[2] / "scripts" / "devin"
                / "runner-tooling.manifest.json")
    try:
        tools = json.loads(manifest.read_text()).get("tools") or {}
    except Exception:
        return False
    for pin in tools.values():
        if pin.get("source") == "scripts/board/runner-agent.py":
            want = str(pin.get("sha256") or "")
            return bool(want) and \
                hashlib.sha256(data).hexdigest() == want
    return False


def _self_update():
    """~/.local/bin/runner-agent is a deploy SNAPSHOT — chaba-repo-sync
    pulls the repo but the binary never refreshes (OPS-1026: every host
    ran stale code until manual scp, and a stale snapshot claimed OPS-1021
    with a bug already fixed in the repo). When running AS the snapshot,
    install a differing PINNED repo copy if it byte-compiles, then re-exec
    so this pass runs the new code — no restart step, no fleet scp. The
    fleet-level convergence for this and the sibling tools (devin-dispatch
    etc.) is scripts/devin/sync-runner-tools.sh at git-safe-pull's tail —
    this remains the fast path for a running agent, gated by the same
    content pin so the two paths can never disagree about what is
    installable."""
    me = Path(__file__).resolve()
    if me != Path.home() / ".local/bin/runner-agent":
        return                     # repo checkout/dev run — not the snapshot
    src = _self_ref()
    if src is None:
        return
    try:
        # never downgrade: a stale repo checkout (between pushes/pulls)
        # must not overwrite a newer snapshot — the first mn01 deploy
        # did exactly that and removed _self_update itself, deadlocking
        # on old code until manual scp (OPS-1026, 2026-11-02)
        if src.stat().st_mtime <= me.stat().st_mtime:
            return
        data = src.read_bytes()
        if data == me.read_bytes():
            return
        compile(data, str(src), "exec")   # never self-install a broken copy
        if not _self_pin_ok(src, data):
            return            # unpinned/dirty checkout state — the pin
                             # contract refuses it; keep the last pinned
                             # snapshot until the pin lands
        me.write_bytes(data)
    except Exception:
        return                            # keep the known-good snapshot
    os.execv(sys.executable, [sys.executable, str(me)] + sys.argv[1:])


def main() -> int:
    _self_update()
    st = load_state()
    changed = (finish_pass(st) | watchdog_pass(st) | gate_pass(st)
               | reconcile_pass(st) | claim_pass(st) | reverify_pass(st))
    verdict_pass(st)
    wt_sweep_pass()
    # OPS-2527: heartbeat the fleet devin semaphore with the claims
    # actually tracked — refreshes lease TTLs, adopts pre-gate
    # sessions, drops finished ones. Advisory/fail-open.
    devin_lane_presence(st)
    if changed:
        save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
