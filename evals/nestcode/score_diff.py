#!/usr/bin/env python3
"""NestCode reference-diff scorer (OPS-3631).

Scores stage-2 generated code against the corpus record's
``reference_diff`` (the merged per-file diff). Token-level F1 between
the generated solution block and the diff's added lines — a content
metric independent of the self-graded pytest check.

Requires results rows produced with ``run_eval.py --store-raw``
(``stage2_raw`` field). Rows without it are carried through with
``diff_f1: null``.

Usage:
  python3 score_diff.py results-python-litellm-gemini.jsonl \
      --corpus corpus/subset-coding-20261228.jsonl
  # writes <results-stem>-scored.jsonl next to the input
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_CORPUS = os.path.join(REPO, "evals/nestcode/corpus")

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|[^\sA-Za-z0-9_]")


def tokens(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def f1(gen_tokens: list[str], ref_tokens: list[str]) -> dict:
    if not gen_tokens or not ref_tokens:
        return {"diff_f1": None, "diff_precision": None,
                "diff_recall": None, "gen_tokens": len(gen_tokens),
                "ref_tokens": len(ref_tokens)}
    g, r = Counter(gen_tokens), Counter(ref_tokens)
    overlap = sum((g & r).values())
    p = overlap / len(gen_tokens)
    rc = overlap / len(ref_tokens)
    f = 2 * p * rc / (p + rc) if (p + rc) else 0.0
    return {"diff_f1": round(f, 4), "diff_precision": round(p, 4),
            "diff_recall": round(rc, 4),
            "gen_tokens": len(gen_tokens), "ref_tokens": len(ref_tokens)}


def reference_code(diff_text: str) -> str:
    """Added lines of a unified diff, minus headers."""
    out = []
    for line in (diff_text or "").splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            out.append(line[1:])
    return "\n".join(out)


def first_code_block(raw: str, lang: str) -> str:
    m = re.search(rf"```{lang}\s*\n(.*?)```", raw or "", flags=re.S)
    if m:
        return m.group(1)
    # fall back to any fenced block, then raw text
    m = re.search(r"```[^\n]*\n(.*?)```", raw or "", flags=re.S)
    return m.group(1) if m else (raw or "")


def load_corpus_refs(corpus: str) -> dict[str, dict]:
    refs = {}
    paths = []
    if os.path.isfile(corpus):
        paths = [corpus]
    else:
        paths = [os.path.join(corpus, f) for f in sorted(os.listdir(corpus))
                 if f.endswith(".jsonl")]
    for path in paths:
        with open(path) as fh:
            for line in fh:
                rec = json.loads(line)
                if rec.get("reference_diff"):
                    refs[rec["task_key"]] = rec
    return refs


def score_file(results_path: str, refs: dict[str, dict]) -> tuple[str, list[dict]]:
    rows = []
    with open(results_path) as fh:
        for line in fh:
            row = json.loads(line)
            rec = refs.get(row.get("task_key"))
            raw = row.get("stage2_raw")
            if not rec or not raw:
                row["diff_f1"] = None
                row["diff_note"] = ("no stage2_raw — rerun with --store-raw"
                                    if raw is None else "no reference_diff")
                rows.append(row)
                continue
            lang = row.get("lang") or rec.get("lang_hint") or "python"
            fence_lang = "rust" if lang == "rust" else "python"
            gen = first_code_block(raw, fence_lang)
            ref = reference_code(rec["reference_diff"])
            row.update(f1(tokens(gen), tokens(ref)))
            rows.append(row)

    stem, ext = os.path.splitext(results_path)
    out_path = f"{stem}-scored{ext}"
    with open(out_path, "w") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    return out_path, rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+", help="results-*.jsonl files")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    args = ap.parse_args()

    refs = load_corpus_refs(args.corpus)
    print(f"[corpus] {len(refs)} records with reference_diff",
          file=sys.stderr)

    for path in args.results:
        out_path, rows = score_file(path, refs)
        scored = [r["diff_f1"] for r in rows if r.get("diff_f1") is not None]
        pytest_ok = sum(1 for r in rows
                        if (r.get("verify") or {}).get("ok"))
        n = len(rows)
        mean_f1 = (sum(scored) / len(scored)) if scored else 0.0
        print(f"{os.path.basename(path)}: n={n} scored={len(scored)} "
              f"pytest={pytest_ok}/{n} "
              f"mean_diff_f1={mean_f1:.3f} -> {out_path}")


if __name__ == "__main__":
    main()
