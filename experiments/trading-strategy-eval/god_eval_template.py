#!/usr/bin/env python3
"""god_eval_template.py — scaffold for a new Trading God eval (OPS-3819).

Copy this file to ``<strategy-id>_eval.py`` and fill the marked sections.
One eval script + one registry block is the whole unit of work for a new
God candidate — emit the standard scorecard schema
(``scorecard-schema.json``, ``trading-strategy-scorecard/v1``) so
``god-wave.py`` / ``wave2_tournament.py`` / ``trl_stage.py`` can consume it
without per-strategy adapters.

TRL discipline (non-negotiable, see docs/ssot/trading-lifecycle.yml):
  * Freeze exact rules BEFORE scoring — write them into the registry
    entry's ``exact_rules`` first; the scorecard's ``definition_hash``
    must cover them.
  * Graveyard search first — check strategy-registry dead/reject entries
    and weaviate trading-verdicts before proposing.
  * Cost model: 0.15%/side flat convention (``cost_model_v2.py`` for the
    ADV-participation opt-in).
  * Multiple-testing: every scored variant increments
    ``multiple_testing.trials.cumulative_scored_variants`` via the
    registry-sync path — do not score silently.
  * Verdicts are reject/incubate/paper only — no promotion on
    in-sample evidence; forward-OOS holdouts arbitrate.

Run:
  python3 <strategy-id>_eval.py --repo ~/CascadeProjects/chaba \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --out /tmp/<strategy-id>-eval
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

# ---- FROZEN RULES (fill before scoring; hash covers these) -------------
STRATEGY_ID = "TODO-strategy-id"
STRATEGY_NAME = "TODO Strategy Name"
WAVE = None                      # int or null for unregistered wave
HORIZON = "H1-week"              # H0 / H1-week / H1-month / H3-months ...
ASSET_CLASS = "thai-equities"    # or gold / crypto / ...

# The exact, frozen rule definition — every parameter a scorer could
# tune lives here so definition_hash detects post-hoc edits.
EXACT_RULES = {
    "universe": "TODO e.g. set100_stocks PIT members_on(d), 45d liveness",
    "signal": "TODO e.g. 12m momentum top decile, skip if ...",
    "entry": "TODO",
    "exit": "TODO",
    "sizing": "TODO e.g. equal weight, gross 1.0",
    "cost": "0.0015 per side (flat-15bps convention)",
    "rebalance": "TODO e.g. month-end",
}

# Registry block to paste into strategy-registry.json strategies[] via the
# single-writer path (trl_stage.py registry-apply or a registry card) —
# NEVER edit the registry from this script.
REGISTRY_BLOCK = {
    "id": STRATEGY_ID,
    "name": STRATEGY_NAME,
    "wave": WAVE,
    "status": "candidate",
    "registered": "YYYY-MM-DD",   # freeze date — scorecard is verified
                                # only for windows ending before this
    "asset_class": ASSET_CLASS,
    "primary_horizon": HORIZON,
    "edge_hypothesis": "TODO one-paragraph falsifiable hypothesis",
    "exact_rules": EXACT_RULES,
    "data_ready_after": None,     # ISO date once accumulating feeds suffice
    "evaluation": None,           # filled by the verdict path, not here
}


def definition_hash() -> str:
    blob = json.dumps(EXACT_RULES, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def find_repo(explicit=None):
    if explicit:
        return Path(explicit).expanduser().resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "docs" / "ssot").is_dir():
            return parent
    raise SystemExit("cannot locate repo root — pass --repo")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=None)
    ap.add_argument("--data", default=None,
                    help="data tier root (default: <repo>/experiments/"
                         "gold-thb-usd-causality/data)")
    ap.add_argument("--out", required=True, type=Path,
                    help="artifact dir for scorecard + ledgers")
    args = ap.parse_args()

    repo = find_repo(args.repo)
    data = Path(args.data).expanduser() if args.data else \
        repo / "experiments" / "gold-thb-usd-causality" / "data"
    out = args.out.expanduser()
    out.mkdir(parents=True, exist_ok=True)

    # TODO: load panels from `data` (see neighboring *_eval.py scripts for
    # the set100/set50/pit/intraday CSV+parquet conventions), compute the
    # frozen rules, write ledgers + oracle artifacts into `out`.

    scorecard = {
        "schema_version": "trading-strategy-scorecard/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "card": "TODO-card-id",
        "data": {"path": str(data), "end": "YYYY-MM-DD",
                 "notes": ["TODO data caveats (PIT? survivorship? gaps)"]},
        "strategies": [{
            "id": STRATEGY_ID,
            "name": STRATEGY_NAME,
            "wave": WAVE,
            "horizon": HORIZON,
            "status": "candidate",
            "registered": REGISTRY_BLOCK["registered"],
            "definition_hash": definition_hash(),
            "evidence": {
                "window": ["YYYY-MM-DD", "YYYY-MM-DD"],
                "total_ret_pct": None, "cagr_pct": None,
                "sharpe": None, "maxdd_pct": None,
                "benchmark": "TODO e.g. set100 equal-weight",
            },
            "verdict": "TODO reject|incubate|paper — never promote",
            "verification": "TODO e.g. IS-only; forward-OOS pending",
            "stress_episodes": "TODO e.g. oracle_replay artifact path "
                               "or documented N/A",
        }],
    }
    (out / f"{STRATEGY_ID}-scorecard.json").write_text(
        json.dumps(scorecard, indent=1) + "\n")
    print(f"wrote {out}/{STRATEGY_ID}-scorecard.json "
          f"(definition_hash={scorecard['strategies'][0]['definition_hash']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
