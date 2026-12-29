# Dispatch outcome — recurring lesson-polish pass 2026-12-22

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit)
Dispatch: `20261222-074400-recurring-lesson-polish-pass-q` on mn01
Branch: `dispatch/20261222-074400-recurring-lesson-polish-pass-q` (commit `0c05c0cc787`, unpushed per dispatch rules)

## What happened

Re-audited all 372 lessons live via `POST /lesson {"op":"list","content":1}`
and applied `scripts/lessons-audit.py:audit_one`. The run's flagged set
(47 lessons) matched the audit job's comm exactly — **all 47 flags were
R1:overdue** (shared `next_review=2026-12-21` cohort); zero R3:no-pointer,
zero R4:orphan, zero level-invalid/no-next-review.

Actions taken (all writes through `POST /lesson` upsert, `format=wikitext`,
verbatim bodies — R1 is a scheduling flag, not a content defect):

- **47x R1:overdue** → re-filed with explicit `next_review` =
  `today+7+sha1(slug)%7` → staggered **2026-12-29..2027-01-04**
  (10/8/10/9/3/4/3 per day). `learned_at`/`status`/`level` preserved by
  the door's re-file merge; verified by post-pass `op:list` readback —
  every slug's `next_review` matches the formula exactly.
- **no_th discipline** (same as prior passes): `no_th=true` on the 38
  Thai-bearing + 1 Thai-free exempt lesson (translate leg skipped,
  bodies verbatim); omitted on the 8 Thai-free non-exempt lessons.
  Result: **7 gained `=== ไทย ===` sections** (R5 consider-thai 60→53);
  `lesson-dcfa04dfe8ad` (41k-char body) stayed Thai-free — translate leg
  presumably timed out; R5 is out of scope regardless.
- No R3/R4 work needed this run. R2 thin x4 untouched (human-gated).

Writes: 47/47 `action=updated`, `store=wiki` delivered with readback
revids; MDDB mirror leg delivered on every write (yesterday's uniform
~30s MDDB timeouts did not recur). 6 transient HTTP 503s (~75s each)
under 4-way client parallelism — all six succeeded on serial retry;
the door serializes on `/tmp/board-api-wp.lock` anyway, so parallel
fan-out buys little.

Post-pass audit (`op:list content=1` re-fetch): **0 R1/R3/R4 flags**
(polish signature `''`); 56 flagged rows = R5 x53 + R2 thin x4, all
out of scope.

## Deliverables

- Trail doc: `docs/ssot/jobs/education/2026-12-22-lesson-polish-pass.yml`
  (per-date slug→topic map for all 47 re-files, verification, anomalies)
- After-audit report: `docs/reports/lesson-audit/lesson-polish-after-2026-12-22.json`
- Runner + artifacts: `.scratch/lesson-polish-20261222/` (gitignored)
- Comms posted: `lesson-polish-run` + `lesson-audit-scheduled` (before/after
  counts + per-lesson action summary)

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
  note: fresh fetch in-session (372 lessons); flagged set matched the
    card's newest lesson-audit comm (47)
- item: "Act ONLY on R1/R3/R4 flags; R2/R5 out of scope"
  status: done
  note: all 47 acted-on flags were R1:overdue; R2 thin x4 and R5 left
    untouched per spec (R5 improved 60→53 as a side effect of the
    translate leg on Thai-free non-exempt lessons)
- item: "R3:no-pointer — SSOT/KB pointer before <h3>ไทย</h3>"
  status: done
  note: zero R3 flags this run — nothing to fix
- item: "R4:orphan — hub/sibling pointer for family lessons"
  status: done
  note: zero R4 flags this run — nothing to fix
- item: "R1:overdue/no-next-review/level-invalid — re-file via POST
  /lesson upsert with corrected meta + explicit next_review"
  status: done
  note: 47 verbatim wikitext upserts, staggered next_review verified
    by readback; no level-invalid/no-next-review flags existed
- item: "Fable lane for prose rewrites via LiteLLM consult-claude"
  status: done
  note: not needed — no prose rewrites required (R1-only run, verbatim
    re-files per established pass pattern); the door's own translate
    leg handled Thai backfill
- item: "Write ONLY through POST /lesson (board-api door); no WP creds,
  no deletes"
  status: done
  note: all 47 writes via POST /lesson upsert; zero deletes, zero
    direct CPT writes
- item: "Re-run audit; post before/after counts + per-lesson action
  list to this card AND lesson-audit-scheduled"
  status: done
  note: post-pass audit 47→0 R1/R3/R4; comms posted to both cards;
    full per-lesson map in the trail yml

## Notes / anomalies

- Spec says `POST .../lesson/lesson`; live route is `POST /lesson`
  (404 on `/lesson/lesson`) — third consecutive pass noting this;
  standing spec never changes.
- 6x HTTP 503 under parallel fan-out — retried serially, all landed.
- `lesson-dcfa04dfe8ad` (41k body) is the only translate-leg lesson
  still Thai-free; likely LiteLLM timeout on oversized body. Out of
  scope (R5), noted in trail doc.
- Tomorrow's audit should show ~0-7 stragglers, not another mass
  cohort — the stagger rule is finally paying off (this was the last
  shared-due-date batch).

lessons:
- "POST /lesson (not /lesson/lesson) is the live door — the standing
  spec's URL 404s; every polish pass rediscovers this."
- "op:list content=1 returns full wikitext bodies in ONE call — the
  per-slug op=get path rescans the whole Education: namespace (~8s
  each) and must never be looped for bulk reads."
- "Parallel fan-out >2 on /lesson upserts just queues on the server's
  /tmp/board-api-wp.lock and surfaces uniform ~75s 503s; serial or
  2-way is just as fast and cleaner."
- "R1:overdue cohorts reveal filing waves: a shared next_review date
  means a bulk-file event; the stagger rule (today+7+sha1(slug)%7)
  prevents weekly mass-flags — keep passing it verbatim."
- "The door's translate leg silently no-ops on oversized bodies
  (~41k chars) — big lessons stay R5-flagged; out of scope but worth
  knowing before chasing 'missing Thai' on large pages."
