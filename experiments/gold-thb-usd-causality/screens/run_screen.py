#!/usr/bin/env python3
"""run_screen — batch hypothesis screen runner (harness v1, OPS-2448).

Runs a hypothesis CONFIG (hypotheses/*.yml) through a registered plugin
and emits the standard stats block + a run record under runs/. New cheap
tests are configs, not scripts — see README.md.

Usage:
  python3 run_screen.py hypotheses/seasonal-gold-year-end.yml
  python3 run_screen.py hypotheses/x.yml --data /path/to/lab-data
  python3 run_screen.py hypotheses/x.yml --dry-run   # validate config only
  python3 run_screen.py --list                        # list configs

Config schema (see hypotheses/*.yml examples):
  id, family, idea?, title?, plugin, params{...}

Stdlib + PyYAML only — runs on any host. Plugins needing pandas/lab data
report status=unavailable and the attempt is still recorded.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plugins  # noqa: E402

LAB_DIR = HERE.parent                     # experiments/gold-thb-usd-causality
REPO = LAB_DIR.parents[1]                 # repo root (screens -> lab -> exp -> repo)
REGISTER = REPO / "docs/ssot/idea-register.yml"
RUNS_DIR = HERE / "runs"
HYP_DIR = HERE / "hypotheses"


def family_test_count(family):
    """Declared ~N tests for FDR disclosure from idea-register."""
    try:
        reg = yaml.safe_load(REGISTER.read_text()) or {}
        entry = (reg.get("experiment_counts") or {}).get(family) or {}
        return entry.get("tests")
    except Exception:
        return None


def load_config(path):
    cfg = yaml.safe_load(Path(path).read_text())
    for k in ("id", "family", "plugin"):
        if not cfg.get(k):
            raise ValueError(f"{path}: missing required key {k!r}")
    if cfg["plugin"] not in plugins.PLUGINS:
        raise ValueError(f"{path}: unknown plugin {cfg['plugin']!r} "
                         f"(have {sorted(plugins.PLUGINS)})")
    return cfg


def run_config(cfg_path, data_dir, dry_run=False):
    cfg = load_config(cfg_path)
    if dry_run:
        return {"id": cfg["id"], "family": cfg["family"],
                "plugin": cfg["plugin"], "status": "dry-run-ok"}

    data_dir = Path(data_dir or LAB_DIR / "data")
    tmp_dir = Path(tempfile.mkdtemp(prefix="screen-"))
    ctx = {
        "data_dir": data_dir,
        "tmp_dir": tmp_dir,
        "lab_dir": LAB_DIR,
        "repo": REPO,
        "family_tests": family_test_count(cfg.get("family")),
    }
    started = plugins.now_iso()
    try:
        result = plugins.PLUGINS[cfg["plugin"]](cfg, ctx)
    except Exception as e:
        result = {"status": "error", "detail": f"plugin crashed: {e}",
                  "cells": [], "summary": {}}

    record = {
        "id": cfg["id"],
        "family": cfg["family"],
        "idea": cfg.get("idea"),
        "title": cfg.get("title"),
        "plugin": cfg["plugin"],
        "config": cfg.get("params") or {},
        "ran_at": started,
        "finished_at": plugins.now_iso(),
        "host": os.uname().nodename,
        "data_dir": str(data_dir),
        "status": result.get("status", "error"),
        "detail": result.get("detail", ""),
        "n_cells": (result.get("summary") or {}).get("n_cells"),
        "n_survivors": (result.get("summary") or {}).get("n_survivors"),
        "cells": result.get("cells") or [],
        "summary": result.get("summary") or {},
        "counts_as_test": result.get("status") == "ok",
    }
    return record


def write_record(record):
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    ts = record["ran_at"].replace(":", "").replace("-", "")
    out = RUNS_DIR / f"{record['id']}-{ts}.json"
    out.write_text(json.dumps(record, indent=2, default=str))
    return out


def print_record(record):
    print(f"[{record['status']}] {record['id']} "
          f"(family={record['family']}, plugin={record['plugin']})")
    if record.get("detail"):
        print(f"  detail: {record['detail']}")
    for c in record.get("cells") or []:
        bits = [f"{k}={c[k]}" for k in
                ("series", "horizon", "pair", "lag", "n", "hit_rate",
                 "t_stat", "spread", "net_spread", "per_year_consistency",
                 "replicate", "survive") if c.get(k) is not None]
        print("  cell: " + " ".join(bits))
        mtf = c.get("multiple_testing_flag")
        if mtf:
            print(f"    mt: {mtf}")
    if record.get("summary"):
        print(f"  summary: {json.dumps(record['summary'], default=str)[:300]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("config", nargs="?", help="hypothesis config YAML")
    ap.add_argument("--data", default=None,
                    help="lab data dir (default experiments/.../data)")
    ap.add_argument("--runs", default=None,
                    help="runs output dir (default screens/runs)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    global RUNS_DIR
    if a.runs:
        RUNS_DIR = Path(a.runs)

    if a.list or not a.config:
        cfgs = sorted(HYP_DIR.glob("*.yml")) + sorted(HYP_DIR.glob("*.yaml"))
        if not cfgs:
            print("no hypothesis configs under", HYP_DIR)
            return 1
        for c in cfgs:
            try:
                d = yaml.safe_load(c.read_text()) or {}
                print(f"{c.name:45} family={d.get('family')} "
                      f"plugin={d.get('plugin')} id={d.get('id')}")
            except Exception as e:
                print(f"{c.name:45} (unparseable: {e})")
        return 0

    record = run_config(a.config, a.data, dry_run=a.dry_run)
    print_record(record)
    if not a.dry_run:
        out = write_record(record)
        print(f"record -> {out.relative_to(REPO) if out.is_relative_to(REPO) else out}")
    return 0 if record["status"] in ("ok", "dry-run-ok") else 1


if __name__ == "__main__":
    sys.exit(main())
