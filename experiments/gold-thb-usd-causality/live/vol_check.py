import pandas as pd, numpy as np, json, os
LAB = "/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"
EV = "/home/tony/gold-eval/data"
xau = pd.read_csv(f"{LAB}/xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
thb = pd.read_csv(f"{LAB}/usd_thb.csv", parse_dates=["date"]).set_index("date")
# prefer the collect.py-refreshed lab copy; ~/gold-eval cache is the
# legacy manual fallback (froze 2026-12-07)
_vp = f"{LAB}/gc_f_daily_vol.csv"
if not os.path.exists(_vp):
    _vp = f"{EV}/gc_f_daily_vol.csv"
vol = pd.read_csv(_vp, parse_dates=["date"]).set_index("date")
trades = json.load(open("/home/tony/gold-eval/paper/trades_insample.json"))

v = vol["volume"].astype(float)
vma = v.rolling(20).mean()
vr = (v / vma).dropna()

rt = []
cur = None
for t in trades:
    if t["side"] == "BUY":
        cur = {"buy": t}
    elif t["side"] == "SELL_GOLD" and cur:
        cur["sell"] = t
    elif t["side"] == "CONVERT" and cur and "sell" in cur:
        cur["conv"] = t
        rt.append(cur)
        cur = None

def vr_at(dstr, days=5):
    d = pd.Timestamp(dstr)
    s = vr.loc[:d].tail(days)
    return float(s.mean()) if len(s) else np.nan

print("%-10s %-10s %7s %8s %8s %7s" % ("buy", "sell", "vr_buy5", "vr_sell5", "vr_sell1", "pnl%"))
rows = []
for r in rt:
    b, s, c = r["buy"], r["sell"], r["conv"]
    vb = vr_at(b["date"]); vs5 = vr_at(s["date"]); vs1 = vr_at(s["date"], 1)
    rows.append((b["date"], s["date"], vb, vs5, vs1, c["pnl_pct"]))
    print("%-10s %-10s %7.2f %8.2f %8.2f %+7.2f" % rows[-1])

a = np.array([[r[2], r[3], r[4], r[5]] for r in rows])
for i, name in enumerate(["vr_buy5", "vr_sell5", "vr_sell1", "pnl%"]):
    col = a[:, i]
    ok = ~np.isnan(col)
    if ok.sum() > 3:
        print(f"corr({name}, pnl) = {np.corrcoef(col[ok], a[ok,3])[0,1]:+.2f} (n={ok.sum()})")

# distribution context: vol_ratio percentiles on all days
print("\nvol_ratio(5d mean) distribution: p10=%.2f p50=%.2f p90=%.2f" % tuple(
    np.percentile(vr.rolling(5).mean().dropna(), [10, 50, 90])))
