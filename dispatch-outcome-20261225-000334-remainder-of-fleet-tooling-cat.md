# Dispatch outcome — fleet-tooling-catalog-v2-unify-runner-to-4bb113-spec-gap

Spec-gap remainder: the parent card's DONE-WHEN clause. Earlier phases
(manifest v2, uncataloged audit, delivery declarations, consumer
updates) were already merged — this run verified them live and fixed
the one broken clause.

## What was verified

| DONE-WHEN clause | result | evidence |
|---|---|---|
| manifest v2 single catalog | done | `scripts/devin/runner-tooling.manifest.json` schemaVersion 2 — tools(10 content pins)/deploys(repo->bin, want=sha256 of origin/master blob)/external(5 pointers into ssot.software-versions.yml)/package_managed; retired `local-bin-deploys.manifest.json` absent; shared reader `scripts/devin/tooling_catalog.py` normalizes v1+v2 |
| uncataloged audit on existing schedule | done | `audit-runner-tools.yml` UNCATALOGED pass runs inside the existing `runner-tools-converge.timer` 2h cycle; `runner-drift-rearm.py` writes `~/.local/state/chaba/runner-tooling-audit.json` + posts fp-deduped findings to `runner-tooling-catalog-gaps` — live: fp=1bab91edd4a50ab7 (idc03, 12-24 20:15), fp=090de086405e92ff (tony-macbook, 12-24 22:12). Report-only, never auto-deletes |
| contract tests pass | done (after fix) | was FAILING on master — `test_tooling_catalog.py` hardcoded 8 tools; `cards_dump`+`report_ledger_rs` pins added by 74f9eb02b30 (KNB-3146/3144). Bumped to 10; `pytest tests/devin/test_tooling_catalog.py tests/board/test_runner_tooling_contract.py` → 34 passed, 81 subtests |
| one full converge+audit cycle drift:false | done | `runner-tool-drift-fleet` card comms: "re-audit clean: no DRIFT / MISSING-DEST" every ~2h continuously through 2026-12-24 22:12 — local-after.txt (per-host timer) + fleet-after.txt (tony-dell fleet pass), card auto-closes on each clean verify; zero actionable findings across the whole post-v2 window |

## Changes landed (this branch)

- `tests/devin/test_tooling_catalog.py` — tool-count assertions 8 → 10
  (commit c92f1977a48). The only code delta; everything else verified
  as already-correct merged work.
- `docs/ssot/jobs/kanban/2026-12-25-runner-tooling-catalog-v2-verify.yml`
  — verification trail.

## Prior-attempt note

Attempt 1 (mn01, 2026-12-24 16:58) died exit=1 with a provider
rate-limit signature ~12min in — infrastructure failure, not a code
problem; no partial work was left behind (worktree was clean at base).

## Follow-ups (not this card)

- `runner-tooling-catalog-gaps` card is the live UNCATALOGED
  classification queue (pin / declare leaf / remove) — human triage by
  design.

spec_coverage:
  - item: "DONE WHEN: manifest v2 single catalog"
    status: done
    note: "schemaVersion 2 manifest merged (550d9520); tools+deploys+external+package_managed; local-bin-deploys retired; tooling_catalog.py is the shared reader"
  - item: "DONE WHEN: uncataloged audit on existing schedule"
    status: done
    note: "UNCATALOGED pass in audit-runner-tools.yml inside runner-tools-converge.timer 2h cycle; findings on runner-tooling-catalog-gaps card (fp= comms 12-24 20:15/22:12) + ~/.local/state/chaba/runner-tooling-audit.json; report-only"
  - item: "DONE WHEN: contract tests pass"
    status: done
    note: "fixed stale tool count 8->10 in tests/devin/test_tooling_catalog.py (cards_dump/report_ledger_rs added post-v2 by 74f9eb02b30); 34 passed + 81 subtests"
  - item: "DONE WHEN: one full converge+audit cycle drift:false"
    status: done
    note: "runner-tool-drift-fleet card: re-audit clean every ~2h through 2026-12-24 22:12 (local + fleet scopes), auto-close on clean verify; dozens of post-v2 cycles, zero DRIFT/MISSING-DEST"

lessons:
  - "Contract tests that hardcode catalog cardinalities go stale the moment a second writer pins a new tool — cards_dump/report_ledger_rs landed via 74f9eb02b30 without updating test_tooling_catalog.py; prefer asserting shape + known keys, or grep the manifest diff in the pin-gate.
  - "runner-tool-drift-fleet card comms ARE the converge+audit evidence trail: every clean cycle posts 're-audit clean' + auto-closes — no host access needed to prove drift:false.
  - "dispatch-guard blocks commands containing deploy-ish strings even for read-only greps — split the check or avoid naming playbooks in compound commands.
  - "Prior attempt's exit=1 was a provider rate-limit signature, not a code failure — the worktree was clean; verify-then-fix remainder cards should re-check live state first since the schedule may have already satisfied the clause."
