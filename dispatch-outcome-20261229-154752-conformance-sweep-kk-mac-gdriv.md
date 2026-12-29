# Dispatch outcome — ansible-ledger board_notify blind to namespaced card vars

Card: `ansible-ledger-board-notify-blind-to-nam-6ab1c4`
Date: 2026-12-29

## What changed

`scripts/ops/ansible-ledger.py` — `_note_var` previously only populated
`meta.card_id` when the extra-var key was literally `card_id`, so gated
applies on playbooks using namespaced/alias traceability vars
(`immich_upgrade_card_id`, `cost_card_ref`, `card_ref`) enforced their
in-playbook asserts but never posted the ansible-run.sh board-api comment.

Fix (the card's recommended option):

- Added `CARD_TRACE_RE = re.compile(r"(^|_)card_(id|ref)$")` — matches
  `card_id`, `card_ref`, `*_card_id`, `*_card_ref`; the `(^|_)` boundary
  rejects lookalikes like `mycard_id`/`discard_ref`.
- `_note_var` now uses `meta.setdefault("card_id", ...)` — first matching
  key wins, consistent with the existing `out["card_id"] or ...` merge
  across `-e` flags.
- Module docstring sanitization contract updated to document the
  traceability-var matching (values still recorded only for card refs —
  never secrets).

## Verification

`_sanitize_args` simulation (importlib load of the real module):

| argv `-e` traceability var | card_id captured | apply | check | board_notify cond |
|---|---|---|---|---|
| `card_ref=OPS-1424` (+ `ocb_change_approved=true`) | OPS-1424 | True | False | **True** |
| `immich_upgrade_card_id=OPS-9999` (+ `immich_upgrade_apply=true`) | OPS-9999 | True | False | **True** |
| `cost_card_ref=COST-1` (+ `cost_apply=true`) | COST-1 | True | False | **True** |
| `card_id=OPS-1` (regression) | OPS-1 | True | False | True |
| JSON `-e '{"card_ref":"OPS-7",...}'` | OPS-7 | True | False | True |
| `--extra-vars=cost_apply=true,cost_card_ref=C-2` | C-2 | True | False | True |
| `card_ref=FIRST,other_card_id=SECOND` | FIRST (first wins) | True | False | True |
| `card_id=` (empty) | None | True | False | False (correct) |
| `mycard_id`/`discard_ref` lookalikes | None | True | False | False (correct) |
| `--check` + `card_ref=C3` | C3 | True | True | False (correct — plan previews never notify) |

`python3 -m py_compile scripts/ops/ansible-ledger.py` clean.

## Verdict annotations

Updated/annotated under `docs/reports/conformance/verdicts/`:

- `ansible-playbooks-immich-upgrade-yml.json` — drift item + followup
  marked RESOLVED (namespaced var now ledger-visible).
- `ansible-playbooks-lane-cost-guard-yml.json` — `cost_card_ref` drift
  item marked PARTIALLY RESOLVED (ledger captures it when passed; the
  playbook still doesn't *require* it — remaining gap is playbook-level,
  out of this card's scope).
- `ansible-playbooks-ada-ocb-{plan,preflight,verify,upgrade}-yml.json` —
  dated `annotations[]` entries noting `card_ref` is now captured
  (upgrade annotated too: it's the gated apply playbook pairing
  `ocb_change_approved` + `card_ref`/`card_id` — the highest-value case).
- `ansible-playbooks-kk-mac-gdrive-backup-yml.json` — systemic-residual
  drift item + followup entry for this card marked RESOLVED.

## Notes / non-goals

- `board_card_id` (used as a task-level var in `tasks/board-api-*.yml`)
  also matches the regex — acceptable: it is a card reference, and it is
  never passed as an `-e` extra-var in practice.
- No playbook renames needed — `card_ref` is SSOT-blessed
  (`var_contract.gated_apply: [card_id, card_ref, ...]`), so teaching the
  ledger the alias was the right systemic fix vs. normalizing playbooks.
- Remaining known gap (not this card): `lane-cost-guard.yml` doesn't
  *assert* a traceability var at apply time; the ledger now sees
  `cost_card_ref` when provided but can't require it.

spec_coverage:
  - item: "extend _note_var in scripts/ops/ansible-ledger.py to match traceability keys by regex (^|_)card_(id|ref)$ so card_id, card_ref, *_card_id, *_card_ref all populate meta.card_id (first wins)"
    status: done
    note: "CARD_TRACE_RE added; _note_var uses setdefault (first wins); verified in _sanitize_args sim incl. first-wins and lookalike rejection"
  - item: "_sanitize_args simulation shows card_id captured for -e card_ref=X, -e immich_upgrade_card_id=X, -e cost_card_ref=X"
    status: done
    note: "all three captured (OPS-1424 / OPS-9999 / COST-1) plus JSON and --extra-vars= forms"
  - item: "board_notify condition (apply and card_id and not check) true for each"
    status: done
    note: "apply=True + card_id set + check=False -> notify condition true for all three; --check correctly suppresses"
  - item: "affected verdict JSONs under docs/reports/conformance/verdicts/ updated or annotated"
    status: done
    note: "7 verdicts touched: immich-upgrade + lane-cost-guard + kk-mac-gdrive-backup updated to RESOLVED/PARTIAL; ada-ocb plan/preflight/verify/upgrade annotated"
  - item: "ansible-ledger.py docstring updated"
    status: done
    note: "module docstring sanitization contract now documents (^|_)card_(id|ref)$ matching and first-wins"

lessons:
  - "ansible-ledger.py traceability matching is regex-based now (^|_)card_(id|ref)$ — new playbook card-var names matching that shape need no ledger change; names outside it (e.g. tracking_ref) still won't notify."
  - "board_card_id also matches the traceability regex — harmless (it IS a card ref) but worth knowing if a future -e uses it for a non-traceability purpose."
  - "verdict JSONs tolerate additive top-level fields (annotations[]) — annotating stale drift items in place beats rewriting audit history; mark RESOLVED with date + card ref."
