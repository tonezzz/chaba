# Dispatch outcome — chaba-phone-parallel-session-collisions

Card: `chaba-phone-parallel-session-collisions` (OPS-3313)
Worktree branch: `dispatch/20261230-013106-2026-12-24-two-sessions-on-cha`

## What changed

- `.devin/skills/card-ops-sweep/SKILL.md` — added a "Shared-resource
  surfaces (serialize across repos)" subsection to Queue planning. The
  collision matrix previously only caught same-file / same-host
  collisions; it now names chaba-phone build/publish/install as a
  single-writer surface (2026-12-24 incident: push rejection from a
  branch checked out in the dell copy, vc70 adb side-install causing
  VERSION_DOWNGRADE on channel vc68/69 publishes, rebase races). Any
  card whose spec touches chaba-phone / APK publish / `adb install` /
  version codes must serialize via `queue after <id> merges` comms
  notes, and the doc records the preferred conventions (per-session
  `phone/<card-id>` branches, publish only from the tony-dell sync
  point, adb side-installs must not outrun the channel floor).
- `docs/ssot/jobs/kanban/2026-12-30-chaba-phone-parallel-session-collisions.yml`
  — runbook: incident analysis, decision (two-layer fix), rejected
  alternatives, verification, re-enable/escalation runbook, lessons.

## Result

- Card-ops layer of the fix is implemented and documented (the
  "serialize chaba-phone work via card-ops collision check" option from
  the spec).
- The phone-repo layer (per-session branch naming, adb side-installs
  writing the channel floor, or a publish mutex) cannot be landed from
  this worktree — chaba-phone is a foreign repo, dispatch-guard blocks
  push, and the build checkouts live on tony-dell/tony-omen. Raised as
  a board request with three options and a recommendation (per-session
  branches + tony-dell-only publish + adb floor write).
- `publish-apk.sh` channel monotonicity (`vc = max(gitCount,
  channelVc+1) + EXTRA_OFFSET`) was already live per the card spec —
  verified as the existing mitigation, not re-implemented (it lives in
  chaba-phone).

## How to verify

- `git show` this branch: SKILL.md subsection + jobs yml.
- Card comms: request `card-ops-serialization-is-now-documented-f92396`
  on the card carries the three options; Tony's answer lands in
  answers.jsonl / card requests.
- After merge, the next batch queue touching chaba-phone cards should
  show `queue after <id> merges` sequencing per the new SKILL.md rule.

spec_coverage:
  - item: "serialize chaba-phone work via card-ops collision check"
    status: done
    note: "SKILL.md shared-resource surfaces subsection + jobs-yml runbook — chaba-phone cards now serialize via queue-after-merge comms notes"
  - item: "per-session branches"
    status: partial
    note: "documented as preferred convention in SKILL.md/runbook; actual chaba-phone branch-naming change needs operator handoff — board request raised"
  - item: "adb side-installs writing channel floor"
    status: partial
    note: "documented as requirement ('must not outrun the channel floor'); enforcement lives in chaba-phone — board request raised"
  - item: "proper fix options decision"
    status: partial
    note: "card-ops option implemented; phone-side option awaiting Tony's board answer (request f92396)"

lessons:
  - "card-ops collision check is procedural only (SKILL.md + comms 'queue after <id> merges') — no machine-enforced resource lock exists; serialization depends on the planner reading the skill."
  - "chaba-phone deliverables from a chaba worktree are necessarily docs/skills + a board request — the repo is foreign, push is guard-blocked, and build checkouts are unreachable."
  - "publish-apk.sh monotonicity (vc=max(gitCount,channelVc+1)+EXTRA_OFFSET) already prevents VERSION_DOWNGRADE; it does not prevent push rejections or rebase races — ordering is still a planning problem."
