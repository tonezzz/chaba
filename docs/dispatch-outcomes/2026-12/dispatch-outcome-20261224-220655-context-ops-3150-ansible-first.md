# Dispatch outcome — ansible-gate-strict-flip (OPS-3168 / OPS-3150 flip runbook)

## Result: DONE — KANBAN_ANSIBLE_GATE=strict is live fleet-wide

Strict mode is active on every claim surface and verified end-to-end
with a live test card. Full trail:
`docs/ssot/jobs/board/2026-12-24-ansible-gate-strict-flip.yml`.

### What changed

- **Step 1 (deploy card_schema.py):** already satisfied — probed all 7
  runner hosts directly; `~/.local/bin/card_schema.py` is at the pinned
  sha256 (`f1b81fa3…557d6`) everywhere, and `dispatch_repos.py` carrying
  `ansible_disposition_gap` is in both `~/.local/bin` and each exec
  checkout. No ansible run was needed; the fail-open path is closed.
- **Step 2 (backfill):** live scan found **136 offenders** (7 queued =
  A1, ~129 backlog/review = A2). The 7 queued cards got real triage
  dispositions (all were repo-build/ops-data cards — honest `na:` with
  specific reasons). The remaining 132 got the runbook's option-(b)
  stamp `na: predates OPS-3150 gate — triaged on next touch` via
  board-api `/card-set`. Final live scan: **0 offenders**.
- **Step 3 (flip):**
  - `kanban-dispatch` (idc03): `KANBAN_ANSIBLE_GATE: 'strict'` added to
    the ssot.jobs.yml `env:` block, rendered to
    `systemd/generated/idc03/kanban-dispatch.service`, installed live on
    idc03 + `daemon-reload` (2-min timer picks it up; oneshot, no
    restart needed).
  - `runner-agent` (7 hosts): `ansible-gate.conf` drop-in
    (`Environment=KANBAN_ANSIBLE_GATE=strict`) declared via
    `runner_lane_dropins` — group_vars/all default + the same key inside
    the host_vars dicts of con01/mn01/tony-omen (host dicts replace,
    not merge). Applied with `scripts/ansible-run.sh
    playbooks/runner-lane.yml` (6 remote hosts; con01 written locally,
    byte-identical, since con01 can't ssh to itself).
  - `runner-lane.yml` hosts pattern tightened to
    `all:!disabled:!macos:!phones` — the new fleet-wide dropin default
    would otherwise write a meaningless drop-in and fail the unit
    restart on chaba-phone (Termux, no systemd).
- **Step 4 (verify):** test card `test-ansible-gate-strict-verify`
  (OPS-3245) queued with infra spec + no `ansible:` → held: defer notes
  from idc02, idc03, con01, tony-macbook, tony-dell runners
  ("`<host>` defers: ansible-first gate: …"). After stamping
  `ansible: na:`, `/queue` flipped it to `eligible: [con01,
  tony-macbook]` with only capacity blocks remaining — claim proceeds.
  Test card retired to archive.
- **Step 5 (rollback):** documented — set warn/remove + re-run
  runner-lane.yml / re-render kanban-dispatch; env-read at process
  start, no code change.

### Verification evidence

- `systemctl --user show runner-agent.service -p Environment` on all 7
  hosts contains `KANBAN_ANSIBLE_GATE=strict`; same for
  kanban-dispatch.service on idc03.
- runner-lane.yml `--check --diff` re-run post-apply: `changed=0`
  everywhere reachable (idempotent).
- Board scan post-backfill: 0 `ansible_disposition_gap` offenders
  across 1219 live cards → A1/A2 will report empty on the next
  board-invariants run (00:37; the test card's violating window closed
  before it fired — predicate identical to the one the defer notes
  exercised).

### Caveats / known gaps

- kanban-dispatch was load-gated on every pass during verification, so
  its own defer path didn't fire live — runner-agent defer notes (same
  predicate, strict verb) carried the proof.
- kk-mac (macOS launchd, STAGED not fleet) not covered — runner-cap.yml
  plist path would need the env if it joins the claim fleet.
- Mass `na:` stamps are the runbook's lazy-but-honest option (b);
  per-card playbook dispositions accrue as cards are touched.
- Until this branch merges, idc03's installed kanban-dispatch.service
  is ahead of master's committed manifest — jobs-render-drift may flag
  it once; resolves on merge (installed file is byte-identical to this
  branch's render).

spec_coverage:
  - item: "1. DEPLOY card_schema.py fleet-wide FIRST (deploy-runner-tools.yml / audit)"
    status: done
    note: "verified already at pinned sha256 on all 7 runner hosts + gate-capable dispatch_repos — no run needed"
  - item: "2. BACKFILL dispositions (A2 count; prefer real triage for queued/active)"
    status: done
    note: "136 stamped via /card-set — 7 queued real-triaged, rest option-b na; live scan now 0"
  - item: "3. FLIP KANBAN_ANSIBLE_GATE=strict in kanban-dispatch + runner-agent units, deploy, restart"
    status: done
    note: "ssot.jobs.yml env + rendered unit installed on idc03; ansible-gate.conf drop-in on all 7 hosts via runner-lane.yml; env verified live"
  - item: "4. VERIFY: test card held w/ visible reason, then ansible: na: → claim proceeds, /queue wait-reason"
    status: done
    note: "OPS-3245 held with per-host defer notes; post-stamp /queue eligible [con01,tony-macbook]; card retired"
  - item: "5. ROLLBACK path documented"
    status: done
    note: "warn/off + restart, no code change — in job doc + ssot.jobs.yml note"
  - item: "DONE WHEN: strict active fleet-wide, violating card held w/ visible reason, A2 trending down"
    status: done
    note: "strict on all claim surfaces; OPS-3245 held+released proven; A2 count = 0"

lessons:
  - "con01 cannot ssh to itself (publickey denied) — ansible from a con01 worktree leaves con01 unreachable; apply its drop-ins locally byte-identical to the template and note it."
  - "host_vars dicts REPLACE group_vars (no hash merge) — a fleet-wide runner_lane_dropins default must be duplicated into every host_vars that already defines the dict (con01/mn01/tony-omen)."
  - "runner-lane.yml's all:!disabled:!macos scope includes chaba-phone (Termux, no systemd) — any fleet-wide dropin default needs :!phones or the play fails on the phone when unfrozen."
  - "kanban-dispatch on idc03 is a timer-oneshot: daemon-reload alone applies new Environment= — no restart needed, next 2-min fire picks it up."
  - "board-api /card-set admits `ansible` as a meta key on ANY card (even running) — the whole 136-card backfill was ~140 POSTs, no flock races."
