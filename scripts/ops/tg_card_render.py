#!/usr/bin/env python3
"""tg_card_render — HTML template -> PNG via headless Chrome.

Card specs live in docs/kb/tg-card-catalog.md; templates in
scripts/ops/tg-cards/*.html. Variables substitute as {{name}} —
html-escaped — except names ending in _html which insert raw markup
(caller-built SVG/rows). Render: google-chrome --headless=new
--screenshot --force-device-scale-factor=2 (retina-crisp on phones).

Formats: portrait 1080x1350 (4:5, default), landscape 1200x630 (1.91:1),
story 1080x1920 (9:16). PNG target <1MB — chrome output is typically
100-400KB for flat card designs.

CLI:
  tg_card_render.py <template> --data vars.json [--format portrait]
                    [--out card.png]
  tg_card_render.py --list

Library:
  from tg_card_render import render_card, trendlines_vars
  png = render_card("trendlines", trendlines_vars(...), out=path)
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_here = Path(__file__).resolve().parent
REPO = _here.parents[1] if _here.parent.name == "ops" else _here.parent
TPL_DIR = _here / "tg-cards"
CHROME = "/usr/bin/google-chrome"

FORMATS = {
    "portrait": (1080, 1350),
    "landscape": (1200, 630),
    "story": (1080, 1920),
    "square": (1080, 1080),
}
SCALE = "2"
_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def _substitute(tpl: str, variables: dict) -> str:
    def rep(m):
        name = m.group(1)
        if name not in variables:
            return m.group(0)
        val = variables[name]
        if name.endswith("_html"):
            return str(val)
        return html.escape(str(val))
    return _VAR_RE.sub(rep, tpl)


def render_card(template: str, variables: dict, fmt: str = "portrait",
                out: Path | str | None = None) -> Path:
    """Render template (name w/o .html, or path) to PNG; returns path."""
    tpl_path = (Path(template) if template.endswith(".html")
                else TPL_DIR / f"{template}.html")
    if not tpl_path.exists():
        raise FileNotFoundError(f"template {tpl_path}")
    w, h = FORMATS[fmt]
    body = _substitute(tpl_path.read_text(encoding="utf-8"), variables)
    out_path = Path(out) if out else Path(tempfile.mkstemp(
        prefix="tg-card-", suffix=".png")[1])
    with tempfile.NamedTemporaryFile(
            "w", suffix=".html", delete=False, encoding="utf-8") as fh:
        fh.write(body)
        html_path = fh.name
    try:
        subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu",
             "--hide-scrollbars", "--no-sandbox",
             f"--force-device-scale-factor={SCALE}",
             f"--window-size={w},{h}",
             f"--screenshot={out_path}",
             Path(html_path).as_uri()],
            check=True, capture_output=True, timeout=30)
    finally:
        Path(html_path).unlink(missing_ok=True)
    if not out_path.exists() or out_path.stat().st_size < 500:
        raise RuntimeError(f"chrome render failed: {out_path}")
    return out_path


# --- trendlines card (catalog T1b) ---------------------------------------

def _spark_svg(closes: list[float], entry: float | None,
               exit_: float | None, w: int = 920, h: int = 90) -> str:
    """Sparkline SVG: price polyline + dashed entry/exit channel lines.
    Y-domain spans min/max of closes and triggers so bands stay visible."""
    pts = [c for c in closes if c is not None]
    if not pts:
        return ""
    levels = list(pts)
    for lv in (entry, exit_):
        if lv:
            levels.append(lv)
    lo, hi = min(levels), max(levels)
    if hi <= lo:
        hi = lo * 1.001
    pad = (hi - lo) * 0.08
    lo, hi = lo - pad, hi + pad

    def y(v):
        return h - (v - lo) / (hi - lo) * h

    n = len(closes)
    step = w / max(n - 1, 1)
    coords = " ".join(f"{i * step:.1f},{y(c):.1f}"
                      for i, c in enumerate(closes) if c is not None)
    parts = [f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
             f'preserveAspectRatio="none" style="display:block">',
             '<rect width="100%" height="100%" fill="#0f172a"/>']
    for lv, color, dash in ((entry, "#4ade80", "6 4"),
                            (exit_, "#f87171", "3 4")):
        if lv:
            parts.append(
                f'<line x1="0" y1="{y(lv):.1f}" x2="{w}" y2="{y(lv):.1f}" '
                f'stroke="{color}" stroke-width="1.5" stroke-dasharray="{dash}" '
                f'opacity="0.8"/>')
    parts.append(f'<polyline points="{coords}" fill="none" '
                 f'stroke="#e2e8f0" stroke-width="2" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
    # latest close dot
    last_c = closes[-1]
    parts.append(f'<circle cx="{(n - 1) * step:.1f}" cy="{y(last_c):.1f}" '
                 f'r="4" fill="#38bdf8"/>')
    parts.append("</svg>")
    return "".join(parts)


def trendlines_vars(signal: dict, closes_by_leg: dict | None = None,
                    day: str = "", journal_url: str = "") -> dict:
    """donchian_index_signal() output -> template variables for
    tg-cards/trendlines.html. closes_by_leg: {leg: [last ~30 closes]}
    for the sparkline; falls back to flat line at close."""
    order = ["idx-set50", "idx-set100", "idx-mai"]
    labels = {"idx-set50": "SET50", "idx-set100": "SET100",
              "idx-mai": "MAI"}
    rows = []
    counts = {"flat": 0, "long": 0, "error": 0}
    for leg in order:
        s = signal.get(leg) or {}
        state = s.get("state") or "error"
        counts[state if state in counts else "error"] += 1
        px = s.get("close")
        entry, exit_ = s.get("entry_trigger"), s.get("exit_trigger")
        dist_e = (px / entry - 1) if px and entry else None
        dist_x = (px / exit_ - 1) if px and exit_ else None
        closes = (closes_by_leg or {}).get(leg) or (
            [px] * 2 if px else [])
        spark = _spark_svg(closes, entry, exit_)
        thin = " thin" if dist_x is not None and abs(dist_x) < 0.02 else ""
        rows.append(f"""
<div class="book">
  <div class="book-head">
    <span class="sym">{labels[leg]}</span>
    <span class="px">{px:,.1f}</span>
    <span class="state {state}">{state.upper()}</span>
  </div>
  <div class="spark">{spark}</div>
  <div class="chan">
    <span class="entry">entry {entry:,.1f} <b>{dist_e*100:+.1f}%</b></span>
    <span class="exit{thin}">exit {exit_:,.1f} <b>{dist_x*100:+.1f}%</b>{" ⚠" if thin else ""}</span>
  </div>
</div>""")
    summary = (f"{counts['flat']} flat · {counts['long']} long · "
               f"{counts['error']} no-data")
    return {
        "title": "TRENDLINES",
        "date": day,
        "summary": summary,
        "rows_html": "".join(rows),
        "rule_line": "120-day Donchian · daily close · flat = stay out",
        "journal_url": journal_url,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("template", nargs="?")
    ap.add_argument("--data", help="JSON file of template variables")
    ap.add_argument("--format", default="portrait", choices=FORMATS)
    ap.add_argument("--out", help="output PNG path")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for p in sorted(TPL_DIR.glob("*.html")):
            print(p.stem)
        return 0
    if not a.template:
        ap.error("template required")
    variables = json.loads(Path(a.data).read_text()) if a.data else {}
    out = render_card(a.template, variables, fmt=a.format, out=a.out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
