#!/usr/bin/env python3
"""Probe BenchNest resources (LiteLLM, Ollama endpoints) and emit JSON.

Read-only. No secrets printed. Used by the grind loop to decide run-now vs queue.

Usage:
  python3 scripts/benchnest-probe.py
  python3 scripts/benchnest-probe.py --ollama http://100.75.102.88:11434 --litellm http://100.123.163.11:4000/v1
"""
from __future__ import annotations
import argparse, json, os, time, urllib.request

def get_json(url, timeout=5):
    req = urllib.request.Request(url, headers={"Accept":"application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def probe_ollama(base):
    out = {"kind":"resource","type":"ollama","url":base,"ok":False}
    t0=time.monotonic()
    try:
        tags = get_json(base.rstrip('/') + '/api/tags', timeout=5)
        models = tags.get('models') or []
        out.update({"ok":True,"latency_ms":int((time.monotonic()-t0)*1000),
                    "models":[{"name":m.get("name"),"size_gb":round((m.get("size") or 0)/1e9,2),
                               "quant":((m.get("details") or {}).get("quantization_level")),
                               "param":((m.get("details") or {}).get("parameter_size"))} for m in models]})
        # quick generate probe for tok/s (tiny)
        t1=time.monotonic()
        try:
            req = urllib.request.Request(base.rstrip('/') + '/api/generate',
                data=json.dumps({"model": (models[0]["name"] if models else "llama3.2:1b"), "prompt":"ok","stream":False,"options":{"num_predict":8}}).encode(),
                headers={"Content-Type":"application/json"})
            d=json.loads(urllib.request.urlopen(req, timeout=30).read())
            secs=max(0.1,time.monotonic()-t1)
            out["probe_toks_per_s"]=round((d.get("eval_count") or 0)/secs,2)
            out["probe_model"]=models[0]["name"] if models else None
        except Exception as e:
            out["probe_error"]=f"{type(e).__name__}"
    except Exception as e:
        out["error"]=f"{type(e).__name__}:{e}"[:200]
        out["latency_ms"]=int((time.monotonic()-t0)*1000)
    return out

def probe_litellm(base):
    out = {"kind":"resource","type":"litellm","url":base,"ok":False}
    t0=time.monotonic()
    # try health endpoints
    for path in ("/health/liveliness","/health","/v1/models"):
        try:
            req=urllib.request.Request(base.rstrip('/').replace('/v1','') + path, headers={"Accept":"application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                body=r.read()[:500]
                out.update({"ok":True,"status":r.status,"health_path":path,"latency_ms":int((time.monotonic()-t0)*1000)})
                return out
        except Exception:
            continue
    out["error"]="unreachable"
    out["latency_ms"]=int((time.monotonic()-t0)*1000)
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--ollama', action='append', default=[])
    ap.add_argument('--litellm', action='append', default=[])
    args=ap.parse_args()
    ollama = args.ollama or [os.environ.get('OLLAMA_URL','http://100.75.102.88:11434')]
    litellm = args.litellm or [os.environ.get('LITELLM_URL','http://100.123.163.11:4000/v1')]
    resources=[probe_litellm(u) for u in litellm] + [probe_ollama(u) for u in ollama]
    print(json.dumps({"ok":True,"ts":time.strftime('%Y-%m-%dT%H:%M:%S%z'),"resources":resources}, indent=2))

if __name__=='__main__':
    main()
