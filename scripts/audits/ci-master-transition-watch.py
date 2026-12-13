#!/usr/bin/env python3
"""Alert on chaba master CI red/green TRANSITIONS only.

Assessment lesson-c9264eea67c2 (2026-12-12): SSOT CI sat red ~4 days
unnoticed while GitHub's per-push failure emails flooded the inbox
(161 mails). Fix (1) of three: alert on the master red/green transition,
not per push.

This job polls `gh run list` for the watched repo/branch, reduces the
runs to each workflow's LATEST completed run on that branch, and derives
a single repo state: red when any workflow's latest completed run ended
in a failure-class conclusion, green otherwise. The state is diffed
against a persisted state file; an alert fires only when the state
flips — one notification entering red, one entering green. Per-push and
per-run failures never alert from here (gh-runs-watch still records
them in the focus inbox for triage).

First observation has no prior state: a red baseline sends ONE alert
("master is red") so a currently-broken master is never silent; a green
baseline is silent. There is no per-day reminder — fix (3) of the
assessment (daily CI-health card after 24h red) is deliberately out of
scope for this card.

Notifications are best-effort and never raise: board_notify push
(default HA iPhone channel) plus a durable board-api POST /inbox item.
State lives under ~/.local/state/chaba/ — the job checkout is never
written, so the exec checkout stays clean for repo-sync pulls.

Runs where `gh` is authenticated (tony_omen — same host/token
resolution as gh-runs-watch). GH_TOKEN bypasses the desktop-keyring
hang on headless systemd runs.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "board"))
try:
    import board_notify
except ImportError:  # scripts/board not importable (copied standalone)
    board_notify = None

DEFAULT_REPO = "tonezzz/chaba"
DEFAULT_BRANCH = "master"
BOARD_API = os.environ.get(
    "BOARD_API", "https://idc03.taila0626a.ts.net:10000").rstrip("/")
STATE_FILE = Path(os.environ.get(
    "CI_TRANSITION_STATE",
    Path.home() / ".local" / "state" / "chaba" / "ci-master-transition.json"))
GH_TIMEOUT = int(os.environ.get("CI_TRANSITION_GH_TIMEOUT", "90"))
RUN_LIMIT = int(os.environ.get("CI_TRANSITION_RUN_LIMIT", "60"))

FIELDS = ("databaseId", "workflowName", "conclusion", "status",
          "headBranch", "headSha", "createdAt", "displayTitle", "url",
          "event")

# Failure-class conclusions => red. 'cancelled'/'action_required'/'stale'
# are deliberately NOT red: concurrency-cancelled runs are routine on a
# busy repo and must not flap the state.
RED_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}

TOKEN_FILES = ("github-mcp.env", "github-mcp-new.env")
TOKEN_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GITHUB_ACCESS_TOKEN",
              "GITHUB_PERSONAL_ACCESS_TOKEN")


def resolve_gh_token():
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    secrets = Path.home() / ".config" / "secrets"
    for fname in TOKEN_FILES:
        try:
            for line in (secrets / fname).read_text().splitlines():
                if "=" not in line or line.lstrip().startswith("#"):
                    continue
                k, v = line.split("=", 1)
                if k.strip() in TOKEN_KEYS and v.strip():
                    return v.strip().strip('"').strip("'")
        except OSError:
            continue
    return None


def gh_env():
    env = dict(os.environ)
    token = resolve_gh_token()
    if token:
        env["GH_TOKEN"] = token
    return env


def gh_runs(repo, branch, limit=RUN_LIMIT):
    """Latest `limit` runs on `branch`, or None on poll failure."""
    try:
        out = subprocess.run(
            ["gh", "run", "list", "-R", repo, "--branch", branch,
             "--limit", str(limit), "--json", ",".join(FIELDS)],
            capture_output=True, text=True, timeout=GH_TIMEOUT,
            env=gh_env())
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"warn: gh run list {repo}: {e}", file=sys.stderr)
        return None
    if out.returncode != 0:
        print(f"warn: gh run list {repo}: {out.stderr.strip()[:300]}",
              file=sys.stderr)
        return None
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError as e:
        print(f"warn: gh run list {repo}: bad json: {e}", file=sys.stderr)
        return None


def derive_state(runs):
    """Reduce run list -> {state, workflows, failing}.

    gh returns newest-first; the first COMPLETED run per workflowName is
    that workflow's current master state. Red iff any workflow's latest
    completed conclusion is in RED_CONCLUSIONS.
    """
    workflows = {}
    for run in runs or []:
        wf = run.get("workflowName")
        if not wf or wf in workflows:
            continue
        if run.get("status") != "completed":
            continue
        workflows[wf] = {
            "conclusion": run.get("conclusion"),
            "sha": run.get("headSha"),
            "url": run.get("url"),
            "at": run.get("createdAt"),
        }
    failing = {wf: w for wf, w in workflows.items()
               if w["conclusion"] in RED_CONCLUSIONS}
    return {
        "state": "red" if failing else "green",
        "workflows": workflows,
        "failing": failing,
    }


def plan_alert(prev, cur):
    """-> 'enter_red' | 'enter_green' | 'baseline_red' | None.

    prev is the persisted state string or None on first observation.
    """
    if prev is None:
        return "baseline_red" if cur["state"] == "red" else None
    if cur["state"] == prev:
        return None
    return "enter_red" if cur["state"] == "red" else "enter_green"


def load_state(path=STATE_FILE):
    try:
        doc = json.loads(Path(path).read_text())
    except Exception:
        return None
    return doc if isinstance(doc, dict) else None


def save_state(doc, path=STATE_FILE):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as f:
        f.write(json.dumps(doc, indent=2, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def alert_text(kind, repo, branch, cur, prev_doc):
    if kind in ("enter_red", "baseline_red"):
        title = f"Chaba CI {branch} is RED"
        lines = [f"{repo} @{branch} transitioned to RED"
                 if kind == "enter_red"
                 else f"{repo} @{branch} is RED (first observation)"]
        for wf, w in sorted(cur["failing"].items()):
            lines.append(f"  {wf}: {w['conclusion']} — {w['url']}")
        lines.append("Per-push failures still land in the focus inbox via "
                     "gh-runs-watch; this is the once-per-transition "
                     "signal (lesson-c9264eea67c2).")
    else:
        title = f"Chaba CI {branch} is GREEN again"
        since = (prev_doc or {}).get("since", "?")
        lines = [f"{repo} @{branch} recovered to GREEN (red since {since})"]
        latest = max((w.get("at") or "" for w in cur["workflows"].values()),
                     default="?")
        lines.append(f"latest completed master run observed: {latest}")
    return title, "\n".join(lines)


def post_inbox(title, body):
    payload = {
        "text": f"{title}\n{body}",
        "label": "ci master transition",
        "priority": "high" if title.endswith("RED") else "normal",
        "tags": ["ci", "github-actions", "ci-transition-watch"],
        "owner": "tony",
        "session": "ci-master-transition-watch",
    }
    req = urllib.request.Request(
        f"{BOARD_API}/inbox", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        print(f"warn: /inbox post failed: {e}", file=sys.stderr)
        return False


def notify(kind, repo, branch, cur, prev_doc):
    """Best-effort push + inbox. Never raises."""
    title, body = alert_text(kind, repo, branch, cur, prev_doc)
    ok_push = False
    if board_notify is not None:
        ok_push = board_notify.send(
            title, body, url="/chaba-admin/board")
    ok_inbox = post_inbox(title, body)
    print(f"ALERT {kind}: push={'ok' if ok_push else 'fail'} "
          f"inbox={'ok' if ok_inbox else 'fail'} — {title}")
    return ok_push or ok_inbox


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get(
        "CI_TRANSITION_REPO", DEFAULT_REPO))
    ap.add_argument("--branch", default=os.environ.get(
        "CI_TRANSITION_BRANCH", DEFAULT_BRANCH))
    ap.add_argument("--state-file", default=str(STATE_FILE))
    ap.add_argument("--dry-run", action="store_true",
                    help="derive + plan, write nothing, send nothing")
    args = ap.parse_args()

    if not resolve_gh_token():
        print("warn: no GH_TOKEN in env or ~/.config/secrets/"
              "github-mcp*.env — gh may hang on keyring auth",
              file=sys.stderr)

    runs = gh_runs(args.repo, args.branch)
    if runs is None:
        print("poll failed — state unchanged", file=sys.stderr)
        return 1

    cur = derive_state(runs)
    prev_doc = load_state(args.state_file)
    prev = (prev_doc or {}).get("state")
    kind = plan_alert(prev, cur)

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if kind is None:
        # steady state — refresh observation metadata, keep `since`
        new_doc = {
            "repo": args.repo, "branch": args.branch,
            "state": cur["state"],
            "since": (prev_doc or {}).get("since", now),
            "updated": now,
            "workflows": cur["workflows"],
        }
        action = "unchanged"
    else:
        new_doc = {
            "repo": args.repo, "branch": args.branch,
            "state": cur["state"],
            "since": now,
            "updated": now,
            "workflows": cur["workflows"],
            "last_alert": {"kind": kind, "at": now},
        }
        action = kind

    red = sorted(cur["failing"])
    print(f"{args.repo}@{args.branch}: {cur['state']} "
          f"({len(cur['workflows'])} workflows observed"
          + (f", failing: {', '.join(red)}" if red else "")
          + f") -> {action}")

    if args.dry_run:
        return 0
    if kind is not None:
        notify(kind, args.repo, args.branch, cur, prev_doc)
    save_state(new_doc, args.state_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
