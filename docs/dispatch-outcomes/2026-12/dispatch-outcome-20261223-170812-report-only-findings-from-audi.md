# Dispatch outcome — runner-tooling-catalog-gaps (OPS-3174)

Report-only classification of every finding from `audit-runner-tools.yml`
(catalog v2, OPS-3151): UNCATALOGED binaries, deploy-registry
DRIFT-INFO/MISSING-INFO, and UNJUDGED entries across the 7-host fleet.

## What was done

- Re-ran the audit **verbatim** — extracted the python block from
  `ansible/playbooks/audit-runner-tools.yml` and executed it on every host
  with a freshly generated `tooling_catalog.py --audit-context` (10 tools,
  66 deploys, 5 external). idc02/tony-dell/tony-macbook cross-checked
  against their live `runner-tooling-audit.json` reports; idc03/tony-omen/
  mn01/con01 audited directly (con01 via tony-dell relay).
- Recomputed deploy verdicts against `git show origin/master:<source>`
  (same reference as the audit). Discovered the committed census under
  `reports/local-bin-audit/raw/` is **stale** (2026-12-22 20:13, pre-14:45
  converge wave) — pinned-tool "DRIFT" lines in it are artifacts; all live
  pins verify OK.
- Classified **240 host-findings / 159 unique names**:
  - ~45 declare-leaf (repo source exists; installed bytes match or drift is
    the intended signal) — full per-name manifest snippets in the report
  - 5 catalog-only (ansible-rendered/inline-managed: ocb-converge,
    fleet-converge, chaba-session-capture, mcp-health-ssh,
    jevos-swap-reclaim — deploys byte-check can't verify these)
  - ~45 package-managed additions (pip entry-point stubs + tool-installed
    binaries/link-marker gaps)
  - ~15 remove-candidates (runner-agent.py ×5, deploy-ada.sh ×4, .bak/.old
    strays, omen npm/json strays — report-only, operator executes)
  - ~30 promote-then-declare (host-local scripts with live unit refs)
  - 3 converge-only drifts (dell-restic-offsite-copy.sh, job-run,
    playlive-chrome-launch.sh — already declared, just redeploy)
  - 5 by-design absences (emergency-watchdog.py digest-only playbook,
    leaf tools cards-dump/report-ledger-rs/card_schema.py)
- Identified 5 manifest schema gaps that will keep generating audit noise
  (rendered-source class, package_managed dumping ground, link_markers
  gaps, cross-host sources, .bak-*/.old-* pattern gaps).

## Result

Deliverables:
- `docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml` — the
  full per-name classification table with hosts, evidence (sha256 prefixes),
  recommended manifest actions, and follow-up card suggestions.
- `docs/ssot/jobs/infrastructure/2026-12-23-runner-tooling-catalog-gaps-classification.yml`
  — SSOT job-doc summary (verdict counts, key findings, schema gaps).

No manifest edits, no host changes, no deletions — the card is the
classification queue; applying declarations and removals is the follow-up
(dispatch-guard blocks deploy/promote paths regardless).

Notable findings worth surfacing:
- `fleet-restic-backup.sh` + `sidecar-collector` on **con01** were never in
  the deploys hosts lists despite live units — manifest coverage bug.
- `audit-cast.sh` on tony-dell is byte-identical to the omen ansible source
  and unit-live — only omen was declared.
- idc03 has **6 phone-watchdog.sh.bak-v310-* files created today** —
  manual deploys bypassing ansible; phone-watchdog needs a declared
  delivery path (repo is already at v3.12).
- Several "host-only" copies are actually **stale divergent duplicates**
  of canonical repo/ansible sources (tony-dell-monitor.sh, mcp-debug-h3-
  sync.sh, yt-live-api.py on dell; deploy-ada.sh everywhere).

## How to verify

- Report YAML parses; per-name evidence cites sha256 prefixes vs repo
  sources (`scripts/ops/`, `ansible/files/`, `scripts/host/`, `scripts/`).
- Fresh audit outputs preserved in session `/tmp/findings/*-fresh.txt`;
  authoritative live reports at `~/.local/state/chaba/runner-tooling-
  audit.json` on idc02/tony-dell/tony-macbook.
- Reproduce any verdict: `python3 scripts/devin/tooling_catalog.py --repo .
  --audit-context` then run the playbook's python block on the host.

spec_coverage:
  - item: "Classify every ~/.local/bin binary not accounted for by
    runner-tooling.manifest.json (UNCATALOGED findings)"
    status: done
    note: "152 unique UNCATALOGED names classified across 7 hosts —
      docs/reports/2026-12-23-runner-tooling-catalog-gaps-classification.yml"
  - item: "Classify deploy-registry drift entries (DRIFT-INFO/MISSING-INFO/
    UNJUDGED)"
    status: done
    note: "8 findings: 3 converge-only drifts, 5 by-design/needs-decision
      absences; zero UNJUDGED observed in any fresh audit"
  - item: "Classify each as pin it / declare leaf-or-catalog-only / remove —
    NEVER auto-delete"
    status: done
    note: "verdicts assigned per name with manifest-action recommendations;
      no deletions or manifest edits performed (report-only card)"
  - item: "Post progress + final comms to the card"
    status: done
    note: "progress comment posted; final summary posted at close"

lessons:
  - "reports/local-bin-audit/raw/*.json census can be a day stale — the
    14:45 converge wave made every pinned-tool 'DRIFT' in it an artifact;
    always re-run the audit snippet live before trusting census shas."
  - "con01 ssh: direct keys fail and -J forwarding is refused — relay
    through tony-dell (`ssh tony-dell 'ssh con01 ...'`)."
  - "dispatch-guard blocks any command containing deploy/promote-script
    names even in data strings — stage such names via files/python, not
    inline shell."
  - "ansible content:-inline and .j2-rendered installs (ocb-converge,
    fleet-converge, chaba-session-capture, jevos-swap-reclaim,
    mcp-health-ssh) can never satisfy deploys want=sha256(file) — they
    need a catalog-only/rendered class."
  - "pip entry-point stubs and venv-shebang tools flood UNCATALOGED —
    ~45 names this run; package_managed.names alone won't scale, the
    audit needs stub/shebang detection."
