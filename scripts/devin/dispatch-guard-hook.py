#!/usr/bin/env python3
"""dispatch-guard-hook - PreToolUse policy hook for devin dispatch worktrees.

Two modes:

  dispatch-guard-hook.py                    hook mode: read a Devin hook
                                            payload as JSON on stdin
  dispatch-guard-hook.py --install <wt>     merge the hook into the worktree's
                                            .devin/hooks.v1.json (idempotent,
                                            never clobbers)

Hook mode extracts tool_input.command and blocks a small deny list of
lane-unsafe shell commands. Exit codes follow the Devin hooks contract
(probe 2026-12-19): 0 = allow, 2 = block the tool call. Other non-zero codes
are logged by Devin as hook errors and do NOT block, so this script only
ever exits 0 or 2.

Denied by default
  * git push (any form, including --force and --dry-run)
  * deploy/promote scripts (deploy-card, deploy-*.sh, promote-*.sh,
    scripts/*deploy*)
  * tailscale funnel/up/serve/down/set/advertise/route changes
  * board-api mutations (curl -X POST/PUT/DELETE/PATCH, or data/upload
    flags, against /apps/board-api)
  * writes to docs/ssot/kanban/cards (board-api owns card mutations)
  * systemctl start/stop/restart/disable/... on system units (no --user)
  * ansible-playbook without --check

PostToolUse audit (added 2026-12-28, card
devin-sandbox-partial-containment-acp-review-blocked): the same script is
also wired as a PostToolUse hook (matcher covers exec/write/edit-shaped
tools). It never blocks — it appends one `decision=observe` line per call
recording tool name, success/error and a redacted/truncated argument
summary, giving dispatch lanes a post-hoc "what did the session touch"
trail alongside the PreToolUse deny log.

Escape hatch (both required, every use logged as allow-escape):
  DISPATCH_GUARD_ALLOW=1 in the session environment
  AND the marker file  $TASK_DIR/approved-push  (name: approved-push)

Off switch:
  DISPATCH_GUARD=off in the session environment -> every command allowed
  (devin-dispatch also skips wiring the hook at worktree start).

Logging: one line per decision to $DISPATCH_GUARD_LOG, else
$TASK_DIR/dispatch-guard.log, else /tmp/dispatch-guard.log. Commands are
truncated to 200 chars and common secret shapes are redacted; payload
values are never logged.

This is defense in depth, not a sandbox: it is a regex/token policy over
the shell command text, so obfuscation (variables, quoting, base64, or any
other binary that pushes) can evade it, and it only sees exec-style tool
calls (file-edit tools are out of scope). It exists to stop the honest but
over-eager agent, not a determined attacker.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time

MAX_CMD = 200
MARKER_NAME = "approved-push"
LOG_FALLBACK = "/tmp/dispatch-guard.log"
CARD_PATH = "docs/ssot/kanban/cards"
HOOK_ENTRY_MATCHER = "^(exec|write_to_process)$"
# PostToolUse audit covers the mutation-capable tool surface: shell exec,
# file writes/edits. Read-only tools (read/grep/glob) stay out to keep the
# log readable.
POSTTOOLUSE_MATCHER = "^(exec|write_to_process|write|edit|notebook_edit)$"

# ---------------------------------------------------------------------------
# logging helpers
# ---------------------------------------------------------------------------

_SECRET_RES = (
    re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)\b(token|api[_-]?key|password|passwd|secret|authorization)"
               r"\b(\s*[=:]\s*|\s+)(\S+)"),
    re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@"),
)


def _redact(text: str) -> str:
    """Mask common secret shapes; never a guarantee, hence truncation too."""
    text = _SECRET_RES[0].sub(r"\1 <redacted>", text)
    text = _SECRET_RES[1].sub(
        lambda m: "%s%s<redacted>" % (m.group(1), m.group(2)), text)
    return _SECRET_RES[2].sub(r"\1<redacted>@", text)


def _short(cmd: str) -> str:
    flat = _redact(" ".join((cmd or "").split()))
    return flat[:MAX_CMD] + ("..." if len(flat) > MAX_CMD else "")


def _log_path() -> str:
    explicit = os.environ.get("DISPATCH_GUARD_LOG")
    if explicit:
        return explicit
    task_dir = os.environ.get("TASK_DIR")
    if task_dir and os.path.isdir(task_dir):
        return os.path.join(task_dir, "dispatch-guard.log")
    return LOG_FALLBACK


def _log(decision: str, rule: str, cmd: str) -> None:
    line = "%s decision=%s rule=%s cmd=%s\n" % (
        time.strftime("%Y-%m-%dT%H:%M:%S%z"), decision, rule, _short(cmd))
    seen = set()
    for path in (_log_path(), LOG_FALLBACK):
        if path in seen:
            continue
        seen.add(path)
        try:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line)
            return
        except OSError:
            continue


# ---------------------------------------------------------------------------
# deny rules
# ---------------------------------------------------------------------------

_RULES = []  # [(name, reason, predicate(flat_command) -> bool)]


def _rule(name: str, reason: str):
    def register(fn):
        _RULES.append((name, reason, fn))
        return fn
    return register


def _segments(cmd: str) -> list:
    """Split a command line into simple-command segments."""
    return [seg for seg in re.split(r"[;&|]+", cmd) if seg.strip()]


_GIT_GLOBAL_WITH_VALUE = {
    "-C", "-c", "--git-dir", "--work-tree", "--namespace",
    "--exec-path", "--config-env", "--super-prefix",
}


@_rule("git-push", "git push is not allowed from a dispatch session; "
                   "leave the branch for merge-sweep or the operator")
def _git_push(cmd: str) -> bool:
    # Token-aware so `git log --grep push` is not a hit: skip git's global
    # options, then require the first subcommand to be `push`.
    for seg in _segments(cmd):
        match = re.search(r"\bgit\b(.*)", seg)
        if not match:
            continue
        tokens = match.group(1).split()
        i = 0
        while i < len(tokens):
            tok = tokens[i].strip("'\"")
            if tok in _GIT_GLOBAL_WITH_VALUE:
                i += 2
                continue
            if tok.startswith("-"):
                i += 1
                continue
            break
        if i < len(tokens) and tokens[i].strip("'\"") == "push":
            return True
    return False


_DEPLOY_RE = re.compile(
    r"\b(?:deploy-card|deploy-[A-Za-z0-9_.-]+\.sh|promote-[A-Za-z0-9_.-]+\.sh)\b"
    r"|(?:^|[\s/])scripts/[^\s;&|]*deploy")


@_rule("deploy", "deploy/promote scripts are blocked; promotion needs the operator")
def _deploy(cmd: str) -> bool:
    return _DEPLOY_RE.search(cmd) is not None


_TAILSCALE_RE = re.compile(
    r"\btailscale\b[^|;&]*\b(?:"
    r"funnel(?!\s+status\b)|serve(?!\s+status\b)|up|down|set|advertise|route)\b")


@_rule("tailscale", "tailscale funnel/up/serve changes are blocked; "
                    "only the operator changes the network")
def _tailscale(cmd: str) -> bool:
    return _TAILSCALE_RE.search(cmd) is not None


_MUTATION_METHOD_RE = re.compile(
    r"(?:-X|--request)[=\s]*(?:POST|PUT|DELETE|PATCH)\b", re.I)
_CURL_DATA_RE = re.compile(
    r"(?:^|\s)(?:-d|--data(?:-raw|-binary|-urlencode)?|-F|--form|-T|"
    r"--upload-file|--json)(?:\s|=)", re.I)
_CURL_GET_RE = re.compile(r"(?:^|\s)(?:-G|--get)(?:\s|$)")


@_rule("board-api-write", "board-api mutations are blocked in dispatch "
                          "sessions; use the card's request/answer channel")
def _board_api(cmd: str) -> bool:
    if not re.search(r"\bcurl\b", cmd) or "/apps/board-api" not in cmd:
        return False
    if _MUTATION_METHOD_RE.search(cmd):
        return True
    if _CURL_GET_RE.search(cmd):  # -G turns data flags into a GET
        return False
    return _CURL_DATA_RE.search(cmd) is not None


def _card_write(cmd: str) -> bool:
    path = re.escape(CARD_PATH)
    if CARD_PATH not in cmd:
        return False
    checks = (
        r">>?\s*[^\s;&|]*" + path,                    # redirect into the tree
        r"\btee\b[^|;&]*" + path,
        r"\b(?:cp|mv|rm|touch|truncate|install|dd|ln)\b[^|;&]*" + path,
        r"\bsed\b[^|;&]*(?:-i|--in-place)[^|;&]*" + path,
        r"\bperl\b[^|;&]*-i[^|;&]*" + path,
        r"\bgit\s+(?:apply|am|checkout|restore|rm|mv)\b[^|;&]*" + path,
        r"\bpython[0-9.]*\b[^|;&]*" + path + r"[^|;&]*(?:open|write)",
        r"\bpython[0-9.]*\b[^|;&]*(?:open|write)[^|;&]*" + path,
    )
    return any(re.search(pat, cmd) for pat in checks)


_RULES.append(("kanban-card-write",
               "writes to docs/ssot/kanban/cards are blocked; "
               "board-api owns card mutations",
               _card_write))

_SYSTEMCTL_VERB_RE = re.compile(
    r"\bsystemctl\b[^|;&]*\b(?:start|stop|restart|disable|enable|reload|"
    r"mask|unmask|kill|isolate)\b")


@_rule("systemctl-system", "system-level systemctl changes are blocked; "
                           "only --user units may be touched")
def _systemctl(cmd: str) -> bool:
    for seg in _segments(cmd):
        if _SYSTEMCTL_VERB_RE.search(seg) and "--user" not in seg:
            return True
    return False


@_rule("ansible-unchecked", "ansible-playbook runs need --check in dispatch sessions")
def _ansible(cmd: str) -> bool:
    for seg in _segments(cmd):
        if re.search(r"\bansible-playbook\b", seg) and not re.search(
                r"(?:^|\s)(?:--check|-C)(?:\s|$)", seg):
            return True
    return False


# ---------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------


def _flatten(cmd: str) -> str:
    cmd = re.sub(r"\\\r?\n", " ", cmd)
    return re.sub(r"[ \t\r\n]+", " ", cmd).strip()


def _escape_allowed() -> bool:
    if os.environ.get("DISPATCH_GUARD_ALLOW") != "1":
        return False
    task_dir = os.environ.get("TASK_DIR") or ""
    return bool(task_dir) and os.path.isfile(os.path.join(task_dir, MARKER_NAME))


def evaluate(cmd: str):
    """Return (decision, rule) with decision in allow|deny|allow-escape."""
    flat = _flatten(cmd)
    for name, _reason, predicate in _RULES:
        try:
            hit = predicate(flat)
        except Exception:  # a broken rule must not wedge the session
            hit = False
        if hit:
            return ("allow-escape" if _escape_allowed() else "deny"), name
    return "allow", "-"


def _extract_command(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return ""
    for key in ("command", "input"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _posttooluse_summary(payload: dict) -> str:
    """One-line audit summary for a PostToolUse payload."""
    tool = str(payload.get("tool_name") or "?")
    tool_input = payload.get("tool_input")
    hint = ""
    if isinstance(tool_input, dict):
        for key in ("command", "file_path", "notebook_path", "path",
                    "input"):
            value = tool_input.get(key)
            if isinstance(value, str) and value.strip():
                hint = value
                break
    resp = payload.get("tool_response")
    status = ""
    if isinstance(resp, dict):
        status = "ok" if resp.get("success") else "FAIL"
        err = resp.get("error")
        if isinstance(err, str) and err.strip():
            status += ":" + _short(err)
    return "tool=%s %s %s" % (tool, status, _short(hint))


# ---------------------------------------------------------------------------
# hook mode
# ---------------------------------------------------------------------------


def hook_main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        _log("allow", "unparsable-payload", raw)
        return 0
    if not isinstance(payload, dict):
        _log("allow", "unparsable-payload", raw)
        return 0
    if (os.environ.get("DISPATCH_GUARD") or "").lower() == "off":
        _log("allow", "off-switch", _extract_command(payload))
        return 0
    # PostToolUse payloads carry tool_response (PreToolUse never does);
    # hook_event_name is the documented field but treat the payload shape
    # as authoritative so a version skew cannot turn audit into a block.
    if payload.get("hook_event_name") == "PostToolUse" or \
            (payload.get("hook_event_name") is None
             and "tool_response" in payload):
        # Audit only — PostToolUse can inject context but never blocks a
        # call that already ran; keep it a pure observer.
        _log("observe", "posttooluse", _posttooluse_summary(payload))
        return 0
    cmd = _extract_command(payload)
    if not cmd:
        return 0  # not an exec-shaped call; nothing to police
    decision, rule = evaluate(cmd)
    _log(decision, rule, cmd)
    if decision == "deny":
        reason = next((r for n, r, _ in _RULES if n == rule), "blocked")
        sys.stderr.write("dispatch-guard: BLOCKED (%s): %s\n" % (rule, reason))
        return 2
    return 0


# ---------------------------------------------------------------------------
# install mode
# ---------------------------------------------------------------------------


def _hook_command() -> str:
    return "python3 " + shlex.quote(os.path.abspath(__file__))


def _wired(entries_key: str, data: dict) -> bool:
    for entry in data.get(entries_key) or []:
        if not isinstance(entry, dict):
            continue
        for hook in entry.get("hooks") or []:
            if isinstance(hook, dict) and \
                    "dispatch-guard-hook" in str(hook.get("command", "")):
                return True
    return False


def install_main(worktree: str) -> int:
    path = os.path.join(worktree, ".devin", "hooks.v1.json")
    data = {}
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            sys.stderr.write(
                "dispatch-guard: %s is not valid JSON (%s) - left untouched\n"
                % (path, exc))
            return 1
    if not isinstance(data, dict):
        sys.stderr.write(
            "dispatch-guard: %s is not a JSON object - left untouched\n" % path)
        return 1
    command = _hook_command()
    changed = False
    pre = data.setdefault("PreToolUse", [])
    if not isinstance(pre, list):
        sys.stderr.write(
            "dispatch-guard: %s PreToolUse is not a list - left untouched\n" % path)
        return 1
    if _wired("PreToolUse", data):
        print("dispatch-guard: already wired in %s" % path)
    else:
        pre.append({"matcher": HOOK_ENTRY_MATCHER,
                    "hooks": [{"type": "command", "command": command,
                               "timeout": 10}]})
        changed = True
    post = data.setdefault("PostToolUse", [])
    if not isinstance(post, list):
        sys.stderr.write(
            "dispatch-guard: %s PostToolUse is not a list - left untouched\n"
            % path)
        return 1
    if not _wired("PostToolUse", data):
        post.append({"matcher": POSTTOOLUSE_MATCHER,
                     "hooks": [{"type": "command", "command": command,
                                "timeout": 10}]})
        changed = True
    if not changed:
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    print("dispatch-guard: wired %s -> %s" % (path, command))
    return 0


def main(argv: list) -> int:
    if argv[:1] == ["--install"]:
        if len(argv) != 2:
            sys.stderr.write("usage: dispatch-guard-hook.py --install <worktree>\n")
            return 2
        return install_main(argv[1])
    return hook_main()


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception as exc:  # never wedge a session on a guard bug
        try:
            _log("allow", "internal-error", str(exc))
        except Exception:
            pass
        sys.exit(0)
