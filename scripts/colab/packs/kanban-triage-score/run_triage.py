#!/usr/bin/env python3
"""LLM-score the kanban backlog on a Colab T4 (pack kanban-triage-score,
card KNNB-3881 / KNB-3881).

Scores cards from inputs/cards.jsonl (board-api /cards dump, columns
backlog|review) with the pre-staged Qwen3-8B NF4 snapshot — same
weights/manifest/pin chain as thb-news-sentiment-llm. Batched 8 cards
per call; per-card scores stream to out/card_scores.jsonl so a deadline
stop keeps partial progress.

Per card the model returns {idx, readiness, executor, size, note}:
  readiness 0-3  (3 = dispatch-ready, 0 = not dispatchable)
  executor     devin | opencode | colab | manual | skip
  size         S | M | L
  note         <=12 word justification

Outputs are advisory artifacts only — Colab is credential-free, so
nothing here mutates the board. A fleet-side consumer can turn
card_scores.jsonl into board-api hints.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PIN_REPO_ID = "Qwen/Qwen3-8B"
PIN_REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
BATCH = 8

SYSTEM = (
    "You are a kanban triage scorer for an autonomous dev fleet. "
    "For each card decide how ready it is to dispatch to an agent.\n"
    "readiness: 3 = dispatch-ready now (concrete spec, clear target, "
    "no blockers); 2 = mostly ready (minor unknowns an agent can "
    "resolve); 1 = needs spec work or a human decision first; "
    "0 = not dispatchable (fixture/umbrella/stale/blocked-on-human).\n"
    "executor: devin = needs repo write access or Devin-only tools; "
    "opencode = bounded code task on cheap models; colab = GPU/LLM "
    "batch analysis producing artifacts only; manual = needs Tony's "
    "hands or a decision; skip = do not work on this.\n"
    "size: S <1h, M 1-4h, L >4h or multi-part.\n"
    "Reply with ONLY a JSON array of objects, one per card in order: "
    '{"idx": <1-based>, "readiness": <0-3>, "executor": "<one>", '
    '"size": "<S|M|L>", "note": "<=12 words"}. No commentary.'
)

EXECUTORS = {"devin", "opencode", "colab", "manual", "skip"}
SIZES = {"S", "M", "L"}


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


def parse_verdicts(text: str, want: int):
    """Extract a JSON array of verdict objects; tolerate fences/prose."""
    t = text.strip()
    arr = None
    for cand in (t, t[t.find("["):t.rfind("]") + 1] if "[" in t else ""):
        if not cand:
            continue
        try:
            arr = json.loads(cand)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(arr, list):
        return None
    out = []
    for v in arr[:want]:
        if not isinstance(v, dict):
            out.append(None)
            continue
        try:
            r = int(v.get("readiness", -1))
        except (TypeError, ValueError):
            r = -1
        ex = str(v.get("executor", "")).strip().lower()
        sz = str(v.get("size", "")).strip().upper()
        out.append({
            "readiness": max(0, min(3, r)) if r >= 0 else None,
            "executor": ex if ex in EXECUTORS else "skip",
            "size": sz if sz in SIZES else "M",
            "note": str(v.get("note", ""))[:140],
        })
    while len(out) < want:
        out.append(None)
    return out[:want]


def card_line(r: dict) -> str:
    tags = ",".join(r.get("tags") or [])
    spec = (r.get("spec") or "").replace("\n", " ")[:400]
    return (f"[{r.get('ref') or r.get('id')}] ({r.get('column')}, "
            f"pri={r.get('priority') or '-'}) {r.get('title')}\n"
            f"  tags: {tags or '-'}\n  spec: {spec}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--cards", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-seconds", type=float, default=3300)
    args = ap.parse_args()

    rows = [json.loads(l) for l in
            args.cards.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        print("empty cards input — nothing to score", flush=True)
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
    scores_path = args.out / "card_scores.jsonl"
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
            listing = "\n".join(card_line(r) for r in batch)
            msgs = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content":
                 f"Score these {len(batch)} cards.\n{listing}\n"
                 "Return ONLY the JSON array."},
            ]
            enc = tok.apply_chat_template(
                msgs, tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
                return_dict=True)
            enc = {k: v.to(device) for k, v in enc.items()}
            with torch.inference_mode():
                out = model.generate(
                    **enc, do_sample=False,
                    max_new_tokens=80 * len(batch))
            text = tok.decode(out[0][enc["input_ids"].shape[-1]:],
                              skip_special_tokens=True)
            verdicts = parse_verdicts(text, len(batch))
            if verdicts is None or all(v is None for v in verdicts):
                failed += len(batch)
                print(f"batch {bi}: unparseable -> {text[:160]!r}",
                      flush=True)
            else:
                for r, v in zip(batch, verdicts):
                    if v is None or v["readiness"] is None:
                        failed += 1
                        continue
                    sf.write(json.dumps({
                        "id": r.get("id"), "ref": r.get("ref"),
                        "column": r.get("column"),
                        "title": (r.get("title") or "")[:160],
                        "readiness": v["readiness"],
                        "executor": v["executor"],
                        "size": v["size"], "note": v["note"],
                    }, ensure_ascii=False) + "\n")
                    scored += 1
            sf.flush()
            del enc, out
            torch.cuda.empty_cache()
            if bi % 10 == 0:
                print(f"batch {bi}/{len(batches)} scored={scored}",
                      flush=True)

    # report
    recs = []
    if scores_path.exists():
        for l in scores_path.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    recs.append(json.loads(l))
                except json.JSONDecodeError:
                    continue
    by_r = Counter(str(x["readiness"]) for x in recs)
    by_e = Counter(x["executor"] for x in recs)
    by_s = Counter(x["size"] for x in recs)
    ready = sorted((x for x in recs if x["readiness"] == 3),
                   key=lambda x: (x["size"] != "S", x["ref"] or ""))

    elapsed = round(time.monotonic() - t0, 1)
    metrics = {
        "kind": "kanban-triage-score",
        "model": manifest["repo_id"], "revision": manifest["revision"],
        "device": torch.cuda.get_device_name(0),
        "input_cards": len(rows), "scored": scored, "failed": failed,
        "wall_s": elapsed,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    (args.out / "metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n")
    verdict = {
        "status": "pass" if scored else "fail",
        "scored": scored, "input_cards": len(rows),
        "note": "advisory scores only — no board mutation from Colab",
    }
    (args.out / "verdict.json").write_text(
        json.dumps(verdict, indent=2, sort_keys=True) + "\n")

    lines = [
        "# Kanban triage scores — Qwen3-8B on Colab T4\n",
        f"- scored {scored}/{len(rows)} cards in {elapsed}s "
        f"on {metrics['device']}\n",
        f"- readiness histogram: {dict(sorted(by_r.items()))}\n",
        f"- executor histogram: {dict(by_e.most_common())}\n",
        f"- size histogram: {dict(by_s.most_common())}\n",
        "\n## Top dispatch-ready (readiness=3)\n",
    ]
    for x in ready[:25]:
        lines.append(
            f"- {x.get('ref') or x.get('id')} [{x['size']}/{x['executor']}] "
            f"{x['title']} — {x['note']}\n")
    (args.out / "triage_report.md").write_text("".join(lines))
    print(json.dumps(metrics, sort_keys=True), flush=True)
    return 0 if scored else 2


if __name__ == "__main__":
    raise SystemExit(main())
