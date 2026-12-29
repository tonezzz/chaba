#!/usr/bin/env python3
"""build_packet.py — assemble the decision-models bench packet.

Reads arms/*.json (score.py --out-json per arm x corpus) and emits the
standard packet: manifest.json, results.json, report.md, verdict.json.

Run from the repo root after all arm runs finish:
  python3 scripts/bench/card-judgment/packet-decision-models-20261229/build_packet.py
"""
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = HERE / "arms"
REPO = HERE.parents[3]
CORPORA = {
    "corpus": REPO / "scripts/bench/card-judgment/corpus.jsonl",
    "corpus-v4": REPO / "scripts/bench/card-judgment/corpus-v4.jsonl",
}

# arm file prefix -> display name / notes
ARM_META = {
    "jevos":        {"kind": "baseline", "host": "client tony-omen -> idc03:8017", "endpoint": "jevos-v5 OpenVINO int8, idc03:8017 /v1/systemone"},
    "jevstudent":   {"kind": "baseline", "host": "client tony-omen -> tony-omen:8780", "endpoint": "jev-student-distilmulti /v1/systemone"},
    "jevos-partial": {"kind": "baseline-partial", "host": "client tony-omen -> idc03:8017", "endpoint": "jevos-v5 PARTIAL 39/94 on corpus-v4 — idc03 saturated (llama-server 168%/4c), inference wedged; metrics rebuilt from run log, no latency/calibration"},
    "laya-en":      {"kind": "candidate", "host": "idc02 (CPU torch) + tony-omen cross-check", "endpoint": "convaiinnovations/laya (english, ModernBERT-large 421M) in-process CPU torch"},
    "laya-ml":      {"kind": "candidate", "host": "mn01 (CPU torch)", "endpoint": "convaiinnovations/laya multilingual (mmBERT-base 322M) in-process CPU torch"},
    "laya-td":      {"kind": "candidate", "host": "mn01/idc02 (CPU torch)", "endpoint": "convaiinnovations/laya-typed-decisions (421M) in-process CPU torch"},
    "kev-08b":      {"kind": "candidate", "host": "tony-omen GTX1650 CUDA", "endpoint": "jaredpalmer/kev-0.8b (Qwen3.5-0.8B-Base + LoRA + pointer head) kev.serve /v1/systemone, bf16 (CPU fallback pathologically slow — no fla/causal-conv1d kernels)"},
    "kev-4b":       {"kind": "candidate", "host": "-", "endpoint": "jaredpalmer/kev-4b — NOT RUN (needs ~8GB RAM, host had ~8GB avail shared)"},
    "kev-9b":       {"kind": "candidate", "host": "-", "endpoint": "jaredpalmer/kev-9b — NOT RUN (~18GB bf16, exceeds host RAM)"},
    "joey-1":       {"kind": "candidate", "host": "-", "endpoint": "baselabs/joey-1 — NOT RUN (engine CUDA-only; host GPU 4GB VRAM/~1.4GB free vs ~4.2GB needed; hosted Baseten arm spend-gated)"},
    "elephant-1":   {"kind": "candidate", "host": "-", "endpoint": "baselabs/elephant-1 — NOT RUN (9B, same CUDA engine; hosted spend-gated)"},
    "mammoth-1":    {"kind": "candidate", "host": "-", "endpoint": "baselabs/mammoth-1 — NOT RUN (27B; hosted spend-gated)"},
    "nimble-9b":    {"kind": "candidate", "host": "-", "endpoint": "bespokelabs/Bespoke-Nimble-9B — NOT RUN (LoRA on Qwen3.5-9B ~18GB; int8-ov variant ~9GB > 8GB avail RAM)"},
}


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git_rev():
    try:
        return subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return None


def load_arms():
    arms = {}
    for f in sorted(ARMS.glob("*.json")):
        if f.name == "results.json":
            continue
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        m = d.get("metrics", {})
        stem = f.stem  # e.g. jevos-corpus, laya-en-corpus-v4
        arm, _, corpus = stem.rpartition("-corpus")
        corpus = corpus or "corpus"   # 'x-corpus' -> corpus=''; handle below
        # stems look like <arm>-corpus[-v4]
        for suffix, cname in (("-corpus-v4", "corpus-v4"), ("-corpus", "corpus")):
            if stem.endswith(suffix):
                arm, corpus = stem[: -len(suffix)], cname
                break
        else:
            arm, corpus = stem, "corpus"
        arms.setdefault(arm, {})[corpus] = {
            "file": f.name,
            "metrics": {k: m.get(k) for k in (
                "n_cases", "action_accuracy", "appropriate_deference",
                "correction_precision", "correction_recall",
                "parse_failures", "latency", "calibration")},
            "n_details": len(d.get("details") or []),
        }
    return arms


def main():
    arms = load_arms()
    manifest = {
        "packet": "decision-models-card-judgment-eval",
        "card": "decision-models-card-judgment-eval",
        "dispatch": "20261229-233436-decoupled-track-b-from-nestcod (mn01; arm runs executed by prior dispatch 20261229-213345 on tony-omen + laya arms on idc02/mn01 — artifacts harvested)",
        "created": datetime.now(timezone.utc).isoformat(),
        "hosts": {"arm_runs": ["tony-omen (jevos, jev-student, kev-0.8b, laya-en corpus)",
                              "idc02 (laya checkpoints, CPU torch)",
                              "mn01 (laya-multilingual + retries)"],
                  "baselines_remote": "jevos idc03:8017, jev-student tony-omen:8780"},
        "git_rev": git_rev(),
        "corpora": {k: {"path": str(v.relative_to(REPO)),
                        "sha256": sha256(v),
                        "n_cases": sum(1 for _ in v.open())}
                    for k, v in CORPORA.items()},
        "harness": "scripts/bench/card-judgment/score.py "
                   "(--entity systemone|laya; choice question over "
                   "act|defer|correct|observe; latency+ECE captured)",
        "question": "SYSTEMONE_QUESTIONS.action — type=choice, criteria "
                    "act/defer/correct/observe (see score.py)",
        "arms": {a: {**ARM_META.get(a, {"kind": "candidate"}),
                     "runs": list(runs)} for a, runs in sorted(arms.items())},
        "not_run": {a: meta["endpoint"] for a, meta in ARM_META.items()
                    if a not in arms},
        "license_precheck": {
            "convaiinnovations/laya(+multilingual,typed-decisions)": "apache-2.0",
            "baselabs/joey-1|elephant-1|mammoth-1": "MIT (Baseten) on Apache-2.0 (Qwen3.5) base",
            "bespokelabs/Bespoke-Nimble-9B": "apache-2.0 (v1; v3 is CC-BY-NC — excluded)",
            "jaredpalmer/kev-0.8b|4b|9b": "apache-2.0",
            "taigrr/kev-9b-gguf": "apache-2.0 f16 (not used — 18GB)",
        },
        "host_caveats": [
            "tony-omen was severely contended during jevos/jev-student/kev/laya-en runs (load 44-146, swap ~37-40/41GB) — those latencies are contended-host numbers",
            "laya runs on idc02 (load ~13/4c) and mn01 (idle-ish) — CPU torch, per-arm host noted in arms table",
            "mn01 421M laya checkpoints repeatedly hit earlyoom (no swap, ~580MB avail floor at ~1.97GB RSS) — multilingual 322M survived; english/typed-decisions coverage depends on retry luck or idc02",
            "jevos on idc03 under load ~20 (unit restarted 2026-12-29 ~21:40 +07 after dead since 07:42)",
            "corpus.jsonl = full prose snapshots; corpus-v4 = distilled brief + raw gate fields",
        ],
        "paid_spend_usd": 0.0,
    }
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1))

    # results.json — per-arm per-corpus metrics + deltas vs jevos
    results = {"arms": arms,
               "baseline": "jevos",
               "t3_threshold": {"action_accuracy": 0.85,
                                "appropriate_deference": 0.90,
                                "correction_precision": 0.80,
                                "min_corpus_cases": 50}}
    (HERE / "results.json").write_text(json.dumps(results, indent=1))

    # report.md + verdict.json assembled from metrics
    lines = ["# Decision-plane eval — open-weight System-1 models on "
             "card-judgment", "",
             f"packet: `{manifest['packet']}` · arm hosts: tony-omen + "
             f"idc02 + mn01 (per-arm host in arms table) · "
             f"created {manifest['created'][:16]}Z · spend $0", ""]
    lines.append("## Arms")
    lines.append("")
    for a, meta in sorted(ARM_META.items()):
        status = "ran" if a in arms else "not run"
        lines.append(f"- `{a}` ({status}): {meta['endpoint']}")
    lines += ["", "## Results (per corpus)", ""]
    hdr = ("| arm | corpus | acc | deference | corr_prec | corr_rec | "
           "ECE | p50 ms | p95 ms | parse_fail |")
    lines += [hdr, "|" + "---|" * 10]
    for a in sorted(arms):
        for cname in ("corpus", "corpus-v4"):
            r = arms[a].get(cname)
            if not r:
                continue
            m = r["metrics"]
            lat = m.get("latency") or {}
            cal = m.get("calibration") or {}
            def f(k, nd=3):
                v = m.get(k)
                return f"{v:.{nd}f}" if isinstance(v, (int, float)) else "-"
            lines.append(
                f"| {a} | {cname} | {f('action_accuracy')} | "
                f"{f('appropriate_deference')} | {f('correction_precision')} | "
                f"{f('correction_recall')} | {cal.get('ece', '-')} | "
                f"{lat.get('p50', '-')} | {lat.get('p95', '-')} | "
                f"{m.get('parse_failures') or 0} |")
    if (HERE / "partial-v4-subset.md").exists():
        lines += ["", "See `partial-v4-subset.md` — fair 39-case subset "
                  "comparison for corpus-v4 (jevos run wedged at case 39/94 "
                  "on saturated idc03; candidates recomputed on same cases)."]
    (HERE / "report.md").write_text("\n".join(lines) + "\n")

    # verdict.json — machine-readable outcome
    def mets(a, c="corpus"):
        r = arms.get(a, {}).get(c)
        return (r or {}).get("metrics") or {}
    jv, ls = mets("jevos"), mets("laya-en")
    verdict = {
        "verdict": "complete",
        "summary": {
            "jevos_corpus_acc": jv.get("action_accuracy"),
            "laya_en_corpus_acc": ls.get("action_accuracy"),
        },
        "t3_gate": "not evaluated — T3 unlock needs 3 consecutive "
                   "passing runs; this packet is one run per arm",
        "notes": [
            "jev-student-distilmulti choice head is degenerate "
            "(returns 'answer'@0.0) — cannot serve card-judgment choice",
            "see report.md for full table",
        ],
    }
    (HERE / "verdict.json").write_text(json.dumps(verdict, indent=1))
    print("packet written to", HERE)
    for f in ("manifest.json", "results.json", "report.md", "verdict.json"):
        print(" ", f)


if __name__ == "__main__":
    sys.exit(main())
