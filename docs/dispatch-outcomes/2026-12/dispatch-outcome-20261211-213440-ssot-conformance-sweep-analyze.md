# Dispatch outcome — conformance-sweep-20261211 (SSOT-CONFORMANCE sweep, analyze contract)

## What was done

Audited all 5 assigned ansible playbooks against
`ssot.ansible-change-procedure.yml` + `ssot.host-roles.yml` +
`ssot.host-software.yml`. For each: full read, `yaml.safe_load`,
`ansible-playbook --syntax-check` (all clean), plus targeted
cross-checks (inventory membership, file/matrix resolution,
playbook_registry + converge-check.py CONVERGES wiring, port
consistency vs playlive-hosts.yml).

Verdict JSONs written to `docs/reports/conformance/verdicts/` and
recorded via `conformance-frontier.py record` (remote comms posted):

| unit | verdict | notes |
|---|---|---|
| deploy-litellm-gateway.yml | conformant | idc03-only assert, drift guard over all 7 managed artifacts, double-gated restart, health probe w/ retries. Minor: not in playbook_registry/CONVERGES (followup noted in verdict, informational). |
| deploy-mcp-scripts.yml | conformant | all ~140 matrix entries verified to resolve on disk; validate= per type; DRIFT-AUDIT line; registry + CONVERGES wired for all 5 hosts. |
| deploy-mcp-verify-script.yml | **debt** | writes into live git checkouts bypassing repo-sync (incl. idc03 served writer checkout), blanket `all:!disabled`, hardcoded 2 checkout paths, no DRIFT-AUDIT/registry/CONVERGES. **Card filed: OPS-2183.** |
| deploy-nesttools-surfaces.yml | conformant | catalog-driven kinds, apply-gated secret-safe merges, single aggregate DRIFT-AUDIT, CONVERGES host set == vars declared hosts exactly. |
| deploy-playlive-browser.yml | conformant | group mirrors lane map, ports 9228/9231 verified vs playlive-hosts.yml, GUI side-effects apply-gated, secrets stay host-local. |

## Fix landed in this commit

`docs/ssot/infrastructure/ssot.host-roles.yml` — tony-macbook
`headless_browser` was stale (`enabled:false`, "no PlayLive/CDP
endpoint provisioned yet") even though the lane was revived
2026-12-06 by deploy-playlive-browser.yml. Updated to
`enabled:true, role:fallback, playlive_port:9231,
playlive_url:http://tony-macbook:9231/sessions` with a revival note.
This was rubric drift found by the audit, fixed per declare-verify
symmetry.

## Result / how to verify

- Commit `562f713b9b4` on `dispatch/20261211-213440-ssot-conformance-sweep-analyze` (not pushed).
- `git show --stat HEAD` — 5 verdict JSONs + host-roles fix.
- Frontier state: `reports/conformance/frontier.json` shows all 5
  units scanned/debt with verdict refs; remote `cv|` comms posted to
  the `conformance-frontier` card.
- Debt card: OPS-2183 (`deploy-mcp-verify-script-yml-bypasses-gi-42cbe0`).

## lessons:

- `conformance-frontier.py record` wants `--verdict-file` for the full
  JSON merge; `--ref` alone still posts the remote comm but leaves
  verdict_file null locally — pass both.
- The mcp-scripts playbook keeps a hand-maintained per-host filename
  matrix; a 30-line python check (parse matrix, stat files/mcp-scripts
  + files/<host>/mcp-scripts) is a cheap way to prove it fully
  resolves — worth repeating for matrix-style playbooks.
- Rubric files drift too: ssot.host-roles.yml still claimed macbook
  had no PlayLive endpoint a week after the revive — check SSOT
  *consumers* of the unit, not just the unit against SSOT.
- ansible-playbook --syntax-check works fine in the dispatch worktree
  (ansible at ~/.local/bin) and needs no host access — cheap verify.
