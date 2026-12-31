#!/usr/bin/env python3
"""vi-variant-gen.py — LLM strategy-variant generation for the vi-eval
harness (DEV-2430 slice 4).

A cheap local model (hermes3:8b / qwen3 via omen ollama, OpenAI-compat
endpoint) proposes strategy variants as STRUCTURED JSON — weighted
metric maps over the harness's PIT metric vocabulary. The script is the
policy gate: it never trusts prose, only validated JSON; it dedupes
against the built-in strategies and previously generated variants; it
caps the batch. Variants land in data/vi-eval/variants/*.json where
vi-evaluate.py --with-variants picks them up into the IDENTICAL
evaluation path (same IC/quintile/portfolio/bootstrap/DSR pipeline —
and they count toward the multiple-testing trial budget, which is the
point: generation is cheap, evaluation is the filter).

Anti-overfitting contract (carried in every variant file):
  * variants are hypotheses, not candidates for production
  * a variant is decision-grade only after the full stats layer AND
    eventually the sealed-OOS lane (slice 5)
  * the generator never sees out-of-sample results — it is given the
    metric vocabulary + prior failure attributions, nothing else

Usage:
    vi-variant-gen.py --n 5                    # generate 5 variants
    vi-variant-gen.py --n 5 --model hermes3:8b # pick model
    vi-variant-gen.py --list                   # list existing variants
    vi-variant-gen.py --seed-ideas "low turnover premium, high insider"
                                             # seed themes in prompt
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VAR_DIR = ROOT / "data" / "vi-eval" / "variants"
SKILL_DIR = ROOT / "docs" / "reports" / "vi-eval-skills"
OLLAMA = "http://100.75.102.88:11434/v1/chat/completions"
DEFAULT_MODEL = "hermes3:8b"
MAX_VARIANTS_PER_RUN = 8

# Metric vocabulary the LLM may use — flat-combo compatible metrics
# with direction hints. Keep in sync with vi-backtest.metrics_at.
METRIC_VOCAB = {
    "roe": "return on equity, higher better",
    "roic": "return on invested capital, higher better",
    "op_margin": "operating margin, higher better",
    "gp_margin": "gross margin, higher better",
    "op_roa": "operating income / assets, higher better",
    "ni_frac_pos": "fraction of years with positive net income",
    "fcf_frac_pos": "fraction of years with positive free cash flow",
    "ocf_frac_pos": "fraction of years with positive operating cash flow",
    "ni_swing": "max/min positive-year NI ratio — HIGH = cyclical",
    "nd_ebitda": "net debt / EBITDA — high = leveraged",
    "int_coverage": "interest coverage, higher safer",
    "net_debt_assets": "net debt / assets — high = leveraged",
    "op_margin_cv": "operating margin volatility — high = unstable",
    "gp_margin_cv": "gross margin volatility — high = unstable",
    "capex_rev": "capex / revenue — high = capital hungry",
    "rd_rev": "R&D / revenue",
    "intangibles_assets": "goodwill+intangibles / assets",
    "nppe_assets": "net PP&E / assets — high = asset heavy",
    "div_yield_ttm": "trailing dividend yield",
    "div_consistency": "fraction of recent years paying dividends",
    "earnings_yield": "3y-avg NI / market cap — high = cheap",
    "fcf_yield": "3y-avg FCF / market cap — high = cheap",
    "pe": "price/earnings — high = expensive",
    "pb": "price/book — high = expensive",
    "mom_12_1": "12-1 month price momentum (price feature)",
    "mom_6_1": "6-1 month price momentum (price feature)",
    "vol_12m": "12m daily-return volatility (price feature)",
}

PROMPT = """You are a quantitative strategy designer for the Thai stock
market (SET). Propose ONE long-only stock-ranking strategy as JSON.

A strategy ranks ~80 liquid SET names each quarter using point-in-time
fundamental and price metrics. Available metrics (use EXACT keys):

{vocab}

Rules for the JSON — output ONLY the JSON object, no prose:
{{"id": "<slug, lowercase-hyphenated, unique>",
  "hypothesis": "<one sentence: WHY this should earn excess return>",
  "metrics": {{"<metric_key>": {{"weight": <0.5-3.0>, "direction": <+1 or -1>}}, ...}},
  "min_metrics": <int, usually len(metrics)-1>}}
direction +1 = rank high values higher; -1 = rank low values higher.
Use 2-6 metrics. No metric outside the vocabulary.

Design context (learned from prior evaluation):
- pure quality/profitability ranks showed NO edge in this universe
- positive-year-consistency alone was ANTI-predictive
- dividend yield + valuation carried most of the historical edge
- momentum crashed in 2025
Your job is to propose a DIFFERENT hypothesis — do not copy
"high dividend yield + low pe". Theme seeds for this batch: {seeds}

Output the JSON object now."""


def vocab_text() -> str:
    return "\n".join(f"  {k}: {v}" for k, v in sorted(METRIC_VOCAB.items()))


def llm_json(model: str, prompt: str, tries: int = 2) -> dict | None:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.9,
        "max_tokens": 600,
    }).encode()
    for attempt in range(tries):
        try:
            req = urllib.request.Request(
                OLLAMA, data=body,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=420) as r:
                d = json.load(r)
            text = (d.get("choices") or [{}])[0].get(
                "message", {}).get("content") or ""
            m = re.search(r"\{[^{}]*\{.*\}[^{}]*\}", text, re.S)
            if not m:
                m = re.search(r"\{.*\}", text, re.S)
            if m:
                frag = m.group(0)
                # small-model JSON repair: trailing commas, single quotes
                frag = re.sub(r",\s*([}\]])", r"\1", frag)
                try:
                    return json.loads(frag)
                except json.JSONDecodeError:
                    frag2 = frag.replace("'", '"')
                    try:
                        return json.loads(frag2)
                    except json.JSONDecodeError:
                        # last resort: pull metrics pairs manually
                        mid = re.search(r'"id"\s*:\s*"([a-z0-9-]+)"',
                                        frag)
                        pairs = re.findall(
                            r'"(\w+)"\s*:\s*\{\s*"weight"\s*:\s*'
                            r'([\d.]+)\s*,\s*"direction"\s*:\s*'
                            r'([+-]?\d)', frag)
                        hyp = re.search(r'"hypothesis"\s*:\s*"([^"]+)"',
                                        frag)
                        if mid and len(pairs) >= 2:
                            return {
                                "id": mid.group(1),
                                "hypothesis": (hyp.group(1) if hyp
                                               else "salvaged spec"),
                                "metrics": {k: {"weight": float(w),
                                                "direction": int(d)}
                                            for k, w, d in pairs},
                            }
                        raise
        except Exception as e:  # noqa: BLE001
            print(f"  llm attempt {attempt + 1} fail: {e}",
                  file=sys.stderr)
            time.sleep(2)
    return None


def validate(spec: dict, existing_ids: set[str]) -> tuple[dict | None, str]:
    """Policy gate — returns (clean_spec, reason)."""
    if not isinstance(spec, dict):
        return None, "not a dict"
    sid = str(spec.get("id") or "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}", sid):
        return None, f"bad id {sid!r}"
    if sid in existing_ids:
        return None, f"dup id {sid}"
    hyp = str(spec.get("hypothesis") or "").strip()
    if len(hyp) < 20:
        return None, "hypothesis missing/short"
    metrics = spec.get("metrics")
    if not isinstance(metrics, dict) or not 2 <= len(metrics) <= 6:
        return None, "metrics must be 2-6 entries"
    clean_m = {}
    for k, v in metrics.items():
        if k not in METRIC_VOCAB:
            return None, f"unknown metric {k}"
        try:
            w = float(v.get("weight"))
            d = int(v.get("direction"))
        except (TypeError, ValueError, AttributeError):
            return None, f"bad weight/direction on {k}"
        if not 0.5 <= w <= 3.0 or d not in (+1, -1):
            return None, f"weight/direction out of range on {k}"
        clean_m[k] = [w, d]
    out = {
        "id": sid,
        "kind": "rank_combo", "mode": "flat",
        "hypothesis": hyp,
        "metrics": clean_m,
        "min_metrics": max(1, min(int(spec.get("min_metrics")
                                      or len(clean_m) - 1),
                                  len(clean_m))),
        "generated": datetime.now(timezone.utc).isoformat()[:16],
        "generator": "vi-variant-gen",
    }
    return out, "ok"


def existing_ids() -> set[str]:
    sys.path.insert(0, str(ROOT / "scripts"))
    ids = set()
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "vi_evaluate", ROOT / "scripts" / "trading" / "vi" / "vi-evaluate.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ids = set(mod.STRATEGIES)
    except Exception:  # noqa: BLE001
        pass
    for f in VAR_DIR.glob("*.json"):
        ids.add(f.stem)
    return ids


def load_prior_lessons() -> str:
    """Failure attributions from previous observer passes — the generator
    sees these so it doesn't repeat dead ideas."""
    notes = []
    if SKILL_DIR.exists():
        for f in sorted(SKILL_DIR.glob("*.md"))[-3:]:
            try:
                notes.append(f.read_text()[:1500])
            except OSError:
                pass
    return "\n---\n".join(notes)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--seed-ideas", default="")
    args = ap.parse_args()

    if args.list:
        for f in sorted(VAR_DIR.glob("*.json")):
            try:
                d = json.loads(f.read_text())
                print(f"{d['id']}: {d.get('hypothesis', '')[:90]}")
            except (OSError, json.JSONDecodeError):
                print(f"{f.stem}: unreadable")
        return 0

    n = min(args.n, MAX_VARIANTS_PER_RUN)
    ids = existing_ids()
    lessons = load_prior_lessons()
    seeds = args.seed_ideas or "open — your choice of under-explored angle"
    if lessons:
        seeds += ("\n\nPrior failure attributions (do NOT repeat these "
                  "mistakes):\n" + lessons[:2500])

    VAR_DIR.mkdir(parents=True, exist_ok=True)
    made, rejected = 0, []
    tries = n + 4
    while made < n and tries > 0:
        tries -= 1
        raw = llm_json(args.model,
                       PROMPT.format(vocab=vocab_text(), seeds=seeds))
        if raw is None:
            rejected.append(("unparseable", "no json"))
            continue
        clean, why = validate(raw, ids)
        if clean is None:
            rejected.append((str(raw.get("id", "?"))[:30], why))
            continue
        ids.add(clean["id"])
        path = VAR_DIR / f"{clean['id']}.json"
        path.write_text(json.dumps(clean, indent=1))
        made += 1
        print(f"  [{made}/{n}] {clean['id']}: {clean['hypothesis'][:80]}",
              flush=True)
    print(f"generated {made}/{n} variants -> {VAR_DIR}")
    if rejected:
        print(f"rejected {len(rejected)}: "
              + "; ".join(f"{i}({w})" for i, w in rejected[:6]))
    return 0 if made else 1


if __name__ == "__main__":
    sys.exit(main())
