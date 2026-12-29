# Dispatch outcome — ada-voice-session-2284d9bf35-chat-send-p-2c2116

## Summary

The card's three defects were **already fixed and deployed** before this
dispatch ran. An earlier Devin session (recorded in
`docs/ssot/ssot.focus.sessions.yml` under `devin-ada-voice-memory-audit`,
2026-12-22) committed ada-voice `503b3a4` "fix(voice): KNB-3054 — kanban
URL-safe clip, chat_send notify resilience, tg /send logging" at 19:56
+07 and deployed it to idc03 (services restarted 20:04 +07). This dispatch
verified the fixes live rather than re-implementing them:

- **Defect 1 (kanban ask truncation):** `backend/tools.d/kanban.py` now uses
  `_clip_keep_urls()` on `requests[].ask`/`answer` in both `_compact_card`
  and `_full_card` — a clip landing inside a URL extends to the URL end
  (bounded by `_ASK_URL_MAX=600`) and every clip is ellipsis-marked.
- **Defect 2 (chat_send notify timeout):** `backend/tool_runner/chat.py`
  `_chat_send_run` notify POST now uses `timeout=45` with one retry, and the
  payload carries `session=<originating session_id>` so `/api/notify`
  targets the right session during flaps instead of the newest-live
  heuristic.
- **Defect 3 (tg /send silent):** `backend/tg_relay.py` `/send` logs
  `INFO "/send ok: chat=%s text=%d photo=%s video=%s audio=%s"` on success
  and `WARNING "/send failed: ..."` on exception — parity with line_relay.

## Verification evidence

- `git log origin/main` in `~/CascadeProjects/ada-voice`: `503b3a4` is HEAD.
- idc03 prod checkout `~/CascadeProjects/ada-voice` HEAD = `503b3a4`;
  deployed files contain `_clip_keep_urls` (kanban.py:261, used :415/:449),
  `timeout=45` retry loop (chat.py:~330-350), `/send ok` log (tg_relay.py:1338).
- `systemctl --user`: `ada-ha-tony`, `ada-tg-relay`, `ada-line-relay` all
  `active`, `ExecMainStartTimestamp=2026-12-22 20:04:09 +07` (post-commit).
- idc03: `pytest tests/test_kanban.py -k ClipKeepUrls` → **5 passed**.

## What changed in this worktree

- `docs/ssot/jobs/ada/2026-12-22-knb-3054-incident-2284d9bf35-verify.yml` —
  job trail recording the finding, per-defect fix summary, verification
  evidence, and residuals (commit `c17e4c8` on the dispatch branch).
- No code changes — the fixes live in the ada-voice repo (separate
  checkout/repo-of-record), already merged and deployed.

## Residual / honest notes

- Defect 2's spec offered "longer timeout **and/or** deferred queued
  delivery + surface job status on next turn". The shipped fix took the
  longer-timeout branch (45s × 2 attempts ≈ 90s coverage + session
  targeting). A Gemini Live flap longer than ~95s could still drop a
  completion note; no server-side parked-notify queue was implemented.
  Acceptable per the spec's and/or, but noted for recurrence.
- Defect 1's alternative (canonical card URL in tool output) was not
  needed — removing mid-URL truncation addresses the root cause.

## How to verify

```
ssh idc03 'cd ~/CascadeProjects/ada-voice && git log --oneline -1'   # 503b3a4
ssh idc03 'systemctl --user show ada-ha-tony -p ActiveEnterTimestamp'
ssh idc03 'cd ~/CascadeProjects/ada-voice && .venv/bin/python -m pytest tests/test_kanban.py -k ClipKeepUrls -q'
```

## spec_coverage

- item: "Defect 1 — kanban next/list must not truncate requests[].ask mid-URL (or return canonical card URL)"
  status: done
  note: "ada-voice 503b3a4 `_clip_keep_urls` URL-aware clip on ask+answer, deployed idc03 20:04, tests green"
- item: "Defect 2 — chat_send job-completion notify must survive Gemini Live reconnects (longer timeout and/or deferred delivery) + surface job status"
  status: done
  note: "503b3a4: 10s→45s timeout, one retry, session-targeted notify payload; spec's and/or satisfied via timeout branch — >~95s flaps could still drop (residual noted)"
- item: "Defect 3 — TG relay /send must log outcomes (chat_id, chars, ok/error) at INFO"
  status: done
  note: "503b3a4: INFO '/send ok: chat=… text=N photo=… video=… audio=…' + WARNING on failure, verified in deployed tg_relay.py:1338"

## lessons

- Check `ssot.focus.sessions.yml` + target-repo git log before implementing an incident card — this card's fixes had shipped ~15 min before the dispatch ran; verification was the correct deliverable, not a duplicate patch drop.
- ada-voice deploy evidence = idc03 checkout HEAD + `ExecMainStartTimestamp` after the commit + grep of the deployed file; "merged to main" alone doesn't prove the running service has the fix.
- board-api comment POST works fine from dispatch for live card comms (`POST /comment` returned ok).
