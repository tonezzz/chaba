#!/usr/bin/env python3
"""LLM-score the THB news corpus on a Colab T4 (pack thb-news-sentiment-llm,
card OPS-2742).

Scores article titles from inputs/corpus.jsonl (GDELT artlist fetch,
fetch_thb_news_corpus.py) with the pre-staged Qwen3-8B NF4 snapshot —
the same weights/manifest/pin chain as devnest-model-slot-30m. Batched
10 titles per call for throughput; per-article scores stream to
out/article_scores.jsonl so a deadline stop loses nothing scored.

Aggregation mirrors news_sentiment.py's daily CSV contract:
  out/daily_sentiment_thb.csv  date,score,n_headlines  (score = mean
  of per-article -1/0/+1, baht-bullish positive — same sign convention
  as the lexicon scorer so sentiment_overlay_eval.py can consume it).

Sign convention (from news_sentiment.py ASSETS.thb.llm_dir):
  +1 = bullish THB = baht APPRECIATES vs USD; -1 = baht weakens.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

PIN_REPO_ID = "Qwen/Qwen3-8B"
PIN_REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
BATCH = 10

SYSTEM = (
    "You score financial news headlines for their directional meaning "
    "for the THAI BAHT vs USD exchange rate. Reply with ONLY a JSON "
    "array of integers, one per headline, in order: +1 if the headline "
    "is bullish for the baht (baht likely to APPRECIATE vs USD: BOT "
    "hawkishness/rate hikes, strong Thai data, capital inflows, "
    "tourism/recovery beats, USD weakness), -1 if bearish for the "
    "baht (BOT easing/cuts, USD strength, foreign outflows, Thai "
    "political/fiscal stress, weak data), 0 if neutral or not about "
    "the baht/USD-THB at all. Mixed en/th input; no commentary."
)


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


def verify_snapshot(model_dir: Path, manifest: dict) -> None:
    for name, rec in (manifest.get("files") or {}).items():
        p = model_dir / name
        if not p.is_file() or p.stat().st_size != int(rec["bytes"]):
            raise RuntimeError(f"model file missing/wrong size: {name}")
        if sha256_file(p) != rec["sha256"]:
            raise RuntimeError(f"model file hash mismatch: {name}")


def parse_scores(text: str, want: int):
    """Extract a JSON array of ints; tolerate code fences/prose."""
    t = text.strip()
    try:
        arr = json.loads(t)
    except json.JSONDecodeError:
        s, e = t.find("["), t.rfind("]")
        if s < 0 or e < s:
            return None
        inner = t[s:e + 1]
        # Qwen emits "+1" — invalid strict JSON (no leading plus). Strip
        # it, then fall back to bare int extraction for any other drift.
        inner = re.sub(r"\+(\d)", r"\1", inner)
        try:
            arr = json.loads(inner)
        except json.JSONDecodeError:
            nums = re.findall(r"[+-]?\d+", inner)
            if not nums:
                return None
            arr = [int(n) for n in nums]
    if not isinstance(arr, list):
        return None
    out = []
    for v in arr[:want]:
        try:
            iv = int(v)
        except (TypeError, ValueError):
            iv = 0
        out.append(1 if iv > 0 else (-1 if iv < 0 else 0))
    while len(out) < want:
        out.append(0)
    return out[:want]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-seconds", type=float, default=3300)
    args = ap.parse_args()

    rows = [json.loads(l) for l in
            args.corpus.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        print("empty corpus — nothing to score", flush=True)
        return 2

    import torch
    from transformers import (AutoModelForCausalLM, AutoTokenizer,
                              BitsAndBytesConfig)

    manifest = json.loads(args.manifest.read_text())
    if manifest.get("repo_id") != PIN_REPO_ID or \
            manifest.get("revision") != PIN_REVISION:
        raise RuntimeError("manifest pin mismatch")
    verify_snapshot(args.model_dir, manifest)

    tok = AutoTokenizer.from_pretrained(
        str(args.model_dir), local_files_only=True,
        trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        str(args.model_dir), local_files_only=True,
        trust_remote_code=False, torch_dtype=torch.float16,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True),
        device_map="auto", low_cpu_mem_usage=True)
    model.eval()
    device = model.get_input_embeddings().weight.device
    if device.type != "cuda":
        raise RuntimeError(f"model not on CUDA: {device}")

    args.out.mkdir(parents=True, exist_ok=True)
    scores_path = args.out / "article_scores.jsonl"
    deadline = time.monotonic() + args.max_seconds
    scored = failed = 0
    t0 = time.monotonic()

    batches = [rows[i:i + BATCH] for i in range(0, len(rows), BATCH)]
    with scores_path.open("a", encoding="utf-8") as sf:
        for bi, batch in enumerate(batches):
            if time.monotonic() > deadline:
                print(f"deadline — stopping at batch {bi}/{len(batches)}",
                      flush=True)
                break
            listing = "\n".join(
                f"{j + 1}. [{r.get('lang', 'en')}] {r['title']}"
                for j, r in enumerate(batch))
            msgs = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content":
                 f"Score these {len(batch)} headlines.\n{listing}\n"
                 "Return ONLY the JSON array."},
            ]
            enc = tok.apply_chat_template(
                msgs, tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
                return_dict=True)
            enc = {k: v.to(device) for k, v in enc.items()}
            with torch.inference_mode():
                out = model.generate(
                    **enc, do_sample=False, max_new_tokens=64)
            text = tok.decode(out[0][enc["input_ids"].shape[-1]:],
                              skip_special_tokens=True)
            scores = parse_scores(text, len(batch))
            if scores is None:
                failed += len(batch)
                print(f"batch {bi}: unparseable -> {text[:120]!r}",
                      flush=True)
            else:
                for r, s in zip(batch, scores):
                    sf.write(json.dumps(
                        {"date": r["date"], "title": r["title"][:200],
                         "source": r.get("source", ""),
                         "lang": r.get("lang", "en"),
                         "score": s}, ensure_ascii=False) + "\n")
                    scored += 1
            sf.flush()
            del enc, out
            torch.cuda.empty_cache()
            if bi % 20 == 0:
                print(f"batch {bi}/{len(batches)} scored={scored}",
                      flush=True)

    # aggregate per-day mean score -> daily CSV contract
    by_day: dict[str, list] = {}
    if scores_path.exists():
        for l in scores_path.read_text(encoding="utf-8").splitlines():
            if not l.strip():
                continue
            try:
                rec = json.loads(l)
            except json.JSONDecodeError:
                continue
            by_day.setdefault(rec["date"], []).append(rec["score"])
    daily = args.out / "daily_sentiment_thb.csv"
    with daily.open("w", encoding="utf-8") as f:
        f.write("date,score,n_headlines\n")
        for d in sorted(by_day):
            v = by_day[d]
            f.write(f"{d},{sum(v) / len(v):+.4f},{len(v)}\n")

    elapsed = round(time.monotonic() - t0, 1)
    metrics = {
        "kind": "thb-news-sentiment-llm",
        "model": manifest["repo_id"], "revision": manifest["revision"],
        "device": torch.cuda.get_device_name(0),
        "corpus_rows": len(rows), "scored": scored, "failed": failed,
        "days": len(by_day), "wall_s": elapsed,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    (args.out / "metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n")
    verdict = {
        "status": "pass" if scored else "fail",
        "scored": scored, "days": len(by_day),
        "note": "per-day mean of LLM article scores; sign + = baht "
                "bullish (appreciation), same as lexicon contract",
    }
    (args.out / "verdict.json").write_text(
        json.dumps(verdict, indent=2, sort_keys=True) + "\n")
    (args.out / "report.md").write_text(
        "# THB news sentiment — LLM backfill\n\n"
        f"- scored {scored}/{len(rows)} articles across {len(by_day)} days\n"
        f"- wall {elapsed}s on {metrics['device']}\n"
        "- outputs: daily_sentiment_thb.csv (date,score,n_headlines), "
        "article_scores.jsonl\n")
    print(json.dumps(metrics, sort_keys=True), flush=True)
    return 0 if scored else 2


if __name__ == "__main__":
    raise SystemExit(main())
