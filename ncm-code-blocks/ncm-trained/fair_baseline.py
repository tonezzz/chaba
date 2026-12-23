#!/usr/bin/env python3
"""Pre-registered fair baseline for the composition lane.

Replaces ONLY the glue arm with one pinned OpenRouter model. Everything else
is reused from packet-composition/: task list, seeds, recorded JevOS choices,
lane model/tokens, strict contract, parser, scorer, replay. Resumable and
cap-enforcing. The API key is read from OPENROUTER_API_KEY and is never
written to source, packet files, logs or stdout.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

import composition_lane as cl  # noqa: E402
import bestofk as b  # noqa: E402

PACKET = ROOT / "packet-fair-baseline"
REF = ROOT / "packet-composition"
MODEL = "anthropic/claude-sonnet-4.5"
CAP_USD = 2.0
RATES = {"input": 3.0, "output": 15.0}  # USD per 1M tokens (registered estimate)
API = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"
MAX_CALLS = 36 * 3 * 2
HEADERS = {
    "Content-Type": "application/json",
    "HTTP-Referer": "https://github.com/tony-projects/ncm-code-blocks",
    "X-Title": "OPS-1325 composition-lane fair baseline",
}
STRICT_SUFFIX = (" CRITICAL: 'produces' MUST be a non-empty list of "
                 "artifact-kind tokens; all 7 keys required.")


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def auth_headers(key):
    h = dict(HEADERS)
    h["Authorization"] = "Bearer " + key
    return h


def model_available(key):
    """Free pre-flight check; no inference and no billed tokens."""
    req = urllib.request.Request(MODELS_URL, headers=auth_headers(key))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
    except Exception as e:
        print(f"preflight error: {type(e).__name__}", flush=True)
        return False, 0
    ids = {m.get("id") for m in d.get("data", [])}
    return MODEL in ids, len(ids)


def glue_call(block, seed, strict, key):
    prompt = b.GLUE_PROMPT.format(block=block)
    if strict:
        prompt += STRICT_SUFFIX
    payload = {"model": MODEL,
               "messages": [{"role": "user", "content": prompt}],
               "temperature": 0, "max_tokens": 160}
    req = urllib.request.Request(
        API, data=canon(payload).encode("utf-8"), headers=auth_headers(key))
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            resp = json.load(r)
    except urllib.error.HTTPError as e:
        return {"output": "", "error": "http_" + str(e.code),
                "tokens_in": 0, "tokens_out": 0, "cost": 0.0}
    except Exception as e:
        return {"output": "", "error": type(e).__name__,
                "tokens_in": 0, "tokens_out": 0, "cost": 0.0}
    out = ((resp.get("choices") or [{}])[0].get("message") or {}).get(
        "content", "") or ""
    usage = resp.get("usage") or {}
    ti = int(usage.get("prompt_tokens") or 0)
    to = int(usage.get("completion_tokens") or 0)
    cost = round((ti * RATES["input"] + to * RATES["output"]) / 1_000_000, 6)
    return {"output": out, "tokens_in": ti, "tokens_out": to,
            "cost": cost, "generation_id": resp.get("id")}


def main():
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        print("abort: OPENROUTER_API_KEY not set", flush=True)
        return 2
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "artifacts").mkdir(exist_ok=True)
    (PACKET / "packs").mkdir(exist_ok=True)

    ref_live = json.loads((REF / "live.json").read_text(encoding="utf-8"))
    ref_res = json.loads((REF / "results.json").read_text(encoding="utf-8"))
    tasks = [tuple(t) for t in json.loads(
        (REF / "manifest.json").read_text(encoding="utf-8"))["tasks"]]
    seeds = [s for s, _ in ref_live["reps"]]

    ok, n_models = model_available(key)
    print(f"preflight: model={MODEL} available={ok} catalog={n_models}",
          flush=True)
    if not ok:
        (PACKET / "abort.json").write_text(canon({
            "reason": "pinned model not in OpenRouter catalog",
            "model": MODEL, "paid_calls": 0, "cost_usd": 0.0}) + "\n",
            encoding="utf-8")
        return 2

    live_path = PACKET / "live.json"
    if live_path.exists():
        live = json.loads(live_path.read_text(encoding="utf-8"))
        print(f"[resume] {len(live['glue'])}/{len(tasks)*len(seeds)} cells "
              f"recorded, cost=${live['usage']['cost_usd']:.4f}", flush=True)
    else:
        live = {"corpus_id": "ncm-fair-baseline-live-v1",
                "code_revision_reference": ref_live["code_revision"],
                "model": MODEL, "seeds": seeds, "reps": ref_live["reps"],
                "jev": {}, "glue": {}, "calls": 0,
                "usage": {"tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0},
                "seconds": 0.0}

    # Reuse recorded JevOS choices bit-for-bit; no new JevOS calls.
    for task, _base in tasks:
        for seed in seeds:
            k = f"{task}|{seed}"
            live["jev"][k] = ref_live["jev"][k]

    t0 = time.time()
    for task, base in tasks:
        for seed in seeds:
            k = f"{task}|{seed}"
            if k in live["glue"] and live["glue"][k]:
                continue
            block = live["jev"][k].get("winner") or base
            attempts = []
            for attempt in range(cl.MAX_GLUE_TRIES):
                if live["calls"] >= MAX_CALLS:
                    print("stop: call ceiling reached", flush=True)
                    break
                if live["usage"]["cost_usd"] >= CAP_USD:
                    print("stop: spend cap reached", flush=True)
                    break
                rec = glue_call(block, seed, strict=(attempt > 0), key=key)
                live["calls"] += 1
                live["usage"]["tokens_in"] += rec["tokens_in"]
                live["usage"]["tokens_out"] += rec["tokens_out"]
                live["usage"]["cost_usd"] = round(
                    live["usage"]["cost_usd"] + rec["cost"], 6)
                attempts.append(rec)
                if cl.parse_strict(rec.get("output", "")):
                    break
            if not attempts:
                break
            live["glue"][k] = attempts
            live["seconds"] = round(time.time() - t0, 1)
            live_path.write_text(canon(live) + "\n", encoding="utf-8")
            print(f"{k}: tries={len(attempts)} "
                  f"contract={bool(cl.parse_strict(attempts[-1]['output']))} "
                  f"cost=${live['usage']['cost_usd']:.4f}", flush=True)
        if live["calls"] >= MAX_CALLS or live["usage"]["cost_usd"] >= CAP_USD:
            break

    live["seconds"] = round(time.time() - t0, 1)
    live_path.write_text(canon(live) + "\n", encoding="utf-8")

    model, names, role_i, reps = cl.load_model()
    rows = cl.build_rows(tasks, live, model, names, role_i, reps, True, PACKET)
    rows2 = cl.build_rows(tasks, live, model, names, role_i, reps, False, PACKET)
    mism = 0
    for r1, r2 in zip(rows, rows2):
        for k_ in ("task_id", "seed", "block", "jev_status", "contract_ok",
                   "attempts", "lane", "glue", "verdict"):
            if r1.get(k_) != r2.get(k_):
                mism += 1
    replay = {"ok": mism == 0, "rows": len(rows), "mismatches": mism,
              "providers_called": 0}
    (PACKET / "replay-check.json").write_text(
        canon(replay) + "\n", encoding="utf-8")

    per_rep = []
    for seed, _rep in live["reps"]:
        sub = [r for r in rows if r["seed"] == seed]
        lp = sum(r["lane"]["pass"] for r in sub) / len(sub)
        gp = sum(r["glue"]["pass"] for r in sub) / len(sub)
        per_rep.append({"seed": seed, "n": len(sub),
                        "lane": round(lp, 4), "glue": round(gp, 4),
                        "advantage": round(lp - gp, 4)})
    adv = sorted(r["advantage"] for r in per_rep)[len(per_rep) // 2]
    cov = sum(r["jev_status"] == "ok" for r in rows) / len(rows)
    contract = sum(r["contract_ok"] for r in rows) / len(rows)
    frontier_pass = sum(r["glue"]["pass"] for r in rows) / len(rows)
    guard = sum(bool(r["lane"]["guard"]) or bool(r["glue"]["guard"])
                for r in rows)
    lane_match = all(
        abs(p["lane"] - q["lane"]) < 1e-9
        for p, q in zip(per_rep, ref_res["per_rep"]))

    gates = {
        "primary_advantage": bool(adv >= 0.10),
        "secondary_contract": bool(contract >= 0.90),
        "tertiary_non_degenerate": bool(frontier_pass >= 0.30),
        "guardrail": bool(guard == 0),
        "coverage": bool(cov >= 0.90),
        "replay": bool(replay["ok"]),
        "lane_reproduction": bool(lane_match),
        "spend": bool(live["usage"]["cost_usd"] <= CAP_USD),
        "complete": bool(len(live["glue"]) == len(tasks) * len(seeds)),
    }
    if not gates["complete"]:
        decision = "incomplete run; no gate claim — resume with the same key"
    elif not all(gates.values()):
        if not gates["primary_advantage"]:
            decision = "advantage does not survive a frontier baseline; retire lane for promotion"
        elif not (gates["secondary_contract"] and gates["tertiary_non_degenerate"]):
            decision = "inconclusive: baseline degenerate; claim neither side"
        else:
            decision = "gate failure; see results.json; no promotion claim"
    else:
        decision = ("advantage survives a frontier baseline; report to board "
                    "for Tony's P3 decision, still no adoption")

    result = {"experiment": "composition-lane-fair-baseline", "card": "OPS-1325",
              "status": "run", "model": MODEL, "spend_cap_usd": CAP_USD,
              "cost_rates_usd_per_1m": RATES, "tasks": len(tasks),
              "reps": len(seeds), "seeds": seeds, "per_rep": per_rep,
              "median_advantage": adv, "frontier_pass_rate": round(frontier_pass, 4),
              "coverage": round(cov, 4), "contract_rate": round(contract, 4),
              "guard": guard, "replay": replay, "lane_reproduction": lane_match,
              "calls": live["calls"], "usage": live["usage"],
              "paid_spend_usd": live["usage"]["cost_usd"],
              "provider_seconds": live["seconds"], "gates": gates,
              "decision": decision,
              "note": "only the glue arm changed; all other protocol frozen "
                      "from packet-composition"}
    (PACKET / "results.json").write_text(
        canon(result) + "\n", encoding="utf-8")
    (PACKET / "manifest.json").write_text(canon({
        "tasks": tasks, "seeds": seeds,
        "pins": {"choice": "jevos-v5/idc03 (reused, no new calls)",
                 "glue": MODEL + "/OpenRouter",
                 "lane_model": "runs/rolecond/model.pt"},
        "code_revision_reference": ref_live["code_revision"],
        "model": MODEL, "spend_cap_usd": CAP_USD, "rates": RATES}) + "\n",
        encoding="utf-8")
    lines = ["# Fair baseline for the composition lane", "",
             f"- model: {MODEL}; cap ${CAP_USD:.2f}; calls {live['calls']}; "
             f"cost ${live['usage']['cost_usd']:.4f}", "",
             "| rep | lane | frontier glue | advantage |",
             "| --- | --- | --- | --- |"]
    for r in per_rep:
        lines.append(f"| {r['seed']} | {r['lane']} | {r['glue']} | "
                     f"{r['advantage']} |")
    lines += ["", f"- median advantage {adv} (floor 0.10)",
              f"- frontier pass rate {frontier_pass:.4f} (floor 0.30)",
              f"- contract rate {contract:.4f} (floor 0.90)",
              f"- coverage {cov:.4f} (floor 0.90); guard {guard}",
              f"- replay ok={replay['ok']} ({replay['mismatches']} mismatches, "
              f"{replay['providers_called']} provider calls)",
              f"- lane reproduction {lane_match}; gates {gates}",
              f"- decision: {decision}", ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"fair baseline: median={adv} frontier={frontier_pass:.4f} "
          f"cost=${live['usage']['cost_usd']:.4f} gates={gates}", flush=True)
    print(f"decision: {decision}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
