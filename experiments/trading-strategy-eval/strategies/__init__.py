from __future__ import annotations

import sys
from pathlib import Path

_EVAL_ROOT = Path(__file__).resolve().parents[1]
if str(_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_EVAL_ROOT))
from .mai_dual_momentum import plan_mai_dual_momentum
from .sector_mom12 import plan_sector_mom12
from .sector_mom12_ls import plan_regime_gated_monthly
from .session_intraday import plan_session_intraday
from .set_daily_gainer_ls import plan_regime_gated_daily
from .trend_donchian_index import plan_trend_donchian_index
from .vi_quality_value import plan_vi_quality_value


PLAN_BUILDERS = {
    "mai-dual-momentum": plan_mai_dual_momentum,
    "sector-mom12": plan_sector_mom12,
    "set-daily-gainer-ls": plan_regime_gated_daily,
    "sector-mom12-ls": plan_regime_gated_monthly,
    "vi-quality-value": plan_vi_quality_value,
    "session-intraday": plan_session_intraday,
    "trend-donchian-index": plan_trend_donchian_index,
}
