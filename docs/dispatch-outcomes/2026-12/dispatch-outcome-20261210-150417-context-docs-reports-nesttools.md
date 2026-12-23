# dispatch outcome — nesttools-restrict-devin-mcp-ha-michael-484d06 (attempt 3)

## What I found

The card's code was already merged to origin/master (088ccede, merge-sweep
2026-12-10 10:17, auto-verified) — but **enforcement had never reached the
hosts**. Verified live before acting:

- `tony-omen` + `tony-dell` `~/.config/devin/mcp_config.json`: `michael-ha`
  still bare `{"url": "http://100.80.105.88:9584/<token>"}` — all 77 tools
  exposed, mutating included.
- `~/.config/devin/mcp-scripts/`: `allowlist.ha-michael.json` missing on
  both; `mcp-stdio-bridge.py` missing on dell, stale pre-SSE-fix copy on
  omen.
- Root cause: `ansible-converge-check.service` on tony-dell timed out at its
  1h limit this morning (07:19→08:19, killed mid-run; `last_run` still
  2026-12-08, next timer fire ~16h out) — and that run predated the merge
  anyway. Already carded: `timer-alert-tony-dell-ansible-converge-check`.
- Bonus finding: `tony-omen` `chaba-repo-sync` is failing hourly
  ("pull did not complete — upstream not in HEAD"; checkout stuck at
  2026-12-09 16:54, github.com DNS unresolvable + odd local-path `chaba`
  remote). Already carded: `timer-alert-tony-omen-chaba-repo-sync`.
  Did NOT affect this fix — deploy copies canonical files from the
  tony-dell controller checkout, which had the merge.

## What I did

Applied the card's documented converge path manually from the tony-dell
controller (`~/CascadeProjects/chaba/ansible`, has the merge):

1. `ansible-playbook playbooks/deploy-mcp-scripts.yml --check --diff
   --limit tony-omen,tony-dell` → preview: exactly the 2 expected drifts
   per host (allowlist.ha-michael.json missing; mcp-stdio-bridge.py
   missing/content). No unmanaged files.
2. `ansible-playbook playbooks/deploy-mcp-scripts.yml --limit
   tony-omen,tony-dell` → changed=2/host.
3. `ansible-playbook playbooks/deploy-devin-mcp-config.yml --check
   --diff` → merge verdict: ONLY michael-ha drifts (url→command/args);
   no unresolved placeholders; google-home live-extra preserved.
4. `ansible-playbook playbooks/deploy-devin-mcp-config.yml -e
   mcp_config_apply=true` → backup + install, changed=2/host.

## Verification (consumer proof, post-apply)

- Both hosts: `mcp_config.json` `mcpServers["michael-ha"]` =
  `{command: /usr/bin/python3, args: [mcp-allowlist.py --allowfile
  allowlist.ha-michael.json]}`; all three mcp-scripts files sha256-match
  `ansible/files/mcp-scripts/` canonical.
- Deployed `--list-only` on BOTH hosts against the real upstream: exactly
  **32 tools**, zero mutating-looking names, all required read tools
  present.
- Live `tools/call ha_get_state(sun.sun)` through the deployed
  allowlist→bridge→upstream on tony-dell: real data returned
  (`state=above_horizon`, live timestamps).
- Rejection proof with zero upstream risk: mock stdio child +
  allowlist on the identical merged `mcp-allowlist.py` →
  `tools/list` filtered 3→1, `tools/call ha_call_service` +
  `ha_reload_core` answered `-32601` locally, upstream log shows ONLY
  `ha_get_state` arrived. (Mutating calls were never sent to Michael's
  HA — not even as a probe.)

DONE WHEN satisfied on both agent_lane_hosts.

## Residual / follow-ups

- **tony-macbook**: unreachable (ssh timeout) + hand-managed config —
  still unrestricted until hand-wired. New card:
  `nesttools-macbook-michael-ha-allowlist-handwire` (this branch).
- converge-check timeout means automated converge is unreliable — see
  `timer-alert-tony-dell-ansible-converge-check` (comment added).
- Trail updated: `docs/ssot/jobs/mcp-tools/
  2026-12-09-ha-michael-readonly-allowlist.yml` → `converged-verified`.

## How to verify

```
ssh tony-dell 'python3 -c "import json;print(json.load(open(\"/home/tony/.config/devin/mcp_config.json\"))[\"mcpServers\"][\"michael-ha\"])"'
ssh tony-omen 'cd ~/.config/devin/mcp-scripts && python3 mcp-allowlist.py --allowfile allowlist.ha-michael.json --list-only'
# expect 32 tools, no ha_call_service/ha_reload_core/ha_manage_*/ha_set_*
```

lessons:
- Merge-to-master ≠ enforcement: this card's code landed 10:17 but the
  converge-check timer timed out and predated the merge — DONE WHEN is a
  live-state claim; always verify the deployed surface, not just the
  merge.
- ansible-converge-check runs ~1x/day with a 1h service timeout and was
  killed mid-list — security-relevant converges can wait >24h; the
  documented manual path (deploy-mcp-scripts + deploy-devin-mcp-config
  -e mcp_config_apply=true from the tony-dell controller) is the fast
  lane.
- Verify mutating-tool rejection with a mock stdio child, never against
  the real third-party upstream — fail-open would actuate someone's prod
  home.
- Nested ssh quoting through `ssh host 'ssh host2 "..."'` breaks — run
  per-host ssh commands separately.
