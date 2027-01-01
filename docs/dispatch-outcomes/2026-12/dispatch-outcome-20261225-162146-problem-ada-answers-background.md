# Dispatch outcome — ada-voice-speaker-gate-ambient-audio-bef-e5a1d0

## Task

Stop Ada answering background audio (TV, other people, ambient Thai
speech) as phantom user turns. Verified problem 2026-12-25 on ada-ha
:8006 — Gemini VAD turns on non-user audio fired responses with real
tool calls every 8-14s.

## Repo note (important)

The dispatch meta said `repo: chaba`, but the code lives in the
**ada-voice** repo. Followed the established precedent
(dispatch/20261219-131111): created `./ada-voice-wt` inside this worktree
as a worktree of `~/CascadeProjects/ada-voice` on branch
`dispatch/20261225-162146-problem-ada-answers-background`, commit
`HEAD` (see `git -C ada-voice-wt log -1`). `git push` is BLOCKED by
dispatch-guard in this session — the branch is local-only; merge-sweep
or the operator must push/merge it into ada-voice `main` before
`deploy-ada.sh` can run (deploy-ada.sh is itself guard-blocked here).

## Design pick: A (pre-gate), not B

Option B (suppress response audio post-turn) was rejected on inspection:
phantom turns execute tools (market_quote, plan_day, hotmail_mail)
*during* the turn — suppressing TTS afterward does not undo billed tool
calls. The gate had to sit before `provider.send_audio()`.

## What changed (ada-voice-wt)

- `backend/speaker_gate.py` (new) — `SpeakerGate`, per-session
  hold|pass|drop state machine driven by speaker-ID chunk verdicts.
  HOLD buffers PCM (default 3000ms — must cover the 2s ID chunk +
  inference or guests time out before any verdict exists); person hit
  flushes+passes, media verdict drops, deadline passes (guest path,
  `guest_ok` latches). Soft-media streak (`ADA_SPEAKER_GATE_MEDIA_STREAK=2`)
  catches ambiguous-but-media-top chunks without muting on one borderline
  hit (the Tony-matched-media-profile incident). DROP keeps a 400ms
  resume tail; 3 neutral chunks or a person hit restores PASS. Stale
  speaker labels (>30s) re-arm HOLD. Modes off|shadow|enforce via
  `ADA_SPEAKER_GATE`; shadow runs the same machine, forwards all frames,
  logs `speaker-gate shadow decision=...`.
- `backend/speaker_id.py` — `_identify_scored_core` now returns a
  6-tuple adding best media name/score (previously dropped on ambiguous
  results — exactly the incident's 'identify ambiguous' case);
  `identify_scored_ex()` public; `SpeakerSession(on_chunk=)` hook fires
  the raw per-chunk verdict for every completed identification.
- `pwa_server.py` — gate constructed per voice session when
  `ADA_SPEAKER_GATE` is shadow|enforce; `browser_to_provider` routes PCM
  through `gate.feed()` (flushes chunked at 16KB); `/api/health` gains
  `speaker_gate` aggregated counters (frames/bytes pass|hold|drop,
  hold_flushes, media_drops, guest_timeouts, per-state counts).
- `.env.example` — ADA_SPEAKER_GATE* documented.
- `docs/ssot/jobs/ada/2026-12-25-speaker-gate-ambient-audio.yml` — job
  doc with flags, tunables, verification, rollback.
- `tests/test_speaker_gate.py` — 12 tests covering every spec case;
  `tests/test_speaker_id.py` patch targets moved to `identify_scored_ex`.

## Verification

- `pytest tests/test_speaker_gate.py` — 12/12 pass.
- Speaker suite (`test_speaker_id`, `test_speaker_profiles_tool`,
  `test_speaker_file_input`, `test_speaker_match_endpoint`) — 127 pass.
- `scripts/tool-lint.py` — clean (68 pre-existing warnings).
- Full `pytest tests/` — **2253 passed, 8 skipped** (ad-hoc venv on
  con01; the deploy gate re-runs it on idc03 anyway).
- Not verified live: no deploy possible from this session (guard).

## Remaining (post-merge ops)

1. Merge `dispatch/20261225-162146-problem-ada-answers-background` into
   ada-voice `main`, run `deploy-ada.sh` on idc03 per repo AGENTS.md.
2. Set `ADA_SPEAKER_GATE=shadow` on the ada-ha units first; watch
   `/api/health` `speaker_gate` counters + journal transitions ~1 day.
3. Flip to `enforce` per-lane via unit env. Rollback = unset/`off`.

spec_coverage:
  - item: "Ambient/non-user audio must not produce user turns (goal)"
    status: done
    note: "pre-gate implemented; media verdicts drop frames before send_audio — pending live shadow soak"
  - item: "Option A pre-gate or B turn-gate — pick after reading code"
    status: done
    note: "chose A; B rejected because phantom turns execute tools before response suppression"
  - item: "Guests/unenrolled speakers must still work"
    status: done
    note: "hold deadline -> pass + guest_ok latch; test_unknown_speaker_passes_after_timeout"
  - item: "TTS-echo bleed suppression not regressed"
    status: done
    note: "prov_active/audio_draining feed-suppression untouched; gate only wraps send_audio"
  - item: "ADA_SPEAKER_GATE=off|shadow|enforce flags"
    status: done
    note: "gate_mode() + per-session construction; default off"
  - item: "Metrics: log gate decisions; counter in /api/health"
    status: done
    note: "speaker-gate transition + shadow decision logs; /api/health speaker_gate block"
  - item: "Tests: media->no frames enforce; unknown passes timeout; enrolled passes; shadow forwards+logs"
    status: done
    note: "tests/test_speaker_gate.py 12 tests, all spec cases covered"
  - item: "Deploy per repo AGENTS.md: tool-lint + pytest green, deploy-ada.sh on idc03"
    status: partial
    note: "gates green locally; push+deploy guard-blocked — branch awaits merge-sweep/operator"
  - item: "Roll out shadow first, watch a day, then enforce per-lane"
    status: not-done
    note: "post-merge ops step; requires deployed shadow build first"

lessons:
  - dispatch meta can say repo=chaba for ada-voice cards — check where the code actually lives; precedent is ./ada-voice-wt worktree inside the dispatch worktree on a dispatch/* branch.
  - git push AND deploy-ada.sh are both dispatch-guard blocked in this mode — deliver the local branch + outcome doc; merge-sweep/operator lands it.
  - identify_scored's 4-tuple hides media-pool scores on ambiguous chunks — the exact phantom-audio case; identify_scored_ex 6-tuple was needed for the gate.
  - First speaker-ID chunk needs ~2s audio + inference — any pre-gate hold must be >= ~3s or guests time out before the first verdict exists.
