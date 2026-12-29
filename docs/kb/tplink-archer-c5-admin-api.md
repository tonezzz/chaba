# TP-Link Archer C5 (AC1200) admin API — 192.168.2.200

How to script the Archer C5's web admin without a browser. Verified live
2026-12-28. The router is now an **AP on the ZTE network**: admin UI
`http://192.168.2.200/` (LAN MAC `ac:84:c6:0b:c4:dc`, WAN MAC
`ac:84:c6:0b:c4:dd`). Reachable from any `192.168.2.x` host — tony-omen
(eno1 .86 / wlo1 .84) or tony-macbook (enx .78 / wlp3s0 .81) both work.

Credentials: `~/.config/secrets/tp-link-admin.env` on **tony-omen**
(`TP_LINK_ADMIN_USER=admin`, `TP_LINK_ADMIN_PASSWORD`,
`TP_LINK_ADMIN_URL=http://192.168.2.200`). WiFi PSK for both SSIDs is in
`~/.config/secrets/tp-link-wifi.env` (same file, `TP_LINK_SSID` /
`TP_LINK_WIFI_PASSWORD`).

## Topology (post-2026-12-28 AP-mode conversion)

- Uplink: ZTE F688 **LAN1** → Archer **LAN** port (NOT WAN).
- Archer LAN IP `192.168.2.200/24` static on `br0`; **DHCP server disabled**
  (clients get `192.168.2.x` from the ZTE); **WAN conn + WAN Ethernet
  disabled** (WAN port unused; stock fw has no AP mode — LAN-port uplink +
  DHCP off + static IP is the workaround).
- SSIDs: `TP-Link_C4DC` (2.4 GHz 11n, auto ch) / `TP-Link_C4DC_5G`
  (5 GHz 11ac, auto ch), WPA2-PSK/AES, reg domain TH.
- Firmware `3.16.0 0.9.1 v6014.0 Build 171211` (2017) — WAN DHCP client
  wedged once; recovered after re-cabling + bounce. If it recurs:
  power-cycle, then factory reset as last resort.

## Login flow

1. `POST /cgi/getParm` → JS vars `nn` (RSA modulus, hex), `ee` (exponent,
   hex `010001`), `userSetting`.
2. Password auth = RSA PKCS#1 v1.5 encrypt (modPow) of
   `base64(password)` for Passwd, `base64`-less `"admin"` for UserName —
   the JS encrypts the *base64 string's UTF-8 bytes*. Output is a hex
   string, URL-quoted.
3. `POST /cgi/login?UserName=<hex>&Passwd=<hex>&Action=1&LoginStatus=0` →
   `$.ret=0` + `JSESSIONID` cookie.
4. `GET /` → scrape `var token="<32 hex>"` — sent as `TokenID` header on
   every subsequent request. Token rotates per page load/session.

## Data model (`POST /cgi?<types>`)

Requests are queued like the UI's `$.act`/`$.exe`:

- URL: `/cgi?` + type codes joined by `&` (GET=1, SET=2, ADD=3, DEL=4,
  GL=5 get-list, GS=6 get-stack-list, OP=7, CGI=8).
- Body (Content-Type `text/plain`), one block per request:
  `[<OID>#<stack>#<pStack>]<index>,<attrLineCount>\r\n<attr lines>`
  - OID names from `/js/oid_str.js` (e.g. `LAN_HOST_CFG`, `LAN_WLAN`,
    `WAN_IP_CONN`, `IGD_DEV_INFO`).
  - stack/pStack are instance paths like `1,0,0,0,0,0`; zeros = root.
  - GET/GL attrs = names to fetch (one per line); SET attrs = `key=value`.
  - GL returns instances; each response block header `[<stack>]<reqIndex>`
    gives the instance stack to use as pStack for child GS/GET calls.
- Response: `[<stack>]<idx>` blocks followed by `key=value` lines;
  `[error]9003` = bad object/attr (one bad request can truncate the batch —
  issue risky requests separately); `[error]0` is the normal terminator.

Working recipe lives in session scripts; minimal example queries:
`GL L2_BRIDGING_ENTRY` (bridge stacks), `GL WAN_COMMON_INTF_CFG` (WAN
instances), `GL LAN_WLAN` (radio stacks), `GS LAN_WLAN_MSSIDENTRY` /
`GS LAN_WLAN_ASSOC_DEV` (VAPs / stations), `GET IGD_DEV_INFO` at stack
`0,0,0,0,0,0` (model/fw/uptime), `GET TIME` (clock — NTP was never
configured, clock sat at 2016 until fixed manually).

## Gotchas

- JS/CSS 403 without session cookie + `Referer: /`.
- `GET` on some singletons needs the instance stack from a parent GL, not
  root — `9003` otherwise.
- Management session is single-client-ish: `/cgi/getBusy` shows
  `isLogined`; a second login may force-logout the first.
- Web UI pages live under `/main/<page>.htm` (menu at `/frame/menu.htm`);
  they encode the exact `$.act` calls per page — fetch the page source to
  learn object/attr names rather than guessing.
