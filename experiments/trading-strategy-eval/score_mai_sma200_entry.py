#!/usr/bin/env python3
"""Scorecard generator for the registered variant
`mai-dual-momentum-sma200-entry` (card
edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99 / OPS-2567).

Runs the SAME engine as the canonical MAI dual-momentum scorecard —
score_wave1.evaluate_mai with entry_sma_gate=True — so no rule is
re-implemented here. Writes:

  docs/reports/trading-strategy-eval/mai-dual-momentum-sma200-entry/
    scorecard.json      trading-strategy-scorecard/v1
    scorecard.md        human summary
    ledger_mai-dual-momentum-sma200-entry.csv   daily equity ledger

Usage:
  python3 experiments/trading-strategy-eval/score_mai_sma200_entry.py \
      --data experiments/gold-thb-usd-causality/data \
      --out docs/reports/trading-strategy-eval
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import score_wave1 as sw

SID = "mai-dual-momentum-sma200-entry"
OUT_SUBDIR = SID


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="gold-lab data directory")
    ap.add_argument("--out", required=True,
                    help="report output dir (scorecard lands in "
                         "<out>/<strategy-id>/)")
    ap.add_argument("--start", default="2015-06-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()

    registry = sw.load_registry()
    defn = sw.strategy_def(registry, SID)
    if defn.get("status") == "dead":
        raise SystemExit(f"{SID} is status=dead — not scored")

    outdir = Path(a.out) / OUT_SUBDIR
    outdir.mkdir(parents=True, exist_ok=True)

    def write_ledgers(led, slug):
        led.to_csv(outdir / f"ledger_{slug}.csv", index=False)

    metrics, sens = sw.evaluate_mai(
        a.data, start=a.start, end=a.end, write_ledgers=write_ledgers,
        entry_sma_gate=True)
    metrics["sensitivities"] = sens
    metrics["entry_sma_gate"] = True
    metrics["oos_ledger_tag"] = (defn.get("oos_ledger") or {}).get("tag")

    # Same-window canonical comparison: the honest "does the gate help?"
    # control — identical engine, identical window, gate off.
    canon_metrics, _ = sw.evaluate_mai(
        a.data, start=a.start, end=a.end, write_ledgers=None,
        entry_sma_gate=False)
    canon_sens = dict(canon_metrics)
    canon_sens.pop("sensitivities", None)
    canon_sens["label"] = ("canonical-rule-same-window "
                           "(mai-dual-momentum, no entry gate)")
    metrics["sensitivities"].append(canon_sens)

    hstart, hend = sw.holdout_fields(defn)
    window_end = (metrics.get("window") or [None, None])[1]

    scorecard = {
        "schema_version": "trading-strategy-scorecard/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "card": "edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99",
        "strategy_id": SID,
        "definition_hash": sw.def_hash(defn),
        "registered": defn.get("registered"),
        "data": {
            "path": ("experiments/gold-thb-usd-causality/data "
                     "(mai.csv + usd_thb.csv; gitignored lab data)"),
            "end": window_end,
            "notes": [
                "Scored by score_wave1.evaluate_mai(entry_sma_gate=True) "
                "— the same engine as the canonical "
                "mai-dual-momentum scorecard; no rule re-implementation.",
                "Variant discovered 2026-12-15 during "
                "edge-exhaust-mai-dual-mom (OPS-2536): an external "
                "re-implementation added px>=sma200 at entry; the live "
                "rule and research/set_backtest.py D_dual_mom have NO "
                "entry SMA gate (50/54 canonical entries below sma200).",
                "On the 2026-12-14 data cut the gated variant measured "
                "+97.32%/Sharpe 0.76/maxDD -15.2% on 5 round-trips "
                "(docs/reports/edge-exhaust/mai-dual-mom-2026-12-15.json "
                "reproduction.wrong_variant_entry_px_ge_sma); this "
                "scorecard re-scores on the latest data.",
                "Post-hoc selection caveat: the gate was chosen because "
                "it won on this same window — in-sample numbers are "
                "hypothesis-generating only; the oos-sma200entry forward "
                "ledger (set-paper-trade job, from 2026-12-19) is the "
                "honest arbiter.",
            ],
        },
        "strategies": [{
            "id": defn["id"],
            "name": defn["name"],
            "wave": defn.get("wave"),
            "horizon": defn["primary_horizon"],
            "status": defn["status"],
            "registered": defn.get("registered"),
            "holdout_start": hstart,
            "holdout_end": hend,
            "definition_hash": sw.def_hash(defn),
            "exact_rules": defn.get("exact_rules"),
            "oos_ledger": defn.get("oos_ledger"),
            "evidence": metrics,
            "verdict": {
                "state": "incubate",
                "reasons": [
                    f"total return {metrics.get('total_ret_pct'):+.1f}% "
                    f"vs benchmark "
                    f"{metrics['benchmark'].get('total_ret_pct'):+.1f}% "
                    f"over the tested window",
                    f"Sharpe {metrics.get('sharpe'):.2f} under the "
                    f"baseline daily close-to-close engine",
                    f"only {metrics.get('n_roundtrips')} round-trips — "
                    f"far less statistically meaningful than the "
                    f"canonical rule's 54; would fail deflated-Sharpe "
                    f"at any plausible trial count",
                    "entry gate selected on the same window it is "
                    "scored on (post-hoc variant) — forward OOS ledger "
                    "tag oos-sma200entry is the deciding evidence",
                ],
                "caveats": [
                    defn["universe"]["execution_caveat"],
                    "Parent proxy verdict stands: NO ADEQUATE PROXY for "
                    "MAI (docs/reports/trading-strategy-eval/"
                    "mai-proxy-2026-12-15/proxy-scorecard.json) — the "
                    "gate does not change executability.",
                    "In-sample outperformance vs canonical is "
                    "concentrated in fewer, later entries; see the "
                    "canonical-rule-same-window sensitivity for the "
                    "head-to-head on identical data.",
                ],
            },
            "verification": {
                "state": "insample-only",
                "reasons": [
                    "the px>=sma200 entry gate was selected on the same "
                    "2015-06->data-end window it is scored on (post-hoc "
                    "variant of an already in-sample-evaluated rule); "
                    "registry freeze 2026-12-19 post-dates the window "
                    "but does not create OOS separation",
                    "no frozen holdout declared; forward ledger "
                    "oos-sma200entry accumulates from 2026-12-19 via "
                    "the set-paper-trade job",
                ],
            },
        }],
    }
    sw.validate_scorecard(scorecard)

    (outdir / "scorecard.json").write_text(
        json.dumps(scorecard, indent=1) + "\n")

    ev = metrics
    md = [
        f"# {defn['name']} — scorecard",
        "",
        f"Card: `edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99` · "
        f"strategy `{SID}` · parent variant of `mai-dual-momentum` · "
        f"registered {defn.get('registered')} · "
        f"generated {scorecard['generated_at']}",
        "",
        "Variant of the canonical MAI dual-momentum rule with an added "
        "entry gate `px >= SMA200`. Registered as a SEPARATE candidate "
        "— the live rule has no entry SMA gate and is unchanged "
        "(`set_paper_trade.py --entry-sma-gate` is opt-in, default off).",
        "",
        "## Evidence",
        "",
        f"- window: {ev['window'][0]} → {ev['window'][1]} "
        f"({ev.get('years')}y)",
        f"- total return: **{ev.get('total_ret_pct')}%** vs benchmark "
        f"{ev['benchmark'].get('total_ret_pct')}% "
        f"(excess {ev.get('excess_total_vs_benchmark_pct')}pp)",
        f"- CAGR {ev.get('cagr_pct')}% · Sharpe {ev.get('sharpe')} · "
        f"maxDD {ev.get('maxdd_pct')}% · exposure {ev.get('exposure_pct')}%",
        f"- trades: {ev.get('n_trades')} BUY / {ev.get('n_roundtrips')} "
        f"round-trips · win {ev.get('win_rate_pct')}% · mean RT "
        f"{ev.get('mean_roundtrip_pct')}%",
        f"- cost {ev.get('cost_model')} · fill: {ev.get('fill_convention')}",
        f"- final pos: {ev.get('final_pos')}",
        "",
        "## Sensitivities",
        "",
        "| variant | window | return | Sharpe | maxDD | RT |",
        "|---|---|---|---|---|---|",
    ]
    for s in ev.get("sensitivities", []):
        md.append(
            f"| {s.get('label', 'trailing-10y')} | "
            f"{s['window'][0]} → {s['window'][1]} | "
            f"{s.get('total_ret_pct')}% | {s.get('sharpe')} | "
            f"{s.get('maxdd_pct')}% | {s.get('n_roundtrips', '-')} |")
    md += [
        "",
        "## Verdict",
        "",
        f"**{scorecard['strategies'][0]['verdict']['state']}** — "
        + "; ".join(scorecard["strategies"][0]["verdict"]["reasons"]),
        "",
        "Verification: **insample-only** — post-hoc gate selection on "
        "the scored window; the `oos-sma200entry` forward ledger "
        "(set-paper-trade job, from 2026-12-19) is the arbiter.",
        "",
        "Machine-readable: `scorecard.json` · ledger: "
        "`ledger_mai-dual-momentum-sma200-entry.csv`",
        "",
        "Reproduce (needs gitignored lab data — copy `mai.csv` + "
        "`usd_thb.csv` from the tony-dell exec checkout "
        "`~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`):",
        "",
        "```bash",
        "python3 experiments/trading-strategy-eval/score_mai_sma200_entry.py \\",
        "    --data experiments/gold-thb-usd-causality/data \\",
        "    --out docs/reports/trading-strategy-eval",
        "```",
        "",
    ]
    (outdir / "scorecard.md").write_text("\n".join(md))

    print(json.dumps({
        "scorecard": str(outdir / "scorecard.json"),
        "window": ev["window"],
        "total_ret_pct": ev.get("total_ret_pct"),
        "sharpe": ev.get("sharpe"),
        "maxdd_pct": ev.get("maxdd_pct"),
        "n_roundtrips": ev.get("n_roundtrips"),
        "canonical_same_window": {
            "total_ret_pct": canon_metrics.get("total_ret_pct"),
            "sharpe": canon_metrics.get("sharpe"),
            "maxdd_pct": canon_metrics.get("maxdd_pct"),
            "n_roundtrips": canon_metrics.get("n_roundtrips"),
        },
    }, indent=2))


if __name__ == "__main__":
    main()
