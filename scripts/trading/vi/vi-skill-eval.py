#!/usr/bin/env python3
"""vi-skill-eval.py — agent-facing eval door for trading skills
(DEV-2430 slice 4; card skill-gym-slice4-skill-registry-eval-door).

Takes one skill file (skills/*.yml schema — see docs/kb/skill-gym.md),
runs the cheap protocol-ladder stage first, and only walks the full
walk-forward + stats layer on a screen pass. Prints a metrics-contract
JSON verdict to stdout; writes nothing to ledgers or reports.

Protocol ladder position (parent card DEV-2430):
    screen sweeps  ->  walk-forward PIT + bootstrap/DSR  ->  regime
    slices  ->  multi-window bootstrap  ->  sealed-OOS
This door implements stages 1-2. Stage 5 (sealed-OOS, slice 5) is
checked against the job-local sealed verdicts the monthly
vi-eval-refresh.service writes into data/vi-eval/sealed/ — hosts
without that artifact report sealed_oos "pending" and nothing can be
'accepted' there.

Screen stage: last SCREEN_DATES quarterly TUNING score dates (the
sealed tail is never evaluated here), all horizons.
Pass = enough observations AND positive 3m IC mean. A screen is a
filter, never a conclusion — see docs/kb/skill-gym.md.

Full stage: the skill is evaluated TOGETHER with the 13 builtins (and
any other registered skills) so the DSR multiple-testing correction
uses the same trial ensemble as the monthly scoreboard.

Usage:
    vi-skill-eval.py --skill skills/dividend-owner.yml
    vi-skill-eval.py --skill skills/x.yml --out /tmp/verdict.json
    vi-skill-eval.py --skill skills/x.yml --limit 20   # smoke test

Exit codes: 0 = eval completed (verdict may still be reject/screen-fail),
2 = bad skill file or args, 1 = runtime error.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


vie = _load("vi_evaluate", ROOT / "scripts" / "trading" / "vi" / "vi-evaluate.py")

SCREEN_DATES = 10          # trailing quarterly score dates for stage 1
DSR_BAR = 0.95             # acceptance bar on the protocol ladder
SCREEN_HORIZON = 3         # months — the screen reads the 3m IC


def load_skill_file(path: Path) -> tuple[dict | None, list[str]]:
    """Strict-load one skill file -> (doc, errors)."""
    try:
        import yaml
        doc = yaml.safe_load(path.read_text())
    except Exception as e:  # noqa: BLE001
        return None, [f"{path}: cannot load: {e}"]
    errs = vie._validate_skill(doc or {}, path)
    if errs:
        return None, errs
    return doc, []


def _slim_result(r: dict) -> dict:
    """Metrics-contract essentials for the screen stage."""
    h = r.get("horizons") or {}
    h3 = h.get(str(SCREEN_HORIZON)) or {}
    sim = r.get("portfolio_sim") or {}
    net = (sim.get("net") or {}).get(f"{vie.BASE_COST:.4f}") or {}
    return {
        "id": r.get("id"), "kind": r.get("kind"),
        "n_signals": r.get("n_signals"),
        "horizon_m": SCREEN_HORIZON,
        "n_obs": h3.get("n_obs"), "n_dates": h3.get("n_dates"),
        "ic_mean": h3.get("ic_mean"), "icir": h3.get("icir"),
        "ic_pos_frac": h3.get("ic_pos_frac"),
        "spread_q5_q1": h3.get("spread_q5_q1"),
        "net_excess_cagr": net.get("excess"),
        "note": h3.get("note") or sim.get("note"),
    }


def screen_stage(rows, fwd, bench, tuning_dates, eval_id, spec,
                 n_dates: int) -> dict:
    """Cheap first rung: trailing-window eval, skill only. Runs on the
    pre-seal tuning dates only — the sealed tail is job-local."""
    signals = vie.compute_signals(rows, eval_id, spec)
    win = tuning_dates[-n_dates:] if len(tuning_dates) > n_dates \
        else tuning_dates
    r = vie.evaluate(eval_id, spec, signals, rows, fwd, bench, win)
    r["n_signals"] = len(signals)
    h3 = (r.get("horizons") or {}).get(str(SCREEN_HORIZON)) or {}
    sufficient = (h3.get("n_obs") or 0) >= vie.MIN_OBS \
        and not h3.get("note")
    ic_pos = (h3.get("ic_mean") or 0) > 0
    return {
        "stage": "screen",
        "window": [win[0], win[-1]] if win else [],
        "n_score_dates": len(win),
        "sufficient_data": sufficient,
        "ic_positive": ic_pos,
        "passed": bool(sufficient and ic_pos),
        "result": _slim_result(r),
    }


def full_stage(rows, fwd, bench, tuning_dates, eval_id, spec):
    """Walk-forward PIT + stats layer across builtins + registered
    skills + this skill file (which may live outside skills/). Runs on
    the pre-seal tuning window only — same view as the committed
    scoreboard."""
    strat_map = dict(vie.STRATEGIES)
    strat_map.update(vie.load_skill_registry()[0])
    strat_map[eval_id] = spec   # the door's file wins over any registry copy
    results = []
    for sid, spec in strat_map.items():
        signals = vie.compute_signals(rows, sid, spec)
        r = vie.evaluate(sid, spec, signals, rows, fwd, bench,
                         tuning_dates)
        r["n_signals"] = len(signals)
        results.append(r)
        h12 = r["horizons"].get("12") or {}
        net = (r["portfolio_sim"].get("net") or {}).get(
            f"{vie.BASE_COST:.4f}") or {}
        print(f"  {sid}: IC12={vie._f(h12.get('ic_mean'))} "
              f"excess_net={vie._pct(net.get('excess'))}", flush=True)
    stats_meta = vie.run_stats_layer(results)
    return results, stats_meta


def build_verdict(skill: dict, eval_id: str, screen: dict,
                  full: dict | None, sealed_oos: dict) -> dict:
    verdict = {
        "contract_version": 1,
        "kind": "skill-eval-verdict",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "skill": {k: skill[k] for k in vie.SKILL_REQUIRED},
        "eval_id": eval_id,
        "screen": screen,
        "stage_reached": "screen" if full is None else "walkforward",
    }
    if full is None:
        verdict["verdict"] = ("insufficient-data"
                              if not screen["sufficient_data"]
                              else "screen-fail")
        verdict["accepted"] = False
        verdict["acceptance"] = {
            "dsr": None, "dsr_bar": DSR_BAR, "dsr_pass": False,
            "sealed_oos": {"status": "not-run",
                           "detail": "screen stage failed — "
                                     "walk-forward never ran"},
            "sealed_oos_pass": None,
            "accepted": False,
        }
        return verdict

    result, stats_meta = full
    sharpe = (result.get("stats") or {}).get("sharpe") or {}
    dsr = sharpe.get("dsr")
    dsr_pass = dsr is not None and dsr >= DSR_BAR
    insufficient = any(
        (result["horizons"].get(str(mo)) or {}).get("note")
        for mo in vie.HORIZONS)
    sealed_pass = sealed_oos.get("status") == "pass"
    accepted = bool(dsr_pass and sealed_pass and not insufficient)
    verdict["accepted"] = accepted
    verdict["result"] = result
    verdict["stats_meta"] = stats_meta
    verdict["acceptance"] = {
        "dsr": dsr,
        "dsr_bar": DSR_BAR,
        "dsr_pass": bool(dsr_pass),
        "psr_vs_zero": sharpe.get("psr_vs_zero"),
        "sealed_oos": sealed_oos,
        "sealed_oos_pass": sealed_pass if sealed_oos.get("status")
        in ("pass", "fail") else None,
        "accepted": accepted,
    }
    if insufficient:
        verdict["verdict"] = "insufficient-data"
    elif not dsr_pass:
        verdict["verdict"] = "rejected"
    elif sealed_pass:
        verdict["verdict"] = "accepted"
    elif sealed_oos.get("status") == "fail":
        verdict["verdict"] = "sealed-fail"
    else:
        verdict["verdict"] = "oos-pending"   # DSR cleared, awaiting job
    return verdict


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skill", required=True,
                    help="path to a skills/*.yml skill file")
    ap.add_argument("--thai", type=int, default=80)
    ap.add_argument("--limit", type=int, default=0,
                    help="smoke test: first N universe names "
                         "(changes ranks — not comparable to reports)")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--screen-dates", type=int, default=SCREEN_DATES)
    ap.add_argument("--sealed-from", default="",
                    help="override the sealed-window boundary "
                         "YYYY-MM-DD (default: last "
                         f"{vie.SEAL_QUARTERS} quarter-ends)")
    ap.add_argument("--out", default="",
                    help="also write the verdict JSON to this path")
    args = ap.parse_args()

    if args.sealed_from:
        try:
            datetime.strptime(args.sealed_from, "%Y-%m-%d")
        except ValueError:
            print(f"--sealed-from must be YYYY-MM-DD, got "
                  f"{args.sealed_from!r}", file=sys.stderr)
            return 2

    skill_path = Path(args.skill)
    if not skill_path.is_absolute():
        skill_path = ROOT / skill_path
    doc, errs = load_skill_file(skill_path)
    if errs:
        out = {"contract_version": 1, "kind": "skill-eval-verdict",
               "verdict": "invalid-skill", "accepted": False,
               "errors": errs}
        text = json.dumps(out, indent=1)
        print(text)
        if args.out:
            Path(args.out).write_text(text + "\n")
        return 2

    eval_id = vie.SKILL_ID_PREFIX + doc["id"]
    spec = dict(doc["strategy_spec"])
    tag = (f"[skill {doc['id']} v{doc.get('version')}] "
           f"author={doc.get('author_agent')}")
    spec["desc"] = f"{spec.get('desc') or ''} {tag}".strip()
    n_screen = max(4, args.screen_dates)

    print(f"skill {doc['id']} v{doc.get('version')} -> {eval_id}",
          flush=True)
    (universe, per_sym, rows, fwd, bench,
     score_dates) = vie.prepare_data(args.thai, args.limit, args.refresh,
                                     args.workers)

    # pre-seal tuning window only — the sealed tail is job-local and
    # this door must never evaluate it (DEV-2430 slice 5)
    default_sf = vie.default_sealed_from(score_dates)
    if args.sealed_from and default_sf and args.sealed_from > default_sf:
        print(f"warn: --sealed-from {args.sealed_from} is later than the "
              f"default boundary {default_sf} — ignoring it (would "
              "unseal the holdout)", file=sys.stderr)
        args.sealed_from = ""
    sealed_from = args.sealed_from or default_sf
    tuning_dates, _sealed = vie.split_sealed(score_dates, sealed_from)
    print(f"tuning window {tuning_dates[0]}..{tuning_dates[-1]} "
          f"({len(tuning_dates)} dates); sealed from {sealed_from}",
          flush=True)

    screen = screen_stage(rows, fwd, bench, tuning_dates, eval_id, spec,
                          n_screen)
    print(f"screen: passed={screen['passed']} "
          f"ic3={screen['result'].get('ic_mean')}", flush=True)

    full = None
    if screen["passed"]:
        print("screen passed — running full walk-forward + stats layer",
              flush=True)
        results, stats_meta = full_stage(rows, fwd, bench, tuning_dates,
                                         eval_id, spec)
        result = next(r for r in results if r["id"] == eval_id)
        full = (result, stats_meta)

    sealed_oos = (vie.sealed_oos_status(eval_id) if full is not None
                  else {"status": "not-run",
                        "detail": "screen stage failed — "
                                  "walk-forward never ran"})
    verdict = build_verdict(doc, eval_id, screen, full, sealed_oos)
    text = json.dumps(verdict, indent=1, default=str)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
