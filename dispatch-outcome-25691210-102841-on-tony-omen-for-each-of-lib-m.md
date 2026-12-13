# Dispatch outcome — tony-omen-dead-kernel-modules-dir-cruft

Card: `tony-omen-dead-kernel-modules-dir-cruft`
Dispatch: 25691210-102841-on-tony-omen-for-each-of-lib-m
Host mutated: tony-omen (from tony-dell over tailscale ssh + ansible become)

## What was found

The card's precondition check (`dpkg-query -W | grep <kver>`) was technically
met but for the wrong reason: all nine kvers (7.0.0-27,28,29,30,31,34,38,42,43)
still had `linux-image-*`, `linux-modules-*`, and `linux-main-modules-zfs-*`
entries — but every one was in **rc state** (config-files only; payload files
long removed by earlier autoremove). A sibling dispatch the same morning
(`2026-12-10-omen-nvidia-rc-purge.yml`) had already purged the matching
`linux-modules-nvidia-595-open` rc stubs for the same kver set.

`/boot` contained only 7.0.0-44 (running) and 7.0.0-48 (pending reboot).
`/usr/lib/modules` (= `/lib/modules`, merged-/usr same inode) held the nine
orphaned dirs, ~67M total.

## What was done

1. Verified rc-state (not installed) for every kver's packages.
2. `ansible tony-omen -m file -a "path=/usr/lib/modules/7.0.0-<kv>-generic
   state=absent"` for all nine kvers — all changed=true.
3. `dpkg --purge` of all 29 rc-state linux-* packages covering those kvers
   (image/modules/zfs x9, v4l2loopback x2, plus stray zfs-7.0.0-14 stub) —
   removes the conffile remnants so `dpkg-query -W | grep <kver>` is now
   truly empty.
4. No `depmod -a` — no live kernel dir touched.

## Verification

- `/usr/lib/modules`: only `7.0.0-44-generic`, `7.0.0-48-generic`, `kernel`.
- `dpkg-query -W | grep` for all nine kvers: zero output.
- `dpkg -l`: zero rc-state linux-* packages; `dpkg --audit`: clean.
- `nvidia-smi`: GTX 1650, driver 595.112.07, unaffected.
- `uname -r`: 7.0.0-44-generic (unchanged); pending reboot to 7.0.0-48 is
  pre-existing and unrelated.

## Deliverables

- Job record: `docs/ssot/jobs/infrastructure/2026-12-10-omen-dead-kernel-modules-cruft.yml`
- Card comms posted (progress + final).

## How to verify

```
ssh tony-omen 'ls /usr/lib/modules/; dpkg -l | awk "/^rc/ && /linux-/";
  dpkg --audit; nvidia-smi --query-gpu=name,driver_version --format=csv,noheader'
```

lessons:
- `dpkg-query -W | grep <pkg>` matches rc-state remnants — use `dpkg -l`
  status column or `db:Status-Status` before calling a package "installed".
- tony-omen sudo is password-required; ansible become from tony-dell via
  host vault works for ad-hoc one-shot file/purge tasks.
