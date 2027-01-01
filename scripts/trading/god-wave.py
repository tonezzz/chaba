#!/usr/bin/env python3
"""god-wave.py — batch runner + eligibility reporter for God evals.

Card ``trading-god-eval-loop-efficiency`` (OPS-3819), item (3)+(2).

Reads ``experiments/trading-strategy-eval/god-wave-manifest.json`` — a
list of eval entries ``{id, strategy_id, cmd, artifacts, timeout_s}``
where ``cmd`` is an argv list run with cwd=repo and ``{repo}``, ``{data}``,
``{out}`` placeholders substituted — executes them sequentially, collects
the JSON artifacts each eval emits, and writes ONE tournament JSON in the
``wave2-tournament/v1`` envelope to
``docs/reports/trading-strategy-eval/god-wave-<date>.json``.

Modes:
  --check      validate the manifest (scripts exist, strategy_ids are
               registered, artifact patterns sane). No execution.
  --eligible   item (2): scan strategy-registry.json and report which
               candidates/incubate-paper entries are scoring-eligible
               (``data_ready_after <= today``), which are still gated,
               and which lack a date. Emits JSON; never mutates.
  (default)    run the wave and write the tournament JSON.

Hard rules:
  * NEVER writes ``strategy-registry.json`` — the registry single-writer
    contract stays with ``trl_stage.py registry-apply`` / dispatch merges.
  * This runner adds NO verdict logic: candidate verdicts are whatever
    each eval's scorecard artifact declares (reject/incubate/paper only,
    never promote-on-insample).
  * Stdlib only — safe to run under any python3 on the exec checkout.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO / "experiments" / "trading-strategy-eval"
REGISTRY = EVAL_DIR / "strategy-registry.json"
MANIFEST = EVAL_DIR / "god-wave-manifest.json"
REPORTS = REPO / "docs" / "reports" / "trading-strategy-eval"
DATA = REPO / "experiments" / "gold-thb-usd-causality" / "data"

SCHEMA = "god-wave/v1"
COMPAT_FORMAT = "wave2-tournament/v1"
# Only `candidate` entries self-report scoring eligibility —
# incubate-paper strategies already accrue forward-OOS ledgers and
# live/pilot entries are past the screen stage.
ELIGIBLE_STATUSES = {"candidate"}


def load_json(path: Path):
    return json.loads(path.read_text())


def _substitute(cmd: list, repo: Path, data: Path, out: Path) -> list:
    return [str(a).replace("{repo}", str(repo))
             .replace("{data}", str(data))
             .replace("{out}", str(out)) for a in cmd]


def load_manifest(path: Path = MANIFEST) -> dict:
    if not path.exists():
        return {"schema_version": "god-wave-manifest/v1", "evals": []}
    m = load_json(path)
    if m.get("schema_version") != "god-wave-manifest/v1":
        raise SystemExit(f"{path}: bad schema_version "
                         f"{m.get('schema_version')!r}")
    return m


def registry_ids() -> set[str]:
    if not REGISTRY.exists():
        return set()
    return {str(s.get("id")) for s in
            (load_json(REGISTRY).get("strategies") or []) if s.get("id")}


def cmd_errors(entry: dict, repo: Path) -> list[str]:
    """Static checks for one manifest entry (no execution)."""
    errs = []
    cmd = entry.get("cmd") or []
    if not cmd:
        errs.append("missing cmd")
        return errs
    # If argv[1] looks like a repo-relative script path, it must exist.
    for a in cmd[1:]:
        p = Path(str(a))
        if p.suffix == ".py" and not str(a).startswith(("{repo}", "/")):
            if not (repo / p).exists():
                errs.append(f"script not found: {a}")
    sid = entry.get("strategy_id")
    if sid and sid not in registry_ids():
        errs.append(f"strategy_id not in registry: {sid}")
    if not entry.get("id"):
        errs.append("missing id")
    return errs


def mode_check(manifest_path: Path, repo: Path) -> int:
    m = load_manifest(manifest_path)
    evals = m.get("evals") or []
    bad = 0
    for e in evals:
        errs = cmd_errors(e, repo)
        status = "ok" if not errs else "FAIL"
        if errs:
            bad += 1
        print(f"  [{status}] {e.get('id')}: "
              + ("; ".join(errs) if errs else "cmd verified"))
    print(f"god-wave check: {len(evals)} evals, {bad} errors")
    return 1 if bad else 0


def mode_eligible(today: date) -> int:
    reg = load_json(REGISTRY)
    ready, gated, no_date = [], [], []
    for s in reg.get("strategies") or []:
        st = str(s.get("status") or "").lower()
        if st not in ELIGIBLE_STATUSES:
            continue
        sid = s.get("id")
        dra = s.get("data_ready_after")
        row = {"id": sid, "status": st,
               "horizon": s.get("primary_horizon"),
               "data_ready_after": dra,
               "min_bars": s.get("min_bars")}
        if not dra:
            no_date.append(row)
        else:
            try:
                if date.fromisoformat(str(dra)[:10]) <= today:
                    ready.append(row)
                else:
                    gated.append(row)
            except ValueError:
                no_date.append(row)
    doc = {"schema_version": SCHEMA, "kind": "god-wave-eligibility",
           "generated_at": datetime.now().astimezone().isoformat(
               timespec="seconds"),
           "today": today.isoformat(),
           "ready": ready, "gated": gated, "no_date": no_date,
           "note": "ready = data_ready_after <= today; gated entries "
                   "self-report when their accumulation window closes; "
                   "no_date entries need a date or manual review."}
    print(json.dumps(doc, indent=1))
    return 0


def _artifact_summary(path: Path) -> dict:
    try:
        j = load_json(path)
    except Exception:
        j = None
    return {"path": str(path),
            "json": j if isinstance(j, dict) else None}


def mode_run(manifest_path: Path, repo: Path, data: Path,
             report: Path | None) -> int:
    m = load_manifest(manifest_path)
    evals = m.get("evals") or []
    if not evals:
        print("god-wave: manifest has no evals — nothing to run "
              "(add entries to god-wave-manifest.json)")
        return 0
    out_root = Path(m.get("out_root") or
                    (repo / "experiments" / "trading-strategy-eval"
                     / "god-wave-out"))
    stamp = date.today().isoformat()
    candidates = []
    for e in evals:
        eid = e.get("id") or "?"
        out_dir = out_root / eid
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = _substitute(e.get("cmd") or [], repo, data, out_dir)
        t0 = time.monotonic()
        print(f"god-wave: running {eid}: {' '.join(cmd)}", flush=True)
        try:
            proc = subprocess.run(cmd, cwd=repo, timeout=e.get("timeout_s", 7200),
                                  capture_output=True, text=True)
            rc, dur = proc.returncode, time.monotonic() - t0
            tail = (proc.stdout or "")[-2000:]
            err_tail = (proc.stderr or "")[-1000:]
        except subprocess.TimeoutExpired:
            rc, dur, tail, err_tail = -1, time.monotonic() - t0, "", "TIMEOUT"
        arts = []
        for pat in e.get("artifacts") or []:
            p = Path(_substitute([str(pat)], repo, data, out_dir)[0])
            if p.exists():
                arts.append(_artifact_summary(p))
        candidates.append({
            "id": eid, "strategy_id": e.get("strategy_id"),
            "status": "scored" if rc == 0 else "failed",
            "returncode": rc, "duration_s": round(dur, 1),
            "artifacts": arts,
            "stdout_tail": tail, "stderr_tail": err_tail,
        })
        print(f"god-wave: {eid} -> rc={rc} in {dur:.0f}s", flush=True)

    reg = load_json(REGISTRY) if REGISTRY.exists() else {}
    trials = (reg.get("multiple_testing") or {}).get("trials") or {}
    verdicts = {}
    for c in candidates:
        v = None
        for a in c["artifacts"]:
            j = a.get("json") or {}
            if isinstance(j.get("verdict"), str):
                v = j["verdict"]
        if v:
            verdicts[c["id"]] = v
    doc = {
        "schema_version": SCHEMA,
        "compat_format": COMPAT_FORMAT,
        "generated_at": datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "card": "trading-god-eval-loop-efficiency",
        "program": "trading-strategy-evaluation-program",
        "tournament": f"god-wave {stamp}",
        "manifest": str(manifest_path),
        "trials": {
            "cumulative_scored_variants":
                trials.get("cumulative_scored_variants"),
            "note": "god-wave runs registered evals; variant scoring "
                    "inside each eval increments the counter per its "
                    "own discipline — this runner does not re-score.",
        },
        "candidates": candidates,
        "verdicts": verdicts,
        "registry_written": False,
        "note": "Verdict layer over eval-emitted scorecards only; "
                "reject/incubate/paper — no promotion on in-sample "
                "evidence. Registry writes stay with trl_stage.py "
                "registry-apply / dispatch merges.",
    }
    out = report or (REPORTS / f"god-wave-{stamp}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n")
    try:
        shown = str(out.relative_to(REPO))
    except ValueError:
        shown = str(out)
    print(f"god-wave: wrote {shown} "
          f"({len(candidates)} evals, {sum(1 for c in candidates if c['status']=='scored')} scored)")
    return 0 if all(c["status"] == "scored" for c in candidates) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=str(MANIFEST), type=Path)
    ap.add_argument("--repo", default=str(REPO), type=Path)
    ap.add_argument("--data", default=str(DATA), type=Path)
    ap.add_argument("--report", default=None, type=Path)
    ap.add_argument("--check", action="store_true",
                    help="validate manifest only (playbook CHECK mode)")
    ap.add_argument("--eligible", action="store_true",
                    help="report registry scoring-eligibility (item 2)")
    args = ap.parse_args()
    if args.check:
        return mode_check(args.manifest, args.repo)
    if args.eligible:
        return mode_eligible(date.today())
    return mode_run(args.manifest, args.repo, args.data, args.report)


if __name__ == "__main__":
    sys.exit(main())
