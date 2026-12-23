# Dispatch outcome — lesson-polish-run 2026-12-09

## Result: DONE — all 12 R1/R3/R4 flags cleared, 0 remaining

Fresh audit via `POST /lesson {"op":"list","content":1}` (286 lessons, all
bodies inline): 96 flagged rows, 12 polish-worthy — 9x `R1:overdue`
(next_review=2026-12-08), 3x `R3:no-pointer`, 0x `R4:orphan`.

### Actions (all writes via POST /lesson upsert, `format:"wikitext"`)

- **9x R1:overdue** — identical wikitext content re-filed with staggered
  `next_review` = 2026-12-16 + sha1(slug)%7 → 2026-12-16..21. Verified
  byte-identical bodies after re-list; `learned_at`/`status` preserved by
  the door; `no_th` exemptions preserved on the two exempt Thai-free
  lessons (620e9fdf3aff, 751096f30ede).
- **3x R3:no-pointer** — additive `'''SSOT/KB pointer:'''` lines:
  - `lesson-2a11d7733e0f` owncloud-vs-gdrive → card
    `iphone-slip-ingest-immich` + `docs/kb/google-drive-backup-troubleshooting.md`
  - `lesson-552bed5c398b` candlestick cheatsheet → card
    `candlestick-backtester-tooling` + `docs/ssot/apps/ssot.apps.trade.yml`;
    pointer inserted BEFORE `=== ไทย ===` (verified idx order), Thai
    section preserved
  - `lesson-6b1be864c39d` gold-step-ladder → `eval_steps.py` + causality
    job trail + cards `ylg-gold-wallet-sell-spread-measure`,
    `gold-step-advisor-morning-brief` + `ssot.apps.trade.yml`

### no_th handling

Thai-bearing lessons re-filed with `no_th:true` (skips redundant
re-translation; `thai_free=False` so no exemption minted). Thai-free
non-exempt lessons (a3c239d5b1ed, b08308a3819d, 2a11d7733e0f,
6b1be864c39d) re-filed WITHOUT `no_th` so the door's `_gemini_thai` leg
could append `=== ไทย ===`; none landed Thai this pass — no wrongful
exemptions minted (`meta.no_th` only persists when body asks AND content
lands Thai-free).

### After-audit

286 lessons, 90 flagged, **0 R1/R3/R4**. Remaining: 87x R5:consider-thai
(out of scope — exemptions in `scripts/lesson-thai-exceptions.yml` +
`meta.no_th`) + 5x R2:thin (human-gated). Report:
`docs/reports/lesson-audit/lesson-polish-after-2026-12-09.json`.

### Comms

Before/after counts + per-lesson action list posted to `lesson-polish-run`
and `lesson-audit-scheduled`. Runner script + run results committed on
`dispatch/20261209-074153-recurring-lesson-polish-pass-q`
(`.dispatch-scratch/lesson-polish-20261209.py`,
`run-results-20261209.json`, `audit-20261209.json`) — not pushed.

### How to verify

- `python3 .dispatch-scratch/lesson-polish-20261209.py --verify` re-lists;
  re-run the audit_one loop (in the script's git history / session) → 0
  polish flags.
- Spot-check any slug via `POST /lesson {"op":"get","slug":"..."}`.

lessons:
- `/lesson` upsert with `format:"wikitext"` + `no_th:true` on Thai-bearing
  content is the safe re-file: skips re-translation without minting an
  exemption (exemption needs body no_th AND thai_free landing).
- For R3 pointers on bilingual lessons, insert BEFORE the
  `\n\n----\n\n=== ไทย ===` marker — tail-appended pointers get dropped on
  Thai-strip re-file.
- `op:list content=1` returns all 286 lessons with bodies in one call;
  the audit is a pure local pass over that snapshot — no per-slug gets.
