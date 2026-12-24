# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174, fourteenth dispatch)

## What this run was

Fourteenth dispatch on the same card. Dispatches 1–13 produced the
full classification plus thirteen delta passes; the card auto-closed
each time and Tony re-spawned from the report page. This run took
the **02:54 manual re-spawn on mn01** — and unlike prior waves it
covers a REAL gap: **no dispatch ran during the 16xx/18xx/20xx/
22xx/00xx waves on 12-24/25** (rate-limit holds, fleet caps,
overload, staggered windows — all visible in card comms). The
evening `catalog-gap findings fp=` comments are runner-drift-rearm
posts, not dispatch waves. This pass covers the whole 14xx→02xx
gap in one shot.

## What I did

- Read the live card + merged classification report (153-name
  verdict table + thirteen prior `reaudit_delta_*` sections).
- Regenerated `--audit-context`: **catalog unchanged** since
  `152b4ea3c2a` (the 14xx dispatch_repos pin rotation) — 10 tools /
  66 deploys / 5 external, manifest still 66 deploys entries (no
  CRD/ollama-l7 entries yet — OPS-3185 apply still pending).
- Fresh per-host audit JSONs from the ~02:0x converge wave:
  tony-dell 02:17:53 (**fleet report** — keys con01/idc03/mn01/
  tony-macbook/tony-omen; idc02 excluded from the fleet leg by the
  active-dispatch guard), idc02 02:08:30 (35, local), tony-macbook
  02:07:30 (17, local), con01 02:10:00 (10, self-converge — spec fp
  `9f6b961eaaa2eec7` reproduced exactly, still literally current).
- tony-dell's LOCAL pass skipped 02:08:18 ("active dispatch on
  tony-dell — all targets busy") so the fleet JSON has no
  tony-dell key — covered by verbatim re-run instead.
- Verbatim audit-block re-runs ~02:56–03:00 staged at
  `/tmp/rt-gaps-0254/` (block extracted verbatim from
  `ansible/playbooks/audit-runner-tools.yml`, `inventory_hostname`
  substituted per host, fresh catalog.json): mn01 local, idc03 +
  tony-omen via ssh, tony-dell via ssh.
- **Cross-check:** verbatim outputs on idc03/mn01/tony-omen are
  name-set IDENTICAL to the same hosts' sections inside tony-dell's
  fleet audit JSON — two independent audit paths agree.
- Name-set diffs vs saved 14xx artifacts (idc02
  `/tmp/rt-gaps-1408/` JSONs + `out-*.txt`): EMPTY on every host
  except the two additions below. Per-name extraction/diff.
- Token histogram: exactly 227 UNCATALOGED + 8 MISSING-INFO
  (emergency-watchdog.py ×7 + staleness-sentinel.sh on omen);
  zero DRIFT / MISSING-DEST / DRIFT-INFO / UNJUDGED.
- chaba-phone: ssh :8022 timed out AND it dropped out of the fleet
  converge host list after 18:11 on 12-24 — unreachable this wave
  (last verified `~/.local/bin` EMPTY, 6+ waves).
- CRD pair sha256 re-verified on all 4 CRD hosts:
  crd-apply-wallpaper.sh `c855db6c736b` + crd-host-overlay.py
  `0ce4e4220333` — unchanged, installed==repo everywhere.

## Result

**Delta vs 14xx baseline: +2 new names, +2 host-findings, +0
resolved — 155 unique names / 235 host-findings across 8 hosts.**
Both new names classified this pass:

1. **`ollama-l7-proxy.py` (idc03) → declare_leaf.** Installed
   2026-12-24 16:11, sha256 `5cd1f518fe69` == repo source
   `ansible/files/idc03/local-bin/ollama-l7-proxy.py` byte-for-byte.
   Canonical home landed in `9c440a7d86e` (OPS-3166): idc03-base.yml
   `idc03_userbin_scripts` + user-unit
   `ansible/files/idc03/user-units/ollama-l7-proxy.service`. LIVE:
   service active since Dec24, `:11449 → 127.0.0.1:11434` Host-rewrite
   proxy for the ollama 403 guard in the litellm colab chain
   (declared in ssot.llm-gateway.yml). Proposed deploys entry:
   dest `ollama-l7-proxy.py`, source `ansible/files/idc03/local-bin/
   ollama-l7-proxy.py`, hosts `[idc03]`, required false, deploy
   `ansible:idc03-base.yml`, class leaf, delivery `[ansible]` —
   will verify OK on declaration.

2. **`disk-offload-wd750g.sh` (tony-dell) → transient ops script,
   no manifest entry; self-resolving.** Installed 2026-12-24 14:14,
   carded work OPS-3210 (repurpose-sda-wd-750g card, doing): one-shot
   rclone copy of the WD750G USB sda NTFS partitions →
   `gdrive:Disk-Archive/wd-750gb/`, phase 1 of the sda repurpose.
   LIVE: `disk-offload-wd750g.service` running since Dec24, rclone
   mid-copy (~365–560G, ETA ~1–1.5d). Host-local by design; deleted
   with the unit at OPS-3210 phase-3. The UNCATALOGED finding
   persists until then and self-resolves — removing the script
   mid-run would break a Restart=always unit, so NEVER auto-delete
   applies doubly here.

Routing: appended `reaudit_delta_2026-12-25-02xx` to
`docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
(YAML re-validated). No manifest or host mutations — report-only
per card spec. OPS-3185 apply pass now has THREE byte-verified
declare_leaf entries ready (crd-apply-wallpaper.sh,
crd-host-overlay.py, ollama-l7-proxy.py).

## Infra note — fleet converge RECOVERED

- tony-dell runner-tools-converge fleet pass ended its **13-
  consecutive rc=1 streak**: failures ran through 14:18 on 12-24;
  the 20:07 wave completed apply+audit+re-audit rc=0 (20:15:33) and
  has now gone **four consecutive clean cycles** (20:15, 22:12,
  00:10, 02:18). Evidence comms posted on
  timer-alert-tony-dell-runner-tools-converge (OPS-3180).
- Consequence: ansible-less hosts (idc03/mn01/tony-omen) have
  automated fleet audit coverage again — the 02:17 fleet JSON
  covers 5 remote hosts. idc02 was excluded from the fleet leg by
  the active-dispatch guard (its own local pass covered it);
  chaba-phone dropped from the fleet list after 18:11 and is
  unreachable.
- The evening fp churn on this card is fully explained: fleet
  auditing resumed at 20:07, each wave's active-dispatch host
  exclusions change the audited host set (and therefore the fleet
  fingerprint — fp covers whatever hosts are in the findings dict),
  and ollama-l7-proxy.py's 16:11 install is the only real finding
  delta in the window.
- tony-dell local pass skipped 02:08:18 on an active-dispatch
  guard while this session runs on mn01 — possible guard
  false-positive or a concurrent dell dispatch; harmless (verbatim
  re-run covered it).

## Files changed

- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — appended `reaudit_delta_2026-12-25-02xx`.
- `dispatch-outcome-20261225-025449-report-only-findings-from-audi.md`
  — this.

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml'))"`
- Fresh audit JSONs: `~/.local/state/chaba/runner-tooling-audit.json`
  on tony-dell (02:17:53 fleet report), idc02 (02:08:30),
  tony-macbook (02:07:30), con01 (02:10:00). Verbatim re-run
  outputs + catalog at `/tmp/rt-gaps-0254/` on mn01; same staging
  scp'd to idc03/tony-omen/tony-dell (`out-*.txt`, `audit-*.py`,
  `catalog-0254.json`). Prior-wave baselines preserved at
  `idc02:/tmp/rt-gaps-1408/`.
- `ssh tony-dell 'journalctl --user -u runner-tools-converge.service
  --since "2026-12-24 19:00"'` — fleet rc=0 at 20:15:33, 22:12:20,
  00:10:01, 02:18:11 (recovery + 4 consecutive clean cycles).
- `ssh idc03 'systemctl --user status ollama-l7-proxy.service'` —
  active running; `sha256sum ~/.local/bin/ollama-l7-proxy.py` ==
  `5cd1f518fe69…` == `ansible/files/idc03/local-bin/ollama-l7-proxy.py`.
- `ssh tony-dell 'systemctl --user status disk-offload-wd750g'` —
  active running; card OPS-3210 tracks the offload.
- Card comms carry the delta summary.

spec_coverage:
  - item: "binaries in ~/.local/bin not accounted for by runner-tooling.manifest.json — classify each (pin / declare leaf-or-catalog-only / remove)"
    status: done
    note: "155 unique names; +2 new this wave both classified: ollama-l7-proxy.py=declare_leaf, disk-offload-wd750g.sh=transient/no-action; 0 unclassified remain"
  - item: "deploy-registry drift — classify each"
    status: done
    note: "0 DRIFT-INFO/MISSING-INFO deploy findings beyond the verdicted by-design/needs_decision entries; 0 UNJUDGED"
  - item: "unjudged entries — classify each"
    status: done
    note: "0 UNJUDGED tokens in any current audit (227 UNCATALOGED + 8 MISSING-INFO only)"
  - item: "NEVER auto-delete — classification queue only"
    status: done
    note: "report-only; no manifest/host mutations; disk-offload-wd750g.sh explicitly kept (live Restart=always unit mid-copy)"
  - item: "Latest fingerprint fp=9f6b961eaaa2eec7"
    status: done
    note: "spec fp remains literally current — con01 reproduced it exactly at 02:10; this run covered the fresh 02:0x wave on all reachable hosts plus the un-dispatched 14xx->02xx gap"

lessons:
  - "Fleet-pass recovery changes audit coverage silently: once tony-dell's fleet apply stopped failing (20:07 on 12-24), the fleet audit JSON on tony-dell became a MULTI-HOST report that overwrites the local single-host one — check findings.keys() before assuming which hosts a JSON covers."
  - "The gaps-card fp is computed over whatever host subset the fleet audit leg covered — active-dispatch exclusions (!host) change the fingerprint with ZERO finding changes; fp churn alone does not mean new names."
  - "Carded one-shot ops scripts (disk-offload-wd750g.sh under OPS-3210) look like UNCATALOGED noise but are live Restart=always units mid-job — classify as transient/self-resolving, never remove_candidates while the unit runs."
  - "A new ~/.local/bin file can be fully pre-codified (repo source + playbook + user-unit, e.g. OPS-3166's ollama-l7-proxy) yet still land as UNCATALOGED until the next OPS-3185 manifest apply — check ansible/files/<host>/local-bin/ + the playbook's userbin list before judging promote-vs-declare."
  - "chaba-phone dropped out of the converge fleet list after 18:11 on 12-24 and ssh :8022 timed out — it is likely offline/asleep; last verified ~/.local/bin EMPTY. Don't block the wave on it; note unreachable and move on."
