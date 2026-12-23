# Ada speaker profiles — admin runbook

Card: `speaker-profiles-live-write-race` (+ `-spec-gap`), ada-voice Drops
32+33. Store file: `~/.local/share/ada-voice/speaker_profiles.json` on
idc03 (override `ADA_SPEAKER_PROFILES`).

## NEVER edit the file directly

Every `SpeakerIdentifier` process (ada-ha-tony, ada-ha-michael,
ada-line-relay, one-off scripts) loads the file once and caches it in
memory; `_save_enrolled` fires on every enroll/auto-learn/metadata
change. An out-of-band edit (hand edit, second process, a script that
imports `SpeakerIdentifier`) is silently overwritten by the next save —
the 2026-12-23 incident deleted kk + merged โทนี่→tony via a second
process and only survived because no auto-learn fired before a manual
restart.

Drop 33's merge-on-save now preserves out-of-band edits instead of
overwriting them (three-way merge on mtime drift + memory resync), but
the rule stands: **mutate profiles only through a live service.**

## Mutate through the service

- **In a voice/chat session:** the `speaker_profiles` tool —
  `list`, `match`, `match_file`, `remove`, `re-enroll`, `enroll_file`,
  `alias` (rename_to, display_name, ha_person binding). Richest
  surface; use for anything the REST API lacks.
- **From a shell on idc03:** `scripts/speaker_admin.py` (ada-voice
  repo, Drop 33) — REST client for the running service:

  ```bash
  speaker_admin.py list
  speaker_admin.py reload                       # refresh in-memory state
  speaker_admin.py remove 'KK'
  speaker_admin.py metadata Tony --ha-person person.tony \
      --display-name Tony
  speaker_admin.py match clip.m4a               # identify a saved clip
  speaker_admin.py enroll clip.wav --name Tony \
      --ha-person person.tony --display-name Tony
  ```

  Connection: `--url` / `$ADA_API_URL` (default
  `http://127.0.0.1:8002` = ada-ha-tony), key via `--api-key` /
  `$ADA_API_KEY` / `--env-file <systemd EnvironmentFile>`. `.pcm`/`.wav`
  are read directly; other formats decode via ffmpeg.

- **Bulk/staging enroll:** `scripts/enroll_speakers.py` — ONLY with
  `--profiles <path>` for test/scenario stores. Without it the script
  writes the live file directly and now prints a warning saying so.

## If an out-of-band edit already happened

1. Refresh every live process so memory converges without waiting for
   a save: `systemctl --user kill -s HUP ada-ha-tony ada-ha-michael
   ada-line-relay` on idc03, or `speaker_admin.py reload` /
   `curl -X POST http://127.0.0.1:8002/api/speakers/reload` (api key).
2. Merge-on-save preserves the edit meanwhile; drifted saves log a
   WARNING `speaker_profiles.json changed on disk ... merged
   out-of-band state` — recurring warnings mean someone is still
   editing out-of-band.

## Failure modes worth knowing

- Save-time merge is three-way per profile name: local changes win
  conflicts, untouched profiles take the disk version. A same-profile
  concurrent edit (two processes changing the SAME speaker at once)
  resolves to the later save — keep mutations serialized through one
  service where it matters.
- Merge reads-then-writes without a lock: a write landing between stat
  and `os.replace` can still be overwritten, but the other side's next
  save drift-merges ours back (self-healing).
