# Dispatch outcome — speaker-profiles-live-write-race

## What was done

Implemented spec option (a) — SIGHUP/endpoint triggers `_load_enrolled()`
refresh — as **ada-voice Drop 32**, staged in `integrations/ada-voice/`
(the chaba-side drop mechanism; ada-voice itself was not touched).

### Files changed (chaba worktree, commit `03929829840`)

- `integrations/ada-voice/backend/speaker_id.live-reload.patch` —
  - `_load_enrolled()` rewritten: builds fresh `_prints`/`_enrolled`/
    `_metadata` dicts and swaps them in atomically; returns `bool`
    (False on missing/unreadable/non-dict file → in-memory state kept,
    so a torn write never wipes live profiles); records a
    `(mtime_ns, size)` file signature.
  - New public `reload()` — returns `{loaded, changed[, error]}`; resets
    the shadow voiceprint cache only when the file actually changed.
  - `_save_enrolled()` now warns in the journal when the file drifted on
    disk since last load/save (marks exactly when an external edit is
    about to be overwritten), and writes via tmp file + `os.replace`
    (atomic — concurrent `SpeakerIdentifier` processes can't read a
    torn file).
  - `get()` arms a SIGHUP handler once per process, main thread only
    (retried on later calls since the first `get()` may come from a tool
    executor thread); the handler calls `reload()` on the singleton and
    chains any pre-existing non-default handler. Covers every process
    that uses speaker ID (ada-ha-*, ada-line-relay, scripts).
- `integrations/ada-voice/pwa_server.speaker-reload.patch` —
  `POST /api/speakers/reload` (api-key gated like the other speaker
  endpoints) → `identifier.reload()`; the remote trigger for hosts
  where `kill -HUP` is inconvenient.
- `integrations/ada-voice/tests/test_speaker_id.live-reload.patch` —
  `SpeakerReloadTest`, 6 cases.
- `integrations/ada-voice/README.md` — Drop 32 section (why / what /
  ops contract / install / verified); drop count 31→32.
- `docs/ssot/jobs/voice/2026-12-23-speaker-profiles-live-reload.yml` —
  job trail with ops contract and follow-ups.

### Ops contract (the "how to use it" half of option a)

- Prefer mutating profiles through a live service (speaker_profiles
  tool, `/api/speakers/*`).
- After ANY out-of-band `speaker_profiles.json` edit, refresh live
  processes: `systemctl --user kill -s HUP ada-ha-tony ada-line-relay`
  on idc03, or `curl -X POST http://127.0.0.1:<ada-port>/api/speakers/reload`
  with the lane api key on pwa services.
- The `_save_enrolled` drift warning in the journal marks saves that
  overwrote an external edit.

## Verification

- All three patches `patch -p1 --dry-run` clean against ada-voice
  `origin/main` @ `375d17f` (target files unchanged since `28275c8`).
- Materialized patched tree in a scratch package: `python3 -m unittest
  tests.test_speaker_id` → **40/40 OK**, including the 6 new
  `SpeakerReloadTest` cases (out-of-band delete pickup, unchanged
  no-op, garbage/missing file keeps state, save roundtrip + drift
  warning, SIGHUP install/handle).
- NOT yet applied upstream or deployed — the drop awaits the normal
  ada-voice apply → idc02 staging → deploy-ada.sh flow (gates:
  tool-lint + pytest).

## spec_coverage

```yaml
spec_coverage:
  - item: "(a) SIGHUP/endpoint triggers _load_enrolled() refresh"
    status: done
    note: "reload() + SIGHUP handler in speaker_id.py; POST /api/speakers/reload in pwa_server.py — staged as Drop 32 patches, unit-tested 40/40"
  - item: "(b) _save_enrolled re-reads file and merges/mtime-checks"
    status: not-done
    note: "spec says prefer (a); not implemented — drift warning + sig tracking added as the hook it would need"
  - item: "(c) document 'never edit file directly' + provide admin CLI that talks to the service"
    status: partial
    note: "ops contract documented in README Drop 32 + job yml; REST reload endpoint IS the service-talking admin path; no standalone CLI script (endpoint + kill -HUP suffice)"
```

## Lessons

- `SpeakerIdentifier.get()` can first run on a tool-executor thread where
  `signal.signal` is illegal — install the handler lazily on every
  `get()` call (idempotent) rather than once at first construction.
- `_load_enrolled` used to accumulate into live dicts; making it
  build-then-swap + return bool is what makes reload safe against torn
  writes — pair it with atomic `os.replace` saves.
- mn01's `~/CascadeProjects/ada-voice` checkout was 2 commits behind
  origin/main but the three target files were unchanged — always
  `git diff <local> origin/main -- <files>` before staging patches.
- ada-voice `.venv` on mn01 has no pytest; `python3 -m unittest` runs
  the test file fine for patch verification (numpy present on system
  python).
