# chaba-phone opencode-proxy — durable runbook (2026-12-30)

Card: opencode-phone-termux-proxy-durable (OPS-2935). Phone: HONOR NAA-LX2,
tailnet `chaba-phone` (100.92.65.6), Termux home `~` = `/data/data/com.termux/files/home`.

## What it is

`~/opencode-proxy.sh` on the phone fronts **loopback-only**
`http://127.0.0.1:4096` for the Android OpenCode app. The chain is:

    phone socat :4096 -> ssh con01 -> ssh idc02 -> nc 100.123.163.11:4096
                                                -> opencode-serve on idc02

Health check: `curl http://127.0.0.1:4096/global/health` → expect `200`
(exercises the whole chain, not just the listener).

**Why the hop:** the tailnet PacketFilter on idc02 allows `:4096` ONLY from
`100.123.163.11/32` (idc02 itself). Every other tailnet source is denied
`:4096` — verified 2026-12-30. The phone (100.92.65.6) therefore cannot dial
idc02:4096 directly; the final `nc` must originate on idc02. See
"Direct-path evaluation" below.

**Security invariant (card spec):** no persistent phone SSH key on idc02.
The proxy authenticates phone→con01 with the existing Termux key and
con01→idc02 with con01's own key — the phone never holds an idc02
credential. Do not add one without Tony's explicit approval.

## Durability layers (all in place after `proxy-apply`)

1. **Termux:Boot** — `~/.termux/boot/00-start.sh` → `~/start-all.sh`
   (best-effort post-reboot; FBE-gated, needs one unlock — see
   `android-honor-freezer-recovery.md` known issue).
2. **`~/.bashrc` flock line** — `( flock -n 9 || exit 0; bash ~/start-all.sh )`
   backgrounded on interactive shells (verified on-device 2026-12-23).
3. **Guarded stanza in `~/start-all.sh`** — appended once by
   `phone-node.yml -e phone_action=proxy-apply`; idempotent port probe
   (pgrep + bash `/dev/tcp`) starts `~/opencode-proxy.sh` only when
   nothing serves :4096. Canonical stanza:
   `ansible/files/chaba-phone/start-all-opencode-proxy.snippet`.
4. **nest-agent.py `ensure_opencode_proxy()`** — every 60s loop curls
   `/global/health`; after **3 consecutive non-200s** it pkills
   `opencode-proxy.sh` + `socat.*4096` (bracket-glob patterns so the
   `sh -c` wrapper can't self-match) and restarts the script. Status is
   reported as `opencode_proxy_http` in the heartbeat blob.
   Canonical copy: `scripts/host/chaba-phone/nest-agent.py`.

Note: `svc.sh` does **not** supervise opencode-proxy (it wraps the x5:
phoneapp/board-watch/telemetry/dcim-sync/nest-agent). Coverage is
start-all.sh + nest-agent — if both are dead, Termux itself is dead and
only the phone-watchdog/idc03 adb path or an unlock can recover.

## Ops

```bash
# status (read-only, ungated):
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=proxy-status

# apply (gated — stanza + nest-agent deploy + start + health verify):
scripts/ansible-run.sh playbooks/phone-node.yml --limit idc03 \
  -e phone_action=proxy-apply -e phone_apply=true \
  -e card_id=opencode-phone-termux-proxy-durable
# health assert can be waived with -e phone_proxy_health_required=false
# (useful when the upstream chain is known-down but you still want the
# local deploy verified)
```

Manual on-device (via `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6`
from idc03):

```sh
pgrep -af 'opencode-proxy|socat.*4096'          # process check
curl -s -m8 -o /dev/null -w '%{http_code}' \
  http://127.0.0.1:4096/global/health            # expect 200
tail -20 ~/opencode-proxy.log                    # proxy log
grep -n opencode-proxy ~/start-all.sh            # stanza present?
bash ~/opencode-proxy.sh                         # manual start (nohup it)
```

## Verify after reboot / Termux restart (done-condition)

1. `proxy-status` → proc match + health `200`.
2. On the phone or via adb: open the Android OpenCode app pointed at
   `http://127.0.0.1:4096` — session list / model call succeeds.
3. If health is non-200 but the listener is up: the failure is upstream —
   check `~/opencode-proxy.log` on the phone, then con01→idc02 ssh and
   `nc 100.123.163.11 4096` / opencode-serve on idc02.

## Direct phone→idc02 evaluation (card asks: keep proxy or replace?)

Facts verified 2026-12-30:

- idc02 PacketFilter: `:4096` allowed only from `100.123.163.11/32`
  (idc02 itself); a second rule permits all other ports from tailnet
  ranges — so today the phone CANNOT reach `idc02:4096` at all.
- con01→idc02:4096 health = 200; con01 opencode-serve also answers on
  its own tailnet IP :4096.

Options:

- **A. Keep the ssh-chain proxy (current).** Zero tailnet ACL change;
  phone holds no idc02 credential; works today. Cost: two ssh hops add
  latency and a failure domain (con01 ssh + idc02 ssh + nc).
- **B. Widen the ACL** so the phone's tailnet IP (or a `tag:phone`)
  may reach idc02:4096, then point the app/proxy directly. Simpler
  runtime path, but requires a tailnet policy edit (admin action) and
  exposes opencode-serve to one more tailnet source. The serve still
  needs its auth (password lives in a mode-600 file on the phone).
- **C. Serve opencode on con01's tailnet IP** (already listening per
  recon) and let the phone hit `con01:4096` — no ACL change needed if
  con01's filter already permits tailnet→4096. Unverified whether that
  listener is the same serve or a different instance; needs a check
  before adopting.

**Recommendation: A for now.** The proxy is now self-healing and the
invariant is preserved. Revisit B/C only if the extra hop proves to be
the bottleneck — that decision is Tony's (tailnet ACL is admin-owned).
Board request raised on the card with these options.

## Rollback

- Remove the stanza: `sed -i '/opencode-proxy durable start/,/^# ---/d'
  ~/start-all.sh` on the phone (or restore `~/start-all.sh.bak-*`).
- `proxy-apply` keeps timestamped `.bak` copies of `start-all.sh`,
  `nest-agent.py`, `opencode-proxy.sh` on-device before mutating.
- To disable only the nest-agent watch: deploy the previous
  `nest-agent.py` (pre-change copy in git history) via the same
  `deploy`-style scp + restart.
