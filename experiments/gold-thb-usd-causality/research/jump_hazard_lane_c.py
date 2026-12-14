"""Lane C — deep-learning bake-off for the gold jump-hazard card.

CPU torch (venv-dl on tony-dell). Same monthly walk-forward windows and
labels as jump_hazard.py (imported as jh / la). Honest prior: ~287 h5
OOS events is thin for DL — expect overfit; results reported as-is.

Models (all h5 label; h1 skipped — events too thin for NN):
  cnn1d_h5 : 1D CNN over trailing 60 daily xau log-returns.
  gaf_cnn_h5: Gramian Angular Field (30d window -> 32x32) -> tiny 2D CNN.
  ae_h5    : autoencoder on the 14 B_credit features; score =
             reconstruction MSE (unsupervised anomaly, no labels).

Metrics identical to lane A: decile lift, Brier, event-study
enrichment, all on pooled OOS.

Usage:
  ~/gold-jump-bakeoff/venv-dl/bin/python research/jump_hazard_lane_c.py \
      --data ~/gold-jump-bakeoff/data --out ~/gold-jump-bakeoff/laneC
"""
import argparse
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
torch = None

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "research"))
import jump_hazard as jh  # noqa: E402
import jump_hazard_lane_a as la  # noqa: E402

W_RET = 60      # cnn1d window (trading days)
W_GAF = 30      # gaf window
GAF_N = 32      # gaf image size
EPOCHS = 10
LR = 1e-3
B_FEATS = jh.PHASE2_FEATURES
H = 5


def build_xy(df, kind):
    "Return (X_all, y_all, valid_mask) aligned to df rows."""
    r = df["xau_ret"].values
    y = df[f"y_up_h{H}"].values
    n = len(df)
    if kind == "cnn1d":
        X = np.full((n, W_RET), np.nan)
        for i in range(W_RET - 1, n):
            X[i] = r[i - W_RET + 1:i + 1]
    elif kind == "gaf":
        X = np.full((n, GAF_N, GAF_N), np.nan)
        for i in range(W_GAF - 1, n):
            X[i] = gaf_image(r[i - W_GAF + 1:i + 1], GAF_N)
    else:  # ae
        X = df[B_FEATS].values.astype(float)
    return X, y


def gaf_image(window, n):
    "Gramian Angular Field of a return window, resized to n x n."""
    w = np.asarray(window, dtype=float)
    w = w[np.isfinite(w)]
    if len(w) < W_GAF // 2:
        return np.full((n, n), np.nan)
    # pad/truncate to W_GAF
    if len(w) < W_GAF:
        w = np.pad(w, (W_GAF - len(w), 0), mode="edge")
    w = w[-W_GAF:]
    # min-max to [-1,1] then arccos -> angular encoding
    lo, hi = w.min(), w.max()
    if hi - lo < 1e-12:
        return np.zeros((n, n), dtype=np.float32)
    wn = 2 * (w - lo) / (hi - lo) - 1
    phi = np.arccos(np.clip(wn, -1, 1))
    # downsample angular series to n points
    idx = np.linspace(0, W_GAF - 1, n).astype(int)
    ph = phi[idx]
    G = np.cos(ph[:, None] + ph[None, :])  # GASF
    return G.astype(np.float32)


def make_cnn1d():
    import torch.nn as nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(
                nn.Conv1d(1, 16, 5, padding=2), nn.ReLU(),
                nn.MaxPool1d(2),
                nn.Conv1d(16, 32, 5, padding=2), nn.ReLU(),
                nn.AdaptiveAvgPool1d(1), nn.Flatten(),
                nn.Linear(32, 1))

        def forward(self, x):
            return self.net(x).squeeze(-1)
    return Net()


def make_cnn2d():
    import torch.nn as nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.net = nn.Sequential(
                nn.Conv2d(1, 8, 3, padding=1), nn.ReLU(),
                nn.MaxPool2d(2),
                nn.Conv2d(8, 16, 3, padding=1), nn.ReLU(),
                nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                nn.Linear(16, 1))

        def forward(self, x):
            return self.net(x).squeeze(-1)
    return Net()


def make_ae():
    import torch.nn as nn

    class AE(nn.Module):
        def __init__(self, d):
            super().__init__()
            self.enc = nn.Sequential(nn.Linear(d, 7), nn.ReLU())
            self.dec = nn.Sequential(nn.Linear(7, d))

        def forward(self, x):
            return self.dec(self.enc(x))
    return AE(len(B_FEATS))


def train_predict(kind, Xtr, ytr, Xte, seed=0):
    "Monthly fit; returns test scores (higher = more jump-risk)."""
    import torch
    import torch.nn as nn
    torch.manual_seed(seed)
    np.random.seed(seed)
    dev = "cpu"
    # impute+standardize features for ae; returns/gaf are bounded already
    if kind == "ae":
        sd = np.nanstd(Xtr, axis=0) + 1e-9
        med = np.nanmedian(Xtr, axis=0)
        Xtr_i = Xtr.copy(); inds = np.where(np.isnan(Xtr_i))
        Xtr_i[inds] = np.take(med, inds[1])
        Xte_i = Xte.copy(); inds = np.where(np.isnan(Xte_i))
        Xte_i[inds] = np.take(med, inds[1])
        Xtr_s = (Xtr_i - med) / sd
        Xte_s = (Xte_i - med) / sd
        Xtr_t = torch.tensor(Xtr_s, dtype=torch.float32)
        Xte_t = torch.tensor(Xte_s, dtype=torch.float32)
        net = make_ae().to(dev)
        opt = torch.optim.Adam(net.parameters(), lr=LR)
        lossf = nn.MSELoss()
        n = len(Xtr_t)
        bs = 256
        for ep in range(EPOCHS):
            perm = torch.randperm(n)
            for b in range(0, n, bs):
                idx = perm[b:b + bs]
                opt.zero_grad()
                loss = lossf(net(Xtr_t[idx]), Xtr_t[idx])
                loss.backward()
                opt.step()
        with torch.no_grad():
            rec = net(Xte_t)
            mse = ((rec - Xte_t) ** 2).mean(dim=1).numpy()
        return mse
    # classifier kinds
    if kind == "cnn1d":
        # scale only (keep vol level — it IS the signal); nan->0
        def prep(A):
            A = np.nan_to_num(A, nan=0.0) / 0.02
            return A.astype(np.float32)
        Xtr_p = prep(Xtr).reshape(-1, 1, W_RET)
        Xte_p = prep(Xte).reshape(-1, 1, W_RET)
        net = make_cnn1d().to(dev)
        lossf = nn.BCEWithLogitsLoss()
    elif kind == "gaf":
        def prep2(A):
            A = A.copy()
            A = np.nan_to_num(A, nan=0.0)
            return A
        Xtr_p = prep2(Xtr)[:, None, :, :]
        Xte_p = prep2(Xte)[:, None, :, :]
        net = make_cnn2d().to(dev)
        lossf = nn.BCEWithLogitsLoss()
    else:
        raise ValueError(kind)
    Xtr_t = torch.tensor(Xtr_p, dtype=torch.float32)
    Xte_t = torch.tensor(Xte_p, dtype=torch.float32)
    ytr_t = torch.tensor(np.nan_to_num(ytr, nan=0.0), dtype=torch.float32)
    opt = torch.optim.Adam(net.parameters(), lr=LR)
    n = len(Xtr_t)
    bs = 128
    for ep in range(EPOCHS):
        perm = torch.randperm(n)
        for b in range(0, n, bs):
            idx = perm[b:b + bs]
            opt.zero_grad()
            logits = net(Xtr_t[idx])
            loss = lossf(logits, ytr_t[idx])
            loss.backward()
            opt.step()
    with torch.no_grad():
        logits = net(Xte_t).numpy()
    return 1 / (1 + np.exp(-logits))  # higher = more risk


def main():
    global torch, EPOCHS
    import torch  # noqa: F811
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=EPOCHS)
    args = ap.parse_args()
    EPOCHS = args.epochs
    data = Path(args.data)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"[laneC] data={data}")
    t0 = time.time()
    df = la.build_df(data)
    print(f"  df {len(df)} days ({time.time()-t0:.0f}s)")

    results = {}
    for kind in ("cnn1d", "gaf", "ae"):
        print(f"[laneC] building {kind} tensors...")
        X, y = build_xy(df, kind)
        scores = pd.Series(np.nan, index=df.index, dtype=float)
        months = list(la.month_slices(df))
        t = time.time()
        for mi, (month, tr, te) in enumerate(months):
            # train rows: valid features AND known label
            tr_ok = (~np.isnan(y[tr])) & (~np.isnan(X[tr]).all(axis=tuple(
                range(1, X.ndim))))
            tri = tr[tr_ok]
            te_ok = ~np.isnan(X[te]).all(axis=tuple(range(1, X.ndim)))
            if len(tri) < jh.MIN_TRAIN_DAYS // 2 or y[tri].sum() < jh.MIN_POS:
                continue
            # cap train size for speed (most recent TRAIN_DAYS already)
            try:
                p = train_predict(kind, X[tri], y[tri], X[te][te_ok],
                                  seed=mi)
                arr = np.full(len(te), np.nan)
                arr[te_ok] = p
                scores.iloc[te] = arr
            except Exception as e:  # noqa: BLE001
                print(f"  WARN {kind} {month}: {e}", file=sys.stderr)
            if (mi + 1) % 20 == 0:
                print(f"  {kind}: {mi+1}/{len(months)} months "
                      f"({time.time()-t:.0f}s)", flush=True)
        print(f"  {kind} done {time.time()-t:.0f}s, "
              f"{scores.notna().sum()} preds")
        results[kind] = scores
        scores.to_csv(outdir / f"laneC_{kind}_h5.csv")

    rep = {"generated_at": str(pd.Timestamp.now()),
           "data_span": [str(df.index.min().date()),
                         str(df.index.max().date())],
           "n_days": int(len(df)), "results": {}}
    score_df = pd.DataFrame(index=df.index)
    score_df["xau_ret"] = df["xau_ret"]
    score_df["y_up_h5"] = df["y_up_h5"]
    for kind, s in results.items():
        key = f"{kind}|h5"
        rep["results"][key] = la.score_metrics(df, s, 5)
        score_df[key.replace("|", "_")] = s
    score_df.to_csv(outdir / "laneC_scores.csv")
    (outdir / "laneC_report.json").write_text(
        json.dumps(rep, indent=2, default=str))
    print("\n=== laneC lift (top-decile) ===")
    for key, m in rep["results"].items():
        lt, br = m.get("lift"), m.get("brier")
        if lt:
            print(f"  {key}: lift={lt['lift_x_top_decile']} "
                  f"rate={lt['top_decile'].get('event_rate')} "
                  f"base={lt['base_rate']} n={lt['n_oos']} "
                  f"brier={br['brier_model'] if br else '-'}")
    print(f"[laneC] wrote {outdir}/laneC_report.json "
          f"({time.time()-t0:.0f}s total)")


if __name__ == "__main__":
    main()
