#!/usr/bin/env python3
"""Daily multi-asset news sentiment collector for the causality lab.

Per asset (Google News RSS, no key), fetches recent headlines and
scores their directional tone, appending a daily row to
data/news_sentiment_<asset>.csv:

    date,score,n_headlines,scorer
    2026-12-14,0.21,27,lexicon

score in [-1,+1]: +1 = bullish for the asset, -1 = bearish,
0 = neutral/none. `scorer` tags which construct produced the row
(llm|lexicon; empty on rows written before the column existed —
all of those are lexicon-era).

  xau  gold price (XAU)   en feed: gold price OR XAU OR bullion
                          th feed: ราคาทอง OR ทองคำ OR สมาคมทองคำ
                          (OPS-2323 — Thai retail gold-price reports
                          are the strongest local gold signal)
  thb  THB vs USD         en feed: USD/THB OR Thai baht OR BOT
                          th feed: ค่าเงินบาท OR บาท/ดอลลาร์ OR ดอกเบี้ย
                          OR แบงก์ชาติ OR อัตราแลกเปลี่ยน
                          (+1 = baht APPRECIATES vs USD, i.e. USD/THB
                          falls; consumers comparing to thb_ret — the
                          USD/THB return in analyze.py — must flip sign)
  set  SET index          en feed: SET index OR SET50 OR Thai stock market
                          th feed: หุ้นไทย OR SET50 OR ดัชนีหุ้น OR
                          ตลาดหุ้น OR ตลาดหลักทรัพย์

thb/set/xau each merge TWO Google News feeds (en + th, hl/gl/ceid per
feed) into ONE headline pool — sentiment is about the asset, not the
language (OPS-2291 for thb/set, OPS-2323 for xau). require_any/
drop_title_re are per-feed because Thai fuzzy-match spam differs
from English.

Scoring window is per asset (xau 30h, thb 120h, set 168h — see
lookback_h in ASSETS): thin feeds need the wider window
to clear MAX_HEADLINES noise, so thb/set scores are trailing-window
sentiment, not single-day.

Gold keeps the legacy filename data/news_sentiment.csv as a
byte-identical mirror of news_sentiment_xau.csv — score_window.py
load_sentiment() and tech_snapshot.py read it unchanged, so the
sentgate/sentaug/sentsolo variants are unaffected. The first run
seeds news_sentiment_xau.csv from the legacy file's history.

Raw scored headlines persist to data/news_headlines_YYYY-MM.jsonl
({"date","asset","title","source","score","pub","lang","scorer",
"lexicon_score"}; date = scoring date, same as the CSV row; pub =
ISO-8601 UTC article publish time; lang = feed language en|th;
scorer = construct behind `score`; lexicon_score = the always-
computed lexicon pass for the same headline) before being
discarded — the experiment record for LLM re-scoring, lexicon
audits, and scorer-seam forensics. data/ is gitignored; the JSONL
accumulates on the job host (tony-dell).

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
NEWS_SENTIMENT_LLM_MODEL (default `gemini-2.5-flash-lite` — the cheap
lane, ~2-6s/call live-verified 2026-12-22; the old `summary` default
resolves to qwen3:14b@tony-omen, a reasoning lane that timed out at
LLM_TIMEOUT=120s on the real 30-headline prompt, verified twice
2026-12-22 — OPS-3066. `chat-local` is $0-only but too small for
batch prompts per ssot.llm-gateway notes). Any LLM failure falls
back to lexicon so the daily chain never stalls.

Parallel lexicon series (spec-gap remainder of the 2026-12-22 LLM
flip, card lab-flip-live-thb-sentiment-scorer-to-ll-ced026): every
non-dry run ALSO writes data/news_sentiment_<asset>_lexicon.csv —
same date,score,n_headlines,scorer schema, scorer always "lexicon" —
so the lexicon construct keeps accumulating on the same headline
pools for direct llm-vs-lexicon comparison (the ~0-corr verdict was
on lexicon; the eval needs both constructs post-flip, not just
pre-flip lexicon history). The lexicon file self-seeds (never reads
the main CSV — post-flip main rows may be llm and must not leak in),
so its history starts at the first run of this code; pre-flip
lexicon rows remain in the main per-asset CSVs (scorer empty/lexicon)
and the JSONL's lexicon_score field backfills per-headline detail.
xau's legacy mirror news_sentiment.csv mirrors only the MAIN series —
no lexicon mirror (no legacy consumer needs one).

Thai coverage (OPS-2291, landed 2026-12-13): thb/set pools now mix
en+th titles. Chosen design: compact Thai finance lexicons
(BULL_*/BEAR_*_TH) inside the lexicon scorer — NOT llm-required — so
lexicon mode keeps working unattended; the LLM scorer already reads
Thai titles natively (prompt notes mixed en/th input). Thai phrases
match substrings on the raw lowercased title (Thai has no case and no
intra-word spaces; norm_title's [a-z- ] reduction would erase them).
Directional anchors are asset-specific: thb bull = baht appreciates
(USD/THB falls, BOT tightening); set bull = index up (foreign net
buying, BOT easing). Bare ขึ้น/ลง are deliberately NOT used — they
collide with ขึ้นทะเบียน/ลงทะเบียน (exchange listing). BOT rate
phrases for thb are context-gated via th_rules (only count when the
title names the BOT — unanchored ลดดอกเบี้ย would score Fed/mortgage
news with inverted direction); set rate phrases stay unconditional
(any-CB tightening is equity-bearish anyway). Residual
approximation: unanchored phrases like นโยบายการเงินตึง can match Fed
news in a mixed pool; the LLM scorer resolves that when enabled.

xau Thai coverage (OPS-2323, 2026-12-13): the xau pool now also mixes
in the TH:th gold feed — Thai retail gold-price reports (ราคาทองวันนี้
… เปิดตลาด/ปิดตลาด <direction> <amount> บาท) are the dominant local
gold signal and were invisible to the en-only feed. Same design as
OPS-2291: BULL/BEAR_XAU_TH substring-match the raw lowercased title
and sum with the English pass. xau-specific choices, verified against
a 7-day live-feed sample (~89 items):
  - Direction words, not topic mentions: คงที่/ไม่ขยับ/ทรงตัว/ผันผวน
    score 0 by absence — most Thai gold headlines are shop-price
    reports whose only content is a price level.
  - Bare ขึ้น/ลง are NOT used (same trap as thb/set plus more): bare
    ขึ้น inside up-compounds (เพิ่มขึ้น/สูงขึ้น/…) added +1 to every
    up-report AND systematically cancelled Fed-hike items
    (ขึ้นดอกเบี้ย -1 vs ขึ้น +1 -> 0 instead of -1) in live testing;
    bare ลง has the ลงทุน ("investment") false-friend. Compound and
    gold-anchored forms (เพิ่มขึ้น, ทองร่วง, ปรับลด, ลดลง, …) carry
    the signal instead.
  - บาทอ่อน/บาทแข็ง deliberately excluded: they are THB-asset terms
    (USD/THB direction); vs USD-XAU their sign is ambiguous and in
    local-price reports they often explain rather than oppose the
    gold move. ดอลลาร์อ่อน/แข็ง IS used — dollar direction vs gold is
    unambiguous regardless of quoted pair.
  - Rate phrases stay UNGATED (unlike thb): for gold, any-CB easing
    is bullish and tightening bearish — no BOT-vs-Fed inversion.
  - Feed drop_title_re removes direction-neutral stats roundups
    (เช็คสถิติการปรับขึ้น-ลง — both directions in one title) and
    exchange-listing items (ทองคำขึ้นทะเบียน would false-bull via
    anchored ทองคำขึ้น).
  - Lookback stays 30h: the Thai gold feed is DENSE (~26 items/30h —
    multiple shop-price updates daily), unlike thin thb/set; the
    merged pool saturates MAX_HEADLINES and Thai items dominate
    post-seam. Caveat: Thai reports are baht RETAIL prices — they
    co-move with USD spot XAU but embed the USD/THB rate; treat the
    series as Thai gold sentiment, not pure spot direction.

SEAM: adding the th feeds changed the thb/set/xau series constructs —
pre-seam rows are English-only, post-seam rows mix en+th (lang field
in the JSONL marks which is which). xau's seam lands with THIS
change (OPS-2323), one dispatch-cycle after the thb/set seam — the
two merge dates may differ by a day or share one. The ~2027-01-04
sentiment eval must split each series at the first CSV row written
after its change reaches tony-dell (merge date of the dispatch
branch).

Fetch resilience (card news-sentiment-py-rss-429s-silently-drop-dab237,
2026-12-19): Google News RSS answers bursts with HTTP 429 and the lab
chain exits 0 regardless, so a throttled day used to vanish silently.
Each asset's fetch_headlines now retries (initial + 3 tries, 5/20/60s
backoff + jitter) on 429/5xx/transport errors, asset fetches are
staggered 2-5s apart with a 1s gap between an asset's feeds, every
non-dry run rewrites data/news_sentiment_fetch_status.json (per-run
fetch-health sentinel for watchdogs), and an asset that still fails
posts ONE chaba-admin warn event (severity=warn, requires_response)
via scripts/ada/chaba_event.py — the same lane the ops watchdogs use —
so the miss reaches monitoring instead of only stderr.

Usage:
    python3 news_sentiment.py            # score all assets
    python3 news_sentiment.py --dry-run  # print headlines + scores, no write
    python3 news_sentiment.py xau thb    # subset of assets

After writing the CSVs, a non-dry run also publishes the day's per-asset
scores to MDDB collection ada-cms-automation, key 'market-sentiment'
({date, xau/thb/set: {score,n,scorer}}) for the market-report CMS page,
plus an append-only per-date history doc 'market-sentiment-YYYY-MM-DD'
(card mddb-market-sentiment-doc-is-rolling-1-d-c5888d) so sentiment
survives local CSV loss — consumers query /v1/search with a meta filter
on history_date. The publish is best-effort: MDDB failures warn on
stderr and never fail the lab chain. MDDB_CMS_URL / MDDB_BASE_URL /
MDDB_BASE override the default CMS endpoint.
"""
import csv
import email.utils
import http.client
import importlib.util
import json
import os
import random
import re
import sys
import time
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
LLM_TIMEOUT = 120  # flash-lite lane answers in ~2-6s when healthy; a
                   # leg needing >2min is jammed — fail to lexicon
                   # instead of stalling the daily chain
# Transport failures (timeout/URLError-class) are per-KEY, not
# gateway-wide: another virtual key can land on a healthier leg, so
# score_with_llm continues to the next key — but bounded, so a truly
# jammed gateway still fails fast to lexicon (OPS-3066).
LLM_MAX_TIMEOUTS = 2

# Google News RSS throttles bursts with HTTP 429 — the 2026-12-19 lab
# run lost ALL three assets (xau/thb/set) to back-to-back feed hits and
# the day silently never existed (RSS snapshots can't be backfilled).
# Each asset's fetch_headlines gets bounded retry, and the per-asset
# fetches are staggered so the six daily RSS hits don't land at once.
FETCH_RETRY_DELAYS = (5, 20, 60)  # base backoff before retry N (+jitter)
FETCH_STAGGER_S = (2.0, 5.0)      # uniform sleep between asset fetches
FEED_GAP_S = 1.0                  # pause between an asset's two feeds

# HTTP statuses worth retrying — 429 throttle plus transient 5xx.
# Other 4xx (404/403) are permanent: fail fast, don't burn the window.
_RETRYABLE_HTTP = {429, 500, 502, 503, 504}
# Transport-level failures safe to retry (ConnectionError covers
# ConnectionReset/Aborted; TimeoutError covers socket.timeout on 3.10+).
# HTTPError is a URLError subclass — the isinstance order below keeps
# every non-2xx classified by status code first.
_RETRYABLE_NET = (
    urllib.error.URLError, TimeoutError, ConnectionError,
    http.client.RemoteDisconnected, http.client.IncompleteRead,
)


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
    "safe-haven", "safe haven", "central bank buy", "central bank buying",
    "central bank purchase", "central bank hoard", "record high",
    "record surge", "rally", "soar", "jump", "gain", "rise", "climb",
    "rebound", "inflation", "geopolitical", "tariff", "rate cut",
    "easing", "weaken", "dollar falls", "dollar drops",
    "dollar slides", "etf inflow", "buying", "demand", "upgrade",
    "debt crisis", "recession fear", "flight to safety", "bullish",
]
BEAR_XAU = [
    "plunge", "slump", "tumble", "drop", "fall", "selloff", "sell-off",
    " sells ", " sold ", " sale ", " sales ", " offload", " divest",
    " dumps ", "central bank sell",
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

# --- Thai lexicons (OPS-2291) ---------------------------------------
# Matched as substrings on the raw lowercased title — Thai has no case
# and compounds are written without spaces, so the [a-z- ] normalization
# used for English would erase them entirely. Direction is anchored per
# asset exactly like the English lists: thb bull = baht appreciates
# (USD/THB falls, BOT tightening); set bull = index up. Bare ขึ้น/ลง are
# avoided — they collide with ขึ้นทะเบียน/ลงทะเบียน (exchange listing).
# "บาท/ดอลลาร์" is the Thai convention for the USD/THB quote, so its
# direction words invert vs the baht phrases (บาท/ดอลลาร์ลง = USD/THB
# falls = baht bull).

BULL_THB_TH = [
    "บาทแข็ง", "บาทขึ้น", "บาทฟื้น",
    "ดอลลาร์อ่อน", "ดอลล์อ่อน",
    "บาท/ดอลลาร์ลด", "บาท/ดอลลาร์ร่วง", "บาท/ดอลลาร์ลง",
    "บาท/ดอลลาร์ต่ำสุด", "บาท/ดอลลาร์ทำจุดต่ำสุด",
    "บาทต่อดอลลาร์ลด", "บาทต่อดอลลาร์ร่วง", "บาทต่อดอลลาร์ลง",
    "บาทต่อดอลลาร์ต่ำสุด", "บาทต่อดอลลาร์ทำจุดต่ำสุด",
    "usd thb ลด", "usd thb ร่วง", "usd thb ลง", "usd thb ต่ำสุด",
    "usd/thb ลด", "usd/thb ร่วง", "usd/thb ลง", "usd/thb ต่ำสุด",
    "บาทกลับมาแข็ง", "บาทกลับแข็ง", "บาทพลิกแข็ง", "บาทเด้ง",
    "ขึ้นดอกเบี้ยนโยบาย", "ดอกเบี้ยนโยบายขึ้น", "เพิ่มดอกเบี้ยนโยบาย",
    "ดอกเบี้ยนโยบายเพิ่ม", "ดอกเบี้ยนโยบายสูงขึ้น",
    "นโยบายการเงินตึง", "นโยบายการเงินเข้มงวด",
    "เงินทุนไหลเข้า",
]
BEAR_THB_TH = [
    "บาทอ่อน", "บาทลง",
    "ดอลลาร์แข็ง", "ดอลล์แข็ง",
    "บาท/ดอลลาร์ขึ้น", "บาท/ดอลลาร์พุ่ง", "บาท/ดอลลาร์ทะลุ",
    "บาท/ดอลลาร์สูงสุด", "บาท/ดอลลาร์ทำจุดสูงสุด",
    "บาทต่อดอลลาร์ขึ้น", "บาทต่อดอลลาร์พุ่ง", "บาทต่อดอลลาร์ทะลุ",
    "บาทต่อดอลลาร์สูงสุด", "บาทต่อดอลลาร์ทำจุดสูงสุด",
    "usd thb ขึ้น", "usd thb พุ่ง", "usd thb ทะลุ", "usd thb สูงสุด",
    "usd/thb ขึ้น", "usd/thb พุ่ง", "usd/thb ทะลุ", "usd/thb สูงสุด",
    "ลดดอกเบี้ยนโยบาย", "ดอกเบี้ยนโยบายลด", "ดอกเบี้ยนโยบายลดลง",
    "ผ่อนคลายนโยบายการเงิน", "นโยบายการเงินผ่อนคลาย",
    "นโยบายการเงินอั้นละ", "นโยบายการเงินคลายตัว",
    "เงินทุนไหลออก", "อ่อนค่าสุด", "อ่อนค่าต่ำสุด",
    "บาทต่ำสุด", "บาททำจุดต่ำสุด", "ค่าเงินบาทต่ำสุด",
    "บาทกลับมาอ่อน", "บาทกลับอ่อน", "บาทพลิกอ่อน", "บาทร่วง",
    "บาทหลุด", "ค่าเงินบาทหลุด",
]

BULL_SET_TH = [
    "หุ้นพุ่ง", "หุ้นขึ้น", "หุ้นบวก", "หุ้นทะลุ", "หุ้นฟื้นตัว",
    "หุ้นดีดตัว", "หุ้นปรับตัวขึ้น", "หุ้นทำจุดสูงสุด", "หุ้นสูงสุด",
    "ดัชนีขึ้น", "ดัชนีพุ่ง", "ดัชนีบวก", "ดัชนีทะลุ", "ดัชนีฟื้นตัว",
    "ดัชนีดีดตัว", "ดัชนีปรับตัวขึ้น", "ดัชนีทำจุดสูงสุด", "ดัชนีสูงสุด",
    "ตลาดหุ้นพุ่ง", "ตลาดหุ้นขึ้น", "ตลาดหุ้นบวก", "ตลาดหุ้นทะลุ",
    "ตลาดหุ้นฟื้นตัว", "ตลาดหุ้นดีดตัว", "ตลาดหุ้นปรับตัวขึ้น",
    "ตลาดหุ้นแข็งแกร่ง",
    "หุ้นไทยพุ่ง", "หุ้นไทยขึ้น", "หุ้นไทยบวก", "หุ้นไทยทะลุ",
    "หุ้นไทยฟื้นตัว", "หุ้นไทยปรับตัวขึ้น", "หุ้นไทยทำจุดสูงสุด",
    "set50 พุ่ง", "set50 ขึ้น", "set50 บวก", "set50 ทะลุ",
    "set50 ฟื้นตัว", "set50 ดีดตัว", "set50 ทำจุดสูงสุด",
    "set50 สูงสุด", "set 50 พุ่ง", "set 50 ขึ้น", "set 50 บวก",
    "ปิดบวก", "เปิดบวก", "ปิดตลาดบวก", "ย่อตัวขึ้น",
    "ซื้อสุทธิ", "ต่างชาติซื้อสุทธิ", "ต่างชาติซื้อ",
    "เงินไหลเข้า", "เงินทุนไหลเข้า", "เงินลงทุนไหลเข้า",
    "เศรษฐกิจฟื้นตัว", "เศรษฐกิจฟื้น", "เศรษฐกิจเติบโต",
    "เศรษฐกิจขยายตัว", "เศรษฐกิจดีขึ้น", "เศรษฐกิจไทยโต",
    "ลดดอกเบี้ย", "ดอกเบี้ยลด", "ดอกเบี้ยลดลง", "ลดอัตราดอกเบี้ย",
    "ผ่อนคลายนโยบายการเงิน", "นโยบายการเงินผ่อนคลาย",
    "นโยบายการเงินอั้นละ",
]
BEAR_SET_TH = [
    "หุ้นลง", "หุ้นร่วง", "หุ้นลบ", "หุ้นทะลุลง", "หุ้นปรับตัวลง",
    "หุ้นทำจุดต่ำสุด", "หุ้นต่ำสุด", "หุ้นอ่อนแรง",
    "ดัชนีลง", "ดัชนีร่วง", "ดัชนีลบ", "ดัชนีทะลุลง",
    "ดัชนีปรับตัวลง", "ดัชนีทำจุดต่ำสุด", "ดัชนีต่ำสุด",
    "ดัชนีอ่อนแรง", "ดัชนีหลุด",
    "ตลาดหุ้นลง", "ตลาดหุ้นร่วง", "ตลาดหุ้นลบ", "ตลาดหุ้นทะลุลง",
    "ตลาดหุ้นปรับตัวลง", "ตลาดหุ้นผันผวน", "ตลาดหุ้นอ่อนแรง",
    "หุ้นไทยลง", "หุ้นไทยร่วง", "หุ้นไทยลบ", "หุ้นไทยทะลุลง",
    "หุ้นไทยปรับตัวลง", "หุ้นไทยทำจุดต่ำสุด", "หุ้นไทยต่ำสุด",
    "set50 ลง", "set50 ร่วง", "set50 ลบ", "set50 ทะลุลง",
    "set50 ปรับตัวลง", "set50 ทำจุดต่ำสุด", "set50 ต่ำสุด",
    "set 50 ลง", "set 50 ร่วง", "set 50 ลบ",
    "ปิดลบ", "ปิดร่วง", "เปิดร่วง", "ปิดตลาดลบ", "ย่อตัวลง",
    "ปิดดิ่ง", "เปิดดิ่ง", "ปิดตลาดดิ่ง",
    "ขายสุทธิ", "ต่างชาติขายสุทธิ", "ต่างชาติขาย", "เทขาย",
    "เงินไหลออก", "เงินทุนไหลออก", "เงินลงทุนไหลออก",
    "เศรษฐกิจชะลอ", "เศรษฐกิจหดตัว", "เศรษฐกิจซบเซา",
    "เศรษฐกิจถดถอย", "เศรษฐกิจตกต่ำ", "เศรษฐกิจไม่ฟื้น",
    "ขึ้นดอกเบี้ย", "ดอกเบี้ยขึ้น", "เพิ่มดอกเบี้ย", "ดอกเบี้ยเพิ่ม",
    "ขึ้นอัตราดอกเบี้ย", "เพิ่มอัตราดอกเบี้ย",
    "นโยบายการเงินตึง", "นโยบายการเงินเข้มงวด",
]

# xau — bullish for the gold price (USD XAU). Thai gold headlines are
# dominated by retail shop-price reports (ราคาทองวันนี้ … เปิดตลาด/
# ปิดตลาด <dir> <amount> บาท) plus spot wrap coverage; direction
# words carry the signal, topic mentions (ราคาทอง, สมาคมทองคำ,
# ร้านทอง) score 0 by absence. Unlike thb, rate phrases are UNGATED —
# for gold any-CB easing is bullish / tightening bearish, no BOT-vs-
# Fed inversion. บาทอ่อน/แข็ง deliberately absent (THB-asset terms,
# ambiguous vs USD-XAU); ดอลลาร์ direction is unambiguous so it's
# used. Bare ขึ้น/ลง absent — see docstring (ขึ้น cancels Fed-hike
# items, ลง collides with ลงทุน). Verified on a 7-day live sample.
BULL_XAU_TH = [
    # gold-anchored up — ทอง* forms cover ราคาทอง*/ทองคำ* by
    # substring; แท่ง/รูปพรรณ variants listed where not contiguous
    "ทองขึ้น", "ทองพุ่ง", "ทองบวก", "ทองฟื้น", "ทองดีด", "ทองทะยาน",
    "ทองรีบาวด์",
    "ทองคำขึ้น", "ทองคำพุ่ง", "ทองคำบวก", "ทองคำฟื้น", "ทองคำดีด",
    "ทองคำทะยาน", "ทองคำรีบาวด์",
    "ทองแท่งขึ้น", "ทองแท่งพุ่ง", "ทองแท่งฟื้น",
    "ทองรูปพรรณขึ้น", "ทองรูปพรรณพุ่ง",
    # session-wrap up (same template as the set lexicon)
    "เปิดตลาดบวก", "ปิดตลาดบวก", "เปิดบวก", "ปิดบวก",
    "เปิดตลาดขึ้น", "ปิดตลาดขึ้น", "ตลาดขึ้น",
    "ทะลุขึ้น", "ทำจุดสูงสุด", "จุดสูงสุด", "ราคาสูงสุด",
    # unanchored direction verbs — the feed is gold-required so these
    # read as gold moves; compounds carry what bare ขึ้น/ลง would
    "พุ่ง", "ทะยาน", "บวก", "ฟื้น", "ดีด", "รีบาวด์",
    "เพิ่มขึ้น", "สูงขึ้น", "ปรับขึ้น", "ปรับตัวขึ้น", "พุ่งขึ้น",
    "ดีดขึ้น", "ฟื้นขึ้น", "ขยับขึ้น", "ยกขึ้น",
    # any-CB easing -> gold bull
    "ลดดอกเบี้ย", "ดอกเบี้ยลด", "ดอกเบี้ยลดลง", "ลดอัตราดอกเบี้ย",
    "ผ่อนคลายนโยบายการเงิน", "นโยบายการเงินผ่อนคลาย",
    "นโยบายการเงินอั้นละ", "เฟดลด", "เฟดผ่อนคลาย",
    # weak dollar / falling yields -> gold bull
    "ดอลลาร์อ่อน", "ดอลล์อ่อน", "ดอลลาร์อ่อนค่า", "ค่าเงินดอลลาร์อ่อน",
    "ดอลลาร์อ่อนลง", "ดอลลาร์ร่วง", "ดอลลาร์ลด",
    "ยีลด์ร่วง", "ยีลด์ลด", "ยีลด์ชะลอ", "ผลตอบแทนลด",
    "บอนด์ยีลด์ร่วง", "อัตราผลตอบแทนลด",
    # safe haven / CB gold demand / inflation hedge
    "เงินเฟ้อ", "วิกฤต", "สงคราม", "ตึงเครียด",
    "ซื้อทอง", "กว้านซื้อ", "สะสมทอง", "ธนาคารกลางซื้อทอง",
    "อุปสงค์ทอง", "อุปสงค์ทองคำ",
]
BEAR_XAU_TH = [
    # gold-anchored down
    "ทองลง", "ทองร่วง", "ทองดิ่ง", "ทองลบ", "ทองลดลง",
    "ทองคำลง", "ทองคำร่วง", "ทองคำดิ่ง", "ทองคำลบ", "ทองคำลดลง",
    "ทองแท่งลง", "ทองแท่งร่วง", "ทองแท่งดิ่ง",
    "ทองรูปพรรณลง", "ทองรูปพรรณร่วง",
    # session-wrap down
    "เปิดตลาดลบ", "ปิดตลาดลบ", "เปิดลบ", "ปิดลบ",
    "เปิดตลาดร่วง", "ปิดตลาดร่วง", "เปิดร่วง", "ปิดร่วง",
    "ปิดดิ่ง", "เปิดดิ่ง", "ตลาดลง", "ทองร่วงลง", "ร่วงลง",
    "ย่อตัวลง", "ทำจุดต่ำสุด", "จุดต่ำสุด", "ราคาต่ำสุด",
    "ทองต่ำสุด", "ทองคำต่ำสุด", "ตลาดต่ำสุด",
    "ทะลุลง", "หลุด",
    # unanchored direction verbs
    "ร่วง", "ดิ่ง", "ลบ", "ลดลง", "ปรับลด",
    "ราคาลง", "ราคาลด", "ราคาลดลง",
    # any-CB tightening -> gold bear
    "ขึ้นดอกเบี้ย", "ดอกเบี้ยขึ้น", "ดอกเบี้ยเพิ่ม", "เพิ่มดอกเบี้ย",
    "ขึ้นอัตราดอกเบี้ย", "เพิ่มอัตราดอกเบี้ย", "ดอกเบี้ยสูงขึ้น",
    "นโยบายการเงินตึง", "นโยบายการเงินเข้มงวด", "เฟดขึ้นดอกเบี้ย",
    # strong dollar / rising yields -> gold bear
    "ดอลลาร์แข็ง", "ดอลล์แข็ง", "ดอลลาร์แข็งค่า", "ค่าเงินดอลลาร์แข็ง",
    "ดอลลาร์แข็งขึ้น", "ดอลลาร์พุ่ง", "ดอลลาร์ขึ้น",
    "ยีลด์พุ่ง", "ยีลด์ขึ้น", "ยีลด์สูงขึ้น", "ผลตอบแทนเพิ่ม",
    "อัตราผลตอบแทนเพิ่ม",
    # profit-taking / selling
    "ขายทอง", "เทขายทอง", "ทำกำไร", "ขายทำกำไร",
    # central-bank selling (direction-specific pair to ธนาคารกลางซื้อทอง)
    "ธนาคารกลางขาย", "ขายทองคำ",
]

# Each asset's "feeds" are merged into ONE headline pool before
# scoring — sentiment is about the asset, not the language. Per-feed
# keys: query, hl (RSS hl param), gl, ceid, lang (en|th — recorded in
# the JSONL), require_any (substring gate; matched against BOTH the
# [a-z- ]-normalized and the raw-lowercased title so Thai terms work),
# require_re (optional regex gate on the raw title), drop_title_re.
ASSETS = {
    "xau": {
        "lookback_h": 30,  # kept at 30h — the TH gold feed is dense
                           # (~26 items/30h, multiple shop-price updates
                           # daily) so the merged pool saturates
                           # MAX_HEADLINES without a wider window
                           # (OPS-2323 decision, see docstring)
        "feeds": [
            {"query": "gold price OR XAU OR bullion",
             "hl": "en-US", "gl": "US", "ceid": "US:en",
             "lang": "en"},
            # Thai retail gold-price reports — the dominant local gold
            # signal (OPS-2323), same TH:th shape as the thb/set feeds.
            # require_any: ทอง covers ทองคำ/ราคาทอง/ทองแท่ง/ทองรูปพรรณ/
            # สมาคมทองคำ (all contain it); gold/xau catch English-
            # titled strays. drop_title_re removes direction-neutral
            # stats roundups (both directions in one title -> the
            # lexicon can't net them) and listing items
            # (ทองคำขึ้นทะเบียน would false-bull via anchored
            # ทองคำขึ้น).
            {"query": "ราคาทอง OR ทองคำ OR สมาคมทองคำ",
             "hl": "th", "gl": "TH", "ceid": "TH:th",
             "lang": "th",
             "require_any": ["ทอง", "gold", "xau"],
             "drop_title_re": [
                 r"ขึ้น\s*[-–—]?\s*ลง|ลง\s*[-–—]?\s*ขึ้น",
                 r"ขึ้นทะเบียน|ลงทะเบียน|จดทะเบียน"]},
        ],
        "csv": DATA / "news_sentiment_xau.csv",
        "lex_csv": DATA / "news_sentiment_xau_lexicon.csv",
        "legacy": DATA / "news_sentiment.csv",
        "mirror": DATA / "news_sentiment.csv",
        "bull": BULL_XAU, "bear": BEAR_XAU,
        "bull_th": BULL_XAU_TH, "bear_th": BEAR_XAU_TH,
        "llm_desc": "GOLD (bullion/XAU)",
        "llm_dir": ("bullish (+1), bearish (-1), or neutral (0) for "
                    "the gold price over the next few days"),
        "llm_factors": ("central-bank buying/demand = bullish; rate "
                        "hikes, strong USD, ETF outflows = bearish; "
                        "safe-haven demand, inflation, geopolitical "
                        "risk = bullish; Thai retail gold-price reports "
                        "(ราคาทอง) quote the local baht price which "
                        "co-moves with USD spot — score their "
                        "direction words toward gold"),
    },
    "thb": {
        "lookback_h": 120,
        "feeds": [
            {"query": "USD/THB OR Thai baht OR BOT",
             "hl": "en-US", "gl": "TH", "ceid": "TH:en",
             "lang": "en",
             # Google OR-matching is fuzzy: the baht feed returns Bybit
             # "Convert 500 THB to ..." boilerplate (~60% of items) and
             # off-topic Thai news. Drop converter spam and require a
             # baht/Fed-ish term so n_headlines counts real coverage.
             "drop_title_re": [r"^convert\s+[\d.]"],
             "require_any": ["baht", "usd thb", "usd-thb", "usdthb",
                             "bot"]},
            # Thai-language feed — same query shape as the gn-fin-th-th
            # feed in scripts/ada/news-feeds.json (hl=th&gl=TH&ceid=TH:th).
            # require keeps BOT/FX context so gold-in-baht or deposit-rate
            # items that slip through the OR query don't enter the pool.
            {"query": ("ค่าเงินบาท OR บาท/ดอลลาร์ OR ดอกเบี้ย OR "
                       "แบงก์ชาติ OR อัตราแลกเปลี่ยน"),
             "hl": "th", "gl": "TH", "ceid": "TH:th",
             "lang": "th",
             # Every term implies baht/BOT context — bare
             # อัตราแลกเปลี่ยน/ดอกเบี้ย would let DXY, mortgage-ad and
             # bond-news items (which mention บาท in passing) in.
             "require_any": ["บาท", "ค่าเงิน", "แบงก์ชาติ",
                             "ธนาคารแห่งประเทศไทย", "กนง"]},
        ],
        "csv": DATA / "news_sentiment_thb.csv",
        "lex_csv": DATA / "news_sentiment_thb_lexicon.csv",
        "bull": BULL_THB, "bear": BEAR_THB,
        "bull_th": BULL_THB_TH, "bear_th": BEAR_THB_TH,
        # BOT rate phrases gated on the title naming the central bank —
        # unanchored ลดดอกเบี้ย/ขึ้นดอกเบี้ย would score Fed and mortgage
        # news with INVERTED direction (Fed cut -> baht bull, not bear).
        "th_rules": [{
            # BOT only — bare แบงก์ชาติ also means 'central bank of X'
            # (แบงก์ชาติฮ่องกง/ญี่ปุ่น/สหรัฐ) whose hikes would score
            # inverted for the baht.
            "if_re": (r"กนง|ธนาคารแห่งประเทศไทย"
                      r"|แบงก์ชาติ(?!\s*(?:ฮ่องกง|ญี่ปุ่น|สหรัฐ|ยุโรป"
                      r"|จีน|เกาหลี|อังกฤษ|แคนาดา|ออสเตรเลีย|สิงคโปร์"
                      r"|ไต้หวัน|มาเลเซีย|อินเดีย))"),
            "bull": ["ขึ้นดอกเบี้ย", "ดอกเบี้ยขึ้น", "เพิ่มดอกเบี้ย",
                     "ดอกเบี้ยเพิ่ม", "ขึ้นอัตราดอกเบี้ย",
                     "เพิ่มอัตราดอกเบี้ย"],
            "bear": ["ลดดอกเบี้ย", "ดอกเบี้ยลด", "ดอกเบี้ยลดลง",
                     "ลดอัตราดอกเบี้ย", "ผ่อนคลายนโยบายการเงิน",
                     "นโยบายการเงินผ่อนคลาย", "นโยบายการเงินอั้นละ",
                     "นโยบายการเงินคลายตัว"],
        }],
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
        "lookback_h": 168,
        "feeds": [
            {"query": "SET index OR SET50 OR Thai stock market",
             "hl": "en-US", "gl": "TH", "ceid": "TH:en",
             "lang": "en",
             # Same fuzzy-match problem: US/Korea market wrap stories
             # slip through the OR query. Require an actual SET/
             # Thai-market term.
             "require_any": ["set index", "set50", "thai stock",
                             "thai shares", "stock exchange of thailand",
                             "thai bourse", "set composite"]},
            # NOTE: do NOT add BOT terms (กนง./ดอกเบี้ยนโยบาย) to this
            # query — verified 2026-12-13 they flood the RSS snapshot
            # with evergreen rate-decision articles and crowd fresh
            # stock news out of the lookback window (n collapsed 30->2).
            {"query": ("หุ้นไทย OR SET50 OR ดัชนีหุ้น OR ตลาดหุ้น OR "
                       "ตลาดหลักทรัพย์"),
             "hl": "th", "gl": "TH", "ceid": "TH:th",
             "lang": "th",
             # Must anchor on THAILAND — bare หุ้น/ดัชนี/ตลาดหุ้น also
             # match foreign-market wraps (ตลาดหุ้นยุโรป, ดัชนีหุ้นเอเชีย)
             # whose ปิดลบ/ปิดบวก would pollute the SET score. หุ้น(?!ธุรกิจ)
             # alone isn't enough (หุ้นยุโรป), so it's not listed. The
             # BOT anchors admit fuzzy-matched rate headlines that also
             # carry a stock term — pure BOT news isn't in this query
             # (adding it floods the snapshot with evergreen articles).
             "require_re": [r"หุ้นไทย", r"ตลาดหุ้นไทย", r"ตลาดหลักทรัพย์",
                            r"หุ้นในประเทศ",
                            r"[Ss][Ee][Tt]\s*50",
                            r"(?<![A-Za-z])SET(?![A-Za-z])",
                            r"ตลาด\.set", r"set\.co\.th",
                            # generic market terms, minus foreign
                            # regions/exchanges (\s* covers spaced
                            # variants like ตลาดหุ้น โตเกียว)
                            r"ดัชนีหุ้น(?!\s*(?:เอเชีย|ยุโรป|อเมริกา|โลก"
                            r"|ญี่ปุ่น|จีน|เกาหลี|อินเดีย|ลอนดอน|นิวยอร์ก"
                            r"|สหรัฐ|โตเกียว|ออสเตรเลีย|ฮ่องกง|เซี่ยงไฮ้"
                            r"|ไต้หวัน|เวียดนาม|สิงคโปร์|ฟิลิปปินส์"
                            r"|อินโดนีเซีย|มาเลเซีย|รัสเซีย|บราซิล"
                            r"|อาร์เจนตินา|ตุรกี|อียิปต์|ต่างประเทศ))",
                            r"ตลาดหุ้น(?!\s*(?:เอเชีย|ยุโรป|อเมริกา|โลก"
                            r"|ญี่ปุ่น|จีน|เกาหลี|อินเดีย|ลอนดอน|นิวยอร์ก"
                            r"|สหรัฐ|โตเกียว|ออสเตรเลีย|ฮ่องกง|เซี่ยงไฮ้"
                            r"|ไต้หวัน|เวียดนาม|สิงคโปร์|ฟิลิปปินส์"
                            r"|อินโดนีเซีย|มาเลเซีย|รัสเซีย|บราซิล"
                            r"|อาร์เจนตินา|ตุรกี|อียิปต์|ต่างประเทศ))",
                            r"กนง", r"แบงก์ชาติ",
                            r"ธนาคารแห่งประเทศไทย", r"ดอกเบี้ยนโยบาย",
                            r"นโยบายการเงิน"]},
        ],
        "csv": DATA / "news_sentiment_set.csv",
        "lex_csv": DATA / "news_sentiment_set_lexicon.csv",
        "bull": BULL_SET, "bear": BEAR_SET,
        "bull_th": BULL_SET_TH, "bear_th": BEAR_SET_TH,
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


def fetch_feed(feed, lookback_h):
    q = urllib.parse.quote(feed["query"])
    url = ("https://news.google.com/rss/search?q=" + q
           + f"&hl={feed.get('hl', 'en-US')}"
           + f"&gl={feed['gl']}&ceid={feed['ceid']}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    cutoff = (datetime.now(timezone.utc)
              - timedelta(hours=lookback_h))
    require = feed.get("require_any")
    require_res = [re.compile(p) for p in feed.get("require_re", ())]
    drop_res = [re.compile(p, re.I)
                for p in feed.get("drop_title_re", ())]
    lang = feed.get("lang", "en")
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        # require_any is matched against BOTH forms: the [a-z- ]
        # normalization (so "USD/THB" matches "usd thb") and the raw
        # lowercased title (so Thai terms like บาท survive — the
        # normalization would erase them entirely).
        if require and not any(
                t in re.sub(r"[^a-z\- ]", " ", title.lower())
                or t in title.lower() for t in require):
            continue
        if require_res and not any(rx.search(title) for rx in require_res):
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
        items.append({"title": title, "source": source, "dt": dt,
                      "lang": lang})
    return items


def fetch_headlines(cfg):
    # Merge all of the asset's feeds (en + th for thb/set) into one
    # pool, then dedupe/sort/cap. A short pause between feeds keeps the
    # two RSS hits from landing back-to-back (429 trigger).
    items = []
    for i, feed in enumerate(cfg["feeds"]):
        if i:
            time.sleep(FEED_GAP_S)
        items.extend(fetch_feed(feed, cfg.get("lookback_h", LOOKBACK_H)))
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
                        timezone.utc).isoformat(),
                    "lang": it.get("lang", "en")})
    return out[:MAX_HEADLINES]


def _retryable_fetch_error(e):
    """True for throttle/transient failures worth a backoff retry."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in _RETRYABLE_HTTP
    return isinstance(e, _RETRYABLE_NET)


def fetch_headlines_retry(cfg, asset):
    """fetch_headlines with bounded retry — initial try plus one retry
    per FETCH_RETRY_DELAYS entry (5/20/60s base + up to ±25% jitter).
    Non-retryable errors (other 4xx, XML parse, ...) raise immediately.
    Raises the last error once the schedule is exhausted."""
    tries = len(FETCH_RETRY_DELAYS) + 1
    for attempt in range(tries):
        try:
            return fetch_headlines(cfg)
        except Exception as e:
            if attempt >= len(FETCH_RETRY_DELAYS) \
                    or not _retryable_fetch_error(e):
                raise
            delay = FETCH_RETRY_DELAYS[attempt] \
                * random.uniform(0.75, 1.25)
            print(f"[{asset}] fetch attempt {attempt + 1}/{tries} "
                  f"failed ({e}) — retry in {delay:.1f}s",
                  file=sys.stderr)
            time.sleep(delay)
    raise AssertionError("unreachable")


def write_fetch_status(today, failures):
    """Sentinel/status file next to the CSVs (data/ is gitignored —
    job-host local). Rewritten every non-dry run: empty `failures` on a
    clean day, {asset: error} on a bad one, so the last run's fetch
    health is inspectable without journal archaeology and watchdogs
    have a file to check. Never raises."""
    try:
        DATA.mkdir(exist_ok=True)
        status = {"date": today,
                  "failures": {a: str(e)[:200]
                               for a, e in failures.items()}}
        (DATA / "news_sentiment_fetch_status.json").write_text(
            json.dumps(status, ensure_ascii=False, indent=1) + "\n")
    except Exception as e:
        print(f"[status] fetch-status write failed: {e}", file=sys.stderr)


def emit_fetch_alert(failures, today):
    """Post ONE chaba-admin warn event for assets whose RSS fetch
    failed after every retry. stderr alone never reaches monitoring —
    the lab chain exits 0 either way, so the event is the alert.
    Best-effort: emit problems warn on stderr, never raise."""
    try:
        spec = importlib.util.spec_from_file_location(
            "chaba_event",
            ROOT.parent.parent / "scripts" / "ada" / "chaba_event.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        print(f"[alert] chaba_event import failed: {e}", file=sys.stderr)
        return
    assets = ", ".join(sorted(failures))
    errs = "; ".join(f"{a}: {str(failures[a])[:120]}"
                     for a in sorted(failures))
    payload = json.dumps({
        "title": f"news_sentiment fetch failed: {assets}",
        "category": "lab-news-sentiment",
        "source": "news_sentiment.py",
        "severity": "warn",
        "body": (f"{today}: Google News RSS fetch failed for {assets} "
                 f"after {len(FETCH_RETRY_DELAYS) + 1} tries — no "
                 f"sentiment rows for those assets today and the RSS "
                 f"snapshot cannot be backfilled. Last errors: {errs}"),
        "requires_response": True,
        "confidence": 0.95,
    })
    try:
        ok, via = mod.send(payload)
        status = f"ok via {via}" if ok else f"FAILED: {via}"
        print(f"[alert] chaba-event {status}", file=sys.stderr)
    except Exception as e:
        print(f"[alert] chaba-event send failed: {e}", file=sys.stderr)


def lexicon_scores(cfg, headlines):
    scores = []
    bull_th = cfg.get("bull_th") or []
    bear_th = cfg.get("bear_th") or []
    # th_rules: context-gated Thai phrase sets — {"if_re": <regex>,
    # "bull": [...], "bear": [...]} counted only when if_re matches the
    # title (e.g. BOT rate phrases only in BOT-naming headlines, so Fed
    # news can't score with inverted direction).
    th_rules = [(re.compile(r["if_re"]), r)
                for r in cfg.get("th_rules", ())]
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
        if bull_th or bear_th or th_rules:
            # Thai pass on the raw lowercased title — the [a-z- ]
            # normalization above erases Thai script entirely.
            th = " " + h["title"].lower() + " "
            for p in bull_th:
                if p in th:
                    s += 1
            for p in bear_th:
                if p in th:
                    s -= 1
            for rx, rule in th_rules:
                if not rx.search(th):
                    continue
                for p in rule.get("bull", ()):
                    if p in th:
                        s += 1
                for p in rule.get("bear", ()):
                    if p in th:
                        s -= 1
        scores.append(max(-1, min(1, s)))
    return scores


def llm_prompt(cfg, headlines):
    lines = "\n".join(f"- {h['title']}" for h in headlines)
    return (
        f"You are scoring news sentiment toward {cfg['llm_desc']} for a "
        f"daily signal. For EACH headline below decide whether it is "
        f"{cfg['llm_dir']}. Factors: {cfg['llm_factors']}. "
        "Headlines may be in English or Thai; score the directional "
        "meaning toward the asset regardless of language.\n\n"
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
    model = env.get("NEWS_SENTIMENT_LLM_MODEL",
                    "gemini-2.5-flash-lite")
    prompt = llm_prompt(cfg, headlines)
    last_err = None
    timeouts = 0
    for key in keys:
        try:
            return _chat_once(base, key, model, prompt)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (401, 403, 429):
                continue  # wrong key for this gateway — try the next one
            raise
        except _RETRYABLE_NET as e:
            # transport failure (timeout/connreset) — per-KEY, not
            # gateway-wide: the next virtual key can land on a
            # healthier leg. Bounded by LLM_MAX_TIMEOUTS so a truly
            # jammed gateway still fails to lexicon quickly.
            last_err = e
            timeouts += 1
            if timeouts >= LLM_MAX_TIMEOUTS:
                break
            continue
        except Exception as e:
            last_err = e
            break  # reply parse/programming error — same model+prompt
                   # for every key, retrying buys nothing
    raise RuntimeError(f"llm scorer failed: {last_err}")


def score_headlines(asset, cfg, headlines, scorer):
    """Score one asset's headline pool for today's run.

    Returns (scores, used, lex_scores): `scores` feeds the main
    CSV/MDDB series under scorer tag `used`; `lex_scores` is the
    always-computed lexicon pass over the same pool, persisted in
    parallel (news_sentiment_<asset>_lexicon.csv + JSONL
    lexicon_score) so the lexicon construct keeps accumulating for
    llm-vs-lexicon comparison after the scorer flip. LLM failure
    falls back to lexicon so the daily chain never stalls."""
    lex_scores = lexicon_scores(cfg, headlines)
    if scorer != "llm":
        return lex_scores, "lexicon", lex_scores
    try:
        return score_with_llm(cfg, headlines), "llm", lex_scores
    except Exception as e:
        print(f"[{asset}] llm scorer failed ({e}) — lexicon fallback",
              file=sys.stderr)
        return lex_scores, "lexicon", lex_scores


def _render_csv(rows):
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "score", "n_headlines", "scorer"])
    for d in sorted(rows):
        w.writerow([d] + rows[d])
    return buf.getvalue()


def _read_csv_rows(path):
    """{date: [score, n_headlines, scorer]} from a sentiment CSV.
    Tolerates the pre-scorer-column 3-col format (scorer -> "")."""
    rows = {}
    if path and path.exists():
        for r in csv.DictReader(open(path)):
            rows[r["date"]] = [r["score"], r["n_headlines"],
                               r.get("scorer") or ""]
    return rows


def write_csv(cfg, today, avg, n, scorer="lexicon"):
    DATA.mkdir(exist_ok=True)
    # seed from the legacy mirror when the per-asset file is absent so
    # gold history (news_sentiment.csv, collecting since 2026-12-05)
    # carries into news_sentiment_xau.csv instead of restarting at zero.
    seed = cfg["csv"] if cfg["csv"].exists() else cfg.get("legacy")
    rows = _read_csv_rows(seed)
    rows[today] = [f"{avg:.4f}", str(n), scorer]
    content = _render_csv(rows)
    cfg["csv"].write_text(content)
    if cfg.get("mirror"):
        cfg["mirror"].write_text(content)
    return len(rows)


def write_lex_csv(cfg, today, avg, n):
    """Parallel lexicon-comparison series (news_sentiment_<asset>_
    lexicon.csv) — same schema as the main CSV, scorer always
    "lexicon". Self-seeds ONLY: the main per-asset CSV mixes constructs
    after the llm flip, so reading it here would fabricate lexicon
    history over llm rows. Its history therefore starts at the first
    run of this code; pre-flip lexicon rows stay in the main CSV
    (scorer empty/lexicon) for the eval's seam split."""
    if not cfg.get("lex_csv"):
        return 0
    DATA.mkdir(exist_ok=True)
    rows = _read_csv_rows(cfg["lex_csv"])
    rows[today] = [f"{avg:.4f}", str(n), "lexicon"]
    cfg["lex_csv"].write_text(_render_csv(rows))
    return len(rows)


# --- MDDB publish (market-report sentiment line) --------------------
# Card market-report-sentiment-line: the daily scores stay on tony_dell
# as CSVs, but the market-report CMS page (ada-cms-pages, rendered on
# idc03 by scripts/ada/market-news-update.py) reads a small MDDB doc —
# collection ada-cms-automation, key 'market-sentiment' — shaped
# {date, published_at, xau:{score,n,scorer}, thb:{...}, set:{...}}.
# Best-effort: a publish failure warns on stderr and never fails the
# lab chain (same contract as job-emit sink failures).

MDDB_BASE = (os.environ.get("MDDB_CMS_URL")
             or os.environ.get("MDDB_BASE_URL")
             or os.environ.get("MDDB_BASE")
             or "http://100.102.134.91:11027").rstrip("/")
SENTIMENT_COLLECTION = "ada-cms-automation"
SENTIMENT_KEY = "market-sentiment"
# Append-only per-date history (card
# mddb-market-sentiment-doc-is-rolling-1-d-c5888d): the rolling
# 'market-sentiment' doc only ever holds the latest day per asset, so
# once local CSVs are lost the series is unrecoverable. Each run also
# upserts 'market-sentiment-YYYY-MM-DD' — one immutable doc per date,
# meta-indexed on history_date so /v1/search filter queries can pull a
# date range without local files. Same-day re-runs refresh that day's
# doc; prior days are never touched.
HISTORY_KEY_PREFIX = "market-sentiment-"

# mddb-cms :11027 wedges periodically; cms-wedge-watchdog on idc03 owns
# detection + gated auto-restart (recovery ~2min post-restart, observed
# 2026-12-22). A wedge at the 06:30 lab run used to lose that day's
# market-sentiment-YYYY-MM-DD doc permanently — keys are run-date, no
# backfill — which is what kept the two-consecutive-day done-when
# slipping. Bounded retry rides out a restart cycle; a still-down
# service exhausts the schedule and re-raises, preserving the
# best-effort publish contract (stderr warn, lab chain unaffected).
MDDB_RETRY_DELAYS = (20, 60, 120)  # base backoff before retry N (+jitter)


def _mddb_url():
    return MDDB_BASE if MDDB_BASE.endswith("/v1") else MDDB_BASE + "/v1"


def _mddb_post(path, payload, timeout=15):
    req = urllib.request.Request(
        f"{_mddb_url()}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    tries = len(MDDB_RETRY_DELAYS) + 1
    for attempt in range(tries):
        try:
            return json.load(urllib.request.urlopen(req, timeout=timeout))
        except Exception as e:
            if attempt >= len(MDDB_RETRY_DELAYS) \
                    or not _retryable_fetch_error(e):
                raise
            delay = MDDB_RETRY_DELAYS[attempt] \
                * random.uniform(0.75, 1.25)
            print(f"[mddb] {path} attempt {attempt + 1}/{tries} "
                  f"failed ({e}) — retry in {delay:.1f}s",
                  file=sys.stderr)
            time.sleep(delay)
    raise AssertionError("unreachable")


def _mddb_get_sentiment():
    """Previous market-sentiment doc content, or None when absent.

    Used to merge so a subset run (`news_sentiment.py xau`) doesn't drop
    the other assets from the published doc. Search/parse failures raise:
    publishing a partial doc without the merge would silently lose assets.
    """
    docs = _mddb_post("search", {"collection": SENTIMENT_COLLECTION,
                                 "query": "", "limit": 500})
    for d in docs:
        if d.get("key") == SENTIMENT_KEY:
            try:
                return json.loads(d.get("contentMd") or "{}")
            except json.JSONDecodeError as e:
                raise ValueError("malformed market-sentiment doc") from e
    return None


def publish_sentiment(results, today):
    """results: {asset: {"score": float, "n": int, "scorer": str}} for
    the assets scored THIS run. Merges over the previous doc."""
    prev = {}
    if set(results) != set(ASSETS):
        prev = _mddb_get_sentiment() or {}
    body = {"date": today,
            "published_at": datetime.now(timezone.utc)
            .isoformat(timespec="seconds")}
    for asset in ASSETS:
        prev_entry = prev.get(asset)
        if isinstance(prev_entry, dict):
            body[asset] = prev_entry
    for asset, r in results.items():
        body[asset] = {"score": round(float(r["score"]), 4),
                       "n": int(r["n"]), "scorer": r["scorer"]}
    now = datetime.now(timezone.utc)
    meta = {"kind": ["sentiment-snapshot"], "bank": ["lab"],
            "scope": ["tony"], "status": ["active"], "source": ["job"],
            "written_by": ["news_sentiment.py"], "subject": ["market-report"],
            "attribute": ["sentiment"], "slug": [SENTIMENT_KEY],
            "title": ["Market news sentiment — daily lexicon/llm scores"],
            "format": ["json"], "lang": ["en"],
            "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [today]}
    _mddb_post("add", {"collection": SENTIMENT_COLLECTION,
                       "key": SENTIMENT_KEY, "lang": "en",
                       "contentMd": json.dumps(body, ensure_ascii=False),
                       "meta": meta}, timeout=30)
    publish_sentiment_history(results, today)


def publish_sentiment_history(results, today):
    """Append-only per-date history doc: 'market-sentiment-YYYY-MM-DD'.

    Records ONLY the assets scored this run — merging in carried-over
    assets from the rolling doc would fabricate that day's values.
    A subset run therefore writes a 'partial' doc; the full daily run
    produces the complete record consumers (sentiment_overlay_eval
    re-test, market-report sparkline) rebuild the series from.
    Retrievable via /v1/search filter, e.g.
      {"collection": "ada-cms-automation", "query": "",
       "filter": {"history_date": {"gte": "2026-01-01",
                                   "lte": "2026-12-31"}}}
    """
    key = f"{HISTORY_KEY_PREFIX}{today}"
    body = {"date": today,
            "published_at": datetime.now(timezone.utc)
            .isoformat(timespec="seconds")}
    if set(results) != set(ASSETS):
        body["partial"] = True
    for asset, r in results.items():
        body[asset] = {"score": round(float(r["score"]), 4),
                       "n": int(r["n"]), "scorer": r["scorer"]}
    now = datetime.now(timezone.utc)
    meta = {"kind": ["sentiment-history"], "bank": ["lab"],
            "scope": ["tony"], "status": ["active"], "source": ["job"],
            "written_by": ["news_sentiment.py"], "subject": ["market-report"],
            "attribute": ["sentiment"], "series": [SENTIMENT_KEY],
            "history_date": [today], "slug": [key],
            "title": [f"Market news sentiment history — {today}"],
            "format": ["json"], "lang": ["en"],
            "updated": [now.isoformat(timespec="seconds")],
            "last_verified": [today]}
    _mddb_post("add", {"collection": SENTIMENT_COLLECTION,
                       "key": key, "lang": "en",
                       "contentMd": json.dumps(body, ensure_ascii=False),
                       "meta": meta}, timeout=30)


def append_jsonl(path, today, asset, scores, headlines,
                 scorer="lexicon", lex_scores=None):
    """Append scored headlines, deduped on (date, asset, title) so a
    same-day re-run refreshes nothing twice. `scorer` tags which
    construct produced `score`; `lexicon_score` carries the parallel
    lexicon pass for the same headline (field omitted when
    lex_scores is None)."""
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
        for i, (s, h) in enumerate(zip(scores, headlines)):
            key = (today, asset, norm_title(h["title"]))
            if key in seen:
                continue
            seen.add(key)
            rec = {"date": today, "asset": asset, "title": h["title"],
                   "source": h["source"], "score": int(s),
                   "pub": h.get("pub"), "lang": h.get("lang", "en"),
                   "scorer": scorer}
            if lex_scores is not None and i < len(lex_scores):
                rec["lexicon_score"] = int(lex_scores[i])
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main():
    dry = "--dry-run" in sys.argv
    wanted = [a for a in sys.argv[1:] if a in ASSETS] or list(ASSETS)
    scorer = os.environ.get("NEWS_SENTIMENT_SCORER", "lexicon")
    today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    jsonl_path = DATA / f"news_headlines_{today[:7]}.jsonl"
    ok = 0
    results = {}
    fetch_failures = {}
    for i, asset in enumerate(wanted):
        if i:
            # stagger asset fetches — simultaneous RSS hits are the
            # likely 429 trigger (card news-sentiment-py-rss-429s)
            time.sleep(random.uniform(*FETCH_STAGGER_S))
        cfg = ASSETS[asset]
        try:
            headlines = fetch_headlines_retry(cfg, asset)
        except Exception as e:
            print(f"[{asset}] fetch failed: {e}", file=sys.stderr)
            fetch_failures[asset] = e
            continue
        if not headlines:
            print(f"[{asset}] no recent headlines — skipped")
            continue
        scores, used, lex_scores = score_headlines(
            asset, cfg, headlines, scorer)
        n = min(len(scores), len(headlines))
        scores, headlines = scores[:n], headlines[:n]
        lex_scores = lex_scores[:n]
        avg = sum(scores) / n if n else 0.0
        lex_avg = sum(lex_scores) / n if n else 0.0
        print(f"[{asset}] date={today} score={avg:+.3f} n={n} "
              f"scorer={used} lexicon={lex_avg:+.3f}")
        for s, ls, h in list(zip(scores, lex_scores, headlines))[:10]:
            print(f"  {s:+d}/{ls:+d}  {h['title'][:90]}")
        if dry:
            continue
        ndays = write_csv(cfg, today, avg, n, scorer=used)
        lex_ndays = write_lex_csv(cfg, today, lex_avg, n)
        append_jsonl(jsonl_path, today, asset, scores, headlines,
                     scorer=used, lex_scores=lex_scores)
        results[asset] = {"score": avg, "n": n, "scorer": used}
        ok += 1
        print(f"[{asset}] wrote {cfg['csv'].name} ({ndays} days) + "
              f"{cfg['lex_csv'].name} ({lex_ndays} days) + "
              f"{jsonl_path.name}")
    if dry:
        print("[dry-run] not written")
    elif ok == 0:
        print("no assets produced headlines — nothing written",
              file=sys.stderr)
    elif results:
        try:
            publish_sentiment(results, today)
        except Exception as e:
            print(f"[mddb] sentiment publish failed (non-fatal): {e}",
                  file=sys.stderr)
    if not dry:
        write_fetch_status(today, fetch_failures)
    if fetch_failures:
        emit_fetch_alert(fetch_failures, today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
