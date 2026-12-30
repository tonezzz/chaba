"""Sector-sympathy peer drift after single-name jumps (SET).

Card: sector-sympathy-lag-peer-drift-after-sin-1ac82f (OPS-3661).
Research-only.

Event: a scored name (set_jump_risk_scores.csv universe, 29 syms / 10
sectors) realizes |ret| > 2% on day d. Measure equal-weight forward
returns of the name's same-sector peers (set_pit_sectors.csv sector map,
set_pit_stocks_tr total-return panels) at h in {1,2,3,5} trading days,
vs a non-event baseline of the same peer basket on sector-days with no
scored-name jump.

Mechanism under test: lead-lag / sympathy — does a single-name shock
propagate cross-sectionally with a lag? Distinct from own-name
post-jump drift (OPS-3660 impulse-response study). Direction-adjusted
"sympathy return" = sign(event ret) * peer fwd ret; positive = peers
drift the same way as the shock.

Inference unit: sector-day. Multiple same-sector events on one day are
averaged into one observation (sign-aligned), avoiding pseudo-replication.
Robustness: episodes per symbol (event days <=5 trading days apart merge)
recomputed on pooled stats; per-year split for stability (OPS-3660 showed
pooled drift can be yearly-unstable).

Usage:
    python3 sector_sympathy_peer_drift.py --data <dir> \
        --out-json ../../docs/reports/2026-12-30-sector-sympathy-peer-drift.json \
        --out-md ../../docs/reports/2026-12-30-sector-sympathy-peer-drift.md
"""
import argparse
import bisect
import csv
import json
import math
import os
from collections import defaultdict
from datetime import date

import numpy as np

H_LIST = [1, 2, 3, 5]
RET_THR = 0.02
PEER_MAX_GAP_DAYS = 10      # peer base price must be within 10 cal days of event
EPISODE_GAP_DAYS = 5        # trading days; merges same-symbol event clusters
COMOVE_THR = 0.005          # aligned peer day-d move counted as co-moved


def d(s):
    y, m, dd = s.split("-")
    return date(int(y), int(m), int(dd))


def load_sector_map(path):
    sym_sector = {}
    sector_syms = defaultdict(set)
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            sec = row["sector"].strip()
            sym = row["symbol"].strip()
            if not sec or sec == "UNKNOWN" or not sym:
                continue
            sym_sector[sym] = sec
            sector_syms[sec].add(sym)
    return sym_sector, sector_syms


def load_events(path):
    """Return events list and per-sector date sets from the scores panel."""
    events = []           # (date_str, symbol, sector, ret)
    sector_dates = defaultdict(set)
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            sec = row["sector"].strip()
            sym = row["symbol"].strip()
            dt = row["date"].strip()
            if not sec or not sym or not dt:
                continue
            sector_dates[sec].add(dt)
            ret_s = row["ret"].strip()
            if not ret_s:
                continue
            ret = float(ret_s)
            if abs(ret) > RET_THR:
                events.append((dt, sym, sec, ret))
    return events, sector_dates


def load_panel(path):
    dates, ords, tr = [], [], []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            ds = row["date"]
            dates.append(ds)
            ords.append(d(ds).toordinal())
            tr.append(float(row["tr_close"]))
    return dates, ords, np.asarray(tr, dtype=np.float64)


def peer_fwd_multi(panel, ev_date, ev_ord):
    """Peer forward returns at all H_LIST horizons from close of ev_date,
    plus the peer's own day-d (event-day) close-to-close return.

    panel = (dates, ords, tr). Base = last peer trading day <= ev_date,
    must be within PEER_MAX_GAP_DAYS calendar days. Returns
    ({h: ret}, day_ret) or None if the base is unavailable.
    """
    dates, ords, tr = panel
    i = bisect.bisect_right(dates, ev_date) - 1
    if i < 0 or ev_ord - ords[i] > PEER_MAX_GAP_DAYS:
        return None
    base = tr[i]
    if base <= 0:
        return None
    out = {}
    for h in H_LIST:
        j = i + h
        if j < len(tr):
            out[h] = float(tr[j] / base - 1.0)
    day_ret = (float(tr[i] / tr[i - 1] - 1.0)
               if i >= 1 and tr[i - 1] > 0 else None)
    return out, day_ret


def basket_fwd_multi(peer_panels, ev_date, ev_ord, exclude):
    """Equal-weight mean peer fwd ret per horizon + mean peer day-d ret;
    peers in `exclude` skipped.

    Returns ({h: (mean_ret, n_peers)}, (mean_day_ret, n_day)).
    """
    acc = {h: [] for h in H_LIST}
    day_vals = []
    for sym, panel in peer_panels.items():
        if sym in exclude:
            continue
        res = peer_fwd_multi(panel, ev_date, ev_ord)
        if res is None:
            continue
        fw, day_ret = res
        for h, r in fw.items():
            if math.isfinite(r):
                acc[h].append(r)
        if day_ret is not None and math.isfinite(day_ret):
            day_vals.append(day_ret)
    fwd = {h: (float(np.mean(v)), len(v))
           for h, v in acc.items() if v}
    day = ((float(np.mean(day_vals)), len(day_vals)) if day_vals
           else (None, 0))
    return fwd, day


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.environ.get(
        "DATA_DIR", "") + "/gold-thb-usd-causality/data"
        if os.environ.get("DATA_DIR") else "data")
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-md", default=None)
    args = ap.parse_args()
    data = args.data

    sym_sector, sector_syms = load_sector_map(
        os.path.join(data, "set_pit_sectors.csv"))
    events, sector_dates = load_events(
        os.path.join(data, "set_jump_risk_scores.csv"))

    # Panels: every sector member of an event sector that has a CSV.
    event_sectors = {e[2] for e in events}
    panels = {}
    for sec in event_sectors:
        for sym in sector_syms.get(sec, ()):
            p = os.path.join(data, "set_pit_stocks_tr", sym + ".csv")
            if os.path.exists(p):
                panels[sym] = load_panel(p)

    # Same-day event set per sector: scored names with |ret|>2% that day.
    day_events = defaultdict(set)   # (sec, date) -> {sym}
    for dt, sym, sec, ret in events:
        day_events[(sec, dt)].add(sym)

    # ---- event observations (event level) ----
    # obs: dict keyed (sec, date, sign) -> list of per-event sym_ret[h], raw[h]
    ev_obs = defaultdict(lambda: {h: {"sym": [], "raw": [], "n": [],
                                      "pday": []}
                                  for h in H_LIST})
    sym_events = defaultdict(list)  # sym -> [(date, sec, ret)]
    for dt, sym, sec, ret in events:
        sym_events[sym].append((dt, sec, ret))
        peers = {s: panels[s] for s in sector_syms.get(sec, ())
                 if s != sym and s in panels}
        if not peers:
            continue
        shocked_today = day_events[(sec, dt)]
        sign = 1.0 if ret > 0 else -1.0
        ev_ord = d(dt).toordinal()
        baskets, day_basket = basket_fwd_multi(peers, dt, ev_ord,
                                               exclude=shocked_today)
        key = (sec, dt, "up" if ret > 0 else "dn")
        for h, (r, n) in baskets.items():
            ev_obs[key][h]["sym"].append(sign * r)
            ev_obs[key][h]["raw"].append(r)
            ev_obs[key][h]["n"].append(n)
            if day_basket[0] is not None:
                ev_obs[key][h]["pday"].append(day_basket[0])

    # sector-day aggregation: mean across same-sign events that day
    sd_obs = {}   # (sec,date,sign) -> {h: {sym,raw,npeers,pday}}
    for (sec, dt, sign), per_h in ev_obs.items():
        rec = {}
        for h in H_LIST:
            v = per_h[h]
            if v["sym"]:
                rec[h] = {"sym": float(np.mean(v["sym"])),
                          "raw": float(np.mean(v["raw"])),
                          "npeers": int(round(np.mean(v["n"]))),
                          "nevents": len(v["sym"]),
                          "pday": (float(np.mean(v["pday"]))
                                   if v["pday"] else None)}
        if rec:
            sd_obs[(sec, dt, sign)] = rec

    # ---- baseline observations: sector-days with zero scored events ----
    base_obs = {}
    for sec in event_sectors:
        sec_panel_syms = [s for s in sector_syms.get(sec, ()) if s in panels]
        if not sec_panel_syms:
            continue
        for dt in sorted(sector_dates.get(sec, ())):
            if (sec, dt) in day_events:
                continue
            peers = {s: panels[s] for s in sec_panel_syms}
            baskets, day_basket = basket_fwd_multi(peers, dt, d(dt).toordinal(),
                                                   exclude=set())
            if baskets:
                base_obs[(sec, dt)] = {
                    "pday": day_basket[0],
                    "h": {h: {"raw": r, "npeers": n}
                          for h, (r, n) in baskets.items()}}

    # ---- stats helpers ----
    def stats(vals):
        vals = np.asarray([v for v in vals if v is not None
                           and math.isfinite(v)], dtype=np.float64)
        n = len(vals)
        if n == 0:
            return {"n": 0}
        m = float(vals.mean())
        se = float(vals.std(ddof=1) / math.sqrt(n)) if n > 1 else float("nan")
        return {"n": n, "mean": m, "se": se,
                "t": (m / se) if se and math.isfinite(se) and se > 0 else None}

    result = {"meta": {
        "ret_threshold": RET_THR, "horizons": H_LIST,
        "n_events_raw": len(events),
        "n_symbols": len({e[1] for e in events}),
        "n_sector_day_event_obs": len(sd_obs),
        "n_sector_day_baseline_obs": len(base_obs),
        "n_panels": len(panels),
        "data": data,
    }, "by_horizon": {}, "by_sector": {}, "by_year": {},
        "episodes_robustness": {}}

    # pooled per horizon
    for h in H_LIST:
        blk = {}
        up_sym, dn_sym, up_raw, dn_raw = [], [], [], []
        base_raw = []
        for (sec, dt, sign), rec in sd_obs.items():
            if h not in rec:
                continue
            (up_sym if sign == "up" else dn_sym).append(rec[h]["sym"])
            (up_raw if sign == "up" else dn_raw).append(rec[h]["raw"])
        for rec in base_obs.values():
            if h in rec["h"]:
                base_raw.append(rec["h"][h]["raw"])
        blk["up"] = {"sym_ret": stats(up_sym), "raw_peer_ret": stats(up_raw)}
        blk["dn"] = {"sym_ret": stats(dn_sym), "raw_peer_ret": stats(dn_raw)}
        blk["all"] = {"sym_ret": stats(up_sym + dn_sym)}
        blk["baseline_raw_peer_ret"] = stats(base_raw)
        for sign in ("up", "dn"):
            raw = up_raw if sign == "up" else dn_raw
            s = stats(raw)
            b = stats(base_raw)
            if s.get("n") and b.get("n"):
                blk[sign]["excess_vs_baseline_bp"] = (
                    (s["mean"] - b["mean"]) * 1e4)
            # matched baseline: non-event sector-days whose peer basket
            # already moved in the shock direction on day d (pday sign
            # aligned, |pday| >= COMOVE_THR) — controls for sector
            # momentum / high-vol regime days.
            mb = []
            for brec in base_obs.values():
                pd_ = brec["pday"]
                if pd_ is None or h not in brec["h"]:
                    continue
                aligned = pd_ if sign == "up" else -pd_
                if aligned >= COMOVE_THR:
                    mb.append(brec["h"][h]["raw"])
            bm = stats(mb)
            blk[sign]["matched_baseline"] = bm
            if s.get("n") and bm.get("n"):
                blk[sign]["excess_vs_matched_bp"] = (
                    (s["mean"] - bm["mean"]) * 1e4)
        result["by_horizon"][str(h)] = blk

    # per sector per horizon (sym_ret only, pooled signs + split)
    for sec in sorted({k[0] for k in sd_obs}):
        sec_res = {}
        for h in H_LIST:
            up_v, dn_v = [], []
            for (s2, dt, sign), rec in sd_obs.items():
                if s2 == sec and h in rec:
                    (up_v if sign == "up" else dn_v).append(rec[h]["sym"])
            sec_res[str(h)] = {"up": stats(up_v), "dn": stats(dn_v),
                               "all": stats(up_v + dn_v)}
        result["by_sector"][sec] = sec_res

    # per year pooled sym_ret (all sectors, both signs)
    years = sorted({d(k[1]).year for k in sd_obs})
    for y in years:
        yres = {}
        for h in H_LIST:
            v = [rec[h]["sym"] for (sec, dt, sign), rec in sd_obs.items()
                 if d(dt).year == y and h in rec]
            yres[str(h)] = stats(v)
        result["by_year"][str(y)] = yres

    # ---- contemporaneous co-move split (mechanism check) ----
    # Does forward peer drift survive when peers had NOT already moved in
    # the shock direction on event day d? "same" = peer basket day-d ret
    # aligned to shock >= +0.5%; "flat_opp" = flat or opposite. Drift in
    # flat_opp is genuine delayed propagation, not same-day beta/momentum.
    comove = {"same": {h: [] for h in H_LIST},
              "flat_opp": {h: [] for h in H_LIST}}
    for (sec, dt, sign), rec in sd_obs.items():
        sgn = 1.0 if sign == "up" else -1.0
        for h in H_LIST:
            if h not in rec or rec[h].get("pday") is None:
                continue
            aligned = sgn * rec[h]["pday"]
            grp = "same" if aligned >= COMOVE_THR else "flat_opp"
            comove[grp][h].append(rec[h]["sym"])
    result["comove_split"] = {
        "threshold_aligned_day_ret": COMOVE_THR,
        "groups": {g: {str(h): stats(v) for h, v in per.items()}
                   for g, per in comove.items()}}

    # ---- episode-collapse robustness (event level -> sector-day again) ----
    # global trading calendar = union of all loaded panel dates
    all_cal = sorted({dt for dates, _, _ in panels.values() for dt in dates})
    cal_idx = {dt: i for i, dt in enumerate(all_cal)}
    keep = set()
    for sym, evs in sym_events.items():
        prev = None
        for dt, sec, ret in sorted(evs):
            ci = cal_idx.get(dt)
            if prev is None or ci is None or ci - prev > EPISODE_GAP_DAYS:
                keep.add((dt, sym))
            if ci is not None:
                prev = ci
    ep_obs = defaultdict(lambda: {h: [] for h in H_LIST})
    for dt, sym, sec, ret in events:
        if (dt, sym) not in keep:
            continue
        peers = {s: panels[s] for s in sector_syms.get(sec, ())
                 if s != sym and s in panels}
        if not peers:
            continue
        shocked_today = day_events[(sec, dt)]
        sign = 1.0 if ret > 0 else -1.0
        baskets, _day = basket_fwd_multi(peers, dt, d(dt).toordinal(),
                                         exclude=shocked_today)
        key = (sec, dt, "up" if ret > 0 else "dn")
        for h, (r, n) in baskets.items():
            ep_obs[key][h].append(sign * r)
    ep_sd = defaultdict(lambda: {h: [] for h in H_LIST})
    for key, per_h in ep_obs.items():
        for h in H_LIST:
            if per_h[h]:
                ep_sd[key][h] = float(np.mean(per_h[h]))
    result["episodes_robustness"] = {
        "episode_gap_trading_days": EPISODE_GAP_DAYS,
        "n_episode_sector_day_obs": len(ep_sd),
        "by_horizon": {}}
    for h in H_LIST:
        v = [rec[h] for rec in ep_sd.values()
             if isinstance(rec.get(h), float)]
        result["episodes_robustness"]["by_horizon"][str(h)] = stats(v)

    # yearly stability summary for h=5 and h=1
    stab = {}
    for h in (1, 5):
        means = []
        for y in years:
            st = result["by_year"][str(y)][str(h)]
            if st.get("n", 0) >= 5:
                means.append((y, st["mean"]))
        pos = sum(1 for _, m in means if m > 0)
        stab[str(h)] = {"years_used": len(means), "years_positive": pos,
                        "frac_positive": (pos / len(means)) if means else None,
                        "mean_of_year_means_bp": (
                            float(np.mean([m for _, m in means]) * 1e4)
                            if means else None)}
    result["yearly_stability"] = stab

    if args.out_json:
        with open(args.out_json, "w") as f:
            json.dump(result, f, indent=2)
    if args.out_md:
        write_md(result, args.out_md)
    print(json.dumps(result["meta"], indent=2))
    print(json.dumps(result["by_horizon"], indent=2)[:4000])


def fmt(st):
    if not st or st.get("n", 0) == 0:
        return "n=0"
    t = st.get("t")
    ts = f" t={t:+.2f}" if t is not None else ""
    return (f"n={st['n']} mean={st['mean']*1e4:+.1f}bp "
            f"se={st.get('se', float('nan'))*1e4:.1f}bp{ts}")


def write_md(res, path):
    m = res["meta"]
    lines = []
    lines.append("# Sector-sympathy peer drift after single-name jumps\n")
    lines.append(f"Card `sector-sympathy-lag-peer-drift-after-sin-1ac82f` "
                 f"(OPS-3661). Generated {date.today().isoformat()} by "
                 f"`experiments/gold-thb-usd-causality/research/"
                 f"sector_sympathy_peer_drift.py`.\n")
    lines.append("## Design\n")
    lines.append(
        f"- Event: scored name realizes |ret| > {m['ret_threshold']*100:g}% "
        f"(set_jump_risk_scores.csv): {m['n_events_raw']} events on "
        f"{m['n_symbols']} symbols.\n"
        f"- Peers: same-sector members from set_pit_sectors.csv with "
        f"set_pit_stocks_tr total-return panels ({m['n_panels']} panels "
        f"loaded); event name and same-day-event peers excluded.\n"
        f"- Forward peer returns at h={m['horizons']} trading days from "
        f"close of event day; equal-weight basket per event, aggregated "
        f"to sector-day observations "
        f"({m['n_sector_day_event_obs']} event / "
        f"{m['n_sector_day_baseline_obs']} baseline sector-days).\n"
        f"- sym_ret = sign(event ret) x peer fwd ret; positive = sympathy "
        f"(peers drift the same direction as the shock).\n")
    lines.append("## Pooled results (sector-day obs)\n")
    lines.append("excess = event peer raw ret minus baseline mean; "
                 "matched = baseline restricted to non-event days whose "
                 "peer basket already moved >=+0.5% in the shock direction "
                 "on day d (sector-momentum control).\n")
    lines.append("| h | up sym_ret | dn sym_ret | all sym_ret | baseline "
                 "raw peer ret | up xs base | dn xs base | up xs matched | "
                 "dn xs matched |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for h, blk in res["by_horizon"].items():
        def bp(x):
            return f"{x:+.1f}bp" if x is not None else "-"
        lines.append(
            f"| {h} | {fmt(blk['up']['sym_ret'])} | "
            f"{fmt(blk['dn']['sym_ret'])} | {fmt(blk['all']['sym_ret'])} | "
            f"{fmt(blk['baseline_raw_peer_ret'])} | "
            f"{bp(blk['up'].get('excess_vs_baseline_bp'))} | "
            f"{bp(blk['dn'].get('excess_vs_baseline_bp'))} | "
            f"{bp(blk['up'].get('excess_vs_matched_bp'))} | "
            f"{bp(blk['dn'].get('excess_vs_matched_bp'))} |")
    lines.append("\n## Yearly stability (all sectors, sym_ret)\n")
    for h, s in res.get("yearly_stability", {}).items():
        lines.append(
            f"- h={h}: {s['years_positive']}/{s['years_used']} years "
            f"positive (frac={s['frac_positive']}), "
            f"mean-of-year-means={s['mean_of_year_means_bp']:+.1f}bp")
    lines.append("\n## Per-sector sym_ret (all signs pooled)\n")
    lines.append("| sector | h=1 | h=2 | h=3 | h=5 |")
    lines.append("|---|---|---|---|---|")
    for sec, per_h in res["by_sector"].items():
        cells = []
        for h in ("1", "2", "3", "5"):
            st = per_h[h]["all"]
            cells.append(f"{st['mean']*1e4:+.1f}bp (n={st['n']})"
                         if st.get("n") else "-")
        lines.append(f"| {sec} | " + " | ".join(cells) + " |")
    lines.append("\n## Co-move split (mechanism check)\n")
    lines.append("Peer basket day-d return aligned to shock direction; "
                 "'same' = peers already moved >=+0.5% with the shock on "
                 "day d, 'flat_opp' = flat or opposite. sym_ret pooled "
                 "across signs.\n")
    lines.append("| group | h=1 | h=2 | h=3 | h=5 |")
    lines.append("|---|---|---|---|---|")
    for g, per_h in res.get("comove_split", {}).get("groups", {}).items():
        cells = []
        for h in ("1", "2", "3", "5"):
            st = per_h[h]
            tv = st.get("t")
            cells.append(f"{st['mean']*1e4:+.1f}bp (n={st['n']},"
                         f" t={(f'{tv:+.1f}' if tv is not None else 'na')})"
                         if st.get("n") else "-")
        lines.append(f"| {g} | " + " | ".join(cells) + " |")
    lines.append("\n## Episode-collapse robustness (>5d gap per symbol)\n")
    for h, st in res["episodes_robustness"]["by_horizon"].items():
        lines.append(f"- h={h}: {fmt(st)}")
    lines.append("")
    with open(path, "w") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
