#!/usr/bin/env python3
"""gpu-probe.py — one-off VRAM/latency probe for the omen GPU rerank leg.

Answers: can BAAI/bge-reranker-v2-m3 serve on omen's GTX 1650 (4GB)
alongside the resident ollama llama-servers, and at what ms/pair?

Run on omen: ~/.local/share/chaba-ml-gpu-venv/bin/python gpu-probe.py
Tries fp16 first (VRAM-tight), falls back to reporting OOM. Does NOT
touch bge-rerank.service or any unit — standalone probe, exits.
"""
import time

MODEL = "BAAI/bge-reranker-v2-m3"
MAX_LEN = 320
N_PAIRS = 32


def main():
    import torch
    from transformers import (AutoModelForSequenceClassification,
                              AutoTokenizer)

    free0 = torch.cuda.mem_get_info()[0] / 2**20 if torch.cuda.is_available() else 0
    print(f"cuda available={torch.cuda.is_available()} free_vram={free0:.0f}MiB",
          flush=True)
    if not torch.cuda.is_available():
        return

    tok = AutoTokenizer.from_pretrained(MODEL)
    for dtype, tag in [(torch.float16, "fp16"), (torch.float32, "fp32")]:
        try:
            model = AutoModelForSequenceClassification.from_pretrained(
                MODEL, torch_dtype=dtype).cuda().eval()
        except Exception as e:
            print(f"{tag}: load FAILED {type(e).__name__}: {str(e)[:160]}",
                  flush=True)
            torch.cuda.empty_cache()
            continue
        used = (torch.cuda.mem_get_info()[1] - torch.cuda.mem_get_info()[0]) / 2**20
        print(f"{tag}: loaded, vram_used={used:.0f}MiB", flush=True)

        pairs = [("what is the flood situation in bangkok",
                  "ถนน 18 สาย น้ำท่วม กทม รายงานสถานการณ์ล่าสุด")
                 ] * N_PAIRS
        # warmup
        with torch.no_grad():
            b = tok(pairs[:8], padding=True, truncation=True,
                    max_length=MAX_LEN, return_tensors="pt").to("cuda")
            model(**b)
        torch.cuda.synchronize()
        t0 = time.monotonic()
        with torch.no_grad():
            for i in range(0, N_PAIRS, 8):
                b = tok(pairs[i:i + 8], padding=True, truncation=True,
                        max_length=MAX_LEN, return_tensors="pt").to("cuda")
                model(**b)
        torch.cuda.synchronize()
        dt = time.monotonic() - t0
        print(f"{tag}: {N_PAIRS} pairs in {dt:.2f}s = "
              f"{dt / N_PAIRS * 1000:.0f}ms/pair", flush=True)
        del model
        torch.cuda.empty_cache()
        break  # fp16 success is enough; don't also burn fp32 VRAM time


if __name__ == "__main__":
    main()
