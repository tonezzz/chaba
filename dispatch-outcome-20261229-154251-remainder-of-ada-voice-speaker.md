# Dispatch outcome — speaker-gate spec-gap gen=3: fleet re-verified + soak datapoints on 3 more lanes

Card: `ada-voice-speaker-gate-ambient-audio-bef-e5a-spec-gap-6a9cbe` (gen=3, run=2)
Parent chain: `ada-voice-speaker-gate-ambient-audio-bef-e5a1d0` → gen=1 → gen=2 (`...-spec-gap-ed7dd8`)
Host: idc02 · Branch: `dispatch/20261229-154251-remainder-of-ada-voice-speaker`

## Task

Deliver ONLY the uncovered spec item declared by dispatch
20261229-132952-remainder-of-ada-voice-speaker:

- Roll out shadow first, watch a day, then enforce per-lane

## What I did (verified live on idc03 ~15:44–15:47 +07)

**Re-verified fleet state.** `ADA_SPEAKER_GATE=shadow` still in
`/proc/<MainPID>/environ` on ALL SIX units (ada-ha-tony:8002,
ada-ha-ada:8006, ada-kk:8007, ada-chaba:8008, ada-guest:8011,
ada-ai-kraut:8003); `/api/health` ok=true ×6; zero live voice sessions at
check time. ada-voice checkout moved to `b798a64` (main advanced via
unrelated doc merges; gate code unchanged).

**Added the missing per-lane soak datapoints.** Gen=2 proved the shadow
decision path on :8006/:8011 only. Ran `/tmp/gate_smoke.py`
(voice-other.pcm, 20s stream, per-lane env API key) on the three lanes
with no decision data — all idle-checked first (zero journal activity
10min prior):

- :8002 `ada-ha-tony` session `7e646d8127` 15:45:48→15:46:11 —
  `speaker gate=shadow` → `decision=hold` → `hold -> pass
  (hold_timeout)` + `timeout_pass` at ~3s → `pass`; normal assistant
  audio flowed; `speaker_unrecognized` best_score 0.38.
- :8007 `ada-kk` session `776c71310d` 15:45:58→15:46:17 — identical
  sequence, Kaewta persona responded normally.
- :8003 `ada-ai-kraut` session `1806f64612` 15:46:09→15:46:28 —
  identical sequence.

**5/6 lanes now have a verified shadow decision cycle in the journal.**

**Found: :8008 ada-chaba voice is down on a billing cap, not the gate.**
Smoke session `bbdb375686` armed `speaker gate=shadow` 15:46:08 then
`provider.connect()` failed — lane 'chaba' Gemini key hit monthly
spending cap; lane_budget latched key `…e366` for 2026-12 (fails voice
connects locally until 2027-01-01 rollover, rekey, or
`data/lane-budget.json` removal). Pre-existing issue — added evidence
comment to card `gcp-ai-studio-billing-balance-negative-0-76c04d`.

**Soak reality check.** Still ZERO organic voice PCM fleet-wide today —
the only real-user session (:8002 `20c3233751`, 12:34, caller
user-tonezzzz) was text-mode (channel=line, no audio). All five
decision datapoints are `timeout_pass→pass` (correct for unrecognized
non-media fixture); no person-pass or media-drop verdicts exist in prod
yet — those need organic enrolled-speaker/media audio.

**Updated the runbook**
`docs/ssot/jobs/ada/2026-12-29-speaker-gate-shadow-rollout.yml`:
`gen3_update_2026-12-29_1544` block with re-verification, the three new
smoke transcripts, soak status, and a per-lane enforce-eligibility
matrix (wall-clock 24h: :8006 ~20:05 tonight; :8002/:8007 ~08:31
tomorrow; :8008/:8011/:8003 ~13:37 tomorrow — with the caveat that
soak means voice-usage data, not wall-clock, and :8008 is doubly blocked
by the billing cap).

## Result

- Shadow rollout: **still fleet-complete**, re-verified live.
- Shadow observability: **5/6 lanes** now have journal-verified
  hold→timeout_pass→pass cycles (was 2/6).
- Watch-a-day + enforce: **still time- and usage-gated** — cannot
  complete in-session. Earliest wall-clock eligibility :8006 ~20:05
  +07 tonight, but per runbook the enforce call should weigh
  decision-data coverage; zero organic voice usage so far means the
  real soak clock just started.

## How to verify

```
ssh idc03 'for u in ada-ha-tony ada-ha-ada ada-kk ada-chaba ada-guest ada-ai-kraut; do
  pid=$(systemctl --user show $u -p MainPID --value);
  tr "\0" "\n" </proc/$pid/environ | grep ADA_SPEAKER_GATE; done'
# all six: ADA_SPEAKER_GATE=shadow
ssh idc03 'journalctl --user -u ada-ha-tony --since "15:44" | grep speaker-gate'
# session=7e646d8127: hold -> timeout_pass -> pass (same pattern on
# ada-kk 776c71310d, ada-ai-kraut 1806f64612)
ssh idc03 'journalctl --user -u ada-chaba --since "15:44" | grep -E "speaker gate=|spending cap"'
# gate armed then 1011 billing cap — lane_budget latch, pre-existing
for p in 8002 8003 8006 8007 8008 8011; do curl -s 127.0.0.1:$p/api/health | jq .ok; done
# all true (run on idc03)
```

Rollback any lane: `ADA_SPEAKER_GATE=off` in its env file +
`systemctl --user restart <unit>`; `.bak-20261229-speaker-gate` copies
preserve pre-change files (runbook has the full lane→env map).

spec_coverage:
  - item: "Roll out shadow first, watch a day, then enforce per-lane"
    status: partial
    note: "shadow rollout re-verified fleet-complete 15:44 +07 (6/6 lanes ADA_SPEAKER_GATE=shadow in live env, health ok x6); watch-a-day advanced — added journal-verified shadow decision cycles on :8002 (7e646d8127), :8007 (776c71310d), :8003 (1806f64612) so 5/6 lanes have soak datapoints; :8008 blocked by pre-existing Gemini billing cap (lane_budget latched, voice down until 2027-01-01/rekey — evidence posted to gcp-ai-studio-billing card); enforce remains time+usage-gated — earliest wall-clock :8006 ~20:05 +07 tonight but zero organic voice PCM today means decision-data soak just started; per-lane eligibility matrix + enforce runbook in docs/ssot/jobs/ada/2026-12-29-speaker-gate-shadow-rollout.yml"

lessons:
  - "Spec-gap remainder for a time-gated rollout item will keep re-carding until the gate matures — the useful dispatch output is per-lane soak datapoints + an exact enforce-eligibility matrix, not re-verifying the flag (already fleet-armed)."
  - "A /ws smoke doubles as a lane health probe: the :8008 smoke exposed that chaba lane voice is fail-closed on a Gemini monthly spending cap (lane_budget latch) — unrelated to the gate but worth surfacing; always check provider.connect() errors before blaming gate code."
  - "'Watch a day' for a voice gate means a day of actual PCM usage, not wall-clock: 20h armed + 2 smoke sessions ≠ soaked. Enforce readiness needs organic person-pass/media-drop verdicts which synthetic fixtures cannot produce."
  - "lane_budget latches a capped Gemini key per lane until period rollover/rekey — the latch warning names the lane and key suffix; check it before assuming a lane outage is a code regression."
