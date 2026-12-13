# Devin cloud handoff batch — 2026-11-26

Source: live board snapshot via `ada-control` (`ada_attention` / `ada_next_card` / `ada_card_pick` / `ada_card_context`), 2026-11-26 ~18:52 ICT. The older `idc02-open-cards-triage.md` OPS cards are already answered/closed (OPS-0017, ADA-0191, OPS-1197/1198, OPS-1310, OPS-1312), so this batch is drawn from the currently open backlog.

## How to run

Per prompt: start a clean session in the named repo, then feed the whole block to `/handoff` (it carries repo + branch + WIP to a cloud VM). Use a worktree — never hand off from a dirty exec checkout.

```bash
cd /home/tony/CascadeProjects/chaba   # or ada-voice for prompt 2
devin                                  # fresh interactive session
# then paste:  /handoff <prompt text below>
```

`/handoff` is present in your installed CLI (`devin 3000.10.35`). Track the resulting session in app.devin.ai. Do not paste secrets into these prompts.

Order: 1 → 2 → 3 → 4 → 5. Prompts 4 and 5 stop at a PR/report — no host mutations.

---

## 1. KNB-0243 — answer-sweep auto-compose (Phase 1)

Repo: `/home/tony/CascadeProjects/chaba`

```text
/handoff Card KNB-0243, Phase 1 of KNB-0180 option 2 (answer-sweep auto-compose). Repo: chaba.

Goal: in answer-sweep.py detect the state where all open requests on a card are answered/executed, awaiting_action is still set, action.type=dispatch, but the card has no spec/prompt. Raise exactly ONE consolidated request with id "spec-compose-<YYYYMMDD>" that inlines the answered asks and answers, and mark it so it never re-raises. Do NOT auto-arm dispatch (spec quality bar unresolved) and do NOT implement Phase 2 template composition.

Reference spec: docs/ssot/jobs/kanban/2026-11-19-answer-sweep-dead-letters.yml (option 2_auto_compose_spec).

Work in a fresh worktree; never edit the live checkout. Add tests in tests/board/test_answer_sweep.py covering: raises once, id format, inlined answers present, no re-raise on subsequent sweeps, no dispatch arming. Card mutations only through board-api, never card-YAML edits. Push via scripts/git-safe-push.sh and open a PR; let CI gate. No secrets in chat or commits.

Done when: pytest tests/board/test_answer_sweep.py green, tool-lint green, PR open with the diff plus a short note of the exact state predicate. Stop at the PR — do not deploy or mutate the live board.
```

---

## 2. ADA-0020 — ada-voice "what can you do" verb

Repo: `/home/tony/CascadeProjects/ada-voice` (contract lives in chaba `docs/kb/ada-tools-verb-contract.md`)

```text
/handoff Card ADA-0020: wire Ada's "what can you do" read path in the ada-voice repo, per docs/kb/ada-tools-verb-contract.md in the chaba repo.

1) Add backend/tools.d/ada_capabilities.py + manifest row: policy=read, secondary_allowed=true, timeout_s=5. It loads a cached snapshot JSON (mtime-keyed loader, same pattern as tool_runner/common.py::_tool_guide) and answers "what can you do / list your tools / capabilities / what commands / help" from a deterministic template: one-line count summary + grouped headline list + "ask about a specific tool" offer; detail mode per tool/family from the snapshot fields. Present canonical names only — never surface absorbed _ALIASES names.
2) Add backend/data/ada-tools-snapshot.json, populated at deploy: deploy-ada.sh copies chaba's generated docs/kb/ada-tools-commands.json (single transport, one direction; never recompute live).
3) Add a declaration routing blurb <=300 chars following the ssot.tool-surface desc contract ("what Ada can do — capability list, tools and triggers").
4) Tests: unit test on a fixture snapshot (grouped answer; missing file -> ok:false, never fabricate) plus tests/scenarios-live/capabilities.yaml so the tool does not enter coverage_debt.

Prior attempts on 2026-11-24 exited 0 but hit merge_err; check for leftover uncommitted work before starting and use a clean worktree. Do not deploy to hosts.

Done when: "Ada, what can you do" answers from the snapshot (<50ms, deterministic); tool-lint + pytest green; deploy step ships the snapshot; PR open.
```

---

## 3. ADA-0062 — grow consultant bench fixture to ~20 real cases

Repo: `/home/tony/CascadeProjects/chaba`

```text
/handoff Card ADA-0062: grow fixtures/consultant-tasks.jsonl from 6 toy cases to ~20 real consult prompts.

Mine ~20 real answer/escalate consult prompts from kanban card history (failed dispatches, manual-escalation comms, answered requests). Each case needs an expected verdict and a one-line citation of the source card/comment so every label is auditable. Keep the existing JSONL schema; do not invent prompts.

Scope is fixture mining + writing + a runnable bench command/script only. Do NOT run qwen3:8b / deepseek-v3.2 / fable locally — those are host-side models. Leave the model run and the resulting consultant first-filter decision to Tony. Do not mutate board cards; work in a worktree and open a PR via scripts/git-safe-push.sh.

Done when: fixtures/consultant-tasks.jsonl has >=20 audited cases, the fixture validator/test passes, and the PR includes a short source -> verdict table.
```

---

## 4. KNB-1307 — board-diagram lane view (PR only, no deploy)

Repo: `/home/tony/CascadeProjects/chaba`

```text
/handoff Card KNB-1307: finish the /apps/board-diagram lane view.

IMPORTANT: the prototype already exists UNCOMMITTED in the tony-macbook exec checkout under stacks/web/public/apps/board-diagram/ (index.html, css/theme.css, js/{app,config,diagram}.js), plus matching uncommitted edits to docs/ssot/infrastructure/ssot.routes.yml and stacks/web/Caddyfile. Copy those files into your worktree first — do not rewrite from scratch. If you cannot see them, stop and report instead of rebuilding.

Remaining work: (1) verify js imports resolve — diagram.js imports DONE_RECENT_DAYS from ../board-gantt/js/config.js and groupOf/groupLabel from ../board-gantt/js/groups.js; confirm exports match. (2) Node smoke-test buildLanes against live /apps/board2/cards.json like the gantt card did. (3) Commit+push via scripts/git-safe-push.sh. (4) Add the chaba-admin HA dashboard tab via scripts/home-assistant/push-dashboard.py + sync-ada-ha-chaba-admin.py, order Kanban, Diagram, Gantt, with Gantt moved after Obsidian per Tony 2026-11-09. (5) Add per-node/per-lane action buttons posting to board-api /action (claim/move/finish) after reading scripts/board/board-api.py for the exact verbs; keep auth identical to board2 (tailnet identity / edge key).

STOP before deploying to idc02 or regenerating routes on the host — PR only. Tony deploys and verifies https://tony-ha.surf-thailand.com/apps/board-diagram/ behind CF Access.

Done when: imports verified, smoke test passes, PR open with all files and a short deploy note. No host mutations.
```

---

## 5. DEV-1209 — diagnose unattended Devin session storm (read-only)

Repo: `/home/tony/CascadeProjects/chaba`

```text
/handoff Card DEV-1209: read-only investigation of repeated unattended Devin sessions.

Goal: find the source and trigger of sessions whose title/prompt begins "You are running unattended via..." on tony-omen, tony-macbook and tony-dell. Use only logs and artifacts already present in the chaba repo or readable mounted logs. Do NOT SSH to hosts, do NOT re-enable any runner-agent timer, and do not answer or mutate the open request on the card.

Establish: which unit/actor created them; the status transitions (queued -> finish failed -> re-claim); whether any active devin-task unit still carries the unattended marker; and the exact conditions required before resuming anything (Tony's 2026-11-08 decision: all runners stay paused until a separate approval). Evidence to reconcile: Omen runner-agent.timer was active, logs showed "finish failed: not running (status=queued)" followed by new claims, and one active devin-task unit carried the marker; Omen/MacBook/idc02 timers are now stopped and disabled; Dell had no active devin-task units or runner-agent timer; Devin Desktop ACP processes were left alone because they do not match the title.

Preserve every task artifact — delete nothing.

Done when: a written report (in the repo or PR) with evidence citations per host, a root-cause hypothesis, and a concrete monitored-canary re-enable checklist. If host access is required, stop and list the exact commands Tony should run rather than running them.
```

---

## Not in this batch (human-gated)

| Card | Why excluded |
|---|---|
| SEC-1035 | open decision/request on card |
| KNB-0013 | open decision/request + thin brief |
| MEM-1450 | risk keyword requires human/policy gate |
| ADA-1062 | answered, but needs paid Veo call + billing verification |
| OPS-1255 | requires live supervised human watch, not unattended |
| OPS-0037 | card explicitly says NOT for dispatch |
| KNB-1245 part 2 | credential-location decision needed |
| OPS-0599, HOM-1309 | confirm intent still wanted before spending host time |

## Credit note

Prompts 1, 3 and 5 are read-only/repo-bounded — good fits for a cheap SWE model (`swe-2-flash-medium`) if you select it before handing off. Prompt 4 needs enough context to reason about two JS modules; keep it on the default flash-high. All five end at a PR or report, so they consume the daily quota on work you can actually review.
