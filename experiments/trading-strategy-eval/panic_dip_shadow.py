#!/usr/bin/env python3
"""panic-dip-shadow — forward paper tracker for the SET panic-dip rule.

Rule (backtest OPS-3993): after a >=8% TR down-day while SET index >200d SMA,
buy at NEXT trading day's open (TR-adjusted), exit at close 5 trading days later.
Also tracks the -5% tier for information.

Ledger: ~/set-eval/panic-dip-shadow/signals.jsonl — one row per signal with
status open|resolved, entry/exit prices and returns (gross + net of 30bp RT).
Deterministic: recomputes signals from the TR panel each run; appends only
new signal keys and newly-resolved exits. Safe to run any time post-close.

Declared job panic-dip-shadow (ssot.jobs.yml, SYS-3803): runs from the repo
checkout at %h/CascadeProjects/chaba, so DATA resolves relative to this
file — no host-specific paths.
"""
import glob, json, os, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd

DATA = str(Path(__file__).resolve().parents[1]
           / "gold-thb-usd-causality" / "data")
OUT  = os.path.expanduser("~/set-eval/panic-dip-shadow")
SIG  = os.path.join(OUT, "signals.jsonl")
COST_BP = 30.0   # round-trip cost assumption, bp
THR = {"p8": -0.08, "p5": -0.05}

def load_index():
    idx = pd.read_csv(f"{DATA}/set.csv", parse_dates=["date"]).set_index("date")
    idx["sma200"] = idx["close"].rolling(200).mean()
    return idx

def load_panel():
    frames = []
    for f in glob.glob(f"{DATA}/set_pit_stocks_tr/*.csv"):
        sym = f.rsplit("/",1)[-1][:-4]
        df = pd.read_csv(f, usecols=["date","open","close","tr_close","volume"])
        df["sym"] = sym
        frames.append(df)
    px = pd.concat(frames, ignore_index=True)
    px["date"] = pd.to_datetime(px["date"])
    return px.sort_values(["sym","date"])

def main():
    os.makedirs(OUT, exist_ok=True)
    idx = load_index()
    above = (idx["close"] > idx["sma200"])
    px = load_panel()
    px["tval"] = px["tr_close"] * px["volume"]
    liq = px.groupby("sym")["tval"].median()
    px = px[px.sym.isin(liq[liq > 5e6].index)]
    px["above"] = px["date"].map(above)

    existing = {}
    if os.path.exists(SIG):
        for l in open(SIG):
            try: r = json.loads(l); existing[r["key"]] = r
            except: pass

    new_rows, updates = [], {}
    last_px_date = px["date"].max().date().isoformat()

    for sym, g in px.groupby("sym"):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 260: continue
        tr = g["tr_close"]; ret = tr.pct_change()
        # entry: next day open TR-adjusted; exit: tr_close 5 td later
        ratio = (g["tr_close"]/g["close"]).shift(-1)
        entry = g["open"].shift(-1) * ratio
        exitp = tr.shift(-5)
        edate = g["date"].shift(-1); xdate = g["date"].shift(-5)
        for i in range(len(g)-6):
            if not above.get(g["date"].iloc[i], False): continue
            r = ret.iloc[i]
            tier = "p8" if r <= THR["p8"] else ("p5" if r <= THR["p5"] else None)
            if tier is None: continue
            key = f"{sym}|{g['date'].iloc[i].date()}|{tier}"
            ent, ext = entry.iloc[i], exitp.iloc[i]
            if not (np.isfinite(ent) and np.isfinite(ext) and ent > 0): continue
            gross = ext/ent - 1
            row = dict(key=key, sym=sym, tier=tier,
                       signal_date=str(g["date"].iloc[i].date()),
                       entry_date=str(edate.iloc[i].date()),
                       exit_date=str(xdate.iloc[i].date()),
                       entry=round(float(ent),4), exit=round(float(ext),4),
                       gross_bp=round(gross*1e4,1),
                       net_bp=round(gross*1e4-COST_BP,1),
                       index_above200sma=True)
            if key not in existing:
                updates[key] = row; new_rows.append(row)

    # rewrite ledger deterministically (signals.jsonl = full state)
    allrows = {k: v for k, v in existing.items()}
    allrows.update(updates)
    # keep only rows whose exit date <= last data date (resolved) OR signal is recent
    out = sorted(allrows.values(), key=lambda r: (r["signal_date"], r["sym"]))
    with open(SIG, "w") as f:
        for r in out: f.write(json.dumps(r)+"\n")

    res = [r for r in out if r["exit_date"] <= last_px_date]
    open_ = [r for r in out if r["exit_date"] > last_px_date]
    def stats(rows, field="net_bp"):
        v = np.array([r[field] for r in rows if r.get(field) is not None])
        return dict(n=len(v), mean_bp=round(v.mean(),1) if len(v) else None,
                    med_bp=round(np.median(v),1) if len(v) else None,
                    pos=round(float((v>0).mean()),2) if len(v) else None)
    p8 = [r for r in res if r["tier"]=="p8"]; p5 = [r for r in res if r["tier"]=="p5" and not any(x["sym"]==r["sym"] and x["signal_date"]==r["signal_date"] for x in p8)]
    # staleness guard: panel asof vs today — a broken upstream sync must be loud
    import datetime as _dt
    age = (_dt.date.today() - _dt.date.fromisoformat(last_px_date)).days
    rep = dict(asof=last_px_date, panel_age_days=age,
               stale=age > 4,
               total_signals=len(out),
               resolved=len(res), open_positions=len(open_),
               p8=stats(p8), p5_only=stats(p5))
    if age > 4:
        print(f"WARNING: TR panel stale ({age}d old, asof {last_px_date}) — "
              "signals may be invalid; check chaba-data-sync", file=sys.stderr)
    with open(os.path.join(OUT,"status.json"),"w") as f:
        json.dump(rep,f,indent=1)
    print(json.dumps(rep,indent=1))
    if new_rows: print(f"new signals this run: {len(new_rows)}")

if __name__ == "__main__":
    main()
