# Dispatch outcome — speaker-auto-learn-quarantine (closure verification)

Card: `speaker-auto-learn-quarantine` — "speaker-ID auto-learn has no
quarantine — polluted profiles self-reinforce". Tony re-queued the card
at 08:47 +07 after the full chain (design → hybrid pick → impl →
deploy) had already landed; this dispatch verifies the end state and
closes the loop.

## State found (all verified live, not from memory)

- **Design**: `docs/ssot/jobs/ada/2026-12-23-speaker-auto-learn-quarantine-design.yml`
  — merged earlier today; hybrid (foreign-print gate + quarantine flag +
  contested-session suppression) approved by Tony 06:33 via board
  request `design-written-docs-ssot-jobs-ada-2026-1-40f961`.
- **Implementation**: OPS-3106 (`speaker-auto-learn-quarantine-impl`,
  repo ada-voice) — ada-voice commit `2585d2b` merged to `origin/main`
  as `6cd77e1b` at 08:24; pytest gate 241s green.
- **Deploy**: `speaker-auto-learn-quarantine-impl-spec-gap` ran
  `deploy-ada.sh` on idc03 ~08:37 +07 (tool-lint clean, 2200 pytest
  pass, 7/7 ada units active, health ok).
- **Live verification (this dispatch, ssh idc03 ~08:5x +07)**:
  - `~/CascadeProjects/ada-voice` HEAD = `6cd77e1` (the quarantine
    merge); `speaker_id.py` carries all three env knobs
    (`ADA_SPEAKER_AUTO_LEARN_FOREIGN_MIN=0.60`,
    `ADA_SPEAKER_QUARANTINE_REFUSALS=3`,
    `ADA_SPEAKER_SESSION_CONTESTED=3`), `meta[quarantined]` persistence,
    `set_quarantine`, and `speaker_profiles` quarantine/release actions.
  - `ada-ha-tony.service` restarted 08:37:28 — running the new code;
    loaded 3 enrolled profiles at 08:37:35.
  - Journal shows the gate live and NOT over-blocking: 08:41
    `auto-learned voiceprint for 'ผู้ใหญ่ใจดี' (own=0.61, samples=3)` —
    a clean print accepted under the foreign-print gate. Fresh
    enrollments of `ผู้ใหญ่ใจดี` (samples 1→3) since deploy.
  - No quarantine/refusal/contested events yet — expected; the gates
    only fire on borderline foreign matches.

## What changed in this worktree

- `docs/ssot/jobs/ada/2026-12-23-speaker-auto-learn-quarantine-design.yml`
  — added `as_built:` block recording impl commit, deploy run, and live
  verification evidence; handoff line updated (OPS-3106 no longer
  "queued").
- This outcome doc.

## Notes / observations

- The kk profile deleted 2026-12-23 has NOT been re-enrolled under that
  name; post-deploy enrollments are `ผู้ใหญ่ใจดี`. Re-enroll under the
  new gates remains an operator action whenever wanted — it is not a
  blocker for this card (the quarantine mechanism is name-agnostic).
- OPS-3106 (`speaker-auto-learn-quarantine-impl`) sits in `review`
  pending its own sweep; its spec-gap remainder (deploy) auto-closed
  done at 08:45.

## Verification

- `ssh idc03`: ada-voice HEAD `6cd77e1`, grep confirms all three layers
  in `backend/speaker_id.py` + `tools.d/speaker_profiles.py`;
  `systemctl --user show ada-ha-tony` ActiveEnterTimestamp 08:37:28;
  `journalctl --user -u ada-ha-tony` shows post-deploy enroll +
  auto-learn lines.
- Design-doc YAML re-validated with `yaml.safe_load` after edit.

spec_coverage:
  - item: "Evaluate option (a) probation prints"
    status: done
    note: "design doc — literal form self-defeating; session-granularity slice adopted as layer 3, per-print schema v3 deferred"
  - item: "Evaluate option (b) auto-learn score>=threshold + no competing profile within MARGIN"
    status: done
    note: "design doc — corrected form implemented: foreign-print gate in auto_learn (2585d2b, live on idc03)"
  - item: "Evaluate option (c) per-profile contamination flag disabling auto-learn until manual re-enroll"
    status: done
    note: "design doc — implemented: meta[quarantined] + speaker_profiles quarantine/release + auto-set on refusal streaks (2585d2b, live)"
  - item: "Needs design — _identify_scored_core + enroll() own-voice guards are the touch points"
    status: done
    note: "design doc answered: _identify_scored_core unchanged (margin gates label); auto_learn got enroll()'s foreign-scan guard"
  - item: "Implement the chosen option (hybrid, Tony-approved 06:33)"
    status: done
    note: "OPS-3106 merged 6cd77e1b + deployed via impl-spec-gap card; verified live this dispatch (see above)"

lessons:
  - "A re-queued 'needs design' card whose chain already landed resolves fastest as a live-verification dispatch: ssh the deploy host, confirm HEAD + unit restart + journal evidence, then close — do not redo design work."
  - "ada-ha-tony restart timestamp (systemctl ActiveEnterTimestamp) vs deploy-merge time is the cheapest proof a service runs new code; pair with a journal line showing the new log format."
  - "auto-learn log lines now carry own=<score> — grep 'auto-learned voiceprint' + 'auto-learn refused' in journalctl -u ada-ha-tony to audit gate behavior without enabling debug."
