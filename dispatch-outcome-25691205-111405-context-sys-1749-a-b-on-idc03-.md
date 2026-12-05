# Dispatch outcome — ollama-kvquant-fleet-rollout (OPS-1781), attempt 2

Date: 2026-12-05 · Branch: `dispatch/25691205-111405-context-sys-1749-a-b-on-idc03-`
Worktree: `dispatch-wt-25691205-111405-context-sys-1749-a-b-on-idc03-` (tony-dell)

## Verdict: no work remaining — attempt 1 completed and merged cleanly

This card was re-dispatched (attempt 2) after attempt 1's final auto-merge
push raced master (non-fast-forward). Inspection shows the merge-sweep had
already landed everything: `da77bbed` (merge of `6cd2db92bed`) is an
ancestor of `origin/master`, the card is `column: done` /
`verified: true` (auto-closed by merge-sweep 2026-12-05 11:00), and all
DONE-WHEN artifacts are present on master.

## What attempt 1 already delivered (verified in origin/master)

- **Playbook revert-path fix** — `ansible/playbooks/ollama-tune.yml`
  `ollama_effective_env` now coerces `(ollama_tune_kv_quant | bool)`;
  without it `-e ollama_tune_kv_quant=false` (string "false", Jinja-truthy)
  made revert apply a silent no-op on drop-in hosts. Verified via
  `--check --diff` against live-keyed idc03.
- **Gated applies** — ansible-run ledger: idc02 rc=0 (10:17),
  tony-omen rc=0 (10:20), tony-dell rc=0 (10:48); unit-lifecycle restart
  on dell rc=0 (10:45) after a wedged-lane incident (18h runaway
  qwen2.5:7b `--context-shift` gen + swap 100%).
- **Bench + verdicts** — KEEP on all 3 hosts:
  - tony-omen (GPU): decode warm median 28.82 → 46.71 tok/s (+62%)
  - tony-dell (CPU): median 7.48 → 7.65 (+2%, noise)
  - idc02 (embed-only): embed smoke improved; KV not on its path
- **Artifacts merged** — `docs/reports/ollama-kvquant-rollout-fleet-2026-12-05.md`,
  12 bench JSONs in `docs/reports/ollama-kvquant-bench-2026-12-05/`,
  `docs/ssot/jobs/infrastructure/2026-12-05-ollama-kvquant-fleet-rollout.yml`,
  `docs/kb/ollama-tune.md` update, attempt-1 outcome doc.
- **Card comms** — comparison summary posted 10:52 (API truncates long
  comms; full table lives in the report).

## Attempt-2 live re-verification (read-only, 2026-12-05 ~11:20 +07)

Env state confirmed live on all three hosts via the correct mechanism:

| host | mechanism | result |
|---|---|---|
| idc02 | `podman exec ollama printenv` | `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0` live in-container |
| tony-dell | `systemctl show ollama -p Environment` + `/etc/systemd/system/ollama.service.d/60-chaba-ollama-tune.conf` | both keys present; unit `active` |
| tony-omen | `systemctl --user show ollama -p Environment` + `~/.config/systemd/user/ollama.service.d/60-chaba-ollama-tune.conf` | both keys present; unit `active` |

API sanity: idc02 `0.40.4` (binds Tailscale IP only — localhost curl
empty by design), tony-dell `0.40.8`, tony-omen `0.40.3`. All healthy.

## Changes this session

None to code/config — only this outcome doc. No re-apply, no re-bench:
the flags are already live and KEEP-decided; re-running would only add
contention noise. kk-mac remains excluded per card (OPS-1750).

## How to verify

- `git merge-base --is-ancestor da77bbed27e origin/master` → true.
- Live env checks above (SSH aliases `idc02`, `tony-omen`; dell is local).
- Report: `docs/reports/ollama-kvquant-rollout-fleet-2026-12-05.md`.
- Revert path (if ever needed):
  `scripts/ansible-run.sh playbooks/ollama-tune.yml --limit <host> -e ollama_tune_mode=apply -e ollama_tune_kv_quant=false -e ollama_tune_approved=true -e card_id=<card>` — now actually works post-fix.

lessons:
- A dispatch "attempt 2 / did not merge cleanly" can be a false positive:
  merge-sweep may have already merged + auto-closed the card; the failure
  is only the dispatcher's redundant auto-merge push racing master.
  Check `git merge-base --is-ancestor <merge> origin/master` and card
  `column`/`auto_close` before redoing fleet work.
- idc02 ollama binds only its Tailscale IP (`100.123.163.11:11434`), not
  localhost — `curl localhost:11434` from the host returns empty even when
  healthy; use the tailscale name/IP.
- Card comms via board-api are truncated in stored YAML/API output — put
  comparison tables in a docs/reports file and reference it from comms.
