# Dispatch outcome — opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap-spe

Date: 2026-12-22 · Runner: idc02 (devin-task-20261222-155614-remainder-of-opencode-lane-ena) · Attempt 4 on the same 2 spec items.

## What I did

Re-verified the full lane state live (host stage.json files, /queue verdicts,
runner journals, board-api cards) and refreshed the two stale SSOT notes in
`docs/ssot/infrastructure/ssot.audit.hosts.yml` (idc02 quota-resolved,
con01 re-verified). Posted status comms on this card and a visibility bump on
the KNB-2780 program card, and raised request
`both-uncovered-spec-items-con01-consumer-1599b5` mirroring the open
`con01-s1-canary-or-fasttrack` decision.

## Verified live state (2026-12-22 ~16:10 +07)

- **idc02**: opencode-lane `stage.json` = **S3**; quota fix is LIVE —
  `lane_gate` S3 `quota: 20 -> None` (commit `a8fcfd65f1c`, card OPS-3027
  done 15:44) present in exec checkout `~/CascadeProjects/chaba` @ ccee4519f17,
  which is what `runner-agent._devnest_script()` resolves. `jobs_completed.S3=1`
  post-correction → staged claims admit again. idc02 is currently the ONLY
  pool member serving unattended staged free_lane claims.
- **con01**: `stage.json` = **S1**, `jobs_completed {S0:6}` — unchanged since
  12-20. OPENCODE_LANES=1 + OPENCODE_BIN + pool membership (KNB-2779) all live.
  `s1-opsread-con01-20261220.yaml` + all 5 `s2-pilot-*-con01.yaml` lint clean;
  `opencode_profiles.py preflight` model_route ok (litellm
  gemini-3.5-flash-lite via 100.102.134.91:4000). Fleet brake clear
  (`/brake` families:{} — idc02's opencode hold expired 16:00).
- **mn01 / tony-omen / tony-dell / kk-mac**: OPENCODE_LANES=1 groundwork
  (mn01+omen via opencode-lane.conf 12-20; dell inherits it inside
  jev-lane.conf) + opencode binaries, but `stage.json` absent → **S0** and
  NOT in `STAGED_LANE_HOSTS {idc02,con01}` → cannot claim lane_envelope cards.
- **idc03 / tony-macbook**: OPENCODE_LANES=0.
- **Queue**: no card currently carries a staged `action.lane_envelope`.
  `devin-lane-rate-limit-governance` (KNB-2301) declares executor=opencode but
  has no envelope — held on every host (and it is a code-change card the
  read-only staged window could never serve anyway). Pilot cards
  (`opencode-pilot-20261220-*`) carry author envelopes pinned target_host=idc02
  but sit unqueued in backlog.

## Why the spec items are still not-done — the single blocker

con01's lane must reach **S3** before any unattended staged envelope admits
there. The ladder is per-host qualification evidence and cannot be shortcut:

- **S1→S2** requires ≥1 canary job with `human_minutes > 0` recorded — a hard
  promote-gate check (`lane_gate.py` review, "S1 requires recorded human watch
  on every canary"). `human_minutes` is only produced by the interactive
  `--supervised --human-observer` attestation in `opencode_profiles.py`
  (`confirm_human_watch`); the runbook forbids attesting on an observer's
  behalf without consent, and no delegated/agent-observer code path exists.
  → **Only Tony can run it** (~5 min on con01; exact commands in the request).
- **S2→S3** then needs the 5 pre-staged `s2-pilot-*-con01.yaml` jobs, each
  finalized with an `independent_devin_attestation/1` certificate
  (`opencode_profiles.py finalize-review`; idc02's 12-19 S2 run is the
  precedent — attestation.json files exist under
  `evals/opencode-lane/runs/s2-pilot-*-idc02-20261219-*/`).
- Only at S3 does `admit()` stop denying `supervised_required` (S1) /
  `weak_verifier` (S2) for the unattended staged envelopes — verified by probe
  on 12-22 14:10 and unchanged since.

Requests open: `con01-s1-canary-or-fasttrack` on KNB-2780 (since 14:11) and
`both-uncovered-spec-items-con01-consumer-1599b5` on this card. Tony answered
the earlier 12-20 request ("Tony watches the canary now") but the canary never
ran — `stage.json`/`metrics.jsonl` show no S1 records.

## Deliverables this dispatch

- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — idc02 runner-agent.service
  note updated (quota resolved, OPS-3027/a8fcfd65f1c live, con01-only-remaining-
  gap); con01 note refreshed with 16:10 re-verify + lint-clean evidence.
- Card comms: status on this card; visibility bump on
  `opencode-lane-promote-con01-lane-stage-s-f4f0d3`.
- Board request `both-uncovered-spec-items-con01-consumer-1599b5` (options +
  suggested=run the canary).

## How to verify

- `ssh con01 'python3 -c "import json;print(json.load(open(\"~/.local/state/opencode-lane/stage.json\".replace(\"~\",\"/home/tony\")))[\"current_stage\"])"'` → flips S1→S2 after the watched canary + review/promote.
- `curl -s https://idc03.taila0626a.ts.net:10000/queue` → a staged free_lane card should show con01 (not just idc02) eligible once S3 lands.
- `journalctl --user -u runner-agent.service` on con01 → claim + `executor=opencode provider=litellm` comms line = consumer proof.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "con01 lane still S1; unattended staged envelopes deny supervised_required until S3. Sole gate = human-watched S1 canary (open request on KNB-2780 + this card). Verified no claim possible: _staged_lane_defer probes admit() -> transient defer, no attempt burned."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: not-done
    note: "Only idc02 (S3, quota now uncapped) serves unattended staged claims; con01 S1 + mn01/omen/dell/kk-mac S0-non-pool + idc03/macbook OPENCODE_LANES=0. Same single blocker as above; also no lane_envelope card is currently queued to claim even on idc02."

lessons:
  - The S1->S2 promote gate hard-requires human_minutes>0 per canary record (lane_gate.py review ~line 1097); human_minutes only comes from the interactive --supervised --human-observer attestation — there is NO delegated/agent-observer path, so every remainder dispatch will stay blocked until Tony runs the ~5min canary.
  - prepare_profile_dispatch forces unattended=True (runner-agent.py ~4313) and rejects unattended:false envelopes (~4277) — an author-staged supervised envelope would pass the claim probe then fail loudly at start; don't try to sneak a supervised card through the staged window.
  - runner-agent resolves scripts/devnest/* from ~/CascadeProjects/chaba (the exec checkout) via _devnest_script fallback — a lane_gate.py change is live fleet-wide as soon as repo-sync lands it; verify the checkout HEAD, not just the merge.
  - Queue-time lane_envelope staging is skipped entirely when action.executor is already declared (board-api.py ~2232) — executor=opencode cards must author their own envelope or they hold forever (devin-lane-rate-limit-governance is the live example).
  - ssot.audit.hosts.yml lane-state notes go stale within hours during active lane work — the idc02 note still claimed 'quota decision pending' ~30min after OPS-3027 merged; re-verify stage.json + checkout HEAD before trusting note text.
