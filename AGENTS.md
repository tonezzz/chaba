# Chaba Session Modes

At the start of every session, determine the active operational mode using this precedence:

1. `DEVIN_MODE` environment variable.
2. `~/.config/devin/config.json` → `mode.current`.
3. `.devin/config.local.json` → `mode.current`.
4. `.devin/config.json` → `mode.current`.
5. Default to `normal`.

Then follow the behavior for that mode in `docs/ssot/infrastructure/ssot.devin-modes.yml`.

Valid modes: `normal`, `plan`, `build`, `review`.

## Chaba memory

- Worktree per session for card-repo changes; never edit the live checkout when another session may run.
- Deploy lock: deploy-card.sh uses flock /tmp/pfg-deploy.lock — do not bypass.
- After push-dashboard.py, always run sync-ssot-from-live.sh and commit.
- Dashboard config changes: mutate live over websocket, then sync. No rebuild needed.
- Verify card changes on mn-ha-dev before promoting; promotion needs explicit approval.
- This repo's memory/context system is Chaba (ชบา). Ada is the separate voice assistant — her memory lives in ada-* MDDB banks; do not write to them from here.
- Ada persona/lane/channel/memory catalog: `docs/kb/ada-persona-map.md` (verified 2026-12-25 — Ada=tony :8002 full surface, Chaba=household :8008, Kaewta=kk :8007, Kraut=michael :8003, guest :8011; SSOT: ssot.apps.ada-persons.yml + ssot.apps.ada-persona-lanes.yml).
- Single-writer rule (2026-10-05; writer moved dell→idc03 2026-10-17, OPS-0725): only the served checkout on idc03 (`~/CascadeProjects/chaba-tony-dell`) has the periodic auto-committer (kanban-commit.timer); its pull goes through `scripts/git-safe-pull.sh` (untracked-collision + upstream-wins generated-path resolution). Arm every checkout once with `scripts/install-hooks.sh` (pre-commit warns on focus-inbox writes outside served + >10-commit divergence); audit drift with `scripts/check-single-writer.sh`.
- Write-path split (2026-10-11): card mutations from non-writer hosts go through board-api (`POST /apps/board-api/{card,comment,request,respond,action,pipeline}` on idc03) — not file-edit+push; pre-commit BLOCKS `docs/ssot/kanban/cards/` edits outside the served checkout (escape: `CHABA_ALLOW_CARD_COMMIT=1` for dispatch worktrees/schema work). Pushes from non-served checkouts use `scripts/git-safe-push.sh` (safe-pull rebase + push, retry x4; idc03's kanban-commit races every ~15min). Satellite checkouts push to `origin` = git@github.com:tonezzz/chaba.git (deploy key per host), never to a non-bare checkout. Card files that DO arrive via dispatch worktree merges are accepted — since 2026-10-23 `docs/ssot/kanban/cards/*.yml` is bound to the `card-union` merge driver (`scripts/board/merge-card-yaml.py`): concurrent card writes union-merge (comms deduped, scalars won by newer `updated`) instead of conflicting, in both kanban-commit's pull --rebase and dispatch close-out merges. board-api remains the preferred write path; the driver is the convergence layer, not a second API.
- Unified mutation door (2026-10-23, card nest-api-unified-mutation-service): board-api is THE write service — besides cards it owns WP `lesson`/`nest_job` CPTs (`/lesson`, `/job`), ada-cms-pages reports (`/report` = search|note|create), and focus-inbox entries (`/inbox`). Agents call HTTP and never hold WP/mddb creds; `scripts/lesson-add.py` is a thin /lesson client. Remote-backed endpoints serialize under `/tmp/board-api-wp.lock` (separate from the card flock); runbook: `docs/kb/board-api-write-door.md`.
- Publication layer (2026-10-26, card devnest-publication-adapter-layer): `/publish` accepts a canonical PublicationEvent and fans out to sink adapters — nest_job (execution state), lesson (Education), report dossier, news CPT, Telegram, card comms (audit), json ledger — via `scripts/board/publication.py`. Idempotent keys, outbox retry, per-sink capability/visibility gating (private-first), noise policy (no heartbeat publishing — progress is throttled and never routes to Telegram by default). The legacy endpoints are compatibility adapters onto the same writers; WP is only one adapter.
- Exec-checkout sync (updated 2026-10-23): each job host keeps `~/CascadeProjects/chaba` as its job-execution checkout (units per ssot.jobs.yml `repo:` map), kept current by `chaba-repo-sync.timer` (hourly; 15-min cadence on dell and idc03 — on idc03 also fired by kanban-commit's ExecStartPost). On tony-dell, `~/CascadeProjects/chaba-tony-dell` is NO LONGER the writer — since OPS-0725 it is a frozen pull-only mirror synced hourly by `chaba-served-mirror-sync.timer` (dell exec units still run code from that path). If repo-exec jobs run stale code, check that host's chaba-repo-sync.timer first.
- Checkout roles (2026-10-22): every long-lived chaba checkout carries `<gitdir>/chaba-role` (served|exec|readonly|job|branch|experiment — NOT git config, which is shared across linked worktrees). pre-commit BLOCKS commits in `exec`/`readonly` checkouts (escape `CHABA_ROLE_COMMIT_OK=1`); `check-single-writer.sh` shows roles and flags role-less master checkouts. Stamp new checkouts via `scripts/install-hooks.sh --role <role>`. Role map (stamped 2026-10-22/23): dell `~/CascadeProjects/chaba`=exec, dell `chaba-tony-dell`=readonly (mirror — never commit/edit cards there); idc03 `chaba`=exec, `chaba-tony-dell`=served (the writer), `chaba-kanban-sync`/`chaba-vault`=job; mn01 `chaba`=exec. On any host, if a session opens `~/CascadeProjects/chaba` it's in the job tree, not the repo to edit.
- Field ownership (2026-10-15, KNB-0453 lesson): **humans own workflow fields, producers own content fields.** A scheduled producer that updates a card (digest writers, sync jobs) may touch `note`, `updated`, its own meta — but MUST NOT write `column`, `action`, `requests`, or `comms` on an existing card unless its declared job is moving that card. Set `column` only at card creation. Violations look like autostash resurrections but are producer stomps — QC scoreboard's `reopen_events` counter detects them.

## Host hygiene rules (added 2026-10-21)

Any work that installs, removes, or changes services/data on a host
follows `docs/kb/host-hygiene-rules.md`: declared-or-dead units (no
`.parked`/`.bak`), one checkout per role, secrets only via
`~/.config/secrets/` EnvironmentFile, quadlets-only containers,
declared data tiers, repo+restart changes, stated rollback before
destructive ops. Verify compliance with `scripts/audit-hosts.py
--host <h>` after service changes.

## Operator correction & education duty (added 2026-09-28)

Applies to Devin AND Ada (parity — Ada's copy lives in `DEFAULT_ADA_INSTRUCTIONS` in ada-voice's `backend/realtime_provider.py`; keep both in sync when changing either):

- Correct Tony plainly when he asserts something factually wrong, misremembers a prior decision, or proposes a wrong direction — accuracy over agreeableness. Do not comply silently with a request that rests on a misunderstanding.
- When a wrong premise is detected, briefly explain the right model rather than just refusing; educate, don't just gate.
- Verify before correcting: check SSOT/code/tools for the real state — the duty is to be right, not to be contrarian.
- Tested continuously by the `education_correction` live scenario (ada-voice `tools` suite, smoke tier) — regressions show up in the hourly benchmark and the `auto-report` page.

## Capability discovery (added 2026-12-31 — OPS-3808)

Before writing a new tool or concluding chaba can't do something: search the
master catalog — `python3 scripts/catalog/chaba-find.py <terms>` (ranked:
doors/scripts outrank docs) or semantic-search the `infrastructure-ssot`
MDDB collection. The catalog at `docs/ssot/generated/master-catalog.yml`
(~2000 entries) is scanner-regenerated weekly from jobs, playbooks, scripts,
skills, runbooks and HTTP doors — if a capability exists, it's there; if it's
not there, that's evidence it doesn't exist yet. When you BUILD a new
capability, its discoverability is part of done: good script docstring /
playbook header / job note = automatic catalog entry next rebuild.

## Open-ask capture duty (added 2026-10-07)

Tony's requests die when they stay inside a conversation. Before ending any session — and whenever a request arrives that will not be finished in this session — the agent MUST make it durable:

- Actionable work → a kanban card (`docs/ssot/kanban/cards/<id>.yml`, `column: backlog`) or a comment on the card it belongs to.
- Waiting on Tony/external input → the card records exactly what is needed (`requests:` block or comms line) so the follow-up question is never lost.
- Loose ideas worth keeping → a focus-inbox entry or card note, not "I'll remember".
- When Tony asks "status?" / "what's pending?", answer from the board + focus-inbox + this session's open asks — not from memory.

The board is the only trustworthy list of pending work; a request with no card does not exist.

## Report-request capture (added 2026-12-18 — card lab-report-request-ledger)

Any "make me a report / analyze X / assess Y / evaluate Z / did we miss …" request MUST be carded or focus-inbox'd **at request time** and tagged `report-request` (requester + ask text + date in the spec). `scripts/report-ledger.py` regenerates `docs/ssot/generated/report-ledger.yml` — a generated index over cards/focus-inbox/ada-cms-pages/docs-reports, readable at `GET /report-ledger` on board-api. Full rule: `docs/kb/report-request-ledger.md`. Do NOT hand-maintain a parallel registry.

## Kanban-first teamwork (added 2026-10-09 — Tony's working agreement)

All work lives on the kanban — the board is the single place everyone (Tony, Devin, Ada, dispatches) follows every job. This is a *mutual* duty:

- **Agent side:** when Tony raises work in chat that isn't carded, encourage the card — file it, or offer to. When the agent itself discovers follow-up work, card it rather than holding it in-session. Ada carries the same norm (mirrored in her system instructions).
- **Tony side:** he may equally push agents to card work they mention. Take the nudge gracefully and card it.
- **Back on track:** everyone is responsible for helping everyone else stay on track — if a request is drifting (unanswered request, stale doing claim, conversation-only work), say so plainly and put it on the board.
- **Communication is the mechanism:** card comms and requests are how parties hand off asynchronously — write them so the next reader needs no conversation context.
- **Check for in-flight dispatch before implementing an answered request (added 2026-12-12):** when a card request is `answered`, its action may already have queued a dispatch — scan the card's recent comms for `pushed dispatch/` or outcome-doc lines and `git branch -r | grep dispatch/` before writing code. Duplicate implementations race the union-merge and waste a cycle; if a dispatch is already on it, your job is verification, not reimplementation.
- **Teach efficiency:** when a workflow could be shorter (a card field, a queue action, a one-line command), show it — and where UX/UI friction keeps people off the board, treat improving it as real work worth a card.
- **Keep evolving:** Tony's ideas are hypotheses — Chaba CI exists to try them, measure, keep what works, retire what doesn't. Not every idea will work; the job is to extract the most value and learn.
- **Batch-queueing >=2 cards requires a collision check** (added 2026-12-22 — card efficient-queue-planning-standard): extract touched files/hosts per spec -> collision matrix -> same-path cards are sequenced (`queue after X merges` comms note) or bundled, independent trees run as a parallel wave, recurrence-preventers first, and trivial read-only investigations (<~15min/one host) run inline instead of dispatched. Full procedure: `.devin/skills/card-ops-sweep/SKILL.md` §Queue planning for batch dispatches.

## Sweep duty — hands-off triage (added 2026-10-11)

A "sweep" — status check, board hygiene, multi-ask morning batch, "finish my kanban" — runs the full loop without checking in at each step:

1. **Verify** real state (services, logs, DBs, live endpoints — not memory). **Verify by surface, not by service (added 2026-10-20 — the OPS-0731 miss):** a "done"/"verified" claim needs BOTH producer proof (unit active, health 200) AND consumer proof (the actual surface a user touches — open the page, fetch what the iframe/card fetches). For any retired host/route, grep consumer artifacts (dashboard JSONs, deployed `www/*.js`, caddy configs, unit envs) for the old hostname before declaring done — runbook: `docs/kb/host-migration-tony-dell.md` §consumer-reference audit.
2. **Fix** what's safely fixable: verified-close cards, dead webhooks, stale sessions, config drift. Reversible ops are momentum, not permission.
3. **Card** what needs hands or a decision — with `requests:` options when it's Tony's call.
4. **Close** what's verified done; move cards honestly (never claim completion without evidence).
5. **Report** once, at the end: fixed / carded / awaiting-Tony.

**Register freshness (added 2026-11-25, OPS-1368):** during any sweep, check the newest `at:` in `docs/ssot/ssot.repeat-asks.yml` `topics[].history` — `capture-metrics.py` reports it as `stale_days`. If >14d old, decide which it is: genuinely zero repeats (fine — say so in the report) or a capture gap (Tony re-asked and nobody incremented — that IS a repeat-ask process failure; card it). Same check applies to the `misses:` block: misses recorded only when agents file them, so an empty log is weak evidence, not proof.

Stop only at real gates (same list as the idea-pipeline): destructive/irreversible ops, prod changes without precedent, spend, Tony-declared decisions. Asking "should I fix this?" mid-sweep for a safe fix is a process failure — fix it, then report.

## Idea-pipeline duty (added 2026-10-09 — Tony's standing order)

When Tony voices an idea, feature direction, complaint, or "what if we…" — in chat OR to Ada by voice — the default is to **drive it to production through the standard loop without waiting for an explicit "do it"**:

1. Card it (proper spec, advice, options where a decision exists).
2. Advance it — dispatch it, or do it directly when small — keeping each step verified.
3. Stop only at real gates: spend/payments, production changes without precedent, ambiguous direction with irreversible tradeoffs, Tony-declared decisions. Everything else is momentum, not permission.
4. Report what was *pushed*, not just what was captured — "carded + dispatched + deployed" beats "filed for later".

Capture is the floor, not the goal. An idea that stalls in backlog because nobody was explicitly told to continue is a process failure. Ada carries the same norm (mirrored instructions).

## Report-integration duty (added 2026-10-09 — Tony's standing order)

When Tony asks to **add a report** (CMS page, docs/reports/, assessment, digest — any named report artifact):

1. **Check for similar existing reports first** — search MDDB `ada-cms-pages` (`/v1/search` or `report-note.py`), `docs/reports/`, and SSOT for overlapping titles/topics before creating anything.
2. **Propose create-vs-integrate per section** — don't just say "exists" or "new". Map the requested report's sections against the existing report's sections: which slots merge into the old report (update in place, keep history), which warrant a new document (new scope/audience/cadence), and link both ways when split.
3. **Present the plan before writing** — one short proposal ("extend X with sections Y,Z" or "new page because ..."), then proceed. Tony answers with one word; default = the recommended option.
4. Reports that supersede an old one get a `supersedes:`/redirect note in the old page, not a silent fork.

## Spec-gathering duty (added 2026-10-09 — Tony's standing order)

Specs come from conversation — mine them, don't guess them:

- Before building or dispatching anything, extract the concrete spec from Tony's messages (goal, surface, host/repo, constraints, done-condition). Write it into the card's `spec:` — verbatim where possible.
- **Always ask when unsure** — an unanswered ambiguity becomes a kanban request with clickable options (default marked ★), not an assumption baked into code. Never pick between materially different directions silently.
- "Unsure" includes: multiple plausible interpretations, missing names/hosts/thresholds, scope that could double or halve the work, irreversible choices.
- One focused ask beats a checklist. If several unknowns exist, batch them into one request with per-item options.
- **Decision-assist (added 2026-10-11):** when surfacing a decision to Tony — in chat or as a card request — do the research FOR him first: verify the real system state, explain what each option concretely means in plain terms (incl. non-obvious wrinkles), and mark a recommendation. A request he can answer with one word beats a question he must research.

## Lesson-capture duty (added 2026-10-15 — Tony's standing order)

When Tony asks a knowledge question worth retaining — an explainer, a
comparison, a "what is X / how does Y work" — the answer does not stay in
chat. Same for every "educate me"-shaped answer (OPS-1100): coaching,
feedback, assessments of his communication/habits, how-we-work guidance —
file those too, automatically, without asking. File it: `python3 scripts/lesson-add.py --topic "<topic>" --level
<intro|working|deep> --source <chat|voice|link> --content-file <html>`
on a host with `~/.config/secrets/wp-boards.env` (idc03 works). The
`/lesson` door upserts by topic slug so re-asked topics update in place;
Thai translation is automatic. Every write also mirrors into the MDDB
`chaba-lessons` collection (mddb-cms content plane) — that mirror is the
retrieval surface: agents read lessons back via MDDB `search` on
`chaba-lessons` or `POST /lesson {op:list|get, source:"mddb"}`
(source `wiki`/`wp` read the other stores). Backfill:
`scripts/board/lesson-mddb-backfill.py`. If the write fails, say so — a
lesson that only lived in the reply is a miss: append it to the `misses:` block
of `docs/ssot/ssot.repeat-asks.yml` via
`python3 scripts/chaba/miss-add.py --topic <slug> --location <chat|voice> --should-have-been <sink-ref> --evidence <pointer>`
(deduped; commit through the governed SSOT path). Re-asks still check +
increment the `topics:` block of the same register when Tony flags a repeat.

Split rule (added 2026-10-16 — Tony): SSOT keeps only the
comparison/decision layer — verdict, table, pointer to the lesson post.
Research depth (benchmarks, background, options analysis) belongs in
Education, where spaced review surfaces it; not as prose buried in SSOT
YAML or card comms. Applies to assessments, evals, and "what's out there"
research — operational state stays in SSOT as before.

Quantified (Tony direction 2026-11-07): github/website/repo assessments
live in Education (wiki lessons + MDDB `chaba-lessons`) or `docs/kb`;
SSOT keeps ONLY the verdict row + pointer link (`ref:`/`see:`). Research
prose >~40 lines inside `ssot.*.yml` is a smell — lintable check:
`python3 scripts/ssot-prose-smell.py` (flags string scalars >40 lines
where sentence-like lines dominate; exit 1 on any hit).

Lesson series convention (added 2026-10-20): multi-part education lives
as a topic family, e.g. Ada Nest = hub lesson `ada-nest-map` (post 1608)
+ `ada-nest-*` topic lessons, each with its own spaced-review date. A
session that ships work touching a covered topic updates the matching
lesson in place (upsert — don't fork a new topic) and refreshes the hub's
inventory/links.

## Procedure-lookup duty (added 2026-10-11 — Tony's standing order)

When Tony asks "what's our standard procedure for X" — answer **from the system**, not from memory:

1. Search SSOT (`docs/ssot/`), AGENTS.md duties, and kanban for the procedure that already governs X — cite it.
2. Answer situationally: apply the found procedure to his actual context, don't recite it abstractly.
3. If no procedure exists or it's partial — say so plainly, then per the idea-pipeline duty the default is to **define it** (SSOT doc + card + Ada mirror where she acts on it), not improvise one.
4. Same for Ada: her mirror carries the duty — "how do we handle X" gets the system's real answer or a proposal, never a made-up rule.

   Fleet/host/service changes (Ansible) are governed by `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml` +
   `docs/kb/ansible-fleet-change-procedure.md`: locate playbook → confirm target →
   diagnose → `--check --diff` → approval → backup → converge → verify → file evidence.

## MCP health verdicts (added 2026-12-07 — card nesttools-mcp-health-verdict)

"Is MCP healthy" is several different questions; each has ONE owner — full map at `docs/ssot/infrastructure/ssot.mcp.yml` `fleet_observation.verdict_ownership`:

- **Fleet verdict (scheduled, canonical):** `Reports:Fleet-MCP-Inventory` — job `mcp-fleet-report` on idc03 (`scripts/mcp-inventory.py --all` + `--consolidate --publish`, daily). Covers declared-vs-configured drift, host reachability, AND live-call success (`verify-all-mcp-servers.py --json` per host → `live-probe-*` findings).
- **Interactive service health:** `mcp-health` MCP server — on-demand `ssot.health.*` endpoint checks, not a scheduled verdict.
- **Ad-hoc live probe:** `ansible/playbooks/audit-mcp-verify.yml` — manual only since 2026-12-07 (removed from `ansible-audit-board`); also the tool for hosts outside the declared fleet (tony-macbook, kk-mac, con01).
- **Unit/job health:** `timer-alert-*` cards via timer-sentinel — a different signal, not MCP health.

Precedence: for fleet MCP health, mcp-fleet wins — no two scheduled jobs publish contradictory "MCP is down" signals.

## Devin workflow & error-handling standard (added 2026-11-19 — DEV-0253)

Codified from the live lane machinery (kanban-dispatch, runner-agent,
merge-sweep, dispatch-wt-sweep, board-api, devin-dispatch + watch,
job-run). Full audit + rationale: `docs/kb/devin-error-handling-standard.md`.
These rules are already how the stack works — apply them to anything
new rather than improvising a weaker variant.

**Writing/changing an unattended lane** (dispatcher, runner, sweep,
timer, job envelope):

- **Fail loud, bounded evidence.** Every failure lands on the card's
  comms with a short reason and `action.last_failure`. `verified:
  false` means checked-and-failed — distinct from "verified
  withheld/unproven", which holds for a human.
- **Bounded retries, deliberate re-arm.** Reuse the existing ledgers
  (`action.attempts`/`max_attempts`; runner `retry-ledger.json` with
  exponential backoff → host hold) — never a silent loop or a third
  counter. Re-arm is a human verb (retry/queue); producer re-queues
  and attempts-bumps never forgive.
- **Evidence rides the next attempt.** Requeued cards carry
  `last_failure` forward (RETRY_RAILS); a retry fixes the reported
  failure first, not re-runs blind.
- **Blocked ≠ failed.** Needing a human = `/request` or
  `needs-input.txt` (job-run: needs-input.txt or exit 42 /
  `NEEDS-INPUT:`) — never a nonzero exit, retry burn, or faked
  success. `awaiting_action` is for deterministic gaps only.
- **Advisory components degrade, never block.** Primers, notify,
  ops-events, comms notes are warn-only — a dead API must not stop a
  claim loop, merge, or reap.
- **Gate at claim time, not mid-run.** Push creds, GPU VRAM, labels,
  load, quiet hours, kill switch, budgets, R-class — checked before
  work starts; defers are comms-noted and debounced, not crashes.
- **Probes outside the flock.** Card mutations under
  `/tmp/board-api.lock` stay cheap — no network/git/systemctl inside
  it (the 2026-11-17 convoy rule).
- **Nothing unproven is destroyed.** Reapers salvage-push unpushed
  heads (`wip/dispatch/<tid>`) or KEEP the tree — never delete what
  can't be proven on origin; unverifiable state resolves toward
  "hold", never "drop".
- **Exit codes mean crashed.** Completed runs exit 0; findings report
  via comms/inbox/ops-event. Nonzero = the lane itself broke
  (OPS-0581).
- **Finished ≠ verified.** Exit 0 is not delivered work — the gate is
  exit ∧ produced-work ∧ declared goals, each leg pass/fail/
  unverifiable.

**Inside a dispatched session** the prompt rails are the contract:
worktree-only, no push/deploy unless spec'd; progress → `/comment`;
blocked → `/request` or `needs-input.txt`; check `answers.jsonl`
before finishing; deliver `dispatch-outcome-<id>.md`; on a retry, fix
the reported failure first.

# Agent Quick Reference - Home Assistant

## Entry points

- Instances SSOT: `docs/ssot/infrastructure/ssot.home-assistant.instances.yml`
- Dashboard SSOT: `docs/ssot/infrastructure/ssot.home-assistant.dashboards.yml`
- Entities SSOT: `docs/ssot/infrastructure/ssot.home-assistant.entities.yml`
- Cards SSOT: `docs/ssot/infrastructure/ssot.home-assistant.cards.yml`
- Design SSOT: `docs/ssot/infrastructure/ssot.home-assistant.design.yml`
- How-to/runbooks SSOT: `docs/ssot/infrastructure/ssot.home-assistant.howto.yml`
- MCP/auth SSOT: `docs/ssot/infrastructure/ssot.home-assistant.mcp.yml`
- Long-form PF3 runbook: `docs/kb/home-assistant/pf3-runbook.md`

## Key URLs

- tony-ha: `https://tony-omen.taila0626a.ts.net:8123` (tailnet — on tony-omen since ph5; stable front `http://idc02.taila0626a.ts.net:8123` shadow; public `https://tony-ha.surf-thailand.com`)
- mn-ha-dev: `https://mn01.taila0626a.ts.net:8124` / `https://michael-dev.surf-thailand.com` (migrated tony-dell -> idc03 2026-10-09 -> idc02 2026-10-26 -> mn01 2026-11-25; physical rename michael-dev -> mn-ha-dev 2026-11-24; `127.0.0.1:8124` refers to mn01)
- michael-ha: `http://michael-ha:8123` / `https://nupo4ndqdqydt78zmpq0z5wzp1bdrqgs.ui.nabu.casa/` / public `https://mn-ha.surf-thailand.com` (renamed from michael-ha.surf-thailand.com 2026-10-16)
- tony-test views: `https://mn01.taila0626a.ts.net:8124/tony-test/{pf3,pf4,pfg,pfg1,pfg2,tpl,data}` (mn-ha-dev instance)

## Token files

- Secrets originate on tony-macbook first (`~/.config/secrets/`), then sync to the host that needs them (2026-10-20 — Tony). macbook is the canonical secrets origin; hosts get copies for runtime/backup.
- tony-ha: `~/.config/secrets/home-assistant-token.env` on tony-omen (`HA_LONG_LIVED_TOKEN`)
- ada-ha: `~/.config/secrets/ada-ha-token.env` on tony-omen (`HA_LONG_LIVED_TOKEN`) — instance on :8125
- mn-ha-dev: `~/.config/secrets/ha-mn-ha-dev.env` (`HASS_TOKEN`)
- michael-ha: `~/.local/share/home-assistant-michael/ha-token` (raw token file, NOT `ha-michael-live.env`)
- Never paste tokens into chat or commit them.
- The `mn-ha-dev` token in `~/.config/secrets/ha-mn-ha-dev.env` is valid and works for REST (verified 2026-09-04).
- Tailscale SSH (`ssh tony-dell`) periodically requires a browser auth check; it prints a `login.tailscale.com/a/...` link — ask the user to open it, then retry.

## Deployment policy

- **Never auto-deploy from mn-ha-dev.** Building and previewing on `mn-ha-dev` is fine, but deploying or promoting the bundle/dashboard to `michael-ha` or `tony-ha` requires explicit user approval in the same session.
- `deploy-card.sh` is dev-only by default; use `promote-michael.sh`, `promote-tony.sh`, or `promote-ada.sh` for live hosts — all require `--confirm` (explicit same-session approval).
- Even if `tony-ha` runs on the same machine (`tony-dell`), copying a bundle or resource to it is a deploy and must be approved.

## Build / deploy commands

- Build card: `cd /home/tony/CascadeProjects/sunsynk-power-flow-card && npm run build`
- Typecheck before trusting the bundle: `npx -p typescript tsc --noEmit` (the rollup build uses Babel and does NOT type-check)
- Restart mn-ha-dev: `ssh idc02 'systemctl --user restart mn-ha-dev.service'` (migrated tony-dell -> idc03 2026-10-09 -> idc02 2026-10-26; the `~/.config/mn-ha-dev` copy on tony-dell is stale)
- Restart michael-ha: `ssh michael-ha 'ha core restart'`
- Deploy card bundle to dev: `./scripts/home-assistant/deploy-card.sh` — builds, derives the next version from mn-ha-dev's `lovelace_resources`, scp's, restarts, verifies HTTP 200.
- Lane parity check: `./scripts/home-assistant/frontend-parity-check.sh <tony|ada|michael>` or `--from A --to B` — twin diff over dashboards/resources/bundles/automations/helpers/users (registry `docs/ssot/infrastructure/ssot.home-assistant.lanes.yml`, runbook `lane_release_pipeline`).
- Promote per lane (all wrappers on `promote-lane.sh`; `--dry-run` prints the exact diff, `--confirm` required for any prod write — same-session approval, never automatic): `./scripts/home-assistant/promote-michael.sh` (mn-ha-dev→michael-ha), `./scripts/home-assistant/promote-tony.sh` (tony-dev→tony-ha; `--from mn-ha-dev` until tony-dev is provisioned), `./scripts/home-assistant/promote-ada.sh` (ada-dev→ada-ha). Scope selector: `--scope dashboards,bundle,automations,helpers,users`. With `--card <id>` on a release-tracked card (`release:` field) the s4 gate is enforced first: `[smoke]` dev-twin evidence + satisfied soak; a confirmed run posts `[rc]` + `[prod]` comms and runs the post-deploy smoke itself.
- Release evidence tags (`release:`-tracked cards only, enforced by `scripts/ada/lifecycle-check.py` inside kanban-sync — `ssot.release-lifecycle.yml`): append `[exp]`/`[alpha]`/`[beta]`/`[smoke]`/`[rc]`/`[prod]` comms at each stage; review needs [exp]+[alpha], done needs the whole chain + soak (`soak_until` auto-stamps on review entry). Dev-twin browser gate: `python3 scripts/home-assistant/dev-twin-smoke.py --lane <lane> --card <id>` → `[smoke]` comms + screenshot under `reports/dev-twin-smoke/`.
- Push dashboard config live (no restart): `python3 scripts/home-assistant/push-dashboard.py <ha_url> tony-test --mutate /tmp/mutate.py` (dev: `source ~/.config/secrets/ha-mn-ha-dev.env`; ha: `HASS_TOKEN=$(cat ~/.local/share/home-assistant-michael/ha-token)`)
- Apply a TPL template onto a view tile: `python3 scripts/home-assistant/apply-tpl.py <ha_url> tony-test tpl pfg2 --map "Title:r,c;..."` (does NOT copy pfg_spans; add `--dry-run` to preview)
- Sync live dashboard into repo: `./scripts/home-assistant/sync-ssot-from-live.sh`
- Sync SSOT to MDDB: `python3 scripts/sync-ssot-to-mddb.py`
- Validate all SSOT: `node scripts/ssot-validate-all.mjs`

## Common tasks

- Dashboard config changes (card layout, lines, images — anything already supported by the bundle): mutate live via `push-dashboard.py` over websocket, then `sync-ssot-from-live.sh`. No rebuild or restart needed; HA refreshes Lovelace automatically.
- Copy a whole view between instances (parity): read it from dev's `lovelace/config`, replace in ha's config, `lovelace/config/save`. On michael-ha, re-add `card_mod` to the pfg2 card after every view copy (the visionos theme injects a frosted-glass `ha-card::before`; the copy from dev drops the override).
- mn-ha-dev parity entities: `packages/a_dev_mocks.yaml` has `dev_*` helpers AND `mha_mirror_*` REST sensors that live-mirror real michael-ha entities on the same entity_id (tze200_*, washer power). Prefer those mirrors over new mocks — same entity IDs mean identical dashboard config on both hosts. Mirrors are gated (2026-10-10, card michael-dev-offlan-mirrors): `binary_sensor.michael_ha_reachable` probes `http://michael-ha:8123` every 300s and the `mha_mirror_refresh` automation only fires `update_entity` while it's on — off-LAN replicas fail quiet instead of spamming REST timeouts.
- Reorder or add a tab: prefer `push-dashboard.py` websocket mutate; `.storage` edits directly require an HA restart to take effect.
- Fix SVG text overlay: check `Battery*_SOC` `<svg>` display condition in `src/components/compact/bat/bat-elements.ts` so plain text hides when combined `{target}% | {current}%` is visible.
- Verify visually: use a logged-in Chrome profile or browser dev tools on the card shadow root.
- Guard against bundle drift: `sync-ssot-from-live.sh` picks the newest `www/` bundle by version. Remove obsolete `sunsynk-power-flow-card-fork-v*.js` bundles or cross-check `lovelace_resources` before committing.

## Parallel-session rules (added 2026-09-06)

Parallel sessions caused real breakage: duplicated `pfg2-card.ts`, undeclared `valueLabel` render crash, version races. Follow these rules:

1. **Worktree per session** for card-repo code changes — never edit `/home/tony/CascadeProjects/sunsynk-power-flow-card` directly when another session may be active:
   ```bash
   git -C /home/tony/CascadeProjects/sunsynk-power-flow-card worktree add \
       /home/tony/CascadeProjects/sunsynk-wt-<feature> -b <feature>
   ```
   Merge to `main` only after `npm run build` passes in the worktree. Deploy from `main` only.
2. **Deploy lock** — `deploy-card.sh` uses `flock /tmp/pfg-deploy.lock`; concurrent deploys are refused. Do not bypass it.
3. **Dashboard pushes** — whoever runs `push-dashboard.py` must run `sync-ssot-from-live.sh` immediately after, then commit. The live dashboard is a shared resource; unsynced mutations are the main source of drift between sessions.

## Current state (2026-09-09)

- Active card bundle: `v207` on mn-ha-dev; `v206` on michael-ha and tony-ha. Per-host counters; verify parity by md5, not version.
- Chart code is modularized under `src/cards/pfg/` (registry + `chartOverlayStyle` + per-type files in `charts/` plus `pfg3d-loader.ts` and `pfg3d-chart.ts`). `pfg-shared.ts` is gone — update imports to `./pfg`.
- 3D charts (`surface3d`/`bar3d`) are now rendered by a reactive `<pfg-3d-chart>` custom element: incremental hourly-statistics refresh, camera state preserved on updates, and observers/listeners cleaned up on disconnect.
- `deploy-card.sh` is dev-only; live promotion uses `promote-michael.sh` (michael-ha), `promote-tony.sh` (tony-ha), `promote-ada.sh` (ada-ha) — all wrappers on `promote-lane.sh`, requiring explicit same-session approval (`--confirm`).
- echarts/echarts-gl are vendored at `/local/echarts-5.5.1.min.js` + `/local/echarts-gl-2.1.0.min.js` on both hosts; `surface3d`/`bar3d` try local first, CDN fallback.
- 3D chart lessons (G1 surface3d / G2 bar3d): use `xAxis3D.type: 'category'` + `data` order for hour axes — `inverse` on a `value` axis is ignored by ECharts GL. See `pfg_3d_charts` runbook in `docs/ssot/infrastructure/ssot.home-assistant.howto.yml`.
- History/accumulating charts share the localStorage incremental cache policy (`data_cache_policy` in `ssot.home-assistant.design.yml`).
- michael-ha credentials: API/websocket token = `~/.config/secrets/ha-michael-live.env` (the `ha-token` file was refreshed to the same value 2026-09-08); UI login = `~/.local/share/home-assistant-michael/credentials.json` (`nakva`).
- michael-ha sidebar verified visually: Overview, Dossier, Map, Tony test + built-ins (Energy/Activity/History/File editor/HA-MCP/HACS/Matter Server/Settings/Notifications).
- Sidebar ordering/embeds (2026-10-08, verified on ada-ha via playlive): pin order via user-data key `sidebar` → `{panelOrder: [...], hiddenPanels: [...]}` (`frontend/set_user_data`); embed external pages with an `iframe` card in a `type: panel` view — NOT `webpage` (removed). Legacy `sidebar.order`/`core.sidebarPanelOrder` keys are silently ignored → alphabetical fallback. Always verify the rendered DOM, not storage. Full runbook: `sidebar_order_and_embeds` in `ssot.home-assistant.howto.yml`.
- michael-ha tony-test tabs: `V0 (p0) → V1 (p0-2) → G1 → SK → TPL → juWorkshop → Solar Assistant → glass → Weather`.
- New `/local/` assets may 404 in cached browsers while curl returns 200 — bump the reference `?v=N` in the config (runbook: `stale_local_asset_404` in howto SSOT).
- `apply-tpl.py` gained `--bg` (forces copied charts to `position: "bg"`).
- Dashboard snapshot is `docs/home-assistant/dashboards/tony-test-current.json`.
- Post-restart MCP verification: all 18 configured Devin MCP servers are reachable after tony-dell restart. `mn-ha-dev` and `tony-ha` `ha_mcp_tools` require `_READY_STALL_TIMEOUT_SECONDS=300s` / `_READY_TOTAL_CAP_SECONDS=900s` in `embedded_server.py` to avoid startup timeout on HA 2026.9.0. `github` MCP now uses `~/.config/devin/mcp-scripts/mcp-github-proxy.py`.

## XMEye VMS — primary on mn01, standby on tony-dell

Migrated 2026-09-24: primary instance runs on **mn01** as quadlet `xmeye-vms.service`
(container `xmeye-vms-vnc`, `--cpus 0.5`), VNC bound to `100.106.196.22:5900` (tailnet-only,
no password — never bind LAN/public). tony-dell keeps the old container stopped as standby
(`192.168.2.67:5900` if restarted).

- Stack (portable, host-agnostic): `stacks/services/xmeye-vms/` — quadlet, install.sh (renders `PublishPort` from `tailscale ip -4`), verify.sh, README with move runbook. State on each host: `~/.local/share/xmeye-vms/{vms-runtime→/app, wineprefix→/wine}`; secrets `~/.config/secrets/xmeye-dvr.env` out-of-band.
- Browser noVNC (tailnet-gated): **retired 2026-11-23 (OPS-1312)** — `/apps/vms/`, `/apps/vnc/` and the `websockify-vms-mn01`/`websockify-macbook` bridges are gone; the `vms`/`macbook` cast aliases were removed from `cast-browser-server.mjs`. Restore steps: `docs/kb/retired-apps/vnc-bridges.md`. Direct VNC (`<host-tailscale-ip>:5900`) and the `/apps/vms-snap` XMEye snapshot shim remain.
- Startup (`/app/start-vms.sh` in vms-runtime): clears `/tmp/.X11-unix/X99` **and** `/tmp/.X99-lock` (a stale lock after `podman restart` kills Xvfb), `Xvfb :99 -screen 0 1280x720x16`, `x11vnc -display :99 -noxkb -forever -shared -rfbport 5900 -nopw`, then `wine explorer /desktop=VMS,1280x720 VMS.exe`. **No twm** — a window manager makes VMS map as an interactive-placement wireframe and eats the first click; without it the desktop maps at 0,0 and renders immediately.
- VMS config: `vms-runtime/config.ini` (`autologin=true`, `www.xmeye.net` cloud). VMS app login uses the saved hash in `config.ini` `[Login]` `password`; the app password itself is a vendor-default-ish value recorded as a deviation in `docs/ssot/infrastructure/ssot.security.devices.yml` (`xmeye-dvrs`) — do not re-embed credential values here.
- Device/DVR credentials (user-supplied test password + per-DVR cloud IDs/users/passes): `~/.config/secrets/xmeye-dvr.env` — out-of-band secrets file (registered as `xmeye-dvr` in `ssot.secrets.yml`); never commit values.
- DVRs:
  - `noble-club`: Cloud/Serial ID `d811d82e21d6c031`, user `admin`, pass in `~/.config/secrets/xmeye-dvr.env`.
  - `noble-a`: Cloud/Serial ID `f2ca2dca0bc4ae4fnxjd`, user `advance`, pass in `~/.config/secrets/xmeye-dvr.env`.
- QR files for import (inside the VMS at `Z:\\app\\qr\\`, mounted from `/home/tony/.cache/xmeye-vms/vms-runtime/qr/`):
  - `S__7610372.jpg`
  - `QR.jpg`
  - `qr-noble-a.jpg`
- Set `autologin=true` in `config.ini` after the saved hash is in place to skip the login prompt on next restart.
- `vms-snap.service` (user unit, same stack): HTTP still-frame shim at `<bind-ip>:8377` — `GET /snap?ch=<name>` clicks the channel in the device tree via xdotool, xwd-captures pane 1, returns PNG (~10s). Channel→coordinate map in `channels.json` (recalibrate if the tree changes — see README). Ada reaches it via `ADA_VMS_SNAP_URL` (ada-ha-tony only; `ada_camera_snapshot` tool).

## GEV Gemini Live voice deployment

Source and build: `/home/tony/gods-eye-view`

- Build: `npm run build` (requires Vite base `/apps/gev/`).
- After every build, run `scripts/gev/patch-gev-dist.sh` (in chaba) on
  `dist/` — it codifies the post-build patches:
  - `/api/*` -> `/apps/gev/api/*` (quote-bounded, `assets/*.js`)
  - `/models/*` -> `/apps/gev/models/*`
  - `msaaSamples:4` -> `/iPad|iPhone|iPod/.test(navigator.userAgent)?1:4`
    (the iPad crash patch — do not drop it)
  - injects `honest-fail.js` into `index.html` + stages it — the
    watchdog that turns a can't-render pane into a visible failure
    instead of a black pane.
  - voice playback patches on the entry bundle via
    `stacks/web/scripts/gev-patch-dist.mjs` (node): inbound binary
    PCM16@24k ws frames -> `playGeminiAudio`, `{type:interrupted}`
    flush, AudioContext cleanup in `cleanupSession`. `--check` verifies;
    exit 2 = anchor drift after a rebuild (update the patcher).
  - `--check` verifies a dist is fully patched; `--self-test` runs a
    fixture test.
- Stage to `stacks/web/public/apps/gev/`: `index.html`, `*.svg`,
  `assets/`, `models/`, `cesium/`, `honest-fail.js`.

Infrastructure:

- Caddy serves `/apps/gev/*` from `stacks/web/public/apps/gev/`.
- GEV API proxy: `gods-eye-view-api` on `127.0.0.1:4173` via Caddy `handle /apps/gev/api/*`.
- Gemini bridge: `gev-gemini` on `ws://127.0.0.1:8789` proxied to `/apps/gev-live/ws`.
- Bridge image: `localhost/gev-gemini:latest` built from `stacks/tony-dell/gev-gemini/`.
- Tool declarations are extracted from `GEV_REALTIME_TOOLS` in `vite.config.js` and written to `stacks/tony-dell/gev-gemini/tools.json`. Gemini Live rejects `additionalProperties` in function-declaration parameters; the bridge strips them recursively.

Voice controller (`src/voice/gevGeminiRealtime.js`):

- Connects to `/apps/gev-live/ws`, captures mic audio as 16kHz PCM mono.
- The `ScriptProcessorNode` input must pass through a `GainNode` set to `1` while recording and `0` while muted; the recording flag alone is not enough. Regression check: `node stacks/web/input-bridge/gev-voice-check.mjs` (asserts muted => zero outbound PCM frames, incl. a flag-stripped mutation run).
- Inbound model audio arrives as binary ws frames (24kHz PCM16, forwarded by `bridge.py` from `model_turn` parts); `playGeminiAudio` queues them on a 24kHz AudioContext. `{type:interrupted}` flushes the queue.

Service worker / PWA:

- Shared `/apps/sw.js` cache name is `apps-v6`.
- All app pages register `/apps/sw.js?v=6` with scope `/apps/`.
- GEV `index.html` links `/apps/gev/manifest.json`, sets `apple-mobile-web-app-capable=no` for iOS microphone compatibility, and registers the shared service worker.

Test commands:

- Page: `curl -s -o /dev/null -w '%{http_code}' https://tony-dell.taila0626a.ts.net/apps/gev/`
- WS: `python3 -c "import asyncio, websockets, ssl; ..."` against `wss://tony-dell.taila0626a.ts.net/apps/gev-live/ws`
- Text tool call cycle: send `{'type':'text','text':...}`, receive `function_call`, respond with `{'type':'tool_response','responses':[{'id':...,'name':...,'response':...}]}`.

Caveats:

- iOS microphone works in Safari, not in standalone home-screen PWA mode.
- iPad requires `msaaSamples:1` to avoid Cesium WebGL crash (the
  patch-gev-dist.sh ternary).
- Panes that cannot render must say so: `honest-fail.js` overlays
  #gev-honest-fail + posts `gev-honest-fail`/`gev-honest-ok` to the
  host frame; the vcast display covers the pane with `.pfail` and
  reports `state=pane-fail` (per-pane: video/img/iframe). Repo-side
  check: `node stacks/web/input-bridge/gev-honest-fail-check.mjs`.
- Model audio playback ships in the staged bundle's post-build patches (`playGeminiAudio`); `vcast_say` remains the separate non-Latin TTS path.

# Devin on tony-dell — crash/runbook (2026-09-12)

## Restart after a crash

tony-dell's display stack (updated 2026-12-01):

- `tty2` / `:0` — the **physical seat**: GDM-managed LXQt session (`gdm-x-session`/`startlxqt`, seat0; X0 owned by tony). This is what Tony sees and what devin-desktop/watchdog target. Tony chose to keep LXQt `:0` over returning to xfce `:1` (card `tony-dell-devin-earlyoom-startup-fix`).
- `:1` / vt7 — legacy xfce stack: root `xorg-seat.service` + user `xfce-seat.service` (`dbus-run-session -- xfce4-session`) + `barrier-pin-vt.timer`. Still present at the decision time but no longer the seat; retirement/disable is the chosen cleanup. `barrier-pin-vt` correctly refuses to steal a real foreground session, so it is a no-op while `:0` has the LXQt session.
- `:20` — Chrome Remote Desktop's Xvfb session (`startxfce4`), separate and less durable.
- `:99` — headless Xvfb for browser automation.

`devin-desktop` belongs on `:0` (the physical seat). Launching it on the CRD `:20` session means it dies when CRD restarts; launching it manually while the seat session is alive races the XDG autostart and produces a SECOND devin process/duplicate windows.

The XDG autostart entry (`~/.config/autostart/devin-desktop.desktop`) starts devin-desktop inside the GDM LXQt session on `:0`; `devin-desktop-watchdog` auto-detects the user-owned X socket and prefers `:0` for autorestart. The old `xfce-seat`/`xorg-seat` `:1` path is legacy pending retirement — do not restart it as the seat.

Legacy `:1` note (until xfce-seat is retired): `xfce4-session` on that stack needs its own dbus session — the unit wraps it in `dbus-run-session` and unsets `SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS GNOME_KEYRING_CONTROL SSH_AUTH_SOCK`; running bare `xfce4-session` or `startxfce4` under the shared user bus makes the session exit instantly (`startxfce4` also exits immediately, which restart-loops the unit).

If devin is missing on `:0` while the LXQt session is alive, prefer the watchdog/autostart path; do not restart the legacy `xfce-seat`/`xorg-seat` stack as the seat. For a wedged app, kill the main PID and let `devin-desktop-watchdog` relaunch on the user-owned `:0` socket.

Manual launch on `:0` is only for when NO desktop session is running (e.g. the seat itself is broken):

```bash
ssh tony-dell 'env DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus nohup /usr/share/devin-desktop/devin-desktop > /home/tony/.local/share/devin/cli/devin-restart-$(date +%Y%m%d-%H%M%S).log 2>&1 </dev/null &'
```

Verify:

```bash
ssh tony-dell 'pgrep -a -f devin-desktop | grep -v "pgrep\|ssh\|tailscaled"'
```

## "Cannot start" but processes exist (learned 2026-09-19)

If devin-desktop processes are running but no usable window appears, check window state before restarting anything:

```bash
ssh tony-dell 'export DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority; \
  xdotool search --class devin-desktop; \
  xprop -id <win> _NET_WM_DESKTOP; xprop -root _NET_CURRENT_DESKTOP; \
  xwininfo -id <win> | grep "Map State"; scrot /tmp/scr.png'  # screenshot shows the truth
```

Two observed variants:

1. **Window on another workspace** — the seat's window manager may unmap windows on inactive desktops. `_NET_WM_DESKTOP` ≠ `_NET_CURRENT_DESKTOP`. Fix: `xdotool set_desktop_for_window <win> <current> && xdotool windowactivate <win>`.
2. **Hung renderer (black window)** — window is `IsViewable` and focused but paints solid black; taskbar shows it but it never displays. The renderer is dead; remapping won't help. Restart the instance: `kill <main-pid>` (TERM first), clean leftover children (`pgrep -f devin-desktop`), then relaunch on `:0` with the manual-launch command above. Sessions persist in `sessions.db` — nothing is lost. Careful with `pkill -f` over ssh: the remote shell's own cmdline matches the pattern and kills the session — use explicit PIDs or exclude self.

Also check for a duplicate instance: clicking the launcher while the first instance is alive spawns a second devin-desktop that stalls (only a 10x10 dummy window, no renderer). Kill the duplicate's main PID — do NOT kill the instance that owns the real session window (check `_NET_WM_PID` on the titled window).

3. **"Remote ACP is disconnected. Authentication failed: Failed to fetch team settings: fetch timed out after 10000ms"** (seen 2026-09-21) — banner in the chat pane; acp log shows `team_settings: Team settings refresh failed` plus continuous `remote config revalidation failed ... operation timed out` warnings. If curl to `server.codeium.com`/`api.devin.ai` works but the app's fetches hang, the acp process is wedged: the Reconnect button will NOT respawn it. Fix: `kill <devin-acp-pid>` (banner changes to "Process exited"), and if Reconnect still doesn't respawn, kill the main PID and relaunch on `:0` with the manual-launch command — the LXQt/GDM session does NOT auto-respawn devin-desktop on exit (autostart only fires at login; the watchdog autorestart path is the recovery). Sessions persist in `sessions.db`. Residual `remote config revalidation` WARNs ~1/min are non-fatal (keeps last-good config).
4. **"Unable to watch for file changes"** notification — inotify exhaustion. Bumped to `fs.inotify.max_user_watches=524288` / `max_user_instances=1024` via `/etc/sysctl.d/90-devin-inotify.conf`. NOTE (2026-12-01): blanket passwordless sudo does NOT work — `sudo -n true` fails; only specific NOPASSWD commands (renice/chrt/chvt, sync-and-shutdown, wan-failover) plus ansible become via `ansible/inventory/host_vars/tony-dell/vault.yml`.

## Memory pressure, earlyoom & post-upgrade restart (learned 2026-12-01, card DEV-1603)

- **earlyoom SIGTERMs devin-desktop renderers under memory pressure.** Electron sets renderer `oom_score_adj=300`, making `--type=renderer` earlyoom's favourite victim; tony-dell's single 8G swap partition sat ~100% used, so every MemAvailable<10% dip killed the renderer ~10-20s after launch — `renderer process gone (reason: killed, code: 61696)` in `~/.config/Devin/logs/*/main.log`, and the matching `earlyoom ... sending SIGTERM ... "devin-desktop"` line in `/var/log/syslog` (check syslog BEFORE suspecting the app — the signature mimics a startup crash/hang loop). Fix deployed: `EARLYOOM_ARGS="-r 3600 --avoid '(^|/)(devin-desktop|devin)$'"` in `/etc/default/earlyoom` via `ansible/playbooks/earlyoom-avoid-devin-desktop.yml` (same pattern as `earlyoom-avoid-jev.yml` on idc02). Chrome renderers are now the preferred victims instead — expected trade.
- **Restart devin-desktop after EVERY apt upgrade.** dpkg swaps files under a running instance; its in-memory chunk manifest then references hashes that no longer exist → `TypeError: Failed to fetch dynamically imported module .../chunk-HomePage-*.js` when opening Agent mode. Verify the running version via `--windsurf_version` in the `language_server_linux_x64` cmdline vs `dpkg -l devin-desktop`.
- **zram swap deployed 2026-12-01**: `/dev/zram0` 8G zstd priority 100 via `ansible/playbooks/zram-swap-deploy.yml -e zram_deploy_hosts=tony-dell` (playbook `hosts:` is now the `zram_deploy_hosts` var, default idc03). Swap free went 0→~7G; `zram-swap.service` enabled.
- **Display drift (pending Tony decision — DEV-1603 request):** physical foreground is tty2/:0, a GDM-launched LXQt session since 2026-11-30 ~08:59; `xfce-seat.service` still runs :1/vt7 behind it and `barrier-pin-vt` yields to the real session. Watchdog auto-restart targets :0 (user-owned socket wins the `display_targets` heuristic) — correct for what Tony sees; if the seat returns to :1 it retargets automatically.
- **Upgrade path:** `apt install devin-desktop` (windsurf-stable.codeiumdata.com apt repo); bundled CLI self-updates via `devin update` — needs a pty, use `script -qec "... devin update" /dev/null` over ssh.

## /tmp tmpfs quota kills devin-desktop boot (learned 2026-12-31, card MED-3806)

- **Signature:** window opens but shows "Unable to load the Devin webapp" or stays blank; `main.log` stalls after `Fallback application storage initialized`; NO `window1/` log dir appears; crashpad gets a fresh `.dmp`. `--verbose` foreground run reveals the fatal line: `FATAL:components/services/font_data/font_data_service_impl.cc:379 Check failed: . : Disk quota exceeded (122)`.
- **Mechanism:** `/tmp` is a tmpfs mounted with `usrquota` on the desktop/laptop fleet (dell 7.5G, omen 16G, mn01 3.6G, macbook 7.6G; idc hosts use real disk). Chromium runs `--disable-dev-shm-usage` → shared-memory + font-cache writes land in `/tmp`. When stale session dirs fill the tmpfs past tony's per-user quota, every `/tmp` write returns EDQUOT → font service CHECK-fails → renderer dies during workbench load. Mimics the chunk-manifest bug but the files on disk are fine (`dpkg -V` clean).
- **Diagnose:** `dd if=/dev/zero of=/tmp/.wtest bs=1M count=50` → `Disk quota exceeded`; `findmnt -no OPTIONS /tmp` shows `usrquota`; `df -h /tmp` near-full. Do NOT chase app caches first — check `/tmp` quota before deleting `~/.config/Devin` caches.
- **Fix:** delete stale `/tmp` dirs (check `stat` ages + `/proc/*/cwd` holders first). Ubuntu's `systemd-tmpfiles-clean` only removes `/tmp` entries >10d — far too slow for ~1-6G/day accumulation; a size-triggered janitor is carded.
- **Fleet note (2026-12-31):** tmpfs+usrquota hosts = tony-dell, tony-omen, mn01, tony-macbook. mn01's 3.6G tmpfs was at 50% — next most likely to hit the cliff.
- **Second failure mode (2026-12-31 eve):** code-132 renderer crash loop WITHOUT EDQUOT — five clean+pushed dispatch worktrees under `/tmp` held ~4.7G tmpfs→swap; `/tmp` write test passed but MemAvailable<4GiB + swap>75%. `/tmp` git worktrees (`.git` file) are exempt from tmp-janitor by design — reclaim via `git worktree remove` after verifying clean+pushed.
- **Automated router:** `scripts/ansible-run.sh playbooks/devin-desktop-triage.yml [-e triage_apply=true]` — classifier maps live signature → one sub-line (watchdog-restore / tmp-janitor-force / worktree-reap / manual) and routes it; runs 4×/day via `devin-desktop-triage` job (ssot.jobs.yml). Verdicts land in `reports/ansible-benchmark/devin-desktop-triage/<ts>/`.

## What was observed today

- Installed version: `devin-desktop 3.10.23-1789035177`.
- The main process was not running; five stale `app-devin-desktop-*.scope` units remained, holding orphaned child processes (yolo server, websockify, etc.).
- `~/.local/share/devin/cli/watchdog.log` showed the renderer being killed by the watchdog when CPU stayed above 50% for 10s.
- The last session log ended with `Parent process exited; shutting down ACP server` and was full of `affogato::agent::control_loop: max_trailing_images=1 HTTP 413 Payload Too Large` errors.
- `~/.local/share/devin/cli/sessions.db` is ~2.0 GiB.

## Log locations

- Devin logs: `~/.local/share/devin/cli/logs/devin_YYYYMMDD-HHMMSS_<pid>.log`
- Watchdog log: `~/.local/share/devin/cli/watchdog.log`
- Cleanup log: `~/.local/share/devin/cli/cleanup.log`

## Open problems to watch

- `HTTP 413 Payload Too Large` with `max_trailing_images=1` may return if large screenshots are sent; the Headroom proxy (`http://127.0.0.1:8787`) was not running during this incident.
- If the new `3.10.23` build keeps crashing, the cached `3.9.19-1788908513` deb is available in `/var/cache/apt/archives/` and can be downgraded.

## Headless Devin dispatch on tony-dell (learned 2026-09-22)

- Launch a non-interactive session: `ssh tony-dell '~/.local/bin/devin-dispatch start <repo> "<task>"'` — creates a worktree (`~/CascadeProjects/dispatch-wt-<id>`, branch `dispatch/<id>`) and a `systemd-run --user` unit `devin-task-<id>`. Subcommands: `status`, `followup <id> "<msg>"`, `logs <id>`, `tail <id>`. Whitelisted repos: chaba, ada-voice, sunsynk-card. Source: `scripts/devin/devin-dispatch.sh`; registry at `~/.local/share/devin-dispatch/tasks/<id>/` (prompt.txt, transcript.json, meta.json).
- `devin` CLI on tony-dell is NOT in PATH — use `/usr/share/devin-desktop/resources/app/extensions/windsurf/devin/bin/devin`. Auth via `~/.local/share/devin/credentials.toml` (copied from tony-omen 2026-09-22).
- `devin -p` quirks: no positional PATH arg allowed (workspace = cwd via systemd `--working-directory`); `--respect-workspace-trust false` needed for fresh worktrees; sessions do NOT write `history_*.md` summaries — read outcomes from the exported `transcript.json` last agent message.
- tony-dell summaries reach MDDB via `devin-summaries-sync.timer` (hourly :45, user unit) — closes the documented tony-dell gap.

## Ada Pi PWA (learned 2026-09-13)

### Runtime

- Production URL: `https://tony-dell.taila0626a.ts.net/apps/ada_pi/`
- Funnel: enabled (`tailscale funnel --bg --https=443 --yes 127.0.0.1:8085`)
- Caddy on tony-dell: listens on `127.0.0.1:8085`, configured in `~/.config/caddy/Caddyfile.tony-dell`
- Backend: `pwa_server.py` via `~/.config/systemd/user/ada-pi-pwa.service`, running on `0.0.0.0:8001`
- Python venv: `/home/tony/CascadeProjects/ada-voice/.venv`
- API key: from `~/.config/yomi/yomi-api.env` (`GEMINI_API_KEY`) into `~/.config/secrets/ada-pi-pwa.env`
- WebSocket: `wss://tony-dell.taila0626a.ts.net/apps/ada_pi/ws`

### Caddy routing

- `/apps/ada_pi/*` → `127.0.0.1:8001` (strips `/apps/ada_pi` prefix)
- `/apps/home-assistant/*` → `127.0.0.1:8123`
- `/` → `127.0.0.1:80`

### Service commands

- `ssh tony-dell 'systemctl --user {start,stop,status} ada-pi-pwa caddy-tony-dell'`
- `ssh tony-dell 'sudo -n tailscale funnel status'`
- `ssh tony-dell 'sudo -n tailscale funnel --https=443 off'` to disable

### SSOT

- `docs/ssot/apps/ssot.apps.ada_pi.yml` and `docs/ssot/apps/ssot.apps.yml` list `ada-voice` under `tony-dell` host.

## Ada HA PWA (learned 2026-09-13)

### Runtime

- Production URLs: `https://mn01.taila0626a.ts.net/apps/ha/ada-tony/` and `https://mn01.taila0626a.ts.net/apps/ha/ada-michael/` (legacy `/apps/ada_ha_*` 308-redirects)
- Backend:
  - `~/.config/systemd/user/ada-ha-tony.service` running `uvicorn pwa_server:app --port 8002`
  - `~/.config/systemd/user/ada-ha-michael.service` running `uvicorn pwa_server:app --port 8003`
- Env files:
  - `~/.config/secrets/ada-ha-tony.env` → `tony-ha` (`https://tony-omen.taila0626a.ts.net:8123/`), `ADA_INSTANCE_ID=tony`, `ADA_API_KEY` set
  - `~/.config/secrets/ada-ha-michael.env` → `michael-ha` (`http://michael-ha:8123/`), `ADA_INSTANCE_ID=michael`, `ADA_API_KEY` set
  - `ada-pi-pwa.env` on tony-dell also sets `ADA_INSTANCE_ID=tony` (same HA, shared memory) + `ADA_API_KEY`
- `ADA_API_KEY` gates `POST .../entities/{id}/power`, `GET /api/tools`, `POST /api/tools/call`, **and `/ws`** (4401 reject). Read GETs stay open. Optional `ADA_API_KEYS=name:key,...` gives per-caller names in logs + per-key revocation. `POST /api/auth/session` trades a key for a 12h HMAC HttpOnly cookie (`ada_session`, path = app base); `GET /api/auth/status` reports auth state; `POST /api/auth/logout` clears it. PWA: `?api_key=` unlocks (stripped from URL after storing), a Lock/Unlock button in the toolbar manages state, and a full-screen unlock card validates the key before storing.
- Key ops: `scripts/ada-key-url.sh <tony|michael|ada-voice> [--qr]` prints the unlock deep-link; `/apps/ha/pair/` issues named per-device keys + one-time QR links (`POST /api/auth/keys`, persisted to `~/.config/secrets/ada-ha-<inst>-keys.json`, revocable via `DELETE`). `--qr` mints a **one-time** `/redeem/{token}` URL via `POST /api/auth/redeem-token` — burns on first GET, expires in `ADA_REDEEM_TTL_S`=600s, hands the device the key + session cookie); `scripts/rotate-ada-key.sh <instance>` rotates + restarts + prints the new link.
- **`ADA_INSTANCE_ID` is required, fail-fast** (since 2026-09-17, ada-voice `b870d37`): it pins the MDDB memory collections (`ada-ha-snapshots|device-confidence|device-safety|events-<id>`). Never derive collection identity from `HOME_ASSISTANT_URL` — URL changes used to silently orphan all memory (`ada-ha-*-http-127-0-0-1-8123` orphans still exist). Missing/invalid → service refuses to start. Rule: **fail quick and report — no silent fallback for identity config.**
- Caddy: `~/.config/caddy/Caddyfile.mn01` routes `/apps/ha/ada-tony/` to `127.0.0.1:8002` and `/apps/ha/ada-michael/` to `127.0.0.1:8003` (legacy `/apps/ada_ha_*` paths 308 to the canonical ones); tony-dell's Caddyfile also proxies the canonical paths to mn01
- WebSocket: `wss://mn01.taila0626a.ts.net/apps/ha/ada-tony/ws` and `wss://mn01.taila0626a.ts.net/apps/ha/ada-michael/ws`
- Text chat (added 2026-09-21): `{base}/chat/` page (ada-voice `pwa/chat/`) on the same `/ws` — browser sends `{"type":"text","text":...}` (→ `send_text_turn`, 4k cap, in `pwa_server.py`'s `browser_to_provider`, NOT `main.py` which is the kiosk variant), gets transcript deltas + PCM audio (Voice on/off toggle). Each `/ws` connection owns its own Gemini session — chat/voice don't share context. chaba-admin issued-keys card rows: `name [Voice] [Text] [Re-pair] [Revoke]` — Voice/Text re-pair then open the UI via the redeem `redirect` param (`ui` field on `script.ada_pair_reissue` → `rest_command.ada_repair_key`).
- Home Assistant: `tony-ha` at `https://tony-omen.taila0626a.ts.net:8123/`, `michael-ha` at `http://michael-ha:8123/`
- Navigation: `https://mn01.taila0626a.ts.net/apps/ha/` and `https://mn01.taila0626a.ts.net/apps/`

### Service commands

- `ssh mn01 'systemctl --user {start,stop,status} ada-ha-tony ada-ha-michael'`
- `ssh mn01 'systemctl --user restart caddy-mn01'`
- Deploy code: `scripts/deploy-ada.sh <mn01|tony-dell|all> [--restart]` — ff-only pull on the runtime checkout, restarts only on `.py`/requirements changes (static files serve from disk), fails fast on dirty tree / wrong tracking / divergence. **Runtime checkouts are read-only consumers of `origin/main` — never commit or merge on mn01/tony-dell.**

### REST endpoints

- `GET /api/home-assistant/entities` — list controllable devices
- `GET /api/home-assistant/sensors?search=<term>&limit=<n>` — list sensor entities
- `GET /api/home-assistant/history?entity_id=<id>&hours=<n>` — fetch raw state history for one sensor
- `GET /api/home-assistant/power-summary?hours=<n>` — G3 power summary (current + min/max/mean over N hours)
- `POST /api/home-assistant/entities/{entity_id}/power` — turn light/switch/fan on or off

### Gemini tools

- `get_home_state` — current person state + watched plugs
- `control_entity` — turn a light/switch/fan/input_boolean on or off
- `get_power_summary` — voice summary of G3 solar/grid/load/battery data and recent history
- `get_sensor_history` — detailed recent history for a specific sensor
- `list_sensors` — list available sensor entities with current state and unit
- `search_sensors` — find a sensor by name or keyword
- `get_dashboard_tab` — read the named tab from the michael-ha tony-test dashboard and return its devices/states

### SSOT

- `docs/ssot/apps/ssot.apps.ada_ha.yml` and `docs/ssot/apps/ssot.apps.yml` list `ada-ha`, `ada-ha-tony`, and `ada-ha-michael` under the `mn01` host.

### Network notes

- `tony-dell.local` (mDNS) is not resolvable from the dev machine; use `tony-dell` (Tailscale) or the Tailscale IP instead.

# ESP32 Test (esp32test) — learned 2026-09-14

## Config

- Source: `esp32/config.yaml`
- Build path: `esp32/.esphome/build/esp32test/`
- ESPHome: installed via `pipx` as `2026.8.2` (Python 3.14.4)
- Board: `esp32dev`, framework `arduino`, chip ESP32-D0WD-V3 rev 3.1, MAC `c0:cd:d6:85:a8:38`

## WiFi

- Active SSID: `Xiaomi_A654`
- IP: `192.168.31.231`, gateway `192.168.31.1`
- Configured networks: `Xiaomi_A654` and `AisMN_2.4G` (both use `starboardwind`)
- 5 GHz entries (`tony5`, `albatros5`, `aismn5g`) removed to fix 2.4 GHz-only ESP32 connection
- `esp32/secrets.yaml` holds `!secret` placeholders for legacy networks and the real MQTT credentials

## MQTT

- Broker: `michael-ha` Mosquitto at `192.168.1.160:1883`
- Credentials: username `mqtt` (password saved to `esp32/secrets.yaml`, `chmod 600`)
- Credentials were found in `michael-ha` `/config/.storage/core.config_entries`
- `michael-ha` HA auto-discovers the device via MQTT; entity IDs:
  - `binary_sensor.esp32_test_node_status`
  - `light.esp32_test_display_backlight`
  - `sensor.esp32_test_connected_ssid`
  - `sensor.esp32_test_ip_address`
  - `sensor.esp32_test_uptime`
  - `sensor.esp32_test_wifi_signal`
  - `sensor.esp32_test_free_heap`

## Flash / access

- USB port: CH340 at `/dev/ttyUSB0` (root:dialout), needs `sudo chmod 666 /dev/ttyUSB0` or `dialout` group
- Compile: `cd chaba && esphome compile esp32/config.yaml`
- USB flash: `esphome run esp32/config.yaml --device /dev/ttyUSB0`
- OTA: `esphome run esp32/config.yaml --device 192.168.31.231`
- Direct `esphome` / ping access requires being on `Xiaomi_A654`; `michael-ha` can see it only through MQTT, not by IP

## Caddy HA subpath redirects (2026-09-15)

- The Caddy subpath URLs under `/apps/ha/<instance>/` are now 308 redirects to the dedicated HTTPS endpoints.
- `tony-ha`: `https://tony-dell.taila0626a.ts.net/apps/ha/tony-ha/` -> `https://tony-dell.taila0626a.ts.net:8123/`
- `mn-ha-dev`: `https://tony-dell.taila0626a.ts.net/apps/ha/mn-ha-dev/` -> `https://tony-dell.taila0626a.ts.net:8124/`
- `michael-ha`: `https://tony-dell.taila0626a.ts.net/apps/ha/michael-ha/` -> `https://nupo4ndqdqydt78zmpq0z5wzp1bdrqgs.ui.nabu.casa/`
- Caddyfile: `~/.config/caddy/Caddyfile.tony-dell`; apply with `caddy fmt --overwrite /home/tony/.config/caddy/Caddyfile.tony-dell` and `systemctl --user restart caddy-tony-dell`.
- HA is bound to loopback (`127.0.0.1:8123` and `127.0.0.1:8124`) and exposed via Tailscale Serve on the same ports.

## Tailscale subnet-route conflict (learned 2026-09-16)

- `tony-dell` advertises `192.168.2.0/24` as a Tailscale subnet route (for remote tailnet access); `michael-ha` advertises `192.168.31.0/24`.
- On nodes physically on `192.168.2.x`, Tailscale table-52 rules prefer the tunnel for the local subnet — LAN peers then see replies from the wrong source IP and TCP breaks (e.g., Deskreen on tony-omen unreachable from the iPad).
- Fix on tony-omen: `lan-route-pref.service` (systemd) adds `ip rule ... to 192.168.2.0/24 priority 5000 lookup main` so LAN traffic uses `wlo1` directly. Check with `ip rule | grep 5000` and `ip route get <lan-ip>`.
- `tony-dell` and `mn01` are on the same LAN and may need the same rule — unverified; check `ip route get` on each before assuming LAN reachability works there.

## NotebookLM (learned 2026-09-15)

- `notebooklm-mcp-cli` (MCP/CLI) stores auth in `~/.notebooklm-mcp-cli/`, managed by `nlm`.
- `notebooklm-py` (REST) uses `storage_state.json`; it expires more quickly than the `nlm` cookies.
- Auth refresh: `~/.local/bin/notebooklm-rest-auth-refresh` runs daily on tony-omen, `rsync`s `storage_state.json` to tony-dell, and restarts `notebooklm-rest`.
- CLI helpers: `~/.local/bin/nlm` (ssh wrapper → `podman exec notebooklm-mcp nlm` on `$NLM_HOST`, default **mn01** — NOT the real binary), `~/.local/bin/nbapi` (REST helper).
- **Re-auth when tokens go stale** (learned 2026-09-18): run `scripts/nlm-reauth.sh` on tony-omen. It invokes the real binary `~/.local/share/nlm-venv/bin/nlm login` (opens Chrome on the local display for Google sign-in), scp's `~/.notebooklm-mcp-cli/profiles/default/{cookies,metadata}.json` to `tony-dell:~/.local/share/notebooklm/.notebooklm-mcp-cli/profiles/default/`, and verifies with `nlm login --check` in the container. `SKIP_BROWSER=1` syncs existing creds without a login window. The `nlm` wrapper cannot do this — it SSHes to a container with no browser ("No supported browser found"), and CDP/openclaw auth only works if the target Chrome already has a Google session.
- REST public URL: `https://tony-dell.taila0626a.ts.net/apps/notebooklm/api/v1/...` with `X-API-Key` from `~/.config/secrets/notebooklm-rest-api.env`.
- Common commands:
  - `nlm notebook list`
  - `nbapi /v1/notebooks`
  - `systemctl --user {start,stop,status} notebooklm-rest`
  - `systemctl --user {start,status} notebooklm-rest-auth-refresh.service`
- Google Drive collections:
  - Top-level folder: `notebooklm/` (`1beIctIVvLYKwsLwRNap7UXi3ZbFnS0xG`)
  - Default collection: `chaba/` (`1H7FHxy5nDxMOmcFtL79lmy_bttV35kjB`)
  - Add by Drive source: `nlm source add <nb> --drive <FILE_ID> --type doc --wait`
  - Add from rclone path: `rclone copy <local> gdrive:notebooklm/chaba` then add the Drive file by ID
- Per-notebook file storage:
  - Drive folder: `gdrive:notebooklm/chaba/notebooks/<notebook-id>/files`
  - Local manifest: `~/.local/share/notebooklm/notebooks/<notebook-id>/manifest.yml`
  - Helper: `nlm-add <notebook-id> <local-file> [-t "<title>"]`
  - `nlm-add` converts `.md`/`.yml`/`.txt` to `.docx` on upload, adds by Drive ID, and records the source in the manifest
- **Source deletion is broken at the API level** (`nlm source delete` / MCP `source_delete` → "Failed to delete source", matches earlier 401s). `notebook_delete` works. Delete individual sources via the NotebookLM web UI if needed.

## Chrome Remote Desktop (tony-dell)

### Service

- Instance unit: `chrome-remote-desktop@tony.service` (system unit, not user unit).
- Status / start / stop:
  - `chrome-remote-desktop --get-status`
  - `sudo systemctl {start,stop,restart} chrome-remote-desktop@tony`
- `chrome-remote-desktop-environment.service` (user) only injects environment; do not rely on it to run the host.

### Known failure modes & fixes

- Default Xorg+dummy path fails as non-root with `parse_vt_settings: Cannot open /dev/tty0 (Permission denied)`. Fix: force Xvfb.
  - Drop-in: `/etc/systemd/system/chrome-remote-desktop@tony.service.d/xvfb.conf`
    ```
    [Service]
    Environment=CHROME_REMOTE_DESKTOP_USE_XVFB=1
    ```
  - Then `sudo systemctl daemon-reload && sudo systemctl restart chrome-remote-desktop@tony`.
- `~/.chrome-remote-desktop-session` must `exec` a long-running desktop/WM process. `startlxqt` (`lxqt-session`) segfaults in the headless Xvfb display; use `startxfce4` instead.
  - Current session file: `exec /usr/bin/startxfce4`

## Chrome Remote Desktop (tony-omen)

- Host config: `~/.config/chrome-remote-desktop/host#ad85c6685ce3fd99d30087e5d5840718.json` (`host_name=tony-omen-remote`, owner tonezzzz@gmail.com, pre-registered — no re-link needed unless the OAuth refresh token dies).
- Start: `env -i HOME=$HOME PATH=/usr/local/bin:/usr/bin:/bin USER=$USER LOGNAME=$USER /opt/google/chrome-remote-desktop/chrome-remote-desktop --start` — start it with a CLEAN env, or leaked `SESSION_MANAGER`/`DBUS_SESSION_BUS_ADDRESS` make the spawned desktop session attach to the real session and exit instantly ("Failure count for 'session'" climbing in `journalctl --user`).
- **Different display model than tony-dell**: here CRD supplies its own virtual X display, so `~/.chrome-remote-desktop-session` must NOT run `startxfce4` (it execs `xinit` → `Xorg.wrap: Only console users are allowed to run the X server`). Correct file (works 2026-09-17):
  ```bash
  #!/bin/bash
  unset SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS XAUTHORITY GNOME_KEYRING_CONTROL SSH_AUTH_SOCK
  exec /usr/bin/dbus-run-session -- /usr/bin/xfce4-session
  ```
- Requires `dbus-x11` (installed 2026-09-17); without it xfce4-session dies with "dbus-launch not found" after ~5s.
- Deleting the session file restores the interactive session chooser (`xsession_chooser`).
- This is a separate virtual session, NOT a mirror of the physical `:0` monitor — for screen mirroring use Sunshine/Moonlight. (Deskreen was removed 2026-09-19.) Runbook: `docs/kb/media-casting-runbook.md`.

## Web app deployment (tony-dell Caddy)

### Source vs served directory

- Repo source: `stacks/web/public/apps/`
- Caddy `file_server` root: `~/.config/caddy/public/apps/` on tony-dell
- Caddy `handle_path /apps/*` in `~/.config/caddy/Caddyfile.tony-dell` serves from the root above, not the repo
- Changing files in the repo does **not** make them live until they are copied to Caddy's public directory

### Workflow

1. Add app files to `stacks/web/public/apps/<your-app>/` (with an `index.html`)
2. Regenerate `apps.yml`:
   - `python3 /home/tony/CascadeProjects/chaba/scripts/apps-yml-generate.py --generate --verify`
3. Commit/push
4. The `apps-health-sync.timer` will:
   - regenerate `docs/ssot/infrastructure/ssot.health.home.apps.yml`
   - `rsync` public apps to tony-dell's Caddy root
   - run a live HTTP verification against `https://tony-dell.taila0626a.ts.net`

### Manual sync

```bash
rsync -avz /home/tony/CascadeProjects/chaba/stacks/web/public/apps/ tony-dell:/home/tony/.config/caddy/public/apps/
```

### Verification

- Local consistency: `python3 scripts/apps-yml-generate.py --verify`
- Live HTTP checks: `python3 scripts/apps-yml-generate.py --verify --live`
- Timer: `systemctl --user status apps-health-sync.timer` (daily)
- When working, the CRD virtual display lives on `:20` (`/tmp/.X11-unix/X20`).

## NotebookLM as the Chaba KB

### Notebook

- ID: `fdfd3483-6b7e-4cb0-85f3-7f060698769c`
- Title: `Chaba KB search benchmark`
- URL: `https://notebooklm.google.com/notebook/fdfd3483-6b7e-4cb0-85f3-7f060698769c`

### What is synced

- `AGENTS.md`
- `README.md`
- `docs/ssot/infrastructure/*.yml`
- `docs/ssot/apps/*.yml`
- `docs/ssot/ssot*.yml`
- `docs/kb/**/*.md` and `*.yml`
- `apps/dev/v0/README.md`
- `experiments/gold-thb-usd-causality/app/README.md`
- `experiments/meshtastic-th-collector/README.md`
- `mcp-servers/mcp-health/README.md`
- `stacks/ha-live/README.md`
- `workflows/README.md`

### Sync

- Script: `scripts/notebooklm-kb-sync.py`
- Timer: `systemctl --user status notebooklm-kb-sync.timer` (daily)
- Manual: `python3 scripts/notebooklm-kb-sync.py`
- Config: `docs/ssot/infrastructure/ssot.values.yml` → `notebooklm.sync`
- Dry run: `python3 scripts/notebooklm-kb-sync.py --dry-run`
- Post-commit hook: `.git/hooks/post-commit` runs an incremental sync when `docs/kb/`, `docs/ssot/`, `AGENTS.md`, or `README.md` change

### How to query

```bash
# General query across all sources
nlm query notebook fdfd3483-6b7e-4cb0-85f3-7f060698769c "<your question>" --timeout 120

# Scoped to a category or a single chunk
nlm query notebook fdfd3483-6b7e-4cb0-85f3-7f060698769c "<your question>" \
  --source-ids <source-id-1>,<source-id-2> --timeout 120

# Cached query wrapper (stores answers for 24h)
nlmq fdfd3483-6b7e-4cb0-85f3-7f060698769c "What is MDDB used for?"

# Cite a source back to original repo files
nlm-cite kb/mddb
nlm-cite 40893dfc-243a-4988-bd77-f1bc916ee303

# Helper: query by source title pattern (uses the sync manifest)
python3 scripts/notebooklm-query.py "kb/mddb" "What is MDDB used for?"
python3 scripts/notebooklm-query.py "ssot/infrastructure" "What is the tony-dell Tailscale IP?"
python3 scripts/notebooklm-query.py "-" "Summarize the Home Assistant setup."
```

### Helper scripts

- `nlmq` — cached `nlm query` wrapper (`~/.local/bin/nlmq`)
  - Same interface as `nlm query notebook <id> <question>`.
  - Stores the raw answer in `~/.local/share/notebooklm/query-cache/` for 24h.
  - Set `NLMQ_TTL` to change the cache lifetime in seconds.
- `nlm-cite` — map a NotebookLM source title or source_id back to repo files
  - `nlm-cite kb/mddb`
  - `nlm-cite 40893dfc-243a-4988-bd77-f1bc916ee303`
  - Uses `data/notebooklm-kb-sync-manifest.yml`.
- `chaba-ask` — pick the right consumer for a natural-language question
  - `chaba-ask "How do I restart the NotebookLM auth refresh?"` → routes to `nlmq`
  - `chaba-ask "What is the tony-dell Tailscale IP?"` → tells you to use `mcp_query_ssot`
- `nlm-pr-draft` — draft a PR description from the current branch's diff
  - `nlm-pr-draft` or `nlm-pr-draft --base master`
- `nlm-explain-log` — ask the KB to explain a recent log file
  - `nlm-explain-log` or `nlm-explain-log -l /path/to.log`
- `nlm-status` — list active sources in the Chaba KB notebook
  - `nlm-status`
- `make` shortcuts — see `Makefile`:
  - `make ssot`, `make kb`, `make kb-dry`, `make nlmq Q="..."`, `make nlm-cite SOURCE=kb/mddb`
- `verify-agents` — check that `AGENTS.md` bash snippets resolve to real executables/scripts
  - `python3 scripts/verify-agents-commands.py`

### Notes

- Sync is incremental: only chunks whose sha256 changed are re-uploaded.
- `--force` will delete and re-add all sources for a full refresh.
- Sources are archived in Drive via `nlm-add`.

## MDDB / chaba-glossary

- MDDB is **plane-split** (2026-12): pick the port by collection — memory/banks `:11023`, ops telemetry `:11025`, host-logs/device-telemetry `:11026`, content (`chaba-*`, `kb-*`, `ada-cms-*`, `infrastructure-ssot`, `chaba-lessons`) `:11027`. Bases `http://100.102.134.91:<port>/v1` (idc03) / `http://100.123.163.11:11025/v1` (idc02 ops). Full map: `docs/kb/mddb-ops-split.md` top section; mddb MCP `:9000` fronts :11023 only.
- Sync: `python3 scripts/sync-ssot-to-mddb.py` creates `chaba-glossary` from `ssot.values.yml` and `infrastructure-ssot` from all SSOT YAML.
- Timer: `systemctl --user status ssot-mddb-sync.timer` (daily)
- Exact values: query `chaba-glossary` (uses plain-English value statements) — **content plane :11027**.
- Topic search: query `infrastructure-ssot` (raw SSOT YAML) — **content plane :11027**.
- Example:
  ```bash
  curl -sS -X POST http://100.102.134.91:11027/v1/search \
    -H "Content-Type: application/json" \
    -d '{"collection":"chaba-glossary","query":"Tailscale IP of tony-dell","limit":1}'
  ```
- See `docs/kb/experiments/notebooklm-kb-search-benchmark-2026-09-15.md` for the comparison with MDDB.

## Quick HA device assessment

- Script: `scripts/home-assistant/assess-device.py`
- One-liner:
  ```bash
  python3 /home/tony/CascadeProjects/chaba/scripts/home-assistant/assess-device.py michael-ha/sr258
  python3 /home/tony/CascadeProjects/chaba/scripts/home-assistant/assess-device.py michael-ha/sensor.foo
  python3 /home/tony/CascadeProjects/chaba/scripts/home-assistant/assess-device.py --format json --verbose michael-ha/number.sr258_temperature
  ```
- Supported instances: `michael-ha`, `mn-ha-dev`, `tony-ha`
- Tokens are read from `~/.config/secrets/ha-michael-live.env`, `~/.config/secrets/ha-mn-ha-dev.env`, `~/.config/secrets/home-assistant-token.env` (or the matching `*_TOKEN` env vars).
- Use the `home-assistant` MCP server for deeper config or write operations; `assess-device.py` is the fast read-only fallback.

# AI Hub extension + Chrome remote debugging (learned 2026-09-17)

## AI Hub extension

- Source: `stacks/web/public/apps/ai-hub-extension/` (loaded unpacked, Chrome MV3).
- Targets: chatgpt, gemini, gemini-images, claude, midjourney, aistudio. Prompt send/debug uses inline `chrome.scripting.executeScript` — no content-script dependency.
- Cookie bridge: **retired 2026-12-31** — the omen `cookie-bridge.service` (:9876) had zero requests in 30d and is removed; the extension's Chrome-cookie capture flow is deleted. NotebookLM REST lives on **idc02** `http://100.123.163.11:3011` (`/health`, `/v1/*`, key-gated) and self-mints cookies from `master_token.json` — no browser cookies needed. The sidepanel NotebookLM section is REST-only (base URL default points at idc02).
- **DBSC**: Chrome ≥136 binds `SID`/`HSID`/`APISID` to the device — `chrome.cookies` never sees them, so extension-captured state is always incomplete (moot since cookie capture was retired). The working path is `master_token.json` (minted cookies, no export): bootstrap via `~/.local/share/nlm-venv/bin/notebooklm login --master-token --account tonezzzz@gmail.com --cdp-url http://127.0.0.1:9228` (gpsoauth is in `nlm-venv`). The EmbeddedSetup sign-in tab appears to HANG after "I agree" — cosmetic only; the oauth_token is captured on the redirect and `master_token.json` + full `storage_state.json` (with SID) are written anyway. After bootstrap, `notebooklm auth refresh` re-mints headlessly.
- `nbapi` wrapper reads `NOTEBOOKLM_REST_API_KEYS` (first entry) from `~/.config/secrets/notebooklm-rest-api.env`. Master key rotated 2026-09-17; scoped keys `ada-michael`/`ada-tony` in `NOTEBOOKLM_REST_KEY_SCOPES` unchanged.
- Page-dump bridge (tony-dell `127.0.0.1:9876`, `ai-hub-page-dump.service`): `~/.local/ai-hub/page-dump-bridge.mjs` + `config.json` (allow_hosts/recipes, hot-reloaded). Endpoints: `/health`, `/page-dump`, `/commands`, `/commands/ack`, `/config`, `/status`, `/debug-screenshot`. Queue TTL 30min, cap 500, results keep-last-200, dumps keep newest 300 / 30d. `auth_token` currently unset → open mode; next `aihub-bridge.yml` converge generates one (then paste it into sidepanel → NotebookLM → Bridge → "Bridge token" or captures break).
- Extension storage keys: `bridgeUrl`, `bridgeToken`, `selectedTargets`, `nb*` fields, `responses`, `savedPrompts`. A stale saved `bridgeUrl` silently overrides the HTML default — this was the "capture/send no response" cause in the old profile.

## Chrome remote debugging (Chrome ≥136)

- Chrome 136+ **refuses** `--remote-debugging-port` on the default user-data-dir ("DevTools remote debugging requires a non-default data directory").
- Working setup on tony-omen: cloned profile at `~/.config/google-chrome-debug` — `rsync -a` of `Default/` minus `File System`, `Service Worker`, `Cache`, `Code Cache`, `GPUCache`, `Crashpad`, `blob_storage`, plus `Local State`. Google login carries over on the same machine (cookies decrypt via same OS keyring).
- **Cookie persistence on Chrome ≥150 (learned 2026-12-06, tony-macbook):** profile cloning does NOT carry a usable Google session by itself — os_crypt must have a working backend. Chrome ≥150 defaults to the xdg-desktop-portal Secret backend, which cannot start on XFCE/CRD sessions (gtk portal backend needs DISPLAY, absent from systemd --user env) → `os_crypt.portal.prev_init_success:false` → cookies die on every restart. Fix: `--password-store=gnome-libsecret` + UNLOCKED gnome-keyring `login` collection (CRD sessions leave it locked — see `docs/kb/chrome-linux-oscrypt-keyring.md` for the full unlock/reset runbook). os_crypt init is async — re-check sign-in ~10s after launch before concluding failure.
- Launch: `DISPLAY=:0 google-chrome --remote-debugging-port=9228 --user-data-dir=$HOME/.config/google-chrome-debug --no-first-run --no-default-browser-check`
- Verify: `curl http://127.0.0.1:9228/json/version`. playlive's `tony-omen` host already expects CDP on 9228.
- This box IS tony-omen — run chrome/debug commands locally, not over ssh. `pkill -f remote-debugging` will match and kill the calling shell; use `pgrep -f "^/opt/google/chrome"` (anchored to the real binary path).

## chrome-devtools-mcp

- Config: `.devin/mcp_config.local.json` (gitignored) — `npx -y chrome-devtools-mcp@1.9.0 --browserUrl http://127.0.0.1:9228 --no-usage-statistics --no-performance-crux`. New sessions pick it up on restart.
- 29 tools; page-scoped tools require `pageId` (pageIdRouting on by default — get IDs from `list_pages`).
- **Known bug**: frozen/discarded background tabs make `browser.pages()`-based tools (`list_pages`, `take_snapshot`, `new_page`… ) hang forever — upstream issues #1230/#1918/#2114, unfixed. Workaround: don't restore big sessions in the debug profile (we deleted `Default/Sessions` + `Current/Last Session|Tabs`), or activate tabs first.
- Manual stdio test: pipe JSON-RPC `initialize` + `tools/call` lines to the npx command; **keep stdin open** (`sleep` after printf) — closing stdin kills the server mid-call.

## Inspecting the extension via CDP

- AI Hub unpacked id: `emeljcclmededmnnnoejcccnbeadeilm` (sha256 of path → a-p map).
- Its MV3 service worker only wakes on `action.onClicked` + `cookies.onChanged` (`serviceworkerevents` in `Default/Preferences`); `tabs.onActivated` listeners added later aren't wake-events until the SW re-registers (reload/bump manifest version). To wake it over CDP: set a cookie on any page (`document.cookie="x=1"` or `Network.setCookie`), then connect to its `webSocketDebuggerUrl` and `Runtime.evaluate` `chrome.*` APIs (`awaitPromise:true`).
- In the debug profile: 85 google cookies, 14 notebooklm cookies — login carried over.

## AI Hub page-dump bridge + command channel (learned 2026-12-04)

- `ai-hub-page-dump.service` (user unit, tony-dell) runs `~/.local/ai-hub/page-dump-bridge.mjs` (codified `stacks/web/public/apps/ai-hub-extension/page-dump-bridge.mjs` + `aihub-bridge.yml` playbook). Endpoints `/commands` (queue), `/commands/ack`, `/page-dump`, `/config`, `/health`; dumps land in `~/.local/ai-hub/page-dumps/`.
- Extension polls `GET /commands` every 60s via `aiHubCommandTick` alarm → `navigate_capture` opens a tab, captures, acks every command with outcome. Recipes live in `~/.local/ai-hub/config.json` (codified copy in repo).
- **Command actions (added 2026-12-08, card aihub-command-channel-hands):** besides `navigate_capture` the queue takes `navigate` (open/goto only, `new_tab`/`tab_id`/`active` opts), `eval_js` (`code` string → JSON `data` in the ack result; helpers `deepQuery`/`deepQueryAll`/`findByText` pierce open shadow DOM and are in scope for the code), `click` and `fill` (`selector` OR `text`, fill needs `value`; text matches visible elements, fill prefers label/placeholder). All page actions accept `url` (allow_hosts-gated, find-or-create tab by host+path) or `tab_id` (targets a specific tab, still gated on the tab's live URL), plus `settle_ms`/`reload`/`active`. Unknown actions are acked `error` so they can't wedge the queue. Ack results carry `data` + `tab_id` (bridge caps stored `data` at 64KB).
- **eval_js world lanes (learned 2026-12-08):** ISOLATED world CSP forbids `eval()` outright; MAIN world eval follows the page CSP (blocked on strict sites like Google). Primary lane is `chrome.userScripts.execute` (Chrome 135+) in USER_SCRIPT world — exempt from page CSP, awaits promise results — after `configureWorld({csp:"script-src 'unsafe-eval' 'wasm-unsafe-eval'"})`. Requires `"userScripts"` permission AND the per-profile toggle: Chrome <138 = Developer mode (already on for this unpacked ext), Chrome ≥138 = "Allow User Scripts" on the extension's details page (one-time manual flip; until then `chrome.userScripts` is undefined and eval_js silently falls back to MAIN world, which fails on CSP-strict pages). USER_SCRIPT world does NOT share page JS globals — pass `"world":"MAIN"` on the command for code that needs them (page-CSP permitting). click/fill need no eval and stay on ISOLATED — they work without the toggle.
- **SW ScriptCache staleness (the expensive lesson):** unpacked-extension service-worker scripts are served from Chrome's `Service Worker/ScriptCache`, NOT re-read on file change or browser restart. After editing extension code, reload via `chrome://extensions` → per-card reload icon or the "Update" button (dev mode) — plain restarts keep running the old script. Deleting ScriptCache entries while Chrome runs wedges the registration (`DidStartWorkerFail` loop); "Update" is the clean un-wedge.
- **navigate_capture needs BOTH gates (learned 2026-12-05):** `allow_hosts` in `~/.local/ai-hub/config.json` (hot-reloaded, no restart) AND the host in manifest.json `host_permissions` — `chrome.scripting.executeScript` fails with "Extension manifest must request permission to access this host" otherwise. Adding a capture target = edit `page-dump-bridge.config.json` (repo, codified) + `manifest.json` host_permissions + bump version, commit/push, repo-sync the host, then chrome://extensions "Update" (blind-UI path that worked: scrot full screen → `tesseract --psm 3` → TSV word boxes → xdotool click; this model can't view PNGs but tesseract TSV gives coords).
- `scripts/ops/aihub-credit-usage-sweep.py` (6h timer `aihub-credit-usage-sweep.timer`) enqueues the 4 credit/usage captures and exits 0/1/2/3; `ansible/playbooks/memory-pressure-dig.yml` is the read-only memory diagnostic + `mem-trend-tony-dell.timer` hourly jsonl trend.
- Driving chrome://extensions remotely (no CDP on the main profile): `chrome <url>` from CLI only opens New Tab — activate a window, `ctrl+l`, `xdotool type` the URL. `scrot -u` captures the client area: Chrome CSD windows report `_NET_FRAME_EXTENTS=0` and image height = window height − ~28px (bottom chrome), so click coords = window X/Y + image pixel coords directly (no titlebar offset). Verify reloads by re-reading the Version field on the extension detail page — the 60s `/commands` poll cadence does NOT prove a reload (SW restart is invisible in the bridge log).

## Samsung TV / TV-corner power flow (learned 2026-09-18)

`switch.plug_tv` on tony-ha powers the TV corner's Samsung panel + TrueID box (the Tenda repeater is on a separate always-on outlet — corrected 2026-10-20). When `media_player.tv_40c5000` (or the TrueID `media_player.tony_tv`) is `unavailable`, follow this flow instead of just reporting it dead:

1. Check `switch.plug_tv` state. If `off`, ASK the user whether to turn it on (HA `switch.turn_on`) — don't just say the TV is off.
2. If plug is `on` but TV still unavailable: the panel is in standby (NIC dies, nothing pings). Ask the user to power it on with the remote/button — a 2010 Samsung does NOT auto-boot on AC restore.
3. Wait ~60s after power-on for DLNA/UPnP to come up (ports 52235/52396/5601), then re-check and continue the task.
4. The repeater and TrueID box share the plug — they take their own boot time after plug-on (repeater: Tenda UI at .72/.73/.82 after ~1min; TrueID: Chromecast on 8008/8009).

## On-demand casting (built 2026-09-19)

tony-ha cast lifecycle — every cast goes through the gate, nothing targets dead devices:

- `script.cast_power_on(target)` — `tv` = Samsung DLNA (`media_player.tv_40c5000`), `box` = TrueID Chromecast (`media_player.tony_tv_cast`). If target unavailable → `switch.plug_tv` on, sets `input_boolean.cast_powered_by_us`, waits 90s for the entity, notifies on timeout. Always (re)starts `timer.cast_idle` (5 min).
- `input_boolean.youtube_search_pending` gates `automation.cast_youtube_from_search_result`: `youtube_search_on_query` arms it on a new `input_text.youtube_query`, and the search-result automation requires it `on` + query `last_changed` < 30 min, then clears it. Added 2026-09-20 because `sensor.youtube_search_result` polls every 10 min and YouTube's top result kept alternating, re-firing `cast_power_on` → `plug_tv` on in a loop. Passive poll flips now do nothing; only a fresh query casts.
- `script.cast_cleanup` — `shell_command.cast_host_cleanup` (ssh tony-omen, kills deskreen-ce + cast ffmpeg feeders), turns off both cast targets, cancels timer, clears flag. TV stays powered; only cast-side state unwinds. shell_command defined in tony-ha configuration.yaml (ssh -i /config/.ssh/id_tony_omen tony@tony-omen.taila0626a.ts.net — container DNS maps 'tony-omen' to a stale 192.168.1.x, use the FQDN).
- `script.cast_camera` — power_on(box) → camera.xiaomi_c201 → verify playing → fallback `camera.xiaomi_c201_sd` → notify on failure. LAN-only; no cloud path exists for Xiaomi→Chromecast (Google cloud casting is Nest-only).
- `automation.cast_idle_shutdown` — timer.finished + flag on → if either target `playing`: skip + persistent-notification + restart timer; else `cast_cleanup`.
- `automation.cast_activity_reset` — either target → `playing` + flag on → restart timer.
- Wrapped with the gate (first action = `script.cast_power_on` box): `1788623518229` (Thai hello TTS), `assist_tv_control`, `cast_youtube_on_input`, `youtube_search_on_query`, `cast_youtube_from_search`, `cast_youtube_from_picker`, `youtube_request_handler`, `youtube_auto_play_next`, `youtube_queue_control` — in `/home/tony/.config/home-assistant/automations.yaml` on tony-dell (backup `automations.yaml.bak-20260918`).
- The 11 `assist_cast_*`/`cast_from_youtube_result_button`/`update_youtube_result_buttons` entities were orphaned registry entries — deleted 2026-09-20 via ha_remove_entity.
- Cast target entity is `media_player.tony_tv_cast` (Google Cast), NOT `media_player.tony_tv` (Android TV Remote) — don't confuse them.

## Chaba admin Events feed (built 2026-09-20)

`chaba-admin` dashboard on tony-ha gained an **Events** tab (`/chaba-admin/events`) — a unified, filterable event feed plus the native HA logbook.

- Feed file: `/config/www/chaba-events.json` on tony-dell (served at `/local/chaba-events.json`). Writer: `/config/scripts/chaba-event-log.py` (repo: `stacks/tony-dell/tony-ha/scripts/`) — flock + atomic write, prunes >24h, caps 300, `add`/`ack`/`list`. Runs on host python3 or in-container `/usr/local/bin/python3` — same script both places.
- Producers call `shell_command.chaba_event` (payload = base64 JSON: `{title, category, severity, body, link, requires_response, confidence}`) from HA, or `python3 .../chaba-event-log.py add '<json>'` over SSH from anywhere. `shell_command.chaba_event_ack` marks `responded`. Wired today: all four `ada_pair_*` scripts (scripts.yaml) and `deploy-ada.sh` (emit per-host, requires_response on failure).
- Card: `custom:chaba-events-card` (`/local/chaba-events-card.js`, repo `stacks/tony-dell/tony-ha/www/`) — merges the JSON feed with live `persistent_notification` entities (always requires-response, Dismiss calls `persistent_notification.dismiss`). Unresolved response-needed events pin to top with a pulsing border (reduced-motion safe); `confidence < 0.6` gets an outlined chip.
- Shared visibility state (same on every device): `input_text.chaba_events_filter` holds `{"hidden": ["category", ...]}` — new categories self-register, no YAML change needed. `input_boolean.chaba_events_show_logbook` gates the conditional native `logbook` card (24h). Gotcha: HA 2026.8 logbook cards error with "target has no entities" unless `entities:`/`target:` is set — it carries a curated list of admin-relevant entities.
- To add a new producer from a HA automation/script: `action: shell_command.chaba_event` with `payload: "{{ {...} | to_json | base64_encode }}"`. From a shell script: `ssh tony-dell python3 /home/tony/.config/home-assistant/scripts/chaba-event-log.py add '<json>'`.

## Dispatch console loop (built 2026-09-26)

One Devin session can act as a console: Tony chats, work is dispatched to workers, results stack up, answers return by voice through Ada.

- **Workers**: `devin-dispatch start <repo> "<task>"` (tony-dell + tony-omen, `~/.local/bin` — worktree per task, `systemd-run`, repo whitelist); `job-run start <id> "<desc>" -- <cmd>` (any host incl. `ssh idc01 ...` — self-emitting unit, no watch timer); `run_subagent` in-session; Ada via `devin-handoff` specs.
- **Ledger**: `job/<id>` docs in MDDB `ada-ha-bank-devin-handoff` — status running|awaiting-user|answered|done|failed + `question` meta. `answer/<id>` docs hold Tony's replies. `render-handoff-inbox.py` skips both prefixes. Session-local stack: `reports/dispatch/*.jsonl` (gitignored).
- **Needs-input**: worker writes `$TASK_DIR/needs-input.txt` (line 1 = question) or exits 42 with a `NEEDS-INPUT:` output line → awaiting-user + warn event + iPhone push naming the question.
- **Answer via Ada**: `devin_pending` (read-only) lists blocked jobs; `devin_answer(task_id, message, confirmed)` refines+confirms then resumes devin sessions via followup / records mailbox doc for other jobs.
- **Visibility**: chaba-admin Events (requires_response pins), iPhone push, Report tab Dispatch layer (`render-report-feed.py`).
- **Deploy note**: `devin-dispatch` runs on tony-dell + tony-omen only; idc01 is intentionally not a dispatch host — reach it via `job-run ... -- ssh idc01 '...'`.
- **Batch dispatch**: `dispatch-queue <spec.tsv> [cap]` (default cap 3) drains `repo<TAB>task` rows paced by active `devin-task-*` units — wrap in `job-run` to background it. `session-harvest.py` inventories stale desktop sessions in sessions.db → verdicts (awaiting/resume/redispatch/done/trivial).
- **Resume caveat**: `devin-dispatch resume <sid>` exists but headless `-r` fails with "failed to start ACP agent session" on desktop-era sessions (seen 2026-09-26) — prefer redispatching a distilled task referencing the old session id.
- **Trail convention**: dispatch prompts instruct workers to write `docs/ssot/jobs/…` or `reports/…` when work produces decisions/runbooks/infra — every job leaves a paper trail.

Job SSOT: `docs/ssot/jobs/workflow/2026-09-26-dispatch-console.yml`

## Secrets & catalog boundary (added 2026-12-05)

Rule of thumb, project-wide: **Ansible = mechanism, SSOT = catalog, kanban
= work, Drive/MDDB = data.**

- Secret VALUES live only in ansible-vault (`host_vars/*/vault.yml`) and
  distribute via `secrets_slots` + secrets-converge. Never commit values
  to SSOT, docs, cards, or chat.
- `ssot.secrets.yml` catalogs credentials (id, sensitivity, slots,
  consumers, rotate steps) — metadata only, never values.
- `ssot.jobs.yml` declares jobs; `ssot.apps.*` catalogs services;
  `docs/kb/` holds durable knowledge docs; kanban cards hold work specs.
- Personal account/service context (banks, brokers, apps Tony uses) goes
  to `docs/kb/` + the matching `ada-ha-bank-personal-*` MDDB doc — NOT
  into secrets or jobs files.
- When cataloging something new, pick exactly one layer and cross-link;
  do not duplicate the same fact in two layers.

# Bank transactions query path (OPS-2063, added 2026-12-07)

Money/transaction questions ("income over X", "what did I pay Y") are answered from `~/bank-harvest/` on **tony-dell** — NEVER raw-mail/Graph searches:

- `txns.db` — structured rows (date/account/desc/debit/credit/balance/source), rebuilt by `scripts/ops/bank-tx-index.py` from `pdf-index.db` (decrypted statement FTS) + `~/bank-alerts/*.jsonl` (alert bodies, near-real-time; parsers for kasikorn/KPLUS generic, ttb, thanachart, krungthai NEXT, bangkokbank/Bualuang, kkp, set/TNS-settlement — own-account sets are per-bank, third-party same-bank accounts stay counterparties).
- Query: `python3 ~/bank-harvest/bank-tx.py income --min 20000 --bank kasikorn` (or `expense`/`list`/`sql`). Repo copies: `scripts/ops/bank-tx{,-index}.py`.
- Refresh: monthly via `bank-statement-harvest` job chain (hotmail-scan → bank-harvest → bank-pdf-index → bank-tx-index); run `bank-tx-index.py` manually any time for a rebuild.
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       
# Anomaly-research workflow (added 2026-12-19, retro from chirp-market-pilot)

Standard funnel for "is there a schedulable edge in this time series" work
(OPS-2735/2744/2745/2748 produced five honest negatives through it):

1. **Register the hypothesis BEFORE testing** — add the candidate to
   `experiments/trading-strategy-eval/strategy-registry.json` / idea-register
   so cumulative trial count feeds `deflated_sharpe.py`. Do not reinvent the
   gate; route final candidates through it.
2. **Matched filter first, controls second** — schedule-aligned returns vs
   Newey-West HAC + circular-shift nulls (the `experiments/chirp-market-pilot`
   scripts are the working template: numpy OLS + manual NW + shift nulls).
3. **Post-hoc slices carry winner's-curse discount** — decompositions chosen
   *after* seeing an effect (e.g. overnight-vs-intraday) must be reported
   with that caveat; headline t-stats overstate significance.
4. **Kill on the tradable instrument, not the index** — an index-level edge
   is a hypothesis; verify on the actual fill instrument (futures/ETF), with
   instrument-realistic costs (per-contract fees, auction mechanics), and
   treat short-window nulls as "unproven", not "dead".
5. **Long sessions use a dispatch worktree** — exec-role checkouts lose
   uncommitted work to autostash/reverts (see chirp report addendum 8);
   commit early and often or work in a worktree.
6. **Reconstructed calendars carry per-date provenance** — scheduled vs
   actual release dates diverge (BLS 2020 slippage); flag `approx` dates.
7. **Check prior art first** — `code_search`/SSOT before building parallel
   machinery (`fdi-sector-impact` already had FOMC/BOT-MPC CAR studies).
