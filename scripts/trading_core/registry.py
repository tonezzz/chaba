"""registry.py — strategy-registry.json loader + queries.

The registry (experiments/trading-strategy-eval/strategy-registry.json,
~166KB, 39 strategies) is the single catalog of trading strategies and
their lifecycle status. score_wave1.load_registry() remains the
canonical loader for the eval tree; this module gives NEW consumers
(tracks, trade-mcp) a path-independent loader + typed queries.
"""
from __future__ import annotations

import json
from pathlib import Path

# Default location relative to the repo root (scripts/trading_core/
# registry.py -> parents[2] = repo root).
DEFAULT_REGISTRY = (Path(__file__).resolve().parents[2]
                    / "experiments" / "trading-strategy-eval"
                    / "strategy-registry.json")

# Statuses that represent live/forward-tracked work (mirrors
# shadow_alerts.ALERT_STATUSES / daily_loop.ACTIVE_STATUSES).
ACTIVE_STATUSES = {"candidate", "incubate-paper"}


def load_registry(path: Path | str = DEFAULT_REGISTRY) -> dict:
    return json.loads(Path(path).read_text())


def strategies(registry: dict) -> list[dict]:
    return registry.get("strategies") or []


def strategy_def(registry: dict, sid: str) -> dict | None:
    return next((s for s in strategies(registry) if s.get("id") == sid),
                None)


def by_status(registry: dict, *statuses: str) -> list[dict]:
    wanted = set(statuses)
    return [s for s in strategies(registry)
            if s.get("status") in wanted]


def active(registry: dict) -> list[dict]:
    return by_status(registry, *sorted(ACTIVE_STATUSES))


def status_counts(registry: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in strategies(registry):
        st = s.get("status") or "(none)"
        out[st] = out.get(st, 0) + 1
    return out
