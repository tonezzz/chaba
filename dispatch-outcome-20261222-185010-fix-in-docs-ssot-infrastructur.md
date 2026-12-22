# Dispatch outcome — fix-models-sync-route-truth-idc02

Date: 2026-12-22 (host: idc02, worktree dispatch-wt-20261222-185010)

## Summary

The card's core fix was already on master: commit `d7d3a0e2514` (2026-12-19
15:37) flipped all `opencode-models-sync` exec lines from
`stacks/idc03/litellm/config.yaml` to `stacks/idc02/litellm/config.yaml`, and
the 2026-12-19 converge installed the corrected units fleet-wide (card comms:
"RESOLVED end-to-end … first green run"). This dispatch verified the whole
chain is still green three days later and closed the one remaining spec gap:
the `note:` 'Route truth' wording never named the idc02 path (it said the
ambiguous "repo config.yaml" and stale "deploy.sh pushes live"). All six
opencode-models-sync notes (5 spec'd hosts + mn01, added post-spec) now state
route truth = `stacks/idc02/litellm/config.yaml`, litellm serves fleet-wide
from idc02 post MEM-1879, and the stacks/idc03 copy is a stale rollback
leftover. Committed as `f8614c15e54` on the dispatch branch.

## Audit results (stale `stacks/idc03/litellm/config.yaml` refs)

- `docs/ssot/infrastructure/ssot.jobs.yml`: **zero** remaining references to
  `stacks/idc03/litellm/config.yaml` in any exec line or note. The only
  `idc03/litellm` mentions left are unrelated (`litellm-chaba.env` creds
  comment, a render-jobs example for `litellm-liveliness-watchdog`).
- `verify-opencode-models` (5 host jobs + publish chain): exec takes no config
  path; the script hardcodes `~/CascadeProjects/chaba/stacks/idc02/litellm/
  config.yaml` at `scripts/devnest/verify-opencode-models.py:420`. Correct.
- `free-models-feed` (idc02, daily 07:50): exec has no `--config` override;
  script default is `stacks/idc02/litellm/config.yaml`
  (`scripts/ops/free-models-feed.py:63`). Note already says idc02 (fixed by
  d7d3a0e). Correct.
- `ollama-catalog-check`: not a ssot.jobs.yml exec line — invoked by
  `ansible/playbooks/ollama-models.yml`; `LITELLM_CFG =
  stacks/idc02/litellm/config.yaml` (`scripts/ops/ollama-catalog-check.py:40`).
  Correct.
- Also idc02-correct: `sync-opencode-models.py` docstring,
  `lane_gate.py:1234`, `opencode_profiles.py:823`.
- `ansible/playbooks/verify-litellm-gateway.yml` was already retargeted
  idc03→idc02 on 2026-12-07 (the KNOWN_PITFALLS note calling it stale is
  outdated).

## Live verification (all via ssh/systemctl --user, 2026-12-22 ~18:5x +07)

| host | live ExecStart path | last run rc | fresh tick |
|------|--------------------|-------------|------------|
| idc02 | stacks/idc02/litellm/config.yaml | 0 @18:40 | next 19:37 |
| tony_dell | stacks/idc02/litellm/config.yaml | 0 @18:45 | next 19:41 |
| idc03 | stacks/idc02/litellm/config.yaml | 0 @18:46 | next 19:47 |
| con01 | stacks/idc02/litellm/config.yaml | 0 @18:49 | next 19:51 |
| tony_omen | stacks/idc02/litellm/config.yaml | 0 @18:53 | hourly :49 |
| mn01 | stacks/idc02/litellm/config.yaml | 0 @18:54 | hourly :53 |

- `profile_route_missing`: **0 occurrences** in the last 6h of
  opencode-models-sync journals on all 6 hosts; `or-claude-haiku-5.5` absent
  from all output (no alerts).
- Chronic/regression/timer-alert pins: all 13 related cards
  (`job-chronic-opencode-models-sync-*` x4, `jobrun-regress-*` x5,
  `timer-alert-*` x4) are `column: done` — auto-closed on recovery.
- `jobs-render-drift.py --repo-only`: 1 ok / 0 fail (note-only change → zero
  unit drift; notes are not embedded in rendered units — verified).
- `jobs-render-drift.py --hosts <all 6>`: opencode-models-sync clean
everywhere; 6 unrelated FAILs on tony_dell for other declared-but-uninstalled
jobs (`devin-vacuum-idle`, `hardware-census-weekly`, `news-feed-health`) —
pre-existing drift, presumably awaiting next jobs-units-converge pass; noted
below.

## DEPLOY note

No reinstall was needed or possible from this worktree: the live units were
already converged on 2026-12-19 and my change is note-only (rendered
service/timer files contain no note text — verified). Per the known pitfall,
`render-jobs.py --install` is local-only and remote installs need the merged
manifest in each host's exec checkout; since ExecStart is already correct on
all 6 hosts there was nothing to install.

## Follow-ups filed

- `litellm-idc03-stack-frozen-rollback-marker` (OPS-3056, backlog): mark
  `stacks/idc03/litellm/` + `deploy-litellm-gateway.yml` as frozen rollback —
  the playbook would push the stale 687-line idc03 config.yaml (vs canonical
  736-line idc02 copy) to idc03 if run; same stale-copy trap class as this
  card.

## spec_coverage

```yaml
spec_coverage:
  - item: "5 opencode-models-sync entries: --from-config stacks/idc03 -> stacks/idc02"
    status: done
    note: "already on master via d7d3a0e2514; verified all 6 entries (incl. mn01) exec stacks/idc02 path; live units match on all hosts"
  - item: "update each note's 'Route truth' wording (idc02 post MEM-1879)"
    status: done
    note: "f8614c15e54 — all 6 notes now name stacks/idc02/litellm/config.yaml + MEM-1879 + stale-idc03-leftover; canonical note also fixed 'deploy.sh pushes live' -> ansible converge"
  - item: "audit ALL other ssot.jobs.yml exec lines referencing stacks/idc03/litellm/config.yaml"
    status: done
    note: "zero remaining refs in ssot.jobs.yml; verify-opencode-models/free-models-feed/ollama-catalog-check all confirmed idc02 (script defaults/hardcodes)"
  - item: "leave + comment any job legitimately needing idc03-specific config"
    status: done
    note: "none found — no ssot.jobs.yml job needs the idc03 litellm config"
  - item: "DEPLOY: render-jobs --install on 5 hosts; verify next tick rc=0 on idc03+idc02"
    status: done
    note: "units already installed correctly since 2026-12-19 converge; note-only diff needs no reinstall; fresh rc=0 ticks verified on all 6 hosts incl idc03 18:46 + idc02 18:40"
  - item: "job-chronic-opencode-models-sync-* pins auto-close on recovery — confirm"
    status: done
    note: "all 4 chronic + 5 regress + 4 timer-alert cards column: done"
  - item: "DONE-WHEN: sync green all hosts, no profile_route_missing or-claude-haiku-5.5, zero stale refs, pins recovering"
    status: done
    note: "6/6 hosts rc=0 this hour; 0 profile_route_missing in 6h journals; 0 stale ssot.jobs.yml refs; all pins done"
```

## lessons

- Card specs written pre-fix go stale fast: this card's "~lines 2192-2270 /
  5 entries" was already fixed by d7d3a0e and a 6th host (mn01) had joined —
  always re-verify current file state before editing.
- `note:` fields in ssot.jobs.yml do NOT propagate into rendered systemd
  units — note-only changes need no render/install cycle (verified: generated
  service files contain no note text).
- `jobs-render-drift.py --hosts` surfaces unrelated declared-but-uninstalled
  drift (tony_dell devin-vacuum-idle/hardware-census-weekly/news-feed-health)
  — filter output for your job id before treating FAILs as yours.
- The stale `stacks/idc03/litellm/config.yaml` copy still exists and
  `deploy-litellm-gateway.yml` can still push it — filed OPS-3056 to mark it
  frozen-rollback; same trap class that caused this card's chronic failures.
