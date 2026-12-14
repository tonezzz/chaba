# Dispatch outcome — recurring lesson-polish pass (2026-12-07, attempt 2)

Card: `lesson-polish-run` · dispatch `20261207-074314-recurring-lesson-polish-pass-q` · host con01

## Result: DONE — 6 rows / 5 slugs cleared (all R3:no-pointer), plus a live slug-dup found + repaired

### Prior-attempt failure fixed FIRST

Attempt 1 (mn01, 2026-12-06 run actually — the "attempt 2" label refers to this card's retry cycle) completed its lesson writes but the session-end checkpoint FAILED on `docs/ssot/jobs/education/2026-12-06-lesson-polish-pass.yml` — YAML syntax error → zero commits → merge-sweep counted a failed dispatch. This run: trail YAML written clean, `yaml.safe_load` verified BEFORE commit (the exact check `.githooks/pre-commit` runs).

### What happened

1. **Refresh**: `POST /lesson {op:list, content:1}` → 265 rows / audit_one → **6 polish-flagged rows, 5 unique slugs**, all `R3:no-pointer`, sig `1e1465b6cfcd6a77` (same as the 07:40 scheduled audit). 0 R1, 0 R4, 0 level-invalid.

2. **DUP HAZARD HIT + REPAIRED**: `lesson-e05e9a107305` "Host standard utilities baseline (Ansible)" minted by TWO `Education:` pages — canonical `Education:Host Standard Utilities Baseline (Ansible)` (flattened-table body, Thai-free) and stray `Education:Host-standard-utilities-baseline-ansible` (proper wikitable wikitext + a leftover duplicated `{{แม่แบบ:Education}}` call in the body — its only "Thai" chars are `แม่แบบ` inside that stray template). Repaired: `/lesson` re-file put the stray page's CLEANED wikitext body (template call stripped; verified byte-identical through `pub.html_to_wikitext`) + pointer onto the canonical page — content upgrade, real tables survive — then `/wiki/page` turned the stray title into `#REDIRECT`. Verify: 1 row, 0 corpus dups, 0 non-canonical titles.

3. **Main pass** (`.dispatch-scratch/lesson-polish-20261207.py --run`):
   - 4 additive `SSOT/KB pointer:` lines inside EN bodies BEFORE the first `=== ไทย ===` tail (gold indicators + gold THB-causality → `ssot.jobs.yml` job `gold-thb-usd-lab` + experiments SSOT; fleet-timer catalog → census-audit jobs + `scripts/ops/*-audit.py`; merge-sweep gated-close → job `merge-sweep` + AGENTS.md sweep duty + consumer-reference audit).
   - All nr preserved at `2026-12-13` (explicit override); `no_th` set only on Thai-carrying bodies; OMITTED on the 2 Thai-free lessons so the door's free translation lane could append `=== ไทย ===` — lane did not fire (2nd consecutive silent degrade, same as 12-05); `no_th` correctly NOT minted on either.

4. **After-state**: fresh `op:list` + `audit_one` → **0 R1/R3/R4** (sig=''), 264 rows / 264 unique slugs / **0 non-canonical titles corpus-wide**. Remainder: R5 consider-thai x72 + R2 thin x5 — both out of scope.

### Deliverables

- `docs/reports/lesson-audit/lesson-polish-after-2026-12-07.json` — post-pass audit report
- `docs/ssot/jobs/education/2026-12-07-lesson-polish-pass.yml` — full trail (YAML-validated pre-commit)
- `.dispatch-scratch/lesson-polish-20261207.py` — staged runner (--plan/--run/--redirect/--verify); bulky snapshots kept in /tmp per convention
- Card comms posted to `lesson-polish-run` + `lesson-audit-scheduled`.

### How to verify

- `POST /lesson {"op":"list","content":1}` then apply `scripts/lessons-audit.py:audit_one` → 0 R1/R3/R4 rows, sig=''.
- `op:list` shows `lesson-e05e9a107305` exactly once on `Education:Host Standard Utilities Baseline (Ansible)` (body now carries real `{| class="wikitable"}` markup + `SSOT/KB pointer:` line); `Education:Host-standard-utilities-baseline-ansible` is a `#REDIRECT`.
- All 5 re-filed lessons carry `SSOT/KB pointer:` before the first `=== ไทย ===` (or at EN-body end for the Thai-free pair), nr=2026-12-13, no_th=False.

lessons:
- Slug dups hide in plain sight: op:list returns BOTH pages as rows with the same `lesson-<md5>` slug — the audit counted 6 rows for 5 lessons. Always `Counter()` slugs on the fresh fetch; same-slug pair = two `Education:` titles minting one topic.
- Stray-template defect signature: a lesson body starting with `{{` means the page carries the `{{แม่แบบ:Education}}` call TWICE (reader strips only the first match). Clean with `split("}}",1)[1]` before re-file; the door then lands the sink-canonical single-template form.
- `แม่แบบ` inside a stray template call trips the R5 Thai regex — check WHERE Thai chars sit before trusting `has_thai` on a suspected dup.
- `_gemini_thai` (door's free Thai lane) failed to append `=== ไทย ===` on Thai-free re-files two runs in a row — silent degrade by design; R5 stays out of scope but the lane looks down.
- Trail-file YAML is the zero-commit killer: yesterday's polish pass wrote its lesson fixes fine, then died when the trail `.yml` failed the pre-commit `yaml.safe_load` check. Validate the trail file BEFORE committing — it must never be the only uncommitted artifact.
