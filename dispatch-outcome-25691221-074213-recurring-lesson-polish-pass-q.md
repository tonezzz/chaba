# Dispatch outcome — recurring lesson-polish pass (2026-12-21)

Card: `lesson-polish-run` (standing, auto-queued by chaba-lessons-audit)
Dispatch: `25691221-074213-recurring-lesson-polish-pass-q` on tony-dell

## Result

DONE — all 55 R1/R3/R4 flags cleared in one pass.

- BEFORE (fresh `op:list content=1`, 372 lessons): 109 flagged rows,
  55 polish-flagged — 53x `R1:overdue`, 2x `R3:no-pointer`, signature
  `f3d68d5d39dbf6d9` (matches the 07:41 audit comm).
- AFTER (fresh `op:list content=1` re-audit): 63 flagged rows,
  **0 R1/R3/R4** (signature `''`). Remaining flags are R5
  consider-thai x60 + R2 thin x4 — both explicitly out of scope.
- R5 bonus: 62 -> 60 — two Thai-free non-exempt lessons
  (us-equity-broker-rails-for-thai-residents,
  devnest-capacity-aware-dispatch) gained `=== ไทย ===` sections via
  the door's translate leg; the third (Predictive-Maintenance) returned
  empty and stays R5-flagged.

## Actions

- **53x R1:overdue** — verbatim wikitext re-file through
  `POST /lesson` with `format=wikitext` and explicit
  `next_review = today+7 + sha1(slug)%7` → staggered
  2026-12-28..2027-01-03 (anti-mass-alignment, same rule as every
  prior pass). learned_at/status/level preserved by the door's
  re-file merge.
- **2x R3:no-pointer** — additive `''SSOT/KB pointer:''` line inserted
  before the FIRST `----`/`=== ไทย ===` tail, next_review=2026-12-27
  preserved:
  - `lesson-1b3b034f3bfd` judging-device-safe-state →
    `docs/ssot/kanban/cards/michael-ha-offdevice-backup.yml` +
    `ssot.home-assistant.michael.yml` + `docs/kb/host-hygiene-rules.md`
  - `lesson-d7fc08c0b3d0` evidence-based-restart-scheduling →
    `ssot.jobs.yml` restart exemplars (mddb-ops-daily-restart,
    mddb-restart, mddb-cms wedge watchdog) +
    `scripts/mddb/{ops-daily-restart,restart-with-health}.sh` +
    `docs/kb/host-reboot-verification.md`
- **no_th discipline** (same as prior passes): `no_th:true` sent on the
  50 Thai-bearing/exempt lessons (skips the translate leg; does NOT
  mark Thai-bearing lessons exempt since meta.no_th only sticks when
  thai_free); omitted on the 3 Thai-free non-exempt so translation
  could run.
- **Source remap**: 7 lessons carried meta.source outside the door's
  enum — 6x `trip-planning`→`chat`, 1x `session-history`→`mining`
  (closest valid buckets; provenance note in trail doc).

All 55 writes returned `action=updated`, `store=wiki`, with
readback-verified revids; serial cadence ~35-61s/write, zero retries,
zero 503s.

## Anomalies

- **MDDB chaba-lessons mirror leg timed out on ALL 55 writes**
  (`mddb add -> urlopen error timed out`, the door's ~30s mirror
  timeout). The wiki store is canonical and every write verified via
  readback, so lesson content/meta are correct — but the MDDB
  retrieval mirror is stale for these 55 slugs until the next
  mirror/backfill. Possibly related to the chronic
  mddb-cms-wedge-watchdog failures on idc03 (fleet-status). Worth
  watching; if it persists across passes it deserves its own card.
- First R3 insert on `lesson-1b3b034f3bfd` landed the pointer after
  the `----` separator (marker miss on the blank-line variant);
  caught on verify and re-filed — net result correct, one extra write.
- Spec text says `POST .../lesson/lesson`; the live route is
  `POST /lesson` (404 on the doubled path — same stale-spec note as
  the 12-20 pass).

## Deliverables

- Trail doc: `docs/ssot/jobs/education/2026-12-21-lesson-polish-pass.yml`
  (per-slug slug→next_review mapping for all 55)
- After-audit report: `docs/reports/lesson-audit/lesson-polish-after-2026-12-21.json`
- Comms posted to `lesson-polish-run` AND `lesson-audit-scheduled`
  with before/after counts + per-lesson action list.
- Runner/scratch: `.scratch/lesson-polish-20261221/` (gitignored).

## How to verify

```
curl -s -X POST https://idc03.taila0626a.ts.net:10000/lesson \
  -H 'Content-Type: application/json' -d '{"op":"list","content":1}' \
  | python3 -c "import json,sys; print(len(json.load(sys.stdin)['lessons']))"
# then re-run scripts/lessons-audit.py:audit_one over the rows —
# expect 0 flags starting with R1:/R3:/R4:
```

Spot-check: `op:get` on `lesson-1b3b034f3bfd` shows the
`SSOT/KB pointer:` line before `----`/`=== ไทย ===`; any R1 slug shows
its staggered `next_review` in `meta`.

spec_coverage:
  - item: "Refresh flags via POST /lesson {op:list,content:1} + audit_one (or latest audit JSON)"
    status: done
    note: fresh list pulled in-session (372 lessons), audit_one re-applied; signature f3d68d5d39dbf6d9 matched the 07:41 audit comm
  - item: "Act ONLY on R1/R3/R4 flags; R2/R5 out of scope"
    status: done
    note: 53x R1:overdue + 2x R3:no-pointer acted on; R2 thin x4 and R5 untouched (R5 improved 62->60 only as a side effect of the door's translate leg on 2 Thai-free non-exempt lessons)
  - item: "R3:no-pointer — SSOT/KB pointer inside EN body before === ไทย ==="
    status: done
    note: both flagged lessons got an additive ''SSOT/KB pointer:'' line verified before the first ----/=== ไทย === in the post-write list
  - item: "R4:orphan — family lessons need hub/sibling pointer"
    status: done
    note: zero R4 flags this run — nothing to do
  - item: "R1:overdue/no-next-review/level-invalid — re-file via /lesson upsert with corrected meta + explicit next_review"
    status: done
    note: 53 verbatim wikitext re-files, next_review=today+7+sha1(slug)%7 -> 2026-12-28..2027-01-03; all levels already valid; no level-invalid/no-next-review flags existed
  - item: "Fable lane for prose rewrites (LiteLLM consult-claude)"
    status: done
    note: no prose rewrites were required — the only content edits were two deterministic additive pointer lines; verbatim re-files carried bodies unchanged
  - item: "Write ONLY through POST /lesson board-api door; no WP creds, no deletes"
    status: done
    note: all 55 writes via POST https://idc03.taila0626a.ts.net:10000/lesson; zero direct CPT/wiki writes, zero deletes
  - item: "Re-run audit; post before/after flag counts + per-lesson action list to lesson-polish-run AND lesson-audit-scheduled"
    status: done
    note: after-audit 0 R1/R3/R4 (sig ''); full comms with per-slug action list posted to both cards

lessons:
  - "The /lesson write door validates meta.source against {chat,voice,link,mining} — lessons filed via other paths can carry trip-planning/session-history; re-file must remap to the nearest valid enum or the write 400s."
  - "Wikitext re-file is full-body replace: the content from op:list excludes the Template:Education call, so verbatim re-file + format=wikitext regenerates meta cleanly — but a bad pointer insert is only fixed by another full re-file."
  - "insert-before-Thai-tail must match the real separator: these lessons use '----\n\n=== ไทย ===' (blank line between), so searching '\\n----\\n=== ไทย ===' misses — anchor on rfind('\\n----') before the Thai header instead."
  - "The door's MDDB chaba-lessons mirror leg can time out independently of the canonical wiki write — check resp.mddb.status per write; a failed mirror is non-fatal but leaves the retrieval index stale."
  - "no_th=true on a re-file request skips translation AND (when body is Thai-free) re-marks meta.no_th — safe for Thai-bearing/exempt lessons, wrong for Thai-free non-exempt (would hide R5)."
