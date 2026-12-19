#!/usr/bin/env python3
"""lib_bench — fleet library-evaluation harness (BEN-2520).

Runs registered kernel benchmarks against real extracted matrices in
~/lib-bench/assets/, times each candidate impl (warmup separated,
median-of-N, end-to-end incl. transfer), checks predictive parity, and
writes ~/lib-bench/results/<host>.json.

Kernels v1:
  gbdt_fit      sklearn-HGB vs xgboost-hist cpu vs xgboost cuda
  knn_predict   sklearn NearestNeighbors vs faiss-cpu vs numpy brute
  data_load     pandas vs polars read_csv + frame ops
  rolling_feats pandas rolling vs bottleneck vs numpy-cumsum

Usage:  python3 lib_bench.py [--assets DIR] [--out FILE] [--reps N]
        [--kernels a,b,c] [--stress N]
Env:    LIB_BENCH_REPS overrides --reps (default 5).
        LIB_BENCH_STRESS overrides --stress (default 0 = idle timing).

--stress N spawns N CPU burner processes for the whole run — the
RUN-1b lesson (2026-12-15) is that threaded numeric libs have
catastrophic tail latency under oversubscription while others degrade
gracefully, so candidates should be timed both idle and contended
before a winner is declared. Results record host loadavg + stress
worker count so contended runs are never mistaken for idle ones.
"""
import argparse
import json
import os
import platform
import socket
import subprocess
import sys
import time
import traceback

import numpy as np

ASSETS = os.path.expanduser("~/lib-bench/assets")
REPS = int(os.environ.get("LIB_BENCH_REPS", "5"))
STRESS = int(os.environ.get("LIB_BENCH_STRESS", "0"))


_BURN_SRC = "x=0\nwhile True:\n x=(x*2654435761+1)%(2**32)\n"


def start_stress(n):
    """Spawn n CPU burner subprocesses; caller must terminate them."""
    return [subprocess.Popen(
        [sys.executable, "-c", _BURN_SRC],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(n)]


def host_meta():
    """Environment record — RUN-1b lesson: bench results MUST carry
    host load or contended timings get mistaken for idle ones."""
    try:
        with open("/proc/cpuinfo") as f:
            model = next((l.split(":", 1)[1].strip() for l in f
                          if l.startswith("model name")), "unknown")
    except Exception:
        model = platform.processor() or "unknown"
    try:
        with open("/proc/meminfo") as f:
            mem_total = next(int(l.split()[1]) for l in f
                             if l.startswith("MemTotal"))
    except Exception:
        mem_total = None
    return {"loadavg": [round(x, 2) for x in os.getloadavg()],
            "cpu_model": model,
            "mem_total_kb": mem_total}


def bench(fn, reps=REPS):
    """Warmup once, then time `reps` runs -> median/min."""
    try:
        fn()  # warmup (also surfaces errors early)
    except Exception:
        return {"error": traceback.format_exc()[-400:]}
    ts = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t0)
    return {"median_s": round(float(np.median(ts)), 4),
            "min_s": round(float(min(ts)), 4),
            "all_s": [round(t, 4) for t in ts]}


def rank_corr(a, b):
    import pandas as pd
    return round(float(pd.Series(a).corr(
        pd.Series(b), method="spearman")), 4)


def nvidia_gpu_present():
    """Gate for CUDA impls — xgboost device='cuda' silently falls back to
    CPU on hosts without an NVIDIA GPU, producing bogus 'cuda' timings
    (observed 2026-12-15: tony-dell/tony-macbook have AMD iGPUs only)."""
    import shutil
    import subprocess
    if not shutil.which("nvidia-smi"):
        return False
    try:
        r = subprocess.run(
            ["nvidia-smi", "-L"], capture_output=True, timeout=10)
        return r.returncode == 0 and b"GPU" in r.stdout
    except Exception:
        return False


# ------------------------------------------------------------------ gbdt
def bench_gbdt(assets):
    z = np.load(f"{assets}/gbdt_matrix.npz", allow_pickle=True)
    Xtr, ytr, Xte = z["Xtr"], z["ytr"], z["Xte"]
    out = {"shape": list(Xtr.shape), "nan_frac": round(
        float(np.isnan(Xtr).mean()), 3), "impls": {}}
    preds = {}

    def sk_hgb():
        from sklearn.ensemble import HistGradientBoostingClassifier
        m = HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=40, l2_regularization=1.0,
            early_stopping=False)
        m.fit(Xtr, ytr)
        return m.predict_proba(Xte)[:, 1]
    out["impls"]["sklearn-HGB"] = bench(sk_hgb)
    try:
        preds["sklearn-HGB"] = sk_hgb()
    except Exception:
        pass

    def xgb_cpu():
        from xgboost import XGBClassifier
        m = XGBClassifier(n_estimators=200, learning_rate=0.05,
                          max_depth=6, min_child_weight=40,
                          reg_lambda=1.0, tree_method="hist",
                          device="cpu", n_jobs=os.cpu_count() or 4,
                          eval_metric="logloss", verbosity=0)
        m.fit(Xtr, ytr)
        return m.predict_proba(Xte)[:, 1]
    out["impls"]["xgboost-cpu"] = bench(xgb_cpu)
    try:
        preds["xgboost-cpu"] = xgb_cpu()
    except Exception:
        pass

    def xgb_cuda():
        from xgboost import XGBClassifier
        m = XGBClassifier(n_estimators=200, learning_rate=0.05,
                          max_depth=6, min_child_weight=40,
                          reg_lambda=1.0, tree_method="hist",
                          device="cuda", n_jobs=os.cpu_count() or 4,
                          eval_metric="logloss", verbosity=0)
        m.fit(Xtr, ytr)
        return m.predict_proba(Xte)[:, 1]
    if not nvidia_gpu_present():
        out["impls"]["xgboost-cuda"] = {
            "skipped": "no NVIDIA GPU (nvidia-smi absent/failed)"}
    else:
        r = bench(xgb_cuda)
        if "error" not in r:
            out["impls"]["xgboost-cuda"] = r
            try:
                preds["xgboost-cuda"] = xgb_cuda()
            except Exception:
                pass
        else:
            out["impls"]["xgboost-cuda"] = {"skipped": r["error"][-160:]}

    keys = list(preds)
    if len(keys) >= 2:
        base = preds[keys[0]]
        out["parity_spearman_vs_first"] = {
            k: rank_corr(base, preds[k]) for k in keys[1:]}
    return out


# ------------------------------------------------------------------ knn
def bench_knn(assets):
    z = np.load(f"{assets}/knn_matrix.npz")
    Xtr, Xq = z["Xtr"], z["Xq"]
    out = {"shape": [list(Xtr.shape), list(Xq.shape)], "impls": {}}

    def sk_nn():
        from sklearn.neighbors import NearestNeighbors
        nn = NearestNeighbors(n_neighbors=20).fit(Xtr)
        return nn.kneighbors(Xq)[0]
    out["impls"]["sklearn-NN"] = bench(sk_nn)
    try:
        d_sk = sk_nn()
    except Exception:
        d_sk = None

    def np_brute():
        # pairwise L2 via broadcasting in chunks (memory-safe)
        d = np.empty((len(Xq), len(Xtr)))
        for i in range(0, len(Xq), 64):
            diff = Xq[i:i + 64, None, :] - Xtr[None, :, :]
            d[i:i + 64] = np.sqrt((diff ** 2).sum(-1))
        idx = np.argsort(d, axis=1)[:, :20]
        return np.take_along_axis(d, idx, axis=1)
    out["impls"]["numpy-brute"] = bench(np_brute)
    try:
        d_np = np_brute()
    except Exception:
        d_np = None

    def faiss_idx():
        import faiss
        idx = faiss.IndexFlatL2(Xtr.shape[1])
        idx.add(Xtr.astype(np.float32))
        return idx.search(Xq.astype(np.float32), 20)[0]
    r = bench(faiss_idx)
    if "error" not in r:
        out["impls"]["faiss-cpu"] = r
    else:
        out["impls"]["faiss-cpu"] = {"skipped": r["error"][-160:]}

    if d_sk is not None and d_np is not None:
        out["parity_maxabsdist"] = round(
            float(np.abs(np.sort(d_sk, 1) - np.sort(d_np, 1)).max()), 6)
    return out


# ------------------------------------------------------------------ load
def bench_load(assets):
    path = f"{assets}/load_matrix.csv"
    out = {"file": os.path.basename(path),
           "size_mb": round(os.path.getsize(path) / 1e6, 2),
           "impls": {}}

    def pd_load():
        import pandas as pd
        df = pd.read_csv(path)
        return len(df), float(df.iloc[:, 1].mean())
    out["impls"]["pandas"] = bench(pd_load, reps=3)

    def pl_load():
        import polars as pl
        df = pl.read_csv(path)
        return df.height, float(df[df.columns[1]].mean())
    r = bench(pl_load, reps=3)
    if "error" not in r:
        out["impls"]["polars"] = r
    else:
        out["impls"]["polars"] = {"skipped": r["error"][-160:]}
    try:
        n_pd, m_pd = pd_load()
        n_pl, m_pl = pl_load()
        out["parity"] = {"nrows_equal": bool(n_pd == n_pl),
                         "mean_rel_diff": round(
                             float(abs(m_pd - m_pl)
                                   / max(abs(m_pd), 1e-12)), 12)}
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- rolling
def bench_rolling(assets):
    z = np.load(f"{assets}/rolling_matrix.npz")
    x = z["xau"]
    out = {"n": int(len(x)), "impls": {}}

    def pd_roll():
        import pandas as pd
        s = pd.Series(x)
        return s.rolling(20).mean().iloc[-1], s.rolling(60).std().iloc[-1]
    out["impls"]["pandas"] = bench(pd_roll)
    try:
        out["pandas_ref"] = pd_roll()
    except Exception:
        pass

    def bn_roll():
        import bottleneck as bn
        return float(bn.move_mean(x, 20, min_count=20)[-1]), \
            float(bn.move_std(x, 60, min_count=60)[-1])
    r = bench(bn_roll)
    if "error" not in r:
        out["impls"]["bottleneck"] = r
        try:
            bm, bs = bn_roll()
            pm, ps = out.get("pandas_ref", (np.nan, np.nan))
            out["parity_maxdiff"] = round(max(
                abs(bm - pm), abs(bs - ps)), 10)
        except Exception:
            pass
    else:
        out["impls"]["bottleneck"] = {"skipped": r["error"][-160:]}

    def np_roll():
        c = np.cumsum(np.insert(x, 0, 0.0))
        m = (c[20:] - c[:-20]) / 20.0
        m2 = (np.cumsum(np.insert(x * x, 0, 0.0))[60:]
              - np.cumsum(np.insert(x * x, 0, 0.0))[:-60]) / 60.0
        return float(m[-1]), float(np.sqrt(max(m2[-1]
                        - ((c[60:] - c[:-60]) / 60.0)[-1] ** 2, 0)))
    out["impls"]["numpy-cumsum"] = bench(np_roll)
    return out


# Kernel registry — each entry declares the bench fn, its fixture
# assets, and the parity gate applied to its result. "parity" specs:
#   spearman_min  all values in <field> must be >= min
#   maxabs_max    <field> must be <= max
#   maxdiff_max   <field> must be <= max
#   relmax_max    <field> (dict of rel diffs) all <= max
#   none          timing-only kernel, no parity gate
KERNELS = {
    "gbdt_fit": {
        "fn": bench_gbdt,
        "title": "GBDT fit+predict (walk-forward matrix)",
        "assets": ["gbdt_matrix.npz"],
        "parity": {"type": "spearman_min", "min": 0.6,
                   "field": "parity_spearman_vs_first"},
    },
    "knn_predict": {
        "fn": bench_knn,
        "title": "kNN query (8000x6 train, 400 queries)",
        "assets": ["knn_matrix.npz"],
        "parity": {"type": "maxabs_max", "max": 1e-4,
                   "field": "parity_maxabsdist"},
    },
    "data_load": {
        "fn": bench_load,
        "title": "CSV ingest + frame op",
        "assets": ["load_matrix.csv"],
        "parity": {"type": "relmax_max", "max": 1e-9,
                   "field": "parity"},
    },
    "rolling_feats": {
        "fn": bench_rolling,
        "title": "rolling mean/std on return series",
        "assets": ["rolling_matrix.npz"],
        "parity": {"type": "maxdiff_max", "max": 1e-2,
                   "field": "parity_maxdiff"},
    },
}


def gate_parity(spec, kres):
    """Apply a kernel's parity spec to its bench result -> verdict dict."""
    t = spec["type"]
    if t == "none":
        return {"pass": None, "note": "timing-only kernel"}
    if t == "spearman_min":
        vals = (kres.get(spec["field"]) or {}).values()
        vals = [v for v in vals if v is not None]
        if not vals:
            return {"pass": None, "note": "no comparable impls"}
        worst = min(vals)
        return {"pass": bool(worst >= spec["min"]), "metric": "spearman",
                "worst": worst, "min_required": spec["min"]}
    if t == "maxabs_max":
        v = kres.get(spec["field"])
        if v is None:
            return {"pass": None, "note": "no parity metric"}
        return {"pass": bool(v <= spec["max"]), "metric": "maxabsdist",
                "value": v, "max_allowed": spec["max"]}
    if t == "maxdiff_max":
        v = kres.get(spec["field"])
        if v is None:
            return {"pass": None, "note": "no parity metric"}
        return {"pass": bool(v <= spec["max"]), "metric": "maxdiff",
                "value": v, "max_allowed": spec["max"]}
    if t == "relmax_max":
        p = kres.get(spec["field"]) or {}
        rel = p.get("mean_rel_diff")
        ok_rows = p.get("nrows_equal")
        if rel is None or ok_rows is None:
            return {"pass": None, "note": "no parity metric"}
        return {"pass": bool(bool(ok_rows) and rel <= spec["max"]),
                "metric": "mean_rel_diff", "value": rel,
                "nrows_equal": ok_rows, "max_allowed": spec["max"]}
    return {"pass": None, "note": f"unknown parity type {t}"}


def _json_default(o):
    """Serialize numpy scalars (np.bool_/np.float64 edge cases)."""
    item = getattr(o, "item", None)
    if callable(item):
        return item()
    return str(o)


def main():
    global REPS, STRESS
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", default=ASSETS)
    ap.add_argument("--out", default=None)
    ap.add_argument("--reps", type=int, default=REPS)
    ap.add_argument("--stress", type=int, default=STRESS,
                    help="CPU burner processes for contended timing")
    ap.add_argument("--kernels", default=",".join(KERNELS))
    args = ap.parse_args()

    REPS = args.reps
    STRESS = args.stress
    burners = start_stress(STRESS) if STRESS > 0 else []
    try:
        results = {
            "host": socket.gethostname(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            **host_meta(),
            "stress_workers": STRESS,
            "reps": REPS,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "kernels": {},
        }
        try:
            import torch
            results["torch"] = {"version": torch.__version__,
                                "cuda": torch.cuda.is_available()}
        except Exception:
            pass
        for k in [k.strip() for k in args.kernels.split(",") if k.strip()]:
            entry = KERNELS.get(k)
            if entry is None:
                results["kernels"][k] = {"error": "unknown kernel"}
                continue
            try:
                kres = entry["fn"](args.assets)
                kres["parity_gate"] = gate_parity(entry["parity"], kres)
                results["kernels"][k] = kres
            except Exception:
                results["kernels"][k] = {"error": traceback.format_exc()[-400:]}
            med = {i: v.get("median_s") for i, v in
                   results["kernels"][k].get("impls", {}).items()}
            pg = results["kernels"][k].get("parity_gate", {})
            print(f"[{results['host']}] {k}: {med} parity={pg.get('pass')}",
                  flush=True)

        out = args.out or os.path.expanduser(
            f"~/lib-bench/results/{results['host']}.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w") as f:
            json.dump(results, f, indent=1, default=_json_default)
        print(f"wrote {out}")
    finally:
        for p in burners:
            p.terminate()


if __name__ == "__main__":
    main()
