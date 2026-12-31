# Dispatch outcome — chaba-app-ux-ui-icon-audit-persona-glyph-a02da5

Date: 2026-12-24 · Runner: idc03 · Card: `chaba-app-ux-ui-icon-audit-persona-glyph-a02da5` / AUD-3176

## Result

The audit target is the separate private repo `tonezzz/chaba-phone`, not the `chaba` repo checked out here. I cloned the Dell mirror into `.dispatch-scratch/chaba-phone-repo` inside this worktree and audited `dispatch/20261223-persona-icon-menu` at `7f65a5f`.

Most of the requested audit was already landed upstream by `07116d5` (`feat(ui): AUD-3176 icon audit`): the `voice-chaba` / `voice-kaewta` / `voice-ada-dev` module tiles and `personaId` wiring are gone, `PersonaRow` uses colored monogram avatars, `Modules.live` / `Modules.upcoming` collapse placeholder tiles into a "Coming soon" footer, and `NeedsYouScreen` uses Material icons instead of emoji/dingbats.

Two gaps remained and are now patched:

- `VoiceScreen` still had persona `FilterChip`s, leaving a second lane selector beside `PersonaRow`.
- `VoiceScreen` controls were text-only and had no link-status indicator.

Local chaba-phone commit `c06a904` on `audit-20261224` (based on `origin/dispatch/20261223-persona-icon-menu @ 7f65a5f`) removes the VoiceScreen selector, shows the active lane as read-only text, adds PlayArrow/Stop icons to start/stop, turns PTT into a circular mic FAB, and adds a colored link-status dot. The durable patch is committed in this repo at `docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-aud-3176-voice-surface.patch`; the trail note is `docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-aud-3176-voice-surface.yml`.

## Verification

- `git diff --check` clean in the chaba-phone clone.
- The generated format-patch reverse-applies cleanly against `c06a904`.
- Grep checks found no `voice-*` persona module tiles, no `personaId` module wiring, no NeedsYou emoji/dingbat glyphs, and no remaining VoiceScreen persona selector.
- `./gradlew --version` could not run on idc03: `JAVA_HOME` is unset and `java` is not installed. Build verification must happen on an Android-capable host (omen/con01) before merge.

## How to verify / finish

In a chaba-phone checkout based on `dispatch/20261223-persona-icon-menu`:

```sh
git am < docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-aud-3176-voice-surface.patch
./gradlew assembleDebug
```

Then confirm: home has only the `PersonaRow` selector, persona avatars are colored monograms, only live module tiles render plus the Coming soon footer, Needs You uses Material icons, Voice shows a read-only lane plus mic/link affordances.

spec_coverage:
  - item: "1. Remove duplicate persona module tiles; PersonaRow is the single selector"
    status: done
    note: "Already fixed by upstream 07116d5 for module tiles; this patch removes the remaining VoiceScreen persona chips so PersonaRow is the only selector."
  - item: "2. Persona glyph collisions"
    status: done
    note: "07116d5 replaced Person/Face/Group/Science icons with colored monogram avatars for all Persona enum entries."
  - item: "3. Dead module grid"
    status: done
    note: "07116d5 renders Modules.live only and collapses placeholders into a Coming soon footer."
  - item: "4. NeedsYouScreen Material icons"
    status: done
    note: "07116d5 replaced check/ask/queue/pause/star/status glyphs with Material icons; grep found no emoji/dingbat remnants."
  - item: "5. VoiceScreen controls"
    status: done
    note: "Patch c06a904 adds start/stop icons, a circular mic PTT control, and a colored link-status dot."
  - item: "6. Launcher icon"
    status: not-done
    note: "Low-priority finding; generic adaptive icon remains unchanged."
  - item: "Done-when: persona selection has one surface"
    status: done
    note: "After patch: only ChabaHome PersonaRow calls IdentityGate.claimFor; VoiceScreen is read-only for lane display."
  - item: "Done-when: persona icons distinguishable at a glance"
    status: done
    note: "Monogram initial + distinct avatar color per persona."
  - item: "Done-when: placeholder tiles pruned or grouped"
    status: done
    note: "Live modules only in grid; upcoming modules grouped in footer text."
  - item: "Done-when: NeedsYouScreen uses Material icons consistently"
    status: done
    note: "Verified in NeedsYouScreen.kt and grep for prior glyph set."

lessons:
  - This card's `repo: chaba` is misleading: the actual target is private `tonezzz/chaba-phone`; clone `tony-dell:CascadeProjects/chaba-phone` when the worktree is the chaba repo.
  - idc03 has no `java`/`JAVA_HOME`, so Android Gradle verification cannot run here; use omen/con01 or mark build verification pending.
  - `reports/*` is gitignored in chaba; durable patch artifacts belong under `docs/ssot/jobs/` or another tracked path.
  - Prior failed attempts still left useful upstream work: always inspect the target branch tip before reimplementing — `07116d5` had already landed most of AUD-3176.
