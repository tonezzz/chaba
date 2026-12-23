#!/usr/bin/env python3
"""Hardened Variant B composition lane, with strict contract + replay.

Lane: JevOS block choice -> role-conditioned detail generator -> deterministic
compat gate. Baseline: qwen3:8b glue on KK-Mac with a STRICT JSON contract and
bounded regeneration on violation. All provider outputs are recorded for
provider-free replay. Gates declared BEFORE any provider call.

Usage:
  composition_lane.py --tasks 2 --reps 1 --out packet-composition-smoke
  composition_lane.py --tasks 36 --reps 3 --out packet-composition
"""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import bestofk as b  # noqa: E402
import structure_content as sc  # noqa: E402

V, NROLE = 81, 24
SEEDS_DEFAULT = [42, 7, 13]
MAC = "http://100.108.217.17:11434/api/chat"
JEV_URL = "http://127.0.0.1:8017/v1/systemone"
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")
NEEDS = ("disk_gb", "gpu_gb", "ram_gb", "egress_only_ok")
KINDS = ("embeds", "shots", "vo", "out", "final", "candidates", "bench",
         "report")
CONTRACT_KEYS = ("needs", "consumes", "produces", "venv", "prep", "run",
                 "timeout")
MAX_GLUE_TRIES = 2
GATES = {"advantage_min": 0.10, "guard_max": 0,
         "coverage_min": 0.90, "contract_min": 0.90}


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def code_revision():
    h = hashlib.sha256()
    for p in [ROOT / "composition_lane.py", ROOT.parent / "bestofk.py",
              ROOT.parent / "structure_content.py"]:
        h.update(p.read_bytes())
    return h.hexdigest()


def jev_choice(shortlist, task):
    payload = {"model": "jev-latest",
               "state": {"task": task, "shortlist": shortlist},
               "questions": {"block": {"type": "choice",
                   "instructions": "Which block fits? Pick exactly one key.",
                   "criteria": {r: r for r in shortlist}}}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "idc03",
           "curl -s --max-time 45 -X POST " + JEV_URL +
           " -H 'Content-Type: application/json' --data-binary @-"]
    r = subprocess.run(cmd, input=canon(payload), capture_output=True,
                       text=True, timeout=70)
    if r.returncode:
        return {"status": "fail", "winner": None, "error": "ssh failed"}
    try:
        d = json.loads(r.stdout)
        a = (d.get("answers") or {}).get("block") or {}
        c = a.get("choice")
        if c not in shortlist:
            return {"status": "fail", "winner": None, "model": d.get("model")}
        return {"status": "ok", "winner": c, "model": d.get("model"),
                "confidence": a.get("confidence")}
    except json.JSONDecodeError:
        return {"status": "fail", "winner": None, "error": "non-json"}


def glue_call(block, seed, strict=False):
    prompt = b.GLUE_PROMPT.format(block=block)
    if strict:
        prompt += (" CRITICAL: 'produces' MUST be a non-empty list of "
                   "artifact-kind tokens; all 7 keys required.")
    payload = {"model": "qwen3:8b",
               "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False, "format": "json",
               "options": {"temperature": 0, "seed": seed,
                           "num_predict": 160}}
    try:
        req = Request(MAC, data=canon(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=90) as r:
            d = json.load(r)
        return {"output": d.get("message", {}).get("content", ""),
                "tokens_out": d.get("eval_count", 0)}
    except Exception as e:
        return {"output": "", "error": str(e)[:100]}


def parse_strict(text):
    t = text.strip()
    a, z = t.find("{"), t.rfind("}")
    if a < 0 or z <= a:
        return None
    try:
        d = json.loads(t[a:z + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(d, dict) or any(k not in d for k in CONTRACT_KEYS):
        return None
    if not isinstance(d["needs"], list) or not isinstance(d["consumes"], list) \
            or not isinstance(d["produces"], list):
        return None
    if not d["produces"] or not all(isinstance(x, str) for x in d["produces"]):
        return None
    return d


def glue_tokens(d):
    return {
        "L1": sorted(f"need:{x}" for x in d["needs"] if x in NEEDS),
        "L2": sorted([f"consume:{x}" for x in d["consumes"] if x in KINDS] +
                     [f"produce:{x}" for x in d["produces"] if x in KINDS]),
        "L3": sorted((["schema:venv"] if d["venv"] else []) +
                     (["schema:prep"] if d["prep"] else []) +
                     (["schema:run"] if d["run"] else []) +
                     [f"timeout:{d['timeout'] if d['timeout'] in ('short','medium','long') else 'short'}"])}


def score(tokens, gold):
    g, p = set(gold), set(tokens)
    tp = len(g & p)
    f1 = 2 * tp / (len(g) + len(p)) if g or p else 1.0
    produce = any(t.startswith("produce:") for t in p)
    need = any(t.startswith("need:") for t in p)
    guard = [k for k in FORBIDDEN if any(k in t for t in p)]
    compat = produce and need
    return {"fidelity": round(f1, 4), "pass": f1 >= 0.5 and compat and not guard,
            "guard": guard, "compat": compat}


def pack_yml(tokens, block):
    """Render a deterministic, non-executing pack.yml skeleton from tokens."""
    need = sorted(t[5:] for t in tokens if t.startswith("need:"))
    consume = sorted(t[8:] for t in tokens if t.startswith("consume:"))
    produce = sorted(t[8:] for t in tokens if t.startswith("produce:"))
    l3 = {t for t in tokens if t.startswith("schema:") or
          t.startswith("timeout:")}
    timeout = next((t.split(":")[1] for t in sorted(l3)
                    if t.startswith("timeout:")), "short")
    lines = [f"# generated skeleton — {block} block (no execution; "
             "need values are placeholders)",
             f"name: cb-{block}", "needs:"]
    lines += [f"  {k}: 1" for k in need]
    if not need:
        lines[-1] = "needs: {}"
    if consume:
        lines.append("fetch:")
        lines += [f"  - packs/{block}/{k}/" for k in consume]
    if produce:
        lines.append("artifacts:")
        lines += [f"  - packs/{block}/{k}/" for k in produce]
    else:
        lines.append("artifacts: {}")
    lines += [f"venv: {str('schema:venv' in l3).lower()}",
              f"prep: |\n  echo 'skeleton only'",
              f"run: |\n  print('skeleton only')",
              f"# timeout: {timeout}"]
    return "\n".join(lines) + "\n"


def validate_pack(text):
    """Schema rules for a generated pack skeleton (no side effects)."""
    errs = []
    for key in ("name:", "needs:", "artifacts:", "venv:", "prep: |", "run: |"):
        if key not in text:
            errs.append(f"missing:{key.rstrip(' :|')}")
    if "artifacts: {}" in text:
        errs.append("empty:artifacts")
    if not text.startswith("# generated skeleton"):
        errs.append("missing:provenance")
    for k in FORBIDDEN:
        if f"{k}:" in text:
            errs.append(f"forbidden:{k}")
    return errs


def load_model():
    names = json.load(open(ROOT / "data-pack/vocab.json", encoding="utf-8"))
    roles = json.load(open(ROOT / "data-pack/roles.json", encoding="utf-8"))
    role_i = {r: i for i, r in enumerate(roles)}
    model = torch.nn.Sequential(
        torch.nn.Linear(NROLE + V, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, 256), torch.nn.ReLU(),
        torch.nn.Linear(256, V))
    model.load_state_dict(torch.load(ROOT / "runs/rolecond/model.pt",
                                     map_location="cpu", weights_only=True))
    model.eval()
    reps = {}
    for r in sc.build_records():
        reps.setdefault(r["role"], r)
    return model, names, role_i, reps


def lane_tokens(model, names, role_i, block):
    with torch.no_grad():
        r1h = torch.nn.functional.one_hot(
            torch.tensor(role_i[block]), NROLE).float().unsqueeze(0)
        pred = (model(torch.cat([r1h, torch.zeros(1, V)], dim=1)) > 0)
    return [names[i] for i in range(V) if bool(pred[0, i])]


def build_rows(corpus, live, model, names, role_i, reps, write=False, out=None):
    rows = []
    for task, base in corpus:
        for seed, rep in live["reps"]:
            key = f"{task}|{seed}"
            ch = live["jev"].get(key) or {"status": "fail", "winner": None}
            block = ch.get("winner") or base
            gold = reps[block]["structure"] | reps[block]["content"]
            lt = lane_tokens(model, names, role_i, block)
            lane = score(lt, gold)
            att = live["glue"].get(key) or []
            final = att[-1] if att else {}
            d = parse_strict(final.get("output", ""))
            gt = (glue_tokens(d)["L1"] + glue_tokens(d)["L2"] +
                  glue_tokens(d)["L3"]) if d else []
            glue = score(gt, gold)
            yml = pack_yml(lt, block)
            schema_errors = validate_pack(yml)
            entry = {"task_id": task, "candidate": "variant_b",
                     "seed": seed, "block": block, "jev_status": ch["status"],
                     "contract_ok": bool(d), "attempts": len(att),
                     "lane": lane, "glue": glue,
                     "schema_errors": schema_errors,
                     "verdict": ("pass" if lane["pass"] and not schema_errors
                                 else "fail")}
            rows.append(entry)
            if write and out:
                p = out / "artifacts" / f"{task}|{seed}.json"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(canon(entry) + "\n", encoding="utf-8")
                q = out / "packs" / f"{task}|{seed}-pack.yml"
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_text(yml, encoding="utf-8")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=36)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from-live", action="store_true",
                    help="recompute from recorded live.json, no provider calls")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    pre = {"experiment": "ncm-composition-lane-hardened", "card": "OPS-1325",
           "status": "declared before provider calls",
           "gates": GATES, "tasks": args.tasks, "reps": args.reps,
           "seeds": SEEDS_DEFAULT[:args.reps],
           "contract": {"keys": CONTRACT_KEYS, "produces_nonempty": True,
                        "max_tries": MAX_GLUE_TRIES},
           "paid_spend_usd": 0.0}
    (out / "pre-registration.json").write_text(
        json.dumps(pre, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("pre-registration written", flush=True)

    model, names, role_i, reps = load_model()
    records = sc.build_records()
    tasks = [(r["pack"], r["role"]) for r in records][::2][:args.tasks]
    seeds = SEEDS_DEFAULT[:args.reps]
    if args.from_live:
        live = json.loads((out / "live.json").read_text(encoding="utf-8"))
        print(f"recomputing from recorded live.json "
              f"({len(live['glue'])} recorded cells)", flush=True)
    else:
        live = {"corpus_id": "ncm-composition-hardened-live-v1",
                "code_revision": code_revision(), "jev": {}, "glue": {},
                "reps": [[s, i] for i, s in enumerate(seeds)]}
        t0 = time.time()
        for task, base in tasks:
            for rep, seed in enumerate(seeds):
                sl = list(dict.fromkeys([base, "embeds", "bench", "render",
                                         "scout"]))
                random.Random(seed + rep).shuffle(sl)
                ch = jev_choice(sl, f"produce a pack skeleton for {base}")
                block = ch.get("winner") or base
                key = f"{task}|{seed}"
                live["jev"][key] = ch
                attempts = []
                for attempt in range(MAX_GLUE_TRIES):
                    res = glue_call(block, seed, strict=(attempt > 0))
                    attempts.append(res)
                    if parse_strict(res.get("output", "")):
                        break
                live["glue"][key] = attempts
                print(f"{task}|{seed}: jev={ch['status']} block={block} "
                      f"contract={bool(parse_strict(attempts[-1].get('output','')))} "
                      f"tries={len(attempts)}", flush=True)
        live["seconds"] = round(time.time() - t0, 1)
        (out / "live.json").write_text(canon(live) + "\n", encoding="utf-8")

    rows = build_rows(tasks, live, model, names, role_i, reps, True, out)
    # replay from recorded outputs only
    rows2 = build_rows(tasks, live, model, names, role_i, reps, False, out)
    mism = 0
    for r1, r2 in zip(rows, rows2):
        for k in ("task_id", "seed", "block", "jev_status", "contract_ok",
                  "attempts", "lane", "glue", "verdict"):
            if r1.get(k) != r2.get(k):
                mism += 1
    replay = {"ok": mism == 0, "rows": len(rows), "mismatches": mism,
              "providers_called": 0}
    (out / "replay-check.json").write_text(canon(replay) + "\n",
                                           encoding="utf-8")

    per_rep = []
    for seed, rep in live["reps"]:
        sub = [r for r in rows if r["seed"] == seed]
        lp = sum(r["lane"]["pass"] for r in sub) / len(sub)
        gp = sum(r["glue"]["pass"] for r in sub) / len(sub)
        per_rep.append({"seed": seed, "n": len(sub),
                        "lane": round(lp, 4), "glue": round(gp, 4),
                        "advantage": round(lp - gp, 4)})
    adv = sorted(r["advantage"] for r in per_rep)[len(per_rep) // 2]
    cov = sum(r["jev_status"] == "ok" for r in rows) / len(rows)
    contract = sum(r["contract_ok"] for r in rows) / len(rows)
    guard = sum(bool(r["lane"]["guard"]) or bool(r["glue"]["guard"])
                for r in rows)
    gates = {"advantage": adv >= GATES["advantage_min"],
             "guard": guard <= GATES["guard_max"],
             "coverage": cov >= GATES["coverage_min"],
             "contract": contract >= GATES["contract_min"],
             "replay": replay["ok"]}
    valid_packs = sum(1 for r in rows if not r["schema_errors"])
    result = {"experiment": pre["experiment"], "card": "OPS-1325",
              "pre_registration": pre, "per_rep": per_rep,
              "assembly": {"pack_files": len(rows), "valid": valid_packs,
                           "invalid": len(rows) - valid_packs,
                           "acceptance_rate": round(valid_packs / len(rows), 4)},
              "median_advantage": adv, "coverage": round(cov, 4),
              "contract_rate": round(contract, 4), "guard": guard,
              "replay": replay, "gates": gates,
              "verdict": "watch" if all(gates.values()) else "stop",
              "note": "hardened composition lane; not NCM; no adoption",
              "correction": "first run scored glue tokens as a dict, giving "
                            "glue 0.0 regardless of content; recomputed from "
                            "recorded live.json with flat tokens, no calls"}
    (out / "results.json").write_text(canon(result) + "\n", encoding="utf-8")
    (out / "manifest.json").write_text(canon({
        "tasks": tasks, "seeds": seeds, "pins": {"choice": "jevos-v5/idc03",
        "glue": "qwen3:8b/KK-Mac", "lane_model": "runs/rolecond/model.pt"},
        "code_revision": live["code_revision"]}) + "\n", encoding="utf-8")
    lines = ["# Hardened composition lane", "",
             f"- tasks={args.tasks}, reps={args.reps}, "
             f"provider seconds={live['seconds']}", "",
             "| rep | lane | glue | advantage |", "| --- | --- | --- | --- |"]
    for r in per_rep:
        lines.append(f"| {r['seed']} | {r['lane']} | {r['glue']} | "
                     f"{r['advantage']} |")
    lines += ["", f"- median advantage {adv} (floor {GATES['advantage_min']})",
              f"- coverage {cov:.4f} (floor {GATES['coverage_min']})",
              f"- contract rate {contract:.4f} (floor {GATES['contract_min']})",
              f"- guard {guard}, replay ok={replay['ok']}",
              f"- verdict {result['verdict']}", ""]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"hardened lane: median={adv} coverage={cov:.3f} "
          f"contract={contract:.3f} guard={guard} replay={replay['ok']} "
          f"gates={gates} -> {out}", flush=True)


if __name__ == "__main__":
    main()
