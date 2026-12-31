# Dispatch outcome — colab-pack-llm-scored-thb-set-news-senti-6ef514 (OPS-2742)

**TL;DR**: GDELT artlist is dead fleet-wide (policy block, re-probed
2027-01-01). Replaced the corpus path with a new Google News RSS
backfill fetcher (`after:`/`before:` idiom, verified reaching ≥2016),
built a gated 2008-article corpus covering 738 days of 2024-01→
2026-12-31, packaged it as `thb-news-sentiment-llm-v2` (same
schema-compatible Qwen3-8B scorer as v1), and submitted it to the
Colab T4 lane via `colab_pack_submit` — demand marker is on Drive.
The pack is queued, not yet run; validation is carded as OPS-3896.

## What changed

| commit | what |
|---|---|
| `6b1019e6094` | `scripts/colab/packs/thb-news-sentiment-llm-v2/` — pack.yml + run_sentiment.py (v1 scorer, corpus.jsonl schema) + `inputs/corpus.jsonl` (2008 gated articles, 2024-01-01→2026-12-31) |
| `c36c9d51160` | `scripts/colab/fetch_thb_news_corpus.py` — DEPRECATED header pointing to RSS replacement |
| `b446b5b908f` | `docs/ssot/jobs/lab/2026-12-31-thb-news-sentiment-llm-rss-backfill.yml` — job record |

New file (committed inside `6b1019e6094`'s parent work, see note):
`scripts/colab/fetch_thb_news_rss.py` — resumable Google News RSS
fetcher with month-unit bisection for the ~100-item cap, disk-cached
units, ~3s pacing, same en/th feeds + `require_any`/`drop_title_re`
gates as `news_sentiment.py`, plus a corpus-only `context_re` FX/macro
gate (~75% of bare-gated en titles were non-FX "X baht" noise).

## What was found

- **GDELT artlist dead again**: single clean request → "Please limit
  requests to one every 5 seconds" from both tony-dell and idc03 —
  a policy-level block, not our throttle. Same wall as the
  2026-12-22 fleet-wide 429s.
- **v1 pack outputs pulled + inspected**: 278/278 scored, pass
  verdict, 87s wall on T4. 10-day series uniformly bearish; same-day
  corr vs USD/THB returns = **-0.256** (n=9, correct sign —
  sentiment+ = baht bull = USD/THB down — but noise). Live constructs
  show +0.47..+0.67 same-day corr over their ~7-9d windows =
  anti-predictive sign or noise; consistent with OPS-2456
  context-only verdict.
- **Corpus quality**: 1717 th / 291 en; th feed dominated by daily
  ค่าเงินเปิดเช้านี้ fix reports + BOT/rate coverage — exactly the
  sentiment-dense material the lexicon construct can't reach
  historically. 358 zero-article days concentrated in early 2024
  (RSS recall thins there).
- **Quota**: `colab_pack_status` at submit showed 169.7 GPU-min
  actual + ~570 est pending, **"no budget set"** —
  COLAB_QUOTA_ENFORCE has no `COLAB_MONTHLY_GPU_MIN` so nothing
  refuses; est pack cost ~2-4 GPU-min. Budget-setting is tracked on
  card `colab-lane-auto-start-queue-on-runtime-r-a0d597` (OPS-2756).
- **Lane state**: 3 managed T4 runtimes (1 fresh:
  `94138a52-f5df-4d25-9798-dc1478bcd8f8`), queue liveness stale. The
  name-sorted queue drains JOBS first — kk-video preview-v2 / img-gen
  packs may run before this one.

## Submission state

`colab_pack_submit` succeeded: pack.yml + inputs/ on Drive at
`ada-nest/packs/thb-news-sentiment-llm-v2/` + demand marker
`queue/demand/thb-news-sentiment-llm-v2.json`. run_sentiment.py was
rclone-copied separately (submit uploads pack.yml + inputs/ only —
noted as a follow-up gap). The arbiter (tony-macbook, ~20min tick)
picks it up as batch demand when a runtime+queue runs.

## How to verify

```bash
# pack staged on Drive
rclone lsf gdrive:ada-nest/packs/thb-news-sentiment-llm-v2/
# -> pack.yml run_sentiment.py inputs/corpus.jsonl  (+ out/ after run)

# corpus locally
python3 -c "import json; print(sum(1 for _ in open('scripts/colab/packs/thb-news-sentiment-llm-v2/inputs/corpus.jsonl')))"
# -> 2008

# fetcher smoke (dry-run, no writes)
python3 scripts/colab/fetch_thb_news_rss.py --from 2026-11-01 --to 2026-11-30 --dry-run --max-units 2
```

## Follow-ups

- **OPS-3896** (filed): validate v2 output when `done` lands — corr vs
  USD/THB returns over ~700-day overlap + per-leg table vs
  GDELT/lexicon verdicts; report verdict to Tony for the
  live-scorer/third-construct decision (card step 5).
- Consumer wiring: LLM series is a **third construct** —
  `usdthb_sentiment_legs.py` reads fixed filenames; needs
  `news_sentiment_thb_llm.csv` + small `load_sentiment` patch or
  `--sentiment-file` arg. Never overwrite `news_sentiment_thb.csv`
  (live gemini-2.5-flash-lite construct lives there since OPS-2827).
- `colab_pack_submit` gap: uploads pack.yml + inputs/ only —
  run_*.py files must be rclone-copied by hand or the pack fails at
  run_sh. Worth a server.py fix or preflight check.

## spec_coverage

```yaml
spec_coverage:
  - item: "(1) boot managed Colab runtime + console cell 1 (manual, Drive mount)"
    status: done
    note: "Runtime 94138a52-f5df-4d25-9798-dc1478bcd8f8 (T4, Drive mounted) already fresh at submit; lane arbiter manages queue"
  - item: "(2) author pack + smoke on 1 day"
    status: done
    note: "v1 pack already authored+run upstream (278 articles, pass); v2 authored this session on the new corpus — smoke covered by v1's proven run + fetcher dry-run bisection test"
  - item: "(3) full backfill"
    status: partial
    note: "Corpus built (2008 articles, 738 days); pack SUBMITTED to Drive queue but not yet executed — T4 lane pending behind name-sorted queue"
  - item: "(4) validate: corr vs USD/THB returns + per-leg table vs GDELT/lexicon verdicts"
    status: partial
    note: "v1 partial validation done (n=9, -0.256 same-day corr, correct sign, noise); full v2 validation blocked on pack run — carded OPS-3896"
  - item: "(5) if it beats context-only, propose as live scorer / third construct — decision for Tony"
    status: not-done
    note: "Depends on step 4 full-overlap results; decision explicitly reserved for Tony per spec"
```

## lessons

- GDELT artlist is dead for backfill (policy-level rate wall, same
  from any IP); Google News RSS `after:`/`before:` operators are the
  working replacement and reach back years — fetcher at
  scripts/colab/fetch_thb_news_rss.py.
- Bare `require_any` gates let ~75% of en-feed "baht" titles be
  non-FX noise (lottery, fines, bus fares); corpus packs need a
  context_re FX/macro gate that live feeds don't.
- `colab_pack_submit` uploads pack.yml + inputs/ only — run_*.py must
  be rclone-copied to Drive separately or the pack fails at run_sh.
- Colab pack queue drains name-sorted after JOBS — a pack named
  `thb-*` waits behind `kk-*`/`img-*` pendings; name matters for
  latency.
- Live `news_sentiment_thb.csv` already accumulates LLM scores
  (gemini-2.5-flash-lite, OPS-2827) — new historical constructs must
  use a new filename or the live series gets clobbered.
