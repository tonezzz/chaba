#!/usr/bin/env python3
"""deploy-window — batched deploy converge for verify: deploy_hosts
cards (card goal-driven-auto-closeout-pipeline / OPS-1893, phase c).

Instead of every merged card triggering its own render-jobs --install +
repo-sync dance (the per-card deploy races kanban-commit and repo-sync
cadence), this job collects all verified dispatch cards whose structured
verify: declares deploy_hosts and converges each affected host ONCE per
window:

  per host (ssot.jobs.yml host id, e.g. idc03 / tony_dell):
    1. repo-sync — ensure the host's exec checkout
       (~/CascadeProjects/chaba) contains origin/<default>; if behind,
       run scripts/git-safe-pull.sh there (bounded), re-check, defer
       the host when still behind
    2. render-jobs --install — ONE install of every unit the merged
       manifest declares for that host (render-jobs skips unchanged
       units, so a quiet window is cheap; ssh BatchMode, 5m cap)
    3. comms — each card in the batch gets one note naming the host,
       the window, and the batch size. Debounced per
       (host, sorted card set) in the state file — an unchanged batch
       doesn't re-comment every pass.

"Converge" scope decision: this job converges the JOB surface (exec
checkout + systemd --user units). Ansible-managed host config stays
owned by ansible-converge-check's whitelisted apply loop — deploy-window
deliberately never runs raw ansible apply, which would bypass its
DIGEST_ONLY/MANUAL_PATTERNS safety. Verify commands stay read-only.

Runs on idc03 (deploy-window.timer, every 30min). Remote steps go over
ssh BatchMode; the local host runs in-process. Host ssh names are
probed from [id, id.replace('_','-'), 'tony-<id>'] and cached.

Env: BOARD_API (default http://127.0.0.1:8787), DEPLOY_WINDOW_DRY_RUN=1,
DEPLOY_WINDOW_STATE (~/.local/state/deploy-window.json),
DEPLOY_WINDOW_SSH_TIMEOUT (default 20), DEPLOY_WINDOW_PULL_TIMEOUT
(default 300), DEPLOY_WINDOW_RENDER_TIMEOUT (default 300).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_repos as dr          # noqa: E402
import verify_contract as vc         # noqa: E402

API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE = Path(os.environ.get(
    "DEPLOY_WINDOW_STATE",
    str(Path.home() / ".local" / "state" / "deploy-window.json")))
DRY = os.environ.get("DEPLOY_WINDOW_DRY_RUN") == "1"
SSH_TIMEOUT = int(os.environ.get("DEPLOY_WINDOW_SSH_TIMEOUT", "20"))
PULL_TIMEOUT = int(os.environ.get("DEPLOY_WINDOW_PULL_TIMEOUT", "300"))
RENDER_TIMEOUT = int(os.environ.get("DEPLOY_WINDOW_RENDER_TIMEOUT", "300"))
LOCAL_HOST = os.environ.get("DEPLOY_WINDOW_HOST", "idc03")
EXEC_CHECKOUT = "~/CascadeProjects/chaba"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def api_get(path: str):
    with urllib.request.urlopen(f"{API}{path}", timeout=30) as r:
        return json.load(r)


def api_post(path: str, payload: dict):
    req = urllib.request.Request(
        f"{API}{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"deployed": {}, "ssh": {}}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
        tmp.replace(STATE)
    except Exception as e:
        print(f"deploy-window: state write failed: {e}", file=sys.stderr)


def sh(cmd: list, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


# ------------------------------------------------------------- hosts

def ssh_candidates(host_id: str) -> list[str]:
    base = host_id.replace("_", "-")
    out = []
    for c in (host_id, base, f"tony-{base}"):
        if c and c not in out:
            out.append(c)
    return out


def resolve_ssh(st: dict, host_id: str) -> str | None:
    """Cached ssh target for a ssot.jobs host id; None when unreachable."""
    if host_id == LOCAL_HOST:
        return None  # local — no ssh
    cached = (st.get("ssh") or {}).get(host_id)
    if cached == "":
        return None
    if cached:
        return cached
    for cand in ssh_candidates(host_id):
        r = sh(["ssh", "-o", "BatchMode=yes",
                "-o", f"ConnectTimeout={SSH_TIMEOUT}",
                cand, "true"], timeout=SSH_TIMEOUT + 10)
        if r.returncode == 0:
            st.setdefault("ssh", {})[host_id] = cand
            return cand
    st.setdefault("ssh", {})[host_id] = ""
    return None


def remote(st: dict, host_id: str, cmd: str,
           timeout: int) -> subprocess.CompletedProcess:
    """Run cmd in the host's exec checkout — local or via ssh."""
    if host_id == LOCAL_HOST:
        return sh(["bash", "-lc",
                   f"cd {EXEC_CHECKOUT} && {cmd}"], timeout=timeout)
    target = resolve_ssh(st, host_id)
    if target is None:
        return subprocess.CompletedProcess(
            ["ssh"], 127, "", f"no ssh route to {host_id}")
    return sh(["ssh", "-o", "BatchMode=yes",
               "-o", f"ConnectTimeout={SSH_TIMEOUT}",
               target,
               f"cd {EXEC_CHECKOUT} && {cmd}"], timeout=timeout)


# ------------------------------------------------------------- steps

def default_branch() -> str:
    try:
        return dr.repos().get("chaba", {}).get(
            "default_branch") or "master"
    except Exception:
        return "master"


def repo_synced(st: dict, host_id: str, branch: str) -> tuple[bool, str]:
    """(synced, detail). Fetches origin then checks the exec checkout
    contains origin/<branch> — the post-repo-sync precondition."""
    r = remote(st, host_id,
               f"git fetch -q origin {branch} && "
               f"git merge-base --is-ancestor origin/{branch} HEAD",
               timeout=90)
    if r.returncode == 0:
        return True, "in sync"
    return False, (r.stderr or r.stdout or "check failed").strip()[:160]


def pull_repo(st: dict, host_id: str) -> bool:
    r = remote(st, host_id, "bash scripts/git-safe-pull.sh",
               timeout=PULL_TIMEOUT + 30)
    return r.returncode == 0


def render_install(st: dict, host_id: str) -> tuple[bool, str]:
    """ONE render-jobs --install for the host's declared units."""
    r = remote(st, host_id,
               f"python3 scripts/render-jobs.py --host {host_id} "
               "--install", timeout=RENDER_TIMEOUT)
    tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    return r.returncode == 0, (tail[-1][:200] if tail else "no output")


def note_cards(cids: list[str], host_id: str, n: int) -> int:
    posted = 0
    for cid in cids:
        text = (f"deploy-window: {host_id} converged this window — "
                f"repo-sync + render-jobs --install "
                f"({n} card(s) batched). verify: checks can now pass.")
        if DRY:
            print(f"  [dry] would note {cid}: {text[:100]}")
            posted += 1
            continue
        try:
            api_post("/comment", {"id": cid, "from": "deploy-window",
                                  "text": text})
            posted += 1
        except Exception as e:
            print(f"deploy-window: comment {cid} failed: {e}",
                  file=sys.stderr)
    return posted


# ------------------------------------------------------------- main

def deploy_hosts_of(card: dict) -> list[str]:
    block = vc.verify_block(card)
    if not block:
        return []
    return [str(h) for h in (block.get("deploy_hosts") or [])]


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", help="converge only this host id")
    args = ap.parse_args()

    try:
        payload = api_get("/cards")
    except Exception as e:
        print(f"deploy-window: /cards fetch failed: {e}", file=sys.stderr)
        return 1
    cards = payload.get("cards") if isinstance(payload, dict) else payload

    # host -> [card] — verified dispatch cards whose verify: needs a
    # deploy step on that host
    batches: dict[str, list[str]] = {}
    skipped = 0
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        if str(c.get("column") or "") not in ("doing", "review"):
            continue
        a = c.get("action") or {}
        if not isinstance(a, dict):
            continue
        if (str(a.get("type") or "") != "dispatch"
                or a.get("verified") is not True
                or str(a.get("repo") or "chaba") != "chaba"):
            skipped += 1
            continue
        for h in deploy_hosts_of(c):
            batches.setdefault(h, []).append(str(c.get("id")))

    if args.host:
        batches = {h: v for h, v in batches.items() if h == args.host}

    st = load_state()
    st.setdefault("deployed", {})
    branch = default_branch()
    converged = deferred = 0

    for host_id in sorted(batches):
        cids = sorted(set(batches[host_id]))
        sig = "|".join(cids)
        # cheap pre-check: an unchanged batch on an already-converged
        # host skips the ssh round-trips entirely
        if st["deployed"].get(host_id) == sig:
            print(f"  {host_id}: batch unchanged since last converge — skip")
            continue

        synced, detail = repo_synced(st, host_id, branch)
        if not synced:
            print(f"  {host_id}: checkout behind ({detail}) — pulling")
            if pull_repo(st, host_id):
                synced, detail = repo_synced(st, host_id, branch)
        if not synced:
            print(f"  {host_id}: still behind after pull ({detail}) — "
                  "deferred to next window")
            deferred += 1
            continue

        ok, tail = render_install(st, host_id)
        if not ok:
            print(f"  {host_id}: render-jobs --install FAILED — {tail}")
            deferred += 1
            continue
        print(f"  {host_id}: converged ({len(cids)} card(s)) — {tail}")
        if DRY:
            note_cards(cids, host_id, len(cids))
        else:
            note_cards(cids, host_id, len(cids))
        st["deployed"][host_id] = sig
        st["deployed"][host_id + ":at"] = _now()
        converged += 1

    save_state(st)
    print(f"deploy-window: {len(batches)} host batch(es), {converged} "
          f"converged, {deferred} deferred, {skipped} card(s) skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
