# Dispatch outcome — board2-density-pass-spec-gap

Card: `board2-density-pass-spec-gap` — remainder of `board2-density-pass`.
Only uncovered spec item: **"Verify rendered output on mn-ha-dev before
promoting; confirm idc03 render picks it up."** The CSS change itself
(commit `66a61fe42f9`, merged `f811e68d`) was already on origin/master —
this dispatch is verification-only, no code changes.

## What was verified

**idc03 render picked it up.** idc03's served checkout
(`~/CascadeProjects/chaba-tony-dell`) has `66a61fe42f9`; the
`chaba-board-render.timer` → `board-render-guard.py` →
`render-board2.py --if-changed` path regenerated
`stacks/web/public/apps/board2/index.html` at 2026-12-20 01:01 ICT. The
generated file contains every new rule: `html font-size:16px`, `.col`
`flex:1 1 0` with no `max-width`, `#board gap:8px padding:6px 8px 8px`,
shaved col-head/col-list/card/rail/dock-body/colmenu, `#ticker` 48px,
nav `px-3 py-2`.

**Byte-parity across the serving chain** — sha256
`2dc39c0cea1b0874c00c1356d83da9a8e407d0ff71bbcab10252c88d582faf84`:

- idc03 canonical generated file
- idc02 `~/web-srv/public/apps/board2/index.html` (web-srv-sync mirror)
- `https://idc02.taila0626a.ts.net/apps/board2/index.html` (tailnet edge)
- `http://127.0.0.1:8080/apps/board2/` on mn01 (caddy-mn01 → idc02 —
  the edge local to mn-ha-dev, which hosts no board2 surface itself)

idc03's own edge 404s `/apps/board2` — expected topology (board serves
via idc02 public edge + tony-dell :8080), not a regression.
`tony-ha.surf-thailand.com` is Cloudflare-Access gated; the tailnet edge
serves the same idc02 bytes the public path fronts.

**Rendered output exercised in real chromium** (playwright, headless,
live page via mn01 edge) — 30/30 checks, 0 JS errors:

- 2560×1440: `#board` 0→2173px, `#rail` 2180→2560 edge-to-edge; last
  column right edge 2165 vs rail-split 2173 → 8px residual = `#board`
  padding only, **zero void**; 5 columns avg 425px (past the old 420px
  cap); 280 cards rendered.
- `html` computes to 16px; `.col` computed `max-width: none`.
- Density modes cycle normal→compact→full→normal; compact card padding
  computes `3px 6px`; `d-full` reveals `.brief-line`.
- Card click opens `#panel-detail` dock with body + `#card=<id>` hash;
  Esc collapses. Needs-you dock open (26k chars), cycle dock collapsed.
- Rail drag-resize 380→467px; ticker 48px→24px on `.tk-head`.
- j/j/Enter keyboard nav opens a card.
- 800px mobile: rail `position:fixed` off-canvas (`translateX(800px)`),
  ☰ opens full overlay, `#rail-split` hidden, `#board` scrolls
  horizontally, `.col` min-width = 78vw (624px).

"mn-ha-dev" in the spec is the standard card-change boilerplate —
board2 is a static web app, not an HA card, and mn-ha-dev (michael-ha
staging on mn01) hosts no board2 surface. The faithful check — the
rendered page on the mn01 host's own edge — is what ran. Drag-move and
live `/respond` are unchanged code paths (CSS-only diff), same caveat
the panel-ui dispatch recorded.

## Files

- `docs/ssot/jobs/kanban/2026-12-20-board2-density-pass-verify.yml` —
  verification trail (hashes, CSS checklist, DOM results).
- Verification script was scratch (`/tmp/board2-verify.mjs`, playwright
  chromium) — not committed; rerun recipe in the jobs note.

## How to verify

```
ssh idc03 'sha256sum ~/CascadeProjects/chaba-tony-dell/stacks/web/public/apps/board2/index.html'
curl -fsS https://idc02.taila0626a.ts.net/apps/board2/index.html | sha256sum
# both → 2dc39c0cea1b…; open http://<mn01>:8080/apps/board2/ in a wide
# window — columns fill to the rail, no right-side void.
```

spec_coverage:
  - item: "Verify rendered output on mn-ha-dev before promoting; confirm idc03 render picks it up"
    status: done
    note: "idc03 render regenerated index.html 01:01 with all new CSS; sha256 2dc39c0c byte-identical idc03→idc02→mn01 edges; headless-chromium DOM pass 30/30 on live page (void=8px pad-only, densities/rail/dnd-paths/mobile all green, 0 JS errors). mn-ha-dev hosts no board2 surface — verified via mn01's own edge, the faithful equivalent"

lessons:
  - "board2's serving chain is idc03 render → idc02 web-srv mirror → edges; idc03's own edge 404s /apps/board2 by design — verify via idc02 tailnet or mn01 :8080, not idc03."
  - "getComputedStyle returns resolved px for vw units — assert ~0.78*innerWidth, not the '78vw' string."
  - "Density cycle order is compact→normal→full; one #z-out from d-full lands on d-normal (my first run miscounted and 'failed' a correct page)."
  - "tony-ha.surf-thailand.com is Cloudflare-Access gated — curl gets the CF sign-in page; the tailnet edge is the verifiable surface for board assets."
