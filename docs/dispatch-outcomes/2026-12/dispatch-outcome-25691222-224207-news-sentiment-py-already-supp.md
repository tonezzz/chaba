# Dispatch outcome — flip live THB sentiment scorer to LLM

Card: `lab-flip-live-thb-sentiment-scorer-to-ll-ced026` (OPS-2827) · Branch: `dispatch/25691222-224207-news-sentiment-py-already-supp` · Commit `ea2853b0277` + outcome commit

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — `gold-thb-usd-lab` (tony-dell, daily 06:30, sole owner of the `news_sentiment.py` run; `set-market-expansion` does not call it) gained `env: {NEWS_SENTIMENT_SCORER: llm, NEWS_SENTIMENT_LLM_MODEL: gemini-2.5-flash-lite}`; note updated with the flip record.
- `systemd/generated/tony_dell/gold-thb-usd-lab.service` — re-rendered (+2 `Environment=` lines).
- `docs/ssot/jobs/lab/2026-12-22-news-sentiment-llm-scorer-flip.yml` — decision/trail doc (changes, model choice, secrets resolution, cost check, install, verification, followups).
- `docs/ssot/generated/jobs.tony_omen.yml` — catalog regen rode along (+4 lines, pre-existing drift for `ada-memory-bank-digest`; required by the render-drift pre-commit gate).
- `news_sentiment.py` untouched — OPS-3066 owns the `score_with_llm` timeout/`break` defect and `summary`-default trap separately.

## Live apply + verification (all on tony-dell)

- **Cost check (gate, passed):** instrumented run of the script's own fetch+score path with the deploy env — real Google News RSS pools, all 3 assets scored `used=llm` (xau −0.333 n=30, thb −0.033 n=30, set +0.621 n=29), 3 gateway calls 1.3–5.7s, usage 1170–1456 prompt + 61–90 completion tokens each (~4k in / ~240 out per day). Served model `gemini-3.5-flash-lite` (the `gemini-2.5-flash-lite` request rides its $0-first fallback chain — upstream 2.5 is retired). Worst-case paid flash-lite pricing ≈ <<$0.01/day (~$0.10–0.40/yr); likely $0 on free-pool legs. Spend lands in LiteLLM_SpendLogs → daily-ledger CMS page.
- **Secrets:** `load_env()` reads `~/.config/secrets/{gemini-api-key,litellm-chaba,litellm-keys,mddb-gemini}.env` itself — no `env_file` needed. Resolved keys dedup to TWO unique virtual keys: chaba key (`GEMINI_API_KEY`=`LITELLM_KEY_CHABA`=`LITELLM_KEY`, identical sha256) tried first, `LITELLM_KEY_BENCH` fallback; `LITELLM_KEY_MDDB` unset. `GEMINI_BASE_URL=http://100.102.134.91:4000` from gemini-api-key.env. All 3 live calls authed as the chaba key.
- **Model choice:** `NEWS_SENTIMENT_LLM_MODEL=gemini-2.5-flash-lite` per the card's own 19:58 verification — bare `summary` = qwen3:14b@tony-omen timed out at LLM_TIMEOUT=120s on the real prompt.
- **Install:** `render-jobs.py --host tony_dell --ids gold-thb-usd-lab --install` → unit written, daemon-reload, read-back identity `verified`; `systemctl --user show` reports both env vars; timer next elapse **2026-12-23 06:30:50 +07** — first scheduled LLM-scored run. Post-merge converge sees byte-identical content.

## How to verify after the 06:30 run

- `journalctl --user -u gold-thb-usd-lab.service --since today` → `[xau|thb|set] ... scorer=llm` lines (lexicon fallback prints `scorer=lexicon` + a stderr warning if the gateway fails — chain never stalls).
- MDDB `market-sentiment-YYYY-MM-DD` doc in `ada-cms-automation` carries `scorer:"llm"` per asset.
- CSV series is a construct seam at the flip date (pre-flip lexicon rows, post-flip llm) — same pattern as the documented en→en+th seam; the ~2027-01 eval must split there.

spec_coverage:
  - item: "set NEWS_SENTIMENT_SCORER=llm in the lab job env (gold-thb-usd-lab / set-market-expansion whichever owns the daily news_sentiment run on tony-dell)"
    status: done
    note: "gold-thb-usd-lab identified as sole owner; env set in ssot.jobs.yml + rendered unit committed AND installed live on tony-dell (systemctl show verifies both vars; next run 2026-12-23 06:30 +07)."
  - item: "confirm LITELLM_KEY_* resolves from ~/.config/secrets on that host"
    status: done
    note: "Verified live: chaba virtual key resolves via 3 env-file var names (dedup→1) + bench-key fallback; 3 real gateway calls authenticated 2026-12-22."
  - item: "Cost check first: ~30 headlines x 3 assets/day via summary lane — measure one day's spend before committing"
    status: done
    note: "Measured one real day's workload live: ~4k in/~240 out tokens across 3 calls on gemini-3.5-flash-lite legs, <<$0.01/day. Note: used gemini-2.5-flash-lite not `summary` — summary lane (qwen3:14b@omen) provably times out; override per card's own verification."
  - item: "Keep lexicon CSV writing in parallel for comparison (scorer column already distinguishes used=llm vs lexicon in output)"
    status: partial
    note: "Lexicon remains the automatic per-asset fallback (any LLM failure → lexicon_scores, CSV still writes) and scorer=llm|lexicon is marked in MDDB market-sentiment docs + stdout. However no parallel lexicon score is persisted on LLM-success days — the CSV has no scorer column and the JSONL stores only the used scorer's scores; same-day llm-vs-lexicon comparison relies on pre-flip lexicon history + OPS-2742 corpus re-score. Would need a script change to dual-write; left untouched (OPS-3066 already editing that file)."

lessons:
  - `render-jobs.py --install` is scoped by `--ids` and safe for one job: writes ~/.config/systemd/user, daemon-reload, `enable --now` only .timer units, byte-identity read-back — no service start.
  - ssot.jobs.yml pre-commit gate requires BOTH `render-jobs.py` output AND `render-jobs-catalog.py` regen staged — catalog drift on unrelated hosts (jobs.tony_omen.yml) blocks the commit even when your job's render is clean.
  - news_sentiment.py reads `NEWS_SENTIMENT_SCORER` from `os.environ` (systemd `Environment=` works) but `NEWS_SENTIMENT_LLM_MODEL` via `load_env()` which starts from `os.environ` — both land from the unit env block; secrets need no env_file because the script self-loads ~/.config/secrets.
  - LiteLLM `resp_model` shows the actually-served deployment, not the requested alias — `gemini-2.5-flash-lite` requests came back `gemini-3.5-flash-lite` (dead upstream name → $0-first fallback chain).
  - Instrumenting `_chat_once` via module monkeypatch (`importlib` + `m._chat_once = spy`) captures usage/resp_model without touching the script — clean way to measure real per-call spend.
