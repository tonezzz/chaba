#!/data/data/com.termux/files/usr/bin/bash
# Phone node service launcher — every service runs under svc.sh so a
# crash respawns it (backoff 5s -> 30s cap). Idempotent: pgrep guard per
# supervisor means re-running is safe.
# Canonical copy: chaba repo scripts/host/chaba-phone/start-all.sh —
# deploy via ansible/playbooks/phone-node.yml phone_action=deploy-services.
termux-wake-lock 2>/dev/null
cd ~ || exit 1

sup() {
  local name="$1"; shift
  pgrep -f "svc.sh $name" >/dev/null || \
    nohup ~/svc.sh "$name" "$@" >> ~/"$name".log 2>&1 &
}

# sshd self-daemonizes (sshd -D still forks under nohup) — direct launch,
# not svc.sh; the others get restart-loop supervision. Port 8022 comes
# from sshd_config, NOT the cmdline — pgrep must not look for it.
pgrep -f "bin/sshd -D" >/dev/null || \
  nohup sshd -p 8022 >> ~/sshd.log 2>&1 &
sup phoneapp    python3 ~/phoneapp.py
sup telemetry   python3 ~/telemetry.py
sup nest-agent  python3 ~/nest-agent.py

# ----------------------------------------------------------------------
# opencode-proxy durable start — card opencode-phone-termux-proxy-durable
# ~/opencode-proxy.sh serves 127.0.0.1:4096 -> idc02 opencode-serve via
# the ssh chain con01 -> idc02 -> nc (the tailnet ACL only lets idc02
# itself originate :4096, so the phone cannot dial idc02:4096 directly).
# Guarded so repeat start-all runs never double-start; nest-agent.py
# health-checks :4096/global/health every 60s and restarts the proxy
# after 3 consecutive non-200s.
proxy_4096_up=0
pgrep -f 'opencode-proxy\.sh|socat.*4096' >/dev/null 2>&1 && proxy_4096_up=1
if [ "$proxy_4096_up" = 0 ]; then
  # bash-only /dev/tcp probe; under sh this errors and we fall through
  (exec 3<>/dev/tcp/127.0.0.1/4096) 2>/dev/null && proxy_4096_up=1
fi
if [ "$proxy_4096_up" = 0 ]; then
  nohup bash "$HOME/opencode-proxy.sh" >>"$HOME/opencode-proxy.log" 2>&1 &
fi
# ----------------------------------------------------------------------

echo "supervisors up: $(pgrep -fc 'svc.sh ' || echo 0)"
