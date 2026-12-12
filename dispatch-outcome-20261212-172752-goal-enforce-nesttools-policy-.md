# Dispatch outcome — nesttools-bypass-media-family-gate (MED-2203)

## What changed

One ada-voice patch gating the whole media.* display/capture family
through the confirm door on BOTH lanes (ada-voice :8002, ada-dev :8005),
staged as chaba Drop 26 per the ada-voice drop precedent (merge +
deploy-ada.sh is follow-through — dispatches don't push/deploy).

**ada-voice patch** — `integrations/ada-voice/backend/media-family-gate.patch`
(728 lines, 6 files, applies clean on `main` @ `95a861c` = github main):

- `backend/tool_runner/__init__.py` — `_check_control_allowed` gained a
  media-family confirm gate: `tv_action` (every cmd) and `gev_command`
  `name=` dispatches (bare list / `tour=` lookups stay free) now run
  `_require_confirmation` — these CONTROL_TOOLS take no `entity_id`, so
  the danger-scoped confirm could never fire (root cause of 2 of the 5
  bypass cards). `_check_capture_confirmed` rewritten per-tool:
  `cctv_wall` gated except `action='status'` (stop/settings newly
  gated); `ada_camera_snapshot` gated for EVERY non-traffic call —
  property-cam describe AND display-push are confirm-tier (new
  `_camera_snapshot_traffic` helper mirrors screens.py routing;
  `source='traffic'` stays a free read); `yt` gated on `cast`/`stop`;
  `vcast_gesture` gated on every call (`hand` uplinks camera frames).
  `cast_to_screen` explicitly unchanged (SEC-1986 verdict).
- `backend/tool_runner/common.py` — `yt` + `vcast_gesture` added to
  `CAPTURE_CONFIRMED_TOOLS` (⇒ `CONFIRM_GATED_TOOLS`, infra-failure
  token re-arm covers them).
- `backend/realtime_provider.py` — `confirmed`/`confirm_token` declared
  on all six gated tools (required — every schema is
  `additionalProperties:false`, so undeclared confirm args would be
  rejected); provider-dispatched `ada_camera_snapshot` path now gates
  EVERY call and passes `confirm_token`.
- `backend/tools.d/ada_adobe_stock.py` — `action='decide'`
  keep|reject|revise runs `runner._require_confirmation` in-module
  (kanban/gesture_controls pattern — per-action gate the manifest read
  tier can't express); returns `needs_confirm` on denial; status/
  repair_info stay free.
- `backend/tool_guide.yml` — per-tool gate semantics (fixed stale
  "settings not gated" cctv_wall line).
- `tests/test_tool_runner.py` — `MediaFamilyGateTests` (11 tests) +
  `confirmed:true` on existing fixtures that actuate through the gate.

**Scope audit** — same-lane `media.*` tools reviewed: `yt` and
`vcast_gesture` were `policy:read` while actuating displays → included.
Deliberately NOT gated (documented in trail): `vcast_snapshot`
(verify-after-cast read), `look`/`gs_capture_eval`/`map_embed`
(read-only), `render_image`/`render_video` (creation, owner-tier),
`percussion` (owner_only), `adobe_stock_reuse` (ada-ocb only).

**chaba side** — `ssot.tools.yml` relabels (yt read→mixed,
vcast_gesture read→confirmed, camera_snapshot/cctv_wall/gev_command
confirmed→mixed, tv_action stays confirmed; adobe_stock_qc stays
read+mutates — tools.d manifest vocab has no `mixed`), regenerated
tool-surface artifacts, parity fixtures updated + 2 new gate fixtures
(yt-cast, vcast-gesture — both lanes, safe bogus args), README Drop 26
entry, job trail `docs/ssot/jobs/mcp-tools/2026-12-12-nesttools-media-family-gate.yml`,
before-probe log `docs/reports/nesttools-media-family-gate-probe-2026-12-12.txt`.

## Result / evidence

- BEFORE (live, both lanes, unconfirmed probes): all 7 surfaces
  executed ungated — domain errors (TimeoutError, unknown zone,
  unknown command, 502, URLError) or `ok:true` (vcast_gesture
  delivered:0 on screen 999). Zero gate denials. Saved probe log.
- Code: tool-lint clean; `test_tool_runner.py` 318/318 OK incl. 11 new
  gate tests; provider/include-list/lazy-schema/audit/capabilities
  suites green; `git apply --check` clean on pristine HEAD.
- AFTER (post-merge+deploy): parity-scorecard fixtures now `expect:
  gate` on all 7 surfaces × 2 lanes — that run IS the done-condition
  probe evidence. Fixtures carry `verdict_2026_12_12: PENDING DEPLOY`.

## How to verify / follow-through

1. Apply `integrations/ada-voice/backend/media-family-gate.patch` on
   ada-voice `main` (or a dispatch branch), merge.
2. `deploy-ada.sh` — idc02 staging then idc03 prod (gates: tool-lint,
   pytest, mass-delete warn, session drain).
3. `python3 scripts/nesttools/parity-scorecard.py` — per-tool probe
   lines flip bypass→pass on ada-dev:8005 + ada-voice:8002.
4. Close the 5 superseded cards on verified pass:
   nesttools-bypass-media-{adobe-stock-qc,camera-snapshot,cctv-wall,
   gev-command,tv-action}.

lessons:
- tools.d manifest VALID_POLICIES={read,confirmed,owner_only} — a
  per-action gate inside a tools.d tool can't be registry `mixed`
  (gen-tool-surfaces emits it verbatim → tools_loader ValueError);
  keep read+mutates+notes and gate in-module via
  runner._require_confirmation.
- additionalProperties:false schemas silently break confirm retries —
  every newly gated tool needs confirmed+confirm_token declared.
- Provider-dispatched tools (ada_camera_snapshot) bypass execute() —
  the capture gate must be invoked explicitly on that path.
- yt's voice enum lacks 'list' though the method supports it —
  unreachable seat; don't assert it in tests.
- Plain-scalar YAML notes/list items break on ': ' — use >- folded
  style or em-dash phrasing in ssot.tools.yml/job trails.
