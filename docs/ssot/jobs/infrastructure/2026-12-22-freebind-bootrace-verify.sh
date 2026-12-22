#!/usr/bin/env bash
# freebind boot-race verify — idc03 — card idc03-socket-units-tailscale-boot-race
# Simulates boot ordering: tailnet IP absent while the 5 fwd .socket units bind.
# Card: idc03-socket-units-tailscale-boot-race-spec-gap (remainder verify)
set -u
exec >/tmp/freebind-bootrace-verify.log 2>&1
TS=/usr/bin/tailscale
IP=100.102.134.91
SOCKS="litellm-fwd.socket ada-relay-fwd.socket upstream-fwd-11446.socket upstream-fwd-11447.socket upstream-fwd-11448.socket"
SVCS="litellm-fwd.service ada-relay-fwd.service upstream-fwd-11446.service upstream-fwd-11447.service upstream-fwd-11448.service"
export XDG_RUNTIME_DIR=/run/user/$(id -u)

ts_up() {
  "$TS" up >/dev/null 2>&1 || true
  for i in $(seq 1 30); do
    ip -4 addr show tailscale0 2>/dev/null | grep -q "$IP" && return 0
    sleep 1
  done
  sudo -n /usr/bin/systemctl restart tailscaled.service >/dev/null 2>&1 || true
  "$TS" up >/dev/null 2>&1 || true
  for i in $(seq 1 30); do
    ip -4 addr show tailscale0 2>/dev/null | grep -q "$IP" && return 0
    sleep 1
  done
  return 1
}
trap 'ts_up' EXIT

echo "=== $(date -Is) START ==="
echo "--- pre-state"
for u in $SOCKS; do printf '  %s %s\n' "$u" "$(systemctl --user is-active "$u" 2>&1)"; done
ss -tln | grep -E "$IP:(4000|8912|11446|11447|11448) " | wc -l | xargs echo "pre ss bind count:"

echo "--- tailscale down"
"$TS" down
sleep 4
if ip -4 addr show tailscale0 2>/dev/null | grep -q "$IP"; then
  echo "ABORT: tailnet IP still present after tailscale down"
  exit 1
fi
echo "OK: tailnet IP absent ($(date -Is))"

echo "--- stop fwd services then sockets"
for u in $SVCS; do systemctl --user stop "$u" 2>/dev/null || true; done
sleep 1
for u in $SOCKS; do systemctl --user stop "$u" 2>&1 | sed 's/^/  /'; done

echo "--- start sockets while tailnet IP absent"
for u in $SOCKS; do
  if systemctl --user start "$u" 2>/tmp/freebind-err.$$; then
    echo "  started $u"
  else
    echo "  START-FAIL $u: $(cat /tmp/freebind-err.$$)"
  fi
done
rm -f /tmp/freebind-err.$$
sleep 1
echo "--- socket states (IP absent):"
for u in $SOCKS; do printf '  %s %s\n' "$u" "$(systemctl --user is-active "$u" 2>&1)"; done
echo "--- ss binds while IP absent:"
ss -tln | grep -E "$IP:(4000|8912|11446|11447|11448)" || echo "  NO BINDS"
systemctl --user show litellm-fwd.socket -p FreeBind --value | xargs echo "litellm-fwd FreeBind="

echo "--- tailscale up $(date -Is)"
if ts_up; then echo "OK: tailnet IP reassigned"; else echo "FAIL: tailnet IP NOT reassigned"; fi
sleep 3
echo "--- socket states (IP restored):"
for u in $SOCKS; do printf '  %s %s\n' "$u" "$(systemctl --user is-active "$u" 2>&1)"; done
echo "--- ss binds after restore:"
ss -tln | grep -E "$IP:(4000|8912|11446|11447|11448)" || echo "  NO BINDS"
echo "--- traffic:"
curl -s -o /dev/null -w '  litellm :4000 liveliness -> %{http_code}\n' --max-time 15 "http://$IP:4000/health/liveliness"
for p in 8912 11446 11447 11448; do
  if timeout 5 bash -c "echo > /dev/tcp/$IP/$p" 2>/dev/null; then
    echo "  tcp $IP:$p connect OK"
  else
    echo "  tcp $IP:$p connect FAIL"
  fi
done
sleep 2
echo "--- service states after activation probes:"
for u in $SVCS; do printf '  %s %s\n' "$u" "$(systemctl --user is-active "$u" 2>&1)"; done
echo "=== $(date -Is) END ==="
