# Google Cloud exploration — 2026-11-26

Read-only inventory via existing ADC credentials (no token printed, no changes).

## Projects and APIs

- 18 projects accessible. Enabled-API counts: Chaba 25, flood-watch / noble-a / thakarn-web ~23 each (BigQuery suites), the Gemini-billing projects (mddb01-04, Ada paid/free, Chaba Paid, ChabaVoice, michael-paid, Kaewta paid) 1 each (`generativelanguage`), Water Quality / Runtoparadise / Treeboxpackage 2-3 each.
- Chaba project (`gen-lang-client-0694401188`) enabled APIs: aiplatform, airquality, backupdr, calendar-json, compute, customsearch, docs, drive, driveactivity, drivemcp, generativelanguage, home, iam, iamcredentials, oslogin, photoslibrary, photospicker, servicenetworking, serviceusage, sheets, slides, storage, tasks, telemetry — **plus bigquery (enabled 2026-11-26)**.
- Compute Engine API: enabled, 0 VM instances, no 24h request metric. Not a useful lever; avoid VMs.
- Vertex AI / Agent Platform: API enabled, 54 locations, 0 uploaded models, 0 endpoints, all A2A regional quotas at 0. Publisher-model catalog is not listable through the APIs reachable with current credentials — console-only.

## BigQuery (new)

- `bigquery.googleapis.com` state = ENABLED on Chaba project; 0 datasets currently.
- Candidate use: durable usage/score ledger for Devin handoffs, eval verdicts and per-task spend, replacing scattered local JSON/MD reports. Use one of the BigQuery-enabled analytics projects if quota/billing separation matters.

## Gemini models available (via existing GEMINI_API_KEY, catalog only — no generation run)

65 models; relevant families:

| Family | Models | Methods |
|---|---|---|
| Text | gemini-3.5-flash-lite, gemini-3.5-flash, gemini-3.6/3.7/3.8-flash, gemini-4-argon/carbon/hydrogen/neon | generateContent, batchGenerateContent, cached content |
| Decision | gemini-decision-1 | createDecision |
| Embeddings | gemini-embedding-2, gemini-embedding-2-preview, gemini-embedding-001 | embedContent, asyncBatchEmbedContent |
| Live / audio | gemini-3.8-live, gemini-3.8-live-extended-thinking, TTS variants | bidiGenerateContent |
| Image | gemini-3.1-flash-image, Nano Banana 2.x | generateContent |

## Quota (captured from GCP Console via AI Hub bridge)

- Gemini API paid tier 2, gemini-3.5-flash-lite: 350,000 requests/day — current usage **1**.
- gemini-3.8-live and gemini-3.8-live-extended-thinking: Unlimited — 25 / 31 used.
- Drive requests/min 189.6 of 12,000 (1.58%); Compute networks 1/5 (20%), IAM service accounts 15/100 (15%).
- Conclusion: enormous Gemini headroom; free-tier OpenRouter 429s are avoidable for new eval work.

## Decisions / next

- Card `gemini-eval-judge-lane` (ADA-1458) drafted and on the board: paid-first litellm `eval-judge` group, 10k/day cap, budgeted virtual key, deterministic verifier boundary, OPS-1255 canary unchanged.
- `gemini-decision-1` is a candidate for calibrated judge decisions but should stay behind the held-out verifier; evaluate before adopting.
- BigQuery ledger schema is the next design task if durable history is wanted.
