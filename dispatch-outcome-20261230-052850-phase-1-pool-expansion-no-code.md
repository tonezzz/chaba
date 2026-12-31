# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 14

Card: opencode-lane-capacity-expansion-grow-ca-9b8d90
Branch: dispatch/20261230-052850-phase-1-pool-expansion-no-code
Date: 2026-12-29 ~22:50Z / 2026-12-30 05:50+07, host: mn01

## What this attempt did

1. Re-verified every phase live (fresh probes, not copied forward).
2. **Phase 5 partial restore EXECUTED** — the first real change since
   attempt 9: direct upstream probes showed `gemini-3.5-flash` healthy
   again on FREE_KEYS_01/_04/_09/_10 (HTTP 200) while _02/_03 still
   failed (curl 000 x3 each). Restored those four legs into the
   `gemini-3.5-flash-free` group in BOTH the live idc02 config
   (`~/.config/litellm/config.yaml`, backup at
   `config.yaml.bak-ops3530-20261229-2245`) and the repo SSOT
   `stacks/idc02/litellm/config.yaml`, restarted `litellm.service`
   (active, `/health/liveliness` OK ~40s post-start), and verified a
   real `gemini-3.5-flash-free` chat completion returns HTTP 200
   through the gateway. Group is now 8 legs: _01,_04,_05,_06,_07,_08,
   _09,_10 (_02/_03 deliberately excluded — see below).
3. Re-audited Phase 6 executor pins — unchanged, all three remaining
   pins are on ineligible work.

## Live state verified this session (fresh, ~22:30–22:50Z)

- **Lane stages** (`~/.local/state/opencode-lane/stage.json`):
  idc02=S3 (S3 jobs=52), con01=S3 (6), mn01=S3 (6, local),
  tony-omen=S3 (6), tony-dell=S3 (0 jobs — promoted, idle);
  idc03 has no lane state (not a pool member — expected).
- **Pool env**: `OPENCODE_STAGED_LANE_HOSTS=
  idc02,con01,mn01,tony-omen,tony-dell` + `OPENCODE_LANES=1` +
  `OPENCODE_BIN` live in runner-agent env on all five hosts
  (systemctl show per-host; mn01 runner-agent is timer-driven —
  inactive between polls is normal).
- **Queue**: 18 backlog cards carry `action.lane_envelope`
  (executor=opencode): 17× ops-readonly + 1× doc-draft, all
  stage<=S3, task_class read_only/report — claimable by any S3 host.
  Phase-1 done-condition (>=3 hosts) exceeded: S3 jobs_completed on
  4 hosts (idc02=52, con01=6, mn01=6, omen=6).
- **Phase 5 keys**: `GEMINI_FREE_KEYS_01..10` all populated
  (len=53) in `~/.config/secrets/mddb-gemini.env` on BOTH idc02 and
  idc03 (values never read/printed).
- **Upstream probes (fresh, direct generateContent)**:
  - gemini-3.5-flash: _01=200, _02=000(x3), _03=000(x3), _04=200,
    _09=200 (503 then 200 on retry), _10=200
  - gemini-3.5-flash-lite: _01=200
  - litellm gateway post-restore: `gemini-3.5-flash-free` chat
    completion HTTP 200 (upstream still flaps 503 "high demand" on
    some legs — exactly what the 8-key pool absorbs; router retries
    across deployments).
- **Phase 4 profile**: `evals/opencode-lane/profiles/branch-code/
  profile.yml` = `status: enabled`, `unattended: false`,
  `stages: [S5]`, `verifier: independent_devin`,
  `model.default: litellm/or-deepseek-v4-flash` (Tony's answered
  cheap-strong pick). Enabled but unservable — no host at S5.

## Phase 3 / Phase 4 gate status

- Tony answered `phase-3-s4-unblock-ops-3545-tool-denial-d992f7` at
  04:31+07: **"tony-fasttrack — I run lane_gate fast-track S3->S4 on
  idc02 myself."** OPS-3545 fix (a240b8aa) merged ~41h ago. As of
  ~22:40Z idc02 stage.json still reads **S3** — the fast-track has
  not landed. Phase 3 remains Tony-owned; spec-gap card
  `opencode-lane-capacity-expansion-grow-ca-9b8d90-spec-gap`
  (column review) carries the remainder.
- Phase 4 (S5 branch_code unattended flip + promote evidence)
  follows S4; model pick on record = litellm/or-deepseek-v4-flash.

## Phase 5 remainder (explicit)

- _02/_03 flash legs stay OUT of flash-free until the ~07:00Z daily
  quota reset — re-probe then and add if 200 (one-line config add,
  same pattern as this commit).
- _06 returns 401 "API key not valid" on every model — leg stays
  wired (cooldown parks it) but Tony should re-mint/rotate _06 in
  AI Studio.
- Live idc02 config and repo `stacks/idc02/litellm/config.yaml` are
  now identical (the scp'd repo file also picked up the newer
  _07/_08 comment wording that was live-only).

## Phase 6 audit (re-run, unchanged conclusion)

Same three `executor: devin` pins as attempt 13, all CORRECT — none
of their cards fit the S3 read_only/report window:

| producer | card class | why the pin stays |
|---|---|---|
| scripts/ops/conformance-frontier.py:584 | conformance-sweep | writes `docs/reports/conformance/verdicts/*.json` — needs S4 roots; unpinning now mass-produces envelopes that fail admission. Correctly sequenced behind Phase 3. |
| scripts/lessons-audit.py:303 | lesson-polish | mutates lesson files — not read_only/report. |
| scripts/trading/trl_stage.py:337 | TRL lifecycle | branch_code-class, needs S5. |

No-pin producers (triage-timer-alert-batch, retry-storm-watch,
job-emit, auto_dispatch_batch, timer-sentinel) verified clean in
attempt 13; nothing changed since. Zero eligible producers → audit
is the deliverable, no code change warranted.

## spec_coverage

```yaml
spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified 22:35Z: S3 on all 5 pool hosts (superset incl. tony-dell); env live fleet-wide; S3 jobs_completed on 4 hosts; 18 claimable backlog envelopes"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; queued read-only cards stop falling back to executor=devin"
    status: done
    note: "8-profile set live in dispatch_repos.py:956 + runner-agent.py:4571 (doc-draft, info-find, mddb-sequence, gs-capture-eval admitted; ops-remote-read/proposal-only excluded w/ verified justification); classes+guards unchanged"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "idc02 still S3 at 22:40Z; Tony claimed the fast-track himself at 04:31+07 — not yet run; remainder on spec-gap card (review)"
  - item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "profile enabled supervised-only (unattended:false, stages:[S5], independent_devin verifier, deepseek default = Tony's pick); unattended flip + S5 promotion await Phase 3"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08 in new AI Studio projects; restore exhausted _01.._04/_09/_10 flash-free legs after ~07:00Z reset"
    status: partial
    note: "keys minted+wired (01..10 on idc02+idc03); this session restored healthy legs _01/_04/_09/_10 into flash-free live+repo and verified 200 through litellm; _02/_03 still failing pre-reset, _06 invalid — remainder is a post-07:00Z re-probe"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin; leave executor unset where eligible"
    status: done
    note: "re-audited: same 3 devin pins (conformance-frontier, lessons-audit, trl_stage) all on ineligible work; zero unpin changes warranted"
```

## How to verify

- `ssh <host> 'cat ~/.local/state/opencode-lane/stage.json'` →
  current_stage per host (mn01: read local file)
- `ssh <host> 'systemctl --user show runner-agent.service -p
  Environment'` → OPENCODE_STAGED_LANE_HOSTS
- `curl -s https://idc03.taila0626a.ts.net:10000/cards` → filter
  `action.lane_envelope` for staged pool cards
- idc02: `grep -c "model_name: gemini-3.5-flash-free"
  ~/.config/litellm/config.yaml` → 8; chat completion on
  `gemini-3.5-flash-free` → 200
- Prior verification docs: dispatch-outcome-20261230-045035-*.md
  (attempt 13, merged), stranded attempt-12 doc on
  origin/dispatch/20261230-015922-*

lessons:
- [opencode-lane-capacity] Direct per-key generateContent probes are
  necessary but NOT sufficient for leg restore — upstream gemini-3.5-
  flash flaps 503 under load; verify through the litellm gateway after
  restart (router absorbs per-leg failures, raw probe success ≠
  sustained health).
- [opencode-lane-capacity] `systemctl --user restart litellm.service`
  on idc02 takes ~40-70s to serve again (SIGTERM needs SIGKILL after
  10s, then ~70s config load) — don't declare failure on an early
  empty curl; poll /health/liveliness.
- [opencode-lane-capacity] mn01 has no ssh alias for itself (host key
  failure) — read ~/.local/state/opencode-lane/stage.json locally;
  runner-agent is timer-driven there so `is-active`=inactive between
  polls is normal, not a fault.
- [opencode-lane-capacity] Live idc02 litellm config can drift ahead
  of repo comments — diff before editing; scp'ing the repo file over
  live reconciles both directions safely when only comments differ.
