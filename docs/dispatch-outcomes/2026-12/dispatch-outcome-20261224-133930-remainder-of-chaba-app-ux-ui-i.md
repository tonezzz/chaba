# Dispatch outcome — chaba-app-ux-ui-icon-audit-persona-glyph-a02da5-spec-gap

Date: 2026-12-24 · Runner: idc02 · Card: `chaba-app-ux-ui-icon-audit-persona-glyph-a02da5-spec-gap` / AUD-3176 remainder

## Result

Spec-gap remainder covered exactly one item: **6. Launcher icon**.

Verified the finding is stale — the launcher icon already carries a Chaba mark. The target is the separate private repo `tonezzz/chaba-phone`; cloned the Dell mirror (`tony-dell:CascadeProjects/chaba-phone`) into `.dispatch-scratch/chaba-phone-repo` and inspected `dispatch/20261223-persona-icon-menu` at tip `7f65a5f` (the same tip the parent audit ran against).

Commit `3da3187` "feat: rename to Chaba App + generated hibiscus launcher icon" (2026-12-22, confirmed ancestor of `7f65a5f`) already shipped:

- Adaptive icon XMLs (`mipmap-anydpi-v26/ic_launcher{,_round}.xml`): `#260A20` deep-plum background, hibiscus foreground, monochrome layer.
- Foreground PNGs at all five densities (mdpi→xxxhdpi), transparent, flower centered inside the adaptive safe zone (alpha-bounds verified on xxxhdpi).
- Legacy full-bleed `ic_launcher.png` / `ic_launcher_round.png` at all five densities.
- Generator `tools/make-icon.py` on-branch: 5-petal hibiscus + stamen in `#880E4F/#D81B60/#F45191` petals, `#FFD54F` stamen, on `#260A20` plum.
- Manifest: `android:icon="@mipmap/ic_launcher"`, label "Chaba App". No `android:roundIcon` — harmless (minSdk 28 → every device renders the adaptive icon; roundIcon is a pre-26 hint).

The parent audit scoped to `app/src/main/java/dev/chaba/phone/ui` + `modules/Modules.kt` and never looked at `res/` — "generic adaptive icon, no Chaba mark" is incorrect. ดอกชบา (hibiscus) is the Chaba brand flower.

**No code change produced** — spec item already satisfied upstream. This is a no-op-with-evidence finish; card comms carry the `no-op` marker.

## Artifacts

- Trail note: `docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-aud-3176-launcher-icon-verify.yml`
- Card comms: verification summary posted to `chaba-app-ux-ui-icon-audit-persona-glyph-a02da5-spec-gap`.

## How to verify

```sh
# in a chaba-phone checkout on dispatch/20261223-persona-icon-menu:
git merge-base --is-ancestor 3da3187 HEAD && echo icon-commit-present
ls app/src/main/res/mipmap-anydpi-v26/ app/src/main/res/mipmap-xxxhdpi/
python3 tools/make-icon.py   # regenerates the same assets (Pillow required)
```

Visually: deep-plum rounded square, pink hibiscus with yellow stamen, centered in the adaptive safe zone.

## spec_coverage

Parent card items 1–5 were delivered by dispatch `20261224-125839-audit-of-app-src-main-java-dev` (upstream `07116d5` + patch `c06a904`, see its outcome doc); this card's scope was item 6 only.

```yaml
spec_coverage:
  - item: "6. Launcher icon — generic adaptive icon, no Chaba mark"
    status: done
    note: "Already satisfied: chaba-phone 3da3187 (ancestor of audited tip 7f65a5f) ships generated hibiscus mark — adaptive XML + foreground/legacy PNGs at all densities via tools/make-icon.py. Verified res/ + manifest; no patch needed. Trail: docs/ssot/jobs/infrastructure/2026-12-24-chaba-phone-aud-3176-launcher-icon-verify.yml"
  - item: "1-5. Persona selector/glyphs/module grid/NeedsYou/VoiceScreen (parent spec, covered by earlier dispatch)"
    status: done
    note: "Delivered by dispatch 20261224-125839 (07116d5 upstream + c06a904 patch); see dispatch-outcome-20261224-125839-audit-of-app-src-main-java-dev.md"
  - item: "Done-when: persona selection has one surface"
    status: done
    note: "Per prior dispatch: only ChabaHome PersonaRow selects lane after c06a904 removes VoiceScreen chips."
  - item: "Done-when: persona icons distinguishable at a glance"
    status: done
    note: "Monogram initial + distinct avatar color per persona (07116d5)."
  - item: "Done-when: placeholder tiles pruned or grouped"
    status: done
    note: "Modules.live only in grid; upcoming grouped in Coming soon footer (07116d5)."
  - item: "Done-when: NeedsYouScreen uses Material icons consistently"
    status: done
    note: "07116d5 replaced emoji/dingbat glyphs; grep-verified by prior dispatch."
```

lessons:
  - chaba-phone is a separate private repo (`tonezzz/chaba-phone`); clone `tony-dell:CascadeProjects/chaba-phone` into `.dispatch-scratch/` — card `repo: chaba` is misleading for app work.
  - Audit findings scoped to `ui/`+`Modules.kt` missed `res/`: before implementing launcher-icon work, `git log` the res/ tree — 3da3187 had already shipped the hibiscus mark two days before the audit.
  - "Generic adaptive icon" claims need an on-disk check of `mipmap-anydpi-v26/` + foreground PNGs, not just manifest/gradle inspection.
  - chaba-phone minSdk=28 → adaptive icons cover 100% of devices; legacy PNG mipmaps are convention/fallback, `android:roundIcon` absence is a non-issue.
