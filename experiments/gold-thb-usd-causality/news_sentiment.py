#!/usr/bin/env python3
"""Daily gold-news sentiment collector for the causality lab.

Fetches recent gold-market headlines (Google News RSS, no key) and
scores their bullish/bearish tone for gold with Gemini, producing a
daily sentiment series appended to data/news_sentiment.csv:

    date,score,n_headlines
    2026-12-05,0.21,27

score in [-1,+1]: +1 = uniformly bullish for gold, -1 = bearish,
0 = neutral/none. Uses ~24-48h of headlines so a daily job captures
each news day once; re-running the same day refreshes the score.

Env: ~/.config/secrets/gemini-api-key.env provides GEMINI_API_KEY +
GEMINI_BASE_URL (OpenAI-compatible proxy, same as classify.py).

Scorer: NEWS_SENTIMENT_SCORER=lexicon (default — deterministic
finance lexicon, always works) or =llm (Gemini via proxy; requires
the proxy healthy — it was degraded 2026-12-05).

Usage:
    python3 news_sentiment.py            # score latest news day(s)
    python3 news_sentiment.py --dry-run  # print headlines + score, no write
"""
import csv
import email.utils
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUT = DATA / "news_sentiment.csv"

RSS_URL = ("https://news.google.com/rss/search?q="
           + urllib.parse.quote("gold price OR XAU OR gold market")
           + "&hl=en-US&gl=US&ceid=US:en")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_HEADLINES = 30
LOOKBACK_H = 30  # score articles published within this window


def load_env():
    env = dict(os.environ)
    f = Path.home() / ".config/secrets/gemini-api-key.env"
    if f.exists():
        for ln in f.read_text().splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def fetch_headlines():
    req = urllib.request.Request(RSS_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    cutoff = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_H)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        pub = it.findtext("pubDate") or ""
        src = it.find("source")
        source = (src.text or "") if src is not None else ""
        try:
            # RFC-822 e.g. "Sat, 05 Dec 2026 12:29:00 GMT"
            dt = datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").replace(
                tzinfo=timezone.utc)
        except Exception:
            try:
                dt = email.utils.parsedate_to_datetime(pub)
            except Exception:
                continue
        if dt < cutoff:
            continue
        items.append({"title": title, "source": source,
                      "date": dt.strftime("%Y-%m-%d")})
    # dedupe by normalized title, keep newest
    seen, out = set(), []
    for it in sorted(items, key=lambda x: x["date"], reverse=True):
        key = re.sub(r"\W+", " ", it["title"].lower())[:80]
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out[:MAX_HEADLINES]


# Compact finance lexicon for gold-direction sentiment. Each headline
# scores +1/-1 per matched term (multi-word phrases first), clipped.
BULL = [
    "safe-haven", "safe haven", "central bank", "record high",
    "record surge", "rally", "soar", "jump", "gain", "rise", "climb",
    "rebound", "inflation", "geopolitical", "tariff", "rate cut",
    "easing", "weaken", "dollar falls", "dollar drops",
    "dollar slides", "etf inflow", "buying", "demand", "upgrade",
    "debt crisis", "recession fear", "flight to safety", "bullish",
]
BEAR = [
    "plunge", "slump", "tumble", "drop", "fall", "selloff", "sell-off",
    "decline", "loss", "rate hike", "hike", "tightening",
    "strong dollar", "dollar rises", "dollar gains",
    "dollar strengthens", "etf outflow", "profit-taking", "overbought",
    "bearish", "fed hawkish", "higher rates", "yields rise",
    "yields climb",
]


def lexicon_scores(headlines):
    scores = []
    for h in headlines:
        t = " " + re.sub(r"[^a-z\- ]", " ", h["title"].lower()) + " "
        t = re.sub(r"\s+", " ", t)
        s = 0
        for p in BULL:
            if p in t:
                s += 1
        for p in BEAR:
            if p in t:
                s -= 1
        scores.append(max(-1, min(1, s)))
    return scores


def score_with_gemini(headlines):
    env = load_env()
    key = env.get("GEMINI_API_KEY")
    base = env.get("GEMINI_BASE_URL", "").rstrip("/")
    if not key or not base:
        raise SystemExit("GEMINI_API_KEY/GEMINI_BASE_URL not configured")
    lines = "\n".join(f"- {h['title']}" for h in headlines)
    prompt = (
        "You are scoring news sentiment toward GOLD (bullion/XAU) for a "
        "daily trading signal. For EACH headline below decide whether it is "
        "bullish (+1), bearish (-1), or neutral (0) for the gold price over "
        "the next few days. Factors: central-bank buying/demand = bullish; "
        "rate hikes, strong USD, ETF outflows = bearish; safe-haven demand, "
        "inflation, geopolitical risk = bullish.\n\n"
        "Headlines:\n" + lines +
        "\n\nReply with ONLY a JSON array of integers, one per headline, "
        "same order, e.g. [1,-1,0,1]. No commentary."
    )
    url = base + "/v1/chat/completions"
    body = {"model": GEMINI_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 2048}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=90) as r:
        resp = json.load(r)
    text = resp["choices"][0]["message"]["content"]
    m = re.search(r"\[[\s\-0-9,]+\]", text)
    if not m:
        raise RuntimeError(f"unparseable reply: {text[:200]}")
    scores = [int(x) for x in m.group(0).strip("[]").split(",") if x.strip()]
    return scores


def main():
    dry = "--dry-run" in sys.argv
    headlines = fetch_headlines()
    if not headlines:
        print("no recent headlines — nothing to score")
        return 0
    scorer = os.environ.get("NEWS_SENTIMENT_SCORER", "lexicon")
    if scorer == "llm":
        scores = score_with_gemini(headlines)
    else:
        scores = lexicon_scores(headlines)
    n = min(len(scores), len(headlines))
    scores, headlines = scores[:n], headlines[:n]
    avg = sum(scores) / n if n else 0.0
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    # sentiment applies to 'today' (UTC+7 local date)
    print(f"date={today} score={avg:+.3f} n={n}")
    for s, h in list(zip(scores, headlines))[:10]:
        print(f"  {s:+d}  {h['title'][:90]}")
    if dry:
        print("[dry-run] not written")
        return 0
    DATA.mkdir(exist_ok=True)
    rows = {}
    if OUT.exists():
        for r in csv.DictReader(open(OUT)):
            rows[r["date"]] = [r["score"], r["n_headlines"]]
    rows[today] = [f"{avg:.4f}", str(n)]
    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "score", "n_headlines"])
        for d in sorted(rows):
            w.writerow([d] + rows[d])
    print(f"wrote {OUT} ({len(rows)} days)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
