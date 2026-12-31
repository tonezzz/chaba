#!/usr/bin/env python3
"""vi-observer.py — failure attribution + skill extraction over vi-eval
results (DEV-2430 slice 4, observer role).

Reads the newest vi-eval-*.json, extracts per-strategy outcome facts,
and asks a stronger local model (qwen3:14b preferred, hermes3:8b
fallback) for STRUCTURED failure attribution: which hypotheses failed,
why (mechanistically — not restating numbers), and what reusable
lesson each failure teaches. Output lands in
docs/reports/vi-eval-skills/<date>.md — which vi-variant-gen.py feeds
back to the generator as negative examples, closing the loop:
  generate -> evaluate -> attribute -> avoid-repeating -> generate.

Discipline:
  * the observer is given NUMBERS ONLY — it cannot inflate results,
    because it never writes them; the harness owns all measurement
  * attributions are hypotheses about mechanisms, labeled as such
  * nothing here promotes a strategy — gates live in the harness

Usage:
    vi-observer.py                  # analyze newest report
    vi-observer.py --dry-run        # print prompt, no LLM call
    vi-observer.py --model qwen3:14b
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILL_DIR = ROOT / "docs" / "reports" / "vi-eval-skills"
OLLAMA = "http://100.75.102.88:11434/v1/chat/completions"

PROMPT = """You are a skeptical senior quant reviewer. Below are the
evaluation outcomes of stock-ranking strategies on the Thai SET
universe (~80 liquid names, quarterly rebalancing, point-in-time
fundamentals, net of {cost_pct}% round-trip cost). Each strategy shows:
12m Spearman IC, net excess CAGR vs equal-weight universe, bootstrap
CI, DSR (multiple-testing-corrected Sharpe significance; <0.95 =
not significant), and the strategy's hypothesis if generated.

RESULTS:
{results}

The random-control baseline: IC {rc_ic:.3f}, excess {rc_ex:+.1%}.
Anything not clearly above it is indistinguishable from luck.

Write a structured review in markdown with EXACTLY these sections:

## Failure attributions
For each clearly-failing strategy (excess <= random control or CI
mostly negative): ONE bullet with the mechanistic why — what economic
or statistical mechanism plausibly explains the failure (e.g. factor
crowding, regime dependence, measurement artifact, small-sample
noise). Label speculation as speculation.

## What did NOT work (negative knowledge)
Concise rules of thumb: which metric families/combinations showed no
edge here, so future variants should not repeat them.

## Survivors and open questions
Strategies above baseline — what must still be verified before
trusting them (never declare victory; list the missing evidence).

## Suggested next hypotheses
2-3 genuinely different angles worth testing next, with one-line
mechanistic motivation each.

Keep it under 400 words. No hype. Numbers only when they matter."""


def load_latest() -> dict | None:
    files = sorted((ROOT / "docs" / "reports").glob("vi-eval-2*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _cost_key(payload: dict) -> str:
    bc = payload.get("base_cost")
    return f"{bc:.4f}" if isinstance(bc, (int, float)) else "0.0015"


def results_text(payload: dict) -> str:
    lines = []
    for r in payload.get("results") or []:
        h12 = (r.get("horizons") or {}).get("12") or {}
        net = ((r.get("portfolio_sim") or {}).get("net") or {}).get(
            _cost_key(payload)) or {}
        ci = (r.get("stats") or {}).get("boot_excess_ci") or {}
        dsr = ((r.get("stats") or {}).get("sharpe") or {}).get("dsr")
        icv, exv = h12.get("ic_mean"), net.get("excess")
        line = (f"- {r['id']}: "
                f"IC12={round(icv, 3) if icv is not None else '?'} "
                f"excess={round(exv, 3) if exv is not None else '?'}")
        if ci:
            line += f" CI[{ci.get('p5'):.1%},{ci.get('p95'):.1%}]"
        if dsr is not None:
            line += f" DSR={dsr:.2f}"
        desc = r.get("desc") or ""
        if desc.startswith("GEN:"):
            line += f"\n  hypothesis: {desc[4:].strip()}"
        lines.append(line)
    return "\n".join(lines)


def llm(model: str, prompt: str) -> str | None:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4, "max_tokens": 1200,
    }).encode()
    try:
        req = urllib.request.Request(
            OLLAMA, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.load(r)
        return (d.get("choices") or [{}])[0].get(
            "message", {}).get("content")
    except Exception as e:  # noqa: BLE001
        print(f"llm fail: {e}", file=sys.stderr)
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", default="qwen3:14b")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    payload = load_latest()
    if not payload:
        print("no vi-eval report found", file=sys.stderr)
        return 1
    rc = next((r for r in payload.get("results") or []
               if r["id"] == "random-control"), {})
    rc_ic = ((rc.get("horizons") or {}).get("12") or {}).get("ic_mean") or 0
    rc_ex = (((rc.get("portfolio_sim") or {}).get("net") or {})
             .get(_cost_key(payload)) or {}).get("excess") or 0
    bc = payload.get("base_cost")
    cost_pct = (f"{bc * 100:.2f}"
                if isinstance(bc, (int, float)) else "0.15")
    prompt = PROMPT.format(results=results_text(payload),
                           rc_ic=rc_ic, rc_ex=rc_ex, cost_pct=cost_pct)
    if args.dry_run:
        print(prompt)
        return 0
    text = None
    for model in [args.model, "hermes3:8b"]:
        print(f"observer pass via {model}...", flush=True)
        text = llm(model, prompt)
        if text:
            break
    if not text:
        print("observer LLM failed on all models", file=sys.stderr)
        return 1
    SKILL_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = SKILL_DIR / f"{stamp}-observer.md"
    header = (f"# vi-eval observer pass — {stamp}\n\n"
              f"source report: {payload.get('generated_at', '?')[:16]}, "
              f"model: {args.model}. Attributions are mechanistic "
              f"hypotheses, not measurements — the harness owns all "
              f"numbers.\n\n")
    path.write_text(header + text.strip() + "\n")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
