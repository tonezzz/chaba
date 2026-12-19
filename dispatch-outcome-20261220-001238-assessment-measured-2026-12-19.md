# Dispatch outcome — gmail-old-mail-triage-plan (attempt 1, idc02/devin)

## What changed

Commit `b01f108bf0a` on `dispatch/20261220-001238-assessment-measured-2026-12-19` (5 files, +994):

- `docs/ssot/apps/ssot.apps.mail-triage.yml` — **Phase A done.** Sender/domain
  → {tier, topic, group, fuse_days} rules as data. First-match-wins;
  `sender` substring rules before `domain` rules; default tier **B** so an
  unmatched sender can never auto-trash. Ports all of
  `gmail-mail-archive.py`'s RULES/NOISE_DOMAINS/SHORT_FUSE_SENDERS plus
  census-derived additions (self-mail → A, security senders → A,
  ~40 noise domains → C).
- `scripts/ops/gmail-mail-census.py` — Phase C tool. Lists every message id
  for a query (id-only pages), takes a systematic every-Nth sample,
  fetches From/Subject/Date/labels metadata (threaded+paced, resumable),
  and aggregates by sender/domain with population extrapolation.
  `--shuffle-seed` interleaves fetch order so a partial run stays
  date-uniform (learned the hard way — see lessons).
- `scripts/ops/gmail-mail-triage.py` — rules engine proving the SSOT works:
  `check` (21/21 precedence fixtures pass), `census` (tier histogram over a
  census JSONL), `classify` (stdin From-header → tier/topic JSON).
- `docs/reports/2026-12-20-gmail-old-mail-census.md` — **Phase C approval
  report.** Full census of `in:anywhere older_than:365d` on tony-dell:
  68,799 ids → stride-12 sample → 5,734 metadata rows → tiered.
- `scripts/ops/gmail-mail-archive.py` — docstring pointer noting the SSOT
  supersedes the hardcoded tables over time.

## Headline finding (corrects the card)

The spec estimated ~55–60k tier-C messages. The census says **~6,100 live
tier-C msgs** (65 senders; youtube 2.1k, reddit 792, microsoft-events 576,
quora 636, digitaltrends/medium/aiprm/grammarly/cloudhq/kaggle…). Reason:
**~65% of all >1yr mail carries the SENT label** — it is Tony's own sent
archive (tonezzzz@gmail.com). The earlier 2,000-msg "2yr-boundary" sample
was inbox-scoped, so it saw only unfiled newsletter noise and never the
sent/personal bulk. Received >1yr ≈ 24k est: A ~3.2k / B ~13.8k / C ~6.1k
(+~880 already in Trash). Zero tier-C mail sits in the inbox.

## Phase C status

Census + approval report delivered; board request `census-done-…-efdd73`
raised with 4 options (recommended: approve → marker label
`Triage/Trash-2026-12` + paced overnight trash batches). **Nothing was
trashed** — correctly gated on Tony's approval. Borderline buckets kept at
tier B pending his call: `unknown.email` ~2.5k est (2009–12 SMS-gateway
notifications), personal-correspondent gmails ~1.3k, host01.tklapp.com
server logs ~960.

## How to verify

- `python3 scripts/ops/gmail-mail-triage.py --rules docs/ssot/apps/ssot.apps.mail-triage.yml check` → 21/21
- Census data: `/tmp/gmail-census-365d.jsonl` on tony-dell (5,734 rows); report tables in the committed doc
- SSOT validation: `node scripts/ssot-validate-all.mjs` → all valid (file is 302 lines, under the 350 bloat gate)

## spec_coverage

- item: "Phase A — ssot.apps.mail-triage.yml sender-domain -> {tier, topic} rules as data"
  status: done
  note: file committed; classifier fixtures 21/21; supersedes archive RULES "over time" (loader integration is follow-up, archive script untouched except docstring pointer)
- item: "Phase B — generalize gmail-netdata-digest.py -> gmail-mail-digest.py (~1d)"
  status: not-done
  note: ~1d scope; overlaps backlog card digest-engine-multi-source (tier-C mail noise is its tenant #2). SSOT group/topic fields are the interface it will consume. Not attempted this session.
- item: "Phase C — per-sender/per-domain census over older_than:730d(+365d), approval report BEFORE trash, then approved paced batches"
  status: partial
  note: census ran over older_than:365d (superset of 730d — 68,799 ids, the >1yr population; the 1–2yr band is only ~2.4k msgs so 730d adds little). Approval report delivered + request raised. Trash execution awaits Tony's answer — gated by design.
- item: "Phase D — steady state daily digest job + existing archive job"
  status: not-done
  note: depends on Phase B digest engine; no new job declared this session.
- item: "DONE WHEN — triage SSOT exists"
  status: done
  note: docs/ssot/apps/ssot.apps.mail-triage.yml committed
- item: "DONE WHEN — sample report delivered and approved"
  status: partial
  note: report delivered (docs/reports/2026-12-20-gmail-old-mail-census.md); approval pending — board request raised
- item: "DONE WHEN — approved tier-C mail digested+trashed"
  status: not-done
  note: awaits approval + a paced-batch execution pass (report §Proposed execution)
- item: "DONE WHEN — no tier-A/B losses (spot-check receipts/statements survive)"
  status: not-done
  note: verification happens post-trash; report lists the tier-A spot-check set (bank statements, MEA receipts, security alerts, star-board client mail)

## lessons

- Gmail `messages.list` order is newest-first: a sequential metadata fetch of a stride sample covers only the newest slice if the run dies early — always `--shuffle-seed` (deterministic hash interleave) for partial-run-uniform sampling.
- `in:anywhere older_than:365d` on this mailbox = 68,799 ids ≈ the card's ">1yr" figure — SENT mail is inside the count; any old-mail census MUST split on the SENT label or self-mail drowns the signal (~65% here).
- The 2yr-boundary sample was inbox-scoped and wildly unrepresentative (81% noise vs 10% population) — boundary-window samples cannot size a trash list; only a full-population stride census can.
- tony-dell gmail metadata fetch latency is ~2–4s/req; 8 workers ≈ 4 rows/s — a 5.7k census takes ~25min, budget for it.
- SSOT bloat gate (350-line review threshold) rejects verbose block-style YAML rules files — flow-style `{...}` rule entries keep a 45-rule file at ~300 lines and pass the gate honestly.
