import pandas as pd, numpy as np, json
LAB = "/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"
xau = pd.read_csv(f"{LAB}/xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
thb = pd.read_csv(f"{LAB}/usd_thb.csv", parse_dates=["date"]).set_index("date")
trades = json.load(open("/home/tony/gold-eval/paper/trades_insample.json"))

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

hdr = ("buy", "sell", "conv", "daysUSD", "entryTHB", "instTHB",
       "actTHB", "edge", "pnl%")
print("%-10s %-10s %-10s %7s %9s %9s %9s %7s %6s" % hdr)
tot_act = tot_inst = tot_edge = 0
for r in rt:
    b, s, c = r["buy"], r["sell"], r["conv"]
    entry = b["xau_thb"]
    inst = s["xau"] * s["thb"]
    act = c["proceeds_thb"]
    edge = act - inst
    tot_act += act - entry
    tot_inst += inst - entry
    tot_edge += edge
    print("%-10s %-10s %-10s %7d %9.0f %9.0f %9.0f %+7.0f %+6.2f" % (
        b["date"], s["date"], c["date"], c["days_held"],
        entry, inst, act, edge, c["pnl_pct"]))

print("\nTOTALS per sequential oz-capital:")
print(f"  strategy (timed conv):  {tot_act:+,.0f} THB")
print(f"  all-instant conversion:  {tot_inst:+,.0f} THB")
print(f"  conversion edge total:   {tot_edge:+,.0f} THB")

df = pd.DataFrame({"xau": xau, "thb": thb["close"]}).dropna()
df["xau_thb"] = df["xau"] * df["thb"]
w = df.loc["2015-06-01":]
bh = w["xau_thb"].iloc[-1] / w["xau_thb"].iloc[0] - 1
print(f"\nbuy&hold XAU-THB window: {bh*100:+.1f}%  ({w['xau_thb'].iloc[0]:,.0f} -> {w['xau_thb'].iloc[-1]:,.0f} THB/oz)")
print(f"USD/THB now {w['thb'].iloc[-1]:.3f} vs 90d ago {w['thb'].iloc[-63]:.3f} -> 90d park cost {(w['thb'].iloc[-1]/w['thb'].iloc[-63]-1)*100:+.2f}%")
