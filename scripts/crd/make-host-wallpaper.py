#!/usr/bin/env python3
"""Generate a CRD host wallpaper PNG with the hostname rendered large.

Usage: make-host-wallpaper.py <hostname> <out.png> [width] [height]

The base color hue is derived from a hash of the hostname, so every
fleet host gets a stable, distinct backdrop. Used by
ansible/playbooks/crd-host-wallpaper.yml so that Chrome Remote Desktop
sessions (which all run the same fleet-default XFCE desktop) are
visually distinguishable at a glance.
"""
import colorsys
import hashlib
import sys

from PIL import Image, ImageDraw, ImageFont

def main() -> int:
    host, out = sys.argv[1], sys.argv[2]
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 1920
    h = int(sys.argv[4]) if len(sys.argv) > 4 else 1080

    # hand-picked well-separated hues for the known fleet (a raw hash
    # clusters several hosts in the same green range — verified
    # 2026-12-23); unknown hosts fall back to a hash hue.
    fixed = {
        "tony-dell": 0.58,     # blue
        "mn01": 0.35,          # green
        "tony-omen": 0.78,     # violet
        "tony-macbook": 0.07,  # amber/orange
    }
    if host in fixed:
        hue = fixed[host]
    else:
        digest = hashlib.sha256(host.encode()).digest()
        hue = digest[0] / 255.0
    # dark, saturated base; hue rotates per host
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55, 0.30)
    base = (int(r * 255), int(g * 255), int(b * 255))
    r2, g2, b2 = colorsys.hsv_to_rgb(hue, 0.65, 0.16)
    deep = (int(r2 * 255), int(g2 * 255), int(b2 * 255))

    img = Image.new("RGB", (w, h), base)
    draw = ImageDraw.Draw(img)
    # vertical gradient base -> deep
    for y in range(h):
        t = y / h
        row = tuple(int(base[i] + (deep[i] - base[i]) * t) for i in range(3))
        draw.line([(0, y), (w, y)], fill=row)

    # accent band along the bottom in a lighter shade of the same hue
    ar, ag, ab = colorsys.hsv_to_rgb(hue, 0.7, 0.55)
    accent = (int(ar * 255), int(ag * 255), int(ab * 255))
    band = max(10, h // 60)
    draw.rectangle([(0, h - band), (w, h)], fill=accent)

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    big = ImageFont.truetype(font_path, h // 7)
    small = ImageFont.truetype(font_path, h // 28)

    # hostname top-left with a soft shadow — the xfdesktop/Xvfb randr
    # quirk in CRD sessions can crop the visible desktop region to the
    # left part of the screen, so corner placement survives cropping
    text = host
    margin = w // 25
    x, y = margin, margin
    draw.text((x + 6, y + 6), text, font=big, fill=(0, 0, 0))
    draw.text((x, y), text, font=big, fill=(245, 245, 245))

    label = "chaba fleet - chrome remote desktop"
    draw.text((x + 4, y + h // 7 + h // 40), label, font=small,
              fill=(200, 200, 200))

    img.save(out, optimize=True)
    print(f"{out}: hue={hue:.3f} base={base}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
