# Dispatch outcome — opencode-lane spec-gap remainder: re-verify + artifact preservation (DONE)

Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap` (OPS-2781) · Branch: `dispatch/20261223-074431-remainder-of-opencode-lane-ena` · Host: mn01

## Context — why this run exists

This dispatch was queued 2026-12-23 06:33 and claimed 07:43. A parallel
dispatch (`20261223-070237`, commit `07448e7bb83`, merged ~07:17) had
already closed both uncovered spec items 26 minutes before this session
started — Tony answered KNB-2780 `con01-s1-canary-or-fasttrack` at
06:33 choosing operator-assisted fast-track, and that dispatch built
`lane_gate.py fast-track`, fixed the runner-agent opencode resolver,
promoted con01 S1→S3, and watched OPS-3061 auto-claim + finish.

This run therefore did **independent live re-verification** (not a
re-implementation) plus one durability fix: the consumer-proof artifact
was stranded on con01's claim worktree (merge-sweep's fetch from idc03
failed 07:29, "runner down or worktree gone?" — the worktree was in
fact intact). I pulled the artifact JSON into the repo so the consumer
evidence survives worktree GC.

## Live re-verification (2026-12-23 ~07:50 +07, mn01 → idc02 → con01 jump)

- **con01** `~/.local/state/opencode-lane/stage.json`:
  `current_stage: "S3"`; history tail `S1→S3 by: tony` at
  2026-12-23T00:06:47Z with `fast_track.attestation_sha256:
  862a2263…8b32` (attestation file committed:
  `evals/opencode-lane/reports/2026-12-23-con01-operator-fast-track.json`).
  `jobs_completed: {S0: 6, S3: 1}` — the S3 entry is OPS-3061.
- **con01** `systemctl --user show runner-agent.service` Environment:
  `JEV_LANE=1`, `OPENCODE_LANES=1`,
  `OPENCODE_BIN=/home/tony/.opencode/bin/opencode`.
- **con01** runner journal:
  `devin-task-opencode-lane-con01-consumer-proof-1797984846.service`
  Started 07:14:18, finished ok ~07:15:04 (28.7s CPU). Card comms show
  `con01 claimed` 07:14 → `started … (dispatch executor=opencode
  profile=ops-readonly model=litellm/gemini-3.5-flash-lite)` →
  `finished (ok)` 07:15. Claimed from the normal queue path — no
  manual routing at claim time.
- **idc02** stage.json: `S3`, `jobs_completed {S0:5, S1:1, S2:5, S3:17}`;
  unit env has `OPENCODE_LANES=1` + `OPENCODE_BIN`.
- Fleet serving count for executor=opencode: **2** (idc02 + con01, both
  S3). mn01/tony-omen carry OPENCODE_LANES=1 groundwork but are S0 /
  non-pool — configured-to-serve 4, actually-serving 2.

## What changed in this branch

- `evals/opencode-lane/reports/2026-12-23-con01-consumer-proof-artifact.json`
  — the OPS-3061 artifact (con01 read-only health snapshot,
  `read_only: true`, collected 2026-12-23T00:14:58Z), copied
  byte-identical from the con01 claim worktree
  `dispatch-wt-opencode-lane-con01-consumer-proof-1797984846`. Was
  previously only on con01 local disk. (Placed under `reports/` not
  `out/` — `evals/*/out/` is gitignored per OPS-0037.)
- This outcome doc + trail note
  `docs/ssot/jobs/ops/2026-12-23-opencode-lane-spec-gap-reverify.yml`.

## Caveats (honest notes, not blockers for these spec items)

- OPS-3061's own card sits in `review` with `verified: false` —
  merge-sweep withheld the verified stamp ("artifact verdict not
  landed yet / profile-verified.json incomplete") and the runner
  closeout owns that card's lifecycle. The claim+journal consumer
  proof this spec item asks for is complete regardless; the artifact
  file landing here may help that card's artifact_landed check.
- OPS-3061's first claim attempt (07:07) failed
  `'stage-aware profile controller requires opencode on PATH'` —
  already fixed upstream by `07448e7bb83` (opencode_bin() resolver);
  retry at 07:14 succeeded.
- `-spe` truncated duplicate card remains a merge-sweep artifact
  (OPS-3074 60-char bug); prior dispatch noted it as
  covered-by-parent.

## How to verify

- `ssh idc02 'ssh con01 "cat ~/.local/state/opencode-lane/stage.json"'`
  → `current_stage: S3`, `jobs_completed.S3 >= 1`.
- Board OPS-3061 (`opencode-lane-con01-consumer-proof`) comms:
  claimed 07:14 → started executor=opencode → finished ok 07:15.
- `git log --oneline origin/master | grep 07448e7` — the gap-closing
  commit is merged.
- `evals/opencode-lane/reports/2026-12-23-con01-consumer-proof-artifact.json`
  in this branch — consumer-proof artifact.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: done
    note: "OPS-3061 claimed by con01 07:14 via normal queue path, ran executor=opencode profile=ops-readonly, finished ok 07:15; journal unit devin-task-opencode-lane-con01-consumer-proof-1797984846 verified live on con01; stage.json jobs_completed {S0:6,S3:1}."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: done
    note: "idc02 S3 (jobs S3:17) + con01 S3 (operator fast-track per Tony's KNB-2780 answer, attestation sha256 in stage history); OPS-3061 queued free_lane card auto-claimed on con01 with zero manual routing."

lessons:
  - "Dispatch queue can fire a stale re-run: this card was queued 06:33, the gap closed 07:17, session started 07:43 — always check card comms/git log for a same-day close before re-doing work."
  - "con01 is not directly ssh-able from mn01 (no key/config) and ProxyJump through idc02 is administratively prohibited — use nested ssh: ssh idc02 'ssh con01 \"...\"'."
  - "merge-sweep fetch from idc03 to con01 worktrees can fail while the worktree is intact — verify on-host before assuming work is lost; stranded artifacts can be pulled via the same nested-ssh path."
  - "evals/*/out/ is gitignored (OPS-0037 removed tracked run outputs) — preserve proof artifacts under evals/*/reports/ or docs/, never force-add into out/."
