#!/usr/bin/env python3
"""served-checkout watchdog (OPS-1117).

Watches the single-writer checkout ~/CascadeProjects/chaba-tony-dell on
idc03 — the tree kanban-commit.timer commits card writes into and
board-api saves through. OPS-1075 lesson: board-api write latency
tracks served-checkout health. The OPS-1074 divergence (~2300 ahead /
~1500 behind / one unresolved conflict) accumulated for days and was
only discovered via >60s write timeouts — nothing monitored it.

Checks (local git, no ssh — the subject is the checkout itself):
  * behind:   rev-list HEAD..origin/master > --behind-max (default 50)
              — pulls aren't landing (divergence / fetch failure)
  * ahead:    rev-list origin/master..HEAD > --ahead-max (default 200)
              — pushes aren't landing (single digits is normal churn)
  * dirty:    status --porcelain lines > --dirty-max (default 50)
              — writer churn is single digits; dozens = incident mess
  * unmerged: ls-files -u count > 0 — unresolved conflict; a pull died
              mid-merge. Always alerts.

Service provenance (extension — the Nov-4-6 anomaly: the door served
for two days off a hand-started exec-checkout process while
chaba-board-api.service was dead; and on Nov-7 it ran pre-restart code
for ~15h while the checkout had moved):
  * service-inactive:   is-active != active — the door is whatever
                        process grabbed the port, not the declared unit
  * service-provenance: unit ExecStart is not anchored on the served
                        checkout — wrong-code topology
  * service-stale:      the ExecStart script's mtime is newer than
                        ExecMainStartTimestampUSec — a pull updated the
                        code under a running old process

A best-effort `git fetch` runs first so `behind` is measured against a
fresh ref (fetch never touches the worktree; failure just means we
measure against the last-known ref).

Alert channel: board-api /inbox (same door as system-report-watchdog) —
a deduped focus-inbox entry that surfaces in the daily brief — PLUS a
durable kanban card `served-checkout-watchdog` (card
checkout-divergence-alarm-wiring, OPS-0084): /inbox is ephemeral and the
2026-12 OPS-0084 divergence (258 behind / 1936 ahead, board-api serving
pre-OPS-2612 code ~2 days) proved inbox-only alerting is not enough.
The card lane dedupes on the active-condition fingerprint — a comment
only when the condition SET changes; recovery posts one "recovered"
comment and moves the card to done. Dedupe per condition, at most once
per --repeat-h (default 12h) for the inbox leg. Recovery is silent +
journaled on the inbox side, matching its no-resolve semantics.

Exit 0 healthy, 1 when alerting (service-failure semantics so the unit
shows in `systemctl --user failed` too).
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

SERVED = Path.home() / "CascadeProjects/chaba-tony-dell"
BOARD_API = "https://idc03.taila0626a.ts.net:10000"
STATE = Path.home() / ".local/state/served-checkout-watchdog.json"
GIT_TIMEOUT = 30
LABEL = "Served checkout unhealthy — idc03 writer"
TAGS = ["ops", "monitor", "served-checkout", "ops-1117"]
CARD_ID = "served-checkout-watchdog"
CARD_FROM = "chaba"


def git(repo: Path, *args: str,
        timeout: int = GIT_TIMEOUT) -> tuple[str, str | None]:
    """(stdout, error) for `git -C <repo> <args>`."""
    try:
        r = subprocess.run(["git", "-C", str(repo), *args],
                           capture_output=True, text=True,
                           timeout=timeout)
    except Exception as e:
        return "", f"git {' '.join(args)} failed: {e}"
    if r.returncode != 0:
        return "", (f"git {' '.join(args)} rc={r.returncode}: "
                    f"{(r.stderr or '').strip()[:200]}")
    return r.stdout.strip(), None


def count(out: str) -> int:
    return int(out) if out.isdigit() else -1


def collect(repo: Path) -> tuple[dict, str | None]:
    """All metrics in one pass. (metrics, fatal_error)."""
    git(repo, "fetch", "-q", "--no-tags", "origin",
        timeout=20)  # best-effort
    m = {}
    out, err = git(repo, "rev-list", "--count", "HEAD..origin/master")
    if err:
        return m, err
    m["behind"] = count(out)
    out, err = git(repo, "rev-list", "--count", "origin/master..HEAD")
    if err:
        return m, err
    m["ahead"] = count(out)
    out, err = git(repo, "status", "--porcelain")
    if err:
        return m, err
    m["dirty"] = len(out.splitlines()) if out else 0
    out, err = git(repo, "ls-files", "-u")
    if err:
        return m, err
    m["unmerged"] = len(out.splitlines()) if out else 0
    return m, None


def sh(*args: str, timeout: int = 15) -> str:
    try:
        r = subprocess.run(list(args), capture_output=True, text=True,
                           timeout=timeout)
        return r.stdout.strip()
    except Exception:
        return ""


def service_problems(unit: str, served: Path) -> list[tuple[str, str]]:
    """systemctl --user probes for the door service's provenance."""
    probs = []
    if sh("systemctl", "--user", "is-active", unit) != "active":
        probs.append(("service-inactive",
                      f"{unit} is not active — the door may be a "
                      "hand-started process off the wrong checkout "
                      "(Nov-4-6 anomaly)"))
        return probs  # dead unit: provenance/stale checks are moot
    show = sh("systemctl", "--user", "show", unit,
              "-p", "ExecStart", "-p", "ExecMainStartTimestampUSec")
    if served.name not in show:
        probs.append(("service-provenance",
                      f"{unit} ExecStart is not anchored on {served} — "
                      "unit file or process is off the declared checkout"))
        return probs  # can't locate the script to mtime-check
    started_us = 0
    for line in show.splitlines():
        if line.startswith("ExecMainStartTimestampUSec="):
            try:
                started_us = int(line.split("=", 1)[1])
            except ValueError:
                pass
    for tok in show.split():
        tok = tok.strip("{};")
        if served.name in tok and tok.endswith(".py"):
            script = Path(tok) if tok.startswith("/") \
                else served / Path(tok).name
            if script.exists() and started_us \
                    and script.stat().st_mtime > started_us / 1e6:
                probs.append(("service-stale",
                              f"{script.name} changed at "
                              f"{dt.datetime.fromtimestamp(script.stat().st_mtime):%Y-%m-%d %H:%M} "
                              f"but {unit} started earlier — running "
                              "pre-update code until restarted"))
            break
    return probs


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"conditions": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    with tmp.open("w") as f:
        f.write(json.dumps(st))
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(STATE)


def recently_alerted(st: dict, cond: str, repeat_h: float) -> bool:
    at = st.get("conditions", {}).get(cond)
    if not at:
        return False
    try:
        return (dt.datetime.now(dt.timezone.utc)
                - dt.datetime.fromisoformat(at)).total_seconds() < repeat_h * 3600
    except Exception:
        return False


def file_inbox(text: str) -> bool:
    body = {"text": text, "label": LABEL, "priority": "high",
            "tags": TAGS, "owner": "tony"}
    try:
        req = urllib.request.Request(
            f"{BOARD_API}/inbox", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        sys.stderr.write(f"watchdog: inbox post failed: {e}\n")
        return False


# ------------------------------------------------------------- card lane
# Durable kanban card (card checkout-divergence-alarm-wiring): the inbox
# entry is a daily-brief blip; the card is the board-visible artifact
# that survives until the divergence is actually resolved. Pattern
# mirrors scripts/ops/backup-freshness-watch.py.


def api_get(path: str, timeout: int = 30):
    """GET board-api. Returns (status, json|None, err)."""
    try:
        req = urllib.request.Request(
            f"{BOARD_API}{path}",
            headers={"User-Agent": "served-checkout-watchdog/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def api_post(path: str, body: dict, timeout: int = 30):
    try:
        req = urllib.request.Request(
            f"{BOARD_API}{path}", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "User-Agent": "served-checkout-watchdog/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                payload = json.loads(r.read() or b"{}")
            except Exception:
                payload = {}
            return r.status, payload, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def card_post(path: str, body: dict) -> bool:
    st, payload, err = api_post(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True
    sys.stderr.write(f"watchdog: card {path} failed: http {st}: "
                     f"{err or payload}\n")
    return False


def card_comment(text: str) -> bool:
    return card_post("/comment",
                     {"id": CARD_ID, "from": CARD_FROM,
                      "text": text[:900]})


def card_state() -> str:
    """'missing'|'open'|'done'|'error'."""
    st, payload, _err = api_get(f"/card/{CARD_ID}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def ensure_card(details: list[tuple[str, str]], metrics: dict) -> bool:
    """Create (or reopen) the watchdog card. True when known-open."""
    exists = card_state()
    if exists == "missing":
        conds = ", ".join(c for c, _ in details) or "unknown"
        body = {
            "id": CARD_ID,
            "title": "Served checkout diverged on idc03 — services run "
                     "non-master code",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "served-checkout", "single-writer",
                     "ops-1117", "ops-0084"],
            "brief": ("Automated watchdog (scripts/ops/"
                      "served-checkout-watchdog.py, hourly on idc03) "
                      "found the single-writer checkout "
                      "~/CascadeProjects/chaba-tony-dell diverged or "
                      "otherwise unhealthy — kanban-commit pushes or "
                      "git-safe-pull merges are not landing, so "
                      "board-api and every served-path job run code "
                      "that matches neither side (the OPS-0084 class: "
                      "pre-OPS-2612 board-api served ~2 days). Resolve "
                      "the checkout per git-safe-pull.sh / single-writer "
                      "rules; the card auto-closes on recovery."),
            "note": (f"Active conditions: {conds}. "
                     f"Metrics: behind={metrics.get('behind')} "
                     f"ahead={metrics.get('ahead')} "
                     f"dirty={metrics.get('dirty')} "
                     f"unmerged={metrics.get('unmerged')}. "
                     "Generated by served-checkout-watchdog — deduped "
                     "on the condition fingerprint."),
            "help": ("On idc03: `cd ~/CascadeProjects/chaba-tony-dell && "
                     "git status` — look for MERGE_HEAD/rebase dirs, "
                     "then follow scripts/git-safe-pull.sh rescue "
                     "flow. kanban-commit.timer must be able to pull "
                     "AND push; check its journal for git-safe-push "
                     "failures."),
            "text": "auto-card from served-checkout-watchdog",
            "from": CARD_FROM,
        }
        st, payload, err = api_post("/card", body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True
        if "already exists" in str(err or payload):
            return True
        sys.stderr.write(f"watchdog: card create failed: http {st}: "
                         f"{err or payload}\n")
        return False
    if exists == "done":
        st, payload, err = api_post("/action", {
            "id": CARD_ID, "do": "move", "column": "review",
            "reason": "served checkout diverged again — reopening",
            "from": CARD_FROM})
        if st == 200 and isinstance(payload, dict) and \
                payload.get("ok"):
            return True
        sys.stderr.write(f"watchdog: card reopen failed: http {st}: "
                         f"{err or payload}\n")
        return False
    return exists == "open" or exists == "error"


def close_card() -> bool:
    """Recovery: comment + move to done (best-effort both legs)."""
    ok = card_comment(
        "served-checkout-watchdog: recovered — checkout metrics back "
        "inside thresholds. Auto-closing.")
    st, payload, err = api_post("/action", {
        "id": CARD_ID, "do": "move", "column": "done",
        "reason": "served checkout healthy again",
        "from": CARD_FROM})
    if not (st == 200 and isinstance(payload, dict)
            and payload.get("ok")):
        sys.stderr.write(f"watchdog: card close failed: http {st}: "
                         f"{err or payload}\n")
        ok = ok and False
    return ok


def sync_card(problems: list[tuple[str, str]], metrics: dict,
              st: dict) -> None:
    """Card lane deduped on the active-condition fingerprint — a comment
    only when the SET of conditions changes, create/reopen on first
    sight, close on full recovery. card_fp advances only when the board
    write fully lands, so a board-api outage retries next run instead
    of silently swallowing the alert."""
    fp = "+".join(sorted(c for c, _ in problems)) or "clean"
    if fp == st.get("card_fp"):
        return
    if problems:
        detail = "; ".join(d for _, d in problems)
        if ensure_card(problems, metrics) and card_comment(
                f"served-checkout-watchdog: active conditions "
                f"[{fp}]. {detail} Metrics: behind={metrics.get('behind')} "
                f"ahead={metrics.get('ahead')} dirty={metrics.get('dirty')} "
                f"unmerged={metrics.get('unmerged')} on {SERVED}. Hourly "
                "watchdog — this card updates only when the condition "
                "set changes and closes on recovery."):
            st["card_fp"] = fp
    elif st.get("card_fp") and st["card_fp"] != "clean":
        if close_card():
            st["card_fp"] = fp
    else:
        st["card_fp"] = fp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--served-dir", default=str(SERVED),
                    help="served checkout path (testing override)")
    ap.add_argument("--behind-max", type=int, default=50)
    ap.add_argument("--ahead-max", type=int, default=200)
    ap.add_argument("--dirty-max", type=int, default=50)
    ap.add_argument("--repeat-h", type=float, default=12.0,
                    help="min hours between repeat alerts per condition")
    ap.add_argument("--service-unit", default="chaba-board-api.service",
                    help="user unit expected to serve the door off the "
                         "served checkout; '' disables service checks")
    ap.add_argument("--no-alert", action="store_true",
                    help="check only, print verdict")
    args = ap.parse_args()

    served = Path(args.served_dir)
    m, err = collect(served)
    st = load_state()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rc = 0
    problems = []

    if err:
        problems.append(("unreachable", f"served checkout unreadable — {err}"))
    else:
        if m["unmerged"] > 0:
            problems.append((
                "unmerged",
                f"{m['unmerged']} unmerged path(s) — a pull died mid-merge. "
                "Resolve per git-safe-pull.sh / the single-writer rules."))
        if m["behind"] > args.behind_max:
            problems.append((
                "behind",
                f"{m['behind']} commits behind origin/master "
                f"(threshold {args.behind_max}) — pulls aren't landing."))
        if m["ahead"] > args.ahead_max:
            problems.append((
                "ahead",
                f"{m['ahead']} commits ahead of origin/master "
                f"(threshold {args.ahead_max}) — pushes aren't landing."))
        if m["dirty"] > args.dirty_max:
            problems.append((
                "dirty",
                f"{m['dirty']} dirty/untracked paths "
                f"(threshold {args.dirty_max}) — writer churn is normally "
                "single digits."))

    if args.service_unit:
        problems.extend(service_problems(args.service_unit, served))

    for cond, detail in problems:
        if recently_alerted(st, cond, args.repeat_h):
            print(f"alert suppressed (dedupe): {detail}")
            rc = 1
            continue
        text = (f"Served checkout {served} on idc03 is unhealthy: "
                f"{detail} Metrics: behind={m.get('behind')} "
                f"ahead={m.get('ahead')} dirty={m.get('dirty')} "
                f"unmerged={m.get('unmerged')}. Divergence made board-api "
                "writes take >60s last time (OPS-1074/1075) — check "
                "kanban-commit.timer and the checkout before writes "
                "degrade again.")
        if args.no_alert or file_inbox(text):
            st["conditions"][cond] = now
        print(f"ALERT: {detail}")
        rc = 1

    if not args.no_alert:
        try:
            sync_card(problems, m, st)
        except Exception as e:
            sys.stderr.write(f"watchdog: card sync failed: {e}\n")

    if not problems:
        print(f"ok — behind={m['behind']} ahead={m['ahead']} "
              f"dirty={m['dirty']} unmerged={m['unmerged']}")
        st["last_ok"] = now

    save_state(st)
    return rc


if __name__ == "__main__":
    sys.exit(main())
