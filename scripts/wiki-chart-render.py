#!/usr/bin/env python3
"""wiki-chart-render — CSV/JSON -> SVG chart -> wiki File: upload.

Card wiki-rich-docs-standard-charts-media (TIER 1): the chart pipeline
for the wiki rich-docs standard (docs/kb/wiki-panel-ui-standard.md).
Renders bar/hbar/line/pie charts as dependency-free SVG (no matplotlib
needed — the output is an ordinary vector file MediaWiki stores in
File:), then optionally uploads through board-api's /wiki/upload door
so the file is a registered wiki page, not an FTP hotlink.

Usage:
  # single series from CSV
  python3 scripts/wiki-chart-render.py --csv peaks.csv \
      --x series --y share_pct --format bar \
      --title "Top periodogram peak share (% of return variance)" \
      --name Chart-Spectral-Top-Peak-Share --upload

  # multi-series JSON {"labels": [...], "series": {"name": [v, ...]}}
  python3 scripts/wiki-chart-render.py --json chart.json \
      --format line --out /tmp/chart.svg

  # pie (single series only)
  python3 scripts/wiki-chart-render.py --csv parts.csv --x part --y pct \
      --format pie --name Chart-Portfolio-Mix --upload

--upload POSTs {filename, content_b64, description, summary, from}
to $BOARD_API_URL/wiki/upload (default
https://idc03.taila0626a.ts.net:10000) and prints the File: title plus
the [[File:...]] wikitext snippet to paste into a page.
"""

import argparse
import base64
import csv
import json
import math
import os
import sys
import urllib.request

BOARD_API = os.environ.get(
    "BOARD_API_URL", "https://idc03.taila0626a.ts.net:10000").rstrip("/")

W, H = 760, 420
M = {"l": 70, "r": 30, "t": 46, "b": 70}
PALETTE = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444",
           "#8b5cf6", "#14b8a6", "#f97316", "#64748b", "#ec4899"]


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _nice_ticks(lo: float, hi: float, n: int = 5):
    if hi <= lo:
        hi = lo + 1.0
    step = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(step)) if step > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if step <= m * mag:
            step = m * mag
            break
    lo = math.floor(lo / step) * step
    hi = math.ceil(hi / step) * step
    ticks = []
    v = lo
    while v <= hi + step / 2:
        ticks.append(round(v, 10))
        v += step
    return ticks


def _chart_frame(title, xlabel, ylabel, labels):
    """Common svg open + title + plot-area metrics."""
    pw = W - M["l"] - M["r"]
    ph = H - M["t"] - M["b"]
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" '
        f'height="{H}" viewBox="0 0 {W} {H}" role="img">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{W/2}" y="26" text-anchor="middle" '
        f'font-family="sans-serif" font-size="17" font-weight="600" '
        f'fill="#0f172a">{_esc(title)}</text>',
    ]
    if xlabel:
        head.append(
            f'<text x="{M["l"] + pw/2}" y="{H-12}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="12" fill="#475569">'
            f'{_esc(xlabel)}</text>')
    return head, pw, ph


def _axis_labels(labels, pw):
    n = len(labels)
    out = []
    step = max(1, n // 12)
    for i, lab in enumerate(labels):
        if i % step and i != n - 1:
            continue
        x = M["l"] + pw * (i + 0.5) / n
        out.append(
            f'<text x="{x:.1f}" y="{H - M["b"] + 18}" '
            'text-anchor="end" font-family="sans-serif" font-size="11" '
            f'fill="#475569" transform="rotate(-35 {x:.1f} '
            f'{H - M["b"] + 18})">{_esc(lab)}</text>')
    return out


def render_bar(labels, series, title, xlabel, ylabel, horizontal=False):
    """series: {name: [values]} — grouped bars per label."""
    nser = len(series)
    names = list(series)
    vals = [v for s in series.values() for v in s]
    lo = min([0.0] + vals)
    hi = max(vals) if vals else 1.0
    ticks = _nice_ticks(lo, hi)
    tmin, tmax = ticks[0], ticks[-1]
    span = (tmax - tmin) or 1.0
    head, pw, ph = _chart_frame(title, xlabel, ylabel, labels)
    out = list(head)
    # y grid + ticks
    for t in ticks:
        y = M["t"] + ph * (1 - (t - tmin) / span)
        out.append(
            f'<line x1="{M["l"]}" y1="{y:.1f}" x2="{M["l"]+pw}" '
            f'y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        out.append(
            f'<text x="{M["l"]-8}" y="{y+4:.1f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="11" fill="#475569">'
            f'{_fmt(t)}</text>')
    out.append(
        f'<line x1="{M["l"]}" y1="{M["t"]}" x2="{M["l"]}" '
        f'y2="{M["t"]+ph}" stroke="#94a3b8"/>')
    out.append(
        f'<line x1="{M["l"]}" y1="{M["t"]+ph}" x2="{M["l"]+pw}" '
        f'y2="{M["t"]+ph}" stroke="#94a3b8"/>')
    n = len(labels)
    group_w = pw / max(n, 1)
    bar_w = min(0.8 * group_w / max(nser, 1), 40)
    for i, lab in enumerate(labels):
        gx = M["l"] + i * group_w + group_w / 2
        for j, name in enumerate(names):
            v = series[name][i] if i < len(series[name]) else 0
            h = ph * (v - tmin) / span
            x = gx - (nser * bar_w) / 2 + j * bar_w
            y = M["t"] + ph - h
            color = PALETTE[j % len(PALETTE)]
            out.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w-2:.1f}" '
                f'height="{max(h,0.5):.1f}" fill="{color}"/>')
    out.extend(_axis_labels(labels, pw))
    # legend when multi-series
    if nser > 1:
        lx = M["l"] + pw - nser * 130
        for j, name in enumerate(names):
            ly = M["t"] + 14 + j * 16
            out.append(
                f'<rect x="{lx}" y="{ly-9}" width="10" height="10" '
                f'fill="{PALETTE[j % len(PALETTE)]}"/>')
            out.append(
                f'<text x="{lx+14}" y="{ly}" font-family="sans-serif" '
                f'font-size="11" fill="#334155">{_esc(name)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def render_hbar(labels, series, title, xlabel, ylabel):
    """Single-series horizontal bars (labels on y axis)."""
    vals = list(series.values())[0] if series else []
    name = next(iter(series), "value")
    ticks = _nice_ticks(min([0.0] + vals), max(vals) if vals else 1.0)
    tmin, tmax = ticks[0], ticks[-1]
    span = (tmax - tmin) or 1.0
    n = len(labels)
    ph = H - M["t"] - M["b"]
    # widen left margin for label text
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" '
        f'height="{H}" viewBox="0 0 {W} {H}" role="img">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{W/2}" y="26" text-anchor="middle" '
        f'font-family="sans-serif" font-size="17" font-weight="600" '
        f'fill="#0f172a">{_esc(title)}</text>',
    ]
    if xlabel:
        head.append(
            f'<text x="{W/2}" y="{H-12}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="12" fill="#475569">'
            f'{_esc(xlabel)}</text>')
    out = list(head)
    pw = W - M["l"] - M["r"]
    row_h = ph / max(n, 1)
    bar_h = min(row_h * 0.7, 34)
    for t in ticks:
        x = M["l"] + pw * (t - tmin) / span
        out.append(
            f'<line x1="{x:.1f}" y1="{M["t"]}" x2="{x:.1f}" '
            f'y2="{M["t"]+ph}" stroke="#e2e8f0"/>')
        out.append(
            f'<text x="{x:.1f}" y="{M["t"]+ph+16}" text-anchor="middle" '
            f'font-family="sans-serif" font-size="11" fill="#475569">'
            f'{_fmt(t)}</text>')
    out.append(
        f'<line x1="{M["l"]}" y1="{M["t"]+ph}" x2="{M["l"]+pw}" '
        f'y2="{M["t"]+ph}" stroke="#94a3b8"/>')
    for i, lab in enumerate(labels):
        v = vals[i] if i < len(vals) else 0
        w = pw * (v - tmin) / span
        y = M["t"] + i * row_h + (row_h - bar_h) / 2
        out.append(
            f'<text x="{M["l"]-8}" y="{y+bar_h/2+4:.1f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="11" fill="#475569">'
            f'{_esc(lab)}</text>')
        out.append(
            f'<rect x="{M["l"]}" y="{y:.1f}" width="{max(w,0.5):.1f}" '
            f'height="{bar_h:.1f}" fill="{PALETTE[0]}"/>')
        out.append(
            f'<text x="{M["l"]+w+5:.1f}" y="{y+bar_h/2+4:.1f}" '
            f'font-family="sans-serif" font-size="11" fill="#334155">'
            f'{_fmt(v)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def render_line(labels, series, title, xlabel, ylabel):
    head, pw, ph = _chart_frame(title, xlabel, ylabel, labels)
    vals = [v for s in series.values() for v in s]
    ticks = _nice_ticks(min([0.0] + vals), max(vals) if vals else 1.0)
    tmin, tmax = ticks[0], ticks[-1]
    span = (tmax - tmin) or 1.0
    out = list(head)
    for t in ticks:
        y = M["t"] + ph * (1 - (t - tmin) / span)
        out.append(
            f'<line x1="{M["l"]}" y1="{y:.1f}" x2="{M["l"]+pw}" '
            f'y2="{y:.1f}" stroke="#e2e8f0"/>')
        out.append(
            f'<text x="{M["l"]-8}" y="{y+4:.1f}" text-anchor="end" '
            f'font-family="sans-serif" font-size="11" fill="#475569">'
            f'{_fmt(t)}</text>')
    out.append(
        f'<line x1="{M["l"]}" y1="{M["t"]+ph}" x2="{M["l"]+pw}" '
        f'y2="{M["t"]+ph}" stroke="#94a3b8"/>')
    n = len(labels)
    for j, (name, vals_s) in enumerate(series.items()):
        pts = []
        for i, v in enumerate(vals_s):
            x = M["l"] + pw * (i + 0.5) / max(n, 1)
            y = M["t"] + ph * (1 - (v - tmin) / span)
            pts.append(f"{x:.1f},{y:.1f}")
        color = PALETTE[j % len(PALETTE)]
        out.append(
            f'<polyline points="{" ".join(pts)}" fill="none" '
            f'stroke="{color}" stroke-width="2"/>')
        for p in pts:
            x, y = p.split(",")
            out.append(
                f'<circle cx="{x}" cy="{y}" r="2.5" fill="{color}"/>')
    out.extend(_axis_labels(labels, pw))
    if len(series) > 1:
        lx = M["l"] + pw - len(series) * 130
        for j, name in enumerate(series):
            ly = M["t"] + 14 + j * 16
            out.append(
                f'<rect x="{lx}" y="{ly-9}" width="10" height="10" '
                f'fill="{PALETTE[j % len(PALETTE)]}"/>')
            out.append(
                f'<text x="{lx+14}" y="{ly}" font-family="sans-serif" '
                f'font-size="11" fill="#334155">{_esc(name)}</text>')
    out.append("</svg>")
    return "\n".join(out)


def render_pie(labels, values, title):
    total = sum(abs(v) for v in values) or 1.0
    cx, cy, r = W / 2 - 90, H / 2 + 6, 150
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" '
        f'height="{H}" viewBox="0 0 {W} {H}" role="img">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{W/2}" y="26" text-anchor="middle" '
        f'font-family="sans-serif" font-size="17" font-weight="600" '
        f'fill="#0f172a">{_esc(title)}</text>',
    ]
    a0 = -math.pi / 2
    for i, (lab, v) in enumerate(zip(labels, values)):
        frac = abs(v) / total
        a1 = a0 + frac * 2 * math.pi
        large = 1 if frac > 0.5 else 0
        x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        color = PALETTE[i % len(PALETTE)]
        out.append(
            f'<path d="M{cx},{cy} L{x0:.1f},{y0:.1f} '
            f'A{r},{r} 0 {large} 1 {x1:.1f},{y1:.1f} Z" '
            f'fill="{color}" stroke="#ffffff" stroke-width="2"/>')
        # legend
        ly = 70 + i * 20
        out.append(
            f'<rect x="{cx+r+40}" y="{ly-11}" width="11" height="11" '
            f'fill="{color}"/>')
        out.append(
            f'<text x="{cx+r+56}" y="{ly}" font-family="sans-serif" '
            f'font-size="12" fill="#334155">{_esc(lab)} — '
            f'{_fmt(v)} ({frac*100:.1f}%)</text>')
        a0 = a1
    out.append("</svg>")
    return "\n".join(out)


def _fmt(v) -> str:
    v = float(v)
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.3g}"


def load_data(args):
    """-> (labels, {series_name: [values]})"""
    if args.csv:
        rows = list(csv.DictReader(open(args.csv, newline="")))
        if not rows:
            raise SystemExit("csv is empty")
        labels = [r[args.x] for r in rows]
        if args.series:
            series = {}
            for r in rows:
                series.setdefault(r[args.series], []).append(
                    _num(r[args.y]))
            # pivot: each series needs values aligned to labels order
            order = {}
            for i, r in enumerate(rows):
                order.setdefault(r[args.series], []).append(i)
            aligned = {}
            for name, idxs in order.items():
                vals = [0.0] * len(rows)
                for i, r in zip(idxs, [rows[j] for j in idxs]):
                    vals[i] = _num(r[args.y])
                aligned[name] = vals
            return labels, aligned
        return labels, {"value": [_num(r[args.y]) for r in rows]}
    doc = json.load(open(args.json))
    if isinstance(doc, list):
        labels = [str(d.get("label", d.get("x", i)))
                  for i, d in enumerate(doc)]
        vals = [_num(d.get("value", d.get("y", 0))) for d in doc]
        return labels, {"value": vals}
    labels = [str(x) for x in doc["labels"]]
    if "series" in doc:
        s = doc["series"]
        if isinstance(s, dict):
            return labels, {k: [_num(v) for v in vs]
                            for k, vs in s.items()}
        return labels, {str(x.get("name", i)): [_num(v) for v in
                                              x["values"]]
                        for i, x in enumerate(s)}
    return labels, {"value": [_num(v) for v in doc["values"]]}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def upload(svg: str, name: str, description: str) -> dict:
    payload = {
        "filename": name,
        "content_b64": base64.b64encode(svg.encode()).decode(),
        "description": description,
        "summary": f"chart render {name}",
        "from": "devin",
    }
    req = urllib.request.Request(
        f"{BOARD_API}/wiki/upload",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"upload -> {e.code}: {e.read()[:300]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv")
    src.add_argument("--json")
    ap.add_argument("--x", default="label")
    ap.add_argument("--y", default="value")
    ap.add_argument("--series")
    ap.add_argument("--format", dest="fmt",
                    choices=["bar", "hbar", "line", "pie"],
                    default="bar")
    ap.add_argument("--title", default="Chart")
    ap.add_argument("--xlabel", default="")
    ap.add_argument("--ylabel", default="")
    ap.add_argument("--name", help="wiki File: basename (no ext)")
    ap.add_argument("--out", help="write SVG here (default stdout-name)")
    ap.add_argument("--upload", action="store_true",
                    help="POST to board-api /wiki/upload")
    ap.add_argument("--description", default="")
    args = ap.parse_args()

    labels, series = load_data(args)
    if args.fmt == "pie":
        if len(series) != 1:
            raise SystemExit("pie takes a single series")
        svg = render_pie(labels, series["value"], args.title)
    elif args.fmt == "hbar":
        if len(series) != 1:
            raise SystemExit("hbar takes a single series")
        svg = render_hbar(labels, series, args.title,
                          args.xlabel or args.ylabel, "")
    elif args.fmt == "line":
        svg = render_line(labels, series, args.title,
                          args.xlabel, args.ylabel)
    else:
        svg = render_bar(labels, series, args.title,
                         args.xlabel, args.ylabel)

    out = args.out or ""
    if not out and not args.upload:
        sys.stdout.write(svg + "\n")
        return
    if out:
        with open(out, "w") as f:
            f.write(svg + "\n")
        print(f"wrote {out} ({len(svg)} bytes)", file=sys.stderr)
    if args.upload:
        name = args.name or (
            os.path.splitext(os.path.basename(out))[0]
            if out else "chart")
        if not name.lower().endswith(".svg"):
            name += ".svg"
        r = upload(svg, name, args.description or args.title)
        print(json.dumps(r, indent=2))
        ft = r.get("file_title") or r.get("wiki_title")
        if ft:
            print(f"\n[[{ft}]]", file=sys.stderr)


if __name__ == "__main__":
    main()
