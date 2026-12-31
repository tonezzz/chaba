# chaba-phone opencode-proxy — durable runbook (updated 2026-12-31)

Card: opencode-phone-termux-proxy-durable (OPS-2935). Phone: HONOR NAA-LX2,
tailnet `chaba-phone` (100.92.65.6), Termux home `~` = `/data/data/com.termux/files/home`.

## What it is

`~/opencode-proxy.sh` on the phone fronts **loopback-only**
`http://127.0.0.1:4096` for the Android OpenCode app (`ai.opencode.mobilecode`).
The chain is:

    phone socat :4096 -> ssh con01 -> ssh idc02 -> nc 100.123.163.11:4096
                                                -> opencode-serve on idc02

Health check: `curl http://127.0.0.1:4096/global/health` → expect `200`
(exercises the whole chain, not just the local listener).

**Why the hop:** the tailnet PacketFilter on idc02 allows `:4096` ONLY from
`100.123.163.11/32` (idc02 itself). Every other tailnet source is denied
`:4096` — verified 2026-12-30 and re-verified 2026-12-31 (`curl` from phone to
both `100.123.163.11:4096` and `100.72.146.39:4096` timed out with `000/rc=28`).
The phone (100.92.65.6) therefore cannot dial idc02:4096 directly; the final
`nc` must originate on idc02. See "Direct-path evaluation" below.

**Security invariant (card spec):** no persistent phone SSH key on idc02.
The proxy authenticates phone→con01 with the existing Termux key and
con01→idc02 with con01's own key — the phone never holds an idc02
credential (verified 2026-12-31 on `idc02:~/.ssh/authorized_keys`). Do not
add one without Tony's explicit approval.

## Durability layers (OPS-3008 reconciled stack, deployed 2026-12-31)

1. **Termux:Boot** — `~/.termux/boot/00-start.sh` → `~/start-all.sh`
   (best-effort post-reboot; FBE-gated on Android 15, needs one unlock —
   see `android-honor-freezer-recovery.md` known issue).
2. **`~/.bashrc` flock line** — `( flock -n 9 || exit 0; bash ~/start-all.sh )`
   backgrounded on interactive shells (verified on-device).
3. **`~/start-all.sh` (flock-serialized daemon launcher)** — serializes on
   `~/.start-all.flock`, checks `~/.svc-daemon.lock`, and spawns `~/svc.sh`
   daemon with lock FDs (`8>&- 9>&-`) closed so leaves never inherit locks.
4. **`~/svc.sh` supervisor daemon + `~/.chaba-services.conf`** — single
   process holding `~/.svc-daemon.lock` for life, 10s tick, supervises
   `opencode-proxy` (`~/opencode-proxy.sh`, `pgrep:opencode-proxy\.sh,socat.*40[9]6`).
   Every 60s `health_tick` curls `http://127.0.0.1:4096/global/health`; after
   **3 consecutive non-200s** `svc.sh` kills the matching processes and
   respawns `bash $HOME/opencode-proxy.sh` on the next tick (cooldown
   300s after >=3 quick failures; counter resets after 90s uptime).
   Canonical copies: `scripts/host/chaba-phone/{svc.sh,start-all.sh,chaba-services.conf,opencode-proxy.sh}`.
5. **`~/nest-agent.py` last-resort supervisor watch** — every 60s checks
   `pgrep 'svc[.]sh'` + `flock -n ~/.svc-daemon.lock`; if `svc.sh` is dead,
   invokes `~/start-all.sh` to revive it. (Leaf health watching moved from
   `nest-agent.py` into `svc.sh` in OPS-3008.)
6. **External recovery (`idc03` `phone-watchdog`)** — if Termux itself is
   frozen/dead, `phone-watchdog` (adb thaw/typeall) or a manual unlock
   revives Termux and runs `~/start-all.sh`.

## Ops

```bash
# status (read-only, ungated):
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=proxy-status

# canonical deploy (gated — deploys full OPS-3008 stack incl. opencode-proxy.sh,
# stops legacy svc.sh <leaf> wrappers, launches svc.sh daemon, verifies 200):
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=deploy-stack -e phone_apply=true \
  -e card_id=opencode-phone-termux-proxy-durable
# health assert can be waived with -e phone_proxy_health_required=false
# (useful when the upstream chain is known-down but you still want the
# local deploy verified)
```

Note: `phone_action=proxy-apply` remains in `phone-node.yml` for legacy
compatibility only (`deploy-stack` is canonical post-OPS-3008 and skips the
legacy `start-all.sh` stanza when `~/.chaba-services.conf` is present).

Manual on-device (via `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6`
from idc03, or `id_ed25519_phone_dell` from tony-dell):

```sh
pgrep -af 'svc[.]sh|opencode-proxy|socat.*40[9]6'  # supervisor + proxy procs
curl -s -m8 -o /dev/null -w '%{http_code}' \
  http://127.0.0.1:4096/global/health               # expect 200
tail -20 ~/svc.log                                  # supervisor log
tail -20 ~/opencode-proxy.log                       # proxy socat/ssh log
grep opencode-proxy ~/.chaba-services.conf          # conf entry present?
bash ~/opencode-proxy.sh                            # manual start (nohup it)
```

## Verify after reboot / Termux restart (done-condition)

1. `proxy-status` → `svc.sh` daemon active, `socat.*4096` running, health `200`.
2. Automated recovery checks (verified 2026-12-31 on-device):
   - Kill `socat` → `svc.sh` respawns `opencode-proxy` within ~10s → health `200`.
   - Kill `svc.sh` → `nest-agent.py` runs `start-all.sh` within 60s → `svc.sh`
     revived, proxy health `200`.
   - Stop `svc.sh` + `nest-agent` + `socat` → run `bash ~/.termux/boot/00-start.sh`
     → `start-all.sh` → `svc.sh` → `opencode-proxy` + `nest-agent` up, health `200`.
3. On-device user verification (after physical reboot + unlock, or Termux force-stop
   restart): open the Android OpenCode app (`ai.opencode.mobilecode`) pointed at
   `http://127.0.0.1:4096` — session list / model call succeeds.
4. If health is non-200 but the listener is up: the failure is upstream —
   check `~/opencode-proxy.log` and `~/.svc-state/opencode-proxy.log` on the
   phone, then `con01→idc02` ssh and `nc 100.123.163.11 4096` / `opencode-serve`
   on idc02.

## Direct phone→idc02 evaluation (decision closed: keep proxy — Option A)

Facts verified 2026-12-30 and re-verified 2026-12-31:

- idc02 PacketFilter: `:4096` allowed only from `100.123.163.11/32`
  (idc02 itself); phone (`100.92.65.6`) times out (`000/rc=28`) reaching
  both `idc02:4096` and `con01:4096` directly.
- `phone -> con01 -> idc02:4096` returns `200`.

Options evaluated:

- **A. Keep the ssh-chain proxy (SELECTED by Tony 2026-12-30).** Zero tailnet
  ACL change; phone holds no idc02 credential; self-healing under `svc.sh` +
  `nest-agent.py` + `start-all.sh`.
- **B. Widen the ACL** so `chaba-phone` (or `tag:phone`) may reach `idc02:4096`
  directly. Rejected for now — requires tailnet admin policy change and
  exposes `opencode-serve` to another tailnet source.
- **C. Serve opencode on con01** directly to the phone — ruled out
  2026-12-31 (`phone -> con01:4096` also blocked/timed out from phone).

## Rollback

- Disable only `opencode-proxy` supervision: remove/comment the
  `opencode-proxy` line in `~/.chaba-services.conf` on-device (takes effect
  within 10s, no daemon restart needed) and `pkill -f '[s]ocat.*4096'`.
- Full stack rollback: `deploy-stack` writes timestamped `.bak-YYYYMMDD-HHMMSS`
  copies of `svc.sh`, `start-all.sh`, `nest-agent.py`, `nest_outbox.py`,
  `opencode-proxy.sh`, `.chaba-services.conf`, `cast-hls.sh`, `hls-serve.py`
  on-device before mutating.
