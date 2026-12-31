#!/usr/bin/env python3
"""Host load-shedding flag keeper (OPS-3744).

Reads ssot.jobs.yml config.saturation_shed.<host>, samples 1-minute load
per core, and maintains a flag file with hysteresis. systemd job units
carry ConditionPathExists=!<flag>; while the flag exists, non-exempt
oneshot starts are skipped cleanly by systemd. The watchdog itself does
not stop timers or kill work already in flight — shedding is activation
suppression, and bounded job timeouts drain existing runs.

Outputs:
  <state_dir>/saturation-shed-state.json  decision state
  <report_dir>/latest.json                latest sample/report
  <report_dir>/saturation-shed.jsonl      append-only audit trail
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = REPO / "docs/ssot/infrastructure/ssot.jobs.yml"


def expand(path: str) -> Path:
    return Path(path.replace("%h", str(Path.home()))).expanduser()


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def load_policy(manifest: Path, host: str) -> dict:
    doc = yaml.safe_load(manifest.read_text()) or {}
    return ((doc.get("config") or {}).get("saturation_shed") or {}).get(host) or {}


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def evaluate(policy: dict, load1: float, cores: int, state: dict) -> dict:
    """Pure hysteresis transition; returns the next state plus event."""
    enter_at = float(policy.get("load_per_core_enter", 1.5))
    exit_at = float(policy.get("load_per_core_exit", 1.0))
    enter_need = int(policy.get("enter_samples", 2))
    exit_need = int(policy.get("exit_samples", 5))
    lpc = load1 / max(cores, 1)
    active = bool(state.get("active"))
    enter_streak = int(state.get("enter_streak") or 0)
    exit_streak = int(state.get("exit_streak") or 0)
    event = "unchanged"

    if active:
        if lpc <= exit_at:
            exit_streak += 1
        else:
            exit_streak = 0
        enter_streak = 0
        if exit_streak >= exit_need:
            active = False
            enter_streak = exit_streak = 0
            event = "cleared"
    else:
        if lpc >= enter_at:
            enter_streak += 1
        else:
            enter_streak = 0
        exit_streak = 0
        if enter_streak >= enter_need:
            active = True
            enter_streak = exit_streak = 0
            event = "entered"

    return {
        "active": active,
        "load1": round(load1, 3),
        "cores": cores,
        "load_per_core": round(lpc, 3),
        "enter_at": enter_at,
        "exit_at": exit_at,
        "enter_streak": enter_streak,
        "exit_streak": exit_streak,
        "event": event,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--state")
    ap.add_argument("--flag")
    ap.add_argument("--report-dir")
    ap.add_argument("--load1", type=float, help="test override instead of os.getloadavg")
    ap.add_argument("--cores", type=int, help="test override instead of os.cpu_count")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    policy = load_policy(Path(args.manifest), args.host)
    if not policy.get("enabled"):
        print(json.dumps({"host": args.host, "enabled": False, "rc": 0}))
        return 0

    home = str(Path.home())
    state_path = expand(args.state or policy.get(
        "state_path", "%h/var/chaba/state/saturation-shed-state.json"))
    flag_path = expand(args.flag or policy["flag_path"])
    report_dir = expand(args.report_dir or policy.get(
        "report_dir", "%h/var/chaba/reports/saturation-shed"))
    load1 = args.load1 if args.load1 is not None else os.getloadavg()[0]
    cores = args.cores or (os.cpu_count() or 1)

    prev = load_state(state_path)
    cur = evaluate(policy, load1, cores, prev)
    cur.update({
        "host": args.host,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "flag_path": str(flag_path).replace(home, "%h"),
        "state_path": str(state_path).replace(home, "%h"),
        "dry_run": bool(args.dry_run),
        "mode": "activation-shed",
    })

    if not args.dry_run:
        if cur["active"]:
            atomic_write(flag_path, cur["ts"] + "\n")
        else:
            try:
                flag_path.unlink()
            except FileNotFoundError:
                pass
        atomic_write(state_path, json.dumps(cur, indent=2, sort_keys=True) + "\n")
        report_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(report_dir / "latest.json",
                     json.dumps(cur, indent=2, sort_keys=True) + "\n")
        with (report_dir / "saturation-shed.jsonl").open("a") as f:
            f.write(json.dumps(cur, sort_keys=True) + "\n")

    print(json.dumps(cur, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
