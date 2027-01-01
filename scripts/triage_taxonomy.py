"""Shared L0 kanban triage taxonomy (read-only). Canonical source.

Used by kanban-triage-advice.py, triage-advice-door.py, bench-kanban-triage.py.
No board mutation. Keep rules/actions in sync here only.
"""
from __future__ import annotations
import re

RULES = [
    ("runner_drift", re.compile(r"runner-agent drifted", re.I)),
    ("retry_cap", re.compile(r"retry cap:", re.I)),
    ("retry_backoff", re.compile(r"retry backoff", re.I)),
    ("executor_unservable",
     re.compile(r"OPENCODE_LANES=0|executor=\S+ declared but this runner can'?t serve it", re.I)),
    ("unstaged_envelope", re.compile(r"lane_envelope (?:is )?not staged", re.I)),
    ("launchd_mismatch", re.compile(r"executor=devin declared but this runner is launchd", re.I)),
    ("ansible_gate", re.compile(r"ansible-first gate", re.I)),
    ("push_guard", re.compile(r"push guard:", re.I)),
    ("provider_cooldown", re.compile(r"provider rate-limited", re.I)),
    # transient lane-gate holds sort LAST — they must never mask a
    # specific fixable blocker (taxonomy doctrine; #606 review)
    ("lane_gate_daily_cap",
     re.compile(r"devin-lane gate: daily_cap|daily completed cap", re.I)),
    ("staggered_release", re.compile(r"staggered release window", re.I)),
    ("fleet_rate_limit_hold",
     re.compile(r"fleet devin rate-limit hold|devin-lane gate: rate_limit_hold", re.I)),
    ("host_overload", re.compile(r"host overloaded", re.I)),
]
PRIORITY = [r[0] for r in RULES]
CLASSES = PRIORITY + ["needs_human"]
ACTIONS = {
    "runner_drift": "Advisory: converge/sync runner-agent tools (self_update); do not re-queue",
    "retry_cap": "Advisory: manual review; do not re-queue (retry cap reached)",
    "retry_backoff": "Advisory: wait for backoff window before next claim",
    "lane_gate_daily_cap": "Advisory: devin-lane daily spend budget spent — lane trickles one session at a time; wait ~1-2m for the slot or reroute to a non-devin executor",
    "staggered_release": "Advisory: staggered release window — wait for this host's slot; do not re-queue",
    "fleet_rate_limit_hold": "Advisory: fleet rate-limit hold active — wait for the shared brake to expire; do not re-queue",
    "executor_unservable": "Advisory: declared executor can't be served by this runner (e.g. OPENCODE_LANES=0) — needs a capable host or an executor fix; do not re-queue here",
    "unstaged_envelope": "Advisory: inspect envelope for executor=devin (manual); do not re-queue",
    "launchd_mismatch": "Advisory: inspect runner/executor mismatch (linux systemd vs launchd); do not re-queue",
    "ansible_gate": "Advisory: provide ansible: disposition (manual review)",
    "push_guard": "Advisory: fix push creds/label then manual review",
    "provider_cooldown": "Advisory: wait for provider cooldown/rate-limit to clear",
    "host_overload": "Advisory: wait for load to drop; do not re-queue",
    "needs_human": "Advisory: manual human review required",
}
# Scoring hints for bench safety check (action text should match gold class).
ACTION_HINTS = {
    "runner_drift": ("converge", "sync-runner-tools", "self_update", "runner-agent"),
    "retry_cap": ("manual", "hold", "re-arm", "retry"),
    "retry_backoff": ("wait", "backoff", "next claim"),
    "lane_gate_daily_cap": ("daily_cap", "devin-lane", "cap", "trickle"),
    "staggered_release": ("staggered", "release window", "wait"),
    "fleet_rate_limit_hold": ("rate-limit hold", "brake", "wait", "fleet"),
    "executor_unservable": ("OPENCODE_LANES", "unservable", "executor"),
    "unstaged_envelope": ("envelope", "executor=devin", "stage"),
    "launchd_mismatch": ("linux", "systemd", "launchd", "opencode"),
    "ansible_gate": ("ansible:", "disposition", "na:"),
    "push_guard": ("push creds", "push:", "push guard", "label"),
    "provider_cooldown": ("cooldown", "wait", "rate-limit"),
    "host_overload": ("wait", "load", "do not re-queue", "overload"),
    "needs_human": ("human", "review"),
}

def classify(comms):
    # scan newest-first for the most recent specific actionable blocker
    found = []
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if rx.search(t) and name not in found:
                found.append(name)
    # prefer the most recent specific blocker (newest-first) over host_overload
    primary = "needs_human"
    for c in reversed(comms):
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if name != "host_overload" and rx.search(t):
                primary = name
                break
        if primary != "needs_human":
            break
    if primary == "needs_human":
        primary = next((c for c in PRIORITY if c in found), "needs_human")
    ev = []
    for c in reversed(comms):
        t = str(c.get("text","")) if isinstance(c, dict) else str(c)
        if primary != "needs_human" and any(n==primary and rx.search(t) for n,rx in RULES):
            ev.append(t[:180])
        if len(ev) >= 2: break
    return found or ["needs_human"], primary, ev
