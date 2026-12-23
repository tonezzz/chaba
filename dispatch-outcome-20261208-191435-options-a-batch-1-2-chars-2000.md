# Dispatch outcome — session-mining-gateway-blocked-20261207

Card: `session-mining-gateway-blocked-20261207` (ref DEV-2022 / DEV-2076, gateway-side OPS-2074)

## What was decided

Options from the card spec:

- **(a) smaller batches/chars** — adopted: `--batch 2 --chars 3000` (~7k-char prompts).
- **(b) classify|summary lane** — adopted: `--model summary` (chain: qwen3:8b@ollama-kkmac → gemini-3.5-flash-lite@free → cf-qwen38-27b/cf-gpt-oss-120b → or-free-* — all $0 legs).
- **(c) wait for gateway recovery** — moot: probes showed all lanes answering again, but chat-local still could not complete mining-sized prompts (a `--limit 6 --chars 3000 --batch 2` run burned the full 600s outer timeout with zero completed batches — local qwen2.5:7b ~20 tok/s, contended).
- **(d) CLI/env-tunable timeout/batch** — already landed upstream in d6c9dfaec71 (`--timeout` flag, default batch 5→2); the scheduled job carries the tuned flags in its `exec:` line, which is the per-run tuning surface.

## What changed (committed on this dispatch branch)

- `docs/ssot/infrastructure/ssot.jobs.yml` — new job `devin-session-mining`: systemd, host idc03, weekly `Sun *-*-* 13:00:00`, timeout 2h, `env_file: litellm-chaba.env`, `emit_run: true`, exec = `session-mining.py --limit 30 --chars 3000 --batch 2 --model summary --timeout 300`.
- `systemd/generated/idc03/devin-session-mining.{service,timer}` — rendered units (render-jobs.py --check: OK, 430 jobs).
- `docs/ssot/jobs/session-summary/2026-12-08-session-mining-gateway-tuning.yml` — decision/runbook trail.

## Verification

- Lane probes 2026-12-08 ~19:30: chat-local 16.6s, classify 23.2s, summary 0.5s (trivial prompt, all OK).
- Smoke `--limit 4 --chars 3000 --batch 2 --model summary --no-report`: 1/2 batches failed (tolerated by design), 2 findings.
- **Full run**: `--limit 30 --chars 3000 --batch 2 --model summary --timeout 300` → all 15 batches completed, 3 findings, published `ada-cms-pages/session-mining-2026-12-08` — verified by fetching the doc back from MDDB :11027 (2106 chars, findings: soft-deletion-lifecycle [pattern→card], ttl-parsing-format [lesson→lesson], high-volume-task-dispatch [pattern→none]).
- Run took ~13 min wall clock.

## Caveats / follow-ups

- Only 3 findings from 15 batches — honest output (prompt allows empty lists); the recent-30 window is mostly homogeneous dispatch sessions. Weekly cadence will accumulate coverage over time.
- Session "date" meta is empty for most bank docs → the report's Session sample shows blank dates (cosmetic; `meta.date` isn't populated by the sync for these keys).
- Units are declared + rendered but NOT installed on idc03 — install happens via the normal `render-jobs.py --host idc03 --install` flow after merge (dispatch mandate: no deploy).
- chat-local remains unsuitable for ~7k-char prompts; if kk-mac/gemini-free legs degrade again, expect partial batch loss — the script refuses to publish only when ALL batches fail.

## How to verify

- `python3 scripts/render-jobs.py --check` → OK.
- MDDB: `POST http://100.102.134.91:11027/v1/get {"collection":"ada-cms-pages","key":"session-mining-2026-12-08","lang":"en"}`.
- After merge + install on idc03: `systemctl --user list-timers devin-session-mining.timer`.

lessons:
- chat-local (local 7B) cannot serve ~7k-char batch prompts even when the gateway is healthy — use the `summary` lane (kk-mac/gemini-free/cf $0 legs) for mining-sized work; probe lanes with a trivial prompt first, then a real-size smoke before committing to a long run.
- session-mining.py prints nothing per successful batch — silence in the log means progress, not a hang; only failures (`! batch N`) and the final tally appear.
- `systemd/generated/<host>/` units ARE tracked in git — run `render-jobs.py --host <h>` after editing ssot.jobs.yml and commit the rendered pair.
- MDDB single-doc fetch is `POST /v1/get {collection,key,lang}` on :11027 (CMS plane) — `/v1/search` is for listing; a bare GET-style payload returns HTTP 400.
