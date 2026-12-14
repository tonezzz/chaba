#!/usr/bin/env python3
"""Pre-registered normalized rescore of both glue arms from recorded outputs.

No provider calls, no credentials, no spend. The only change is a fixed,
symmetric flattening of 'needs' into tokens; score() and all other token
rules are the frozen ones from composition_lane.py.
"""
import hashlib
import json
import sys
from pathlib import Path

import os  # noqa: E402
os.environ["ATEN_CPU_CAPABILITY"] = "default"

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

import composition_lane as cl  # noqa: E402

PACKET = ROOT / "packet-rescore-normalized"
OLD = [ROOT / "packet-composition/results.json",
       ROOT / "packet-fair-baseline/results.json"]


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def flat_needs(items):
    """Fixed rule: dict -> keys, string -> itself, list -> traverse."""
    if items is None:
        return []
    if not isinstance(items, list):
        items = [items]
    out = []
    for it in items:
        if isinstance(it, dict):
            out.extend(k for k in it.keys() if k in cl.NEEDS)
        elif isinstance(it, str):
            out.append(it)
        elif isinstance(it, list):
            out.extend(flat_needs(it))
    return out


def norm_tokens(d):
    """Only L1 differs from cl.glue_tokens; L2/L3 copied verbatim."""
    L1 = sorted("need:" + x for x in flat_needs(d["needs"])
                if x in cl.NEEDS)
    L2 = sorted([f"consume:{x}" for x in d["consumes"] if x in cl.KINDS] +
                [f"produce:{x}" for x in d["produces"] if x in cl.KINDS])
    L3 = sorted((["schema:venv"] if d["venv"] else []) +
                (["schema:prep"] if d["prep"] else []) +
                (["schema:run"] if d["run"] else []) +
                [f"timeout:{d['timeout'] if d['timeout'] in ('short','medium','long') else 'short'}"])
    return {"L1": L1, "L2": L2, "L3": L3}


def score_all(model, names, role_i, reps, tasks, seeds, lives):
    """lives: {'local': live, 'frontier': live}; returns comparable rows."""
    rows = {"lane": [], "local": [], "frontier": []}
    for task, base in tasks:
        for seed in seeds:
            k = f"{task}|{seed}"
            ch_local = lives["local"]["jev"][k]
            ch_front = lives["frontier"]["jev"][k]
            if ch_local.get("winner") != ch_front.get("winner"):
                raise ValueError("JevOS choices diverged: " + k)
            block = ch_local.get("winner") or base
            gold = reps[block]["structure"] | reps[block]["content"]
            lt = cl.lane_tokens(model, names, role_i, block)
            rows["lane"].append({"seed": seed, "task": task,
                                 "score": cl.score(lt, gold)})
            for arm in ("local", "frontier"):
                atts = lives[arm]["glue"].get(k) or []
                d = cl.parse_strict(atts[-1].get("output", "")) if atts else None
                toks = []
                if d:
                    nt = norm_tokens(d)
                    toks = nt["L1"] + nt["L2"] + nt["L3"]
                rows[arm].append({"seed": seed, "task": task,
                                  "contract": bool(d),
                                  "score": cl.score(toks, gold)})
    return rows


def rates(rows):
    out = []
    for seed in (42, 7, 13):
        sub = [r for r in rows if r["seed"] == seed]
        out.append({"seed": seed, "n": len(sub),
                    "pass_rate": round(
                        sum(bool(r["score"]["pass"]) for r in sub) / len(sub), 4)})
    return out


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    before = {str(p): sha(p) for p in OLD}
    ref_manifest = json.loads(
        (ROOT / "packet-composition/manifest.json").read_text(encoding="utf-8"))
    tasks = [tuple(t) for t in ref_manifest["tasks"]]
    seeds = [42, 7, 13]
    lives = {
        "local": json.loads(
            (ROOT / "packet-composition/live.json").read_text(encoding="utf-8")),
        "frontier": json.loads(
            (ROOT / "packet-fair-baseline/live.json").read_text(encoding="utf-8")),
    }
    model, names, role_i, reps = cl.load_model()

    rows = score_all(model, names, role_i, reps, tasks, seeds, lives)
    rows2 = score_all(model, names, role_i, reps, tasks, seeds, lives)
    mism = sum(1 for arm in rows for a, b in zip(rows[arm], rows2[arm])
               if a != b)
    replay = {"ok": mism == 0, "mismatches": mism,
              "rows": sum(len(v) for v in rows.values()),
              "providers_called": 0}
    (PACKET / "replay-check.json").write_text(
        canon(replay) + "\n", encoding="utf-8")

    per = {arm: rates(rows[arm]) for arm in rows}
    cov = sum(lives["frontier"]["jev"][f"{t}|{s}"]["status"] == "ok"
              for t, _ in tasks for s in seeds) / (len(tasks) * len(seeds))
    contract = {arm: round(sum(bool(r["contract"]) for r in rows[arm]) /
                           len(rows[arm]), 4) for arm in ("local", "frontier")}
    guard = sum(any(r["score"]["guard"]) for arm in rows
                for r in rows[arm])
    adv_frontier = [round(a["pass_rate"] - b["pass_rate"], 4)
                    for a, b in zip(per["lane"], per["frontier"])]
    adv_local = [round(a["pass_rate"] - b["pass_rate"], 4)
                 for a, b in zip(per["lane"], per["local"])]
    median = sorted(adv_frontier)[len(adv_frontier) // 2]
    lane_match = all(p["pass_rate"] == 0.6389 for p in per["lane"])
    immut = all(sha(p) == before[str(p)] for p in OLD)

    gates = {
        "primary_advantage": bool(median >= 0.10),
        "secondary_contract": bool(contract["frontier"] >= 0.90),
        "tertiary_non_degenerate": bool(
            sum(bool(r["score"]["pass"]) for r in rows["frontier"]) /
            len(rows["frontier"]) >= 0.30),
        "guardrail": bool(guard == 0),
        "coverage": bool(cov >= 0.90),
        "replay": bool(replay["ok"]),
        "lane_neutrality": bool(lane_match),
        "immutability": bool(immut),
        "spend": True,
    }
    if not gates["lane_neutrality"]:
        decision = "void: normalizer changed the lane; claim neither way"
    elif all(gates.values()):
        decision = ("advantage survives a frontier baseline under a symmetric "
                    "verifier; report to board, still no adoption")
    elif not gates["primary_advantage"]:
        decision = "advantage does not survive a frontier baseline under a symmetric verifier; retire lane for promotion"
    elif not gates["tertiary_non_degenerate"]:
        decision = "inconclusive again: normalized verifier still yields a degenerate frontier baseline"
    else:
        decision = "gate failure; see results.json; no promotion claim"

    result = {"experiment": "composition-lane-normalized-rescore",
              "card": "OPS-1325", "status": "run", "date": "2026-11-30",
              "tasks": len(tasks), "reps": len(seeds), "seeds": seeds,
              "normalization": "needs flattened (dict keys or strings), both LLM arms; all other rules frozen",
              "per_rep": {"lane": per["lane"], "local_glue": per["local"],
                          "frontier_glue": per["frontier"]},
              "advantage_frontier": adv_frontier,
              "median_advantage_frontier": median,
              "advantage_local": adv_local,
              "contract_rate": contract,
              "frontier_pass_rate": round(
                  sum(bool(r["score"]["pass"]) for r in rows["frontier"]) /
                  len(rows["frontier"]), 4),
              "coverage": round(cov, 4), "guard": guard, "replay": replay,
              "lane_neutrality": lane_match, "old_results_unchanged": immut,
              "provider_calls": 0, "paid_spend_usd": 0.0,
              "gates": gates, "decision": decision}
    (PACKET / "results.json").write_text(
        canon(result) + "\n", encoding="utf-8")
    lines = ["# Normalized rescore of both glue arms", "",
             "| rep | lane | local glue | frontier glue | adv vs frontier |",
             "| --- | --- | --- | --- | --- |"]
    for a, b, c, d in zip(per["lane"], per["local"], per["frontier"],
                          adv_frontier):
        lines.append(f"| {a['seed']} | {a['pass_rate']} | {b['pass_rate']} | "
                     f"{c['pass_rate']} | +{d:.4f} |")
    lines += ["", f"- median advantage vs frontier {median} (floor 0.10)",
              f"- frontier pass rate {result['frontier_pass_rate']} (floor 0.30)",
              f"- contract rates {contract}; coverage {cov:.4f}; guard {guard}",
              f"- replay ok={replay['ok']} ({replay['mismatches']} mismatches, 0 calls)",
              f"- lane neutrality {lane_match}; old results unchanged {immut}",
              f"- gates {gates}", f"- decision: {decision}", ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"normalized rescore: median={median} frontier_pass="
          f"{result['frontier_pass_rate']} lane_neutral={lane_match} "
          f"gates={gates}", flush=True)
    print(f"decision: {decision}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
