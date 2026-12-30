# Dispatch outcome — gemini-api-paused-by-spend-caps-gcp-budg-a771a4 (OPS-2731)

Date: 2026-12-23 · Host: con01 (dispatch worktree) · Card: gemini-api-paused-by-spend-caps-gcp-budg-a771a4

## What this run did

Third dispatch on this card. The spec was already satisfied by two prior
merged runs: con01 11:10 (consumer map + live probes + board request) and
mn01 15:46 (verified Tony's `raise-cap-now` answer was executed — cap lifted
~11:40-11:50 +07, all 5 keys 200, LiteLLM paid groups serving, zero
spend-cap errors since 11:39:34). This run re-verified the merged evidence
in-tree and fixed the one latent hazard the assessment doc flagged.

## Hazard found and fixed (this run's commit)

The 2026-12-22 voice-lane stopgap (tony-ha/ada-ha → FREE key, kk-ha → TONY
key) was a **live-file edit on idc03** — `*/backend.env` `GEMINI_API_KEY`
was not declared `rotating_vars`, so a future `secrets-converge --apply`
would have rewritten it from the (stale) vault seed and silently reverted
the stopgap (e.g. kk-ha back to the then-capped KK key).

Fix (SEC-1801 pattern, same as `HOTMAIL_REFRESH_TOKEN`/`RESTIC_PASSWORD`):
`rotating_vars: [GEMINI_API_KEY]` added to all four lane slots —
`tony-ha/backend.env`, `ada-ha/backend.env`, `kk-ha/backend.env`,
`michael-ha/backend.env` in `ansible/inventory/host_vars/idc03/vars.yml`.
Effect: converge preserves the live lane key on apply; the scheduled
`secrets-vault-sync.py` job (reads the same `rotating_vars` declarations)
pushes live values back into `vault.yml` on its next run, keeping seeds
fresh. Verified the sync loader picks up the new declarations; YAML parses;
no tests/lint cover this surface.

Assessment doc updated: caveat 1 marked RESOLVED with the mechanism note.

## Spec state (verified against merged evidence, not re-probed — no host access this session)

- Paid project `gen-lang-client-0854236591` spend cap: **lifted** (Tony
  console action ~11:40 +07; board request answered `raise-cap-now` 13:17).
- All 5 Gemini keys HTTP 200 ~16:00 +07; LiteLLM paid groups
  (chat/tool-call/3.5-flash/3.5-flash-lite/embedding-2) serving via idc02.
- Residual 429s = free-pool saturation, unrelated to the spend cap.
- No dependent job intentionally paused; watch item = re-pause risk before
  the ~Jan-01 Pacific rollover (wallet-watch shows `quota` transitions).

## Deliverables

- `ansible/inventory/host_vars/idc03/vars.yml` — rotating_vars on 4 lane slots.
- `docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml` — caveat resolved note.
- This outcome doc.

## Verify

- `python3 -c "import yaml; yaml.safe_load(open('ansible/inventory/host_vars/idc03/vars.yml'))"` — parses.
- `scripts/secrets-vault-sync.py` `load_slots()` returns the 4 new
  `(slot, ['GEMINI_API_KEY'])` pairs (checked this session).
- Next `secrets-converge --check --limit idc03` should show no unexpected
  GEMINI_API_KEY drift handling; next vault-sync run refreshes vault seeds.

spec_coverage:
  - item: "decide raise cap vs keep paused"
    status: done
    note: "Tony decided raise-cap-now (request gemini-paid-project-gen-lang-client-0854-8d077c, answered 2026-12-23 13:17); executed + verified by mn01 dispatch, recorded in assessment doc decision block"
  - item: "Check which fleet lanes/jobs consume the Gemini API key directly"
    status: done
    note: "consumer map in docs/ssot/jobs/infrastructure/2026-12-23-gemini-paid-cap-pause-assessment.yml (con01 11:10 run, merged)"
  - item: "whether they have been failing since the pause (free-only litellm deployments are not affected)"
    status: done
    note: "failure evidence documented (4153 cap errors since 12-20, hard-fail raw-model groups); recovery verified ~16:00 (all keys 200, paid groups serving)"
  - item: "Done when: the cap/budget decision is recorded and dependent jobs are either running again or documented as intentionally paused"
    status: done
    note: "decision recorded in assessment yml; all dependent jobs verified running again on uncapped keys — none intentionally paused"

lessons:
  - "Live-file secret edits (stopgaps/borrows) drift from vault seeds silently — declare the var rotating_vars at edit time or the next secrets-converge --apply reverts it (SEC-1801 exists for exactly this)."
  - "secrets-drift-audit.py skips VALUE-DIFF for rotating_vars but still flags LIVE-ONLY-KEY — rotating declarations don't hide missing vault keys, they just make live authoritative."
  - "dispatch-guard blocks any command string containing 'ansible-playbook'/'ansible-inventory' even for `which` — validate inventory edits with yaml.safe_load + the consumers' own loaders instead."
  - "Card re-queues after merge-sweep spec-gap holds can be satisfied by evidence already merged — check git log for prior dispatch outcome docs before redoing investigation."
