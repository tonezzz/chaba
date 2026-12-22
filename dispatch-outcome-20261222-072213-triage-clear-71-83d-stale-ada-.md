# Dispatch outcome — ada-memory-stale-draft-backlog-triage-20261222

## What was found (diagnosis)

Live inventory at dispatch time: **482 `status=draft` docs across 15
writable bank collections** (card context said 522 — recount excluding
read-only banks is 482; corrected on the card). Producers: ada-voice
`conversation_memory` (`extract-*` keys, still live ~12/week), chaba
`memory-distill.py`, `memory-gap-report.py`, `lane-retention.py`.

Why drafts never promoted or expired:

1. **No expiry actuator existed.** `memory-staleness-sweep.py` only
   re-verifies `status=active` docs via the iPhone verdict flow — drafts
   were invisible to it.
2. **Merge proposals have a 14d window.** `memory-merge-proposals.py`
   scans only `source=extract` drafts ≤14d (`--draft-days`), so the
   65-86d cohort could never get proposals.
3. **The only promote path is manual.** Hourly `ada-memory-sync
   --export-inbox` exports drafts to `docs/ada-memory/inbox/`; a human
   consolidates via `consolidate-memory.py`. That queue was backlogged
   (~900 inbox files; last batch triage was the 2026-10-04 dispatch that
   cleared 368 docs). The Oct 4-17 inflow was never triaged.
4. **Minor leak:** `--resolve reject` stamps `merge_review=rejected` but
   leaves `status=draft`, so rejected drafts counted against
   memory-standard until aged out (now bounded by the TTL).

## What changed

- `scripts/ada/memory-staleness-sweep.py` — new `expire_stale_drafts`
  pass: retracts `status=draft` docs older than `--expire-days`
  (default 14, matching merge-proposals' window) across **all** writable
  bank collections incl. `{instance}` expansions and kk-scoped banks.
  Runs inside the installed daily `--apply` job
  (`ada-memory-staleness-apply.timer` on tony_omen, 08:30); standalone
  via `--expire-drafts`; opt-out `--no-draft-expiry`. Meta-only PATCH
  `/update` — content and review copies preserved; `retracted` chosen
  over `expired` because `render-handoff-inbox.py` DEAD_STATES doesn't
  include `expired`.
- **Backlog cleared live:** 454 stale drafts retracted (0 errors,
  chaba-event emitted), 28 drafts ≤14d kept inside the review window.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job note documents the TTL.
- `docs/ssot/jobs/ada/2026-12-22-ada-draft-backlog-triage.yml` — trail.

## Verification

- Dry-run: 454 retracted / 28 kept / 0 errors → live run identical.
- Post-run inventory: drafts per collection = recent cohort only
  (general 3, home 1, personal-tony 4, projects-tony 3, note-tony 5,
  devin-handoff 4, developer-tony 8; all others 0).
- Spot-check `ada-ha-bank-general/extract-2026-10-11-2a1a8fe690-0`:
  `status=retracted`, reason stamped, `contentMd` intact.
- `pytest tests/ada_memory/`: 39 passed.

## Notes / remaining state

- developer-tony still shows 2 active / 8 draft (~4x) — the Dec 9-21
  cohort is inside the window; memory-standard will flag it as designed
  until reviewed or TTL'd. Not backlog.
- The vault inbox review queue itself (~900 files) is unchanged —
  retracted drafts keep their review copies; a future inbox-triage pass
  can still promote worthwhile facts.
- Card spec was truncated at source ("Done conditions: 1. Diagnose why
  drafts are not promoting or expiring under
  scripts/ada/memory-staleness-sweep.py / mem…"); covered diagnose +
  clear + recurrence prevention per the card title/context.

spec_coverage:
  - item: "Diagnose why drafts are not promoting or expiring under scripts/ada/memory-staleness-sweep.py / memory-* pipeline"
    status: done
    note: "Root cause documented above + docs/ssot/jobs/ada/2026-12-22-ada-draft-backlog-triage.yml — no draft expiry actuator existed; merge-proposals 14d window; manual inbox review backlogged since 2026-10-04."
  - item: "Triage & clear the 71-83d stale draft backlog across 10+ banks (card title/context; spec text truncated at source)"
    status: done
    note: "454 drafts >14d retracted live across all 15 writable collections (verified post-run); 28 <=14d kept; recurrence prevented by daily draft-TTL in --apply."

lessons:
  - "status=draft in Ada banks had no expiry path anywhere — detectors (memory-standard) flagged it for months until a manual batch triage; when a 'review queue' status exists, check for the actuator that drains it."
  - "render-handoff-inbox.py DEAD_STATES lacks 'expired' — use status=retracted for dead drafts or handoff specs keep rendering as live."
  - "memory-merge-proposals --resolve reject leaves status=draft — decided drafts still counted against memory-standard until TTL; bounded now but worth knowing."
  - "Card notes can truncate mid-spec (this card's done-conditions cut at '/ mem') — the title + context carried enough to proceed; flag truncation in the outcome."
