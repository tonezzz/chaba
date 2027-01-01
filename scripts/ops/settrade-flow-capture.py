#!/usr/bin/env python3
"""settrade-flow-capture.py -- daily SETtrade flow-data accumulator (SYS-3715).

Captures, in ONE bridge eval (read-only, session-bound):
  - POST marketdata/v14/016/snapshot  -> top-of-book + day summary per symbol
  - GET  marketdata/v14/016/volume-by-price/{SYM}
       -> stock/sector/market buy-sell volume % (relative-flow feature)

Output:
  ~/set-eval/flow/YYYY-MM-DD/<tag>.json   (full payload)
  ~/set-eval/flow/YYYY-MM-DD/flow.jsonl   (one compact line appended)

Designed for cron/systemd timers on tony-dell. Suggested cadence:
  09:35 + 09:55  (auction window, tag=auction)
  10:30, 12:00, 14:30, 16:45  (session, tag=ses)
Requires: logged-in SETtrade tab (wma1.settrade.com) reachable by the
AI Hub bridge at 127.0.0.1:9876. No secrets handled here.

Usage:
  settrade-flow-capture.py [--symbols A,B,C] [--tag ses] [--out DIR]
"""
import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "http://127.0.0.1:9876"
CMD_FILE = os.path.expanduser("~/.local/ai-hub/commands.json")
PAGE_URL = "https://wma1.settrade.com/realtime/streaming7/StreamingPage.jsp"
API = "https://apigw.settrade.com/api/marketdata/v14/016"
DEFAULT_SYMBOLS = [
    "BANPU", "AEONTS", "BBL", "RCL", "SIRI", "SPALI", "TOP",   # live book + VI basket
    "PTT", "PTTEP", "PTTGC", "KBANK",                          # sector peers / benchmarks
]

# chrome.scripting fails with this when the tab's renderer is wedged
# (stuck navigation/crashed page) even though host permissions are
# fine — observed 2026-12-30 ~10:36 ICT on the wma1 tab. Recovery:
# re-enqueue once with reload:true (bridge runs chrome.tabs.reload +
# waitForComplete before executing).
WEDGED_TAB = "Cannot access contents of the page"


def bridge_token():
    try:
        return json.load(open(os.path.expanduser("~/.local/ai-hub/config.json"))).get("auth_token") or ""
    except Exception:
        return ""


def enqueue(cmd):
    tok = bridge_token()
    d = json.load(open(CMD_FILE))
    cmd.setdefault("queued_at", datetime.now(timezone.utc).isoformat())
    if tok:
        cmd.setdefault("token", tok)
    d.setdefault("commands", []).append(cmd)
    tmp = CMD_FILE + ".tmp"
    json.dump(d, open(tmp, "w"), indent=1)
    os.replace(tmp, CMD_FILE)


def wait_result(cid, timeout=300):
    tok = bridge_token()
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            req = urllib.request.Request(f"{BASE}/status", headers=headers)
            st = json.loads(urllib.request.urlopen(req, timeout=10).read())
            for x in (st.get("recentResults") or []):
                if x.get("id") == cid:
                    return x
        except Exception:
            pass
        time.sleep(12)
    return None


EVAL = """(() => {
  const SYMS = %s;
  function req(m,u,b){
    const x=new XMLHttpRequest(); x.open(m,u,false);
    x.setRequestHeader('Accept','application/json');
    x.setRequestHeader('Content-Type','application/json');
    x.withCredentials=true; x.send(b||null);
    return {http:x.status, body:x.responseText};
  }
  const out={t:new Date().toISOString(), snap:{}, vbp:{}, errs:{}};
  const sr=req('POST','https://apigw.settrade.com/api/marketdata/v14/016/snapshot',
               JSON.stringify({symbolList:SYMS}));
  try{
    const d=JSON.parse(sr.body||'{}');
    for(const s of (d.snapshotList||[])){
      const m=s.summary||{}, bo=s.bidOffer||{};
      out.snap[s.instrumentID]={last:m.lastDone,mkt:m.marketPrice,prev:m.previousClose,
        pct:m.percentChange,vol:m.totalVolume,val:m.totalValue,status:m.status,
        bid:bo.bidPrice,bidV:bo.bidVolume,ask:bo.askPrice,askV:bo.askVolume,
        bflag:bo.bidFlag,aflag:bo.askFlag};
    }
  }catch(e){out.errs.snap=String(e).slice(0,120)}
  for(const s of SYMS){
    try{
      const r=req('GET','https://apigw.settrade.com/api/marketdata/v14/016/volume-by-price/'+s);
      if(r.http===200){const d=JSON.parse(r.body);
        out.vbp[s]={stockBuyPct:d.percentBuyVol,stockSellPct:d.percentSellVol,
          stockNoSidePct:d.percentNoSideVol,secBuyPct:d.sectorPercentBuyVol,
          secSellPct:d.sectorPercentSellVol,mktBuyPct:d.marketPercentBuyVol,
          mktSellPct:d.marketPercentSellVol,avgBuy:d.averageBuy,avgSell:d.averageSell,
          sector:d.sectorName,totalVol:d.buyVol+d.sellVol+d.noSideVol};
      } else out.errs['vbp_'+s]='http '+r.http;
    }catch(e){out.errs['vbp_'+s]=String(e).slice(0,100)}
  }
  return out;
})()"""


def compact_line(payload):
    """One JSONL line: per-symbol flow + book, flat."""
    line = {"t": payload.get("t"), "snap": {}, "vbp": {}, "errs": payload.get("errs", {})}
    for s, v in (payload.get("snap") or {}).items():
        line["snap"][s] = [v.get("last"), v.get("bid"), v.get("bidV"), v.get("ask"), v.get("askV"), v.get("vol")]
    for s, v in (payload.get("vbp") or {}).items():
        line["vbp"][s] = [v.get("stockBuyPct"), v.get("stockSellPct"), v.get("secBuyPct"), v.get("secSellPct"), v.get("mktBuyPct"), v.get("mktSellPct")]
    return line


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--tag", default="ses")
    ap.add_argument("--out", default=os.path.expanduser("~/set-eval/flow"))
    ap.add_argument("--timeout", type=int, default=300)
    a = ap.parse_args()
    syms = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]

    day = datetime.now().strftime("%Y-%m-%d")
    outdir = Path(a.out) / day
    outdir.mkdir(parents=True, exist_ok=True)

    cid = f"flowcap-{a.tag}-{int(time.time())}"
    base_cmd = {"action": "eval_js", "url": PAGE_URL,
                "tab_match": "wma1.settrade.com",
                "code": EVAL % json.dumps(syms)}
    enqueue(dict(base_cmd, id=cid))
    res = wait_result(cid, timeout=a.timeout)
    if (res and not res.get("ok")
            and WEDGED_TAB in str(res.get("error") or "")):
        # wedged renderer — force a tab reload and retry once. Fresh
        # command id: wait_result matches the FIRST result with an id.
        cid = f"{cid}-reload"
        enqueue(dict(base_cmd, id=cid, reload=True))
        res = wait_result(cid, timeout=a.timeout)
    if not res or not res.get("ok"):
        print(f"FAIL: {res and res.get('error') or 'timeout'}", file=sys.stderr)
        return 1
    data = res.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            pass
    if isinstance(data, dict) and "__truncated" in data:
        # fall back: too big — shouldn't happen at 12 syms, but guard anyway
        print("FAIL: result truncated by bridge", file=sys.stderr)
        return 1
    payload = data if isinstance(data, dict) else {"raw": str(data)[:2000]}

    (outdir / f"{a.tag}.json").write_text(json.dumps(payload, indent=1))
    with open(outdir / "flow.jsonl", "a") as f:
        f.write(json.dumps(compact_line(payload)) + "\n")
    n_snap = len(payload.get("snap") or {})
    n_vbp = len(payload.get("vbp") or {})
    print(f"OK {day}/{a.tag}: snap={n_snap} vbp={n_vbp} errs={len(payload.get('errs') or {})} -> {outdir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
