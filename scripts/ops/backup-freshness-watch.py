#!/usr/bin/env python3
"""backup-freshness-watch — declared-backup-repo staleness sweep.

card backup-freshness-heartbeat (2026-12-12): push model — every backup
producer POSTs its outcome to board-api /backup-heartbeat after each
run (ExecStartPost success leg + ExecStopPost failure leg, wired by
ansible/playbooks/backup-heartbeat-converge.yml drop-ins). This watcher
is the single aggregation point on idc03 (ssot.jobs.yml
backup-freshness-watch, every 30min):

  1. loads the declared repo set from docs/ssot/ssot.backup-repos.yml;
  2. GETs board-api /backup-heartbeat (latest-per-repo map);
  3. verdicts per declared repo:
       no-heartbeat       — never reported (dead producer / timer killed
                            / hook not installed) — DISTINCT from a run
                            that happened and failed;
       reported-failure   — last heartbeat ok:false (ran and failed);
       stale              — last_ok older than stale_after_h;
  4. drift verdicts (same fail-loud pattern as job-health-sweep):
       undeclared-backup-job    — ssot.jobs.yml declares a backup-ish
                                   job with no repo entry here;
       undeclared-heartbeat-repo — board-api holds heartbeats for a repo
                                   id nobody declared.
  5. alerts through board-api: one auto card `backup-auto-freshness`
     (review/triage), comments on state change only — new finding,
     still-failing daily summary, recovered — auto-close when green,
     plus one /inbox note per run that files NEW findings.

Exit contract (OPS-0581): findings ride the board, so exit 0 when the
sweep completes; exit 1 only when the sweep itself cannot run
(manifests unreadable, board-api unreachable).

Env: BOARD_API / RUNNER_API override the board-api base URL,
     BACKUP_WATCH_STATE, BACKUP_WATCH_NO_ALERT=1 (evaluate + print,
     no board writes).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - idc03 ships PyYAML
    sys.stderr.write("backup-freshness-watch: PyYAML required\n")
    sys.exit(2)

REPO = Path(__file__).resolve().parents[2]
REPOS_YML = REPO / "docs" / "ssot" / "ssot.backup-repos.yml"
JOBS_YML = REPO / "docs" / "ssot" / "infrastructure" / "ssot.jobs.yml"
STATE = Path(os.environ.get(
    "BACKUP_WATCH_STATE",
    str(Path.home() / ".local/state/backup-freshness-watch.json"))
).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_ID = "backup-auto-freshness"

BACKUP_JOB_RE = re.compile(r"backup|restic", re.I)
DEFAULT_STALE_H = 26.0
SUMMARY_EVERY_S = 20 * 3600
MAX_COMMENT_ITEMS = 8


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds")


def load_repos(path: Path) -> tuple[list[dict], set[str]]:
    """(enabled repo entries, excluded job-id set)."""
    doc = yaml.safe_load(Path(path).read_text()) or {}
    excluded = {str(x) for x in (doc.get("excluded_jobs") or [])}
    repos = [r for r in (doc.get("repos") or [])
             if isinstance(r, dict) and r.get("id")
             and r.get("enabled", True)]
    return repos, excluded


def declared_pairs(repos: list[dict]) -> set[tuple[str, str]]:
    """(ssot.jobs job id, host) pairs the registry covers — the
    undeclared-job detector's expectation set. job:null entries
    (ansible-only producers like macbook restic) declare no ssot.jobs
    pair by definition."""
    return {(str(r.get("job")), str(r.get("host")))
            for r in repos if r.get("job")}


def undeclared_backup_jobs(jobs_yml: Path, pairs: set[tuple[str, str]],
                           excluded: set[str]) -> list[tuple[str, str]]:
    """ssot.jobs.yml (job_id, host) pairs matching the backup-ish id
    pattern that no declared repo covers — a NEW backup job landed
    without a heartbeat repo (same fail-loud contract as
    job-health-sweep's undeclared-unit pass)."""
    doc = yaml.safe_load(Path(jobs_yml).read_text()) or {}
    found = []
    for j in doc.get("jobs") or []:
        jid = str(j.get("id") or "")
        host = str(j.get("host") or "")
        if not jid or jid in excluded:
            continue
        if not BACKUP_JOB_RE.search(jid):
            continue
        if j.get("enabled", True) is False:
            continue
        if (jid, host) not in pairs:
            found.append((jid, host))
    return sorted(set(found))


def api_get(path: str, timeout: int = 30):
    """GET board-api. Returns (status, json|None, err)."""
    try:
        req = urllib.request.Request(
            f"{BOARD_API}{path}",
            headers={"User-Agent": "backup-freshness-watch/1.0"})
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
                     "User-Agent": "backup-freshness-watch/1.0"})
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


def post(path: str, body: dict) -> tuple[bool, str]:
    st, payload, err = api_post(path, body)
    if st == 200 and isinstance(payload, dict) and payload.get("ok"):
        return True, str(payload.get("message") or "")
    return False, f"http {st}: {err or payload}"


def comment(card_id: str, text: str, req: str = "") -> bool:
    body = {"id": card_id, "from": "chaba", "text": text[:500]}
    if req:
        body["request_id"] = req
    ok, msg = post("/comment", body)
    if not ok:
        sys.stderr.write(f"backup-freshness-watch: comment failed: "
                         f"{msg}\n")
    return ok


def inbox_note(text: str, tags: list[str]) -> bool:
    ok, msg = post("/inbox", {
        "text": text[:900],
        "label": "backup freshness alert",
        "priority": "high",
        "tags": ["ops", "backup", "freshness"] + tags[:4]})
    if not ok:
        sys.stderr.write(f"backup-freshness-watch: inbox failed: "
                         f"{msg}\n")
    return ok


def card_state(card_id: str) -> str:
    """'missing'|'open'|'done'|'error'."""
    st, payload, err = api_get(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def ensure_card(failing: dict[str, dict], exists: str) -> bool:
    """Create (or reopen) the auto card. True when known-open."""
    n = len(failing)
    if exists == "missing":
        names = ", ".join(sorted(failing))[:300]
        body = {
            "id": CARD_ID,
            "title": "Backup freshness watch — stale/missing backup "
                     "heartbeats",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high" if n >= 3 else "medium",
            "tags": ["ops", "backup", "backup-freshness-watch"],
            "brief": ("Automated fleet sweep (scripts/ops/"
                      "backup-freshness-watch.py, ssot.backup-repos.yml, "
                      "card backup-freshness-heartbeat). Backup producers "
                      "push heartbeats to board-api "
                      "/backup-heartbeat; this card lists declared repos "
                      "whose last success is stale, whose last run "
                      "reported failure, or that never reported at all. "
                      "Fix the producer/host; the card auto-closes when "
                      "green."),
            "note": (f"{n} repo(s) need attention: {names}. "
                     "Generated by backup-freshness-watch — do not "
                     "dispatch."),
            "help": ("Check the producer host: `systemctl --user status "
                     "<unit>` + `journalctl --user -u <unit> -n 100`. "
                     "Heartbeat state: GET /backup-heartbeat on "
                     "board-api. Declared set: docs/ssot/"
                     "ssot.backup-repos.yml."),
            "text": "auto-card from backup-freshness-watch",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"backup-freshness-watch: card create failed: "
                         f"{msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review",
                                   "from": "chaba"})
        if ok:
            comment(CARD_ID,
                    f"[backup-freshness-watch] {n} repo(s) failing "
                    f"again — card reopened.")
            return True
        sys.stderr.write(f"backup-freshness-watch: reopen failed: "
                         f"{msg}\n")
        return False
    return exists == "open"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"repos": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1, sort_keys=True))
    tmp.replace(STATE)


SSH_TIMEOUT = 8
SHED_SKIP_RE = re.compile(
    r"unmet condition check \(ConditionPathExists=!?[^\s)]*"
    r"saturation-shed\.active\)")


def _local_host_key() -> str:
    return (socket.gethostname().split(".")[0].strip().lower()
            .replace("-", "_"))


def _journal_shed_probe(host: str, unit: str,
                        since_ts: float) -> str:
    """'shed' | 'clean' | 'unknown' — did `unit`'s user journal on `host`
    record saturation-shed condition skips inside the stale window?

    OPS-3874: shed-deferred units produce no heartbeat and surface as
    `stale` identically to dead producers. 'unknown' on any probe
    failure — shed must never mask a real stale."""
    unit = unit if unit.endswith(".service") else f"{unit}.service"
    host_u = str(host or "").strip().lower().replace("-", "_")
    if not host_u or host_u == "?":
        return "unknown"
    remote = (
        "export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}; "
        f"since=$(date -d @{int(since_ts)} '+%Y-%m-%d %H:%M:%S' "
        "2>/dev/null); "
        f"out=$(journalctl --user -u {unit} --since \"$since\" "
        "-o cat --no-pager 2>/dev/null); rc=$?; "
        "printf '%s\\n' \"$out\"; echo \"__JRC__$rc\"")
    try:
        if host_u == _local_host_key():
            p = subprocess.run(["/bin/bash", "-lc", remote],
                               capture_output=True, text=True,
                               timeout=SSH_TIMEOUT + 6)
        else:
            p = subprocess.run(
                ["ssh", "-o", "BatchMode=yes",
                 "-o", f"ConnectTimeout={SSH_TIMEOUT}",
                 host_u.replace("_", "-"), remote],
                capture_output=True, text=True,
                timeout=SSH_TIMEOUT + 6)
    except Exception:  # noqa: BLE001 - probe failure is data
        return "unknown"
    if p.returncode != 0:
        return "unknown"
    lines = (p.stdout or "").splitlines()
    if not lines or not lines[-1].startswith("__JRC__"):
        return "unknown"
    try:
        jrc = int(lines[-1].split("__JRC__", 1)[1].strip())
    except ValueError:
        return "unknown"
    if jrc != 0:
        return "unknown"
    text = "\n".join(lines[:-1])
    if not text.strip():
        return "unknown"  # zero journal entries in window — inconclusive
    return "shed" if SHED_SKIP_RE.search(text) else "clean"


def apply_shed_verdicts(verdicts: dict) -> int:
    """OPS-3874: downgrade freshness-only `stale` verdicts to
    informational `shed` when the producer unit's journal shows
    saturation-shed condition skips covering the stale window.
    `data-stale` is excluded — its heartbeat is fresh, so the unit
    demonstrably ran; shed cannot explain stale data. Mutates
    verdicts; returns the downgrade count."""
    n = 0
    for v in verdicts.values():
        if v.get("shed") or not v.get("reasons"):
            continue
        kinds = {r.split(" ", 1)[0].rstrip(":")
                 for r in v["reasons"]}
        if kinds != {"stale"}:
            continue
        unit = str(v.get("unit") or "")
        if not unit or unit.startswith("job:"):
            continue
        since = float(v.get("beat_at") or (time.time() - 72 * 3600))
        if _journal_shed_probe(str(v.get("host") or ""), unit,
                               since) == "shed":
            v["reasons"] = []
            v["shed"] = True
            v["shed_note"] = ("shed-deferred — saturation-shed "
                              "condition skips cover the stale window")
            n += 1
    return n


def evaluate(repos: list[dict], beats: dict,
             now: float) -> dict[str, dict]:
    """repo id -> verdict {reasons, age_h, at, ok, ...}."""
    verdicts: dict[str, dict] = {}
    for r in repos:
        rid = str(r["id"])
        limit = float(r.get("stale_after_h") or DEFAULT_STALE_H)
        v = {"id": rid, "host": str(r.get("host") or "?"),
             "unit": str(r.get("unit") or ""),
             "kind": str(r.get("kind") or "?"),
             "stale_after_h": limit, "reasons": [],
             "age_h": None, "beat_at": None, "beat_ok": None}
        rec = beats.get(rid)
        if r.get("standby"):
            # Failover/standby repo (card backup-resilience-gap-closure):
            # it only receives snapshots when the producer's primary
            # repo was unreachable, so silence is the HEALTHY state —
            # no-heartbeat/stale verdicts would false-alert forever.
            # A heartbeat means a run bypassed the primary: surface it
            # as failover-in-use while the beat stays inside
            # stale_after_h, then let it clear on its own.
            if isinstance(rec, dict) and rec.get("at"):
                at = float(rec.get("at") or 0)
                age_h = max(0.0, (now - at) / 3600.0)
                v["beat_at"] = at
                v["beat_ok"] = bool(rec.get("ok"))
                v["age_h"] = round(age_h, 2)
                if age_h <= limit:
                    state = "ok" if rec.get("ok", True) else "FAILED"
                    v["reasons"].append(
                        f"failover-in-use — standby repo heartbeat {state} "
                        f"{age_h:.1f}h ago; a backup run bypassed the "
                        "primary repo (check producer log for "
                        "SERVED-BY: fallback)")
            verdicts[rid] = v
            continue
        if not isinstance(rec, dict) or not rec.get("at"):
            v["reasons"].append(
                "no-heartbeat — producer never reported (dead "
                "timer/host or heartbeat hook not installed)")
        else:
            at = float(rec.get("at") or 0)
            age_h = max(0.0, (now - at) / 3600.0)
            v["beat_at"] = at
            v["beat_ok"] = bool(rec.get("ok"))
            v["age_h"] = round(age_h, 2)
            if rec.get("age_h") is not None:
                v["snapshot_age_h"] = rec.get("age_h")
            if not rec.get("ok", True):
                beat_iso = datetime.fromtimestamp(
                    at).astimezone().isoformat(timespec="seconds")
                v["reasons"].append(
                    f"reported-failure — last run ended non-zero "
                    f"(heartbeat {beat_iso})")
            elif age_h > limit:
                v["reasons"].append(
                    f"stale — last_ok {age_h:.1f}h ago > "
                    f"{limit:g}h limit")
            # data-freshness gate: beat_at only proves a report arrived.
            # A producer can report ok on schedule while its artifact
            # quietly stops updating (dump job exits 0 but writes
            # nothing new, glob matches a stale path). age_h is the
            # producer-measured age of the newest artifact — judge it
            # against the same cadence-aware limit. Skipped when the
            # producer didn't measure it (restic repos report snapshot
            # time ≈ run time, so it adds nothing there anyway).
            data_age = rec.get("age_h")
            if (not v["reasons"] and data_age is not None
                    and float(data_age) > limit):
                v["reasons"].append(
                    f"data-stale — newest artifact {float(data_age):.1f}h "
                    f"old > {limit:g}h limit (reports arrive but data "
                    "is not refreshing)")
        verdicts[rid] = v
    return verdicts


def drift_verdicts(repos: list[dict], beats: dict,
                   jobs_yml: Path, excluded: set[str]) -> dict[str, dict]:
    """undeclared backup producers — fail loudly, same contract as
    job-health-sweep's undeclared-unit pass."""
    out: dict[str, dict] = {}
    pairs = declared_pairs(repos)
    for jid, host in undeclared_backup_jobs(jobs_yml, pairs, excluded):
        key = f"job:{jid}@{host}"
        out[key] = {
            "id": key, "host": host, "unit": f"{jid}.service",
            "kind": "undeclared", "stale_after_h": None,
            "reasons": [f"undeclared-backup-job — ssot.jobs.yml declares "
                        f"{jid} on {host} but ssot.backup-repos.yml has "
                        "no heartbeat repo for it (add one + a "
                        "converge drop-in)"],
            "age_h": None, "beat_at": None, "beat_ok": None}
    declared_ids = {str(r["id"]) for r in repos}
    for rid in sorted(set(beats) - declared_ids):
        key = f"repo:{rid}"
        out[key] = {
            "id": key, "host": "?", "unit": "",
            "kind": "undeclared", "stale_after_h": None,
            "reasons": [f"undeclared-heartbeat-repo — board-api holds "
                        f"heartbeats for '{rid}' not declared in "
                        "ssot.backup-repos.yml"],
            "age_h": None, "beat_at": None, "beat_ok": None}
    return out


def fmt_verdict(v: dict) -> str:
    bits = [f"{v['id']} ({v.get('kind','?')}@{v.get('host','?')})"]
    bits.append("; ".join(v["reasons"]))
    if v.get("age_h") is not None:
        extra = f"heartbeat-age={v['age_h']}h"
        if v.get("snapshot_age_h") is not None:
            extra += f" snapshot-age={v['snapshot_age_h']}h"
        bits.append(extra)
    return " — ".join(bits)


def fmt_short(v: dict) -> str:
    kinds = ",".join(r.split(" ")[0].split(":")[0]
                     for r in v["reasons"])
    return f"{v['id']}[{kinds}]"


def run_sweep(repos: list[dict], excluded: set[str],
              no_alert: bool = False) -> int:
    st_code, payload, err = api_get("/backup-heartbeat")
    if st_code != 200 or not isinstance(payload, dict):
        sys.stderr.write(
            f"backup-freshness-watch: board-api /backup-heartbeat "
            f"unreachable (http {st_code}: {err}) — cannot evaluate\n")
        return 1
    beats = payload.get("repos") or {}

    now = time.time()
    verdicts = evaluate(repos, beats, now)
    verdicts.update(drift_verdicts(repos, beats, JOBS_YML, excluded))
    shed_n = apply_shed_verdicts(verdicts)
    failing = {k: v for k, v in verdicts.items() if v["reasons"]}

    for k, v in sorted(verdicts.items()):
        tag = ("SHED" if v.get("shed")
               else "FAIL" if v["reasons"] else "ok  ")
        line = (f"{tag} {k}: "
                f"{'; '.join(v['reasons']) or v.get('shed_note') or 'green'}")
        if v.get("age_h") is not None:
            line += f" [hb-age={v['age_h']}h]"
        print(line)

    st = load_state()
    st_repos = st.setdefault("repos", {})
    was_failing = {k for k in failing
                   if st_repos.get(k, {}).get("state") == "failing"}
    today = now_iso()

    if no_alert:
        print("backup-freshness-watch: --no-alert, board writes skipped")
        return 0

    exists = card_state(CARD_ID)
    if exists == "error":
        sys.stderr.write("backup-freshness-watch: card probe failed — "
                         "comments may not land this run\n")

    card_open = ensure_card(failing, exists) if failing \
        else (exists == "open")

    posted = {"new": 0, "summary": 0, "recovered": 0, "inbox": 0}

    def sync(key: str, v: dict, state: str) -> None:
        ent = st_repos.setdefault(key, {})
        ent.update({"state": state,
                    "reasons": list(v.get("reasons") or []),
                    "age_h": v.get("age_h"),
                    "updated": today})
        if state == "failing" and not ent.get("first_seen"):
            ent["first_seen"] = today
        if state == "ok":
            ent.pop("first_seen", None)

    if card_open:
        new_keys = [k for k in failing
                    if st_repos.get(k, {}).get("state") != "failing"]
        if new_keys:
            req_keys = sorted(new_keys)
            if len(new_keys) <= MAX_COMMENT_ITEMS:
                inbox_lines = []
                for k in req_keys:
                    v = failing[k]
                    ep = int(st_repos.get(k, {}).get("episode", 0))
                    rid = f"bfw-{k}-new-e{ep}"
                    text = (f"[backup-freshness-watch] NEW finding: "
                            f"{fmt_verdict(v)}")
                    if comment(CARD_ID, text, req=rid):
                        sync(k, v, "failing")
                        st_repos[k]["episode"] = ep + 1
                        posted["new"] += 1
                        inbox_lines.append(f"- {fmt_short(v)}")
                if inbox_lines:
                    inbox_note(
                        "[backup-freshness-watch] new backup freshness "
                        f"findings ({len(inbox_lines)}):\n"
                        + "\n".join(inbox_lines),
                        [k.split(":", 1)[0] for k in req_keys])
                    posted["inbox"] = 1
            else:
                rid = f"bfw-newbatch-{today[:10]}"
                lines = "".join(f"- {fmt_short(failing[k])}\n"
                                for k in req_keys)
                head = (f"[backup-freshness-watch] {len(new_keys)} NEW "
                        f"findings:\n")
                if comment(CARD_ID, head + lines[:350], req=rid):
                    for k in req_keys:
                        ep = int(st_repos.get(k, {}).get(
                            "episode", 0))
                        sync(k, failing[k], "failing")
                        st_repos[k]["episode"] = ep + 1
                    posted["new"] = len(req_keys)
                    inbox_note(
                        f"[backup-freshness-watch] {len(new_keys)} new "
                        "backup freshness findings — see card "
                        f"{CARD_ID}.", ["batch"])
                    posted["inbox"] = 1

        last_sum = 0.0
        try:
            last_sum = datetime.fromisoformat(
                str(st.get("last_summary") or "")).timestamp()
        except Exception:
            pass
        def _parse_ts(s: str) -> float:
            try:
                return datetime.fromisoformat(s).timestamp()
            except Exception:
                return 0.0
        oldest_seen = min(
            (_parse_ts(str(st_repos.get(k, {}).get("first_seen") or ""))
             for k in failing), default=0.0)
        if failing and was_failing \
                and time.time() - oldest_seen > SUMMARY_EVERY_S \
                and time.time() - last_sum > SUMMARY_EVERY_S:
            lines = []
            for k in sorted(failing):
                v = failing[k]
                since_s = (st_repos.get(k, {}).get("first_seen")
                           or today[:10])
                lines.append(
                    f"- {v['id']}: {', '.join(v['reasons'])} "
                    f"(since {str(since_s)[:10]})")
            rid = f"bfw-summary-{today[:10]}"
            text = (f"[backup-freshness-watch] still-failing summary "
                    f"({len(failing)} repo(s)):\n"
                    + "\n".join(lines[:25]))
            if comment(CARD_ID, text, req=rid):
                st["last_summary"] = today
                posted["summary"] = 1

    live = set(verdicts)
    recovered = [k for k, ent in st_repos.items()
                 if ent.get("state") == "failing"
                 and k not in failing and k in live]
    for k in sorted(recovered):
        old = st_repos.get(k, {})
        ep = int(old.get("episode", 0))
        rid = f"bfw-{k}-rec-e{ep}"
        cur = verdicts.get(k) or {}
        tail = ("now shed-deferred (saturation-shed)."
                if cur.get("shed") else "now green.")
        text = (f"[backup-freshness-watch] RECOVERED: {k} — was "
                f"failing ({'; '.join(old.get('reasons') or [])}), "
                f"{tail}")
        ok = comment(CARD_ID, text, req=rid) if card_open else False
        sync(k, {"reasons": [], "age_h": None}, "ok")
        if ok:
            posted["recovered"] += 1

    for k in list(st_repos):
        if k not in live:
            st_repos.pop(k, None)

    if not failing and exists == "open":
        ok, msg = post("/action", {"id": CARD_ID, "do": "close",
                                   "from": "chaba"})
        if ok:
            print(f"backup-freshness-watch: card {CARD_ID} auto-closed")
        else:
            sys.stderr.write(
                f"backup-freshness-watch: auto-close failed: {msg}\n")

    st["last_run"] = today
    save_state(st)

    print(f"backup-freshness-watch: {len(failing)} failing / "
          f"{shed_n} shed / {len(verdicts)} checked; comments "
          f"new={posted['new']} "
          f"summary={posted['summary']} recovered={posted['recovered']} "
          f"inbox={posted['inbox']}")
    return 0


def main() -> int:
    global JOBS_YML
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos-yml", default=str(REPOS_YML))
    ap.add_argument("--jobs-yml", default=str(JOBS_YML))
    ap.add_argument("--no-alert", action="store_true")
    args = ap.parse_args()

    JOBS_YML = Path(args.jobs_yml)

    try:
        repos, excluded = load_repos(Path(args.repos_yml))
    except Exception as e:
        sys.stderr.write(f"backup-freshness-watch: repos manifest "
                         f"read failed: {e}\n")
        return 1
    if not repos:
        sys.stderr.write("backup-freshness-watch: no enabled repos in "
                         f"{args.repos_yml} — nothing to watch\n")
        return 1
    return run_sweep(repos, excluded, no_alert=args.no_alert)


if __name__ == "__main__":
    sys.exit(main())
