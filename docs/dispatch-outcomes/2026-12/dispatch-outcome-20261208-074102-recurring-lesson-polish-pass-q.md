# Dispatch outcome — recurring lesson-polish pass (2026-12-08)

Card: `lesson-polish-run` · dispatch `20261208-074102-recurring-lesson-polish-pass-q` · host mn01

## Result: DONE — 17/17 R1/R3/R4 flags cleared, 0 remaining, zero content loss

### What happened

1. **Refresh**: `POST /lesson {op:list, content:1}` → 276 lessons (wiki-primary
   store). `scripts/lessons-audit.py:audit_one` reproduced the 07:40 audit
   comm exactly: **17 polish-flagged** = 14x `R1:overdue` (all
   `next_review=2026-12-07`) + 3x `R3:no-pointer`
   (`lesson-5fbb6a6e50b8` Systematic-Strategy-Parameterization-Benchmarks,
   `lesson-c310f06a931f` Gold-Thb-Usd-Strategy-Ideas,
   `lesson-ff5a0563bb48` Gold-Thb-Usd-Hypothesis-Eval-2026-12 — the
   2026-12-07 gold-eval trio, all Thai-free). 0 R4, 0 level-invalid. R2 thin
   x5 + R5 consider-thai x83 left untouched per scope.

2. **Main pass** (`.dispatch-scratch/lesson-polish-20261208.py`):
   - 14x R1 → `/lesson` re-file with `format=wikitext` (verbatim body — the
     post-OPS-1672 door path), `next_review` **staggered** 2026-12-15..21 via
     `sha1(slug)%7` off today+7 (same anti-mass-alignment rule as 12-03).
     `no_th=true` on all 14: 13 Thai-bearing lessons skip `_gemini_thai`
     (no duplicate `=== ไทย ===`), and Thai-free exempt `a13d6913fa2f` keeps
     its exemption. level/source/status/learned_at preserved by the door.
   - 3x R3 → additive `'''SSOT/KB pointer:'''` lines appended to the EN body
     tail (these lessons have no ไทย section, so tail == inside-EN-body).
     Pointers name real artifacts: cards
     `lab-eval-usd-thb-34-00-34-05-mean-revers-3111ed` (OPS-2049) +
     `gold-lab-integrate-hypothesis-eval-data-3b7ec2` (OPS-2050), job trail
     `docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml`,
     `docs/ssot/apps/ssot.apps.trade.yml`, sibling `Education:` pages.
     `next_review` preserved at 2026-12-14 (override omitted); `source=link`
     + `no_th` kept on the two exempt gold lessons. `5fbb6a6e50b8` (Thai-free
     NON-exempt) re-filed without `no_th` — the door's free translation leg
     degraded soft again (`th=false`), so it stays Thai-free with no
     wrongful exemption minted.

3. **Verification**: fresh `op:list content=1` (277 lessons — one unrelated
   new lesson `lesson-fc65445789ee` filed mid-pass by gold-lab work,
   R5-only, out of scope) + audit_one → **0 R1/R3/R4** (signature `''`),
   87 flagged rows = R5 x84 + R2 thin x5. Per-slug diff vs pre-pass
   snapshot: 14x content **byte-identical** (only `next_review` +
   `meta.updated` changed), 3x content = before + pointer tail only.
   All 17 writes returned wiki `action:success` + `mddb:delivered`.

### Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-08.json` — post-pass audit (0 polish flags)
- `docs/ssot/jobs/education/2026-12-08-lesson-polish-pass.yml` — full trail
- `.dispatch-scratch/lesson-polish-20261208.py` + `run-results.json` — staged runner + API receipts
- Card comms posted to `lesson-polish-run` + `lesson-audit-scheduled` (before/after counts + per-lesson actions)

### How to verify

- `POST /lesson {"op":"list","content":1}` then apply
  `scripts/lessons-audit.py:audit_one` → 0 R1/R3/R4 rows.
- Spot-check `lesson-c310f06a931f` via `op:get` — content ends with the
  `SSOT/KB pointer:` line naming OPS-2049/OPS-2050 + the causality job yml.

lessons:
- `format:"wikitext"` on `/lesson` re-file is the correct verbatim path for wiki-sourced bodies — content round-trips byte-identical (verified on 14 lessons up to 13.7K chars); the old html path would mangle `==`/`'''` markup.
- `no_th:true` on a Thai-bearing re-file does NOT mint `meta.no_th` (only set when body lands Thai-free) — safe blanket flag for mixed batches; omit it only for Thai-free non-exempt lessons you want the free translation leg to retry.
- R5 audit flag ignores `meta.no_th` exemptions — exempt lessons still count in R5:consider-thai; it's out of polish scope by design (exemptions live in lesson-thai-exceptions.yml).
- The audit's R3 pointer regex is case-SENSITIVE (`SSOT`, `devin-kb`, `ai-workforce-eval`, `docs/tools`) — `docs/ssot/...` lowercase alone does NOT clear the flag; write `SSOT/KB pointer:` literally.
- Free-tier Thai translation degraded soft again this pass (0/1 attempts produced Thai) — Thai-free non-exempt lessons accumulate; not a polish blocker.
