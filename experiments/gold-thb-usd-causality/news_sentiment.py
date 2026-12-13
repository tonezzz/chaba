#!/usr/bin/env python3
"""Daily multi-asset news sentiment collector for the causality lab.

Per asset (Google News RSS, no key), fetches recent headlines and
scores their directional tone, appending a daily row to
data/news_sentiment_<asset>.csv:

    date,score,n_headlines
    2026-12-14,0.21,27

score in [-1,+1]: +1 = bullish for the asset, -1 = bearish,
0 = neutral/none.

  xau  gold price (XAU)   query: gold price OR XAU OR bullion
  thb  THB vs USD         query: USD/THB OR Thai baht OR BOT
                          (+1 = baht APPRECIATES vs USD, i.e. USD/THB
                          falls; consumers comparing to thb_ret — the
                          USD/THB return in analyze.py — must flip sign)
  set  SET index          query: SET index OR SET50 OR Thai stock market

Scoring window is per asset (xau 30h, thb 120h, set 168h — see
lookback_h in ASSETS): thin Thai-market feeds need the wider window
to clear MAX_HEADLINES noise, so thb/set scores are trailing-window
sentiment, not single-day.

Gold keeps the legacy filename data/news_sentiment.csv as a
byte-identical mirror of news_sentiment_xau.csv — score_window.py
load_sentiment() and tech_snapshot.py read it unchanged, so the
sentgate/sentaug/sentsolo variants are unaffected. The first run
seeds news_sentiment_xau.csv from the legacy file's history.

Raw scored headlines persist to data/news_headlines_YYYY-MM.jsonl
({"date","asset","title","source","score","pub"}; date = scoring
date, same as the CSV row; pub = ISO-8601 UTC article publish time)
before being discarded — the experiment record for LLM re-scoring,
lexicon audits, and scorer-seam forensics. data/ is gitignored; the
JSONL accumulates on the job host (tony-dell).

Scorer: NEWS_SENTIMENT_SCORER=lexicon (default — deterministic
per-asset finance lexicon, always works) or =llm (OpenAI-compatible
/chat/completions). The LLM path was verified 2026-12-13 against the
LiteLLM gateway `summary` lane (real 30-headline completion, clean
JSON array). To enable on tony-dell set GEMINI_BASE_URL to the
gateway (http://100.102.134.91:4000 — also the default when a
LiteLLM key is present but no base URL is configured) and make a
virtual key reachable: LITELLM_KEY / LITELLM_KEY_CHABA /
LITELLM_KEY_MDDB / LITELLM_KEY_BENCH are picked up from
~/.config/secrets/{litellm-chaba,litellm-keys,mddb-gemini}.env;
GEMINI_API_KEY still wins when set. Model via
NEWS_SENTIMENT_LLM_MODEL (default `summary`; `chat-local` is $0-only
but too small for batch prompts per ssot.llm-gateway notes). Any LLM
failure falls back to lexicon so the daily chain never stalls.

CAVEAT: flipping scorer mid-window creates a seam in the CSV series —
prefer flipping near the ~30d sentiment eval (~2027-01-04) or record
the seam date. Do NOT flip without a verified completion first.

Usage:
    python3 news_sentiment.py            # score all assets
    python3 news_sentiment.py --dry-run  # print headlines + scores, no write
    python3 news_sentiment.py xau thb    # subset of assets
"""
import csv
import email.utils
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"

SECRETS = Path.home() / ".config" / "secrets"
ENV_FILES = [
    SECRETS / "gemini-api-key.env",
    SECRETS / "litellm-chaba.env",
    SECRETS / "litellm-keys.env",
    SECRETS / "mddb-gemini.env",
]
GATEWAY_DEFAULT_BASE = "http://100.102.134.91:4000"
LLM_KEY_VARS = ["GEMINI_API_KEY", "LITELLM_KEY_CHABA", "LITELLM_KEY",
                "LITELLM_KEY_MDDB", "LITELLM_KEY_BENCH"]

MAX_HEADLINES = 30
LOOKBACK_H = 30  # default: score articles published within this window.
                 # Per-asset overrides in ASSETS below — Google News RSS
                 # is a ~100-item "top stories" snapshot, not a
                 # firehose, so thin feeds (thb/set) need a wider window
                 # to score a usable n; their daily score then reflects
                 # trailing-window sentiment rather than one news day.
LLM_TIMEOUT = 120  # summary lane answers in ~6s when healthy; a leg
                   # needing >2min is jammed — fail to lexicon instead
                   # of stalling the daily chain


def load_env():
    env = dict(os.environ)
    for f in ENV_FILES:
        if not f.exists():
            continue
        for ln in f.read_text().splitlines():
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def llm_keys(env):
    keys = []
    for k in LLM_KEY_VARS:
        v = env.get(k)
        if v and v not in keys:
            keys.append(v)
    return keys


# ---------------------------------------------------------------- assets

# Compact finance lexicons. Each headline scores +1/-1 per matched
# phrase (substring match on the normalized lowercase title), clipped
# to [-1,+1]. Phrases are written for the normalized form: lowercase,
# chars outside [a-z- ] become spaces — so "USD/THB" matches "usd thb"
# but "USD-THB" stays "usd-thb" (hyphen variants are listed too).

# xau — bullish for the gold price (unchanged from the gold-only era).
BULL_XAU = [
    "safe-haven", "safe haven", "central bank", "record high",
    "record surge", "rally", "soar", "jump", "gain", "rise", "climb",
    "rebound", "inflation", "geopolitical", "tariff", "rate cut",
    "easing", "weaken", "dollar falls", "dollar drops",
    "dollar slides", "etf inflow", "buying", "demand", "upgrade",
    "debt crisis", "recession fear", "flight to safety", "bullish",
]
BEAR_XAU = [
    "plunge", "slump", "tumble", "drop", "fall", "selloff", "sell-off",
    "decline", "loss", "rate hike", "hike", "tightening",
    "strong dollar", "dollar rises", "dollar gains",
    "dollar strengthens", "etf outflow", "profit-taking", "overbought",
    "bearish", "fed hawkish", "higher rates", "yields rise",
    "yields climb",
]

# thb — bullish = THB appreciates vs USD (USD/THB falls). Directional
# phrases anchor on "baht"/"usd thb"/"bot" so gold or equity news in
# the same feed cannot leak into the THB score.
BULL_THB = [
    "baht strengthens", "baht gains", "baht rises", "baht rallies",
    "baht rebounds", "baht advances", "baht climbs", "baht soars",
    "baht jumps", "baht surges", "baht appreciates",
    "baht appreciation", "baht edges higher", "baht edges up",
    "baht firms", "baht recovers", "baht outperforms",
    "usd thb falls", "usd thb drops", "usd thb declines",
    "usd thb slides", "usd thb tumbles", "usd thb plunges",
    "usd-thb falls", "usd-thb drops", "usd-thb declines",
    "usd-thb slides", "usd-thb tumbles", "usd-thb plunges",
    "dollar falls against baht", "dollar slips against baht",
    "dollar weakens against baht", "dollar drops against baht",
    "dollar falls vs baht", "dollar weakens vs baht",
    "bot raise", "bot hike", "bot tighten",
]
BEAR_THB = [
    "baht weakens", "baht falls", "baht drops", "baht slides",
    "baht plunges", "baht tumbles", "baht slumps", "baht loses",
    "baht declines", "baht sinks", "baht depreciates",
    "baht depreciation", "baht hits record low", "baht at record low",
    "baht record low", "baht struggles", "baht underperforms",
    "usd thb rises", "usd thb climbs", "usd thb gains",
    "usd thb jumps", "usd thb soars", "usd thb surges",
    "usd thb hits", "usd thb record",
    "usd-thb rises", "usd-thb climbs", "usd-thb gains",
    "usd-thb jumps", "usd-thb soars", "usd-thb surges",
    "usd-thb hits", "usd-thb record",
    "dollar rises against baht", "dollar strengthens against baht",
    "dollar gains against baht", "dollar rallies against baht",
    "dollar rises vs baht", "dollar strengthens vs baht",
    "bot cut", "bot ease", "bot dovish",
]

# set — bullish for the SET index. Feed is SET-filtered so generic
# directional terms are safe-ish; asset-anchored phrases score extra.
BULL_SET = [
    "set index rises", "set index gains", "set index climbs",
    "set index rallies", "set index advances", "set index rebounds",
    "set index surges", "set index soars", "set index jumps",
    "set index hits record", "set index reaches",
    "set50 gains", "set50 rises", "set50 climbs", "set50 rallies",
    "set50 hits record", "set50 reaches",
    "thai stocks rally", "thai stocks gain", "thai stocks climb",
    "thai stocks advance", "thai stocks rebound",
    "thai shares rise", "thai shares gain", "thai shares climb",
    "stock market gains", "stock market rises", "stock market climbs",
    "stock market rallies", "stock market advances",
    "equities climb", "equities gain", "equities rise",
    "equities rally", "equities advance",
    "foreign inflow", "foreign buying", "net buy",
    "rally", "soar", "surge", "jump", "climb", "rebound",
    "record high", "all-time high", "bullish", "upgrade",
    "optimis", "recover", "growth", "boost", "outperform",
]
BEAR_SET = [
    "set index falls", "set index drops", "set index slides",
    "set index plunges", "set index tumbles", "set index slumps",
    "set index declines", "set index sinks", "set index crashes",
    "set index hits record low", "set index hits low",
    "set50 falls", "set50 drops", "set50 plunges", "set50 slides",
    "set50 slumps", "set50 hits record low", "set50 hits low",
    "thai stocks fall", "thai stocks drop", "thai stocks slump",
    "thai stocks plunge", "thai stocks tumble", "thai stocks slide",
    "thai shares fall", "thai shares drop", "thai shares slump",
    "stock market falls", "stock market drops", "stock market slides",
    "stock market plunges", "stock market tumbles", "stock market slumps",
    "equities fall", "equities drop", "equities slide",
    "equities plunge", "equities tumble", "equities slump",
    "foreign outflow", "foreign selling", "net sell",
    "plunge", "tumble", "slump", "selloff", "sell-off",
    "decline", "crash", "plummet", "sink", "drop", "fall",
    "downgrade", "bearish", "record low", "protest", "turmoil",
    "coup", "political instability", "political crisis",
    "uncertainty", "risk-off", "risk off",
]

ASSETS = {
    "xau": {
        "query": "gold price OR XAU OR bullion",
        "gl": "US", "ceid": "US:en",
        "lookback_h": 30,
        "csv": DATA / "news_sentiment_xau.csv",
        "legacy": DATA / "news_sentiment.csv",
        "mirror": DATA / "news_sentiment.csv",
        "bull": BULL_XAU, "bear": BEAR_XAU,
        "llm_desc": "GOLD (bullion/XAU)",
        "llm_dir": ("bullish (+1), bearish (-1), or neutral (0) for "
                    "the gold price over the next few days"),
        "llm_factors": ("central-bank buying/demand = bullish; rate "
                        "hikes, strong USD, ETF outflows = bearish; "
                        "safe-haven demand, inflation, geopolitical "
                        "risk = bullish"),
    },
    "thb": {
        "query": "USD/THB OR Thai baht OR BOT",
        "gl": "TH", "ceid": "TH:en",
        "lookback_h": 120,
        # Google OR-matching is fuzzy: the baht feed returns Bybit
        # "Convert 500 THB to ..." boilerplate (~60% of items) and
        # off-topic Thai news. Drop converter spam and require a
        # baht/Fed-ish term so n_headlines counts real coverage.
        "drop_title_re": [r"^convert\s+[\d.]"],
        "require_any": ["baht", "usd thb", "usd-thb", "usdthb", "bot"],
        "csv": DATA / "news_sentiment_thb.csv",
        "bull": BULL_THB, "bear": BEAR_THB,
        "llm_desc": "the THAI BAHT vs USD (FX pair USD/THB)",
        "llm_dir": ("bullish (+1) = baht APPRECIATES vs USD "
                    "(USD/THB falls); bearish (-1) = baht DEPRECIATES "
                    "vs USD (USD/THB rises); neutral (0)"),
        "llm_factors": ("BOT rate cuts/easing, broad USD strength, "
                        "risk-off flows = baht bearish; BOT hikes/"
                        "tightening, tourism and export inflows, "
                        "baht demand = bullish; gold/equity news that "
                        "does not move the baht = neutral"),
    },
    "set": {
        "query": "SET index OR SET50 OR Thai stock market",
        "gl": "TH", "ceid": "TH:en",
        "lookback_h": 168,
        # Same fuzzy-match problem: US/Korea market wrap stories slip
        # through the OR query. Require an actual SET/Thai-market term.
        "require_any": ["set index", "set50", "thai stock",
                        "thai shares", "stock exchange of thailand",
                        "thai bourse", "set composite"],
        "csv": DATA / "news_sentiment_set.csv",
        "bull": BULL_SET, "bear": BEAR_SET,
        "llm_desc": "the SET index (Thai stock market)",
        "llm_dir": ("bullish (+1), bearish (-1), or neutral (0) for "
                    "the SET index over the next few days"),
        "llm_factors": ("foreign inflows, earnings upgrades, BOT "
                        "easing, positive Thai GDP = bullish; foreign "
                        "outflows, political instability, global "
                        "risk-off = bearish"),
    },
}


def norm_title(title):
    return re.sub(r"\W+", " ", title.lower())[:80]


def fetch_headlines(cfg):
    q = urllib.parse.quote(cfg["query"])
    url = ("https://news.google.com/rss/search?q=" + q
           + f"&hl=en-US&gl={cfg['gl']}&ceid={cfg['ceid']}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    cutoff = (datetime.now(timezone.utc)
              - timedelta(hours=cfg.get("lookback_h", LOOKBACK_H)))
    require = cfg.get("require_any")
    drop_res = [re.compile(p, re.I) for p in cfg.get("drop_title_re", ())]
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if require and not any(
                t in re.sub(r"[^a-z\- ]", " ", title.lower())
                for t in require):
            continue
        if any(rx.search(title) for rx in drop_res):
            continue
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
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt < cutoff:
            continue
        items.append({"title": title, "source": source, "dt": dt})
    # dedupe by normalized title, keep newest — real publish datetime,
    # not the day string, so within-day ordering isn't RSS-order luck
    seen, out = set(), []
    for it in sorted(items, key=lambda x: x["dt"], reverse=True):
        key = norm_title(it["title"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": it["title"], "source": it["source"],
                    "pub": it["dt"].astimezone(
                        timezone.utc).isoformat()})
    return out[:MAX_HEADLINES]


def lexicon_scores(cfg, headlines):
    scores = []
    for h in headlines:
        t = " " + re.sub(r"[^a-z\- ]", " ", h["title"].lower()) + " "
        t = re.sub(r"\s+", " ", t)
        s = 0
        for p in cfg["bull"]:
            if p in t:
                s += 1
        for p in cfg["bear"]:
            if p in t:
                s -= 1
        scores.append(max(-1, min(1, s)))
    return scores


def llm_prompt(cfg, headlines):
    lines = "\n".join(f"- {h['title']}" for h in headlines)
    return (
        f"You are scoring news sentiment toward {cfg['llm_desc']} for a "
        f"daily signal. For EACH headline below decide whether it is "
        f"{cfg['llm_dir']}. Factors: {cfg['llm_factors']}.\n\n"
        "Headlines:\n" + lines +
        "\n\nReply with ONLY a JSON array of integers, one per headline, "
        "same order, e.g. [1,-1,0,1]. No commentary."
    )


def _chat_once(base, key, model, prompt):
    url = base[:-3] + "/v1/chat/completions" if base.endswith("/v1") \
        else base + "/v1/chat/completions"
    body = {"model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": 2048}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT) as r:
        resp = json.load(r)
    msg = resp["choices"][0]["message"]
    text = msg.get("content") or ""
    if not text.strip():
        # reasoning models (e.g. cf gpt-oss) may leave content empty and
        # put the answer at the end of reasoning_content — take the LAST
        # array there.
        text = msg.get("reasoning_content") or ""
    matches = re.findall(r"\[[\s\-0-9.,]+\]", text)
    if not matches:
        raise RuntimeError(f"unparseable reply: {text[:200]}")
    scores = []
    for x in matches[-1].strip("[]").split(","):
        x = x.strip()
        if not x:
            continue
        try:
            scores.append(max(-1, min(1, int(float(x)))))
        except ValueError:
            continue  # non-numeric token — drop, length check downstream
    if not scores:
        raise RuntimeError(f"empty score array: {text[:200]}")
    return scores


def score_with_llm(cfg, headlines):
    env = load_env()
    keys = llm_keys(env)
    base = (env.get("GEMINI_BASE_URL") or "").rstrip("/")
    if not base and keys:
        base = GATEWAY_DEFAULT_BASE
    if not base:
        raise RuntimeError("no LLM base URL (GEMINI_BASE_URL unset)")
    if not keys:
        raise RuntimeError("no LLM key in secrets env files")
    model = env.get("NEWS_SENTIMENT_LLM_MODEL", "summary")
    prompt = llm_prompt(cfg, headlines)
    last_err = None
    for key in keys:
        try:
            return _chat_once(base, key, model, prompt)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (401, 403, 429):
                continue  # wrong key for this gateway — try the next one
            raise
        except Exception as e:
            last_err = e
            break  # timeout/network — other keys hit the same gateway
    raise RuntimeError(f"llm scorer failed: {last_err}")


def _render_csv(rows):
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "score", "n_headlines"])
    for d in sorted(rows):
        w.writerow([d] + rows[d])
    return buf.getvalue()


def write_csv(cfg, today, avg, n):
    DATA.mkdir(exist_ok=True)
    rows = {}
    # seed from the legacy mirror when the per-asset file is absent so
    # gold history (news_sentiment.csv, collecting since 2026-12-05)
    # carries into news_sentiment_xau.csv instead of restarting at zero.
    seed = cfg["csv"] if cfg["csv"].exists() else cfg.get("legacy")
    if seed and seed.exists():
        for r in csv.DictReader(open(seed)):
            rows[r["date"]] = [r["score"], r["n_headlines"]]
    rows[today] = [f"{avg:.4f}", str(n)]
    content = _render_csv(rows)
    cfg["csv"].write_text(content)
    if cfg.get("mirror"):
        cfg["mirror"].write_text(content)
    return len(rows)


def append_jsonl(path, today, asset, scores, headlines):
    """Append scored headlines, deduped on (date, asset, title) so a
    same-day re-run refreshes nothing twice."""
    seen = set()
    if path.exists():
        for ln in path.read_text().splitlines():
            try:
                r = json.loads(ln)
            except Exception:
                continue
            seen.add((r.get("date"), r.get("asset"),
                      norm_title(r.get("title") or "")))
    with open(path, "a") as f:
        for s, h in zip(scores, headlines):
            key = (today, asset, norm_title(h["title"]))
            if key in seen:
                continue
            seen.add(key)
            f.write(json.dumps(
                {"date": today, "asset": asset, "title": h["title"],
                 "source": h["source"], "score": int(s),
                 "pub": h.get("pub")},
                ensure_ascii=False) + "\n")


def main():
    dry = "--dry-run" in sys.argv
    wanted = [a for a in sys.argv[1:] if a in ASSETS] or list(ASSETS)
    scorer = os.environ.get("NEWS_SENTIMENT_SCORER", "lexicon")
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    jsonl_path = DATA / f"news_headlines_{today[:7]}.jsonl"
    ok = 0
    for asset in wanted:
        cfg = ASSETS[asset]
        try:
            headlines = fetch_headlines(cfg)
        except Exception as e:
            print(f"[{asset}] fetch failed: {e}", file=sys.stderr)
            continue
        if not headlines:
            print(f"[{asset}] no recent headlines — skipped")
            continue
        used = "lexicon"
        if scorer == "llm":
            try:
                scores = score_with_llm(cfg, headlines)
                used = "llm"
            except Exception as e:
                print(f"[{asset}] llm scorer failed ({e}) — "
                      "lexicon fallback", file=sys.stderr)
                scores = lexicon_scores(cfg, headlines)
        else:
            scores = lexicon_scores(cfg, headlines)
        n = min(len(scores), len(headlines))
        scores, headlines = scores[:n], headlines[:n]
        avg = sum(scores) / n if n else 0.0
        print(f"[{asset}] date={today} score={avg:+.3f} n={n} "
              f"scorer={used}")
        for s, h in list(zip(scores, headlines))[:10]:
            print(f"  {s:+d}  {h['title'][:90]}")
        if dry:
            continue
        ndays = write_csv(cfg, today, avg, n)
        append_jsonl(jsonl_path, today, asset, scores, headlines)
        ok += 1
        print(f"[{asset}] wrote {cfg['csv'].name} ({ndays} days) + "
              f"{jsonl_path.name}")
    if dry:
        print("[dry-run] not written")
    elif ok == 0:
        print("no assets produced headlines — nothing written",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
