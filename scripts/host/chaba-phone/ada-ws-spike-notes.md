# ada-ws-spike — Phase-0 Termux WS voice spike (card OPS-3000 / OPS-0075)

Ran in-session 2026-12-22 ~12:40 +07 on chaba-phone (HONOR NAA-LX2).
Deployed copy lives at `~/ada-ws-spike.py` on the phone; key at
`~/ada-spike.key` (mode 600, key name `devin-spike-20261222`,
device-bound to `device_id=termux-spike`).

## Protocol (verified live, ada-voice pwa/app.js + backend/main.py + pwa_server.py)

- Endpoint: `wss://idc03.taila0626a.ts.net/apps/ha/ada-tony/ws?device_id=<id>&api_key=<key>`
- Client→server: binary Int16 PCM mono @16 kHz; optional JSON text frames
  (`{type:"text",text}` chat turn, `local_speech_started/stopped` VAD hints — optional).
- Server→client: binary Int16 PCM mono @24 kHz + JSON events:
  `ready`, `user_transcript`, `assistant_transcript_delta`, `response_started`,
  `response_completed`, `speech_started/stopped`, `clear_audio`,
  `tool_call`, `tool_result`, `expression`, `speaker_unrecognized`, `usage`, `notify_*`.
- Auth: `api_key` = issued key (file-issued via `auth.create_key`); unbound
  keys TOFU-bind to the first `device_id` seen. Pending keys cannot auth.
- IMPORTANT: keep streaming silence after speech ends — server-side VAD needs
  continuous audio to detect end-of-turn. Stopping the stream stalls the turn.

## Measured results (flite TTS wavs, 3 good turns + 1 flake)

| turn | prompt | ASR transcript @ | TTFB (first audio) | full turn |
|---|---|---|---|---|
| 1 | "what time is it" | 2121 ms | 2783 ms | 12.3 s |
| 2 | "weather in Bangkok" | 4197 ms | 8458 ms* | 19.2 s |
| 3 | "fun fact" | 15614 ms** | 2891 ms | 15.6 s |

\* two `web_search` tool rounds — tool use dominates TTFB.
\** `user_transcript` is a side-channel; the model responds without waiting
for it (response_started came first). Do not use it as the latency gate.

- WS connect → `ready`: ~6.5–9 s every run (Gemini Live session setup;
  same cost the PWA pays per connect — it amortizes via persistent socket).
- Tool calls, facial expressions, weather/nest lookups all work over raw PCM.
- `speaker_unrecognized` fires for synthetic voices (expected; real voice
  will hit speaker_id pipeline).
- One flake observed: a turn produced no transcript/response within 30 s
  (retry succeeded) — Gemini Live VAD is probabilistic.

## Live voice — VERIFIED 2026-12-22 ~14:13 +07 (run 6)

Real speech captured end-to-end: mic → opus chunks → PCM16@16k → WS → Ada
responded correctly in Thai ("ตอนนี้เวลา 14:13 น. ค่ะ วันอังคารที่ 22 ธันวาคม
2026 ค่ะ" — right time/date). Multiple `user_transcript` events, several
`response_interrupted`/`clear_audio` barge-ins handled correctly (Tony talked
over her repeatedly — she recovered each time). `control_entity` plug command
correctly refused/failed (ok:False). `speaker_unrecognized` best_score=0.258 —
voice below recognition threshold, she still answered at guest level.
Mic level matters: speech peaks ~-11dB; earlier quiet runs (-31 to -41dB)
produced zero transcripts — hold the phone close, speak into the bottom mic.
WS survived ~46s this run; earlier runs dropped at ~40-50s (reconnect needed).

Earlier quiet runs (-31 to -41dB peaks) produced zero transcripts — the mic
works but needs a close talker. `-l` takes INTEGER seconds ("2.0" breaks arg
parsing and starts a default 15-min recording — kill with `-q`).

## Side findings

- `notify_voice` tool_call FAILED with LINE HTTP 403 during a session —
  unrelated backend bug on ada-ha-tony, worth a card if not already known.
- phoneapp.py `/voice` is batch webm→qwen3-asr, NOT a streaming path — the
  spike does not reuse it.
