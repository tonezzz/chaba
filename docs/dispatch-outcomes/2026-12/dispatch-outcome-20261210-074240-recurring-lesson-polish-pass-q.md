# Dispatch outcome — lesson-polish-run 2026-12-10

## Result: DONE — all 8 R1/R3/R4 flags cleared, 0 remaining

Fresh flag refresh via `POST /lesson {"op":"list","content":1}` (287
lessons, all bodies inline — the correct door is `/lesson`, not
`/lesson/lesson`): 97 flagged rows total, 8 polish-worthy — all
`R1:overdue` (next_review=2026-12-09), 0x `R3:no-pointer`, 0x `R4:orphan`.
Matches the 07:40 audit comm on the card exactly.

### Actions (all writes via POST /lesson upsert, `format:"wikitext"`)

All 8 lessons reviewed (substantive, non-junk) and re-filed with
byte-identical wikitext bodies, `level`/`source`/`status`/`learned_at`
preserved by the door, `no_th:true` on every write, and explicit
`next_review` = today+7d + sha1(slug)%7 → staggered 2026-12-19..23:

| slug | topic | next_review |
|---|---|---|
| lesson-4dd48148b1be | missed-job-sweep-and-safe-opencode-ha-tabs | 2026-12-23 |
| lesson-729dc156d0ac | jev-decision-layer-fleet-assessment | 2026-12-20 |
| lesson-7eddec51195b | served-writer-pruned-head-recovery | 2026-12-22 |
| lesson-7fd73f9d7e1f | quadlet-env-hardcoding-and-restart-starts-stopped-unit | 2026-12-19 |
| lesson-a2b76aec5181 | compositional-image-generation-layers-inpainting | 2026-12-23 |
| lesson-b07a50244414 | runner-tooling-pin-contract | 2026-12-21 |
| lesson-b7d512255c36 | ansible-nmcli-wifi-profile-codification | 2026-12-20 |
| lesson-b8d8bfd4de93 | ada-ocb-remote-job-dispatch | 2026-12-22 |

### no_th handling (verified post-write)

- 7 Thai-bearing lessons: `no_th:true` skipped redundant re-translation;
  `thai_free=False` so no exemption was minted (`no_th=False` after).
- lesson-4dd48148b1be (Thai-free, prior exemption): re-filed `no_th:true`
  → `meta.no_th=True` preserved. No wrongful exemptions either direction.

### After-audit

Re-listed all 287 lessons and re-ran `audit_one` locally: **0 R1/R3/R4**.
Remaining flags are out of scope: 87x `R5:consider-thai` (exemptions live
in `scripts/lesson-thai-exceptions.yml` + `meta.no_th`) and 5x `R2:thin`
(human-gated). Report:
`docs/reports/lesson-audit/lesson-polish-after-2026-12-10.json`.

### Comms

Before/after counts + per-lesson action list posted to `lesson-polish-run`
and `lesson-audit-scheduled`. Runner + results committed on
`dispatch/20261210-074240-recurring-lesson-polish-pass-q`
(`.dispatch-scratch/lesson-polish-20261210.py`,
`run-results-20261210.json`, `audit-before-20261210.json`) — not pushed.

### How to verify

- `python3 .dispatch-scratch/lesson-polish-20261210.py --verify` compares
  stored next_review vs expected stagger.
- Spot-check any slug: `POST /lesson {"op":"get","slug":"..."}`.
- Re-run the audit_one loop over a fresh `op:list content=1` → 0 polish
  flags.

lessons:
- The `/lesson` door is `POST {board-api}/lesson` — the card spec's
  `/lesson/lesson` path 404s (`{"error":"not found"}`); the script's
  `LESSON_API` default is authoritative.
- `op:list content=1` rows carry `content` = wikitext body with the
  Education template + category links already stripped — safe to re-file
  verbatim with `format:"wikitext"`.
- `no_th:true` on a Thai-bearing re-file skips the Gemini Thai leg without
  minting an exemption (exemption needs `thai_free` landing); on a
  Thai-free lesson it preserves/mints `meta.no_th` correctly.
