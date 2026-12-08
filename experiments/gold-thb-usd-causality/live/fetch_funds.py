#!/usr/bin/env python3
"""Fetch Thai fund/index history:
- KAsset mutual funds (K-FIXED-A, K-WPBALANCED): daily NAV from embedded page JSON
- SET50 proxy: TDEX.BK (ThaiDEX SET50 ETF) daily OHLCV from Yahoo (chunked)
Output: ~/gold-eval/data/{k-fixed-a,k-wpbalanced,tdex-set50}.csv
"""
import urllib.request, urllib.parse, json, csv, time, datetime, os

OUT = os.path.expanduser("~/gold-eval/data")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}


def http(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


def extract_json_array(html, marker):
    start = html.find('[{"date"', html.find(marker))
    if start < 0:
        raise RuntimeError("array not found after " + marker)
    depth = 0
    instr = False
    esc = False
    for i in range(start, len(html)):
        c = html[i]
        if esc:
            esc = False
            continue
        if c == "\\":
            esc = True
            continue
        if c == '"':
            instr = not instr
            continue
        if instr:
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return html[start:i + 1]
    raise RuntimeError("unbalanced array")


def be_to_iso(s):
    # "04/12/2569" -> 2026-12-04
    d, m, y = s.split("/")
    return "%04d-%02d-%02d" % (int(y) - 543, int(m), int(d))


def fetch_kasset(fund, csvname):
    url = ("https://www.kasikornasset.com/kasset/en/mutual-fund/"
           "fund-template/Pages/%s.aspx" % fund)
    html = http(url, timeout=120).decode("utf-8", "replace")
    if "DataPerNavTable_DIV" in html:
        marker = "DataPerNavTable_DIV"
    elif "DataPerNavGraph_DIV" in html:
        marker = "DataPerNavGraph_DIV"
    else:
        raise RuntimeError("no NAV array for " + fund)
    rows = json.loads(extract_json_array(html, marker))
    out = []
    for r in rows:
        df = r.get("dateFormat")
        if not df or r.get("nav") in (None, ""):
            continue
        out.append({
            "date": be_to_iso(df),
            "nav": r["nav"],
            "offer": r.get("selling_price"),
            "bid": r.get("redemption_price"),
            "nav_total_thb": r.get("nav_total"),
        })
    out.sort(key=lambda x: x["date"])
    path = os.path.join(OUT, csvname)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "nav", "offer", "bid",
                                          "nav_total_thb"])
        w.writeheader()
        w.writerows(out)
    print("%s: %d rows %s -> %s -> %s" %
          (fund, len(out), out[0]["date"], out[-1]["date"], path))


def fetch_yahoo(sym, csvname, chunk_years=2):
    now = int(time.time())
    start = 978307200  # 2001-01-01
    rows = {}
    t = start
    while t < now:
        t2 = min(t + chunk_years * 365 * 86400, now)
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s"
               "?interval=1d&period1=%d&period2=%d&events=div%%2Csplit"
               % (urllib.parse.quote(sym), t, t2))
        try:
            d = json.loads(http(url, timeout=60))
        except Exception as e:
            print(sym, "chunk err", e)
            t = t2
            continue
        res = (d.get("chart") or {}).get("result") or []
        if res:
            r = res[0]
            ts = r.get("timestamp") or []
            q = r["indicators"]["quote"][0]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose")
            for i, tt in enumerate(ts):
                day = datetime.datetime.fromtimestamp(
                    tt, datetime.UTC).date().isoformat()
                rows[day] = {
                    "open": q["open"][i],
                    "high": q["high"][i],
                    "low": q["low"][i],
                    "close": q["close"][i],
                    "adj_close": adj[i] if adj else q["close"][i],
                    "volume": q["volume"][i],
                }
        t = t2
        time.sleep(0.3)
    out = [{"date": d, **v} for d, v in sorted(rows.items())]
    path = os.path.join(OUT, csvname)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "open", "high", "low",
                                          "close", "adj_close", "volume"])
        w.writeheader()
        w.writerows(out)
    print("%s: %d rows %s -> %s -> %s" %
          (sym, len(out), out[0]["date"], out[-1]["date"], path))


if __name__ == "__main__":
    fetch_kasset("K-FIXED-A", "k-fixed-a.csv")
    fetch_kasset("K-WPBALANCED", "k-wpbalanced.csv")
    fetch_yahoo("TDEX.BK", "tdex-set50.csv")
