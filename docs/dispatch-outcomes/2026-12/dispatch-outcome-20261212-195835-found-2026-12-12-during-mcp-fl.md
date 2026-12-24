# Dispatch outcome — mn01 containers.conf k8s-file footgun

Card: `mn01-containers-conf-k8s-file-log-driver-d5ed5d`

## What was done

- **Decision: option (b) — drop `log_tag`, keep `log_driver = "k8s-file"`.** Minimal blast radius: podman only passes `--log-tag` to conmon when `log_tag` is set, and k8s-file without a tag is proven working on con01/idc02/idc03 since 2026-11-26 and on tony-dell.
- **Reproduced the bug live on mn01 first:** `podman run --rm quay.io/podman/hello` failed with `conmon:e] k8s-file doesn't support --log-tag` on podman 5.7.0 + conmon 2.1.13 — definitively disproving the earlier "conmon 2.1.13 accepts it" assumption.
- **Applied the fix:** backed up `~/.config/containers/containers.conf` to `containers.conf.bak-20261212`, deleted the `log_tag = "{{.Name}}/{{.ID}}"` line. Post-fix `podman run` succeeded on the default k8s-file driver — a LogDriver-less container can no longer crash-loop.
- **Fleet audit (ssh-verified):** con01/idc02/idc03 already tag-free (2026-11-26 fix), tony-dell's log_tag already commented out after it broke `web.service`, tony-omen's containers.conf never had log_driver/log_tag. No fleet host sets log_tag anymore — the landmine is defused everywhere.
- **Trail:** `docs/ssot/jobs/infrastructure/2026-12-12-mn01-containers-conf-drop-log-tag.yml` (commit `834a696e369` on the dispatch branch), decision + rollback recorded.

## Residual

- containers.conf still claims "Managed by Ansible" but no playbook emits it (provenance unknown since 2026-11-26 fleet push). If a session re-pushes the file with log_tag, the bug returns — noted in the job doc; a dedicated provenance/adopt-into-ansible card may be warranted.

## Verify

- On mn01: `podman run --rm quay.io/podman/hello` → runs clean.
- `grep log_tag ~/.config/containers/containers.conf` → no match; `log_driver = "k8s-file"` remains.
- `systemctl --user status google-home-mcp notebooklm-mcp` → active running.

lessons:
- conmon 2.1.13 k8s-file ALSO rejects --log-tag — "2.1.13 supports it" was an untested assumption that caused a second 5-day outage; always reproduce on the exact host before exempting a fleet config.
- podman only sends conmon --log-tag when containers.conf log_tag is set — deleting that one line fixes k8s-file everywhere without touching log_driver.
- mn01's containers.conf is byte-identical (md5 13a262fe) to the fleet-pushed file from 2026-11-26 and is NOT actually ansible-managed despite the header comment.
