from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
import numpy as np
from datetime import datetime, timedelta, timezone
import shadow_alerts as sa  # noqa: E402
sw = sa.sw

LIVE = sa.LIVE
LOOP_DAEMON = "trading-daily-loop"
PROGRAM_CARD = sa.PROGRAM_CARD
TG_PROJECT = sa.TG_PROJECT
WIKI_JOURNAL_URL = sa.WIKI_JOURNAL_URL

# Registry statuses that get a daily plan. dead/retire/reject are
# excluded — retired strategies keep provenance but no live intent.
# Shared with shadow_alerts.ALERT_STATUSES (same active set drives the
# transition-alert roster there).
ACTIVE_STATUSES = sa.ALERT_STATUSES


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ict_today() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=7)
            ).date().isoformat()


def _pct(x, nd=1) -> str:
    """fraction -> signed percent string ('+5.2%'); '—' on missing."""
    try:
        if x is None or (isinstance(x, float) and not np.isfinite(x)):
            return "—"
        return f"{float(x) * 100:+.{nd}f}%"
    except (TypeError, ValueError):
        return "—"


def _pp(x, nd=1) -> str:
    """percentage points -> signed string ('+5.2pp'); '—' on missing."""
    try:
        if x is None:
            return "—"
        return f"{float(x):+.{nd}f}pp"
    except (TypeError, ValueError):
        return "—"


# --- v2: shadow book + plan bridge + distance-to-trigger -------------------------
#
# kind="shadow-position" records are deliberately OUTSIDE the position
# family (entry/exit/position): _fold_journal keeps them as their own
# rows, collect_marks only picks up bridge positions (they carry a
# ticker), and compute_scoreboard never sees counterfactuals. Shadow
# state lives in loop_state.json — state.json stays shadow-alerts-owned.

SHADOW_COST = sw.COST_BASKET          # 0.15% — sf.COST convention
