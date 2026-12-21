#!/usr/bin/env python3
"""kanban-act.py — the T2 layer: Chaba pushes the button, with receipts.

Cards declare their own automation contract:

    autonomy: t2                    # absent/t1 = suggest-only, t3 = human-only
    auto_done_when:                 # ALL must pass — deterministic checks only
      - page_exists:kanban-brief
      - service_active:chaba-kanban-brief.timer@tony-dell
      - card_done:some-other-card
      - file_exists:scripts/ada/kanban-brief.py
    done_note: why this counts as done   # written into the card note

When every check passes, the card file gets column: done + a `verified:
auto <ts>` line and the card's note gains the done_note. Nothing else is
touched. Every action emits a kanban_act ops event (ada-ha-events-tony)
so the digest audits each autonomous move. Cap: MAX_ACTS per run.

Check kinds are the whole vocabulary — no arbitrary commands ever:

    page_exists:<slug>            CMS page exists
    card_done:<id>                named card is column:done
    file_exists:<repo-path>       path exists under the checkout
    service_active:<unit>@<host>  ssh systemctl --user is-active
    git_merged:<branch-prefix>    every origin/<prefix>* head is an
                                  ancestor of origin/master|main (uses
                                  local remote refs — the writer host's
                                  fetch cadence keeps them fresh)
    verified_true[:<id>]          card's verified flag is truthy —
                                  reads action.verified (merge-sweep /
                                  close_out) or top-level verified.
                                  No arg = this card.
    job_green:<job>@<host>[:N]    the job's last N run envelopes on the
                                  MDDB job-runs plane are all
                                  non-failure AND the newest run is
                                  fresh relative to the job's own
                                  cadence (alert producers' self-close
                                  backstop — card
                                  kanban-review-heap-auto-triage).
                                  N defaults to 3, capped at 10.

Eligibility gates (safety — spec'd on kanban-act-loop): only
column:review cards are considered, review_kind:decide cards are never
auto-closed, any open request or unanswered ask blocks the close, and
a fresh answered apply-type ask with no observed execution blocks it
too (merge-sweep's approved-apply hold, KNB-2689).

Runs from the chaba-tony-dell checkout (single-writer rule) as the
independent chaba-kanban-act systemd job — the kanban-commit timer
persists the card edits.

Env:
    MDDB_BASE_URL    default http://100.102.134.91:11023/v1 (leader)
    MDDB_OPS_URL     default http://100.123.163.11:11025/v1 (ops plane)
    REPO             default = this checkout root
    KANBAN_ACT_MAX   default 5 — cap on autonomous actions per run

Usage:
    kanban-act.py            # evaluate + act
    kanban-act.py --dry-run  # report what would act, change nothing
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "board"))
import card_io
import verify_contract as vc

REPO = Path(os.environ.get("REPO") or Path(__file__).resolve().parents[2])
CARDS_DIR = REPO / "docs/ssot/kanban/cards"
MDDB = os.environ.get(
    "MDDB_BASE_URL", "http://100.102.134.91:11023/v1").rstrip("/")
# ops-plane collections moved off the leader in the mddb-ops split —
# the leader copies are pre-split residue.
MDDB_OPS = os.environ.get(
    "MDDB_OPS_URL", "http://100.123.163.11:11025/v1").rstrip("/")
MDDB_CMS = os.environ.get(
    "MDDB_CMS_URL", "http://100.102.134.91:11027/v1").rstrip("/")
_CMS_COLS = ("ada-cms-", "chaba-", "kb-")
_CMS_EXACT = {"documents", "infrastructure-ssot", "devin-kb", "ada-tools",
              "ada-scenario", "ada-session-audit", "ada-tool-profile", "ssot"}
# ops collections per docs/kb/mddb-ops-split.md
_OPS_COLS = ("ada-ha-events-", "ada-ha-actions-", "ada-ha-snapshots-",
             "ada-ha-recall-summary-", "ada-ha-scenario-reports",
             "host-logs", "yomi-digest")


def _base(payload):
    c = str((payload or {}).get("collection", ""))
    if c.startswith(_OPS_COLS):
        return MDDB_OPS
    return (MDDB_CMS if c.startswith(_CMS_COLS) or c in _CMS_EXACT
            else MDDB)


OPS_COLLECTION = "ada-ha-events-tony"
MAX_ACTS = int(os.environ.get("KANBAN_ACT_MAX", "5"))

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.~-]+$")


# ---------- checks ----------

def check_card_done(arg: str, by_id: dict[str, dict], _card=None) -> bool:
    c = by_id.get(arg)
    return bool(c) and c.get("column") == "done"


def check_file_exists(arg: str, _by_id, _card=None) -> bool:
    p = (REPO / arg).resolve()
    return p.exists() and str(p).startswith(str(REPO.resolve()))


def check_service_active(arg: str, _by_id, _card=None) -> bool:
    unit, _, host = arg.partition("@")
    if not unit or not host or not _SAFE_ID.match(host):
        return False
    try:
        out = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
             f"systemctl --user is-active {unit}"],
            capture_output=True, text=True, timeout=15)
        return out.stdout.strip() == "active"
    except Exception:
        return False


def check_page_exists(arg: str, _by_id, _card=None) -> bool:
    try:
        docs = _post("search", {"collection": "ada-cms-pages",
                                "query": "", "limit": 500})
        return any(d.get("key") == arg for d in docs)
    except Exception:
        return False


_GIT_REF = re.compile(r"^[A-Za-z0-9._/~*-]+$")


def check_git_merged(arg: str, _by_id, _card=None) -> bool:
    """git_merged:<branch-prefix> — every origin/<prefix>* head is an
    ancestor of origin/master (or origin/main). Dispatch cards use the
    session branch prefix, e.g. git_merged:dispatch/20261008-150706."""
    if not arg or not _GIT_REF.match(arg):
        return False
    try:
        base = None
        for cand in ("origin/master", "origin/main"):
            r = subprocess.run(
                ["git", "-C", str(REPO), "rev-parse", "--verify", cand],
                capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                base = cand
                break
        if not base:
            return False
        heads = subprocess.run(
            ["git", "-C", str(REPO), "for-each-ref",
             f"refs/remotes/origin/{arg}*", "--format=%(objectname)"],
            capture_output=True, text=True, timeout=15)
        shas = [l.strip() for l in heads.stdout.splitlines() if l.strip()]
        if not shas:
            return False
        return all(
            subprocess.run(
                ["git", "-C", str(REPO), "merge-base", "--is-ancestor",
                 sha, base],
                capture_output=True, timeout=15).returncode == 0
            for sha in shas)
    except Exception:
        return False


def check_verified_true(arg: str, by_id: dict[str, dict],
                        card=None) -> bool:
    """verified_true[:<id>] — the card's verified flag is set. Covers both
    spellings: action.verified (merge-sweep / close_out stamp) and the
    top-level verified field (kanban-act writes 'verified: auto <ts>').
    No arg = the card being evaluated."""
    target = by_id.get(arg) if arg else card
    if not target:
        return False
    for v in (target.get("verified"),
              (target.get("action") or {}).get("verified")):
        if v is None:
            continue
        if isinstance(v, str) and v.strip().lower() in ("false", "0", "no"):
            continue
        return bool(v)
    return False


_JR = None
_JR_TRIED = False


def _jobruns():
    """Lazy import of scripts/lib/jobruns.py — the MDDB job-runs reader.
    None when the module can't load; job_green then fails closed."""
    global _JR, _JR_TRIED
    if _JR_TRIED:
        return _JR
    _JR_TRIED = True
    cand = REPO / "scripts" / "lib" / "jobruns.py"
    if not cand.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location("jobruns", cand)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _JR = mod
        return _JR
    except Exception:
        return None


_JOB_GREEN_DEFAULT_N = 3
_JOB_GREEN_MAX_N = 10
_JOB_GREEN_FRESH_FLOOR_S = 2 * 86400     # weekly+ cadences still count
_JOB_GREEN_FRESH_CAP_S = 30 * 86400      # but a month-silent job isn't green
_JOB_GREEN_WINDOW_S = 45 * 86400         # fetch horizon for the pair


def check_job_green(arg: str, _by_id, _card=None) -> bool:
    """job_green:<job_id>@<host>[:N] — trailing N run envelopes for the
    (job_id, host) pair on the MDDB job-runs plane are all non-failure,
    and the newest run is fresh relative to the job's own cadence:
    newest_ts - previous_ts gaps give the median interval; the newest
    run may be at most max(3x median gap, 2d) old, capped at 30d. A job
    that stopped emitting fails the freshness bound — silence is not
    green (job-health-sweep owns never-fires detection)."""
    if not arg:
        return False
    head, _, tail = arg.rpartition(":")
    n = _JOB_GREEN_DEFAULT_N
    if tail.isdigit():
        n = min(max(int(tail), 1), _JOB_GREEN_MAX_N)
        arg = head
    jid, _, host = arg.partition("@")
    if not jid or not host:
        return False
    jr = _jobruns()
    if jr is None:
        return False
    try:
        since = datetime.now(timezone.utc) - timedelta(
            seconds=_JOB_GREEN_WINDOW_S)
        runs = jr.fetch_runs(since=since, job_id=jid, host=host,
                             timeout=45, max_pages=8)
    except Exception:
        return False
    if len(runs) < n:
        return False
    tail_runs = runs[-n:]
    if any(jr.is_failure(e) for e in tail_runs):
        return False
    stamps = []
    for e in tail_runs:
        ts = jr._parse_ts(e.get("ts_end"))
        if ts is None:
            return False
        stamps.append(ts)
    newest = stamps[-1]
    if len(stamps) >= 2:
        gaps = sorted(
            (stamps[i] - stamps[i - 1]).total_seconds()
            for i in range(1, len(stamps)))
        med = gaps[len(gaps) // 2]
        bound = min(max(3 * med, _JOB_GREEN_FRESH_FLOOR_S),
                    _JOB_GREEN_FRESH_CAP_S)
    else:
        bound = _JOB_GREEN_FRESH_CAP_S
    age = (datetime.now(timezone.utc) - newest).total_seconds()
    return age <= bound


CHECKS = {
    "card_done": check_card_done,
    "file_exists": check_file_exists,
    "service_active": check_service_active,
    "page_exists": check_page_exists,
    "git_merged": check_git_merged,
    "verified_true": check_verified_true,
    "job_green": check_job_green,
}


_MS = None
_MS_TRIED = False


def _merge_sweep():
    """Lazy import of scripts/board/merge-sweep.py for its
    pending_apply_answer() — the approved-apply hold must gate EVERY
    verified->done path, not just merge-sweep's own drain
    (merge-sweep-auto-close-pending-approved-apply, KNB-2689): a card
    this layer closes would otherwise bypass the hold merge-sweep just
    put it in review for. None when the module can't load — the gate
    degrades open, same as the other optional imports here."""
    global _MS, _MS_TRIED
    if _MS_TRIED:
        return _MS
    _MS_TRIED = True
    cand = Path(__file__).resolve().parents[2] \
        / "scripts" / "board" / "merge-sweep.py"
    if not cand.exists():
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "merge_sweep", cand)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _MS = mod
    except Exception:
        _MS = None
    return _MS


def gate_hold_reason(c: dict) -> str | None:
    """Non-check safety gates for a t2 card — a reason string when the
    card must be held, None when it may be evaluated.

    * only the review column drains (backlog/doing cards wait — their
      checks passing early is not proof the work ran)
    * review_kind:decide is a human judgment call, always
    * an open request or unanswered ask blocks the close
    * a fresh answered apply-type ask with no observed execution
      blocks too — merge-sweep's approved-apply hold (KNB-2689)
    """
    if c.get("column") != "review":
        return f"column={c.get('column')!r} — only review drains"
    if (c.get("review_kind") or "").lower() == "decide":
        return "review_kind=decide — human only"
    blockers = [
        r.get("id") or str(r.get("ask", "?"))[:30]
        for r in c.get("requests") or []
        if isinstance(r, dict)
        and (r.get("status") or "open") != "answered"
    ]
    ask = c.get("ask") or {}
    if (isinstance(ask, dict) and ask.get("question")
            and (ask.get("status") or "open") != "answered"):
        blockers.append("ask")
    if blockers:
        return f"open request(s) {blockers} block close"
    ms = _merge_sweep()
    if ms is not None:
        try:
            pend = ms.pending_apply_answer(c)
        except Exception:
            pend = ""
        if pend:
            return (f"answered apply request {pend} — approved apply "
                    "has no observed execution (needs triage)")
        # spec-coverage gate (dispatch-closeout-spec-coverage-gate):
        # same hold merge-sweep's drain applies — a verified card whose
        # outcome doc declares uncovered spec items (or can't prove
        # coverage on a multi-item spec) never auto-closes here either
        try:
            cov = ms.spec_coverage_hold_reason(c)
        except Exception:
            cov = ""
        if cov:
            return cov
    return None


def _post(path, payload, timeout=30):
    req = urllib.request.Request(
        f"{_base(payload)}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def _ops_event(detail: str) -> None:
    """kanban_act audit line — lands in the ada ops digest."""
    try:
        now = datetime.now(timezone.utc)
        _post("add", {
            "collection": OPS_COLLECTION,
            "key": f"ops-kanban-act-{now:%Y%m%d%H%M%S%f}",
            "lang": "en", "contentMd": detail,
            "meta": {"kind": ["ops-event"], "type": ["kanban_act"],
                     "instance": ["tony"],
                     "ts": [now.isoformat(timespec="seconds")],
                     "written_by": ["kanban-act"]}})
    except Exception as e:
        print(f"warn: ops event failed: {e}", file=sys.stderr)


# ---------- card edit ----------

def mark_done(path: Path, card: dict, results: list[tuple[str, bool]]) -> None:
    """Surgical yaml rewrite: set column: done, stamp verified, append
    done_note. We edit the file text-wise so comments/other fields keep
    their formatting."""
    text = path.read_text()
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    if not re.search(r"^column:", text, re.M):
        raise ValueError(f"{path.name}: no column field")
    text = re.sub(r"^column:.*$", "column: done", text, count=1,
                  flags=re.M)
    if re.search(r"^verified:", text, re.M):
        text = re.sub(r"^verified:.*$", f"verified: 'auto {now}'",
                      text, count=1, flags=re.M)
    else:
        text = text.rstrip() + f"\nverified: 'auto {now}'\n"
    note = (card.get("done_note") or
            "auto-closed by kanban-act: all auto_done_when checks passed")
    text += (f"auto_close:\n  by: kanban-act\n  at: '{now}'\n"
             f"  note: >-\n    {note}\n  checks:\n"
             + "".join(f"    - '{expr} -> {'pass' if ok else 'fail'}'\n"
                       for expr, ok in results))
    card_io.atomic_write_text(path, text)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cards = []
    for f in sorted(CARDS_DIR.glob("*.yml")):
        try:
            c = yaml.safe_load(f.read_text()) or {}
        except Exception:
            continue
        c["_file"] = f
        cards.append(c)
    by_id = {c.get("id") or c["_file"].stem: c for c in cards}

    acted = considered = candidates = 0
    for c in cards:
        if (c.get("autonomy") or "t1").lower() != "t2":
            continue
        when = c.get("auto_done_when") or []
        if c.get("column") == "done" or not when:
            continue
        cid = c.get("id") or c["_file"].stem
        # OPS-1893: structured verify: cards are closed by
        # verify-closeout via /verify-close — auto_done_when must not
        # race it to done.
        if vc.is_structured(c):
            continue
        # Safety gates — the close must be boring (gate_hold_reason).
        if c.get("column") != "review":
            continue
        candidates += 1
        hold = gate_hold_reason(c)
        if hold:
            print(f"[hold] {cid}: {hold}")
            continue
        considered += 1
        results = []
        all_ok = True
        for expr in when:
            kind, _, arg = expr.partition(":")
            fn = CHECKS.get(kind)
            if fn is None:
                results.append((expr, False))
                all_ok = False
                break
            try:
                ok = fn(arg, by_id, c)
            except Exception:
                ok = False
            results.append((expr, ok))
            if not ok:
                all_ok = False
        if not all_ok:
            print(f"[hold] {cid}: "
                  f"{[f'{e}={o}' for e, o in results]}")
            continue
        # Independent-review gate (waiting_cards spec, KNB-0928): a card
        # whose deliverable is a model-produced report (report-linked or
        # model_report: true) may not auto-close on self-referential
        # checks alone — it needs externally-stamped evidence
        # (verified_true from merge-sweep/close_out, or git_merged).
        strong = ("verified_true", "git_merged")
        if (c.get("report") or c.get("model_report")) and not any(
                str(e).partition(":")[0] in strong for e, _ in results):
            print(f"[hold] {cid}: model report lacks independent "
                  f"verified evidence (need verified_true/git_merged "
                  f"in auto_done_when)")
            continue
        if acted >= MAX_ACTS:
            print(f"[cap] {cid}: MAX_ACTS reached — deferred")
            continue
        if args.dry_run:
            print(f"[would-act] {cid}: all {len(results)} checks pass")
            acted += 1
            continue
        mark_done(c["_file"], c, results)
        _ops_event(
            f"kanban-act closed `{cid}` — auto_done_when "
            f"{len(results)}/{len(results)} passed")
        print(f"[acted] {cid} -> done "
              f"({', '.join(e for e, _ in results)})")
        acted += 1

    print(f"kanban-act: {candidates} t2 review candidates, "
          f"{considered} evaluated, {acted} auto-closed"
          + (" (dry-run)" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
