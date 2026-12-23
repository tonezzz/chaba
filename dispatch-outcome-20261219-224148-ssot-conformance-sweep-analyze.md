# dispatch-outcome — conformance-sweep-20261219 (SSOT-CONFORMANCE SWEEP)

## What was done

Audited all 5 assigned ansible playbooks against the mapped SSOT rubrics
(`ssot.ansible-change-procedure.yml`, `ssot.host-roles.yml`,
`ssot.host-software.yml`). For each: full read, `ansible-playbook
--syntax-check` (ansible-core 2.21.7, all 5 OK), payload-file existence
checks, inventory/group verification, converge-check registration check,
and declare-verify symmetry vs `ssot.audit.hosts.yml` / `ssot.jobs.yml`.

Verdicts written to `docs/reports/conformance/verdicts/` and recorded via
`conformance-frontier.py record` (remote `cv|` comms posted; the
`verdict_file:null` in output is the known existing-file pitfall — the
files were already written by hand first).

## Results

| unit | verdict | headline |
|---|---|---|
| ansible/playbooks/board-api-devin-cap.yml | conformant | gated apply + host pin OK; no card_id assert (usage documents it); not in converge-check |
| ansible/playbooks/data-quality-audit.yml | conformant | read-only default, --limit guard, all script flags verified; stale "macOS" comment (tony-macbook is Ubuntu, deliberately in group) |
| ansible/playbooks/idc02-ocb-memory-guard.yml | conformant | full approval+card_id assert, live set-property no-restart, byte-exact verify assert; drop-in removal undetected (not in converge-check) |
| ansible/playbooks/idc02-vcast-yolo-gesture.yml | conformant | converge-check registered, unit declared expected_state:active, job SSOT filed; torchvision unpinned in venv bootstrap (minor) |
| ansible/playbooks/idc03-base.yml | **drift** | plaintext password `tony:Lovewill` committed in header comment ~L29 — siblings scrub to `<pw>` |

## Drift follow-up

- Card **SEC-2776** `conformance-idc03-base-sudoers-password-scrub`
  (backlog, priority high, tags conformance/ansible/idc03/security/secrets)
  filed via `POST /card`: scrub the literal password + assess rotation
  (password is vault-managed; repo/git-history copy is the exposure).

## How to verify

- `cat docs/reports/conformance/verdicts/ansible-playbooks-*-yml.json` (5 files, this commit)
- `grep -n "Lovewill" ansible/playbooks/idc03-base.yml` — the drift evidence
- `python3 scripts/ops/conformance-frontier.py` state: `reports/conformance/frontier.json`
  entries flipped to scanned/drift; `cv|` comms on card `conformance-frontier`
- Card comms posted on `conformance-sweep-20261219` summarizing the outcome.

spec_coverage:
  - item: "For EACH unit: read code/files, load mapped SSOT rubric files"
    status: done
    note: all 5 playbooks read in full; all 3 rubric SSOTs loaded and applied
  - item: "VERIFY where applicable (py_compile/shellcheck/tests/ssot-validate)"
    status: done
    note: ansible-playbook --syntax-check x5 OK (ansible-core 2.21.7); payload files, inventory groups, script flags, and SSOT declarations cross-verified by read/grep
  - item: "Write verdict JSON to docs/reports/conformance/verdicts/<slug>.json AND record via conformance-frontier.py record"
    status: done
    note: 5 verdict files committed; record ran for all 5 (4 conformant -> scanned, 1 drift -> drift), remote comms posted
  - item: "drift/debt verdicts MUST file a kanban card via POST /card"
    status: done
    note: idc03-base drift -> SEC-2776 created in backlog
  - item: "Reusable knowledge -> POST /lesson or MDDB chaba-lessons"
    status: done
    note: no separately reusable knowledge beyond the verdict files; the password-scrub pattern is captured in the SEC-2776 spec

lessons:
  - `conformance-frontier.py record` requires BOTH --verdict and --ref even when --verdict-file points at an existing verdict JSON; --verdict-file alone errors out.
  - ansible `ls` without -a hides dotfile payloads like home-rc/.bashrc — verify dotfile payloads with `ls -a` before calling a missing-src drift.
  - Sibling playbooks scrub incident-note passwords to `tony:<pw>`; idc03-base.yml predates that convention and still carries the literal — check sibling *_-base.yml files for the scrub pattern when auditing incident notes.
  - converge-check CONVERGES registration is per-playbook and selective: converge/drop-in playbooks without an entry (board-api-devin-cap, idc02-ocb-memory-guard) have no daily drift detection — worth noting as risk, not auto-drift.
