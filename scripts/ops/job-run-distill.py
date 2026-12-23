#!/usr/bin/env python3
"""job-run-distill.py — trend detection over the job-run metadata plane
(card job-run-metadata-rollout-distill, phase C of
job-run-metadata-unified-sink).

Reads MDDB collection "job-runs" (scripts/lib/jobruns.py) and turns
run envelopes into actionable findings:

  rc-streak   >= --rc-streak consecutive failing runs (rc!=0, or
               service_result != success on systemd envelopes)
  slowdown    latest successful duration_s > --slow-ratio x the median
               of earlier successful runs, absolute delta >=
               --slow-min-delta-s, with >= --min-baseline samples

Findings file ONE kanban card per (job_id, host) via board-api
(jobrun-regress-<job>-<host>) — created in review, commented on
signature change / ~daily heartbeat, recovery-commented and
auto-closed when green (same lifecycle as job-health-sweep).

Jobs declaring `expected_alert_exit: true` in ssot.jobs.yml own their
rc semantics (e.g. aihub-credit-usage-sweep exits 0/1/2/3 =
ok/warn/crit/error and alerts through its own lane) — they are exempt
from rc-streak cards but still get slowdown detection.

Writes reports/job-run-distill/latest.json (emit_metrics source).

Usage:
  job-run-distill.py [--days 14] [--dry-run] [--no-alert]
Env: BOARD_API (default http://127.0.0.1:8787 — idc03 loopback),
     MDDB_BASE_URL, JOBRUNS_MAX_PAGES, JOB_DISTILL_STATE.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from lib import jobruns  # noqa: E402

MANIFEST = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"
BOARD_API = os.environ.get("BOARD_API", "http://127.0.0.1:8787").rstrip("/")
STATE = Path(os.environ.get(
    "JOB_DISTILL_STATE",
    str(Path.home() / ".local/state/job-run-distill.json")))
REPORT = REPO / "reports" / "job-run-distill" / "latest.json"

RC_STREAK = 3
SLOW_RATIO = 2.0
SLOW_MIN_DELTA_S = 5.0
MIN_BASELINE = 6
HEARTBEAT_S = 20 * 3600      # re-comment an unchanged finding ~daily
MAX_COMMENT_CHARS = 480


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds")


def _slug(s: str, cap: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")
    return s[:cap].strip("-") or "x"


def card_id_for(job_id: str, host: str) -> str:
    return f"jobrun-regress-{_slug(job_id)}-{_slug(host, 20)}"


# ------------------------------------------------------------- manifest
def load_manifest_flags() -> dict:
    """{(id, host): {"expected_alert_exit": bool}} from ssot.jobs.yml."""
    try:
        man = yaml.safe_load(MANIFEST.read_text()) or {}
    except Exception:
        return {}
    return {(j.get("id"), j.get("host")): j for j in man.get("jobs", [])}


# --------------------------------------------------------------- detect
def _median(xs: list[float]):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def detect(runs: list[dict], manifest: dict,
           rc_streak: int, slow_ratio: float,
           slow_min_delta: float, min_baseline: int) -> dict:
    """{(job_id, host): [finding, ...]} — findings carry stable
    `sig` strings so unchanged regressions dedupe to one card."""
    groups: dict = {}
    for e in runs:
        groups.setdefault((e.get("job_id"), e.get("host")), []).append(e)

    findings: dict = {}
    for (jid, host), es in groups.items():
        if not jid:
            continue
        # envelopes arrive ts-sorted from fetch_runs; re-key on the
        # parsed instant so same-host groups order identically even if
        # the caller passed an unsorted list.
        es.sort(key=lambda e: jobruns._parse_ts(
            e.get("ts_end")) or datetime.min.replace(tzinfo=timezone.utc))
        out = []
        job = manifest.get((jid, host)) or {}

        # --- rc streak (trailing consecutive failures)
        streak = 0
        for e in reversed(es):
            if jobruns.is_failure(e):
                streak += 1
            else:
                break
        if streak >= rc_streak and not job.get("expected_alert_exit"):
            last = es[-1]
            out.append({
                "type": "rc-streak",
                "sig": f"rc-streak:{streak}",
                "detail": (f"{streak} consecutive failing runs "
                           f"(latest rc={last.get('rc')}, "
                           f"result={last.get('service_result')}, "
                           f"ts={last.get('ts_end')})"),
            })

        # --- slowdown: latest good run vs median of earlier good runs
        good = [e for e in es
                if not jobruns.is_failure(e)
                and isinstance(e.get("duration_s"), (int, float))]
        if len(good) > min_baseline:
            base = _median([e["duration_s"] for e in good[:-1]])
            last = good[-1]
            if base and base > 0:
                delta = last["duration_s"] - base
                if (last["duration_s"] >= base * slow_ratio
                        and delta >= slow_min_delta):
                    out.append({
                        "type": "slowdown",
                        "sig": f"slowdown:{last['duration_s']:.1f}",
                        "detail": (f"latest run {last['duration_s']:.1f}s "
                                   f"vs {min_baseline}+run median "
                                   f"{base:.1f}s ({last['duration_s'] / base:.1f}x, "
                                   f"n={len(good) - 1})"),
                    })
        if out:
            findings[(jid, host)] = out
    return findings


# -------------------------------------------------------------- board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(
                url, headers={"User-Agent": "job-run-distill/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "job-run-distill/1.0"})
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


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error' — same contract as
    job-health-sweep.card_exists."""
    st, payload, err = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload, err = api(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {err or payload}"


def comment(card_id: str, text: str, req: str = "") -> bool:
    body = {"id": card_id, "from": "chaba", "text": text[:MAX_COMMENT_CHARS]}
    if req:
        body["request_id"] = req
    ok, msg = post("/comment", body)
    if not ok:
        sys.stderr.write(f"job-run-distill: comment failed: {msg}\n")
    return ok


def ensure_card(card_id: str, jid: str, host: str,
                findings: list[dict], exists: str) -> bool:
    if exists == "missing":
        lines = "\n".join(f"- {f['type']}: {f['detail']}"
                          for f in findings)
        body = {
            "id": card_id,
            "title": f"Job-run regression — {jid} on {host}",
            "column": "review",
            "review_kind": "triage",
            "autonomy": "t2",
            "auto_done_when": [f"job_green:{jid}@{host}"],
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "jobs", "job-run-distill", host],
            "brief": ("Automated distill over the job-run metadata plane "
                      "(MDDB job-runs collection, scripts/ops/"
                      "job-run-distill.py) flagged a duration or "
                      "consecutive-failure regression for this declared "
                      "ssot.jobs.yml job. Evidence commands: `python3 "
                      "scripts/ops/job-runs.py list --job <id> --host "
                      "<h> --since 7d` and `... last <id> --host <h>`. "
                      "The card auto-closes when the job is green "
                      "again; do not dispatch."),
            "note": (f"{jid} @ {host}:\n{lines}\n"
                     "Generated by job-run-distill — do not dispatch."),
            "help": ("Compare recent envelopes: `python3 scripts/ops/"
                     "job-runs.py stats --since 14d | grep "
                     f"{_slug(jid)} `. Journal tail: `journalctl --user "
                     f"-u {jid}.service -n 100` on {host}. Declared "
                     "job: docs/ssot/infrastructure/ssot.jobs.yml."),
            "text": "auto-card from job-run-distill",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok:
            return True
        if "already exists" in msg:
            return True
        sys.stderr.write(f"job-run-distill: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": card_id, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment(card_id,
                    f"[job-run-distill] {jid} regressed again on {host} "
                    "— card reopened.")
            return True
        sys.stderr.write(f"job-run-distill: reopen failed: {msg}\n")
        return False
    return exists == "open"


# ----------------------------------------------------------------- state
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"keys": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


# ------------------------------------------------------------------ main
def run(days: float, dry_run: bool, no_alert: bool,
        rc_streak: int, slow_ratio: float, slow_min_delta: float,
        min_baseline: int) -> int:
    since_dt = datetime.now(timezone.utc) - timedelta(days=days)

    try:
        runs = jobruns.fetch_runs(since=since_dt)
    except Exception as e:
        sys.stderr.write(f"job-run-distill: job-runs fetch failed: {e}\n")
        return 1
    manifest = load_manifest_flags()
    findings = detect(runs, manifest, rc_streak, slow_ratio,
                      slow_min_delta, min_baseline)

    print(f"job-run-distill: {len(runs)} run(s) in {days}d window, "
          f"{len(findings)} finding group(s)")
    for (jid, host), fs in sorted(findings.items()):
        for f in fs:
            print(f"  {f['type']:9} {jid} @ {host}: {f['detail']}")

    stats = {"generated_at": _now(), "window_days": days,
             "runs_scanned": len(runs), "finding_groups": len(findings),
             "findings": sum(len(v) for v in findings.values()),
             "dry_run": dry_run, "cards_created": 0, "comments": 0,
             "recovered": 0, "board": "skipped" if (dry_run or no_alert)
             else "posted"}

    if dry_run or no_alert:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(stats, indent=1))
        return 0

    if not runs:
        # An empty window is no evidence either way — e.g. the ts-meta
        # transition gap where the reader filters on meta.ts but emits
        # haven't stamped it yet. Never let it mass-"recover" or
        # auto-close live regression cards.
        stats["board"] = "skipped-empty-window"
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(stats, indent=1))
        print("job-run-distill: 0 runs in window — board writes skipped")
        return 0

    st = load_state()
    keys_state = st.setdefault("keys", {})
    now_ts = time.time()

    for (jid, host), fs in sorted(findings.items()):
        cid = card_id_for(jid, host)
        sig = hashlib.sha1(
            "|".join(sorted(f["sig"] for f in fs)).encode()).hexdigest()[:12]
        ent = keys_state.get(cid, {})
        exists = card_state(cid)
        if exists == "error":
            sys.stderr.write(
                f"job-run-distill: card probe failed for {cid} — "
                "skipping board writes for it this run\n")
            continue
        was_missing = exists == "missing"
        opened = ensure_card(cid, jid, host, fs, exists)
        if not opened:
            continue
        # comment when the finding signature moved or the heartbeat is
        # due — an unchanged regression does not spam the card daily
        # beyond ~one comment per HEARTBEAT_S. A brand-new card already
        # carries the findings in its note — no redundant comment.
        last_at = float(ent.get("last_comment_at") or 0)
        if not was_missing and (
                ent.get("signature") != sig
                or now_ts - last_at > HEARTBEAT_S):
            ep = int(ent.get("episode", 0))
            lines = "\n".join(f"- {f['type']}: {f['detail']}"
                              for f in fs)
            rid = f"jrd-{cid}-e{ep}"
            head = (f"[job-run-distill] {jid} @ {host} — "
                    f"{len(fs)} finding(s):\n")
            if comment(cid, head + lines, req=rid):
                ent["episode"] = ep + 1
                stats["comments"] += 1
        ent.update({"signature": sig, "state": "alerting",
                    "last_comment_at": now_ts,
                    "job_id": jid, "host": host,
                    "findings": [f["sig"] for f in fs]})
        if not ent.get("first_seen"):
            ent["first_seen"] = _now()
        keys_state[cid] = ent
        if exists == "missing":
            stats["cards_created"] += 1

    # recovery: keys that were alerting but produced no findings this
    # run get one RECOVERED comment; their cards auto-close when no
    # findings remain at all.
    live_ids = {card_id_for(j, h) for (j, h) in findings}
    for cid, ent in list(keys_state.items()):
        if ent.get("state") != "alerting" or cid in live_ids:
            continue
        jid, host = ent.get("job_id"), ent.get("host")
        exists = card_state(cid)
        if exists == "open":
            ep = int(ent.get("episode", 0))
            rid = f"jrd-{cid}-rec-e{ep}"
            if comment(cid, f"[job-run-distill] RECOVERED: {jid} @ "
                            f"{host} — no regression findings in the "
                            "latest window.", req=rid):
                stats["recovered"] += 1
        ent["state"] = "ok"
        ent.pop("first_seen", None)

    # auto-close cards whose job/host has zero findings now
    for cid, ent in list(keys_state.items()):
        if ent.get("state") == "alerting":
            continue
        jid, host = ent.get("job_id"), ent.get("host")
        if not jid:
            continue
        if (jid, host) in findings:
            continue
        exists = card_state(cid)
        if exists == "open":
            ok, msg = post("/action", {"id": cid, "do": "close",
                                       "from": "chaba"})
            if ok:
                print(f"job-run-distill: card {cid} auto-closed")
            else:
                sys.stderr.write(
                    f"job-run-distill: auto-close {cid} failed: {msg}\n")

    st["last_run"] = _now()
    save_state(st)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(stats, indent=1))
    print(f"job-run-distill: cards_created={stats['cards_created']} "
          f"comments={stats['comments']} recovered={stats['recovered']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=float, default=14.0,
                    help="analysis window (default 14d)")
    ap.add_argument("--rc-streak", type=int, default=RC_STREAK)
    ap.add_argument("--slow-ratio", type=float, default=SLOW_RATIO)
    ap.add_argument("--slow-min-delta", type=float,
                    default=SLOW_MIN_DELTA_S)
    ap.add_argument("--min-baseline", type=int, default=MIN_BASELINE)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-alert", action="store_true")
    a = ap.parse_args()
    return run(a.days, a.dry_run, a.no_alert, a.rc_streak, a.slow_ratio,
               a.slow_min_delta, a.min_baseline)


if __name__ == "__main__":
    sys.exit(main())
