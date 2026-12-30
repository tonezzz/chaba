# Dispatch outcome — news_sentiment score_with_llm robustness (OPS-3066)

Card: `lab-news-sentiment-score-with-llm-fails-3c461b` · Branch: `dispatch/20261223-151719-found-during-ops-2827-live-ver` · Commit `2c941960c84`

## What changed

- `experiments/gold-thb-usd-causality/news_sentiment.py`
  - `score_with_llm()`: transport failures (`_RETRYABLE_NET` — URLError/TimeoutError/ConnectionError/RemoteDisconnected/IncompleteRead, same tuple the RSS fetch path uses) now `continue` to the next virtual key instead of `break`-ing the whole attempt, bounded at new `LLM_MAX_TIMEOUTS = 2`. Non-transport exceptions (unparseable reply, JSON/programming errors) still `break` — same model+prompt for every key, retrying buys nothing. HTTPError semantics unchanged (401/403/429 continue, other codes raise).
  - `NEWS_SENTIMENT_LLM_MODEL` default `summary` → `gemini-2.5-flash-lite` (spec's first option; the lab unit already pins this value, so the fix aligns the script default with deployed reality). Header docstring + `LLM_TIMEOUT` comment updated.
  - Lexicon fallback path (`score_headlines` → `lexicon_scores`) untouched.
- `tests/test_news_sentiment_llm_retry.py` — new, 11 mocked tests (no network).
- `docs/ssot/jobs/lab/2026-12-23-news-sentiment-llm-robustness.yml` — decision/trail doc.

## Verification

- `python3 -m unittest tests.test_news_sentiment_llm_retry tests.test_news_sentiment_dual_write` — 20/20 pass. Covers timeout/URLError fall-through, the 2-timeout bound (4 keys all timing out → exactly 2 calls then RuntimeError), bound counting across mixed 401/timeout sequences, parse-error fail-fast, 401-continue/500-raise, new default model, env override, gateway-default base fallback.
- Live smoke on mn01: `NEWS_SENTIMENT_SCORER=llm python3 news_sentiment.py --dry-run xau` — real RSS fetch + real gateway call with the NEW default and no env override: `score=-0.033 n=30 scorer=llm`, completed well inside LLM_TIMEOUT. The `summary`→qwen3:14b@tony-omen 120s-timeout trap no longer applies to default callers (sentiment_eval.py, ad-hoc runs).
- Pre-commit SSOT validation passed on the trail doc.

## How to verify after merge

- `git show 2c941960c84` — diff is confined to `score_with_llm`, the model default, constants, docstring.
- Re-run the unittest files; or live: `cd experiments/gold-thb-usd-causality && NEWS_SENTIMENT_SCORER=llm python3 news_sentiment.py --dry-run xau` on any host with `~/.config/secrets/litellm-chaba.env`.
- gold-thb-usd-lab on tony-dell is unaffected behaviorally (unit env already pins `gemini-2.5-flash-lite`); the retry path only engages if a leg actually times out.

spec_coverage:
  - item: "score_with_llm: continue on timeout/URLError bounded at max 2 timeouts so remaining keys get tried before RuntimeError"
    status: done
    note: "news_sentiment.py score_with_llm catches _RETRYABLE_NET -> continue, timeouts counter breaks at LLM_MAX_TIMEOUTS=2; non-transport exceptions keep fail-fast break. 6 dedicated tests in tests/test_news_sentiment_llm_retry.py."
  - item: "Change default NEWS_SENTIMENT_LLM_MODEL from summary (timed out at LLM_TIMEOUT=120s on real 30-headline prompt) — gemini-2.5-flash-lite or non-fatal summary timeouts"
    status: done
    note: "Default changed to gemini-2.5-flash-lite (spec's primary option, matches deployed unit env); live dry-run verified scorer=llm n=30 with no env override. Summary-lane timeouts are additionally non-fatal via the bounded per-key retry."
  - item: "Keep lexicon fallback behavior unchanged"
    status: done
    note: "score_headlines fallback and lexicon_scores untouched; dual_write tests (9/9) still pass."

lessons:
  - `score_with_llm` iterates virtual keys against ONE base+model — HTTPError 401/403/429 means wrong-key-for-gateway (continue), transport errors are per-key-leg (now continue, bounded), parse errors are model-determined (break). Three different failure classes, three different policies.
  - unittest (not pytest) is the repo test convention here — pytest isn't installed on dispatch hosts; `python3 -m unittest` runs the suite fine.
  - HTTPError(url, code, msg, hdrs, fp) wants a real fp (io.BytesIO) to avoid ResourceWarning noise in tests.
  - The lab unit env (ssot.jobs.yml gold-thb-usd-lab) already pins NEWS_SENTIMENT_LLM_MODEL — script-default fixes only matter for callers WITHOUT the override (sentiment_eval.py, ad-hoc); check ssot.jobs.yml env blocks before assuming a default is live.
