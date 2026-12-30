#!/usr/bin/env python3
"""vision-moondream-bench.py — cold/warm describe latency for moondream.

Card tei-cuda-leg-vram-budget ITEM 3 (decision support — no flip).
Mirrors ada-voice backend/vision_describe.py exactly: OpenAI-compat
POST {base}/v1/chat/completions, model=moondream, max_tokens=80, the
same describe prompt, image shrunk to <=800px JPEG q65 base64.

Endpoint (tailnet):
  omen GPU : http://100.75.102.88:11434/v1   (ollama, GTX 1650)

idc03 CPU was removed as a target 2026-12-30 (OPS-3744): moondream
serving is retired there and the local daemon is embedding-only.

Usage:
  python3 vision-moondream-bench.py --images /tmp/cam-*.jpg \
      --targets omen,idc03 [--warm 3] [--out result.json]

Cold = first call after an explicit unload (keep_alive=0 via native
/api/generate) so the model re-loads from disk into VRAM/RSS.
"""
import argparse
import base64
import glob
import io
import json
import statistics
import sys
import time
import urllib.request

PROMPT = (
    "This is a still frame from '{label}'. Describe it "
    "factually in 1-2 short sentences: people, vehicles, "
    "weather, anything notable or wrong. If it is dark, "
    "frozen, or shows an error screen, say so.")

TARGETS = {
    "omen":  "http://100.75.102.88:11434",
}
MODEL = "moondream"


def http_json(url, payload, timeout=180.0):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def shrink_jpeg(path, max_px=800, quality=65):
    """Mirror vision_describe._shrink; PIL optional — pass through if small."""
    raw = open(path, "rb").read()
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        im.thumbnail((max_px, max_px))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=quality)
        return buf.getvalue(), "image/jpeg"
    except Exception:
        return raw, "image/jpeg"


def describe(base, b64, mime, label, timeout=180.0):
    body = {
        "model": MODEL,
        "max_tokens": 80,
        "stream": False,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT.format(label=label)},
            {"type": "image_url",
             "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}],
    }
    t0 = time.time()
    d = http_json(f"{base}/v1/chat/completions", body, timeout=timeout)
    dt = time.time() - t0
    txt = (d.get("choices") or [{}])[0].get("message", {}).get("content", "")
    return dt, txt


def unload(base):
    """Ask ollama to drop the model (native API keep_alive=0)."""
    for ep in ("/api/generate", "/api/chat"):
        try:
            http_json(f"{base}{ep}",
                      {"model": MODEL, "keep_alive": 0,
                       "prompt": "", "messages": []},
                      timeout=15)
            return True
        except Exception:
            continue
    return False


def ps(base):
    try:
        d = http_json(f"{base}/api/ps", {}, timeout=10)
    except Exception:
        return {}
    for m in d.get("models", []):
        if m["name"].startswith(MODEL):
            return {"size_vram_gib": round(m.get("size_vram", 0) / 2**30, 2),
                    "size_gib": round(m.get("size", 0) / 2**30, 2),
                    "expires_at": m.get("expires_at")}
    return {}


def pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(p / 100 * len(xs))) - 1))]


def run_target(name, base, images, n_warm):
    res = {"endpoint": f"{base}/v1", "unload_ok": unload(base)}
    time.sleep(2)  # let the unload settle
    res["pre_ps"] = ps(base)
    cold, warm = [], []
    samples = []
    for i, (path, b64, mime) in enumerate(images):
        label = f"cam:{path.rsplit('/', 1)[-1]}"
        dt, txt = describe(base, b64, mime, label)
        rec = {"image": label, "cold": i == 0, "latency_s": round(dt, 2),
               "answer": txt[:160]}
        (cold if i == 0 else warm).append(dt)
        samples.append(rec)
        # a couple of warm calls on the first image too (it doubles as
        # cold->warm transition evidence)
        if i == 0:
            for _ in range(n_warm - 1):
                dt, _ = describe(base, b64, mime, label)
                warm.append(dt)
    # extra warm passes across all images
    for _ in range(max(0, n_warm - 1)):
        for path, b64, mime in images[1:]:
            label = f"cam:{path.rsplit('/', 1)[-1]}"
            dt, _ = describe(base, b64, mime, label)
            warm.append(dt)
    res["post_ps"] = ps(base)
    res["cold_s"] = round(cold[0], 2) if cold else None
    res["warm_n"] = len(warm)
    res["warm_p50_s"] = round(pct(warm, 50), 2) if warm else None
    res["warm_p95_s"] = round(pct(warm, 95), 2) if warm else None
    res["warm_mean_s"] = round(statistics.fmean(warm), 2) if warm else None
    res["samples"] = samples
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", nargs="+", required=True)
    ap.add_argument("--targets", default="omen,idc03")
    ap.add_argument("--warm", type=int, default=3)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    paths = []
    for pat in a.images:
        paths.extend(sorted(glob.glob(pat)))
    images = []
    for p in paths:
        data, mime = shrink_jpeg(p)
        images.append((p, base64.b64encode(data).decode(), mime))
    print(f"images: {[p for p, _, _ in images]}")

    out = {"model": MODEL, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                               time.gmtime()),
           "results": {}}
    for t in a.targets.split(","):
        base = TARGETS[t]
        print(f"== {t} ({base}) ==", flush=True)
        try:
            out["results"][t] = run_target(t, base, images, a.warm)
        except Exception as e:
            out["results"][t] = {"error": str(e)}
            print(f"  ERROR: {e}", file=sys.stderr)
        r = out["results"][t]
        print(f"  cold={r.get('cold_s')}s warm_p50={r.get('warm_p50_s')}s "
              f"p95={r.get('warm_p95_s')}s n={r.get('warm_n')} "
              f"vram={r.get('post_ps', {}).get('size_vram_gib')}")
    if a.out:
        json.dump(out, open(a.out, "w"), indent=2)
        print(f"-> {a.out}")


if __name__ == "__main__":
    main()
