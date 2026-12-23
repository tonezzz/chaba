# Dispatch outcome — ada-kk-dance-party-video-longer (find/reuse + extension path)

Session: devin-dispatch 20261130-195355 on idc02, worktree
`dispatch-wt-20261130-195355-find-reuse-the-existing-privat` (chaba repo).
Read-only investigation; no code changes, no paid calls, no pushes.

## What was found

**Source clip fully verified and reusable.** `render-vid-20261014-131111-08c4e8.mp4`
(35,638,482 B, h264 1920x1080 24fps, 8.0s + AAC 48kHz stereo Veo audio) is
byte-identical (sha256 `1aa41423f6aa2523825877f59cea05014c2038adebeb265369c961a49413ef73`)
in three places: idc02 `~/Downloads`, idc03 `~/.local/share/ada/renders/`, and
idc03 `~/.local/share/ada/line-media/renders/` (plus tony-macbook `~/Downloads`).

**Generation context recovered from LINE journal** (idc03
`~/.local/share/ada/line-media/C8220…/journal-2026-10-14.jsonl`): KK reference
photo media id `636068104119517206` at 12:57:21 (local copy + public relay URL
recorded in the job doc) and the Thai request at 12:58:04 ("get KK up from lying
down and dancing in front of the shop"). Exact prompt/ref_url metadata is
unrecoverable — the render bypassed session call-logs — but intent + ref image
are enough to re-prompt a continuation.

**The approved plan is obsolete — Veo 3.1 Preview was shut down in the Gemini
API on 2026-10-22.** `ada_render_video` (ada-voice `backend/tools.d/`, audited
end-to-end) still defaults to `veo-3.1-fast-generate-preview` with no prod env
override, so it has been silently broken ~5 weeks. Only 2 renders ever exist;
zero November invocations.

**Working successor confirmed: Gemini Omni 1.2 Flash** (`gemini-omni-1.2-flash`,
GA paid tier, Interactions API). Extends an uploaded video 3–10s per turn up to
30s total → two ~10s turns take the 8s clip to ~28s. Specs + pricing documented
in the job file (~$0.07/s 720p, ~$0.104/s 1080p-upscaled; est $1.40–4.80 total
depending on billing basis/resolution).

## Actions taken

- Job doc: `docs/ssot/jobs/ada/2026-11-30-kk-dance-video-source-reuse.yml`
  (full findings: locations+hashes, LINE evidence, tool audit, Omni specs,
  cost estimate, audio-seam caveat, next steps).
- Board request `omni-extension-path-20261130` raised on the card with 4 options
  (recommended: omni-extend-720p).
- Card filed: `ada-render-video-dead-veo-3-1-preview-sh-d4f4df` (OPS-1553,
  backlog) — migrate ada_render_video off the dead model; Omni extension lane
  noted as the same-API win.
- Progress + findings comments posted to the card.

## Result / state

Blocked only on Tony's path decision (request is open; answers land in
`$TASK_DIR/answers.jsonl`). No paid call made, per spec. If `omni-extend-*` is
chosen, the follow-up is an ada-voice dispatch implementing the Interactions-API
lane, then 2 extension turns → ~28s private video.

## How to verify

- `sha256sum` the three clip copies → all `1aa41423…ef73`.
- `grep -A30 requests: docs/ssot/kanban/cards/ada-kk-dance-party-video-longer.yml`
  → open request `omni-extension-path-20261130` with options + ★ suggestion.
- `docs/ssot/jobs/ada/2026-11-30-kk-dance-video-source-reuse.yml` → full trail.
- New card OPS-1553 exists in backlog.

lessons:
- Veo 3.1 Preview models were shut down in the Gemini API on 2026-10-22 — any plan or code defaulting to `veo-3.1-*-generate-preview` (incl. ada_render_video) is dead; check model shutdown notices before costing extension work.
- `ada_render_video` bypasses session call-logs (direct /api/tools/call), so render jobs leave no prompt/ref_url trail — LINE journal media ids + relay URLs are the recovery path for "what generated this".
- board-api `POST /request` returns "board write lock saturated — retry" under flock contention; retry after ~5s instead of assuming failure.
- Gemini Omni Flash extension caps at 30s TOTAL video length and 3-10s per turn — plan ~28s endpoints for an 8s source, not exactly 29s.
