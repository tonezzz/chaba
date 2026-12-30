# Dispatch outcome — kk-music-composer-ai-icon-on-chaba-phone-c7588b (attempt 2)

Date: 2026-12-23 · Host: idc02 · Branch: dispatch/20261223-132603-tony-directive-2026-12-19-an-a

## What this run found

The "prior failure" in the retry hint was stale: the 12:58 dispatch on mn01
was swept prematurely at 12:59 (zero-commit gate fired while the session was
still running) but it DID land and merge real work at 13:24 — commit
`7843d937ce0` (ACE-Step API LaunchAgent on kk-mac + phoneapp `/compose` slice,
E2E-verified). This session was spawned by answer-sweep consuming two
dead-letter answers from 2026-12-19 that were already acted on.

Rather than no-op, I picked up the next spec item that was cheap and safe:
**send-to-screen preview** (card phase 5: "push preview to speaker via vcast
audio / cast to TV"; Tony's answered speaker preference was Living-room TV
via cast/vcast audio).

## What changed (commit d0d08ff6407)

`scripts/host/chaba-phone/phoneapp.py` (+76/-9):

- `GET /api/compose_screens` — proxies input-bridge `/displays` via the
  tony-dell edge; returns only connected, non-stale, non-silent-socket screens.
- `POST /api/compose_cast {name, screen}` — POSTs
  `{screen, msg:{type:"audio", url}}` to input-bridge `/pub`. The audio URL is
  `https://tony-dell.taila0626a.ts.net/apps/phoneapp/api/compose_audio?name=<take>`
  — the already-declared edge route, so any tailnet screen can fetch it over
  HTTPS (no mixed content, no dependence on the phone's LAN IP).
- `/compose` UI: vcast-screen `<select>` picker in the Recent takes card +
  per-take `📺 screen` button (both in fresh-result and takes-list renders).
- Fix: `<audio>` srcs now use the `API` base (`/apps/phoneapp/api/...` under
  the edge prefix) — previously hardcoded `/api/compose_audio`, which broke
  playback when `/compose` was opened via the edge URL.

SSOT: `docs/ssot/apps/ssot.apps.kk-compose.yml` (new endpoints, flow, scope),
`docs/ssot/jobs/ops/2026-12-23-kk-compose-api.yml` (next_phases updated).

## Verified live (producer + consumer proof)

- kk-mac `http://100.108.217.17:8001/health` → 200, models loaded
  (acestep-v15-turbo + acestep-5Hz-lm-1.7B).
- Phone `http://100.92.65.6:8000/compose` → 200; `/api/compose_list` shows the
  prior E2E take with provenance.
- Deployed phoneapp.py md5 `0001746df5c614e81f107d59d0b107be` == committed file.
- `POST /api/compose_cast {name:"2cd7bbc2-0.wav", screen:6}` →
  `{ok:true, delivered:1}`; input-bridge `/displays` then shows screen-6
  `state:"audio"`, `state_detail` = the edge audio URL — the vcast page
  fetched and played the take.
- `/api/compose_screens` correctly filters stale screens 2/4 (silent_socket),
  lists only live screens 6/7.

## Spec coverage

spec_coverage:
  - item: "Milestone 1 — connect Honor phone to Tony's speaker + explore sound-generation system"
    status: done
    note: "Verified 2026-12-19 (A2DP->HK SoundSticks live; ACE-Step chosen Apache-2.0). Re-verified this run: kk-mac API health 200, phone /compose 200, take+provenance present."
  - item: "Pipeline 1 BRIEF — structured brief collection (genre/BPM/key/instrumentation/mood/length/reference)"
    status: partial
    note: "Web form covers vibe prompt, lyrics, duration, BPM, key, language, LM-enhance/deep-mode. Voice brief capture not built."
  - item: "Pipeline 2 INSPIRATION SEARCH — style-note agent, provenance, never copy"
    status: partial
    note: "Guardrail text in UI ('inspiration only, never a copy') + provenance.jsonl per take. No automated YouTube/artist style-note agent yet — done ad-hoc in chat sessions."
  - item: "Pipeline 3 GENERATE — music-gen backend, WAV/MP3 output"
    status: done
    note: "ACE-Step 1.5 Apache-2.0 on kk-mac MLX via /api/compose -> /release_task; wav takes saved on phone with provenance. Commercial-use license cleared."
  - item: "Pipeline 4 REFINE LOOP — section marks, regenerate/layer, take versioning"
    status: not-done
    note: "Flat takes list only; no section marking, stem layering, or take versioning."
  - item: "Pipeline 5 PRODUCE — final mix, duck under voiceover, export, push preview to speaker"
    status: partial
    note: "Preview lanes done: phone mpv->BT speaker AND vcast screen send (verified screen-6 state=audio). Not done: publish to Navidrome/gdrive, duck-under-voiceover export."
  - item: "COPYRIGHT GUARDRAILS — license-verified generators only, no copying/training, provenance per project"
    status: done
    note: "ACE-Step Apache-2.0 only (MusicGen CC-BY-NC excluded, Lyria never cleared); provenance.jsonl records prompt/params/seed/models/ts per take; UI states inspiration-only rule."
  - item: "OPEN QUESTION — icon surface: native app vs phoneapp PWA"
    status: done
    note: "De-facto decided: phoneapp PWA /compose (documented in ssot.apps.kk-compose.yml decisions; native Kotlin app remains an option, not required for v1)."

## Follow-ups (for the sweep / next dispatch)

- REFINE loop UI + take versioning.
- PRODUCE remainder: Navidrome/gdrive publish + yt-voice-dub duck-mix export.
- BRIEF assist: /api/voice ASR -> prompt; inspiration style-note agent.
- Pair the Living-room TV browser as a vcast screen when KK wants theater
  preview (today only headless vcast-real screens 6/7 on idc02 are paired).

## Lessons

- The dispatch "zero-commit" sweep can fire while a session is still
  running — check card comms before assuming prior work was lost; this card's
  "failed" attempt had actually merged 2min before this run started.
- input-bridge `/pub` needs no auth beyond tailnet reachability; `/displays`
  exposes `lifecycle`/`silent_socket` — filter stale screens or the picker
  lists dead sockets.
- phoneapp edge prefix `/apps/phoneapp` strips to native paths — any absolute
  `/api/...` URL in served HTML/JS breaks under the edge; build URLs from the
  `API` base variable.
- vcast `{type:"audio",url}` consumer proof = screen `state:"audio"` +
  `state_detail`=url in `/displays` after `sendState`.
