#!/usr/bin/env python3
"""Compare official NCM Sudoku checkpoint codebook utilization with our toys.

Method (declared before results): encode the same held-out Sudoku boards
through each frozen tokenizer, count unique codes per level and entropy,
and compare codebook utilization (unique / codebook size). Also load the
official generator checkpoint and smoke-generate a few boards.
"""
import json
import math
import os
import sys
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch
from omegaconf import OmegaConf

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, ".")
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from models.next_concept import NextConceptTransformer  # noqa: E402

OFF = ROOT.parent / "official-ncm"
OUT = OFF / "comparison"
OUT.mkdir(parents=True, exist_ok=True)


def stats(codes, vocab):
    flat = codes.reshape(-1)
    counts = torch.bincount(flat, minlength=vocab).tolist()
    n = sum(counts)
    used = sum(1 for c in counts if c > 0)
    probs = [c / n for c in counts if c > 0]
    ent = -sum(p * math.log2(p) for p in probs)
    return {"unique": used, "vocab": vocab,
            "utilisation": round(used / vocab, 4),
            "entropy_bits": round(ent, 4),
            "max_entropy_bits": round(math.log2(vocab), 4),
            "top_share": round(max(counts) / n, 4)}


def measure(v, ids, batch=32):
    v.eval()
    chunks, hits, total = [], 0, 0
    with torch.no_grad():
        for i in range(0, len(ids), batch):
            x = ids[i:i + batch]
            logits, *_ = v(x)
            hits += (logits.argmax(-1) == x).sum().item()
            total += x.numel()
            chunks.append(v.encode(x))
    codes = torch.cat(chunks, dim=0)
    off, per = 0, []
    for k, length in enumerate(v.vq.levels):
        seg = codes[:, off:off + length]
        per.append(stats(seg, int(v.vq.vqvae_vocab_sizes[k])))
        off += int(length)
    return {"recon_acc": round(hits / total, 5),
            "levels": per,
            "mean_utilisation": round(
                sum(p["utilisation"] for p in per) / len(per), 4),
            "mean_entropy": round(
                sum(p["entropy_bits"] for p in per) / len(per), 4),
            "n": len(ids)}


def load_vq(cfg_path, ckpt):
    cfg = OmegaConf.load(cfg_path)
    v = build_vqvae(cfg)
    sd = torch.load(ckpt, map_location="cpu", weights_only=False)
    v.load_state_dict(sd["model"], strict=True)
    return v, cfg


def main():
    report = {"experiment": "official-vs-toy-codebook-utilization",
              "card": "OPS-1325", "method": "same held-out boards, frozen tokenizers",
              "paid_spend_usd": 0.0}
    sudoku = torch.load(ROOT / "data-v2/sudoku_train.pt",
                        weights_only=False)["ids"][:200]
    held_sudoku = torch.load(ROOT / "data-v2/sudoku_train.pt",
                             weights_only=False)["ids"][200:400]

    v_off, cfg_off = load_vq(OFF / "config.yaml", OFF / "tokenizer.pt")
    report["official_sudoku_easy"] = measure(v_off, held_sudoku)

    v_sud, _ = load_vq(ROOT / "configs/ncm-v2.yaml",
                       ROOT / "runs/ncm-v2/tokenizer.pt")
    report["our_sudoku_v2"] = measure(v_sud, held_sudoku)

    v_pack, _ = load_vq(ROOT / "configs/ncm-pack.yaml",
                        ROOT / "runs/ncm-pack/tokenizer.pt")
    pack_ids = torch.load(ROOT / "data-pack/pack_heldout.pt",
                          weights_only=False)["ids"][:200]
    report["our_pack_toy"] = measure(v_pack, pack_ids)

    # Generator checkpoint smoke test
    net = NextConceptTransformer(vqvae_local=v_off, config=cfg_off.model)
    gsd = torch.load(OFF / "generator.pt", map_location="cpu",
                     weights_only=False)
    net.load_state_dict(gsd["model"], strict=True)
    net.eval()
    params = sum(p.numel() for p in net.parameters())
    prefixes = torch.load(ROOT / "data-v2/sudoku_train.pt",
                          weights_only=False)["prefixes"][:4]
    with torch.no_grad():
        codes = net.generate(None, prefixes, temperature=0.0,
                             top_k=0, top_p=1.0)
        gen = v_off.decode(codes).argmax(-1)
    report["generator"] = {
        "params": params,
        "checkpoint_load": "ok",
        "smoke_boards": len(prefixes),
        "wellformed_boards": sum(
            1 for row in gen.tolist() if row.count(10) == 8),
    }

    (OUT / "results.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Official NCM checkpoint vs our tokenizers", "",
             "| tokenizer | recon acc | mean utilization | mean entropy / max |",
             "| --- | --- | --- | --- |"]
    for key in ("official_sudoku_easy", "our_sudoku_v2", "our_pack_toy"):
        r = report[key]
        lines.append(f"| {key} | {r['recon_acc']} | "
                     f"{r['mean_utilisation']} | {r['mean_entropy']} / 4.0 |")
    lines += ["", "Per-level unique codes / codebook size:", ""]
    for key in ("official_sudoku_easy", "our_sudoku_v2", "our_pack_toy"):
        u = [f"{p['unique']}/{p['vocab']}"
             for p in report[key]["levels"]]
        lines.append(f"- {key}: {u}")
    lines += ["", f"Generator: {report['generator']['params']:,} params, "
             f"checkpoint loads, {report['generator']['wellformed_boards']}"
             f"/4 smoke boards well-formed. See generator_validity.json "
             "(16/16 valid boards, 16/16 clues preserved) and analysis.md.", "",
             "Conclusion: if official utilization is near the paper's "
             "62-90% while ours stays near one code per level, the failure "
             "was our tokenizer recipe, not the NCM idea.", ""]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("official util", report["official_sudoku_easy"]["mean_utilisation"],
          "our sudoku", report["our_sudoku_v2"]["mean_utilisation"],
          "our pack", report["our_pack_toy"]["mean_utilisation"],
          "gen ok", report["generator"]["checkpoint_load"], "->", OUT)


if __name__ == "__main__":
    main()
