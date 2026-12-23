#!/usr/bin/env python3
"""hw-census-watch — drive-health trend -> hw-auto-* kanban cards + push.

Reads the append-only census feed written by
ansible/playbooks/hardware-census.yml (one JSON line per drive per run,
appended to hw-census-trend.jsonl on census_trend_host — tony-dell by
default, next to disk-trend.jsonl). The playbook grades each drive
ok|warn|crit|unknown *instantaneously*; this watcher adds the layer a
single sample cannot see — deterioration over time:

  crit   health=crit, or pending/media_errors appeared,
         or reallocated/pending/media_errors grew vs the earliest
         sample in the window (active decay)
  warn   health=warn with non-temp flags (reallocated, crc, wear,
         low spare), NVMe wear >=90% or +10pts over window,
         sustained temp (>=3 recent samples >=60C, or latest >=75C)
  ok     -> card auto-closed; drive absent from latest run -> closed
         only when its host still reported (flap guard)
  unknown -> never carded (QEMU/Apple/no-SMART by design)

Instant temp flags (55-64C spikes) stay report-only — NVMe probe temps
are load-spiky; only sustained heat alerts.

History lives on the trend host, not locally: fetched over SSH each
tick (kanban-sync runs on idc03, feed lives on tony-dell). Push goes
through board_notify like disk-trend-watch — fires only when a card
newly opens/reopens.

Usage:
  hw-census-watch.py                  # fetch feed + judge + cards + report
  hw-census-watch.py --report         # trend table to stdout, no writes
  hw-census-watch.py --history FILE   # local jsonl instead of ssh fetch
  hw-census-watch.py --selftest       # synthetic decay fixture end-to-end

Env: HW_CENSUS_TREND_HOST (tony-dell),
     HW_CENSUS_TREND_PATH (~/.expanduser'd on trend host,
       default ~/var/chaba/health/hw-census-trend.jsonl),
     HW_CENSUS_WINDOW_D (45), HW_CENSUS_SSH_TIMEOUT (30),
     HW_CENSUS_NOTIFY_CHANNELS (default "ha,yomi"),
     HW_CENSUS_TEMP_SUSTAIN_C (60), HW_CENSUS_TEMP_HOT_C (75),
     plus BOARD_NOTIFY_* from board_notify.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

REPO = Path(os.environ.get(
    "CHABA_REPO", str(Path(__file__).resolve().parents[2])))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "scripts" / "board"))

import board_notify as bn  # noqa: E402
import card_io  # noqa: E402
from lib.report import append_timeline, now_iso, write_meta  # noqa: E402

CARDS = REPO / "docs" / "ssot" / "kanban" / "cards"

TREND_HOST = os.environ.get("HW_CENSUS_TREND_HOST", "tony-dell")
TREND_PATH = os.environ.get(
    "HW_CENSUS_TREND_PATH",
    "~/var/chaba/health/hw-census-trend.jsonl")
WINDOW_D = float(os.environ.get("HW_CENSUS_WINDOW_D", "45"))
SSH_TIMEOUT = int(os.environ.get("HW_CENSUS_SSH_TIMEOUT", "30"))
TEMP_SUSTAIN_C = float(os.environ.get("HW_CENSUS_TEMP_SUSTAIN_C", "60"))
TEMP_HOT_C = float(os.environ.get("HW_CENSUS_TEMP_HOT_C", "75"))
WEAR_CRIT_PCT = float(os.environ.get("HW_CENSUS_WEAR_CRIT_PCT", "90"))
WEAR_WARN_DELTA = float(os.environ.get("HW_CENSUS_WEAR_WARN_DELTA", "10"))
WEAR_WARN_FLOOR = float(os.environ.get("HW_CENSUS_WEAR_WARN_FLOOR", "70"))
# records sharing an epoch belong to one census run (set_fact run_once).
RUN_TOLERANCE_S = 300
ESCALATE_H = 12
# decay counters compared earliest->latest in the window.
DECAY_FIELDS = ("reallocated", "pending", "media_errors")


def fetch_history(history: Path | None) -> tuple[list[dict], str]:
    """-> (records, source-desc). Local --history wins; else ssh cat the
    trend file off TREND_HOST; else try the path locally (tony-dell
    self-runs)."""
    if history is not None:
        return load_records(history.read_text(encoding="utf-8")), \
            str(history)
    remote = TREND_PATH if TREND_PATH.startswith("~") else TREND_PATH
    try:
        r = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
             TREND_HOST, "cat", remote],
            capture_output=True, text=True, timeout=SSH_TIMEOUT)
        if r.returncode == 0 and r.stdout.strip():
            return load_records(r.stdout), f"ssh:{TREND_HOST}:{remote}"
    except (OSError, subprocess.TimeoutExpired):
        pass
    local = Path(TREND_PATH).expanduser()
    if local.is_file():
        return load_records(local.read_text(encoding="utf-8")), \
            str(local)
    return [], f"unreachable:{TREND_HOST}:{remote}"


def load_records(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        try:
            r["epoch"] = float(r.get("epoch", 0))
        except (TypeError, ValueError):
            continue
        if r.get("host") and r.get("dev"):
            out.append(r)
    return out


def group_drives(records: list[dict], window_s: float) -> dict:
    """-> {(host, dev): [samples oldest-first in window]}"""
    since = time.time() - window_s
    per: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        if r["epoch"] >= since:
            per.setdefault((r["host"], r["dev"]), []).append(r)
    for v in per.values():
        v.sort(key=lambda r: r["epoch"])
    return per


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def judge(samples: list[dict]) -> tuple[str, list[str]]:
    """-> (state, reasons): crit|warn|ok|skip for one drive's samples."""
    latest = samples[-1]
    health = latest.get("health") or "unknown"
    if health == "unknown":
        return "skip", []
    first = samples[0]
    reasons: list[str] = []
    worst = "ok"

    def bump(state: str) -> None:
        nonlocal worst
        if {"ok": 0, "warn": 1, "crit": 2}[state] > {"ok": 0, "warn": 1,
                                                    "crit": 2}[worst]:
            worst = state

    # --- instant crits (playbook health already encodes these) ---
    if health == "crit" or (latest.get("overall") or "") == "FAILED":
        bump("crit")
        flags = ",".join(latest.get("flags") or []) or "smart_failed"
        reasons.append(f"health=crit ({flags})")
    for f in ("pending", "media_errors"):
        v = _num(latest.get(f))
        if v and v > 0:
            bump("crit")
            reasons.append(f"{f}={v:g}")

    # --- trend crits: counters grew inside the window ---
    for f in DECAY_FIELDS:
        now_v, was_v = _num(latest.get(f)), _num(first.get(f))
        if now_v is not None and now_v > 0 and \
                (was_v is None or now_v > was_v):
            bump("crit")
            reasons.append(
                f"{f} grew {was_v if was_v is not None else '?'}"
                f"->{now_v:g} over {WINDOW_D:g}d")

    # --- NVMe wear ---
    pct = _num(latest.get("pct_used"))
    pct0 = _num(first.get("pct_used"))
    if pct is not None:
        if pct >= WEAR_CRIT_PCT:
            bump("warn")
            reasons.append(f"nvme wear {pct:g}% used")
        elif pct0 is not None and pct - pct0 >= WEAR_WARN_DELTA \
                and pct >= WEAR_WARN_FLOOR:
            bump("warn")
            reasons.append(
                f"nvme wear {pct0:g}%->{pct:g}% (+{pct - pct0:g}pts)")

    # --- sustained temp (instant 55C+ flag alone stays report-only) ---
    temps = [_num(s.get("temp_c")) for s in samples[-3:]]
    temps = [t for t in temps if t is not None]
    latest_t = _num(latest.get("temp_c"))
    if latest_t is not None and latest_t >= TEMP_HOT_C:
        bump("warn")
        reasons.append(f"temp {latest_t:g}C >= {TEMP_HOT_C:g}C")
    elif len(temps) >= 3 and all(t >= TEMP_SUSTAIN_C for t in temps):
        bump("warn")
        reasons.append(
            f"sustained >= {TEMP_SUSTAIN_C:g}C "
            f"(last3 {[f'{t:g}' for t in temps]})")

    # --- instant warn flags, minus pure-temp ones (covered above) ---
    if health == "warn":
        non_temp = [f for f in (latest.get("flags") or [])
                    if not f.startswith("hot_")]
        if non_temp:
            bump("warn")
            reasons.append("flags: " + ",".join(non_temp))

    return worst, reasons


def drive_label(host: str, dev: str, latest: dict) -> str:
    model = latest.get("model") or ""
    size = latest.get("size_gb")
    bits = [host, dev]
    if model:
        bits.append(model)
    if size:
        bits.append(f"{size}GB")
    return " ".join(str(b) for b in bits if b)


def card_path(host: str, dev: str) -> Path:
    safe_h = "".join(c if c.isalnum() or c in "-_" else "-" for c in host)
    safe_d = "".join(c if c.isalnum() or c in "-_" else "-" for c in dev)
    return CARDS / f"hw-auto-{safe_h}-{safe_d}.yml"


def load_card(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


def is_fresh_open(path: Path, card: dict) -> bool:
    return (not path.exists()) or card.get("column") != "review"


def upsert_alert_card(path: Path, host: str, dev: str, state: str,
                      reasons: list[str], latest: dict,
                      now: float, today: str) -> str:
    """-> 'opened'|'updated'|'unchanged'."""
    card = load_card(path)
    fresh = is_fresh_open(path, card)
    opened = card.get("updated") if card.get("column") == "review" else today
    try:
        age_h = (now - time.mktime(
            time.strptime(str(opened), "%Y-%m-%d"))) / 3600
    except (ValueError, TypeError):
        age_h = 0
    state_title = {"crit": "critical", "warn": "degrading"}.get(state, state)
    reason = "; ".join(reasons)
    card.update({
        "id": path.stem,
        "title": f"Drive {host} {dev} {state_title}",
        "brief": (f"Drive health on {host} ({dev}) is "
                  f"{'critically ' if state == 'crit' else ''}degrading — "
                  "check the note for which SMART counters moved, then "
                  "inspect/replace or close the card."),
        "column": "review",
        "review_kind": "triage",
        # ops-disk lane (kanban-review-heap-auto-triage): drive-health
        # alerts need human hands — render-board2 surfaces the tag
        # separately from the generic automation pile.
        "tags": ["ops-disk"],
        "generated": "hw-census-watch",
        "area": "monitoring",
        "priority": "high" if (state == "crit" or age_h >= ESCALATE_H)
        else "medium",
        "note": (f"{drive_label(host, dev, latest)} — {reason}. "
                 f"health={latest.get('health')} "
                 f"flags={latest.get('flags')}"),
        "help": ("Re-run ansible/playbooks/hardware-census.yml --limit "
                 f"{host} for a fresh probe; runbook docs/kb/"
                 "hardware-census.md. History: hw-census-trend.jsonl on "
                 f"{TREND_HOST}. Crit = pending/media errors or growing "
                 "reallocated sectors — plan replacement; warn = watch."),
        "updated": opened,
    })
    if path.exists() and card == load_card(path):
        return "unchanged"
    card_io.atomic_dump_card(path, card)
    return "opened" if fresh else "updated"


def close_card(path: Path, today: str, why: str) -> bool:
    card = load_card(path)
    if card.get("column") != "review" or \
            card.get("generated") != "hw-census-watch":
        return False
    card["column"] = "done"
    card["note"] = f"Auto-recovered {today}: {why}"
    card["updated"] = today
    card_io.atomic_dump_card(path, card)
    return True


def notify_opened(new_cards: list[str]) -> bool:
    if not new_cards:
        return True
    if len(new_cards) == 1:
        title, body = "Drive health alert", new_cards[0]
    else:
        title = f"Drive health: {len(new_cards)} drives alerting"
        body = "\n".join(f"• {c}" for c in new_cards[:10])
    return bn.send(title, body, channel=os.environ.get(
        "HW_CENSUS_NOTIFY_CHANNELS", "ha,yomi"))


def write_report(drive_reports: list[dict], source: str,
                 reports_root: Path) -> Path:
    out_dir = reports_root / "hw-census"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "hw-census.yml"
    card_io.atomic_write_text(path, yaml.safe_dump(
        {"generated_at": now_iso(), "window_d": WINDOW_D,
         "source": source, "drives": drive_reports},
        sort_keys=False, allow_unicode=True))
    return path


def build_drive_report(host: str, dev: str, samples: list[dict],
                       state: str, reasons: list[str]) -> dict:
    latest = samples[-1]
    first = samples[0]
    deltas = {}
    for f in DECAY_FIELDS + ("pct_used", "power_on_hours", "temp_c"):
        a, b = _num(first.get(f)), _num(latest.get(f))
        if a is not None and b is not None:
            deltas[f] = round(b - a, 2)
    return {
        "host": host, "dev": dev,
        "model": latest.get("model"), "size_gb": latest.get("size_gb"),
        "health": latest.get("health"), "flags": latest.get("flags"),
        "overall": latest.get("overall"),
        "temp_c": latest.get("temp_c"),
        "pct_used": latest.get("pct_used"),
        "power_on_hours": latest.get("power_on_hours"),
        "reallocated": latest.get("reallocated"),
        "pending": latest.get("pending"),
        "media_errors": latest.get("media_errors"),
        "window_delta": deltas, "samples": len(samples),
        "alert": state, "reasons": reasons,
    }


def format_report(drive_reports: list[dict]) -> str:
    lines = [f"hw-census report ({now_iso()}) — window {WINDOW_D:g}d, "
             "feed: hardware-census.yml trend jsonl", ""]
    cur_host = None
    for d in sorted(drive_reports, key=lambda x: (x["host"], x["dev"])):
        if d["host"] != cur_host:
            cur_host = d["host"]
            lines.append(cur_host)
        flag = {"ok": "", "warn": "  <== WARN", "crit": "  <== CRIT",
                "skip": "  (unknown)"}[d["alert"]]
        reason = (" — " + "; ".join(d["reasons"])) if d["reasons"] else ""
        lines.append(
            f"  {d['dev']:<10} {str(d['health']):<8} "
            f"temp={d['temp_c']}C wear={d['pct_used']}% "
            f"poh={d['power_on_hours']} "
            f"realloc={d['reallocated']} pend={d['pending']} "
            f"media={d['media_errors']}{flag}{reason}")
    lines.append("")
    return "\n".join(lines)


def run(history: Path | None, cards_dir: Path, reports_root: Path,
        no_notify: bool) -> int:
    global CARDS
    CARDS = cards_dir
    now = time.time()
    today = time.strftime("%Y-%m-%d")

    records, source = fetch_history(history)
    if not records:
        print(f"hw-census-watch: no trend records ({source})")
        return 0

    per = group_drives(records, WINDOW_D * 86400)
    drive_reports = []
    opened: list[str] = []
    n_alert = n_close = 0
    states: dict[tuple[str, str], str] = {}
    for (host, dev), samples in sorted(per.items()):
        state, reasons = judge(samples)
        states[(host, dev)] = state
        if state == "skip":
            drive_reports.append(build_drive_report(
                host, dev, samples, "skip", []))
            continue
        if state != "ok":
            n_alert += 1
            rc = upsert_alert_card(card_path(host, dev), host, dev,
                                   state, reasons, samples[-1],
                                   now, today)
            if rc == "opened":
                opened.append(f"{host} {dev}: {'; '.join(reasons)}")
        else:
            if close_card(card_path(host, dev), today,
                          f"{host} {dev} back in bounds "
                          f"(health={samples[-1].get('health')})"):
                n_close += 1
        drive_reports.append(build_drive_report(
            host, dev, samples, state, reasons))

    # stale cards: drives absent from the latest run. Guard: only close
    # for hosts that DID report in the latest run — a host missing from
    # the newest census (failed probe/down) must not flap its cards.
    latest_epoch = max(r["epoch"] for r in records)
    host_latest = {}
    for (host, _dev), samples in per.items():
        host_latest[host] = max(host_latest.get(host, 0),
                                samples[-1]["epoch"])
    reported = {h for h, e in host_latest.items()
                if e >= latest_epoch - RUN_TOLERANCE_S}
    current = {(h, d) for (h, d), s in per.items()
               if h in reported
               and s[-1]["epoch"] >= latest_epoch - RUN_TOLERANCE_S}
    for path in CARDS.glob("hw-auto-*.yml"):
        stem = path.stem
        # hw-auto-<host>-<dev>: host/dev boundary is ambiguous for devs
        # like nvme0n1 — match against known (host,dev) pairs instead.
        hit = None
        for (h, d) in states:
            if stem == card_path(h, d).stem:
                hit = (h, d)
                break
        if hit is None:
            continue  # card for a drive no longer in the window at all
        h, d = hit
        if h in reported and (h, d) not in current and close_card(
                path, today, "drive no longer sampled in latest run"):
            n_close += 1

    if opened and not no_notify:
        notify_opened(opened)

    report_path = write_report(drive_reports, source, reports_root)
    n_drives = len(drive_reports)
    summary = (f"{n_drives} drives trended ({source}), "
               f"{n_alert} alerting, {n_close} auto-recovered")
    status = "delta" if n_alert else "ok"
    write_meta(
        reports_root / "hw-census" / "meta.hw-census.yml",
        node="hw-census", layer="L1-producer",
        generated_by="scripts/ada/hw-census-watch.py via kanban-sync.timer",
        purpose="drive-health trend — SMART decay/wear/temp-slope; "
                "hw-auto-* kanban cards + push on open",
        status=status, summary=summary,
        sources=[str(report_path), source],
        children=[], extra={"alerting": n_alert,
                            "source": source})
    append_timeline("hw-census", "L1", status, summary, ref=report_path)
    print(f"hw-census-watch: {summary}")
    return 0


def selftest() -> int:
    """Synthetic decay fixture: realloc 0->4 must crit; clean drive ok."""
    with tempfile.TemporaryDirectory(prefix="hw-census-test-") as td:
        td = Path(td)
        history, cards, reports = td / "hist.jsonl", td / "cards", \
            td / "reports"
        sink = td / "notify.jsonl"
        cards.mkdir()
        now = time.time()
        lines = []
        # tony-dell sdz: reallocated grows 0 -> 4 across 3 weekly samples.
        for i, age_d in enumerate((28, 14, 0)):
            lines.append(json.dumps({
                "ts": now_iso(), "epoch": now - age_d * 86400,
                "host": "synth-dell", "dev": "sdz",
                "model": "TESTDECAY", "size_gb": 500, "tran": "sata",
                "overall": "PASSED", "health": "warn" if i else "ok",
                "flags": ["reallocated_sectors"] if i else [],
                "power_on_hours": 40000 + i * 168,
                "reallocated": i * 2, "pending": 0, "crc": 0,
                "temp_c": 40 + i, "pct_used": None,
                "media_errors": None}))
        # synth-omen nvme: clean, warm-spiky (60,63,58 — never sustained).
        for i, age_d in enumerate((21, 7, 0)):
            lines.append(json.dumps({
                "ts": now_iso(), "epoch": now - age_d * 86400,
                "host": "synth-omen", "dev": "nvme0n1",
                "model": "TESTNVM", "size_gb": 1000, "tran": "nvme",
                "overall": "PASSED", "health": "ok", "flags": [],
                "power_on_hours": 9000 + i * 168,
                "reallocated": None, "pending": None, "crc": None,
                "temp_c": [60, 63, 58][i], "pct_used": 12 + i,
                "media_errors": None}))
        history.write_text("\n".join(lines) + "\n")
        os.environ["HW_CENSUS_NOTIFY_CHANNELS"] = "file"
        os.environ["BOARD_NOTIFY_FILE"] = str(sink)
        rc = run(history, cards, reports, no_notify=False)
        assert rc == 0
        card = cards / "hw-auto-synth-dell-sdz.yml"
        ok = True
        if not card.is_file():
            print("FAIL: decay card not written")
            ok = False
        else:
            doc = yaml.safe_load(card.read_text())
            print(f"card: {doc['id']} col={doc['column']} "
                  f"prio={doc['priority']} note={doc['note'][:90]}")
            ok &= (doc["column"] == "review"
                   and doc["priority"] == "high"
                   and "grew" in doc["note"])
        stray = cards / "hw-auto-synth-omen-nvme0n1.yml"
        if stray.exists():
            print("FAIL: warm-spiky NVMe got a card (should stay ok)")
            ok = False
        if not sink.is_file() or "Drive" not in sink.read_text():
            print("FAIL: notify sink empty")
            ok = False
        rep = yaml.safe_load(
            (reports / "hw-census" / "hw-census.yml").read_text())
        by_dev = {(d["host"], d["dev"]): d for d in rep["drives"]}
        d = by_dev[("synth-dell", "sdz")]
        print(f"decay drive: alert={d['alert']} reasons={d['reasons']}")
        ok &= d["alert"] == "crit"
        o = by_dev[("synth-omen", "nvme0n1")]
        print(f"warm drive: alert={o['alert']} delta={o['window_delta']}")
        ok &= o["alert"] == "ok"
        print(format_report(rep["drives"]))
        print("SELFTEST " + ("PASS" if ok else "FAIL"))
        return 0 if ok else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--history", type=Path, default=None,
                   help="local jsonl instead of ssh fetch from trend host")
    p.add_argument("--cards-dir", type=Path, default=CARDS)
    p.add_argument("--reports-root", type=Path,
                   default=REPO / "reports")
    p.add_argument("--report", action="store_true",
                   help="print the drive table; no writes")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--no-notify", action="store_true")
    args = p.parse_args()

    if args.selftest:
        return selftest()
    records, source = fetch_history(args.history)
    if args.report:
        per = group_drives(records, WINDOW_D * 86400)
        reps = []
        for (host, dev), samples in sorted(per.items()):
            state, reasons = judge(samples)
            reps.append(build_drive_report(host, dev, samples,
                                           state, reasons))
        print(format_report(reps))
        return 0
    return run(args.history, args.cards_dir, args.reports_root,
               args.no_notify)


if __name__ == "__main__":
    sys.exit(main())
