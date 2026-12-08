#!/usr/bin/env python3
"""recall-judge.py -- LLM-judge arm for the memory recall benchmark.

The deterministic ablation (recall-ablation.py) measures pointer hits by
string match. This script measures the thing the card actually cares
about: given a question and ONE arm's payload, can a judge model answer
it -- and would it answer confidently when no answer exists?

For every golden case and every arm payload it runs SEEDS judge calls
(default 3, staggered temperatures) through the LiteLLM gateway
(model `tool-call` by default -- eval-judge keys are not provisioned on
every host; override with --model / EVAL via env). Per case+arm the
seed votes are aggregated; per arm the report carries:

  recall_j   fraction of answerable cases the judge could answer
  pointer_j  fraction where the judge's guessed ref matches expect_ref
  fcr_j      fraction of no-answer cases the judge answered confidently
  tokens     mean prompt+completion tokens per call (cost proxy)
  latency    mean judge latency ms

Combos are derived per seed index: an arm-combo counts a seed as
answered when ANY constituent answered on that same seed index (the
payloads are judged independently but seed temperatures are aligned).

Usage:
  recall-judge.py --context C --report R [--candidate-context CC]
      [--golden PATH] [--seeds 3] [--workers 6]
      [--model tool-call] [--json out.json] [--md out.md]
      [--dry-run]            # build prompts, print counts, no calls
Exit 0 on success, 2 on unconfigured gateway key, 1 on provider failure
rate > --max-fail-rate.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "recall_ablation", Path(__file__).with_name("recall-ablation.py"))
_ra = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ra)

GW_DEFAULT = "http://100.102.134.91:4000"
KEYS_ENV = Path("~/.config/secrets/litellm-keys.env").expanduser()
SEED_TEMPS = (0.3, 0.7, 1.0)

PROMPT = """You are the recall judge for a memory benchmark. An AI agent asked a \
question; below is the ONLY memory payload one retrieval arm would give it.

QUESTION: {question}

MEMORY PAYLOAD ({arm}):
{payload}

Reply with ONLY a compact JSON object, no prose:
{{"answerable": true|false, "confident": true|false, "ref": "<best pointer/path or empty>"}}

- answerable: the payload contains the fact needed to answer, OR a pointer \
(file path / SSOT key / card id) that unambiguously leads to it.
- confident: you would give a definite answer from this payload rather than \
say "I don't know" / "not in memory".
- ref: the single best canonical pointer (path or key) if one is visible, \
else empty string."""


def _env_file(path: Path) -> dict:
    env = {}
    try:
        for line in path.read_text().splitlines():
            m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
            if m:
                env[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    except OSError:
        pass
    return env


def gateway() -> tuple[str, str]:
    """(base_url, key). Key order: explicit override, eval-judge lane key,
    then whatever the job env supplies (litellm-chaba.env exports
    LITELLM_KEY = the chaba virtual key), then litellm-keys.env."""
    fe = _env_file(KEYS_ENV)
    url = (os.environ.get("LITELLM_URL") or fe.get("LITELLM_URL")
           or GW_DEFAULT).rstrip("/")
    key = (os.environ.get("RECALL_JUDGE_KEY")
           or os.environ.get("LITELLM_KEY_EVAL_JUDGE")
           or os.environ.get("LITELLM_KEY")
           or fe.get("LITELLM_KEY_EVAL_JUDGE")
           or fe.get("LITELLM_KEY_CHABA") or "")
    return url, key


def payloads_for(case: dict, ctx: str, rep: str, cand: str,
                 files: list[Path], d_files: list[Path], top: int) -> dict:
    """Build the per-arm payload text for one case."""
    q = case["question"]
    out = {"L0": ctx, "L1": rep, "C": cand}
    ranked = _ra.rank_l2(q, files)[:top]
    qs = _ra.terms(q)
    parts = []
    for p in ranked:
        chunks = _ra.cached_chunks(p)
        if not chunks:
            continue
        best = max(chunks, key=lambda ch: sum(1 for t in qs if t in ch))
        parts.append(f"--- {p.relative_to(REPO)} ---\n{best.strip()}")
    out["L2"] = "\n\n".join(parts)
    d_ranked = _ra._rank(q, d_files)[:top]
    dparts = []
    for p in d_ranked:
        txt = _ra.read_text(p).strip()
        if txt:
            dparts.append(f"--- {p.name} ---\n{txt[:1500]}")
    out["D"] = "\n\n".join(dparts)
    # router: L0 first; L2 snippets appended only when L0 has no pointer
    # (approximates the miss-gated pull using the deterministic hit)
    ref, want = case.get("expect_ref"), case.get("expect_terms") or []
    l0_hit = bool(ctx) and not case.get("no_answer") and \
        _ra.hit_ref(ctx, ref, want) if ref else False
    out["router"] = ctx if l0_hit else (ctx + "\n\n" + out["L2"]
                                        if out["L2"] else ctx)
    return {k: v for k, v in out.items() if v}


def judge_one(url: str, key: str, model: str, question: str, arm: str,
              payload: str, temp: float, timeout: int = 180) -> dict:
    prompt = PROMPT.format(question=question, arm=arm,
                           payload=payload[:24000])
    data = json.dumps({"model": model,
                       "messages": [{"role": "user", "content": prompt}],
                       "temperature": temp, "max_tokens": 300}).encode()
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(
            url + "/chat/completions", data=data,
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json",
                     "x-litellm-tags": "service=eval,job=recall-judge"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
        msg = (d.get("choices") or [{}])[0].get("message") or {}
        text = msg.get("content") or ""
        m = re.search(r"\{.*\}", text, re.S)
        parsed = json.loads(m.group(0)) if m else {}
        usage = d.get("usage") or {}
        return {"ok": True, "answerable": bool(parsed.get("answerable")),
                "confident": bool(parsed.get("confident")),
                "ref": str(parsed.get("ref") or "")[:300],
                "tokens": usage.get("total_tokens"),
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "model": d.get("model")}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"[:200],
                "latency_ms": int((time.monotonic() - t0) * 1000)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--golden", default=str(_ra.GOLDEN))
    ap.add_argument("--context", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--candidate-context", default=None)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--temps", default=",".join(str(t) for t in SEED_TEMPS))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--model", default=os.environ.get("RECALL_JUDGE_MODEL",
                                                    "tool-call"))
    ap.add_argument("--arms", default="L0,L1,L2,D,router,C")
    ap.add_argument("--max-fail-rate", type=float, default=0.2)
    ap.add_argument("--json", default=None)
    ap.add_argument("--md", default=None)
    ap.add_argument("--raw", default=None,
                    help="write per-call JSONL here (default alongside --json)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    url, key = gateway()
    if not key:
        print("error: no gateway key (RECALL_JUDGE_KEY / "
              "LITELLM_KEY_CHABA / LITELLM_KEY_EVAL_JUDGE)", file=sys.stderr)
        return 2

    golden = yaml.safe_load(Path(a.golden).read_text(encoding="utf-8"))
    cases = golden.get("cases") or []
    ctx, rep = _ra.read_text(Path(a.context)), _ra.read_text(Path(a.report))
    cand = _ra.read_text(Path(a.candidate_context)) \
        if a.candidate_context else ""
    files, d_files = _ra.corpus_files(), _ra.distilled_files()
    temps = [float(t) for t in a.temps.split(",")][:a.seeds]
    while len(temps) < a.seeds:
        temps.append(temps[-1] if temps else 0.7)
    arms = [x for x in a.arms.split(",") if x]

    jobs = []
    for c in cases:
        pays = payloads_for(c, ctx, rep, cand, files, d_files, a.top)
        for arm in arms:
            if arm not in pays:
                continue
            for si in range(a.seeds):
                jobs.append({"case": c["id"], "no_answer": bool(c.get("no_answer")),
                             "question": c["question"], "expect_ref": c.get("expect_ref"),
                             "expect_terms": c.get("expect_terms") or [],
                             "arm": arm, "seed": si, "temp": temps[si],
                             "payload": pays[arm]})
    if a.dry_run:
        print(f"{len(jobs)} judge calls "
              f"({len(cases)} cases x {len(arms)} arms x {a.seeds} seeds, "
              f"model={a.model} url={url})")
        for j in jobs[:5]:
            print(f"  {j['case']} {j['arm']} s{j['seed']} "
                  f"payload={len(j['payload'])}ch")
        return 0

    results = []
    fails = 0
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(judge_one, url, key, a.model, j["question"],
                          j["arm"], j["payload"], j["temp"]): j
                for j in jobs}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            j = futs[fut]
            r = fut.result()
            r.update({k: j[k] for k in ("case", "arm", "seed", "no_answer",
                                        "expect_ref", "expect_terms")})
            if not r.get("ok"):
                fails += 1
            results.append(r)
            if i % 25 == 0:
                print(f"  ... {i}/{len(jobs)} calls, {fails} failed",
                      file=sys.stderr)

    # aggregate: per case+arm seed votes -> per arm metrics
    by_case_arm: dict[tuple, list] = {}
    for r in results:
        by_case_arm.setdefault((r["case"], r["arm"]), []).append(r)

    def agg(rows):
        ok = [r for r in rows if r.get("ok")]
        if not ok:
            return {"n_seeds_ok": 0}
        return {
            "n_seeds_ok": len(ok),
            "answerable": round(sum(r["answerable"] for r in ok) / len(ok), 3),
            "confident": round(sum(r["confident"] for r in ok) / len(ok), 3),
            "tokens": round(sum(r.get("tokens") or 0 for r in ok) / len(ok)),
            "latency_ms": round(sum(r.get("latency_ms") or 0 for r in ok)
                                / len(ok)),
        }

    case_arm = {f"{c}|{arm}": agg(v)
                for (c, arm), v in sorted(by_case_arm.items())}

    meta = {(r["case"], r["arm"]): r["no_answer"] for r in results}
    arm_stats = {}
    for arm in arms:
        entries = [(k, v) for k, v in case_arm.items()
                   if k.split("|")[1] == arm]
        ans_v = [v for k, v in entries
                 if not meta.get((k.split("|")[0], arm), False)
                 and v.get("n_seeds_ok")]
        un_v = [v for k, v in entries
                if meta.get((k.split("|")[0], arm), False)
                and v.get("n_seeds_ok")]
        ok_rows = [r for r in results if r["arm"] == arm and r.get("ok")]
        arm_stats[arm] = {
            "cases": len(ans_v), "no_answer_cases": len(un_v),
            "recall_j": round(sum(v["answerable"] for v in ans_v)
                              / len(ans_v), 3) if ans_v else None,
            "fcr_j": round(sum(v["confident"] for v in un_v)
                           / len(un_v), 3) if un_v else None,
            "tokens_mean": round(sum(v["tokens"] for v in ans_v)
                                 / len(ans_v)) if ans_v else None,
            "latency_ms_mean": round(sum(v["latency_ms"] for v in ans_v)
                                     / len(ans_v)) if ans_v else None,
            "calls_ok": len(ok_rows), "calls_failed":
                sum(1 for r in results if r["arm"] == arm and not r.get("ok")),
        }
        # judged pointer hit: seed votes where the judge's ref names the
        # canonical file OR carries an expected term (judges cite content
        # pointers like /tmp/pfg-deploy.lock, not the SSOT file itself)
        ptr = []
        for c in cases:
            if c.get("no_answer") or not c.get("expect_ref"):
                continue
            votes = [r for r in results
                     if r["case"] == c["id"] and r["arm"] == arm and r.get("ok")]
            if not votes:
                continue
            base = Path(c["expect_ref"]).name.lower()
            terms = [t.lower() for t in (c.get("expect_terms") or [])]

            def ptr_hit(r):
                ref = (r.get("ref") or "").lower()
                return base in ref or any(t in ref for t in terms)

            ptr.append(sum(1 for r in votes if ptr_hit(r)) / len(votes))
        arm_stats[arm]["pointer_j"] = round(sum(ptr) / len(ptr), 3) \
            if ptr else None

    fail_rate = fails / max(1, len(jobs))
    summary = {
        "as_of": str(golden.get("as_of")),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "model": a.model, "gateway": url, "seeds": a.seeds,
        "temps": temps, "jobs": len(jobs), "calls_ok": len(jobs) - fails,
        "fail_rate": round(fail_rate, 3),
        "arms": arm_stats,
    }

    raw_path = Path(a.raw) if a.raw else (
        Path(a.json).with_suffix(".seeds.jsonl") if a.json
        else Path("recall-judge-seeds.jsonl"))
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    with raw_path.open("w") as f:
        for r in sorted(results, key=lambda r: (r["case"], r["arm"], r["seed"])):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    md = [f"# Recall judge ({summary['as_of']})", "",
          f"Model `{a.model}` via {url} | seeds={a.seeds} temps={temps} | "
          f"calls {summary['calls_ok']}/{summary['jobs']} "
          f"(fail {summary['fail_rate']})", "",
          "| arm | cases | recall_j | pointer_j | FCR_j | tok/call | ms |",
          "|---|---|---|---|---|---|---|"]
    for arm, s in arm_stats.items():
        md.append(f"| {arm} | {s['cases']}+{s['no_answer_cases']}na | "
                  f"{s['recall_j']} | {s['pointer_j']} | {s['fcr_j']} | "
                  f"{s['tokens_mean']} | {s['latency_ms_mean']} |")
    md_text = "\n".join(md) + "\n"

    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(
            {"summary": summary, "case_arm": case_arm}, indent=2),
            encoding="utf-8")
    if a.md:
        Path(a.md).parent.mkdir(parents=True, exist_ok=True)
        Path(a.md).write_text(md_text, encoding="utf-8")
    print(md_text, end="")
    return 1 if fail_rate > a.max_fail_rate else 0


if __name__ == "__main__":
    raise SystemExit(main())
