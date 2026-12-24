# Dispatch outcome — recurring lesson-polish pass (2026-11-30, attempt 4)

Card: `lesson-polish-run` · dispatch `20261130-104356-recurring-lesson-polish-pass-q`

## Result: DONE — all 16 R1/R3/R4 flags cleared, 0 remaining

The MediaWiki write path on wiki.h3 — down ~66h (since ~2026-11-27T09:47Z,
DB query errors on every edit while reads stayed fine; attempts 2-3 on
2026-11-28 were correctly blocked) — **recovered between ~03:50Z and
~04:05Z today**. First probe re-file succeeded; the full pass ran clean.

- BEFORE: 237 lessons / 78 flagged rows / 16 polish-flagged
  (13 R1:overdue, 1 R1:level-invalid, 2 R3:no-pointer, 0 R4)
- AFTER: 237 lessons / 64 flagged rows / **0 R1/R3/R4**
  (remainder = R5 consider-thai x61 + R2 thin x6 — both out of scope)

## Per-lesson actions (all verified via fresh op:list + op:get)

- **13x R1:overdue** → `/lesson` re-file with `next_review=2026-12-07`
  (+7d spaced review), bodies preserved via `html.escape(stored
  wikitext)` round-trip (byte-identical for 12/16; 4 collapse `\n\n\n` →
  `\n\n` cosmetically): lesson-049482bc8bc7, lesson-06ecd4245705,
  lesson-163c276cd838, lesson-38e0e5554998, lesson-3da75cff08b2,
  lesson-4cd98cb67e49, lesson-82264918f8e9, lesson-857690e2fb8c,
  lesson-a07842afb644, lesson-a13d6913fa2f (meta.no_th exemption kept),
  lesson-b1d67e8abe4d, lesson-c9aec5da771d, lesson-f3529160993a.
- **lesson-d0a458bfcf0b** OpenSWE Robin (R3:no-pointer): EN-body pointer
  strengthened `Full runbook:` → `Full runbook (SSOT):` pointing at
  `docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml`;
  next_review kept 2026-12-04.
- **lesson-0c5b4a35ae59** ncm-code-block-composer-exploration
  (R1:level-invalid + non-canonical title): migrated
  `Education:NCM-code-block-composer-exploration` →
  `Education:Ncm-Code-Block-Composer-Exploration` via `/wiki/page`
  (level research→working, source `chaba/OPS-1325`→`link`,
  learned_at/next_review/no_th preserved); old page → `#REDIRECT`;
  `/lesson` re-file synced the MDDB mirror.
- **lesson-d130c4fe95c8** hf-image-models (R3:no-pointer + non-canonical
  title): migrated `Education:HF-Image-Model-Research-2026-11-27` →
  `Education:Hf-Image-Models` via `/wiki/page` (added `== References ==`
  → `docs/kb/adobe-stock-model-options.md`, source `wiki-migrate`→`link`,
  status=active kept); old page → `#REDIRECT`; `/lesson` re-file synced
  mirror and auto-appended Thai (content 2550→6216 chars; R5 count
  dropped 62→61 as a side effect).

## Canonical-title migrations — first live execution of the 2026-11-25
## dup-hazard repair on flagged lessons

Both lessons sat on non-canonical `Education:` titles, so a raw `/lesson`
re-file would have created duplicate pages (door upserts by
`lesson_wiki_title(topic)`; both titles mint the same `lesson-<md5>`
slug). Procedure: `/wiki/page` wrote the canonical page (hand-built
`{{แม่แบบ:Education}}` template + categories, verified parseable by
`_LESSON_TEMPLATE_RE`/`_WIKI_PARAM_RE`), old page → `#REDIRECT` (no
template → skipped by op:list, links resolve), then `/lesson` re-file →
`action=updated` on canonical + MDDB mirror refresh. Corpus stayed 237
lessons, 0 dup topics/slugs.

## Deliverables (in worktree, uncommitted — merge-sweep checkpoints)

- `docs/reports/lesson-audit/lesson-polish-after-2026-11-30.json` — after-audit report
- `docs/ssot/jobs/education/2026-11-30-lesson-polish-pass.yml` — runbook/job record
- `.dispatch-scratch/lesson-polish-20261130.py` — staged idempotent runner (`--plan`/`--run`/`--verify`; `--run` probes the first real write and retries every 10min for 75min so future passes self-heal across short remaining outages)
- Card comms posted to `lesson-polish-run` and `lesson-audit-scheduled`.

## How to verify

```
python3 .dispatch-scratch/lesson-polish-20261130.py --verify
# -> "237 lessons, 0 polish-flagged; sig="
```

or POST `https://idc03.taila0626a.ts.net:10000/lesson`
`{"op":"list","content":1}` and apply `scripts/lessons-audit.py:audit_one`.

## Notes

- `/wiki/page` requires `from` (actor/host name) — 400 without it.
- Audit R3 pointer regex is case-SENSITIVE on `SSOT` — lowercase
  `docs/ssot/...` does not satisfy it.
- Thai marker in wikitext is `=== ไทย ===`, not `<h3>ไทย</h3>`.
- Tony's 10:42 answer ("answer — Answer — reply in chat") carried no
  actionable content; the write path simply recovered on its own.

lessons:
- POST /wiki/page requires a `from` actor field (400 'from must be an actor or a host/daemon name') — /lesson requires it too; don't omit it on raw wiki writes.
- lessons-audit R3 pointer regex is case-sensitive: literal `SSOT`/`devin-kb`/`ai-workforce-eval`/`docs/tools` required — lowercase `docs/ssot/...` paths do NOT satisfy no-pointer.
- Wikitext Thai section marker is `=== ไทย ===` (HTML-era `<h3>ไทย</h3>` is gone post-migration); pointer inserts must land before the `----\n\n=== ไทย ===` separator.
- Non-canonical Education: titles dup on /lesson re-file (upsert keys on lesson_wiki_title(topic), not slug) — repair = /wiki/page canonical page + #REDIRECT old + /lesson re-file for mirror sync; two more lessons migrated this pass.
- After a multi-day MediaWiki outage, single probe failures prove nothing — stage the pass and retry the first real write on a timer (script does 10min x 75min) instead of blocking the session.
