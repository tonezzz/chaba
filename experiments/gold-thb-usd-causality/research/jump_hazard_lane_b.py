"""Lane B — LLM-judge bake-off for the gold jump-hazard card.

Subcommands (run on tony-dell for `sample`/`score`; `run` anywhere):

  sample --data DIR --out samples.jsonl
      Build the stratified replay set: every OOS day with y_up_h5==1
      (cap --max-pos) + matched non-jump controls (same +-60d window,
      nearest rv20, y_up_h5==0). Renders each day's B_credit_fred
      feature row (+ vol/COT context) as a natural-language state
      summary. Records baseline B_credit_fred|lr h5 prediction when the
      checkpoint exists for direct comparison.

  run --samples samples.jsonl --endpoint NAME=URL [--endpoint ...]
      POST each state to {base}/v1/systemone with a noul risk question;
      bounded thread pool; appends raw answers to <samples>.scores.jsonl.
      Resumable: skips (endpoint,date) pairs already scored.

  score --samples samples.jsonl --scores scores.jsonl
      Per endpoint: decile lift on the sampled set (sample base rate),
      precision@top-decile, AUC-ish rank stats, latency/cost stats, and
      comparison vs the baseline LR score on the same days.

LLM endpoints (2026-12-13):
  openjev4b  http://100.72.146.39:8777   (con01, gemma-3-4b-it, torch cpu)
  student1b  http://tony-omen.taila0626a.ts.net:8778 (gemma-3-1b-it)
  jevos      http://100.102.134.91:8017  (idc03, jevos-v5 openvino)
LiteLLM summary lane is NOT /v1/systemone — use `run-litellm` which
calls chat/completions on the `summary` model and parses a 0-100 score.
"""
import argparse
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "research"))
import jump_hazard as jh  # noqa: E402
import jump_hazard_lane_a as la  # noqa: E402  (build_df reuse)

QUESTION = {
    "risk": {
        "type": "noul",
        "instructions": (
            "Given this daily market-state summary for gold (XAU/USD), "
            "does the state indicate ELEVATED risk that gold will print "
            "an up-day of more than +2.5% at any point within the next "
            "5 trading days? Credit stress, volatility regime, funding "
            "conditions, and speculative positioning all matter — this "
            "is a hazard gauge, not a timing call."),
        "criteria": {
            "true": "stressed credit/funding/vol backdrop or stretched "
                    "positioning that historically precedes gold "
                    "safe-haven jumps",
            "false": "calm or mixed backdrop with no strong stress "
                     "signature",
        },
    }
}


def pct_rank(s: pd.Series, window=756, minp=120):
    "Trailing percentile of a series (bounded, regime-relative)."""
    return jh.trailing_pct(s, window=window, minp=minp)


def state_text(row: pd.Series) -> str:
    "Render one day's features as a natural-language summary."""
    def f(v, nd=2):
        return "n/a" if v is None or (isinstance(v, float)
                                    and not np.isfinite(v)) else f"{v:.{nd}f}"
    def d(v):
        return "n/a" if v is None or (isinstance(v, float)
                                    and not np.isfinite(v)) else f"{v:+.2f}"
    parts = []
    parts.append(f"Gold price {f(row.get('xau_px'),0)} USD/oz; "
                 f"5d return {f(row.get('xau_mom5')*100,1)}%, "
                 f"20d return {f(row.get('xau_mom20')*100,1)}%; "
                 f"20d realized vol {f(row.get('xau_rv20')*100,1)}%/day "
                 f"(trailing pct {f(row.get('xau_rv20_pct')*100,0)}%).")
    cot = row.get("cot_mm_pctile")
    parts.append(f"CFTC managed-money net-long percentile "
                 f"{f(cot*100 if pd.notna(cot) else None,0)}%.")
    def u(v, unit, nd=0):
        if v is None or (isinstance(v, float) and not np.isfinite(v)):
            return "n/a"
        return f"{v:.{nd}f}{unit}"
    parts.append(
        f"Credit/vol complex: VIX {f(row.get('fred_vix'),1)} "
        f"({d(row.get('fred_vix_d20'))} 20d); "
        f"HY OAS {u(row.get('fred_hy_oas'),'bp')} "
        f"({d(row.get('fred_hy_oas_d20'))} 20d); "
        f"Moody's Baa-10y {f(row.get('fred_baa10y'),2)}pp "
        f"({f(row.get('fred_baa10y_d20'),2)} 20d); "
        f"10y TIPS real yield {f(row.get('fred_dfii10'),2)}% "
        f"({f(row.get('fred_dfii10_d20'),2)}pp 20d); "
        f"broad dollar index {f(row.get('fred_dtwexbgs'),1)} "
        f"({f(row.get('fred_dtwexbgs_d20'),1)} 20d); "
        f"SOFR-EFFR funding spread {u(row.get('fred_sofr_effr'),'pp',2)} "
        f"({u(row.get('fred_sofr_effr_d20'),'pp',2)} 20d); "
        f"St. Louis Fed financial-stress index {f(row.get('fred_stlfsi'),2)} "
        f"({f(row.get('fred_stlfsi_d20'),2)} 20d).")
    return " ".join(parts)


def cmd_sample(args):
    data = Path(args.data)
    df = la.build_df(data)
    # baseline h5 LR preds (checkpoint from jump_hazard run)
    ckpt = data / "jump_hazard_preds_B_credit_fred_h5_lr.csv"
    base_p = None
    if ckpt.exists():
        base_p = pd.read_csv(ckpt, parse_dates=["date"]).set_index(
            "date").iloc[:, 0]
        base_p.index = pd.DatetimeIndex(base_p.index)
    df["xau_px"] = np.nan
    px = pd.read_csv(data / "xau_usd.csv", parse_dates=["date"]
                     ).set_index("date")["close"].astype(float)
    df["xau_px"] = px.reindex(df.index, method="ffill")
    df["xau_rv20_pct"] = pct_rank(df["xau_rv20"])
    df["cot_mm_pctile"] = df["cot_mm_pctile"]  # already pct

    oos = df[df["y_up_h5"].notna()]
    if base_p is not None:
        oos = oos[oos.index.isin(base_p[base_p.notna()].index)]
    pos_days = oos[oos["y_up_h5"] == 1]
    rng = np.random.default_rng(42)
    if len(pos_days) > args.max_pos:
        pos_days = pos_days.sample(args.max_pos, random_state=42)
    pos_set = set(pos_days.index)
    # matched controls: y==0, within +-60d, nearest xau_rv20
    ctrl = []
    neg = oos[oos["y_up_h5"] == 0]
    for d in pos_days.index:
        lo, hi = d - pd.Timedelta(days=60), d + pd.Timedelta(days=60)
        cand = neg[(neg.index >= lo) & (neg.index <= hi)]
        cand = cand[~cand.index.isin(pos_set)]
        if not len(cand):
            continue
        rv = df["xau_rv20"].loc[d]
        if pd.isna(rv):
            pick = cand.sample(1, random_state=int(rng.integers(1e9)))
        else:
            crv = df["xau_rv20"].loc[cand.index]
            pick = cand.iloc[[int(np.nanargmin(np.abs(crv - rv)))]][:1] \
                if crv.notna().any() else cand.sample(
                    1, random_state=int(rng.integers(1e9)))
        ctrl.append(pick.index[0])
    ctrl = sorted(set(ctrl))
    print(f"positives={len(pos_days)} controls={len(ctrl)}")

    rows = []
    for d in sorted(pos_set | set(ctrl)):
        row = df.loc[d]
        rec = {
            "date": str(d.date()),
            "label_h5": int(row["y_up_h5"]),
            "label_h1": (None if pd.isna(row["y_up_h1"])
                         else int(row["y_up_h1"])),
            "xau_ret": (None if pd.isna(row["xau_ret"])
                        else round(float(row["xau_ret"]), 5)),
            "state": state_text(row),
        }
        if base_p is not None and d in base_p.index \
                and pd.notna(base_p.loc[d]):
            rec["baseline_p_h5"] = round(float(base_p.loc[d]), 5)
        rows.append(rec)
    with open(args.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    n_pos = sum(r["label_h5"] for r in rows)
    print(f"wrote {len(rows)} rows ({n_pos} pos) -> {args.out}")


def _post_json(url, payload, timeout, headers=None, retries=4):
    "POST with 429/backoff retry; returns parsed json."""
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers=h)
        try:
            return json.load(urllib.request.urlopen(req, timeout=timeout))
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429:
                time.sleep(15 * (attempt + 1))
                continue
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (attempt + 1))
    raise last


def ask_systemone(base, state, timeout=240):
    payload = {"model": "jev-latest", "state": state,
               "questions": QUESTION}
    t0 = time.time()
    r = _post_json(base.rstrip("/") + "/v1/systemone", payload, timeout)
    dt = time.time() - t0
    ans = (r.get("answers") or {}).get("risk") or {}
    return ans.get("noul"), dt, r.get("usage") or {}


def ask_litellm(base, key, model, state, timeout=240):
    prompt = (
        "You are a risk judge for a quantitative gold (XAU/USD) research "
        "desk. Given the daily market-state summary below, estimate the "
        "probability (0-100) that gold prints an up-day of more than "
        "+2.5% at any point within the next 5 trading days. Credit "
        "stress, volatility regime, funding conditions, and positioning "
        "all matter — hazard gauge, not timing.\n\nSTATE: " + state +
        "\n\nReply with ONLY a JSON object {\"score\": <0-100>}.")
    payload = {"model": model,
               "messages": [{"role": "user", "content": prompt}],
               "temperature": 0}
    t0 = time.time()
    r = _post_json(base.rstrip("/") + "/chat/completions", payload,
                   timeout,
                   headers={"Authorization": f"Bearer {key}"})
    dt = time.time() - t0
    txt = r["choices"][0]["message"]["content"]
    import re
    m = re.search(r'"score"\s*:\s*([0-9.]+)', txt)
    score = float(m.group(1)) / 100.0 if m else None
    return score, dt, r.get("usage") or {}


def cmd_run(args):
    samples = [json.loads(l) for l in open(args.samples) if l.strip()]
    done = set()
    scores_path = Path(str(args.samples) + ".scores.jsonl")
    if scores_path.exists():
        for l in open(scores_path):
            try:
                r = json.loads(l)
                if r.get("score") is not None:
                    done.add((r["endpoint"], r["date"]))
            except Exception:
                pass
    out = open(scores_path, "a")
    endpoints = []
    for spec in args.endpoint or []:
        name, url = spec.split("=", 1)
        endpoints.append((name, url))
    litellm = None
    if args.litellm:
        env = {}
        for line in open(Path.home() / ".config/secrets/litellm-chaba.env"):
            if "=" in line:
                k, v = line.strip().split("=", 1)
                env[k] = v.strip().strip('"').strip("'")
        litellm = (env.get("LITELLM_URL", "http://100.102.134.91:4000"),
                   env.get("LITELLM_KEY", ""), args.litellm_model)
    tasks = []
    for name, url in endpoints:
        for s in samples:
            if (name, s["date"]) not in done:
                tasks.append((name, "sysone", url, s))
    if litellm:
        for s in samples:
            if ("litellm:" + args.litellm_model, s["date"]) not in done:
                tasks.append(("litellm:" + args.litellm_model,
                              "litellm", litellm, s))
    print(f"{len(tasks)} calls to run ({len(done)} already done)",
          file=sys.stderr)

    def work(t):
        name, kind, tgt, s = t
        try:
            if kind == "sysone":
                p, dt, usage = ask_systemone(tgt, s["state"])
            else:
                p, dt, usage = ask_litellm(tgt[0], tgt[1], tgt[2],
                                           s["state"])
            return {"endpoint": name, "date": s["date"], "score": p,
                    "latency_s": round(dt, 2), "usage": usage}
        except Exception as e:  # noqa: BLE001
            return {"endpoint": name, "date": s["date"], "score": None,
                    "error": str(e)[:200]}

    n_done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(work, t): t for t in tasks}
        for fut in as_completed(futs):
            r = fut.result()
            out.write(json.dumps(r) + "\n")
            out.flush()
            n_done += 1
            if n_done % 25 == 0:
                print(f"  {n_done}/{len(tasks)}", file=sys.stderr)
    out.close()
    print("done", file=sys.stderr)


def cmd_score(args):
    samples = {json.loads(l)["date"]: json.loads(l)
               for l in open(args.samples) if l.strip()}
    scores = {}
    for l in open(args.scores):
        try:
            r = json.loads(l)
        except Exception:
            continue
        if r.get("score") is None:
            continue
        scores.setdefault(r["endpoint"], {})[r["date"]] = r
    summary = {}
    for ep, by_date in scores.items():
        d = pd.DataFrame([
            {"date": dt, "p": v["score"],
             "y": samples[dt]["label_h5"],
             "base": samples[dt].get("baseline_p_h5"),
             "lat": v.get("latency_s")}
            for dt, v in by_date.items() if dt in samples])
        d = d.dropna(subset=["p"])
        if len(d) < 30:
            continue
        base_rate = d["y"].mean()
        ranks = d["p"].rank(pct=True)
        dec = np.minimum((ranks * 10).astype(int), 9)
        table = []
        for k in range(10):
            g = d[dec == k]
            if len(g):
                table.append({"decile": k + 1, "n": int(len(g)),
                              "event_rate": round(float(g["y"].mean()), 4),
                              "lift": round(float(g["y"].mean() / base_rate), 3)
                              if base_rate else None})
        top = table[-1] if table else {}
        # baseline comparison on same days
        b = d.dropna(subset=["base"])
        b_lift = None
        if len(b) > 30:
            br = b["base"].rank(pct=True)
            bd = np.minimum((br * 10).astype(int), 9)
            topb = b[bd == 9]["y"].mean()
            b_lift = round(float(topb / b["y"].mean()), 3)
        # rank correlation with baseline
        corr = None
        if len(b) > 30:
            corr = round(float(b["p"].corr(b["base"], method="spearman")), 3)
        lats = d["lat"].dropna()
        summary[ep] = {
            "n": int(len(d)), "n_pos": int(d["y"].sum()),
            "sample_base_rate": round(float(base_rate), 4),
            "top_decile_lift": top.get("lift"),
            "top_decile_rate": top.get("event_rate"),
            "baseline_top_decile_lift_same_days": b_lift,
            "spearman_vs_baseline": corr,
            "latency_mean_s": round(float(lats.mean()), 1) if len(lats) else None,
            "latency_p50_s": round(float(lats.median()), 1) if len(lats) else None,
            "score_dist": {"min": round(float(d["p"].min()), 4),
                           "p50": round(float(d["p"].median()), 4),
                           "max": round(float(d["p"].max()), 4),
                           "n_unique": int(d["p"].nunique())},
            "decile_table": table,
        }
    print(json.dumps(summary, indent=2))
    Path(str(args.samples) + ".laneB_summary.json").write_text(
        json.dumps(summary, indent=2))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sample")
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max-pos", type=int, default=220)
    p.set_defaults(fn=cmd_sample)
    p = sub.add_parser("run")
    p.add_argument("--samples", required=True)
    p.add_argument("--endpoint", action="append", default=[])
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--litellm", default="")
    p.add_argument("--litellm-model", default="summary")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("score")
    p.add_argument("--samples", required=True)
    p.add_argument("--scores", required=True)
    p.set_defaults(fn=cmd_score)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
