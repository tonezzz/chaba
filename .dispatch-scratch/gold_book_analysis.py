#!/usr/bin/env python3
"""Gold book recovery analysis v2 — corrected cost basis.
Fix: buy_lots B-20251006-905 bg=1.1 is a partial remainder (0.9 BG sold in
Dec-2025 LIFO matching) but usd_total still carries the full 2.0 BG order
value. Corrected held cost uses bg*usd_bg (proportional) per lot."""
import json
from pathlib import Path
import pandas as pd

DATA = Path.home()/"CascadeProjects/chaba/experiments/gold-thb-usd-causality/data"
EV   = Path.home()/"gold-eval"
BG_OZ = 0.4729
FLOOR = 60750.0
FLOOR_PROD = FLOOR / BG_OZ
REGIME_HI, REGIME_LO, MED_N, SPIKE, HYST = 34.85, 30.90, 20, 0.03, 0.03

xau = pd.read_csv(DATA/"xau_usd.csv", parse_dates=["date"]).set_index("date")["close"]
thb_df = pd.read_csv(DATA/"usd_thb.csv", parse_dates=["date"]).set_index("date")
thb = thb_df["close"]
df = pd.DataFrame({"xau": xau, "thb": thb}).dropna()
df["usd_bg"] = df.xau * BG_OZ
df["xau_thb_bg"] = df.usd_bg * df.thb
df["med20"] = df.thb.rolling(MED_N).median()
df["r5"] = df.xau/df.xau.shift(5)-1

pos = json.load(open(EV/"gold_position.json"))
lots = [l for l in pos["buy_lots"] if l.get("status")=="held"]
BG = sum(l["bg"] for l in lots)
# corrected cost: bg*usd_bg (handles partial-lot usd_total staleness)
COST_USD_FILE = sum(l["usd_total"] for l in lots)
COST_USD = sum(l["bg"]*l["usd_bg"] for l in lots)
AVG_USD_BG = COST_USD/BG
print(f"BOOK: {BG} BG")
print(f"cost as-filed ${COST_USD_FILE:,.2f} (avg ${COST_USD_FILE/BG:,.2f})")
print(f"cost corrected ${COST_USD:,.2f} (avg ${AVG_USD_BG:,.2f}/BG)  [-${COST_USD_FILE-COST_USD:,.0f} stale usd_total]")

fx = thb.copy()
def fx_at(d):
    idx = fx.index.get_indexer([pd.Timestamp(d)], method="nearest")[0]
    return float(fx.iloc[idx]), str(fx.index[idx].date())
COST_THB = 0.0
lotrows=[]
for l in lots:
    f,fd = fx_at(l["date"])
    usd_tot = l["bg"]*l["usd_bg"]     # corrected
    thb_cost = usd_tot*f
    COST_THB += thb_cost
    lotrows.append(dict(date=l["date"], bg=l["bg"], usd_bg=l["usd_bg"],
                        usd_total=usd_tot, fx=f, fx_date=fd, thb_cost=thb_cost))
FX_EFF = COST_THB/COST_USD
print(f"THB cost basis ~฿{COST_THB:,.0f}  (eff fx {FX_EFF:.4f}, file-fx cross-check n/a)")
print(f"avg THB cost/BG = ฿{COST_THB/BG:,.0f}")

last = df.iloc[-1]; d_last = df.index[-1].date()
x0, t0 = float(last.xau), float(last.thb)
usd_bg0, xthb0 = float(last.usd_bg), float(last.xau_thb_bg)
med20 = float(last.med20); r5_0 = float(last.r5)
print(f"\nLAST CLOSE {d_last}: XAU {x0:,.2f} USDTHB {t0:.4f} med20 {med20:.3f} r5 {r5_0*100:+.2f}%")
print(f"marks: USD/BG ${usd_bg0:,.2f}  XAU-THB ฿{xthb0:,.0f}/BG  floor ฿{FLOOR:,.0f} -> {(xthb0/FLOOR-1)*100:+.2f}%")
V_USD = BG*usd_bg0; V_THB = BG*xthb0
print(f"value: ${V_USD:,.0f} / ฿{V_THB:,.0f}")
print(f"P&L USD-basis: ${V_USD-COST_USD:+,.0f} ({(V_USD/COST_USD-1)*100:+.2f}%)   [as-filed would be {(V_USD/COST_USD_FILE-1)*100:+.2f}%]")
print(f"P&L THB-basis: ฿{V_THB-COST_THB:+,.0f} ({(V_THB/COST_THB-1)*100:+.2f}%)")
ws = json.load(open(EV/"watch_state.json"))
print("watch_state:", ws["state"], "|", ws["snap"])

print("\n=== Q1 FLOOR MAP ===")
print("floor fires (cross) when xau_thb_bg = 60,750  <=>  xau*thb =", round(FLOOR_PROD,1))
for X in [3400,3500,3600,3675.1,3700,3800,3900,4000,4100,4140,4200,4300,4400,4500]:
    print(f"  XAU {X:>7,.1f} -> USDTHB {FLOOR_PROD/X:6.3f}")
x_need = FLOOR_PROD/t0; t_need = FLOOR_PROD/x0
print(f"current ({x0:.1f},{t0:.2f}): XAU alone needs {x_need:,.1f} ({(x_need/x0-1)*100:+.2f}%), "
      f"THB alone needs {t_need:.3f} ({(t_need/t0-1)*100:+.2f}%), composite +{(FLOOR/xthb0-1)*100:+.2f}%")
print(f"at thb=34.85 (weak-regime edge): floor needs XAU {FLOOR_PROD/34.85:,.1f}")
print(f"at thb=30.90 (strong-regime edge): floor needs XAU {FLOOR_PROD/30.90:,.1f}")
for col in ["xau","thb"]:
    r = df[col].pct_change().dropna()
    print(f"{col} vol: 20d {r.tail(20).std()*100:.2f}%/d  60d {r.tail(60).std()*100:.2f}%/d")
above = df.xau_thb_bg >= FLOOR
print(f"days above floor (all hist): {int(above.sum())} / {len(df)}")
if above.any():
    last_above = df.index[above].max()
    print(f"last date >= floor: {last_above.date()}")
    # current streak
    idx = len(df)-1
    while idx>=0 and not above.iloc[idx]: idx-=1
    print(f"below-floor streak: {len(df)-1-idx} trading days (since {df.index[idx+1].date() if idx+1<len(df) else df.index[-1].date()})")
print(f"XAU 52w range: {df.xau.tail(252).min():,.0f} - {df.xau.tail(252).max():,.0f}; all-time max {df.xau.max():,.0f} on {df.xau.idxmax().date()}")
print(f"XAU-THB/BG all-time max {df.xau_thb_bg.max():,.0f} on {df.xau_thb_bg.idxmax().date()}")

print("\n=== Q2 BASIS SPLIT ===")
print(f"eff purchase fx: {FX_EFF:.4f}  (current {t0})  -> baht {'weaker' if t0>FX_EFF else 'stronger'} since avg purchase by {(t0/FX_EFF-1)*100:+.2f}%")
print(f"THB-basis == USD-basis return iff USDTHB = {FX_EFF:.4f}; now {t0} -> THB basis {'BETTER' if t0>FX_EFF else 'worse'}")
thb_be_now = COST_THB/(BG*x0*BG_OZ)
xau_be_thb = COST_THB/(BG*t0*BG_OZ)
xau_be_usd = COST_USD/(BG*BG_OZ)
print(f"USD-basis BE: USD/BG ${AVG_USD_BG:,.2f} -> XAU {xau_be_usd:,.1f} (now {x0:,.1f}, need {(xau_be_usd/x0-1)*100:+.1f}%)")
print(f"THB-basis BE at thb={t0}: XAU {xau_be_thb:,.1f} ({(xau_be_thb/x0-1)*100:+.1f}%); at xau={x0}: USDTHB {thb_be_now:.2f} (now {t0})")
import collections
cl = collections.defaultdict(lambda:[0,0.0,0.0])
for lr in lotrows:
    k = lr['date'][:7]
    cl[k][0]+=lr['bg']; cl[k][1]+=lr['usd_total']; cl[k][2]+=lr['thb_cost']
print("monthly THB-cost detail (fx = usd_thb close @ buy date):")
for k in sorted(cl):
    bg,u,th = cl[k]
    print(f"  {k}: {bg:>4.1f} BG  ${u:>9,.0f}  ฿{th:>10,.0f}  efffx {th/u:.3f}")

print("\n=== Q3 LOT-LEVEL (marks XAU %.1f / USDTHB %.2f) ===" % (x0,t0))
usd_bg_now = usd_bg0
rows=[]
for lr in lotrows:
    pnl_u = lr['bg']*(usd_bg_now-lr['usd_bg'])
    pnl_t = lr['bg']*(xthb0 - lr['usd_bg']*lr['fx'])
    rows.append({**lr,'pnl_usd':pnl_u,'pnl_thb':pnl_t,'xau_be':lr['usd_bg']/BG_OZ,
                 'usd_ret':(usd_bg_now/lr['usd_bg']-1)*100})
rows.sort(key=lambda r:-r['usd_bg'])
print(f"{'date':<10}{'BG':>5}{'usd/BG':>9}{'xau-eq':>8}{'pnlUSD':>9}{'ret%':>7}{'xau_BE':>8}")
for r in rows:
    print(f"{r['date']:<10}{r['bg']:>5.1f}{r['usd_bg']:>9,.2f}{r['usd_bg']/BG_OZ:>8,.0f}{r['pnl_usd']:>9,.0f}{r['usd_ret']:>7.1f}{r['xau_be']:>8,.0f}")
print(f"sum pnl_usd {sum(r['pnl_usd'] for r in rows):+,.0f}  pnl_thb {sum(r['pnl_thb'] for r in rows):+,.0f}")
clusters = [
 ('Sep-Oct2025 early (12 lots)', lambda d: d<'2026-01'),
 ('Mar-2026 (8 lots)',        lambda d: '2026-03'<=d<'2026-04'),
 ('May-2026',                 lambda d: d.startswith('2026-05')),
 ('Aug-2026',                 lambda d: d.startswith('2026-08')),
 ('Nov-2026',                 lambda d: d.startswith('2026-11')),
]
print("\ncluster summary:")
for name,f in clusters:
    rs=[r for r in rows if f(r['date'])]
    bg=sum(r['bg'] for r in rs); cost=sum(r['usd_total'] for r in rs)
    avg=cost/bg; pnl=sum(r['pnl_usd'] for r in rs)
    print(f"  {name}: {bg:>4.1f} BG avg ${avg:>8,.2f} (XAU {avg/BG_OZ:>7,.0f})  pnl@now ${pnl:>+9,.0f} ({(usd_bg_now/avg-1)*100:+.1f}%)  BE@XAU {avg/BG_OZ:,.0f}")
def profitable_bg(x):
    u=x*BG_OZ
    sub=[r for r in rows if r['usd_bg']<=u]
    return sum(r['bg'] for r in sub), (sum(r['usd_total'] for r in sub)/sum(r['bg'] for r in sub) if sub else 0)
for X in [3675.1,3800,4000,4140,4476,5000,5158]:
    pb,ac = profitable_bg(X)
    print(f"  XAU {X:>7,.0f} (USD/BG {X*BG_OZ:>7,.0f}): {pb:>4.1f} BG lots profitable, their avg cost ${ac:,.0f}")

print("\n=== Q5 SCENARIOS ===")
XAUS=[3600,3700,3800,4000,4140]; THBS=[33.5,34.19,35.0]
print("cell: USD/BG | THB value | THB P&L% | floor dist%")
for X in XAUS:
    cells=[]
    for T in THBS:
        u=X*BG_OZ; xt=u*T
        v_t=BG*xt
        pt_=(v_t/COST_THB-1)*100
        fd=(xt/FLOOR-1)*100
        cells.append(f"{u:>6.0f} {v_t/1e6:>6.2f}M {pt_:>+6.1f}% {fd:>+6.1f}%")
    print(f"XAU {X:>5} | " + " | ".join(cells))
print("\nfloor status (xau_thb_bg, *=above floor):")
for X in XAUS:
    line=[]
    for T in THBS:
        xt=X*T*BG_OZ
        line.append(f"{xt:>8,.0f}{'*' if xt>=FLOOR else ' '}")
    print(f"  XAU {X}: " + " | ".join(line))
print("\nsell_window feasibility (needs r5>+3% on path + thb_state above + 30.90<=thb<=34.85):")
for T in THBS:
    elig = REGIME_LO<=T<=REGIME_HI
    st = "eligible" if elig else ("WEAK-block>34.85" if T>REGIME_HI else "STRONG-block<30.90")
    print(f"  thb {T}: {st}; vs med20 {med20:.3f} -> {'above' if T>med20+HYST else ('below' if T<med20-HYST else 'in-band')} (sell needs 'above')")
print("\nbuy-bias (r5<=0 & thb_state below & thb<=34.85):")
for X in [3600,3700,3800]:
    for T in [33.5]:
        below = T < med20-HYST
        verdict = 'BUY-bias plausible (holder: do not sell)' if (below and T<=REGIME_HI) else 'no'
        print(f"  XAU {X} thb {T}: thb {'below-med' if below else 'not-below'} -> {verdict}")

print("\n=== floor history ===")
above_mask = df.xau_thb_bg>=FLOOR
episodes=[]; in_ep=False
for i,(dt,row) in enumerate(df.iterrows()):
    if row.xau_thb_bg>=FLOOR and not in_ep: start=dt; in_ep=True
    if row.xau_thb_bg<FLOOR and in_ep: episodes.append((start,df.index[i-1])); in_ep=False
if in_ep: episodes.append((start,df.index[-1]))
print(f"{len(episodes)} above-floor episodes; last 5:")
for s,e in episodes[-5:]: print(f"  {s.date()} -> {e.date()}")
mx = df.xau_thb_bg.idxmax()
print(f"all-time max xau_thb_bg {df.xau_thb_bg.max():,.0f} on {mx.date()} (floor {FLOOR:,.0f}, +{(df.xau_thb_bg.max()/FLOOR-1)*100:.0f}%)")
# how far below floor was the book historically — min distance
print(f"xau_thb_bg now {xthb0:,.0f}; all-time min {df.xau_thb_bg.min():,.0f} on {df.xau_thb_bg.idxmin().date()}")
