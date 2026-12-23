#!/usr/bin/env bash
# desktop-standard.sh — standard desktop prefs for Chaba hosts (idempotent).
#   1. Input sources: US + Thai xkb layouts (Super+Space switches — the
#      platform default on both desktops below).
#      - GNOME: org.gnome.desktop.input-sources (Super+Space is GNOME default)
#      - XFCE:  xfconf channel keyboard-layout, XkbOptions/Group
#               grp:win_space_toggle (= Win+Space = Super+Space; applied by
#               xfsettingsd at session start — tony-macbook CRD session,
#               card fix 2026-12-07)
#   2. Power profile: balanced (lesson 2026-10-19 — power-saver silently caps
#      the CPU at ~900MHz even though scaling_max still reads full speed).
#      (ported back from the deployed ~/.local/bin copy 2026-12-07 — repo
#      had drifted behind the installed script)
# Extend this file as the "standard desktop" grows; new-host-onboarding.md
# calls it in step 1. User-level only, no sudo.
set -euo pipefail

cur=$(gsettings get org.gnome.desktop.input-sources sources 2>/dev/null || true)
if [ -z "$cur" ]; then
    echo "input-sources: no GNOME schema (not a GNOME host?) — skipped"
else
    case "$cur" in
        *"'th'"*) echo "input-sources: th already present ($cur)" ;;
        "[("*)   # non-empty list — append th, preserve any custom layouts
                 gsettings set org.gnome.desktop.input-sources sources \
                     "${cur%]}, ('xkb', 'th')]"
                 echo "input-sources: $cur -> ${cur%]}, ('xkb', 'th')]" ;;
        *)       gsettings set org.gnome.desktop.input-sources sources \
                     "[('xkb', 'us'), ('xkb', 'th')]"
                 echo "input-sources: set to [us, th]" ;;
    esac
fi

# XFCE equivalent — xfsettingsd applies the keyboard-layout xfconf channel
# (XkbModel/XkbLayout/XkbVariant/XkbOptions/Group) at session start. Same
# standard: layouts us,th with Win+Space (Super+Space) as the group toggle.
if command -v xfconf-query >/dev/null 2>&1 \
    && pgrep -u "$(id -u)" -x xfsettingsd >/dev/null 2>&1; then
    xf_set() { # prop value — set only when different (idempotent)
        local got
        got=$(xfconf-query -c keyboard-layout -p "$1" 2>/dev/null || true)
        if [ "$got" != "$2" ]; then
            xfconf-query -c keyboard-layout -p "$1" -n -t string -s "$2"
            echo "keyboard-layout:$1 -> $2"
        fi
    }
    xf_set /Default/XkbModel pc105
    xf_set /Default/XkbLayout us,th
    xf_set /Default/XkbVariant ""
    xf_set /Default/XkbOptions/Group grp:win_space_toggle
    echo "keyboard-layout: us,th + grp:win_space_toggle ensured (applies at next xfsettingsd start)"
fi

if command -v powerprofilesctl >/dev/null 2>&1; then
    pp=$(powerprofilesctl get 2>/dev/null || true)
    if [ "$pp" = "balanced" ]; then
        echo "power-profile: already balanced"
    elif [ -n "$pp" ]; then
        powerprofilesctl set balanced && echo "power-profile: $pp -> balanced"
    else
        echo "power-profile: unreadable — skipped"
    fi
else
    echo "power-profile: powerprofilesctl not present — skipped"
fi
