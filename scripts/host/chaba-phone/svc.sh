#!/data/data/com.termux/files/usr/bin/sh
# svc.sh <name> <cmd...> — run a phone-node service under a restart loop.
# Exit -> backoff (5s, cap 30s) -> respawn. Launched via nohup from
# start-all.sh; survives as long as the Termux process tree does.
# Canonical copy: chaba repo scripts/host/chaba-phone/svc.sh —
# deploy via ansible/playbooks/phone-node.yml phone_action=deploy-services.
name="$1"; shift
n=0
while true; do
  "$@"
  rc=$?
  n=$((n + 1))
  wait_s=5
  [ "$n" -gt 6 ] && wait_s=30
  echo "[svc] $name exited rc=$rc (#$n) — respawn in ${wait_s}s" >&2
  sleep "$wait_s"
done
