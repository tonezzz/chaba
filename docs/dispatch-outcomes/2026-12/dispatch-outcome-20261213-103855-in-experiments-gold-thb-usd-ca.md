# Dispatch outcome — gold-lab-news-sentiment-v2 (OPS-2273)

Card: `gold-lab-news-sentiment-v2` — per-asset news sentiment, headline
persistence, scorer unblock for `experiments/gold-thb-usd-causality/`
(daily 06:30 `gold-thb-usd-lab` chain on tony-dell).

## What changed (commit bb6abb34458 on dispatch/20261213-103855-…)

- `experiments/gold-thb-usd-causality/news_sentiment.py` — rewritten
  gold-only → per-asset:
  - **xau** `gold price OR XAU OR bullion` (gl=US) →
    `data/news_sentiment_xau.csv`
  - **thb** `USD/THB OR Thai baht OR BOT` (gl=TH) →
    `data/news_sentiment_thb.csv`; +1 = baht APPRECIATES vs USD
    (USD/THB down — sign-flip vs `thb_ret` documented in docstring)
  - **set** `SET index OR SET50 OR Thai stock market` (gl=TH) →
    `data/news_sentiment_set.csv`; +1 = SET index up
  - Same `date,score,n_headlines` schema everywhere. Gold also writes
    `data/news_sentiment.csv` as a byte-identical mirror of the xau
    file → `score_window.load_sentiment()` and `tech_snapshot.py`
    needed ZERO changes; sentgate/sentaug/sentsolo untouched. First
    run seeds `news_sentiment_xau.csv` from legacy history.
  - Per-asset lookback (xau 30h / thb 120h / set 168h) +
    `require_any`/`drop_title_re` post-filters: Google News RSS is a
    ~100-item fuzzy OR-matched snapshot — thb feed was ~60% Bybit
    "Convert N THB" boilerplate, set feed ~60% US-market noise.
    After filters: xau ~20/day, thb ~6 real items/5d, set ~2/wk
    (English SET coverage is genuinely thin — known limitation).
  - **Headlines persist**: every scored headline appends to
    `data/news_headlines_YYYY-MM.jsonl` `{date,asset,title,source,
    score}` (date = scoring date), deduped on (date,asset,title) —
    verified same-day re-run adds only genuinely new items.
    data/ is gitignored → JSONL accumulates on the tony-dell checkout
    as the experiment record.
  - **LLM scorer**: `NEWS_SENTIMENT_SCORER=llm` now targets the
    LiteLLM gateway — reads `~/.config/secrets/{gemini-api-key,
    litellm-chaba,litellm-keys,mddb-gemini}.env`, tries
    GEMINI_API_KEY → LITELLM_KEY_CHABA → LITELLM_KEY →
    LITELLM_KEY_MDDB → LITELLM_KEY_BENCH (401/403 → next key),
    `GEMINI_BASE_URL` defaults to `http://100.102.134.91:4000` when a
    LiteLLM key exists, model via `NEWS_SENTIMENT_LLM_MODEL` (default
    `summary`). Robust reply parsing (content → reasoning_content,
    float/clamp, last-array). ANY LLM failure → lexicon fallback, so
    the `&&` daily chain can never stall. Timeout 120s.
- `docs/ssot/infrastructure/ssot.jobs.yml` — gold-thb-usd-lab note
  updated (per-asset outputs, JSONL, scorer status).
- `experiments/gold-thb-usd-causality/README.md` — multi-asset note.
- `docs/ssot/jobs/lab/2026-12-13-gold-news-sentiment-v2.yml` — job
  trail doc (feed measurements, flip recipe, follow-ups).

## Scorer unblock — VERIFIED LIVE

- Probed gateway from mn01 with `LITELLM_KEY_BENCH`: `model=summary`
  returned a clean 30-int JSON array for a real-size gold prompt in
  5.9s (routed to @cf/openai/gpt-oss-120b).
- End-to-end through the new code (`NEWS_SENTIMENT_SCORER=llm` dry
  run): thb prompt scored correctly — "US Dollar vs Thai Baht holds
  gains" → -1 honoring the baht-appreciation convention. One xau call
  timed out under bench-key leg starvation → lexicon fallback
  exercised, non-fatal (this is why fallback exists; chaba key on
  tony-dell has a 50-model allowlist → broader legs).
- **Flip NOT done** per the seam caveat — scorer stays `lexicon`
  default until ~30d eval (~2027-01-04) or a recorded seam date.
  Flip recipe documented in module docstring + job doc + card comms.
- Alpha Vantage NEWS_SENTIMENT (option b) not needed.

## Verified

- `python3 news_sentiment.py --dry-run` — all 3 assets score.
- Real run wrote `data/news_sentiment_{xau,thb,set}.csv` +
  byte-identical `news_sentiment.csv` mirror +
  `data/news_headlines_2026-12.jsonl` (28→29 records across re-run,
  dedupe confirmed). All gitignored (confirmed via check-ignore).
- YAML pre-commit validation passed.

## Open question flagged on card (item 4, not built)

Whether gold `sent_score` / `news_sentiment_{thb,set}.csv` become
features for `set_paper_trade`/`set_stock_screen` — separate Tony
decision.

lessons:
- Google News RSS OR queries are fuzzy AND return a fixed ~100-item
  snapshot — niche feeds (Thai baht/SET English) need wide lookback
  windows (120-168h) plus require_any/drop_title_re post-filters or
  n_headlines fills with converter/SEO spam.
- LiteLLM /v1/chat/completions works from any tailnet host with a
  virtual key; bench key can call model=summary but its allowlist
  skips most chain legs (starves fallbacks → timeouts) — verify with
  a real-size prompt, and prefer job-class keys (chaba) for prod.
- Reasoning models on the gateway (cf gpt-oss) return the answer in
  content but burn max_tokens on reasoning_content — keep max_tokens
  ≥2048 and parse content first, reasoning_content last-array as
  fallback.
- gitignored data/ dirs still accumulate on the job host's exec
  checkout — "keep the JSONL" means persist-to-disk there, not commit.
