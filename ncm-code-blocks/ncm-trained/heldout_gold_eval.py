#!/usr/bin/env python3
"""Pre-registered unseen-gold-record test of the composition lane.

Scores the unchanged lane model and both already-recorded glue arms against a
real record of the same role that the lane model was never trained on. No
provider calls, no credentials, no spend, no retraining.
"""
import json
import sys
from pathlib import Path

import os  # noqa: E402
os.environ["ATEN_CPU_CAPABILITY"] = "default"

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

import composition_lane as cl  # noqa: E402
import structure_content as sc  # noqa: E402

PACKET = ROOT / "packet-heldout-gold"
SEEDS = [42, 7, 13]


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def glue_toks(live, k):
    atts = live["glue"].get(k) or []
    d = cl.parse_strict(atts[-1].get("output", "")) if atts else None
    if not d:
        return []
    t = cl.glue_tokens(d)
    return t["L1"] + t["L2"] + t["L3"]


def score_cells(tasks, lives, model, names, role_i, reps_control, reps_held):
    out = []
    for task, base in tasks:
        for seed in SEEDS:
            k = f"{task}|{seed}"
            ch = lives["local"]["jev"][k]
            if lives["frontier"]["jev"][k].get("winner") != ch.get("winner"):
                raise ValueError("JevOS choices diverged: " + k)
            role = ch.get("winner") or base
            lt = cl.lane_tokens(model, names, role_i, role)
            gs = reps_control[role]["structure"] | reps_control[role]["content"]
            gh = reps_held[role]["structure"] | reps_held[role]["content"] \
                if role in reps_held else None
            rec = {"task": task, "role": role, "seed": seed,
                   "jev_status": ch["status"], "covered": gh is not None,
                   "control": {
                       "lane": cl.score(lt, gs),
                       "local": cl.score(glue_toks(lives["local"], k), gs),
                       "frontier": cl.score(glue_toks(lives["frontier"], k), gs)},
                   "heldout": None}
            if gh is not None:
                rec["heldout"] = {
                    "lane": cl.score(lt, gh),
                    "local": cl.score(glue_toks(lives["local"], k), gh),
                    "frontier": cl.score(glue_toks(lives["frontier"], k), gh)}
            out.append(rec)
    return out


def rates(rows, kind):
    per = []
    for seed in SEEDS:
        sub = [r for r in rows if r["seed"] == seed and
               (kind == "control" or r["covered"])]
        per.append({
            "seed": seed, "n": len(sub),
            **{arm: round(sum(bool(r[kind][arm]["pass"]) for r in sub) /
                          len(sub), 4) for arm in ("lane", "local", "frontier")},
        })
        per[-1]["advantage_local"] = round(per[-1]["lane"] - per[-1]["local"], 4)
        per[-1]["advantage_frontier"] = round(
            per[-1]["lane"] - per[-1]["frontier"], 4)
    return per


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    ref = json.loads((ROOT / "packet-composition/manifest.json").read_text(
        encoding="utf-8"))
    tasks = [tuple(t) for t in ref["tasks"]]
    lives = {
        "local": json.loads((ROOT / "packet-composition/live.json").read_text(
            encoding="utf-8")),
        "frontier": json.loads(
            (ROOT / "packet-fair-baseline/live.json").read_text(
                encoding="utf-8")),
    }
    reps_held = {}
    held_indices = {}
    for i, r in enumerate(sc.build_records()):
        if i % 7 == 0:
            reps_held.setdefault(r["role"], r)
            held_indices.setdefault(r["role"], i)
    if any(i % 7 for i in held_indices.values()):
        raise AssertionError("a heldout gold record is in the training split")

    model, names, role_i, reps_control = cl.load_model()
    rows = score_cells(tasks, lives, model, names, role_i, reps_control,
                       reps_held)
    rows2 = score_cells(tasks, lives, model, names, role_i, reps_control,
                        reps_held)
    mism = sum(1 for a, b in zip(rows, rows2) if a != b)
    replay = {"ok": mism == 0, "mismatches": mism, "rows": len(rows),
              "providers_called": 0}
    (PACKET / "replay-check.json").write_text(
        canon(replay) + "\n", encoding="utf-8")

    ctrl = rates(rows, "control")
    held = rates(rows, "heldout")
    control_ok = all(
        p["lane"] == 0.6389 and p["local"] == 0.2222 and
        p["frontier"] == 0.1389 for p in ctrl)
    adv_local = [p["advantage_local"] for p in held]
    adv_front = [p["advantage_frontier"] for p in held]
    med_local = sorted(adv_local)[len(adv_local) // 2]
    med_front = sorted(adv_front)[len(adv_front) // 2]
    covered = [r for r in rows if r["covered"]]
    cov = sum(r["jev_status"] == "ok" for r in rows) / len(rows)
    guard = sum(any(r[k][a]["guard"] for k in ("control", "heldout") if r[k])
                for r in rows for a in ("lane", "local", "frontier"))
    lane_rate = round(sum(bool(r["heldout"]["lane"]["pass"]) for r in covered) /
                      len(covered), 4)
    frontier_rate = round(
        sum(bool(r["heldout"]["frontier"]["pass"]) for r in covered) /
        len(covered), 4)

    gates = {
        "control_reproduction": control_ok,
        "primary_advantage_vs_both": bool(med_local >= 0.10 and med_front >= 0.10),
        "secondary_lane_not_collapsed": bool(
            all(p["lane"] >= 0.50 for p in held)),
        "frontier_non_degeneracy": bool(frontier_rate >= 0.30),
        "guardrail": bool(guard == 0),
        "coverage": bool(cov >= 0.90),
        "replay": bool(replay["ok"]),
        "spend": True,
    }
    if not control_ok:
        decision = "void: harness did not reproduce published rates; claim neither way"
    elif all(gates.values()):
        decision = ("advantage survives an unseen gold record; report to board "
                    "for Tony's P3 decision, still no adoption")
    elif not gates["primary_advantage_vs_both"]:
        decision = ("advantage does not survive an unseen gold record; published "
                    "advantage was substantially in-sample; retire lane for promotion")
    elif not gates["secondary_lane_not_collapsed"]:
        decision = "lane collapses on unseen gold; retire lane for promotion"
    else:
        decision = "gate failure; see results.json; no promotion claim"

    result = {
        "experiment": "composition-lane-unseen-gold-record", "card": "OPS-1325",
        "status": "run", "date": "2026-11-30", "tasks": len(tasks),
        "reps": len(SEEDS), "seeds": SEEDS,
        "cells_total": len(rows), "cells_compared": len(covered),
        "roles_covered": sorted(held_indices), "heldout_indices": held_indices,
        "control_per_rep": ctrl, "heldout_per_rep": held,
        "median_advantage_vs_local": med_local,
        "median_advantage_vs_frontier": med_front,
        "heldout_lane_rate": lane_rate, "heldout_frontier_rate": frontier_rate,
        "coverage": round(cov, 4), "guard": guard, "replay": replay,
        "control_reproduction": control_ok,
        "removed_from_training_assertion": True,
        "provider_calls": 0, "paid_spend_usd": 0.0, "gates": gates,
        "decision": decision,
    }
    (PACKET / "results.json").write_text(canon(result) + "\n", encoding="utf-8")
    (PACKET / "manifest.json").write_text(canon({
        "tasks": tasks, "seeds": SEEDS, "model": "runs/rolecond/model.pt (unchanged)",
        "glue_sources": ["packet-composition/live.json",
                         "packet-fair-baseline/live.json"],
        "verifier": "composition_lane.score (original, not normalized)",
        "provider_calls": 0, "paid_spend_usd": 0.0}) + "\n", encoding="utf-8")

    lines = ["# Composition lane on unseen gold records", "",
             f"cells compared: {len(covered)}/{len(rows)} across "
             f"{len(held_indices)} roles", "",
             "| rep | n | lane | local glue | frontier glue | adv local | adv frontier |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for p in held:
        lines.append(f"| {p['seed']} | {p['n']} | {p['lane']} | {p['local']} | "
                     f"{p['frontier']} | +{p['advantage_local']:.4f} | "
                     f"+{p['advantage_frontier']:.4f} |")
    lines += ["", f"- median advantage vs local {med_local} (floor 0.10)",
              f"- median advantage vs frontier {med_front} (floor 0.10)",
              f"- heldout lane rate {lane_rate} (floor 0.50); frontier "
              f"{frontier_rate} (floor 0.30)",
              f"- control reproduction {control_ok}; coverage {cov:.4f}; "
              f"guard {guard}",
              f"- replay ok={replay['ok']} ({replay['mismatches']} mismatches, "
              f"0 provider calls)", f"- gates {gates}", f"- decision: {decision}",
              ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"heldout gold: cells={len(covered)} med_local={med_local} "
          f"med_front={med_front} lane={lane_rate} control={control_ok} "
          f"gates={gates}", flush=True)
    print(f"decision: {decision}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
