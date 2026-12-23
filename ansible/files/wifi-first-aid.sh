#!/usr/bin/env bash
# wifi-first-aid.sh — recover tony-macbook Wi-Fi (BCM43602 / brcmfmac).
# Launched from the Desktop "WiFi First-Aid" icon via pkexec (runs as root).
# Fixes the known failure: brcmfmac msgbuf commonring exhaustion ->
# "Failed to reserve space in commonring" / scan error -12, zero SSIDs.
set -u
LOG=/tmp/wifi-first-aid.log
exec > >(tee -a "$LOG") 2>&1

notify() { notify-send -u critical -a "WiFi First-Aid" "WiFi First-Aid" "$1" 2>/dev/null || true; }
say() { echo "[$(date '+%F %T')] $*"; }

say "=== WiFi First-Aid start ==="

# 1. The commonring -12 bug needs intel_iommu=off on the kernel cmdline.
if grep -qw intel_iommu=off /proc/cmdline; then
  say "cmdline OK (intel_iommu=off present)"
else
  say "WARN: intel_iommu=off missing from /proc/cmdline —"
  say "      run: sudo sed -i 's/\"$/ intel_iommu=off pci=noaer\"/' /etc/default/grub && sudo update-grub && reboot"
fi

# 2. Reload the driver to clear a wedged firmware command ring.
lsmod | grep -q '^brcmfmac' || modprobe brcmfmac
nmcli radio wifi on 2>/dev/null || true
say "reloading brcmfmac..."
modprobe -r brcmfmac_wcc brcmfmac 2>/dev/null || true
sleep 2
modprobe brcmfmac
sleep 6
nmcli device set wlp3s0 managed yes 2>/dev/null || true

# 3. Scan and connect (5 GHz preferred, 2.4 GHz fallback).
nmcli device wifi rescan 2>/dev/null || true
sleep 4
connected=no
for ssid in TONY-WIFI_5G TONY-WIFI_2.4G; do
  if nmcli connection up "$ssid" 2>/dev/null; then
    connected=yes
    say "connected: $ssid"
    break
  fi
done

# 4. Report.
ip -brief addr show wlp3s0 2>/dev/null || true
iw dev wlp3s0 link 2>/dev/null | head -6 || true

if [ "$connected" = yes ]; then
  notify "Wi-Fi restored — details in $LOG"
else
  notify "FAILED to connect — see $LOG (a reboot may be needed)"
fi
say "=== done ==="
