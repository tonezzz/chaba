# Dispatch outcome — investigate `fail:ada_camera_snapshot`

## Verdict

**Correct-by-design friction for the signature; a real tool bug found and
fixed in the audit pipeline.**

The 5 `fail:ada_camera_snapshot` results on 2027-01-01 (session
`5b49c8c49e`, chaba-phone, Tony testing at 18:11–18:28 +07) are honest
failures, not defects: Tony archived the XMEye VMS stack on mn01 earlier
that same day (~10:36 +07, card `mn01-xmeye-vms-archived-2027-01-01`,
OPS-3926) to offload ~700M RSS + ~38% CPU. `vms-snap.service` (:8377, the
`ADA_VMS_SNAP_URL` backend) has been inactive/disabled since — verified
live on mn01: both units down, `:8377/health` connection refused.

Tool path behaved exactly as designed: `vms_camera.snapshot()` gets
connection-refused → `RuntimeError("camera snapshot service unreachable")`
→ `_camera_snapshot`'s generic except tries `stale_snapshot()` (camwall
last-good manifests) → the guessed names (`guard`, `1`, `living_room`)
match no cam slug → honest `{'error': ..., 'ok': False}`. The args were
reasonable per schema — `guard` is a literal example in `VMS_INSTRUCTIONS`.
Ada relayed the failure correctly to Tony.

## Audit-pipeline bug found + fixed (this worktree)

`audit/session-2027-01-01` reported **sessions: 0** with every finding
tagged "(no transcript in window)" — because `fetch_transcripts` ran
`find -name '2026-*.md'` and every 2027 transcript is named `2027-*.md`.
The transcript `2027-01-01-5b49c8c49e.md` existed inside the window. The
same hardcoded glob (plus a stale idc01 host — the live unit is on idc03)
lived in `.devin/skills/ada-transcript-audit/SKILL.md`.

Changes:
- `scripts/ada/session-audit.py` — glob → `20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*.md`,
  docstring updated. `--selftest` PASS; live `find` on idc03 verified to
  return the ten 2027-01-01 transcripts.
- `.devin/skills/ada-transcript-audit/SKILL.md` — same year-agnostic glob;
  `ssh idc01` → `ssh idc03` in both snippets.

Job record: `docs/ssot/jobs/ada/2026-01-02-fail-ada-camera-snapshot.yml`.

## Not done / follow-ups

- **Deploy pending**: the daily audit runs from a self-contained install
  at `~/.local/share/session-audit/` on tony-dell — the fix goes live on
  the next `install-session-audit.sh` run (not deployed; dispatch scope).
  Until then the audit stays transcript-blind for all of 2027.
- **Signature will recur while VMS is archived** — that is honest signal
  (property-cam asks genuinely cannot be served), not noise. It stops
  when Tony restores the stack or stops asking.
- **Follow-up card filed**: `ada-camera-snapshot-go2rtc-fallback-on-vms-down`
  (ADA-4055) — on service-unreachable, `_camera_snapshot` never tries the
  go2rtc home-cam fallback (`_cctv_grab` only runs on LookupError), so
  'coffee corner'/'c201'/'c100' asks fail even though go2rtc on tony-dell
  is alive. Spec warns against a blind `_cctv_grab` call (dead-shim
  ~150s hang via `_vms_publish` timeouts) — gate on `_CCTV_CAMS`/
  `_YT_CAMS` membership.

## How to verify

- `python3 scripts/ada/session-audit.py --selftest` → PASS.
- `ssh idc03 "find ~/.local/share/ada/transcripts -name '20[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*.md' -newermt @<epoch>"`
  → returns `2027-*.md` files.
- After `install-session-audit.sh` on tony-dell: next daily audit shows
  real session counts for 2027 and drops the "(no transcript in window)"
  suffix.
- Live state: `ssh mn01 systemctl --user is-active xmeye-vms vms-snap` →
  inactive until Tony runs the restore command on the archive card.

spec_coverage:
  - item: "Investigate Ada session-audit signature `fail:ada_camera_snapshot`"
    status: done
    note: "root-caused end-to-end: journal call pairs, tool code path, archive card, live unit state"
  - item: "Latest evidence: camera snapshot failed: camera snapshot service unreachable"
    status: done
    note: "explained — vms-snap :8377 archived on mn01 2027-01-01; honest error path verified in vms_camera.py + _camera_snapshot"
  - item: "Report: CMS page `ada-session-audit` + MDDB `ada-ha-scenario-reports` key `audit/session-2027-01-01`"
    status: done
    note: "both fetched — MDDB doc and CMS page confirm sessions:0/fail=5; blindness root-caused to the 2026-*.md glob"
  - item: "Decide: tool bug / schema-description issue / display-side / correct-by-design friction; fix or document and close"
    status: done
    note: "verdict: correct-by-design friction (signature) + tool bug (audit glob, fixed in worktree); job record + follow-up card ADA-4055 filed"

lessons:
  - "Year-rollover bugs hide in date-globs: session-audit's find -name '2026-*.md' went blind on 2027-01-01 — every audit finding looked orphaned ('no transcript in window'). Audit scripts must glob year-agnostically (20[0-9][0-9]-*) or derive the prefix from the window."
  - "A 'service unreachable' fail can be a deliberate archive, not an outage — check for a same-day ops card (mn01-xmeye-vms-archived) before treating backend-down signatures as incidents."
  - "ada_camera_snapshot has TWO fallback tiers with different triggers: LookupError (404) -> _cctv_grab/go2rtc; generic error -> stale_snapshot only. Service-down skips the go2rtc path entirely — filed as ADA-4055."
  - "The ada-transcript-audit SKILL.md had drifted twice: hardcoded 2026-*.md AND stale host idc01 (live unit moved to idc03) — skills that embed ssh one-liners rot silently; the audit docstring's host list is the SSOT to mirror."
