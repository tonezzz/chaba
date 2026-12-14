#!/usr/bin/env bash
# Weekly off-site leg: copy critical-tier snapshots from all local restic
# repos on /dell-backup to the encrypted repo on idc03 (different machine).
set -uo pipefail
LOG="$HOME/var/log/dell-restic-offsite.log"; mkdir -p "$HOME/var/log"
exec >>"$LOG" 2>&1
echo "=== $(date -Is) start ==="

OFFSITE="sftp:tony@idc03:restic-offsite"
OFFPASS=$(grep ^RESTIC_PASSWORD= "$HOME/.config/secrets/restic-offsite.env" | cut -d= -f2-)
PWFILE=$(mktemp); chmod 600 "$PWFILE"

copy_snaps() {
  local name="$1" src="$2" envfile="$3" snaptag="${4:-}"
  [ -d "$src" ] || { echo "$name: no repo"; return; }
  local srcpass ids
  srcpass=$(grep ^RESTIC_PASSWORD= "$envfile" 2>/dev/null | cut -d= -f2-)
  [ -n "$srcpass" ] || { echo "$name: no password file"; return; }
  if [ -n "$snaptag" ]; then
    ids=$(RESTIC_PASSWORD="$srcpass" restic -r "$src" snapshots --tag "$snaptag" --latest 3 --json 2>/dev/null \
      | python3 -c 'import json,sys; print(" ".join(s["id"] for s in json.load(sys.stdin)))')
  else
    ids=$(RESTIC_PASSWORD="$srcpass" restic -r "$src" snapshots --latest 1 --json 2>/dev/null \
      | python3 -c 'import json,sys; print(" ".join(s["id"] for s in json.load(sys.stdin)))')
  fi
  [ -n "$ids" ] || { echo "$name: no snapshots"; return; }
  echo "$srcpass" > "$PWFILE"
  echo "--- $name: copying $ids"
  RESTIC_PASSWORD="$OFFPASS" restic -r "$OFFSITE" copy --from-repo "$src" \
    --from-password-file "$PWFILE" $ids 2>&1 | tail -3
}

copy_snaps main /dell-backup/restic "$HOME/.config/secrets/restic-dell.env" critical
copy_snaps main-lab /dell-backup/restic "$HOME/.config/secrets/restic-dell.env" lab
for h in idc03 idc02 tony-omen tony-macbook mn01; do
  copy_snaps "fleet-$h" "/dell-backup/restic-fleet/$h" "$HOME/.config/secrets/restic-fleet-$h.env"
done
rm -f "$PWFILE"
echo "=== $(date -Is) done ==="
