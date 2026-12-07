#!/usr/bin/env bash
# trip-wiki-refresh.sh — regenerate the Cape Town trip wiki + calendars from
# the Drive _sources and upload only when the QC gate is green. Then mirror
# the AI brief into the trip NotebookLM notebook (best effort, never fatal).
#
# Managed by chaba ansible (playbooks/trip-wiki-refresh.yml) and scheduled by
# the systemd user timer from ssot.jobs.yml job trip-wiki-refresh (idc02).
# The generators hardcode /tmp/opencode, so the work happens there; everything
# is re-pulled from Drive on each run, nothing durable lives in /tmp.
set -euo pipefail

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

REMOTE="${TRIP_REMOTE:-gdrive:2027/South Africa - Cape Town 2027}"
WORK="${TRIP_WORK:-/tmp/opencode}"
STATE="${HOME}/.local/state/trip-wiki-refresh"
LOCK="${STATE}/lock"
DOCX="$REMOTE/South Africa ／ Cape Town Trip Itinerary & Accommodation Schedule (Jan 2027).docx"

mkdir -p "$WORK"/{qr,calendars,overlay,trip_wiki,trip_stage} "$STATE"

exec 9>"$LOCK"
if ! flock -w 900 9; then
  echo "another trip-wiki-refresh run holds the lock; skipping"
  exit 0
fi

command -v rclone >/dev/null || { echo "ABORT: rclone missing"; exit 1; }
command -v google-chrome >/dev/null || { echo "ABORT: google-chrome missing"; exit 1; }

# 1. Pull the generator sources and the original calendar artwork.
rclone copy "$REMOTE/_sources" "$WORK" --include "*.py" --include "make_all.sh"
rclone copyto "$REMOTE/90_archive/DO_NOT_USE_Cape_Town_Trip_Calendar_Jan_2570.png" \
  "$WORK/old_calendar.png"

# 2. Rebuild the standalone QR PNGs from qr_data.py (base64, offline).
python3 - <<'PY'
import base64
import sys
sys.path.insert(0, '/tmp/opencode')
from qr_data import QR_EN, QR_TH, QR_PLACES
for name, uri in (('qr_en', QR_EN), ('qr_th', QR_TH), ('qr_places', QR_PLACES)):
    with open(f'/tmp/opencode/qr/{name}.png', 'wb') as fh:
        fh.write(base64.b64decode(uri.split(',', 1)[1]))
PY

# 3. Change detection: the itinerary docx is the upstream fact source. If it
#    changed, the facts in trip_data.py need a human/agent pass before the
#    regenerated artifacts can be trusted.
docx_hash="$(rclone md5sum "$DOCX" 2>/dev/null | awk '{print $1}')"
if [ -n "$docx_hash" ]; then
  if [ -f "$STATE/docx.md5" ] && [ "$docx_hash" != "$(cat "$STATE/docx.md5")" ]; then
    echo "REVIEW NEEDED: the itinerary docx changed since the last run."
    echo "Update _sources/trip_data.py, then the next run publishes it."
    printf 'docx changed at %s\n' "$(date -u +%FT%TZ)" > "$STATE/review-needed"
  fi
  echo "$docx_hash" > "$STATE/docx.md5"
fi

# 4. Regenerate + QC + upload. make_all.sh runs check_outputs.py and exits
#    non-zero on a QC failure, so nothing is uploaded when artifacts drift.
bash "$WORK/make_all.sh"

# 5. Mirror the regenerated AI brief into the trip NotebookLM notebook.
#    Non-fatal by design: the Drive artifacts are the product and the
#    notebook is a convenience copy (push_notebook.py warns and exits 0 on
#    API trouble; it skips when the brief hash is unchanged).
python3 "$WORK/push_notebook.py" --state-dir "$STATE" \
  || echo "WARN: notebook push failed; Drive artifacts are up to date"

rm -f "$STATE/review-needed"
echo "trip-wiki-refresh OK $(date -u +%FT%TZ)"
