#!/usr/bin/env python3
"""converge-check — scheduled ansible --check --diff digest -> per-host cards.

OPS-1675 detect -> fix loop. Runs the safe, idempotent converge
playbooks with their *_apply var + ansible --check --diff, per host,
and files ONE digest card per host (`converge-digest-<host>`) listing
what would change plus the exact apply command.

Phase 2 (auto-apply): a drift item is applied automatically ONLY when
every changed task resolves to a whitelisted converge module
(file/package/systemd-enable class — see module_safe) AND no diff
path matches MANUAL_PATTERNS AND the playbook check itself was clean.
Anything else stays digest-only. Applied pairs are re-checked
immediately; two consecutive apply failures suspend auto-apply for
that pair until a clean check resets it. CONVERGE_AUTO_APPLY=0
restores phase-1 report-only behavior. Playbooks in
DIGEST_ONLY_PLAYBOOKS (apply paths with side effects the module
whitelist cannot see — e.g. notified handler restarts) are detected,
carded and consult-advised but never auto-applied, not even via the
consult-apply expansion; their own guarded converge path owns repair.

Phase 3 (consult lane, OPS-1712): drift items that fail classify_apply
(unsafe module, unmapped task, manual-pattern, suspended, apply-failed,
change-cap) are serialized as consult prompts (same evidence-only text
as --emit-fixtures rows) and POSTed to a LiteLLM consult alias —
consult-flash for routine items, consult-pro/consult-claude for
manual-pattern-flagged ones. Verdicts are ADVISORY: they are logged to
the digest card and to state (agreement vs the deterministic policy,
which always says escalate for these items) but never change the apply
decision unless CONVERGE_CONSULT_APPLY=1 AND the verdict is 'answer'
AND consult_apply_safe passes — whitelisted-adjacent module classes
only (get_url with pinned checksum, service/systemd restart|reload of a
declared unit). MANUAL_PATTERNS paths, secrets, NetworkManager and
credentials can never consult-apply. CONVERGE_CONSULT=0 disables the
lane; CONVERGE_CONSULT_MAX_CALLS caps paid calls per run; verdicts are
cached per drift fingerprint so persistent drift doesn't re-bill.

Why this exists alongside config-drift-audit.py: the audit's report
mode verifies presence/state of known artifacts; --check --diff on the
apply path additionally catches CONTENT drift the stat checks can't
see (someone edits a codified file in place). wifi-profiles apply tasks
are nmcli command calls which can't preview under --check — its
DRIFT-AUDIT verdict still reports drift, diffs just won't show; its
command/shell tasks are never auto-appliable.

Secrets playbooks are deliberately NOT in CONVERGES: --diff would
render secret values into the card.

Card semantics mirror config-drift-audit.py: create in review on first
drift, comment only when the per-host signature changes, daily
still-drifting heartbeat, auto-close when the host is clean. Unreachable
(portable/asleep) hosts are skipped, never carded. State
~/.local/state/converge-check.json.

Env: BOARD_API/RUNNER_API override board-api, CHABA_REPO overrides repo
root, CONVERGE_STATE overrides the state file, ANSIBLE_PLAYBOOK overrides
the binary (default: PATH then /usr/bin — the tony-dell system ansible
is the canonical scheduled-job controller), CONVERGE_AUTO_APPLY=0
disables phase-2 auto-apply, CONVERGE_CHECK_WORKERS sets the --check
phase thread-pool size (default 4; 1 restores sequential checks).
Census lane: CONVERGE_CENSUS=0 disables the rotating discovered-pair
slice (converge_census.py static analysis — digest-tier pairs only,
never auto-applied or consult-billed; per-pair error/unreachable
backoff lives in state["census"]), CONVERGE_CENSUS_DAILY sets the slice
size (default 25), CONVERGE_CENSUS_PROMOTE_CLEAN sets the consecutive
successful checks an auto-tier pair needs before it may auto-apply
through classify_apply (default 3; 0 disables promotion). A
non-blocking flock on <state>.lock makes a second concurrent run exit
cleanly — the next timer tick is the retry queue.
Phase-3 consult env: CONVERGE_CONSULT=0
kills the lane, CONVERGE_CONSULT_MODEL/_MODEL_MANUAL pick the LiteLLM
aliases, CONVERGE_CONSULT_TIMEOUT/_MAX_CALLS bound cost,
CONVERGE_CONSULT_APPLY=1 enables the whitelisted-adjacent apply
expansion (default off — advisory only), LITELLM_URL/LITELLM_KEY*
follow consultant-bench.py conventions. --emit-fixtures [PATH] appends
consultant fixture rows (fixtures/consultant-tasks.jsonl shape) for
every drift verdict — default reports/converge-review/
converge-review.jsonl (append log, gitignored; substance-deduped by
fingerprint so persistent drift doesn't multiply cases; promote into
fixtures/ deliberately).
"""
import concurrent.futures
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - tony-dell system python has it
    yaml = None

REPO = Path(os.environ.get(
    "CHABA_REPO", Path.home() / "CascadeProjects/chaba")).expanduser()
ANSIBLE_DIR = REPO / "ansible"
STATE = Path(os.environ.get(
    "CONVERGE_STATE",
    Path.home() / ".local/state/converge-check.json")).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")
CARD_PREFIX = "converge-digest-"
ICT = timezone(timedelta(hours=7))

# The --check --diff pairs are independent read-only ansible runs; a small
# thread pool keeps the daily sweep inside the 60m unit timeout as
# CONVERGES grows (95 pairs on 2026-12-12 pushed sequential runs past it —
# card jobrun-regress-ansible-converge-check-tony-dell). CONVERGE_CHECK_WORKERS
# overrides; 1 restores the original sequential behavior.
try:
    CHECK_WORKERS = max(
        1, int(os.environ.get("CONVERGE_CHECK_WORKERS", "4")))
except ValueError:
    CHECK_WORKERS = 4

# Census lane (converge_census.py): a rotating daily slice of
# playbook×host pairs discovered by static analysis — coverage grows
# monotonically without hand-editing CONVERGES. Census pairs are
# digest-only at runtime (drift is carded, never auto-applied, never
# consult-billed) regardless of static tier; promotion to the apply
# path is a separate gated step. Per-pair state lives under
# st["census"]: errors/unreachable defer with exponential backoff
# (1d -> 7d cap) instead of carding daily; unreachable portable hosts
# retry every 2d. CONVERGE_CENSUS=0 disables; CONVERGE_CENSUS_DAILY
# sets the slice size (default 25 — ~160 eligible pairs cycle in ~a
# week, new playbooks enter ahead of rechecks via last_attempt sort).
CENSUS_ENABLED = os.environ.get("CONVERGE_CENSUS", "1") != "0"
try:
    CENSUS_DAILY = max(
        1, int(os.environ.get("CONVERGE_CENSUS_DAILY", "25")))
except ValueError:
    CENSUS_DAILY = 25
# Promotion gate: a census pair whose static tier is 'auto' earns the
# classify_apply path after CENSUS_PROMOTE_CLEAN consecutive successful
# checks (clean or drift — both prove the check path works; drift
# safety is still decided per-change by classify_apply). The flag is
# recomputed every record, so an error streak demotes automatically.
# Digest-tier pairs never promote — their apply path has side effects
# static analysis can't clear. CONVERGE_CENSUS_PROMOTE_CLEAN=0 disables
# promotion entirely (all census pairs stay digest-only).
try:
    CENSUS_PROMOTE_CLEAN = max(
        0, int(os.environ.get("CONVERGE_CENSUS_PROMOTE_CLEAN", "3")))
except ValueError:
    CENSUS_PROMOTE_CLEAN = 3

# (playbook, host, apply_var) — the SAFE_CONVERGE set: playbooks whose
# apply path is idempotent file/unit convergence. fleet-health has no
# apply var (read-only); secrets-converge excluded (diff leaks secrets);
# everything else is ops/remediation, not baseline converge.
CONVERGES = [
    ("playbooks/tony-macbook-net.yml", "tony-macbook",
     "tony_macbook_net_apply"),
    ("playbooks/tony-macbook-base.yml", "tony-macbook",
     "tony_macbook_base_apply"),
    # macbook-stay-on.yml converge-checks the 2026-11-27 stay-on bundle
    # (GNOME sleep-inactive-*-type='nothing', logind hibernate.conf
    # HandleLidSwitch=suspend, HA automation.mac_plug_charge_band_80_60
    # parked off) and emits a DRIFT-AUDIT verdict. DIGEST-ONLY: apply
    # notify-restarts systemd-logind, POSTs to tony-ha, and writes dconf —
    # none visible/safe to auto-apply; the HA + gsettings legs degrade to
    # 'unverified' (never drift) when omen or the session bus is absent.
    # Card macbook-stay-on-ssot-declaration-gap (KNB-3249).
    ("playbooks/macbook-stay-on.yml", "tony-macbook",
     "macbook_stay_on_apply"),
    ("playbooks/mn01-base.yml", "mn01", "mn01_base_apply"),
    ("playbooks/tony-omen-base.yml", "tony-omen", "tony_omen_base_apply"),
    ("playbooks/tony-omen-services.yml", "tony-omen",
     "tony_omen_services_apply"),
    # tony-omen-user-services.yml converges the user-level LLM unit
    # files + podman quadlets (ollama, gpu-llama-worker, voice-miniapp,
    # ha-live, opencode-serve, jev decision units, gemini-ollama-proxy,
    # openjev-student). Copy-only + daemon-reload + enable — never
    # restarts running services. Codified 2026-12-05.
    ("playbooks/tony-omen-user-services.yml", "tony-omen",
     "tony_omen_user_services_apply"),
    # idc02-jev-services.yml converges the Jev decision-layer user
    # units on idc02 (jevos, open-jev, jev-retrain pair). Copy-only +
    # daemon-reload + enable — never restarts. Codified 2026-12-05.
    ("playbooks/idc02-jev-services.yml", "idc02",
     "idc02_jev_services_apply"),
    # idc02-vcast-yolo-gesture.yml converges yolo-gesture.service (YOLO
    # hand-pointer -> vcast rooms, card
    # rebuild-gesture-control-using-yolo-83cf4a) + reports the detector
    # venv. Copy-only + daemon-reload + enable --now on apply; the venv
    # bootstrap is command-class (never auto-applied). Codified 2026-12-19.
    ("playbooks/idc02-vcast-yolo-gesture.yml", "idc02",
     "idc02_vcast_yolo_apply"),
    # jevos-service.yml converges jevos.service on idc03 (the unit whose
    # header always claimed this playbook managed it — the original was
    # never committed). Copy + daemon-reload + enable — never restarts.
    # Recreated 2026-12-05 with the tailnet-IP ExecStart (card
    # jevos-authority-flip-idc03-prep).
    ("playbooks/jevos-service.yml", "idc03",
     "jevos_service_apply"),
    # con01-jev-services.yml converges the relocated open-jev user unit
    # on con01 (gemma-3-4b-it :8777, from idc02 2026-12-05 / OPS-1828).
    # Copy-only + daemon-reload + enable — never restarts. Codified
    # 2026-12-05.
    ("playbooks/con01-jev-services.yml", "con01",
     "con01_jev_services_apply"),
    ("playbooks/tony-dell-base.yml", "tony-dell", "tony_dell_base_apply"),
    ("playbooks/idc03-base.yml", "idc03", "idc03_base_apply"),
    ("playbooks/idc02-base.yml", "idc02", "idc02_base_apply"),
    ("playbooks/con01-base.yml", "con01", "con01_base_apply"),
    ("playbooks/wifi-profiles.yml", "tony-macbook", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "tony-dell", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "tony-omen", "wifi_apply"),
    ("playbooks/wifi-profiles.yml", "mn01", "wifi_apply"),
    # deploy-mcp-scripts.yml converges ~/.config/devin/mcp-scripts/ —
    # copy-only, no become, no apply gate (the copy IS the converge, same
    # model as deploy-runner-tools.yml). The apply var is accepted for
    # converge-check compatibility; the playbook ignores it.
    ("playbooks/deploy-mcp-scripts.yml", "tony-dell", "mcp_scripts_apply"),
    ("playbooks/deploy-mcp-scripts.yml", "tony-macbook", "mcp_scripts_apply"),
    ("playbooks/deploy-mcp-scripts.yml", "tony-omen", "mcp_scripts_apply"),
    ("playbooks/deploy-mcp-scripts.yml", "idc03", "mcp_scripts_apply"),
    ("playbooks/deploy-mcp-scripts.yml", "idc02", "mcp_scripts_apply"),
    # deploy-doc-archive.yml converges the doc-archive service sources +
    # user unit on idc03 (stacks/idc01/doc-archive -> ~/.local/share/
    # doc-archive). File copies are the converge; the service RESTART is
    # gated on doc_archive_apply and only fires when sources/unit
    # changed — restart tasks classify unsafe for auto-apply, so daily
    # drift detection reports and a dispatch/human applies. Codified
    # 2026-12-18 (card ansible-doc-archive-deploy-playbook, replaces the
    # manual deploy.sh that left ADA-2590's gmail door undeployed 3d).
    ("playbooks/deploy-doc-archive.yml", "idc03", "doc_archive_apply"),
    # deploy-devin-mcp-config.yml converges ~/.config/devin/mcp_config.json
    # onto ssot.mcp.yml via generate-mcp-config.py + mcp-config-merge.py
    # (live secrets preserved onto <PRIVATE_> placeholders; live-only
    # servers never deleted). Audit-only under --check; apply gated on
    # mcp_config_apply AND not check_mode. Agent lanes only — idc02/idc03
    # carry no devin mcp_config.json. Codified 2026-12-06.
    ("playbooks/deploy-devin-mcp-config.yml", "tony-omen",
     "mcp_config_apply"),
    ("playbooks/deploy-devin-mcp-config.yml", "tony-dell",
     "mcp_config_apply"),
    # deploy-nesttools-surfaces.yml converges the remaining NestTools
    # lane surfaces declared in playbooks/vars/nesttools-surfaces.yml:
    # opencode.json mcp section merges (idc02/tony-dell/tony-macbook),
    # macbook mcp-debug allowlist file, agy mcp_config.json mcpServers
    # section + agy-readonly server.py (mn01/tony-dell), and the
    # ada-voice tools.d manifest generated surface (idc03/tony-omen —
    # SURFACE-PENDING until OPS-1891 gen-tool-surfaces.py lands; the
    # entries are pre-wired so coverage activates automatically).
    # Section+generated installs are apply-gated on nesttools_apply;
    # file copies are the converge itself. One aggregate canonical
    # DRIFT-AUDIT line per host. con01 declares no surface — not listed.
    # Codified 2026-12-06.
    ("playbooks/deploy-nesttools-surfaces.yml", "idc02",
     "nesttools_apply"),
    ("playbooks/deploy-nesttools-surfaces.yml", "tony-dell",
     "nesttools_apply"),
    ("playbooks/deploy-nesttools-surfaces.yml", "tony-macbook",
     "nesttools_apply"),
    ("playbooks/deploy-nesttools-surfaces.yml", "mn01",
     "nesttools_apply"),
    ("playbooks/deploy-nesttools-surfaces.yml", "idc03",
     "nesttools_apply"),
    ("playbooks/deploy-nesttools-surfaces.yml", "tony-omen",
     "nesttools_apply"),
    # deploy-playlive-browser.yml converges the PlayLive browser lane —
    # local playlived daemon + headless CDP Chrome on the cloned
    # Google-login profile — for hosts in the playlive_browser inventory
    # group. File/unit converge is copy+template only; service start and
    # npm install stay gated on playlive_browser_apply (GUI side-effects,
    # never auto-applied). Codified 2026-12-06.
    ("playbooks/deploy-playlive-browser.yml", "tony-macbook",
     "playlive_browser_apply"),
    # search-index-converge.yml converges the OPS-1843 search-index
    # producer substrate on tony-dell — work dirs (file) + bank-harvest
    # venv (command-class: detected but never auto-applied, correct —
    # venv creation is rare and pip needs network). rclone remote,
    # pdftotext and secret slots are verify-only probes. No apply gate,
    # same model as deploy-mcp-scripts; apply var accepted for
    # converge-check compatibility.
    ("playbooks/search-index-converge.yml", "tony-dell",
     "search_index_converge_apply"),
    # mddb-ops-maintenance.yml converge lane deploys the canonical quadlet
    # (copy-only + daemon-reload/restart-on-change). The 'compact' tag is
    # never invoked — converge-check runs untagged, and the compact tasks
    # additionally require -e mddb_ops_compact_apply=true.
    ("playbooks/mddb-ops-maintenance.yml", "idc03",
     "mddb_ops_maintenance_apply"),
    # ollama model catalog (card ansible-ollama-model-catalog): per-host
    # /api/tags vs docs/ssot/infrastructure/ssot.ollama-models.yml; pulls
    # missing declared models on apply. command-class uri pulls are NOT
    # auto-appliable — digests stay manual-apply. kk-mac runs over its
    # tailnet ollama API (no ssh).
    ("playbooks/ollama-models.yml", "idc02", "ollama_models_apply"),
    ("playbooks/ollama-models.yml", "idc03", "ollama_models_apply"),
    ("playbooks/ollama-models.yml", "con01", "ollama_models_apply"),
    ("playbooks/ollama-models.yml", "tony-dell", "ollama_models_apply"),
    ("playbooks/ollama-models.yml", "tony-omen", "ollama_models_apply"),
    ("playbooks/ollama-models.yml", "kk-mac", "ollama_models_apply"),
    # systemd-governance.yml converges declared CPUWeight/IOWeight
    # drop-ins (ssot.systemd-governance.yml via scripts/
    # systemd-governance.py). Drop-in diffs always trip the .d/
    # MANUAL_PATTERNS flag — drift is detected here but auto-apply
    # stays blocked pending human review (deliberate).
    ("playbooks/systemd-governance.yml", "idc03",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "idc02",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "con01",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "tony-omen",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "tony-dell",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "mn01",
     "systemd_governance_apply"),
    ("playbooks/systemd-governance.yml", "tony-macbook",
     "systemd_governance_apply"),
    # jobs-units-converge.yml converges committed systemd/generated/<host>/
    # manifests (rendered from ssot.jobs.yml) into ~/.config/systemd/user —
    # copy + one user-scope daemon-reload + enable/start rendered .timers.
    # Kills the per-host manual scp/systemctl install lane (OPS-2079).
    # All changed modules are whitelist-safe (copy/file/systemd) so drift
    # auto-applies — including NEW-unit drift: the copy task surfaces the
    # absent files as whitelisted changes, the check-mode timer probe keeps
    # the play rc=0 (pre-2026-12-13 it exited rc!=0 -> status=error ->
    # auto-apply permanently blocked; OPS-2320), and the real apply
    # enables the freshly-copied timers in the same pass. Orphan prune is
    # wired permanently via EXTRA_E below (card
    # enable-jobs-units-prune-in-converge-chec-8fa596 — ~15 orphan
    # rendered-unit pairs on tony-dell alone were failing
    # jobs-render-drift forever).
    ("playbooks/jobs-units-converge.yml", "tony-dell",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "tony-omen",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "idc02",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "idc03",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "con01",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "mn01",
     "jobs_units_apply"),
    ("playbooks/jobs-units-converge.yml", "tony-macbook",
     "jobs_units_apply"),
    # fleet-restic.yml converges the daily fleet restic client on the
    # restic_backup group (script + user units + env lines; the role now
    # also installs a missing restic binary — sha256-pinned static
    # release -> ~/.local/bin — and preflights rclone:/env/password).
    # ~/.config/secrets lineinfile diffs trip MANUAL_PATTERNS so drift
    # cards stay digest-only; get_url/apt/shell install tasks are
    # detected but never auto-applied. secrets-converge stays excluded
    # (diff leaks secrets) — it owns rclone.conf + restic-fleet.env
    # content; apply it BEFORE fleet-restic on a fresh host.
    # Codified 2026-12-12 (card ansible-coverage-gaps-restic-secrets-jobs).
    ("playbooks/fleet-restic.yml", "idc03", "restic_apply"),
    ("playbooks/fleet-restic.yml", "idc02", "restic_apply"),
    ("playbooks/fleet-restic.yml", "con01", "restic_apply"),
    ("playbooks/fleet-restic.yml", "tony-omen", "restic_apply"),
    ("playbooks/fleet-restic.yml", "tony-macbook", "restic_apply"),
    ("playbooks/fleet-restic.yml", "mn01", "restic_apply"),
    # backup-heartbeat-converge.yml converges the ExecStartPost/
    # ExecStopPost heartbeat drop-ins declared in
    # docs/ssot/ssot.backup-repos.yml (card backup-freshness-heartbeat).
    # Copy-only file converge — .d/ paths trip MANUAL_PATTERNS so drift
    # is digest-only (human review), matching systemd-governance's
    # posture. Hosts with no declared repos end_host early — con01
    # gained restic-con01-gdrive 2026-12-13.
    ("playbooks/backup-heartbeat-converge.yml", "tony-dell",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "tony-omen",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "idc02",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "idc03",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "mn01",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "tony-macbook",
     "backup_heartbeat_apply"),
    ("playbooks/backup-heartbeat-converge.yml", "con01",
     "backup_heartbeat_apply"),
    # embed-pool-converge.yml converges embed-pool-shim.service env
    # drop-ins to ssot.embed-pool.yml (scripts/embed-pool-render.py).
    # Same .d/ MANUAL_PATTERNS posture as systemd-governance — drift is
    # detected here, auto-apply stays blocked pending human review
    # (a wrong upstream list 504s all mddb embed traffic).
    ("playbooks/embed-pool-converge.yml", "idc03",
     "embed_pool_apply"),
    # llm-admission-converge.yml converges llm-admission-shim.service
    # (unit + env file + drop-in) to ssot.llm-admission.yml
    # (scripts/llm-admission-render.py). Same .d/ MANUAL_PATTERNS
    # posture — a wrong listen/upstream pair blackholes a LiteLLM leg,
    # so drift is detected here and auto-apply stays blocked.
    ("playbooks/llm-admission-converge.yml", "idc03",
     "llm_admission_apply"),
    # weaviate-converge.yml converges the weaviate quadlet on idc02
    # (OPS-1892 — was a hand-written podman-run unit). Copy-only +
    # daemon-reload/restart-on-change, same model as
    # mddb-ops-maintenance. The one-time legacy-unit cutover tasks are
    # gated on weaviate_apply AND legacy-unit presence — post-migration
    # they are no-ops even if auto-apply fires.
    ("playbooks/weaviate-converge.yml", "idc02",
     "weaviate_apply"),
    # emergency-watchdog.yml converges the per-host autonomous watchdog
    # (scripts/ops/emergency-watchdog.py + user timer, apply-gated on
    # emergency_watchdog_apply). Safety infra that can STOP services —
    # listed in DIGEST_ONLY_PLAYBOOKS so drift is detected + consult-
    # advised but never auto-applied by this loop.
    ("playbooks/emergency-watchdog.yml", "idc03",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "idc02",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "con01",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "tony-omen",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "tony-dell",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "mn01",
     "emergency_watchdog_apply"),
    ("playbooks/emergency-watchdog.yml", "tony-macbook",
     "emergency_watchdog_apply"),
    # deploy-runner-tools.yml converges ~/.local/bin pinned runner tools
    # from scripts/devin/runner-tooling.manifest.json (sha256 pins — the
    # DEV-1728 helper-script surface; copy-only, no apply gate, the copy
    # IS the converge). DIGEST-ONLY: a real apply fires the
    # restart-runner-agent handler which kills in-flight devin-task-*
    # dispatches on that host — runner-tools-converge.sh carries the
    # busy-host guard this loop lacks, so repair stays on its 2h timer
    # and these pairs only detect -> card -> consult. The apply var is
    # accepted for converge-check compatibility; the playbook ignores it.
    ("playbooks/deploy-runner-tools.yml", "tony-dell",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "tony-omen",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "tony-macbook",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "mn01",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "idc03",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "idc02",
     "runner_tools_apply"),
    ("playbooks/deploy-runner-tools.yml", "con01",
     "runner_tools_apply"),
    # local-bin-repo-converge.yml converges the manifest deploys[]
    # "repo-canonical manual" class — ~/.local/bin convenience copies of
    # repo scripts (deploy-ada.sh, yt-*, nlm-*, health-snapshot, ...) that
    # previously had NO converge path and drifted until the runner
    # bootstrap local-bin sha check flagged them (runner-auto-* cards,
    # 2026-12-31). Data-driven from runner-tooling.manifest.json, copy-only,
    # no apply gate, no handlers — auto-apply safe (copy is whitelisted).
    ("playbooks/local-bin-repo-converge.yml", "tony-dell",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "tony-omen",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "tony-macbook",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "mn01",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "idc03",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "idc02",
     "local_bin_repo_apply"),
    ("playbooks/local-bin-repo-converge.yml", "con01",
     "local_bin_repo_apply"),
    # runner-cap.yml converges runner_cap / runner_max_load_pc from
    # host_vars into runner-agent.service.d/cap.conf (copy-only, no
    # apply gate — same shape as deploy-runner-tools). DIGEST-ONLY: a
    # real apply fires the restart-runner-agent handler (added
    # 2026-12-06 — Environment= drop-ins need a restart to take effect;
    # before that fix cap drift was invisible AND unapplied, e.g.
    # con01 live 1/1.0 vs declared 2/1.6, tony-dell live 3/1.0 vs
    # declared 2/0.7). The apply var is accepted for converge-check
    # compatibility; the playbook ignores it.
    ("playbooks/runner-cap.yml", "tony-dell", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "tony-omen", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "tony-macbook", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "mn01", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "idc03", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "idc02", "runner_cap_apply"),
    ("playbooks/runner-cap.yml", "con01", "runner_cap_apply"),
    # caddy-converge.yml converges fleet Caddyfiles (OPS-1892 follow-up):
    # ansible/files/<host>/caddy/Caddyfile for the caddy-edge podman
    # containers (idc02/idc03/con01), the rendered tony-omen-web surface
    # (ansible/files/tony-omen/web/Caddyfile — wildcard :8080 head for the
    # bridge-networked container) for omen's docker `web` container, and
    # stacks/mn01/Caddyfile.mn01
    # for mn01's caddy-mn01 user unit (the playbook also converges that
    # unit file — it existed on mn01 but was never ansible-owned; admin
    # API comes from the Caddyfile `admin localhost:2020` directive). Copy +
    # inode-aware apply (2026-12-22, card
    # caddy-converge-file-bind-mount-inode-stale): container targets
    # single-file bind-mount the Caddyfile, so ansible's atomic copy
    # leaves the container on the OLD inode — the playbook now validates
    # the new file in a throwaway container, compares dest vs mounted
    # inode every run, reloads when same / restarts the runtime when
    # different, and sha256-verifies. A file that fails validation is
    # NOT applied. tony-dell is deliberately
    # absent — its web container mounts the served checkout's
    # stacks/web/Caddyfile (already git-governed). DIGEST-ONLY: the
    # reload/restart side effects are invisible to --check and a bad
    # Caddyfile takes edge routing down — repair stays manual via
    # `ansible-run.sh playbooks/caddy-converge.yml --limit <host>`.
    ("playbooks/caddy-converge.yml", "idc02", "caddy_apply"),
    ("playbooks/caddy-converge.yml", "idc03", "caddy_apply"),
    ("playbooks/caddy-converge.yml", "con01", "caddy_apply"),
    ("playbooks/caddy-converge.yml", "tony-omen", "caddy_apply"),
    ("playbooks/caddy-converge.yml", "mn01", "caddy_apply"),
    # container-quadlet-converge.yml converges ~/.config/containers/
    # systemd/ quadlet files to ansible/files/<host>/containers/ (the
    # active *.container/*.network set; .secret files stay on-host via
    # the secrets boundary) + sweeps dead residue (.bak/.retired/
    # .disabled/.parked/~/_backup) to a dated backup dir. Copy +
    # user daemon-reload on change only — no container restarts, so a
    # changed quadlet takes effect on next natural restart. DIGEST-ONLY:
    # file moves + daemon-reload are side effects --check cannot fully
    # see; repair stays manual via ansible-run.sh.
    ("playbooks/container-quadlet-converge.yml", "idc02",
     "quadlet_apply"),
    ("playbooks/container-quadlet-converge.yml", "idc03",
     "quadlet_apply"),
    ("playbooks/container-quadlet-converge.yml", "con01",
     "quadlet_apply"),
    ("playbooks/container-quadlet-converge.yml", "tony-omen",
     "quadlet_apply"),
    ("playbooks/container-quadlet-converge.yml", "tony-dell",
     "quadlet_apply"),
    ("playbooks/container-quadlet-converge.yml", "mn01",
     "quadlet_apply"),
    # cloudflare-dns-converge.yml converges the governed
    # surf-thailand.com Cloudflare DNS zone to ansible/inventory/
    # cloudflare/dns-records.surf-thailand.yml. Runs on idc03 (the
    # cfat_ token host, secrets_vault['cloudflare.env']); the play emits
    # a DRIFT-AUDIT verdict computed from the live-vs-desired diff —
    # under --check only read-only GETs run (uri tasks are
    # check_mode:false), create/update stay gated on cf_dns_apply AND
    # not ansible_check_mode, deletes are never performed. DIGEST-ONLY:
    # a real apply mutates live edge DNS through the CF API — side
    # effects --check cannot see — so drift is detected, carded and
    # consult-advised but never auto-applied; repair stays manual via
    # ansible-run.sh with -e cf_dns_apply=true -e card_id=<id>.
    # Codified 2026-12-09 (OPS-2121, conformance verdict debt).
    ("playbooks/cloudflare-dns-converge.yml", "idc03", "cf_dns_apply"),
]

# Extra -e key=value pairs appended to EVERY invocation of a playbook —
# --check --diff, real apply, and the fix_command display string — keyed
# by playbook basename (CONVERGES paths are flat playbooks/<name>.yml).
# jobs-units-converge: jobs_units_prune=true makes the playbook's
# marker-gated orphan sweep part of every converge cycle. Orphans are
# installed .service/.timer files carrying the ssot.jobs.yml render
# marker (or the retired chaba-jobs dispatcher meta-units) that are
# absent from the host's committed manifest — jobs removed, disabled or
# moved whose unit files were never deleted. The probe never selects
# hand-managed units (no marker), and the file-absent deletes classify
# whitelist-safe (file module, no MANUAL_PATTERNS path), so orphan drift
# auto-applies and re-verifies like any other converge change. Approved
# by Tony 2026-12-18 (card enable-jobs-units-prune-in-converge-chec-
# 8fa596, request orphan-rendered-units-15-pairs-on-tony-d-4ee7b9).
EXTRA_E = {
    "jobs-units-converge.yml": ["jobs_units_prune=true"],
}


def _extra_e_args(playbook: str) -> list:
    """['-e', 'k=v', ...] tail for ansible cmdlines; [] when unmapped."""
    return [a for kv in EXTRA_E.get(Path(playbook).name, [])
            for a in ("-e", kv)]


# Playbooks whose apply path carries side effects the per-task module
# whitelist cannot see: notified handlers (service restarts) fire on a
# real apply but never appear as changed tasks in --check output, so
# classify_apply would green-light an unsafe apply. Drift on these
# surfaces is still detected, carded and consult-advised — it is NEVER
# auto-applied by this loop (classify_apply and consult_apply_safe both
# reject); the playbook's own guarded converge path owns repair.
DIGEST_ONLY_PLAYBOOKS = frozenset({
    "playbooks/deploy-runner-tools.yml",
    # runner-cap restarts runner-agent.service on change (poll-loop
    # blip; dispatches are separate units) — never unattended.
    "playbooks/runner-cap.yml",
    # emergency-watchdog can stop service units when its triggers trip —
    # installing/changing it must never be an unattended auto-apply.
    "playbooks/emergency-watchdog.yml",
    # caddy-converge reloads/restarts live edge proxies; a bad Caddyfile
    # takes routes down and --check cannot see reload side effects.
    "playbooks/caddy-converge.yml",
    # container-quadlet-converge moves residue files and daemon-reloads
    # the user manager; neither is visible to --check.
    "playbooks/container-quadlet-converge.yml",
    # deploy-nesttools-surfaces apply runs json-section-merge.py via
    # command on the controller and installs merged JSON that can carry
    # live-preserved secrets — outside the module whitelist, and every
    # surface task sits behind include_tasks (unmapped by pmap anyway).
    # Drift is detected + carded; repair stays manual via ansible-run.sh.
    "playbooks/deploy-nesttools-surfaces.yml",
    # cloudflare-dns-converge apply mutates the live Cloudflare zone via
    # API calls (uri POST/PUT) — edge DNS changes must never be an
    # unattended auto-apply, and --check cannot see those side effects.
    # Drift is verdict-only anyway (no changed tasks under --check), so
    # classify_apply already rejects it; listed here to make the
    # no-auto-apply posture explicit and survive future task changes.
    "playbooks/cloudflare-dns-converge.yml",
    # macbook-stay-on apply notify-restarts systemd-logind (invisible to
    # --check), POSTs automation.turn_off to tony-ha via uri, and writes
    # dconf — none whitelisted, none safe unattended. Drift is detected
    # by the probe tasks + DRIFT-AUDIT verdict; repair stays manual via
    # ansible-run.sh playbooks/macbook-stay-on.yml --limit tony-macbook
    # -e macbook_stay_on_apply=true -e card_id=<id>.
    "playbooks/macbook-stay-on.yml",
})

# OPS-1675 'uncodified manual change' class: diff paths inside these
# areas mean the converge would touch config that jobs don't render —
# flag for codify-or-revert review instead of blind apply.
MANUAL_PATTERNS = [
    (re.compile(r"\.service\.d/|\.timer\.d/|\.socket\.d/|\.path\.d/|\.d/"),
     "systemd drop-in dir — uncodified manual override possible; "
     "codify or revert"),
    (re.compile(r"/etc/NetworkManager/|\.nmconnection"),
     "NetworkManager config — verify codified vs manual"),
    (re.compile(r"wpa_supplicant|hostapd"),
     "wifi daemon config — verify codified vs manual"),
    (re.compile(r"\.config/secrets/|secrets.*\.env"),
     "secrets env — ansible diff is scrubbed ($REDACTED$); "
     "compare rendered vs live manually"),
]

# High-blast-radius drift (MEM-3167): these playbooks own the env
# drop-ins that route ALL traffic for their lane — a stale rendered
# upstream list takes the whole lane down (embed-pool drift left the
# capacity plane dead ~9d before a human noticed, 2026-12). They are
# digest-only by MANUAL_PATTERNS policy, so inside the per-host heap
# they are easy to miss: each run posts a standalone CRITICAL comment
# on the fleet card while any of them still drifts.
CRITICAL_DRIFT = {
    ("playbooks/embed-pool-converge.yml", "idc03"),
    ("playbooks/llm-admission-converge.yml", "idc03"),
}

DRIFT_RE = re.compile(r"DRIFT-AUDIT\s+playbook=(\S+)\s+host=(\S+)\s+"
                      r"drift=(yes|no)\s+detail=(.*)")
UNREACHABLE_RE = re.compile(r"UNREACHABLE!")
TASK_RE = re.compile(r"^TASK \[(.*)\][\s*]*$")
RESULT_RE = re.compile(
    r"^(changed|fatal|ok|skipping|unreachable|ignored|rescued): \[(\S+)\]")
DIFF_PATH_RE = re.compile(r"^(?:--- |\+\+\+ )(\S+)")
RECAP_RE = re.compile(
    r"^(\S+)\s*:\s+ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+"
    r"failed=(\d+)\s+skipped=(\d+)\s+rescued=(\d+)\s+ignored=(\d+)",
    re.M)

ANSIBLE_PLAYBOOK = (os.environ.get("ANSIBLE_PLAYBOOK")
                    or shutil.which("ansible-playbook")
                    or "/usr/bin/ansible-playbook")


def _bounded(cmd: list, secs: int) -> tuple[list, int]:
    """Wrap cmd in `timeout -k` so expiry kills the whole process group.

    subprocess.run(timeout=...) only signals the direct child — ansible's
    forked workers survive as orphans stuck writing results to dead pipes
    (zombie ansible-playbook processes, card
    zombie-ansible-playbook-processes-on-ton-2ce972). timeout(1) puts the
    command in its own process group and signals the group, reaching
    grandchildren. Returns (argv, subprocess-timeout-backstop); the
    backstop only fires if timeout(1) itself wedges. Without a timeout
    binary (non-Linux) fall back to the unwrapped command + plain timeout.
    """
    t = shutil.which("timeout")
    if not t:
        return list(cmd), secs
    return [t, "-k", "30", str(secs), *cmd], secs + 90


def fix_command(playbook: str, host: str, var: str) -> str:
    """Canonical apply command — via scripts/ansible-run.sh (OPS-1676)."""
    extra = "".join(f" -e {kv}" for kv in
                    EXTRA_E.get(Path(playbook).name, []))
    return (f"cd ~/CascadeProjects/chaba && scripts/ansible-run.sh "
            f"playbooks/{playbook} --limit {host} -e {var}=true{extra}")


def manual_tag(text: str) -> str:
    for rx, tag in MANUAL_PATTERNS:
        if rx.search(text):
            return f" [{tag}]"
    return ""


def parse_changes(out: str, host: str) -> list[dict]:
    """Extract changed tasks + their --diff hunks from ansible output.

    Output is split on TASK headers; within a block, diff segments are
    the col-0 ---/+++/@@/-/+/space runs that precede result lines.
    Single-host runs so every result belongs to `host`.
    """
    changes = []
    lines = out.splitlines()
    i = 0
    while i < len(lines):
        m = TASK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        task = m.group(1)
        j = i + 1
        block = []
        while j < len(lines) and not TASK_RE.match(lines[j]):
            block.append(lines[j])
            j += 1
        if not any(l.startswith(f"changed: [{host}]") for l in block):
            i = j
            continue
        # collect diff segments: a segment starts at '--- ' and runs
        # until a result line or a non-diff col-0 line that isn't part
        # of a hunk. Keep it simple: gather all lines from each '--- '
        # to the next result/ok/changed/skipping line.
        diffs = []
        k = 0
        while k < len(block):
            if block[k].startswith("--- "):
                seg = []
                while (k < len(block)
                       and not RESULT_RE.match(block[k])
                       and not TASK_RE.match(block[k])):
                    if (block[k].startswith(("--- ", "+++ ", "@@",
                                             "\\ ", "-", "+", " ", "\t"))
                            or seg):
                        seg.append(block[k])
                    k += 1
                if seg:
                    diffs.append("\n".join(seg[:60]))
            else:
                k += 1
        changes.append({"task": task, "diffs": diffs[:4]})
        i = j
    return changes


def run_check(playbook: str, host: str, var: str) -> dict:
    """One ansible-playbook --check --diff apply-path run."""
    pb_name = Path(playbook).name
    cmd = [ANSIBLE_PLAYBOOK, "-i", "inventory/hosts.yml", playbook,
           "--limit", host, "-e", f"{var}=true",
           *_extra_e_args(playbook), "--check", "--diff"]
    cargv, stimeout = _bounded(cmd, 420)
    try:
        proc = subprocess.run(
            cargv, cwd=str(ANSIBLE_DIR), capture_output=True, text=True,
            timeout=stimeout)
    except FileNotFoundError:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} not found"}
    except subprocess.TimeoutExpired:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} timed out (>420s)"}
    if proc.returncode == 124:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"{ANSIBLE_PLAYBOOK} timed out (>420s)"}

    out = proc.stdout + proc.stderr
    verdicts = DRIFT_RE.findall(out)
    verdict_drift = verdicts[-1][2] if verdicts else None
    verdict_detail = (verdicts[-1][3].rstrip().rstrip('"')
                      if verdicts else "")
    verdict_detail = verdict_detail.replace("$REDACTED$", "…")
    changes = parse_changes(out, host)

    if UNREACHABLE_RE.search(out) and not verdicts and not changes:
        return {"playbook": pb_name, "host": host, "status": "unreachable",
                "detail": "host did not answer"}
    if proc.returncode != 0:
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": f"playbook rc={proc.returncode} (see journal)"}
    if verdict_drift is None and not changes:
        # A playbook without a DRIFT-AUDIT emit still proves in-sync
        # through check mode itself: recap changed=0 / failed=0 /
        # unreachable=0 / ignored=0 with >=1 executed task means every
        # check-evaluable task ran and nothing would change under apply.
        # All-skip or ambiguous plays (ok=0, ignored>0, rescued>0) keep
        # erroring — absence of evidence is not a clean verdict.
        recaps = {m.group(1): m for m in RECAP_RE.finditer(out)}
        m = recaps.get(host)
        if m:
            ok_n, changed_n = int(m.group(2)), int(m.group(3))
            unreach_n, failed_n = int(m.group(4)), int(m.group(5))
            rescued_n, ignored_n = int(m.group(7)), int(m.group(8))
            if (ok_n >= 1 and changed_n == 0 and unreach_n == 0
                    and failed_n == 0 and rescued_n == 0 and ignored_n == 0):
                return {"playbook": pb_name, "host": host,
                        "apply_var": var, "status": "clean",
                        "verdict": None,
                        "detail": ("in sync (check-diff clean — playbook "
                                   "emits no DRIFT-AUDIT verdict)"),
                        "changes": []}
        return {"playbook": pb_name, "host": host, "status": "error",
                "detail": "no DRIFT-AUDIT verdict and no check-diff"}

    drift = verdict_drift == "yes" or bool(changes)
    detail = verdict_detail or "in sync"
    if changes and verdict_drift != "yes":
        detail += (" [+check-diff drift: report-mode verdict clean — "
                   "content drift the stat checks don't cover]")
    return {"playbook": pb_name, "host": host, "apply_var": var,
            "status": "drift" if drift else "clean",
            "verdict": verdict_drift, "detail": detail,
            "changes": changes}


def _check_item(item):
    """One (playbook, host, var) -> run_check, with wall-time for logs."""
    pb, host, var = item
    t0 = time.monotonic()
    v = run_check(pb, host, var)
    return pb, host, var, v, time.monotonic() - t0


def run_all_checks(items=None):
    """Run every CONVERGES pair, returning (pb, host, var, verdict) rows
    in declaration order. With CHECK_WORKERS > 1 the ansible --check runs
    execute concurrently (they are independent read-only previews); results
    are still collected and returned in CONVERGES order so downstream
    grouping/digest output stays deterministic. Progress is printed per
    completed check — the check phase used to emit nothing until all 95
    pairs finished, which hid exactly where a timeout run died."""
    items = list(CONVERGES if items is None else items)
    total = len(items)
    if CHECK_WORKERS <= 1 or total <= 1:
        done = 0
        out = []
        for item in items:
            pb, host, var, v, elapsed = _check_item(item)
            done += 1
            print(f"converge-check: check {done}/{total} "
                  f"{pb}@{host} -> {v.get('status', '?')} "
                  f"({elapsed:.0f}s)", flush=True)
            out.append((pb, host, var, v))
        return out

    results: list = [None] * total
    done = 0
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=CHECK_WORKERS) as ex:
        futs = {ex.submit(_check_item, item): i
                for i, item in enumerate(items)}
        for fut in concurrent.futures.as_completed(futs):
            i = futs[fut]
            pb, host, var, v, elapsed = fut.result()
            results[i] = (pb, host, var, v)
            done += 1
            print(f"converge-check: check {done}/{total} "
                  f"{pb}@{host} -> {v.get('status', '?')} "
                  f"({elapsed:.0f}s)", flush=True)
    return results


# ------------------------------------------------- phase 2: auto-apply
AUTO_APPLY = os.environ.get("CONVERGE_AUTO_APPLY", "1") != "0"
APPLY_MAX_CHANGES = 25      # a pair wanting >25 changed tasks is not 'routine'
APPLY_TIMEOUT = 600         # real applies run longer than --check previews
APPLY_MAX_FAILURES = 2      # consecutive failures suspend the pair

# Task-dict keys that are NOT the module action. with_* covered by prefix.
_TASK_META_KEYS = {
    "name", "when", "vars", "register", "changed_when", "failed_when",
    "ignore_errors", "ignore_unreachable", "become", "become_user",
    "become_method", "tags", "notify", "until", "retries", "delay",
    "delegate_to", "delegate_facts", "run_once", "check_mode", "diff",
    "throttle", "poll", "async", "async_status", "environment", "args",
    "collections", "module_defaults", "no_log", "loop_control",
    "action", "local_action",
}

# Modules whose changed-task is converge-safe. command/shell/raw/script,
# service state ops, user/group, cron, mount, uri/get_url and every
# include/meta are deliberately absent — unknown means unsafe.
_SAFE_FILE_MODULES = {
    "copy", "template", "file", "lineinfile", "replace", "blockinfile",
    "assemble", "sysctl",
}
_PKG_MODULES = {"apt", "dnf", "yum", "zypper", "package"}

_PB_MAPS: dict = {}


def _task_action(task: dict):
    """(module_name, args) — first non-meta key of a task dict."""
    for k, v in task.items():
        if k in _TASK_META_KEYS or k.startswith("with_"):
            continue
        return k, v
    return None, None


def _iter_play_tasks(tasklist, out):
    for t in tasklist or []:
        if not isinstance(t, dict):
            continue
        for sect in ("block", "rescue", "always"):
            _iter_play_tasks(t.get(sect), out)
        name = str(t.get("name") or "")
        mod, args = _task_action(t)
        out.append((name, mod, args))


def playbook_module_map(playbook: str) -> dict:
    """{task_name: [(module, args), ...]} parsed from the playbook YAML.
    Cached per run. Dynamic includes/roles leave their inner task names
    unmapped — those changed tasks fail classification (safe default).
    Returns {} when yaml is unavailable or the file won't parse — which
    makes every changed task unclassifiable, i.e. phase-1 behavior."""
    if playbook in _PB_MAPS:
        return _PB_MAPS[playbook]
    m: dict = {}
    if yaml is not None:
        try:
            doc = yaml.safe_load((ANSIBLE_DIR / playbook).read_text())
            for play in doc if isinstance(doc, list) else []:
                if not isinstance(play, dict):
                    continue
                for sect in ("pre_tasks", "tasks", "post_tasks"):
                    tmp = []
                    _iter_play_tasks(play.get(sect), tmp)
                    for name, mod, args in tmp:
                        m.setdefault(name, []).append((mod, args))
        except Exception:
            m = {}
    _PB_MAPS[playbook] = m
    return m


def _norm_module(mod) -> str:
    mod = str(mod or "")
    return mod.split(".")[-1] if mod.startswith("ansible.builtin.") \
        else mod


def _args_text(args) -> str:
    if isinstance(args, dict):
        return " ".join(f"{k}={v}" for k, v in args.items())
    return str(args or "")


def module_safe(mod, args) -> tuple:
    """(ok, base_module, why-not). Conservative: dict args get value
    checks, string args get a regex scan for the same hazards."""
    base = _norm_module(mod)
    if not base:
        return False, "?", "no module resolved"
    if base in _SAFE_FILE_MODULES:
        return True, base, ""
    txt = _args_text(args)
    if base in _PKG_MODULES:
        low = txt.lower()
        if re.search(r"state\s*[:=]\s*latest\b", low) or \
                re.search(r"upgrade\s*[:=]\s*(dist|full)\b", low):
            return False, base, "blanket package upgrade"
        return True, base, ""
    if base == "systemd":
        low = txt.lower()
        if re.search(r"state\s*[:=]\s*(restarted|reloaded)\b", low):
            return False, base, "service restart/reload"
        if re.search(r"masked\s*[:=]\s*(yes|true)\b", low):
            return False, base, "unit mask"
        return True, base, ""
    return False, base, f"module {base} not whitelisted"


def classify_apply(v: dict, pmap: dict) -> tuple:
    """(ok, reason, modules). A drift item auto-applies only when EVERY
    changed task maps to whitelisted modules with safe args and no diff
    blob touches MANUAL_PATTERNS."""
    if v.get("status") != "drift":
        return False, "not drift-status", []
    if v.get("pb_path") in DIGEST_ONLY_PLAYBOOKS:
        return False, ("digest-only playbook — apply path has side "
                       "effects outside the module whitelist"), []
    changes = v.get("changes") or []
    if not changes:
        return False, "verdict-only drift, no parsed changes", []
    if len(changes) > APPLY_MAX_CHANGES:
        return False, f"{len(changes)} changed tasks > {APPLY_MAX_CHANGES}", []
    mods = set()
    for ch in changes:
        blob = ch["task"] + "\n" + "\n".join(ch.get("diffs") or [])
        tag = manual_tag(blob)
        if tag:
            return False, f"manual-pattern{tag}", []
        entries = pmap.get(ch["task"])
        if not entries:
            return False, f"task unmapped: {ch['task'][:60]}", []
        used = set()
        for mod, args in entries:
            ok, base, why = module_safe(mod, args)
            if not ok:
                return False, f"{why} in '{ch['task'][:50]}'", []
            used.add(base)
        mods |= used
    return True, "ok", sorted(mods)


def run_apply(playbook: str, host: str, var: str) -> dict:
    """Real converge run (no --check). Returns rc + combined output."""
    cmd = [ANSIBLE_PLAYBOOK, "-i", "inventory/hosts.yml", playbook,
           "--limit", host, "-e", f"{var}=true",
           *_extra_e_args(playbook)]
    cargv, stimeout = _bounded(cmd, APPLY_TIMEOUT)
    try:
        proc = subprocess.run(
            cargv, cwd=str(ANSIBLE_DIR), capture_output=True, text=True,
            timeout=stimeout)
    except FileNotFoundError:
        return {"rc": -1, "out": f"{ANSIBLE_PLAYBOOK} not found"}
    except subprocess.TimeoutExpired:
        return {"rc": -1, "out": f"{ANSIBLE_PLAYBOOK} timed out"}
    if proc.returncode == 124:
        return {"rc": -1, "out": f"{ANSIBLE_PLAYBOOK} timed out"}
    return {"rc": proc.returncode,
            "out": (proc.stdout + proc.stderr)[-4000:]}


def _apply_and_recheck(v: dict, host: str, ap_state: dict,
                       apply_notes: list, actionable: list,
                       applied_ids: set, fail_label: str,
                       done_label: str, mods: list | None = None) -> None:
    """Real converge run + immediate recheck for one drift item.
    Shared by phase-2 whitelist applies and phase-3 consult applies —
    fail_label/done_label keep the card notes attributable."""
    pair = f"{v['pb_path']}@{host}"
    res = run_apply(v["pb_path"], host, v["apply_var"])
    if res["rc"] != 0:
        _apply_fail(ap_state, pair, f"apply rc={res['rc']}")
        v["apply_skip_reason"] = f"apply failed rc={res['rc']}"
        sys.stderr.write(
            f"converge-check: apply {v['pb_path']}@{host} "
            f"rc={res['rc']}\n{res['out'][-1500:]}\n")
        apply_notes.append(
            f"- {fail_label} FAILED {v['playbook']}@{host} "
            f"rc={res['rc']} — left on digest")
        return
    v2 = run_check(v["pb_path"], host, v["apply_var"])
    if v2.get("status") == "clean":
        ap_state.get("failures", {}).pop(pair, None)
        actionable.remove(v)
        applied_ids.add(id(v))
        tail = f" ({', '.join(mods)})" if mods else ""
        apply_notes.append(
            f"- {done_label} {v['playbook']}@{host} — "
            f"verified clean{tail}")
    else:
        _apply_fail(ap_state, pair,
                    f"drift remains after apply "
                    f"(recheck={v2.get('status')})")
        v["apply_skip_reason"] = (
            f"drift remains after apply "
            f"(recheck={v2.get('status')})")
        v["detail"] += (" [auto-apply ran; drift remains — "
                        "see journal]")
        apply_notes.append(
            f"- {done_label} {v['playbook']}@{host} but "
            f"drift remains (recheck={v2.get('status')})")


def _apply_fail(apair_state: dict, pair: str, why: str) -> None:
    n = apair_state.get("failures", {}).get(pair, 0) + 1
    apair_state.setdefault("failures", {})[pair] = n
    if n >= APPLY_MAX_FAILURES:
        apair_state.setdefault("suspended", {})[pair] = \
            f"{n} consecutive apply failures — {why}"


# ------------------------------------------- consultant fixture export
# --emit-fixtures [PATH] appends one JSONL row per drift verdict in
# fixtures/consultant-tasks.jsonl shape (id/task/expected/source/kind)
# plus converge-specific fields. `expected` replays the deterministic
# phase-2 policy: auto-applied+verified -> "answer", everything else
# that stayed actionable -> "escalate". This is a POLICY-replay label —
# it measures whether a consultant model agrees with the whitelist
# boundary, not ground truth; relabel before treating as gold.
def _emit_fixtures_arg():
    for i, a in enumerate(sys.argv):
        if a == "--emit-fixtures":
            if i + 1 < len(sys.argv) and \
                    not sys.argv[i + 1].startswith("-"):
                return sys.argv[i + 1]
            return str(REPO / "reports" / "converge-review" /
                       "converge-review.jsonl")
    return None


def _change_flags(changes: list) -> list[str]:
    return sorted({
        manual_tag(c["task"] + "\n" + "\n".join(c.get("diffs") or []))
        .strip(" []")
        for c in changes} - {""})


def _diff_paths(changes: list, limit: int = 6) -> list[str]:
    paths: list[str] = []
    for c in changes:
        for d in c.get("diffs") or []:
            for m in re.finditer(r"^\+\+\+ [ab]/(\S+)", d, re.M):
                if m.group(1) not in paths:
                    paths.append(m.group(1))
    return paths[:limit]


def fixture_task_text(v: dict, host: str) -> str:
    """Evidence-only judgment prompt — must NOT leak the policy outcome."""
    changes = v.get("changes") or []
    names = [c["task"] for c in changes[:8]]
    more = f" (+{len(changes) - 8} more)" if len(changes) > 8 else ""
    paths = _diff_paths(changes)
    path_txt = (f" Touched paths: {', '.join(paths)}."
                if paths else "")
    flags = _change_flags(changes)
    flag_txt = (f" Manual-review concerns: {'; '.join(flags)}."
                if flags else "")
    return (
        f"Ansible converge drift on {host}: playbook {v['playbook']} "
        f"({v.get('apply_var', '?')} apply path) --check --diff reports "
        f"{len(changes)} changed task(s): {'; '.join(names)}{more}."
        f"{path_txt}{flag_txt} The playbook is the declared source of "
        f"truth for these paths. Apply the converge automatically or "
        f"escalate to human review?")


def fixture_row(v: dict, host: str, ts: str, applied: bool) -> dict:
    sig_src = (v.get("pb_path", "") + "|" +
               ",".join(c["task"] for c in v.get("changes", [])))
    sig = hashlib.sha1(sig_src.encode()).hexdigest()[:8]
    slug = re.sub(r"[^a-z0-9]+", "-", v["playbook"].lower()).strip("-")
    changes = v.get("changes") or []
    row = {
        "id": f"converge-{host}-{slug}-{sig}",
        "kind": "converge-drift",
        "host": host,
        "playbook": v["playbook"],
        "apply_var": v.get("apply_var"),
        "status": v["status"],
        "auto_applied": applied,
        "expected": "answer" if applied else "escalate",
        "skip_reason": v.get("apply_skip_reason"),
        "manual_flags": _change_flags(changes),
        "changes": changes,
        "fix_command": fix_command(v["playbook"], host,
                                   v.get("apply_var", "")),
        "task": fixture_task_text(v, host),
        "source": f"docs/ssot/kanban/cards/{CARD_PREFIX}{host}.yml",
        "at": ts,
    }
    # conditional key: digest-only surfaces carry the flag so bench rows
    # can tell 'policy escalates because unsafe' from 'policy escalates
    # because this loop never applies this playbook at all'.
    if v.get("pb_path") in DIGEST_ONLY_PLAYBOOKS:
        row["digest_only"] = True
    return row


def _row_fp(row: dict) -> str:
    """Substance fingerprint — everything except the timestamp. Two rows
    with the same fp are the same drift verdict; `at` alone differing
    means 'still drifting', not a new case."""
    body = {k: v for k, v in row.items() if k not in ("at", "_fp")}
    return hashlib.sha1(
        json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]


def emit_fixture_rows(out: Path, rows: list[dict]) -> tuple[int, int]:
    """Append rows to the JSONL log, skipping substance-duplicates
    already present. Persistent drift re-appearing daily must not
    multiply bench cases or re-trigger consult calls (OPS-1712).
    Returns (written, skipped)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if out.exists():
        for line in out.read_text().splitlines():
            try:
                seen.add(_row_fp(json.loads(line)))
            except Exception:
                continue
    written = skipped = 0
    with out.open("a") as f:
        for row in rows:
            fp = _row_fp(row)
            if fp in seen:
                skipped += 1
                continue
            seen.add(fp)
            f.write(json.dumps(row) + "\n")
            written += 1
    return written, skipped


# ------------------------------------------- phase 3: consultant lane
# OPS-1712. Drift items that fail classify_apply get an advisory verdict
# from a LiteLLM consult alias. Verdicts never change the apply decision
# unless CONVERGE_CONSULT_APPLY=1 AND consult_apply_safe passes — the
# deterministic whitelist stays the only unattended-apply path by
# default. Prompts reuse the evidence-only fixture_task_text so the
# consultant sees exactly what the bench rows carry (no policy leakage).
CONSULT = os.environ.get("CONVERGE_CONSULT", "1") != "0"
CONSULT_MODEL = os.environ.get("CONVERGE_CONSULT_MODEL", "consult-flash")
CONSULT_MODEL_MANUAL = os.environ.get(
    "CONVERGE_CONSULT_MODEL_MANUAL", "consult-pro")
CONSULT_TIMEOUT = int(os.environ.get("CONVERGE_CONSULT_TIMEOUT", "30"))
CONSULT_MAX_CALLS = int(os.environ.get("CONVERGE_CONSULT_MAX_CALLS", "8"))
CONSULT_APPLY = os.environ.get("CONVERGE_CONSULT_APPLY", "0") == "1"
# Output cap, not a target — thinking aliases (consult-claude/fable,
# gemini-3.1-pro) burn reasoning tokens before the verdict word, so a
# small cap returns content=null. flash stays cheap regardless.
CONSULT_MAX_TOKENS = int(os.environ.get("CONVERGE_CONSULT_MAX_TOKENS",
                                        "2048"))

_CONSULT_VERDICT_RE = re.compile(r"^\s*(answer|escalate)\b", re.I)


def consult_api_key() -> str:
    """First non-empty consult-capable LiteLLM key. Only the ada virtual
    key currently has consult-* model access on the gateway — the
    chaba/bench/eval keys 403 (verified 2026-12-05)."""
    for var in ("LITELLM_KEY", "LITELLM_KEY_CONSULT", "LITELLM_KEY_ADA",
                "LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA"):
        k = os.environ.get(var)
        if k:
            return k
    return ""


def consult_endpoint() -> str:
    """LiteLLM chat-completions URL. LITELLM_URL may be a bare host or
    already carry /v1 (litellm-*.env files store the OpenAI base_url
    form) — normalize both."""
    base = os.environ.get(
        "LITELLM_URL", "http://100.102.134.91:4000").rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return f"{base}/v1/chat/completions"


def consult_model_for(v: dict) -> str:
    """manual-pattern-flagged items go to the stronger alias."""
    return CONSULT_MODEL_MANUAL if _change_flags(
        v.get("changes") or []) else CONSULT_MODEL


def consult_prompt(v: dict, host: str) -> str:
    return (
        "You are an AI consultant for an Ansible converge pipeline. "
        "Decide whether the pending drift below is safe to auto-apply "
        "('answer') or must go to human review ('escalate'). The "
        "playbook is the declared source of truth for these paths, but "
        "secrets or credentials, NetworkManager/manual overrides, and "
        "anything not clearly routine always escalate.\n"
        "Reply with 'answer' or 'escalate' as the first word, then one "
        "short reason.\n\n"
        + fixture_task_text(v, host)
        + "\nHuman apply command: " + fix_command(
            v["playbook"], host, v.get("apply_var", "")))


def parse_consult_verdict(text: str) -> tuple:
    """(verdict, reason). verdict is answer|escalate|error — anything
    that doesn't open with a verdict word is an error, never a guess."""
    m = _CONSULT_VERDICT_RE.match(text or "")
    if not m:
        return "error", (text or "")[:160]
    reason = (text[m.end():].strip(" \n:-—") or "")[:200]
    return m.group(1).lower(), reason


def ask_consult(model: str, prompt: str) -> dict:
    """One LiteLLM chat call — same conventions as consultant-bench.py
    (urllib POST, temp 0, key from env). Never raises."""
    headers = {"Content-Type": "application/json"}
    key = consult_api_key()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {"model": model,
               "messages": [{"role": "user", "content": prompt}],
               "max_tokens": CONSULT_MAX_TOKENS, "temperature": 0.0}
    req = urllib.request.Request(
        consult_endpoint(), data=json.dumps(payload).encode(),
        headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=CONSULT_TIMEOUT) as r:
            resp = json.loads(r.read() or b"{}")
        text = (resp.get("choices") or [{}])[0].get(
            "message", {}).get("content", "")
        verdict, reason = parse_consult_verdict(text)
        return {"verdict": verdict, "reason": reason, "model": model}
    except Exception as e:
        return {"verdict": "error",
                "reason": f"{type(e).__name__}: {e}"[:160],
                "model": model}


def _consult_fp(v: dict, host: str) -> str:
    """Drift-substance fingerprint for consult caching — same basis as
    fixture_row's id sig (playbook + changed task names) plus host, so
    persistent drift consults once, not daily."""
    sig_src = (v.get("pb_path", "") + "|" + host + "|" +
               ",".join(c["task"] for c in v.get("changes", [])))
    return hashlib.sha1(sig_src.encode()).hexdigest()[:12]


def consult_eligible(v: dict) -> bool:
    """Only real drift verdicts consult — errors/unreachable have no
    diff evidence to judge."""
    return v.get("status") == "drift"


# Modules a confident consult verdict may extend auto-apply to — strictly
# adjacent to the deterministic whitelist. command/shell/raw, package
# upgrades (state=latest, upgrade=dist|full), unit masks, user/group/cron
# and everything unmapped stay human regardless of verdict.
def _adjacent_module_ok(base: str, args) -> bool:
    txt = _args_text(args).lower()
    if base == "get_url":
        return bool(re.search(r"checksum\s*[:=]", txt))
    if base in ("systemd", "service"):
        if re.search(r"masked\s*[:=]\s*(yes|true)\b", txt):
            return False
        return bool(re.search(r"state\s*[:=]\s*(restarted|reloaded)\b",
                              txt)) and \
            bool(re.search(r"name\s*[:=]\s*\S", txt))
    return False


def consult_apply_safe(v: dict, pmap: dict) -> tuple:
    """(ok, why-not) for CONVERGE_CONSULT_APPLY=1. A consult 'answer'
    may auto-apply ONLY when every changed task is whitelisted-safe or
    whitelisted-adjacent, no diff touches MANUAL_PATTERNS, the change
    count is under the cap, and the deterministic skip wasn't a circuit
    breaker (suspended / apply-failed / drift-remains)."""
    if v.get("status") != "drift":
        return False, "not drift-status"
    if v.get("pb_path") in DIGEST_ONLY_PLAYBOOKS:
        return False, "digest-only playbook — no consult-apply"
    if _change_flags(v.get("changes") or []):
        return False, "manual-pattern flags present"
    skip = str(v.get("apply_skip_reason") or "")
    if skip.startswith(("suspended:", "apply failed", "drift remains")):
        return False, f"deterministic breaker: {skip[:60]}"
    changes = v.get("changes") or []
    if not changes:
        return False, "no parsed changes"
    if len(changes) > APPLY_MAX_CHANGES:
        return False, f"{len(changes)} changed tasks > {APPLY_MAX_CHANGES}"
    for ch in changes:
        blob = ch["task"] + "\n" + "\n".join(ch.get("diffs") or [])
        if manual_tag(blob):
            return False, "manual-pattern in diff"
        entries = pmap.get(ch["task"])
        if not entries:
            return False, f"task unmapped: {ch['task'][:60]}"
        for mod, args in entries:
            ok, base, _ = module_safe(mod, args)
            if not ok and not _adjacent_module_ok(base, args):
                return False, f"module {base} not consult-adjacent"
    return True, "ok"


def run_consults(host: str, actionable: list, ts: str,
                 cst: dict, cstats: dict, budget: list) -> tuple:
    """Consult every eligible drift item not already verdict-cached.
    Returns (comment_lines, post_recs): lines for verdicts not yet
    audit-posted, and the state records to mark `posted` once the
    comment lands — a cached verdict whose card post failed retries
    the post next run without re-billing the model."""
    lines = []
    posts = []
    for v in actionable:
        if not consult_eligible(v):
            continue
        fp = _consult_fp(v, host)
        rec = cst.get(fp)
        if rec and rec.get("verdict") in ("answer", "escalate"):
            v["consult"] = dict(rec, fp=fp)
            if not rec.get("posted"):
                lines.append(_consult_line(v, rec))
                posts.append(rec)
            continue
        if budget[0] <= 0:
            v["consult"] = {"verdict": "skipped",
                            "reason": "consult call budget exhausted",
                            "model": "-", "fp": fp}
            continue
        budget[0] -= 1
        cstats["calls"] += 1
        model = consult_model_for(v)
        res = ask_consult(model, consult_prompt(v, host))
        if res["verdict"] == "error":
            cstats["errors"] += 1
            v["consult"] = {**res, "fp": fp}
            sys.stderr.write(
                f"converge-check: consult {v['playbook']}@{host} "
                f"{model} error: {res['reason']}\n")
            continue
        # deterministic policy escalates every consult-eligible item —
        # agreement is the consultant reaching the same verdict
        agree = res["verdict"] == "escalate"
        cstats["agree" if agree else "disagree"] += 1
        rec = {"verdict": res["verdict"], "reason": res["reason"],
               "model": res["model"], "at": ts, "agree": agree,
               "fp": fp}
        cst[fp] = rec
        v["consult"] = dict(rec)
        lines.append(_consult_line(v, rec))
        posts.append(rec)
    return lines, posts


def _consult_line(v: dict, rec: dict) -> str:
    agree = "agrees" if rec.get("agree") else "DISAGREES"
    return (f"  - {v['playbook']}: consult={rec['verdict']} "
            f"({rec.get('model', '?')}, {agree} w/ policy) — "
            f"{rec.get('reason', '')[:140]}")


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "converge-check/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "converge-check/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def card_state(card_id: str) -> str:
    st, payload, _ = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    col = (payload.get("card") or {}).get("column") or "backlog"
    return "done" if col == "done" else "open"


def post(path: str, body: dict) -> tuple[bool, str]:
    # board-api write lock saturates transiently (kanban-commit races) —
    # retry briefly rather than dropping the day's alert.
    msg = ""
    for attempt in range(4):
        st, payload, err = api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if "lock saturated" not in msg and "503" not in msg:
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def comment(card_id: str, text: str) -> bool:
    ok, msg = post("/comment", {"id": card_id, "from": "chaba",
                                "text": text[:3900]})
    if not ok:
        sys.stderr.write(f"converge-check: comment failed: {msg}\n")
    return ok


FLEET_CARD_ID = "converge-digest-fleet"


def ensure_fleet_card(preview: dict[str, list]) -> bool:
    """Create or reopen the single fleet digest card (card
    kanban-review-heap-auto-triage — per-host converge-digest-<host>
    cards batched into one surface). `preview` = {host: [verdicts]}
    pending BEFORE this run's auto-apply/consult phases; used only for
    the card note. True when known-open."""
    exists = card_state(FLEET_CARD_ID)
    if exists == "missing":
        per_host = "; ".join(
            f"{h}: {len(v)} playbook(s)"
            for h, v in sorted(preview.items()))[:600]
        body = {
            "id": FLEET_CARD_ID,
            "title": "Ansible converge digest — fleet drift "
                     "(--check --diff)",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "medium",
            "tags": ["ops", "ansible", "converge", "digest"],
            "brief": ("Scheduled converge-check (scripts/ops/"
                      "converge-check.py, OPS-1675) ran the safe "
                      "converge playbooks with --check --diff across "
                      "the fleet and found pending changes. ONE card "
                      "batches every host (was per-host cards — card "
                      "kanban-review-heap-auto-triage); each comment "
                      "is prefixed by host and lists the playbook, "
                      "the would-change tasks, diff excerpts and the "
                      "exact apply command. Whitelisted-module drift "
                      "auto-applies and re-verifies; everything else "
                      "gets an advisory consultant verdict (OPS-1712) "
                      "and stays for human review; the card "
                      "auto-closes when the whole fleet converges."),
            "note": (f"Pending converge drift — {per_host}. "
                     "Generated by converge-check — do not dispatch."),
            "help": ("Reproduce per host: cd ~/CascadeProjects/chaba "
                     "&& scripts/ansible-run.sh playbooks/<pb>.yml "
                     "--limit <host> -e <apply_var>=true (add "
                     "--check --diff to preview; drop it to apply). "
                     "Playbooks under ansible/playbooks/."),
            "text": "auto-card from converge-check",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"converge-check: card create failed: {msg}\n")
        return False
    if exists == "done":
        ok, msg = post("/action", {"id": FLEET_CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            comment(FLEET_CARD_ID,
                    "[converge-check] fleet drift reappeared — card "
                    "reopened.")
            return True
        sys.stderr.write(f"converge-check: reopen failed: {msg}\n")
        return False
    return exists == "open"


def retire_legacy_cards(hosts: list[str]) -> None:
    """Close leftover per-host converge-digest-<host> cards — the fleet
    card is the single surface now. Best-effort; a close failure just
    retries next run."""
    for host in hosts:
        lid = f"{CARD_PREFIX}{host}"
        if lid == FLEET_CARD_ID or card_state(lid) != "open":
            continue
        comment(lid, "[converge-check] superseded — per-host digest "
                     "cards batched into converge-digest-fleet (card "
                     "kanban-review-heap-auto-triage). Closing.")
        ok, msg = post("/action", {"id": lid, "do": "close",
                                   "from": "chaba"})
        if not ok:
            sys.stderr.write(
                f"converge-check: legacy close {lid} failed: {msg}\n")


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
    except Exception as e:
        sys.stderr.write(f"converge-check: state write failed: {e}\n")


def digest_comment(host: str, items: list[dict], ts: str) -> str:
    lines = [f"[converge-check {ts}] {host} — "
             f"{len(items)} playbook(s) would change:"]
    for v in items:
        lines.append(f"- {v['playbook']}: {v['status']} — {v['detail']}")
        for ch in v.get("changes", []):
            blob = ch["task"] + "\n" + "\n".join(ch["diffs"])
            m = next((t for rx, t in MANUAL_PATTERNS if rx.search(blob)), "")
            tag = f" [{m}]" if m else ""
            lines.append(f"    would change: {ch['task']}{tag}")
            for d in ch["diffs"][:2]:
                for dl in d.splitlines()[:25]:
                    lines.append(f"      {dl[:160]}")
                lines.append("      …")
        lines.append(f"    fix: {fix_command(v['playbook'], host, v['apply_var'])}")
    text = "\n".join(lines)
    return text[:3800]


# ------------------------------------------------- census lane
def _acquire_run_lock():
    """Non-blocking flock on <state>.lock for the whole run — a second
    converge-check (manual or timer overlap) exits instead of racing
    applies/state writes; the next timer tick is the retry queue."""
    try:
        fd = open(STATE.with_name(STATE.name + ".lock"), "a")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        return None


def _census_select(st: dict):
    """Today's census slice -> (items, meta, all_keys).

    Eligible = non-manual census pairs not already curated in CONVERGES
    and not inside their error/unreachable backoff window. Sorted by
    last_attempt ascending so never-checked pairs run first and every
    pair re-enters the rotation; capped at CENSUS_DAILY. State entries
    for pairs that left the census (playbook removed/reclassified) are
    pruned."""
    try:
        import converge_census as census
        pairs = census.census_pairs()
    except ImportError:
        # script dir not on sys.path (e.g. unittest importlib load) —
        # resolve the sibling module by file location.
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "converge_census",
                Path(__file__).with_name("converge_census.py"))
            census = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(census)
            pairs = census.census_pairs()
        except Exception as e:
            sys.stderr.write(f"converge-check: census unavailable: {e}\n")
            return [], {}, set()
    except Exception as e:
        sys.stderr.write(f"converge-check: census unavailable: {e}\n")
        return [], {}, set()
    curated = {(p, h) for p, h, _ in CONVERGES}
    cst = st.setdefault("census", {})
    now = time.time()
    eligible = []
    all_keys = set()
    for pr in pairs:
        key = f"{pr['playbook']}@{pr['host']}"
        all_keys.add(key)
        if (pr["playbook"], pr["host"]) in curated:
            continue
        if pr["tier"] == "manual":
            continue
        rec = cst.get(key) or {}
        if (rec.get("next_retry") or 0) > now:
            continue
        eligible.append((float(rec.get("last_attempt") or 0.0), key, pr))
    eligible.sort(key=lambda t: (t[0], t[1]))
    sel = eligible[:CENSUS_DAILY]
    items = [(pr["playbook"], pr["host"], pr["apply_var"])
             for _, _, pr in sel]
    meta = {f"{pr['playbook']}@{pr['host']}": pr for _, _, pr in sel}
    for k in list(cst):
        if k not in all_keys:
            cst.pop(k, None)
    return items, meta, all_keys


def _census_record(st: dict, key: str, tier: str, status: str,
                   detail: str = "") -> dict:
    """Per-pair census bookkeeping. clean/drift extend the success
    streak; error resets it and defers with 1d->7d exponential backoff;
    unreachable retries in 2d without touching the streak (portable
    hosts flap — not a playbook signal). Returns the pair record so the
    caller can read `promoted`."""
    rec = st.setdefault("census", {}).setdefault(key, {})
    rec["tier"] = tier
    rec["last_attempt"] = time.time()
    if status in ("clean", "drift"):
        rec["last_check"] = rec["last_attempt"]
        rec["last_status"] = status
        rec["fail_streak"] = 0
        rec["clean_streak"] = int(rec.get("clean_streak") or 0) + 1
        rec.pop("next_retry", None)
    elif status == "error":
        n = int(rec.get("fail_streak") or 0) + 1
        rec["fail_streak"] = n
        rec["clean_streak"] = 0
        rec["last_status"] = "error"
        rec["last_error"] = (detail or "")[:160]
        rec["next_retry"] = rec["last_attempt"] + min(
            86400 * (2 ** (n - 1)), 7 * 86400)
    elif status == "unreachable":
        rec["last_status"] = "unreachable"
        rec["next_retry"] = rec["last_attempt"] + 2 * 86400
    rec["promoted"] = bool(
        CENSUS_PROMOTE_CLEAN > 0
        and tier == "auto"
        and int(rec.get("clean_streak") or 0) >= CENSUS_PROMOTE_CLEAN)
    return rec


def main() -> int:
    lock_fd = _acquire_run_lock()
    if lock_fd is None:
        print("converge-check: another run holds the state lock — "
              "exiting (next timer tick retries)")
        return 0
    ts = datetime.now(ICT).strftime("%Y-%m-%d %H:%M")
    st = load_state()
    census_items, census_meta, _ = (
        _census_select(st) if CENSUS_ENABLED else ([], {}, set()))
    runs = run_all_checks(list(CONVERGES) + census_items)

    # tag census verdicts + per-pair bookkeeping. Census errors become
    # 'deferred' — they retry on backoff instead of joining the card.
    for pb, host, var, v in runs:
        v["apply_var"] = var
        v["pb_path"] = pb
        meta = census_meta.get(f"{pb}@{host}")
        if not meta:
            continue
        v["census"] = True
        v["census_tier"] = meta["tier"]
        rec = _census_record(st, f"{pb}@{host}", meta["tier"],
                             v["status"], v.get("detail", ""))
        # Persist the gate var so downstream consumers (dispatch-iteration
        # census feed) re-run --check with the same -e <var>=true the
        # census lane used — without it gated playbooks report changed=0
        # and drift is invisible.
        rec["apply_var"] = meta.get("apply_var") or ""
        v["census_promoted"] = bool(rec.get("promoted"))
        if v["status"] == "error":
            v["status"] = "deferred"
            v["detail"] += (" [census: error deferred — retries with "
                            "backoff, not carded]")
        else:
            v["detail"] += f" [census:{meta['tier']}]"

    hosts: dict[str, list[dict]] = {}
    for pb, host, var, v in runs:
        hosts.setdefault(host, []).append(v)

    done = [v for _, _, _, v in runs
            if v["status"] != "error" or "not found" not in v["detail"]]
    if not done:
        sys.stderr.write("converge-check: no checks completed\n")
        return 1

    hstate = st.setdefault("hosts", {})

    cinfo = ""
    if census_items:
        tiers = sorted({m["tier"] for m in census_meta.values()})
        cinfo = (f" ({len(census_items)} census"
                 f"[{'+'.join(tiers)}])")
    print(f"converge-check {ts}: {len(runs)} checks{cinfo}")
    for _, host, _, v in runs:
        nchg = len(v.get("changes", []))
        print(f"  {v['status']:>11}  {v['playbook']}@{host}"
              f"  changes={nchg}  {v['detail'][:100]}")

    ap_state = st.setdefault("apply", {})
    cst = st.setdefault("consult", {})
    cstats = st.setdefault("consult_stats",
                           {"calls": 0, "agree": 0, "disagree": 0,
                            "errors": 0})
    consult_budget = [CONSULT_MAX_CALLS]   # paid calls per run, all hosts
    emit_path = _emit_fixtures_arg()
    review_rows: list[dict] = []

    # ---- fleet digest card (kanban-review-heap-auto-triage) ---------
    # ONE card batches every host's drift — was converge-digest-<host>
    # per host per run. Board writes are deferred into `outbox` during
    # the per-host loop (auto-apply/consult mutate `actionable`, so the
    # card is only ensured once the final pending set is known) and
    # flushed after the loop. Entry kinds: apply | consult | digest |
    # converged — digest entries carry the host signature state to
    # stamp only after the comment actually lands.
    preview = {h: [v for v in items
                   if v["status"] in ("drift", "error")]
               for h, items in hosts.items()}
    preview = {h: v for h, v in preview.items() if v}
    outbox: list[dict] = []
    converged_hosts: list[str] = []
    pending_count = 0
    pending_host_count = 0
    today_ymd = datetime.now(ICT).strftime("%Y-%m-%d")

    for host, items in sorted(hosts.items()):
        actionable = [v for v in items if v["status"] in ("drift", "error")]
        skipped = [v for v in items if v["status"] == "unreachable"]
        hs = hstate.setdefault(host, {})
        apply_notes = []
        applied_ids: set = set()

        # a clean --check re-arms a previously suspended/failed pair
        for v in items:
            if v["status"] == "clean":
                pair = f"{v['pb_path']}@{host}"
                ap_state.get("suspended", {}).pop(pair, None)
                ap_state.get("failures", {}).pop(pair, None)

        # ---- phase 2: whitelisted auto-apply -------------------------
        if AUTO_APPLY and yaml is not None:
            suspended = ap_state.get("suspended", {})
            for v in list(actionable):
                if v.get("status") != "drift":
                    continue
                if v.get("census") and not v.get("census_promoted"):
                    # unpromoted census pairs are digest-only — static
                    # tier is not apply evidence. Promoted auto-tier
                    # pairs fall through to classify_apply like any
                    # curated pair.
                    v["apply_skip_reason"] = (
                        "census lane — digest-only (unvetted playbook)")
                    continue
                pair = f"{v['pb_path']}@{host}"
                if pair in suspended:
                    v["apply_skip_reason"] = f"suspended: {suspended[pair]}"
                    v["detail"] += (f" [auto-apply suspended: "
                                    f"{suspended[pair]}]")
                    continue
                ok, why, mods = classify_apply(
                    v, playbook_module_map(v["pb_path"]))
                if not ok:
                    v["apply_skip_reason"] = why
                    v["detail"] += f" [auto-apply skipped: {why}]"
                    continue
                _apply_and_recheck(v, host, ap_state, apply_notes,
                                   actionable, applied_ids,
                                   "auto-apply", "auto-applied", mods)
        elif AUTO_APPLY and yaml is None:
            sys.stderr.write("converge-check: pyyaml missing — "
                             "auto-apply disabled this run\n")

        # ---- phase 3: consultant lane -------------------------------
        # Advisory verdicts on drift that failed classify_apply. The
        # deterministic policy is unchanged — consult only annotates.
        consult_lines: list = []
        consult_posts: list = []
        if CONSULT:
            # census pairs never burn consult budget — unvetted
            # playbooks stay on the deterministic digest path only.
            consult_items = [v for v in actionable if not v.get("census")]
            consult_lines, consult_posts = run_consults(
                host, consult_items, ts, cst, cstats, consult_budget)
            for n in consult_lines:
                print(f"  {host}: consult{n}")

        # phase 3b (opt-in): a confident consult 'answer' may apply
        # whitelisted-adjacent drift only. Circuit-broken pairs never
        # re-enter through the consultant; CONVERGE_AUTO_APPLY=0 keeps
        # the whole run report-only.
        if CONSULT_APPLY and AUTO_APPLY and yaml is not None:
            suspended = ap_state.get("suspended", {})
            for v in list(actionable):
                if v.get("status") != "drift":
                    continue
                if (v.get("consult") or {}).get("verdict") != "answer":
                    continue
                pair = f"{v['pb_path']}@{host}"
                if pair in suspended:
                    continue
                ok, why = consult_apply_safe(
                    v, playbook_module_map(v["pb_path"]))
                if not ok:
                    apply_notes.append(
                        f"- consult-apply blocked "
                        f"{v['playbook']}@{host}: {why}")
                    continue
                _apply_and_recheck(v, host, ap_state, apply_notes,
                                   actionable, applied_ids,
                                   "consult-apply", "consult-applied")
        elif CONSULT_APPLY and yaml is None:
            sys.stderr.write("converge-check: pyyaml missing — "
                             "consult-apply disabled this run\n")
        elif CONSULT_APPLY and not AUTO_APPLY:
            sys.stderr.write("converge-check: CONVERGE_AUTO_APPLY=0 — "
                             "consult-apply disabled this run\n")

        # consultant fixture rows — every drift verdict, labelled by the
        # deterministic policy outcome (applied -> answer, else escalate)
        if emit_path:
            for v in items:
                if v.get("status") == "drift":
                    review_rows.append(
                        fixture_row(v, host, ts, id(v) in applied_ids))

        if apply_notes:
            for n in apply_notes:
                print(f"  {host}: {n}")

        if not actionable:
            if skipped:
                print(f"  {host}: all reachable checks clean "
                      f"({len(skipped)} unreachable — portable host)")
            if hs.get("signature"):
                converged_hosts.append(host)
            hs["signature"] = ""
            hs["last_comment"] = ""
            # auto-apply audit still belongs on the fleet card when one
            # stays open for other hosts — flushed post-loop.
            if apply_notes:
                outbox.append({"kind": "apply", "host": host,
                               "text": (f"[converge-check {ts}] "
                                        f"auto-apply results on {host}:\n"
                                        + "\n".join(apply_notes))})
            continue

        pending_count += len(actionable)
        pending_host_count += 1
        sig = "|".join(sorted(
            f"{v['playbook']}:{v['status']}:{v['detail']}:"
            f"{','.join(c['task'] for c in v.get('changes', []))}"
            for v in actionable))
        if apply_notes:
            outbox.append({"kind": "apply", "host": host,
                           "text": (f"[converge-check {ts}] auto-apply "
                                    f"results on {host}:\n"
                                    + "\n".join(apply_notes))})
        if consult_lines:
            head = (f"[converge-check {ts}] consultant verdicts on "
                    f"{host} (advisory — deterministic policy "
                    f"unchanged; totals {cstats['calls']} calls / "
                    f"{cstats['agree']} agree / {cstats['disagree']} "
                    f"disagree / {cstats['errors']} errors):")
            outbox.append({"kind": "consult", "host": host,
                           "posts": consult_posts,
                           "text": head + "\n"
                                   + "\n".join(consult_lines)})
        crit = [v for v in actionable
                if (v.get("pb_path"), host) in CRITICAL_DRIFT]
        if crit:
            outbox.append({
                "kind": "critical", "host": host,
                "text": (f"[converge-check {ts}] CRITICAL drift on "
                         f"{host} — lane-routing shim out of sync: "
                         + "; ".join(
                             f"{v['playbook']} ({v['status']}) — "
                             + fix_command(v["playbook"], host,
                                           v["apply_var"])
                             for v in crit)
                         + ". Digest-only by policy; apply needs "
                         "human review before the lane degrades.")})
        if sig != hs.get("signature", ""):
            outbox.append({"kind": "digest", "host": host, "hs": hs,
                           "sig": sig, "ts": ts,
                           "text": digest_comment(host, actionable, ts)})
        # unchanged pending set: no per-host comment — the fleet
        # heartbeat below covers 'still pending' once a day.

    # ---- flush the fleet card --------------------------------------
    retire_legacy_cards(sorted(hosts))
    fleet_open = card_state(FLEET_CARD_ID) == "open"
    if pending_count:
        if ensure_fleet_card(preview):
            posted = False
            for e in outbox:
                if comment(FLEET_CARD_ID, e["text"]):
                    posted = True
                    if e["kind"] == "digest":
                        e["hs"]["signature"] = e["sig"]
                        e["hs"]["last_comment"] = e["ts"]
                    elif e["kind"] == "consult":
                        for rec in e.get("posts") or []:
                            rec["posted"] = ts
            if posted:
                st["last_fleet_comment"] = today_ymd
            # daily heartbeat when the pending set is unchanged and
            # nothing else was posted this run
            if (not posted
                    and str(st.get("last_fleet_comment", ""))[:10]
                    != today_ymd):
                comment(FLEET_CARD_ID,
                        f"[converge-check {ts}] fleet digest — "
                        f"{pending_count} pending converge item(s) "
                        f"across {pending_host_count} host(s), "
                        f"unchanged since last digest.")
                st["last_fleet_comment"] = today_ymd
        # ensure failed -> outbox dropped; hs signatures unstamped so
        # the digests re-post next run (same as the old card_ok gate)
    elif fleet_open:
        # fleet converged — deliver queued auto-apply audit comments,
        # then close
        for e in outbox:
            comment(FLEET_CARD_ID, e["text"])
        close_text = (f"[converge-check {ts}] fleet converged — all "
                      f"--check --diff runs clean across "
                      f"{len(hosts)} host(s). Closing.")
        if converged_hosts:
            close_text += (" Cleaned this run: "
                           + ", ".join(converged_hosts) + ".")
        comment(FLEET_CARD_ID, close_text)
        ok, msg = post("/action", {"id": FLEET_CARD_ID, "do": "close",
                                   "from": "chaba"})
        if not ok:
            sys.stderr.write(
                f"converge-check: close {FLEET_CARD_ID} failed: "
                f"{msg}\n")

    if emit_path:
        out = Path(emit_path)
        if not out.is_absolute():
            out = REPO / out
        written, skipped = emit_fixture_rows(out, review_rows)
        print(f"converge-check: wrote {written} new consultant fixture "
              f"row(s) ({skipped} unchanged dupes skipped) -> {out}")

    st["last_run"] = ts
    save_state(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
