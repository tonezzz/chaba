# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, fifth dispatch)

## What this run was

Fifth dispatch on the same card. Dispatches 1–4 (17:07 mn01, 18:08 idc02,
20:08 idc02, 22:06 tony-dell) produced the full classification plus three
delta passes; the card auto-closed each time and Tony re-spawned from the
report page. This run took the **00:05 manual re-spawn on mn01** — NOT a new
fingerprint wave: no `catalog-gap findings fp=` comments since 22:10
(fp=7e8a4d6424e44c84, tony-macbook). The spec's "latest fingerprint
fp=9f6b961eaaa2eec7" is the stale 16:08 con01 wave — con01's findings are
still byte-identical to it.

## What I did

- Read the live card via board-api (column=doing, this dispatch running)
  + the merged classification report (154-name verdict table + three
  prior `reaudit_delta_*` sections).
- Fresh per-host audit JSONs: tony-dell 00:09:23 (64 findings), idc02
  00:06:03 (35), tony-macbook 00:09:30 (17) — all fingerprint-deduped,
  i.e. unchanged vs 22xx.
- Re-ran the playbook's audit python block verbatim with a fresh
  `tooling_catalog.py --audit-context` (10 tools / 66 deploys / 5
  external — manifest unchanged since the 17:14 catalog) on the
  ansible-less hosts ~00:15: mn01 (local, 8 findings), idc03 (17),
  tony-omen (85), con01 via the tony-dell relay (10 — sshd refuses
  direct keys, as before).
- chaba-phone via the dell->phone key (:8022): `~/.local/bin` EMPTY (0
  entries) — zero findings possible.
- Byte-verified the CRD pair on all 4 CRD hosts and checked git history
  for the previously "uncommitted" files.
- tony-dell fleet pass was in-flight (apply started 00:13:23; mn01
  excluded from apply because this dispatch is active — covered by the
  verbatim re-run instead).

## Result

**Delta: +0 new names, +0 host-findings, 0 unclassified, 0 UNJUDGED, 0
actionable.** 156 unique names / 236 host-findings across 8 hosts —
identical totals to the 22xx pass; every current finding carries a
verdict in the classification report.

**The one real change is a verdict upgrade, not a new finding:** the CRD
overlay caveat from 20xx/22xx is RESOLVED. Commits 520694dedd6 +
77c2da9220d (20:18–20:19) landed `ansible/files/crd/crd-host-overlay.py`
and the v2 `crd-apply-wallpaper.sh` on master — the 22xx dispatch's
"still uncommitted, no repo home" was stale. Verified 00:1x: installed
sha256 == repo on all 4 CRD hosts for BOTH files
(crd-apply-wallpaper.sh 77953af3edf2, crd-host-overlay.py
0ce4e4220333), and `crd-host-wallpaper.yml` now has an "Install host
overlay script" task on the same 4-host list. Verdicts updated in the
delta: crd-apply-wallpaper.sh declare_leaf now expects **OK** (not
DRIFT-INFO); crd-host-overlay.py promote_then_declare → **declare_leaf**
(second deploys entry, same playbook). Comms posted on
runner-tooling-catalog-apply-declare-leaf (OPS-3185) so both entries land
in that pass. Overlay process still live on mn01 (pid 2999309).

Unchanged: staleness-sentinel.sh still absent on tony-omen
(needs_decision), idc03 phone-watchdog .bak-v310 strays steady at 3,
con01's 10-name set byte-identical, drift card fp=cleared, follow-up
cards (apply-declare-leaf / schema-gaps / bin-remove-candidates) all
still backlog.

Routing: appended `reaudit_delta_2026-12-24-00xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only per
card spec.

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` —
  appended `reaudit_delta_2026-12-24-00xx`.
- `dispatch-outcome-20261224-000716-report-only-findings-from-audi.md` —
  this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- `sha256sum ~/.local/bin/crd-host-overlay.py` on any CRD host →
  0ce4e4220333… == `sha256sum ansible/files/crd/crd-host-overlay.py`.
- `ssh idc03/mn01/tony-omen/con01 'cd /tmp/rt-gaps && AUDIT_CATALOG="$(cat catalog.json)" python3 audit-bin.py <host>'`
  reproduces the verbatim audit (scripts left in remote /tmp/rt-gaps).
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service --since "2026-12-24 00:13"'` — fleet
  apply/audit completion lands after this report; its rearm JSON will
  overwrite tony-dell's local-only one.
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "0 unclassified across all 8 hosts; +0 new names this wave — 156 unique names all carry verdicts"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings in current audits; staleness-sentinel.sh MISSING-INFO on omen already carries needs_decision verdict"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; both CRD names classified declare_leaf, none removed"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "stale spec fp (16:08 con01 wave, still current — con01 findings unchanged); this run covered the 00:05 wave fresh audits of all 8 hosts"

lessons:
  - "A 'still uncommitted' verdict from a prior dispatch can go stale within hours — always re-check `git log`/`git show origin/master:` for the file before carrying promote_then_declare forward; the CRD overlay committed 20:18-20:19 and the 22xx pass missed it."
  - "runner-tools-converge excludes a host from the FLEET apply+audit when it has an active devin-task-* unit — running this card's dispatch on mn01 meant mn01 got zero automated audit coverage that cycle; the verbatim python-block re-run is the coverage fallback."
  - "con01 remains unreachable by direct ssh key from other hosts — the tony-dell relay (`ssh tony-dell 'ssh con01 ...'`) works for both file copy (base64 pipe) and command exec."
  - "chaba-phone check: `ssh tony-dell 'ssh -i ~/.ssh/id_ed25519_phone_dell -p 8022 tony@100.92.65.6 ...'` — the phone answers when unfrozen; ~/.local/bin has been empty since first catalog coverage."
