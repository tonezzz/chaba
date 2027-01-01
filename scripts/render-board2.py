#!/usr/bin/env python3
"""Render the Planka-style kanban board view: same data as render-board.py,
different layout — Lab/Backlog/Doing/Review/Done as five side-by-side
columns (no tab navigation), zoom +/- cycling card density
compact|normal|full, drag-and-drop card moves via board-api /action
do=move, and a modal card detail overlay. Writes board2/index.html +
board2/cards.json. View layer only; all write actions go through the
same /apps/board-api/ endpoints.

Usage: render-board2.py [--if-changed]
"""
import hashlib
import importlib.util
import json
import shutil
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "docs/ssot/kanban/ssot.kanban.yml"
STATE = REPO / "docs/ssot/kanban/.render-state-board2"
# card attachments (board-api /attach) live in the repo under
# docs/ssot/kanban/attachments/<card-id>/ — outside the web container's
# /srv/public mount, so each render mirrors them into the app dir where
# Caddy's file_server exposes them as attachments/<card-id>/<file>
ATTACH_SRC = REPO / "docs/ssot/kanban/attachments"
# precompiled Tailwind utilities for the board page — copied into each
# app dir as tw.css (replaces the cdn.tailwindcss.com runtime compiler,
# whose post-render style re-injection caused the whole-column flash);
# rebuild via scripts/board/build-board-tw.sh after template edits
TW_CSS = REPO / "scripts/board/tw.board.css"
POLL_SECONDS = 4

# reuse the data pipeline from render-board.py (same dir, dash filename)
_spec = importlib.util.spec_from_file_location(
    "render_board", REPO / "scripts/render-board.py")
_rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rb)

esc = _rb.esc

# reuse the read-only close-candidate scorer (card
# triage-close-candidate-report / KNB-3613) — same regexes, no drift;
# OPS-3719 wires its verdicts into the detail panel's Safe-to-Close
# affordance. score() is pure — no board-cli/subprocess on this path.
_spec_tcc = importlib.util.spec_from_file_location(
    "triage_close_candidates",
    REPO / "scripts/board/triage_close_candidates.py")
_tcc = importlib.util.module_from_spec(_spec_tcc)
_spec_tcc.loader.exec_module(_tcc)

# minimum close-candidate score before the detail panel upgrades its
# close button to the assessment-gated 'safe-close' variant
CLOSE_MIN_SCORE = 4

# raw-string template — JS braces/escapes (\n, \s, \w) pass through
# unchanged; only __POLL_SECONDS__ is substituted
PAGE = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#1a1a2e">
  <title>Board</title>
  <style>
    html { font-size: 16px; }
    .bg-bg { background-color: #1a1a2e; }
    .bg-card { background-color: #16213e; }
    .badge { font-size:12px; padding:1px 5px; border-radius:4px; white-space:nowrap; }
    #live-dot.tick { animation:dotblip .8s ease-out; }
    @keyframes dotblip { 0%{transform:scale(1.8);} 100%{transform:scale(1);} }
    .col.doing-hot .col-count { animation:dpulse 1.6s infinite; }
    @keyframes dpulse { 0%{box-shadow:0 0 0 0 rgba(16,163,127,.55);} 70%{box-shadow:0 0 0 9px rgba(16,163,127,0);} 100%{box-shadow:0 0 0 0 rgba(16,163,127,0);} }
    .card.just-moved { animation:mvflash 1.8s ease-out; }
    @keyframes mvflash { 0%{background:#16457f;border-color:#38bdf8;} 100%{background:transparent;} }

    /* ---- Planka-style columns ---- */
    #board { flex:1; min-width:0; min-height:0; display:flex; gap:8px;
             padding:6px 8px 8px; overflow-x:auto; }
    .col { flex:1 1 0; min-width:230px; display:flex; flex-direction:column;
           background:#141c33; border:1px solid #232f52; border-radius:10px; min-height:0; }
    .col-head { display:flex; align-items:center; gap:6px; padding:6px 8px 4px;
                font-size:12px; font-weight:600; letter-spacing:.3px; color:#cbd5e1; }
    .col-count { margin-left:auto; font-size:10px; font-weight:600; background:#263356;
                 color:#93c5fd; border-radius:8px; padding:1px 7px; white-space:nowrap; }
    /* board3 health tints on the count chip */
    .col-count.warn { background:#4a3413; color:#fcd34d; }
    .col-count.bad  { background:#4a1d1d; color:#fca5a5; }
    .col-count-sub { font-size:9px; font-weight:500; color:#7d8db0; margin-left:6px;
                     white-space:nowrap; }
    /* board3 executor glyphs inside actChip */
    .ex { font-size:9px; padding:0 3px; border-radius:4px; margin-right:1px; }
    .ex-devin { background:#3b2f63; color:#c4b5fd; }
    .ex-opencode { background:#14352b; color:#6ee7b7; }
    .ex-claude { background:#3a2a12; color:#fbbf24; }
    .ex-antigravity { background:#10344a; color:#38bdf8; }
    .ex-script { background:#1e293b; color:#94a3b8; }
    .ex-lane { font-size:9px; color:#64748b; }
    .ex-pill { display:inline-flex; align-items:center; gap:3px; padding:1px 5px;
               border-radius:4px; border:1px solid #334155; background:#0f172a;
               font-size:10px; line-height:1.4; cursor:pointer; color:#cbd5e1;
               white-space:nowrap; max-width:100%; overflow:hidden; text-overflow:ellipsis; }
    .ex-pill:hover { border-color:#64748b; background:#1e293b; }
    .ex-pill.on { border-color:#38bdf8; background:#0c2d42; color:#e0f2fe; }
    .col-list { flex:1; min-height:0; overflow-y:auto; padding:2px 6px 6px; }
    .col.drop-hint { border-color:#38bdf8; background:#152238; }
    .col.drop-hint .col-head { color:#7dd3fc; }
    .col-nope { opacity:.35; }
    /* slim scrollbars — recover horizontal room on dense boards */
    * { scrollbar-width:thin; scrollbar-color:#33456b transparent; }
    *::-webkit-scrollbar { width:6px; height:6px; }
    *::-webkit-scrollbar-thumb { background:#33456b; border-radius:3px; }
    *::-webkit-scrollbar-track { background:transparent; }
    /* collapsed column -> slim vertical strip (title reads bottom-up) */
    .col-head { cursor:pointer; user-select:none; }
    .col.collapsed { flex:0 0 44px; min-width:44px; max-width:44px; }
    .col.collapsed .col-list { display:none; }
    .col.collapsed .col-head { writing-mode:vertical-rl; transform:rotate(180deg);
                               flex:1; justify-content:flex-start; align-items:center;
                               padding:10px 6px; gap:8px; }
    .col.collapsed .col-count { margin:0; }
    /* board4: the fleet + lanes docks live inside the doing column —
       hide them with the column strip like the card list (inert on
       board2/3 where #lanes-panel stays in the rail) */
    .col.collapsed #fleet-panel, .col.collapsed #lanes-panel { display:none; }
    /* board4: give doing extra width when Fleet/Lanes docks are mounted so
       the host table & executor pills breathe without crowding other columns */
    .col[data-col="doing"]:not(.collapsed):has(#fleet-panel) { flex:1.65 1 0; min-width:340px; }
    .col-tog { font-size:10px; color:#64748b; line-height:1; }
    .col.collapsed .col-tog { transform:rotate(90deg); }

    /* ---- tight card rows; density via #board class ---- */
    .card { cursor:pointer; border:1px solid #2a3a63; border-radius:7px; background:#1b2745;
            padding:4px 6px; margin-bottom:4px; }
    .card:hover { background:#22315a; }
    .card.dragging { opacity:.4; }
    .card .ttl { font-size:16px; line-height:1.3; }
    .card .meta { display:flex; align-items:center; gap:4px; margin-top:2px; flex-wrap:wrap; }
    .card .brief-line { display:none; font-size:13px; color:#94a3b8; margin-top:2px;
                        overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    /* compact: title + affordance chips only */
    #board.d-compact .card { padding:3px 6px; margin-bottom:3px; }
    #board.d-compact .card .ttl { font-size:14px; }
    #board.d-compact .card .meta { margin-top:1px; }
    #board.d-compact .card .chip-extra { display:none; }
    /* full: adds the brief first line */
    #board.d-full .card .brief-line { display:block; }
    .autobox { border:1px dashed #33415f; border-radius:7px; padding:4px 6px; opacity:.75; }
    .autobox .auto-tog { font-size:10.5px; color:#64748b; cursor:pointer; user-select:none; }
    .more-tog { font-size:10.5px; color:#64748b; cursor:pointer; user-select:none; padding:4px 6px; }

    /* ---- panel rail: card detail + docked inspectors ----
       Docks reuse the column chrome (.col-head/.col-count/.col-tog/
       .collapsed) so every panel reads as a board column, not a new
       widget. #rail-split is the drag divider; width persists via
       --rail-w (b2-rail-w). */
    #main { flex:1; min-height:0; display:flex; }
    #rail { flex:0 0 var(--rail-w, 380px); display:flex; flex-direction:column;
            gap:6px; padding:6px 6px 6px 0; min-height:0; overflow-y:auto; }
    #rail-split { flex:0 0 7px; cursor:col-resize; position:relative; }
    #rail-split::after { content:''; position:absolute; top:0; bottom:0; left:3px;
                         width:2px; background:#232f52; border-radius:1px; }
    #rail-split:hover::after, #rail-split.drag::after { background:#38bdf8; }
    #rail-backdrop { display:none; }
    .dock { flex:0 0 auto; display:flex; flex-direction:column; min-height:0;
            background:#141c33; border:1px solid #232f52; border-radius:10px; }
    .dock-body { flex:1 1 auto; min-height:0; overflow-y:auto; padding:4px 6px 6px; }
    .dock.collapsed .dock-body { display:none; }
    .dock.collapsed { flex:0 0 auto; }
    /* needs-you is the rail's only dock (cycle control removed
       2026-12-22) — expanded it fills the rail height; collapsed stays
       a compact head via .dock.collapsed. */
    #needs-you:not(.collapsed) { flex:1 1 auto; min-height:0; max-height:none; }
    #needs-you { flex:0 0 auto; }
    .dock-x { background:none; border:none; color:#64748b; font-size:11px;
              padding:0 3px; cursor:pointer; line-height:1; }
    .dock-x:hover { color:#e2e8f0; }
    .card.kb-focus { outline:2px solid #38bdf8; outline-offset:-1px; }
    #rail-btn { display:none; }

    /* ---- per-card activity chip (KNB-2976) ----
       Live dispatch states get a pulsing dot — but only while the card
       is actually on screen (.inview via IntersectionObserver) and
       never under prefers-reduced-motion. */
    .card .act-dot { display:inline-block; width:6px; height:6px;
                     border-radius:50%; background:currentColor;
                     margin-right:3px; vertical-align:1px; }
    .card.has-live.inview .act-dot { animation:actpulse 1.6s infinite; }
    @keyframes actpulse {
      0%{box-shadow:0 0 0 0 rgba(56,189,248,.6);}
      70%{box-shadow:0 0 0 6px rgba(56,189,248,0);}
      100%{box-shadow:0 0 0 0 rgba(56,189,248,0);} }
    /* fleet host dot — green pulse = actively claiming (board4 table) */
    .fdot-live { animation:fdotpulse 1.6s infinite; }
    /* narrow viewports: tighten the fleet table so it fits the doing
       column instead of relying on overflow scroll alone */
    @media (max-width: 900px) {
      #fleet-panel table { font-size:10px; }
      #fleet-panel td, #fleet-panel th { padding-right:4px; }
    }
    @keyframes fdotpulse {
      0%{box-shadow:0 0 0 0 rgba(110,231,183,.55);}
      70%{box-shadow:0 0 0 5px rgba(110,231,183,0);}
      100%{box-shadow:0 0 0 0 rgba(110,231,183,0);} }
    @media (prefers-reduced-motion: reduce) {
      .card.has-live.inview .act-dot, .fdot-live { animation:none; } }

    /* generic label/value rows — used by the card-detail Activity table */
    .cp-rows { display:grid; grid-template-columns:auto 1fr; gap:2px 10px; font-size:12px; color:#cbd5e1; }
    .cp-rk { color:#64748b; font-size:11px; }
    .cp-rv { color:#e2e8f0; white-space:pre-wrap; word-break:break-word; min-width:0; }

    /* ---- zoom + ticker ---- */
    .zoom-btn { width:24px; height:24px; border-radius:6px; background:#263356; color:#cbd5e1;
                font-size:14px; font-weight:700; display:inline-flex; align-items:center;
                justify-content:center; }
    .zoom-btn:hover { background:#31427a; }
    #density-lbl { font-size:10px; color:#64748b; min-width:52px; text-align:center; }
    #colmenu { position:absolute; top:44px; z-index:70; display:none; background:#16213e;
               border:1px solid #2f3f6b; border-radius:8px; padding:4px 8px; min-width:130px; }
    #colmenu.open { display:block; }
    #colmenu label { display:flex; align-items:center; gap:7px; font-size:12px;
                     color:#cbd5e1; padding:3px 0; cursor:pointer; white-space:nowrap; }
    #colmenu input { accent-color:#0a84ff; }
    /* ticker = collapsible bottom drawer: .tk-head tab always visible,
       .tk-view scrolls when open; #ticker.tk-shut collapses to the tab */
    #ticker { display:flex; flex-direction:column; flex:0 0 auto; height:48px;
              background:#0d1b3a; border-top:1px solid #274a8c; }
    #ticker.tk-shut { height:24px; }
    .tk-head { flex:0 0 24px; display:flex; align-items:center; cursor:pointer;
               user-select:none; border-bottom:1px solid #274a8c; }
    .tk-label { font-size:10px;color:#7dd3fc;letter-spacing:1px;padding:0 10px;white-space:nowrap; }
    .tk-tog { margin-left:auto; font-size:10px; color:#64748b; padding:0 10px; }
    .tk-view { flex:1; min-height:0; overflow:hidden; }
    #ticker.tk-shut .tk-view { display:none; }
    .tk-track { display:inline-block;white-space:nowrap;animation:tkscroll 80s linear infinite; }
    .tk-view:hover .tk-track { animation-play-state:paused; }
    .tk-item { font-size:11px;color:#c7d2fe;padding:0 14px; }
    .tk-item b { color:#93c5fd; }
    .tk-sep { color:#3b82f6;font-size:8px; }
    @keyframes tkscroll { from{transform:translateX(0);} to{transform:translateX(-50%);} }
    @media (max-width: 860px) {
      .col { min-width:78vw; }
      /* mobile fallback: the rail becomes a full-screen overlay drawer
         (same role the centered modal played), summoned by ☰ panels,
         a card tap, or a #card= deep-link; backdrop/Esc dismisses */
      #rail-btn { display:inline-flex; }
      #rail-split { display:none; }
      #rail { position:fixed; inset:0; z-index:60; width:100%; flex:none;
              transform:translateX(100%); transition:transform .18s ease;
              background:#0d1526; padding:8px; }
      #rail.rail-open { transform:none; }
      #rail-backdrop.on { display:block; position:fixed; inset:0; z-index:55;
                          background:rgba(5,9,20,.55); }
    }
  </style>
  <!-- Precompiled Tailwind utilities (scripts/board/build-board-tw.sh).
       Replaces cdn.tailwindcss.com, whose runtime observer re-injected
       styles after every board render — the whole-column flash. Kept
       AFTER the custom <style> so utilities win ties, matching the CDN's
       append-to-head cascade position. -->
  <link rel="stylesheet" href="tw.css">
</head>
<body class="bg-bg text-slate-100 min-h-screen flex flex-col" style="height:100vh">
  <nav class="bg-card border-b border-slate-700 px-3 py-2 flex items-center gap-3">
    <a href="/apps/" class="text-sky-400 hover:text-sky-300">&larr; Apps</a>
    <span class="text-slate-500">|</span>
    <span class="font-semibold">Board</span>
    <span id="live-dot" class="w-2 h-2 rounded-full bg-emerald-400" title="live"></span>
    <input id="q" type="search" placeholder="Filter cards…"
      class="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-sm w-44 ml-2">
    <div class="flex items-center gap-1">
      <button id="z-out" class="zoom-btn" title="zoom out (denser)">&minus;</button>
      <span id="density-lbl">normal</span>
      <button id="z-in" class="zoom-btn" title="zoom in (roomier)">+</button>
    </div>
    <div class="relative">
      <button id="cols-btn" class="zoom-btn" title="show/hide columns" style="width:auto;padding:0 8px;font-size:12px">▦ columns</button>
      <div id="colmenu"></div>
    </div>
    <button id="rail-btn" class="zoom-btn" style="width:auto;padding:0 8px;font-size:12px" title="toggle the side panel rail">☰ panels</button>
    <a href="archive.html" class="zoom-btn" style="width:auto;padding:0 8px;font-size:12px;text-decoration:none" title="archived done cards">🗄 archive</a>
    <button id="music-btn" class="zoom-btn" style="width:auto;padding:0 8px;font-size:12px" title="music library (Navidrome)">🎵 Music</button>
    <div class="ml-auto flex items-center gap-2">
      <span id="ny-pill" class="badge bg-amber-800/70 text-amber-100 px-2 py-0.5 rounded cursor-pointer hidden"></span>
      <span id="gen" class="text-[10px] text-slate-500"></span> <span id="fresh" class="text-[10px] text-slate-600" title="data freshness — age of the newest card change this page has merged; tick = cards changed in the last poll"></span>
    </div>
  </nav>

  <div id="main">
    <div id="board" class="d-normal"></div>
    <div id="rail-split" title="drag to resize the panel rail — double-click resets"></div>
    <div id="rail-backdrop"></div>
    <div id="rail">
      <div class="dock" id="needs-you"></div>
      <div class="dock" id="lanes-panel"></div>
    </div>
  </div>

  <div id="ticker">
    <div class="tk-head" title="click to collapse the event ticker"><span class="tk-label">EVENTS</span><span class="tk-tog" id="tk-tog">▾</span></div>
    <div class="tk-view"><div class="tk-track" id="tk-track"></div></div>
  </div>

  <!-- card detail popup (Tony 2026-12-22): card clicks open this modal
       instead of the old side-rail detail dock. Same detailHtml body,
       same lazy /card/<id> fetch, scrim/Esc/✕ dismiss. -->
  <div id="dmodal" class="hidden fixed inset-0 z-[80] flex items-start justify-center p-3 sm:p-6"
       style="background:rgba(5,9,20,.62)">
    <div class="bg-card border border-slate-600 rounded-xl w-full max-w-3xl max-h-[86vh] flex flex-col">
      <div class="flex items-center gap-2 px-3 py-2 border-b border-slate-700 shrink-0">
        <span class="text-[10px] uppercase tracking-wide text-slate-500">Card</span>
        <button class="dock-x ml-auto" title="close card (Esc)">✕</button>
      </div>
      <div class="overflow-y-auto p-3" id="dmodal-body"></div>
    </div>
  </div>

  <!-- music overlay: full-screen embed of /apps/music/ (the shared
       Navidrome client — same app the Chaba PWA iframes). iframe src is
       lazy-set on first open so the library isn't fetched on board load. -->
  <div id="mmodal" class="hidden fixed inset-0 z-[80] flex flex-col" style="background:#0b1120">
    <div class="flex items-center gap-2 px-3 py-2 bg-card border-b border-slate-700 shrink-0">
      <span class="text-[10px] uppercase tracking-wide text-slate-500">Music</span>
      <button class="dock-x ml-auto" title="close music (Esc)">✕</button>
    </div>
    <iframe title="music" class="flex-1 w-full border-0"></iframe>
  </div>

<script>
const API = '/apps/board-api';
const POLL = __POLL_SECONDS__ * 1000;
const PAGE_VER = '__PAGE_VER__';
const GENERATED = '__GENERATED__';
const COLUMNS = __COLUMNS__;
const B3 = '__B3__' === '1';
const B4 = '__B4__' === '1';
const B5 = '__B5__' === '1';
// slim poll projection (KNB-2976): the static cards.json dump is ~9MB —
// every field the board chrome needs, comms capped at a 3-entry tail
// (ticker + 💬/📎 counts). spec/verify/help/full comms load lazily via
// GET /card/<id> when the detail panel opens.
const SLIM_FIELDS = 'id,title,ref,column,priority,updated,brief,note,' +
  'program,lab,review_kind,checks,requests,ask,awaiting_action,' +
  'action,claim,tags,comms';
let DATA = null, sel = null;
// delta poll state (board2-slim-poll-activity-visuals, 2026-12-24): the
// slim projection is still ~1.7MB across ~1200 cards — far too much for a
// 10s tick. After the first full fetch we poll /cards?since=<max updated>
// (inclusive lexicographic per board-api) and merge rows by id; a tick
// with no changes is ~100 bytes and skips the re-render entirely.
// Periodic full resync covers card deletions/archive moves the delta
// cannot see.
let cardMap = null, maxUpdated = '', lastFullSync = 0;
let lastChangeTs = 0;   // epoch ms of the newest real change merged
function paintFresh(nChanged) {
  const el = document.getElementById('fresh');
  if (!el) return;
  el.style.color = '';   // clear any error-state tint from a failed tick
  if (!lastChangeTs) { el.textContent = ''; return; }
  const sec = Math.max(0, Math.round((Date.now() - lastChangeTs) / 1000));
  const age = sec < 90 ? sec + 's' : Math.round(sec / 60) + 'm';
  el.textContent = '· Δ ' + age + (nChanged ? ' · +' + nChanged : '');
}
const FULL_RESYNC_MS = 10 * 60 * 1000;
let q = localStorage.getItem('b2-q') || '';
let autoOpen = JSON.parse(localStorage.getItem('b2-auto') || '{}');
// ops-disk group toggle — absent/true = open (surfaced), false = closed
let diskOpen = JSON.parse(localStorage.getItem('b2-disk') || '{}');
// done-column paging — render first PAGE cards, expand on demand
const PAGE = 100;
let moreOpen = new Set(JSON.parse(localStorage.getItem('b2-more') || '[]'));
let density = localStorage.getItem('b2-density') || 'normal';
// dock-panel collapse state, persisted per panel (b2-panel-collapsed).
// Defaults: needs-you open (ambient decisions signal) — it is the
// rail's only dock and fills the height until collapsed.
const panelCollapsed = {ny: false, lanes: false, fleet: false};
try {
  const pc = JSON.parse(localStorage.getItem('b2-panel-collapsed') || 'null');
  if (pc && typeof pc === 'object') {
    for (const k of ['ny', 'lanes', 'fleet'])
      if (typeof pc[k] === 'boolean') panelCollapsed[k] = pc[k];
  } else if (localStorage.getItem('b2-ny-collapsed') === '1') {
    panelCollapsed.ny = true;   // legacy b2-ny-collapsed migration
  }
} catch (e) {}
function savePanels() {
  try { localStorage.setItem('b2-panel-collapsed', JSON.stringify(panelCollapsed)); } catch (e) {}
}
// ---- panel rail / keyboard / ticker state ----
let railOpen = false;    // mobile overlay visibility (desktop rail is always shown)
let kbId = null;         // j/k keyboard-focused card id
const RAIL_MIN = 260, RAIL_MAX = 720, RAIL_DEF = 380;
let railW = RAIL_DEF;
try {
  const v = parseInt(localStorage.getItem('b2-rail-w') || '', 10);
  if (v >= RAIL_MIN && v <= RAIL_MAX) railW = v;
} catch (e) {}
let tickerOpen = true;
try { tickerOpen = localStorage.getItem('b2-ticker') !== '0'; } catch (e) {}
// 'cardId|reqId' -> {answer, at} — answers posted this session, replayed
// onto stale polls until the served cards.json regen confirms them
const pendingAns = {};
// same keys — row shows "✓ answered" briefly before dropping off the band
const nyFlash = {};
// card id -> new column name, set by the poll diff; rows flash blue
const movedIn = {};
// id of the card currently being dragged (null outside a drag)
let dragId = null;
const AUTO_RE = /^(cms|logs|gev|vcast|disk|hw|runner|audit|cast|eye|job|deploymap|backup)-auto-|-auto-health$|^timer-alert-|^job-chronic-|^jobrun-regress-/;
// ops-disk lane (kanban-review-heap-auto-triage): disk-space + drive-health
// alerts need human hands — surfaced as their own group, open by default,
// instead of drowning in the generic automation pile
const OPS_DISK_RE = /^(disk|hw)-auto-/;
const isOpsDisk = c => OPS_DISK_RE.test(c.id || '') || ((c.tags || []).includes('ops-disk'));
const DENSITIES = ['compact', 'normal', 'full'];

const COLS = [
  {id:'lab',     title:'🧪 Lab'},
  {id:'backlog', title:'Backlog'},
  {id:'doing',   title:'Doing'},
  {id:'review',  title:'Review'},
  {id:'done',    title:'Done'},
];

function esc(s) { const d=document.createElement('div'); d.textContent=String(s??''); return d.innerHTML; }

// ---- card attachments (board-api /attach) ----
// comms entries carry the canonical repo path
// 'docs/ssot/kanban/attachments/<card-id>/<file>'; the render mirrors
// that tree next to this page, so the servable URL is attachments/<…>
const ATT_RE = /docs\/ssot\/kanban\/attachments\/([A-Za-z0-9._\/-]+)/g;
const ATT_IMG = /\.(jpe?g|png|gif|webp|avif|bmp|tiff?|heic|heif)$/i;
function attachLinks(text) {
  const out = [];
  ATT_RE.lastIndex = 0;
  let m;
  while ((m = ATT_RE.exec(String(text ?? '')))) {
    const rel = m[1].replace(/[./]+$/, '');
    if (rel) out.push(rel);
  }
  return out;
}
function cardAttach(c) {
  // unique attachment paths across the card's comms, first-seen order
  const seen = new Set();
  for (const m of (c.comms || [])) for (const rel of attachLinks(m.text || m.msg || '')) seen.add(rel);
  return [...seen];
}
function attachUrl(rel) {
  return 'attachments/' + rel.split('/').map(encodeURIComponent).join('/');
}
function thumbHtml(rel) {
  const url = attachUrl(rel);
  const nm = rel.split('/').pop();
  return ATT_IMG.test(nm)
    ? `<a href="${url}" target="_blank" rel="noopener" title="${esc(nm)}"><img src="${url}" loading="lazy" alt="${esc(nm)}" class="h-20 w-auto max-w-[140px] object-cover rounded border border-slate-600 hover:border-sky-400"></a>`
    : `<a href="${url}" target="_blank" rel="noopener" title="${esc(nm)}" class="text-xs bg-slate-800 border border-slate-600 rounded px-2 py-1 text-sky-300 hover:text-sky-200">📎 ${esc(nm)}</a>`;
}
function attachHtml(text) {
  const links = attachLinks(text);
  if (!links.length) return '';
  return '<div class="flex flex-wrap gap-1.5 mt-1">' + links.map(thumbHtml).join('') + '</div>';
}

function isLab(c) { return !!(c.lab && (c.lab.hypothesis || c.lab.metric || c.lab.outcome)); }
// lab stays a virtual lane: lab cards appear there (sorted by review_by)
// AND in their real column — same semantics the tabs had
function cardsFor(t) {
  if (!DATA) return [];
  if (t === 'lab') return DATA.cards.filter(isLab).sort((a,b) => String((a.lab||{}).review_by||'~').localeCompare((b.lab||{}).review_by||'~'));
  const hit = DATA.cards.filter(c => (c.column||'backlog') === t);
  // done sorts freshest-first so recent closes surface on top;
  // other columns keep board order (rank/priority semantics)
  if (t === 'done') hit.sort((a,b) => String(b.updated||'').localeCompare(String(a.updated||'')));
  // review floats close-assessment-flagged cards (safe-close) to the
  // top, highest score first — the column's job is triage and a
  // flagged card is one click from done. Stable sort keeps board
  // order inside each band; unflagged score as -1.
  if (t === 'review') hit.sort((a,b) => {
    const sa = (typeof CLOSE_AS !== 'undefined' && CLOSE_AS[a.id])
      ? (CLOSE_AS[a.id].score || 0) : -1;
    const sb = (typeof CLOSE_AS !== 'undefined' && CLOSE_AS[b.id])
      ? (CLOSE_AS[b.id].score || 0) : -1;
    return sb - sa;
  });
  return hit;
}
const EX_ALIAS = {agy: 'antigravity', oc: 'opencode'};
function effExec(c) {
  const a = (c && c.action) || {};
  if (a.executor) return String(a.executor);
  if (a.lane === 'codemod') return 'script';
  if (a.lane === 'nlm_batch') return 'nlm_batch';
  if (a.lane === 'manual') return 'manual';
  return 'auto';
}
function activeExFilter() {
  const m = String(q || '').toLowerCase().match(/(?:^|\s)(?:ex|executor):([a-z0-9_-]+)/);
  if (!m) return '';
  return EX_ALIAS[m[1]] || m[1];
}
function matchQ(c, qq) {
  if (!qq) return true;
  const hay = ((c.title||'')+' '+c.id+' '+(c.ref||'')+' '+(c.brief||'')+' '+(c.note||'')+' '+(c.program||'')).toLowerCase();
  return qq.toLowerCase().trim().split(/\s+/).every(w => {
    const em = w.match(/^(?:ex|executor):([a-z0-9_-]+)$/);
    if (em) {
      const want = EX_ALIAS[em[1]] || em[1];
      return effExec(c).toLowerCase() === want;
    }
    if (w === 'leak:knb2301') {
      const a = (c && c.action) || {};
      return a.lane === 'free_lane' && a.executor === 'devin';
    }
    return hay.includes(w);
  });
}
// card-level ask — one standing decision per card, schema
// ask: {question, options[]} (board-structured-responses). Option
// buttons post {id, option: N}; the Other input posts {id, text} —
// both to /respond with no request_id.
function askOf(c) {
  const a = c.ask;
  if (a && typeof a === 'object') return a;
  if (a) return {question: String(a)};
  return null;
}
function askOpen(c) {
  const a = askOf(c);
  return !!(a && a.question && a.status !== 'answered');
}
// options may be {id,label}, {v,d} (value/description shorthand), or a
// bare string — tolerate all three so a non-canonical card can't blank out
function optLabel(o) { return typeof o === 'string' ? o : (o.label || o.d || o.id || o.v || ''); }
function optVal(o) { if (typeof o === 'string') return o; const k = o.id || o.v; return k ? k + ' — ' + (o.label || o.d || '') : (o.label || o.d || ''); }
function needYou(c) {
  return (c.requests||[]).filter(r => r.status !== 'answered').length
       + (askOpen(c) ? 1 : 0);
}

// ctx = the column this row is rendered in (a lab card shows its real
// column chip when sitting in the lab lane)
function badgeHtml(c, ctx) {
  let b = '';
  const p = (c.priority||'').toLowerCase();
  if (p === 'high') b += `<span class="badge bg-red-800/80 text-red-100">high</span> `;
  const lab = c.lab || {};
  if (lab.review_by) {
    const od = !lab.outcome && lab.review_by < new Date().toISOString().slice(0,10);
    b += `<span class="badge ${od?'bg-red-800/80 text-red-100':'bg-violet-800/70 text-violet-100'}">🧪 ${esc(lab.review_by)}${od?' ⚠':''}</span> `;
  }
  if (lab.outcome) b += `<span class="badge bg-violet-900/60 text-violet-200">🧪 ${esc(lab.outcome)}</span> `;
  const col = c.column || 'backlog';
  if (ctx === 'lab' || ctx === 'done') b += `<span class="badge bg-slate-700 text-slate-300">${esc(col)}</span> `;
  if (c.review_kind && col === 'review') b += `<span class="badge bg-sky-900/70 text-sky-200">${esc(c.review_kind)}</span> `;
  if ((c.checks||[]).some(x => x.state === 'fail')) b += `<span class="badge bg-red-900/80 text-red-200">✗ check</span> `;
  return b;
}

// live dispatch states — the on-card activity chip. 'live' states pulse
// (viewport-gated); failed/done render static so the board stays quiet.
const ACT_LIVE = ['queued', 'running', 'claimed', 'starting',
                  'verifying', 'stalled'];
// board3: queue-position lookup from the lanes panel's /queue poll
// (lanesData.q.queued carries {id,pos,...}); cached per poll object.
let _qposCache = {q: null, map: new Map()};
function qposOf(id) {
  if (!B3) return null;
  const q = lanesData && lanesData.q;
  const arr = (q && Array.isArray(q.queued)) ? q.queued : [];
  if (_qposCache.q !== q) {
    const m = new Map();
    for (const it of arr) {
      const cid = it.id || (it.card && it.card.id) || '';
      if (cid && it.pos != null && !m.has(cid)) m.set(cid, it.pos);
    }
    _qposCache = {q, map: m};
  }
  return _qposCache.map.get(id) ?? null;
}
// board3: elapsed-since helpers for running claims (claim.since is
// 'YYYY-MM-DD HH:MM' in ICT/+07).
function claimAge(c) {
  const s = (c.claim && c.claim.since) || '';
  if (!s) return '';
  const t = new Date(s.replace(' ', 'T') + ':00+07:00').getTime();
  if (isNaN(t)) return '';
  // 5-min steps — minute-granular ages ticked the board sig every poll
  const m = Math.max(0, Math.round((Date.now() - t) / 300000) * 5);
  return m < 60 ? m + 'm' : Math.floor(m / 60) + 'h' + String(m % 60).padStart(2, '0') + 'm';
}
const EX_GLYPH = {devin: ['⚡', 'ex-devin'], opencode: ['🔧', 'ex-opencode'],
                  claude: ['🧠', 'ex-claude'], antigravity: ['✦', 'ex-antigravity'],
                  script: ['📜', 'ex-script'], ollama: ['🦙', 'ex-script'],
                  free_lane: ['🔧', 'ex-opencode']};
const EX_COLOR = {antigravity: '#38bdf8', opencode: '#34d399', devin: '#a78bfa',
                  claude: '#fbbf24', script: '#94a3b8', nlm_batch: '#c084fc',
                  kk_mac_local: '#2dd4bf', manual: '#64748b', auto: '#475569'};
const EX_LABEL = {antigravity: 'agy', opencode: 'opencode', devin: 'devin',
                  claude: 'claude', script: 'script', auto: 'auto'};
function exBadge(a) {
  const ex = (a && (a.executor || a.lane)) || '';
  const g = EX_GLYPH[ex];
  if (!g) return '';
  return `<span class="ex ${g[1]}" title="executor: ${esc(ex)}">${g[0]}</span>`;
}
function actChip(c) {
  const a = c.action || {};
  const st = a.status || 'idle';
  const tid = a.task_id ? ' ' + esc(String(a.task_id).slice(0, 14)) : '';
  const host = a.target_host || a.runner || '';
  const hh = host ? ' @' + esc(host) : '';
  if (!B3)
    return _actChipBase(c, a, st, tid, hh);
  const lane = a.lane ? ` <span class="ex-lane">${esc(a.lane)}</span>` : '';
  const att = a.attempts > 1 ? ` <span class="ex-lane">a${a.attempts}</span>` : '';
  const qp = qposOf(c.id);
  const qpb = (st === 'queued' && qp != null)
    ? ` <span class="ex-lane">q#${qp}</span>` : '';
  // board4: which hosts could claim this queued card (from /queue
  // verdicts) — the "who can run it" half of the per-host picture
  const eh = (typeof qeligOf === 'function') ? qeligOf(c.id) : null;
  const ehb = (st === 'queued' && eh)
    ? ` <span class="ex-lane">${esc(eh)}</span>` : '';
  const age = (st === 'running' || st === 'claimed' || st === 'starting')
    ? (claimAge(c) ? ` <span class="ex-lane">${claimAge(c)}</span>` : '') : '';
  const extra = exBadge(a) + lane + att + qpb + ehb + age;
  if (st === 'queued')
    return `<span class="badge bg-amber-800/80 text-amber-100" title="queued for dispatch${hh}"><span class="act-dot"${pulseDelay(c.id)}></span>⏳ queued</span>${extra} `;
  if (['running', 'claimed', 'starting', 'verifying'].includes(st))
    return `<span class="badge bg-sky-800/80 text-sky-100" title="${esc(st)}${hh}${tid}"><span class="act-dot"${pulseDelay(c.id)}></span>⚙ ${esc(st)}${hh}${tid}</span>${extra} `;
  if (st === 'stalled')
    return `<span class="badge bg-red-800/80 text-red-100" title="stalled — attempt cap${hh}"><span class="act-dot"${pulseDelay(c.id)}></span>✗ stalled</span>${extra} `;
  if (st === 'failed')
    return `<span class="badge bg-red-900/70 text-red-200" title="last run failed${a.last_failure ? ': ' + esc(String(a.last_failure).slice(0, 120)) : ''}">✗ failed</span>${extra} `;
  return extra ? extra + ' ' : '';
}
function _actChipBase(c, a, st, tid, hh) {
  if (st === 'queued')
    return `<span class="badge bg-amber-800/80 text-amber-100" title="queued for dispatch${hh}"><span class="act-dot"${pulseDelay(c.id)}></span>⏳ queued</span> `;
  if (['running', 'claimed', 'starting', 'verifying'].includes(st))
    return `<span class="badge bg-sky-800/80 text-sky-100" title="${esc(st)}${hh}${tid}"><span class="act-dot"${pulseDelay(c.id)}></span>⚙ ${esc(st)}${hh}${tid}</span> `;
  if (st === 'stalled')
    return `<span class="badge bg-red-800/80 text-red-100" title="stalled — attempt cap${hh}"><span class="act-dot"${pulseDelay(c.id)}></span>✗ stalled</span> `;
  if (st === 'failed')
    return `<span class="badge bg-red-900/70 text-red-200" title="last run failed${a.last_failure ? ': ' + esc(String(a.last_failure).slice(0, 120)) : ''}">✗ failed</span> `;
  return '';
}
function actLive(c) {
  return ACT_LIVE.includes(((c.action || {}).status) || 'idle');
}
// desynchronize the shared 1.6s pulse animations — identical start times
// made every live dot / fleet dot / doing-hot count breathe in unison
// (the whole-board shimmer). A stable per-key negative delay spreads
// phases across the cycle; inline style beats the class animation.
function pulseDelay(key) {
  let h = 0;
  const s = String(key || '');
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return ` style="animation-delay:-${(h % 160) / 100}s"`;
}

// tight row: title + label chips + comment/request affordances
function rowHtml(c, ctx) {
  const brief1 = (c.brief || '').split('\n')[0];
  const tip = esc(c.brief || '').replace(/"/g, '&quot;');
  const mv = movedIn[c.id];
  const ny = needYou(c);
  const ncm = (c.comms || []).length;
  const nat = cardAttach(c).length;
  return `<div class="card${mv ? ' just-moved' : ''}${actLive(c) ? ' has-live' : ''}" draggable="true" data-id="${esc(c.id)}"${c.brief ? ` title="${tip}"` : ''}>` +
    `<div class="ttl">${esc(c.title)}</div>` +
    (brief1 ? `<div class="brief-line">${esc(brief1)}</div>` : '') +
    `<div class="meta"><span class="chip-extra text-[9px] text-slate-500">${c.ref?`<b class="text-sky-400 font-semibold">${esc(c.ref)}</b> `:''}${esc(c.id)}</span>` +
    (mv ? `<span class="badge bg-sky-800/80 text-sky-100">⇄ ${esc(mv)}</span> ` : '') +
    actChip(c) +
    `<span class="chip-extra">${badgeHtml(c, ctx)}</span>` +
    (nat ? `<span class="badge bg-slate-700/80 text-slate-300" title="attachments">📎${nat}</span> ` : '') +
    (ny ? `<span class="badge bg-amber-800/80 text-amber-100" title="open requests/asks">❓${ny}</span> ` : '') +
    (c.awaiting_action && (c.column || 'backlog') !== 'done' &&
     !['queued', 'running', 'claimed', 'starting', 'verifying', 'stalled']
       .includes(((c.action || {}).status) || '')
      ? `<span class="badge bg-orange-800/80 text-orange-100" title="awaiting_action — queue refused/parked; needs triage (queue it, spec+arm, or close)">⚠ triage</span> ` : '') +
    (ncm ? `<span class="badge bg-slate-700/80 text-slate-300" title="comments">💬${ncm}</span>` : '') +
    (() => { const sg = (typeof SUGGEST !== 'undefined') ? SUGGEST[c.id] : null;
      if (!sg) return '';
      const short = {close: '✓close', retry: '↺retry', queue: '▶queue'}[sg.do] || sg.label;
      const cls = {close: 'bg-teal-800/80 text-teal-100', retry: 'bg-red-800/80 text-red-100',
                   queue: 'bg-sky-800/70 text-sky-200'}[sg.do] || 'bg-slate-700/80 text-slate-300';
      return `<span class="badge ${cls}" title="suggested: ${esc(sg.label)}${sg.reason ? ' — ' + esc(sg.reason) : ''}">💡${esc(short)}</span> `; })() +
    `</div></div>`;
}

// column model — colHtml split into head / docks / keyed list items so
// renderBoard can reconcile per card instead of swapping whole columns
// (board5 flash fix: a single card change used to rebuild its entire
// column — every card row re-rendered, scroll/focus/drag state lost)
function colModel(col) {
  const all = cardsFor(col.id);
  const norm = all.filter(c => !AUTO_RE.test(c.id));
  const autos = all.filter(c => AUTO_RE.test(c.id));
  let vis = norm.filter(c => matchQ(c, q));
  let moreRow = '';
  if (col.id === 'done' && q === '' && !moreOpen.has('done')
      && vis.length > PAGE) {
    moreRow = `<div class="more-tog" data-col="done" data-k="more">▸ show ${vis.length - PAGE} more</div>`;
    vis = vis.slice(0, PAGE);
  } else if (col.id === 'done' && moreOpen.has('done') && q === ''
      && norm.length > PAGE) {
    moreRow = `<div class="more-tog" data-col="done" data-k="more">▾ show less</div>`;
  }
  const items = [];
  const visRows = vis.map(c => rowHtml(c, col.id));
  // legacy precedence preserved: rows || ('—' + moreRow) — moreRow only
  // ever rendered in the empty case (where it is always '' today)
  if (visRows.length) {
    vis.forEach((c, i) => items.push({key: c.id, html: visRows[i]}));
  } else {
    items.push({key: 'empty', html: '<div class="text-slate-600 text-[11px] italic px-1 py-2" data-k="empty">—</div>'});
    if (moreRow) items.push({key: 'more', html: moreRow});
  }
  const autoVis = autos.filter(c => matchQ(c, q));
  const diskVis = autoVis.filter(isOpsDisk);
  const autoRest = autoVis.filter(c => !isOpsDisk(c));
  if (diskVis.length) {
    const dopen = diskOpen[col.id] !== false || q !== '';
    items.push({key: 'autodisk', html: `<div class="autobox mt-1" data-k="autodisk">` +
      `<div class="auto-tog disk-tog" data-col="${col.id}">${dopen?'▾':'▸'} 💾 ops-disk (${diskVis.length})</div>` +
      (dopen ? `<div class="mt-1">${diskVis.map(c => rowHtml(c, col.id)).join('')}</div>` : '') + `</div>`});
  }
  if (autoRest.length) {
    const open = !!autoOpen[col.id] || q !== '';
    items.push({key: 'auto', html: `<div class="autobox mt-1" data-k="auto">` +
      `<div class="auto-tog" data-col="${col.id}">${open?'▾':'▸'} automation (${autoRest.length})</div>` +
      (open ? `<div class="mt-1">${autoRest.map(c => rowHtml(c, col.id)).join('')}</div>` : '') + '</div>'});
  }
  const hot = col.id === 'doing' && all.length > 0;
  const nVis = vis.length + autoVis.length;
  const cl = collapsedCols.has(col.id) ? ' collapsed' : '';
  // board3: informative column head — total chip + status sub-counts +
  // health tint. Computed from action.status / autonomy / auto_done_when.
  let countHtml = `<span class="col-count"${pulseDelay(col.id)}>${q ? nVis + '/' + all.length : all.length}</span>`;
  let subHtml = '';
  if (B3 && !q) {
    const st = id => ((id.action || {}).status) || 'idle';
    if (col.id === 'backlog') {
      const queued = all.filter(c => st(c) === 'queued').length;
      if (queued) { subHtml = `<span class="col-count-sub">${queued} queued</span>`;
        countHtml = countHtml.replace('col-count"', 'col-count warn"'); }
    } else if (col.id === 'doing') {
      const run = all.filter(c => ['running','claimed','starting','verifying'].includes(st(c))).length;
      const stalled = all.filter(c => ['stalled','failed'].includes(st(c))).length;
      const parts = [];
      if (run) parts.push(`${run} running`);
      if (stalled) parts.push(`${stalled} stalled`);
      subHtml = parts.length ? `<span class="col-count-sub">${parts.join(' · ')}</span>` : '';
      if (stalled) countHtml = countHtml.replace('col-count"', 'col-count bad"');
    } else if (col.id === 'review') {
      const auto = all.filter(c =>
        (c.autonomy === 't2' || c.autonomy === 't3') &&
        Array.isArray(c.auto_done_when) && c.auto_done_when.length).length;
      const man = all.length - auto;
      const parts = [];
      if (auto) parts.push(`${auto} auto-close`);
      if (man) parts.push(`${man} manual`);
      subHtml = parts.length ? `<span class="col-count-sub">${parts.join(' · ')}</span>` : '';
      if (auto >= 15) countHtml = countHtml.replace('col-count"', 'col-count warn"');
    }
  }
  const head = `<div class="col-head" title="click to ${cl ? 'expand' : 'collapse'}"><span>${col.title}</span>` +
    countHtml + subHtml +
    `<span class="col-tog">${cl ? '▸' : '▾'}</span></div>`;
  // board4: fleet dock mounts inside the doing column (between the
  // col-head and the card list) — class seeded from persisted collapse
  // state so board re-renders don't flicker it open for a poll cycle
  const fleetDock = (B4 && col.id === 'doing')
    ? `<div class="dock${panelCollapsed.fleet ? ' collapsed' : ''}" id="fleet-panel" style="margin:2px 6px 4px">${fleetDockHtml}</div>` : '';
  // board4: lanes dock rides under fleet inside the doing column —
  // same persisted-collapse seeding; the rail copy is removed once by
  // B4_BLOCK_JS so the id stays unique
  const lanesDock = (B4 && col.id === 'doing')
    ? `<div class="dock${panelCollapsed.lanes ? ' collapsed' : ''}" id="lanes-panel" style="margin:2px 6px 4px">${lanesDockHtml}</div>` : '';
  return {id: col.id,
          cls: 'col' + cl + (hot ? ' doing-hot' : '') + (col.id === 'lab' ? ' col-virtual' : ''),
          head, docks: fleetDock + lanesDock, items};
}
function colHtmlFromModel(m) {
  return `<div class="${m.cls}" data-col="${m.id}">` + m.head + m.docks +
    `<div class="col-list">${m.items.map(i => i.html).join('')}</div></div>`;
}
// keyed reconciliation of one column's .col-list: replace only the card
// rows / fragments whose markup changed, keep order, drop vanished keys.
// Sigs live JS-side (colHeadSig/colItemSig) so they survive the element
// recreations a full rebuild performs.
function reconcileCol(colEl, m) {
  if (colEl.className !== m.cls) colEl.className = m.cls;
  if (colHeadSig[m.id] !== m.head) {
    const he = colEl.querySelector('.col-head');
    if (he) he.outerHTML = m.head;
    colHeadSig[m.id] = m.head;
  }
  const listEl = colEl.querySelector('.col-list');
  if (!listEl) return;
  const byKey = new Map();
  for (const ch of listEl.children) {
    const k = ch.dataset.id || ch.dataset.k;
    if (k) byKey.set(k, ch);
  }
  const seen = new Set();
  const tpl = document.createElement('template');
  let prev = null;
  for (const it of m.items) {
    const sk = m.id + '|' + it.key;
    seen.add(it.key);
    let node = byKey.get(it.key);
    if (node && colItemSig[sk] === it.html) {
      // unchanged — keep the live node (scroll/focus/drag survive)
    } else {
      tpl.innerHTML = it.html;
      const fresh = tpl.content.firstElementChild;
      if (node) node.replaceWith(fresh); else listEl.insertBefore(fresh, prev ? prev.nextSibling : listEl.firstChild);
      node = fresh;
      colItemSig[sk] = it.html;
    }
    if (node.previousElementSibling !== prev)
      listEl.insertBefore(node, prev ? prev.nextSibling : listEl.firstChild);
    prev = node;
  }
  for (const ch of [...listEl.children]) {
    const k = ch.dataset.id || ch.dataset.k;
    if (!k || !seen.has(k)) ch.remove();
  }
}

// column visibility — hiddenCols persisted in localStorage; the board
// never lets the last visible column be hidden (the menu is the only way
// back, and it must stay reachable)
const hiddenCols = new Set(
  JSON.parse(localStorage.getItem('b2-cols') || '[]'));
function saveCols() {
  localStorage.setItem('b2-cols', JSON.stringify([...hiddenCols]));
}
// collapsed -> slim vertical strip (lighter than the ▦ hide menu — the
// column stays on board as a clickable handle)
const collapsedCols = new Set(
  JSON.parse(localStorage.getItem('b2-collapsed') || '[]'));
function saveCollapsed() {
  localStorage.setItem('b2-collapsed', JSON.stringify([...collapsedCols]));
}
function renderColMenu() {
  document.getElementById('colmenu').innerHTML = COLS.map(c =>
    `<label><input type="checkbox" data-col="${c.id}"${hiddenCols.has(c.id) ? '' : ' checked'}> ${esc(c.title)}</label>`
  ).join('');
}

// ---- dock-panel chrome: same head shape as .col-head (title + count +
// caret); `extra` slots the detail panel's ✕ close button ----
function dockHeadHtml(title, count, collapsed, tip, extra) {
  return `<div class="col-head dock-head"${tip ? ` title="${esc(tip)}"` : ''}>` +
    `<span>${esc(title)}</span>` +
    `<span class="col-count">${count}</span>` +
    (extra || '') +
    `<span class="col-tog">${collapsed ? '▸' : '▾'}</span></div>`;
}
function dockKey(dock) {
  if (dock.id === 'needs-you') return 'ny';
  if (dock.id === 'lanes-panel') return 'lanes';
  if (dock.id === 'fleet-panel') return 'fleet';
  return 'detail';
}
function toggleDock(dock) {
  const key = dockKey(dock);
  panelCollapsed[key] = !panelCollapsed[key];
  savePanels();
  dock.classList.toggle('collapsed', panelCollapsed[key]);
  const tog = dock.querySelector('.col-tog');
  if (tog) tog.textContent = panelCollapsed[key] ? '▸' : '▾';
}
// mobile: the rail is a full-screen overlay drawer; railOpen only has
// visual effect under the <=860px media query
function setRail(open) {
  railOpen = open;
  document.getElementById('rail').classList.toggle('rail-open', open);
  document.getElementById('rail-backdrop').classList.toggle('on', open);
}
function applyRailW() {
  document.documentElement.style.setProperty('--rail-w', railW + 'px');
}
// j/k keyboard walk over the visible board cards
function kbCards() { return [...document.querySelectorAll('#board .card')]; }
function kbClearFocus() {
  document.querySelectorAll('#board .card.kb-focus')
    .forEach(c => c.classList.remove('kb-focus'));
}
function kbMove(dir) {
  const cs = kbCards();
  if (!cs.length) return;
  let i = cs.findIndex(c => c.dataset.id === kbId);
  i = i < 0 ? (dir > 0 ? 0 : cs.length - 1) : (i + dir + cs.length) % cs.length;
  kbId = cs[i].dataset.id;
  kbClearFocus();
  cs[i].classList.add('kb-focus');
  cs[i].scrollIntoView({block: 'nearest'});
}
function applyTicker() {
  document.getElementById('ticker').classList.toggle('tk-shut', !tickerOpen);
  const t = document.getElementById('tk-tog');
  if (t) t.textContent = tickerOpen ? '▾' : '▸';
}
function toggleTicker() {
  tickerOpen = !tickerOpen;
  try { localStorage.setItem('b2-ticker', tickerOpen ? '1' : '0'); } catch (e) {}
  applyTicker();
}

// per-column render signatures — renderBoard reconciles only what
// changed instead of rebuilding all of #board every poll (board5 flash
// fix: full-board innerHTML swaps on every card change blinked the
// whole page and reset every column's scroll/focus/drag state)
const colHeadSig = {}, colItemSig = {};
function renderBoard() {
  if (document.getElementById('q').value !== q) document.getElementById('q').value = q;
  const visCols = COLS.filter(c => !hiddenCols.has(c.id));
  const bel = document.getElementById('board');
  const models = visCols.map(colModel);
  const bhtml = models.map(colHtmlFromModel).join('')
    || '<div class="text-slate-500 text-sm p-4 italic">all columns hidden — use the ▦ columns menu</div>';
  // markup IS the signature; identical string => skip the DOM swap
  // entirely (same trick as renderNeedsYou's nysig / renderTicker's
  // dataset.sig). Unconditional innerHTML rebuilds blinked the whole
  // board every poll, lost column scroll/focus, killed in-flight drags
  // (Tony 2026-12-22: "stop it flashing" — hot-patched live on idc03,
  // merged upstream with KNB-2976).
  if (bel.dataset.bsig !== bhtml) {
    bel.dataset.bsig = bhtml;
    const existing = [...bel.children]
      .filter(el => el.classList.contains('col'));
    // structural changes (hidden column toggled, empty state, first
    // paint) fall back to a full rebuild; steady-state card churn goes
    // through reconcileCol per column below
    const orderOk = models.length > 0 && existing.length === models.length &&
      existing.every((el, i) => el.dataset.col === models[i].id);
    if (!orderOk) {
      bel.innerHTML = bhtml;
      for (const k in colHeadSig) delete colHeadSig[k];
      for (const k in colItemSig) delete colItemSig[k];
      for (const m of models) {
        colHeadSig[m.id] = m.head;
        for (const it of m.items) colItemSig[m.id + '|' + it.key] = it.html;
      }
    } else {
      for (const m of models) {
        const el = bel.querySelector('.col[data-col="' + m.id + '"]');
        if (el) reconcileCol(el, m);
      }
    }
    wireBoard();
    // re-apply the j/k focus ring — innerHTML swaps wipe the classes
    if (kbId) {
      const hit = kbCards().find(c => c.dataset.id === kbId);
      if (hit) hit.classList.add('kb-focus'); else kbId = null;
    }
  }
  // ny pill — open decisions + human-waiting rows across all cards
  const ny = nyItems().filter(it => !nyFlash[nyItemKey(it)]).length;
  const el = document.getElementById('ny-pill');
  el.textContent = ny + ' need you';
  el.classList.toggle('hidden', !ny);
  renderNeedsYou();
  renderPanel();
  // board4: the fleet + lanes docks live inside the doing column —
  // refill them after every board render (innerHTML swaps recreate the
  // elements) and on first paint, before the first 30s lanes poll lands
  if (B4) { renderFleet(); renderLanes(); }
}

// column-head collapse — delegated once on #board so it survives poll
// re-renders: per-element onclick can die when innerHTML swaps between
// wiring and click (Tony 2026-10-22: clicks collapsed nothing).
document.getElementById('board').addEventListener('click', (e) => {
  const h = e.target.closest('.col-head');
  if (!h) return;
  const id = h.closest('.col').dataset.col;
  collapsedCols.has(id) ? collapsedCols.delete(id) : collapsedCols.add(id);
  saveCollapsed();
  renderBoard();
});

// viewport-gated activity pulse (KNB-2976): only cards actually on
// screen animate — off-screen live cards stay static. innerHTML swaps
// each poll create fresh nodes, so re-observe after every wireBoard().
let liveObs = null;
function watchLive() {
  const nodes = document.querySelectorAll('#board .card.has-live');
  if (!nodes.length) return;
  if (!('IntersectionObserver' in window)) {
    nodes.forEach(c => c.classList.add('inview'));
    return;
  }
  if (!liveObs) {
    liveObs = new IntersectionObserver((ents) => {
      for (const en of ents) en.target.classList.toggle('inview', en.isIntersecting);
    }, {threshold: 0.1});
  }
  nodes.forEach(c => liveObs.observe(c));
}

function wireBoard() {
  document.querySelectorAll('.card').forEach(r => {
    r.ondragstart = e => {
      dragId = r.dataset.id;
      e.dataTransfer.setData('text/plain', dragId);
      e.dataTransfer.effectAllowed = 'move';
      r.classList.add('dragging');
      document.querySelectorAll('.col').forEach(cl => {
        // lab is a virtual lane — not a real column to move into
        cl.classList.toggle('col-nope', cl.dataset.col === 'lab');
      });
    };
    r.ondragend = () => {
      dragId = null;
      r.classList.remove('dragging');
      document.querySelectorAll('.col').forEach(cl => cl.classList.remove('drop-hint', 'col-nope'));
    };
  });
  document.querySelectorAll('.col').forEach(cl => {
    cl.ondragover = e => {
      if (!dragId || cl.dataset.col === 'lab') return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      cl.classList.add('drop-hint');
    };
    cl.ondragleave = () => cl.classList.remove('drop-hint');
    cl.ondrop = async e => {
      e.preventDefault();
      cl.classList.remove('drop-hint');
      const id = e.dataTransfer.getData('text/plain') || dragId;
      const target = cl.dataset.col;
      dragId = null;
      if (!id || target === 'lab') return;
      const c = DATA && DATA.cards.find(x => x.id === id);
      if (!c || (c.column || 'backlog') === target) return;
      const r = await api('/action', {id, do:'move', column: target});
      toast(r && r.ok === false ? (r.error || 'refused') : `moved → ${target}`);
      await load();
    };
  });
  watchLive();
}

// answer controls shared by the modal and the needs-tony band —
// every element carries data-id so the delegated click listener works for both
function reqAnswerHtml(c, r) {
  const opts = r.options || [];
  if (opts.length) {
    let h = '<div class="flex flex-wrap gap-1.5 mt-1.5 ml-4">';
    for (const o of opts) {
      const lbl = optLabel(o);
      const val = optVal(o);
      const sug = r.suggested && (r.suggested === val || r.suggested === lbl || (typeof o !== 'string' && (r.suggested === o.id || r.suggested === o.v)));
      h += `<button class="rq-opt text-xs ${sug?'bg-emerald-800 hover:bg-emerald-700 ring-1 ring-emerald-400 font-semibold':'bg-amber-800/70 hover:bg-amber-700'} rounded px-2 py-1" data-id="${esc(c.id)}" data-rq="${esc(r.id)}" data-val="${esc(val)}">${sug?'★ ':''}${esc(lbl)}</button>`;
    }
    h += `<input class="rq-in flex-1 min-w-[100px] bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-xs" data-id="${esc(c.id)}" data-rq="${esc(r.id)}" placeholder="other…">`;
    h += `<button class="rq-btn text-xs bg-slate-700 hover:bg-slate-600 rounded px-2" data-id="${esc(c.id)}" data-rq="${esc(r.id)}">↵</button></div>`;
    return h;
  }
  return `<div class="flex gap-1.5 mt-1.5 ml-4"><input class="rq-in flex-1 bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-xs" data-id="${esc(c.id)}" data-rq="${esc(r.id)}" placeholder="your answer…">` +
         `<button class="rq-btn text-xs bg-slate-700 hover:bg-slate-600 rounded px-2" data-id="${esc(c.id)}" data-rq="${esc(r.id)}">Answer</button></div>`;
}

function reqHtml(c, r) {
  let h = `<div class="mt-2"><div class="text-amber-300 text-sm">❓ ${esc(r.ask)}</div>`;
  if (r.status === 'answered') return h + `<div class="text-emerald-300 text-sm ml-4">→ ${esc(r.answer)}</div></div>`;
  return h + reqAnswerHtml(c, r) + '</div>';
}

function askAnswerHtml(c) {
  const a = askOf(c) || {};
  const opts = a.options || [];
  const sug = a.suggested || '';
  const isSug = o => sug && (sug === optLabel(o) || (typeof o !== 'string' && (sug === o.id || sug === o.v || sug === optVal(o))));
  let h = '<div class="flex flex-wrap gap-1.5 mt-1.5 ml-4">';
  opts.forEach((o, i) => {
    const s = isSug(o);
    h += `<button class="ask-opt text-xs ${s ? 'bg-emerald-800 hover:bg-emerald-700 ring-1 ring-emerald-400 font-semibold' : 'bg-amber-800/70 hover:bg-amber-700'} rounded px-2 py-1" data-id="${esc(c.id)}" data-opt="${i}">${s ? '★ ' : ''}${esc(optLabel(o))}</button>`;
  });
  h += `<input class="ask-in flex-1 min-w-[100px] bg-slate-900 border border-slate-700 rounded px-1.5 py-1 text-xs" data-id="${esc(c.id)}" placeholder="other…">` +
       `<button class="ask-btn text-xs bg-slate-700 hover:bg-slate-600 rounded px-2" data-id="${esc(c.id)}">↵</button></div>`;
  return h;
}

function askHtml(c) {
  const a = askOf(c);
  if (!a) return '';
  let h = `<div class="mt-2"><div class="text-amber-300 text-sm">❓ ${esc(a.question)}</div>`;
  if (a.status === 'answered') return h + `<div class="text-emerald-300 text-sm ml-4">→ ${esc(a.answer || '')}</div></div>`;
  return h + askAnswerHtml(c) + '</div>';
}

// 'Needs Tony' band — every open request/ask across all cards in one
// pass. Rows carry the same controls as the modal; a click posts
// /respond, flashes "✓ answered", then the row drops (board-decisions-inbox).
function nyItems() {
  const items = [];
  const covered = new Set();
  for (const c of (DATA ? DATA.cards : [])) {
    for (const r of c.requests || [])
      if (r.status !== 'answered' || nyFlash[c.id + '|' + r.id]) {
        items.push({c, r});
        covered.add(c.id);
      }
    if (askOpen(c) || nyFlash[c.id + '|ask']) {
      items.push({c, ask: true});
      covered.add(c.id);
    }
    // queue-truth: the write door parks human-owned/unserved work at
    // awaiting_action instead of action.status=queued — surface it here
    // with owner + reason + next action, or the card is invisible on
    // Board while GET /queue reports it under human_waiting.
    const a = c.action || {};
    const inflight = ['queued', 'running', 'claimed', 'starting',
                      'verifying', 'stalled'].includes(a.status || '');
    if (c.awaiting_action && (c.column || 'backlog') !== 'done'
        && !inflight && !covered.has(c.id))
      items.push({c, wait: true});
    // classic-parity rows (render-board.py needsYou()): stale review /
    // stale claim / failed dispatch surface here too, independent of
    // the covered set — they are different signals, not duplicate asks
    const col = c.column || 'backlog';
    if (col === 'review') {
      const t = reviewSince(c);
      if (!isVerified(c).ok && !isNaN(t) && Date.now() - t > 24 * 3600e3)
        items.push({c, staleReview: Math.round((Date.now() - t) / 3600e3)});
    }
    if (col === 'doing') {
      const cs = tsOf((c.claim || {}).since);
      if (!isNaN(cs) && Date.now() - cs > 72 * 3600e3)
        items.push({c, staleClaim: Math.round((Date.now() - cs) / 3600e3)});
    }
    const st = a.status;
    if (st === 'failed' || st === 'error') items.push({c, failed: true});
  }
  return items;
}

// wait reason/owner/next — mirrors board-api queue_wait_reason +
// _wait_kind so Board labels human-waiting the same way GET /queue does.
function waitInfoAct(a) {
  a = a || {};
  const ex = a.executor || '', ln = a.lane || '', t = a.type || 'dispatch';
  if (ex === 'manual' || ln === 'manual' || t === 'manual') {
    const reason = ex === 'manual' ? 'action.executor=manual'
      : ln === 'manual' ? 'action.lane=manual' : 'action.type=manual';
    return {kind: 'human', owner: 'tony',
      reason: reason + ' — Tony\'s hands, not runner-dispatchable',
      next: 'human decision — do it manually, then close or re-spec'};
  }
  if (!['dispatch', 'container', 'script'].includes(t))
    return {kind: 'unserved', owner: 'chaba',
      reason: 'action.type=' + t + ' has no unattended executor',
      next: 'fix action.type/executor/lane or declare a served lane'};
  return {kind: 'triage', owner: 'tony',
    reason: 'flagged awaiting_action — needs triage',
    next: 'queue it, spec+arm an action, or close'};
}

function waitInfo(c) { return waitInfoAct(c.action); }

// ---- classic-parity helpers (ported from render-board.py classic.html) ----
// 'verified' signals incl. the auto-merge comm — bare /merged/ would match
// "unmerged commits remain", so require 'merged into'|'auto-merged'; the
// pushed-SHA arm requires >=1 hex letter so timestamps don't count.
// NOTE: the slim poll caps comms at a 3-entry tail, so the comms
// heuristic only sees recent entries — action.verified (merge-guard)
// stays authoritative; a stale tail can false-positive a stale-review
// row, which the ✔ verify button clears on the next poll.
const TRUST_RE = /verif|auto-merged|merged into|confirm|works|lgtm|tested|checks out|(?<!not )(?<!n't )pushed\b[^.\n]{0,60}\b(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b/i;
function isVerified(c) {
  const v = (c.action || {}).verified;
  if (v !== undefined && v !== null)
    return {ok: v === true || v === 'true',
             how: 'action.verified=' + v + ' (merge-guard)'};
  const hit = (c.comms || []).find(m => TRUST_RE.test(m.text || ''));
  return {ok: !!hit,
          how: hit ? 'comms heuristic: ' + String(hit.text).slice(0, 80)
                   : 'no verification entry in comms'};
}
const REVIEW_RE = /(?:->|→|—|–)\s*review\b/i;
function tsOf(s) {
  const m = String(s || '').match(/^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?/);
  return m ? Date.parse(m[1] + 'T' + (m[2] || '00:00') + ':00+07:00') : NaN;
}
function reviewSince(c) {
  let t = tsOf(c.updated);
  for (const m of c.comms || [])
    if (REVIEW_RE.test(m.text || '')) { const d = tsOf(m.at); if (!isNaN(d)) t = d; }
  if (isNaN(t))
    for (const m of c.comms || []) { const d = tsOf(m.at); if (!isNaN(d) && (isNaN(t) || d > t)) t = d; }
  return t;
}

// action-state buttons per needs-you row — port of classic actBtns().
// .abtn is handled by the delegated document click listener (same
// /action POST as drag-move/detail-panel buttons).
function actBtnsHtml(c) {
  const a = c.action || {};
  const st = a.status || 'idle';
  const id = esc(c.id);
  const B = 'abtn text-xs rounded px-2 py-0.5';
  let h = '';
  if (st === 'queued')
    h += `<button class="${B} bg-amber-700 hover:bg-amber-600" data-id="${id}" data-do="hold">⏳ queued — cancel</button> `;
  else if (['running', 'claimed', 'starting', 'verifying'].includes(st))
    h += `<span class="text-xs bg-sky-800/70 text-sky-200 rounded px-1.5 py-0.5">⚙ ${esc(st)}${a.task_id ? ' ' + esc(String(a.task_id).slice(0, 20)) : ''}</span> `;
  else if (st === 'done')
    h += `<button class="${B} bg-emerald-800 hover:bg-emerald-700 text-white" data-id="${id}" data-do="close">✔ Close</button> ` +
         `<button class="${B} bg-slate-700 hover:bg-slate-600" data-id="${id}" data-do="retry">↺ retry</button> `;
  else if (st === 'failed' || st === 'error' || st === 'stalled')
    h += `<button class="${B} bg-red-800 hover:bg-red-700 text-white" data-id="${id}" data-do="retry">↺ Retry</button> `;
  else if (a.type)
    h += `<button class="${B} bg-sky-700 hover:bg-sky-600 text-white" data-id="${id}" data-do="queue" title="queue for dispatch — repo defaults to chaba unless action.repo is set">${esc(a.button || '▶ Start')}</button> `;
  else if (!['doing', 'done', 'verified', 'review'].includes(c.column || 'backlog'))
    h += `<button class="${B} bg-sky-700 hover:bg-sky-600 text-white" data-id="${id}" data-do="queue" title="queue for dispatch — repo defaults to chaba unless action.repo is set">▶ Queue</button> `;
  return h;
}

function nyItemKey(it) {
  const k = it.wait ? 'wait' : it.ask ? 'ask' : it.r ? it.r.id
    : it.staleReview != null ? 'stale-review'
    : it.staleClaim != null ? 'stale-claim' : 'failed';
  return it.c.id + '|' + k;
}

function nyItemHtml(it) {
  const c = it.c;
  const head = `<button class="ny-card text-sm font-medium text-sky-300 hover:text-sky-200 underline underline-offset-2" data-id="${esc(c.id)}">${esc(c.title || c.id)}</button>` +
    `<span class="text-[10px] text-slate-500">${esc(c.id)} · ${esc(c.column || 'backlog')}</span>`;
  const btns = actBtnsHtml(c);
  if (it.wait) {
    const w = waitInfo(c);
    const a = c.action || {};
    // classic queueBtn logic: only a dispatchable armed action gets
    // "▶ queue it" — human-owned/unserved waits get the note instead
    const dispatchable = w.kind === 'triage' && a.type
      && !['queued', 'running'].includes(a.status || '');
    const act = dispatchable
      ? `<button class="abtn text-xs bg-sky-700 hover:bg-sky-600 text-white rounded px-2 py-0.5" data-id="${esc(c.id)}" data-do="queue">▶ queue it</button>`
      : `<span class="text-xs text-slate-500">${w.kind === 'triage' ? 'no action armed — spec one or triage manually' : 'not runner-dispatchable'}</span>`;
    return `<div class="border border-sky-700/40 rounded p-2 bg-sky-950/20">` +
      `<div class="flex items-baseline gap-2 flex-wrap">${head}` +
      `<span class="text-xs text-slate-400">owner: ${esc(w.owner)}</span>${act}</div>` +
      `<div class="text-sm text-sky-200 mt-1">⏸ ${esc(w.reason)}</div>` +
      `<div class="text-xs text-slate-400 mt-0.5">next: ${esc(w.next)}</div></div>`;
  }
  if (it.staleReview != null)
    return `<div class="border border-violet-700/40 rounded p-2 bg-violet-950/20">` +
      `<div class="flex items-center gap-2 flex-wrap">${head}` +
      `<span class="text-sm text-violet-200">in review ${it.staleReview}h — no verification entry</span>` +
      `<button class="ny-verify text-xs bg-emerald-800 hover:bg-emerald-700 text-white rounded px-2 py-0.5" data-id="${esc(c.id)}" title="post a 'verified' comment — the merge-guard/heuristic then clears this row">✔ verify</button>` +
      `${btns}</div></div>`;
  if (it.staleClaim != null)
    return `<div class="border border-slate-600/60 rounded p-2 bg-slate-800/40">` +
      `<div class="flex items-center gap-2 flex-wrap">${head}` +
      `<span class="text-sm text-slate-300">claim ${it.staleClaim}h old — reclaimable per doing SLA</span>` +
      `${btns}</div></div>`;
  if (it.failed) {
    const res = (c.action || {}).result;
    const st = (c.action || {}).status || 'failed';
    return `<div class="border border-red-700/40 rounded p-2 bg-red-950/20">` +
      `<div class="flex items-center gap-2 flex-wrap">${head}` +
      `<span class="text-sm text-red-300">dispatch ${esc(st)}</span>` +
      `${btns}</div>` +
      (res ? `<div class="text-xs text-slate-400 mt-1">${esc(String(res).slice(0, 160))}</div>` : '') +
      `</div>`;
  }
  const key = nyItemKey(it);
  if (nyFlash[key])
    return `<div class="border border-emerald-700/50 rounded p-2 bg-emerald-950/30">` +
      `<div class="flex items-baseline gap-2 flex-wrap">${head}</div>` +
      `<div class="text-sm text-emerald-300 mt-1">✓ ${esc(it.ask ? askOf(c).question : it.r.ask)} → ${esc((pendingAns[key] || {}).answer || '')}</div></div>`;
  const askLine = `<div class="text-sm text-amber-200 mt-1">❓ ${esc(it.ask ? askOf(c).question : it.r.ask)}</div>`;
  const ctrl = it.ask ? askAnswerHtml(c) : reqAnswerHtml(c, it.r);
  return `<div class="border border-amber-700/40 rounded p-2 bg-amber-950/30">` +
    `<div class="flex items-baseline gap-2 flex-wrap">${head}</div>${askLine}${ctrl}` +
    (btns ? `<div class="flex flex-wrap gap-1.5 mt-1.5 ml-4">${btns}</div>` : '') +
    `</div>`;
}

// lanes panel (board2-lanes-panel-single-pane-for-queue-aa9eed) —
// read-only one-glance lane state: per-lane queue depth, inflight,
// brake countdown, devin-lane caps, free_lane->devin leak count.
// Data: GET /queue + /devin-lane + /brake, all fail-soft, 30s cadence.
let lanesData = {q: null, dl: null, br: null, err: 0};
// dock content cache — colHtml re-emits the doing column's dock shells on
// every board swap; carrying the last rendered html + sig in JS (not on the
// element, which is recreated) lets the sig guard skip the repaint when
// nothing changed, so board swaps no longer blank+refill the docks
let lanesDockHtml = '', lanesSig = '';
let fleetDockHtml = '', fleetSig = '';
async function pollLanes() {
  try {
    // board4 adds three cheap reads for the fleet dock: /health (api
    // uptime + outbox/wp-write vitals), /lock-stats (held locks) and
    // /fleet-vitals (latest host-vitals snapshot — load/mem/disk per
    // host from the fleet-status producer, ~30min cadence on idc03)
    const extra = B4 ? [getApi('/health'), getApi('/lock-stats'),
                        getApi('/fleet-vitals')] : [];
    const [q, dl, br, ...rest] = await Promise.all([
      getApi('/queue'), getApi('/devin-lane'), getApi('/brake'), ...extra]);
    lanesData = {q, dl, br, hlth: rest[0] || null,
                 locks: rest[1] || null, fv: rest[2] || null, err: 0};
  } catch (e) { lanesData.err++; }
  renderLanes();
  if (B4) renderFleet();
}
function renderLanes() {
  const el = document.getElementById('lanes-panel');
  if (!el) return;
  const collapsed = panelCollapsed.lanes;
  const cls = 'dock' + (collapsed ? ' collapsed' : '');
  if (el.className !== cls) el.className = cls;
  const {q, dl, br} = lanesData;
  const queued = (q && Array.isArray(q.queued)) ? q.queued : [];
  const hosts = (q && q.hosts && typeof q.hosts === 'object') ? q.hosts : {};
  // group queued depth by effective executor (not mislabeling unset lane as free_lane)
  const exCounts = {}, stuckCounts = {};
  let leaks = 0, totalStuck = 0;
  for (const c of queued) {
    const ex = effExec(c);
    exCounts[ex] = (exCounts[ex] || 0) + 1;
    if (Array.isArray(c.eligible) && c.eligible.length === 0) {
      stuckCounts[ex] = (stuckCounts[ex] || 0) + 1;
      totalStuck++;
    }
    const a = c.action || {};
    if (a.lane === 'free_lane' && a.executor === 'devin') leaks++;
  }
  const nowS = Date.now() / 1000;
  let html = '';
  // brake banner first — the thing most often missed
  const brakes = [];
  if (dl && dl.brake && dl.brake.until && dl.brake.until > nowS)
    brakes.push({fam: 'devin', until: dl.brake.until, sig: dl.brake.sig || '', by: dl.brake.by || ''});
  if (br && br.families) for (const [fam, b] of Object.entries(br.families)) {
    if (b && b.until && b.until > nowS && fam !== 'devin')
      brakes.push({fam, until: b.until, sig: b.sig || '', by: b.by || ''});
  }
  for (const b of brakes) {
    // 5m-quantized — a per-minute countdown ticked the lanes sig every
    // pollLanes (board5 flash fix, same class as the age ticks)
    const mins = Math.max(5, Math.round((b.until - nowS) / 300) * 5);
    html += `<div class="border border-red-700/50 rounded p-2 mb-1.5 bg-red-950/30 text-xs text-red-200">` +
      `⛔ <b>${esc(b.fam)}</b> brake ${esc(b.sig)} — ${mins}m left${b.by ? ' · by ' + esc(b.by) : ''}</div>`;
  }
  // devin semaphore summary (fixes stats.days[today] lookup + surfaces would_deny)
  const dayStats = (dl && dl.stats && dl.stats.days && dl.stats.today)
    ? dl.stats.days[dl.stats.today] : null;
  // retry hint: trickle-slot denials retry in seconds, holds in hours —
  // show the unit that matches instead of always rounding to hours
  const fmtRetry = (s) => {
    const n = Number(s) || 0;
    if (n <= 0) return '';
    return n >= 3600 ? '~' + Math.round(n / 3600) + 'h'
                     : '~' + Math.max(1, Math.round(n / 60)) + 'm';
  };
  if (dl && dl.ok !== false) {
    const inflight = dl.inflight || 0;
    const deny = dl.would_deny || '';
    const denyRetry = fmtRetry(dl.retry_after_s);
    // daily spend budget (soft-throttle card): spent = completed+failed;
    // throttled = over budget, lane trickles at claim_cap=1
    const spent = (typeof dl.daily_spent === 'number') ? dl.daily_spent
      : ((dl.today_completed || 0) + (dl.today_failed || 0));
    const budget = (dl.daily_completed_cap > 0)
      ? ` · spend <b>${spent}/${dl.daily_completed_cap}</b>` : '';
    const trickle = dl.throttled
      ? `<span class="px-1 rounded bg-amber-950/70 border border-amber-700/60 text-amber-200 text-[10px] whitespace-nowrap" title="daily spend budget spent — lane trickles 1 session at a time (DAY_CAP is the hard bound)">trickle 1</span>` : '';
    html += `<div class="text-[11px] text-slate-300 mb-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5">` +
      `<span class="whitespace-nowrap">devin sem: cap <b>${dl.cap}</b>` +
      (dl.effective_cap !== dl.cap ? ` → <b class="text-amber-300">${dl.effective_cap}</b>` : '') +
      ` · inflight <b>${inflight}</b>${budget}</span>` +
      trickle +
      (dayStats && dayStats.rate_limits ? `<span class="text-amber-300 whitespace-nowrap">${dayStats.rate_limits} 429s</span>` : '') +
      (deny ? `<span class="px-1 rounded bg-red-950/70 border border-red-700/60 text-red-200 text-[10px] whitespace-nowrap">⛔ ${esc(deny)}${denyRetry ? ' ' + denyRetry : ''}</span>` : '') +
      `</div>`;
  }
  // aggregate per-executor readiness + active runs from /ready meta
  const poolHosts = {}, poolHold = {}, poolAct = {}, poolCap = {}, poolMeta = {};
  const liveSeen = new Set();
  const liveRows = [];
  for (const [h, hb] of Object.entries(hosts)) {
    const hs = String(h).replace(/^tony-/, '');
    const m = (hb && hb.meta) || {};
    const mlanes = (m.lanes && typeof m.lanes === 'object') ? m.lanes : {};
    const hCap = (typeof m.cap === 'number' && m.cap > 0) ? m.cap : 0;
    const unavail = hb && hb.avail && hb.avail !== 'ok';
    if (!hb.stale && !unavail) {
      for (const [ln, info] of Object.entries(mlanes)) {
        if (info && info.ok) {
          (poolHosts[ln] || (poolHosts[ln] = [])).push(hs);
          if (hCap) poolCap[ln] = (poolCap[ln] || 0) + hCap;
          if (!poolMeta[ln] && (info.auth || info.model)) poolMeta[ln] = info;
        } else if (info && info.hold) {
          (poolHold[ln] || (poolHold[ln] = [])).push(hs);
        }
      }
    }
    for (const act of ((hb && hb.active) || [])) {
      const cid = act.id || '';
      const ex = act.ex || '';
      if (ex) poolAct[ex] = (poolAct[ex] || 0) + 1;
      if (cid) {
        liveSeen.add(cid);
        liveRows.push({cid, host: h, ex, unit: act.unit || ''});
      }
    }
  }
  const leases = (dl && Array.isArray(dl.leases)) ? dl.leases : [];
  for (const l of leases) {
    const cid = l.card || l.key || '';
    if (cid && !liveSeen.has(cid)) {
      liveSeen.add(cid);
      liveRows.push({cid, host: l.host || '?', ex: 'devin', unit: ''});
    }
  }
  // unified executor pool strip (clickable -> toggles ex:<name> filter)
  const corePools = ['antigravity', 'opencode', 'devin', 'claude'];
  const extraPools = Object.keys(exCounts).filter(k => !corePools.includes(k)).sort();
  const pools = corePools.concat(extraPools);
  const curEx = activeExFilter();
  if (B5) {
    // lane table (board5): one row per executor lane, sortable headers,
    // row click folds the old ex-pill filter into data-exfilter
    const brakeByFam = {};
    for (const b of brakes) brakeByFam[b.fam] = b;
    const rows = pools.map(p => {
      const metaInfo = poolMeta[p] || {};
      let gate = '', gcls = 'text-slate-500';
      const fb = brakeByFam[p];
      if (fb && fb.until > nowS) {
        const m = Math.max(5, Math.round((fb.until - nowS) / 300) * 5);
        gate = `brake ${fb.sig || ''} ${m}m`; gcls = 'text-red-300';
      }
      if (p === 'devin' && dl && dl.would_deny) {
        const rt = fmtRetry(dl.retry_after_s);
        gate = (gate ? gate + ' · ' : '') + dl.would_deny + (rt ? ' ' + rt : '');
        gcls = 'text-red-300';
      } else if (p === 'devin' && dl && dl.throttled) {
        // over the daily spend budget but a trickle slot is free —
        // surface the pressure proactively, not only on denial
        gate = (gate ? gate + ' · ' : '') + 'daily cap — trickle 1';
        gcls = 'text-amber-300';
      }
      if (p === 'devin' && dayStats && dayStats.rate_limits)
        gate = (gate ? gate + ' · ' : '') + dayStats.rate_limits + '×429';
      return {p, qn: exCounts[p] || 0, sn: stuckCounts[p] || 0,
              an: poolAct[p] || (p === 'devin' && dl ? (dl.inflight || 0) : 0),
              cap: poolCap[p] || 0,
              ready: (poolHosts[p] || []).slice().sort(),
              hold: poolHold[p] || [], gate, gcls,
              model: metaInfo.model || '', auth: metaInfo.auth || ''};
    });
    const lth = (key, label, right, tip) =>
      `<th data-lsort="${key}" class="pr-2 font-normal cursor-pointer select-none hover:text-slate-300${right ? ' text-right' : ''}" title="${esc(tip || 'click to sort')}">${label}${laneSortKey === key ? (laneSortDir > 0 ? ' ▲' : ' ▼') : ''}</th>`;
    const sval = {
      lane: r => (EX_LABEL[r.p] || r.p).toLowerCase(),
      q: r => r.qn, stuck: r => r.sn, act: r => r.an,
      ready: r => r.ready.length, hold: r => r.hold.length,
      gate: r => r.gate, model: r => r.model,
    };
    const sorted = rows.slice().sort((a, b) => {
      if (laneSortKey && sval[laneSortKey]) {
        const va = sval[laneSortKey](a), vb = sval[laneSortKey](b);
        const c = (typeof va === 'string')
          ? va.localeCompare(String(vb)) : (va || 0) - (vb || 0);
        return c * laneSortDir || a.p.localeCompare(b.p);
      }
      return (b.qn - a.qn) || (b.sn - a.sn) || a.p.localeCompare(b.p);
    });
    html += '<div class="mt-0.5 overflow-x-auto"><table class="w-full text-[11px] leading-4">' +
      '<thead><tr class="text-slate-500 text-left whitespace-nowrap">' +
      lth('lane', 'lane', false, 'click row to filter board by executor — click header to sort') +
      lth('q', 'q', true, 'queued cards on this lane — click to sort') +
      lth('stuck', '0elig', true, 'queued with eligible=[] (dead-lettered) — click to sort') +
      lth('act', 'act', true, 'live claims (n/cap) — click to sort') +
      lth('ready', 'ready', false, 'hosts reporting lane ok — click to sort') +
      lth('hold', 'hold', false, 'hosts in billing/lane hold — click to sort') +
      lth('gate', 'gate', false, 'lane gate: devin daily_cap/would-deny · provider brake · 429s — click to sort') +
      lth('model', 'model', false, 'default model/auth — click to sort') +
      '</tr></thead><tbody>';
    for (const r of sorted) {
      const g = EX_GLYPH[r.p];
      const lbl = EX_LABEL[r.p] || r.p;
      const on = curEx === r.p;
      const tip = [`click to filter board by ex:${r.p}`,
        `${r.qn} queued`, `${r.an} active`,
        r.sn ? `${r.sn}/${r.qn} unclaimable (eligible=[])` : '',
        r.ready.length ? `ready: ${r.ready.join(', ')}` : '',
        r.hold.length ? `hold: ${r.hold.join(', ')}` : '',
        r.gate ? `gate: ${r.gate}` : '',
        (r.auth || r.model) ? `default: ${r.auth || '?'} · ${r.model}` : '',
      ].filter(Boolean).join(' · ');
      html += `<tr data-exfilter="${esc(r.p)}" class="border-t border-slate-800/60 cursor-pointer${on ? ' bg-sky-950/50' : r.sn ? ' bg-red-950/20' : ''}" title="${esc(tip)}">` +
        `<td class="pr-2 py-px whitespace-nowrap">${g ? `<span class="ex ${g[1]}" style="margin:0">${g[0]}</span> ` : ''}<b class="font-normal ${on ? 'text-sky-300' : 'text-slate-200'}">${esc(lbl)}</b></td>` +
        `<td class="pr-2 py-px text-right text-slate-300">${r.qn || ''}</td>` +
        `<td class="pr-2 py-px text-right ${r.sn ? 'text-red-300' : 'text-slate-600'}">${r.sn || ''}</td>` +
        `<td class="pr-2 py-px text-right text-sky-300">${r.an || ''}${r.cap ? '<span class="text-slate-500">/' + r.cap + '</span>' : ''}</td>` +
        `<td class="pr-2 py-px text-slate-400">${r.ready.length ? esc(r.ready.join(',')) : (r.hold.length ? '<span class="text-amber-300/80">hold</span>' : '')}</td>` +
        `<td class="pr-2 py-px text-slate-500">${r.hold.length || ''}</td>` +
        `<td class="pr-2 py-px ${r.gcls}">${esc(r.gate)}</td>` +
        `<td class="py-px text-slate-600 truncate max-w-[10rem]">${esc(r.model)}</td>` +
        `</tr>`;
    }
    html += '</tbody></table></div>';
  } else {
  html += '<div class="flex flex-wrap gap-1 mb-1">';
  for (const p of pools) {
    const qn = exCounts[p] || 0;
    const sn = stuckCounts[p] || 0;
    const g = EX_GLYPH[p];
    const lbl = EX_LABEL[p] || p;
    const ready = (poolHosts[p] || []).sort();
    const hold = poolHold[p] || [];
    const an = poolAct[p] || (p === 'devin' && dl ? (dl.inflight || 0) : 0);
    const metaInfo = poolMeta[p];
    const bits = [];
    if (ready.length) bits.push(ready.join(','));
    else if (hold.length) bits.push('hold');
    if (an) bits.push(an + (poolCap[p] ? '/' + poolCap[p] : ''));
    if (qn) bits.push(qn + 'q');
    const stuckHtml = (qn > 0 && sn > 0)
      ? `<span class="px-1 rounded text-[9px] bg-red-950/70 border border-red-700/60 text-red-200 whitespace-nowrap">${sn === qn ? '0 elig' : sn + ' stuck'}</span>`
      : '';
    const tipParts = [`click to filter board by ex:${p}`,
      `${qn} queued`, `${an} active`];
    if (sn) tipParts.push(`${sn}/${qn} unclaimable (eligible=[])`);
    if (ready.length) tipParts.push(`ready: ${ready.join(', ')}`);
    if (hold.length) tipParts.push(`billing hold: ${hold.join(', ')}`);
    if (metaInfo && metaInfo.model) tipParts.push(`default: ${metaInfo.auth || '?'} · ${metaInfo.model}`);
    html += `<button type="button" class="ex-pill${curEx === p ? ' on' : ''}" data-exfilter="${esc(p)}" title="${esc(tipParts.join(' · '))}">` +
      `${g ? `<span class="ex ${g[1]}" style="margin:0">${g[0]}</span>` : ''}` +
      `<span>${esc(lbl)}</span>` +
      (bits.length ? `<span class="text-slate-400 text-[9px]">${esc(bits.join(' '))}</span>` : '') +
      stuckHtml +
      `</button>`;
  }
  html += '</div>';
  }
  // stacked share bar grouped by effective executor
  const barNames = Object.keys(exCounts).sort();
  if (B4 && barNames.length) {
    const lt = barNames.reduce((s, ln) => s + exCounts[ln], 0);
    const bar = barNames.map(ln => {
      const col = EX_COLOR[ln] || '#64748b';
      return `<div style="width:${(exCounts[ln] / lt * 100).toFixed(1)}%;background:${col}" title="${esc(ln)} ${exCounts[ln]}"></div>`;
    }).join('');
    html += `<div class="mb-1" style="display:flex;height:5px;border-radius:3px;overflow:hidden;background:#1e293b">${bar}</div>`;
  }
  // all-executors live runs list (deduped /ready active[] + devin leases)
  if (liveRows.length) {
    html += '<div class="mt-0.5 mb-1">' + liveRows.slice(0, 6).map(r => {
      const short = r.cid.length > 38 ? r.cid.slice(0, 37) + '…' : r.cid;
      const g = EX_GLYPH[r.ex];
      return `<div class="text-[11px] text-sky-200 truncate" title="${esc(r.cid)} ${esc(r.unit || '')}">` +
        `${g ? `<span class="ex ${g[1]}">${g[0]}</span> ` : '▶ '}${esc(short)} ` +
        `<span class="text-slate-500">on ${esc(String(r.host || '?').replace(/^tony-/, ''))}</span></div>`;
    }).join('') +
      (liveRows.length > 6 ? `<div class="text-[10px] text-slate-600">+${liveRows.length - 6} more running</div>` : '') +
      '</div>';
  } else if (!queued.length) {
    html += '<div class="text-[11px] text-slate-600 italic">queue empty</div>';
  } else {
    const whyZero = [];
    if (totalStuck) whyZero.push(`${totalStuck} unclaimable`);
    if (dl && dl.would_deny) whyZero.push(`devin ${dl.would_deny}`);
    if (brakes.length) whyZero.push(`${brakes.length} brake${brakes.length > 1 ? 's' : ''}`);
    html += `<div class="text-[11px] text-amber-300/90 mt-0.5">⏸ 0 active across fleet` +
      (whyZero.length ? ` · ${esc(whyZero.join(' · '))}` : '') + `</div>`;
  }
  if (leaks) {
    const leakOn = /(?:^|\s)leak:knb2301(?:\s|$)/i.test(String(q || ''));
    html += `<button type="button" data-leakfilter="knb2301" class="text-left text-xs ${leakOn ? 'text-amber-100 underline' : 'text-amber-300 hover:underline'} mt-1 cursor-pointer bg-transparent border-0 p-0" title="click to filter board to free_lane cards pinned executor=devin">⚠ ${leaks} free_lane card${leaks > 1 ? 's' : ''} pinned executor=devin (KNB-2301 leak)</button>`;
  }
  // per-host runner readiness strip (board2/3 only — board4 uses Fleet dock)
  if (!B4 && q && q.hosts && typeof q.hosts === 'object') {
    const hs = Object.entries(q.hosts).map(([name, h]) => {
      const act = (h.active || []).length;
      const stale = h.stale;
      const cls = stale ? 'text-red-400' : (act ? 'text-emerald-300' : 'text-slate-400');
      const dotc = stale ? '●' : (act ? '●' : '○');
      return `<span class="${cls}" title="${esc(name)}: ${stale ? 'heartbeat STALE' : 'heartbeat ok'}, ${act} active dispatch${act === 1 ? '' : 'es'}">${dotc} ${esc(name.replace('tony-', ''))}${act ? ' ' + act : ''}</span>`;
    }).join(' ');
    html += `<div class="text-[11px] mt-1 flex flex-wrap gap-x-2 gap-y-0.5">${hs}</div>`;
  }
  const hw = q && Array.isArray(q.human_waiting) ? q.human_waiting.length : 0;
  if (hw) {
    if (B4) {
      const kinds = {};
      for (const w of q.human_waiting) {
        const k = w.owner || w.kind || '?';
        kinds[k] = (kinds[k] || 0) + 1;
      }
      const det = Object.entries(kinds).map(([k, n]) => `${n} ${esc(k)}`).join(' · ');
      html += `<div class="text-[11px] text-slate-500 mt-1">${hw} waiting — ${det} (see Needs Tony)</div>`;
    } else {
      html += `<div class="text-[11px] text-slate-500 mt-1">${hw} human-waiting (see Needs Tony)</div>`;
    }
  }
  if (lanesData.err) html += `<div class="text-[10px] text-slate-600 mt-1">lane read failing — showing last good</div>`;
  const total = queued.length + brakes.length;
  const full = dockHeadHtml('Lanes', total, collapsed,
    'executor/lane state at one glance — ready pools, caps, active runs, click pill to filter (read-only, 30s refresh)') +
    `<div class="dock-body">${html}</div>`;
  if (lanesSig === full) return;
  lanesSig = full; lanesDockHtml = full;
  el.innerHTML = full;
}

__B4_BLOCK__

function renderNeedsYou() {
  const el = document.getElementById('needs-you');
  if (!el) return;
  const items = nyItems();
  const n = items.filter(it => !nyFlash[nyItemKey(it)]).length;
  const collapsed = panelCollapsed.ny;
  const cls = 'dock' + (collapsed ? ' collapsed' : '');
  if (el.className !== cls) el.className = cls;
  const html =
    dockHeadHtml('Needs Tony', n, collapsed,
      'click to ' + (collapsed ? 'expand' : 'collapse') +
      ' — every open request/ask across all cards') +
    `<div class="dock-body" id="ny-body">` +
    (items.length
      ? items.map(nyItemHtml).join('')
      : '<div class="text-[11px] text-slate-600 italic px-1 py-2">✓ no pending decisions</div>') +
    `</div>`;
  // flash fix (2026-12-22): rebuilding innerHTML on every 10s poll made
  // the whole band blink. The rendered markup IS the signature — ids,
  // statuses, answers and open-request counts all feed into it — so an
  // identical string means nothing Tony can see changed; skip the DOM
  // rewrite entirely (same trick as renderTicker's dataset.sig).
  if (el.dataset.nysig === html) return;
  el.dataset.nysig = html;
  // preserve scroll + in-progress free-text answers + focus across the
  // rewrite (the 10s poll must not eat a half-typed answer)
  const oldBody = document.getElementById('ny-body');
  const st = oldBody ? oldBody.scrollTop : 0;
  const vals = {};
  let focus = null;
  el.querySelectorAll('.rq-in,.ask-in').forEach(i => {
    const k = i.dataset.id + '|' + (i.dataset.rq || 'ask');
    vals[k] = i.value;
    if (document.activeElement === i) focus = k;
  });
  el.innerHTML = html;
  const nb = document.getElementById('ny-body');
  if (nb) nb.scrollTop = st;
  // head clicks handled by the delegated document listener
  el.querySelectorAll('.rq-in,.ask-in').forEach(i => {
    const k = i.dataset.id + '|' + (i.dataset.rq || 'ask');
    if (k in vals) {
      i.value = vals[k];
      if (focus === k) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
    }
  });
}

// record a successful /respond: flag it so stale polls can't resurrect
// the row, update the in-memory copy, flash the band row, then drop it
function markAnswered(cid, rid, answer) {
  const key = cid + '|' + rid;
  pendingAns[key] = {answer, at: Date.now()};
  nyFlash[key] = true;
  const c = DATA && DATA.cards.find(x => x.id === cid);
  if (c) {
    if (rid === 'ask') {
      const a = askOf(c);
      if (a) { a.status = 'answered'; a.answer = answer; }
    } else {
      const r = (c.requests || []).find(x => String(x.id) === String(rid));
      if (r) { r.status = 'answered'; r.answer = answer; }
    }
  }
  toast('answer saved: ' + answer);
  renderBoard();
  setTimeout(() => { delete nyFlash[key]; renderNeedsYou(); }, 1600);
}

// cards.json regen lags a /respond write by up to a render tick — replay
// locally recorded answers onto stale reads; drop confirmed/expired keys
function healPending() {
  const t = Date.now();
  for (const [k, v] of Object.entries(pendingAns)) {
    const i = k.indexOf('|');
    const c = DATA.cards.find(x => x.id === k.slice(0, i));
    const rid = k.slice(i + 1);
    let confirmed = false;
    if (c) {
      if (rid === 'ask') {
        const a = askOf(c);
        if (a && a.status === 'answered') confirmed = true;
        else if (a) { a.status = 'answered'; a.answer = v.answer; }
      } else {
        const r = (c.requests || []).find(x => String(x.id) === rid);
        if (r && r.status === 'answered') confirmed = true;
        else if (r) { r.status = 'answered'; r.answer = v.answer; }
      }
    }
    if (confirmed || t - v.at > 10 * 60e3) delete pendingAns[k];
  }
}

async function getApi(path) {
  try { const r = await fetch(API + path, {cache:'no-store'}); return await r.json(); }
  catch (e) { return {ok:false, error:String(e)}; }
}

// all interactive controls — one delegated listener survives poll
// re-renders: per-element onclick handlers get orphaned when innerHTML
// swaps between wiring and the user's click (2026-10-22: dead col-head
// clicks, dead option buttons). Order matters: specific controls before
// the .card catch-all.
document.addEventListener('click', async (e) => {
  if (e.target.id === 'dmodal') { closePanel(); return; }  // scrim dismiss
  if (e.target.id === 'rail-backdrop') {
    // mobile overlay dismiss — same role the old modal backdrop played
    if (sel) closePanel();
    setRail(false);
    return;
  }
  let el = e.target.closest('.rq-opt');
  if (el) {
    const r = await api('/respond', {id: el.dataset.id, request_id: el.dataset.rq, answer: el.dataset.val});
    if (r && r.ok === false) { toast(r.error || 'refused'); return; }
    markAnswered(el.dataset.id, el.dataset.rq, el.dataset.val);
    return;
  }
  el = e.target.closest('.rq-btn');
  if (el) {
    const inp = el.parentElement.querySelector('.rq-in');
    if (!inp || !inp.value.trim()) return;
    const r = await api('/respond', {id: el.dataset.id, request_id: el.dataset.rq, answer: inp.value.trim()});
    if (r && r.ok === false) { toast(r.error || 'refused'); return; }
    markAnswered(el.dataset.id, el.dataset.rq, inp.value.trim());
    return;
  }
  el = e.target.closest('.ask-opt');
  if (el) {
    const r = await api('/respond', {id: el.dataset.id, option: Number(el.dataset.opt)});
    if (r && r.ok === false) { toast(r.error || 'refused'); return; }
    markAnswered(el.dataset.id, 'ask', el.textContent.trim().replace(/^★ /, ''));
    return;
  }
  el = e.target.closest('.ask-btn');
  if (el) {
    const inp = el.parentElement.querySelector('.ask-in');
    if (!inp || !inp.value.trim()) return;
    const r = await api('/respond', {id: el.dataset.id, text: inp.value.trim()});
    if (r && r.ok === false) { toast(r.error || 'refused'); return; }
    markAnswered(el.dataset.id, 'ask', inp.value.trim());
    return;
  }
  el = e.target.closest('.ny-card');
  if (el) { openPanel(el.dataset.id); return; }
  el = e.target.closest('.disk-tog');
  if (el) {
    diskOpen[el.dataset.col] = diskOpen[el.dataset.col] === false;
    localStorage.setItem('b2-disk', JSON.stringify(diskOpen));
    renderBoard();
    return;
  }
  el = e.target.closest('.auto-tog');
  if (el) {
    autoOpen[el.dataset.col] = !autoOpen[el.dataset.col];
    localStorage.setItem('b2-auto', JSON.stringify(autoOpen));
    renderBoard();
    return;
  }
  el = e.target.closest('.more-tog');
  if (el) {
    const mc = el.dataset.col;
    moreOpen.has(mc) ? moreOpen.delete(mc) : moreOpen.add(mc);
    localStorage.setItem('b2-more', JSON.stringify([...moreOpen]));
    renderBoard();
    return;
  }
  // ---- dock panels + card detail panel controls (delegated — they
  // live inside poll-re-rendered innerHTML, same as everything above) ----
  el = e.target.closest('.dock-x');
  if (el) { closePanel(); return; }
  el = e.target.closest('.dock-head');
  if (el) { toggleDock(el.closest('.dock')); return; }
  el = e.target.closest('.tk-head');
  if (el) { toggleTicker(); return; }
  el = e.target.closest('[data-leakfilter]');
  if (el) {
    const tok = 'leak:' + el.dataset.leakfilter;
    const parts = String(q || '').trim().split(/\s+/).filter(Boolean);
    const has = parts.some(t => t.toLowerCase() === tok);
    const next = has ? parts.filter(t => t.toLowerCase() !== tok)
                     : parts.filter(t => !/^leak:/i.test(t)).concat([tok]);
    q = next.join(' ');
    const qi = document.getElementById('q');
    if (qi) qi.value = q;
    localStorage.setItem('b2-q', q);
    renderBoard();
    renderLanes();
    return;
  }
  el = e.target.closest('[data-exfilter]');
  if (el) {
    const want = el.dataset.exfilter;
    const cur = String(q || '').trim().split(/\s+/).filter(t => t && !/^(?:ex|executor):/i.test(t));
    if (activeExFilter() !== want) cur.push('ex:' + want);
    q = cur.join(' ');
    const qi = document.getElementById('q');
    if (qi) qi.value = q;
    localStorage.setItem('b2-q', q);
    renderBoard();
    renderLanes();
    return;
  }
  el = e.target.closest('.act,.abtn');
  if (el && el.dataset.do && el.dataset.id) {
    const body = {id: el.dataset.id, do: el.dataset.do};
    if (el.dataset.do === 'queue') {
      const mbody = document.getElementById('dmodal-body');
      const pick = mbody ? mbody.querySelector(`.ex-pick[data-id="${CSS.escape(el.dataset.id)}"]`) : null;
      if (pick && pick.value) body.executor = pick.value;
    }
    const r = await api('/action', body);
    toast(r && r.ok === false ? (r.error || 'refused') : el.dataset.do + ' ok');
    await load();
    return;
  }
  el = e.target.closest('.ny-verify');
  if (el && el.dataset.id) {
    // classic parity: a 'verified' comm clears the stale-review row via
    // the TRUST_RE heuristic on the next poll
    const r = await api('/comment', {id: el.dataset.id, from: 'tony', text: 'verified'});
    if (r && r.ok === false) { toast(r.error || 'refused'); return; }
    toast('marked verified');
    await load();
    return;
  }
  el = e.target.closest('#cm-btn');
  if (el) {
    const cm = document.getElementById('cm');
    if (cm && cm.value.trim() && sel) {
      const r = await api('/comment', {id: sel, from: 'tony', text: cm.value.trim()});
      toast(r && r.ok === false ? (r.error || 'refused') : 'comment added');
      await load();
    }
    return;
  }
  el = e.target.closest('.card');
  if (el && el.dataset.id) openPanel(el.dataset.id);
});
// Enter inside answer/comment inputs submits the row's button
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter') return;
  const inp = e.target.closest && e.target.closest('.rq-in,.ask-in,#cm');
  if (!inp) return;
  const b = inp.parentElement.querySelector('.rq-btn,.ask-btn,#cm-btn');
  if (b) b.click();
});
// j/k walk the visible cards, Enter opens the detail panel, Esc peels
// one layer at a time (card → rail overlay → keyboard focus)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (!document.getElementById('mmodal').classList.contains('hidden')) { closeMusic(); return; }
    if (sel) { closePanel(); setRail(false); }
    else if (railOpen) setRail(false);
    else if (kbId) { kbId = null; kbClearFocus(); }
    return;
  }
  const t = e.target;
  if ((t && t.closest && t.closest('input,select,textarea,[contenteditable]'))
      || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === 'j' || e.key === 'J') { kbMove(1); e.preventDefault(); }
  else if (e.key === 'k' || e.key === 'K') { kbMove(-1); e.preventDefault(); }
  else if (e.key === 'Enter' && kbId
           && !(t.closest && t.closest('button,a'))) {
    openPanel(kbId); e.preventDefault();
  }
});
// .mv move-select lives in the detail panel — delegated 'change' so it
// survives poll re-renders like the click controls above
document.addEventListener('change', async (e) => {
  const mv = e.target.closest && e.target.closest('.mv');
  if (!mv || !mv.value || !mv.dataset.id) return;
  const c = DATA && DATA.cards.find(x => x.id === mv.dataset.id);
  if (!c) return;
  if (mv.value === (c.column || 'backlog')) return;
  const r = await api('/action', {id: mv.dataset.id, do: 'move', column: mv.value});
  toast(r && r.ok === false ? (r.error || 'refused') : 'moved');
  await load();
});

function field(label, v) {
  if (!v) return '';
  return `<div class="mt-3"><div class="text-[10px] uppercase tracking-wide text-slate-500 mb-1">${label}</div>` +
    `<div class="text-sm text-slate-200 whitespace-pre-wrap">${esc(v)}</div></div>`;
}

// elapsed since the card's `updated` stamp ('YYYY-MM-DD HH:MM' or ISO)
function ageStr(u) {
  const t = Date.parse(String(u || '').replace(' ', 'T'));
  if (!isFinite(t)) return '';
  const m = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (m < 60) return m + 'm ago';
  const h = Math.floor(m / 60);
  return h < 48 ? h + 'h ' + (m % 60) + 'm ago' : Math.floor(h / 24) + 'd ago';
}

// 'Activity' section in the detail popup (KNB-2976) — the "show more"
// half of the activity visual: everything the slim poll dropped plus
// run state, in one glanceable block.
function activityHtml(c) {
  const a = c.action || {};
  const cl = c.claim || {};
  const st = a.status || 'idle';
  const rows = [];
  const row = (k, v) => { if (v) rows.push({k, v: String(v)}); };
  row('status', st + (ACT_LIVE.includes(st) ? ' ●' : ''));
  row('runner', a.runner || cl.runner || '');
  row('task', a.task_id || cl.task_id || '');
  row('host', a.target_host || '');
  row('lane / executor', [a.lane, a.executor].filter(Boolean).join(' / '));
  row('model', a.model || '');
  row('attempts', a.attempts !== undefined ? String(a.attempts) : '');
  row('queued', a.queued_at || '');
  row('updated', c.updated ? c.updated + ' (' + ageStr(c.updated) + ')' : '');
  if (a.last_failure) row('last failure', String(a.last_failure).slice(0, 300));
  if (a.result) row('result', String(a.result).slice(0, 300));
  if (!rows.length) return '';
  return `<div class="mt-3"><div class="text-[10px] uppercase tracking-wide text-slate-500 mb-1">⚙ Activity</div>` +
    `<div class="cp-rows">` + rows.map(r =>
      `<div class="cp-rk">${esc(r.k)}</div><div class="cp-rv">${esc(r.v)}</div>`).join('') +
    `</div></div>`;
}

// respond panel (card respond-panel): the consolidated "what do you need
// from me" surface at the bottom of the card modal — open questions,
// the suggested verb (from close-assessments.json suggestions), every
// other status-valid verb, and a one-line why. All controls reuse the
// existing delegated handlers (.act/.abtn -> /action, .mv -> move,
// .rq-opt/.ask-opt -> /respond) — nothing here mutates directly.
function respondPanelHtml(c) {
  const a = c.action || {};
  const st = a.status || 'idle';
  const col = c.column || 'backlog';
  const sg = SUGGEST[c.id];
  const w = waitInfo(c);
  const asks = [];
  const ao = askOf(c);
  if (ao && ao.question && ao.status !== 'answered')
    asks.push({q: ao.question, ctl: askAnswerHtml(c)});
  for (const r of (c.requests || []))
    if (r.status !== 'answered')
      asks.push({q: r.ask, ctl: reqAnswerHtml(c, r)});
  const live = ['running', 'claimed', 'starting', 'verifying'].includes(st);
  const B = 'act abtn text-xs rounded px-2 py-1';
  const id = esc(c.id);
  let verbs = '';
  if (st === 'queued')
    verbs += `<button class="${B} bg-amber-700 hover:bg-amber-600 text-white" data-do="hold" data-id="${id}">⏳ cancel queue</button> `;
  else if (live)
    verbs += `<span class="text-xs text-sky-300 self-center">⚙ ${esc(st)} — runner owns it</span> `;
  else {
    if (['failed', 'error', 'stalled', 'done'].includes(st))
      verbs += `<button class="${B} bg-slate-700 hover:bg-slate-600" data-do="retry" data-id="${id}">↺ retry</button> `;
    if (col !== 'done')
      verbs += `<button class="${B} ${sg && sg.do === 'close' ? 'bg-teal-700 hover:bg-teal-600' : 'bg-emerald-800 hover:bg-emerald-700'} text-white" data-do="close" data-id="${id}">${sg && sg.do === 'close' ? '✓ safe-close' : '✓ close'}</button> `;
    if (!['human', 'unserved'].includes(w.kind)
        && !['queued', 'running', 'done'].includes(st)
        && (a.type || !['doing', 'done', 'verified', 'review'].includes(col)))
      verbs += `<button class="${B} ${sg && sg.do === 'queue' ? 'bg-sky-600 hover:bg-sky-500' : 'bg-sky-800 hover:bg-sky-700'} text-white" data-do="queue" data-id="${id}">▶ queue</button> `;
  }
  const mvSel = col !== 'done'
    ? `<select class="mv text-xs bg-slate-800 border border-slate-700 rounded px-2 py-1" data-id="${id}">` +
      `<option value="">move to…</option>` +
      (DATA.columns || []).map(x => `<option ${x.id === col ? 'selected' : ''}>${esc(x.id)}</option>`).join('') +
      `</select>` : '';
  const why = (sg && sg.reason)
    || (w && w.kind !== 'triage' ? (w.next || w.reason) : '')
    || (a.last_failure ? 'last failure: ' + String(a.last_failure).slice(0, 120) : '');
  if (!asks.length && !verbs && !mvSel && !why) return '';
  let h = `<div class="mt-4 border border-slate-700/60 rounded-lg bg-slate-900/40 p-3">` +
    `<div class="text-[10px] uppercase tracking-wide text-slate-400 mb-1.5">✋ respond</div>`;
  if (asks.length)
    h += `<div class="text-xs text-amber-300 mb-1">❓ ${asks.length} question${asks.length > 1 ? 's' : ''} need${asks.length > 1 ? '' : 's'} an answer</div>`;
  for (const q of asks)
    h += `<div class="text-xs text-slate-300 mb-0.5">· ${esc(q.q)}</div>` + q.ctl;
  if (sg)
    h += `<div class="text-[11px] mt-1 ${sg.do === 'close' ? 'text-teal-300' : 'text-amber-300'}">💡 suggested: <b>${esc(sg.label)}</b>${sg.reason ? ' — ' + esc(sg.reason) : ''}</div>`;
  if (verbs || mvSel)
    h += `<div class="flex flex-wrap gap-1.5 mt-2 items-center">${verbs}${mvSel}</div>`;
  if (why && !sg)
    h += `<div class="text-[10px] text-slate-500 mt-1">${esc(why)}</div>`;
  return h + '</div>';
}

function detailHtml(c) {
  const a = c.action || {};
  const ca = CLOSE_AS[c.id];
  let h = `<div class="flex items-start gap-3">
    <div class="flex-1"><div class="text-lg font-semibold">${esc(c.title)}</div>
    <div class="text-xs text-slate-500 mt-0.5">${c.ref?`<span class="text-sky-400 font-semibold">${esc(c.ref)}</span> · `:''}${esc(c.id)} · ${esc(c.column||'backlog')} ${c.priority?'· '+esc(c.priority):''}</div>
    <div class="mt-1 flex gap-1 flex-wrap">${badgeHtml(c, c.column || 'backlog')}</div></div>
    <div class="flex flex-col gap-1 items-end shrink-0">
      ${!['queued','running','done'].includes(a.status||'idle') && !['human','unserved'].includes(waitInfo(c).kind) && (a.type || !['doing','done','verified','review'].includes(c.column||'')) ? `<div class="flex items-center gap-1"><select class="ex-pick text-xs bg-slate-800 border border-slate-700 rounded px-1.5 py-1" data-id="${esc(c.id)}" title="executor override when queueing"><option value=""${!a.executor?' selected':''}>auto</option><option value="antigravity"${a.executor==='antigravity'?' selected':''}>✦ agy</option><option value="opencode"${a.executor==='opencode'?' selected':''}>🔧 opencode</option><option value="claude"${a.executor==='claude'?' selected':''}>🧠 claude</option><option value="devin"${a.executor==='devin'?' selected':''}>⚡ devin</option></select><button class="act text-xs bg-sky-700 hover:bg-sky-600 rounded px-2.5 py-1" data-do="queue" data-id="${esc(c.id)}" title="queue for dispatch — repo defaults to chaba unless action.repo is set">▶ Start</button></div>`:''}
      ${c.column !== 'done' ? `<button class="act text-xs ${ca ? 'bg-teal-700 hover:bg-teal-600' : 'bg-emerald-800 hover:bg-emerald-700'} rounded px-2.5 py-1" data-do="close" data-id="${esc(c.id)}">${ca ? '✓ safe-close' : '✓ close'}</button>`:''}
      <select class="mv text-xs bg-slate-800 border border-slate-700 rounded px-2 py-1" data-id="${esc(c.id)}">
        <option value="">move to…</option>
        ${(DATA.columns||[]).map(x=>`<option ${x.id===c.column?'selected':''}>${esc(x.id)}</option>`).join('')}
      </select>
    </div></div>`;
  if (ca) h += `<div class="text-[10px] text-teal-300/70 mt-1">assessment: close-candidate score ${ca.score}` +
    (ca.signals && ca.signals.length ? ` — ${esc(ca.signals.slice(0,3).join('; '))}` : '') + `</div>`;
  const sg = SUGGEST[c.id];
  if (sg) h += `<div class="text-[10px] text-amber-300/80 mt-1">suggested: <b>${esc(sg.label)}</b>` +
    (sg.reason ? ` — ${esc(sg.reason)}` : '') + `</div>`;
  if (c.brief) h += `<div class="mt-3 border-l-4 border-sky-400 bg-sky-900/25 rounded-r px-3 py-2">` +
    `<div class="text-[10px] uppercase tracking-wide text-sky-300/80 mb-0.5">In plain terms</div>` +
    `<div class="text-[15px] leading-snug text-sky-50 whitespace-pre-wrap">${esc(c.brief)}</div></div>`;
  if ((c.lab||{}).hypothesis) h += field('🧪 hypothesis', c.lab.hypothesis) + field('metric', c.lab.metric) + field('outcome', c.lab.outcome);
  h += activityHtml(c);
  h += field('note', c.note) + field('spec', c.spec) + field('verify', c.verify) + field('help', c.help);
  if (askOf(c)) h += askHtml(c);
  for (const r of (c.requests||[])) h += reqHtml(c, r);
  const atts = cardAttach(c);
  if (atts.length) {
    h += '<div class="mt-3"><div class="text-[10px] uppercase tracking-wide text-slate-500 mb-1">📎 Attachments</div>' +
      '<div class="flex flex-wrap gap-2">' + atts.map(thumbHtml).join('') + '</div></div>';
  }
  const log = (c.comms||[]).slice(-20);
  if (log.length) {
    h += '<div class="mt-4"><div class="text-[10px] uppercase tracking-wide text-slate-500 mb-1">Comms</div>' +
      log.map(m => `<div class="text-xs border-l-2 border-slate-700 pl-2 py-1"><span class="text-slate-500">${esc(m.at||m.ts||'')} · ${esc(m.from||m.who||'')}</span><br>${esc(m.text||m.msg||'')}${attachHtml(m.text||m.msg||'')}</div>`).join('') + '</div>';
  }
  h += respondPanelHtml(c);
  h += `<div class="flex gap-1.5 mt-4"><input id="cm" class="flex-1 bg-slate-900 border border-slate-700 rounded px-2 py-1.5 text-xs" placeholder="comment…">` +
       `<button id="cm-btn" class="text-xs bg-slate-700 hover:bg-slate-600 rounded px-3">Post</button></div>`;
  return h;
}

// lazy full-card cache (KNB-2976): the slim poll carries comms_tail=3 —
// the detail panel wants spec/verify/help + a longer comms tail, so the
// open card is fetched whole via GET /card/<id> and merged over the slim
// row. Refreshed when the card's `updated` moves or after 60s.
const detailFull = {}; // id -> {card, at}
function panelCard() {
  if (!DATA || !sel) return null;
  const slim = DATA.cards.find(x => x.id === sel);
  if (!slim) return null;
  const f = detailFull[sel];
  return f ? Object.assign({}, slim, f.card) : slim;
}
async function ensureDetail() {
  if (!sel || !DATA) return;
  const slim = DATA.cards.find(x => x.id === sel);
  if (!slim) return;
  const f = detailFull[sel];
  if (f && f.card.updated === slim.updated && Date.now() - f.at < 60000) return;
  const r = await getApi('/card/' + encodeURIComponent(sel) + '?comms_tail=40');
  if (r && r.card) {
    detailFull[sel] = {card: r.card, at: Date.now()};
    if (sel) renderPanel();
  }
}

// card detail popup (KNB-2976 follow-up, Tony 2026-12-22): clicks open
// #dmodal instead of the old side-rail detail dock. Same detailHtml
// body + lazy /card/<id> fetch; scrim/Esc/✕ dismiss. psig gates the
// body rewrite so quiet polls never disturb typing/scroll.
function renderPanel() {
  const el = document.getElementById('dmodal');
  const body = document.getElementById('dmodal-body');
  if (!el || !body) return;
  const c = panelCard();
  el.classList.toggle('hidden', !sel);
  if (!sel) { body.dataset.psig = ''; return; }
  const inVal = i => i.id === 'cm' ? 'cm' : i.dataset.id + '|' + (i.dataset.rq || 'ask');
  const vals = {};
  let focus = null, st = 0;
  st = body.scrollTop;
  body.querySelectorAll('.rq-in,.ask-in,#cm').forEach(i => {
    const k = inVal(i);
    vals[k] = i.value;
    if (document.activeElement === i) focus = k;
  });
  const phtml = c ? detailHtml(c)
    : `<div class="text-slate-600 text-[11px] italic p-2">card “${esc(sel)}” is not on the board</div>`;
  if (body.dataset.psig === phtml) return;
  body.dataset.psig = phtml;
  body.innerHTML = phtml;
  body.scrollTop = st;
  body.querySelectorAll('.rq-in,.ask-in,#cm').forEach(i => {
    const k = inVal(i);
    if (k in vals) {
      i.value = vals[k];
      if (focus === k) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
    }
  });
}

function openPanel(id) {
  sel = id;
  kbId = id;
  history.replaceState(null, '', '#card=' + id);
  renderPanel();
  void ensureDetail();
  kbClearFocus();
  const hit = kbCards().find(c => c.dataset.id === id);
  if (hit) hit.classList.add('kb-focus');
}
function closePanel() {
  sel = null;
  history.replaceState(null, '', location.pathname);
  renderPanel();
}

// music overlay — full-screen /apps/music/ embed. Sits above the card
// modal; Esc closes it first (see the keydown handler below).
function openMusic() {
  const el = document.getElementById('mmodal');
  const f = el.querySelector('iframe');
  if (!f.dataset.loaded) { f.src = '/apps/music/'; f.dataset.loaded = '1'; }
  el.classList.remove('hidden');
}
function closeMusic() {
  document.getElementById('mmodal').classList.add('hidden');
}
document.getElementById('music-btn').onclick = openMusic;
document.getElementById('mmodal').querySelector('.dock-x').onclick = closeMusic;
document.getElementById('mmodal').addEventListener('click', (e) => {
  if (e.target.id === 'mmodal') closeMusic();
});

async function api(path, body) {
  try {
    // 60s: writes serialize on the board-api flock which kanban-commit
    // holds across pull+push — 15s aborted mid-commit (broken pipe).
    const r = await fetch(API + path, {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body), signal: AbortSignal.timeout(60000)});
    return await r.json();
  } catch (e) { return {ok:false, error:String(e)}; }
}

function toast(msg) {
  const d = document.createElement('div');
  d.className = 'fixed bottom-8 right-3 bg-slate-800 border border-slate-600 rounded px-3 py-2 text-sm z-70';
  d.style.zIndex = 90;   // above #dmodal (z-80) — action toasts must show over the popup
  d.textContent = msg; document.body.appendChild(d);
  setTimeout(() => d.remove(), 2500);
}

// zoom: −/+ cycle card density compact ↔ normal ↔ full via #board class
function applyDensity() {
  const b = document.getElementById('board');
  b.classList.remove('d-compact', 'd-normal', 'd-full');
  b.classList.add('d-' + density);
  document.getElementById('density-lbl').textContent = density;
  localStorage.setItem('b2-density', density);
}
function zoom(dir) {
  const i = DENSITIES.indexOf(density);
  density = DENSITIES[(i + dir + DENSITIES.length) % DENSITIES.length];
  applyDensity();
}
document.getElementById('z-out').onclick = () => zoom(-1);
document.getElementById('z-in').onclick = () => zoom(1);

// columns menu: toggle the dropdown; checkboxes flip hiddenCols and rerender
const colMenu = document.getElementById('colmenu');
document.getElementById('cols-btn').onclick = (e) => {
  e.stopPropagation();
  renderColMenu();
  colMenu.classList.toggle('open');
};
document.addEventListener('click', (e) => {
  if (!colMenu.contains(e.target)) colMenu.classList.remove('open');
});
colMenu.addEventListener('change', (e) => {
  const id = e.target.dataset.col;
  if (!id) return;
  if (e.target.checked) {
    hiddenCols.delete(id);
  } else if (COLS.length - hiddenCols.size > 1) {
    hiddenCols.add(id);
  } else {
    e.target.checked = true;  // keep ≥1 column visible
    return;
  }
  saveCols();
  renderBoard();
});

document.getElementById('q').oninput = (e) => {
  q = e.target.value;
  localStorage.setItem('b2-q', q);
  renderBoard();
};
document.getElementById('ny-pill').onclick = () => {
  panelCollapsed.ny = false;
  savePanels();
  setRail(true);
  renderNeedsYou();
  const ny = document.getElementById('needs-you');
  if (ny) ny.scrollIntoView({behavior: 'smooth', block: 'nearest'});
};
// ☰ panels — mobile only (hidden on desktop via CSS); opens the rail
// overlay so the docked inspectors stay reachable on small screens
document.getElementById('rail-btn').onclick = () => setRail(!railOpen);
// drag divider between board and rail — width persists (b2-rail-w)
const railSplit = document.getElementById('rail-split');
railSplit.addEventListener('pointerdown', (e) => {
  e.preventDefault();
  try { railSplit.setPointerCapture(e.pointerId); } catch (err) {}
  railSplit.classList.add('drag');
  const move = (ev) => {
    railW = Math.min(RAIL_MAX, Math.max(RAIL_MIN, window.innerWidth - ev.clientX));
    applyRailW();
  };
  const up = () => {
    railSplit.classList.remove('drag');
    try { localStorage.setItem('b2-rail-w', String(railW)); } catch (err) {}
    railSplit.removeEventListener('pointermove', move);
    railSplit.removeEventListener('pointerup', up);
    railSplit.removeEventListener('pointercancel', up);
  };
  railSplit.addEventListener('pointermove', move);
  railSplit.addEventListener('pointerup', up);
  railSplit.addEventListener('pointercancel', up);
});
railSplit.addEventListener('dblclick', () => {
  railW = RAIL_DEF;
  applyRailW();
  try { localStorage.setItem('b2-rail-w', String(railW)); } catch (err) {}
});
// ?decisions=1 deep-link (report/notifier surfaces) — open the needs-you
// dock once
let decisionsLink = new URLSearchParams(location.search).has('decisions');

// 底部事件流：取全卡 comms 最近 30 条滚动展示；内容不变时不动 DOM，
// 让 -50% 无缝循环动画持续跑
function renderTicker() {
  const items = [];
  for (const c of (DATA ? DATA.cards : [])) for (const m of (c.comms || [])) {
    items.push({at: m.at || m.ts || '', id: c.id, from: m.from || m.who || '', text: m.text || m.msg || ''});
  }
  items.sort((a, b) => String(b.at).localeCompare(String(a.at)));
  const top = items.slice(0, 30);
  const track = document.getElementById('tk-track');
  if (!track) return;
  let html;
  if (!top.length) {
    html = '<span class="tk-item" style="opacity:.5">— no events —</span>';
  } else {
    html = top.map(it => {
      // comm texts can be paragraphs — untruncated they made a ~49k px
      // marquee whose px/s speed grew silently with content length (the
      // duration scaled with item COUNT, not width). Cap the text and
      // drive duration off measured pixels for a constant calm drift.
      const txt = String(it.text || '').replace(/\s+/g, ' ').slice(0, 90);
      return `<span class="tk-item" title="${esc(it.text || '').replace(/"/g, '&quot;')}"><b>${esc(it.at)}</b> ${esc(it.id)} · ${esc(it.from)} · ${esc(txt)}</span><span class="tk-sep">◆</span>`;
    }).join('');
  }
  if (track.dataset.sig === html) return;
  track.dataset.sig = html;
  track.innerHTML = top.length ? html + html : html;
  // constant ~40px/s regardless of content growth: duration = half the
  // (duplicated) track width / speed, clamped so tiny feeds still drift
  const half = track.scrollWidth / 2;
  track.style.animationDuration =
    Math.min(900, Math.max(90, Math.round(half / 40))) + 's';
}

// slim poll (KNB-2976): GET /cards?fields=…&comms_tail=3 returns the
// projected rows the board chrome needs (~tens of KB gzipped vs the
// ~9MB static dump). Falls back to the static cards.json when the API
// is unreachable — same DATA shape either way.
async function fetchSlimCards() {
  let all = [], offset = 0;
  for (let i = 0; i < 6; i++) {
    const r = await getApi('/cards?fields=' + SLIM_FIELDS +
      '&comms_tail=3&limit=1000&offset=' + offset);
    if (!r || r.ok === false || !Array.isArray(r.cards))
      throw new Error((r && r.error) || 'slim read failed');
    all = all.concat(r.cards);
    if (!r.truncated) break;
    offset += 1000;
  }
  return all;
}

// page-build self-heal for the slim path: ver.txt is a ~40-byte stamp
// the renderer writes next to index.html; a mismatch means the served
// page is stale — reload once to pick up new code.
async function checkVer() {
  try {
    const r = await fetch('ver.txt?t=' + Date.now(), {cache: 'no-store'});
    const t = (await r.text()).trim();
    if (t && t !== PAGE_VER) location.reload();
  } catch (e) {}
}

async function fetchDeltaCards() {
  const r = await getApi('/cards?fields=' + SLIM_FIELDS +
    '&comms_tail=3&limit=1000&since=' + encodeURIComponent(maxUpdated));
  if (!r || r.ok === false || !Array.isArray(r.cards))
    throw new Error((r && r.error) || 'delta read failed');
  if (r.truncated) throw new Error('delta truncated — full resync');
  return r.cards;
}

// OPS-3719: close-candidate assessments rendered next to cards.json by
// render-board2.py (triage_close_candidates.score). Detail panel upgrades
// its close button to 'safe-close' when the card is flagged. Fetched once
// per load — the file only changes on re-render.
let CLOSE_AS = {};
let SUGGEST = {};
async function refreshCloseAssess() {
  try {
    const r = await fetch('close-assessments.json?t=' + Date.now(), {cache: 'no-store'});
    const j = await r.json();
    CLOSE_AS = (j && j.assessments) || {};
    SUGGEST = (j && j.suggestions) || {};
  } catch (e) { CLOSE_AS = {}; SUGGEST = {}; }
}

async function load() {
  let j = null, slim = true;
  // function-scoped: the render path below references it for paintFresh()
  // (block-scoping it inside the first try threw ReferenceError at the
  // gen line and took the whole board down — 2026-12-24 regression)
  let changed = null;
  try {
    const needFull = !cardMap || (Date.now() - lastFullSync) > FULL_RESYNC_MS;
    if (needFull) {
      const cards = await fetchSlimCards();
      cardMap = {};
      maxUpdated = '';
      for (const c of cards) {
        cardMap[c.id] = c;
        const u = String(c.updated || '');
        if (u > maxUpdated) maxUpdated = u;
      }
      lastFullSync = Date.now();
      lastChangeTs = Date.now();
      changed = cards.length ? cards : null;   // first load always renders
    } else {
      const delta = await fetchDeltaCards();
      // since= is inclusive — the card(s) at maxUpdated re-arrive every
      // tick. Only a byte-different row (or a new id) is a real change;
      // otherwise the merge is a no-op and the render is skipped.
      let realChange = false;
      for (const c of delta) {
        const old = cardMap[c.id];
        if (!old || JSON.stringify(old) !== JSON.stringify(c)) { realChange = true; lastChangeTs = Date.now(); }
        cardMap[c.id] = c;
        const u = String(c.updated || '');
        if (u > maxUpdated) maxUpdated = u;
      }
      changed = realChange ? delta : [];
    }
    if (!needFull && changed.length === 0) {
      // nothing changed since the last tick — skip transfer-to-DOM work
      // entirely; the live dot still ticks so the page does not look dead
      const dot0 = document.getElementById('live-dot');
      dot0.className = 'w-2 h-2 rounded-full bg-emerald-400';
      paintFresh(0);
      void checkVer();
      return;
    }
    const cards = Object.values(cardMap);
    j = {generated: GENERATED, page_version: PAGE_VER,
         columns: COLUMNS, cards: cards};
    await refreshCloseAssess();
  } catch (e) {
    slim = false;
    try {
      const r = await fetch('cards.json?t=' + Date.now(), {cache: 'no-store'});
      j = await r.json();
      await refreshCloseAssess();
      cardMap = {};
      for (const c of (j.cards || [])) {
        cardMap[c.id] = c;
        const u = String(c.updated || '');
        if (u > maxUpdated) maxUpdated = u;
      }
      lastFullSync = Date.now();
    } catch (e2) {
      document.getElementById('live-dot').className = 'w-2 h-2 rounded-full bg-red-500';
      try {
        const f = document.getElementById('fresh');
        if (f) { f.textContent = '· ⚠ data fetch failed: ' + (e2 && e2.message ? e2.message : String(e2)).slice(0, 70); f.style.color = '#f87171'; }
      } catch (e3) {}
      return;
    }
  }
  try {
    if (!slim && DATA && DATA.page_version && j.page_version &&
        j.page_version !== DATA.page_version) {
      // page build changed upstream — reload once to pick up new code
      location.reload(); return;
    }
    const prevCols = {};
    if (DATA) for (const pc of DATA.cards) prevCols[pc.id] = pc.column || 'backlog';
    for (const k in movedIn) delete movedIn[k];
    if (Object.keys(prevCols).length) for (const c of j.cards || []) {
      const nc = c.column || 'backlog';
      if (!(c.id in prevCols) || prevCols[c.id] !== nc) movedIn[c.id] = nc;
    }
    DATA = j;
    healPending();
    if (sel) void ensureDetail();
    if (slim) void checkVer();
    document.getElementById('gen').textContent = 'v' + (DATA.page_version||'') + ' · ' + (DATA.generated||'');
    paintFresh(Array.isArray(changed) ? changed.length : 0);
    // deep-links: #card=<id> always; bare #<id> when it names a live card
    // (archive.html links that way). Only adopt on CHANGE so a manual
    // dock collapse isn't undone by the next poll.
    const h = location.hash;
    let hid = null;
    const mCard = h.match(/^#card=([\w-]+)$/);
    if (mCard) hid = mCard[1];
    else {
      const mBare = h.match(/^#([\w-]+)$/);
      if (mBare && (j.cards || []).some(c => c.id === mBare[1])) hid = mBare[1];
    }
    if (hid && hid !== sel) sel = hid;
    renderBoard(); renderTicker();
    const dot = document.getElementById('live-dot');
    dot.className = 'w-2 h-2 rounded-full bg-emerald-400';
    dot.classList.remove('tick'); void dot.offsetWidth; dot.classList.add('tick');
    if (decisionsLink) {
      decisionsLink = false;
      panelCollapsed.ny = false; savePanels();
      setRail(true);
      renderNeedsYou();
      const ny = document.getElementById('needs-you');
      if (ny) ny.scrollIntoView({block: 'nearest'});
    }
  } catch (e) {
    document.getElementById('live-dot').className = 'w-2 h-2 rounded-full bg-red-500';
    // surface the actual error — a bare red dot is undiagnosable without
    // devtools (the 2026-12-24 blank-board regression cost a probe cycle)
    try {
      const f = document.getElementById('fresh');
      if (f) { f.textContent = '· ⚠ ' + (e && e.message ? e.message : String(e)).slice(0, 90); f.style.color = '#f87171'; }
    } catch (e2) {}
  }
}
applyDensity();
applyRailW();
applyTicker();
load(); setInterval(load, POLL);
pollLanes(); setInterval(pollLanes, 30000);
// background tabs throttle setInterval hard (up to ~1/hr) — re-check
// the build version on focus so a stale page self-heals instead of
// needing a manual refresh
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) load();
});
</script>
</body>
</html>
"""


ARCHIVE_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Card Archive</title>
<style>
  body{background:#0b1220;color:#e2e8f0;font:13px/1.45 system-ui,sans-serif;margin:0}
  nav{background:#111a2e;border-bottom:1px solid #334155;padding:10px 16px;
      display:flex;gap:12px;align-items:center;position:sticky;top:0}
  a{color:#38bdf8;text-decoration:none} input{background:#0f172a;
      border:1px solid #334155;border-radius:6px;color:#e2e8f0;
      padding:5px 9px;font-size:13px}
  #list{max-width:1100px;margin:14px auto;padding:0 16px}
  .row{border-bottom:1px solid #1e293b;padding:7px 4px;cursor:pointer}
  .row:hover{background:#111a2e} .ref{color:#38bdf8;font-weight:600;
      margin-right:8px} .id{color:#64748b;font-size:11px;margin-right:8px}
  .meta{color:#64748b;font-size:11px} .title{color:#cbd5e1}
  #count{color:#64748b;font-size:12px}
</style></head><body>
<nav><a href="index.html">&larr; Board</a><b>Card Archive</b>
<span id="count"></span>
<input id="q" type="search" placeholder="Filter archived cards\u2026" style="margin-left:auto;width:260px">
</nav>
<div id="list"></div>
<script>
let DATA = null, q = '';
const esc = s => { const d=document.createElement('div');
  d.textContent=String(s??''); return d.innerHTML; };
async function load() {
  const r = await fetch('archive.json?t=' + Date.now(), {cache:'no-store'});
  DATA = await r.json();
  document.getElementById('count').textContent =
    DATA.cards.length + ' cards \u00b7 generated ' + (DATA.generated||'');
  render();
}
function render() {
  const ql = q.toLowerCase();
  const hit = (DATA.cards||[]).filter(c => !ql ||
    ((c.title||'')+' '+c.id+' '+(c.ref||'')+' '+(c.brief||'')).toLowerCase().includes(ql));
  document.getElementById('list').innerHTML = hit.map(c =>
    `<div class="row" data-id="${esc(c.id)}"><span class="ref">${esc(c.ref||'')}</span>` +
    `<span class="id">${esc(c.id)}</span><span class="title">${esc(c.title||'')}</span>` +
    `<div class="meta">${esc(c.column||'')} \u00b7 updated ${esc(c.updated||'')}</div></div>`
  ).join('') || '<div style="color:#64748b;padding:20px">no matches</div>';
}
document.getElementById('q').addEventListener('input', e => { q = e.target.value; render(); });
document.getElementById('list').addEventListener('click', e => {
  const r = e.target.closest('.row'); if (r) location.href = 'index.html#' + r.dataset.id;
});
load();
</script></body></html>
"""


def _tree_sig(d: Path) -> str:
    """Cheap tree signature (names + size + mtime, no content reads) —
    attachments can be multi-MB binaries, so a dir_hash-style content
    hash would tax every --if-changed tick. A git pull lands new mtimes,
    so pulled attachments still trigger the rerender+mirror."""
    h = hashlib.sha256()
    if d.is_dir():
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            st = p.stat()
            h.update(f"{p.relative_to(d)}:{st.st_size}:{st.st_mtime_ns};"
                     .encode())
    return h.hexdigest()


def _mirror_attachments(src: Path, dst: Path) -> int:
    """Mirror the canonical attachment tree into the board app dir.
    Uploads are write-once (name collisions suffix, never rewrite), so a
    size match means the mirror is current."""
    if not src.is_dir():
        return 0
    n = 0
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        d = dst / f.relative_to(src)
        if d.exists() and d.stat().st_size == f.stat().st_size:
            continue
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d)
        n += 1
    return n


# board4-only JS (card board4-fleet-telemetry): injected via the
# __B4_BLOCK__ placeholder — board2/board3 renders substitute '' so
# their output stays byte-identical. Everything here is read-only and
# rides the existing 30s pollLanes cadence; the only extra fetches are
# /health + /lock-stats (both cheap, no locks, no upstream calls).
B4_BLOCK_JS = r"""
// ---- board4 fleet dock: per-host action + api vitals ----
// lanes dock moved into the doing column (under fleet) — drop the
// static rail copy once so #lanes-panel stays unique; colHtml re-emits
// it inside the doing column on every board render
{ const _rl = document.querySelector('#rail #lanes-panel');
  if (_rl) _rl.remove(); }
// fleet table column sort — null key keeps the default
// active→eligible→name order; delegated click survives board re-renders
let fleetSortKey = null, fleetSortDir = 1;
document.getElementById('board').addEventListener('click', (e) => {
  const th = e.target.closest('th[data-fsort]');
  if (!th) return;
  const k = th.dataset.fsort;
  if (fleetSortKey === k) fleetSortDir = -fleetSortDir;
  else { fleetSortKey = k; fleetSortDir = 1; }
  renderFleet();
});
// lane table column sort (board5) — null keeps default q-desc/stuck-desc;
// document-level delegation covers the rail-mounted panel on board2/3 too
let laneSortKey = null, laneSortDir = 1;
document.addEventListener('click', (e) => {
  const th = e.target.closest('#lanes-panel th[data-lsort]');
  if (!th) return;
  const k = th.dataset.lsort;
  if (laneSortKey === k) laneSortDir = -laneSortDir;
  else { laneSortKey = k; laneSortDir = 1; }
  renderLanes();
});
function hostShort(h) { return String(h || '?').replace(/^tony-/, ''); }
function agoS(s) {
  s = Math.max(0, Math.round(s || 0));
  return s < 90 ? s + 's' : Math.floor(s / 60) + 'm' + String(s % 60).padStart(2, '0');
}
// 5-min-quantized age for sig-guarded docks (fleet/lanes/board5 flash
// fix 2027-01-01): load() re-renders every 4s and pollLanes every 30s —
// raw second-precision ages (hb.age_s, fv.age_s, claimed .at) ticked the
// markup signature on EVERY call, forcing a full innerHTML rebuild +
// dock blink each poll. Quantizing to 5m keeps displays honest
// ("<5m"/"12m"/"3h25m") while the signature only moves on bucket
// crossings (~1-2/min fleet-wide vs every 4s before).
function agoQ(s) {
  s = Math.max(0, Math.round(s || 0));
  if (s <= 0) return '0s';
  if (s < 300) return '<5m';
  const m = Math.floor(s / 300) * 5;
  if (m < 60) return m + 'm';
  const h = Math.floor(m / 60);
  if (h < 24) return h + 'h' + String(m % 60).padStart(2, '0') + 'm';
  return Math.floor(h / 24) + 'd' + (h % 24) + 'h';
}
function fmtUp(s) {
  s = Math.max(0, Math.round(s || 0));
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600),
        m = Math.floor(s % 3600 / 60);
  return d ? d + 'd' + h + 'h' : (h ? h + 'h' + m + 'm' : m + 'm');
}
// queued-card -> eligible host list (cached per /queue poll object,
// same trick as qposOf)
let _qeligCache = {q: null, map: new Map()};
function qeligOf(id) {
  if (!B4) return null;
  const q = lanesData && lanesData.q;
  const arr = (q && Array.isArray(q.queued)) ? q.queued : [];
  if (_qeligCache.q !== q) {
    const m = new Map();
    for (const it of arr) {
      const cid = it.id || (it.card && it.card.id) || '';
      if (cid && Array.isArray(it.eligible) && it.eligible.length && !m.has(cid))
        m.set(cid, it.eligible);
    }
    _qeligCache = {q, map: m};
  }
  const e = _qeligCache.map.get(id);
  if (!e) return null;
  const short = e.slice(0, 4).map(hostShort);
  return '→' + short.join(',') + (e.length > 4 ? '+' + (e.length - 4) : '');
}
function renderFleet() {
  // the dock is emitted statically inside the doing column by colHtml —
  // no rail insertion; absent when the board hasn't rendered yet
  const el = document.getElementById('fleet-panel');
  if (!el) return;
  const collapsed = !!panelCollapsed.fleet;
  const cls = 'dock' + (collapsed ? ' collapsed' : '');
  if (el.className !== cls) el.className = cls;
  const {q, hlth, locks, fv} = lanesData;
  const queued = (q && Array.isArray(q.queued)) ? q.queued : [];
  const claimed = (q && Array.isArray(q.claimed)) ? q.claimed : [];
  const waiting = (q && Array.isArray(q.human_waiting)) ? q.human_waiting : [];
  let body = '';

  // pipeline strip — the whole board's flow in one bar
  const tot = queued.length + claimed.length + waiting.length;
  if (tot) {
    const seg = (n, c) => n
      ? `<div style="width:${(n / tot * 100).toFixed(1)}%;background:${c}" title="${n}"></div>` : '';
    body += `<div class="mb-0.5" style="display:flex;height:6px;border-radius:3px;overflow:hidden;background:#1e293b">` +
      seg(queued.length, '#f59e0b') + seg(claimed.length, '#38bdf8') +
      seg(waiting.length, '#94a3b8') + `</div>` +
      `<div class="text-[10px] text-slate-400">▸ ${queued.length} queued · ▶ ${claimed.length} claimed · ⏸ ${waiting.length} waiting</div>`;
  } else {
    body += `<div class="text-[11px] text-slate-600 italic">pipeline idle</div>`;
  }

  // per-host table: heartbeat + live claims + queue claimability,
  // aggregated client-side from each queued item's eligible/blocked
  // verdicts (blocked values carry the runner's reason string).
  const canClaim = {}, blk = {}, blkWhy = {}, nextPos = {}, runOn = {},
        unr = {}, eligCards = {};
  for (const it of queued) {
    const tag = '#' + (it.pos || '?') + ' ' + (it.ref || it.id || '');
    for (const h of (it.eligible || [])) {
      canClaim[h] = (canClaim[h] || 0) + 1;
      (eligCards[h] || (eligCards[h] = [])).push(tag);
      if (!nextPos[h] || (it.pos || 1e9) < nextPos[h]) nextPos[h] = it.pos;
    }
    for (const h of (it.unreported || [])) unr[h] = (unr[h] || 0) + 1;
    for (const [h, reason] of Object.entries(it.blocked || {})) {
      blk[h] = (blk[h] || 0) + 1;
      const w = blkWhy[h] || (blkWhy[h] = {});
      const key = String(reason || 'blocked').slice(0, 40);
      w[key] = (w[key] || 0) + 1;
    }
  }
  for (const c of claimed) if (c.host) runOn[c.host] = (runOn[c.host] || 0) + 1;
  const hosts = (q && q.hosts && typeof q.hosts === 'object') ? q.hosts : {};
  const names = Object.keys(hosts).sort((a, b) =>
    ((hosts[b].active || []).length - (hosts[a].active || []).length)
    || ((canClaim[b] || 0) - (canClaim[a] || 0))
    || a.localeCompare(b));
  // host vitals — /fleet-vitals is the fleet-status producer's latest
  // snapshot (~30min cadence via chaba-fleet-vitals on idc03, not live).
  // Normalize dash/underscore so
  // queue host ids match probe aliases; a stale/missing/failed read
  // renders cells dimmed or '—', never a crash.
  const fvHosts = (fv && fv.ok !== false && fv.hosts
                   && typeof fv.hosts === 'object') ? fv.hosts : {};
  const fvBy = {};
  for (const [k, v] of Object.entries(fvHosts))
    fvBy[String(k).replace(/-/g, '_')] = v;
  const fvAge = (fv && typeof fv.age_s === 'number') ? fv.age_s : null;
  const fvStale = fvAge == null || fvAge > ((fv && fv.stale_after_s) || 93600)
                  || !!(fv && fv.stale);
  const vitCell = (h) => {
    const v = fvBy[String(h).replace(/-/g, '_')];
    if (!v)
      return '<td class="pr-2 py-px text-slate-700" title="no vitals snapshot for this host">—</td>';
    const num = x => (typeof x === 'number' && isFinite(x)) ? x : null;
    const ld = num(v.load), mem = num(v.mem_avail), dsk = num(v.disk);
    const memC = mem == null ? 'text-slate-600'
      : mem < 5 ? 'text-red-400' : mem < 10 ? 'text-amber-300'
      : 'text-slate-300';
    const dskC = dsk == null ? 'text-slate-600'
      : dsk > 95 ? 'text-red-400' : dsk > 85 ? 'text-amber-300'
      : 'text-slate-300';
    const bits = [`load1 ${ld == null ? '?' : ld.toFixed(2)}`,
                  `mem avail ${mem == null ? '?' : mem + '%'}`,
                  `disk used ${dsk == null ? '?' : dsk + '%'}`];
    if (num(v.failed)) bits.push(`${v.failed} failed unit(s)`);
    if (v.reboot) bits.push('reboot required');
    if (num(v.upgradable)) bits.push(`${v.upgradable} upgradable pkgs`);
    const tip = `vitals snapshot ${fv && fv.at ? fv.at : '?'} ` +
      `(${fvAge == null ? '?' : agoQ(fvAge)} ago)` +
      (fvStale ? ' — STALE' : '') + '\n' + bits.join(' · ');
    return `<td class="pr-2 py-px whitespace-nowrap${fvStale ? ' opacity-60' : ''}" title="${esc(tip)}">` +
      `<span class="text-slate-400">${ld == null ? '·' : ld.toFixed(2)}</span> ` +
      `<span class="${memC}">${mem == null ? '·' : mem + '%'}</span> ` +
      `<span class="${dskC}">${dsk == null ? '·' : dsk + '%'}</span></td>`;
  };
  if (names.length) {
    const topWhy = h => {
      const w = blkWhy[h];
      if (!w) return '';
      return Object.entries(w).sort((a, b) => b[1] - a[1])[0][0];
    };
    // clickable column sort — null key keeps the default
    // active→eligible→name order; click toggles asc/desc per column
    if (fleetSortKey) {
      const fvLoad = h => {
        const v = fvBy[String(h).replace(/-/g, '_')];
        const n = v && v.load;
        return (typeof n === 'number' && isFinite(n)) ? n : -1;
      };
      const sortVal = {
        host: h => hostShort(h).toLowerCase(),
        hb: h => (hosts[h] || {}).stale ? 1e15 : Math.floor((((hosts[h] || {}).age_s) ?? 1e15) / 300),
        vit: fvLoad,
        act: h => ((hosts[h] || {}).active || []).length,
        elig: h => canClaim[h] || 0,
        blk: h => blk[h] || 0,
        nrpt: h => unr[h] || 0,
        run: h => runOn[h] || 0,
        next: h => nextPos[h] ?? 1e9,
        why: topWhy,
      }[fleetSortKey];
      if (sortVal) names.sort((a, b) => {
        const va = sortVal(a), vb = sortVal(b);
        const c = (typeof va === 'string')
          ? va.localeCompare(String(vb)) : (va || 0) - (vb || 0);
        return c * fleetSortDir || a.localeCompare(b);
      });
    }
    const showNrpt = Object.values(unr).some(n => n > 0);
    const laneCell = (h) => {
      const m = ((hosts[h] || {}).meta) || {};
      const mlanes = (m.lanes && typeof m.lanes === 'object') ? m.lanes : {};
      const order = ['antigravity', 'opencode', 'claude', 'devin'];
      const out = [], tips = [];
      for (const ln of order) {
        const info = mlanes[ln];
        if (!info) continue;
        const g = EX_GLYPH[ln];
        if (info.ok) {
          out.push(`<span class="ex ${g[1]}" style="margin:0">${g[0]}</span>`);
          tips.push(`${ln}: ready` + (info.auth ? ` (${info.auth}${info.model ? ' · ' + info.model : ''})` : ''));
        } else if (info.hold) {
          out.push(`<span class="ex ex-script" style="margin:0;opacity:.65" title="${esc(ln)}: billing hold">${g[0]}⊘</span>`);
          tips.push(`${ln}: billing hold`);
        }
      }
      if (!out.length) return '<td class="pr-2 py-px text-slate-700">—</td>';
      return `<td class="pr-2 py-px whitespace-nowrap" title="${esc(tips.join('\n'))}">${out.join(' ')}</td>`;
    };
    const fth = (key, label, right, tip) =>
      `<th data-fsort="${key}" class="pr-2 font-normal cursor-pointer select-none hover:text-slate-300${right ? ' text-right' : ''}" title="${esc(tip || 'click to sort')}">${label}${fleetSortKey === key ? (fleetSortDir > 0 ? ' ▲' : ' ▼') : ''}</th>`;
    body += '<div class="mt-1.5 overflow-x-auto"><table class="w-full text-[11px] leading-4">' +
      '<thead><tr class="text-slate-500 text-left whitespace-nowrap">' +
      fth('host', 'host', false, 'dot: green=pulse claiming · green=idle available · amber=self-gated (overload/disk/cap) · red=stale heartbeat · grey+⊘=policy-blocked — click to sort') +
      fth('hb', 'hb', false, 'heartbeat age — click to sort (stale last)') +
      `<th class="pr-2 font-normal" title="ready executor lanes reported by runner-agent">lanes</th>` +
      fth('vit', 'vitals', false, 'machine vitals from the fleet-status snapshot (~daily): load1 · mem avail% · disk used% — click to sort by load1') +
      fth('act', 'slots', true, 'active / RUNNER_CAP slots — click to sort') +
      fth('elig', '+elig', true, 'queued cards this host can claim — click to sort') +
      fth('blk', '~blk', true, 'blocked verdicts — click to sort') +
      (showNrpt ? fth('nrpt', '?nrpt', true, 'queued cards this host sent no verdict for — click to sort') : '') +
      fth('next', 'next', true, 'lowest queue pos this host can claim — click to sort') +
      fth('why', 'block reason', false, 'most common block reason — click to sort') +
      '</tr></thead><tbody>';
    // self-gate reasons — the host is alive and eligible but throttling
    // itself (load/disk/local cap/kill switch/budget cap), as opposed to
    // card-side mismatches (executor/target/column/pin). Majority of a
    // host's block reasons matching -> amber 'gated' dot.
    const GATE_WHY = /overloaded|disk headroom|local cap|executor cap|concurrency cap|kill switch|daily cap/i;
    const gated = (h) => {
      const w = blkWhy[h];
      if (!w) return false;
      let tot = 0, g = 0;
      for (const [r, n] of Object.entries(w)) {
        tot += n;
        if (GATE_WHY.test(r)) g += n;
      }
      return tot > 0 && g / tot >= 0.5;
    };
    for (const h of names) {
      const hb = hosts[h] || {};
      const act = (hb.active || []).length;
      const cap = (hb.meta && typeof hb.meta.cap === 'number' && hb.meta.cap > 0) ? hb.meta.cap : 0;
      const slotTxt = cap ? `${act}/${cap}` : String(act || runOn[h] || '');
      const slotCls = (cap && act >= cap) ? 'text-amber-300' : 'text-sky-300';
      const stale = !!hb.stale;
      const unavail = hb.avail && hb.avail !== 'ok' ? hb.avail : '';
      // dot language: red=stale, green pulse=claiming, grey=policy-blocked
      // (⊘), amber=self-gated, green=available idle
      const dotc = stale ? 'text-red-400'
        : act ? 'text-emerald-300 fdot-live'
        : unavail ? 'text-slate-600'
        : gated(h) ? 'text-amber-300'
        : 'text-emerald-300';
      const elig = (eligCards[h] || []).slice(0, 6);
      const tip = [
        `${h}: ${unavail ? unavail.toUpperCase() + (hb.avail_reason ? ' — ' + hb.avail_reason : '') : stale ? 'heartbeat STALE' : 'hb ' + agoQ(hb.age_s)}`,
        act ? `${act}${cap ? '/' + cap : ''} active: ` + hb.active.map(a => (a.ex ? '[' + a.ex + '] ' : '') + (a.id || a.unit || '?')).join(', ') : (unavail ? 'policy-blocked' : gated(h) ? 'self-gated (overload/disk/cap)' : 'idle'),
        `${canClaim[h] || 0} queued eligible` + (elig.length ? ': ' + elig.join(', ') + ((eligCards[h] || []).length > 6 ? ', …' : '') : ''),
        `${blk[h] || 0} blocked verdicts`,
        unr[h] ? `${unr[h]} queued with no verdict from this host` : '',
      ].filter(Boolean).join('\n');
      body += `<tr class="border-t border-slate-800/60" title="${esc(tip)}">` +
        `<td class="pr-2 py-px whitespace-nowrap"><span class="${dotc}"${act ? pulseDelay(h) : ''}>●</span> <b class="${unavail ? 'text-slate-500 line-through' : 'text-slate-200'} font-normal">${esc(hostShort(h))}</b>${unavail ? ' <span class="text-orange-300" title="' + esc(unavail + (hb.avail_reason ? ' — ' + hb.avail_reason : '')) + '">⊘</span>' : ''}</td>` +
        `<td class="pr-2 py-px ${stale ? 'text-red-400' : 'text-slate-600'}">${stale ? 'STALE' : agoQ(hb.age_s)}</td>` +
        laneCell(h) +
        vitCell(h) +
        `<td class="pr-2 py-px text-right ${slotCls}">${esc(slotTxt)}</td>` +
        `<td class="pr-2 py-px text-right text-sky-200/80">${canClaim[h] || 0}</td>` +
        `<td class="pr-2 py-px text-right text-slate-500">${blk[h] || ''}</td>` +
        (showNrpt ? `<td class="pr-2 py-px text-right ${unr[h] ? 'text-orange-300' : 'text-slate-600'}">${unr[h] || ''}</td>` : '') +
        `<td class="pr-2 py-px text-right text-amber-200/80">${nextPos[h] ? '#' + nextPos[h] : ''}</td>` +
        `<td class="py-px text-slate-500 truncate max-w-[9rem]">${esc(topWhy(h))}</td>` +
        `</tr>`;
    }
    body += '</tbody></table></div>';
  }

  // running claims — card-level truth from /queue (host + unit + age)
  if (claimed.length) {
    body += '<div class="mt-1">' + claimed.slice(0, 4).map(c => {
      const t = String(c.title || c.id || c.ref || '').slice(0, 42);
      // age bucketed to 30s — an exact Date.now() age changed the sig on
      // every renderFleet call (every board swap), forcing a full dock
      // rebuild + animation restart each poll (board5 flash fix)
      const age = c.at ? agoQ(Date.now() / 1000 - c.at) : '';
      const bg = exBadge(c.action || {});
      return `<div class="text-[11px] text-sky-200 truncate" title="${esc(c.id)} ${esc(c.unit || '')}${age ? ' · running ' + age : ''}">${bg ? bg + ' ' : ''}${esc(hostShort(c.host))} · ${esc(c.ref || c.id)} ${esc(t)}${age ? ` <span class="text-slate-500">${age}</span>` : ''}</div>`;
    }).join('') +
      (claimed.length > 4
        ? `<div class="text-[10px] text-slate-600">+${claimed.length - 4} more</div>` : '') +
      '</div>';
  }

  // next-up — the head of the claim order with who can take it
  if (queued.length) {
    body += `<div class="mt-1.5"><div class="text-[9px] uppercase tracking-wide text-slate-600 mb-0.5">next up</div>` +
      queued.slice(0, 3).map(it => {
        const elig = (it.eligible || []).slice(0, 3).map(hostShort).join(',');
        const bg = exBadge(it.action || {});
        return `<div class="text-[11px] text-amber-100/90 truncate" title="${esc(it.id)}${it.blocked ? ' · blocked: ' + esc(Object.entries(it.blocked).slice(0,3).map(([h,r]) => hostShort(h)+'='+r).join(', ')) : ''}">#${it.pos} ${bg ? bg + ' ' : ''}${esc(it.ref || it.id)} → ${elig ? esc(elig) : '<span class="text-slate-500">no eligible host</span>'}</div>`;
      }).join('') + '</div>';
  }

  // api vitals — /health + /lock-stats, warn-tinted only when bad
  const vit = [];
  if (hlth && hlth.ok !== false) {
    vit.push('api up ' + fmtUp(Math.floor((hlth.uptime_s || 0) / 300) * 300));
    const ob = (hlth.commit_outbox_pending || 0) + (hlth.pub_outbox_pending || 0);
    if (ob) vit.push(`<span class="text-amber-300">outbox ${ob}</span>`);
    if (hlth.wp_write_fail_streak)
      vit.push(`<span class="text-red-400">wp✗${hlth.wp_write_fail_streak}</span>`);
  }
  const held = (locks && locks.held_now) ? Object.keys(locks.held_now).length : 0;
  if (held) vit.push(`<span class="text-amber-300">${held} lock${held > 1 ? 's' : ''} held</span>`);
  if (fvAge != null)
    vit.push(`<span class="${fvStale ? 'text-amber-300' : ''}">vitals snap ${agoQ(fvAge)} ago${fvStale ? ' (stale)' : ''}</span>`);
  if (vit.length)
    body += `<div class="text-[10px] text-slate-500 mt-1.5">${vit.join(' · ')}</div>`;

  const hostCount = names.length;
  const full = dockHeadHtml('Fleet', hostCount, collapsed,
    'fleet at one glance — pipeline flow, per-host claims + queue capacity + vitals snapshot, api vitals (read-only, 30s refresh)') +
    `<div class="dock-body">${body || '<div class="text-[11px] text-slate-600 italic px-1 py-2">no queue data yet</div>'}</div>`;
  if (fleetSig === full) return;
  fleetSig = full; fleetDockHtml = full;
  el.innerHTML = full;
}
"""


def main():
    man = yaml.load(MANIFEST.read_text(), Loader=_rb._YAML_LOADER)
    card_dir = REPO / man["card_dir"]
    out_path = REPO / "stacks/web/public/apps/board2/index.html"
    # /apps/board/ IS the promoted board4 UI (2026-12-30) — it owns the
    # archive page too. board2/3/4 stay emitted as experimentals for
    # before/after comparison; their archive links point at /board's.
    # __B4__ gates the flag, __B4_BLOCK__ injects the fleet-dock JS so
    # board2/board3 output stays byte-identical.
    apps = [("board", "1", B4_BLOCK_JS, True),
            ("board2", "0", "", False),
            ("board3", "1", "", False),
            ("board4", "1", B4_BLOCK_JS, False),
            ("board5", "1", B4_BLOCK_JS, False)]

    state_hash = None
    if "--if-changed" in sys.argv:
        # hash the renderer itself too — a template/emit change (e.g. a
        # new app variant) must force one render even when cards are
        # unchanged, or the new output never materializes (board3,
        # 2026-12-29)
        state_hash = (_rb.dir_hash(card_dir)
                      + _rb.dir_hash(card_dir / "archive")
                      + _tree_sig(ATTACH_SRC)
                      + hashlib.sha256(
                          Path(__file__).read_bytes()).hexdigest())
        if STATE.exists() and STATE.read_text().strip() == state_hash \
                and out_path.exists():
            return 0
        # STATE advances only after the render lands (see render-board.py
        # — a crashed render must not poison the skip-set, OPS-1107).

    cards = _rb.load_cards(man)
    # archived cards (cards/archive/*.yml) get their own payload + page —
    # off the main board, still browsable (KNB-1178)
    archive_cards = []
    adir = card_dir / "archive"
    if adir.is_dir():
        for p in sorted(adir.glob("*.yml")):
            archive_cards.append(_rb._load_card_file(p))
    # persist the parse cache BEFORE compute_checks stamps 'checks' on
    # the card dicts — the cache must hold pristine parses only
    _rb._flush_cards_cache()
    archive_cards.sort(
        key=lambda c: str(c.get("updated") or ""), reverse=True)
    rank = {"high": 0, "medium": 1, "low": 3}
    cards.sort(key=lambda c: rank.get(str(c.get("priority") or "").lower(), 2))
    runs_by_slug = _rb._run_branches()
    outcomes = _rb._outcome_index()
    for c in cards:
        checks = _rb.compute_checks(c, runs_by_slug, outcomes)
        if checks:
            c["checks"] = checks
    _rules = man.get("rules")
    limit = (_rules if isinstance(_rules, dict) else {}) \
        .get("doing_limit", 2)

    ts = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M")

    # OPS-3719 item 2: assessment-gated Safe-to-Close — score every live
    # card with the read-only close-candidate heuristics; the detail
    # panel upgrades its close button for flagged ids. Emitted as a
    # static sibling of cards.json (the slim poll never carries it).
    close_assess = {}
    # score_card needs a BoardIndex for spec-gap/parent lookups — the
    # render's card set already covers every id on the board, so lazy
    # board-cli fetches are disabled (max_lookups=0 keeps this path
    # subprocess-free as the module comment promises).
    _tcc_index = _tcc.BoardIndex(cards, max_lookups=0)
    for c in cards:
        try:
            r = _tcc.score_card(c, _tcc_index)
        except Exception:
            continue
        if r.get("excluded"):
            continue
        s = int(r.get("score") or 0)
        if s >= CLOSE_MIN_SCORE:
            close_assess[c.get("id")] = {"score": s,
                                         "signals": (r.get("signals")
                                                     or [])[:5]}
    # Suggested primary action per card — the detail panel shows it so
    # triage is "read suggestion -> click the matching button" instead
    # of guessing which of queue/close/retry applies. Advisory only:
    # the buttons still go through /action's own gates.
    suggestions = {}
    for c in cards:
        cid = c.get("id")
        if not cid:
            continue
        a = c.get("action") or {}
        st = str(a.get("status") or "idle")
        col = str(c.get("column") or "")
        ca = close_assess.get(cid)
        if col == "review" and ca:
            suggestions[cid] = {
                "do": "close", "label": "safe-close",
                "reason": f"close-candidate score {ca['score']}"}
        elif st in ("failed", "error", "stalled") \
                and not c.get("awaiting_action"):
            lf = str(a.get("last_failure") or a.get("result") or "")[:80]
            suggestions[cid] = {
                "do": "retry", "label": "retry",
                "reason": lf or "last run failed"}
        elif col == "backlog" and st in ("", "idle") \
                and a.get("type") != "manual" \
                and not c.get("awaiting_action") \
                and (c.get("spec") or c.get("brief")):
            suggestions[cid] = {
                "do": "queue", "label": "queue",
                "reason": "spec present, never dispatched"}
    assess_json = json.dumps({"generated": ts,
                              "assessments": close_assess,
                              "suggestions": suggestions},
                             ensure_ascii=False)

    payload = {
        "generated": ts,
        "page_version": "",   # filled per-app after the ver hash
        "columns": man["columns"],
        "doing_limit": limit,
        "cards": cards,
    }
    n_att_total = 0
    for app, b3, b4block, own_archive in apps:
        app_path = REPO / f"stacks/web/public/apps/{app}/index.html"
        page = (PAGE.replace("__POLL_SECONDS__", str(POLL_SECONDS))
                    .replace("__COLUMNS__", json.dumps(man["columns"],
                                                     ensure_ascii=False))
                    .replace("__GENERATED__", ts)
                    .replace("__B3__", b3)
                    .replace("__B4__", "1" if b4block else "0")
                    .replace("__B5__", "1" if app == "board5" else "0")
                    .replace("__B4_BLOCK__", b4block))
        if not own_archive:
            page = page.replace('href="archive.html"',
                                'href="/apps/board/archive.html"')

        # page_version hashes the template BEFORE the self-referential
        # __PAGE_VER__/__GENERATED__ slots are filled — any markup/
        # COLUMNS/POLL change bumps it, a bare re-render does not
        # (KNB-2976: the client compares it against ver.txt to
        # self-heal stale pages)
        ver = hashlib.sha256(page.encode()).hexdigest()[:12]
        page = page.replace("__PAGE_VER__", ver)
        app_payload = dict(payload, page_version=ver)
        app_path.parent.mkdir(parents=True, exist_ok=True)
        app_path.with_name("cards.json").write_text(
            json.dumps(app_payload, ensure_ascii=False, default=str))
        app_path.with_name("close-assessments.json").write_text(
            assess_json)
        if own_archive:
            app_path.with_name("archive.json").write_text(json.dumps(
                {"generated": ts, "cards": archive_cards},
                ensure_ascii=False, default=str))
            app_path.with_name("archive.html").write_text(ARCHIVE_PAGE)
        app_path.write_text(page)
        shutil.copyfile(TW_CSS, app_path.with_name("tw.css"))
        # ~40-byte build stamp the slim-poll client fetches each tick —
        # mismatch => served page predates this render, reload once
        app_path.with_name("ver.txt").write_text(ver + "\n")
        n_att_total += _mirror_attachments(
            ATTACH_SRC, app_path.parent / "attachments")
    if state_hash is not None:
        STATE.write_text(state_hash + "\n")
    _rb._flush_mcache()
    print(f"wrote board (board4) + board2 + board3 + board4 + board5 ({len(cards)} cards)"
          + (f", {n_att_total} attachments mirrored" if n_att_total else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
