# dispatch-outcome — lesson-polish-run 2026-11-28 (attempt 3 / retry)

## Result: BLOCKED — MediaWiki write path still down

The 2026-11-28 07:40 audit flagged 15 lessons with R1/R3/R4 policy flags.
Attempt 2 (07:42) confirmed the board-api → MediaWiki write path on
wiki.h3.gizmo-thailand.com was down (DB query errors on every edit) and
filed card request `job-input-lesson-polish-run-1795828757`. Tony
requested a retry at 21:58; this session re-verified:

- **Reads work**: `POST /lesson {op:list, content:1}` returns all 237
  lessons; flag set refreshed and confirmed identical to the audit —
  15 R1/R3/R4 flags (12 R1:overdue, 1 R1:level-invalid, 2 R3:no-pointer,
  0 R4).
- **Writes still fail**: 12 `/lesson` upsert probes between 22:03 and
  22:43 (every ~4 min) all returned `HTTP 500 {"error": "mediawiki edit
  failed"}` — same symptom as attempt 2. Last known-good Education:
  write was 2026-11-27T09:47Z, so the outage is now ~37h. The wiki host
  is Plesk-hosted and not reachable/fixable from the fleet.

**Zero writes landed** — the lesson store is untouched and the flag set
is unchanged. Nothing is half-applied.

## What was prepared (executes in seconds once writes recover)

- `.dispatch-scratch/lesson-polish-20261128.py` — full pass:
  `probe` (one write) / `run` (all 15) modes.
- `.dispatch-scratch/lesson-verify-20261128.py` — post-pass re-audit +
  per-lesson body/meta verification + writes
  `docs/reports/lesson-audit/lesson-polish-after-2026-11-28.json`.
- `docs/ssot/jobs/education/2026-11-28-lesson-polish-pass.yml` — flag
  list, per-lesson action plan, resume instructions.
- `docs/kb/adobe-stock-model-options.md` — wiki-companion pointer
  updated to the future canonical title (committed with this branch).

Per-lesson plan (all verified against audit_one + door semantics):

- 12 overdue lessons → re-file `html.escape(wikitext)`,
  `next_review=2026-12-05`, `no_th:true` (Thai-bearing skip
  re-translation; `lesson-a13d6913fa2f` is Thai-free and keeps its
  `no_th` exemption). Bodies byte-identical.
- `lesson-d0a458bfcf0b` (OpenSWE Robin, R3) → EN pointer promoted to
  `SSOT runbook: docs/ssot/jobs/devnest/2026-11-27-oswe-ada-test-stack-boot.yml`
  (the pointer existed but lowercase `ssot` never matched the
  case-sensitive audit regex). Re-file keeps next_review=2026-12-04.
- `lesson-d130c4fe95c8` (hf-image-models, R3 + non-canonical title
  `Education:HF-Image-Model-Research-2026-11-27`) → migrate per the
  2026-11-25 procedure: `/wiki/page` writes canonical
  `Education:Hf-Image-Models` (level=working, source `wiki-migrate`→
  `link`, learned_at/next_review/status preserved), stale page →
  `#REDIRECT`, then `/lesson` re-file with added `== Canonical ==`
  pointer to `docs/kb/adobe-stock-model-options.md`; door auto-appends
  Thai (clears R5 too).
- `lesson-0c5b4a35ae59` (ncm-code-block-composer-exploration,
  level-invalid + non-canonical title) → same migration; level
  `research`→`deep`, source `chaba/OPS-1325`→`chat`, next_review
  2026-12-27 and `no_th` exemption preserved, body unchanged (already
  carries docs/kb + cross-repo pointers).

## How to verify / resume

1. Confirm writes recovered: any `/lesson` upsert returns
   `{"message": "updated lesson-..."}` instead of HTTP 500.
2. From repo root: `python3 .dispatch-scratch/lesson-polish-20261128.py
   probe && python3 .dispatch-scratch/lesson-polish-20261128.py run &&
   python3 .dispatch-scratch/lesson-verify-20261128.py`.
3. Expected after-state: 0 R1/R3/R4 flags; 237 lessons (no dup
   topics); stale titles redirect; MDDB `chaba-lessons` mirror updated
   by the door on each write.

## lessons:

- MediaWiki `action=edit` can fail with HTTP 200 + error payload while
  `action=query` reads stay healthy — board-api collapses it to
  `{"error":"mediawiki edit failed"}`; a ~4min probe loop is enough to
  distinguish transient vs host-down outages.
- `scripts/lessons-audit.py:audit_one` R3 pointer regex is
  case-sensitive (`SSOT`, `devin-kb`, `docs/tools`) — a lowercase
  `docs/ssot/...` citation does NOT count; promote the pointer to
  `SSOT runbook:` when fixing.
- `/lesson` upsert keys on `lesson_wiki_title(topic)`, not the
  `lesson-<md5>` slug — any lesson on a non-canonical `Education:`
  title duplicates on re-file; check `wiki_title ==
  lesson_wiki_title(topic)` before re-filing (2 of 15 flagged this run).
- `html.escape(stored_wikitext)` round-trips byte-identical through the
  door's `html_to_wikitext` for wikitext bodies — still the correct
  resubmit encoding (re-verified: no `&...;` entities in the 15 bodies).
