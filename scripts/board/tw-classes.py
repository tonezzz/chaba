#!/usr/bin/env python3
"""Tailwind-candidate extractor + staleness check for the board page.

The board ships a PRECOMPILED Tailwind utilities stylesheet
(scripts/board/tw.board.css, built by scripts/board/build-board-tw.sh)
instead of the cdn.tailwindcss.com runtime compiler — the runtime
observer re-scanned the DOM after every board render and re-injected
its generated <style>, which was the whole-column flash.

All board markup (HTML + JS templates) lives in string literals inside
scripts/render-board2.py, so this module extracts every token that
could be a Tailwind utility from those literals and maintains a
manifest (tw.board.classes.txt). The manifest intentionally
over-approximates: any literal change that adds a utility-shaped token
forces a rebuild, while custom (non-Tailwind) classes are filtered out
by shape. Bare utilities with no '-' or ':' (flex, hidden, truncate,
rounded, ...) are kept via BARE_UTILS.

Usage:
  tw-classes.py write   # (re)generate tw.board.classes.txt
  tw-classes.py check   # exit 1 if the manifest is stale
"""

import io
import re
import sys
import tokenize
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "render-board2.py"
MANIFEST = HERE / "tw.board.classes.txt"

# Bare Tailwind utilities (no '-' or variant prefix). Generous on
# purpose: a false candidate only forces an early rebuild, never a
# missed one.
BARE_UTILS = {
    "absolute", "animate-bounce", "animate-none", "animate-ping",
    "animate-pulse", "animate-spin", "antialiased", "backdrop-blur",
    "backdrop-brightness-0", "block", "blur", "border", "border-dashed",
    "border-dotted", "border-double", "border-hidden", "border-none",
    "border-solid", "bottom-0", "capitalize", "collapse", "container",
    "contents", "decoration-clone", "decoration-slice", "diagonal-fractions",
    "fixed", "flex", "flow-root", "font-bold", "font-black", "font-extrabold",
    "font-light", "font-medium", "font-normal", "font-semibold", "font-thin",
    "grayscale", "grid", "hidden", "inset-0", "inline", "inline-block",
    "inline-flex", "inline-grid", "inline-table", "invert", "italic",
    "left-0", "line-through", "lining-nums", "list-item", "lowercase",
    "not-italic", "no-underline", "normal-case", "normal-nums",
    "object-contain", "object-cover", "object-fill", "object-none",
    "object-scale-down", "opacity-0", "order-first", "order-last",
    "order-none", "overline", "overflow-auto", "overflow-hidden",
    "overflow-scroll", "overflow-visible", "overscroll-auto",
    "overscroll-contain", "overscroll-none", "place-content-center",
    "place-items-center", "pointer-events-auto", "pointer-events-none",
    "proportional-nums", "relative", "resize", "resize-none", "resize-x",
    "resize-y", "right-0", "rounded", "rounded-full", "rounded-lg",
    "rounded-md", "rounded-none", "rounded-sm", "rounded-xl",
    "scroll-auto", "scroll-smooth", "select-all", "select-auto",
    "select-none", "select-text", "sepia", "shadow", "shadow-lg",
    "shadow-md", "shadow-sm", "shadow-xl", "shrink", "slashed-zero",
    "sr-only", "stacked-fractions", "static", "sticky", "subpixel-antialiased",
    "tabular-nums", "text-center", "text-ellipsis", "text-end",
    "text-justify", "text-left", "text-right", "text-start",
    "top-0", "transform", "transform-cpu", "transform-gpu",
    "transition", "transition-all", "transition-colors",
    "transition-opacity", "transition-shadow", "transition-transform",
    "truncate", "underline", "uppercase", "visible", "whitespace-normal",
    "whitespace-nowrap", "whitespace-pre", "whitespace-pre-line",
    "whitespace-pre-wrap", "z-0", "z-10", "z-20", "z-30", "z-40", "z-50",
    "z-auto",
}

# A token is a Tailwind candidate when it contains a utility/variant
# separator char, or is a known bare utility.
SHAPE_RE = re.compile(r"[-:/%#()\[\]]")
TOKEN_RE = re.compile(r"[A-Za-z0-9_]+(?:[-:/%#()\[\].][A-Za-z0-9_.-]*)*")


def string_literals(path: Path) -> list[str]:
    """All string-literal text in the python source (quotes stripped
    where easy; raw token text is fine for candidate extraction)."""
    out = []
    with open(path, "rb") as fh:
        for tok in tokenize.tokenize(fh.readline):
            if tok.type == tokenize.STRING:
                out.append(tok.string)
    return out


def candidates(path: Path = SRC) -> set[str]:
    found = set()
    for lit in string_literals(path):
        for m in TOKEN_RE.finditer(lit):
            tok = m.group(0)
            if SHAPE_RE.search(tok) or tok in BARE_UTILS:
                found.add(tok)
    return found


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    cands = candidates()
    if mode == "write":
        MANIFEST.write_text("\n".join(sorted(cands)) + "\n")
        print(f"wrote {MANIFEST.name}: {len(cands)} candidates")
        return 0
    if not MANIFEST.exists():
        print(f"missing {MANIFEST.name} — run scripts/board/build-board-tw.sh",
              file=sys.stderr)
        return 1
    recorded = set(MANIFEST.read_text().split())
    if cands != recorded:
        added = sorted(cands - recorded)
        removed = sorted(recorded - cands)
        print("tw.board.classes.txt is stale — run "
              "scripts/board/build-board-tw.sh", file=sys.stderr)
        if added:
            print(f"  new candidates: {', '.join(added[:20])}",
                  file=sys.stderr)
        if removed:
            print(f"  gone candidates: {', '.join(removed[:20])}",
                  file=sys.stderr)
        return 1
    print(f"tw manifest fresh ({len(cands)} candidates)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
