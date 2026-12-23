#!/usr/bin/env python3
"""Allocation backtest — do the sleeves diversify?
Sleves: SET5 near52w picks EW, VI book (pit:rank names minus ITC) EW,
gold_THB = XAUUSD*USDTHB, USDTHB cash leg, SET index bench.
Daily EW approximation (VI book really rebalances quarterly — noted).
Common window = max(first dates) .. min(last dates).
Run on tony-dell.
"""
import pandas as pd, numpy as np, json, os

DATA = os.path.expanduser("~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
TR = f"{DATA}/set100_stocks_tr"

SET5 = ["SCB", "TU", "CBG", "CHG", "BDMS"]
VI = ["TOA","MEGA","PTTEP","BH","ICHI","TISCO","PRM","KBAN".replace("KAN","K"),"K"+"BANK",
      "OSP","AMATA","BLA","BBL","BDMS","PR9","KTB","HMPRO","CHG","TTB","ADVANC","AP"]
# fix KBANK entry
VI = ["TOA","MEGA","PTTEP","BH","ICHI","TISCO","PRM","KBANK","OSP","AMATA","BLA",
      "BBL","BDMS","PR9","KTB","HMPRO","CHG","TTB","ADVANC","AP"]  # ITC dropped (no TR file)
VI3 = ["PTTEP", "KBANK", "TISCO"]

def load_tr(sym):
    df = pd.read_csv(f"{TR}/{sym}.csv")
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")["tr_close"].astype(float)

def px_to_ret(px):
    return px.pct_change()

# build price panel
prices = {}
for t in set(SET5) | set(VI):
    try:
        prices[t] = load_tr(t)
    except Exception as e:
        print("skip", t, e)

# gold_THB and usd_thb legs
def load_fx(name):
    df = pd.read_csv(f"{DATA}/{name}.csv")
    df.columns = [c.strip().lower() for c in df.columns]
    dc = "date" if "date" in df.columns else df.columns[0]
    df[dc] = pd.to_datetime(df[dc])
    df = df.set_index(dc).sort_index()
    cc = "close" if "close" in df.columns else df.columns[-1]
    return pd.to_numeric(df[cc], errors="coerce").dropna()

xau = load_fx("xau_usd")
thb = load_fx("usd_thb")
fx = pd.concat([xau.rename("xau"), thb.rename("thb")], axis=1).dropna()
gold_thb = fx.xau * fx.thb          # gold priced in THB
usd_thb = fx.thb                    # USD cash in THB terms

# SET index bench
s = pd.read_csv(f"{DATA}/set.csv")
s.columns = [c.strip().lower() for c in s.columns]
s["date"] = pd.to_datetime(s["date"])
setidx = s.set_index("date")["close"].astype(float)

def ew_ret(syms, panel):
    rets = pd.DataFrame({t: panel[t].pct_change() for t in syms})
    return rets.mean(axis=1).dropna()

panel = pd.DataFrame(prices)
# window: where all needed series exist — use VI names all present
all_dates = panel.dropna().index
start = max(panel[t].first_valid_index() for t in VI)
end = min(panel[t].last_valid_index() for t in SET5 + VI)
print("window", start.date(), "->", end.date())

r_set5 = ew_ret(SET5, panel)
r_vi = ew_ret(VI, panel)
r_vi3 = ew_ret(VI3, panel)
r_gold = gold_thb.pct_change().dropna()
r_usd = usd_thb.pct_change().dropna()
r_setidx = setidx.pct_change().dropna()

# align to common index
idx = r_set5.index.intersection(r_vi.index).intersection(r_gold.index) \
      .intersection(r_usd.index).intersection(r_setidx.index)
idx = idx[(idx >= start) & (idx <= end)]
S = pd.DataFrame({
    "set5": r_set5.reindex(idx), "vi21": r_vi.reindex(idx), "vi3": r_vi3.reindex(idx),
    "gold_thb": r_gold.reindex(idx), "usd_thb": r_usd.reindex(idx),
    "setidx": r_setidx.reindex(idx)}).dropna()

def stats(r, name):
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    sharpe = r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else np.nan
    dd = (eq / eq.cummax() - 1).min()
    return {"name": name, "tot_ret": round(float(eq.iloc[-1] - 1), 3),
            "cagr": round(float(cagr), 3), "vol": round(float(vol), 3),
            "sharpe": round(float(sharpe), 2), "maxdd": round(float(dd), 3)}

out = {"window": [str(idx[0].date()), str(idx[-1].date())], "n_days": len(idx),
       "sleeves": [], "portfolios": [], "corr": {}}

for c in S.columns:
    out["sleeves"].append(stats(S[c], c))

# correlations
out["corr"] = {f"{a}|{b}": round(float(S[a].corr(S[b])), 3)
               for a, b in [("set5","vi21"),("set5","gold_thb"),("set5","usd_thb"),
                            ("vi21","gold_thb"),("vi21","usd_thb"),("gold_thb","usd_thb"),
                            ("set5","setidx"),("vi21","setidx"),("gold_thb","setidx")]}

# candidate allocations
allocs = {
    "all_set5":            {"set5": 1.0},
    "all_vi21":            {"vi21": 1.0},
    "all_gold_thb":        {"gold_thb": 1.0},
    "all_usd_thb":         {"usd_thb": 1.0},
    "eq1_50_25_25":        {"set5": .50, "vi21": .25, "gold_thb": .25},
    "eq2_40_30_20_10":     {"set5": .40, "vi21": .30, "gold_thb": .20, "usd_thb": .10},
    "eq3_34_33_33":        {"set5": 1/3, "vi21": 1/3, "gold_thb": 1/3},
    "eq4_25x4":            {"set5": .25, "vi21": .25, "gold_thb": .25, "usd_thb": .25},
    "eq5_set5_vi3_gold":   {"set5": .40, "vi3": .30, "gold_thb": .30},
    "eq6_benchmark_set":   {"setidx": 1.0},
}
for name, w in allocs.items():
    r = sum(S[c] * wt for c, wt in w.items())
    out["portfolios"].append(stats(r, name))

json.dump(out, open("/tmp/allocation_backtest.json", "w"), indent=1)
print(json.dumps(out["sleeves"], indent=1))
print(json.dumps(out["portfolios"], indent=1))
print("corr:", json.dumps(out["corr"], indent=1))
