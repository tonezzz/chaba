# Dispatch outcome — recurring lesson-polish pass (2026-12-01, attempt 5)

Card: `lesson-polish-run` · dispatch `25691201-074218-recurring-lesson-polish-pass-q`

## Result: DONE — all 8 R1/R3/R4 flags cleared, 0 remaining

Cleanest pass yet. Re-audited via `POST /lesson {op:list, content:1}`
(238 lessons — corpus grew by 1 since 11-30) and applied
`scripts/lessons-audit.py:audit_one`: **8 flagged, all R1:overdue**
(next_review=2026-11-30), 0 R3, 0 R4, 0 level-invalid. Three also carry
out-of-scope R5:consider-thai. All 8 on canonical `Education:` titles —
no canonical-title migration needed. MediaWiki write path healthy: the
probe re-file succeeded immediately and all 8 writes landed
`action=updated`.

- BEFORE: 238 lessons / 69 flagged rows / 8 polish-flagged
- AFTER: 238 lessons / 64 flagged rows / **0 R1/R3/R4**
  (remainder = R5 consider-thai x61 + R2 thin x5 — both out of scope)

## Per-lesson actions (all `/lesson` re-file; next_review
## 2026-11-30 → 2026-12-08; level/source/status/learned_at preserved;
## content lengths verified byte-identical)

- lesson-14b954a10af8 mcp-focus-disappeared-empty-yaml
- lesson-4fb9d2ceaa33 mddb-lab-cpu-spin-vector-trainer-root-cause
- lesson-751096f30ede Wiki Spam Prevention Plan (MediaWiki 1.46)
  — `meta.no_th` exemption preserved (Thai-free on purpose)
- lesson-ba2db0f8e0a7 How Chaba uses agents
- lesson-c3cf65922e93 ansible-for-chaba-fleet-where-it-fits
- lesson-e1e15af7e11d safe-executor validation patterns for agent tool design
- lesson-a3c239d5b1ed quadlet-env-hardcoding-and-mddb-freelist-spin
  — Thai-free, NO exemption: `no_th` deliberately omitted so the door's
  free LiteLLM translation could run; it degraded soft (free tier), so
  the lesson stays Thai-free and `meta.no_th` was correctly NOT minted
- lesson-b08308a3819d kk-mac Ollama Models — Ada-Ocb Lane Verdict — same

## no_th semantics confirmed (worth keeping)

`do_lesson` sets `meta.no_th` whenever `body.no_th` AND the landed body
is Thai-free — so passing `no_th:true` on a Thai-free non-exempt lesson
**mints an exemption**. Correct pattern: `no_th=true` only for bodies
that already carry `=== ไทย ===` (prevents a duplicate Thai append) or
that hold a prior exemption; omit it on Thai-free non-exempt lessons.

## Deliverables (in worktree, uncommitted — merge-sweep checkpoints)

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-01.json` — after-audit report
- `docs/ssot/jobs/education/2026-12-01-lesson-polish-pass.yml` — runbook/job record
- `.dispatch-scratch/lesson-polish-20261201.py` — staged idempotent runner (`--plan`/`--run`/`--verify`; 75-min write-path retry retained)
- `.dispatch-scratch/polish-20261201/lessons{,-after}.json` — raw op:list snapshots
- Card comms posted to `lesson-polish-run` and `lesson-audit-scheduled`.

## How to verify

```
python3 .dispatch-scratch/lesson-polish-20261201.py --verify
# -> "238 lessons, 0 polish-flagged; sig="
```

or POST `https://idc03.taila0626a.ts.net:10000/lesson`
`{"op":"list","content":1}` and apply `scripts/lessons-audit.py:audit_one`.

lessons:
- Passing no_th:true to /lesson on a Thai-free non-exempt lesson MINTS meta.no_th (an exemption) — omit no_th there so the door translates or fails soft; reserve no_th=true for bodies that already have === ไทย === (else duplicate Thai append) or prior exemptions.
- board-api _gemini_thai is free-only (gemini-3.5-flash-lite-free via LiteLLM, 12s timeout) and degraded soft again 2026-12-01 — Thai-free non-exempt lessons keep accruing R5 until the free lane has capacity.
- The 11-30 staged runner generalized with only TODAY/NR_OVERDUE/probe-slug/ACTIONS changed — copy .dispatch-scratch/lesson-polish-<date>.py forward each pass.
- Flagged-set trend: 16 (11-30) -> 8 (12-01) as next_review cohorts roll forward; expect near-zero-flag days soon.
