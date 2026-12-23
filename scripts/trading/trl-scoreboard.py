#!/usr/bin/env python3
"""trl-scoreboard.py — TRL strategy scoreboard (card trl-scoreboard-page,
KNB-2600; spec docs/ssot/trading-lifecycle.yml `automation.scoreboard`).

The single review surface for the trading-lifecycle funnel: one row per
strategy — current stage, verdict, gate state, headline metrics
(sharpe/excess/IC), cost- and PIT-stage verdicts, paper age, days in
stage, owning card, artifact link — sorted by stage descending, plus a
registry-only section (pre-TRL entries) and an intake section (board
cards still awaiting stage-0).

Inputs (all read-only):
  * docs/reports/trading-lifecycle/<card-id>/stage-<n>.json — TRL stage
    artifacts, validated via trl_stage.py (same rules as trl_sweep)
  * experiments/trading-strategy-eval/strategy-registry.json — family,
    status, status_reason per strategy id
  * board card states via board-api GET /cards (loopback, tailnet
    fallback — trl_sweep.fetch_cards); docs/reports/trading-lifecycle/
    stage-map.json supplies sweep status + a degraded column source
    when the board is unreachable

Outputs:
  * docs/reports/trading-lifecycle/scoreboard-<date>.md  — the review page
  * docs/reports/trading-lifecycle/scoreboard-<date>.json — machine copy
  * --apply additionally POSTs the markdown to board-api /report as the
    stable ada-cms-pages slug 'trl-scoreboard' (create mode upserts —
    regenerations update the same CMS page in place)

Rows are per STRATEGY, not per card: artifacts for the same strategy id
across multiple cards collapse to the highest stage reached (latest
created wins per stage). Registry entries with no artifacts are listed
separately — they predate TRL and carry no stage artifacts.

Usage:
  python3 scripts/trading/trl-scoreboard.py                    # files only
  python3 scripts/trading/trl-scoreboard.py --apply            # + CMS page
  python3 scripts/trading/trl-scoreboard.py --today 2026-12-22 --no-board

Env: BOARD_API (default http://127.0.0.1:8787, tailnet fallback).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trl_stage  # noqa: E402
import trl_sweep  # noqa: E402  — in_scope/is_infra/_parse_day/artifact_files

ROOT = Path(__file__).resolve().parents[2]
TRL_DIR = "docs/reports/trading-lifecycle"
LOOPBACK_API = "http://127.0.0.1:8787"
TAILNET_API = "https://idc03.taila0626a.ts.net:10000"
API = ""
CMS_SLUG = "trl-scoreboard"
STALL_DAYS = 7  # parity with trl_sweep --stall-days default

# Headline-metric dot-path candidates, in preference order. The first
# numeric hit wins, scanning the strategy's artifacts highest-stage
# first — so a PAPER stage's tracking metrics never shadow the VERDICT
# stage's evidence numbers.
SHARPE_PATHS = [
    "sharpe", "pit_sharpe", "book_sharpe", "bop_sharpe_pit",
    "bop_sharpe_cost_v2_x2", "sharpe_canonical", "name_v2_sharpe",
    "name_v2_x2_sharpe", "sharpe_median", "oos_sharpe", "forward_sharpe",
]
EXCESS_PATHS = [
    "excess_vs_bench_pp", "excess_pp", "excess_vs_bench",
    "canonical_excess_pp", "excess_med_pp", "excess_return", "edge",
    "book_excess_pp", "pit_excess_pp",
]
IC_PATHS = ["ic", "ic_mean", "rank_ic", "ic_ir", "spearman_ic", "ic_tstat"]

CMV_SHORT = {"flat-15bps-side": "flat15", "cost-model-v2": "v2",
             "cost-model-v2-x2": "v2x2"}
REGISTRY_STATUS_ORDER = {"candidate": 0, "incubate-paper": 1, "live": 2,
                         "pilot": 2, "adopt": 2, "dead": 3, "retire": 4,
                         "reject": 5}
INTAKE_CAP = 30


# ------------------------------------------------------------- artifacts

def collect_artifacts(repo: Path, lifecycle: dict):
    """Scan <TRL_DIR>/<card>/stage-<n>.json and group by strategy.

    Returns ({strategy: {"cards": set, "stages": {n: entry}}},
    warnings, card_ids).
    entry = {"n", "created", "art", "card", "path"} — per (strategy,
    stage) the latest-created artifact wins; invalid artifacts warn and
    are skipped (a corrupt artifact must not fake a stage).
    """
    base = repo / TRL_DIR
    aggs: dict[str, dict] = {}
    warnings: list[str] = []
    card_ids: set[str] = set()
    if not base.is_dir():
        return aggs, warnings, card_ids
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        cid = d.name
        card_ids.add(cid)
        for p in trl_sweep.artifact_files(repo, cid):
            m = re.search(r"stage-(\d+)\.json$", p.name)
            if not m:
                continue
            n = int(m.group(1))
            try:
                art = trl_stage.load_artifact(p)
            except Exception as e:  # noqa: BLE001 - report, don't die
                warnings.append(f"{cid}/{p.name}: unreadable ({e})")
                continue
            errs = trl_stage.validate_artifact(art, lifecycle,
                                               artifact_path=p)
            if errs:
                warnings.append(
                    f"{cid}/{p.name}: invalid ({'; '.join(errs[:2])})")
                continue
            sid = str(art.get("strategy") or "")
            if not sid:
                warnings.append(f"{cid}/{p.name}: empty strategy field")
                continue
            agg = aggs.setdefault(sid, {"cards": set(), "stages": {}})
            agg["cards"].add(cid)
            created = str(art.get("created") or "")
            prev = agg["stages"].get(n)
            if prev is None or created >= prev["created"]:
                agg["stages"][n] = {
                    "n": n, "created": created, "art": art, "card": cid,
                    "path": str(p.relative_to(repo))}
    return aggs, warnings, card_ids


# ------------------------------------------------------------------ rows

def _metric_hit(agg: dict, paths: list[str]):
    """First numeric metric hit: stages highest-first, paths in order.
    Returns {value, path, stage} or None."""
    for n in sorted(agg["stages"], reverse=True):
        metrics = agg["stages"][n]["art"].get("metrics") or {}
        for path in paths:
            ok, v = trl_stage._metric_path(metrics, path)
            if ok and isinstance(v, (int, float)) \
                    and not isinstance(v, bool):
                return {"value": v, "path": path, "stage": n}
    return None


def _paper_age(agg: dict, today: date):
    """Days in PAPER: prefer the stage-7 artifact's paper_oos_days
    metric (forward-OOS marks), else calendar days since the stage-7
    (or stage-8) artifact was created."""
    p7 = agg["stages"].get(7)
    p8 = agg["stages"].get(8)
    if p7 is not None:
        ok, days = trl_stage._metric_path(
            p7["art"].get("metrics") or {}, "paper_oos_days")
        if ok and isinstance(days, (int, float)) \
                and not isinstance(days, bool):
            return {"days": int(days), "source": "paper_oos_days"}
        src = p7
    elif p8 is not None:
        src = p8
    else:
        return None
    d = trl_sweep._parse_day(src["created"])
    if d is None:
        return None
    return {"days": (today - d).days, "source": f"stage-{src['n']}.created"}


def build_row(sid: str, agg: dict, reg: dict | None, board_idx: dict,
              sweep_idx: dict, lifecycle: dict, registry: dict,
              today: date) -> dict:
    frontier_n = max(agg["stages"])
    fe = agg["stages"][frontier_n]
    art = fe["art"]
    sd = trl_stage._stage_def(lifecycle, frontier_n) or {}
    gate = trl_stage.check_gate(art, lifecycle, registry)
    verdict = art.get("verdict")
    downgraded = bool(gate.get("downgraded"))
    cost = agg["stages"].get(3)
    pit = agg["stages"].get(2)
    created_d = trl_sweep._parse_day(fe["created"])
    b = board_idx.get(fe["card"]) or {}
    return {
        "strategy": sid,
        "family": (reg or {}).get("family"),
        "registry_name": (reg or {}).get("name"),
        "registry_status": (reg or {}).get("status"),
        "stage": frontier_n,
        "stage_id": sd.get("id"),
        "stage_name": sd.get("name") or f"stage-{frontier_n}",
        "verdict": verdict,
        "effective_verdict": gate.get("effective_verdict") or verdict,
        "downgraded": downgraded,
        "gate": {"advance": gate.get("advance"),
                 "terminal": gate.get("terminal"),
                 "reasons": (gate.get("reasons") or [])[:3]},
        "metrics": {"sharpe": _metric_hit(agg, SHARPE_PATHS),
                    "excess": _metric_hit(agg, EXCESS_PATHS),
                    "ic": _metric_hit(agg, IC_PATHS)},
        "cost_verdict": (cost["art"].get("verdict") if cost else None),
        "cost_model_version": (cost["art"].get("cost_model_version")
                               if cost else None),
        "pit_verdict": (pit["art"].get("verdict") if pit else None),
        "paper_age": _paper_age(agg, today),
        "days_in_stage": (today - created_d).days if created_d else None,
        "card": fe["card"],
        "cards": sorted(agg["cards"]),
        "artifact": fe["path"],
        "card_column": b.get("column"),
        "sweep_status": sweep_idx.get(fe["card"]),
    }


def registry_only_rows(registry: dict, aggs: dict) -> list[dict]:
    """Registry strategies with no TRL artifacts — pre-TRL entries whose
    lifecycle state lives only in the registry."""
    have = set(aggs)
    rows = []
    for s in registry.get("strategies", []):
        sid = s.get("id")
        if not sid or sid in have:
            continue
        rows.append({"strategy": sid, "name": s.get("name"),
                     "status": s.get("status"),
                     "status_reason": s.get("status_reason"),
                     "registered": s.get("registered"),
                     "wave": s.get("wave"), "family": s.get("family")})
    rows.sort(key=lambda r: (REGISTRY_STATUS_ORDER.get(
        str(r.get("status") or ""), 9), str(r["strategy"])))
    return rows


def intake_rows(cards: list[dict] | None, card_ids: set[str],
                today: date):
    """Board cards inside the TRL id scope with no artifacts: split into
    awaiting-entry (no stage-0 artifact yet) and legacy (done pre-TRL).
    None when the board was unreachable."""
    if cards is None:
        return None
    awaiting, legacy, infra_n = [], 0, 0
    for c in cards:
        if not trl_sweep.in_scope(c):
            continue
        if trl_sweep.is_infra(c):
            infra_n += 1
            continue
        cid = str(c.get("id") or "")
        if cid in card_ids:
            continue
        col = str(c.get("column") or "")
        if col == "done":
            legacy += 1
            continue
        days = c.get("days_in_stage")  # stage-map fallback carries it
        if days is None:
            d = trl_sweep._parse_day(c.get("updated"))
            days = (today - d).days if d else None
        awaiting.append({"id": cid, "column": col or "—", "days": days})
    awaiting.sort(key=lambda r: (-(r["days"] or 0), r["id"]))
    return {"awaiting_entry": awaiting, "legacy_done": legacy,
            "infra_excluded": infra_n}


# ----------------------------------------------------------------- board

def load_stage_map(repo: Path):
    p = repo / TRL_DIR / "stage-map.json"
    try:
        d = json.loads(p.read_text())
    except Exception:  # noqa: BLE001 - optional feed
        return None
    sm = d.get("stage_map") if isinstance(d, dict) else None
    return sm if isinstance(sm, dict) and "rows" in sm else None


def load_board(repo: Path, api: str, no_board: bool):
    """-> (cards|None, source, sweep_rows). Live board-api first; on
    failure degrade to the sweep's stage-map.json rows (columns +
    sweep status survive, updated/days are lost)."""
    sweep_rows = (load_stage_map(repo) or {}).get("rows")

    def _pseudo() -> list[dict]:
        return [{"id": r.get("id"), "column": r.get("column"),
                 "title": r.get("title"), "program": r.get("program"),
                 "days_in_stage": r.get("days_in_stage")}
                for r in sweep_rows or []]

    if no_board:
        return (_pseudo() if sweep_rows is not None else None,
                "stage-map.json (board disabled)" if sweep_rows
                is not None else "disabled", sweep_rows)
    try:
        trl_sweep.API = api
        return trl_sweep.fetch_cards(), "board-api", sweep_rows
    except Exception as e:  # noqa: BLE001 - degrade, never die
        if sweep_rows is not None:
            return _pseudo(), \
                f"stage-map.json (board-api unreachable: {e})", sweep_rows
        return None, f"unavailable ({e})", sweep_rows


def board_index(cards: list[dict] | None, sweep_rows) -> dict:
    idx: dict[str, dict] = {}
    for c in cards or []:
        cid = str(c.get("id") or "")
        if cid:
            idx[cid] = {"column": c.get("column"),
                        "title": c.get("title")}
    for r in sweep_rows or []:
        cid = str(r.get("id") or "")
        if not cid:
            continue
        e = idx.setdefault(cid, {})
        e["sweep_status"] = r.get("status")
        e.setdefault("column", r.get("column"))
    return idx


def sweep_index(sweep_rows) -> dict:
    return {str(r.get("id")): r.get("status")
            for r in sweep_rows or [] if r.get("id")}


# -------------------------------------------------------------- assemble

def build_data(repo: Path, lifecycle: dict, registry: dict,
               cards: list[dict] | None, board_source: str,
               today: date) -> dict:
    aggs, warns, card_ids = collect_artifacts(repo, lifecycle)
    sweep_rows = (load_stage_map(repo) or {}).get("rows")
    bidx = board_index(cards, sweep_rows)
    sidx = sweep_index(sweep_rows)
    reg_by_id = {str(s.get("id")): s
                 for s in registry.get("strategies", [])
                 if isinstance(s, dict) and s.get("id")}

    rows = [build_row(sid, agg, reg_by_id.get(sid), bidx, sidx,
                      lifecycle, registry, today)
            for sid, agg in aggs.items()]
    rows.sort(key=lambda r: (-r["stage"], r["strategy"]))

    reg_only = registry_only_rows(registry, aggs)
    intake = intake_rows(cards, card_ids, today)

    by_stage: dict[str, int] = {}
    for r in rows:
        k = r["stage_name"] or "unmapped"
        by_stage[k] = by_stage.get(k, 0) + 1

    return {
        "generated": today.isoformat(),
        "board_source": board_source,
        "counts": {"strategies": len(rows),
                   "registry_only": len(reg_only),
                   "by_stage": by_stage,
                   "awaiting_entry": (len(intake["awaiting_entry"])
                                      if intake else None),
                   "legacy_done": (intake["legacy_done"]
                                   if intake else None),
                   "warnings": len(warns)},
        "rows": rows,
        "registry_only": reg_only,
        "intake": intake,
        "warnings": warns,
    }


# ---------------------------------------------------------------- render

def _fmt_metric(h, kind: str) -> str:
    if not h:
        return "—"
    v = float(h["value"])
    if kind == "sharpe":
        return f"{v:.2f}"
    if kind == "ic":
        return f"{v:.3f}"
    return f"{v:+.1f}" + ("pp" if "pp" in str(h.get("path") or "")
                          else "")


def _metric_cell(m: dict) -> str:
    return (f"{_fmt_metric(m.get('sharpe'), 'sharpe')} / "
            f"{_fmt_metric(m.get('excess'), 'excess')} / "
            f"{_fmt_metric(m.get('ic'), 'ic')}")


def _gate_cell(r: dict) -> str:
    g = r.get("gate") or {}
    if g.get("advance"):
        tgt = "LIVE" if r["stage"] == 7 else f"s{r['stage'] + 1}"
        s = f"→{tgt}"
    elif g.get("terminal"):
        s = "terminal"
    elif r.get("verdict") == "fail":
        s = "rework"
    else:
        s = "hold"
    if r.get("downgraded"):
        s += "·marginal"
    return s


def _verdict_cell(r: dict) -> str:
    v = r.get("verdict") or "—"
    if r.get("downgraded") and r.get("effective_verdict") \
            and r["effective_verdict"] != v:
        return f"{v}→{r['effective_verdict']}"
    return v


def _cost_cell(r: dict) -> str:
    v = r.get("cost_verdict") or "—"
    cmv = r.get("cost_model_version")
    if cmv:
        v += "·" + CMV_SHORT.get(str(cmv), str(cmv)[:6])
    return v


def _days_cell(v) -> str:
    return "—" if v is None else str(v)


def render_markdown(data: dict, today: date, mode: str) -> str:
    rows = data["rows"]
    reg_only = data["registry_only"]
    intake = data["intake"]
    c = data["counts"]
    by_stage_str = ", ".join(f"{k}={v}" for k, v in
                             sorted(c["by_stage"].items())) or "—"
    out = [
        f"# TRL Scoreboard — {today.isoformat()}",
        "",
        f"Card `trl-scoreboard-page` (KNB-2600) · program "
        f"`trading-lifecycle-program` · mode {mode}",
        "",
        f"Sources: stage artifacts `{TRL_DIR}/*/stage-*.json` · "
        f"`experiments/trading-strategy-eval/strategy-registry.json` · "
        f"board card states ({data['board_source']})",
        "",
        f"Regenerate: `python3 scripts/trading/trl-scoreboard.py --apply`"
        f" · machine copy: `{TRL_DIR}/scoreboard-{today.isoformat()}.json`",
        "",
        f"**{c['strategies']} strategies** with TRL artifacts "
        f"({by_stage_str})"
        f" · {c['registry_only']} registry entries without artifacts"
        + (f" · {c['awaiting_entry']} cards awaiting stage-0"
           if c.get("awaiting_entry") is not None else ""),
        "",
        "## Funnel — every strategy x stage (stage desc)",
        "",
        "| strategy | family | registry | stage | verdict | gate | "
        "sharpe/excess/IC | cost-verdict | pit-verdict | paper-age | "
        "days-in-stage | card | artifact |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        pa = r.get("paper_age")
        out.append(
            f"| `{r['strategy']}` | {r.get('family') or '—'} | "
            f"{r.get('registry_status') or 'unregistered'} | "
            f"{r['stage_name']} (s{r['stage']}) | {_verdict_cell(r)} | "
            f"{_gate_cell(r)} | {_metric_cell(r.get('metrics') or {})} | "
            f"{_cost_cell(r)} | {r.get('pit_verdict') or '—'} | "
            f"{(str(pa['days']) + 'd') if pa else '—'} | "
            f"{_days_cell(r.get('days_in_stage'))} | "
            f"`{r['card']}`"
            f"{(' · ' + r['sweep_status']) if r.get('sweep_status') else ''}"
            f" | `{r['artifact']}` |")
    if not rows:
        out.append("| — | — | — | — | — | — | — | — | — | — | — | — | — |")
        out.append("| _(no TRL artifacts yet)_ | | | | | | | | | | | |")
    out += [
        "",
        "gate `→sN` = frontier exit gate passed, stage N owed "
        "(→LIVE = human promotion gate) · `hold` = gate blocked "
        "(e.g. paper clock, missing metrics) · `terminal` = dead/"
        "finished · `rework` = verdict fail · `·marginal` = cost-gate "
        "downgrade (screen-only cost model)",
        "paper-age = `paper_oos_days` metric when present, else days "
        "since the stage-7 artifact · sharpe/excess/IC = first numeric "
        "hit scanning artifacts highest-stage first "
        f"(paths in `scripts/trading/trl-scoreboard.py`)",
        "",
    ]

    out += [f"## Registry without TRL artifacts ({len(reg_only)})", ""]
    if reg_only:
        out += [
            "Pre-TRL entries — `status` is the registry's own lifecycle "
            "(candidate → incubate-paper → live; dead/retire/reject "
            "terminal).",
            "",
            "| strategy | name | status | reason | registered | wave |",
            "|---|---|---|---|---|---|",
        ]
        for r in reg_only:
            out.append(
                f"| `{r['strategy']}` | {r.get('name') or '—'} | "
                f"{r.get('status') or '—'} | "
                f"{r.get('status_reason') or '—'} | "
                f"{r.get('registered') or '—'} | {r.get('wave') or '—'} |")
    else:
        out.append("_(none — every registry strategy has TRL artifacts)_")
    out.append("")

    out += ["## Intake — board cards not yet in the funnel", ""]
    if intake is None:
        out.append("_(board unreachable and no stage-map.json — intake "
                   "unknown)_")
    else:
        aw = intake["awaiting_entry"]
        out.append(f"- awaiting stage-0 entry: **{len(aw)}**"
                   + (f" (oldest first; capped at {INTAKE_CAP})"
                      if len(aw) > INTAKE_CAP else ""))
        for r in aw[:INTAKE_CAP]:
            out.append(f"  - `{r['id']}` ({r['column']}"
                       + (f", {r['days']}d" if r["days"] is not None
                          else "") + ")")
        if len(aw) > INTAKE_CAP:
            out.append(f"  - … +{len(aw) - INTAKE_CAP} more")
        out.append(f"- done pre-TRL (legacy, no artifacts): "
                   f"**{intake['legacy_done']}**")
        out.append(f"- infra/program cards excluded from funnel math: "
                   f"**{intake['infra_excluded']}**")
    out.append("")

    warns = data.get("warnings") or []
    row_warns = [f"{r['strategy']}: {'; '.join(r['warnings'][:2])}"
                 for r in rows if r.get("warnings")]
    all_warns = warns + row_warns
    if all_warns:
        out += ["## Warnings", ""]
        out += [f"- {w}" for w in all_warns[:20]]
        if len(all_warns) > 20:
            out.append(f"- … +{len(all_warns) - 20} more")
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ cms

def publish_cms(api: str, md: str, today: date, summary: str) -> dict:
    body = {
        "mode": "create",
        "slug": CMS_SLUG,
        "title": f"TRL Scoreboard — {today.isoformat()}",
        "content_md": md,
        "meta": {
            "title": f"TRL Scoreboard — {today.isoformat()}",
            "source": "trl-scoreboard.py",
            "card": "trl-scoreboard-page",
            "generated_by": "scripts/trading/trl-scoreboard.py",
            "summary": summary[:240],
            "artifact": (f"{TRL_DIR}/scoreboard-"
                         f"{today.isoformat()}.md"),
        },
    }
    req = urllib.request.Request(
        api.rstrip("/") + "/report", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or "{}")


# ------------------------------------------------------------------ main

def main() -> int:
    global API
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(ROOT),
                    help="repo checkout root (default: script's repo)")
    ap.add_argument("--api", default=LOOPBACK_API,
                    help="board-api base URL")
    ap.add_argument("--apply", action="store_true",
                    help="POST the markdown to /report as the stable "
                         f"'{CMS_SLUG}' CMS page (files are always "
                         "written)")
    ap.add_argument("--today", default=None,
                    help="override today (YYYY-MM-DD) — testing")
    ap.add_argument("--no-board", action="store_true",
                    help="skip the board-api fetch (columns/sweep "
                         "status degrade to stage-map.json or —)")
    ap.add_argument("--no-report", action="store_true",
                    help="skip writing scoreboard-<date>.{md,json}")
    args = ap.parse_args()

    API = args.api.rstrip("/")
    repo = Path(args.repo).resolve()
    today = trl_sweep._parse_day(args.today) or date.today()

    lifecycle = trl_stage.load_lifecycle()
    reg_path = repo / "experiments" / "trading-strategy-eval" / \
        "strategy-registry.json"
    registry = json.loads(reg_path.read_text()) \
        if reg_path.exists() else {"strategies": []}

    cards, board_source, _ = load_board(repo, API, args.no_board)
    data = build_data(repo, lifecycle, registry, cards, board_source,
                      today)
    data["mode"] = "apply" if args.apply else "dry-run"

    out_dir = repo / TRL_DIR
    md_rel = f"{TRL_DIR}/scoreboard-{today.isoformat()}.md"
    json_rel = f"{TRL_DIR}/scoreboard-{today.isoformat()}.json"
    md = render_markdown(data, today, data["mode"])

    if not args.no_report:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"scoreboard-{today.isoformat()}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        (out_dir / f"scoreboard-{today.isoformat()}.md").write_text(md)

    if args.apply:
        c = data["counts"]
        stages = ", ".join(f"{k}={v}" for k, v in
                           sorted(c["by_stage"].items())) or "none"
        summary = (f"{c['strategies']} strategies in TRL funnel "
                   f"({stages}); {c['registry_only']} registry-only; "
                   f"board={board_source}")
        try:
            r = publish_cms(API, md, today, summary)
            print(f"CMS -> /report {r.get('slug') or CMS_SLUG}: "
                  f"{r.get('message') or r}")
        except Exception as e:  # noqa: BLE001
            print(f"CMS publish FAILED: {e}", file=sys.stderr)
            return 1

    c = data["counts"]
    print(f"TRL-SCOREBOARD {'APPLY' if args.apply else 'DRY-RUN'} "
          f"date={today} strategies={c['strategies']} "
          f"registry_only={c['registry_only']} "
          f"awaiting_entry={c.get('awaiting_entry')} "
          f"legacy={c.get('legacy_done')} board={board_source} "
          f"warnings={c['warnings']}")
    for r in data["rows"]:
        print(f"  s{r['stage']} {r['stage_name']:<8} {r['strategy']:<38} "
              f"{r.get('verdict') or '—':<8} gate={_gate_cell(r):<14} "
              f"{_metric_cell(r.get('metrics') or {})}")
    print(f"report: {md_rel}")
    if not args.no_report:
        print(f"json:   {json_rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
