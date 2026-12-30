# Dispatch outcome — gemini-live-1008-flaps-on-chaba-phone-te-53041b (ADA-3057)

Card repo is `chaba` but every touch point lives in `ada-voice`, so this
ran as a design/analysis dispatch (speaker-quarantine precedent): verified
the mechanism against the ada-voice checkout + live idc03 journals, wrote
the design doc in-repo, and filed a self-contained impl card for the
ada-voice lane.

## What was found (all journal-verified on idc03, 2026-12-22)

The "recurring Gemini Live websocket instability" is mostly **not**
Gemini flapping:

- **9 of 11** `provider stream ended` events on ada-ha-tony that day were
  code **1000 self-initiated closes** — `_context_rotate_when_idle` fires
  when a single turn's `prompt_token_count` exceeds
  `ADA_CONTEXT_TURN_BUDGET=45000`. Every observed 1000-close was preceded
  by `usage turn in=` >45k (49813/50718/52733/53556) and `usage summary`
  logged *before* `stream ended` (= `close()` ran first). The reconnects
  log `resumed=False` **by design** — the rotate clears the resumption
  handle so the saturated context window resets.
- Only **2 genuine Gemini kills** all day, both on session 6cd899932c:
  `1008 The operation was aborted` at ~8m55s uptime (fits the ~10min
  per-connection lifetime cap on conversational Live models) and
  `1008 Session closed due to client inactivity` **exactly 120s** after
  the resumed connect — Gemini's documented inactivity timeout (no
  post-setup client messages; ws ping/pong doesn't count).
- **Client silence is real, not mis-detected**: the audio archive
  (`~/.local/share/ada/audio/<date>-<sid>.pcm`, written before
  `send_audio`) shows session 6cd899932c sent only ~77s of PCM across a
  ~12min session (suspended/backgrounded PWA), d31924678c ~92% (and still
  "flapped" — proving those were rotates), and Termux spike 2284d9bf35
  ~100% (it streams silence continuously and never hit inactivity).
- **Session resumption works**: `resumed=True` observed twice; the
  handle is captured from `session_resumption_update` and passed to
  `connect(resumption_handle=...)`. `resumed=False` = intentional rotate
  clears + sessions dying before a fresh handle arrives +
  `resumable=false` windows (during generation/tool calls).
- **Notify loss root cause**: `_pending_notifications` lives on the
  provider *instance*; on every provider swap the corpse's queued notes
  are popped-and-lost — **63** `deferred notify send failed` warnings on
  2026-12-22, and chat_send completion notes during 2284d9bf35's rotate
  storm never reached Ada (the phantom-sent duplicates). KNB-3054's
  45s+retry+`session=` fix covered targeting/timeout but not stranding.

## Deliverables

- **Design/analysis doc** (committed `c0d84df1223` on this dispatch
  branch): `docs/ssot/jobs/ada/2026-12-23-gemini-live-1008-flaps-design.yml`
  — full evidence trail, per-item analysis, recommended design,
  considered-and-deferred options (silence injection rejected: bills
  minutes for absent users; transparent resumption unneeded).
- **Impl card filed + queued**: `ada-voice-notify-durability-across-gemin-c9a48b`
  (ADA-3138, repo: ada-voice, dispatch) — four self-contained items:
  L1 carry `_pending_notifications` old→new provider at swap;
  L2 suppress corpse flushing after `close()`; L3 session-level
  `notify_parked` queue drained on each successful (re)connect
  (urgent-first, covers the urgent path that can't queue on a corpse);
  L4 observability-only logs (resumption-update receipt, actual
  context-rotate fires, client-PCM-silence >120s detector — explicitly
  NO silence injection) + tests.

## Verification

- Close ordering proven via journal timestamps: `usage turn in=>45000`
  → `usage summary` → `provider stream ended: 1000` on every sampled
  rotate (14:39:33, 14:41:13, 14:43:24, 15:15:43).
- Inactivity timeout cross-checked against Google docs (120s, no
  GoAway, ping/pong doesn't reset) — matches the observed exactly-120s
  kill.
- Client-send volume proven via pcm archive byte counts vs session
  durations.
- Notify stranding proven by code read (`_pending_notifications` is
  per-instance; swap at pwa_server.py:2043 carries nothing over) + the
  63 corpse-drain warnings in journal.

spec_coverage:
  - item: "(a) investigate why Gemini closes 1008 on client-inactivity — client silent vs Gemini mis-detect"
    status: done
    note: "design doc item_a — real client silence (documented 120s timeout); pcm-archive proof; Termux path unaffected"
  - item: "(b) session resume — reconnects resumed=False, losing context; check if resumption handle is supported/used"
    status: done
    note: "design doc item_b — supported and working (resumed=True x2); resumed=False = intentional rotate clears + no-fresh-handle windows; observability gap specced in impl card L4"
  - item: "(c) notify_or_defer should queue delivery across reconnects instead of dropping after caller timeout"
    status: partial
    note: "root cause confirmed + fix specced; implementation lives in ada-voice repo — filed+queued as ADA-3138 (L1-L3). This dispatch's rails cover chaba-side design doc only"
  - item: "(d) PWA keepalive exists (phone-watchdog-v39); this card is the server/Gemini-side half"
    status: done
    note: "confirmed — all defects are server-side in ada-voice; no client changes required"

lessons:
  - "'provider stream ended: 1000' preceded by 'usage summary' = self-initiated close (context rotate); summary AFTER the warning = remote-initiated. Check ordering before blaming Gemini."
  - "~/.local/share/ada/audio/<date>-<sid>.pcm on idc03 is ground truth for how much audio the client actually sent — settles 'client inactivity' arguments in one stat."
  - "Gemini Live kills sessions after 120s with no post-setup client messages (ping/pong doesn't count) — only continuous client_content/realtime_input resets it."
  - "Provider-instance queues (_pending_notifications) die silently on the pwa_server provider swap — carry-over or session-level parking is required for durable delivery."
