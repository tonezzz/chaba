# Dispatch outcome — nesttools-phase-4-wire-gen-tool-surfaces-382494

**Result: done.** Commit `37703a0a983` on `dispatch/20261215-184440-context-docs-kb-agent-tool-fed` (12 files, +421/-32). Not pushed.

## What changed

1. **CI wiring (existing paths, no parallel CI):**
   - `scripts/gen-tool-surfaces.py` gained `--repo-only` — with `--check` it skips all live-surface reads (ada-voice checkout, opencode.json, ada_mcp.py, devin mcp_config.json) and gates only artifact freshness + `ssot.mcp-wrappers.yml`/ansible-pool binding coverage. Live drift stays with the already-scheduled `tool-surfaces-drift-check` job on idc03 (ssot.jobs.yml, weekly, rendered units committed).
   - `.github/workflows/ssot.yml`: new "Tool-surfaces drift gate (repo-local)" step running `--check --repo-only` for both `tony_omen` and `tony_dell`; path filters extended to the generator, `generate-mcp-config.py`, `mcp-config-merge.py`, `ansible/files/mcp-scripts/**`.
   - `scripts/ci-standard.sh`: new check 3d (verified PASS locally).
   - `.husky/pre-commit`: staged gate fires when ssot.tools.yml / ssot.mcp.yml / ssot.mcp-wrappers.yml / generated artifacts / generator / consumer / ansible mcp-scripts pool are staged — forces artifact regeneration into the same commit as a registry edit. Opt-out `CHABA_PRECOMMIT_TOOL_SURFACES=0`.

2. **Drift audit + remediation:** full `--check` (live surfaces via idc03 pin) plus `--mcp-config` against live `mcp_config.json` slurped from tony-dell and tony-omen over ssh.
   - *Generated artifact stale:* committed `devin/mcpServers.*.json` + `mcp-wrappers.expected.*.yml` predated the SEC-2125 allowlist reroute (mcp-health, icloud, michael-ha, postgres, yomi). Regenerated both hosts.
   - *Live surface doc stale:* `ssot.mcp-wrappers.yml` still bound `mcp-health-ssh.sh`/`mcp-icloud-ssh.sh` as active and lacked michael-ha/mcp-health/icloud allowlist rows — live configs already use `mcp-allowlist.py`. Added 3 allowlist rows, marked the 2 ssh wrappers `legacy`.
   - *Expected warnings (not drift):* `declared_not_live` for asset_save/kk_places/wp_read/wp_update — staged tools.d drops pending ada-voice merge.
   - Post-fix: `--check --repo-only` rc=0 both hosts; full `--check` with live mcp_config rc=0 both hosts (devin.mcp_config live == generated, 17/23 servers, secrets normalized).

3. **Adoption step 1 — devin lane:** `scripts/generate-mcp-config.py` now overlays `docs/ssot/generated/tool-surfaces/devin/mcpServers.<host>.json` for registry-covered servers (devin target + default profile only; `--no-tool-surfaces`/`--tool-surfaces` override; same local-existence arg check). Verified: tony_dell output byte-identical to the ssot.mcp.yml-only path; tony_omen differs only by the `google-home` blocked server correctly emitted as `{"disabled": true}` (previously dropped). Chose devin over opencode.json because the consumer lives in this repo — opencode.json's canonical file is in ada-voice.

4. **Trail + follow-ons:** `docs/ssot/jobs/mcp-tools/2026-12-15-nesttools-phase4-wire-gen-tool-surfaces.yml`; KB doc phase-4 updated; follow-on cards filed — ADA-2593 (ada-voice lane), ADA-2594 (ada-ocb lane), SYS-2595 (tony-macbook converge).

## How to verify

```
python3 scripts/gen-tool-surfaces.py --check --repo-only --host tony_omen   # rc=0
python3 scripts/gen-tool-surfaces.py --check --repo-only --host tony_dell    # rc=0
python3 scripts/ci-standard.sh        # "tool-surfaces drift (repo)" PASS
python3 scripts/generate-mcp-config.py --host tony_dell --output /tmp/x.json # prints "tool-surfaces: overlaid 17 ..."
```

## Notes / caveats

- `--repo-only` is intentionally weaker than full `--check` — it cannot see live ada-voice/opencode/mcp_config drift; that remains the weekly idc03 job's job.
- The pre-commit gate does not run in this worktree (husky `_` shim absent — `npm install` never ran here); it will engage on hosts with husky installed.
- `ci-standard.sh` SSOT-validation check FAILs on con01 because `node` is not installed — pre-existing environment gap, unrelated.
- mcp-config-merge.py invokes generate-mcp-config.py with `--repo`; the artifact auto-load resolves relative to the script's own checkout, so stale exec checkouts gracefully fall back until repo-sync lands.

lessons:
- gen-tool-surfaces artifacts are per-host: regenerate with one run per `--host` into the same out-dir or the other host's files go missing from the freshness check.
- `--check` failures were real drift, not noise: committed artifacts predated ssot.mcp.yml allowlist changes — always regen artifacts in the same commit as registry/mcp SSOT edits (now enforced by the pre-commit gate).
- Live `~/.config/devin/mcp_config.json` on agent-lane hosts is slurp-able over ssh BatchMode from con01 — cheap way to run the devin.mcp_config drift leg without the scheduled job.
- ssot.mcp-wrappers.yml `status:` is the active-binding signal for the drift check — `legacy` rows stop counting as bound but stay documented.
