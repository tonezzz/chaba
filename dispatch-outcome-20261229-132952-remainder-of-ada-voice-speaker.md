# Dispatch outcome — speaker-gate spec-gap gen=2: fleet shadow armed + first soak data

Card: `ada-voice-speaker-gate-ambient-audio-bef-e5a-spec-gap-ed7dd8` (gen=2, run=1)
Parent chain: `ada-voice-speaker-gate-ambient-audio-bef-e5a1d0` → gen=1 spec-gap
Host: con01 · Branch: `dispatch/20261229-132952-remainder-of-ada-voice-speaker`

## Task

Deliver ONLY the uncovered spec item declared by dispatch
20261229-084558-remainder-of-ada-voice-speaker:

- Roll out shadow first, watch a day, then enforce per-lane

## What I did (verified live on idc03 ~13:30–13:40 +07)

**Re-verified state.** ada-voice still ff-clean at `de6c5f2` ==
origin/main; gate code live. Shadow remained armed on :8002/:8006/:8007
(operator's staging), off on :8008/:8011/:8003. All six lanes idle —
zero live voice sessions (guest lane's 21 connections today were
9–25s reachability probes, last closed 10:49).

**Found a real gap: zero soak data.** The 5 :8002 sessions at 10:42
armed gates but the client sent no PCM (`frames_*=0`) — chaba-phone
only streams voiced frames, so "watch a day" needs actual speech, and
the shadow decision path had NEVER fired in prod.

**Proved the pipeline end-to-end.** Wrote `/tmp/gate_smoke.py` on
idc03 (streams `tests/fixtures/voice-other.pcm` as 1600B/50ms frames
over /ws with the lane's env API key) and ran it twice:

- :8006 session `93ea8b4df7` (13:35): `speaker gate=shadow` armed →
  `decision=hold` → `hold -> pass (hold_timeout)` + `timeout_pass` at
  exactly hold_s=3s → `pass` (guest_ok latch). Speaker ID ran in
  parallel, correctly produced only ambiguous/unrecognized verdicts.
- :8011 session `de8c3eaebc` (13:39): same hold→timeout_pass→pass on
  the guest lane; `speaker_unrecognized` event + normal greeting —
  shadow changed nothing audible.

**Completed the shadow rollout.** Armed `ADA_SPEAKER_GATE=shadow` on
the 3 remaining lanes (all verified idle first), restarted
`ada-chaba`/`ada-guest`/`ada-ai-kraut` ~13:36–13:37, confirmed
`/proc/<pid>/environ` on all six units + `/api/health` 200 ×6.
Env backups: `<env>.bak-20261229-speaker-gate` beside each edited file.

**Updated the runbook**
`docs/ssot/jobs/ada/2026-12-29-speaker-gate-shadow-rollout.yml`:
fleet-wide lane matrix, both smoke transcripts, reusable smoke script,
per-lane enforce readiness criteria + suggested order (:8006 first —
it has the most shadow data).

## Result

- Shadow rollout: **fleet-complete** (6/6 lanes, verified live).
- Shadow observability: **proven in prod** on 2 lanes (first real
  decision logs + counters exist now).
- Watch-a-day + enforce: **still time-gated** — organic soak ~0h;
  enforce is a per-lane env flip after ~24h clean shadow per lane.
  Earliest lane (:8006, armed 12-28 20:05) reaches 24h tonight ~20:05.

Side observation (not this card's scope): guest lane's post-session
summary path hit `429 RESOURCE_EXHAUSTED` on gemini-3.5-flash-lite at
13:39 — pre-existing quota issue, unrelated to the gate.

## How to verify

```
ssh idc03 'for u in ada-ha-tony ada-ha-ada ada-kk ada-chaba ada-guest ada-ai-kraut; do
  pid=$(systemctl --user show $u -p MainPID --value);
  tr "\0" "\n" </proc/$pid/environ | grep ADA_SPEAKER_GATE; done'
# all six: ADA_SPEAKER_GATE=shadow
ssh idc03 'journalctl --user -u ada-ha-ada --since today | grep speaker-gate'
# 13:35 session 93ea8b4df7: hold -> timeout_pass -> pass decisions
ssh idc03 'journalctl --user -u ada-guest --since today | grep speaker-gate'
# 13:39 session de8c3eaebc: same on guest lane
for p in 8002 8003 8006 8007 8008 8011; do curl -s 127.0.0.1:$p/api/health | jq .ok; done
# all true (run on idc03)
```

Rollback any lane: set `ADA_SPEAKER_GATE=off` (or remove line) in its
backend.env + `systemctl --user restart <unit>`; `.bak-20261229-speaker-gate`
copies preserve pre-change files.

spec_coverage:
  - item: "Roll out shadow first, watch a day, then enforce per-lane"
    status: partial
    note: "shadow rollout COMPLETE fleet-wide — all 6 lanes verified ADA_SPEAKER_GATE=shadow in live env 13:40 +07 (3 operator-armed, 3 dispatch-armed ~13:36 after idle-check; restarts clean, health 200 x6, env .bak copies kept); shadow pipeline proven end-to-end via two real-PCM smokes (:8006 93ea8b4df7, :8011 de8c3eaebc — hold->timeout_pass->pass + journal decision logs); 'watch a day' + per-lane enforce remain time-gated — organic soak ~0h, earliest 24h mark ~20:05 tonight on :8006; enforce runbook + readiness criteria in docs/ssot/jobs/ada/2026-12-29-speaker-gate-shadow-rollout.yml"

lessons:
  - "Shadow rollout ≠ soak data: gates armed on 5 sessions produced ZERO frames because chaba-phone only streams voiced PCM — verify the decision path actually fires (journal 'speaker-gate' lines) before trusting a soak window."
  - "A /ws smoke needs no scenario harness: websockets.connect + x-api-key from the lane's backend.env + 1600B/50ms PCM frames + 1.5s silence tail reproduces the client cadence; drain recv() concurrently or the connection stalls."
  - "/api/health .speaker_gate counters are per-live-session and vanish on close — journal 'speaker-gate shadow decision=' lines are the only durable soak record; snapshot health DURING a live session."
  - "Speaker model lazy-loads ~9s on first identify per lane process (ECAPA-TDNN) — first shadow session's early chunks see no verdicts; that's expected, not a gate bug."
  - "Guest lane runs gemini-3.5-flash-lite for post-session summaries and hit 429 quota exhaustion at 13:39 — unrelated to the gate but will recur until the daily reset; don't misread summary ERRORs as voice-path failures."
