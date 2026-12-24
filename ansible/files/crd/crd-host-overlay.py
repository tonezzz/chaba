#!/usr/bin/env python3
"""crd-host-overlay — small always-on-top click-through hostname chip
for CRD virtual sessions (2026-12-23).

Why: xfdesktop is degenerate in CRD Xvfb sessions and xfwm4 compositing
swallows root-window backdrops — the only surface that reliably renders
in these sessions is a normal client window. So the per-host
distinction is a small window: undecorated, sticky, keep-above,
skip-taskbar, click-through, repositioned to the top-right corner when
the (dynamically resized) screen changes.

Colors match scripts/crd/make-host-wallpaper.py.
"""
import socket

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402
import cairo  # noqa: E402

HOST = socket.gethostname()

# color per host — same palette as the wallpaper generator
COLORS = {
    "tony-dell": (0.13, 0.22, 0.36),
    "mn01": (0.13, 0.36, 0.16),
    "tony-omen": (0.30, 0.14, 0.36),
    "tony-macbook": (0.42, 0.24, 0.13),
}
r, g, b = COLORS.get(HOST, (0.25, 0.25, 0.28))

win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
win.set_decorated(False)
win.set_keep_above(True)
win.stick()
win.set_skip_taskbar_hint(True)
win.set_skip_pager_hint(True)
# no type hint: xfwm4 relocates notification-type windows itself;
# a plain window honors keep-above + explicit positioning
win.set_accept_focus(False)
win.override_background_color(
    Gtk.StateFlags.NORMAL, Gdk.RGBA(r, g, b, 1.0))

label = Gtk.Label()
label.set_markup(
    f'<span font="Sans Bold 13" foreground="white"> {HOST} </span>')
win.add(label)
win.show_all()

def place():
    width = Gdk.Screen.get_default().get_width()
    req = win.get_preferred_size()[1]
    win.move(max(0, width - req.width - 12), 32)  # below the xfce top panel
    return True

def click_through():
    # empty input shape: pointer events fall through to windows below
    gdkwin = win.get_window()
    if gdkwin:
        gdkwin.input_shape_combine_region(cairo.Region(), 0, 0)

win.connect("realize", lambda w: GLib.idle_add(lambda: (place(), click_through(), False)[-1]))
Gdk.Screen.get_default().connect("size-changed", lambda *a: place())
GLib.timeout_add(5000, place)  # CRD resizes do not always fire size-changed
Gtk.main()
