# Dispatch outcome — kk-music-composer spec-gap remainder (attempt 2)

Card: `kk-music-composer-ai-icon-on-chaba-phone-c7588b-spec-gap`
Date: 2026-12-25 · Host: idc02 · Branch: `dispatch/20261225-021150-remainder-of-kk-music-composer`
Commit: `7df092a7236` (3 files, +903/-40)

## What changed

All four uncovered spec items delivered inside `scripts/host/chaba-phone/phoneapp.py`
(+830 lines: backend endpoints, project store, pending-task bookkeeping, ffmpeg
mix) and the `COMPOSE_HTML` single-page UI (rewritten into 4 pipeline cards +
final-mixes list). Prior merged work (compose slice, vcast send-to-screen)
untouched.

- **P1 BRIEF** — structured brief fields (genre/mood/instrumentation/reference
  vibe/BPM/key/lang/duration) + optional project name; `~/compose/projects.json`
  project store with brief merge; `POST /api/compose_voice_brief` reuses the
  existing Whisper ASR path (returns text only, no board post).
- **P2 INSPIRATION** — `POST /api/compose_style_note`: Gemini
  (gemini-3.1-flash-lite) produces a structured style note
  (tempo/key/instrumentation/harmony/mood-arc/mix/prompt_suffix) under an
  explicit "descriptive style notes ONLY — never copy" rule; deterministic
  fallback template when no key or LLM error; note stored on the project and
  carried into take provenance.
- **P4 REFINE** — `POST /api/compose_mark` section marks
  (keep/too-busy/wrong-mood/idea/fix + range + note) per take;
  `repaint={name,start,end,note}` on `/api/compose` switches to ACE-Step
  `task_type=repaint` via new `_kkapi_multipart` (src_audio upload,
  repainting_start/end + metas inherited from take provenance); `layer:true`
  buckets results into `project.layers`; `compose_status` consumes a
  release-time pending record to bucket takes/layers per project; takes are
  versioned under their project slug.
- **P5 PRODUCE** — `POST /api/compose_voiceover` stores VO takes
  (`~/compose/voiceovers/`); `POST /api/compose_mix` runs on-phone ffmpeg:
  amix takes/layers → `volume=duck` → `speechnorm` VO → `asplit` →
  `sidechaincompress` (yt-voice-dub params) → `final-<slug>-vN.wav` +
  provenance `type=final_mix`. Finals pass the existing take name regex so
  `compose_audio`/`compose_play`/`compose_cast` work unchanged → preview to
  phone speaker and vcast screen both covered.

## Notable fixes during verification

- `loudnorm` abandoned for the mix: single-pass loudnorm's 192kHz lookahead
  truncated short inputs and took minutes on a 30s file — replaced with
  `speechnorm` (VO) / `dynaudnorm` (music-only).
- `sidechaincompress` stops output when its **key** input hits EOF — the music
  bed was being cut at VO end. Fixed by `apad=whole_dur=<max input dur>` on
  both branches (verified: VO 2s + music 3s → 3.0s output).
- Provenance dedup: `compose_status` re-polls no longer duplicate
  `provenance.jsonl` rows (`_prov_has` on task_id+file).
- Take-listing regex now accepts uppercase hex task prefixes (consistent with
  `_audio_name_ok`).

## Verification

- `python3 -m py_compile phoneapp.py` OK; COMPOSE_HTML `<script>` passes
  `node --check`.
- Unit tests (HTTPServer stubbed at import, tempdir COMPOSE_*): project
  create/brief-merge, style-note fallback, mark add + bad-label 400, name
  validators, real-ffmpeg mixes — no-VO 3.0s, VO-shorter 3.0s, VO-longer 5.0s —
  finals listing, `produced` bookkeeping, provenance records.
- SSOT validation + ssot-optimize gate passed in pre-commit.

## How to verify / deploy

Not deployed (dispatch rails: worktree only). Deploy runbook is in
`docs/ssot/jobs/ops/2026-12-25-kk-compose-pipelines-spec-gap.yml`:
scp via idc03 jump → `~/phoneapp.py.new` → `phoneapp-compose-update.sh`, then
`pkill -f '^python3 .*phoneapp.py'` (svc.sh respawns ~5s). Post-deploy checks:
`GET :8000/compose` 200, project round-trip, one real `compose_mix`, style-note
with the phone's Gemini key.

## spec_coverage

```yaml
spec_coverage:
  - item: "Pipeline 1 BRIEF — structured brief collection (genre/BPM/key/instrumentation/mood/length/reference)"
    status: done
    note: "Structured fields + project store + voice brief via ASR; brief auto-attaches to releases (phoneapp.py compose_project/_compose_pending_info, UI card 1). Unit-verified; live phone verify pending deploy."
  - item: "Pipeline 2 INSPIRATION SEARCH — style-note agent, provenance, never copy"
    status: done
    note: "compose_style_note (Gemini + fallback) stores style_note on project + threads into provenance; never-copy rule in prompt. Unit-verified fallback path; Gemini path untested live (no key on idc02)."
  - item: "Pipeline 4 REFINE LOOP — section marks, regenerate/layer, take versioning"
    status: done
    note: "compose_mark + repaint via ACE-Step task_type=repaint multipart + layer flag + per-project take/layer bucketing in compose_status. Multipart repaint round-trip NOT live-tested (needs kk-mac)."
  - item: "Pipeline 5 PRODUCE — final mix, duck under voiceover, export, push preview to speaker"
    status: done
    note: "compose_voiceover + compose_mix -> final-*.wav with sidechain duck; finals playable/castable via existing endpoints. ffmpeg mix unit-verified on real wavs; on-phone run pending deploy. Export-to-Navidrome/gdrive still out of scope (was not in the 4 uncovered items)."
```

## Lessons

- ffmpeg `loudnorm` single-pass is unusable on the phone: 192kHz lookahead made
  a 30s file take minutes — `speechnorm`/`dynaudnorm` are the fast equivalents.
- `sidechaincompress` terminates output when its KEY input hits EOF — pad both
  branches with `apad=whole_dur=<max dur>` or the bed dies at VO end.
- phoneapp.py runs `serve_forever()` at import — unit tests must stub
  `http.server.HTTPServer` before `importlib` exec and redirect COMPOSE_* paths
  to a tempdir.
- ACE-Step turbo supports only text2music/repaint/cover task_types;
  lego/extract/complete need the base model — repaint covers the refine loop.
