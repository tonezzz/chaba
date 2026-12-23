# Dispatch outcome — speaker-profiles-live-write-race spec-gap remainder

## What was done

Delivered the two uncovered spec items from
`speaker-profiles-live-write-race` as **ada-voice Drop 33**, staged in
`integrations/ada-voice/` (chaba-side drop mechanism; ada-voice itself
untouched). **Stacks on Drop 32** — apply its three patches first.

### (b) `_save_enrolled` re-reads file and merges/mtime-checks — DONE

`backend/speaker_id.save-merge.patch` (vs post-Drop-32 source):

- `_merge_disk_state()` — on `(mtime_ns, size)` drift `_save_enrolled`
  re-reads `speaker_profiles.json` and three-way merges per profile
  name against `_file_state` (raw file dict tracked at last
  load/save — the merge base). Locally-changed entries win; untouched
  entries take the disk version (external edits preserved); local
  deletes stand; external additions kept. Unchanged file → one-stat
  fast path; missing/unreadable file → in-memory write as before.
- `_canon_entry()` — semantic entry fingerprint (drops derived
  `embedding`/`dim`/`samples`, sorts `audio`/`aliases`) so a
  load→save round-trip compares equal to its source bytes.
- After an outcome-changing merge, `_save_enrolled` resyncs via
  `reload()` — required for correctness: without it, stale in-memory
  profiles would look like local additions on the next save and
  resurrect (the original kk/พรศิริ incident). Merge doubles as an
  opportunistic reload — the process learns external edits
  immediately. Drifted saves log a WARNING with merge counts.

### (c) document 'never edit file directly' + admin CLI — DONE

- `scripts/speaker_admin.py` (NEW, `cp` into ada-voice `scripts/`) —
  REST admin CLI over `/api/speakers*`: `list`, `reload`, `remove`,
  `metadata`, `match <clip>`, `enroll <clip>`; `X-Api-Key` auth via
  `--api-key`/`$ADA_API_KEY`/`--env-file`; `.pcm`/`.wav` native +
  ffmpeg decode for other formats.
- `scripts/enroll_speakers.live-store-warning.patch` — the known
  direct-writer now warns on stderr when run without `--profiles`
  (live store) and points at `speaker_admin.py`.
- Documentation: README Drop 33 ops contract ("NEVER edit
  speaker_profiles.json directly"), CLI docstring, merge WARNING text,
  plus runbook `docs/kb/ada-speaker-profiles.md`.

### Files changed (chaba worktree)

- `integrations/ada-voice/backend/speaker_id.save-merge.patch` (new)
- `integrations/ada-voice/tests/test_speaker_id.save-merge.patch` (new)
- `integrations/ada-voice/scripts/enroll_speakers.live-store-warning.patch` (new)
- `integrations/ada-voice/scripts/speaker_admin.py` (new, raw drop)
- `integrations/ada-voice/README.md` — Drop 33 section; count 32→33
- `docs/kb/ada-speaker-profiles.md` — admin runbook (new)
- `docs/ssot/jobs/voice/2026-12-23-speaker-profiles-merge-save.yml` — job trail

## Verification

- Fresh clone of `tonezzz/ada-voice` `origin/main` @ `375d17f`: all six
  drop artifacts applied in order (`git apply --check` clean for each).
- `python3 -m unittest tests.test_speaker_id` on the fully-patched
  tree: **46/46 OK** — 6 prior `SpeakerReloadTest` + 6 new
  `SpeakerMergeSaveTest` cases (external delete not resurrected +
  memory resync, external add preserved, external edit to untouched
  profile preserved, local delete stands, missing file writes memory,
  no-drift fast path). `test_save_roundtrip_and_drift_warning` updated
  to merge semantics.
- `speaker_admin.py --help` exercised; `--url` verified in both
  positions (before/after subcommand); unreachable-service error path
  verified.
- NOT yet applied upstream or deployed — awaits the normal ada-voice
  apply → idc02 staging → deploy-ada.sh flow (gates: tool-lint +
  pytest). Drop 32 must land first (stacked patches).

## spec_coverage

```yaml
spec_coverage:
  - item: "(b) _save_enrolled re-reads file and merges/mtime-checks"
    status: done
    note: "_merge_disk_state three-way merge + mtime/size gate + _file_state base + reload() resync — speaker_id.save-merge.patch, 6 new tests pass"
  - item: "(c) document 'never edit file directly' + provide admin CLI that talks to the service"
    status: done
    note: "speaker_admin.py REST CLI (list/reload/remove/metadata/match/enroll) + enroll_speakers live-store warning + README ops contract + docs/kb/ada-speaker-profiles.md runbook"
```

## Lessons

- A merge-on-save needs a resync step: writing merged state while
  keeping stale memory makes the NEXT save's merge base lie — stale
  profiles resurrect as fake local additions. reload() after an
  outcome-changing merge is what makes three-way merge converge.
- `_canon_entry` must drop derived fields (`embedding`=centroid of
  prints, `dim`, `samples`) and sort unordered lists (`audio`,
  `aliases`) or every load→save round-trip false-positives as a local
  change and discards external edits.
- argparse subparser defaults clobber main-parser values — give
  subcommand copies `default=argparse.SUPPRESS` when a flag should work
  in both positions (`cli --url X list` AND `cli list --url X`).
- Stacked drops: generate the second patch by committing the
  first-drop-applied tree as a baseline, then `git diff` — never diff
  against upstream or the hunks tangle.
