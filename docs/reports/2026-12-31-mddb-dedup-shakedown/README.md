# MDDB dedup-merge shakedown — ada-ha-bank-devin-tony

2026-12-31 · card `mddb-reversible-near-dup-merge-job-for-j-f3f614` ·
MEM-3012 follow-up · runbook: `docs/ssot/jobs/mddb/2026-12-31-dedup-merge-job-shakedown.yml`

## What ran

`scripts/mddb/dedup-merge.py` against `ada-ha-bank-devin-tony`
(4486 docs, MDDB ops plane `http://100.102.134.91:11023`):

| stage | result |
|---|---|
| scan | 733 groups — exact 33/83 members, text 250/799 (223 clique auto + 27 proposal), vector 450/2499 (all proposals) |
| apply | **246 stamped, 18 skipped, 0 failed** (~35s) — reversible meta stamp only, no deletes |
| gate before | vector r@10 **0.5**, fts **1.0** |
| gate after  | vector r@10 **0.5**, fts **1.0** — identical recall, green |
| revert dry | 246 restored == 246 stamped |

## Files

- `ada-ha-bank-devin-tony-dedup-20261230-173915.json` — full scan report
  (every group, members, scores, statuses; the revert input)
- `gate-devin-tony-before.json` / `gate-devin-tony-after.json` —
  recall-eval golden-set results per query per mode

## Reading the numbers

- The 246 stamps are the high-confidence mass: byte-identical docs
  (exact tier) plus clique-verified text near-copies at MinHash ~0.85+
  — mostly `.ovf-N` overflow fragments and duplicate session-outcome
  ingests. All reversible via `dedup-merge.py revert --groups <scan.json>`.
- 27 text + 450 vector groups are **proposals only** — cosine/topic
  similarity across sessions is not same-fact; they need human review
  before any merge decision.
- devin-handoff (102k docs) was NOT touched — this shakedown is the
  sign-off gate for that run.
