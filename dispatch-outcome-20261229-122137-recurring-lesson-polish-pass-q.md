# Dispatch outcome — recurring lesson-polish pass 2026-12-29

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit)
Dispatch: `20261229-122137-recurring-lesson-polish-pass-q` on tony-omen
Branch: `dispatch/20261229-122137-recurring-lesson-polish-pass-q` (commit `8f1edb87ca7`, unpushed per dispatch rules)
Attempt: 2 (attempt 1 died at the devin-lane concurrency gate before starting — no work lost)

## What happened

Re-audited all 380 lessons live via `POST /lesson {"op":"list","content":1}`
and applied `scripts/lessons-audit.py:audit_one`. Fresh flag set matched
the audit job's 2026-12-29 07:41 comm exactly: **236 polish flags —
235x R1:overdue + 1x R3:no-pointer**; zero R4:orphan, zero
level-invalid, zero no-next-review. The overdue cohort spans
next_review 2026-12-22..2026-12-28 — six days of stacked dues because
prior dispatch attempts kept deferring on fleet rate-limit/concurrency
gates.

Actions (all writes through `POST /lesson` upsert, `format=wikitext`):

- **235x R1:overdue** → verbatim wikitext re-files with explicit
  `next_review = 2026-12-29 + 7 + sha1(slug)%7` → staggered
  **2027-01-05..2027-01-11** (46/35/35/29/23/35/32 per day).
  `learned_at`/`status`/`level` preserved by the door's re-file merge;
  verified by post-pass `op:list` readback — all 235 carry the formula
  date, 0 bad.
- **1x R3:no-pointer** → `lesson-61a68f0ff43e` (devjev, Thai-free,
  meta.no_th): additive `'''SSOT/KB pointer:'''` line appended after
  `== Sources ==` pointing at the devjev cards (active
  devjev-colab-t4-sweep + devjev-exec-oracle-widen, archive
  devjev-education-publish/-republish-20261222/-20261223),
  `ncm-code-blocks/devjev/` + `devjev-concept.md`, and
  `docs/kb/jev-code-decision.md`. next_review 2027-01-09 preserved.
- **1x content repair folded into an R1 re-file** →
  `lesson-733a046818c1` (Gold-Morning-Review) failed the door's
  wikitext table lint (`lint_wikitext_tables`, the 2026-12-23
  lone-pipe rule): its two `{| class="wikitable"}` rows used
  `|| colspan="2" |` — the attribute pipe counts as a lone `|`.
  It is the only colspan user in the 380-lesson corpus. Rewrote both
  rows (EN + TH sections) as plain 3-column rows with the same data;
  verified lint-clean locally via `publication.lint_wikitext_tables`
  before posting. Write then delivered: wiki revid 4064, MDDB mirror ok.
- **no_th discipline** (same as prior passes): `no_th=true` on the 208
  Thai-bearing + 15 Thai-free exempt + devjev (verbatim, translate leg
  skipped); omitted on the 12 Thai-free non-exempt so the door's
  LiteLLM Thai leg could run — **10 gained `=== ไทย ===` sections**
  (corpus R5 54→44); 2 stayed Thai-free (`lesson-4a8ad9d9850f`
  gold-jump-hazard-evidence, `lesson-722f5d1724d3`
  kanban-processing-lanes — translate leg presumably timed out;
  still R5-flagged, out of scope).

Post-pass audit (fresh `op:list content=1` + `audit_one`):
**0 R1/R3/R4 flags** (polish signature `''`). Remaining flagged rows:
R5 consider-thai x44 + R2 thin x4 — all out of scope per standing spec
(junk delete is human-gated; Thai exemptions curated).

Writes: 236/236 `action=updated`, `store=wiki` delivered with readback
revids; MDDB `chaba-lessons` mirror delivered on every write. One
lesson needed 7 total attempts (3 in-batch + 4 manual incl. the table
repair); zero other failures, zero 503s this run.

## Deliverables

- Trail doc: `docs/ssot/jobs/education/2026-12-29-lesson-polish-pass.yml`
  (per-date slug→topic map for all 235 re-files, R3 pointer text,
  table repair, verification, anomalies)
- After-audit report: `docs/reports/lesson-audit/lesson-polish-after-2026-12-29.json`
- Runner + artifacts: `.scratch/lesson-polish-20261229/` (gitignored)
- Comms posted: `lesson-polish-run` + `lesson-audit-scheduled`
  (before/after counts + per-lesson action summary)

## Verification

```
# reproduce the audit (from repo root)
python3 - <<'PY'
import json, importlib.util
spec = importlib.util.spec_from_file_location("la","scripts/lessons-audit.py")
la = importlib.util.module_from_spec(spec); spec.loader.exec_module(la)
d = json.load(open('data/lesson-audit-pass/lessons-after.json'))
rows=[la.audit_one(l['slug'],l.get('topic',''),l.get('level',''),
                   l.get('next_review',''),l.get('content',''))
      for l in d['lessons']]
print(la.polish_rows(rows))   # -> [] (0 R1/R3/R4)
PY
```

Or live: `POST https://idc03.taila0626a.ts.net:10000/lesson`
`{"op":"list","content":1}` then apply `audit_one` — expect 0 polish flags.

## spec_coverage

- item: "Refresh flags yourself — op:list content=1 + audit_one"
  status: done
  note: fresh fetch in-session (380 lessons); flagged set matched the
    card's newest lesson-audit comm (236 polish flags)
- item: "Act ONLY on R1/R3/R4 flags; R2/R5 out of scope"
  status: done
  note: all 236 acted-on flags were R1/R3; R2 thin x4 and R5 left
    untouched per spec (R5 improved 54→44 as a side effect of the
    translate leg on Thai-free non-exempt lessons)
- item: "R3:no-pointer — SSOT/KB pointer before <h3>ไทย</h3>"
  status: done
  note: 1 flag (devjev) — pointer appended inside EN body; lesson is
    Thai-free so end-of-body placement is inside the EN region
- item: "R4:orphan — hub/sibling pointer for family lessons"
  status: done
  note: zero R4 flags this run — nothing to fix
- item: "R1:overdue/no-next-review/level-invalid — re-file via POST
  /lesson upsert with corrected meta + explicit next_review"
  status: done
  note: 235 verbatim wikitext upserts, staggered next_review verified
    by readback; no level-invalid/no-next-review flags existed
- item: "Fable lane for prose rewrites via LiteLLM consult-claude"
  status: done
  note: not needed — no prose rewrites required (R1-only + one pointer
    line); the door's own translate leg handled Thai backfill
- item: "Write ONLY through POST /lesson (board-api door); no WP creds,
  no deletes"
  status: done
  note: all 236 writes via POST /lesson upsert; zero deletes, zero
    direct CPT writes
- item: "Re-run audit; post before/after counts + per-lesson action
  list to this card AND lesson-audit-scheduled"
  status: done
  note: post-pass audit 236→0 R1/R3/R4; comms posted to both cards
    (lesson-audit-scheduled accepted the comment despite archive
    status); full per-lesson map in the trail yml

## Notes / anomalies

- Spec says `POST .../lesson/lesson`; live route is `POST /lesson`
  (404 on `/lesson/lesson`) — fourth consecutive pass noting this;
  standing spec never changes.
- `lesson-733a046818c1` is the first polish re-file to hit the
  wikitext table lint. The lint bans every `attr | value` cell pipe,
  so `colspan`/`rowspan` attributes are currently unwritable through
  the door. If Tony wants colspan back, the lint needs a carve-out
  (e.g. allow the attribute form when the row also uses `||` cell
  separators) — noted in the trail doc; not carded (borderline
  scope).
- 2 Thai-free non-exempt lessons stayed Thai-free after the translate
  leg (same oversized/timeout pattern as prior passes) — R5, out of
  scope.
- The 235-lesson cohort is the largest single pass yet; next days
  should show only the staggered trickle (2027-01-05..11), not
  another mass flag — unless dispatch keeps deferring.

lessons:
- "POST /lesson (not /lesson/lesson) is the live door — the standing
  spec's URL 404s; every polish pass rediscovers this."
- "op:list content=1 returns full wikitext bodies in ONE call — never
  loop op:get for bulk reads (each get rescans the namespace)."
- "The door's wikitext table lint (publication.lint_wikitext_tables)
  rejects EVERY 'attr | value' cell pipe — colspan/rowspan are
  unwritable; verify table syntax locally before re-filing large
  lessons or the write 500s after ~4min of retries."
- "R1:overdue cohorts expose dispatch starvation: six days of stacked
  dues landed because rate-limit/concurrency gates deferred the card;
  the stagger formula still prevents weekly mass-flags once it runs."
- "HTTP 500 from /lesson can be a content lint, not transient — read
  the error body (e.read()) before retrying; urllib hides it behind
  HTTPError."
