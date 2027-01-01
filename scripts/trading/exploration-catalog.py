#!/usr/bin/env python3
"""exploration-catalog.py — Unified cross-catalog aggregator and drift detector
for Chaba trading research.

Maps all five fragmented trading catalogs + ssot.jobs.yml + optional live
board cards onto the 7-step scientific method crosswalk declared in
docs/ssot/trading-exploration-catalog.yml:

  1. Observation / Idea
  2. Speculation / Conjecture
  3. Hypothesis (Pre-Registered)
  4. Experimentation & Data Collection
  5. Analysis & Revision (Stress / Verdict)
  6. Replication & Peer Review (Forward OOS / Paper / Shadow)
  7. Theory (Working Trading Model / Live & Pilot)
  0. Graveyard (Falsified / Dead / Rejected / Powered NULL / Retired)

All source reads are strictly read-only. Writes only:
  - docs/reports/trading-lifecycle/exploration-catalog.md
  - docs/reports/trading-lifecycle/exploration-catalog.json
(skipped when --no-report is passed).

Usage:
  python3 scripts/trading/exploration-catalog.py
  python3 scripts/trading/exploration-catalog.py --no-board --json
  python3 scripts/trading/exploration-catalog.py --check
  python3 scripts/trading/exploration-catalog.py --publish
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit("PyYAML is required to run exploration-catalog.py") from exc

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trl_stage  # noqa: E402
import trl_sweep  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LOOPBACK_API = "http://127.0.0.1:8787"
TAILNET_API = "https://idc03.taila0626a.ts.net:10000"
CMS_SLUG = "trading-exploration-catalog"

STEP_LABELS: dict[int, str] = {
    1: "1. Observation / Idea",
    2: "2. Speculation / Conjecture",
    3: "3. Hypothesis (Pre-Registered)",
    4: "4. Experimentation & Data Collection",
    5: "5. Analysis & Revision (Stress / Verdict)",
    6: "6. Replication & Peer Review (Forward OOS / Shadow)",
    7: "7. Theory (Live / Pilot)",
    0: "Graveyard (Falsified / Retired)",
}

STEP_ORDER = [7, 6, 5, 4, 3, 2, 1, 0]

# Canonical cross-catalog links to prevent double-counting.
# Maps (source_name, source_id) -> canonical_id
CROSS_LINKS: dict[tuple[str, str], str] = {
    ("strategy-registry", "sector-mom12"): "sector-mom12",
    ("idea-register", "sector-rotation"): "sector-mom12",
    ("strategy-registry", "global-overnight-overlay"): "global-overnight-overlay",
    ("idea-register", "bovespa-overlay"): "global-overnight-overlay",
    ("idea-register", "moc-trade-release"): "moc-trade-release",
    ("event-taxonomy", "macro_moc_trade"): "moc-trade-release",
    ("idea-register", "set-pead"): "set-pead",
    ("event-taxonomy", "earnings_surprise"): "set-pead",
    ("idea-register", "news-event-promoted-car"): "news-event-promoted-car",
    ("event-taxonomy", "news_event"): "news-event-promoted-car",
    ("strategy-registry", "set-buyback-announcement"): "set-buyback-announcement",
    ("event-taxonomy", "buyback"): "set-buyback-announcement",
    ("strategy-registry", "set-ma-announcement-veto"): "set-ma-announcement-veto",
    ("event-taxonomy", "ma_announcement"): "set-ma-announcement-veto",
    ("strategy-registry", "set-political-event-drift"): "set-political-event-drift",
    ("event-taxonomy", "political_event"): "set-political-event-drift",
}

# Known job mappings: job_id -> canonical_id
JOB_LINKS: dict[str, str] = {
    "set-sector-paper": "sector-mom12",
    "set-timing-overlay-paper": "global-overnight-overlay",
    "set-lowvol-paper": "set-lowvol-anomaly",
    "set-52whigh-paper": "set-52w-high-momentum",
    "set-buyback-paper": "set-buyback-announcement",
    "buyback-watch": "set-buyback-announcement",
    "vi-paper-refresh": "vi-quality-value",
    "vi-us-paper-refresh": "vi-us",
    "set-paper-trade": "mai-dual-momentum",
    "set-ord100-paper": "mai-ord100-flat",
    "gold-paper-trade": "gold-paper-oos",
}

# Shared data-fetch jobs whose IDs match PAPER_JOB_RE but do not run a strategy ledger.
DATA_FEED_JOBS: set[str] = {
    "set-factor-paper",
}

# Additional job-id prefix/match hints when checking uncataloged paper jobs.
PAPER_JOB_RE = re.compile(
    r"(^set-.*-paper$|^set-paper-trade$|^vi-.*paper-refresh$|^gold-paper-trade$)"
)

# Board card keywords for discovering active uncataloged trading/experiment cards.
BOARD_KEYWORDS = (
    "trad", "backtest", "strategy", "strat", "gold", "settrade", "vi-", "vi ",
    "advisor", "surrogate", "intraday", "quant", "alpha", "watchlist",
    "portfolio", "signal", "trl", "god-", "chirp", "xau", "usd-thb",
    "dividend", "sector", "picks", "anomaly", "lyapunov", "momfit", "dr80",
    "breadth", "political-alignment", "political-event", "pairs", "meta-policy",
)

ACTIVE_COLUMNS = {
    "backlog", "todo", "in_progress", "doing", "review", "blocked", "lab", "parked"
}

# Explicit board-card scientific step classification for known active cards
# that carry unique research/stress work outside the 5 static catalogs.
KNOWN_CARD_CLASSIFICATION: dict[str, dict[str, Any]] = {
    "trading-stress-puzzle-replay-suite": {
        "step": 5, "domain": "cross-asset",
        "next_action": "Merge/close review once fixed crisis replay regression baseline is accepted.",
    },
    "vi-score-recalibrate-phase-0-absolute-sc-e87e5a": {
        "step": 5, "domain": "vi",
        "next_action": "Accept Phase-0 size-tier recalibration in review before any mid-cap VI revisit.",
    },
    "vi-set-pit-fundamentals": {
        "step": 5, "domain": "vi",
        "next_action": "Finish filing-date-keyed PIT fundamentals to remove Yahoo period-end lookahead (+20.7pt bias).",
    },
    "vi-cost-model-realistic": {
        "step": 5, "domain": "vi",
        "next_action": "Align vi-evaluate BASE_COST from 0.15% RT to live 0.4% RT and re-verify verdicts.",
    },
    "vi-turnover-target": {
        "step": 5, "domain": "vi",
        "next_action": "Add >=2-quarter min-hold shadow variant to measure turnover drag reduction.",
    },
    "vi-bank-scorecard": {
        "step": 5, "domain": "vi",
        "next_action": "Separate bank scorer variant (avoid forcing BBL bal/moat neutral).",
    },
    "vi-moat-proxy-replace": {
        "step": 5, "domain": "vi",
        "next_action": "Replace flat 0.33 moat score with measurable capex/rev, R&D/rev, margin-CV proxies.",
    },
    "vi-thai-cashflow-fix": {
        "step": 5, "domain": "vi",
        "next_action": "Derive FCF for Thai names where Yahoo cashflow module lacks OCF/capex.",
    },
    "vi-shadow-race-wait": {
        "step": 6, "domain": "vi",
        "next_action": "Hold shadow race open (dividend-owner + v1-no-quality) until 2027 verdict date.",
    },
    "vi-gate-threshold-tune": {
        "step": 6, "domain": "vi",
        "next_action": "Monitor shadow fallback selectors (3/140 pass score>=60 + MOS) without changing live gate.",
    },
    "bonus-dividend-season-deep-dive-full-div-ff131c": {
        "step": 5, "domain": "set",
        "next_action": "Complete review of full dividend harvest + ex-date event study net of costs.",
    },
    "trading-cand1-breadth-tilt-card": {
        "step": 3, "domain": "intraday",
        "next_action": "Pre-register exact rules and run cheapest honest screen for CAND-1 breadth-conditioned PM tilt.",
    },
    "gold-jump-hazard-magnitude-tiers": {
        "step": 3, "domain": "gold",
        "next_action": "Pre-register magnitude tiers (0.5/1.0/1.5/2.5%) + volume features and screen.",
    },
    "robustness-pass-political-event-promote-6a09ca": {
        "step": 3, "domain": "macro",
        "next_action": "Run subtype-split (court_ruling vs electoral) + <30d cluster dedup + tradability check.",
    },
    "vi-th-book-sector-autopsy-does-sector-fi-0df13a": {
        "step": 3, "domain": "vi",
        "next_action": "Pre-register sector-filter hypothesis and compare vs live VI-TH book.",
    },
    "bank-momfit-cluster-follow-through-is-th-b4ed92": {
        "step": 3, "domain": "set",
        "next_action": "Verify whether the 2026-12-22 BANK momfit-cluster fire persists on forward data.",
    },
    "trading-meta-policy-chess-layer": {
        "step": 2, "domain": "cross-asset",
        "next_action": "Write falsifiable regime-switching spec + graveyard search before any backtest.",
    },
    "trading-pairs-hedged-groups-explore": {
        "step": 2, "domain": "set",
        "next_action": "Define universe, borrow constraints, and spread hypothesis; file TRL stage-0.",
    },
    "gold-sleeve-optimization-74-concentratio-2d3417": {
        "step": 2, "domain": "gold",
        "next_action": "Formulate concentration vs financials-basket alternative hypothesis and risk metric.",
    },
    "dr80-us-stock-screen": {
        "step": 2, "domain": "set",
        "next_action": "Audit DR80 liquidity/history depth and decide whether to expand screen or park.",
    },
    "political-alignment-vi-interaction-join": {
        "step": 2, "domain": "vi",
        "next_action": "Check sample size of political-alignment x VI join before pre-registering test.",
    },
    "intraday-chirp-tier-microstructure-match-4bb729": {
        "step": 2, "domain": "intraday",
        "next_action": "Audit set_intraday bar depth and run graveyard check against dead chirp-matched-filter-suite.",
    },
    "lyapunov-follow-up-volatility-preserving-5245b1": {
        "step": 2, "domain": "cross-asset",
        "next_action": "Specify AAFT/GARCH volatility-preserving surrogate null before re-running edge-exhaust test.",
    },
}

# Explicit event-taxonomy cross-link annotations (keeps individual event rows visible).
EVENT_CROSS_NOTES: dict[str, str] = {
    "macro_fomc": "Linked to idea-register:event-calendar",
    "macro_bot": "Linked to idea-register:event-calendar",
    "macro_moc_trade": "Linked to idea-register:moc-trade-release",
    "earnings_surprise": "Linked to idea-register:set-pead",
    "news_event": "Linked to idea-register:news-event-promoted-car",
}


# ------------------------------------------------------------------ IO utils

def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")) or {}


def _one_line(text: Any, max_len: int = 180) -> str:
    if not text:
        return ""
    s = re.sub(r"\s+", " ", str(text)).strip()
    if len(s) > max_len:
        return s[: max_len - 1].rstrip() + "…"
    return s


def _infer_domain(asset_or_market: str, sid: str = "") -> str:
    blob = f"{asset_or_market} {sid}".lower()
    if "gold" in blob or "xau" in blob:
        return "gold"
    if blob.startswith("vi-") or " vi-" in blob or "vi_" in blob or "edgar" in blob:
        return "vi"
    if "intraday" in blob or "session-" in blob:
        return "intraday"
    if "etoro" in blob or "broker" in blob:
        return "brokerage"
    if "verdict-calib" in blob or "meta" in blob:
        return "meta"
    if "multi" in blob or "chirp" in blob or "cross" in blob:
        return "cross-asset"
    if "global" in blob or blob.startswith("us ") or " us" in blob:
        return "global"
    if any(k in blob for k in ("macro", "fomc", "bot", "cpi", "moc", "political", "election", "budget", "no_confidence", "protest", "fx", "news")):
        return "macro"
    if any(k in blob for k in ("set", "thai", "mai", "dr80", "sector", "dividend", "buyback", "rights", "exec", "meeting", "ma_")):
        return "set"
    return "cross-asset"


def _parse_revisit_date(value: Any) -> date | None:
    if not value:
        return None
    m = re.match(r"^(\d{4})-(\d{2})(?:-(\d{2}))?", str(value).strip().strip("'\""))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
    except ValueError:
        return None


def _has_forward_paper_signal(entry: dict[str, Any]) -> bool:
    """Detect candidate strategy-registry entries that already run forward paper/holdout."""
    if entry.get("oos_ledger"):
        return True
    blob = " ".join([
        str(entry.get("status_reason") or ""),
        " ".join(str(x) for x in (entry.get("execution_notes") or [])),
        str((entry.get("evidence") or {}).get("forward") or ""),
    ]).lower()
    if any(marker in blob for marker in (
        "forward paper ledger live",
        "forward paper ledger accumulating",
        "forward holdout 2026-",
        "set-ord100-paper",
        "set_sector_ls_paper.py",
        "oos-sma200entry",
    )):
        return True
    return False


# --------------------------------------------------------------- collectors

def load_trl_artifacts(repo: Path, lifecycle: dict[str, Any]) -> tuple[dict[str, dict[int, dict[str, Any]]], list[str]]:
    """Return ({strategy_id: {stage_n: {"art", "card", "path"}}}, warnings)."""
    base = repo / "docs" / "reports" / "trading-lifecycle"
    by_strat: dict[str, dict[int, dict[str, Any]]] = {}
    warnings: list[str] = []
    if not base.is_dir():
        return by_strat, warnings
    for card_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for art_path in sorted(card_dir.glob("stage-*.json")):
            m = re.search(r"stage-(\d+)\.json$", art_path.name)
            if not m:
                continue
            stage_n = int(m.group(1))
            try:
                art = trl_stage.load_artifact(art_path)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"{card_dir.name}/{art_path.name}: unreadable ({exc})")
                continue
            errs = trl_stage.validate_artifact(art, lifecycle, artifact_path=art_path)
            if errs:
                warnings.append(f"{card_dir.name}/{art_path.name}: invalid ({'; '.join(errs[:2])})")
                continue
            sid = str(art.get("strategy") or "").strip()
            if not sid:
                warnings.append(f"{card_dir.name}/{art_path.name}: empty strategy")
                continue
            stages = by_strat.setdefault(sid, {})
            prev = stages.get(stage_n)
            if prev is None or str(art.get("created") or "") >= str(prev["art"].get("created") or ""):
                stages[stage_n] = {
                    "art": art,
                    "card": card_dir.name,
                    "path": str(art_path.relative_to(repo)),
                }
    return by_strat, warnings


def load_jobs(repo: Path) -> list[dict[str, Any]]:
    data = _load_yaml(repo / "docs" / "ssot" / "infrastructure" / "ssot.jobs.yml")
    raw = data.get("jobs") or []
    if isinstance(raw, dict):
        return [{"id": k, **(v if isinstance(v, dict) else {})} for k, v in raw.items()]
    return [j for j in raw if isinstance(j, dict)]


def _merge_entry(entries: dict[str, dict[str, Any]], cid: str, payload: dict[str, Any],
                 source: str, source_id: str) -> dict[str, Any]:
    """Insert or merge a catalog record without losing richer metadata."""
    existing = entries.get(cid)
    if existing is None:
        rec = {
            "id": cid,
            "name": payload.get("name") or cid,
            "domain": payload.get("domain") or "cross-asset",
            "sources": [source],
            "source_ids": {source: source_id},
            "scientific_step": payload["scientific_step"],
            "scientific_step_label": STEP_LABELS[payload["scientific_step"]],
            "trl_stage": payload.get("trl_stage"),
            "trl_artifact_verified": bool(payload.get("trl_artifact_verified", False)),
            "status": payload.get("status") or "",
            "data_ready_after": payload.get("data_ready_after"),
            "evidence_summary": payload.get("evidence_summary") or "",
            "next_action": payload.get("next_action") or "",
            "revisit_after": payload.get("revisit_after"),
            "jobs": list(payload.get("jobs") or []),
            "cards": list(payload.get("cards") or []),
            "notes": payload.get("notes") or "",
        }
        entries[cid] = rec
        return rec

    if source not in existing["sources"]:
        existing["sources"].append(source)
    existing["source_ids"][source] = source_id

    # Prefer verified TRL artifact stage if present.
    if payload.get("trl_artifact_verified") and not existing["trl_artifact_verified"]:
        existing["trl_stage"] = payload.get("trl_stage")
        existing["trl_artifact_verified"] = True
    elif existing["trl_stage"] is None and payload.get("trl_stage") is not None:
        existing["trl_stage"] = payload.get("trl_stage")

    # Resolve step priority: Graveyard (0) only wins if no active live/paper stage;
    # otherwise take highest active scientific step.
    old_step = existing["scientific_step"]
    new_step = payload["scientific_step"]
    if old_step == 0 and new_step > 0:
        existing["scientific_step"] = new_step
        existing["scientific_step_label"] = STEP_LABELS[new_step]
        if payload.get("next_action"):
            existing["next_action"] = payload["next_action"]
    elif old_step > 0 and new_step > old_step:
        existing["scientific_step"] = new_step
        existing["scientific_step_label"] = STEP_LABELS[new_step]
        if payload.get("next_action"):
            existing["next_action"] = payload["next_action"]

    # Keep concise combined status.
    new_st = payload.get("status") or ""
    if new_st and new_st not in existing["status"]:
        existing["status"] = f"{existing['status']} / {new_st}".strip(" /")

    if not existing["evidence_summary"] and payload.get("evidence_summary"):
        existing["evidence_summary"] = payload["evidence_summary"]
    if not existing["next_action"] and payload.get("next_action"):
        existing["next_action"] = payload["next_action"]
    if not existing["revisit_after"] and payload.get("revisit_after"):
        existing["revisit_after"] = payload["revisit_after"]
    for j in payload.get("jobs") or []:
        if j not in existing["jobs"]:
            existing["jobs"].append(j)
    for c in payload.get("cards") or []:
        if c not in existing["cards"]:
            existing["cards"].append(c)
    if payload.get("notes") and payload["notes"] not in existing["notes"]:
        existing["notes"] = f"{existing['notes']}; {payload['notes']}".strip("; ")
    return existing


def _canon(source: str, source_id: str) -> str:
    return CROSS_LINKS.get((source, source_id), source_id)


def _card_is_trading_relevant(card: dict[str, Any]) -> bool:
    blob = " ".join([
        str(card.get("id") or ""),
        str(card.get("title") or ""),
        str(card.get("program") or ""),
        str(card.get("tags") or ""),
    ]).lower()
    return any(k in blob for k in BOARD_KEYWORDS)


def _fetch_board_safe(api: str, no_board: bool) -> tuple[list[dict[str, Any]] | None, str]:
    if no_board:
        return None, "disabled"
    try:
        trl_sweep.API = api.rstrip("/")
        cards = trl_sweep.fetch_cards()
        return cards, "board-api"
    except Exception as exc:  # noqa: BLE001
        return None, f"unreachable ({exc})"


# --------------------------------------------------------- live OOS scoreboard

def _fmt_pct(val: Any) -> str | None:
    if val is None:
        return None
    try:
        return f"{float(val):+.2f}%"
    except (TypeError, ValueError):
        return None


def _fmt_pp(val: Any) -> str | None:
    if val is None:
        return None
    try:
        return f"{float(val):+.2f}pp"
    except (TypeError, ValueError):
        return None


def _parse_set_summary(family_id: str, filename: str, d: dict[str, Any]) -> dict[str, Any]:
    win = d.get("window")
    win_str = f"{win[0]}..{win[1]}" if isinstance(win, list) and len(win) == 2 else "—"
    if "overlay_stats" in d and isinstance(d["overlay_stats"], dict):
        os_ = d["overlay_stats"]
        bh = d.get("bench_buyhold") or {}
        tot = os_.get("total_ret_pct")
        ben = bh.get("total_ret_pct")
        exc = (float(tot) - float(ben)) if tot is not None and ben is not None else None
        mdd = os_.get("maxdd_pct")
        nt = d.get("invested_months")
        kill = "backtest/mark-only"
    else:
        tot = d.get("total_ret_pct")
        ben = d.get("bench_ret_pct", d.get("buyhold_ret_pct"))
        exc = d.get("excess_pp")
        if exc is None and tot is not None and ben is not None:
            exc = float(tot) - float(ben)
        mdd = d.get("maxdd_pct")
        nt = d.get("n_trades_taken", d.get("n_trades", d.get("n_rebalances", d.get("n_buys"))))
        kill = "alive (paper)" if not d.get("killed") else "killed"
        if family_id == "set-buyback-announcement":
            kill = f"alive (n_days={d.get('n_days', 0)})"
    return {
        "id": family_id,
        "family": "SET",
        "window": win_str,
        "total_ret": _fmt_pct(tot),
        "bench_ret": _fmt_pct(ben),
        "excess": _fmt_pp(exc),
        "maxdd": _fmt_pct(mdd),
        "n_trades": nt,
        "kill_status": kill,
        "source_file": filename,
    }


def _parse_gold_summary(family_id: str, filename: str, d: dict[str, Any]) -> dict[str, Any]:
    win = d.get("window")
    win_str = f"{win[0]}..{win[1]}" if isinstance(win, list) and len(win) == 2 else "—"
    realized = d.get("total_pnl_thb")
    mtm = d.get("final_mtm_thb")
    tot_str = f"{float(realized):+,.0f} THB" if realized is not None else None
    if mtm is not None and float(mtm) != 0:
        tot_str = (tot_str or "0 THB") + f" (mtm {float(mtm):+,.0f})"
    bh = d.get("buyhold_xau_thb_bg_ret")
    pos = d.get("final_pos") or "—"
    return {
        "id": family_id,
        "family": "Gold",
        "window": win_str,
        "total_ret": tot_str,
        "bench_ret": _fmt_pct(bh),
        "excess": None,
        "maxdd": None,
        "n_trades": d.get("n_trades"),
        "kill_status": f"alive ({pos})",
        "source_file": filename,
    }


def _parse_vi_ledger(family_id: str, filename: str, d: dict[str, Any]) -> dict[str, Any]:
    periods = d.get("periods") or []
    last_p = periods[-1] if periods else {}
    if family_id == "vi-rank-pilot-300k":
        n_hold = len(d.get("holdings") or [])
        budget = d.get("pilot_budget_thb")
        return {
            "id": family_id,
            "family": "VI",
            "window": f"{d.get('created_at', '?')}..",
            "total_ret": f"budget {budget:,.0f} THB" if isinstance(budget, (int, float)) else "—",
            "bench_ret": "—",
            "excess": "—",
            "maxdd": "—",
            "n_trades": n_hold,
            "kill_status": "alive (live pilot)",
            "source_file": filename,
        }
    c_ret = last_p.get("cum_ret")
    b_ret = last_p.get("bench_cum_ret")
    if b_ret is None and last_p.get("bench_ret") is not None:
        b_ret = last_p.get("bench_ret")
    exc = (c_ret - b_ret) if c_ret is not None and b_ret is not None else last_p.get("excess")
    kill_obj = d.get("kill") or {}
    kill_st = str(kill_obj.get("status") or "alive") if isinstance(kill_obj, dict) else "alive"
    start_d = d.get("created_at") or (periods[0].get("date") if periods else "?")
    end_d = last_p.get("date") or d.get("last_refresh") or d.get("nav_date") or "?"
    return {
        "id": family_id,
        "family": "VI",
        "window": f"{start_d}..{end_d}",
        "total_ret": _fmt_pct(float(c_ret) * 100.0) if c_ret is not None else None,
        "bench_ret": _fmt_pct(float(b_ret) * 100.0) if b_ret is not None else None,
        "excess": _fmt_pp(float(exc) * 100.0) if exc is not None else None,
        "maxdd": None,
        "n_trades": len(periods),
        "kill_status": kill_st,
        "source_file": filename,
    }


def load_live_oos_scoreboard(
    repo: Path,
    set_paper_dir: Path | None = None,
    gold_paper_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Read live forward-OOS paper summaries if dirs exist (silently skip if missing)."""
    rows: list[dict[str, Any]] = []
    set_map = [
        ("summary_oos_lowvolq.json", "set-lowvol-anomaly"),
        ("summary_oos_near52w.json", "set-52w-high-momentum"),
        ("summary_oos_ord100.json", "mai-ord100-flat"),
        ("summary_oos.json", "mai-dual-momentum"),
        ("summary_oos-sma200entry.json", "mai-dual-momentum-sma200-entry"),
        ("summary_sector_sector-mom12_mom12_regime6m.json", "sector-mom12"),
        ("summary_sector_global-overlay_mom12_regime6m_global.json", "global-overnight-overlay"),
        ("summary_oos_buyback.json", "set-buyback-announcement"),
    ]
    if set_paper_dir and set_paper_dir.is_dir():
        for fname, fid in set_map:
            p = set_paper_dir / fname
            if p.exists():
                try:
                    rows.append(_parse_set_summary(fid, fname, _load_json(p)))
                except Exception:  # noqa: BLE001
                    continue

    gold_map = [
        ("summary_oos.json", "gold-paper-oos"),
        ("summary_oos-vol.json", "gold-paper-oos-vol"),
        ("summary_oos-sm2t15mh730.json", "gold-paper-oos-sm2t15mh730"),
        ("summary_oos-sm3mh730.json", "gold-paper-oos-sm3mh730"),
        ("summary_oos-sm3.json", "gold-paper-oos-sm3"),
        ("summary_oos-sm3t15.json", "gold-paper-oos-sm3t15"),
    ]
    if gold_paper_dir and gold_paper_dir.is_dir():
        for fname, fid in gold_map:
            p = gold_paper_dir / fname
            if p.exists():
                try:
                    rows.append(_parse_gold_summary(fid, fname, _load_json(p)))
                except Exception:  # noqa: BLE001
                    continue

    vi_map = [
        ("vi-paper-ledger.json", "vi-quality-value"),
        ("vi-rank-pilot-ledger.json", "vi-rank-pilot-300k"),
        ("vi-us-paper-ledger.json", "vi-us"),
    ]
    vi_dir = repo / "docs" / "reports"
    if vi_dir.is_dir():
        for fname, fid in vi_map:
            p = vi_dir / fname
            if p.exists():
                try:
                    rows.append(_parse_vi_ledger(fid, fname, _load_json(p)))
                except Exception:  # noqa: BLE001
                    continue
    return rows


# --------------------------------------------------------------- build catalog

def build_catalog(
    repo: Path,
    today: date,
    cards: list[dict[str, Any]] | None = None,
    board_source: str = "disabled",
    set_paper_dir: Path | None = None,
    gold_paper_dir: Path | None = None,
) -> dict[str, Any]:
    lifecycle = _load_yaml(repo / "docs" / "ssot" / "trading-lifecycle.yml")
    strategy_reg = _load_json(repo / "experiments" / "trading-strategy-eval" / "strategy-registry.json")
    theories_data = _load_json(repo / "experiments" / "gold-thb-usd-causality" / "theories.json")
    idea_reg = _load_yaml(repo / "docs" / "ssot" / "idea-register.yml")
    event_tax = _load_yaml(repo / "docs" / "ssot" / "event-taxonomy.yml")
    trl_by_strat, trl_warnings = load_trl_artifacts(repo, lifecycle)
    jobs = load_jobs(repo)

    entries: dict[str, dict[str, Any]] = {}
    warnings: list[str] = list(trl_warnings)

    # Index jobs by canonical id.
    jobs_by_canon: dict[str, list[str]] = {}
    paper_jobs: list[dict[str, Any]] = []
    for j in jobs:
        jid = str(j.get("id") or "").strip()
        if not jid or jid in DATA_FEED_JOBS:
            continue
        if PAPER_JOB_RE.search(jid) or jid in JOB_LINKS:
            paper_jobs.append(j)
        if jid in JOB_LINKS:
            jobs_by_canon.setdefault(JOB_LINKS[jid], []).append(jid)

    # 1. Strategy registry
    reg_strategies = strategy_reg.get("strategies") or []
    reg_ids: set[str] = set()
    active_reg_ids: set[str] = set()
    for s in reg_strategies:
        sid = str(s.get("id") or "").strip()
        if not sid:
            continue
        reg_ids.add(sid)
        st = str(s.get("status") or "").strip().lower()
        cid = _canon("strategy-registry", sid)

        trl_stages = trl_by_strat.get(sid) or {}
        trl_stage_n = max(trl_stages) if trl_stages else None
        trl_verified = bool(trl_stages)

        if st in ("dead", "retire", "reject"):
            step = 0
            if trl_stage_n is None:
                trl_stage_n = 6
            next_action = "None — graveyard entry (cite before proposing similar ideas)."
        elif st in ("live", "pilot", "adopt"):
            step = 7
            active_reg_ids.add(sid)
            if trl_stage_n is None:
                trl_stage_n = 8
            next_action = "Monitor live calibration; retire via fresh TRL stage-6 VERDICT on decay."
        elif st == "incubate-paper" or trl_stage_n == 7:
            step = 6
            active_reg_ids.add(sid)
            if trl_stage_n is None:
                trl_stage_n = 7
            next_action = "Accumulate untouched forward OOS (>=63 trading days / >=4 quarters) and pass kill criteria for human LIVE gate."
        elif st == "candidate" and _has_forward_paper_signal(s):
            step = 6
            active_reg_ids.add(sid)
            if trl_stage_n is None:
                trl_stage_n = 7
            next_action = "Forward paper/holdout active — wait for OOS maturation and file TRL stage-6/7 artifacts."
        elif st == "candidate":
            active_reg_ids.add(sid)
            dra = s.get("data_ready_after")
            if dra and str(dra) > date.today().isoformat():
                # OPS-3819 item 2: data-gated candidates self-report —
                # not yet scoring-eligible, accumulating feed history.
                step = 2
                if trl_stage_n is None:
                    trl_stage_n = 1
                next_action = (f"Data gate until {dra} — accumulating "
                               "feed history; score when eligible "
                               "(god-wave.py --eligible).")
            else:
                has_eval = bool(s.get("evaluation") or s.get("decision") or s.get("status_reason"))
                if has_eval:
                    step = 4
                    if trl_stage_n is None:
                        trl_stage_n = 2
                    next_action = "Complete PIT/cost/stress validation or promote sub-signal to forward paper."
                else:
                    step = 3
                    if trl_stage_n is None:
                        trl_stage_n = 1
                    next_action = "Run cheapest honest screen under flat-15bps-side + clustered inference."
        else:
            step = 2
            next_action = "Clarify status and pre-register exact rules."

        dec = s.get("decision") or {}
        ev = s.get("status_reason") or dec.get("note") or (s.get("evidence") or {}).get("finding") or s.get("edge_hypothesis") or ""
        _merge_entry(
            entries,
            cid,
            {
                "name": s.get("name") or sid,
                "domain": _infer_domain(str(s.get("asset_class") or ""), sid),
                "scientific_step": step,
                "trl_stage": trl_stage_n,
                "trl_artifact_verified": trl_verified,
                "status": f"registry:{st}",
                "data_ready_after": s.get("data_ready_after"),
                "evidence_summary": _one_line(ev),
                "next_action": next_action,
                "jobs": jobs_by_canon.get(cid, []),
            },
            source="strategy-registry",
            source_id=sid,
        )

    # 2. TRL artifacts (ensure any artifact-only strategy is represented)
    for sid, stages in trl_by_strat.items():
        frontier = max(stages)
        art = stages[frontier]["art"]
        cid = _canon("trl", sid)
        if cid in entries:
            if "trl" not in entries[cid]["sources"]:
                entries[cid]["sources"].append("trl")
            entries[cid]["source_ids"]["trl"] = stages[frontier]["card"]
            entries[cid]["trl_stage"] = frontier
            entries[cid]["trl_artifact_verified"] = True
        else:
            verdict = art.get("verdict")
            step = 0 if verdict == "dead" else (7 if frontier == 8 else (6 if frontier == 7 else (5 if frontier in (5, 6) else (4 if frontier >= 1 else 1))))
            _merge_entry(
                entries,
                cid,
                {
                    "name": sid,
                    "domain": _infer_domain("", sid),
                    "scientific_step": step,
                    "trl_stage": frontier,
                    "trl_artifact_verified": True,
                    "status": f"trl:s{frontier}:{verdict}",
                    "evidence_summary": _one_line(art.get("notes") or art.get("decision_rationale") or ""),
                    "next_action": "File next owed TRL stage artifact." if step > 0 else "None — graveyard.",
                    "cards": [stages[frontier]["card"]],
                },
                source="trl",
                source_id=stages[frontier]["card"],
            )

    # 3. Gold theories.json
    theories_list = theories_data.get("theories") or []
    theory_ids: set[str] = set()
    for th in theories_list:
        tid = str(th.get("theory_id") or "").strip()
        if not tid:
            continue
        theory_ids.add(tid)
        st = str(th.get("status") or "").strip().lower()
        cid = _canon("theories", tid)
        if st == "live":
            step = 7
            trl_s = 8
            status_label = "theory:live (advisory/paper-live)"
            next_action = "Track live forecast-vs-reality resolution (min_resolved / kill_criteria); demote if beaten by naive baseline."
        elif st == "shadow":
            step = 6
            trl_s = 7
            status_label = "theory:shadow"
            next_action = "Wait for min_resolved / min_days shadow marks vs parent baseline; promote winner or retire loser."
        elif th.get("pre_registered"):
            step = 3
            trl_s = 1
            status_label = f"theory:{st or 'pre_registered'}"
            next_action = "Run initial backtest/screen against declared baselines."
        else:
            step = 2
            trl_s = 0
            status_label = f"theory:{st or 'draft'}"
            next_action = "Pre-register exact rules and kill criteria."

        _merge_entry(
            entries,
            cid,
            {
                "name": tid,
                "domain": _infer_domain(" ".join(th.get("assets") or []), tid),
                "scientific_step": step,
                "trl_stage": trl_s,
                "trl_artifact_verified": False,
                "status": status_label,
                "evidence_summary": _one_line(th.get("hypothesis") or ""),
                "next_action": next_action,
                "jobs": jobs_by_canon.get(cid, []),
            },
            source="theories",
            source_id=tid,
        )

    # 4. VI Rank Pilot real-capital ledger (docs/reports/vi-rank-pilot-ledger.json)
    pilot_path = repo / "docs" / "reports" / "vi-rank-pilot-ledger.json"
    if pilot_path.exists():
        pilot = _load_json(pilot_path)
        budget = pilot.get("pilot_budget_thb")
        n_hold = len(pilot.get("holdings") or [])
        _merge_entry(
            entries,
            "vi-rank-pilot-300k",
            {
                "name": "VI Rank-Book Pilot (300k THB live tracking)",
                "domain": "vi",
                "scientific_step": 7,
                "trl_stage": 8,
                "trl_artifact_verified": False,
                "status": "pilot:live-tracking",
                "evidence_summary": f"Stage-1 live pilot ledger (budget={budget} THB, holdings={n_hold}, created={pilot.get('created_at', '?')}).",
                "next_action": "Monitor live pilot vs pit:rank sim and kill bar; scale/retire at quarterly review.",
                "cards": [str(pilot.get("card") or "vi-rank-pilot-300k")],
            },
            source="pilot-ledger",
            source_id="vi-rank-pilot-ledger.json",
        )

    # 5. Idea Register (docs/ssot/idea-register.yml)
    ideas = idea_reg.get("ideas") or []
    idea_ids: set[str] = set()
    parked_past_due: list[dict[str, Any]] = []
    for it in ideas:
        iid = str(it.get("id") or "").strip()
        if not iid:
            continue
        idea_ids.add(iid)
        stage = str(it.get("stage") or "captured").strip().lower()
        cid = _canon("idea-register", iid)
        revisit = it.get("revisit_after")

        if stage == "captured":
            step, trl_s = 1, 0
            next_action = "Run graveyard search + data audit; pre-register episode/placebo test."
        elif stage in ("data-audit", "parked"):
            step, trl_s = 2, 0
            if stage == "parked":
                rdate = _parse_revisit_date(revisit)
                if rdate and rdate < today:
                    parked_past_due.append({"id": iid, "revisit_after": str(revisit)})
                next_action = f"Parked — revisit {revisit or '(missing date)'}."
            else:
                next_action = "Finish data audit and pre-register exact rules + cost model."
        elif stage == "screening":
            step, trl_s = 4, 1
            next_action = "Resolve screening into PIT/cost/stress check or record clean verdict-dead."
        elif stage == "verdict-survives":
            step, trl_s = 5, 6
            next_action = "Translate surviving finding into cost/tradability stress test and forward paper ledger."
        elif stage in ("verdict-dead", "retired"):
            step, trl_s = 0, 6
            next_action = "None — graveyard entry (kept to avoid blind re-runs)."
        elif stage == "ledger":
            step, trl_s = 6, 7
            next_action = f"Accumulate forward paper evidence; revisit {revisit or 'at promotion gate'}."
        elif stage == "promoted":
            step, trl_s = 7, 8
            next_action = "Monitor live execution vs pre-registered expectations."
        else:
            step, trl_s = 2, 0
            next_action = "Classify into valid idea-register stage."

        findings = it.get("findings") or []
        latest_summary = (findings[-1].get("summary") if findings and isinstance(findings[-1], dict) else "") or it.get("idea") or ""
        _merge_entry(
            entries,
            cid,
            {
                "name": _one_line(it.get("idea") or iid, 96),
                "domain": str(it.get("domain") or _infer_domain("", iid)),
                "scientific_step": step,
                "trl_stage": trl_s,
                "trl_artifact_verified": False,
                "status": f"idea:{stage}",
                "evidence_summary": _one_line(latest_summary),
                "next_action": next_action,
                "revisit_after": str(revisit) if revisit else None,
                "jobs": jobs_by_canon.get(cid, []),
                "cards": [str(c) for c in (it.get("cards") or [])],
            },
            source="idea-register",
            source_id=iid,
        )

    # 6. Event Taxonomy (docs/ssot/event-taxonomy.yml)
    event_classes = event_tax.get("classes") or []
    event_promote_not_in_trl: list[str] = []
    for evc in event_classes:
        eclass = str(evc.get("class") or "").strip()
        if not eclass:
            continue
        status = str(evc.get("status") or "").strip().lower()
        verdict = str(evc.get("verdict") or "n/a").strip().upper()
        n_ev = evc.get("n_events")
        cid = _canon("event-taxonomy", eclass)

        if verdict == "PROMOTE":
            step, trl_s = 5, 5
            if eclass not in reg_ids and cid not in reg_ids:
                event_promote_not_in_trl.append(eclass)
            next_action = "Run cost-model + tradability/dedup robustness check and register in strategy-registry.json before paper."
        elif verdict in ("NULL", "KILL"):
            step, trl_s = 0, 6
            next_action = "None — graveyard (powered NULL/KILL)."
        elif verdict == "MONITOR":
            step, trl_s = 2, 0
            next_action = f"Keep harvesting (n={n_ev}); revisit once powered for pooled/cross-sectional test."
        elif status in ("untested", "harvested"):
            step, trl_s = 1, 0
            next_action = "Curate clean event shard with PIT announcement/release dates before studying."
        elif status == "cataloged":
            step, trl_s = 2, 0
            next_action = "Pre-register event-pipeline CAR windows + placebo and run screen."
        else:
            step, trl_s = 4, 1
            next_action = "Close study with explicit verdict (PROMOTE / MONITOR / NULL / KILL)."

        note = EVENT_CROSS_NOTES.get(eclass, "")
        _merge_entry(
            entries,
            cid,
            {
                "name": evc.get("label") or eclass,
                "domain": _infer_domain(str(evc.get("market") or ""), eclass),
                "scientific_step": step,
                "trl_stage": trl_s,
                "trl_artifact_verified": False,
                "status": f"event:{status}/{verdict}",
                "evidence_summary": f"n={n_ev}; " + _one_line(evc.get("notes") or "", 140),
                "next_action": next_action,
                "cards": [str(c) for c in (evc.get("cards") or [])],
                "notes": note,
            },
            source="event-taxonomy",
            source_id=eclass,
        )

    # 7. Optional live board cards (enrich Steps 2/3/5 + flag uncataloged active cards)
    known_card_ids: set[str] = set()
    for rec in entries.values():
        known_card_ids.update(rec.get("cards") or [])
    for rec in trl_by_strat.values():
        for info in rec.values():
            known_card_ids.add(info["card"])

    uncataloged_active_cards: list[dict[str, Any]] = []
    if cards is not None:
        for c in cards:
            cid_raw = str(c.get("id") or "").strip()
            col = str(c.get("column") or "").strip().lower()
            if not cid_raw or col not in ACTIVE_COLUMNS:
                continue
            if not _card_is_trading_relevant(c):
                continue
            if cid_raw in KNOWN_CARD_CLASSIFICATION:
                meta = KNOWN_CARD_CLASSIFICATION[cid_raw]
                _merge_entry(
                    entries,
                    cid_raw,
                    {
                        "name": _one_line(c.get("title") or cid_raw, 96),
                        "domain": meta["domain"],
                        "scientific_step": meta["step"],
                        "trl_stage": 5 if meta["step"] == 5 else (1 if meta["step"] == 3 else (0 if meta["step"] == 2 else None)),
                        "trl_artifact_verified": False,
                        "status": f"board:{col}",
                        "evidence_summary": f"Active Kanban card in column={col}",
                        "next_action": meta["next_action"],
                        "cards": [cid_raw],
                    },
                    source="board-card",
                    source_id=cid_raw,
                )
                continue
            # Flag active trading cards that aren't linked to any catalog entry
            if cid_raw not in known_card_ids and cid_raw not in entries:
                uncataloged_active_cards.append({
                    "id": cid_raw,
                    "column": col,
                    "title": _one_line(c.get("title") or "", 90),
                })

    # 8. Drift checks
    uncataloged_paper_jobs: list[str] = []
    for j in paper_jobs:
        jid = str(j.get("id") or "")
        mapped = JOB_LINKS.get(jid)
        if not mapped or mapped not in entries:
            uncataloged_paper_jobs.append(jid)

    registry_missing_trl: list[str] = sorted(
        sid for sid in active_reg_ids if sid not in trl_by_strat
    )

    # Attach live forward-OOS scoreboard snapshots (silently empty if dirs absent)
    live_oos_scoreboard = load_live_oos_scoreboard(
        repo,
        set_paper_dir=set_paper_dir,
        gold_paper_dir=gold_paper_dir,
    )
    for row in live_oos_scoreboard:
        rec = entries.get(row["id"])
        if rec is not None:
            rec["live_oos"] = row

    # Sort entries deterministically
    sorted_entries = sorted(
        entries.values(),
        key=lambda r: (STEP_ORDER.index(r["scientific_step"]), r["domain"], r["id"]),
    )

    by_step_counts: dict[str, int] = {}
    for step_n in STEP_ORDER:
        by_step_counts[str(step_n)] = sum(1 for r in sorted_entries if r["scientific_step"] == step_n)

    # Catalog source counts
    source_counts = {
        "strategy_registry": len(reg_strategies),
        "trl_strategies_with_artifacts": len(trl_by_strat),
        "theories": len(theories_list),
        "idea_register": len(ideas),
        "event_taxonomy": len(event_classes),
        "paper_jobs": len(paper_jobs),
    }

    drift = {
        "uncataloged_paper_jobs": sorted(uncataloged_paper_jobs),
        "registry_missing_trl": registry_missing_trl,
        "event_promote_not_in_trl": sorted(event_promote_not_in_trl),
        "parked_past_due": sorted(parked_past_due, key=lambda x: x["id"]),
        "uncataloged_active_cards": sorted(uncataloged_active_cards, key=lambda x: (x["column"], x["id"])),
    }

    return {
        "schema_version": "exploration-catalog/v1",
        "generated": today.isoformat(),
        "board_source": board_source,
        "summary": {
            "total_entries": len(sorted_entries),
            "active_entries": sum(1 for r in sorted_entries if r["scientific_step"] > 0),
            "graveyard_entries": by_step_counts.get("0", 0),
            "by_step": by_step_counts,
            "sources": source_counts,
            "drift_counts": {k: len(v) for k, v in drift.items()},
            "warnings": len(warnings),
        },
        "drift": drift,
        "warnings": warnings,
        "live_oos_scoreboard": live_oos_scoreboard,
        "entries": sorted_entries,
    }


# ------------------------------------------------------------------ rendering

def _esc(val: Any) -> str:
    return str(val or "—").replace("|", "\\|").replace("\n", " ")


def render_markdown(data: dict[str, Any]) -> str:
    s = data["summary"]
    d = data["drift"]
    out = [
        f"# Trading Exploration Catalog — {data['generated']}",
        "",
        "Unified cross-catalog view mapping Chaba's 5 trading registries + scheduled jobs onto the 7-step scientific method (`docs/ssot/trading-exploration-catalog.yml#scientific_method_crosswalk`).",
        "",
        f"- **Generated**: `{data['generated']}` · **Board source**: `{data['board_source']}`",
        f"- **Total unified entries**: **{s['total_entries']}** ({s['active_entries']} active, {s['graveyard_entries']} graveyard)",
        f"- **Sources**: strategy-registry={s['sources']['strategy_registry']}, TRL-artifacts={s['sources']['trl_strategies_with_artifacts']}, theories={s['sources']['theories']}, idea-register={s['sources']['idea_register']}, event-taxonomy={s['sources']['event_taxonomy']}, paper-jobs={s['sources']['paper_jobs']}",
        f"- **Regenerate**: `python3 scripts/trading/exploration-catalog.py`",
        "",
        "## Funnel Summary (Scientific Step × Count)",
        "",
        "| Step | Stage | Count |",
        "|---|---|---|",
    ]
    for step_n in STEP_ORDER:
        label = STEP_LABELS[step_n]
        cnt = s["by_step"].get(str(step_n), 0)
        out.append(f"| {step_n if step_n > 0 else '—'} | {label} | {cnt} |")

    scoreboard = data.get("live_oos_scoreboard") or []
    out += [
        "",
        "## Live Forward-OOS Scoreboard (Step 6 & 7)",
        "",
    ]
    if scoreboard:
        out += [
            "| Strategy ID | Family | Window | Strategy Ret | Bench Ret | Excess | MaxDD | Trades/Periods | Kill Status |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for r in scoreboard:
            out.append(
                f"| `{r['id']}` | {r['family']} | `{r['window']}` | "
                f"{_esc(r.get('total_ret'))} | {_esc(r.get('bench_ret'))} | "
                f"{_esc(r.get('excess'))} | {_esc(r.get('maxdd'))} | "
                f"{_esc(r.get('n_trades'))} | {_esc(r.get('kill_status'))} |"
            )
    else:
        out.append("_(no live paper/ledger summaries found in configured directories)_")

    out += [
        "",
        "## Catalog Drift & Hygiene Checks",
        "",
        f"- **Uncataloged paper jobs** ({len(d['uncataloged_paper_jobs'])}): "
        + (", ".join(f"`{x}`" for x in d["uncataloged_paper_jobs"]) or "none"),
        f"- **Active strategy-registry entries missing TRL `stage-*.json` artifacts** ({len(d['registry_missing_trl'])}): "
        + (", ".join(f"`{x}`" for x in d["registry_missing_trl"]) or "none"),
        f"- **`event-taxonomy` PROMOTE classes absent from `strategy-registry.json`** ({len(d['event_promote_not_in_trl'])}): "
        + (", ".join(f"`{x}`" for x in d["event_promote_not_in_trl"]) or "none"),
        f"- **Parked ideas past due** ({len(d['parked_past_due'])}): "
        + (", ".join(f"`{x['id']}` ({x['revisit_after']})" for x in d["parked_past_due"]) or "none"),
        f"- **Uncataloged active trading board cards** ({len(d['uncataloged_active_cards'])}): "
        + (
            "see table below"
            if d["uncataloged_active_cards"]
            else ("none" if data["board_source"] == "board-api" else f"skipped ({data['board_source']})")
        ),
        "",
    ]

    if d["uncataloged_active_cards"]:
        out += [
            "### Uncataloged Active Trading Cards (sample, max 40)",
            "",
            "| Column | Card ID | Title |",
            "|---|---|---|",
        ]
        for c in d["uncataloged_active_cards"][:40]:
            out.append(f"| {c['column']} | `{c['id']}` | {_esc(c['title'])} |")
        if len(d["uncataloged_active_cards"]) > 40:
            out.append(f"| … | +{len(d['uncataloged_active_cards']) - 40} more | |")
        out.append("")

    for step_n in STEP_ORDER:
        rows = [r for r in data["entries"] if r["scientific_step"] == step_n]
        out += [
            f"## {STEP_LABELS[step_n]} ({len(rows)})",
            "",
        ]
        if not rows:
            out += ["_(none)_", ""]
            continue
        out += [
            "| ID | Domain | Sources | TRL | Status | Evidence Summary | Next Action |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            trl_str = "—"
            if r["trl_stage"] is not None:
                trl_str = f"s{r['trl_stage']}" + ("✓" if r["trl_artifact_verified"] else "~")
            src_str = ", ".join(r["sources"])
            if r["jobs"]:
                src_str += f" (jobs: {', '.join(r['jobs'])})"
            out.append(
                f"| `{r['id']}` | {r['domain']} | {_esc(src_str)} | {trl_str} | "
                f"{_esc(r['status'])} | {_esc(r['evidence_summary'])} | {_esc(r['next_action'])} |"
            )
        out.append("")

    if data.get("warnings"):
        out += ["## Warnings", ""]
        for w in data["warnings"]:
            out.append(f"- {w}")
        out.append("")

    return "\n".join(out)


def publish_cms(api: str, md: str, today: date, summary: str) -> dict[str, Any]:
    body = {
        "mode": "create",
        "slug": CMS_SLUG,
        "title": f"Trading Exploration Catalog — {today.isoformat()}",
        "content_md": md,
        "meta": {
            "title": f"Trading Exploration Catalog — {today.isoformat()}",
            "source": "exploration-catalog.py",
            "generated_by": "scripts/trading/exploration-catalog.py",
            "summary": summary[:240],
            "artifact": "docs/reports/trading-lifecycle/exploration-catalog.md",
        },
    }
    req = urllib.request.Request(
        api.rstrip("/") + "/report",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read() or b"{}")


# ----------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(ROOT), help="Repo checkout root")
    ap.add_argument("--today", default=None, help="Override today (YYYY-MM-DD)")
    ap.add_argument("--api", default=os.environ.get("BOARD_API", LOOPBACK_API))
    ap.add_argument("--no-board", action="store_true", help="Skip live board-api fetch")
    ap.add_argument("--set-paper-dir", type=Path, default=Path.home() / "set-eval" / "paper",
                    help="SET forward paper summary directory (silently skipped if missing)")
    ap.add_argument("--gold-paper-dir", type=Path, default=Path.home() / "gold-eval" / "paper",
                    help="Gold forward paper summary directory (silently skipped if missing)")
    ap.add_argument("--no-report", action="store_true", help="Do not write .md/.json files")
    ap.add_argument("--json", action="store_true", help="Print machine JSON to stdout")
    ap.add_argument("--check", action="store_true", help="Exit 1 on warnings or parked-past-due items")
    ap.add_argument("--publish", action="store_true", help="POST report to board-api /report")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    today = date.fromisoformat(args.today) if args.today else date.today()
    cards, board_source = _fetch_board_safe(args.api, args.no_board)

    data = build_catalog(
        repo,
        today=today,
        cards=cards,
        board_source=board_source,
        set_paper_dir=args.set_paper_dir,
        gold_paper_dir=args.gold_paper_dir,
    )
    md = render_markdown(data)

    if not args.no_report:
        out_dir = repo / "docs" / "reports" / "trading-lifecycle"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "exploration-catalog.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        (out_dir / "exploration-catalog.md").write_text(md, encoding="utf-8")

    if args.publish:
        s = data["summary"]
        summary_line = (
            f"{s['total_entries']} entries ({s['active_entries']} active, "
            f"{s['graveyard_entries']} graveyard); drift={s['drift_counts']}"
        )
        publish_cms(args.api, md, today, summary_line)

    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        s = data["summary"]
        print(
            f"EXPLORATION-CATALOG date={today} total={s['total_entries']} "
            f"active={s['active_entries']} graveyard={s['graveyard_entries']} "
            f"board={board_source} warnings={s['warnings']}"
        )
        for step_n in STEP_ORDER:
            print(f"  {STEP_LABELS[step_n]}: {s['by_step'].get(str(step_n), 0)}")
        print(f"  drift: {s['drift_counts']}")
        if not args.no_report:
            print("  wrote: docs/reports/trading-lifecycle/exploration-catalog.{md,json}")

    if args.check:
        if data["warnings"] or data["drift"]["parked_past_due"]:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
