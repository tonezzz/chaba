#!/usr/bin/env python3
"""merge-sweep — land stranded dispatch branches + flag zombie tasks.

Runs on tony-dell from merge-sweep.timer (~15min). The dispatch
close-out (dispatch_repos.close_out via kanban-dispatch / runner-agent)
merges session branches at session end — but only when the runner can
reach GitHub. Repos pin a GitHub-only SSH key (core.sshCommand), so a
runner without that credential pushes nothing and the branch strands on
the remote host (the 2026-10-08 pattern: six manual fetch-over-ssh
salvages in one night). This sweep is the remedy half of the merge
guard: it closes the loop the guard only detects.

For each card in doing/review with action.type=dispatch:

  1. resolve the session — action.task_id, else claim.session, else the
     'started devin-task-<id>' comms line, else the runner's
     runner-agent state.json
  2. locate the worktree on the recorded runner — meta.json pattern
     ($DISPATCH_DIR/tasks/<id>/meta.json on the runner host), with the
     dispatch-wt-<id> / dispatch/<id> fallbacks dispatch_repos uses
  3. verify the runner's worktree HEAD is clean — a dirty worktree is
     flagged in comms once, never auto-committed from here (checkpointing
     is the runner's close-out job)
  4. fetch the head into the served checkout:
       git -c core.sshCommand=ssh fetch <runner>:<worktree> HEAD
     (the -c override is required — the repo's configured sshCommand is
     a GitHub-only key that cannot reach tailnet hosts). Fallbacks when
     the runner's session/worktree is unreachable (card
     runner-push-cred-gap): the session branch on origin itself (the
     runner pushed the branch but died before the merge push), then a
     relayed git bundle in $DISPATCH_DIR/patch-inbox/<cid>-<head>.bundle
     — the close-out patch-relay a no-push-creds runner POSTs via
     board-api; bundle shas are preserved so ancestry/GC are unchanged
  5. merge into the served checkout's repo — dispatch_repos.merge_state
     vs origin/<default>, then --no-ff in a throwaway detached worktree
     of the served repo and push HEAD:<base> (same shape as
     close_out: the served working tree is never touched; its normal
     safe-pull path converges it). CONFLICT POLICY = stop-and-report:
     ANY conflicted path aborts and posts a card request naming the
     files. Unlike close_out this sweep never silently resolves either
     side — the branch may carry state a human already reviewed. A clean
     merge still holds when the branch adds gitignored-dir shadow paths
     (symlinks, or files ignored only as directories — the 2026-10-10
     .venv incident): merge_strict flags them pre-push; sweep_card posts
     comms and stamps action.sweep.shadow_blocked keyed to the head sha
     so a fixed branch re-checks but a flagged head doesn't re-merge
     every pass.
  6. verified gate before any verified stamp (2026-10-09 nest-mgr
     incident — the unit died 1s in, produced nothing, and was stamped
     verified anyway): verified=True requires (a) the devin-task unit
     exited 0 per the best surviving evidence (task-dir exit_code >
     meta.result > unit/journal > card finish report), (b) the branch
     changed files vs base, carries dispatch-outcome-<tid>.md, or the
     session declared 'no-op: <reason>' in card comms, and
     (c) the card's auto_done_when checks pass (a self verified_true
     counts the a+b verdict; anything else failing defers the stamp to
     kanban-act — the work still merges), and (d) the head is PROVABLY
     on origin — ancestor of the just-fetched base ref or the session
     branch ref at head via ls-remote (runner-push-cred-gap: a head that
     only exists on the runner is stranded, not delivered — the
     ADA-0673 done+verified-on-nothing stamp). A provable failure — no
     deliverable, or a nonzero unit exit on unmerged work — marks the
     attempt failed and requeues on kanban-dispatch's retry path.
     Undecidable states hold in review with a comms flag.
     Zero-commit deliveries (exit=0, branch head is an old base
     commit, no outcome doc, no 'no-op:' declaration) are classified
     ZERO_COMMIT separately from real failures
     (ops-dispatch-zero-commit-retry): they auto-retry under the
     attempt cap with a 'zero-commit retry n/N' comm, count a
     consecutive streak in action.sweep.zero_commit_streak, and park
     failed with an investigation comm + fleet-vitals cross-check at
     the streak cap or attempt cap — and never auto-retry when the
     probe leaves uncommitted-salvage doubt (dirty worktree whose
     status was unreadable).
  7. verified cards drain themselves (card kanban-review-auto-close —
     Tony: "if it passes the standard, close it automatically"): the
     verified stamp also flips action.status->done and, unless the
     card is human-gated (review_kind decide/triage, an open request,
     an unanswered ask, or a fresh answered apply-type ask with no
     observed execution — the approved-apply hold, KNB-2689 — the
     same contract kanban-act enforces plus the merge-sweep-only
     apply gate),
     column->done with an auto_close record. Human-gated verified
     cards surface in review with a comms note. Cards verified by
     ANY writer (this stamp, close_out, a previous pass) get the
     same drain — the early-skip and the already-merged path both
     route through it, so stragglers verified before this lane
     existed close too. Spec-coverage gate
     (dispatch-closeout-spec-coverage-gate, OPS-2660): before any
     verified card closes, close_hold_reason also reads the session's
     dispatch-outcome-<tid>.md off origin/<base> — a declared
     spec_coverage block with not-done/partial items holds the card
     in review naming the remainder (and auto-cards '<cid>-spec-gap'
     once), and a multi-deliverable spec (PHASE n markers / section
     headers) with undeclared or missing coverage holds the same
     way. Spec-gap follow-ups carry a chain-wide budget
     (merge-sweep-spec-gap-chain-budget): ancestry is read from each
     child's REMAINDER-of spec pointer + carried spec-gap-chain
     marker, a run of SPEC_GAP_SAME_RUN identical uncovered-set
     reports or SPEC_GAP_MAX_DEPTH generations exhausts auto-carding
     behind a board request. kanban-act's gate_hold_reason applies
     the identical check so the t2 auto-close can't bypass it.
  8. worktree GC (card dispatch-worktree-gc): after a successful
     merge+push — and whenever the fetched head proves already inside
     origin/<base> — the runner's session worktree+branch are removed
     over ssh (REMOTE_GC_PROBE), only when the tree is clean and every
     commit it holds is inside the merged sha. Dirty trees and
     unmerged state are never touched; one comms line records what was
     removed. devin-dispatch-prune.sh stays the weekly backstop for
     anything this misses (unreachable runner, card already out of
     scope). KANBAN_WTGC=0 disables.

Closed cards are out of scope (card merge-sweep-resurrects-closed-
cards, the 2026-10-26 nest-node-hardware incident): terminal columns
are skipped outright even when action.status regressed to running, a
verified card with a gone session re-runs the close decision instead
of drawing stale_running/session_gone noise, and a recorded
human/lifecycle reopen marker suppresses that re-drain — the sweep
only repairs UNMARKED regressions. Bookkeeping stamps never bump
`updated` and refuse terminal cards under the lock — under
card-union's newer-updated scalar rule a stamped stale file would
otherwise crown its resurrected workflow fields.

Zombie lane: devin-task-* units on dell + the recorded runners +
MERGE_SWEEP_HOSTS running > ZOMBIE_AGE_H (6h) with no activity >
ZOMBIE_IDLE_MIN (60min) get one card comms flag — never auto-killed
(the 32h cue-fit case). 'Activity' = newest mtime among the unit's
cgroup processes' devin_*.log files and the task dir; transcript.json
only exists at exit, so mtime-based liveness is the only signal.

Single-writer safety: card reads hit the served checkout's card dir;
comms/requests go through board-api when reachable (notify + render),
else direct YAML under /tmp/board-api.lock; all other card mutations
(stamps) are locked YAML writes — and every locked_edit write is
committed immediately, pathspec-scoped, while still holding the board
flock (_commit_card_file). That is the merge-sweep half of board-api's
commit queue: a dirty card file used to sit uncommitted until
kanban-commit's ~15min tick, and a git-safe-pull autostash/pop inside
that window silently ate verified stamps (the 2026-12-07 OPS-1898-class
losses this card exists for). Committing under the same flock the pull
phase needs makes write+commit atomic against the autostash; a failed
commit just leaves the file dirty — kanban-commit remains the backstop.
Git merges only ever happen inside the per-repo served checkout map
(MERGE_SWEEP_TARGETS) — chaba -> ~/CascadeProjects/chaba-tony-dell,
ada-voice -> ~/CascadeProjects/ada-voice, anything else -> its
repos.conf path.

Origin reconcile (card dispatch-merge-reconcile, the 2026-12-13
OPS-2291 strand): after the per-card lane, sweep_stranded_branches
scans origin dispatch/* refs directly — unmerged heads that map to an
in-scope card (task-id suffix or comms mention) go through the same
_merge_head lane, so a pushed-but-unmerged branch can't strand when
the session-identity chain (task_id -> probe -> repo) is broken.
done+verified dispatch cards get the merge-only _merge_verified_strand
lane (card ada-voice-stranded-dispatch-branch-5055f33 — a card can
auto-close before the pass maps its branch). The same pass also
consumes patch-relay bundles per sidecar repo (_inbox_bundle_refs +
_reconcile_relay_bundle): a runner that can't push relays its head
through board-api, and a bundle for a repo other than the card's
resolved repo would otherwise never land (the 2026-12-26 ada-voice
data-size/connection fix sat in patch-inbox ~48h).

Env: CHABA_REPO (cards checkout), MERGE_SWEEP_TARGETS
("chaba=/p,ada-voice=/q"), MERGE_SWEEP_HOSTS ("tony-omen,mn01"),
BOARD_API, ZOMBIE_AGE_H, ZOMBIE_IDLE_MIN, MERGE_SWEEP_COMMIT (=0 disables
the per-write commit queue), MERGE_SWEEP_TMP_STALE_S (startup aging
sweep for leaked merge-sweep-* tempdirs, default 7200).
Usage: merge-sweep.py [--dry-run]
"""
from __future__ import annotations

import fcntl
import importlib.util
import json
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


def _claim(card: dict) -> dict:
    c = card.get("claim")
    return c if isinstance(c, dict) else {}


def _ensure_claim(card: dict) -> dict:
    c = _claim(card)
    if c is not card.get("claim"):
        card["claim"] = c
    return c

import atexit
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io
import dispatch_repos as dr
import verify_contract as vc
try:
    import waiting_cards as wc
except Exception:
    wc = None   # verdict notify degrades to comms-only

HOST = os.uname().nodename
LOCK = Path("/tmp/board-api.lock")
API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
TZ = timezone(timedelta(hours=7))

SCRIPT_REPO = Path(__file__).resolve().parents[2]
CHABA_REPO = Path(os.environ["CHABA_REPO"]).expanduser() \
    if os.environ.get("CHABA_REPO") else (
        Path.home() / "CascadeProjects/chaba-tony-dell"
        if (Path.home() / "CascadeProjects/chaba-tony-dell").is_dir()
        else SCRIPT_REPO)
CARD_DIR = CHABA_REPO / "docs" / "ssot" / "kanban" / "cards"
RENDER = CHABA_REPO / "scripts" / "render-board.py"

# repo name -> the checkout merges land in. chaba's served tree carries
# the live board state, so merges run in a detached worktree of it and
# push to origin — the working tree converges via kanban-commit's
# safe-pull instead of being merged under its feet.
SERVED = {"chaba": "~/CascadeProjects/chaba-tony-dell",
          "ada-voice": "~/CascadeProjects/ada-voice"}
for pair in os.environ.get("MERGE_SWEEP_TARGETS", "").split(","):
    if "=" in pair:
        k, v = pair.split("=", 1)
        SERVED[k.strip()] = v.strip()

# Hosts probed for zombies in addition to the local host and runners
# recorded on cards (the dispatch lanes — card dispatch-merge-sweep).
SWEEP_HOSTS = [h.strip() for h in os.environ.get(
    "MERGE_SWEEP_HOSTS",
    os.environ.get("BOARD_REMOTE_DISPATCH_HOSTS",
                   "tony-omen,mn01")).split(",") if h.strip()]

ZOMBIE_AGE_S = float(os.environ.get("ZOMBIE_AGE_H", "6")) * 3600
ZOMBIE_IDLE_S = float(os.environ.get("ZOMBIE_IDLE_MIN", "60")) * 60

# spec-gap chain budget (card merge-sweep-spec-gap-chain-budget — the
# PR #394 review thread "Unbounded dispatches for unchanged spec gaps"):
# every auto-carded '<cid>-spec-gap' child starts a FRESH dispatch
# budget, so a follow-up that re-reports the same uncovered items
# spawns the next generation forever (the ops-report-distill-*
# spec-gap chains, the mddb-embed-throughput 4-gen 'Verify: 24h' loop).
# SPEC_GAP_SAME_RUN bounds consecutive identical uncovered-set reports
# chain-wide; SPEC_GAP_MAX_DEPTH bounds total generations as a
# backstop for sig-alternating chains. Exhaustion holds the card in
# review behind a board request — never a silent suppress.
SPEC_GAP_SAME_RUN = int(os.environ.get(
    "MERGE_SWEEP_SPEC_GAP_SAME_RUN", "3"))
SPEC_GAP_MAX_DEPTH = int(os.environ.get(
    "MERGE_SWEEP_SPEC_GAP_MAX_DEPTH", "8"))
_SPEC_GAP_WALK_MAX = 32
# devin-dispatch tids look like 20261026-173617-<slug>; runner-agent's
# OpenCode lanes name them <card-id>-<epoch> (e.g.
# devnest-fl-pilot-report-1793011692) — accept either or a held opencode
# merge can never resolve its session once finish_pass consumed
# state.json (the 2026-10-26 devnest-fl-pilot-report stranded branch).
# Canonical copy lives in dispatch_repos (shared with board-api session
# delivery + render-board's mirror — board-api-session-delivery-task-id).
TASK_ID_RE = dr.TASK_ID_RE

# Terminal columns — the sweep never rewrites workflow fields on a card
# that already closed (the 2026-10-26 nest-node-hardware resurrection:
# a card-union/stale-write regression made a verified+auto_closed card
# read doing+running again, and the stale-session pass re-stamped it,
# crowning the stale scalars with a fresh `updated`). 'done' is the only
# terminal column in the schema; 'verified'/'parked' ride along for
# forward-compat.
TERMINAL_COLUMNS = frozenset({"done", "verified", "parked"})


def terminal(card: dict) -> bool:
    return str(card.get("column") or "") in TERMINAL_COLUMNS


# Close/reopen markers for drain_verified's regression guard: a verified
# card found in an open column is re-closed ONLY when no deliberate
# reopen is recorded — a human 'moved done ->' or the lifecycle guard's
# '[lifecycle] bounced done->' means a person/guard owns the workflow
# fields now. Union-merge resurrections and stale whole-card writes
# leave no such comms, so an unmarked regression is safe to re-drain.
_CLOSE_RE = re.compile(r"auto-closed|->\s*done\b")
_REOPEN_RE = re.compile(r"moved done\b|bounced done\b|reopen", re.I)


def reopened_after_close(card: dict) -> bool:
    """True when comms record a deliberate reopen after the card's last
    close — auto_close.at, else the newest close-shaped comms line."""
    since = str((card.get("auto_close") or {}).get("at") or "")
    comms = [m for m in (card.get("comms") or []) if isinstance(m, dict)]
    if not since:
        for m in reversed(comms):
            if _CLOSE_RE.search(str(m.get("text") or "")):
                since = str(m.get("at") or "")
                break
    if not since:
        return False  # never closed — an open column is normal flow
    for m in comms:
        if str(m.get("at") or "") < since:
            continue
        if _REOPEN_RE.search(str(m.get("text") or "")):
            return True
    return False


def now() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M")


def sh(cmd: list, timeout: int = 60,
       stdin: str = "") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, input=stdin or None)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


# ------------------------------------------------------- runner probes
# Runs on the runner host via `ssh <host> python3 - <task_id>` — returns
# meta.json, worktree presence/dirtiness/head, the repo root (from the
# worktree's git-common-dir, else the runner's own repos.conf scanned
# for the branch), and the fetch spec (<path>, <ref>) for this host's
# repo clone. Prints one JSON object.
REMOTE_SESSION_PROBE = r'''
import json, os, re, subprocess, sys
from pathlib import Path
tid = sys.argv[1]
home = Path.home()
tdir = home / ".local/share/devin-dispatch/tasks" / tid
meta = {}
try:
    meta = json.loads((tdir / "meta.json").read_text())
except Exception:
    pass

def g(cwd, *a):
    r = subprocess.run(["git", "-C", str(cwd), *a],
                       capture_output=True, text=True, timeout=30)
    return r.returncode, (r.stdout or "").strip()

out = {"meta": meta, "task_dir": tdir.is_dir()}
branch = meta.get("branch") or f"dispatch/{tid}"
out["branch"] = branch
# name -> checkout path on THIS host (builtin table + repos.conf):
# maps a resolved repo_root back to a repo name when meta.json is
# gone or never carried 'repo' (card
# merge-sweep-repo-field-unknown-no-land).
table = {"chaba": str(home / "CascadeProjects/chaba"),
         "ada-voice": str(home / "CascadeProjects/ada-voice"),
         "sunsynk-card":
             str(home / "CascadeProjects/sunsynk-power-flow-card"),
         "mddb-fork": str(home / "CascadeProjects/mddb-fork"),
         "gods-eye-view": str(home / "gods-eye-view")}
conf = home / ".local/share/devin-dispatch/repos.conf"
if conf.exists():
    for ln in conf.read_text().splitlines():
        ln = ln.split("#", 1)[0].strip()
        if ln:
            p = ln.split()
            table[p[0]] = str(Path(p[1]).expanduser())
wt = Path(meta.get("worktree") or home / f"CascadeProjects/dispatch-wt-{tid}")
out["worktree"] = str(wt)
out["wt_exists"] = wt.is_dir()
if out["wt_exists"]:
    rc, s = g(wt, "status", "--porcelain=v1")
    out["dirty"] = (None if rc else
                    sum(1 for l in s.splitlines() if l.strip()))
    rc, s = g(wt, "rev-parse", "HEAD")
    out["head"] = s or None
    rc, s = g(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
    out["repo_root"] = str(Path(s).parent) if rc == 0 and s else None
    out["fetch_path"], out["fetch_ref"] = str(wt), "HEAD"
hit_name = ""
if not out.get("repo_root"):
    # worktree pruned — the session branch may still live in the
    # runner's repo clone; resolve via its own dispatch repos.conf.
    cands = ([table.get(meta.get("repo") or "")] +
             [v for v in table.values()])
    for c in cands:
        if c and Path(c).is_dir():
            rc, s = g(c, "rev-parse", "--verify", "--quiet",
                      f"refs/heads/{branch}")
            if rc == 0 and s:
                out.update(repo_root=c, head=s, fetch_path=c,
                           fetch_ref=f"refs/heads/{branch}")
                hit_name = next(
                    (nm for nm, p in table.items()
                     if os.path.realpath(p) == os.path.realpath(c)), "")
                break
out["repo_name"] = meta.get("repo") or hit_name or ""
if not out["repo_name"] and out.get("repo_root"):
    rr = os.path.realpath(out["repo_root"])
    for nm, p in table.items():
        if os.path.realpath(p) == rr:
            out["repo_name"] = nm
            break
# exit evidence for the verified gate: the dispatch wrapper's exit_code
# survives systemd --collect GC; the unit's Result only exists while it
# is still loaded; journal Succeeded/Failed lines outlive both.
try:
    ecp = tdir / "exit_code"
    out["exit_code"] = ecp.read_text().strip() if ecp.is_file() else None
    # exit_code mtime ~ the finish moment — duration evidence for the
    # zero-commit capability re-route even before the watch stamps
    # meta.finished_at (ops-executor-capability-floor).
    out["exit_mtime"] = ecp.stat().st_mtime if ecp.is_file() else None
except Exception:
    out["exit_code"] = None
    out["exit_mtime"] = None
# session-size evidence for the same re-route: usage.json token fields
# (opencode input/output, kk_mac ollama eval counts) and the devin
# transcript's final_metrics.
try:
    out["usage"] = json.loads((tdir / "usage.json").read_text())
except Exception:
    out["usage"] = {}
# profile-run closeout evidence (ops-merge-gate-gitignored-artifact):
# executor=opencode:profile-run's deliverable is the verified artifact
# under the gitignored evals/ run dir plus its taskdir copies — the
# session branch legitimately carries zero commits, so the verified
# gate reads these taskdir files instead of a diff. Written by
# runner-agent's finish_profile_dispatch only after the held-out
# verifier re-passes and the artifact sha256 is recorded.
try:
    _pv = json.loads((tdir / "profile-verified.json").read_text())
    out["profile_verified"] = _pv if isinstance(_pv, dict) else None
except Exception:
    out["profile_verified"] = None
out["artifact_out"] = (tdir / "artifact.out").is_file()
try:
    _tj = json.loads((tdir / "transcript.json").read_text())
    _fm = _tj.get("final_metrics") or {}
    out["transcript"] = {
        k: _fm.get(k) for k in
        ("total_prompt_tokens", "total_cached_tokens",
         "total_completion_tokens")}
except Exception:
    out["transcript"] = {}
try:
    r = subprocess.run(["systemctl", "--user", "show",
                        f"devin-task-{tid}.service",
                        "-p", "ExecMainStatus", "-p", "Result",
                        "-p", "LoadState"],
                       capture_output=True, text=True, timeout=15)
    kv = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    # NB: show on a never-loaded unit prints defaults
    # (Result=success/ExecMainStatus=0) — only LoadState=loaded is real.
    out["unit"] = {"exec": kv.get("ExecMainStatus", ""),
                   "result": kv.get("Result", ""),
                   "load": kv.get("LoadState", "")}
except Exception:
    out["unit"] = {}
if out["exit_code"] is None and not out["unit"].get("result"):
    try:
        j = subprocess.run(["journalctl", "--user-unit",
                            f"devin-task-{tid}.service", "--no-pager",
                            "-o", "cat"],
                           capture_output=True, text=True, timeout=20)
        hits = re.findall(r"Succeeded\.|Failed with result '[a-z-]+'",
                          j.stdout or "")
        if hits:
            out["journal_result"] = ("success" if hits[-1] == "Succeeded."
                                     else hits[-1].split("'")[1])
    except Exception:
        pass
print(json.dumps(out))
'''

# Runs on a host via `ssh <host> python3 -` — one JSON list of every
# active devin-task-* unit: {task, unit, age_s, idle_s}. idle_s is the
# newest mtime among the unit's cgroup processes' devin_<ts>_<pid>.log
# files (the `devin acp` child logs continuously while a session is
# alive) and anything in the task dir; falls back to unit start.
REMOTE_ZOMBIE_PROBE = r'''
import json, re, subprocess, time
from pathlib import Path
r = subprocess.run(
    ["systemctl", "--user", "list-units", "devin-task-*.service",
     "--state=active,activating", "--no-legend", "--plain"],
    capture_output=True, text=True, timeout=15)
units = [l.split()[0] for l in r.stdout.splitlines() if l.strip()]
logs = Path.home() / ".local/share/devin/cli/logs"
now = time.time()
out = []
for u in units:
    tid = u[len("devin-task-"):-len(".service")]
    base = re.sub(r"-fu\d+$", "", tid)
    q = subprocess.run(
        ["systemctl", "--user", "show", u,
         "-p", "ActiveEnterTimestampUSec", "-p", "ControlGroup",
         "--value"], capture_output=True, text=True, timeout=15)
    vals = q.stdout.split()
    start = int(vals[0]) / 1e6 if vals and vals[0].isdigit() else now
    latest = 0.0
    cg = vals[1] if len(vals) > 1 else ""
    try:
        pids = [int(x) for x in (Path("/sys/fs/cgroup") / cg.lstrip("/")
                                 / "cgroup.procs").read_text().split()]
    except Exception:
        pids = []
    for p in pids:
        for lf in logs.glob(f"devin_*_{p}.log"):
            try:
                latest = max(latest, lf.stat().st_mtime)
            except OSError:
                pass
    td = Path.home() / ".local/share/devin-dispatch/tasks" / base
    if td.is_dir():
        for f in td.iterdir():
            try:
                latest = max(latest, f.stat().st_mtime)
            except OSError:
                pass
    out.append({"task": base, "unit": u,
                "age_s": round(now - start),
                "idle_s": round(now - (latest or start))})
print(json.dumps(out))
'''

# Runs on the runner via `ssh <host> python3 - <worktree> <branch>
# <head> <tid>` after this host landed <head> into origin/<base> — the
# runner-side half of dispatch_repos.gc_worktree for a tree this host
# can't reach locally (card dispatch-worktree-gc). Removes the session
# worktree + dispatch branch ONLY when the tree is clean and every
# commit it points at is inside <head> — the sha this host just merged
# and pushed, so removal can never strand work. Guards mirror
# devin-dispatch-prune.sh: no --force, dirty/locked trees fail git's own
# removal, -d then ancestry-gated -D for the branch, and an active
# devin-task-<tid>* unit keeps everything. Prints one JSON object.
REMOTE_GC_PROBE = r'''
import json, subprocess, sys
from pathlib import Path
wt_s, branch, head, tid = sys.argv[1:5]
out = {"removed": []}
wt = Path(wt_s)

def g(cwd, *a):
    r = subprocess.run(["git", "-C", str(cwd), *a],
                       capture_output=True, text=True, timeout=30)
    return r.returncode, (r.stdout or r.stderr or "").strip()

if not wt.is_dir():
    out["skipped"] = "worktree gone"
else:
    rc, s = g(wt, "status", "--porcelain=v1")
    if rc != 0:
        out["skipped"] = "status unreadable"
    elif s.strip():
        out["skipped"] = ("dirty — %d uncommitted file(s)"
                          % len(s.splitlines()))
    else:
        rc, whe = g(wt, "rev-parse", "HEAD")
        act = ""
        if tid:
            r = subprocess.run(
                ["systemctl", "--user", "list-units",
                 "devin-task-%s*" % tid, "--state=active,activating",
                 "--no-legend", "--plain"],
                capture_output=True, text=True, timeout=15)
            act = (r.stdout or "").strip()
        if not whe:
            out["skipped"] = "no HEAD"
        elif g(wt, "merge-base", "--is-ancestor", whe, head)[0] != 0:
            out["skipped"] = "commits on top of the merged head"
        elif act:
            out["skipped"] = "devin-task-%s* still active" % tid
        else:
            rc, root = g(wt, "rev-parse", "--path-format=absolute",
                         "--git-common-dir")
            root = str(Path(root).parent) if rc == 0 and root else ""
            if not root:
                out["skipped"] = "no repo root"
            else:
                rc, err = g(root, "worktree", "remove", str(wt))
                if rc != 0:
                    out["error"] = "worktree remove: %s" % err[:160]
                else:
                    out["removed"].append("worktree %s" % wt)
                    if branch:
                        rc, _ = g(root, "branch", "-d", branch)
                        if rc != 0 and g(
                                root, "merge-base", "--is-ancestor",
                                branch, head)[0] == 0:
                            rc, _ = g(root, "branch", "-D", branch)
                        if rc == 0:
                            out["removed"].append("branch %s" % branch)
                        else:
                            out["kept_branch"] = branch
                    g(root, "worktree", "prune")
print(json.dumps(out))
'''


def _py(script: str, *argv: str) -> dict | list | None:
    # `python3 -` reads the program from stdin — pass the script
    r = sh([sys.executable, "-", *argv], timeout=60, stdin=script)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def runner_probe(host: str, script: str, *argv: str):
    """Run a probe script on a runner; None on unreachable/failed.
    The script travels over ssh's stdin into `python3 -`."""
    if not host or host == HOST:
        return _py(script, *argv)
    r = sh(["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
            host, "python3", "-", *argv], timeout=60, stdin=script)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def _local_exit_evidence(tid: str, out: dict) -> None:
    """Same exit evidence the REMOTE_SESSION_PROBE collects, for a task
    on this host: task-dir exit_code (survives --collect GC), live unit
    Result, journal Succeeded/Failed lines — plus the session-size
    fields (exit_mtime, usage, transcript metrics) the zero-commit
    capability re-route reads."""
    tdir = dr.dispatch_dir() / "tasks" / tid
    try:
        ecp = tdir / "exit_code"
        out["exit_code"] = ecp.read_text().strip() \
            if ecp.is_file() else None
        out["exit_mtime"] = ecp.stat().st_mtime \
            if ecp.is_file() else None
    except Exception:
        out["exit_code"] = None
        out["exit_mtime"] = None
    try:
        out["usage"] = json.loads((tdir / "usage.json").read_text())
    except Exception:
        out["usage"] = {}
    # same profile-run closeout evidence the REMOTE_SESSION_PROBE
    # collects (ops-merge-gate-gitignored-artifact)
    try:
        pv = json.loads((tdir / "profile-verified.json").read_text())
        out["profile_verified"] = pv if isinstance(pv, dict) else None
    except Exception:
        out["profile_verified"] = None
    out["artifact_out"] = (tdir / "artifact.out").is_file()
    try:
        tj = json.loads((tdir / "transcript.json").read_text())
        fm = tj.get("final_metrics") or {}
        out["transcript"] = {
            k: fm.get(k) for k in
            ("total_prompt_tokens", "total_cached_tokens",
             "total_completion_tokens")}
    except Exception:
        out["transcript"] = {}
    r = sh(["systemctl", "--user", "show", f"devin-task-{tid}.service",
            "-p", "ExecMainStatus", "-p", "Result", "-p", "LoadState"],
           timeout=15)
    kv = dict(l.split("=", 1) for l in (r.stdout or "").splitlines()
              if "=" in l)
    out["unit"] = {"exec": kv.get("ExecMainStatus", ""),
                   "result": kv.get("Result", ""),
                   "load": kv.get("LoadState", "")}
    if out["exit_code"] is None and not out["unit"]["result"]:
        j = sh(["journalctl", "--user-unit", f"devin-task-{tid}.service",
                "--no-pager", "-o", "cat"], timeout=20)
        hits = re.findall(r"Succeeded\.|Failed with result '[a-z-]+'",
                          j.stdout or "")
        if hits:
            out["journal_result"] = (
                "success" if hits[-1] == "Succeeded."
                else hits[-1].split("'")[1])


def session_probe(host: str, tid: str) -> dict:
    """meta.json + worktree state on the runner (local when host==HOST)."""
    if not host or host == HOST:
        # local: dispatch_repos already resolves meta/worktree/head
        meta = dr.task_meta(tid)
        wt = Path(meta.get("worktree") or
                  Path.home() / f"CascadeProjects/dispatch-wt-{tid}")
        out = {"meta": meta, "task_dir": True,
                   "branch": meta.get("branch") or f"dispatch/{tid}",
                   "worktree": str(wt), "wt_exists": wt.is_dir()}
        if out["wt_exists"]:
            out["dirty"] = dr.dirty_count(wt)
            out["head"] = dr._rev_parse(wt, "HEAD") or None
            root = dr._repo_root(wt)
            out["repo_root"] = str(root) if root else None
            out["fetch_path"], out["fetch_ref"] = str(wt), "HEAD"
        hit_name = ""
        if not out.get("repo_root"):
            # worktree gone — the branch may live in a whitelisted repo
            for nm, ent in dr.repos().items():
                p = ent["path"]
                if p.is_dir() and dr._rev_parse(
                        p, f"refs/heads/{out['branch']}"):
                    out.update(repo_root=str(p),
                               head=dr._rev_parse(p, out["branch"]),
                               fetch_path=str(p),
                               fetch_ref=f"refs/heads/{out['branch']}")
                    hit_name = nm
                    break
        # repo name for the served-checkout lookup: meta.repo wins;
        # otherwise map repo_root back through the dispatch repos table
        # so a meta-less session still names its repo
        # (merge-sweep-repo-field-unknown-no-land)
        out["repo_name"] = meta.get("repo") or hit_name or ""
        if not out["repo_name"] and out.get("repo_root"):
            rr = os.path.realpath(out["repo_root"])
            for nm, ent in dr.repos().items():
                if os.path.realpath(str(ent["path"])) == rr:
                    out["repo_name"] = nm
                    break
        _local_exit_evidence(tid, out)
        return out
    res = runner_probe(host, REMOTE_SESSION_PROBE, tid)
    return res if isinstance(res, dict) else {}


def zombie_probe(host: str) -> list:
    """[{task, unit, age_s, idle_s}] of active devin-task units on host."""
    res = runner_probe(host, REMOTE_ZOMBIE_PROBE)
    return res if isinstance(res, list) else []


def runner_task_ids(host: str) -> dict:
    """card_id -> task_id from the runner's runner-agent state.json.
    Canonical impl: dispatch_repos.runner_task_ids (host validated
    before it becomes an ssh argv element)."""
    return dr.runner_task_ids(host, self_host=HOST)


# ----------------------------------------------------------- card i/o
def load_card(path: Path) -> dict:
    try:
        card = yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}
    card.setdefault("id", path.stem)
    return card


def api_post(path: str, body: dict) -> dict:
    try:
        req = urllib.request.Request(
            API + path, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        # board-api answers 4xx/5xx with {"error": "<why>"} — surface the
        # body's message: callers dedupe on it ('card <id> already
        # exists'), and the bare 'HTTP Error 400' string hid exactly
        # that, so merge-sweep's spec-gap auto-card retried a
        # self-colliding POST every pass (2026-12-22 -spe spam loop)
        try:
            payload = json.loads(e.read() or b"{}")
            msg = payload.get("error") if isinstance(payload, dict) \
                else None
            if msg:
                return {"error": f"HTTP {e.code}: {msg}"}
        except Exception:
            pass
        return {"error": f"{type(e).__name__}: {e}"}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------- commit queue
# merge-sweep-writes-uncommitted-autostash-eats: a locked_edit write
# used to sit dirty in the served checkout until kanban-commit's ~15min
# tick — and a git-safe-pull autostash/pop inside that window resolved
# contested card paths to HEAD, silently dropping verified stamps (4
# cards lost 2026-12-07). board-api carries a post-lock commit worker;
# the sweep is a batch process, so it commits each write itself —
# synchronously, INSIDE the board flock locked_edit already holds, which
# makes write+commit atomic against the pull phase (the pull needs the
# same flock before it may autostash). A failed commit just leaves the
# file dirty — kanban-commit remains the backstop, never worse than the
# old behavior. MERGE_SWEEP_COMMIT=0 restores sweep-only commits.
COMMIT_RETRY_S = float(os.environ.get("MERGE_SWEEP_COMMIT_RETRY_S", "0.4"))
COMMIT_MAX_TRIES = int(os.environ.get("MERGE_SWEEP_COMMIT_TRIES", "3"))
_commit_ctx_cache = {}   # str(CARD_DIR) -> (toplevel|None, role|None)


def _commit_ctx() -> tuple:
    """(repo toplevel, chaba-role) for CARD_DIR's checkout, or
    (None, None) when the card dir isn't inside a git worktree (test
    fixtures, tmp dirs). Cached per CARD_DIR — tests rebind the module
    constant between cases."""
    key = str(CARD_DIR)
    if key not in _commit_ctx_cache:
        top = role = None
        r = sh(["git", "-C", str(CARD_DIR), "rev-parse",
                "--show-toplevel"], timeout=15)
        if r.returncode == 0 and r.stdout.strip():
            cand = Path(r.stdout.strip())
            if cand.is_dir():
                top = cand
                role = checkout_role(top) or None
        _commit_ctx_cache[key] = (top, role)
    return _commit_ctx_cache[key]


def _commit_card_file(p: Path, cid: str) -> None:
    """Best-effort pathspec commit of a just-written card file — called
    from locked_edit while the board flock is still held. Never raises:
    the YAML write already landed, and a dirty leftover is exactly the
    pre-fix state kanban-commit sweeps."""
    if os.environ.get("MERGE_SWEEP_COMMIT", "1") == "0":
        return
    try:
        top, role = _commit_ctx()
        if top is None:
            return
        if role in ("exec", "readonly"):
            # non-writer checkout — main() refuses these anyway; the
            # --no-verify commit below would bypass the pre-commit
            # role guard, so don't even try
            return
        try:
            rel = os.path.relpath(
                os.path.realpath(p), os.path.realpath(top))
        except (OSError, ValueError):
            return
        if rel == ".." or rel.startswith("../"):
            return
        for attempt in range(COMMIT_MAX_TRIES):
            add = sh(["git", "-C", str(top), "add", "--", rel],
                     timeout=15)
            if add.returncode != 0:
                # index.lock contention etc. — bounded retry, then the
                # dirty file is kanban-commit's problem
                if attempt + 1 < COMMIT_MAX_TRIES:
                    time.sleep(COMMIT_RETRY_S)
                continue
            st = sh(["git", "-C", str(top), "status", "--porcelain",
                     "--", rel], timeout=15)
            if st.returncode == 0 and not (st.stdout or "").strip():
                return      # already clean — another commit landed it
            c = sh(["git", "-C", str(top), "-c",
                    "user.name=merge-sweep",
                    "-c", "user.email=merge-sweep@chaba.local",
                    "commit", "--no-verify", "-qm",
                    f"merge-sweep: {cid}"[:120], "--", rel],
                   timeout=15)
            if c.returncode == 0:
                return
            err = ((c.stderr or "") + (c.stdout or "")).lower()
            if "nothing to commit" in err or "no changes" in err:
                return
            # index.lock / mid-rebase — brief retry, else leave dirty
            if attempt + 1 < COMMIT_MAX_TRIES:
                time.sleep(COMMIT_RETRY_S)
    except Exception:
        pass    # best-effort — never break the card write over git


def locked_edit(cid: str, fn, touch: bool = True) -> bool:
    """Locked card-YAML mutation — the sweep fallback/mutation channel
    (board-api holds the same flock for its own writes).

    touch=True bumps `updated` — use it ONLY for writes that change the
    card's workflow state (fail_attempt, drain_verified, a request).
    Bookkeeping writes (sweep stamps, comms) pass touch=False: on a
    fabricated-newer `updated` makes this card win the card-union merge
    driver's scalar resolution, possibly restoring stale doing/running
    fields over a newer close from another writer. KNB-0893: a read-only
    mirror's session_gone stamp once rewrote a done card back to doing.

    A successful write is committed immediately (_commit_card_file)
    while the flock is still held — see the commit-queue comment above.
    """
    p = CARD_DIR / f"{cid}.yml"
    if not p.exists():
        return False
    with LOCK.open("w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        card = load_card(p)
        if not card:
            return False
        if fn(card) is False:
            return False
        if touch:
            card["updated"] = now()
        # atomic tmp+fsync+rename — a direct write_text tears the card
        # mid-scalar under ENOSPC (2026-11-19 idc03 disk-full incident)
        card_io.atomic_dump_card(p, card)
        _commit_card_file(p, cid)
        return True


def card_note(cid: str, text: str, dry: bool) -> None:
    """Comms entry — board-api first (notify + render), locked YAML
    fallback so a dead API never swallows a report."""
    if dry:
        print(f"  [dry] comms {cid}: {text[:120]}")
        return
    r = api_post("/comment", {"id": cid, "from": "chaba", "text": text})
    if not r.get("error"):
        return
    def add(c):
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba", "text": text[:500]})
    locked_edit(cid, add, touch=False)


def card_request(cid: str, rid: str, ask: str, dry: bool) -> None:
    """Raise a requests[] entry (merge-conflict lane)."""
    if dry:
        print(f"  [dry] request {cid}/{rid}: {ask[:120]}")
        return
    # merge-conflict asks carry explicit option actions (KNB-0178,
    # Tony-approved execute-answer): resolve re-arms a devin dispatch
    # (the conflict comms on the card are its marching orders), drop
    # retries from current main, hold parks it. answer-sweep executes
    # dict options with an `action`; legacy string-option asks stay owned
    # and are never retroactively executed. Without options the board
    # renders a dead request (the 2026-10-15 no-buttons complaint).
    opts = [
        {"id": "resolve", "action": "queue",
         "label": "let devin resolve the conflict and land it ★"},
        {"id": "drop", "action": "retry",
         "label": "drop this dispatch — re-dispatch fresh from current main"},
        {"id": "hold", "action": "hold", "label": "hold the card"},
    ]
    suggested = "resolve — let devin resolve the conflict and land it ★"
    r = api_post("/request", {"id": cid, "from": "chaba",
                              "ask": ask, "request_id": rid,
                              "options": opts, "suggested": suggested})
    if not r.get("error"):
        return
    def add(c):
        reqs = c.setdefault("requests", [])
        if any(x.get("id") == rid for x in reqs):
            return False
        reqs.append({"id": rid, "ask": ask, "status": "open",
                     "options": opts, "suggested": suggested,
                     "at": now(), "from": "chaba"})
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba",
             "text": f"raised request {rid}: {ask[:120]}"})
    locked_edit(cid, add)


def stamp(cid: str, key: str, val, dry: bool) -> None:
    """action.sweep bookkeeping stamps — once-per-condition flags. Never
    lands on a card that went terminal between the pass's scan and the
    locked write, and never bumps `updated` (a bookkeeping stamp must
    not crown stale workflow fields in a later card-union merge)."""
    if dry:
        return
    def add(c):
        if terminal(c):
            return False
        a = _ensure_act(c)
        a.setdefault("sweep", {})[key] = val
    locked_edit(cid, add, touch=False)


def conflict_sig(head: str, files: str) -> str:
    """Stable identity of a conflict event: branch head + conflicted
    paths. Answering a request is NOT a new event — only a changed head
    (new commits) or changed conflict paths are. The 2026-11-21 flood
    (~50 duplicate asks on three cards) came from gating on answer state
    instead: a human answered, the next 15-min pass saw no open request
    and minted merge-conflict-N+1 again. Truncated head is ample here."""
    return f"{(head or '')[:12]}|{files}"


def conflict_rid(card: dict) -> str:
    """merge-conflict, merge-conflict-2, ... — one request per distinct
    conflict event; a genuinely new conflict (changed head/paths) gets a
    new id. Answering alone never does (gated by the conflict_sig stamp)."""
    n = sum(1 for r in card.get("requests") or []
            if str(r.get("id", "")).startswith("merge-conflict"))
    return "merge-conflict" if n == 0 else f"merge-conflict-{n + 1}"


def _verdict_notify(cid: str, detail: str, event: str = "verified") -> None:
    """Close-the-loop verdict push (card ada-dispatch-approve-button):
    the gate's verified/withheld verdict is what Tony approved — push it
    through /publish (milestone/alert -> Telegram), same lane
    kanban-dispatch's _notify uses. Best-effort, never raises."""
    if wc is None:
        return
    try:
        wc.notify_lifecycle(API, cid, event, detail[:200], host=HOST)
    except Exception:
        pass


# ------------------------------------------------------- verified gate
# action.verified means "the dispatch delivered", not "the branch
# merged" — the 2026-10-09 nest-mgr incident: the runner's unit died ~1s
# in (empty DEVIN_MODEL on a stale devin-dispatch), produced zero
# commits, and still got stamped verified because the untouched branch
# head was 'already in origin/master'. verified now requires ALL of:
#
#   (a) the devin-task unit exited 0 — evidence precedence: the task
#       dir's exit_code file (written by the dispatch wrapper, survives
#       systemd --collect GC) > meta.json result (devin-dispatch-watch
#       stamp) > systemctl unit Result / journal Succeeded-Failed lines
#       > the card's own finish report;
#   (b) the branch actually changed files vs base, or left a
#       dispatch-outcome-<tid>.md in its tree (research tasks whose only
#       deliverable is the doc), or the session declared the no-op in
#       card comms ('no-op: <reason>' — 'nothing needed doing' IS the
#       deliverable; merge-sweep-zero-commit-gate-v2, the 2026-12-05/06
#       'no delivered work' retry-burns were legit no-ops with no way
#       to say so);
#   (c) the card's auto_done_when checks pass — a self 'verified_true'
#       entry counts the a+b gate itself; a failing/unrunnable contract
#       defers to kanban-act rather than failing the attempt;
#   (d) the head is provably on origin (runner-push-cred-gap) —
#       ancestor of the fetched base ref or the branch ref at head via
#       ls-remote; a runner-local head is stranded, not delivered.
#
# Gitignored-artifact exception (ops-merge-gate-gitignored-artifact,
# the 2026-12-15 OPS-2558 paid canary): executor=opencode:profile-run
# sessions deliver an artifact under gitignored evals/ — the branch
# has zero commit delta BY DESIGN. profile_run_gate() substitutes the
# taskdir closeout evidence (profile-verified.json + artifact_landed +
# verifier pass + artifact.out) for (b); while that evidence is still
# pending the gate HOLDS instead of failing, so the runner's own
# finish_profile_dispatch verdict — never a bare commit count —
# decides the card.
#
# A provable failure (nonzero exit on unmerged work, or no deliverable
# at all) marks the attempt failed and requeues it on the same path
# kanban-dispatch's merge step uses. Undecidable states (work landed but
# no usable exit record, or a merge too old to reconstruct) hold the
# card in review with a comms flag — never verified on faith.

def unit_exit(probe: dict, card: dict) -> tuple:
    """(True|False|None, detail) — did devin-task-<tid> exit 0.

    None = no usable record (unit GC'd before exit_code existed, journal
    rotated, runner never reported): callers treat it as 'unproven',
    not failed."""
    ec = str(probe.get("exit_code") or "").strip()
    if ec:
        return (ec == "0"), f"exit_code={ec}"
    mres = str((probe.get("meta") or {}).get("result") or "").strip()
    if mres and mres != "unknown":
        return (mres == "success"), f"meta.result={mres}"
    u = probe.get("unit") or {}
    if u.get("load") == "loaded":
        # only a loaded unit's fields are real — a never-loaded/collected
        # unit reports defaults (Result=success) that prove nothing
        ok = u.get("result") == "success" and str(u.get("exec")) == "0"
        return ok, (f"unit ExecMainStatus={u.get('exec') or '?'} "
                    f"Result={u.get('result') or '?'}")
    jr = str(probe.get("journal_result") or "").strip()
    if jr:
        return (jr == "success"), f"journal={jr}"
    # card-side last resort: the finish report the runner/dispatcher
    # already posted — 'finished (ok): exit=N' (runner-agent) or
    # 'run finished (<state>)' (kanban-dispatch).
    for cm in reversed(card.get("comms") or []):
        t = str(cm.get("text") or "")
        if "finished" not in t:
            continue
        ex = re.search(r"\bexit=(\d+)", t)
        if ex:
            return (ex.group(1) == "0"), f"finish report exit={ex.group(1)}"
        hit = re.search(r"finished \((\w+)\)", t)
        if hit:
            word = hit.group(1)
            return (word in ("ok", "inactive", "exited")), \
                f"finish report '{word}'"
    if (_act(card)).get("status") == "done":
        # weakest tier: the finish path only reaches done for units that
        # weren't in failed state. Pre-exit_code-era tasks have nothing
        # better; (b) still requires a real deliverable.
        return True, "card finished (no exit record survives)"
    return None, "no exit record"


def _containing_merge(repo: Path, head: str, base_tip: str) -> str:
    """First-parent sha of the newest merge on base_tip whose non-first
    parent contains head — i.e. the base tip just before the session
    branch was merged in. '' when head didn't arrive via a merge."""
    out = sh(["git", "-C", str(repo), "log", "--first-parent", "--merges",
              "--format=%H %P", "--max-count=2000", base_tip],
             timeout=60).stdout or ""
    for ln in out.splitlines():
        p = ln.split()
        if len(p) < 3:
            continue
        if any(sh(["git", "-C", str(repo), "merge-base", "--is-ancestor",
                   head, par], timeout=30).returncode == 0
               for par in p[2:]):
            return p[1]
    return ""


_NOOP_RE = re.compile(
    r"^[ \t>*#-]*no-?op[ \t]*:[ \t]*(\S[^\n]*)", re.I | re.M)


def noop_reason(card: dict) -> str:
    """The current attempt's declared no-op justification, '' when the
    session didn't claim one.

    A dispatch that legitimately produced nothing — the spec was
    already satisfied, the finding was 'nothing to change', the run
    was a pure investigation whose answer lives in comms — declares it
    as 'no-op: <reason>'; the verified gate counts that declaration as
    the (b) deliverable instead of burning retries on an empty branch.

    Scanned newest-first and stopped at the latest 'started
    devin-task-' comms line, so a previous attempt's marker can't
    excuse a later empty run — the attempt boundary is the same one
    task_id_for/runner_for resolve sessions by. The marker must open
    a comms line: the gate's own retry-hint text quotes 'no-op:
    <reason>' mid-sentence and must never self-match."""
    for m in reversed(card.get("comms") or []):
        text = str(m.get("text") or "")
        if "started devin-task-" in text:
            break
        hit = _NOOP_RE.search(text)
        if hit:
            return hit.group(1).strip()[:200]
    return ""


def produced_work(repo: Path, head: str, base_tip: str,
                  m: dict, tid: str) -> tuple:
    """(True|False|None, detail) — gate (b): the session changed files
    vs base or left its outcome doc. None = can't reconstruct."""
    doc = sh(["git", "-C", str(repo), "ls-tree", "--name-only", head,
              f"dispatch-outcome-{tid}.md"], timeout=30)
    if doc.returncode == 0 and doc.stdout.strip():
        return True, f"outcome doc dispatch-outcome-{tid}.md"
    if m["ancestor"]:
        if head == base_tip:
            return False, "branch head == base tip — nothing committed"
        if m.get("on_first_parent"):
            return False, "head is an old base commit — nothing committed"
        # head entered base through a merge's non-first parent: diff the
        # branch tip against that merge's first parent (base at the time)
        pre = _containing_merge(repo, head, base_tip)
        if not pre:
            return None, ("head is merged but the merge isn't in the "
                          "first-parent window — can't diff the session")
        diff_from = pre
    else:
        r = sh(["git", "-C", str(repo), "merge-base", base_tip, head],
               timeout=30)
        diff_from = r.stdout.strip() or base_tip
    names = (sh(["git", "-C", str(repo), "diff", "--name-only",
                 diff_from, head], timeout=60).stdout or "").split()
    if names:
        return True, f"{len(names)} file(s) changed vs base"
    return False, "no changed files vs base and no outcome doc"


# ------------------------------------------- landed-work rescue
# merge-sweep-zero-commit-false-negative (the 2026-12-13..23
# devin-lane-rate-limit-governance burn, OPS-3359): a card whose
# deliverable ALREADY reached master — a prior dispatch's merge, an
# out-of-band PR/squash close-out, or a verified close that was later
# reopened — gets re-dispatched; the new session correctly produces
# zero commits (nothing is left to do) and the gate's 'no delivered
# work' verdict burns retries and parks the card failed. Before that
# verdict, landed_evidence() accepts three cheap proofs the
# deliverable is on base already:
#
#   (a) git cherry: every commit on the session head is patch-
#       equivalent upstream — the content landed under different
#       shas (squash/rebase close-outs);
#   (b) card comms: a merge/ship report naming a sha that is an
#       ancestor of base (or patch-equivalent for a bounded
#       single-side commit), or a dispatch/<branch> ref named by a
#       merge commit on base;
#   (c) card state: auto_close by a verified closer + a recorded
#       reopen — the WEAKEST signal, held for a human (review) rather
#       than verified: a reopen can mean new scope the empty run
#       never attempted.
#
# KNB-3219 covered the mirror image — a zero-deliverable verdict
# racing the CURRENT attempt's closeout push. This rescue covers the
# complementary case where the work landed in a PRIOR dispatch (or
# out-of-band) and the re-run had nothing left to deliver.

# comms line that reports work reaching master — direction matters:
# "merged X -> origin/master" / "X already in origin/master" /
# "auto-merged" / "landed" / "shipped" / "squash". merge-sweep's own
# diagnostic lines can carry 'merge-sweep:' but never these landing
# verbs in the deliverable sense, so they don't qualify.
_LAND_REPORT_RE = re.compile(
    r"\bmerged\b|\bauto-?merged\b|\balready in\b|\blanded\b|"
    r"\bshipped\b|\bsquash", re.I)
# sha-ish token immediately after a landing keyword — keyword-
# adjacency keeps base-tip/head shas quoted in unrelated notes from
# counting as delivery evidence.
_SHA_AFTER_RE = re.compile(
    r"(?:merged|auto-?merged|commit|shipped|squash|landed|->|→|"
    r"already in)\s*[('`\"#]*\s*([0-9a-f]{7,40})", re.I)
# merge-commit subjects on base that name what they brought in:
# "Merge branch 'dispatch/<x>' into HEAD" / "Merge commit '<sha>'"
_LANDED_MERGE_SUBJ_RE = re.compile(
    r"^Merge (?:branch '([^']+)'|commit '([0-9a-f]{40})')")
_LANDED_REFS_CACHE: dict = {}
# auto_close.by values that only get stamped after evidence-gated
# closes (merge-sweep's verified stamp requires head_on_origin;
# verify-closeout runs the card's own check contract; kanban-act's
# mark_done requires auto_done_when green)
_PRIOR_CLOSE_BY = frozenset(
    {"merge-sweep", "verify-closeout", "kanban-act"})


def _landed_merge_refs(repo: Path, base_tip: str) -> set:
    """Branch names + commit shas named by merge commits reachable
    from base_tip — the durable 'this dispatch landed' index, since
    merged dispatch branches are usually GC'd from origin afterwards.
    One bounded `git log --merges` scan per (repo, tip), cached."""
    key = (str(repo), base_tip)
    if key in _LANDED_REFS_CACHE:
        return _LANDED_REFS_CACHE[key]
    refs = set()
    out = sh(["git", "-C", str(repo), "log", "--merges",
              "--format=%s", "--max-count=4000", base_tip],
             timeout=90).stdout or ""
    for subj in out.splitlines():
        mm = _LANDED_MERGE_SUBJ_RE.search(subj)
        if mm:
            refs.add(mm.group(1) or mm.group(2))
    _LANDED_REFS_CACHE[key] = refs
    return refs


def _sha_on_base(repo: Path, tok: str, base_tip: str) -> str:
    """Full sha when comms token `tok` resolves to a commit whose
    content is on base_tip — direct ancestry, or patch-equivalence
    for a bounded unmerged side (squash/rebase reports name the
    pre-merge sha). '' otherwise."""
    r = sh(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet",
            f"{tok}^{{commit}}"], timeout=20)
    sha = (r.stdout or "").strip()
    # a hex-looking REF name can resolve to an unrelated commit —
    # require the abbrev to prefix the resolved sha
    if r.returncode != 0 or not sha \
            or not sha.lower().startswith(tok.lower()):
        return ""
    if sh(["git", "-C", str(repo), "merge-base", "--is-ancestor",
           sha, base_tip], timeout=30).returncode == 0:
        return sha
    # not an ancestor — maybe squash-merged under a different sha:
    # only worth a cherry probe when the commit sits on a short
    # divergent side (a squash commit has ~1 commit outside base;
    # an old branch tip can have thousands — skip those)
    n = sh(["git", "-C", str(repo), "rev-list", "--count",
            f"{base_tip}..{sha}"], timeout=30)
    try:
        cnt = int((n.stdout or "").strip() or 0)
    except ValueError:
        return ""
    if not (0 < cnt <= 30):
        return ""
    ch = sh(["git", "-C", str(repo), "cherry", base_tip, sha],
            timeout=60)
    lines = [ln for ln in (ch.stdout or "").splitlines() if ln.strip()]
    if lines and all(ln.startswith("-") for ln in lines):
        return sha
    return ""


def _prior_verified_close(card: dict) -> str:
    """Hold-detail for heuristic (c): the card was auto-closed by a
    verified closer and deliberately reopened since — a re-dispatch
    of already-shipped work. '' when no such history exists."""
    if not reopened_after_close(card):
        return ""
    ac = card.get("auto_close")
    by = str(ac.get("by") or "") if isinstance(ac, dict) else ""
    if by in _PRIOR_CLOSE_BY:
        return (f"card was auto-closed ({by} "
                f"{(ac or {}).get('at') or ''}) then reopened — this "
                "re-dispatch produced nothing; the earlier verified "
                "deliverable is presumed already on master — confirm "
                "by hand")
    # comms-only proof — auto_close predates the field or was lost
    # to a union merge: a verified-flavoured close line followed by
    # a reopen marker
    comms = [m for m in (card.get("comms") or []) if isinstance(m, dict)]
    verified_at = ""
    for m in comms:
        t = str(m.get("text") or "")
        if _CLOSE_RE.search(t) and re.search(
                r"verified|merged|checks green", t, re.I):
            verified_at = str(m.get("at") or "") or verified_at
    if not verified_at:
        return ""
    for m in comms:
        if str(m.get("at") or "") <= verified_at:
            continue
        if _REOPEN_RE.search(str(m.get("text") or "")):
            return ("card comms record a verified close then a "
                    "reopen — this re-dispatch produced nothing; the "
                    "earlier deliverable is presumed already on "
                    "master — confirm by hand")
    return ""


def landed_evidence(card: dict, repo: Path, head: str, base_ref: str,
                    base_tip: str, m: dict, tid: str) -> str:
    """'' or a detail proving the card's deliverable already reached
    base — consulted ONLY when produced_work found an empty branch,
    before the 'no delivered work' verdict. Objective git/comms
    evidence verifies the attempt; the prior-close signal is kept
    separate (_prior_verified_close -> hold, not verify)."""
    # (a) the session head's own commits are all patch-equivalent
    # upstream — content landed under different shas. Bounded like
    # _sha_on_base: a landed-via-squash head carries ~1 commit
    # outside base; patch-id'ing thousands is not 'cheap'
    if not m.get("ancestor") \
            and 0 < int(m.get("unmerged") or 0) <= 30:
        out = sh(["git", "-C", str(repo), "cherry", base_tip, head],
                 timeout=60).stdout or ""
        lines = [ln for ln in out.splitlines() if ln.strip()]
        if lines and all(ln.startswith("-") for ln in lines):
            return (f"git cherry: all {len(lines)} commit(s) outside "
                    f"{base_ref} on {str(head)[:12]} are "
                    "patch-equivalent upstream — content already "
                    "landed")
    # (b) card comms — merge/ship reports naming shas or dispatch
    # branches that resolve onto base
    comms = [cm for cm in (card.get("comms") or [])
             if isinstance(cm, dict)]
    sha_cands: list = []
    branch_cands: list = []
    tids = set()
    for cm in comms:
        text = str(cm.get("text") or "")
        for t in TASK_ID_RE.findall(text):
            tids.add(t)
        if not _LAND_REPORT_RE.search(text):
            continue
        for tok in _SHA_AFTER_RE.findall(text):
            # all-digit tokens are dates/tids, not shas; require a-f
            if re.search(r"[a-fA-F]", tok) and tok not in sha_cands:
                sha_cands.append(tok)
        for b in _BRANCH_RE.findall(text):
            b = b.rstrip(".,;:)]}'\"")
            if b and b not in branch_cands:
                branch_cands.append(b)
        if len(sha_cands) >= 12 and len(branch_cands) >= 8:
            break
    for t in tids:
        b = f"dispatch/{t}"
        if b not in branch_cands:
            branch_cands.append(b)
    cur = str(tid or "")
    branch_cands = [b for b in branch_cands
                    if b != f"dispatch/{cur}"][:12]
    for tok in sha_cands[:12]:
        sha = _sha_on_base(repo, tok, base_tip)
        if sha:
            return (f"card comms report {sha[:12]} on {base_ref} — "
                    "the deliverable already landed")
    if branch_cands:
        landed_refs = _landed_merge_refs(repo, base_tip)
        for b in branch_cands:
            if b in landed_refs:
                return (f"a merge commit on {base_ref} names {b} — "
                        "work already landed")
            for rev in (f"origin/{b}", b):
                tip = dr._rev_parse(repo, rev)
                if tip and tip in landed_refs:
                    return (f"{rev} resolves to {tip[:12]}, named by "
                            f"a merge commit on {base_ref} — work "
                            "already landed")
    return ""


def profile_run_gate(probe: dict, card: dict) -> tuple:
    """(state, detail) for executor=opencode:profile-run sessions —
    'verified' when the runner closeout's artifact proof is complete,
    'pending' when the run finished but closeout evidence hasn't
    landed, 'none' for every other executor.

    ops-merge-gate-gitignored-artifact (the 2026-12-15 OPS-2558 paid
    canary): a profile run's deliverable is the artifact under the
    GITIGNORED evals/opencode-lane/ tree plus its taskdir copies —
    the session branch legitimately carries zero commits, so
    produced_work's 'nothing committed' verdict is a false failure
    that re-armed the card and burned 8 retries overnight. The gate
    reads the taskdir evidence the probe collected instead of a diff:

      - meta.executor == 'opencode:profile-run' (stamped at launch by
        runner-agent.launch_profile_dispatch)
      - profile-verified.json present — written by
        finish_profile_dispatch ONLY after the held-out verifier
        re-passes and the landed artifact's sha256 is recorded
      - usage.json artifact_landed=true + verifier pass (verdict=pass
        or the run metric's verifier_pass)
      - taskdir artifact.out present (the durable deliverable copy)

    'pending' means exit evidence exists but the closeout verdict
    doesn't yet — merge-sweep must HOLD, not fail: failing requeues
    the card while the runner's own closeout is mid-flight."""
    meta = probe.get("meta") or {}
    usage = probe.get("usage") or {}
    ex = str(meta.get("executor")
             or usage.get("executor") or "").strip()
    if ex != "opencode:profile-run":
        return "none", ""
    pv = probe.get("profile_verified")
    cid = card.get("id") or ""
    if (isinstance(pv, dict) and pv.get("artifact_sha256")
            and (not pv.get("card") or pv.get("card") == cid)
            and usage.get("artifact_landed") is True
            and (usage.get("verifier_pass") is True
                 or usage.get("verdict") == "pass")
            and probe.get("artifact_out")):
        return "verified", (
            f"profile-run artifact verified "
            f"(sha256={str(pv['artifact_sha256'])[:12]}…, "
            "artifact_landed + verifier pass — gitignored deliverable, "
            "no merge delta required)")
    return "pending", (
        "opencode:profile-run session — artifact verdict not landed "
        "yet (profile-verified.json/artifact_landed incomplete); the "
        "runner closeout owns this card's verified stamp")


_KA = None
_KA_TRIED = False


def _kanban_act():
    """Import scripts/ada/kanban-act.py for its CHECKS vocabulary — the
    same bounded check kinds, evaluated here so verified can reflect the
    card's own contract instead of waiting a kanban-act pass."""
    global _KA, _KA_TRIED
    if _KA_TRIED:
        return _KA
    _KA_TRIED = True
    for cand in (CHABA_REPO / "scripts" / "ada" / "kanban-act.py",
                 SCRIPT_REPO / "scripts" / "ada" / "kanban-act.py"):
        if not cand.exists():
            continue
        try:
            spec = importlib.util.spec_from_file_location(
                "kanban_act", cand)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _KA = mod
            return _KA
        except Exception:
            continue
    return None


def auto_done_ok(card: dict, by_id: dict) -> tuple:
    """(c): (True, detail) when every auto_done_when check passes —
    a self 'verified_true' entry counts this gate's a+b verdict.
    (False, detail) = defer to kanban-act. No contract -> True."""
    when = card.get("auto_done_when")
    if not when:
        return True, ""
    ka = _kanban_act()
    cid = card.get("id") or ""
    results = []
    for expr in when:
        kind, _, arg = str(expr).partition(":")
        if kind == "verified_true" and (not arg or arg == cid):
            results.append(f"{expr}=gate")
            continue
        fn = ka.CHECKS.get(kind) if ka else None
        try:
            ok = bool(fn and fn(arg, by_id, card))
        except Exception:
            ok = False
        results.append(f"{expr}={'pass' if ok else 'fail'}")
        if not ok:
            return False, "; ".join(results)
    return True, "; ".join(results)


def verify_gate(card: dict, probe: dict, repo: Path, head: str,
                base_tip: str, m: dict, tid: str, by_id: dict,
                base_ref: str = "") -> dict:
    """The (a) exit / (b) deliverable / (c) auto_done_when conjunction.
    Returns {"verify"|"fail"|"hold"|"defer": True, "why": ...}."""
    prof_state, prof_why = profile_run_gate(probe, card)
    ok_b, why_b = produced_work(repo, head, base_tip, m, tid)
    if prof_state == "verified":
        # gitignored-artifact lane: the landed+verified artifact IS the
        # deliverable — the commit delta is irrelevant by construction
        ok_b, why_b = True, prof_why
    elif ok_b is False:
        # landed-work rescue (merge-sweep-zero-commit-false-negative):
        # an empty branch is not 'no delivered work' when the
        # deliverable already reached base — prior dispatch merge,
        # out-of-band squash/PR, or patch-equivalent commits. Checked
        # BEFORE the no-op marker: objective evidence beats a
        # self-declared excuse.
        landed = landed_evidence(card, repo, head, base_ref, base_tip,
                                 m, tid)
        if landed:
            ok_b, why_b = True, landed
        else:
            # a provably-empty delivery still verifies when the session
            # declared the no-op in card comms — the marker IS the
            # deliverable. ok_b None ('can't reconstruct the diff') is
            # NOT rescued: an unaccountable merged head wants a human,
            # not a self-declared excuse.
            noop = noop_reason(card)
            if noop:
                ok_b, why_b = True, f"no-op declared — {noop}"
            else:
                # weakest signal — prior verified close + reopen:
                # hold for a human (review), never fail/retry
                prior = _prior_verified_close(card)
                if prior:
                    return {"hold": True, "why": prior}
    ok_a, why_a = unit_exit(probe, card)
    if prof_state == "pending":
        # a pending profile-run is NEVER auto-merged, whatever the
        # branch delta. Zero commits is EXPECTED for an artifact
        # profile-run (the deliverable lands under gitignored evals/) —
        # and branch-code runs carry commits BY DESIGN, which is
        # exactly why the delta must not count as verification:
        # pending_independent means the merge waits for the out-of-band
        # independent_devin attestation, and a closeout that failed
        # before writing any verdict is doubly unproven. The OPS-3960
        # incident (2027-01-01): the closeout false-held on the
        # write-root audit bug, no verdict landed, and the sweep merged
        # the branch on exit=0 + 2-files-changed — independent review
        # bypassed. (The OPS-3865 pilot only LOOKED correct: the
        # attestation happened to land before the sweep pass — the hold
        # was never enforced here.) Hold as unproven either way:
        # finish_profile_dispatch owns the pass/fail call and a nonzero
        # exit there posts verified=False through the normal finish
        # path — the sweep must not double-fail a paid run on a bare
        # exit code. There is deliberately NO merged-branch exception:
        # the sweep cannot tell an attestation-authorized merge from an
        # unauthorized one, so the verified stamp for a pending run must
        # come from the attestation channel itself (the attester stamps
        # when merging) — never from sweep bookkeeping.
        return {"hold": True, "profile_pending": True,
                "why": f"{prof_why}; unit: {why_a}"}
    if ok_b is False:
        # push-grace deferral (KNB-3219 / OPS-3216 demo): exit_code's
        # mtime ~ the finish moment. A zero-deliverable verdict inside
        # the grace window races the closeout push — the branch commits
        # exist in the runner worktree but haven't reached origin yet.
        # Failing here stamped zero_commit + spawned a duplicate retry
        # dispatch whose identical re-delivery then zero-diffed against
        # the first push. Defer quietly instead: the next pass re-runs
        # the gate once the push has landed (or a genuinely empty
        # dispatch degrades to the normal fail one tick later — cheap).
        em = probe.get("exit_mtime")
        try:
            age = time.time() - float(em) if em else None
        except (TypeError, ValueError):
            age = None
        if age is not None and age < _zero_commit_push_grace_s():
            return {"defer": True,
                    "why": f"unit exited {int(age)}s ago, no delivered "
                           "work visible yet — closeout push may still "
                           "be in flight; re-evaluating next pass"}
        return {"fail": True, "zero_commit": True,
                "why": f"no delivered work — {why_b}; unit: {why_a}; "
                       "retry hint: land a deliverable, or post "
                       "'no-op: <reason>' to card comms when the "
                       "session legitimately produced nothing"}
    if ok_a is False and not m["ancestor"]:
        return {"fail": True,
                "why": f"unit did not exit 0 ({why_a}) — unmerged "
                       "partial work isn't auto-merged"}
    if ok_a is False:
        return {"hold": True,
                "why": f"branch is merged ({why_b}) but the unit did "
                       f"not exit 0 ({why_a}) — needs a human look"}
    if ok_b is None:
        return {"hold": True, "why": f"can't verify the diff — {why_b}"}
    if ok_a is None:
        return {"hold": True,
                "why": f"work present ({why_b}) but the unit exit is "
                       f"unverifiable ({why_a})"}
    ok_c, why_c = auto_done_ok(card, by_id)
    if ok_c is False:
        return {"defer": True,
                "why": f"auto_done_when not met ({why_c}) — deferred "
                       "to kanban-act"}
    return {"verify": True,
            "why": f"{why_a}; {why_b}" + (f"; {why_c}" if why_c else "")}


# ops-dispatch-zero-commit-retry (the 2026-12-19 lab-book-advisory-
# overlay burn): an exit=0 session that commits nothing is a mechanical
# provider/session failure, not card work — but N consecutive empty
# dispatches on ONE card means the session layer itself is suspect.
# Auto-retry still fires per attempt, but the streak parks the card
# with an investigation comm instead of silently burning the budget.
ZERO_COMMIT_STREAK_CAP = 2


# push-grace window (KNB-3219): how long after unit exit a
# zero-deliverable verdict defers instead of failing — sized to one
# sweep cadence so a racing closeout push lands before the verdict
def _zero_commit_push_grace_s() -> int:
    try:
        return max(0, int(os.environ.get(
            "MERGE_SWEEP_PUSH_GRACE_S", "900")))
    except ValueError:
        return 900


def _zero_commit_streak_cap() -> int:
    try:
        return max(1, int(os.environ.get(
            "MERGE_SWEEP_ZERO_COMMIT_STREAK", str(ZERO_COMMIT_STREAK_CAP))))
    except (TypeError, ValueError):
        return ZERO_COMMIT_STREAK_CAP


def _fleet_vitals_note() -> str:
    """One-line fleet-vitals cross-check for a zero-commit escalation —
    the newest fleet-status snapshot (scripts/chaba/fleet-status.py
    appends ~/.local/state/fleet-vitals.jsonl), never a live probe: the
    sweep must stay cheap. '' when no snapshot exists."""
    try:
        p = Path.home() / ".local/state/fleet-vitals.jsonl"
        lines = [ln for ln in p.read_text().splitlines() if ln.strip()]
        if not lines:
            return ""
        snap = json.loads(lines[-1])
        vit = snap.get("v") or {}
        at = str(snap.get("at") or "")[:16]
        stressed = sorted(
            h for h, v in vit.items()
            if (v.get("d") or 0) >= 95
            or (v.get("m") is not None and v.get("m") <= 5)
            or (v.get("f") or 0) > 0)
        tail = (f"; fleet vitals @{at}: {len(vit)} host(s) reported"
                + (f", stressed: {', '.join(stressed[:6])}"
                   if stressed else ", no host crit"))
        return tail
    except Exception:
        return ""


def fail_attempt(card: dict, why: str, dry: bool,
                 zero_commit: bool = False,
                 salvage: bool = False,
                 probe: dict | None = None) -> bool:
    """verified-gate failure: verified=False + requeue on the same
    path kanban-dispatch's merge step uses (attempts/max_attempts cap,
    last_failure carries the evidence into the next run's RETRY_RAILS).
    zero_commit stamps action.sweep.zero_commit — the QC scoreboard's
    empty-dispatch counter reads it — and counts the consecutive streak
    in action.sweep.zero_commit_streak: at ZERO_COMMIT_STREAK_CAP the
    card parks failed with an investigation comm instead of retrying
    (a systemic provider/session fault, not card work). salvage=True
    means verify-pending partial-work evidence exists (uncommitted
    worktree files whose status probe was unreadable) — a zero-commit
    verdict then parks for a human rather than auto-retrying over
    possibly-real work. probe is the session_probe result — the
    zero-commit retry uses it (plus card evidence) to classify
    capability_mismatch vs provider_flake and bump the executor a
    tier on mismatch (ops-executor-capability-floor)."""
    cid = card.get("id") or "?"
    if dry:
        print(f"  [dry] {cid}: verified gate failed — {why[:110]}")
        return True

    def apply(c):
        if terminal(c):
            return False  # closed mid-pass — never rewrite a done card
        a = _ensure_act(c)
        a["verified"] = False  # checked, and NOT verified
        a["last_failure"] = why[:280]
        a.pop("merge_pending", None)  # requeue/failed owns the card now
        sw = a.setdefault("sweep", {})
        streak = 0
        if zero_commit:
            sw["zero_commit"] = now()
            streak = int(sw.get("zero_commit_streak") or 0) + 1
            sw["zero_commit_streak"] = streak
        else:
            # a real (non-empty) failure breaks the zero-commit streak
            sw["zero_commit_streak"] = 0
        _ensure_claim(c).pop("session", None)
        # attempts is counted at claim time (mark_start) — a gate failure
        # requeues while attempts_used < max_attempts (max_attempts =
        # total dispatches incl. retries; merge_pending_one now uses the
        # same predicate — its old att+1<max variant double-counted,
        # card kanban-autoretry-off-by-one)
        att = int(a.get("attempts") or 0)
        max_att = dr.dispatch_attempt_cap(c)
        retry_ok = (os.environ.get("KANBAN_AUTORETRY", "1") != "0"
                    and att < max_att)
        if zero_commit and retry_ok and not salvage \
                and streak < _zero_commit_streak_cap():
            a["status"] = "queued"
            dr.stamp_queued(a)
            a.pop("runner", None)
            a.pop("task_id", None)
            text = (f"merge-sweep: zero-commit retry {att + 1}/"
                    f"{max_att} — verified gate failed — {why[:200]}")
            # capability-mismatch re-route
            # (ops-executor-capability-floor POINT 2): a floored small
            # executor + repo-code spec + trivially-small session is a
            # deterministic re-failure on the SAME executor — bump one
            # tier before re-queue; provider_flake keeps the executor.
            rr = dr.zero_commit_reroute(c, probe)
            if rr and rr["to"] != rr["from"]:
                dropped = dr.apply_executor_reroute(a, rr["to"])
                text += (f" — capability floor: executor "
                         f"{rr['from']} -> {rr['to']} "
                         f"({rr['cause']}; dropped: "
                         f"{', '.join(dropped) or 'none'})")
            elif rr:
                text += (f" — capability floor: executor "
                         f"{rr['from']} already top tier "
                         f"({rr['cause']})")
        elif zero_commit:
            # empty dispatch that must NOT auto-retry: attempt cap, the
            # consecutive-streak escalation, or salvage evidence — all
            # park failed with a loud comm, never a silent review.
            a["status"] = "failed"
            if salvage:
                text = (f"merge-sweep: zero-commit x{streak} but the "
                        f"runner worktree may hold uncommitted salvage "
                        f"— {why[:160]}; needs investigation, not a "
                        "blind retry")
            elif streak >= _zero_commit_streak_cap():
                text = (f"merge-sweep: zero-commit x{streak} "
                        f"consecutive — {why[:160]}; likely "
                        "provider/session error, needs investigation "
                        f"— auto-retry stopped{_fleet_vitals_note()}")
            else:
                text = (f"merge-sweep: zero-commit x{streak} at "
                        f"attempt cap {att}/{max_att} — {why[:160]}; "
                        "likely provider/session error, needs "
                        f"investigation{_fleet_vitals_note()}")
        elif retry_ok:
            a["status"] = "queued"
            dr.stamp_queued(a)
            a.pop("runner", None)
            a.pop("task_id", None)
            text = (f"merge-sweep: verified gate failed — {why[:240]}; "
                    f"auto-retry queued (attempt {att + 1}/{max_att})")
        else:
            a["status"] = "failed"
            text = (f"merge-sweep: verified gate failed — {why[:240]}; "
                    "attempt limit reached, needs a human")
        # requeued/failed = no live claim — honest column is backlog,
        # not doing/review (dispatch-failed-cards-park-in-doing)
        if c.get("column") in ("doing", "review"):
            c["column"] = "backlog"
            text += " (column -> backlog)"
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba", "text": text[:500]})
    return locked_edit(cid, apply)


# ------------------------------------------------------------- git ops
def served_repo(repo_name: str) -> Path | None:
    """The checkout merges land in for repo_name."""
    repo_name = dr.canon_repo(str(repo_name or ""))
    p = SERVED.get(repo_name)
    if p:
        p = Path(p).expanduser()
        return p if (p / ".git").exists() or (p / "HEAD").exists() else None
    ent = dr.repos().get(repo_name)
    if ent and (ent["path"] / ".git").exists():
        return ent["path"]
    return None


def _merge_candidates() -> list:
    """[(name, Path)] — checkouts a dispatch branch could land in:
    SERVED targets first (the merge destinations), then the dispatch
    repos table; existing checkouts only, deduped by NAME — e.g. chaba's
    served tree and exec tree are two checkouts of one origin, and
    scanning both would double-count every branch."""
    out, seen = [], set()
    pairs = list(SERVED.items()) + [
        (k, str(v["path"])) for k, v in dr.repos().items()
        if k not in SERVED]
    for name, p in pairs:
        pp = Path(p).expanduser()
        if name in seen or not ((pp / ".git").exists()
                                or (pp / "HEAD").exists()):
            continue
        seen.add(name)
        out.append((dr.canon_repo(name), pp))
    return out


def branch_repo(branch: str) -> tuple:
    """(name, Path, sha) of the known repo whose origin carries
    refs/heads/<branch> — ("", None, "") when absent or ambiguous. A
    dispatch/<tid> branch is unique per task, so >1 hit means a
    re-dispatch crossed repos and guessing the landing repo is worse
    than holding (card merge-sweep-repo-field-unknown-no-land)."""
    if not branch or ".." in branch or branch.startswith("-"):
        return "", None, ""
    want = f"refs/heads/{branch}"
    hits = []
    for name, path in _merge_candidates():
        r = sh(["git", "-C", str(path), "ls-remote", "origin", want],
               timeout=30)
        if r.returncode != 0:
            continue
        for ln in (r.stdout or "").splitlines():
            p = ln.split()
            if len(p) >= 2 and p[-1] == want:
                hits.append((name, path, p[0]))
                break
    return hits[0] if len(hits) == 1 else ("", None, "")


def _repair_action_repo(card: dict, name: str, evidence: str,
                        tid: str, dry: bool) -> None:
    """Stamp action.repo when the card doesn't already canon-match the
    resolved repo — bookkeeping write (no `updated` bump, same rule as
    sweep stamps) plus one comms line. This is the durable half of the
    merge-sweep-repo-field-unknown-no-land fix: once repaired, every
    later consumer (session(), QC, render) sees the truth."""
    cur = str(_act(card).get("repo") or "").strip()
    if cur and dr.canon_repo(cur) == dr.canon_repo(name):
        return
    cid = str(card.get("id") or "")

    def fix(c):
        if terminal(c):
            return False
        a = _ensure_act(c)
        cur = str(a.get("repo") or "").strip()
        if cur and dr.canon_repo(cur) == dr.canon_repo(name):
            return False
        a["repo"] = name
    if not dry:
        locked_edit(cid, fix, touch=False)
    flag_once(
        card, "repo_repaired",
        f"merge-sweep: action.repo "
        + (f"'{cur}'" if cur else "unset")
        + f" -> '{name}' ({evidence}) for devin-task-{tid}",
        dry)


def resolve_repo(card: dict, probe: dict, tid: str,
                 dry: bool) -> tuple:
    """(repo_name, served Path|None, synth_probe|None) — the landing
    checkout for this card's dispatch branch.

    Name order: meta.repo -> probe.repo_name (the repos.conf mapping of
    the live repo_root) -> action.repo -> the session branch on origin.
    The probe sources beat the card pin because they describe where the
    work actually ran; action.repo is the author-intent fallback. Any
    resolution repairs action.repo when the card doesn't already name
    it — the merge-sweep-repo-field-unknown-no-land strand: dispatch
    defaults repo to chaba but never wrote it back, so a card with no
    action.repo AND a meta-less/dead probe resolved to '' and every
    pass reported 'no served checkout for repo ?' (the '?' is the
    empty-name display fallback, not a literal value).

    When the probe carries no usable session evidence (runner
    unreachable, or worktree+meta pruned) but the session branch is on
    origin, returns a synthetic probe preserving whatever the probe DID
    collect plus the ls-remote sha — inbox_relay still gets first shot
    at a relayed bundle, then the normal path fetches
    refs/heads/<branch> from origin and runs the same verified gate."""
    probe = probe or {}
    src = ""
    val = ""
    for src, val in (("session meta.repo",
                      (probe.get("meta") or {}).get("repo")),
                     ("probe repo_name", probe.get("repo_name")),
                     ("action.repo", _act(card).get("repo"))):
        if str(val or "").strip():
            break
    else:
        src = ""
    name = dr.canon_repo(str(val or ""))
    repo = served_repo(name) if name else None
    evidence = src or "session meta"
    synth = None
    branch = str(probe.get("branch") or "") or f"dispatch/{tid}"
    no_evidence = not (probe.get("head") or probe.get("wt_exists"))
    if repo is None or no_evidence:
        # The session branch on origin is the deliverable whenever the
        # runner left no usable local evidence — whether the repo name
        # resolved or not (OPS-2291/dispatch-merge-reconcile: the runner
        # pushed dispatch/<tid>, auto-merge lost the non-FF race, the
        # worktree+meta were GC'd, and the sweep reported 'no session'
        # while refs/heads/<branch> sat on origin). With evidence
        # present the normal fetch path owns the head and this lookup
        # is skipped entirely.
        oname, orepo, osha = branch_repo(branch)
        if orepo is not None:
            cname = dr.canon_repo(oname)
            if repo is None or cname != dr.canon_repo(name):
                name, repo, evidence = cname, orepo, f"origin {branch}"
            if no_evidence:
                # synthesize a probe from the origin branch, preserving
                # whatever the probe DID collect (exit_code/unit/
                # journal feed the verified gate). inbox_relay still
                # gets first shot at a relayed bundle.
                synth = dict(probe)
                synth.update({"head": osha, "branch": branch,
                              "worktree": "", "wt_exists": False,
                              "dirty": 0, "repo_root": str(repo)})
                synth.pop("fetch_path", None)
                synth.pop("fetch_ref", None)
    if repo is None or not name:
        return name, None, None
    _repair_action_repo(card, name, evidence, tid, dry)
    return name, repo, synth


def fetch_session(repo: Path, host: str, probe: dict) -> str:
    """git fetch <runner>:<worktree> HEAD into the served repo; returns
    the fetched sha ("" on failure). The -c core.sshCommand=ssh override
    is the whole point: repos pin a GitHub-only key that can't reach
    tailnet runners — plain ssh uses ~/.ssh/config."""
    path, ref = probe.get("fetch_path"), probe.get("fetch_ref", "HEAD")
    if not path:
        return ""
    if host and host != HOST:
        spec = f"{host}:{path}"
        cmd = ["git", "-C", str(repo), "-c", "core.sshCommand=ssh",
               "fetch", "-q", spec, ref]
    else:
        cmd = ["git", "-C", str(repo), "fetch", "-q", path, ref]
    if sh(cmd, timeout=120).returncode != 0:
        return ""
    return dr._rev_parse(repo, "FETCH_HEAD")


def fetch_origin_branch(repo: Path, branch: str) -> str:
    """The runner may have pushed the session branch and died before the
    merge push — origin may already carry it. "" otherwise."""
    if not branch or ".." in branch:
        return ""
    if sh(["git", "-C", str(repo), "fetch", "-q", "origin",
           f"refs/heads/{branch}"], timeout=60).returncode != 0:
        return ""
    return dr._rev_parse(repo, "FETCH_HEAD")


def inbox_relay(repo: Path, card: dict) -> dict:
    """patch-relay fallback (card runner-push-cred-gap): a runner whose
    close-out push can't authenticate bundles its session head and
    POSTs it to board-api, which lands it in
    $DISPATCH_DIR/patch-inbox/<cid>-<head10>.bundle (+ .json sidecar).
    Fetch it like the runner's own remote — bundle shas are preserved,
    so every downstream check (ancestry, verify gate, GC) is unchanged.
    Returns a synthetic probe, or {} when no usable bundle exists."""
    cid = str(card.get("id") or "")
    if not cid:
        return {}
    d = dr.dispatch_dir() / "patch-inbox"
    try:
        cands = sorted(d.glob(f"{cid}-*.bundle"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return {}
    self_name = _repo_name_for(repo)
    for b in cands:
        meta = {}
        try:
            meta = json.loads((b.parent / (b.name + ".json"))
                              .read_text()) or {}
        except Exception:
            pass
        want = str(meta.get("head") or "")
        # a bundle relayed for a different repo must not be fetched
        # into this checkout — its objects would import a foreign
        # history. _inbox_bundle_refs owns cross-repo consumption.
        mrepo = str(meta.get("repo") or "")
        if mrepo and self_name \
                and dr.canon_repo(mrepo) != dr.canon_repo(self_name):
            continue
        refs = [ln.split()[-1] for ln in
                sh(["git", "-C", str(repo), "bundle", "list-heads",
                    str(b)], timeout=30).stdout.splitlines()
                if ln.split()]
        for ref in refs or ["HEAD"]:
            if sh(["git", "-C", str(repo), "fetch", "-q", str(b), ref],
                  timeout=180).returncode != 0:
                continue
            got = dr._rev_parse(repo, "FETCH_HEAD")
            if not got or (want and got != want):
                break  # fetched but not the relayed head — next file
            return {"head": got,
                    "branch": str(meta.get("branch") or ""),
                    "worktree": "", "dirty": 0,
                    "exit_code": meta.get("exit_code"),
                    "meta": {"repo": meta.get("repo"),
                             "default_branch": meta.get("base")},
                    "relay": b.name}
    return {}


def _repo_name_for(path: Path) -> str:
    """Merge-candidate name owning checkout `path` ("" when unknown) —
    lets inbox_relay refuse a bundle whose sidecar repo isn't this
    checkout's repo instead of importing a foreign history."""
    rp = str(Path(path).expanduser())
    for name, p in _merge_candidates():
        if str(p) == rp:
            return name
    return ""


def _inbox_bundle_refs(name: str) -> list:
    """[(cid, branch, sha, bundle_path)] — patch-relay bundles whose
    sidecar repo canon-matches merge candidate `name`. inbox_relay
    only fires inside sweep_card for the card's resolved repo, so a
    relayed head for a DIFFERENT repo (the 2026-12-26 ada-voice
    data-size/connection fix — card repo=chaba, bundle repo=ada-voice)
    would sit in patch-inbox forever; this is the consumer that lands
    it through the same stranded-branch lanes. Bundles without a
    sidecar repo are skipped — repo can't be proven."""
    d = dr.dispatch_dir() / "patch-inbox"
    try:
        files = sorted(d.glob("*.bundle"),
                       key=lambda p: p.stat().st_mtime)
    except OSError:
        return []
    out = []
    for b in files:
        try:
            meta = json.loads(
                (b.parent / (b.name + ".json")).read_text()) or {}
        except Exception:
            continue
        if dr.canon_repo(str(meta.get("repo") or "")) \
                != dr.canon_repo(name):
            continue
        stem = b.name[:-len(".bundle")]
        # board-api names bundles <card-id>-<head10>.bundle
        cid = stem[:-11] if len(stem) > 11 else stem
        out.append((cid, str(meta.get("branch") or ""),
                    str(meta.get("head") or ""), b))
    return out


def _fetch_bundle_head(repo: Path, bundle: Path, sha: str) -> str:
    """Fetch a relayed bundle's head into `repo`; returns the fetched
    sha ("" on fetch failure or head mismatch — never trusts the
    sidecar alone)."""
    refs = [ln.split()[-1] for ln in
            sh(["git", "-C", str(repo), "bundle", "list-heads",
                str(bundle)], timeout=30).stdout.splitlines()
            if ln.split()]
    for ref in refs or ["HEAD"]:
        if sh(["git", "-C", str(repo), "fetch", "-q", str(bundle), ref],
              timeout=180).returncode != 0:
            continue
        got = dr._rev_parse(repo, "FETCH_HEAD")
        if got == sha:
            return got
    return ""


# ------------------------------------------------- tmp worktree hygiene
# merge_strict's throwaway 'merge-sweep-*' worktrees must never outlive
# the process (card merge-sweep-leaks-tmp-workdirs-85-stale-2a503f —
# the 2026-12-18 idc03 incident: 85 stale dirs ~35G filled /tmp to
# 100%. 'git worktree remove' refusals, early worktree-add returns and
# SIGTERM/SIGKILL all bypassed the old finally-only cleanup).
_ACTIVE_MWTS: set = set()
MWT_PREFIX = "merge-sweep-"
# A live merge_strict is bounded by ~5min of git timeouts inside a
# 20m-capped unit — nothing legitimate reaches this age. The startup
# sweep below is the aging rule (the tmpfiles.d equivalent, owned by
# the job itself) and the only reaper for SIGKILL, which no in-process
# trap can catch.
MWT_STALE_S = int(os.environ.get("MERGE_SWEEP_TMP_STALE_S", "7200"))


def _rmtree(path: Path) -> None:
    """Best-effort recursive delete — never raises. Covers dirs that
    never became a registered worktree (worktree add failed) or that
    'worktree remove' refused (ignored files inside the tree)."""
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _cleanup_mwts() -> None:
    """Remove every tracked merge worktree dir — the atexit/SIGTERM
    backstop for exits that skip merge_strict's finally."""
    for p in list(_ACTIVE_MWTS):
        _rmtree(p)
    _ACTIVE_MWTS.clear()


atexit.register(_cleanup_mwts)


def _sig_exit(signum, _frame):
    _cleanup_mwts()
    sys.exit(128 + signum)


def _sweep_stale_mwts(dry: bool) -> int:
    """Delete merge-sweep-* tempdirs older than MWT_STALE_S. Runs at
    the top of main() — the unit is oneshot on a 15min cadence, so a
    concurrent live run's dirs are always fresh and skipped. Returns
    the number removed."""
    tmp = Path(tempfile.gettempdir())
    now = time.time()
    removed = 0
    try:
        entries = list(tmp.glob(MWT_PREFIX + "*"))
    except OSError:
        return 0
    for p in entries:
        if p in _ACTIVE_MWTS or p.is_symlink() or not p.is_dir():
            continue
        try:
            age = now - p.stat().st_mtime
        except OSError:
            continue
        if age < MWT_STALE_S:
            continue
        if dry:
            print(f"  [dry] tmp sweep: would remove stale {p} "
                  f"({age / 3600:.1f}h old)")
        else:
            _rmtree(p)
            print(f"merge-sweep: removed stale tmp workdir {p} "
                  f"({age / 3600:.1f}h old)")
        removed += 1
    return removed


def _check_job_yaml_valid(mwt: Path, base_ref: str) -> str | None:
    """Validate added/modified docs/ssot/jobs/**/*.yml with yaml.safe_load.
    Returns an error string if any file fails to parse, else None."""
    diff = sh(["git", "-C", str(mwt), "diff", "--name-only",
               "--diff-filter=ACM", f"{base_ref}..HEAD", "--",
               "docs/ssot/jobs/"], timeout=30)
    if diff.returncode != 0:
        return None
    for rel in diff.stdout.splitlines():
        rel = rel.strip()
        if not rel or not rel.endswith((".yml", ".yaml")):
            continue
        p = mwt / rel
        if not p.is_file():
            continue
        try:
            yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as e:
            return f"{rel}: {e}"
    return None


def merge_strict(repo: Path, sha: str, base_ref: str,
                 base: str) -> dict:
    """--no-ff merge of sha into origin/<base> inside a throwaway
    detached worktree of the served repo — NEVER silently resolves a
    side: any conflicted path aborts and is reported. A clean merge is
    still held when it introduces gitignored-dir shadow paths.
    {merged, sha, conflicts, shadows, error}."""
    mwt = Path(tempfile.mkdtemp(prefix=MWT_PREFIX))
    _ACTIVE_MWTS.add(mwt)
    try:
        r = sh(["git", "-C", str(repo), "worktree", "add", "--detach",
                str(mwt), base_ref], timeout=60)
        if r.returncode != 0:
            return {"merged": False,
                    "error": f"worktree add: {r.stderr.strip()[:200]}"}
        for attempt in (1, 2):
            r = sh(["git", "-C", str(mwt), "merge", "--no-ff",
                    "--no-edit", sha], timeout=90)
            if r.returncode != 0:
                conflicts = sh(
                    ["git", "-C", str(mwt), "diff", "--name-only",
                     "--diff-filter=U"]).stdout.split()
                if not conflicts:
                    # merge refused outright (dirty state can't exist in
                    # a fresh worktree — this is a real refusal, NOT a
                    # conflict: report it as error so the caller's
                    # ancestry re-check can tell 'already landed' from
                    # 'genuinely stranded' instead of filing a bogus
                    # merge-conflict request (the OPS-2438 class)
                    sh(["git", "-C", str(mwt), "merge", "--abort"],
                       timeout=30)
                    return {"merged": False,
                            "error": (r.stderr or r.stdout).strip()[:200]
                                     or "merge failed"}
                sh(["git", "-C", str(mwt), "merge", "--abort"],
                   timeout=30)
                return {"merged": False, "conflicts": conflicts}
            if "Already up to date" in (r.stdout or ""):
                # the head reached base between _merge_head's ancestry
                # check and this merge — a no-op merge must not report
                # a fresh merge sha nor push anything
                return {"merged": True, "already": True,
                        "sha": dr._rev_parse(mwt, "HEAD")}
            shadows = dr.shadow_paths(mwt, base_ref, "HEAD")
            if shadows:
                # gitignored-dir shadow (card dispatch-gitignore-shadow-
                # guard) — the 2026-10-10 .venv incident class. The merge
                # is clean but the tree must not reach origin.
                return {"merged": False, "shadows": shadows}
            yaml_err = _check_job_yaml_valid(mwt, base_ref)
            if yaml_err:
                return {"merged": False,
                        "error": f"invalid job YAML: {yaml_err[:200]}"}
            push = sh(["git", "-C", str(mwt), "push", "-q", "origin",
                       f"HEAD:{base}"], timeout=90)
            if push.returncode == 0:
                return {"merged": True,
                        "sha": dr._rev_parse(mwt, "HEAD")}
            if attempt == 2:
                return {"merged": False,
                        "error": (f"push: "
                                  f"{(push.stderr or push.stdout).strip()[:200]}")}
            # remote moved between fetch and push — resync once, retry
            sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
               timeout=60)
            sh(["git", "-C", str(mwt), "reset", "-q", "--hard",
                base_ref], timeout=30)
        return {"merged": False, "error": "unreachable"}
    finally:
        sh(["git", "-C", str(repo), "worktree", "remove", "--force",
            str(mwt)], timeout=30)
        if mwt.exists():
            # remove refused (ignored files in the tree) or the dir
            # never registered as a worktree (add failed) — rmtree is
            # the guaranteed cleanup; prune then drops the stale
            # admin entry
            _rmtree(mwt)
        sh(["git", "-C", str(repo), "worktree", "prune"], timeout=30)
        _ACTIVE_MWTS.discard(mwt)


# ------------------------------------------- dispatch-outcome archive
#
# Card repo-root-hygiene-archive-1-850-dispatch-f4e282 (OPS-3165):
# sessions drop dispatch-outcome-<tid>.md at the repo root as a
# completion marker, and nothing used to retire them — the root listing
# hit GitHub's 1,000-file truncation. Aged root docs move to
# docs/dispatch-outcomes/<YYYY-MM>/ from a throwaway worktree pushed
# HEAD:<base>, the same shape as merge_strict. In-flight tids stay at
# root: consumers only read outcome docs for live sessions, and
# _outcome_doc_text already falls back to a recursive tid match for
# archived ones. Age comes from the filename timestamp (the tid date);
# names whose date is missing or future-dated (runner clock bugs, e.g.
# the dispatch-outcome-2569* series) fall back to last-commit time.
OUTCOME_ARCHIVE_DIR = "docs/dispatch-outcomes"
OUTCOME_ARCHIVE_DAYS = float(os.environ.get(
    "MERGE_SWEEP_OUTCOME_ARCHIVE_DAYS", "7")) * 86400


def _outcome_doc_ts(repo: Path, ref: str, name: str) -> float | None:
    """Epoch timestamp for a root outcome doc — filename YYYYMMDD when
    it parses to a sane (non-future) date, else last-commit time."""
    m = re.match(r"dispatch-outcome-(\d{4})(\d{2})(\d{2})-", name)
    if m:
        try:
            d = datetime(int(m[1]), int(m[2]), int(m[3]))
            if d.date() <= datetime.now().date():
                return d.replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    r = sh(["git", "-C", str(repo), "log", "-1", "--format=%ct",
            ref, "--", name], timeout=30)
    try:
        return float((r.stdout or "").strip())
    except ValueError:
        return None


def archive_outcome_docs(dry: bool) -> int:
    """Move root dispatch-outcome-*.md docs older than
    OUTCOME_ARCHIVE_DAYS into docs/dispatch-outcomes/<YYYY-MM>/ and
    push HEAD:<base>. Returns the number moved (0 on skip/failure —
    archival must never break the sweep)."""
    repo = CHABA_REPO
    r = sh(["git", "-C", str(repo), "symbolic-ref", "--short",
            "refs/remotes/origin/HEAD"], timeout=15)
    base = (r.stdout or "").strip().split("/")[-1] or "master"
    base_ref = f"origin/{base}"
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=60)
    names = [n for n in (sh(
        ["git", "-C", str(repo), "ls-tree", "--name-only", base_ref],
        timeout=60).stdout or "").split()
        if re.match(r"dispatch-outcome-.*\.md$", n)]
    now = time.time()
    stale = []
    for n in names:
        ts = _outcome_doc_ts(repo, base_ref, n)
        if ts is not None and now - ts > OUTCOME_ARCHIVE_DAYS:
            stale.append((n, ts))
    if not stale:
        return 0
    if dry:
        for n, _ts in stale:
            print(f"  [dry] would archive {n}")
        return len(stale)
    mwt = Path(tempfile.mkdtemp(prefix=MWT_PREFIX))
    _ACTIVE_MWTS.add(mwt)
    try:
        r = sh(["git", "-C", str(repo), "worktree", "add", "--detach",
                str(mwt), base_ref], timeout=60)
        if r.returncode != 0:
            print(f"merge-sweep: outcome-archive worktree add failed: "
                  f"{r.stderr.strip()[:200]}")
            return 0
        moved = 0
        for n, ts in stale:
            ym = datetime.fromtimestamp(ts, tz=timezone.utc) \
                .strftime("%Y-%m")
            dest = Path(mwt) / OUTCOME_ARCHIVE_DIR / ym / n
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            mv = sh(["git", "-C", str(mwt), "mv", "--", n,
                     str(dest.relative_to(mwt))], timeout=30)
            if mv.returncode == 0:
                moved += 1
        if not moved:
            return 0
        c = sh(["git", "-C", str(mwt), "-c", "user.name=merge-sweep",
                "-c", "user.email=merge-sweep@chaba.local",
                "commit", "--no-verify", "-qm",
                f"merge-sweep: archive {moved} dispatch-outcome doc(s)"
                f" -> {OUTCOME_ARCHIVE_DIR}/"], timeout=60)
        if c.returncode != 0:
            print(f"merge-sweep: outcome-archive commit failed: "
                  f"{(c.stderr or c.stdout).strip()[:200]}")
            return 0
        for attempt in (1, 2):
            if attempt == 2:
                # remote moved between fetch and push — rebase the single
                # archive commit onto the fresh tip and retry once
                rb = sh(["git", "-C", str(mwt), "rebase", base_ref],
                        timeout=60)
                if rb.returncode != 0:
                    sh(["git", "-C", str(mwt), "rebase", "--abort"],
                       timeout=30)
                    print("merge-sweep: outcome-archive rebase failed: "
                          f"{(rb.stderr or rb.stdout).strip()[:200]}")
                    return 0
            push = sh(["git", "-C", str(mwt), "push", "-q", "origin",
                       f"HEAD:{base}"], timeout=90)
            if push.returncode == 0:
                print(f"merge-sweep: archived {moved} dispatch-outcome "
                      f"doc(s) -> {OUTCOME_ARCHIVE_DIR}/")
                return moved
            if attempt == 2:
                print(f"merge-sweep: outcome-archive push failed: "
                      f"{(push.stderr or push.stdout).strip()[:200]}")
                return 0
            sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
               timeout=60)
        return 0
    finally:
        sh(["git", "-C", str(repo), "worktree", "remove", "--force",
            str(mwt)], timeout=30)
        if mwt.exists():
            _rmtree(mwt)
        sh(["git", "-C", str(repo), "worktree", "prune"], timeout=30)
        _ACTIVE_MWTS.discard(mwt)


# ------------------------------------------------------------- sweep
def gc_runner_worktree(card: dict, runner: str, probe: dict,
                       head: str, tid: str, dry: bool) -> bool:
    """Clean the runner's session worktree after this host landed its
    head on origin/<base> (card dispatch-worktree-gc — the salvage path
    leaves the runner's tree behind otherwise). `head` is the sha this
    host merged/pushed — the probe removes the tree only when it is
    clean and fully inside that sha, so nothing unmerged is ever lost;
    a dirty or ahead-of-merge tree is simply kept (weekly
    devin-dispatch-prune stays the backstop). One comms line records the
    removal; unreachable runners retry on a later pass. KANBAN_WTGC=0
    disables."""
    if os.environ.get("KANBAN_WTGC", "1") == "0":
        return False
    # profile-run sessions keep their worktree: the gitignored run dir
    # (run.json/events.jsonl/manifest/artifact) IS the deliverable's
    # evidence — taskdir/artifact.out is only the durable copy, and a
    # pending closeout still needs the tree. dispatch-wt-sweep's
    # forensic window reaps it later (ops-merge-gate-gitignored-
    # artifact).
    if profile_run_gate(probe or {}, card)[0] != "none":
        return False
    wt = str(probe.get("worktree") or "")
    if not wt or not probe.get("wt_exists") or not head:
        return False
    if dry:
        print(f"  [dry] {card.get('id')}: would GC session worktree "
              f"{wt} on {runner or HOST}")
        return True
    r = runner_probe(runner, REMOTE_GC_PROBE, wt,
                     str(probe.get("branch") or ""), head, tid)
    if not isinstance(r, dict) or not r.get("removed"):
        return False
    kept = (f"; kept branch {r['kept_branch']}"
            if r.get("kept_branch") else "")
    card_note(card["id"],
              "merge-sweep GC: removed "
              + ", ".join(str(x) for x in r["removed"])
              + f" on {runner or HOST}{kept}", dry)
    return True


def _comms_task_id(card: dict) -> str:
    """Newest devin-task-<id> mentioned in card comms — canonical impl
    dispatch_repos.comms_task_id (kept as a named local for the call
    sites that read better with the underscore)."""
    return dr.comms_task_id(card)


def task_id_for(card: dict, runner: str) -> str:
    """action.task_id -> claim.session -> comms 'devin-task-<id>' line ->
    runner-agent state.json on the runner host — canonical impl
    dispatch_repos.session_task_id (board-api session delivery shares
    the same order)."""
    return dr.session_task_id(card, runner, self_host=HOST)


def runner_for(card: dict, tid: str) -> str:
    a = _act(card)
    r = str(a.get("runner") or "").strip()
    if r:
        return r
    for m in card.get("comms") or []:
        text = str(m.get("text") or "")
        hit = re.search(
            rf"started devin-task-{re.escape(tid)} on (\S+)", text)
        if hit:
            return hit.group(1).rstrip("()")
    return ""


def flag_once(card: dict, key: str, text: str, dry: bool,
              val=None) -> bool:
    """Post comms only the first time a condition is seen (action.sweep
    stamp); returns True when it fired. Silent on terminal cards — the
    sweep does not annotate cards it did not open."""
    a = _act(card)
    if (a.get("sweep") or {}).get(key):
        return False
    if terminal(card):
        return False
    card_note(card["id"], text, dry)
    stamp(card["id"], key, val if val is not None else now(), dry)
    return True


# ------------------------------------------------- approved-apply hold
# merge-sweep-auto-close-pending-approved-apply (the 2026-12-13 -> 19
# idc02-aide burn, KNB-2689): an ANSWERED request whose answer approves
# a gated/manual apply step (ansible playbook, prod config change,
# service stop) is not executed by the merge — landing the code is only
# half the job. close_hold_reason already blocks OPEN requests; an
# answered one used to release the close even while awaiting_action
# stayed set and no apply evidence existed — the card auto-closed 5min
# after Tony's approvals and the ~194G/day aide scan ran 6 more days.
# A verified card now holds in review while a fresh answered apply-type
# ask lacks post-answer execution evidence; the window bounds the hold
# so a never-executed apply surfaces for triage (stale-close warning)
# instead of parking the card forever.
APPLY_ANSWER_WINDOW_D = 14.0

# request-id prefixes another component executes — their answers are
# never generic apply approvals (same ownership split answer-sweep
# keeps; spec-compose asks are process artifacts).
_OWNED_ASK_PREFIXES = ("lab-review", "merge-conflict", "spec-compose")

_APPLY_INTENT_RE = re.compile(
    r"\b(apply|applies|applying|applied|deploy\w*|execut\w*|ansible|"
    r"playbook|provision\w*|roll ?outs?|systemctl|restart\w*|reboot|"
    r"install\w*|upgrad\w*|patch\w*|cut ?over|go live|push to prod)\b",
    re.I)
# a declined/deferred answer is NOT an approved apply — veto before the
# intent scan so 'Hold — do not apply' can't hold the card hostage.
_APPLY_NEG_STRONG_RE = re.compile(
    r"\b(reject\w*|declin\w*|deny|denied|refuse\w*|hold|postpone\w*|"
    r"skip\w*|don'?t|do not|does not|did not|not yet|never|cancel\w*|"
    r"abort\w*)\b", re.I)
_APPLY_NEG_HEAD_RE = re.compile(r"\bno\b", re.I)  # head segment only
_APPLY_ASSENT_RE = re.compile(
    r"^\W*(yes|yeah|yep|yup|ok|okay|approve[sd]?|confirm(?:ed)?|"
    r"proceed|go|lgtm|sounds good|option\s*[a-z0-9]+|[a-z]\)?|[0-9]+|"
    r"the\s+\w+\s+(one|option))\b", re.I)
# post-answer comms that count as the apply having run: an ansible/apply
# line carrying a success token. --check/check=True lines are excluded
# — a dry-run rc=0 is not an apply.
_APPLY_EVIDENCE_RE = re.compile(
    r"(ansible-run|ansible-playbook|\bansible\b|\bapply\b|\bapplied\b|"
    r"\bapplying\b|\bdeploy\w*\b|\bexecut\w*\b)"
    r"[^\n]{0,160}?"
    r"(\brc=0\b|\brc 0\b|\bsuccess\w*\b|\bexecuted\b|\bapplied\b|"
    r"\bok\b|\bcompleted\b|changed=\d+|apply=True|"
    r"audit_aide_apply=true)", re.I)
_APPLY_CHECK_RE = re.compile(r"--check\b|check=True|check_mode", re.I)


def _apply_window_days() -> float:
    try:
        return max(0.0, float(os.environ.get(
            "MERGE_SWEEP_APPLY_ANSWER_DAYS", str(APPLY_ANSWER_WINDOW_D))))
    except (TypeError, ValueError):
        return APPLY_ANSWER_WINDOW_D


def _norm_txt(s) -> str:
    return " ".join(str(s or "").split())


def _answered_unexecuted_asks(card: dict) -> list:
    """(kind, ask) pairs — requests[] entries plus the card-level ask
    that are status=answered with no `executed` stamp. The same set
    answer-sweep.pending() triages, minus the owned prefixes whose
    executors stamp `executed` themselves."""
    out = []
    for r in card.get("requests") or []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "")
        if any(rid.startswith(p) for p in _OWNED_ASK_PREFIXES):
            continue
        if r.get("status") == "answered" and not r.get("executed"):
            out.append(("request", r))
    ask = card.get("ask")
    if isinstance(ask, dict) and ask.get("status") == "answered" \
            and not ask.get("executed"):
        out.append(("ask", ask))
    return out


def _apply_answer_ts(card: dict, kind: str, req: dict):
    """Epoch of the (re-)answer. ask.answered_at first; requests[]
    carry no answered_at so recover it from the 'answered <rid>:' /
    're-answered <rid>:' comms line (newest wins). Falls back to the
    ask's own `at` — the raise time, an underestimate that only ever
    lengthens the hold."""
    if kind == "ask":
        t = _ts_epoch(req.get("answered_at"))
        if t is not None:
            return t
    rid = str(req.get("id") or "ask")
    pat = re.compile(r"^(?:re-)?answered\s+" + re.escape(rid)
                     + r"\s*:")
    for m in reversed(card.get("comms") or []):
        if pat.match(str(m.get("text") or "")):
            return _ts_epoch(m.get("at"))
    return _ts_epoch(req.get("at"))


def _apply_signal(req: dict) -> str:
    """'answer'|'option'|'ask'|'' — does this answered ask approve a
    gated/manual apply step? The intent word must appear in the answer
    itself, in the exact option the answer resolved to, or (bare
    assent answers like 'yes'/'option b') in the ask text — a design
    question whose ask merely mentions 'deploy' doesn't qualify."""
    ans = str(req.get("answer") or "")
    head = re.split(r"\s+[—–-]\s+|\s*—\s*", ans, maxsplit=1)[0]
    if _APPLY_NEG_STRONG_RE.search(ans) \
            or _APPLY_NEG_HEAD_RE.search(head):
        return ""
    if _APPLY_INTENT_RE.search(ans):
        return "answer"
    norm_ans = _norm_txt(ans).lower().strip(" .!*")
    for o in req.get("options") or []:
        texts = ([str(o.get("id") or ""), str(o.get("label") or "")]
                 if isinstance(o, dict) else [str(o)])
        for t in texts:
            t = t.strip()
            if t and _norm_txt(t).lower().strip(" .!*") == norm_ans \
                    and _APPLY_INTENT_RE.search(t):
                return "option"
    ask = str(req.get("ask") or req.get("question") or "")
    if ask and _APPLY_ASSENT_RE.match(ans.strip()) \
            and _APPLY_INTENT_RE.search(ask):
        return "ask"
    return ""


def _apply_evidence(card: dict, since_ts) -> str:
    """First post-answer comms line that looks like the apply ran —
    '' when none. Undated lines can't be ordered, so they never count
    (an evidence miss only ever lengthens the hold, the safe side)."""
    if since_ts is None:
        return ""
    for m in card.get("comms") or []:
        t = _ts_epoch(m.get("at"))
        if t is None or t <= since_ts:
            continue
        text = str(m.get("text") or "")
        if _APPLY_CHECK_RE.search(text):
            continue
        if _APPLY_EVIDENCE_RE.search(text):
            return text[:120]
    return ""


def _apply_ask_state(card: dict, kind: str, req: dict) -> tuple:
    """('pending'|'stale'|'clear', detail) for one answered ask.
    pending = apply-type answer inside the window with no observed
    execution — blocks auto-close. stale = same but past the window —
    close proceeds with a warning comm. clear = not apply-type, or
    execution evidence exists post-answer."""
    sig = _apply_signal(req)
    if not sig:
        return "clear", ""
    rid = str(req.get("id") or "ask")
    ans = _norm_txt(req.get("answer"))[:60]
    det = f"{rid} ({sig}: {ans!r})"
    ts = _apply_answer_ts(card, kind, req)
    if _apply_evidence(card, ts):
        return "clear", ""
    age_d = (time.time() - ts) / 86400.0 if ts is not None else 0.0
    if age_d <= _apply_window_days():
        return "pending", det
    return "stale", det


def pending_apply_answer(card: dict) -> str:
    """Detail of the first fresh answered-apply ask with no execution
    evidence — '' when the card may close."""
    for kind, req in _answered_unexecuted_asks(card):
        st, det = _apply_ask_state(card, kind, req)
        if st == "pending":
            return det
    return ""


def stale_apply_answer(card: dict) -> str:
    """Same scan for asks past the window — the close proceeds but the
    caller warns that an approved apply was never observed running."""
    for kind, req in _answered_unexecuted_asks(card):
        st, det = _apply_ask_state(card, kind, req)
        if st == "stale":
            return det
    return ""


# ------------------------------------------------- spec coverage gate
# dispatch-closeout-spec-coverage-gate (OPS-2660 trading-trendline-
# god-family): verified used to mean "the branch merged" — a phase-0-
# scoped dispatch silently closed a 5-phase card (funnel/backtest/
# paper/verdict never ran until OPS-2692 was hand-carded). The outcome
# doc now declares spec_coverage: per-item done|partial|not-done; this
# gate reads it off origin/<base> and holds the close while items
# remain uncovered, auto-carding the gap once. Coverage that was never
# declared only holds when the spec itself looks multi-deliverable
# (PHASE n markers or several section headers) — single-shot specs
# skip the ritual. kanban-act's gate_hold_reason calls the same
# spec_coverage_hold_reason so EVERY verified->done path applies it.

_COV_CACHE: dict = {}


def _spec_needs_coverage(spec: str) -> bool:
    """Does this spec plausibly enumerate multiple deliverables —
    'PHASE n' markers or >=3 section-header-ish lines? Single-shot
    specs skip the coverage ritual entirely."""
    if re.search(r"\bphases?\s+\d", spec or "", re.I):
        return True
    heads = re.findall(
        r"(?im)^[ \t]*[A-Z][A-Z0-9 /&'()_—-]{3,60}:", spec or "")
    return len({h.strip().rstrip(":").strip() for h in heads}) >= 3


def _spec_section_names(spec: str, limit: int = 6) -> list:
    """Best-effort spec item names for hold/card text when the outcome
    doc can't name them — 'PHASE n — title' markers and CAPS headers."""
    names = []
    for m in re.finditer(
            r"(?im)^[ \t]*(?:#+\s*)?(phase\s+\d+[^\n:]{0,70})",
            spec or ""):
        names.append(m.group(1).strip())
    for m in re.finditer(
            r"(?im)^[ \t]*([A-Z][A-Z0-9 /&'()_—-]{3,60}):", spec or ""):
        names.append(m.group(1).strip().rstrip(":"))
    seen, out = set(), []
    for n in names:
        k = n.lower()
        if k not in seen:
            seen.add(k)
            out.append(n[:90])
    return out[:limit] or ["(spec sections unenumerated)"]


def _outcome_doc_text(repo: Path, base_ref: str,
                      tid: str) -> tuple:
    """(name|None, text|None) — this session's dispatch-outcome doc on
    base_ref. Root-level exact name first, then any root doc naming the
    tid, then a recursive tid match (docs/-nested outcomes exist)."""
    names = (sh(["git", "-C", str(repo), "ls-tree", "--name-only",
                 base_ref], timeout=60).stdout or "").split()
    cands = [n for n in names if n.startswith("dispatch-outcome-")
             and n.endswith(".md")]
    exact = f"dispatch-outcome-{tid}.md"
    pick = exact if exact in cands else next(
        (n for n in sorted(cands) if tid in n), None)
    if pick is None:
        r = sh(["git", "-C", str(repo), "ls-tree", "-r", "--name-only",
                base_ref], timeout=60)
        cands = [n for n in (r.stdout or "").split()
                 if "dispatch-outcome-" in n and n.endswith(".md")
                 and tid in n]
        pick = sorted(cands)[0] if cands else None
    if not pick:
        return None, None
    r = sh(["git", "-C", str(repo), "show", f"{base_ref}:{pick}"],
           timeout=30)
    return pick, (r.stdout if r.returncode == 0 else None)


def _spec_coverage_gap_uncached(card: dict, repo: Path, base_ref: str,
                                tid: str, fresh: bool) -> dict | None:
    spec = str(card.get("spec") or "")
    needs = _spec_needs_coverage(spec)
    name, text = _outcome_doc_text(repo, base_ref, tid)
    if text is None:
        # no readable outcome doc: only a multi-deliverable spec on a
        # FRESH base ref is a provable coverage gap — a failed fetch
        # leaves the ref possibly pre-merge, so don't hold on it
        if needs and fresh:
            return {"kind": "missing_doc", "tid": tid, "doc": None,
                    "uncovered": _spec_section_names(spec)}
        return None
    cov = dr.outcome_spec_coverage(text)
    if cov is None:
        if needs:
            return {"kind": "undeclared", "tid": tid, "doc": name,
                    "uncovered": _spec_section_names(spec)}
        return None
    if cov["uncovered"]:
        return {"kind": "uncovered", "tid": tid, "doc": name,
                "uncovered": cov["uncovered"], "items": cov["items"]}
    return None


def spec_coverage_gap(card: dict) -> dict | None:
    """The verified card's spec-coverage verdict — None when coverage
    is proven or not assessable; else {"kind": "uncovered"|
    "undeclared"|"missing_doc", "uncovered": [item,...], "doc":
    name|None, "tid": tid}.

    Reads dispatch-outcome-<tid>.md off origin/<base> in the card's
    served repo — any verified card's merge already landed it there.
    Cached per (cid, tid, repo, base tip): outcome docs are immutable
    post-merge and this runs inside the board flock on the drain path,
    so the git work must happen at most once per base state."""
    cid = str(card.get("id") or "")
    if not cid:
        return None
    try:
        a = _act(card)
        tid = task_id_for(card, str(a.get("runner") or ""))
        if not tid:
            return None
        repo_name = dr.canon_repo(str(a.get("repo") or "chaba"))
        repo = served_repo(repo_name)
        if repo is None:
            return None
        base = (dr.repos().get(repo_name) or {}).get(
            "default_branch") or "master"
        base_ref = f"origin/{base}"

        def _key(sha: str) -> tuple:
            return (cid, tid, str(repo), sha)

        sha_pre = dr._rev_parse(repo, base_ref)
        kpre = _key(sha_pre)
        if kpre in _COV_CACHE:
            return _COV_CACHE[kpre]
        # refresh the base ref (bounded; a stale ref can predate the
        # merge that carried the outcome doc) — a failed fetch just
        # means 'fresh' is unknown, which _spec_coverage_gap_uncached
        # uses to stay conservative about missing-doc holds
        fr = sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
                timeout=30)
        sha = dr._rev_parse(repo, base_ref)
        key = _key(sha)
        if key in _COV_CACHE:
            if key != kpre:
                _COV_CACHE[kpre] = _COV_CACHE[key]
            return _COV_CACHE[key]
        gap = _spec_coverage_gap_uncached(
            card, repo, base_ref, tid, fresh=(fr.returncode == 0))
        _COV_CACHE[key] = gap
        if key != kpre:
            _COV_CACHE[kpre] = gap
        if len(_COV_CACHE) > 200:
            for k in list(_COV_CACHE)[:100]:
                _COV_CACHE.pop(k, None)
        return gap
    except Exception:
        return None


def spec_coverage_hold_reason(card: dict) -> str:
    """'' when the card may close; otherwise the hold reason naming the
    uncovered/unverified spec items — shared by close_hold_reason
    (merge-sweep drain) and kanban-act's gate_hold_reason so every
    verified->done path applies the same spec-coverage gate."""
    try:
        gap = spec_coverage_gap(card)
    except Exception:
        return ""
    if not gap:
        return ""
    items = gap.get("uncovered") or []
    names = ", ".join(f'"{u[:60]}"' for u in items[:5])
    if len(items) > 5:
        names += f" +{len(items) - 5} more"
    doc = gap.get("doc") or "no outcome doc"
    if gap.get("kind") == "uncovered":
        return (f"spec coverage incomplete — {doc} declares "
                f"not-done/partial: {names}")
    if gap.get("kind") == "undeclared":
        return (f"multi-item spec but {doc} has no spec_coverage "
                f"declaration — coverage unverified: {names}")
    return (f"multi-item spec but no dispatch-outcome doc for "
            f"{gap.get('tid')} on origin — coverage unverifiable: "
            f"{names}")


def _spec_gap_child_id(cid: str) -> str:
    """Deterministic '<cid>-spec-gap' child id, always <=60 chars.

    The old f"{cid}-spec-gap"[:60] returned cid itself once cid reached
    60 chars — the /card POST then 400'd 'already exists' on the
    parent's own id every sweep (the 2026-12-22 -spe spam loop), and
    mid-length cids got a silently truncated '-spec'/'-spec-g' suffix.
    When the plain suffix doesn't fit whole, a stable sha1 tail keeps
    the child unique, deterministic (dedupe-safe), and self-describing.
    """
    child = f"{cid}-spec-gap"
    if len(child) <= 60:
        return child
    digest = hashlib.sha1(cid.encode("utf-8")).hexdigest()[:6]
    return f"{cid[:44]}-spec-gap-{digest}"


_SPEC_GAP_ITEMS_RE = re.compile(
    r"UNCOVERED SPEC ITEMS:\n(.*?)\n?--- parent spec", re.S)


def _spec_gap_sig(items) -> str:
    """Stable signature of an uncovered-items set — sorted +
    whitespace-normalized so a reworded-but-identical remainder still
    dedupes against the card that already carries it."""
    norm = sorted(" ".join(str(u or "").split()) for u in items)
    return hashlib.sha1("\n".join(norm).encode("utf-8")).hexdigest()[:16]


def _embedded_gap_sig(card: dict) -> str:
    """Signature of the UNCOVERED SPEC ITEMS block an auto-carded
    spec-gap child carries in its spec — '' when absent (hand-carded
    remainders without the block can't be signature-matched)."""
    m = _SPEC_GAP_ITEMS_RE.search(str(card.get("spec") or ""))
    if not m:
        return ""
    items = [ln.lstrip()[1:].strip()
             for ln in m.group(1).splitlines()
             if ln.lstrip().startswith("-")]
    items = [i for i in items if i]
    return _spec_gap_sig(items) if items else ""


def _live_gap_dup(cid: str, sig: str,
                  by_id: dict | None) -> str:
    """Id of a live (non-terminal) spec-gap card already carrying an
    identical uncovered-items set — '' when none or the board isn't in
    scope. A second auto-card for the same remainder is a duplicate
    dispatch vehicle (2026-12-22: the -spe card re-carded its parent's
    two items)."""
    if not sig or not by_id:
        return ""
    for c in by_id.values():
        if not isinstance(c, dict):
            continue
        other = str(c.get("id") or "")
        if not other or other == cid or terminal(c):
            continue
        tags = {str(t).lower() for t in (c.get("tags") or [])}
        if "spec-gap" not in other.lower() and "spec-gap" not in tags:
            continue
        if _embedded_gap_sig(c) == sig:
            return other
    return ""


# ------------------------------------------------- chain budget state
# Ancestry is read from the card's own spec, never parsed out of the id:
# every auto-carded child opens with 'REMAINDER of <parent-cid>' +
# 'Parent card: docs/ssot/kanban/cards/<cid>.yml', both carrying the
# FULL untruncated parent id — immune to the legacy '-spec-gap'
# suffixes, the pre-#394 '-spe' truncation, and the '-spec-gap-<sha6>'
# hash ids whose 44-char prefix makes position unrecoverable from the
# id alone. A 'spec-gap-chain:' marker line carries gen/run forward so
# the budget survives ancestors aging out of cards/ (cap archive).
_SPEC_ID_RE = r"[a-z0-9][a-z0-9-]{0,63}"
_SPEC_GAP_HEAD_RE = re.compile(r"^(.*?)--- parent spec", re.S)
_SPEC_GAP_PARENT_RES = (
    # line-anchored: the auto-card template opens the spec with this
    # line; '- REMAINDER of' item text can't match
    re.compile(rf"^REMAINDER of ({_SPEC_ID_RE})\b", re.M),
    re.compile(rf"^Parent card:\s*docs/ssot/kanban/cards/"
               rf"({_SPEC_ID_RE})\.yml", re.M),
)
_SPEC_GAP_MARKER_RE = re.compile(
    r"^spec-gap-chain:\s*gen=(\d+)\s+root=(\S+)\s+sig=([0-9a-f]{8,64})"
    r"\s+run=(\d+)", re.M)
# id-suffix floor for depth when spec ancestry is unavailable: counts
# '-spec-gap' / '-spec-gap-<sha6>' segments plus a truncated '-spe'-
# style tail from the pre-#394 [:60] bug. A lower bound only — the
# spec-walk and marker carry the authoritative count.
_SPEC_GAP_ID_SEG_RE = re.compile(r"-spec-gap(?:-[0-9a-f]{6})?")
_SPEC_GAP_ID_TAIL_RE = re.compile(r"-(?:spe|spec-g|spec-ga|spec)$")


def _spec_gap_head(card: dict) -> str:
    """The card's own spec header — everything before the embedded
    '--- parent spec (context) ---' slice, so nested ancestor blocks
    can't spoof parent/marker lines."""
    spec = str(card.get("spec") or "")
    m = _SPEC_GAP_HEAD_RE.search(spec)
    # 800 chars covers the REMAINDER-of/Parent-card/marker header lines
    # while staying clear of the UNCOVERED items, whose free text could
    # otherwise spoof a 'kanban/cards/<id>.yml' parent link
    return (m.group(1) if m else spec)[:800]


def _spec_gap_parent_id(card: dict) -> str:
    """Parent card id from the auto-card header — '' for roots and
    hand-carded specs that lack the REMAINDER-of template."""
    head = _spec_gap_head(card)
    for rx in _SPEC_GAP_PARENT_RES:
        m = rx.search(head)
        if m:
            return m.group(1)
    return ""


def _spec_gap_marker(card: dict) -> dict | None:
    """The 'spec-gap-chain: gen=.. root=.. sig=.. run=..' line new
    auto-cards carry — {"gen","root","sig","run"} or None."""
    m = _SPEC_GAP_MARKER_RE.search(_spec_gap_head(card))
    if not m:
        return None
    return {"gen": int(m.group(1)), "root": m.group(2),
            "sig": m.group(3), "run": int(m.group(4))}


def _is_spec_gap_member(card: dict) -> bool:
    """Whether a card counts as a spec-gap generation: it carries a
    parent link, an embedded uncovered-items block, or a spec-gap
    id/tag."""
    if _spec_gap_parent_id(card) or _embedded_gap_sig(card):
        return True
    cid = str(card.get("id") or "").lower()
    if "spec-gap" in cid:
        return True
    tags = {str(t).lower() for t in (card.get("tags") or [])}
    return "spec-gap" in tags


def _spec_gap_id_depth(cid: str) -> int:
    """Lower-bound generation count from the id's spec-gap segments —
    used only when spec ancestry can't be walked."""
    cid = cid.lower()
    n = len(_SPEC_GAP_ID_SEG_RE.findall(cid))
    if _SPEC_GAP_ID_TAIL_RE.search(cid):
        n += 1
    return n


def _spec_gap_walk_state(card: dict, by_id: dict,
                         sig: str) -> dict:
    """Chain position from a live spec-walk: follow each card's
    REMAINDER-of parent pointer through by_id (any column — terminal
    ancestors still spent their dispatch). depth = spec-gap members
    visible; run = trailing identical-sig reports ending at `sig`'s
    report, where each member's embedded block is its parent's
    reported set."""
    nodes = [card]
    seen = {str(card.get("id") or "")}
    pid = _spec_gap_parent_id(card)
    hops = 0
    while pid and pid not in seen and hops < _SPEC_GAP_WALK_MAX:
        parent = by_id.get(pid)
        if not isinstance(parent, dict):
            break    # ancestor left cards/ (cap archive) — partial walk
        nodes.append(parent)
        seen.add(pid)
        pid = _spec_gap_parent_id(parent)
        hops += 1
    members = [n for n in reversed(nodes) if _is_spec_gap_member(n)]
    seq = [_embedded_gap_sig(n) for n in members] + [sig]
    run = 0
    for s in reversed(seq):
        if s and s == sig:
            run += 1
        else:
            break
    return {"depth": len(members), "run": run,
            "root": str(nodes[-1].get("id") or "") if nodes else ""}


def _spec_gap_chain_state(card: dict, by_id: dict | None,
                          sig: str) -> dict:
    """{depth, run, root} for the spec-gap budget — the most
    conservative (largest) estimate across the three signals:

      marker — the 'spec-gap-chain' line new children carry forward,
               combined with this report's sig vs the card's target
               (same target -> run+1, changed -> run resets to 1);
      walk   — live by_id ancestry (exact while ancestors exist);
      floor  — id-suffix depth + a minimal same-target run hint, for
               legacy cards whose ancestry is out of reach.

    Every estimator is a lower bound, so element-wise max stays a
    lower bound — it can under-count a broken chain but never invent
    progress."""
    est = {"depth": 0, "run": 1, "root": str(card.get("id") or "")}
    target = _embedded_gap_sig(card)
    if target and target == sig:
        est["run"] = 2    # parent reported this set, card re-reports it
    mk = _spec_gap_marker(card)
    if mk:
        est["depth"] = max(est["depth"], mk["gen"])
        mrun = mk["run"] + 1 if mk["sig"] == sig else 1
        est["run"] = max(est["run"], mrun)
        est["root"] = mk["root"] or est["root"]
    if by_id:
        w = _spec_gap_walk_state(card, by_id, sig)
        est["depth"] = max(est["depth"], w["depth"])
        est["run"] = max(est["run"], w["run"])
        est["root"] = w["root"] or est["root"]
    est["depth"] = max(est["depth"], _spec_gap_id_depth(
        str(card.get("id") or "")))
    return est


def _spec_gap_budget_rid(card: dict) -> str:
    n = sum(1 for r in card.get("requests") or []
            if isinstance(r, dict)
            and str(r.get("id") or "")
            .startswith("spec-gap-budget"))
    return "spec-gap-budget" if n == 0 else f"spec-gap-budget-{n + 1}"


def _spec_gap_budget_ask(card: dict, info: dict,
                         uncovered: list) -> str:
    items = [str(u) for u in uncovered][:3]
    why = (f"{info['run']} consecutive dispatches re-reported the same "
           f"{len(uncovered)}-item uncovered set"
           if info.get("run", 0) > SPEC_GAP_SAME_RUN else
           f"chain reached {info['depth']} spec-gap generations "
           f"(cap {SPEC_GAP_MAX_DEPTH})")
    tail = (" Items: " + "; ".join(i[:80] for i in items) + "."
            if items else "")
    return (f"spec-gap chain budget exhausted on {card.get('id')}: "
            f"{why}{tail} merge-sweep stopped auto-carding follow-ups "
            "— the remainder stays on this card; pick a lane.")


def _spec_gap_budget_hold(card: dict, info: dict,
                          uncovered: list, dry: bool) -> None:
    """Requirement-4 gate: an exhausted budget leaves the card held
    (review via the spec-coverage hold) behind ONE open board request
    with clickable options — re-raised only after a prior one was
    answered, so each human-approved retry costs a fresh decision and
    the automation never self-spends."""
    for r in card.get("requests") or []:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "")
        if (rid.startswith("spec-gap-budget")
                and (r.get("status") or "open") == "open"):
            return
    rid = _spec_gap_budget_rid(card)
    ask = _spec_gap_budget_ask(card, info, uncovered)
    opts = [
        {"id": "retry", "action": "retry",
         "label": "one more dispatch on this remainder ★"},
        {"id": "hold", "action": "hold",
         "label": "hold — park the remainder in backlog"},
        {"id": "close", "action": "close",
         "label": "close — accept the uncovered remainder"},
    ]
    suggested = "retry — one more dispatch on this remainder ★"
    if dry:
        print(f"  [dry] request {card.get('id')}/{rid}: {ask[:120]}")
        return
    r = api_post("/request", {"id": card.get("id"), "from": "chaba",
                              "ask": ask, "request_id": rid,
                              "options": opts, "suggested": suggested})
    if not r.get("error"):
        return

    def add(c):
        reqs = c.setdefault("requests", [])
        if any(isinstance(x, dict) and x.get("id") == rid
               for x in reqs):
            return False
        reqs.append({"id": rid, "ask": ask, "status": "open",
                     "options": opts, "suggested": suggested,
                     "at": now(), "from": "chaba"})
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba",
             "text": f"raised request {rid}: {ask[:120]}"})
    locked_edit(str(card.get("id") or ""), add)


def _maybe_card_spec_gap(card: dict, gap: dict | None,
                         dry: bool,
                         by_id: dict | None = None) -> None:
    """Auto-card the uncovered remainder (the done-when's 'gap is
    carded automatically' branch): one '<cid>-spec-gap' card carrying
    the parent's spec + the declared-uncovered items, deduped by
    action.sweep.spec_cov_carded. API-down leaves the hold + comms —
    never blocks the drain. `by_id` (all board cards) enables the
    live spec-gap signature dedupe; None skips it."""
    if not gap or gap.get("kind") != "uncovered" or dry:
        return
    cid = str(card.get("id") or "")
    if not cid:
        return
    sw = (_act(card)).get("sweep") or {}
    if sw.get("spec_cov_carded") or sw.get("spec_cov_uncardable"):
        return
    uncovered = [str(u) for u in (gap.get("uncovered") or [])][:12]
    sig = _spec_gap_sig(uncovered)
    # this exact uncovered set already burned its chain budget — the
    # board request is the visible gate; re-raise only once a previous
    # one was answered (each human retry is a fresh decision)
    bk = f"spec_gap_budget_{sig[:8]}"
    spent = sw.get(bk)
    if isinstance(spent, dict) and spent.get("sig") == sig:
        _spec_gap_budget_hold(card, spent, uncovered, dry)
        return
    # a live spec-gap card already carrying the identical remainder is
    # the vehicle — stamp it instead of dispatching a duplicate
    dup = _live_gap_dup(cid, sig, by_id)
    if dup:
        def mark_dup(c):
            if terminal(c):
                return False
            _ensure_act(c).setdefault("sweep", {})[
                "spec_cov_carded"] = dup
        locked_edit(cid, mark_dup, touch=False)
        card_note(cid, f"merge-sweep: spec coverage incomplete — held in "
                       f"review; identical remainder already carded as "
                       f"{dup} ({len(uncovered)} item(s)) — not "
                       "re-carded", dry)
        card_note(dup, f"merge-sweep: {cid}'s spec_coverage gap deduped "
                       "here — identical uncovered items; see the "
                       "parent card's comms for context", dry)
        return
    child = _spec_gap_child_id(cid)
    if child == cid:
        # defensive — _spec_gap_child_id always appends a suffix, but a
        # child equal to its parent could only 400 'already exists'
        # forever; stamp once so the hold comms stands instead
        flag_once(card, "spec_cov_uncardable",
                  f"merge-sweep: spec coverage gap on {cid} — remainder "
                  "uncardable (child id collides with the parent id); "
                  "card the remainder by hand", dry)
        return
    # chain-wide budget: a repeated UNCHANGED gap stops spawning fresh
    # dispatches; a changed uncovered set is new evidence and continues
    # within the depth cap
    state = _spec_gap_chain_state(card, by_id, sig)
    exhausted = (state["run"] > SPEC_GAP_SAME_RUN
                 or state["depth"] >= SPEC_GAP_MAX_DEPTH)
    if exhausted:
        info = {"sig": sig, "run": state["run"],
                "depth": state["depth"], "at": now(),
                "reason": ("same-sig" if state["run"] > SPEC_GAP_SAME_RUN
                           else "depth")}
        flag_once(card, bk,
                  f"merge-sweep: spec-gap chain budget exhausted on "
                  f"{cid} — {info['reason']}: run={state['run']} "
                  f"depth={state['depth']} — remainder stays on this "
                  "card behind request spec-gap-budget", dry, val=info)
        _spec_gap_budget_hold(card, info, uncovered, dry)
        return
    repo_name = dr.canon_repo(str(_act(card).get("repo") or "chaba"))
    child_gen = state["depth"] + 1
    child_spec = (
        f"REMAINDER of {cid} — spec_coverage gap declared by dispatch "
        f"{gap.get('tid') or '?'} (outcome doc "
        f"{gap.get('doc') or '?'}).\n"
        f"Parent card: docs/ssot/kanban/cards/{cid}.yml — read its spec "
        "and comms for full context; deliver ONLY the uncovered items "
        "below (earlier phases already merged — do not redo them).\n"
        f"spec-gap-chain: gen={child_gen} root={state['root'] or cid} "
        f"sig={sig} run={state['run']}\n\n"
        "UNCOVERED SPEC ITEMS:\n"
        + "".join(f"- {u}\n" for u in uncovered)
        + "\n--- parent spec (context) ---\n"
        + str(card.get("spec") or "")[:8000])
    body = {"id": child,
            "title": (f"{cid}: spec-gap remainder "
                      f"({len(uncovered)} item(s))")[:160],
            "column": "backlog",
            "brief": (f"Auto-carded by merge-sweep: dispatch "
                      f"{gap.get('tid')} covered only part of {cid}'s "
                      "spec — these items were declared not-done/"
                      "partial in its outcome doc."),
            "spec": child_spec[:12000],
            "tags": ["process", "dispatch", "spec-gap"],
            "action": {"type": "dispatch", "repo": repo_name},
            "queue": True}
    # OPS-3150: inherit the parent's ansible-first disposition — the
    # remainder does the same class of work, and an absent field makes
    # the child an A1/A2 wound the moment it queues (2026-12-30 drain:
    # half the offenders were spec-gap children of already-stamped
    # parents). /card create accepts `ansible` (board-api _ansible_value).
    pa = str(card.get("ansible") or "").strip()
    if pa:
        body["ansible"] = pa[:300]
    r = api_post("/card", body)
    err = str(r.get("error") or "")
    if err and "already exists" not in err.lower():
        # API down or refused — leave unstamped so the next pass
        # retries; the hold + comms still name the gap for a manual card
        card_note(cid, f"merge-sweep: spec coverage gap on {cid} — "
                       f"auto-card {child} failed ({err[:120]}); card "
                       "the remainder by hand", dry)
        return
    cid_ = cid

    def mark(c):
        if terminal(c):
            return False
        _ensure_act(c).setdefault("sweep", {})[
            "spec_cov_carded"] = child
    locked_edit(cid_, mark, touch=False)
    card_note(cid_, f"merge-sweep: spec coverage incomplete — held in "
                    f"review; remainder auto-carded as {child} "
                    f"({len(uncovered)} item(s): "
                    f"{'; '.join(uncovered[:4])}"
                    + ("…" if len(uncovered) > 4 else "") + ")",
              dry)
    card_note(child, f"auto-carded from {cid_}'s spec_coverage gap — "
                     f"dispatch {gap.get('tid')} declared these items "
                     "uncovered; the parent card's spec + outcome doc "
                     f"({gap.get('doc') or '?'}) carry the context",
              dry)


# ----------------------------------------------------- verified drain
def close_hold_reason(card: dict) -> str:
    """Why a verified card stays in review instead of closing itself —
    "" when it may auto-close. Absent review_kind defaults to verify
    (card_schema); decide/triage are human calls. Open requests and
    unanswered asks block — the same contract kanban-act's
    gate_hold_reason enforces for t2 cards."""
    kind = str(card.get("review_kind") or "verify").strip().lower()
    if kind != "verify":
        return f"review_kind={kind} — human-gated"
    blockers = [
        str(r.get("id") or r.get("ask", "?"))[:30]
        for r in card.get("requests") or []
        if isinstance(r, dict)
        and (r.get("status") or "open") != "answered"]
    ask = card.get("ask") or {}
    if (isinstance(ask, dict) and ask.get("question")
            and (ask.get("status") or "open") != "answered"):
        blockers.append("ask")
    if blockers:
        return f"open request(s) {blockers} block close"
    pend = pending_apply_answer(card)
    if pend:
        return (f"answered apply request {pend} — approved apply has "
                "no observed execution (needs triage)")
    if vc.is_structured(card):
        # OPS-1893: a card carrying the structured verify: contract is
        # never auto-closed here — verify-closeout runs the checks from
        # the exec checkout post-repo-sync and closes (or holds) via
        # /verify-close. This hold parks it in review in the meantime.
        return ("verify: pending — verify-closeout owns the close "
                "(post-merge checks)")
    cov = spec_coverage_hold_reason(card)
    if cov:
        return cov
    return ""


def drain_verified(card: dict, dry: bool,
                   by_id: dict | None = None) -> bool:
    """The close decision for a card already stamped verified — the
    work is merged, so only the column remains. review_kind verify
    (or absent) closes itself: status->done, column->done, an
    auto_close record. Human-gated cards (close_hold_reason) move
    to/stay in review with one comms note. Idempotent: no card
    change, no output — a held card doesn't re-report every pass.
    Reopen-aware: a card whose column regressed is re-closed ONLY when
    no deliberate reopen is recorded (reopened_after_close) — the
    drain repairs union-merge/stale-write resurrections but never
    fights a human or lifecycle-guard reopen."""
    cid = card.get("id") or "?"
    if terminal(card):
        return False
    if reopened_after_close(card):
        return False
    if dry:
        hold = close_hold_reason(card)
        print(f"  [dry] {cid}: verified — "
              + (f"held in review ({hold})" if hold
                 else "auto-close (column -> done)"))
        return True
    out = {}
    stale_apply = stale_apply_answer(card)
    # spec-coverage assessment runs OUTSIDE the board flock (it does a
    # bounded git fetch + show) — close_hold_reason inside apply() then
    # hits _COV_CACHE instead of touching git under the lock
    cov_gap = spec_coverage_gap(card)

    def apply(c):
        # re-check under the lock — the card may have closed or been
        # deliberately reopened since the pass loaded it
        if terminal(c) or reopened_after_close(c):
            out["skip"] = True
            return False
        a = _ensure_act(c)
        changed = a.get("status") != "done"
        if a.pop("merge_pending", None) is not None:
            changed = True  # stale flag clear persists even fully drained
        a["status"] = "done"
        _ensure_claim(c).pop("session", None)
        hold = close_hold_reason(c)
        out["hold"] = hold
        if hold:
            if c.get("column") != "review":
                c["column"] = "review"
                changed = True
            # review cards need a close-out contract or the
            # ssot-optimize gate flags them (ssot-card-schema-
            # producer-fields) — verify is the safe default;
            # auto_done_when alone already satisfies the gate
            if not c.get("auto_done_when"):
                c.setdefault("review_kind", "verify")
        elif c.get("column") != "done":
            c["column"] = "done"
            c["auto_close"] = {
                "by": "merge-sweep", "at": now(),
                "note": "verified — evidence checks green, "
                        "closing itself"
                        + (f"; WARNING answered apply {stale_apply} "
                           "unexecuted past the hold window"
                           if stale_apply else "")}
            changed = True
        return changed

    changed = locked_edit(cid, apply)
    if out.get("hold"):
        # the request/kind is the visible gate — explain once (sweep
        # stamp), even when the card itself needed no field change.
        # The apply-hold gets its own key: a card first held for OPEN
        # requests then answered into the apply-hold must still say why.
        flagged = flag_once(
            card,
            "apply_hold"
            if str(out["hold"]).startswith("answered apply request")
            else "close_held",
            f"merge-sweep: verified — held in review ({out['hold']})",
            dry)
        # declared-uncovered spec items get their own follow-up card —
        # once per parent (action.sweep.spec_cov_carded), independent of
        # which hold reason surfaced first
        _maybe_card_spec_gap(card, cov_gap, dry, by_id)
        return bool(changed or flagged)
    if not changed:
        return False
    card_note(cid, "merge-sweep: verified — auto-closed "
                   "(column -> done)"
                   + (f" — WARNING: answered apply {stale_apply} shows "
                      f"no execution within {_apply_window_days():g}d; "
                      "verify the approved apply actually ran"
                      if stale_apply else ""), dry)
    return True


NON_GIT_EXECUTORS = frozenset({"hermes", "nlm_batch"})


def sweep_card(card: dict, active: dict, dry: bool,
               by_id: dict | None = None) -> bool:
    """One dispatch card through the merge lane. `active` = {task:
    info} of devin-task units still active on any probed host — used to
    skip in-flight sessions. `by_id` = all cards for auto_done_when
    checks (card_done/verified_true:<id>). True when the board
    changed."""
    a = _act(card)
    cid = card.get("id") or "?"
    st = a.get("status")
    if str(a.get("executor") or "").strip() in NON_GIT_EXECUTORS:
        # Non-git executors never create dispatch-wt worktrees/branches;
        # runner-agent finish_*_lane owns closeout via taskdir artifacts.
        return False
    if card.get("column") not in ("doing", "review"):
        # terminal/out-of-scope — a closed card is never re-touched
        # (KNB-0893: the stale-session path rewrote a done card's
        # workflow fields; even scope-filter changes must not re-open
        # the door)
        return False
    if st in ("queued", "starting"):
        return False
    if terminal(card):
        # a closed card is never sweep work — even when action.status
        # regressed to running (a stale whole-card write or a card-union
        # merge can resurrect workflow fields; the 2026-10-26
        # nest-node-hardware resurrection)
        return False
    verified = a.get("verified") is True
    if st == "done" and verified:
        # already landed — drain the column decision without git work
        # (verified implies merged; covers close_out-stamped cards and
        # stragglers from before the drain existed)
        return drain_verified(card, dry, by_id)
    tid = task_id_for(card, str(a.get("runner") or ""))
    if not tid:
        # a verified card needs no session — 'gone' is the EXPECTED
        # post-delivery state. Run the close decision instead of ever
        # flagging session_gone on a delivered card.
        return drain_verified(card, dry, by_id) if verified else False
    runner = runner_for(card, tid)
    if st == "running" and tid in active:
        return False  # in-flight — zombie lane watches it, not merge
    if st == "running" and not verified:
        # verified+running is NOT a stale session — it's a workflow-field
        # regression on a delivered card; the verified branch below runs
        # the close decision (and never the stale-running scare note)
        flag_once(card, "stale_running",
                  f"merge-sweep: devin-task-{tid} no longer active on "
                  f"{runner or HOST} but card still says running — "
                  "sweeping its branch", dry)
    if st == "failed" and not verified:
        flag_once(card, "failed_noted",
                  f"merge-sweep: devin-task-{tid} failed — its branch "
                  f"isn't auto-merged (unverified partial work). Retry "
                  "the card or merge dispatch/" + tid + " by hand.", dry)
        return False

    probe = session_probe(runner, tid)
    repo_name, repo, synth = resolve_repo(card, probe, tid, dry)
    if repo is None:
        if verified:
            return drain_verified(card, dry, by_id)
        flag_once(card, "no_repo",
                  f"merge-sweep: no served checkout for repo "
                  f"'{repo_name or '?'}' — can't land devin-task-{tid}",
                  dry)
        return False
    if not probe or (not probe.get("head") and not probe.get("wt_exists")):
        # the runner's session is unreachable/gone — the close-out
        # patch relay (runner-push-cred-gap) may still carry its head;
        # failing that, a probe synthesized from the branch on origin
        # (resolve_repo) is the deliverable
        probe = inbox_relay(repo, card)
        if not probe.get("head") and synth is not None:
            probe = synth
        if not probe.get("head"):
            if verified:
                # verified means the work provably landed — a gone
                # session is the normal end state, not 'work may be
                # gone'. Run the close decision; a deliberate reopen
                # (human move / lifecycle bounce) is honoured inside
                # drain_verified.
                return drain_verified(card, dry, by_id)
            flag_once(card, "session_gone",
                      f"merge-sweep: no session/worktree found for "
                      f"devin-task-{tid} on {runner or HOST} — if the "
                      "work was never pushed it may be gone", dry)
            return False
    dirty = probe.get("dirty")
    if dirty:
        flag_once(card, "dirty",
                  f"merge-sweep: worktree {Path(probe['worktree']).name} "
                  f"on {runner or HOST} still dirty — {dirty} "
                  "uncommitted file(s); not fetching (checkpoint is the "
                  "runner's job)", dry, val=dirty)
        return False

    base = (probe.get("meta") or {}).get("default_branch") \
        or (dr.repos().get(repo_name) or {}).get("default_branch") \
        or "master"
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=60)
    base_ref = f"origin/{base}"
    if not dr._rev_parse(repo, base_ref):
        flag_once(card, "no_base",
                  f"merge-sweep: no {base_ref} in {repo} — can't "
                  f"land devin-task-{tid}", dry)
        return False
    if probe.get("relay"):
        head = str(probe["head"])  # fetched from the relayed bundle
    else:
        head = fetch_session(repo, runner, probe)
    if not head:
        # branch pushed but the runner died before the merge push —
        # origin may already carry it
        head = fetch_origin_branch(repo, str(probe.get("branch") or ""))
    if not head:
        # last resort: a relayed bundle even when the probe looked fine
        # (ssh to the runner went down mid-sweep)
        probe2 = inbox_relay(repo, card)
        if probe2.get("head"):
            head = str(probe2["head"])
            probe["relay"] = probe2["relay"]
    if not head:
        flag_once(card, "fetch_failed",
                  f"merge-sweep: fetch {runner or 'local'}:"
                  f"{probe.get('fetch_path')} {probe.get('fetch_ref')} "
                  "failed — runner down or worktree gone?", dry)
        return False
    return _merge_head(card, probe, repo_name, repo, runner, tid, head,
                       base, base_ref, dry, by_id)


def _merge_head(card: dict, probe: dict, repo_name: str, repo: Path,
                runner: str, tid: str, head: str, base: str,
                base_ref: str, dry: bool,
                by_id: dict | None = None) -> bool:
    """The merge lane's tail, shared by sweep_card (session-identity
    path) and sweep_stranded_branches (origin-ref discovery): merge
    state -> verified early-outs -> verified gate -> merge_strict ->
    stamps/requests. `probe` supplies branch/worktree/relay fields;
    `head` is already fetched into `repo`. True when the board changed.
    """
    a = _act(card)
    cid = card.get("id") or "?"
    m = dr.merge_state(repo, head, base_ref)
    if not m.get("checked"):
        flag_once(card, "state_err",
                  f"merge-sweep: {m.get('error')} for devin-task-{tid}",
                  dry)
        return False

    # A card already stamped verified never re-gates — re-evaluating
    # stale evidence can flip a proven card back to queued and
    # re-dispatch it (the 2026-10-09 verified-merge re-dispatch).
    # ancestor head = the work is in base: run the close decision.
    # Non-ancestor = anomalous (commits landed after verification the
    # stamp never covered): flag once for a human, never auto-merge
    # or requeue on a proven card.
    if a.get("verified") is True:
        if not m["ancestor"]:
            return flag_once(
                card, "verified_unmerged",
                f"merge-sweep: {cid} is verified but "
                f"{probe.get('branch')} has {m['unmerged']} commit(s) "
                f"not in {base_ref} — not re-gating a proven card; "
                "check by hand", dry)
        return bool(gc_runner_worktree(card, runner, probe, head,
                                       tid, dry)
                    | drain_verified(card, dry, by_id))

    # verified gate — verified means "the dispatch delivered", not "the
    # branch merged" (2026-10-09 nest-mgr false-verify). A provable
    # failure requeues before any merge; undecidable states hold with a
    # comms flag; auto_done_when gaps defer to kanban-act.
    base_tip = dr._rev_parse(repo, base_ref)
    g = verify_gate(card, probe, repo, head, base_tip, m, tid,
                    by_id or {cid: card}, base_ref=base_ref)
    if g.get("fail"):
        # salvage guard (ops-dispatch-zero-commit-retry): a zero-commit
        # verdict must not auto-retry over verify-pending partial work.
        # dirty>0 never reaches here (sweep_card flags+returns earlier),
        # but dirty=None with a live worktree means `git status` was
        # unreadable — uncommitted salvage may exist, so the gate's
        # empty-branch verdict can't rule it out.
        salvage = bool(probe.get("dirty")) or (
            bool(probe.get("wt_exists"))
            and probe.get("dirty") is None)
        return fail_attempt(card, g["why"], dry,
                            bool(g.get("zero_commit")), salvage=salvage,
                            probe=probe)

    def stamp_gate_result(merged_txt: str) -> bool:
        """Apply the gate verdict after a merge/already-merged check."""
        # warm the spec-coverage cache OUTSIDE the board flock — mark()'s
        # close_hold_reason runs inside locked_edit and must not git-fetch
        spec_coverage_gap(card)
        if g.get("verify"):
            # runner-push-cred-gap: verified requires the head to be
            # PROVABLY on origin — ancestor of the just-fetched base ref
            # or the session branch ref at head. Anything else is a
            # stranded branch wearing a success stamp (the ADA-0673
            # bug: done+verified while origin never got the work).
            on_origin, how = dr.head_on_origin(
                repo, head, base_ref, str(probe.get("branch") or ""))
            if not on_origin:
                return flag_once(
                    card, "verify_no_origin",
                    f"merge-sweep: {merged_txt} but {head[:8]} is not "
                    f"provable on origin ({how}) — verified withheld; "
                    "a runner that can't push must relay via board-api",
                    dry)
            if probe.get("relay"):
                merged_txt += (f" — via patch-relay "
                               f"{probe['relay']} (runner can't push)")
            held = {}

            def mark(c):
                # the card may have closed or been deliberately
                # reopened between the scan and this locked write —
                # the sweep never rewrites workflow fields on a card
                # it did not open
                if terminal(c) or reopened_after_close(c):
                    return False
                a = _ensure_act(c)
                a["verified"] = True
                a["status"] = "done"
                a.pop("merge_pending", None)  # merge confirmed
                if isinstance(a.get("sweep"), dict):
                    # delivered work breaks any zero-commit streak —
                    # a later reopen+empty run starts counting fresh
                    a["sweep"].pop("zero_commit_streak", None)
                _ensure_claim(c).pop("session", None)
                hold = close_hold_reason(c)
                if hold:
                    held["why"] = hold
                    # human-gated — surface in review, don't close
                    c["column"] = "review"
                    if not c.get("auto_done_when"):
                        c.setdefault("review_kind", "verify")
                else:
                    c["column"] = "done"
                    c["auto_close"] = {
                        "by": "merge-sweep", "at": now(),
                        "note": f"verified — {g['why'][:200]}"}
            if dry:
                held["why"] = close_hold_reason(card)
                print(f"  [dry] {cid}: {merged_txt} — stamp verified "
                      f"({g['why'][:80]})")
            else:
                locked_edit(cid, mark)
            tail = (f" — held in review ({held['why']})"
                    if held.get("why") else " — auto-closed")
            card_note(cid, f"merge-sweep: {merged_txt} — marked "
                           f"verified ({g['why'][:160]}){tail}", dry)
            if not dry:
                _verdict_notify(cid, f"{merged_txt} — verified{tail}")
            return True
        key = "verify_deferred" if g.get("defer") else "verify_hold"
        out = flag_once(card, key,
                        f"merge-sweep: {merged_txt} but verified "
                        f"withheld — {g['why'][:200]}", dry)
        if not dry and key == "verify_hold" and out:
            # held verdicts need a human — push once, when the flag
            # first lands (out=False on debounced repeats); 'defer'
            # (auto_done_when gap) is routine, stays comms-only
            _verdict_notify(cid, f"verified withheld — {g['why'][:160]}",
                            event="unverified")
        return out

    if m["ancestor"]:
        # head already in base — the runner's worktree can go too
        # (commits are provably on origin regardless of the gate verdict)
        # …EXCEPT under a defer verdict (KNB-3219): defer means 'the
        # closeout push may still be in flight' — the worktree is where
        # those unpushed commits live, so GC'ing it now can destroy the
        # very evidence the next pass needs. Leave it; the re-evaluated
        # verdict (or the runner's own closeout) cleans up.
        if not g.get("defer"):
            gc_runner_worktree(card, runner, probe, head, tid, dry)
        return stamp_gate_result(
            f"{probe.get('branch')} already in {base_ref}")
    # pending_independent is a MERGE hold, not just a stamp hold
    # (OPS-3960, 2027-01-01): branch-code's contract is explicit —
    # "output NOT merged (session branch + worktree kept); merge
    # requires an independent attestation". Every other hold verdict
    # still merges (the sweep's job is landing stranded work), but a
    # pending profile-run's commits must wait for the out-of-band
    # independent_devin attestation. Without this interception the
    # sweep merged OPS-3960's branch on exit=0 + files-changed with no
    # attestation anywhere in the loop — and the OPS-3865 pilot only
    # LOOKED supervised because its attestation happened to land before
    # the sweep pass. m["ancestor"] is already handled above: once the
    # attestation channel merges the branch there is nothing left to
    # block; the verified stamp itself still never comes from the
    # sweep for a pending run — the attester owns it.
    if g.get("profile_pending"):
        return stamp_gate_result(
            f"{probe.get('branch')} NOT merged — independent_devin "
            "attestation pending")

    # shadow-flagged heads don't re-attempt the doomed merge every pass —
    # a new head sha re-checks from scratch
    if (a.get("sweep") or {}).get("shadow_blocked") == head[:12]:
        return False
    if dry:
        verdict = ("verify" if g.get("verify") else
                   "defer" if g.get("defer") else "hold")
        print(f"  [dry] {cid}: would merge {head[:8]} "
              f"({m['unmerged']} commits) -> {base_ref} in {repo} "
              f"[gate: {verdict}]")
        return True
    res = merge_strict(repo, head, base_ref, base)
    if res.get("merged"):
        # land the session branch ref too (best-effort) — a salvaged
        # branch that exists only in origin/<base> history still looks
        # stranded; refs/heads/<branch> makes 'on origin' literally true
        # and gives forensics a handle (dispatch-merged-branch-prune
        # cleans it later)
        br = str(probe.get("branch") or "")
        if br:
            sh(["git", "-C", str(repo), "push", "-q", "origin",
                f"{head}:refs/heads/{br}"], timeout=60)
        if res.get("already"):
            # 'Already up to date' — the head landed on base between
            # the ancestry check and the merge; report it as
            # already-in-base, never as a fresh merge sha (OPS-2438:
            # comms must reflect reality in both directions)
            stamp_gate_result(
                f"{probe.get('branch')} already in {base_ref} "
                "(ancestor check — landed mid-sweep)")
        else:
            stamp_gate_result(
                f"merged {res['sha'][:8]} ({probe.get('branch')} from "
                f"{runner or HOST}) -> origin/{base}")
        gc_runner_worktree(card, runner, probe, head, tid, dry)
        return True
    if res.get("shadows"):
        paths = ", ".join(str(p) for p in res["shadows"][:10])
        if (a.get("sweep") or {}).get("shadow_blocked") != head[:12]:
            card_note(
                cid,
                f"merge-sweep: {probe.get('branch')} adds "
                f"gitignored-dir shadow path(s) vs {base_ref}: {paths} "
                "— merge blocked (a symlink, or a file whose name is "
                "ignored only as a directory — the 2026-10-10 .venv "
                "incident class). Untrack/rename it or add the bare "
                "ignore name and the next pass lands it.", dry)
            stamp(cid, "shadow_blocked", head[:12], dry)
        return True
    if res.get("conflicts"):
        files = ", ".join(str(f) for f in res["conflicts"][:10])
        # Gate on the conflict SIGNATURE (head + paths), not on whether a
        # request is still unanswered. The old open_conflict_req() check
        # treated "answered" as "new event", so every pass after a human
        # answered minted another merge-conflict-N request (KNB-0178, the
        # 2026-11-21 flood). A card with no stamp yet posts once and is
        # stamped; answering never re-arms it, only a changed head/paths
        # does. comms rides the same gate so the line isn't reposted either.
        sig = conflict_sig(head, files)
        if (a.get("sweep") or {}).get("conflict_sig") != sig:
            card_note(cid, f"merge-sweep: {probe.get('branch')} "
                           f"conflicts with {base_ref}: {files} — "
                           "merge aborted, card stays for human "
                           "resolution", dry)
            card_request(cid, conflict_rid(card),
                         f"merge-sweep can't land dispatch/{tid}: "
                         f"{m['unmerged']} commit(s) conflict with "
                         f"{base_ref} in {repo_name or 'repo'} — "
                         f"conflicted paths: {files}. Merge "
                         f"{runner or 'local'}:{probe.get('worktree')} "
                         "by hand, or retry/abandon the card.", dry)
            stamp(cid, "conflict_sig", sig, dry)
        return True
    # no conflicts, no shadows — a merge/push refusal or transport
    # failure. Re-prove ancestry on a freshly fetched base before
    # flagging: merge-sweep/close-out races can land the head
    # mid-merge, and the old unconditional 'landing failed' comm was
    # false on OPS-2438 (the branch tip was already an ancestor of
    # master). A head still carrying commits outside base IS the
    # stranded case — name the count so the comm stays honest.
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=60)
    m2 = dr.merge_state(repo, head, base_ref)
    if m2.get("checked") and m2.get("ancestor"):
        gc_runner_worktree(card, runner, probe, head, tid, dry)
        return stamp_gate_result(
            f"{probe.get('branch')} already in {base_ref} "
            "(ancestor re-check after merge failure)")
    left = m2.get("unmerged") if m2.get("checked") else "?"
    flag_once(card, "merge_err",
              f"merge-sweep: landing devin-task-{tid} failed: "
              f"{res.get('error') or 'unknown'} — {left} commit(s) "
              f"not in {base_ref}: work stranded, not merged",
              dry)
    return False


# ------------------------------------- origin dispatch/* reconcile
# Card dispatch-merge-reconcile (the 2026-12-13 OPS-2291 strand): the
# per-card lane above reaches a session branch through session
# identity — task_id/claim/comms -> probe -> repo -> fetch. When that
# chain breaks (worktree+meta GC'd, task_id lost, runner long gone)
# a pushed dispatch/* head still sits on origin with real work while
# the card reads 'done, merge unconfirmed' — and nothing looks at the
# refs themselves. This pass scans origin dispatch/* heads directly:
# unmerged branches that map to an in-scope card go through the SAME
# _merge_head lane (verified gate, merge_strict, conflict request), so
# only discovery differs. done+verified dispatch cards map to the
# merge-only _merge_verified_strand lane instead — the verified stamp
# already proved delivery; the card just closed before the branch
# could be mapped (the 2026-12-19 ada-ocb-eval nested-worktree
# strand).
_BRANCH_RE = re.compile(r"dispatch/[A-Za-z0-9][A-Za-z0-9._/-]*")


def _dispatch_branch_refs(repo: Path, base: str) -> list:
    """[(branch, sha)] — origin dispatch/* heads carrying commits not
    yet in origin/<base>. One refspec fetch refreshes the
    remote-tracking refs; ancestry is then checked locally."""
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=60)
    sh(["git", "-C", str(repo), "fetch", "-q", "origin",
        "+refs/heads/dispatch/*:refs/remotes/origin/dispatch/*"],
       timeout=240)
    base_ref = f"origin/{base}"
    if not dr._rev_parse(repo, base_ref):
        return []
    out = sh(["git", "-C", str(repo), "for-each-ref",
              "--format=%(refname:strip=3) %(objectname)",
              "refs/remotes/origin/dispatch"], timeout=30)
    heads = {}
    for ln in (out.stdout or "").splitlines():
        parts = ln.split()
        if len(parts) == 2 and parts[0].startswith("dispatch/"):
            heads[parts[0]] = parts[1]
    if not heads:
        return []
    # One batched ancestry pass — `branch --no-merged` walks the graph
    # in-process (~0.5s for ~1500 refs). The old per-ref
    # merge-base --is-ancestor loop cost ~250ms x refs (>6min), which
    # is what pushed merge-sweep past board-janitor's 180s cap on
    # 2026-12-13 (timer-alert-idc03-board-janitor).
    unmerged = sh(["git", "-C", str(repo), "branch", "-r",
                   "--no-merged", base_ref, "--list",
                   "origin/dispatch/*"], timeout=120)
    res = []
    for ln in (unmerged.stdout or "").splitlines():
        ref = ln.strip().lstrip("*+").strip()
        if not ref.startswith("origin/dispatch/"):
            continue
        branch = ref[len("origin/"):]
        sha = heads.get(branch)
        if not sha or dr._rev_parse(repo, sha) != sha:
            continue
        res.append((branch, sha))
    return res


def _branch_cards(cards: list, runner_less: bool = False) -> dict:
    """branch name -> card for in-scope dispatch cards: the task-id
    suffix first, then comms mentions ('pushed dispatch/<branch>',
    merge notes) — the reconcile pass's card<->branch join for when
    action.task_id and claim.session are both gone. runner_less=True
    skips the runner-agent state.json leg (local-file read per card
    otherwise) — used for the large done+verified set where an ssh
    probe per task_id-less card would stall the pass."""
    out = {}
    for c in cards:
        runner = "" if runner_less else str(_act(c).get("runner") or "")
        tid = task_id_for(c, runner)
        if tid:
            out.setdefault(f"dispatch/{tid}", c)
        for m in c.get("comms") or []:
            for b in _BRANCH_RE.findall(str(m.get("text") or "")):
                out.setdefault(b.rstrip(".,;:)"), c)
    return out


def _strand_note(card: dict, tag: str, text: str,
                 dry: bool) -> bool:
    """Comms-once-per-tag for the verified-strand lane. Terminal
    cards refuse action.sweep stamps on purpose (stamp/flag_once stay
    silent there), so dedup reads the card's own comms history — True
    when the note was posted (or would be, in dry-run). The tag leads
    the text so a comms length cap can't cut the dedup key."""
    for m in card.get("comms") or []:
        if f"[{tag}]" in str(m.get("text") or ""):
            return False
    card_note(card.get("id") or "?", f"[{tag}] {text}", dry)
    return True


def _merge_verified_strand(card: dict, branch: str, sha: str,
                           repo: Path, name: str, base: str,
                           dry: bool, head: str | None = None) -> bool:
    """Land an unmerged origin dispatch/* head for a card that is
    already done+verified (the 2026-12-19 ada-ocb-eval strand: the
    dispatch nested an ada-voice worktree inside a chaba dispatch —
    the chaba-side merge verified+auto-closed the card while the
    ada-voice head sat unmerged, and the live lane only maps
    doing/review cards). verified already proved delivery, so this
    lane runs merge_strict directly — no re-gate, no workflow writes
    on the closed card; conflicts/shadows/errors surface as deduped
    comms for a human. The action.repo pin does NOT apply: a nested
    checkout's head lives on a different origin than the card's
    declared repo by construction. True when the board changed."""
    cid = card.get("id") or "?"
    base_ref = f"origin/{base}"
    if head is None:
        head = fetch_origin_branch(repo, branch)
    if not head or head != sha:
        return False  # moved since the ref scan — next pass
    m = dr.merge_state(repo, head, base_ref)
    if not m.get("checked"):
        return _strand_note(
            card, f"strand-state:{head[:12]}",
            f"merge-sweep: {branch} ({name}) merge-state check "
            f"failed ({m.get('error')}) — will retry next pass", dry)
    if m["ancestor"]:
        return False
    if dry:
        print(f"  [dry] {cid}: would land verified strand "
              f"{head[:8]} ({m['unmerged']} commits) -> {base_ref} "
              f"in {repo} [{name}]")
        return True
    res = merge_strict(repo, head, base_ref, base)
    if res.get("merged"):
        txt = (f"{branch} already in {base_ref}"
               if res.get("already")
               else f"merged {res['sha'][:8]} ({branch}) -> "
                    f"origin/{base}")
        card_note(cid,
                  f"merge-sweep: landed stranded verified-work "
                  f"branch — {txt} on {name}; the card closed "
                  "before the reconcile pass could map the ref, "
                  "this completes the merge", dry)
        return True
    if res.get("shadows"):
        paths = ", ".join(str(p) for p in res["shadows"][:10])
        return _strand_note(
            card, f"strand-shadow:{conflict_sig(head, paths)}",
            f"merge-sweep: {branch} adds gitignored-dir shadow "
            f"path(s) vs {base_ref}: {paths} — merge blocked; "
            "untrack/rename it or add the bare ignore name", dry)
    if res.get("conflicts"):
        files = ", ".join(str(f) for f in res["conflicts"][:10])
        return _strand_note(
            card, f"strand-conflict:{conflict_sig(head, files)}",
            f"merge-sweep: {branch} conflicts with {base_ref}: "
            f"{files} — merge aborted. The card is already "
            "done+verified; resolve by hand or re-dispatch", dry)
    # merge/push refusal — re-prove ancestry on a fresh fetch before
    # crying stranded (the same race guard _merge_head applies)
    sh(["git", "-C", str(repo), "fetch", "-q", "origin", base],
       timeout=60)
    m2 = dr.merge_state(repo, head, base_ref)
    if m2.get("checked") and m2.get("ancestor"):
        card_note(cid, f"merge-sweep: {branch} already in {base_ref} "
                       "(ancestor re-check after merge failure)", dry)
        return True
    left = m2.get("unmerged") if m2.get("checked") else "?"
    return _strand_note(
        card, f"strand-err:{head[:12]}",
        f"merge-sweep: landing verified strand {branch} on {name} "
        f"failed: {res.get('error') or 'unknown'} — {left} commit(s) "
        f"not in {base_ref}: work still stranded", dry)


def _reconcile_relay_bundle(cid: str, branch: str, sha: str,
                            bundle: Path, repo: Path, name: str,
                            base: str, branch_cards: dict,
                            active: dict, dry: bool,
                            by_id: dict | None) -> bool:
    """Land one patch-relay bundle into its sidecar repo — the
    cross-repo half of runner-push-cred-gap. Card resolution: the
    bundle filename's <cid> prefix via by_id first (filename is
    board-api's <card-id>-<head10>.bundle), then the branch<->card
    join the origin-ref scan uses. Verified cards ride the merge-only
    _merge_verified_strand lane (same rule as origin strands — a
    review-column verified card's relayed head is still delivered
    work); live in-scope cards ride _merge_head. The action.repo pin
    does NOT gate: the sidecar repo is where the objects live.
    True when the board changed."""
    card = by_id.get(cid) if by_id else None
    if card is None:
        card = branch_cards.get(branch or "")
    if card is None or _act(card).get("type") != "dispatch":
        return False
    if str(card.get("column") or "") == "parked":
        return False
    a = _act(card)
    head = _fetch_bundle_head(repo, bundle, sha)
    if not head:
        return False  # unfetchable/mismatched bundle — next pass
    if a.get("verified") is True \
            and str(card.get("column") or "") in (
                "doing", "review", "done", "verified"):
        return _merge_verified_strand(
            card, branch or f"patch-relay/{sha[:10]}", sha, repo, name,
            base, dry, head=head)
    if str(card.get("column") or "") not in ("doing", "review"):
        return False  # backlog/terminal-unverified — not this lane
    st = a.get("status")
    if st in ("queued", "starting"):
        return False
    tid = branch[len("dispatch/"):] \
        if branch.startswith("dispatch/") \
        else str(a.get("task_id") or "")
    if st == "running" and tid in active:
        return False  # in-flight — the zombie lane watches it
    if st == "failed" and a.get("verified") is not True:
        return False  # unverified partial work is never auto-merged
    probe = {"head": head, "branch": branch, "worktree": "",
             "wt_exists": False, "dirty": 0,
             "repo_root": str(repo), "meta": {},
             "relay": bundle.name}
    return _merge_head(card, probe, name, repo,
                       str(a.get("runner") or ""), tid, head, base,
                       f"origin/{base}", dry, by_id)


def sweep_stranded_branches(cards: list, active: dict, dry: bool,
                            by_id: dict | None = None) -> bool:
    """Reconcile pass over origin dispatch/* refs (see the section
    comment above _dispatch_branch_refs). `active` = live devin-task
    units — an in-flight session's branch is never touched. done +
    action.verified dispatch cards ride the same ref scan through the
    merge-only _merge_verified_strand lane: the card can auto-close
    before this pass maps its branch (the 2026-12-19 ada-ocb-eval
    nested-worktree strand — verified+closed on the chaba-side merge
    while the ada-voice head sat unmerged ~27h). 'parked' stays out —
    a human parked it on purpose. True when the board changed."""
    in_scope = [c for c in cards
                if c.get("column") in ("doing", "review")
                and not terminal(c)
                and _act(c).get("type") == "dispatch"]
    verified_done = [c for c in cards
                     if c.get("column") in ("done", "verified")
                     and _act(c).get("type") == "dispatch"
                     and _act(c).get("verified") is True]
    if not in_scope and not verified_done:
        return False
    # live cards claim branch names first — a ref mentioned by both a
    # live and a closed card belongs to the live lane
    branch_cards = {**_branch_cards(verified_done, runner_less=True),
                    **_branch_cards(in_scope)}
    verified_ids = {c.get("id") for c in verified_done}
    changed = False
    orphans = 0
    for name, repo in _merge_candidates():
        base = dr._default_branch(repo, {}, name) or "master"
        for branch, sha in _dispatch_branch_refs(repo, base):
            card = branch_cards.get(branch)
            if card is None:
                orphans += 1
                continue
            if card.get("id") in verified_ids:
                changed |= _merge_verified_strand(
                    card, branch, sha, repo, name, base, dry)
                continue
            a = _act(card)
            st = a.get("status")
            if st in ("queued", "starting"):
                continue
            tid = branch[len("dispatch/"):]
            if st == "running" and tid in active:
                continue  # in-flight — the zombie lane watches it
            if st == "failed" and a.get("verified") is not True:
                continue  # unverified partial work is never auto-merged
            if a.get("verified") is True:
                continue  # sweep_card's verified path owns anomalies
            want = dr.canon_repo(str(a.get("repo") or ""))
            if want and want != dr.canon_repo(name):
                continue  # card pins a different repo — not this origin
            head = fetch_origin_branch(repo, branch)
            if not head or head != sha:
                continue  # moved since the ref scan — next pass
            probe = {"head": head, "branch": branch, "worktree": "",
                     "wt_exists": False, "dirty": 0,
                     "repo_root": str(repo), "meta": {}}
            changed |= _merge_head(
                card, probe, name, repo,
                str(a.get("runner") or ""), tid, head, base,
                f"origin/{base}", dry, by_id)
        # patch-relay bundles keyed to THIS repo (card
        # runner-push-cred-gap): a runner that can't push POSTs its
        # head to board-api /patch-relay; without this pass a bundle
        # for a repo other than the card's resolved repo is a dead
        # letter (the 2026-12-26 ada-voice fix stranded ~48h).
        for cid, branch, sha, bundle in _inbox_bundle_refs(name):
            changed |= _reconcile_relay_bundle(
                cid, branch, sha, bundle, repo, name, base,
                branch_cards, active, dry, by_id)
    if orphans:
        print(f"merge-sweep: {orphans} unmerged origin dispatch/* "
              "branch(es) map to no in-scope card — left alone")
    return changed


def sweep_zombies(host_units: dict, cards_by_tid: dict,
                  dry: bool) -> int:
    """devin-task-* active >ZOMBIE_AGE_S with no activity >ZOMBIE_IDLE_S
    -> one card comms flag. Never kills (the 32h cue-fit case).
    host_units = {host: zombie_probe(host)} — probed once in main."""
    flagged = 0
    for host, units in host_units.items():
        for z in units:
            if z["age_s"] < ZOMBIE_AGE_S or z["idle_s"] < ZOMBIE_IDLE_S:
                continue
            tid = z["task"]
            card = cards_by_tid.get(tid)
            msg = (f"merge-sweep: devin-task-{tid} zombie? — active "
                   f"{z['age_s'] / 3600:.0f}h on {host}, no session "
                   f"activity for {z['idle_s'] / 60:.0f}min. Not "
                   f"killed — check `ssh {host} systemctl --user status "
                   f"devin-task-{tid}`")
            if card:
                if flag_once(card, "zombie", msg, dry, val=tid):
                    flagged += 1
            else:
                print(f"  zombie (no card): devin-task-{tid} on {host} "
                      f"— {msg.split('—', 1)[-1].strip()}")
                flagged += 1
    return flagged


# ------------------------------------------- stalled-claim reaper lane
# Card dispatch-failed-cards-park-in-doing: 'doing' must mean a live
# claim. Doing cards whose claim provably ended (failed/done/queued/
# held/starting-settled, or no claim record at all past the orphan
# horizon) move to the honest column — backlog for claimable/dead
# work, review for runs that reported done. A status=running card with
# neither a live devin-task unit nor a fresh runner heartbeat older
# than STALLED_CLAIM_S gets FLAGGED (comms + sweep stamp +
# awaiting_action) — never auto-requeued, because an ssh-unreachable
# runner's session may still be alive and a second claim would
# double-run it.
STALLED_CLAIM_S = float(os.environ.get("STALLED_CLAIM_HOURS", "6")) * 3600
# running+flagged but still no live unit / no fresh heartbeat -> escalate
# to backlog/failed (never auto-requeue). Covers finish-reported/lost
# reconciliations that otherwise stay in doing forever.
STALLED_ESCALATE_S = float(
    os.environ.get("STALLED_ESCALATE_HOURS", "10")) * 3600
ORPHAN_DOING_S = float(os.environ.get("ORPHAN_DOING_HOURS", "24")) * 3600
STARTING_SETTLE_S = float(
    os.environ.get("STARTING_SETTLE_MIN", "30")) * 60
_CLAIM_COMM_RE = re.compile(
    r"claimed|dispatched |started devin-task-")


def _ts_epoch(raw) -> float | None:
    """'YYYY-MM-DD HH:MM' (board-local) or ISO -> epoch; None if absent."""
    s = str(raw or "").strip().strip("'\"")
    if not s:
        return None
    try:
        if "T" in s:
            return datetime.fromisoformat(s).timestamp()
        return datetime.strptime(s[:16], "%Y-%m-%d %H:%M").timestamp()
    except ValueError:
        return None


def claim_age_s(card: dict) -> float:
    """Seconds since the claim began — claim.since first, else the last
    claim-shaped comms line, else card.updated. +inf when undatable:
    a card we can't date reads as old, not young."""
    t = _ts_epoch(_claim(card).get("since"))
    if t is not None:
        return max(0.0, time.time() - t)
    for m in reversed(card.get("comms") or []):
        if not isinstance(m, dict):
            continue
        if _CLAIM_COMM_RE.search(str(m.get("text") or "")):
            t = _ts_epoch(m.get("at"))
            if t is not None:
                return max(0.0, time.time() - t)
    t = _ts_epoch(card.get("updated"))
    if t is not None:
        return max(0.0, time.time() - t)
    return float("inf")


def api_get(path: str) -> dict:
    try:
        with urllib.request.urlopen(API + path, timeout=15) as r:
            return json.loads(r.read())
    except Exception:
        return {}


def live_claim_ids() -> set | None:
    """Card ids a FRESH runner heartbeat still reports as active — the
    /queue `claimed[].at`/`host` fields carry the runner's own report,
    not just card status. None when board-api is unreachable: callers
    then trust only the unit probe (never flag on an api outage)."""
    q = api_get("/queue")
    if not q.get("ok"):
        return None
    fresh = {h for h, hb in (q.get("hosts") or {}).items()
             if not (hb or {}).get("stale")}
    return {str(c.get("id")) for c in (q.get("claimed") or [])
            if c.get("at") and str(c.get("host") or "") in fresh}


def _reap_move(cid: str, why: str, dry: bool) -> bool:
    """Column fix for a provably-dead claim — one locked write: reported-
    done work goes to review, everything else back to backlog; `updated`
    bumped (a real workflow mutation). Re-verifies under the lock that
    the card is still doing and still unclaimed — the merge lane or a
    fresh claim may have resolved it between the pass's scan and this
    write."""
    if dry:
        print(f"  [dry] {cid}: doing -> backlog|review — {why[:110]}")
        return True

    def apply(c):
        st = _act(c).get("status")
        if terminal(c) or c.get("column") != "doing" \
                or st in ("running", "claimed"):
            return False
        col_to = "review" if st == "done" else "backlog"
        c["column"] = col_to
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba",
             "text": (f"stalled-claim reaper: moved doing -> {col_to} "
                      f"— {why}")[:500]})
    return locked_edit(cid, apply)


def _reap_escalate_running(cid: str, why: str, dry: bool) -> bool:
    """Escalate a running/claimed card that has no live unit and no fresh
    heartbeat. Never auto-requeues: moves to backlog as failed with
    explicit comms, clears stale claim/session fields, and preserves the
    double-dispatch guard (no action.status=queued)."""
    if dry:
        print(f"  [dry] {cid}: doing/running -> backlog/failed — {why[:110]}")
        return True

    def apply(c):
        if terminal(c) or c.get("column") != "doing":
            return False
        a = _ensure_act(c)
        st = a.get("status")
        if st not in ("running", "claimed"):
            return False
        a["status"] = "failed"
        a["last_failure"] = ("finish/reconcile lost; no live unit, no "
                             "fresh heartbeat")[:280]
        a.pop("runner", None)
        a.pop("task_id", None)
        claim = _claim(c)
        claim.pop("session", None)
        claim.pop("since", None)
        a.setdefault("sweep", {})["stalled_claim_escalated"] = now()
        c["column"] = "backlog"
        c["awaiting_action"] = True
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba",
             "text": (f"stalled-claim reaper: moved doing/running -> "
                      f"backlog/failed — {why}. No auto-requeue; "
                      "inspect/retry manually.")[:500]})
    return locked_edit(cid, apply)


def _reap_release_starting(cid: str, why: str, dry: bool) -> bool:
    """Release a starting claim whose phase-B launch never produced a
    live unit. This is the reaper backstop for a dispatcher dying before
    kanban-dispatch's own _start_crash_revert can run: unlike a running
    claim there is no session to protect, but we still do not auto-requeue
    here — the operator may need to correct routing before a retry."""
    if dry:
        print(f"  [dry] {cid}: doing/starting -> backlog/failed — "
              f"{why[:110]}")
        return True

    def apply(c):
        col_from = str(c.get("column") or "")
        if terminal(c) or col_from not in ("doing", "backlog"):
            return False
        a = _ensure_act(c)
        if a.get("status") != "starting":
            return False
        runner = str(a.get("runner") or "?")
        a["status"] = "failed"
        a["last_failure"] = (
            "dispatch start crashed before a live unit was observed "
            f"(runner={runner})")[:280]
        a.pop("runner", None)
        a.pop("task_id", None)
        claim = _claim(c)
        claim.pop("session", None)
        claim.pop("since", None)
        a.setdefault("sweep", {})["stalled_start_released"] = now()
        c["column"] = "backlog"
        c["awaiting_action"] = True
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba",
             "text": (f"stalled-claim reaper: released {col_from}/starting -> "
                      f"backlog/failed — {why}. No auto-requeue; "
                      "correct routing or retry manually.")[:500]})
    return locked_edit(cid, apply)


def _reap_flag(cid: str, text: str, dry: bool,
               live_st: bool = True) -> bool:
    """One-shot flag for a stale claim — comms +
    action.sweep.stalled_claim + awaiting_action in one locked write;
    bookkeeping (never crowns `updated`). live_st=True re-verifies the
    card still reads a live-looking status (running/claimed);
    live_st=False re-verifies it still has NO live claim (the orphan
    flag — a running card must never get it)."""
    if dry:
        print(f"  [dry] {cid}: flag stalled claim — {text[:110]}")
        return True

    def apply(c):
        st = _act(c).get("status")
        live = st in ("running", "claimed")
        if terminal(c) or c.get("column") != "doing" \
                or live != live_st \
                or (_act(c).get("sweep") or {}).get("stalled_claim"):
            return False
        _ensure_act(c).setdefault(
            "sweep", {})["stalled_claim"] = now()
        c["awaiting_action"] = True
        c.setdefault("comms", []).append(
            {"at": now(), "from": "chaba", "text": text[:500]})
    return locked_edit(cid, apply, touch=False)


def reap_stalled_claims(cards: list, active: dict, live_ids,
                        dry: bool) -> bool:
    """Keep 'doing' honest. `active` = {task_id: info} from the zombie
    probes (live devin-task units); `live_ids` = fresh-heartbeat active
    reports (None = api unreachable — unit evidence only)."""
    changed = False
    for c in cards:
        a = _act(c)
        st = a.get("status")
        # A crashed phase-A start can already sit in backlog because the
        # pre-fix reaper moved only the column. Keep that exact wound in
        # scope so the stale claim is released instead of frozen forever.
        in_scope = c.get("column") == "doing" or (
            st == "starting" and c.get("column") == "backlog")
        if terminal(c) or not in_scope:
            continue
        cid = c.get("id") or "?"
        if st in ("running", "claimed"):
            tid = task_id_for(c, str(a.get("runner") or ""))
            if tid and tid in active:
                continue  # the unit is genuinely alive somewhere
            if live_ids is not None and cid in live_ids:
                continue  # the runner still reports it in-flight
            age = claim_age_s(c)
            if age < STALLED_CLAIM_S:
                continue  # settle window — may still be starting
            runner = str(a.get("runner") or _claim(c).get("host")
                         or "?")
            sw = a.get("sweep") or {}
            already_flagged = bool(sw.get("stalled_claim"))
            escalated = bool(sw.get("stalled_claim_escalated"))
            if already_flagged and not escalated \
                    and age >= STALLED_ESCALATE_S:
                changed |= _reap_escalate_running(
                    cid,
                    f"status={st} still has no live devin-task unit "
                    f"({tid or 'no task_id'}) and no fresh runner "
                    f"report after stalled flag "
                    f"(>{int(STALLED_ESCALATE_S / 3600)}h, runner="
                    f"{runner})",
                    dry)
            else:
                changed |= _reap_flag(
                    cid,
                    f"stalled-claim reaper: status=running but no live "
                    f"devin-task unit ({tid or 'no task_id'}) and no fresh "
                    f"runner report for "
                    f">{int(STALLED_CLAIM_S / 3600)}h — runner={runner}. "
                    "If the session is dead, requeue via "
                    "/action do=queue.", dry)
        elif st == "done":
            changed |= _reap_move(
                cid,
                "run reported done with no live claim — the verified "
                "gate owns the close decision", dry)
        elif st in ("failed", "held"):
            changed |= _reap_move(
                cid,
                f"status={st} with no live claim — /action do=retry "
                "re-arms it", dry)
        elif st == "queued":
            changed |= _reap_move(
                cid,
                "status=queued — claimable work is not in-flight", dry)
        elif st == "starting":
            age = claim_age_s(c)
            if age <= STARTING_SETTLE_S:
                continue
            runner = str(a.get("runner") or _claim(c).get("host")
                         or "?")
            tid = task_id_for(c, runner)
            if tid and tid in active:
                continue  # launch succeeded but write-back lagged/died
            if live_ids is not None and cid in live_ids:
                continue  # fresh runner heartbeat still owns the start
            changed |= _reap_release_starting(
                cid,
                "status=starting past the settle window with no live "
                f"devin-task unit ({tid or 'no task_id'}) and no fresh "
                f"runner report — a crashed start is not a live claim "
                f"(runner={runner})", dry)
        else:  # idle/absent/unknown status — a manual claim or a
            # claim whose record was lost; could be real offline work
            if claim_age_s(c) <= ORPHAN_DOING_S:
                continue
            if (_act(c).get("sweep") or {}).get("stalled_claim"):
                # flagged once already and STILL claim-free past the
                # horizon — the flag got a full pass to attract a
                # human; the honest column wins now
                changed |= _reap_move(
                    cid,
                    f"flagged stalled and still in doing "
                    f">{int(ORPHAN_DOING_S / 3600)}h with no "
                    "claim/runner/session — doing means a live "
                    "claim exists", dry)
            else:
                changed |= _reap_flag(
                    cid,
                    f"stalled-claim reaper: in doing "
                    f">{int(ORPHAN_DOING_S / 3600)}h with no "
                    "claim/runner/session — returns to backlog next "
                    "pass if still untouched (doing means a live "
                    "claim exists)", dry, live_st=False)
    return changed


def checkout_role(repo: Path) -> str:
    """<gitdir>/chaba-role (install-hooks.sh --role) — '' when unset."""
    r = sh(["git", "-C", str(repo), "rev-parse", "--absolute-git-dir"],
           timeout=15)
    if r.returncode != 0 or not r.stdout.strip():
        return ""
    try:
        return (Path(r.stdout.strip()) / "chaba-role").read_text().strip()
    except OSError:
        return ""


def main(cards=None) -> int:
    dry = "--dry-run" in sys.argv
    # SIGTERM/SIGINT (systemd TimeoutStartSec, manual kill) must run
    # the finally/atexit cleanup — default disposition skips both.
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _sig_exit)
        except (ValueError, OSError):
            pass  # not the main thread — finally+atexit still apply
    n = _sweep_stale_mwts(dry)
    if n:
        print(f"merge-sweep: tmp sweep removed {n} stale workdir(s)")
    role = checkout_role(CHABA_REPO)
    if role and role != "served":
        # KNB-0893: on a non-writer checkout (readonly mirror, exec/job
        # tree) the board lags up to a sync cycle — every card decision
        # here would be on stale state and its writes race upstream's
        # through the card-union driver. Only the served checkout may
        # sweep. No role file = an unstamped checkout we can't prove
        # stale — proceed as before.
        print(f"merge-sweep: {CHABA_REPO} is chaba-role={role}, not the "
              "writer — refusing to sweep a stale board "
              "(merge-sweep-resurrects-closed-cards)")
        return 0
    if cards is None:
        card_files = sorted(CARD_DIR.glob("*.yml"))
        if not card_files:
            print(f"merge-sweep: no cards in {CARD_DIR}")
            return 0
        cards = [load_card(p) for p in card_files]
    cards = [c for c in cards if c]
    by_tid = {}
    runners = set()
    for c in cards:
        a = _act(c)
        tid = str(a.get("task_id") or _claim(c)
                  .get("session") or "")
        if not tid:
            tid = _comms_task_id(c)
        if tid:
            by_tid[tid] = c
        r = str(a.get("runner") or "").strip()
        if not r and tid:
            r = runner_for(c, tid)  # comms 'on <host>' fallback
        if r and r != HOST:
            runners.add(r)

    # one zombie probe per host doubles as the "still active?" set for
    # running cards — don't probe a host twice
    hosts = []
    for h in [HOST] + sorted(runners) + SWEEP_HOSTS:
        if h and h not in hosts:
            hosts.append(h)
    active = {}
    host_units = {}
    for h in hosts:
        units = zombie_probe(h)
        host_units[h] = units
        for z in units:
            active[z["task"]] = {**z, "host": h}

    changed = False
    by_id = {c.get("id"): c for c in cards if c.get("id")}
    in_scope = [c for c in cards
                if c.get("column") in ("doing", "review")
                and (_act(c)).get("type") == "dispatch"]
    for c in in_scope:
        try:
            changed |= sweep_card(c, active, dry, by_id)
        except Exception as e:
            print(f"{c.get('id')}: sweep error {type(e).__name__}: {e}")
    # origin dispatch/* reconcile (card dispatch-merge-reconcile): the
    # per-card lane reaches branches through session identity; this
    # pass scans the refs themselves so a pushed-but-unmerged head
    # can't strand when that chain breaks (the OPS-2291 failure).
    try:
        changed |= sweep_stranded_branches(cards, active, dry, by_id)
    except Exception as e:
        print(f"merge-sweep: stranded-branch scan error "
              f"{type(e).__name__}: {e}")
    # dispatch-outcome archive (OPS-3165): retire aged root outcome
    # docs so the repo root stays browsable — independent of card state.
    try:
        archive_outcome_docs(dry)
    except Exception as e:
        print(f"merge-sweep: outcome-archive error "
              f"{type(e).__name__}: {e}")
    zombies = sweep_zombies(host_units, by_tid, dry)
    changed |= bool(zombies)

    # stalled-claim reaper (dispatch-failed-cards-park-in-doing): after
    # the merge lane had its chance at in-flight work, keep 'doing'
    # honest — dead statuses move to backlog/review, stale live-looking
    # claims get flagged for a human.
    live_ids = live_claim_ids()
    changed |= reap_stalled_claims(cards, active, live_ids, dry)

    if changed and not dry and RENDER.exists():
        subprocess.run([sys.executable, str(RENDER)], cwd=CHABA_REPO,
                       check=False, timeout=120,
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    print(f"merge-sweep: {len(in_scope)} dispatch cards in scope, "
          f"{sum(len(u) for u in host_units.values())} active units "
          f"across {len(hosts)} host(s)"
          + (", board updated" if changed else ", nothing to do")
          + (" (dry-run)" if dry else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
