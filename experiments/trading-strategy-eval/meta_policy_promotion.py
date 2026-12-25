#!/usr/bin/env python3
"""meta_policy_promotion.py — PHASE 4 TRL promotion evaluator for the
meta-policy chess layer (card trading-meta-policy-chess-layer, PHASE 4:
"paper promotion: winner gets forward ledger, same TRL gates").

What this does: consumes the forward shadow books written by
meta_policy_forward.py (monthly grid) and
meta_policy_forward_daily.py (daily grid — meta-vol-target,
meta-dd-breaker, meta-cadence-dual-mom) as shadow-<rule>.nav.csv
under --forward-dir (default docs/reports/trading-strategy-eval/
meta-policy/forward/) and drives each surviving meta-policy
strategy through the
SAME TRL stage machine as every other candidate
(docs/ssot/trading-lifecycle.yml):

  stage-6 VERDICT  -> registry-apply (done once, artifacts under
                      docs/reports/trading-lifecycle/
                      trading-meta-policy-chess-layer--<strategy>/)
  stage-7 PAPER    -> this tool emits/refreshes stage-7.json carrying
                      paper_oos_days + paper_excess_vs_bench, then runs
                      scripts/trading/trl_stage.py gate. The stage-7
                      exit gate requires verdict=pass AND
                      paper_oos_days >= 63 (~one quarter of forward
                      OOS) AND the two metric paths present.
  gate advance     -> this tool emits the trl_stage.py `next` payload
                      (the LIVE promotion card) to --out. It does NOT
                      post it — LIVE promotion is always Tony's human
                      gate (trading-lifecycle.yml stage 8 entry_gate:
                      human_approval required).

Bench definition: for switching rules the honest benchmark is the
always-sector-mom12 shadow book — the control arm that accrues marks
on the same ledger, same cost convention, same calendar. Excess is
reported in percentage points of total return over the common marks
window, plus the raw stats for context.

Verdict rule (stage-7): "pass" only when paper_oos_days >= 63 AND
paper_excess_vs_bench > 0 AND marks are live (not deferred); otherwise
"marginal" (in-progress marker — stage-7 allow_verdicts is pass-only,
so marginal correctly blocks advance). A pass emits the LIVE payload;
it never promotes by itself.

Usage:
    # dry-run report (no writes)
    python3 experiments/trading-strategy-eval/meta_policy_promotion.py
    # emit/refresh stage-7 artifacts + review report
    python3 experiments/trading-strategy-eval/meta_policy_promotion.py --write
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TRL_STAGE = REPO / "scripts" / "trading" / "trl_stage.py"
REGISTRY = (REPO / "experiments" / "trading-strategy-eval"
            / "strategy-registry.json")
DEFAULT_FORWARD = (REPO / "docs" / "reports" / "trading-strategy-eval"
                   / "meta-policy" / "forward")
TRL_DIR = REPO / "docs" / "reports" / "trading-lifecycle"
DEFAULT_OUT = DEFAULT_FORWARD

META_PROGRAM_CARD = "trading-meta-policy-chess-layer"
WAVE = "meta-policy"
# strategies in the wave that are components, not tradeable books —
# they never get paper/promotion artifacts
NON_BOOK = {"meta-regime-map-v1": "frozen regime classifier — produces "
            "labels, not positions; registered as a bet per spec but "
            "has no book to shadow"}
TERMINAL = {"dead", "retire", "reject"}
BENCH_BOOK = "always-sector-mom12"     # control arm = incumbent sleeve
MIN_PAPER_DAYS = 63                    # trading-lifecycle.yml stage-7

# strategy-id -> shadow book file stem. Books are named
# shadow-<stem>.nav.csv in --forward-dir; the three daily-grid rules
# get their books from meta_policy_forward_daily.py (same dir, same
# schema) once meta_policy_daily_marks.py has produced arm marks.
SHADOW_STEM = {
    "meta-dual-momentum": "meta-dual-momentum",
    "meta-vol-target": "meta-vol-target",
    "meta-dd-breaker": "meta-dd-breaker",
    "meta-cadence-dual-mom": "meta-cadence-dual-mom",
    "meta-regime-gate-flat": "meta-regime-gate-flat",
    "meta-regime-gate-gold": "meta-regime-gate-gold",
}
DEFERRED_MARKS = {
    "meta-vol-target": "daily-grid rule — shadow book comes from "
                        "meta_policy_forward_daily.py once "
                        "meta_policy_daily_marks.py arm marks exist "
                        "(OPS-3430 scope 2)",
    "meta-cadence-dual-mom": "daily-grid rule — shadow book comes "
                             "from meta_policy_forward_daily.py once "
                             "arm marks exist; mai-proxy-ew arm is "
                             "unavailable forward",
    "meta-dd-breaker": "daily-grid rule — shadow book comes from "
                        "meta_policy_forward_daily.py once arm "
                        "marks exist (OPS-3430 scope 2)",
}


def shadow_path(fwd: Path, stem: str) -> Path:
    return fwd / f"shadow-{stem}.nav.csv"


def load_shadow(fwd: Path, stem: str) -> pd.DataFrame | None:
    p = shadow_path(fwd, stem)
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"]).sort_values("date")
    return df.drop_duplicates("date", keep="last")


def book_stats(df: pd.DataFrame | None) -> dict:
    """Forward-mark stats for one shadow book (nav starts ~1.0)."""
    if df is None or df.empty:
        return {"marks": 0}
    nav = df["nav"].astype(float)
    first, last = df["date"].iloc[0], df["date"].iloc[-1]
    ret = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    dr = nav.pct_change().dropna()
    yrs = max((last - first).days / 365.25, 1e-9)
    return {
        "marks": int(len(df)),
        "first_mark": str(first.date()),
        "last_mark": str(last.date()),
        "paper_oos_days": int((last - first).days),
        "ret_pct": round(ret * 100, 3),
        "cagr_pct": round(((1 + ret) ** (1 / yrs) - 1) * 100, 2),
        "sharpe": round(float(dr.mean() / dr.std() * (252 ** 0.5)), 3)
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": round(float((nav / nav.cummax() - 1).min()) * 100, 2),
        "total_cost_bps": round(float(df["cost_bps"].sum()), 1)
        if "cost_bps" in df else None,
    }


def stage_dir(sid: str) -> Path:
    return TRL_DIR / f"{META_PROGRAM_CARD}--{sid}"


def existing_stages(sid: str) -> dict[int, Path]:
    d = stage_dir(sid)
    out = {}
    if d.is_dir():
        for p in d.glob("stage-*.json"):
            try:
                n = int(p.stem.split("-")[1])
            except (IndexError, ValueError):
                continue
            out[n] = p
    return out


def run_trl(*argv: str) -> dict:
    """Invoke trl_stage.py; return parsed JSON stdout."""
    r = subprocess.run(
        [sys.executable, str(TRL_STAGE), *argv],
        capture_output=True, text=True, cwd=str(REPO))
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "rc": r.returncode,
                "stdout": r.stdout[-2000:], "stderr": r.stderr[-2000:]}


def emit_stage7(sid: str, st: dict, bench: dict, marks_status: str,
                 write: bool) -> tuple[Path, dict]:
    """Build the stage-7 PAPER artifact for one strategy."""
    days = st.get("paper_oos_days", 0)
    excess = None
    if st.get("marks") and bench.get("marks"):
        excess = round(st["ret_pct"] - bench["ret_pct"], 3)
    advancing = (days >= MIN_PAPER_DAYS and excess is not None
                 and excess > 0 and marks_status == "live")
    verdict = "pass" if advancing else "marginal"
    today = date.today().isoformat()
    art = {
        "schema_version": "trl-stage-artifact/v1",
        "card": META_PROGRAM_CARD,
        "strategy": sid,
        "stage": 7,
        "verdict": verdict,
        "retrofit": True,
        "metrics": {
            "paper_oos_days": days,
            "paper_excess_vs_bench": excess,
            "bench": {
                "id": BENCH_BOOK,
                "definition": "always-sector-mom12 shadow book — the "
                              "control arm on the same forward ledger, "
                              "same cost convention, same calendar; "
                              "excess in pp of total return over the "
                              "common marks window",
                **{k: bench.get(k) for k in
                   ("marks", "first_mark", "last_mark", "ret_pct",
                    "cagr_pct", "sharpe", "maxdd_pct")},
            },
            "shadow_book": st.get("shadow_file"),
            "marks_status": marks_status,
            "min_paper_days_required": MIN_PAPER_DAYS,
            "forward_runner": "experiments/trading-strategy-eval/"
                              "meta_policy_forward.py + "
                              "meta_policy_forward_daily.py",
            "install_card": "trading-meta-policy-forward-shadow-install "
                            "(OPS-3430)",
            "window": [st.get("first_mark"), st.get("last_mark")]
            if st.get("marks") else None,
            **{k: st.get(k) for k in
               ("marks", "ret_pct", "cagr_pct", "sharpe", "maxdd_pct",
                "total_cost_bps")},
            "status": ("forward OOS accumulating — not a promotion "
                       "candidate yet" if not advancing else
                       "gate metrics met — LIVE promotion card emitted "
                       "for Tony's human gate"),
        },
        "reproduce_cmd": "python3 experiments/trading-strategy-eval/"
                         "meta_policy_promotion.py --write  # refreshes "
                         "this artifact from the forward shadow books; "
                         "marks accrue via meta_policy_forward.py + "
                         "meta_policy_forward_daily.py on tony-dell "
                         "(OPS-3430)",
        "data_snapshot": {
            "window": [st.get("first_mark") or "pending",
                       st.get("last_mark") or "pending"],
            "sources": ["meta-policy/forward/shadow-*.nav.csv "
                        "(mark-only forward ledgers)"],
        },
        "cost_model_version": "flat-15bps-side",
        "created": today,
        "notes": ("PAPER stage opened by meta_policy_promotion.py under "
                  "card trading-meta-policy-chess-layer PHASE 4 'same "
                  "TRL gates'. Dir convention "
                  "trading-meta-policy-chess-layer--<strategy> because "
                  "the flat <card-id>/stage-<n>.json layout allows one "
                  "artifact per stage per card and all wave strategies "
                  "share the parent card. verdict=pass only emits the "
                  "LIVE promotion payload — promotion itself is Tony's "
                  "human gate."),
        "evidence": [
            "experiments/trading-strategy-eval/meta_policy_forward.py",
            "experiments/trading-strategy-eval/meta_policy_promotion.py",
            f"docs/reports/trading-lifecycle/{META_PROGRAM_CARD}--{sid}/"
            "stage-6.json",
        ],
    }
    d = stage_dir(sid)
    p = d / "stage-7.json"
    if write:
        d.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(art, indent=1, ensure_ascii=False) + "\n")
    return p, art


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--forward-dir", default=str(DEFAULT_FORWARD),
                    help="dir holding shadow-<rule>.nav.csv + "
                         "summary.json from meta_policy_forward.py")
    ap.add_argument("--registry", default=str(REGISTRY))
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help="review report + LIVE payloads land here")
    ap.add_argument("--write", action="store_true",
                    help="emit/refresh stage-7 artifacts under "
                         "docs/reports/trading-lifecycle/ (default: "
                         "dry-run report only)")
    a = ap.parse_args()

    fwd, out = Path(a.forward_dir), Path(a.out)
    if a.write:
        out.mkdir(parents=True, exist_ok=True)
    reg = json.loads(Path(a.registry).read_text())
    strategies = [s for s in reg.get("strategies", [])
                  if s.get("wave") == WAVE]

    bench_df = load_shadow(fwd, BENCH_BOOK)
    bench = book_stats(bench_df)

    report = {"generated_at": pd.Timestamp.now(tz="UTC").isoformat(
                  timespec="seconds"),
              "forward_dir": str(fwd), "bench_book": BENCH_BOOK,
              "bench_stats": bench, "write": bool(a.write),
              "min_paper_days": MIN_PAPER_DAYS, "strategies": {}}

    for s in strategies:
        sid = s.get("id")
        status = str(s.get("status") or "")
        entry = {"registry_status": status}
        if sid in NON_BOOK:
            entry["skipped"] = NON_BOOK[sid]
            report["strategies"][sid] = entry
            continue
        if status in TERMINAL:
            entry["skipped"] = f"terminal registry status {status} — " \
                                "stage-6 verdict already applied"
            report["strategies"][sid] = entry
            continue
        stem = SHADOW_STEM.get(sid, sid)
        df = load_shadow(fwd, stem)
        st = book_stats(df)
        sp = shadow_path(fwd, stem)
        try:
            st["shadow_file"] = str(sp.relative_to(REPO))
        except ValueError:
            st["shadow_file"] = str(sp)
        if st.get("marks"):
            marks_status = "live"
        elif sid in DEFERRED_MARKS:
            marks_status = "deferred"
            st["deferred_reason"] = DEFERRED_MARKS[sid]
        else:
            marks_status = "no-book"
        entry.update({"marks_status": marks_status, "shadow": st})

        stages = existing_stages(sid)
        entry["artifacts"] = {f"stage-{n}": str(p) for n, p in
                              sorted(stages.items())}
        if status == "candidate" and 6 not in stages:
            entry["gate"] = ("stage-6 VERDICT owed — run the in-sample "
                             "evidence through trl_stage.py "
                             "registry-apply first")
            report["strategies"][sid] = entry
            continue
        if status != "incubate-paper":
            entry["gate"] = (f"registry status {status!r} — PAPER stage "
                             "entry requires incubate-paper")
            report["strategies"][sid] = entry
            continue

        marks_label = ("live" if marks_status == "live"
                       else f"deferred ({st.get('deferred_reason', '?')})"
                       if marks_status == "deferred" else "no-book")
        p7, art7 = emit_stage7(sid, st, bench, marks_label, a.write)
        entry["stage7_artifact"] = str(p7)
        entry["stage7_verdict"] = art7["verdict"]
        # evaluate gate/next against a temp copy so dry-run works even
        # when the artifact was not persisted
        with tempfile.NamedTemporaryFile(
                "w", suffix="stage-7.json", delete=False) as tf:
            json.dump(art7, tf)
            tmp = Path(tf.name)
        try:
            gate = run_trl("gate", str(tmp))
            entry["gate"] = {"advance": gate.get("advance"),
                             "reasons": gate.get("reasons", [])[:4]}
            if gate.get("advance"):
                nxt = run_trl("next", str(tmp))
                payload_path = out / f"live-promotion-{sid}.json"
                if a.write and isinstance(nxt, dict) \
                        and nxt.get("id"):
                    payload_path.write_text(
                        json.dumps(nxt, indent=1, ensure_ascii=False)
                        + "\n")
                entry["live_payload"] = (
                    str(payload_path) if payload_path.exists()
                    else "(dry-run — payload emitted on --write)")
                entry["live_payload_preview"] = {
                    k: nxt.get(k) for k in ("id", "title", "ok", "error")
                } if isinstance(nxt, dict) else None
        finally:
            tmp.unlink()
        report["strategies"][sid] = entry

    stamp = date.today().isoformat()
    rp = out / f"promotion-review-{stamp}.json"
    mp = out / f"promotion-review-{stamp}.md"
    if a.write:
        rp.write_text(json.dumps(report, indent=1, ensure_ascii=False)
                      + "\n")
        # markdown digest
        lines = ["# meta-policy PHASE-4 promotion review",
                 f"generated {report['generated_at']} · "
                 f"bench={BENCH_BOOK} ({bench.get('marks', 0)} marks) · "
                 f"write={a.write}", ""]
        for sid, e in report["strategies"].items():
            sh = e.get("shadow") or {}
            lines.append(
                f"- **{sid}** — registry={e.get('registry_status')} "
                f"marks={e.get('marks_status')} "
                f"days={sh.get('paper_oos_days', 0)} "
                f"excess_vs_bench="
                f"{sh.get('ret_pct', 0) - bench.get('ret_pct', 0):+.2f}pp "
                f"verdict={e.get('stage7_verdict', '—')} "
                f"advance={((e.get('gate') or {}).get('advance'))}")
            if e.get("skipped"):
                lines.append(f"  - skipped: {e['skipped']}")
            if e.get("gate", {}).get("reasons"):
                lines.append(
                    f"  - gate: {'; '.join(e['gate']['reasons'])}")
        mp.write_text("\n".join(lines) + "\n")
    else:
        # dry-run: print the digest, write nothing under docs/
        for sid, e in report["strategies"].items():
            sh = e.get("shadow") or {}
            print(f"{sid}: registry={e.get('registry_status')} "
                  f"marks={e.get('marks_status')} "
                  f"days={sh.get('paper_oos_days', 0)} "
                  f"verdict={e.get('stage7_verdict', '—')} "
                  f"advance={((e.get('gate') or {}).get('advance'))}")
            if e.get("skipped"):
                print(f"  skipped: {e['skipped']}")
            if e.get("gate", {}).get("reasons"):
                print(f"  gate: {'; '.join(e['gate']['reasons'])}")
        print("\n(dry-run — pass --write to emit artifacts + report)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
