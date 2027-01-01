#!/usr/bin/env python3
"""hermes-bounded-eval.py — replay a frozen corpus of summary/
structured_extract card contracts through the bounded executor=hermes
path (scripts/hermes/hermes_lesson_polish_runner.py run_bounded) and
score each with the shared kk_mac verifier.

Eval design per card hermes-lane-expansion-eval-admit-bounded-e4923a:
historical kk_mac_local/devin cards are replayed in shadow mode —
zero toolsets (`-t ""`), no mutations — and admitted only on parity.

Usage (on a host with hermes + LiteLLM keys, e.g. idc02):
  python3 scripts/bench/hermes-bounded-eval.py \
      --corpus evals/hermes-lane/corpus-2027-01-01.jsonl \
      --repo-root ~/CascadeProjects/chaba \
      --out evals/hermes-lane/out/eval-2027-01-01

Outputs <out>.json (machine) and <out>.md (report). Per-item evidence
lands in <out>/items/<card_id>/{verdict.json,hermes_bounded_result.json}.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

RUNNER = "scripts/hermes/hermes_lesson_polish_runner.py"


def load_corpus(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def run_item(item: dict, repo_root: Path, work: Path,
             hermes_home: Path, model: str, timeout: int) -> dict:
    cid = item["card_id"]
    tc = item["task_class"]
    idir = work / "items" / cid
    idir.mkdir(parents=True, exist_ok=True)
    pfile = idir / "prompt.txt"
    efile = idir / "expect.json"
    pfile.write_text(item.get("prompt") or "", encoding="utf-8")
    efile.write_text(json.dumps(item.get("expect") or {}),
                     encoding="utf-8")
    cmd = [
        sys.executable, str(repo_root / RUNNER),
        "--task-class", tc,
        "--card-id", cid,
        "--prompt-file", str(pfile),
        "--expect-file", str(efile),
        "--artifact", item.get("artifact") or "",
        "--hermes-home", str(hermes_home),
        "--out-dir", str(idir),
        "--repo-root", str(repo_root),
        "--model", model,
        "--timeout", str(timeout),
    ]
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout + 120)
    wall = round(time.time() - t0, 2)
    verdict = {}
    vpath = idir / "verdict.json"
    if vpath.is_file():
        try:
            verdict = json.loads(vpath.read_text(encoding="utf-8"))
        except Exception:
            verdict = {}
    return {
        "card_id": cid,
        "task_class": tc,
        "prior_executor": item.get("prior_executor"),
        "prior_status": item.get("prior_status"),
        "rc": p.returncode,
        "wall_s": wall,
        "ok": bool(verdict.get("ok")),
        "passed": verdict.get("passed"),
        "total": verdict.get("total"),
        "mode": verdict.get("mode"),
        "model": verdict.get("model"),
        "latency_s": verdict.get("latency_s"),
        "error": verdict.get("error") or
                 (p.stderr or "").strip()[-200:] or None,
        "verify": verdict.get("verify"),
        "usage": (verdict.get("results") or [{}])[0].get("usage"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--repo-root", required=True)
    ap.add_argument("--out", required=True,
                    help="output prefix (writes <out>.json + <out>.md)")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--classes", default="summary,structured_extract")
    args = ap.parse_args()

    repo_root = Path(args.repo_root).resolve()
    corpus = load_corpus(Path(args.corpus))
    classes = {c.strip() for c in args.classes.split(",") if c.strip()}
    corpus = [c for c in corpus if c["task_class"] in classes]
    if args.limit:
        corpus = corpus[: args.limit]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / (out.name + "-work")
    work.mkdir(parents=True, exist_ok=True)
    hermes_home = work / "hermes_home"

    results = []
    for i, item in enumerate(corpus, 1):
        print(f"[{i}/{len(corpus)}] {item['card_id']} "
              f"({item['task_class']})", flush=True)
        try:
            results.append(run_item(item, repo_root, work, hermes_home,
                                    args.model, args.timeout))
        except Exception as e:
            results.append({
                "card_id": item["card_id"], "task_class": item["task_class"],
                "rc": -1, "ok": False, "error": f"eval harness: {e}",
            })

    by_class = {}
    for r in results:
        s = by_class.setdefault(r["task_class"], {"n": 0, "ok": 0,
                                                  "wall": 0.0})
        s["n"] += 1
        s["ok"] += 1 if r.get("ok") else 0
        s["wall"] += float(r.get("wall_s") or 0)
    summary = {
        "corpus": str(args.corpus),
        "model": args.model,
        "items": len(results),
        "passed": sum(1 for r in results if r.get("ok")),
        "by_class": by_class,
        "results": results,
    }
    out.with_suffix(".json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")

    lines = [
        f"# Hermes bounded-class eval — {out.name}",
        "",
        f"- corpus: `{args.corpus}` ({len(results)} items)",
        f"- model: `{args.model}` · toolsets: none (`-t \"\"`) · mode: shadow",
        f"- pass: **{summary['passed']}/{len(results)}**",
        "",
        "| class | n | pass | avg wall |",
        "|---|---:|---:|---:|",
    ]
    for tc, s in sorted(by_class.items()):
        lines.append(f"| {tc} | {s['n']} | {s['ok']}/{s['n']} | "
                     f"{s['wall'] / max(1, s['n']):.1f}s |")
    lines += ["", "| card | class | prior | ok | latency | error |",
              "|---|---|---|---|---:|---|"]
    for r in results:
        err = str(r.get("error") or "")[:60].replace("|", "/")
        lines.append(
            f"| {r['card_id']} | {r['task_class']} | "
            f"{r.get('prior_executor') or '?'}/{r.get('prior_status') or '?'} | "
            f"{'PASS' if r.get('ok') else 'FAIL'} | "
            f"{r.get('latency_s') or r.get('wall_s') or '-'}s | {err} |")
    out.with_suffix(".md").write_text("\n".join(lines) + "\n",
                    encoding="utf-8")
    print(f"wrote {out}.json / {out}.md — "
          f"{summary['passed']}/{len(results)} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
