#!/usr/bin/env bash
# STEP-0 quiet-window gate for mddb-cms job-runs fts-reindex+compact card.
# Usage: quiet-gate.sh [samples] [interval_s]
set -uo pipefail
SAMPLES="${1:-3}"; INTERVAL="${2:-60}"
HOST=idc03
DB=http://100.102.134.91:11027
fails=()

echo "== load samples (need load5 < 4.0 on all, 4 cores) =="
maxload5=0
for i in $(seq 1 "$SAMPLES"); do
  l5=$(ssh -o BatchMode=yes -o ConnectTimeout=10 "$HOST" 'awk "{print \$2}" /proc/loadavg' 2>/dev/null)
  echo "  sample $i: load5=$l5"
  awk -v l="$l5" -v m="$maxload5" 'BEGIN{exit !(l+0 > m+0)}' && maxload5="$l5"
  [ "$i" -lt "$SAMPLES" ] && sleep "$INTERVAL"
done
awk -v l="$maxload5" 'BEGIN{exit !(l+0 < 4.0)}' && echo "  max load5=$maxload5 OK" || { echo "  max load5=$maxload5 FAIL"; fails+=("load5/core >= 1.0 sustained (max load5=$maxload5)"); }

echo "== health/stats =="
h=$(curl -fsS --max-time 10 -o /dev/null -w '%{http_code} %{time_total}' "$DB/health" 2>/dev/null) && echo "  /health $h" || { echo "  /health FAIL"; fails+=("/health not 200"); }
s=$(curl -fsS --max-time 10 -o /dev/null -w '%{http_code} %{time_total}' "$DB/v1/stats" 2>/dev/null) && echo "  /v1/stats $s" || { echo "  /v1/stats FAIL"; fails+=("/v1/stats unreachable"); }

echo "== journal 15min =="
j=$(ssh -o BatchMode=yes "$HOST" 'journalctl --user -u mddb-cms.service --since "15 min ago" --no-pager 2>/dev/null' 2>/dev/null)
sat=$(printf '%s\n' "$j" | grep -c "write admission saturated")
ref=$(printf '%s\n' "$j" | grep -ciE "refused")
echo "  writeAdmission-saturated=$sat refused-mentions=$ref"
[ "$sat" -eq 0 ] || fails+=("writeAdmission saturated x$sat in 15min")
[ "$ref" -eq 0 ] || fails+=("refused mentions x$ref in 15min")

echo "== units (fail only on running-ish states) =="
u=$(ssh -o BatchMode=yes "$HOST" 'systemctl --user is-active mddb-backup.service mddb-ops-daily-restart.service mddb-restart.service 2>/dev/null' 2>/dev/null)
echo "$u" | sed 's/^/  /'
busy=$(echo "$u" | grep -cxE 'active|activating|reloading' || true)
[ "$busy" -eq 0 ] || fails+=("units running-ish: $(echo "$u" | tr '\n' ' ')")

echo "== kill-switch =="
if ssh -o BatchMode=yes "$HOST" 'test -e /home/tony/var/chaba/mddb-compact.off' 2>/dev/null; then
  echo "  mddb-compact.off EXISTS — FAIL"; fails+=("kill-switch file present")
else echo "  absent OK"; fi

echo "== RESULT =="
if [ ${#fails[@]} -eq 0 ]; then echo "GATE PASS"; else printf 'GATE FAIL:\n'; printf ' - %s\n' "${fails[@]}"; fi
