# Dispatch outcome — kk-mac-gdrive-backup gated-apply card_id traceability

Card: `kk-mac-gdrive-backup-yml-gated-applies-l-9acdee` (OPS-3525)
Branch: `dispatch/20261229-150837-conformance-verdict-docs-repor` — 1 commit (`9b504a40242`), not pushed.

## What was found

The card spec was captured from a conformance-frontier verdict recorded
2026-12-28 *before* the prior card (`conformance-kk-mac-gdrive-backup-catalog`,
merged `dfeba732c40`) landed. On disk the playbook already carried
`kk_backup_card_id` vars + pre_tasks asserts in all 3 plays — so the spec's
"add vars + asserts" fix was already done. The real residual (also flagged in
the verdict JSON's `drift_or_risk` and the immich-upgrade verdict) was that
the namespaced var is invisible to `scripts/ops/ansible-ledger.py`, which only
extracts `key == "card_id"` — so `ansible-run.sh` board_notify never fired for
this playbook's gated applies.

## What changed

- `ansible/playbooks/kk-mac-gdrive-backup.yml`
  - Renamed `kk_backup_card_id` → `card_id` in all 3 plays (the canonical var
    per `ssot.ansible-change-procedure.yml` `var_contract.gated_apply:
    [card_id, card_ref, ...]`, and the only name the ledger extracts).
  - Play 1 gate extended: assert now requires `card_id` when
    `kk_external_retire_apply` **or** `kk_external_retire_sudoers` is true —
    the `-K` sudoers/mountpoint cleanup (a `become: true` mutation) previously
    had no traceability requirement.
  - Header usage examples updated to pass `-e card_id=<card-or-OPS-id>`.
- `docs/reports/conformance/verdicts/ansible-playbooks-kk-mac-gdrive-backup-yml.json`
  - Verdict stays `conformant`; residual-drift item resolved; followups updated
    (this card = RESOLVED; new systemic card ref).
- Follow-up card filed: `ansible-ledger-board-notify-blind-to-nam-6ab1c4`
  (KNB-3627, queued) — same ledger blind spot remains for
  `immich_upgrade_card_id`, `cost_card_ref`, and `card_ref` playbooks; spec
  recommends extending `_note_var` to `(^|_)card_(id|ref)$`.

## Verification

- `ansible-playbook --syntax-check` clean; PyYAML parse clean.
- Ledger simulation (`ansible-ledger._sanitize_args`):
  `-e kk_external_retire_apply=true -e kk_mac_backup_apply=true -e card_id=OPS-3328`
  → `card_id=OPS-3328, apply=True` → board_notify condition
  (`apply and card_id and not check`) = True. Control with old
  `kk_backup_card_id=` → `card_id=None` (confirms the rename was required).
- Assert logic hand-verified for all 4 flag/card_id combinations.
- No live ansible run performed (remote hosts; dispatch-guard) — gate behavior
  identical to the already-verified `kk_backup_card_id` asserts modulo rename.

## spec_coverage

```yaml
spec_coverage:
  - item: "Gated applies require -e <play>_card_id=<id-or-OPS-id>"
    status: done
    note: "all 3 plays assert card_id non-empty when their apply/sudoers flag is true; canonical -e card_id= now required (kk_backup_card_id renamed)"
  - item: "ansible-run.sh board_notify fires"
    status: done
    note: "ansible-ledger.py extracts literal card_id; _sanitize_args simulation proves apply+card_id -> notify condition true"
  - item: "verdict JSON updated"
    status: done
    note: "docs/reports/conformance/verdicts/ansible-playbooks-kk-mac-gdrive-backup-yml.json — residual resolved, followups updated"
```

## lessons

- Conformance-frontier card specs can go stale within minutes — the "missing
  card_id var" finding was already fixed by a sibling card before this dispatch
  ran; always re-verify the unit on disk before implementing the written fix.
- ansible-ledger.py board_notify keys on the literal extra-var name `card_id`;
  namespaced `*_card_id`/`card_ref` vars satisfy in-playbook asserts but are
  ledger-invisible — canonical `card_id` is the only fully-conformant name today.
- `*_sudoers`-style one-shot gates don't match the ledger's `(_apply|_approved)$`
  regex — privileged mutations behind non-apply var names get no apply flag in
  the run ledger either; worth folding into KNB-3627's scope note.
