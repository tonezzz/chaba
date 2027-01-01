#!/usr/bin/env python3
"""board-api — write endpoint for the kanban board page.

Binds 127.0.0.1:8787 on tony-dell; Caddy proxies /apps/board-api/* here
(prefix stripped). Each request edits the card YAML in the *served*
checkout (chaba-tony-dell — the web container bind-mounts that tree),
then re-runs render-board.py (+ render-board2.py --if-changed) so both
views' cards.json + index.html refresh immediately. Git persistence:
every write queues its dirty repo paths for a dedicated commit worker
that runs git add+commit AFTER the request flock is released (scoped
pathspec commit — see _queue_commit/_commit_loop; BOARD_API_COMMIT=0
disables), and kanban-commit.timer sweeps anything left over + pushes.
An uncommitted card edit is autostash bait — the next pull --rebase
stashes it and a failed pop resolves generated paths to HEAD, silently
eating comms and column moves
(board-api-writes-eaten-by-autostash-pops-515009) — so commits stay
near-immediate (~0.4s debounce) while never sitting inside the flock
(board-api-commit-outside-lock: per-write commits under the one lock
that serializes all card mutations stacked into 40-118s holds and a
503 storm, 2026-11-19).

Endpoints (after prefix strip):
  GET  /health                       -> {ok, uptime_s, outbox pending
                                         counts, last WP write ts} — the
                                         board-api-watchdog probe surface
  GET  /cards                        -> cards.json payload (legacy full dump)
  GET  /cards?<query>                -> projected/filtered card read
      (AUD-1033) so callers stop paying the multi-MB full dump for one
      card or a claim poll. Envelope {ok, count, total, offset,
      truncated, cards[]}; bare /cards keeps the raw payload shape.
      filters:   id=<card-id>, column=<col>, action_status=<s>,
                 since=<updated string> (lexicographic, same format)
      projection: fields=a,b,c (top-level keys; unknown ignored),
                 compact=1 -> {id,title,column,updated,priority,ref,
                               action_status},
                 compact=2 -> {id,ref,title,column,priority,updated,
                               brief,spec,action_status} — card-detail
                               tier, no comms/action bulk
                 summary=1 -> same slim set as compact=1 under a
                             discoverable name — the cheap overview
                             read (KNB-0147; no comms/spec/brief)
                 fields=all -> explicit full card body, opting out of
                             projection (previously a silent empty dict)
      comms:      comms_tail=<n> keeps only the last n comms entries per
                 card (0 drops comms) and stamps comms_total; combines
                 with fields/compact and also applies to /card/<id>
      pagination: limit=<n> (cap 1000), offset=<n>
      gzip:       JSON bodies >=1KB are gzip'd when Accept-Encoding
                 allows (Content-Encoding + Vary headers); small
                 replies and identity clients stay uncompressed
  GET  /card/<id>[?fields=|compact=1|comms_tail=<n>] -> {"ok", card} | 404
  POST /action   {id, do, column?, host?, reason?}
      do: queue|close|hold|retry|claim|move|finish|session|archive|retire|unarchive
      host on do=queue pins action.host (executor host) at queue time —
      honored by every claimer (kanban-dispatch, runner-agent); on an
      already-queued card it re-pins. Other verbs read host per their
      own contract (claim/finish/session require it).
      reason on do=hold appends to the 'put on hold' comms line.
      session {host, task_id} is the claiming runner's launch report
      (runner-agent.py): stamps action.task_id + claim.session so
      session delivery and merge-sweep resolve the run without the
      comms fallback. Only the claiming host, only while running,
      idempotent on the same tid.
      retire {reason} moves any non-running card to cards/archive/ without
      claiming unfinished work is done; unarchive returns unfinished work to
      backlog/idle and preserves genuinely completed work as done.
      close/move->done runs the merge guard (dispatch_repos.guard): a
      dispatch card whose session branch still has commits not in
      origin/<default_branch> gets a comms entry ('unmerged commits
      remain …') and stays in review instead of closing.
      finish {host, ok?, result?} is the remote-runner report path
      (runner-agent.py): only the claiming host may finish; ok:true
      moves the card to review, ok:false marks it failed in place.
      attempt cap: a claim at cap parks the card failed in backlog and
      answers 400 (do=queue at cap does the same); do=retry is the only
      re-arm and resets attempts. Capped cards never stay queued.
      do:queue|retry|close|hold are verify-or-loud (card
      board-api-queue-write-verify-lost-race-f85f2f): after the flock
      releases, the queued commit is flushed (bounded
      BOARD_API_ACTION_VERIFY_S) and the card re-read; a write an
      autostash pop already reverted is re-applied once under the flock,
      and a still-unproven write answers 503 instead of claiming
      'queued'. BOARD_API_ACTION_VERIFY_S=0 disables the wait.
  POST /respond  {id, request_id, answer, from?, reopen?}
      also pushes the answer into a running dispatch session: when the
      card's action.status=='running', a kind:"answer" line is appended
      to $DISPATCH_DIR/tasks/<task_id>/answers.jsonl on the runner host
      (ssh for remote runners) — TASK_RAILS tells sessions to poll it.
      Without request_id, answers the card-level `ask:` (structured
      responses, board-structured-responses): {id|card, option: N} picks
      ask.options[N]; {id, text|answer} is free text that resolves to the
      option it uniquely names (id, label, or label prefix — the voice
      path "yes to the disk card" lands on the Yes option). Sets
      ask.status=answered + answer + answered_at, writes the resolved
      label to comms.
  POST /comment  {id, from, text}    from: devin|ada|chaba|tony
      {request_id?} stamps the comms entry so a retry after a client
      timeout dedupes instead of double-posting; without one, the same
      (from, text) inside BOARD_API_COMMENT_DEDUP_S (default 120s) also
      dedupes — a 200 {deduped:true} is returned, no write. dedupe:false
      bypasses. Session delivery (ada|tony -> answers.jsonl) now runs
      off the request lock on a worker; its note lands in comms via a
      second write. When the card's action.status=='running', comments
      from ada|tony are also pushed into the live session as kind:"comment"
      lines in answers.jsonl — card comms the session weighs as review input
      (Tony's notes, Ada's [opinion]-tagged takes;
      report-loop-comment-delivery). devin|chaba comments are never
      echoed back: a session must not get its own progress posts, and
      chaba system notes are noise.
  POST /attach   {id, filename, payload|b64|data, from?}
      (alias /upload) — file/photo evidence on a card
      (board-attachments-photo-image-evidence). payload is base64 (a
      data: URI prefix is stripped). The file lands in the repo at
      docs/ssot/kanban/attachments/<card-id>/<sanitized-name> — the
      canonical store, committed with the card in one commit — and a
      comms entry links it ('attachment: <repo-path> — <name> (N B)').
      render-board2 mirrors the tree into apps/board2/attachments/ so
      the board UI serves thumbnails. Filenames are sanitized to
      [A-Za-z0-9._-] and must end in an ATTACH_EXTS extension (image
      types plus pdf/video/text/archive — nothing servable as an
      executable content-type). Name collisions suffix -2/-3/… unless
      the bytes are identical (idempotent re-post). Size cap
      BOARD_API_ATTACH_MAX_BYTES (default 12 MiB decoded).
  POST /request  {id, ask, request_id?, options?, suggested?, from?, to?}
      raises a requests[] entry {id, ask, status: open, at, from, to?};
      `to` defaults to tony (absent = tony). A request targeting tony
      raised by a non-tony actor queues a push notification
      (board_notify.py — HA iPhone push by default, debounced
      BOARD_NOTIFY_DEBOUNCE_S=30s so bursts arrive as one batched
      summary). request-sweep.py re-pings once after 12h unanswered.
      `suggested` must match one of options[] (string, {id,label}, or the
      'id — label' composite) — stored on the entry as a recommendation
      the UI renders ★ + 'accept suggestion'; never auto-applied.
      When `suggested` is absent and exactly one option is marked
      recommended — a dict option's `recommended: true` or the ★ in an
      option's id/label (merge-sweep/answer-sweep convention) — the
      marked option is recorded as suggested automatically
      (ssot-card-schema-producer-fields).
  POST /pipeline {id, opt_in?, pipeline?, stage?, status?, detail?, from?}
      CI pipeline write path (docs/ssot/ssot.ci.yml). opt_in:true sets the
      `pipeline: ci` opt-in; pipeline:{...} merges a full status block
      (stages deep-merged); stage+status records one stage result.
  POST /lesson   {topic, content, level?, source?, next_review?, status?,
                  no_th?, format?} — lesson upsert by topic slug
                  (re-asked topics update in place) + auto-Thai section;
                  {op:"topics"} returns the existing topic list for
                  store-aware classifiers. format=html (default)
                  converts lesson HTML; format=wikitext stores the body
                  verbatim on the Education: page (wiki-primary mode).
                  Document bodies up to 200KB — over-cap is a loud 400,
                  never silent truncation. The remote
                  write half of the lesson-capture duty; lesson-add.py is
                  now a thin CLI client of this endpoint. Every write also
                  mirrors into the MDDB chaba-lessons collection — the
                  retrieval surface agents search to get lessons back
                  (card assessments-to-education-split-ssot-keep-113ca4).
                  Read ops {op:"list"|"get", source?:wp|wiki|mddb,
                  limit?, offset?}: list -> paginated rows {slug, topic,
                  level, modified, next_review, status}; get{slug} ->
                  {slug, topic, content, meta} (OPS-0821).
  POST /job      {slug, title?, status?, comms?|note?, parent?, kind?,
                  host?, pack?, runner?, result_ref?, error?, idem?} —
                  nest_job CPT upsert by slug: queue-mgr mirrors the
                  ada-nest Drive queue -> member surface. comms appends
                  {at,from,text[,req]} to a JSON log in meta.comms;
                  parent (post id or slug) links job trees. idem stamps
                  the comms entry and dedupes outbox replays
                  (chaba-phone-store-forward).
  POST /report   {query} | {slug, note, lang?} | {title, content_md,
                  slug?, meta?} — report-integration duty as an endpoint:
                  search ada-cms-pages for integrate candidates, append a
                  session-log line (integrate), or create a page.
  POST /inbox    {label?, text, priority?, tags?, missing_info?,
                  session?, owner?} — focus-inbox YAML entry under the
                  card flock with the same immediate-commit discipline.
  GET  /news-candidates?market=&state=&since=&limit=&offset=
                  news-event candidate review surface (OPS-2607) —
                  reads experiments/fdi-sector-impact/data/
                  news_candidates.jsonl in the served checkout;
                  state=unreviewed|promoted|dismissed|all.
  POST /news-candidates {records: [{title, market?, feed?,
                  tags_hint?, ticker_hint?, source?, pub?, url?,
                  fetched_at?}, ...]}
                  candidate ingest door (OPS-2616) — primary-source
                  producers on hosts that can't write the served
                  checkout's gitignored data file push records here;
                  appended cid-deduped against the whole pool.
  POST /news-event {op: promote|dismiss, cid, market?, direction?,
                  baskets?, dir_map?, date?, event_type?, headline?,
                  note?, source?, sector_tags?, card?}
                  promote a candidate into catalog/news_events_{mkt}
                  .jsonl (direction/baskets human-confirmed by caller;
                  defaults neutral + ticker_hint) or dismiss it.
                  Catalog append commits via the post-lock worker;
                  card= (default lane hub card) gets an audit comms.
  POST /backup-heartbeat {repo, ok?, age_h?, host?, unit?, src?}
                  backup-producer push heartbeat (card
                  backup-freshness-heartbeat): latest-per-repo success/
                  failure record in off-repo state
                  (~/.local/state/board-api-backup-hb/heartbeats.json)
                  under its own flock — same shape as /ready. Producers
                  report from ExecStartPost (ok:true) and an
                  ExecStopPost failure leg (ok:false); the
                  backup-freshness-watch job on idc03 reads
                  GET /backup-heartbeat and alerts on staleness.
  GET  /backup-heartbeat -> {ok, repos:{<repo>: {at, ok, age_h, ...}}}
  POST /phone-heartbeat {device?, version?, ws_state?, battery_pct?,
                  net?, ...} -> Chaba App liveness beat (OPS-3032);
                  writes ~/.local/state/phone-app-heartbeat.json for
                  phone-watchdog poke suppression + /phone-status app{}
  GET  /phone-status -> narrow chaba-phone watchdog/outage status for
                  Chaba App modules. Reads the idc03 watchdog's small
                  machine-readable status file; no active probing and no
                  5MB card dump. Shape: {ok, device, now, watchdog:{...,
                  age_s, stale}, app:{available, at, age_s, stale, ...}}.
  GET  /report-ledger[?status=&source=&min_age=&limit=]
                -> filtered view of docs/ssot/generated/report-ledger.yml
                  (report-request ledger, card lab-report-request-ledger;
                  regenerate via scripts/report-ledger.py — read-only)
  GET  /data-assets[?q=&kind=&host=&status=&stale=&limit=]
                -> filtered view of docs/ssot/generated/data-assets.yml
                  (data-store catalog, card lab-data-asset-catalog;
                  regenerate via scripts/data-asset-catalog.py —
                  read-only)
  GET  /data-assets-db[?q=&engine=&host=&status=&canonical=&limit=]
                -> filtered view of docs/ssot/generated/data-assets-db.yml
                  (database-tier catalog, card lab-database-catalog;
                  regenerate via scripts/data-asset-catalog-db.py —
                  read-only)
  GET  /programs[?program=<slug>&format=yaml&compact=1]
                -> rollup JSON (or raw YAML) of docs/ssot/generated/programs.yml
                  (program catalog, card program-catalog-surfaces;
                  regenerate via scripts/render-programs-catalog.py — read-only)
  GET  /ansible/catalog[?q=&host=&name=&limit=]
                -> read-only playbook discovery over ansible/playbooks/
                  (name, README description, per-play hosts+vars keys).
                  Execution stays on scripts/ansible-run.sh — this is the
                  "which playbook?" door, not a runner (card OPS-3657)
  POST /wp-comment {post|post_id, parent?, content|text,
                    as: devin|ada|chaba} — in-thread WP comment reply
                    under a REAL agent identity (card
                    lesson-comments-dev-board loop-close): wp-comment-
                    sync's digest lane routes a member comment to a
                    kanban card; the actioning agent replies here as
                    itself and records the returned comment id in card
                    comms. devin/ada callers may only post `as`
                    themselves; chaba/tony may use any configured
                    identity. Identities live in
                    ~/.config/secrets/wp-agent-users.env (created by
                    scripts/wp-boards/ensure-agent-users.py) — agents
                    never hold WP creds; the comment posts with
                    status=approve so it skips the hold queue.
  POST /wp       {op, ...} — the wp-boards content door (card
                    nesttools-door-wp-cms-writes): get|list|tags reads
                    and create|upsert|update|upload_media writes over
                    the agent-writable post types (posts/pages/place/
                    trip/expense/contact/reminder/asset). Agents never
                    hold WP creds — wp-boards.env stays on this host.
                    status defaults private on create; upsert keys on
                    slug; tags/person resolve server-side.
  POST /publish  {canonical PublicationEvent} — provider-neutral
                  publication door (card devnest-publication-adapter-layer,
                  scripts/board/publication.py): one event fans out to
                  sink adapters — nest_job (execution state), lesson CPT
                  (Education), report dossier (ada-cms-pages), news CPT,
                  telegram, card comms (audit), json ledger. Idempotent
                  (idempotency_key), outbox-retried, noise-policed,
                  private-first visibility. {op:"sinks"} returns the
                  capability table; {op:"drain"} retries the outbox.
                  The legacy /job /lesson /report /comment endpoints
                  remain as compatibility adapters — /publish routes
                  through the SAME writer functions, so WP is only one
                  adapter and any second sink receives the same event.
  POST /card     {id?, title, column?, note?, help?, text?, from?,
                  spec?, report?, action?, queue?, brief?, priority?,
                  tags?, program?, blocked_by?, on_exists?}
      creates a card — including ARMED dispatch cards (report-session-loop
      §1a). spec is stored verbatim; when absent and report (a cms slug
      ^[a-z0-9-]{1,80}) is set, spec is composed from REPORT_SPAWN_TEMPLATE
      so every spawn caller files an identical card. action {type:
      dispatch|manual, repo?} — repo must be in the dispatch whitelist
      (dispatch_repos.repos, $DISPATCH_DIR/repos.conf); unknown action
      keys are dropped (a caller cannot pre-seed status/runner). queue:true
      sets action.status=queued in the same locked write — no create+queue
      race; queue:false files unarmed. queue absent defaults to armed for
      agent-filed specced backlog cards (from=devin, spec: non-empty —
      the OPS-2688 follow-up loop closure; tony/ada/chaba filings and
      spec-less cards still need an explicit queue:true). priority ∈ high|medium|low; tags is a list; brief/program/
      blocked_by are pass-throughs. on_exists: 'error' (default — 400 on a
      duplicate id) or 'queue': an existing card that is already
      queued/running returns its status ('already active'), otherwise it
      is re-armed to queued + comms 're-spawned from report page' — a
      second click on a report page's spawn button is safe. Response
      carries id (+ status when the card is armed).
  POST /card-set {id, set:{lane?, executor?, model?, task_class?, tags?,
                           paid_approved?,
                           spec_verified?, priority?, auto_done_when?,
                           autonomy?, ref?, ansible?},
                  from, reason}
      the routing-field door (card board-api-card-lane-executor-edit):
      corrects action.lane / action.executor / action.model / tags /
      paid_approved on an EXISTING card without a hand YAML edit.
      Whitelisted fields only — workflow fields (column, requests,
      comms) stay producer/human-owned and are refused. lane must be in
      valid_lanes() (LANE_MODELS ∪ LANE_EXECUTORS minus catalog-retired
      lanes — note 'devin' is NOT a lane; executor=devin pins devin),
      executor in dr.EXECUTORS, model a model id resolvable for the
      effective executor, and an empty value clears the field. tags
      takes a list (replace, <=20, each <=40 chars) or {add:[], remove[]}.
      paid_approved is a bool stamp. spec_verified, priority,
      auto_done_when, autonomy, ref and ansible are card-level fields
      (not routing): admitted on ANY card — including manual backlog
      cards
      with no dispatch action — and may be set while a dispatch runs;
      spec_verified must be YYYY-MM-DD, a real date, not in the future
      ('' clears); priority must be in PRIORITIES high|medium|low
      ('' clears); auto_done_when is a string/list of <=10 exprs
      (<=160 chars each); autonomy is t1|t2|t3; ref is CAT-NNNN or
      'next'/'auto' and must be unique across live + archived cards.
      ansible is the OPS-3150 ansible-first disposition — a playbook
      path or 'na: <reason>' ('' clears); the claim gate and
      card-schema warning read it.
      An explicit lane set drops
      lane_source so it counts as author-set and wins over the
      queue-time classifier. Routing fields refuse while the card is
      running or claimed; every edit appends an audit comms line
      recording `by <from>: <reason>`.

Writes are serialized with an flock so concurrent clicks don't race.
ALL card writes must go through this API — any direct card-YAML edit
outside it (scripts, dispatch rails, hand fixes) must hold LOCK
(/tmp/board-api.lock) first or it races the server. The acquire is
bounded (BOARD_API_LOCK_WAIT_S, default 25s): a saturated lock answers
503 + retry_after BEFORE any mutation, so a client timeout can't leave
a write landing silently behind it; waits/holds past BOARD_API_LOCK_SLOW_S
(5s) log to the journal. The lock's protected checkout is declared in
/tmp/board-api.lock.repo so pulls of other checkouts don't contend.

Unified mutation door (card nest-api-unified-mutation-service): the
namespaced write endpoints beyond card files — WP lesson/nest_job CPTs,
MDDB ada-cms-pages, focus-inbox — live here too so agents never hold
WP/mddb creds (same reason Colab stays credential-free). Remote-backed
writes (/lesson, /job, /report) serialize under WP_LOCK, NOT the card
flock — a 45s WP REST call must not stall /comment.

Write auth (card board-api-auth): POSTs need a verified identity —
either the Tailscale-User-Login header that tailscale serve injects on
tailnet-authed requests, or a direct loopback caller (dispatch rails,
systemd units, card-pipeline — they hit 127.0.0.1:8787 with no
X-Forwarded-For). A LAN client can forge the login header, but Caddy
appends the real client IP to X-Forwarded-For at every hop, so a forged
request still carries a non-tailnet/non-loopback address in the chain
and is denied. Reads (GET /cards, /health) stay open. Caddy also denies
unauthenticated non-GETs at the edge (stacks/web/Caddyfile).
BOARD_API_ALLOWED_LOGINS (comma list) optionally restricts which
tailnet logins may write; unset = any tailnet identity.

Accept-loop resilience (card board-api-accept-loop-wedge-auto-restart):
handler spawns run on a bounded worker pool off the accept thread, and a
liveness watchdog probes GET /health end-to-end — LIVENESS_FAILS
consecutive failures exits nonzero for systemd Restart=on-failure and
drops one alert record that the next boot posts as a card comms. Knobs:
BOARD_API_SPAWN_WORKERS (4), BOARD_API_SPAWN_QUEUE_MAX (256),
BOARD_API_LIVENESS_INTERVAL_S (5), BOARD_API_LIVENESS_TIMEOUT_S (6),
BOARD_API_LIVENESS_FAILS (3), BOARD_API_LIVENESS_WATCHDOG=0 disables,
BOARD_API_WATCHDOG_DIR (~/.local/state/board-api-watchdog),
BOARD_API_ALERT_CARD (board-api-watchdog-alerts).

Smoke test: python3 scripts/board/board-api.py --selftest
"""
import base64
import copy
import fcntl
import faulthandler
import fnmatch
import gzip
import hashlib
import hmac
import http.client
import json
import mimetypes
import os
import queue
import re
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.cookiejar import CookieJar
from datetime import date, datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address, ip_network
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io
import dispatch_repos as dr
import board_notify as bn
import host_status as hs
import publication as pub
import opencode_command as opc
import board_views as bv
import verify_contract as vc
import card_schema as cschema

# libyaml: same emit/parse semantics as the pure-Python safe pair,
# ~10-20x faster — a pure-Python round-trip on fat cards measured
# save_ms up to ~16s INSIDE the card flock (2026-11-20 profiling,
# board-api-lock-contention). Falls back cleanly without libyaml.
_YAML_DUMP = getattr(yaml, "CSafeDumper", yaml.SafeDumper)
_YAML_LOAD = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

REPO = Path(__file__).resolve().parent.parent.parent
CARD_DIR = REPO / "docs/ssot/kanban/cards"
# DevNest lane catalog — retired/removed lanes drop out of valid_lanes();
# the selftest redirects this to a tmp file for the mtime-cache test.
LANES_FILE = REPO / "docs/ssot/infrastructure/ssot.devnest-lanes.yml"
# Event-class registry — the coverage source for create-time dedupe
# comms (card ops-priority-door-and-dedupe); the selftest redirects
# this to a tmp file for the fake-row test.
EVENT_TAXONOMY_FILE = REPO / "docs/ssot/event-taxonomy.yml"
# /attach store (board-attachments-photo-image-evidence): kept inside the
# repo so uploads commit + propagate exactly like card YAML; the board
# app can't see this tree directly (/srv/public is all the web container
# mounts) — render-board2 mirrors it under apps/board2/attachments/.
ATTACH_DIR = REPO / "docs/ssot/kanban/attachments"
ATTACH_MAX_BYTES = int(os.environ.get(
    "BOARD_API_ATTACH_MAX_BYTES", str(12 * 1024 * 1024)))
# extension whitelist — anything off-list could be served back from the
# board origin with an executable content-type (html/svg/js = XSS)
ATTACH_EXTS = {
    "jpg", "jpeg", "png", "gif", "webp", "avif", "bmp", "tif", "tiff",
    "heic", "heif",
    "pdf", "mp4", "m4v", "mov", "webm", "mkv",
    "txt", "log", "md", "csv", "json", "zip", "gz",
}
RENDER = REPO / "scripts/render-board.py"
RENDER2 = REPO / "scripts/render-board2.py"
LOCK = Path("/tmp/board-api.lock")
# Render flock — same file git-safe-pull's pull phase and
# board-render-guard serialize on. acquire_lock is bounded LOCK_NB:
# an unbounded flock here is the 2026-11-25 wedge class — on py<=3.13
# fcntl.flock holds the GIL while blocked, so a contended render lock
# (a multi-minute pull phase) froze EVERY board-api thread.
RENDER_LOCK = Path(os.environ.get("BOARD_API_RENDER_LOCK",
                                  "/tmp/board-render.lock"))
RENDER_LOCK_WAIT_S = float(os.environ.get(
    "BOARD_API_RENDER_LOCK_WAIT_S", "30"))
# Bounded write-lock wait (OPS-1314, 2026-11-16 incident): an unbounded
# LOCK_EX queues a writer behind git-safe-pull's whole pull phase
# (1-6min when upstream moved) — the client's 30-60s timeout dies first,
# the write then lands anyway → duplicate comms and phantom "failed"
# posts. Wait up to LOCK_WAIT_S, then answer 503 BEFORE any mutation so
# a retry can't duplicate. LOCK_SLOW_S is the journal-side measurement:
# waits/holds past it log wait= held= per request.
LOCK_WAIT_S = float(os.environ.get("BOARD_API_LOCK_WAIT_S", "25"))
LOCK_SLOW_S = float(os.environ.get("BOARD_API_LOCK_SLOW_S", "5"))
# Sentinel naming the checkout this lock protects. git-safe-pull reads
# it and skips the shared lock when pulling a DIFFERENT checkout (e.g.
# the exec tree on the board host) — that pull's autostash window is in
# its own tree and stealing the lock for minutes stalls every API write
# for zero protection (2026-11-16: repo-sync + kanban-commit pull phases
# back-to-back queued writers for minutes).
LOCK_REPO_SENTINEL = Path(str(LOCK) + ".repo")
PORT = int(os.environ.get("BOARD_API_PORT", "8787"))
_PROC_STARTED = time.time()
ACTORS = {"devin", "ada", "chaba", "tony"}
TRANSITIONS = {"queue", "close", "hold", "retry", "claim", "move",
               "finish", "session", "archive", "retire", "unarchive"}


class AttemptCapError(ValueError):
    """A claim hit the dispatch attempt cap and parked the card. The
    request handler catches this to persist the park before answering 400
    — a bare ValueError left the card queued and every runner re-tried
    it every minute (2026-11-24 capped-queue churn)."""


class RoutingConflictError(AttemptCapError):
    """A claim hit a lane_envelope/executor routing conflict (OPS-2612).
    Subclasses AttemptCapError so the request handler persists the
    comms note before answering 400 — the card stays queued for a
    routing fix instead of executing the wrong profile."""
# done+verified cards older than this move to cards/archive/ via
# /action do=archive (KNB-1178; SSOT column_sla.done convention).
ARCHIVE_MIN_DAYS = float(os.environ.get("BOARD_API_ARCHIVE_DAYS", "7"))
# Queue-time lane classification (OPS-0838): when a card queues with no
# lane/executor, run the fleet classifier once and persist the pin.
# kk-mac-auto-lane-classifier (2026-11-13): a bounded read-only task
# class first self-routes to executor=kk_mac_local (dr.kk_mac_route) —
# no author pin needed; strict executors stay explicit-only.
BOARD_CLASSIFY_AT_QUEUE = \
    os.environ.get("BOARD_CLASSIFY_AT_QUEUE", "1") == "1"
# Keep Antigravity reserved for explicit quick-fix pins by default.
# Set BOARD_AGY_AUTO_ROUTE=1 to allow queue-time auto-routing/spillover.
BOARD_AGY_AUTO_ROUTE = os.environ.get("BOARD_AGY_AUTO_ROUTE", "0") == "1"
COLUMNS = {"lab", "backlog", "doing", "review", "done"}

# /card spawn fields (report-session-loop §1a)
REPORT_SLUG_RE = r"[a-z0-9-]{1,80}"
REPORT_SPAWN_TEMPLATE = (
    "Work on the CMS report '{slug}' — \"{title}\".\n"
    "Report: ada-cms-pages/{slug}\n"
    "This card is report-linked (report: {slug}) — read the report first, "
    "keep it updated per the report rails, and post progress to this card."
)
PRIORITIES = {"high", "medium", "low"}
ACTION_TYPES = {"dispatch", "manual"}
# dict-option `action:` values answer-sweep.py will execute verbatim —
# keep in sync with answer-sweep.ACTIONS (KNB-0180)
OPTION_ACTIONS = {"queue", "retry", "close", "hold", "none"}
LLM_KEY_ALIASES = {"ada", "chaba", "bench", "kk", "michael", "cline",
                   "devnest", "ocb", "paid"}
# action keys a caller may set — status/runner/task_id are board-owned and
# silently dropped so a spawn can't fake a running card. verify_* are the
# held-out verifier contract read by the opencode profile verify.py
# fixtures (OPS-1014: they were never settable through this door, so
# doc-draft sentinel checks were unreachable — card
# doc-draft-verifier-semantic-gap).
ACTION_KEYS = ("type", "repo", "host", "labels", "button", "model",
               "executor", "agent_profile", "profile", "target_host",
               "artifact", "artifact_contract", "task_class", "prompt",
               "expect", "lane",
               "subject_host", "llm_key_alias", "lane_envelope", "nlm_notebook",
               "nlm_source_file", "nlm_source_text", "nlm_source_url",
               "hermes_seed_file", "hermes_max_lessons",
               "verify_contains", "verify_sections", "verify_regex",
               "verify_min_terms", "touched_paths")

# --- write gate (card board-api-auth) ------------------------------------
LOOPBACK_NETS = [ip_network("127.0.0.0/8"), ip_network("::1/128")]
TRUSTED_NETS = LOOPBACK_NETS + [
    ip_network("100.64.0.0/10"),       # tailnet CGNAT
    ip_network("fd7a:115c:a1e0::/48"), # tailnet ULA
]
ALLOWED_LOGINS = {x.strip() for x in
                  os.environ.get("BOARD_API_ALLOWED_LOGINS", "").split(",")
                  if x.strip()}
EDGE_KEY = os.environ.get("BOARD_API_EDGE_KEY", "")


def _in_nets(ip_s: str, nets: list) -> bool:
    try:
        ip = ip_address(ip_s)
    except ValueError:
        return False
    return any(ip in n for n in nets)


def caller_identity(headers, peer_ip: str) -> str:
    """Verified writer identity: the tailnet login, 'edge:<cf-email>' for
    the public caddy-edge, 'local' for a direct loopback caller, or ''
    when the request may not write.

    tailscale serve injects Tailscale-User-Login on tailnet-authed
    requests; Caddy appends the real client IP to X-Forwarded-For at
    every hop, so a forged login header from LAN still leaves a LAN
    address in the chain -> denied. Local automation posts straight to
    127.0.0.1:8787 (loopback peer, no XFF) and is trusted.

    Edge lane (card board-api-auth / public-vhost writes): the CF-Access-
    gated edge injects X-Board-Edge-Key on proxied requests — anything
    that reached that vhost already passed Cloudflare Access, and the
    Cf-Access-Authenticated-User-Email header gives per-user attribution.
    The key is compared constant-time and must come from the edge's env,
    never from client JS."""
    if EDGE_KEY and hmac.compare_digest(
            (headers.get("X-Board-Edge-Key") or "").encode(),
            EDGE_KEY.encode()):
        email = (headers.get("Cf-Access-Authenticated-User-Email")
                 or "").strip()
        return "edge:" + (email or "cf")
    login = (headers.get("Tailscale-User-Login") or "").strip()
    xff = [h.strip() for h in
           (headers.get("X-Forwarded-For") or "").split(",") if h.strip()]
    if login:
        if ALLOWED_LOGINS and login not in ALLOWED_LOGINS:
            return ""
        if _in_nets(peer_ip, TRUSTED_NETS) and \
                all(_in_nets(h, TRUSTED_NETS) for h in xff):
            return login
        return ""
    if not xff and _in_nets(peer_ip, LOOPBACK_NETS):
        return "local"
    return ""


def now() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M")


_ARCHIVE_INDEX = {"t": 0.0, "map": {}}
_ARCHIVE_INDEX_TTL = 60.0

# Top-level `id:`/`ref:` extractor for miss-path scans. A drifted or
# ref-addressed lookup (e.g. KNB-0233) used to yaml.safe_load ALL ~1000
# cards under the card flock — measured card_path_ms=59598 on idc03
# (2026-11-20), the >25s holds behind the 503 storm. The line scan
# covers every shape the repo's writers emit (block style, optional
# quotes/comments); a file where NO id:/ref: line is found falls back
# to a real parse so odd YAML (anchors, flow style) still resolves.
_KEY_RE = re.compile(r"^(id|ref)[ \t]*:[ \t]*['\"]?([^\s'\"#]+)", re.M)


def _text_id_ref(text: str) -> dict:
    """{id?, ref?} scalars visible to a line scan; last key wins to
    match yaml semantics on duplicate keys."""
    out = {}
    for k, v in _KEY_RE.findall(text):
        out[k] = v
    return out


def _cand_id_ref(cand: Path) -> dict:
    """id/ref of a card file via the text scan, yaml-parsed only when no
    top-level id:/ref: line exists at all."""
    try:
        text = cand.read_text()
    except OSError:
        return {}
    kv = _text_id_ref(text)
    if kv:
        return kv
    try:
        c = yaml.safe_load(text) or {}
    except Exception:
        return {}
    if isinstance(c, dict):
        return {k: v for k in ("id", "ref")
                if (v := c.get(k)) is not None}
    return {}


def _archive_index() -> dict:
    """id/ref/stem -> path for cards/archive/*.yml, cached 60s. The
    archive only changes via /action do=archive (which commits through
    this process), so a short TTL is safe and keeps lookups O(1)."""
    now_t = time.time()
    if now_t - _ARCHIVE_INDEX["t"] < _ARCHIVE_INDEX_TTL:
        return _ARCHIVE_INDEX["map"]
    m = {}
    adir = CARD_DIR / "archive"
    if adir.is_dir():
        for cand in adir.glob("*.yml"):
            kv = _cand_id_ref(cand)
            for k in (kv.get("id"), kv.get("ref"), cand.stem):
                if k:
                    m.setdefault(str(k), cand)
    _ARCHIVE_INDEX.update(t=now_t, map=m)
    return m


def card_path(cid: str) -> Path:
    t0 = _phase_clock()
    try:
        if not cid or "/" in cid or ".." in cid:
            raise ValueError("bad card id")
        p = CARD_DIR / f"{cid}.yml"
        if not p.exists():
            # filename/id drift happens when a session renames a card's
            # id without renaming the file — fall back to an id-field
            # scan so respond/action/comment still find it. Refs
            # (ADA-0042) resolve through the same scan — as a text pass,
            # not a per-file YAML parse in the flock (see _KEY_RE).
            for cand in CARD_DIR.glob("*.yml"):
                kv = _cand_id_ref(cand)
                if kv.get("id") == cid or kv.get("ref") == cid:
                    return cand
            # archived cards stay resolvable via the cached archive index
            # (KNB-1178) — a per-request yaml scan of cards/archive/ would
            # be too slow for the GET path
            cand = _archive_index().get(cid)
            if cand:
                return cand
            raise ValueError(f"no card {cid}")
        return p
    finally:
        _phase_add("card_path_ms", t0)


# Card refs — human handle CAT-NNNN (Tony 2026-10-11). Slug stays the
# canonical key (filename/API); ref is for voice/TG/display. Global
# sequence in CARD_DIR/.ref-seq; allocated under the write flock so
# multi-host creates can't collide. Resolved per-call, not at import —
# selftest redirects CARD_DIR and must not touch the real .ref-seq.
REF_RE = re.compile(r"^[A-Z]{3}-\d{4}$")
REF_CATS = {
    "ada": "ADA", "voice": "ADA", "chat": "ADA",
    "infra": "SYS", "host": "SYS", "hosts": "SYS", "network": "SYS",
    "tailscale": "SYS", "macbook": "SYS",
    "dispatch": "OPS", "ops": "OPS", "worktree": "OPS", "runner": "OPS",
    "fleet": "OPS", "restore": "OPS", "remote-access": "OPS",
    "kanban": "KNB", "board": "KNB", "card": "KNB", "cards": "KNB",
    "audit": "AUD", "monitoring": "AUD", "verify": "AUD",
    "ha": "HOM", "home-assistant": "HOM", "dashboard": "HOM",
    "secret": "SEC", "secrets": "SEC", "key": "SEC", "security": "SEC",
    "rotation": "SEC", "auth": "SEC",
    "mddb": "MEM", "memory": "MEM", "embedding": "MEM",
    "cast": "MED", "media": "MED", "cctv": "MED", "gev": "MED",
    "devin": "DEV", "cli": "DEV", "skill": "DEV", "tools": "DEV",
    "bench": "BEN", "benchmark": "BEN",
}
REF_DEFAULT = "OPS"
# id-slug keywords → category, for legacy cards without tags.
# First match wins — order is the priority.
REF_ID_HINTS = (
    ("audit", "AUD"), ("ada-", "ADA"), ("voice", "ADA"), ("gemini", "ADA"),
    ("memory", "MEM"), ("mddb", "MEM"), ("embed", "MEM"),
    ("secret", "SEC"), ("key", "SEC"), ("auth", "SEC"), ("secur", "SEC"),
    ("kanban", "KNB"), ("board", "KNB"), ("card", "KNB"), ("report", "KNB"),
    ("cms", "KNB"), ("ssot", "KNB"),
    ("runner", "OPS"), ("dispatch", "OPS"), ("worktree", "OPS"),
    ("host", "SYS"), ("macbook", "SYS"), ("tailnet", "SYS"),
    ("network", "SYS"), ("wifi", "SYS"), ("ssh", "SYS"),
    ("ha-", "HOM"), ("home-", "HOM"), ("dashboard", "HOM"),
    ("cam", "MED"), ("cctv", "MED"), ("cast", "MED"), ("gev", "MED"),
    ("yt-", "MED"), ("media", "MED"), ("screen", "MED"),
    ("devin", "DEV"), ("cli", "DEV"), ("skill", "DEV"),
    ("bench", "BEN"), ("cascade", "BEN"),
)


def _ref_seed() -> int:
    """Highest ref number on disk — live cards plus cards/archive/
    snapshots (an archived ref is still spoken for; _ref_users checks
    both trees)."""
    hi = 0
    cands = list(CARD_DIR.glob("*.yml"))
    adir = CARD_DIR / "archive"
    if adir.is_dir():
        cands += list(adir.glob("*.yml"))
    for cand in cands:
        r = _cand_id_ref(cand).get("ref") or ""
        m = re.match(r"^[A-Z]{3}-(\d{4})$", str(r))
        if m:
            hi = max(hi, int(m.group(1)))
    return hi


# Durable ref high-water mark (card board-api-ref-allocator-collision):
# .ref-seq is a TRACKED file under docs/ssot/kanban/cards/ — a path
# git-safe-pull resolves upstream-wins — so an increment that has not
# been committed yet can be reverted by the next pull/autostash pop,
# and the next alloc re-issues the same ref (MEM-1732 x2, KNB-1749 x2
# on 2026-12-19). The state file is written synchronously under the
# same write flock, so it survives git ops and process restarts;
# .ref-seq stays as the git-visible mirror. Lives outside the repo so
# kanban-commit's `git add docs/ssot/` can never sweep it up; disabled
# (returns None) when CARD_DIR has been redirected (selftest/tmp) so
# test allocations can't burn production refs.
_REF_SEQ_STATE_ENV = "BOARD_API_REF_SEQ"


def _ref_state_path() -> "Path | None":
    override = os.environ.get(_REF_SEQ_STATE_ENV)
    if override:
        return Path(override)
    try:
        if CARD_DIR.resolve().is_relative_to(REPO.resolve()):
            return (Path.home() / ".local" / "state" / "chaba"
                    / "board-api-ref.seq")
    except (OSError, ValueError):
        pass
    return None


_ref_seed_hi: dict = {"n": None}
_ref_hi_mem: dict = {"n": 0}
# Re-seed cadence (board-api-ref-allocator-collision-guard): card files
# can arrive via git merge — dispatch worktrees, kanban-commit pulls,
# the card-union merge driver — without ever passing the write door, so
# a once-per-process seed goes stale and the allocator re-issues a ref
# that already exists on disk. Re-scanning the card tree at this cadence
# is cheap (text scan, no YAML parse) and the seed only ever moves up.
_REF_SEED_TTL_S = float(os.environ.get(
    "BOARD_API_REF_SEED_TTL_S", "300"))
_ref_seed_at = {"t": 0.0}


def _ref_disk() -> int:
    """Highest ref visible on disk: .ref-seq mirror + state file."""
    hi = 0
    for p in (CARD_DIR / ".ref-seq", _ref_state_path()):
        if p is None:
            continue
        try:
            hi = max(hi, int(p.read_text().strip() or 0))
        except (OSError, ValueError):
            pass
    return hi


def _ref_floor() -> int:
    """Committed-card seed, refreshed at most every _REF_SEED_TTL_S
    (externally-merged card files would otherwise stay invisible to
    the allocator for the life of the process), then monotonic —
    never moves backwards."""
    now = time.monotonic()
    if (_ref_seed_hi["n"] is None
            or now - _ref_seed_at["t"] > _REF_SEED_TTL_S):
        hi = _ref_seed()
        if _ref_seed_hi["n"] is None or hi > _ref_seed_hi["n"]:
            _ref_seed_hi["n"] = hi
        _ref_seed_at["t"] = now
    return _ref_seed_hi["n"]


def _ref_high_water() -> int:
    """max(committed seed, disk mirrors, this process's own allocations)
    — never moves backwards, so a git revert of .ref-seq cannot cause
    ref reuse even when the durable state file is disabled (selftest)."""
    hi = max(_ref_floor(), _ref_disk(), _ref_hi_mem["n"])
    _ref_hi_mem["n"] = hi
    return hi


def _ref_store(n: int) -> None:
    """Persist n to the durable state file AND the .ref-seq mirror.
    Caller holds the write flock."""
    _ref_hi_mem["n"] = n
    sp = _ref_state_path()
    if sp is not None:
        try:
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(f"{n}\n")
        except OSError:
            pass
    try:
        (CARD_DIR / ".ref-seq").write_text(f"{n}\n")
    except OSError:
        pass


def alloc_ref(cat: str) -> str:
    """Allocate the next global ref under the caller's write flock."""
    n = _ref_high_water() + 1
    _ref_store(n)
    return f"{cat}-{n:04d}"


def note_ref(ref: str) -> None:
    """Reserve an explicitly assigned ref (OPS-1037 collision).

    do_create only called alloc_ref() for auto-refs, so a card created
    with an explicit ref never advanced the counter: the next auto-ref
    reused the same number (e.g. ops-manual-command-api-mcp-efficiency-
    followups took OPS-1037 on 10-31, then ops-1037 was auto-minted on
    11-02 with the same ref). Explicit refs are first-class claims — bump
    the counter to at least their number, never backwards. Caller holds
    the write flock; _queue_commit persists .ref-seq with the card.
    """
    n = int(str(ref)[4:])  # REF_RE already guaranteed CAT-NNNN
    if n > _ref_high_water():
        _ref_store(n)


def ref_cat(card: dict, body: dict) -> str:
    """Pick the 3-letter category: explicit cat/ref prefix > tag map > OPS."""
    explicit = str(body.get("cat") or "").strip().upper()
    if explicit in set(REF_CATS.values()):
        return explicit
    want = str(body.get("ref") or "").strip().upper()
    if REF_RE.match(want):
        return want[:3]
    for t in body.get("tags") or card.get("tags") or []:
        c = REF_CATS.get(str(t).strip().lower())
        if c:
            return c
    slug = str(card.get("id") or "").lower()
    for kw, c in REF_ID_HINTS:
        if kw in slug:
            return c
    return REF_DEFAULT


def _ref_users(ref: str) -> list:
    """(path, id) pairs of every card file carrying `ref` — live cards
    plus cards/archive/ snapshots (card-archive/*-history logs carry no
    top-level ref). Text-scan only (see _KEY_RE): a /card-set ref edit
    runs inside the write flock, so this stays a cheap line scan rather
    than a per-file YAML parse of ~3.5k cards."""
    out = []
    cands = list(CARD_DIR.glob("*.yml"))
    adir = CARD_DIR / "archive"
    if adir.is_dir():
        cands += list(adir.glob("*.yml"))
    for cand in cands:
        kv = _cand_id_ref(cand)
        if str(kv.get("ref") or "") == ref:
            out.append((cand, str(kv.get("id") or cand.stem)))
    return out


# Lock-hold watchdog (card board-api-wedged-8min-on-hung-outbound-h-
# 389be8): the 2026-11-25 wedge held the card flock AND WP_LOCK ~8min
# behind an upstream call that never returned while every endpoint —
# including lock-free /health — timed out, with no journal trace of
# where the time went. acquire_lock now records each held flock and a
# daemon thread dumps every thread's stack to the journal once a hold
# exceeds LOCK_HOLD_ALERT_S, so the next wedge names its culprit
# instead of needing a live py-spy mid-outage. The 'alerted' flag
# re-arms on the next acquire — one dump per hold episode.
LOCK_HOLD_ALERT_S = float(os.environ.get(
    "BOARD_API_LOCK_HOLD_ALERT_S", "120"))
LOCK_WATCHDOG_S = float(os.environ.get(
    "BOARD_API_LOCK_WATCHDOG_S", "5"))
_held_locks: dict = {}
_held_mu = threading.Lock()


def _hold_mark(path: Path) -> None:
    with _held_mu:
        _held_locks[str(path)] = {
            "since": time.monotonic(),
            "thread": threading.current_thread().name,
            "alerted": False}


def _hold_unmark(path: Path) -> None:
    with _held_mu:
        _held_locks.pop(str(path), None)


class _TrackedLock:
    """File wrapper acquire_lock returns — close() releases the flock
    and clears the watchdog's hold record. __getattr__ passthrough keeps
    it file-like for callers that need more than close()."""

    __slots__ = ("_f", "_path")

    def __init__(self, f, path: Path):
        self._f = f
        self._path = path

    def close(self) -> None:
        try:
            self._f.close()
        finally:
            _hold_unmark(self._path)

    def __getattr__(self, name):
        return getattr(self._f, name)


def _lock_holds_snapshot() -> dict:
    """Live flock holds this process owns — surfaced on /lock-stats."""
    now = time.monotonic()
    with _held_mu:
        return {p: {"held_s": round(now - h["since"], 1),
                    "thread": h["thread"]}
                for p, h in _held_locks.items()}


def acquire_lock(path: Path, timeout_s: float):
    """Bounded LOCK_EX acquire — fcntl.flock has no timeout, so retry
    LOCK_NB until the deadline. Returns (open file, wait_seconds) or
    None when the lock stayed contended. A None answer MUST happen
    before any mutation so the caller can 503 and a retry can't
    duplicate a write (the 2026-11-16 stall mode)."""
    lf = path.open("w")
    t0 = time.monotonic()
    while True:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _hold_mark(path)
            return _TrackedLock(lf, path), time.monotonic() - t0
        except BlockingIOError:
            if time.monotonic() - t0 >= timeout_s:
                lf.close()
                return None
            time.sleep(0.25)


def _lock_watchdog_tick() -> None:
    """One watchdog pass — a hold past LOCK_HOLD_ALERT_S dumps all
    thread stacks to the journal (faulthandler -> stderr) once per
    hold episode."""
    now = time.monotonic()
    with _held_mu:
        due = [(p, h) for p, h in _held_locks.items()
               if not h["alerted"]
               and now - h["since"] >= LOCK_HOLD_ALERT_S]
        for _p, h in due:
            h["alerted"] = True
    for p, h in due:
        sys.stderr.write(
            f"board-api LOCK-HOLD-ALERT {p} held "
            f"{now - h['since']:.0f}s (>= {LOCK_HOLD_ALERT_S:.0f}s) "
            f"by {h['thread']} — dumping thread stacks\n")
        try:
            faulthandler.dump_traceback()
        except Exception as e:
            sys.stderr.write(f"board-api stack dump failed: {e}\n")


def _lock_watchdog_loop() -> None:
    while True:
        time.sleep(LOCK_WATCHDOG_S)
        try:
            _lock_watchdog_tick()
        except Exception as e:
            sys.stderr.write(f"board-api lock watchdog error: {e}\n")


# Lock-wait telemetry (card board-api-lock-contention): per-endpoint
# histogram of seconds spent acquiring the card flock, so a convoy
# regression is one GET /lock-stats away instead of a journal grep.
_LOCK_STAT_BUCKETS = (0.05, 0.25, 1, 2, 5, 10, 25)
_lock_stats: dict = {}
_lock_stats_mu = threading.Lock()


def _lock_stat(path: str, wait_s: float, hold_s: float = 0.0,
               timeout: bool = False, phases: dict | None = None) -> None:
    b = next((f"<{x:g}s" for x in _LOCK_STAT_BUCKETS if wait_s < x),
             f">={_LOCK_STAT_BUCKETS[-1]:g}s")
    hb = next((f"h<{x:g}s" for x in _LOCK_STAT_BUCKETS if hold_s < x),
              f"h>={_LOCK_STAT_BUCKETS[-1]:g}s")
    with _lock_stats_mu:
        st = _lock_stats.setdefault(
            path, {"n": 0, "timeouts": 0,
                   "wait_s_total": 0.0, "wait_s_max": 0.0,
                   "hold_s_total": 0.0, "hold_s_max": 0.0})
        st["n"] += 1
        st["wait_s_total"] = round(st["wait_s_total"] + wait_s, 3)
        st["wait_s_max"] = max(st["wait_s_max"], round(wait_s, 3))
        st["hold_s_total"] = round(st["hold_s_total"] + hold_s, 3)
        st["hold_s_max"] = max(st["hold_s_max"], round(hold_s, 3))
        st[b] = st.get(b, 0) + 1
        st[hb] = st.get(hb, 0) + 1
        if timeout:
            st["timeouts"] += 1
        # in-flock phase attribution — where hold time went (the
        # card_path_ms=59598 convoy was invisible until these were
        # per-request counters surfaced on /lock-stats)
        for k in ("load_ms", "save_ms", "card_path_ms"):
            v = round(float((phases or {}).get(k) or 0.0), 1)
            if v:
                st[k + "_total"] = round(
                    st.get(k + "_total", 0.0) + v, 1)
                st[k + "_max"] = max(st.get(k + "_max", 0.0), v)


# In-flock phase timing (board-api-residual-lock-holds): commits moved
# post-lock in f1f0b yet holds still hit ~80s, and the slow-lock journal
# line couldn't say where the time went. While do_POST owns the card
# flock, load/save/card_path accumulate milliseconds into this
# thread-local; mutate_ms is the hold remainder (do_* helpers, delivery
# queueing, validation). Printed on the existing slow-lock line only, so
# the next investigation reads the culprit straight off the journal.
# Off-request callers (selftest, _append_comms_note, the post-write
# worker) see on=False and pay one getattr.
_phase_t = threading.local()


def _phase_clock():
    """monotonic() seed for a measured call inside the card flock —
    None when no POST request is being timed so the instrumented
    functions keep zero cost for non-request callers."""
    return time.monotonic() if getattr(_phase_t, "on", False) else None


def _phase_add(name: str, t0) -> None:
    if t0 is not None:
        setattr(_phase_t, name,
                getattr(_phase_t, name, 0.0)
                + (time.monotonic() - t0) * 1000)


def _append_comms_note(cid: str, text: str) -> None:
    """Fold a post-lock note (session delivery/hide results) into comms
    via a second locked write — the work that produced it ran off the
    request path so it never stalled writers. Never raises."""
    try:
        p = card_path(cid)
    except Exception:
        return
    got = acquire_lock(LOCK, LOCK_WAIT_S)
    if got is None:
        sys.stderr.write(
            f"board-api post-write note skipped (lock busy): {text[:80]}\n")
        return
    lf, _w = got
    try:
        card = load(p)
        comms_add(card, "chaba", text)
        card["updated"] = now()
        save(p, card)
    except Exception as e:
        sys.stderr.write(f"board-api post-write note failed: {e}\n")
    finally:
        lf.close()
    commit_async()
    render_async()


_post_write_q = queue.Queue()
_post_write_started = False


def queue_post_write(fn) -> None:
    """Serialize slow request side-effects (ssh session deliveries, db
    hides) on one daemon worker — they must not run inside the card
    flock (~15-30s per unreachable host) nor keep a handler thread busy
    after the response is already sent."""
    global _post_write_started
    if not _post_write_started:
        threading.Thread(target=_post_write_loop, daemon=True).start()
        _post_write_started = True
    _post_write_q.put(fn)


def _post_write_loop() -> None:
    while True:
        fn = _post_write_q.get()
        try:
            fn()
        except Exception as e:
            sys.stderr.write(f"board-api post-write task failed: {e}\n")


def load(p: Path) -> dict:
    t0 = _phase_clock()
    try:
        d = yaml.load(p.read_text(), Loader=_YAML_LOAD) or {}
        if not isinstance(d, dict):
            raise ValueError(f"card {p.name} is not a YAML mapping")
        return d
    finally:
        _phase_add("load_ms", t0)


# Set by do_POST while holding the request flock so the queued commit in
# save() gets a useful message ("board-api comment <id>"); empty outside
# requests (selftest, module importers) where it falls back to the card
# filename.
_pending_label = ""


def save(p: Path, card: dict, extra: list | None = None) -> None:
    """Serialize, verify the dump re-parses as a mapping, then land it
    atomically. A card body that can't round-trip is refused BEFORE the
    file is touched — refuse/rollback at write time, not a corrupted
    card that kills render-board for the next N hours
    (guard-card-yaml-syntax-validation-at-wri; 2026-10-11 incident:
    3 malformed cards wedged the render loop 2.5h). The write's repo
    paths are then queued for the post-lock commit worker (see
    _queue_commit) so they sit dirty for ~seconds, not for a sweep
    interval — short enough that autostash can't eat them in practice."""
    t0 = _phase_clock()
    try:
        # date/datetime scalars (bare `created: 2026-11-09` loads as
        # datetime.date) must persist as quoted strings — plain
        # json.dumps consumers die on them (2026-11-09 /cards 502;
        # card board-api-date-serialization-outage)
        card_io.json_safe(card)
        text = yaml.dump(card, Dumper=_YAML_DUMP, allow_unicode=True,
                         sort_keys=False, width=110)
        if not isinstance(yaml.load(text, Loader=_YAML_LOAD), dict):
            raise ValueError(
                f"refusing to write {p.name}: serialized card did not "
                "re-parse as a mapping")
        # fsync before rename — without it a delayed-allocation writeback
        # can still lose the tail under ENOSPC (2026-11-19 idc03
        # disk-full)
        card_io.atomic_write_text(p, text)
        _queue_commit(p, _pending_label or f"write {p.stem}", extra=extra)
    finally:
        _phase_add("save_ms", t0)


def _act(card: dict) -> dict:
    """card['action'] read accessor — the schema says dict, but marker
    cards carry scalars ('spec-review' on nest-mgr-v2-actuation). One bad
    row must not 500 /queue or crash render-board for the whole board
    (2026-11-17 outage)."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}


def _ensure_act(card: dict) -> dict:
    """Write-path twin of _act: a scalar action is replaced with {} so
    mutation can't TypeError on the marker string."""
    a = card.get("action")
    if not isinstance(a, dict):
        card["action"] = a = {}
    return a


def _claim(card: dict) -> dict:
    """card['claim'] read accessor — same scalar-tolerance as _act."""
    c = card.get("claim")
    return c if isinstance(c, dict) else {}


def _ensure_claim(card: dict) -> dict:
    c = _claim(card)
    if c is not card.get("claim"):
        card["claim"] = c
    return c


def _reqs(card: dict) -> list:
    """card['requests'] read accessor — dict entries only; scalar/garbage
    rows are invisible instead of crashing .get() callers."""
    r = card.get("requests")
    return [x for x in r if isinstance(x, dict)] \
        if isinstance(r, list) else []


def _ensure_reqs(card: dict) -> list:
    r = card.get("requests")
    if not isinstance(r, list):
        card["requests"] = r = []
    return r


# Pending-commit coalescing (card board-api-commit-outside-lock).
# save() used to run git add+commit while holding the request flock —
# every card/comment/action write paid two subprocesses inside the one
# lock that serializes ALL card mutations, so bursts stacked into
# 40-118s holds and the 08:33-09:02 503 storm of 2026-11-19. Now the
# locked section only records repo-relative dirty paths; a dedicated
# worker commits them after the flock is released, debounced like
# render_async so a burst coalesces into the fewest commits. Durability
# is preserved: the worker defers while the card flock is held (a
# request mid-write or git-safe-pull's whole pull+autostash+pop phase),
# respects the gitdir rebase/merge-state guard, and retries every
# COMMIT_RETRY_S until the commit lands — kanban-commit.timer remains
# the sweep backstop. Done-ness is verified by the queued paths'
# porcelain state, not the commit rc (board-api-residual-lock-holds):
# a batch the sweep already committed — or that never had changes — is
# finished, not requeued. BOARD_API_COMMIT=0 restores the sweep-only
# model.
COMMIT_DEBOUNCE_S = float(
    os.environ.get("BOARD_API_COMMIT_DEBOUNCE_S", "0.4"))
COMMIT_RETRY_S = float(
    os.environ.get("BOARD_API_COMMIT_RETRY_S", "5"))
# A path that still won't commit after this many tries is dropped to the
# kanban-commit sweep — a persistently-broken path must not retry+log
# forever (the sweep sees the same dirty tree).
COMMIT_MAX_TRIES = int(os.environ.get("BOARD_API_COMMIT_MAX_TRIES", "60"))
# /action verify-or-loud (card
# board-api-queue-write-verify-lost-race-f85f2f): the 2026-11-18/19
# OPS-0200 losses — 'queued — kanban-dispatch will claim it' answered
# while a git-safe-pull autostash-pop had resolved the raced write to
# HEAD — happened because the response fired before the queued commit
# proved the mutation durable. do:queue|retry|close|hold now wait
# (bounded) for the commit worker, re-read the card, and compare the
# persisted state; a proven mismatch re-applies the verb once under
# the flock, anything unproven answers 503.
# BOARD_API_ACTION_VERIFY_S bounds each flush wait (0 disables).
ACTION_VERIFY_S = float(os.environ.get("BOARD_API_ACTION_VERIFY_S", "8"))
ACTION_VERIFY_LOCK_S = float(
    os.environ.get("BOARD_API_ACTION_VERIFY_LOCK_S", "10"))
# Durable commit outbox (card board-api-commit-gave-up-silent-write-loss,
# OPS-2066): after COMMIT_MAX_TRIES the in-memory queue drops a path and
# trusts the kanban-commit sweep — but a git-safe-pull autostash/rebase
# can revert the dirty file before the sweep lands it, and nothing
# notices (the 2026-12-07 losses). On give-up we snapshot the worktree
# content plus a sha256 of the committed base it was dirty against; a
# slow loop then re-checks each entry: file still holding the snapshot
# -> requeue the commit; file reverted EXACTLY to base -> restore +
# requeue; anything else -> a newer writer owns the path, drop loudly.
# Entries older than OUTBOX_RESTORE_S stop auto-restoring so an
# intentional human revert is never fought — the expiry is logged, not
# silent.
OUTBOX_DIR = Path(os.environ.get(
    "BOARD_API_COMMIT_OUTBOX",
    str(Path.home() / ".local/state/board-api-commit-outbox")))
OUTBOX_SWEEP_S = float(os.environ.get("BOARD_API_OUTBOX_SWEEP_S", "60"))
OUTBOX_RESTORE_S = float(
    os.environ.get("BOARD_API_OUTBOX_RESTORE_S", "86400"))
# Per-file consecutive sweep failures -> quarantine (card
# board-api-outbox-corrupt-quarantine): a permanently-corrupt entry
# (e.g. a 0-byte stub that JSONDecodeErrors every pass) used to retry
# every OUTBOX_SWEEP_S forever. In-memory only — a restart resets the
# count to 1, which is fine for transient errors, so permanent parse
# errors (JSONDecodeError/UnicodeDecodeError — the entry can never
# become readable) skip the count entirely and quarantine on first
# sight (card board-api-outbox-sweep-json-error-spam).
OUTBOX_FAIL_LIMIT = int(os.environ.get("BOARD_API_OUTBOX_FAIL_LIMIT", "5"))
_outbox_fail_counts: dict = {}   # outbox filename -> consecutive failures
_outbox_first_err: dict = {}     # outbox filename -> first error text
_outbox_logged_err: dict = {}    # outbox filename -> last logged error
_pending_commits: dict = {}      # rel path -> label (insertion ordered)
_commit_tries: dict = {}         # rel path -> consecutive failed drains
_commit_mu = threading.Lock()
_commit_flag = threading.Event()
_commit_active = False
_commit_worker_started = False
_outbox_started = False


def _queue_commit(p: Path, label: str, extra: list | None = None) -> None:
    """Record a write's dirty repo paths for the commit worker. Called
    under the request flock where it must stay cheap — no subprocesses.
    An uncommitted card edit in the served checkout is autostash bait
    (board-api-writes-eaten-by-autostash-pops-515009), so the worker is
    nudged immediately; it lands the commit ~debounce+git seconds after
    the flock is released. Committed writes survive every pull path —
    worst case a rebase conflict goes upstream-wins with the local side
    preserved as .local-conflict-* and folded back by
    reconcile-local-conflicts.py."""
    if os.environ.get("BOARD_API_COMMIT", "1") == "0":
        return
    paths = [p] + [Path(x) for x in (extra or [])]
    seq = CARD_DIR / ".ref-seq"
    if seq.exists():
        paths.append(seq)      # ref allocation must persist with the card
    with _commit_mu:
        for q in paths:
            try:
                _pending_commits.setdefault(
                    str(q.relative_to(REPO)), label)
            except ValueError:
                continue       # selftest/tmp paths — not repo files
        pending = bool(_pending_commits)
    if pending:
        commit_async()


def commit_async() -> None:
    """Nudge the commit worker — same shape as render_async."""
    global _commit_worker_started, _outbox_started
    with _commit_mu:
        if not _commit_worker_started:
            threading.Thread(target=_commit_loop, daemon=True).start()
            _commit_worker_started = True
        if not _outbox_started:
            threading.Thread(target=_outbox_loop, daemon=True).start()
            _outbox_started = True
    _commit_flag.set()


def _commit_loop() -> None:
    global _commit_active
    while True:
        _commit_flag.wait()
        _commit_flag.clear()
        time.sleep(COMMIT_DEBOUNCE_S)   # let a burst coalesce
        try:
            while True:
                with _commit_mu:
                    items = dict(_pending_commits)
                    _pending_commits.clear()
                    if items:
                        _commit_active = True
                if not items:
                    with _commit_mu:
                        _commit_active = False
                    break
                rels = list(items)
                label = "; ".join(dict.fromkeys(items.values()))[:110]
                if _commit_paths(rels, label):
                    with _commit_mu:
                        for r in rels:
                            _commit_tries.pop(r, None)
                    continue      # drain anything queued during the commit
                # mid-pull/mid-rebase/index-lock — requeue and retry
                # shortly; a path that keeps failing ages out to the
                # durable outbox (OPS-2066) instead of retrying forever
                gave_up = []
                with _commit_mu:
                    for r in rels:
                        _commit_tries[r] = _commit_tries.get(r, 0) + 1
                        if _commit_tries[r] <= COMMIT_MAX_TRIES:
                            _pending_commits.setdefault(r, items[r])
                        else:
                            _commit_tries.pop(r, None)
                            gave_up.append(r)
                for r in gave_up:
                    sys.stderr.write(
                        f"board-api commit gave up on {r} "
                        f"after {COMMIT_MAX_TRIES} tries — "
                        "outbox+sweep own it\n")
                    _outbox_record(r, items[r])
                time.sleep(COMMIT_RETRY_S)
        except Exception as e:
            # never let the worker die — requeue anything in flight and
            # keep waiting; the sweep is the backstop meanwhile
            sys.stderr.write(f"board-api commit worker error: {e}\n")
            with _commit_mu:
                for r in (items if "items" in dir() else {}):
                    _pending_commits.setdefault(r, items[r])
                _commit_active = False


def _card_lock_held() -> bool:
    """True while a writer or git-safe-pull's pull phase holds the card
    flock. The commit worker defers rather than racing the pull's
    autostash/rebase window — but never HOLDS the flock across a commit:
    request read-modify-write must not queue behind git."""
    try:
        with LOCK.open("w") as lf:
            try:
                fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except BlockingIOError:
                return True
    except OSError:
        return False


def _rels_dirty(rels: list) -> bool | None:
    """git status --porcelain scoped to the queued paths — the batch's
    truth source. False (clean) means the paths were already committed
    (this worker's previous drain, or the kanban-commit sweep raced us
    and won) or never existed: the batch is done no matter what a later
    commit rc says. None = the check itself failed — the caller can't
    prove clean, so it keeps the conservative retry."""
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO), "status", "--porcelain", "--"] + rels,
            capture_output=True, text=True, timeout=15)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return bool(r.stdout.strip())


def _commit_paths(rels: list, label: str) -> bool:
    """Best-effort git add+commit of coalesced repo-relative paths —
    runs on the commit worker, off the request flock. False means the
    batch STILL has dirty queued paths AND the tree can't take a commit
    right now (pull phase holds the card flock, mid-rebase/merge,
    index.lock) — the caller requeues for a retry. True covers
    'committed' AND 'nothing left to commit': done-ness is decided by
    the queued paths' porcelain state, not the commit rc, because
    `git commit -- <rels>` exits 1 whenever the queued paths are already
    clean while OTHER files are dirty — the served checkout always is —
    which used to requeue a finished batch into a 5s 'commit skipped'
    log storm until MAX_TRIES (board-api-residual-lock-holds)."""
    if not rels:
        return True
    try:
        if _card_lock_held():
            return False       # a write or a pull phase owns the checkout
        gd = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--git-dir"],
            capture_output=True, text=True, timeout=10)
        if gd.returncode != 0:
            return True        # not a repo (selftest/tmp) — never retries
        gitdir = Path(gd.stdout.strip())
        if not gitdir.is_absolute():
            gitdir = REPO / gitdir
        if any((gitdir / m).exists() for m in
               ("rebase-merge", "rebase-apply",
                "MERGE_HEAD", "CHERRY_PICK_HEAD")):
            return False       # git is settling — retry, don't race it
        add = subprocess.run(
            ["git", "-C", str(REPO), "add", "--"] + rels,
            capture_output=True, text=True, timeout=15)
        if add.returncode != 0:
            err = (add.stderr or "").strip()
            if "did not match" not in err:
                sys.stderr.write(
                    f"board-api commit add skipped: {err[:200]}\n")
                # transient (index.lock) — done only when the queued
                # paths are provably clean; still-dirty (or an
                # inconclusive check) requeues
                return _rels_dirty(rels) is False
            # git add is all-or-nothing on pathspecs: one queued path
            # that is neither on disk nor in the index (untracked then
            # deleted before the worker ran) must not drop the whole
            # batch — stage the survivors individually.
            staged = []
            for r in rels:
                one = subprocess.run(
                    ["git", "-C", str(REPO), "add", "--", r],
                    capture_output=True, text=True, timeout=15)
                if one.returncode == 0:
                    staged.append(r)
                elif "did not match" not in (one.stderr or ""):
                    # transient (index.lock) — requeue everything so the
                    # staged paths and this one commit together, unless
                    # the sweep provably already left them clean
                    sys.stderr.write(
                        f"board-api commit add skipped {r}: "
                        f"{(one.stderr or '').strip()[:200]}\n")
                    return _rels_dirty(rels) is False
            rels = staged
            if not rels:
                return True    # nothing stageable — sweep owns leftovers
        # verify by repo state: queued paths already clean (the sweep
        # committed between our write and this drain, or they never
        # changed) means the batch is done — committing would rc=1 with
        # 'Changes not staged for commit' over unrelated dirty files and
        # the worker would retry a finished batch forever.
        if _rels_dirty(rels) is False:
            return True
        # --no-verify: save() already round-trip-validates the YAML and the
        # full SSOT/node gate is kanban-commit's job on the 15-min sweep —
        # paying it per write would blow the client timeout. Pathspec scope
        # keeps other staged/dirty work out of the commit.
        r = subprocess.run(
            ["git", "-C", str(REPO), "-c", "user.name=board-api",
             "-c", "user.email=board-api@chaba.local",
             "commit", "--no-verify", "-qm",
             f"board-api {label}"[:120], "--"] + rels,
            capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            err = ((r.stderr or "") + (r.stdout or "")).strip()
            if "nothing to commit" in err.lower():
                return True
            # the sweep can commit between our porcelain gate and this
            # commit — re-verify before calling the batch failed
            if _rels_dirty(rels) is not False:
                sys.stderr.write(
                    f"board-api commit skipped: {err[:200]}\n")
                return False   # still dirty — transient, retry
        return True
    except Exception as e:
        sys.stderr.write(f"board-api commit skipped: {e}\n")
        return False


def commit_pending_flush(timeout_s: float = 15.0) -> bool:
    """Wait until every queued commit has landed (or been confirmed
    uncommittable) — for tests and drains that need the commit observed,
    not just the write."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with _commit_mu:
            done = not _pending_commits and not _commit_active
        if done:
            return True
        time.sleep(0.05)
    return False


def _outbox_entry_path(r: str) -> Path:
    return OUTBOX_DIR / (hashlib.sha1(r.encode()).hexdigest() + ".json")


def _outbox_record(r: str, label: str) -> None:
    """Snapshot a gave-up path's worktree content plus a sha256 of the
    committed base it was dirty against, so _outbox_sweep can prove a
    later revert and restore it. Runs on the commit worker off the
    request flock — subprocess/file I/O is fine here. The earliest
    give-up timestamp is kept across re-give-ups so OUTBOX_RESTORE_S
    still expires."""
    p = REPO / r
    try:
        content = p.read_bytes()
    except OSError:
        sys.stderr.write(
            f"board-api commit outbox: {r} gave up and the file is "
            "gone — write lost\n")
        return
    try:
        b = subprocess.run(
            ["git", "-C", str(REPO), "show", f"HEAD:{r}"],
            capture_output=True, timeout=10)
        base = b.stdout if b.returncode == 0 else None
    except Exception:
        base = None
    at = time.time()
    try:
        old = json.loads(_outbox_entry_path(r).read_text())
        at = min(at, float(old.get("at", at)))
    except Exception:
        pass
    ent = {
        "path": r, "label": label,
        "content_b64": base64.b64encode(content).decode(),
        "base_sha256": (hashlib.sha256(base).hexdigest()
                        if base is not None else None),
        "at": at,
    }
    try:
        OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
        dst = _outbox_entry_path(r)
        tmp = dst.with_name(dst.name + ".tmp")
        tmp.write_text(json.dumps(ent))
        os.replace(tmp, dst)      # atomic — sweeps never read a partial entry
    except OSError as e:
        sys.stderr.write(f"board-api commit outbox record failed: {e}\n")


def _outbox_process_entry(f: Path) -> None:
    """One outbox entry through the sweep state machine. Raises on any
    processing failure — the caller counts consecutive failures and
    quarantines at OUTBOX_FAIL_LIMIT."""
    try:
        ent = json.loads(f.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        # Writes are atomic now, but a sweep can still catch a file
        # mid-write from a pre-atomic writer during a rolling deploy —
        # give files younger than one sweep interval a free pass.
        try:
            fresh = time.time() - f.stat().st_mtime < OUTBOX_SWEEP_S
        except OSError:
            fresh = False
        if fresh:
            return
        raise
    r = str(ent.get("path") or "")
    if not r:
        f.unlink(missing_ok=True)
        return
    p = REPO / r
    try:
        snap = base64.b64decode(ent.get("content_b64") or "")
    except Exception:
        f.unlink(missing_ok=True)
        return
    age = time.time() - float(ent.get("at") or 0)
    try:
        cur = p.read_bytes() if p.exists() else None
    except OSError:
        return
    label = str(ent.get("label") or "outbox")
    if cur == snap:
        # still dirty — requeue while inside the restore window;
        # past it the kanban-commit sweep owns the dirty file
        if _rels_dirty([r]) is False:
            f.unlink(missing_ok=True)      # landed — done
        elif age > OUTBOX_RESTORE_S:
            sys.stderr.write(
                f"board-api outbox: {r} still uncommitted after "
                f"{OUTBOX_RESTORE_S/3600:.0f}h — sweep owns it, "
                "entry dropped\n")
            f.unlink(missing_ok=True)
        else:
            with _commit_mu:
                _pending_commits.setdefault(r, label)
            commit_async()
        return
    base_sha = ent.get("base_sha256")
    base_hit = (cur is None and base_sha is None) or (
        cur is not None and base_sha is not None
        and hashlib.sha256(cur).hexdigest() == base_sha)
    if not base_hit:
        sys.stderr.write(
            f"board-api outbox: {r} changed since give-up — "
            "newer writer owns it, dropping snapshot\n")
        f.unlink(missing_ok=True)
        return
    if age > OUTBOX_RESTORE_S:
        sys.stderr.write(
            f"board-api outbox: {r} reverted to base and outlived "
            f"the {OUTBOX_RESTORE_S/3600:.0f}h restore window — "
            "write abandoned (logged, not silent)\n")
        f.unlink(missing_ok=True)
        return
    # reverted exactly to the committed base — nothing else
    # touched the path, so restoring cannot clobber newer work
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".outbox-tmp")
        tmp.write_bytes(snap)
        os.replace(tmp, p)
    except OSError as e:
        sys.stderr.write(
            f"board-api outbox restore failed {r}: {e}\n")
        return
    sys.stderr.write(
        f"board-api outbox: restored reverted write {r} — "
        "requeued for commit\n")
    with _commit_mu:
        _pending_commits.setdefault(r, label)
    commit_async()


def _outbox_quarantine(f: Path, why: str = "") -> None:
    """Move a permanently-failing entry to <outbox>/dead/ (bytes kept
    for forensics), log once loudly, and post ONE focus-inbox alert.
    The file leaves the *.json glob so the journal stays quiet.
    `why` overrides the default fail-count phrasing for entries that
    never reach OUTBOX_FAIL_LIMIT (e.g. unparseable on first sight)."""
    first = _outbox_first_err.pop(f.name, "")
    _outbox_fail_counts.pop(f.name, None)
    _outbox_logged_err.pop(f.name, None)
    dead = OUTBOX_DIR / "dead"
    try:
        dead.mkdir(parents=True, exist_ok=True)
        dest = dead / f.name
        if dest.exists():      # earlier quarantined same-name file
            dest = dead / (f"{f.stem}-{int(time.time())}{f.suffix}")
        f.rename(dest)
    except OSError as e:
        sys.stderr.write(
            f"board-api outbox quarantine failed for {f.name}: {e}\n")
        return
    msg = (f"board-api commit-outbox entry {f.name} "
           f"{why or f'failed {OUTBOX_FAIL_LIMIT} consecutive sweeps'} "
           f"— quarantined to dead/{dest.name}, bytes preserved. "
           f"First error: {first}")
    sys.stderr.write(f"board-api outbox: {msg}\n")
    try:
        do_inbox({"text": msg, "label": "board-api outbox quarantine",
                  "priority": "high",
                  "tags": ["board-api", "outbox"]}, "board-api")
    except Exception as e:
        sys.stderr.write(
            f"board-api outbox quarantine alert failed: {e}\n")


def _outbox_sweep() -> None:
    """One pass over durable gave-up entries (OPS-2066). For each:
    worktree still holds the snapshot -> requeue the commit (the sweep
    remains the real backstop for plain dirty files); worktree reverted
    EXACTLY to the recorded base -> restore the snapshot and requeue;
    worktree moved to any third state -> a newer writer owns the path,
    drop the stale snapshot loudly. Entries past OUTBOX_RESTORE_S stop
    auto-restoring — logged expiry, never silent. An entry that keeps
    raising is quarantined to dead/ after OUTBOX_FAIL_LIMIT consecutive
    failures instead of retrying forever; an entry whose file cannot
    even be parsed (JSONDecodeError/UnicodeDecodeError) can never
    succeed, so it quarantines on first sight. Identical consecutive
    (file, error) pairs log once — the journal is not spammed every
    OUTBOX_SWEEP_S while a transient failure persists."""
    try:
        entries = sorted(OUTBOX_DIR.glob("*.json"))
    except OSError:
        return
    for f in entries:
        try:
            _outbox_process_entry(f)
        except Exception as e:
            err = str(e)[:300]
            n = _outbox_fail_counts.get(f.name, 0) + 1
            _outbox_fail_counts[f.name] = n
            _outbox_first_err.setdefault(f.name, err)
            if _outbox_logged_err.get(f.name) != err:
                _outbox_logged_err[f.name] = err
                sys.stderr.write(
                    f"board-api outbox sweep error on {f.name}: {e}\n")
            permanent = isinstance(
                e, (json.JSONDecodeError, UnicodeDecodeError))
            if permanent or n >= OUTBOX_FAIL_LIMIT:
                _outbox_quarantine(
                    f, "is permanently unparseable" if permanent else "")
        else:
            _outbox_fail_counts.pop(f.name, None)
            _outbox_first_err.pop(f.name, None)
            _outbox_logged_err.pop(f.name, None)


def _outbox_loop() -> None:
    while True:
        time.sleep(OUTBOX_SWEEP_S)
        try:
            _outbox_sweep()
        except Exception as e:
            sys.stderr.write(f"board-api outbox loop error: {e}\n")


# History rotation (card card-comms-rotation-standing-cards): standing
# triage cards accumulate unbounded comms — job-auto-health-idc03 hit
# 1017 entries / a 267KB file, and every board-api write, kanban-commit
# cycle and card-union merge pays for it linearly forever. comms_add
# caps the live list at COMMS_CAP and relocates the overflow to a
# per-card append-log at docs/ssot/kanban/card-archive/<id>.yml — the
# archive mirrors card shape ({id, comms, requests}) so the card-union
# merge driver (bound to card-archive/*.yml in .gitattributes +
# info/attributes) unions concurrent appends instead of conflicting.
# Entries are never dropped, only moved; the archive is plain greppable
# YAML committed by the same post-lock commit worker, and /card + the
# board keep showing the newest CAP entries.
COMMS_CAP = int(os.environ.get("BOARD_API_COMMS_CAP", "200"))
REQUESTS_CAP = int(os.environ.get("BOARD_API_REQUESTS_CAP", "200"))
_RESOLVED_REQ = ("answered", "closed")


def _history_archive_path(card: dict) -> Path | None:
    cid = str(card.get("id") or "").strip()
    if not cid or "/" in cid or ".." in cid:
        return None
    return CARD_DIR.parent / "card-archive" / f"{cid}.yml"


def _history_archive_append(card: dict, bucket: str,
                            moved: list) -> bool:
    """Append `moved` entries to the card's archive file and queue it
    for the post-lock commit. Runs BEFORE the live list is truncated so
    a failed archive write leaves the card untouched — the audit trail
    is never dropped, rotation just retries on the next append."""
    ap = _history_archive_path(card)
    if ap is None or not moved:
        return False
    arch: dict = {}
    try:
        if ap.exists():
            d = yaml.load(ap.read_text(), Loader=_YAML_LOAD)
            if isinstance(d, dict):
                arch = d
    except Exception:
        arch = {}
    arch.setdefault("id", f"{card.get('id')}-history")
    arch.setdefault("title",
                    f"History archive for card {card.get('id')}")
    arch.setdefault("kind", "card-history-archive")
    lst = arch.get(bucket)
    if not isinstance(lst, list):
        lst = arch[bucket] = []
    lst.extend(moved)
    try:
        card_io.json_safe(arch)
        text = yaml.dump(arch, Dumper=_YAML_DUMP, allow_unicode=True,
                         sort_keys=False, width=110)
        ap.parent.mkdir(parents=True, exist_ok=True)
        card_io.atomic_write_text(ap, text)
    except Exception as e:
        sys.stderr.write(
            f"board-api history archive write failed "
            f"({card.get('id')} {bucket}): {e}\n")
        return False
    _queue_commit(ap, f"history archive {card.get('id')}")
    return True


def _history_rotate(card: dict, key: str, cap: int,
                    resolved_only: bool = False) -> None:
    """Move the oldest entries of card[key] beyond `cap` into the card's
    archive file. comms rotates the oldest entries outright; requests
    rotates only resolved (answered/closed) entries — open asks must
    stay live on the card no matter how old they are."""
    entries = card.get(key)
    if not isinstance(entries, list):
        return
    if resolved_only:
        resolved = [e for e in entries
                    if isinstance(e, dict)
                    and e.get("status") in _RESOLVED_REQ]
        excess = len(resolved) - cap
        if excess <= 0:
            return
        moved_ids = {id(e) for e in resolved[:excess]}
        moved = resolved[:excess]
        kept = [e for e in entries if id(e) not in moved_ids]
    else:
        if len(entries) <= cap:
            return
        moved, kept = entries[:-cap], entries[-cap:]
    if _history_archive_append(card, key, moved):
        entries[:] = kept   # in-place: callers may hold the list ref


def comms_add(card: dict, frm: str, text: str, req: str = "") -> None:
    e = {"at": now(), "from": frm, "text": text[:500]}
    if req:
        e["req"] = req[:120]
    comms = card.get("comms")
    if not isinstance(comms, list):
        card["comms"] = comms = []
    comms.append(e)
    # every requests mutation (raise/answer/close) is accompanied by a
    # comms_add, so this one hook covers both histories
    _history_rotate(card, "comms", COMMS_CAP)
    _history_rotate(card, "requests", REQUESTS_CAP, resolved_only=True)


COMMENT_DEDUP_S = int(os.environ.get("BOARD_API_COMMENT_DEDUP_S", "120"))


def dup_comment(card: dict, frm: str, text: str, req: str) -> bool:
    """True when this comment is already recorded — a client whose
    timeout died mid-write retries and, without a dedupe, lands the same
    line twice (2026-11-16 incident: curls timed out at 30-60s while the
    write completed server-side → duplicate comms). An explicit
    request_id matches the entry's `req` stamp; without one, the same
    (from, text) inside COMMENT_DEDUP_S counts as one logical comment —
    reposts past the window always write."""
    comms = card.get("comms") or []
    if req:
        return any(isinstance(e, dict) and e.get("req") == req
                   for e in comms)
    text = text[:500]
    cutoff = (datetime.now(timezone(timedelta(hours=7)))
              - timedelta(seconds=COMMENT_DEDUP_S)) \
        .strftime("%Y-%m-%d %H:%M")
    for e in comms[-25:]:
        if isinstance(e, dict) and e.get("from") == frm \
                and str(e.get("text") or "") == text \
                and str(e.get("at") or "") >= cutoff:
            return True
    return False


def actor(body: dict, default: str = "tony") -> str:
    frm = str(body.get("from") or default).strip()
    if frm not in ACTORS:
        raise ValueError(f"from must be one of {sorted(ACTORS)}")
    return frm


def slugify(text: str) -> str:
    """Request id from free-text ask; the hash keeps non-ascii asks and
    near-identical slugs from colliding into false duplicates."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")
    h = hashlib.sha1(text.encode()).hexdigest()[:6]
    return f"{slug}-{h}" if slug else f"req-{h}"


def apply_merge_guard(card: dict) -> str:
    """review->done gate (card dispatch-merge-guard). Returns a block
    message when the session branch still has commits not in
    origin/<default_branch>; "" when the transition may proceed. Guard
    notes are appended to card comms either way; a guard error never
    wedges the board — it logs and allows."""
    try:
        g = dr.guard(card)
    except Exception as e:
        comms_add(card, "chaba", f"merge guard skipped (error: {e})")
        return ""
    if g["note"]:
        comms_add(card, "chaba", g["note"])
    return "" if g["allowed"] else f"blocked — {g['summary']}"


SESSIONS_DB = Path.home() / ".local/share/devin/cli/sessions.db"
DISPATCH_TASKS = Path(
    os.environ.get("DISPATCH_DIR", str(Path.home() / ".local/share/devin-dispatch"))
) / "tasks"
# patch-relay spool (card runner-push-cred-gap): a runner whose close-out
# push can't authenticate bundles its session head and POSTs it here;
# merge-sweep fetches the bundle like the runner's own remote.
PATCH_INBOX = DISPATCH_TASKS.parent / "patch-inbox"
RELAY_MAX_BYTES = int(os.environ.get(
    "BOARD_API_RELAY_MAX_BYTES", str(8 * 1024 * 1024)))
HOST = os.uname().nodename
# Remote hosts that may have run dispatch tasks (session db + task dir live
# on the runner). action.runner is consulted first; this list is the
# fallback for tasks launched outside kanban-dispatch (e.g. Ada over ssh).
REMOTE_DISPATCH_HOSTS = [
    h.strip() for h in
    os.environ.get("BOARD_REMOTE_DISPATCH_HOSTS", "tony-omen").split(",")
    if h.strip() and h.strip() != HOST
]

# Runs on the runner host via `ssh <host> python3 - <task_id>` — resolves
# transcript.json -> session_id, then sets sessions.hidden=1 there.
REMOTE_HIDE = """
import json, sqlite3, sys
from pathlib import Path
tid = sys.argv[1]
tj = Path.home() / ".local/share/devin-dispatch/tasks" / tid / "transcript.json"
if tj.exists():
    sid = (json.loads(tj.read_text()) or {}).get("session_id") or ""
    db = Path.home() / ".local/share/devin/cli/sessions.db"
    if sid and db.exists():
        con = sqlite3.connect(str(db), timeout=15)
        try:
            cur = con.execute("UPDATE sessions SET hidden=1 WHERE id=?", (sid,))
            con.commit()
            if cur.rowcount:
                print(f"hidden {sid[:12]}")
        finally:
            con.close()
"""


def _hide_local_session(tid: str) -> str:
    """Hide the session locally; returns the session_id on success."""
    tj = DISPATCH_TASKS / tid / "transcript.json"
    if not tj.exists() or not SESSIONS_DB.exists():
        return ""
    sid = (json.loads(tj.read_text()) or {}).get("session_id") or ""
    if not sid:
        return ""
    import sqlite3
    con = sqlite3.connect(f"file:{SESSIONS_DB}?mode=rw", uri=True,
                          timeout=15)
    try:
        cur = con.execute("UPDATE sessions SET hidden=1 WHERE id=?",
                          (sid,))
        con.commit()
        return sid if cur.rowcount else ""
    finally:
        con.close()


def _hide_remote_session(tid: str, host: str) -> str:
    """Hide the session on a remote runner host; returns sid on success."""
    r = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
         host, "python3", "-", tid],
        input=REMOTE_HIDE, capture_output=True, text=True, timeout=30)
    if r.returncode == 0 and (r.stdout or "").startswith("hidden "):
        return r.stdout.split()[-1]
    return ""


def hide_dispatch_session(card: dict) -> None:
    """On close/done: mark the dispatch task's Devin session hidden=1 in
    sessions.db so finished jobs stop cluttering the session list.
    Queues the hide on the post-write worker — each remote attempt is an
    ssh round-trip that must not sit inside the request flock
    (2026-11-16: writers queued minutes). The 'hidden' comms note lands
    in a second locked write via _append_comms_note."""
    cid = str(card.get("id") or "")
    # claim + comms ride the snapshot for the same session-id fallback
    # legs _deliver_to_session uses (board-api-session-delivery-task-id).
    snap = {"id": cid, "action": dict(_act(card)),
            "claim": dict(_claim(card)),
            "comms": card.get("comms") or []}

    def work():
        note = _hide_dispatch_session_now(snap)
        if note:
            _append_comms_note(cid, note)

    queue_post_write(work)


def _hide_dispatch_session_now(card: dict) -> str:
    """The hide itself: local db first, then remote runner hosts (ssh,
    ~30s timeout each). Returns the comms note text, '' on nothing to
    report. Never raises."""
    try:
        a = _act(card)
        tid = str(a.get("task_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", tid):
            # runner-agent claims never stamped task_id — resolve via
            # merge-sweep's order (claim.session -> comms -> runner
            # state.json) so finished sessions still hide; the same
            # charset gate keeps a corrupt id out of the transcript
            # path and the ssh unit name
            # (board-api-session-delivery-task-id); the outer try
            # already degrades any resolver failure to ""
            tid = dr.session_task_id(
                card, str(a.get("runner") or ""), self_host=HOST,
                accept=lambda t: bool(
                    re.fullmatch(r"[A-Za-z0-9_-]{1,120}", t)),
                launched_only=True)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", tid or ""):
            return ""
        sid = _hide_local_session(tid)
        if sid:
            return f"session {sid}… hidden"
        hosts = []
        runner = (a.get("runner") or "").strip()
        if runner and runner != HOST:
            hosts.append(runner)
        hosts += [h for h in REMOTE_DISPATCH_HOSTS if h not in hosts]
        for host in hosts:
            try:
                sid = _hide_remote_session(tid, host)
            except Exception:
                continue
            if sid:
                return f"session {sid}… hidden on {host}"
    except Exception:
        pass
    return ""


def queue_starve_warn(card: dict) -> str:
    """queue-type-starvation-guard: no claimer serves types outside
    dispatch_repos.SERVED_TYPES (dispatch/container/script). Queueing a
    card typed manual/devin/self silently starves it (2026-10-13
    zombie-sweep: 6 cards queued for days, zero claims). Warn the queuer
    — never auto-flip the type, a manual card queued by hand may mean
    'not for dispatch'. Same for the executor contract: executor=manual
    means Tony's hands — automation never claims it."""
    a = _act(card)
    if str(a.get("status") or "") != "queued":
        return ""
    t = str(a.get("type") or "dispatch")
    if t == "dispatch":
        if str(a.get("executor") or "") == "manual":
            return ("WARNING: action.executor=manual — never claimed by "
                    "automation; this card will starve in queue")
        return ""
    if t not in dr.SERVED_TYPES:
        return (f"WARNING: action.type={t} — kanban-dispatch claims only "
                "type=dispatch; this card will starve in queue")
    return ""


# KNB-3575 auto touched-paths: cheap heuristic extraction over card
# spec/brief/title at create time -> action.touched_paths (advisory,
# never gates). Queue-time collision hint compares queued/running
# cards' touched sets. False positives expected — it's a hint layer,
# not a parser.
TOUCHED_PATH_RE = re.compile(
    r"(?<![\w/.-])((?:scripts|docs|ansible|rust|evals|experiments|"
    r"stacks|infra|playbooks|deploy|systemd|tests|tools|apps|www|"
    r"config|bin)/[A-Za-z0-9_./@-]+)")
TOUCHED_HOST_RE = re.compile(
    r"\b(idc\d{2}|con\d{2}|mn\d{2}|tony-[a-z0-9-]+|kk-[a-z0-9-]+)\b")


def extract_touched_paths(*texts) -> list:
    """Repo-relative path + host tokens found in free text, deduped.
    Hosts are stored as 'host:<name>' so they can't collide with paths."""
    out = set()
    for t in texts:
        if not t:
            continue
        for m in TOUCHED_PATH_RE.finditer(str(t)):
            p = m.group(1).rstrip(".,;:)\"'")
            # strip trailing glob/ext noise beyond a sane depth
            parts = [x for x in p.split("/") if x]
            if 2 <= len(parts) <= 8:
                out.add("/".join(parts))
        for m in TOUCHED_HOST_RE.finditer(str(t)):
            out.add("host:" + m.group(1))
    return sorted(out)[:40]


def _card_touched(card: dict) -> set:
    a = _act(card)
    tp = a.get("touched_paths")
    if isinstance(tp, list):
        return {str(x) for x in tp}
    # legacy card without the field — extract live (cheap regex)
    return set(extract_touched_paths(
        card.get("title"), card.get("brief"), card.get("spec")))


def queue_collision_warn(card: dict) -> str:
    """KNB-3575: at queue time, warn when another queued/running card's
    auto-extracted touched_paths overlap this card's — the batch-queue
    collision check (efficient-queue-planning-standard) made visible
    without manual spec reading. '' when no overlap or nothing to
    compare. Advisory only — never blocks the queue."""
    mine = _card_touched(card)
    if not mine:
        return ""
    cid = str(card.get("id") or "")
    try:
        others = load_cards().get("cards") or []
    except Exception:
        return ""
    hits = []
    for oc in others:
        if oc is card or str(oc.get("id") or "") == cid:
            continue
        oa = _act(oc)
        if str(oa.get("status") or "") not in ("queued", "running"):
            continue
        shared = sorted(mine & _card_touched(oc))
        if shared:
            hits.append((str(oc.get("id") or "?"), shared[:3]))
        if len(hits) >= 4:
            break
    if not hits:
        return ""
    detail = "; ".join(f"{i} ({', '.join(p)})" for i, p in hits[:4])
    return ("NOTE: possible file/host overlap with active card(s): "
            + detail
            + " — auto-extracted hints, verify before parallel dispatch")


def queue_unclaimable_warn(card: dict) -> str:
    """dispatch-claim-eligibility-visibility (OPS-1097): a queued card
    whose labels/pins/push no declared runner satisfies starves
    invisibly — every host skips it and nothing says why (the
    ops0790-rollout-* cards sat ~3h on labels:[exec]). Compute the
    deterministic gaps at queue time so the queuer sees them
    immediately. '' when some declared runner might serve it."""
    try:
        reasons = dr.unsatisfiable_reasons(
            card, local_host=HOST,
            push_probe=lambda repo: bool(
                dr.push_probe(repo).get("pushable")))
    except Exception:
        return ""
    if not reasons:
        a = _act(card)
        if str(a.get("executor") or "") == "opencode" \
                and not a.get("lane_envelope"):
            return ("WARNING: executor=opencode without action.lane_envelope "
                    "— OpenCode runners will hold this card at start. "
                    "Stage an envelope or clear executor/model to re-route.")
        return ""
    return ("WARNING: unclaimable by the declared runner fleet — "
            + "; ".join(reasons)
            + ". Fix action.labels/host pins or teach a runner the "
              "capability (RUNNER_LABELS + ssot.kanban.yml runner_fleet)")


def blocked_by_warn(card: dict) -> str:
    """KNB-2104 warn-not-block: a blocked_by that resolves to no card
    (live or archive — same resolution as card_path) is dead config.
    It no longer starves the dependent — runner-agent releases a
    missing blocker with a rate-limited comms note — but the typo'd or
    GC'd ref should be fixed or dropped at the door. '' when the target
    resolves or no blocked_by is set."""
    bid = str(card.get("blocked_by") or "").strip()
    if not bid:
        return ""
    try:
        card_path(bid)
    except ValueError:
        return (f"WARNING: blocked_by {bid} resolves to no card on "
                "the board — the claim gate releases it, but the ref "
                "is dead config; fix the id or drop the field")
    return ""


def human_wait_reason(card: dict) -> str:
    """Why this card is human-owned rather than runner-dispatchable.

    Manual is a first-class lane/type, not a queue error: executor=manual,
    lane=manual, or type=manual all mean Tony's hands. A type outside
    dispatch_repos.SERVED_TYPES has no unattended executor at all.
    Returns '' when automation may claim the card."""
    a = _act(card)
    if str(a.get("executor") or "") == "manual":
        return ("action.executor=manual — Tony's hands, "
                "not runner-dispatchable")
    lane = str(a.get("lane") or "")
    if lane == "manual" and not a.get("lane_source"):
        return ("action.lane=manual — Tony's hands, "
                "not runner-dispatchable")
    typ = str(a.get("type") or "dispatch")
    if typ == "manual":
        return ("action.type=manual — human-owned work, "
                "not runner-dispatchable")
    if typ not in dr.SERVED_TYPES:
        return f"action.type={typ!r} has no unattended executor"
    return ""


def queue_wait_reason(card: dict) -> str:
    """Why a queued/claimed-read card is not runner-dispatchable.

    Same contract as human_wait_reason, plus classifier-stamped
    lane=manual: runners never claim lane=manual regardless of
    lane_source, so /queue and /claim must not call it dispatchable.
    Write-door queueing still uses human_wait_reason so a stamped lane
    can be re-classified instead of refused forever."""
    reason = human_wait_reason(card)
    if reason:
        return reason
    if str(_act(card).get("lane") or "") == "manual":
        return ("action.lane=manual — Tony's hands, "
                "not runner-dispatchable")
    return ""


def _wait_kind(card: dict) -> tuple[str, str]:
    """(kind, owner) for a queue_wait_reason hit — manual lanes/types are
    Tony's hands; anything else is an unserved contract for chaba to fix."""
    a = _act(card)
    if (str(a.get("executor") or "") == "manual"
            or str(a.get("type") or "") == "manual"
            or str(a.get("lane") or "") == "manual"):
        return "human", "tony"
    return "unserved", "chaba"


def _refuse_human_queue(card: dict, frm: str, verb: str,
                        reason: str = "") -> str:
    """Record a refused queue/retry on human-owned work.

    The write door never arms a manual card for dispatch: it stays out of
    action.status=queued, is flagged awaiting_action for triage, and the
    caller gets the reason. Returns '' when the card is dispatchable."""
    reason = reason or human_wait_reason(card)
    if not reason:
        return ""
    a = _ensure_act(card)
    if a.get("status") == "queued":
        a["status"] = "idle"  # legacy queued-manual cannot stay claimable
    card["awaiting_action"] = True
    comms_add(card, frm, f"{verb} skipped — {reason}")
    comms_add(card, "chaba", reason)
    return ("not re-queued" if verb == "retry" else "not queued") \
        + f" — {reason}"


def _refuse_specless_gap(card: dict, frm: str, verb: str) -> str:
    """answer-sweep-consume-gap backstop: refuse to arm a dispatch card
    whose spec: is empty while answered-but-unexecuted asks sit on it —
    the dispatch prompt would fall back to title+note and the decision
    answers would stay unexecuted (the mcp-devin-lane-coverage burn,
    2026-12-12). answer-sweep auto-composes spec: from the answers on
    its next tick; a human can also write spec: directly. Returns ''
    when arming is safe."""
    gap = dr.specless_answer_gap(card)
    if not gap:
        return ""
    card["awaiting_action"] = True
    comms_add(card, frm, f"{verb} refused — {gap}")
    comms_add(card, "chaba", gap)
    return f"{verb} refused — {gap}"


def _auto_arm_followup(card: dict, frm: str, col: str) -> bool:
    """OPS-2688 loop closure (ops-loop-closure-batch FIX 1, option a):
    a dispatch/agent session filing a specced backlog card via /card
    means 'work to run' — the create used to land with no
    action.status and sat invisible to kanban-dispatch until a human
    noticed (lab-set-52w-high-paper, ~2h dark). Default-arm exactly
    that shape: agent actor (devin — dispatch rails and interactive
    sessions share it; tony/ada/chaba keep the explicit queue:true
    contract), backlog column, non-empty spec:. Spec-less cards never
    auto-arm — an empty spec: leaves the dispatch prompt on
    title+note, the same contract the specless-queue guard enforces
    on the /action doors. queue:false remains the caller opt-out."""
    return (frm == "devin" and col == "backlog"
            and bool(str(card.get("spec") or "").strip()))


def _sync_lane_envelope_artifact(action: dict) -> None:
    """OPS-3835: when a caller supplies action.lane_envelope with a valid
    relative artifact.path but omits action.artifact, mirror it onto
    action.artifact so runner-agent's exact-match gate never dead-letters
    the card."""
    if not isinstance(action, dict):
        return
    env = action.get("lane_envelope")
    if not isinstance(env, dict):
        return
    env_art = str((env.get("artifact") or {}).get("path") or "").strip()
    if not env_art:
        return
    ep = Path(env_art)
    if ep.is_absolute() or ".." in ep.parts:
        return
    if not str(action.get("artifact") or "").strip():
        action["artifact"] = env_art


def _unstaged_opencode_error(action: dict) -> str:
    """KNB-3541 / OPS-3835 fail-closed routing validation: an explicit
    opencode executor is servable only with its typed lane_envelope
    contract. Without it every capable runner correctly refuses the claim
    and the card starves queued, so the write doors reject the shape
    instead. When lane_envelope declares artifact.path, validate that it
    is relative (no '..') and matches action.artifact verbatim so the
    runner's exact-match gate can never dead-letter the card.
    """
    a = action or {}
    if str(a.get("executor") or "").strip() != "opencode":
        return ""
    env = a.get("lane_envelope")
    if isinstance(env, dict) and env:
        env_art = str((env.get("artifact") or {}).get("path") or "").strip()
        if env_art:
            ep = Path(env_art)
            if ep.is_absolute() or ".." in ep.parts:
                return ("action.lane_envelope.artifact.path must be a "
                        "relative path without '..'")
            act_art = str(a.get("artifact") or "").strip()
            if act_art != env_art:
                return (f"action.artifact ({a.get('artifact')!r}) must match "
                        f"action.lane_envelope.artifact.path ({env_art!r})")
        return ""
    return ("action.executor=opencode requires action.lane_envelope — "
            "stage action.lane_envelope or drop the executor pin")


def _executor_pool_live(ex: str) -> bool:
    """True when the fleet can currently serve executor `ex` — checks
    active /brake entries and non-stale, claim-available /ready
    host meta.lanes. In bootstrap/test mode (no host has reported
    meta.lanes yet), keeps claude=True (legacy test contract unless
    braked) and antigravity=BOARD_AGY_AUTO_ROUTE=='1'."""
    ex = str(ex or "").strip()
    if not ex:
        return False
    try:
        active_b = _brake_active(_brake_load())
        if ex in active_b or "*" in active_b:
            return False
    except Exception:
        pass
    try:
        hosts_in = (_ready_load().get("hosts") or {})
        deny = dr.claim_denied_hosts()
        susp = dr.claim_suspended_hosts()
    except Exception:
        hosts_in, deny, susp = {}, {}, {}
    now_ts = time.time()
    saw_meta = False
    for h, hb in hosts_in.items():
        if not isinstance(hb, dict):
            continue
        if h in deny or h in susp:
            continue
        if now_ts - float(hb.get("at") or 0) > READY_STALE_S:
            continue
        mlanes = ((hb.get("meta") or {}).get("lanes") or {})
        if not isinstance(mlanes, dict) or not mlanes:
            continue
        saw_meta = True
        info = mlanes.get(ex)
        if isinstance(info, dict) and info.get("ok") is True:
            return True
    if saw_meta:
        return False
    if ex == "claude":
        return True
    if ex == "antigravity":
        return os.environ.get("BOARD_AGY_AUTO_ROUTE", "0") == "1"
    return False


def _apply_classify_at_queue(card: dict, a: dict) -> str | None:
    """Queue-time classification (OPS-0838). Sets lane (and lane_source);
    the lane->model pick is executor-aware and resolves at claim/launch
    via dispatch_repos.lane_model — the executor isn't known at queue
    time, so no lane-derived model is persisted here
    (devin-executor-model-routing). Returns an abort message if
    classified as manual."""
    if not BOARD_CLASSIFY_AT_QUEUE:
        return None
    # Spec-declared host locality (OPS-2612): 'Runs on: <host>' /
    # 'host: <host>' in the spec pins the executor host at queue time —
    # the classifier can't see where the data lives, so without the pin
    # a host-local eval lands on whatever lane wins (OPS-2601: a SET
    # daily-gainer eval needing the tony-dell PIT panel routed to
    # free_lane/idc02 ops-readonly). Author-declared host pins
    # (host/target_host/runner) always win; target_host is the
    # executor-contract field every claimer already honors.
    if a.get("type") == "dispatch" \
            and not (a.get("host") or a.get("target_host")
                     or a.get("runner")):
        pin = dr.spec_host_pin(card)
        if pin:
            a["target_host"] = pin
            # Soft-pin stamp (fleet-soft-host-pin): a spec pin with no
            # host-local data signal is convenience, not contract —
            # claim gates let any capable host serve it when the pin
            # can't. Data-local specs keep the absolute pin.
            if not dr.spec_data_local(card):
                a["pin_soft"] = True
                comms_add(card, "chaba",
                          f"spec host pin — target_host={pin} "
                          "(soft: no host-local data signal)")
            else:
                comms_add(card, "chaba",
                          f"spec host pin — target_host={pin}")
    # An explicit action.lane (author-set, no lane_source provenance) is
    # the routing decision and always wins. A lane the classifier itself
    # stamped (lane_source present) is re-evaluated on each queue so a
    # fixed classifier unsticks cards it misrouted — a bare-lane check
    # left kw-manual false positives stranded forever
    # (dispatch-lane-classifier-spend-false-manual, 2026-11-17).
    if a.get("type") == "dispatch" and not a.get("executor") \
            and (not a.get("lane") or a.get("lane_source")):
        # bounded read-only classes self-route to the kk_mac lane
        # (kk-mac-auto-lane-classifier) — try-first, so a miss still
        # lands on the next lane under the same claim, never starves.
        tc = dr.kk_mac_route(card)
        if tc:
            a["task_class"] = tc
            a["executor"] = "kk_mac_local"
            comms_add(card, "chaba",
                      f"auto-routed to executor=kk_mac_local "
                      f"(task_class={tc})")
            return None
        # capability floor (ops-executor-capability-floor): kk_mac_route
        # returns '' for BOTH a class miss and a floor veto — surface
        # the veto so the board explains why a bounded-looking card
        # fell through to the normal lanes (the resolved executor lands
        # in the classify/envelope comms that follow).
        floor_why = dr.executor_floor_reason(card, "kk_mac_local")
        if floor_why:
            comms_add(card, "chaba",
                      f"capability floor: kk_mac_local ineligible "
                      f"({floor_why}) — falls through to lane routing")
        # bounded classes also self-route to the claude lane
        # (auto-route-bounded-card-classes-to-execu, PR #187
        # follow-up) — same try-first contract: executor_source marks
        # the pin classifier-owned, so a host that can't serve
        # CLAUDE_LANES falls back to normal classification instead of
        # starving the card. kk_mac wins first — it is the cheaper
        # bounded lane for the classes both admit.
        claude_fn = getattr(dr, "claude_route", None)
        ct = claude_fn(card) if claude_fn else ""
        if ct:
            if _executor_pool_live("claude"):
                a["task_class"] = ct
                a["executor"] = "claude"
                a["executor_source"] = "queue"
                comms_add(card, "chaba",
                          f"auto-routed to executor=claude "
                          f"(task_class={ct})")
                return None
            if BOARD_AGY_AUTO_ROUTE and _executor_pool_live("antigravity"):
                a["task_class"] = ct
                a["executor"] = "antigravity"
                a["executor_source"] = "queue"
                comms_add(card, "chaba",
                          f"auto-routed to executor=antigravity "
                          f"(task_class={ct}; claude pool unavailable)")
                return None
        lane, source, conf = dr.classify_lane(card, with_detail=True)
        a["lane"] = lane
        a["lane_source"] = source.split(":", 1)[0]
        if lane == "manual":
            a["status"] = "idle"
            card["awaiting_action"] = True  # surfaced for triage — a
            # kw-manual hit may be a false positive worth fixing
            comms_add(card, "chaba",
                      f"classified as manual ({source} conf {conf:.2f})")
            return "classified as manual — queue skipped"
        comms_add(card, "chaba",
                  f"classified as {lane} ({source} conf {conf:.2f})")
    # Queue-time lane envelope (kanban-free-lane-routing-contract,
    # DECISION 2026-11-26): a dispatch card whose lane resolves to the
    # opencode executor gets action.lane_envelope staged here so the
    # runner's claim gate sees the complete contract instead of holding
    # the card for a manual staging edit. Runs for classified AND
    # author-pinned lanes; skipped when an executor is declared (that
    # is the author's own contract — executor=opencode cards stage
    # their own envelopes).
    # When no valid envelope can be staged, lane_envelope_fallback
    # pins executor=devin (queue-lane-envelope-devin-fallback) instead
    # of leaving the card held at claim forever — but only when the
    # card carries no other lane evidence (exotic agent_profile,
    # opencode-namespace model pin, author-staged envelope).
    if a.get("type") == "dispatch" and not a.get("executor") \
            and not a.get("lane_envelope"):
        lane = str(a.get("lane") or "")
        plan = dr.lane_envelope_plan(card, lane, REPO)
        if plan:
            a.update(plan["action"])
            comms_add(card, "chaba",
                      "staged lane_envelope "
                      f"(profile={plan['envelope'].get('profile')} "
                      f"model={plan['envelope'].get('model')} "
                      f"stage={plan['envelope'].get('stage')} "
                      f"lane_pool={'/'.join(sorted(dr.staged_lane_hosts()))} "
                      "executor=opencode)")
        else:
            fb_fn = getattr(dr, "lane_envelope_fallback", None)
            def_ex = "antigravity" \
                if (BOARD_AGY_AUTO_ROUTE
                    and _executor_pool_live("antigravity")) \
                else "devin"
            try:
                fb = fb_fn(card, lane, REPO,
                           default_executor=def_ex) if fb_fn else None
            except TypeError:
                fb = fb_fn(card, lane, REPO) if fb_fn else None
            if fb:
                had_ex = bool(a.get("executor"))
                a["executor"] = fb["executor"]
                if not had_ex and fb["executor"] == "antigravity":
                    a["executor_source"] = "queue"
                    if a.get("lane") == "free_lane":
                        a.pop("lane", None)
                        a.pop("lane_source", None)
                comms_add(card, "chaba",
                          f"lane_envelope not staged ({fb['reason']}) — "
                          f"fell back to executor={fb['executor']}")
    return None


def do_action(card: dict, verb: str, frm: str,
              host: str | None = None,
              reason: str | None = None,
              executor: str | None = None) -> str:
    a = _ensure_act(card)
    card.pop("awaiting_action", None)  # any deliberate action is triage
    st = a.get("status", "idle")
    if verb in ("queue", "retry"):
        prospective = dict(a)
        if executor is not None:
            prospective["executor"] = executor
        oc_err = _unstaged_opencode_error(prospective)
        if oc_err:
            raise ValueError(oc_err)
    if verb == "queue":
        if host is not None and not dr.HOST_ID_RE.match(host):
            raise ValueError(
                "host must be a host id ([a-z0-9][a-z0-9.-], max 63)")
        if executor is not None and executor not in dr.EXECUTORS:
            raise ValueError(
                f"invalid action executor (one of {sorted(dr.EXECUTORS)})")
        if st == "queued":
            # a legacy queued manual card is reconciled here, not left
            # looking claimable; classifier-stamped lane=manual counts
            # too (runners never claim it) but a fresh queue below can
            # still re-classify it once it is out of queued.
            refused = _refuse_human_queue(
                card, frm, verb, queue_wait_reason(card))
            if refused:
                return refused
            if host and str(a.get("host") or "") != host:
                # do=queue&host= doubles as the re-pin door for an
                # already-queued card — action.host is otherwise only
                # settable at card create (/card-set doesn't admit it)
                a["host"] = host
                comms_add(card, frm, f"host pin -> {host}")
            if executor and (str(a.get("executor") or "") != executor
                             or a.get("executor_source")):
                a["executor"] = executor
                a.pop("executor_source", None)
                comms_add(card, frm, f"executor pin -> {executor}")
            return "already queued"
        if st == "running":
            return "already running"
        refused = _refuse_human_queue(card, frm, verb)
        if refused:
            return refused
        a.setdefault("type", "dispatch")
        refused = _refuse_specless_gap(card, frm, verb)
        if refused:
            return refused
        # A plain re-queue is NOT a re-arm: it keeps attempts. Queueing a
        # card that already spent its budget recreates the claim churn —
        # park it and point the operator at do=retry (which resets
        # attempts to 0). This closes the second path that left capped
        # cards claimable-but-unclaimable.
        # Exception: a verified card's attempts belong to the cycle that
        # already delivered — re-queueing it is new work and gets a
        # fresh budget, same as do=retry. Without this every re-queue of
        # an auto-closed card parked at cap until a manual do=retry
        # (kanban-selftest-71c594: ~20 refused re-queues
        # 2026-12-03→05 on a merge-sweep-verified card).
        if a.get("verified") is True:
            a["attempts"] = 0
        att = int(a.get("attempts") or 0)
        max_att = dr.dispatch_attempt_cap(card)
        if att >= max_att:
            reason = (f"attempt cap reached ({att}/{max_att}) — "
                      "/action do=retry re-arms it")
            a["status"] = "failed"
            # Keep the real failure — the cap is a lifecycle fact, not the
            # root cause. Overwriting it hid exit codes/OOM/precondition
            # evidence from triage (found the day this guard landed).
            a.setdefault("last_failure", reason)
            comms_add(card, frm, f"queue refused — {reason}")
            return f"parked at attempt cap — /action do=retry re-arms it"
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)   # a re-queue after done/failed must be
        a.pop("task_id", None)  # claimable by any host, not its last one
        a.pop("verified", None)  # stale stamp must not survive a re-queue
        a.pop("merge_pending", None)  # nor the old attempt's merge state
        a.pop("independent_review_pending", None)
        _ensure_claim(card).pop("session", None)
        if executor:
            a["executor"] = executor
            a.pop("executor_source", None)
            comms_add(card, frm, f"executor pin -> {executor}")
        msg = _apply_classify_at_queue(card, a)
        if msg:
            return msg
        # Prevent bare executor=opencode deadlocks at queue time:
        # try auto-staging an envelope (clearing classifier-owned model
        # if needed); queue_unclaimable_warn flags any remaining gap.
        if a.get("executor") == "opencode" and a.get("executor_source") \
                and not a.get("lane_envelope"):
            plan = dr.lane_envelope_plan(
                card, str(a.get("lane") or "free_lane"), REPO)
            if not plan and a.get("executor_source") and a.get("model"):
                saved_m = a.pop("model", None)
                plan = dr.lane_envelope_plan(
                    card, str(a.get("lane") or "free_lane"), REPO)
                if not plan and saved_m is not None:
                    a["model"] = saved_m
            if plan:
                a.update(plan["action"])
                comms_add(card, "chaba",
                          "staged lane_envelope "
                          f"(profile={plan['envelope'].get('profile')} "
                          f"model={plan['envelope'].get('model')} "
                          f"stage={plan['envelope'].get('stage')} "
                          "executor=opencode)")
        if host and str(a.get("host") or "") != host:
            # /action do=queue host=<h> pins the executor host at queue
            # time (devnest-tg RUN host=...): every claimer honors
            # action.host — kanban-dispatch and runner-agent alike.
            a["host"] = host
            comms_add(card, frm, f"host pin -> {host}")
        # honest columns (dispatch-failed-cards-park-in-doing): queued
        # means claimable, and claimable work lives in backlog — not
        # doing/review/done
        if card.get("column") in ("done", "review", "doing"):
            card["column"] = "backlog"
        comms_add(card, frm, "queued for processing")
        warn = queue_starve_warn(card)
        uncl = queue_unclaimable_warn(card)
        col = queue_collision_warn(card)
        if col:
            comms_add(card, "chaba", col)
        if uncl:
            comms_add(card, "chaba", uncl)
            card["awaiting_action"] = True
        if warn:
            comms_add(card, "chaba", warn)
        if warn or uncl:
            return "queued — " + " ".join(
                x for x in (warn, uncl) if x)
        return "queued — kanban-dispatch will claim it"
    if verb == "retry":
        refused = _refuse_human_queue(card, frm, verb,
                                      queue_wait_reason(card))
        if refused:
            return refused
        refused = _refuse_specless_gap(card, frm, verb)
        if refused:
            return refused
        a["status"] = "queued"
        dr.stamp_queued(a)
        prev = a.pop("result", None)
        if dr.result_is_failure(prev):
            a["last_failure"] = str(prev)[:300]
        elif prev and not dr.result_is_failure(
                str(a.get("last_failure") or "")):
            # the last run exited clean — a success string ('exit=0 …')
            # is not a failure record and must not pose as RETRY_RAILS'
            # 'prior failure'; drop success-text pollution but keep a
            # real recorded failure (merge/test-gate hold)
            a.pop("last_failure", None)
        a.pop("runner", None)  # free for any host to re-claim
        a.pop("task_id", None)
        # a human re-arm gets a fresh dispatch budget — claims count
        # attempts from here (retry is the escape from the attempt cap)
        a["attempts"] = 0
        a.pop("verified", None)  # a retried card is unverified until it lands
        a.pop("merge_pending", None)  # and its merge state starts clean
        a.pop("independent_review_pending", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") in ("done", "review", "doing"):
            card["column"] = "backlog"
        comms_add(card, frm, "retry requested")
        return "re-queued"
    if verb == "close":
        blocked = apply_merge_guard(card)
        if blocked:
            return blocked
        card["column"] = "done"
        a["status"] = "done"
        comms_add(card, frm, f"closed by {frm}")
        hide_dispatch_session(card)
        return "moved to done"
    if verb == "hold":
        # audit 2026-12-15 S3 (board-api-claim-enforcement-gaps): hold
        # on a live claim orphans the session — status=idle drops the
        # card out of load_dispatch_cards (queued|starting|running|
        # held|failed) so finish_one never sees it again, do_finish
        # refuses (status!=running), and the devin-task unit runs to
        # completion into a worktree nobody closes out. Refuse while a
        # claim is live; the session must finish or be stopped first.
        if a.get("status") in ("running", "starting", "claimed"):
            msg = (f"hold refused — action.status="
                   f"{a.get('status')} has a live claim; let the "
                   "session finish or stop it first")
            comms_add(card, frm, msg)
            return msg
        a["status"] = "idle"
        card["column"] = "backlog"
        comms_add(card, frm,
                  "put on hold" + (f" — {reason}" if reason else ""))
        wait = queue_wait_reason(card)
        if wait:
            card["awaiting_action"] = True
            comms_add(card, "chaba", wait)
        return "back to backlog"
    raise ValueError(f"unknown verb {verb}")


def do_verify_close(card: dict, body: dict, frm: str) -> str:
    """POST /verify-close — verify-closeout.py's result door
    (OPS-1893 / goal-driven-auto-closeout-pipeline).

    The runner executes the card's structured verify: checks from the
    exec checkout post-repo-sync and posts {results:[{id, ok, evidence,
    at}]}. This handler re-checks vc.close_gate() UNDER the card flock —
    lane / recoverability / review_kind / open-request gates can't be
    raced between the runner's read and this write — then either closes
    (all checks green) or holds in review naming the failing checks.
    Never silent done: a verify fail always lands review + comms.
    """
    results = body.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError("results must be a non-empty list of "
                         "{id, ok, evidence, at}")
    norm, seen = [], set()
    for i, r in enumerate(results):
        if not isinstance(r, dict) or not str(r.get("id") or "").strip():
            raise ValueError(f"results[{i}] needs {{id, ok, evidence}}")
        rid = str(r["id"]).strip()[:80]
        if rid in seen:
            raise ValueError(f"results[{i}]: duplicate check id {rid!r}")
        seen.add(rid)
        ok = r.get("ok")
        if ok is not True and ok is not False and ok is not None:
            raise ValueError(f"results[{i}].ok must be true|false|null")
        norm.append({"id": rid, "ok": ok,
                     "evidence": str(r.get("evidence") or "")[:300],
                     "at": str(r.get("at") or now())[:40]})

    block = vc.verify_block(card)
    if block is None:
        raise ValueError("card has no valid structured verify: block")
    declared = {c["id"] for c in block["checks"]}
    missing = declared - seen
    if missing:
        raise ValueError("results missing declared check(s): "
                         + ", ".join(sorted(missing)))

    a = _ensure_act(card)
    stamp = a.get("verify_closeout")
    if not isinstance(stamp, dict):
        stamp = a["verify_closeout"] = {}
    ok_close, why = vc.close_gate(card)
    all_ok = all(r["ok"] is True for r in norm)

    if not ok_close:
        # gate fail — hold wherever the card is; one debounced comms per
        # distinct reason so the board shows WHY a human is still needed
        if stamp.get("gate_note") != why:
            comms_add(card, frm,
                      f"[verify] verify-closeout: held — {why}")
            stamp["gate_note"] = why
            stamp["gate_note_at"] = now()
        return f"held — {why}"

    if all_ok:
        card["column"] = "done"
        a["status"] = "done"
        _ensure_claim(card).pop("session", None)
        card["auto_close"] = {
            "by": "verify-closeout", "at": now(),
            "note": f"verify: {len(norm)}/{len(norm)} checks green — "
                    "auto-closed post-merge",
            "checks": [{"id": r["id"], "ok": True,
                        "evidence": r["evidence"]} for r in norm]}
        ev = "; ".join(f"{r['id']}: {r['evidence']}"
                       for r in norm[:4])
        comms_add(card, frm,
                  f"[verify] verify-closeout: all {len(norm)} check(s) "
                  f"green — auto-closed. evidence: {ev[:400]}")
        stamp.pop("last_fail", None)
        stamp.pop("gate_note", None)
        stamp["last_pass_at"] = now()
        return f"closed — verify: {len(norm)}/{len(norm)} checks green"

    # verify fail — review, never silent done. Comms debounced by the
    # failing-set signature so a steady failure doesn't re-post every
    # sweep pass.
    if card.get("column") not in ("review", "done"):
        card["column"] = "review"
    if card.get("column") == "review" and not card.get("auto_done_when"):
        # review-column cards need a close-out contract or the
        # ssot-optimize gate flags them (same default do_move/do_finish
        # stamp — ssot-card-schema-producer-fields); auto_done_when
        # alone already satisfies the gate
        card.setdefault("review_kind", "verify")
    fails = [r for r in norm if r["ok"] is not True]
    sig = vc.fail_signature(norm)
    if stamp.get("last_fail") != sig:
        lines = "; ".join(
            f"{r['id']}: {r['evidence'] or 'failed'}" for r in fails[:5])
        comms_add(card, frm,
                  f"[verify] verify-closeout: FAILED — {lines[:500]}. "
                  "Held in review — verify: never closes silently.")
        stamp["last_fail"] = sig
        stamp["last_fail_at"] = now()
    stamp.pop("gate_note", None)
    stamp["last_run_at"] = now()
    return f"held in review — {len(fails)} check(s) failing"


def do_move(card: dict, body: dict, frm: str = "tony") -> str:
    col = (body.get("column") or "").strip()
    if col not in COLUMNS:
        raise ValueError(f"column must be one of {sorted(COLUMNS)}")
    old = card.get("column", "backlog")
    if col == old:
        return f"already in {col}"
    if col == "done":
        blocked = apply_merge_guard(card)
        if blocked:
            return blocked
    card["column"] = col
    card.pop("awaiting_action", None)  # a manual move is triage too
    if col == "review":
        # every review card needs a close-out contract or the ssot-optimize
        # gate fails commits repo-wide (same rule do_finish enforces)
        card.setdefault("review_kind", "verify")
        if (_act(card)).get("status") == "queued":
            a = _ensure_act(card)
            a["status"] = "idle"
            a.pop("queued_at", None)
            a.pop("runner", None)
            a.pop("task_id", None)
    if col == "lab":
        lab = card.setdefault("lab", {})
        if not lab.get("review_by"):
            lab["review_by"] = (date.today() + timedelta(days=14)).isoformat()
    if col == "done":
        _ensure_act(card)["status"] = "done"
        _ensure_claim(card).pop("session", None)
        hide_dispatch_session(card)
    comms_add(card, frm, f"moved {old} -> {col}")
    return f"moved to {col}"


def _archive_exempt(card: dict) -> bool:
    """Durable never-archive marks (card fixture-archive-guard-durable-flag,
    2026-12-18): tag 'eval-fixture' or top-level archive_exempt:true.

    The cap sweep used to lean on an unanswered request for fixture
    immunity — one answered request away from archiving a permanent eval
    fixture (ada-ocb-eval-fixture rot 2026-12-14, requests are human-
    clickable). Exempt cards skip archive on BOTH passes; do=retire is
    unaffected (explicit, reasoned, reversible human action)."""
    return ("eval-fixture" in (card.get("tags") or [])
            or bool(card.get("archive_exempt")))


def _parse_archive_timestamp(raw: str) -> datetime:
    """Parse board-api archive timestamps: '%Y-%m-%d %H:%M', '%Y-%m-%d', or
    ISO-8601 (normalized to UTC+7 naive wall time to match board-api now())."""
    s = str(raw or "").strip()
    if not s:
        raise ValueError(f"unparseable updated: {raw!r}")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        raise ValueError(f"unparseable updated: {raw!r}")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone(timedelta(hours=7))).replace(
            tzinfo=None)
    return parsed


_DONE_TRANSITION_RE = re.compile(
    r"->\s*done\b|closed by\b|->\s*archive\b")


def _done_since(card: dict) -> datetime:
    """When the card last entered done — the timestamp of the newest
    terminal-transition comm ('-> done', 'closed by', '-> archive'),
    falling back to updated/created.

    `updated` is stamped on EVERY card write including producer comms
    (job-health summaries, duplicate-detector notes), which kept all
    ~1k done cards artificially <7d old and starved archive-done.py of
    candidates (found 2026-12-25: 0 done cards older than 7d)."""
    latest = None
    for m in card.get("comms") or []:
        if not isinstance(m, dict):
            continue
        if not _DONE_TRANSITION_RE.search(str(m.get("text") or "")):
            continue
        try:
            at = _parse_archive_timestamp(str(m.get("at") or ""))
        except ValueError:
            continue
        if latest is None or at > latest:
            latest = at
    if latest is not None:
        return latest
    return _parse_archive_timestamp(
        str(card.get("updated") or card.get("created") or ""))


def do_archive(card: dict, frm: str, cap: bool = False,
               min_days: float | None = None) -> str:
    """Eligibility gate for /action do=archive — the file move itself is
    done by the caller (_archive_move). Only verified done work ages out;
    unverified done cards stay on the board for human review — unless
    cap=True (board over its card cap, archive-done.py --cap): then any
    done card ages out, but never one with an unanswered request.
    archive-exempt cards (eval-fixture tag / archive_exempt:true) never
    archive on either path.

    min_days comes from the sweep's own --days so dry-run and the write
    door agree; without it the service default (ARCHIVE_MIN_DAYS) applies.
    Needed when a bulk YAML rewrite has stamped `updated` on every card
    (2026-11-21) — the 7d default then finds nothing until the stamps
    age out, while --days lets an operator run a bounded recovery pass."""
    if card.get("column") != "done":
        raise ValueError("archive needs column=done")
    if _archive_exempt(card):
        raise ValueError("card is archive-exempt (eval-fixture tag or "
                         "archive_exempt:true) — remove the mark to archive")
    verified = bool((_act(card)).get("verified"))
    if not verified and not cap:
        raise ValueError("archive needs action.verified=true "
                         "(verified done work only) or cap=true")
    if cap and any(not r.get("answer") for r in (card.get("requests") or [])
                   if isinstance(r, dict)):
        raise ValueError("cap archive skips cards with unanswered requests")
    done_dt = _done_since(card)
    age = (datetime.now() - done_dt).total_seconds() / 86400.0
    floor = ARCHIVE_MIN_DAYS if min_days is None else float(min_days)
    if age < floor:
        raise ValueError(
            f"too fresh: in done since {done_dt:%Y-%m-%d %H:%M} "
            f"({age:.1f}d < {floor}d)")
    comms_add(card, frm, f"archived ({int(age)}d in done, "
                         f"{'verified' if verified else 'board over card cap'})")
    return f"archived ({int(age)}d in done)"


def do_retire(card: dict, frm: str, reason: str) -> str:
    """Remove intentionally suspended, non-running work from active Kanban.

    Unlike archive, retirement does not imply completion or verification.
    The full card (including requests, evidence, and comms) is preserved in
    cards/archive/ and can later be restored without re-queueing it.
    """
    reason = " ".join(str(reason or "").split())
    if not reason:
        raise ValueError("retire needs a reason")
    if len(reason) > 300:
        raise ValueError("retirement reason must be <= 300 characters")
    if card.get("retired"):
        raise ValueError("card is already marked retired")

    action = _ensure_act(card)
    status = str(action.get("status") or "idle")
    if status in ("running", "claimed"):
        raise ValueError("cannot retire running work; stop/finish it first")

    column = str(card.get("column") or "backlog")
    if column not in COLUMNS:
        raise ValueError(f"cannot retire unknown column {column!r}")

    card["retired"] = {
        "at": now(),
        "by": frm,
        "from_column": column,
        "action_status": status,
        "reason": reason,
    }
    if column != "done" or status != "done":
        card["column"] = "backlog"
        action["status"] = "idle"
        action.pop("runner", None)
        action.pop("task_id", None)
    _ensure_claim(card).pop("session", None)
    card.pop("awaiting_action", None)
    comms_add(card, frm, f"retired from {column}: {reason}")
    return f"retired from {column}; archived without marking done"


def _archive_move(p: Path, card: dict) -> None:
    """Persist an archived card under cards/archive/ (non-recursive glob
    keeps it off the board, in git) and commit both sides of the move."""
    adir = p.parent / "archive"
    adir.mkdir(exist_ok=True)
    dest = adir / p.name
    save(dest, card)       # queues the archive-path write for commit
    p.unlink()             # source leaves cards/*.yml -> off the board
    _queue_commit(p, "archive move")  # worker stages source deletion too
    _ARCHIVE_INDEX["t"] = 0.0  # next lookup rebuilds (new member)


def do_unarchive(card: dict, frm: str) -> str:
    """Restore an archived card; retired work returns safely to backlog."""
    if card.get("retired"):
        retired = card["retired"]
        action = _ensure_act(card)
        if (retired.get("from_column") == "done"
                and retired.get("action_status") == "done"):
            card["column"] = "done"
            action["status"] = "done"
        else:
            card["column"] = "backlog"
            action["status"] = "idle"
            action.pop("runner", None)
            action.pop("task_id", None)
            _ensure_claim(card).pop("session", None)
        card.pop("retired", None)
        card.pop("awaiting_action", None)
        comms_add(card, frm, f"unarchived after retirement — back in "
                             f"{card['column']}")
        return f"unarchived to {card['column']}"
    if card.get("column") != "done":
        raise ValueError(f"unarchive expects column=done, got "
                         f"{card.get('column')}")
    comms_add(card, frm, "unarchived — back on the board")
    return "unarchived"


def _unarchive_move(p: Path, card: dict) -> None:
    """Persist an unarchived card back under cards/ and commit both
    sides of the move (inverse of _archive_move)."""
    dest = p.parent.parent / p.name  # cards/archive/x.yml -> cards/x.yml
    save(dest, card)
    p.unlink()
    _queue_commit(p, "unarchive move")
    _ARCHIVE_INDEX["t"] = 0.0  # next lookup rebuilds (member left)


def _claim_blocker_released(bid) -> bool:
    """blocked_by gate for do_claim — same rule as
    kanban-dispatch._blocker_released / runner-agent.blocker_released:
    the blocker must be gone from the live board (a missing ref
    releases, KNB-2104), column=done, or action.status=done without a
    failed merge (verified is not False — dependents need its code on
    origin). Live cards only: cards/archive/ is off-board for claim
    gates — the runners' file check never sees it either, so an
    archived blocker must release here too or the doors diverge.
    Non-scalar refs can't resolve — the runners' str() lookup misses
    them the same way, so they release."""
    if isinstance(bid, (list, dict)):
        return True
    s = str(bid or "").strip()
    if not s or "/" in s or ".." in s:
        return True
    p = CARD_DIR / f"{s}.yml"
    if not p.exists():
        # filename/id drift — scan live cards for an id:/ref: match
        # (card_path's fallback, minus the archive index)
        for cand in CARD_DIR.glob("*.yml"):
            kv = _cand_id_ref(cand)
            if kv.get("id") == s or kv.get("ref") == s:
                p = cand
                break
        else:
            return True
    return dr.blocker_released(load(p))


def _agy_ict_day(now_ts: float | None = None) -> str:
    ts = time.time() if now_ts is None else now_ts
    return datetime.fromtimestamp(
        ts, timezone(timedelta(hours=7))).strftime("%Y-%m-%d")


def _agy_quota_load(now_ts: float | None = None) -> dict:
    day = _agy_ict_day(now_ts)
    try:
        d = json.loads(AGY_QUOTA_FILE.read_text())
    except Exception:
        d = {}
    if not isinstance(d, dict) or d.get("day") != day:
        return {"day": day, "claims": 0, "tokens": 0}
    try:
        claims = max(0, int(d.get("claims") or 0))
    except (TypeError, ValueError):
        claims = 0
    try:
        tokens = max(0, int(d.get("tokens") or 0))
    except (TypeError, ValueError):
        tokens = 0
    return {"day": day, "claims": claims, "tokens": tokens}


def _agy_quota_save(q: dict) -> None:
    try:
        READY_STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = READY_STATE_DIR / "agy-lane-quota.json.tmp"
        tmp.write_text(json.dumps(q))
        tmp.replace(AGY_QUOTA_FILE)
    except OSError:
        pass


def do_agy_usage(body: dict) -> dict:
    """/agy-usage — runner-reported token consumption for the antigravity
    lane's daily meter (agy-quota-meter). Off-repo state under
    READY_LOCK; best-effort evidence, never a card write."""
    try:
        tokens = int(body.get("tokens") or 0)
    except (TypeError, ValueError):
        raise ValueError("tokens must be an integer")
    if tokens < 0 or tokens > 200_000_000:
        raise ValueError("tokens out of range")
    q = _agy_quota_load()
    q["tokens"] = int(q.get("tokens") or 0) + tokens
    _agy_quota_save(q)
    return {"day": q["day"], "claims": q["claims"],
            "tokens": q["tokens"]}


def _agy_lane_gate_check(cards: list,
                         now_ts: float | None = None) -> tuple[str, dict]:
    """Fleet concurrency + daily claim cap for executor=antigravity.
    Returns ('', meta) when allowed, else (reason, meta)."""
    q = _agy_quota_load(now_ts)
    active_ids = set()
    for c in cards or []:
        ca = _act(c)
        if str(ca.get("executor") or "") == "antigravity" \
                and str(ca.get("status") or "") in ("claimed", "starting", "running"):
            cid = str(c.get("id") or "")
            if cid:
                active_ids.add(cid)
    try:
        hosts_in = (_ready_load().get("hosts") or {})
        ts = time.time() if now_ts is None else now_ts
        for hb in hosts_in.values():
            if not isinstance(hb, dict):
                continue
            if ts - float(hb.get("at") or 0) > READY_STALE_S:
                continue
            for act in (hb.get("active") or []):
                if isinstance(act, dict) and str(act.get("ex") or "") == "antigravity":
                    cid = str(act.get("id") or "")
                    if cid:
                        active_ids.add(cid)
    except Exception:
        pass
    inflight = len(active_ids)
    meta = {"day": q["day"], "claims": q["claims"], "tokens": q["tokens"],
            "inflight": inflight,
            "concurrency_cap": AGY_LANE_CONCURRENCY_CAP,
            "daily_cap": AGY_LANE_DAILY_CAP}
    # Fleet brake: a runner that hit provider quota/rate-limit holds the
    # antigravity family for everyone (source=quota holds run to the
    # provider's daily reset, not the 30min transient window).
    try:
        brake = _brake_active(_brake_load(), now_ts).get("antigravity")
    except Exception:
        brake = None
    if brake:
        meta["brake_until"] = int(float(brake.get("until") or 0))
        return (f"agy-lane gate: fleet brake "
                f"({brake.get('sig') or brake.get('source') or 'held'})", meta)
    if AGY_LANE_CONCURRENCY_CAP > 0 and inflight >= AGY_LANE_CONCURRENCY_CAP:
        return (f"agy-lane gate: concurrency_cap "
                f"({inflight}/{AGY_LANE_CONCURRENCY_CAP})", meta)
    if AGY_LANE_DAILY_CAP > 0 and q["claims"] >= AGY_LANE_DAILY_CAP:
        return (f"agy-lane gate: daily_cap "
                f"({q['claims']}/{AGY_LANE_DAILY_CAP})", meta)
    # Own-metering high-water: Google doesn't expose remaining quota on
    # API keys, so the lane closes once OUR measured consumption passes
    # AGY_LANE_QUOTA_HIGH_WATER of AGY_LANE_DAILY_TOKEN_CAP — the
    # 'keep >50% headroom' rule. cap=0 disables (meter still records).
    cap = AGY_LANE_DAILY_TOKEN_CAP
    if cap > 0:
        used = int(q.get("tokens") or 0)
        meta["token_cap"] = cap
        meta["token_high_water"] = AGY_LANE_QUOTA_HIGH_WATER
        if used >= cap * AGY_LANE_QUOTA_HIGH_WATER:
            return (f"agy-lane gate: token_high_water "
                    f"({used}/{int(cap * AGY_LANE_QUOTA_HIGH_WATER)} "
                    f"of {cap} daily cap)", meta)
    return ("", meta)


def _agy_lane_record_claim(now_ts: float | None = None) -> None:
    q = _agy_quota_load(now_ts)
    q["claims"] = int(q["claims"]) + 1
    _agy_quota_save(q)


def do_claim(card: dict, body: dict) -> str:
    """Atomic first-wins claim for multi-host dispatch — runs under the
    request flock so two hosts can't both grab a queued card."""
    a = _ensure_act(card)
    if a.get("status") != "queued":
        raise ValueError(f"not claimable (status={a.get('status', 'idle')})")
    # Claim-queue column scope (KNB-0036, audit 2026-12-15 S6): a stale
    # queued flag on a done/review/lab card is off-queue — kanban-
    # dispatch's claim loop and runner-agent._claimable both skip it,
    # so the atomic door must refuse it too.
    if card.get("column") not in ("backlog", "doing"):
        raise ValueError(
            f"not claimable — column {card.get('column') or '(unset)'} "
            "is off the claim queue")
    human = queue_wait_reason(card)
    if human:
        raise ValueError(f"not claimable ({human})")
    host = (body.get("host") or "").strip()
    if not host:
        raise ValueError("claim needs host")
    # Host-level claim deny (ssot.kanban.yml execution.concurrency.
    # runner_claim_deny) — for runners that can't be fixed remotely
    # (member devices, stale builds). Refused silently: a denied host
    # polls every tick, so a comms note per refusal would be pure spam;
    # the reason lives in the SSOT entry and runner-agent's /ready
    # verdicts. Checked before every card-level gate — the host can't
    # claim ANY card while denied.
    deny = dr.claim_denied_hosts()
    deny_why = deny.get(dr.canon_host(host)) if deny else None
    if deny_why:
        raise ValueError(
            f"not claimable — {host} is claim-denied "
            f"(runner_claim_deny: {deny_why})")
    # Claim-time routing consistency (OPS-2612): a staged lane_envelope
    # whose executor disagrees with the card's routing is classifier
    # output gone stale — e.g. /card-set re-pinned executor=devin on
    # OPS-2601 but the opencode/idc02 envelope survived. Refuse with a
    # persisted comms note instead of executing the wrong profile.
    conflict = dr.lane_envelope_conflict(card)
    if conflict:
        comms_add(card, host, conflict)
        raise RoutingConflictError(conflict)
    # Attempt cap (stalled-claim lifecycle): attempts counts every claim
    # — kanban-dispatch's mark_start and this endpoint alike — so a card
    # that keeps failing can be parked instead of re-dispatched forever.
    # /action do=retry resets attempts; that is the human re-arm.
    att = int(a.get("attempts") or 0)
    max_att = dr.dispatch_attempt_cap(card)
    if att >= max_att:
        reason = (f"attempt cap reached ({att}/{max_att}) — "
                  "/action do=retry re-arms it")
        # Park instead of merely refusing: a capped card left queued is
        # claimable-but-unclaimable, so every runner hammers it on each
        # tick (2026-11-24: 12 dispatch cards at 2/2 retried fleet-wide).
        # The handler persists this mutation before answering 400.
        # do=retry is the only re-arm and resets attempts.
        a["status"] = "failed"
        # Preserve the dispatch's real failure (exit code, precondition,
        # OOM) — the cap note goes to comms, not over the diagnosis.
        a.setdefault("last_failure", reason)
        a.pop("runner", None)
        a.pop("task_id", None)
        _ensure_claim(card).pop("session", None)
        if card.get("column") in ("doing", "review", "done"):
            card["column"] = "backlog"
        comms_add(card, host, f"parked at attempt cap — {reason}")
        raise AttemptCapError(reason)
    pinned = a.get("host")
    if pinned and dr.canon_host(pinned) != dr.canon_host(host):
        raise ValueError(f"card is pinned to {pinned}")
    # Claim-gate parity (audit 2026-12-15 S6 — board-api-claim-
    # enforcement-gaps): /claim is the atomic first-wins door for the
    # whole runner fleet, but it only enforced status/human-lane/
    # envelope/cap/host-pin — a buggy or stale runner could claim a
    # blocked_by-held, wrong-host, or fleet-unclaimable card first and
    # lock out the honest hosts that could serve it. Replicate the
    # gates kanban-dispatch's claim loop and runner-agent._claimable
    # apply before they ever POST here. All read-only refusals — they
    # run before any claim mutation.
    runner_pin = str(a.get("runner") or "").strip()
    if runner_pin and dr.canon_host(runner_pin) != dr.canon_host(host):
        raise ValueError(f"not claimable — claimed on {runner_pin}")
    th = str(a.get("target_host") or "").strip()
    if th and dr.canon_host(th) != dr.canon_host(host) \
            and not dr.pin_is_soft(card):
        raise ValueError(
            f"not claimable — target_host={th}, claim must come from it")
    bid = card.get("blocked_by")
    if bid and not _claim_blocker_released(bid):
        raise ValueError(f"not claimable — blocked_by {bid} not released")
    fleet = dr.fleet_capabilities()
    if fleet:
        # Per-host contract: served types + capability labels from the
        # declared runner_fleet prose — the trust anchor; a claim body
        # can't self-declare labels. An undeclared host can't prove
        # labels, so labeled work refuses; unlabeled work passes
        # (fleet prose lags onboarding — don't wedge new hosts).
        fh = {dr.canon_host(h): h for h in fleet}.get(dr.canon_host(host))
        typ = str(a.get("type") or "dispatch")
        needs = set(a.get("labels") or [])
        if fh is None:
            if needs:
                raise ValueError(
                    f"not claimable — host {host} is not in the "
                    "declared runner fleet — cannot prove labels "
                    f"{sorted(needs)}")
        else:
            ent = fleet[fh]
            types = ent.get("types") or {"dispatch"}
            if typ not in types:
                raise ValueError(
                    f"not claimable — host {host} serves "
                    f"{sorted(types)}, not {typ}")
            have = ent.get("labels") or set()
            miss = sorted(needs - have)
            if miss:
                raise ValueError(
                    f"not claimable — host {host} lacks labels {miss} "
                    f"(declared: {sorted(have)})")
    # Fleet-wide satisfiability — no declared runner can serve this
    # card at all (label union / served types / pins naming no
    # declared runner / executor naming nothing). push_probe stays
    # None: a network probe under the card flock is the convoy rule's
    # enemy, and unproven push never flags alone anyway.
    gap = dr.unsatisfiable_reasons(card, fleet=fleet, local_host=host)
    if gap:
        raise ValueError("not claimable — no declared runner can serve: "
                         + "; ".join(gap))
    # Claim-time JEV routing metadata is written atomically with the
    # first-wins claim, so every remote claimer preserves the lane/model.
    lane = str(body.get("lane") or "").strip()
    model = str(body.get("model") or "").strip()
    if lane:
        if lane not in {"codemod", "free_lane", "paid_frontier", "devin",
                        "manual", "nlm_batch", "hermes"}:
            raise ValueError("invalid action lane")
        # A claim-time lane is classifier output, not author intent —
        # stamp lane_source provenance so the next queue re-evaluates it
        # instead of reading a bare stamp as an explicit pin forever
        # (devin-lane-cheap-ops-reroute: the audit's explicit bucket was
        # mostly bare claim stamps). An author pin — lane already on the
        # card with no lane_source — stays untouched.
        author_pin = bool(a.get("lane")) and not a.get("lane_source")
        a["lane"] = lane
        if not author_pin:
            src = str(body.get("lane_source") or "").strip()[:40]
            if src:
                a["lane_source"] = src
            elif not a.get("lane_source"):
                a["lane_source"] = "claim"
    if model:
        if not dr.MODEL_ID_RE.match(model):
            raise ValueError("invalid action model")
        a["model"] = model
    # Executor contract (opencode-explicit-executor-routing): the claim
    # may carry the resolved executor/profile/target_host so a remote
    # claimer's routing persists atomically with the claim. A declared
    # action.executor is the contract — a claim that disagrees with it
    # is refused, not silently rewritten.
    ex = str(body.get("executor") or "").strip()
    had_executor = bool(a.get("executor"))
    if ex:
        if ex not in dr.EXECUTORS:
            raise ValueError(
                f"invalid action executor (one of {sorted(dr.EXECUTORS)})")
        if a.get("executor") and str(a["executor"]) != ex:
            raise ValueError(
                f"card declares executor={a['executor']} — a claim "
                "can't change the contract")
        a["executor"] = ex
    tc = str(body.get("task_class") or "").strip()
    if tc:
        # the kk_mac/claude claim-time auto-routes persist their
        # resolved class atomically with the executor they just set —
        # refuse anything that doesn't pair with an admitted class
        pair_ex = ex or str(a.get("executor") or "")
        pair_ok = (
            (pair_ex == "kk_mac_local"
             and tc in dr.KK_MAC_TASK_CLASSES)
            or (pair_ex == "claude"
                and tc in dr.CLAUDE_TASK_CLASSES))
        if not pair_ok:
            raise ValueError(
                "claim task_class needs executor=kk_mac_local/claude "
                "and an admitted class "
                f"{sorted(dr.KK_MAC_TASK_CLASSES | dr.CLAUDE_TASK_CLASSES)}")
        a["task_class"] = tc
    esrc = str(body.get("executor_source") or "").strip()
    if esrc:
        # classifier-route provenance (claude auto-route): "queue" /
        # "claim" marks the executor pin classifier-owned so a host
        # that can't serve it falls back to normal lanes. Only the
        # claude lane uses it, and it may not be stamped onto a card
        # that already declares executor=claude without a source —
        # that would silently weaken a declared fail-closed pin.
        if ex != "claude" or esrc not in ("queue", "claim") \
                or (had_executor and not a.get("executor_source")):
            raise ValueError("invalid action executor_source")
        a["executor_source"] = esrc
    prof = str(body.get("agent_profile") or body.get("profile")
               or "").strip()
    if prof:
        if not dr.PROFILE_ID_RE.match(prof):
            raise ValueError("invalid action agent_profile")
        a["agent_profile"] = prof
    th = str(body.get("target_host") or "").strip()
    if th:
        if not dr.HOST_ID_RE.match(th):
            raise ValueError("invalid action target_host")
        a["target_host"] = th
    # Antigravity fleet throttle: keep headroom for quick fixes
    # (concurrency cap + daily ICT claim cap; refuses without burning attempts).
    resolved_ex = str(body.get("executor") or a.get("executor") or "").strip()
    if resolved_ex == "antigravity":
        try:
            all_cards = (load_cards().get("cards") or [])
        except Exception:
            all_cards = []
        agy_why, _agy_meta = _agy_lane_gate_check(all_cards)
        if agy_why:
            raise ValueError(f"not claimable — {agy_why}")
    a["runner"] = host
    # action.repo is merge-sweep's landing key — the dispatch lanes
    # default it to chaba but never wrote it back, so a repo-less
    # card's finished branch stranded behind 'no served checkout for
    # repo ?' until a human merged by hand
    # (merge-sweep-repo-field-unknown-no-land). Persist the resolved
    # repo atomically with the claim.
    if (a.get("type") or "dispatch") == "dispatch" \
            and not str(a.get("repo") or "").strip():
        a["repo"] = "chaba"
    a["status"] = "running"  # claimed = running from the board's view;
    # the runner's finish call (or a sweeper) is the only way out
    a["attempts"] = int(a.get("attempts") or 0) + 1
    # claim.since is the reaper's age basis — the runner may never write
    # again, so stamp the claim time atomically with the claim itself
    _ensure_claim(card)["since"] = now()
    # honest columns: a live claim means doing from ANY non-terminal
    # column (an auto-retried card re-claimed out of review used to
    # stay in review while it ran — undercounted doing)
    if card.get("column") not in ("doing", "done"):
        card["column"] = "doing"
    card.pop("awaiting_action", None)
    if str(a.get("executor") or "") == "antigravity":
        _agy_lane_record_claim()
    comms_add(card, host, "claimed")
    return "claimed"


def do_finish(card: dict, body: dict) -> str:
    """Remote runner reports its claimed task finished — status->done and
    column->review on success; on failure the claim is dead, so the card
    leaves doing: auto-retry queued in backlog under the attempts cap,
    else parked there as failed (a manual retry re-arms it).
    Only the claiming host may finish a card."""
    a = _ensure_act(card)
    host = (body.get("host") or "").strip()
    if not host:
        raise ValueError("finish needs host")
    if a.get("status") != "running":
        raise ValueError(f"not running (status={a.get('status', 'idle')})")
    if a.get("runner") and dr.canon_host(a["runner"]) != dr.canon_host(host):
        raise ValueError(f"claimed by {a['runner']}")
    ok = bool(body.get("ok", True))
    result = str(body.get("result") or "").strip()
    if result:
        a["result"] = result[:300]
    if "verified" in body:
        # runner close-out merge result (dispatch-auto-merge): True =
        # session branch landed in origin/<default>; False = checked and
        # NOT merged (conflicts / failed goals — stays for a human)
        a["verified"] = bool(body["verified"])
        # a merge verdict supersedes the pending marker either way —
        # True means landed, False means a checked failure owns the card
        a.pop("merge_pending", None)
        a.pop("independent_review_pending", None)
    if ok and body.get("merge_pending"):
        # runner close-out finished ok but the merge is unconfirmed
        # (push race exhausted / session refs gone) — the durable
        # 'merge not confirmed' marker merge-sweep's origin dispatch/*
        # reconcile owns (dispatch-merge-reconcile)
        a["merge_pending"] = True
    if ok and body.get("independent_review_pending"):
        # OPS-3855: branch-code closeout verified admission+safety but
        # the verifier is independent_devin — the merge is deliberately
        # held, no failure verdict. The durable marker keeps the
        # board/state honest: this card is NOT mergeable until an
        # independent attestation finalizes the review.
        a["independent_review_pending"] = True
    tail = f": {result[:120]}" if result else ""
    if ok:
        a["status"] = "done"
        card["column"] = "review"
        # every review card needs a close-out contract or the ssot-optimize
        # gate fails commits repo-wide (recurring kanban-commit breakage —
        # verify = the human confirms the work, the safe default)
        card.setdefault("review_kind", "verify")
        _ensure_claim(card).pop("session", None)
        pend = " — HELD for independent_devin review (no merge)" \
            if a.get("independent_review_pending") else ""
        comms_add(card, host, f"finished (ok){tail}{pend}")
        return "finished -> review"
    # Deferred finish (opencode-lane-runtime-admission-refusal): the
    # runner reports the claim died BEFORE any work ran on a transient
    # lane-admission refusal (concurrency_cap/stale_heartbeat/
    # failed_provider — lane state, not the card's fault). Refund the
    # claim attempt and requeue without a failure record. Bounded:
    # defer_count caps the ping-pong — past it the claim fails normally
    # (a permanently un-admittable contract must not defer forever).
    if body.get("deferred") and not ok:
        dc = int(a.get("defer_count") or 0)
        if dc < 30:
            a["defer_count"] = dc + 1
            a["attempts"] = max(0, int(a.get("attempts") or 0) - 1)
            a["status"] = "queued"
            dr.stamp_queued(a)
            a.pop("runner", None)
            a.pop("task_id", None)
            a.pop("merge_pending", None)
            a.pop("independent_review_pending", None)
            _ensure_claim(card).pop("session", None)
            if card.get("column") != "done":
                card["column"] = "backlog"
            comms_add(card, host,
                      f"deferred{tail} — transient lane-admission "
                      f"refusal; claim attempt refunded "
                      f"(deferral {dc + 1}, no failure record) "
                      "(column -> backlog)")
            return "deferred — requeued, attempt refunded"
    # Failure (stalled-claim lifecycle): no live runner owns this card
    # anymore — parking it in doing overstates active work forever. Same
    # requeue-or-park rule the merge/verified-gate failures use:
    # attempts < max_attempts -> queued for another claim; at cap ->
    # failed in backlog until a human retries. KANBAN_AUTORETRY=0 skips
    # the requeue half.
    a["last_failure"] = (result or "runner reported failure")[:280]
    a.pop("merge_pending", None)  # the dead attempt's merge state is moot
    a.pop("independent_review_pending", None)
    _ensure_claim(card).pop("session", None)
    att = int(a.get("attempts") or 0)
    max_att = dr.dispatch_attempt_cap(card)
    if os.environ.get("KANBAN_AUTORETRY", "1") != "0" and att < max_att:
        human = queue_wait_reason(card)
        if human:
            # never re-arm human-owned work for dispatch — park it the
            # same way the write door does (kanban-queue-manual-handoff)
            a["status"] = "idle"
            card["awaiting_action"] = True
            comms_add(card, host,
                      f"finished (failed){tail} — auto-retry skipped: "
                      f"{human}")
            return "failed — " + human
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)
        a.pop("task_id", None)
        if card.get("column") != "done":
            card["column"] = "backlog"
        comms_add(card, host,
                  f"finished (failed){tail} — auto-retry queued "
                  f"(attempt {att + 1}/{max_att}) (column -> backlog)")
        return "failed — auto-retry queued"
    a["status"] = "failed"
    if card.get("column") == "doing":
        card["column"] = "backlog"
    comms_add(card, host,
              f"finished (failed){tail} — attempt cap {max_att} reached; "
              "moved doing -> backlog, a manual retry re-arms it")
    return "marked failed"


def do_session(card: dict, body: dict) -> str:
    """POST /action do=session {task_id} — the claiming runner reports
    the session id its launch produced (devin-dispatch tid or a lane
    <card-id>-<epoch> tid), stamping action.task_id + claim.session in
    one write (board-api-session-delivery-task-id).

    task_id is board-owned — ACTION_KEYS refuses it at the spawn door
    and no other verb writes it post-claim, which is why runner-agent
    claims left every running card unresolvable to _deliver_to_session
    and merge-sweep's task_id_for. Only the claiming host may attach,
    only while its claim is live, and only once — a different tid means
    a second launch raced the first. Idempotent: re-posting the same
    tid is a no-op so a lost-response retry can't wedge the claim."""
    a = _ensure_act(card)
    host = (body.get("host") or "").strip()
    if not host:
        raise ValueError("session needs host")
    if a.get("status") != "running":
        raise ValueError(f"not running (status={a.get('status', 'idle')})")
    if a.get("runner") and dr.canon_host(a["runner"]) != dr.canon_host(host):
        raise ValueError(f"claimed by {a['runner']}")
    tid = str(body.get("task_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", tid):
        raise ValueError("task_id must match [A-Za-z0-9_-]{1,120}")
    cur = str(a.get("task_id") or "").strip()
    if cur and cur != tid:
        raise ValueError(f"session already attached ({cur})")
    a["task_id"] = tid
    _ensure_claim(card)["session"] = tid
    return f"session {tid} attached"


def _action_fp(card: dict) -> dict:
    """Fingerprint of the fields a do_action verb mutates — the
    verify-or-loud comparison surface. comms/requests/updated are
    excluded: concurrent legit writers may append there without
    invalidating the proof."""
    a = card.get("action")
    a = a if isinstance(a, dict) else {}
    cl = card.get("claim")
    cl = cl if isinstance(cl, dict) else {}
    return {"column": card.get("column"),
            "awaiting_action": bool(card.get("awaiting_action")),
            "action": copy.deepcopy(a),
            "claim_session": cl.get("session")}


def _action_write_durable(p: Path) -> bool:
    """Porcelain-clean proof the card write is committed — only a
    committed write survives every pull path (autostash pops carry
    uncommitted changes only). BOARD_API_COMMIT=0 and non-repo paths
    (selftest/tmp harnesses) report True: there is no pull window to
    lose the write in — the sweep owns durability in that mode."""
    if os.environ.get("BOARD_API_COMMIT", "1") == "0":
        return True
    try:
        rel = p.resolve().relative_to(REPO.resolve())
    except (ValueError, OSError):
        return True
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO), "status", "--porcelain", "--",
             str(rel)],
            capture_output=True, text=True, timeout=10)
    except Exception:
        return False
    return r.returncode == 0 and not r.stdout.strip()


def _reapply_action(v: dict) -> bool:
    """One locked re-apply of a proven-lost /action verb. Refuses to
    stomp: re-loads under the flock and only mutates when disk still
    shows the pre-write fingerprint — anything else means a concurrent
    writer owns the card now."""
    got = acquire_lock(LOCK, ACTION_VERIFY_LOCK_S)
    if got is None:
        return False
    lf, _w = got
    try:
        try:
            card = load(v["path"])
        except Exception:
            return False
        if _action_fp(card) != v["before"]:
            return False
        try:
            do_action(card, v["verb"], v["frm"], host=v.get("host"),
                      reason=v.get("reason"))
            card["updated"] = now()
            save(v["path"], card)
        except Exception as e:  # noqa: BLE001 — verify reports, not 500s
            sys.stderr.write(f"board-api action re-apply failed: {e}\n")
            return False
        return True
    finally:
        lf.close()


def verify_action_write(v: dict) -> dict:
    """Post-lock persistence proof for do_action verbs (queue/retry/
    close/hold). Waits (bounded) for the queued commit to drain, then
    re-reads the card: fingerprint == after-write AND porcelain-clean
    means the mutation is committed and un-losable. Fingerprint ==
    before-write means an autostash pop (or equivalent) already
    reverted it — re-apply once under the flock and re-verify. Any
    other state is a concurrent writer — never stomp, report
    unverified so the caller answers loudly instead of claiming
    'queued' over a lost write (the 2026-11-18/19 OPS-0200 losses)."""
    p = v["path"]
    if v["before"] == v["after"]:
        return {"ok": True}        # no-op verb — no state to lose
    reapplied = False
    for attempt in range(2):
        commit_pending_flush(timeout_s=ACTION_VERIFY_S)
        try:
            card_now = load(p)
        except Exception:
            return {"ok": False,
                    "error": "card re-read failed after write"}
        fp = _action_fp(card_now)
        if fp == v["after"]:
            if _action_write_durable(p):
                return {"ok": True, "reapplied": reapplied}
            return {"ok": False, "persisted": fp,
                    "error": "write landed but is not committed yet — "
                             "retry to verify"}
        if fp != v["before"]:
            return {"ok": False, "persisted": fp,
                    "error": "card changed concurrently — write "
                             "unverified"}
        # fp == before: the write was reverted — safe to re-apply once
        if attempt == 1 or not _reapply_action(v):
            return {"ok": False, "persisted": fp,
                    "error": "action write lost and re-apply failed — "
                             "retry"}
        reapplied = True
    return {"ok": False, "error": "unreachable"}


def _opt_label(o) -> str:
    return str(o if not isinstance(o, dict)
               else (o.get("label") or o.get("id") or ""))


def _opt_value(o) -> str:
    return str(o) if not isinstance(o, dict) \
        else str(o.get("id") or o.get("label") or "")


def do_ask_respond(card: dict, body: dict, frm: str) -> str:
    """Answer the card-level `ask:` — one standing decision per card.
    {option: N} picks ask.options[N]; free text is kept verbatim unless it
    uniquely names an option (exact id/label or a unique label prefix),
    which resolves to the canonical label — that's what makes a voice
    answer like "yes" land on the 'Yes — …' option."""
    ask = card.get("ask")
    if isinstance(ask, str):
        ask = {"question": ask}
    if not isinstance(ask, dict) \
            or not str(ask.get("question") or "").strip():
        raise ValueError("no request_id and card has no ask")
    opts = ask.get("options") or []
    answer = ""
    sel_opt = None   # the option the answer resolved to, when known
    opt = body.get("option")
    if opt is not None and str(opt).strip() != "":
        if not opts:
            raise ValueError("card ask has no options")
        try:
            idx = int(opt)
        except (TypeError, ValueError):
            raise ValueError("option must be an index")
        if not 0 <= idx < len(opts):
            raise ValueError(f"option must be 0..{len(opts) - 1}")
        answer = _opt_label(opts[idx])
        sel_opt = opts[idx]
    else:
        answer = str(body.get("text") or body.get("answer") or "").strip()
        if not answer:
            raise ValueError("answer required")
        low = answer.lower()
        hit = [o for o in opts
               if low in (_opt_label(o).lower(), _opt_value(o).lower())]
        if not hit:
            hit = [o for o in opts if _opt_label(o).lower().startswith(low)]
        if len(hit) == 1:
            answer = _opt_label(hit[0])
            sel_opt = hit[0]
        # ambiguous or unmatched free text stands as its own answer
    if ask.get("status") == "answered" and not body.get("reopen"):
        # idempotent retry: the same answer again is a no-op success —
        # voice/UI double-submits and relay retries must not error
        # (KNB-0180). A different answer still requires reopen.
        if str(ask.get("answer") or "") == answer[:500]:
            return "already answered"
        raise ValueError("ask already answered")
    verb = "re-answered" if ask.get("status") == "answered" else "answered"
    card["ask"] = ask  # writes back the dict when ask was a bare string
    ask["status"] = "answered"
    ask["answer"] = answer[:500]
    ask["answered_at"] = now()
    if verb == "re-answered":
        ask.pop("executed", None)  # fresh answer — the old stamp is stale
    body["answer"] = answer  # resolved text feeds live-session delivery
    comms_add(card, frm, f"{verb} ask: {answer[:200]}")
    # a declared option action (click-approve) executes in this write —
    # the click IS the approval signal the dispatch gate accepts
    exec_note = _exec_option_action(card, ask, sel_opt, frm)
    # answer recorded but nothing is armed to act on it — same triage
    # nudge as the requests[] path (not when the option's declared
    # action just ran — an executed answer is resolved, not triage)
    a = _act(card)
    if (not ask.get("executed")
            and card.get("column") != "done"
            and a.get("status") not in ("queued", "running")):
        card["awaiting_action"] = True
        comms_add(card, "chaba",
                  "answer recorded but no active action — card needs "
                  "triage (queue it, or spec+arm an action)")
    return "answer saved" + (f" — {exec_note}" if exec_note else "")


def _exec_option_action(card: dict, req: dict, sel_opt, frm: str) -> str:
    """Respond-time execution of a declared option action (card
    ada-dispatch-approve-button — the click-approve flow). When the
    answered option is a dict carrying action:queue|retry|close|hold|none,
    run it NOW through do_action — the same guarded transition the board
    buttons use — rather than holding the answer for answer-sweep's next
    tick (~15min). The click IS the approval signal.

    The sweep stays the backstop for everything deferred here: a live
    claim (starting/running) and a verb that must wait for it, a
    guard-refused transition (manual card, merge guard, manual
    classifier), and answers that never resolved to a concrete option
    object. A refused/deferred answer is left UNexecuted so the sweep
    still owns it. Returns the note appended to the respond message (''
    when nothing ran)."""
    if not isinstance(sel_opt, dict):
        return ""
    act = str(sel_opt.get("action") or "").strip().lower()
    if act not in OPTION_ACTIONS:
        return ""
    stamp = datetime.now().date().isoformat()
    opt_name = str(sel_opt.get("id") or sel_opt.get("label") or "?")
    if act == "none":
        # spec-compose verify (answer-sweep-consume-gap): 'spec-written'
        # resolves the ask ONLY when spec: is actually non-empty — the
        # 2026-12-12 mcp-devin-lane-coverage stamp closed the ask while
        # spec stayed empty and the card re-armed spec-less. Left
        # unexecuted, the sweep auto-composes spec: from the inlined
        # answers and re-arms on its next tick.
        if str(req.get("id") or "").startswith("spec-compose-") \
                and not str(card.get("spec") or "").strip():
            return (f"option {opt_name!r}: deferred — card spec: still "
                    "empty; answer-sweep auto-composes it from the "
                    "answered asks")
        req["executed"] = f"{stamp} none@respond"
        return f"option {opt_name!r}: resolved — no board action"
    st = _act(card).get("status")
    if st in ("starting", "running"):
        if act == "queue":
            # approve intent already satisfied by the in-flight session —
            # same verdict answer-sweep stamps on a busy card
            req["executed"] = f"{stamp} queue@respond (already {st})"
            return f"option {opt_name!r}: already {st}"
        return ""   # retry/close/hold wait for the claim — sweep owns it
    out = do_action(card, act, frm)
    # verify the transition actually landed — refusal strings vary
    # ('not queued', 'parked at attempt cap', 'queue refused — …') and
    # a prefix check used to stamp executed on refusals it didn't know
    # (answer-sweep-consume-gap: same defect class as spec-compose
    # closing on an empty spec)
    if act in ("queue", "retry"):
        landed = _act(card).get("status") == "queued"
    elif act == "close":
        landed = card.get("column") == "done"
    else:  # hold
        landed = _act(card).get("status") == "idle"
    if not landed:
        # guard refused — do_action already logged the reason; leave the
        # answer unexecuted so the sweep keeps it for triage/retry
        return f"option {opt_name!r}: deferred — {out[:120]}"
    req["executed"] = f"{stamp} {act}@respond"
    return f"option {opt_name!r}: executed {act} — {out[:160]}"


def do_respond(card: dict, body: dict, frm: str) -> str:
    rid = str(body.get("request_id") or "").strip()
    if not rid:
        # a lone open request is unambiguous — answer it without
        # requiring the caller to know request_id. Requests written
        # directly into card YAML (agent edits, escalations) can lack
        # id/status; heal the id so the request stays referenceable.
        open_reqs = [r for r in _reqs(card)
                     if r.get("status") not in ("answered", "closed")]
        if len(open_reqs) == 1:
            r = open_reqs[0]
            if not r.get("id"):
                r["id"] = slugify(str(r.get("ask") or "request")) or "request"
            rid = r["id"]
        else:
            return do_ask_respond(card, body, frm)
    answer = str(body.get("answer") or body.get("text") or "").strip()
    sel_opt = None   # the option an index pick resolved to, when known
    if not answer and "option" in body:
        # option-index responds work against requests[] too — the voice/UI
        # path posts {option: N} for whichever ask is open; map the index to
        # the option's value (same 'id — label' composite as the ask: path).
        for r in _reqs(card):
            if r.get("id") == rid:
                opts = r.get("options") or []
                try:
                    o = opts[int(body["option"])]
                except (IndexError, TypeError, ValueError):
                    raise ValueError(f"option must be 0..{len(opts) - 1}")
                sel_opt = o
                if isinstance(o, str):
                    answer = o
                else:
                    k = o.get("id") or o.get("v")
                    answer = f"{k} — {o.get('label') or o.get('d') or ''}" if k \
                        else (o.get("label") or o.get("d") or "")
                break
    if not answer:
        raise ValueError("answer required")
    # duplicate ids (legacy cycles): prefer the open entry over answered ones
    _matches = [r for r in _reqs(card) if r.get("id") == rid]
    _matches.sort(key=lambda r: r.get("status") in ("answered", "closed"))
    for r in _matches[:1]:
        if r.get("id") == rid:
            verb = "answered"
            if r.get("status") == "answered":
                if not body.get("reopen"):
                    # idempotent retry: same answer again -> no-op
                    # success; a different answer still needs reopen
                    if str(r.get("answer") or "") == answer[:500]:
                        return "already answered"
                    raise ValueError("already answered")
                verb = "re-answered"
            r["status"] = "answered"
            r["answer"] = answer[:500]
            if verb == "re-answered":
                r.pop("executed", None)  # fresh answer — stale stamp
            body["answer"] = answer  # resolved text feeds session delivery
            comms_add(card, frm, f"{verb} {rid}: {answer[:200]}")
            # owned-prefix requests execute their decision in this same
            # write — an answered lab-review used to sit awaiting_action
            # until the weekly lab-review-sweep picked it up (up to 7d).
            executed_owned = False
            if rid.startswith("lab-review") and not r.get("executed"):
                if _lab_decision(card, r):
                    r["executed"] = datetime.now().date().isoformat()
                    executed_owned = True
            # a declared option action (click-approve) executes in this
            # write — the click IS the approval signal the dispatch gate
            # accepts; the sweep stays the backstop for deferrals
            exec_note = _exec_option_action(card, r, sel_opt, frm)
            # answer recorded but nothing is armed to act on it —
            # flag for triage so the decision doesn't sit silent (an
            # executed answer is resolved, not triage)
            a = _act(card)
            if (not executed_owned
                    and not r.get("executed")
                    and card.get("column") != "done"
                    and a.get("status") not in ("queued", "running")):
                card["awaiting_action"] = True
                comms_add(card, "chaba",
                          "answer recorded but no active action — card needs "
                          "triage (queue it, or spec+arm an action)")
            return "answer saved" + (f" — {exec_note}" if exec_note else "")
    raise ValueError(f"no request {rid}")


_LAB_SWEEP_MOD = None


def _lab_decision(card: dict, req: dict) -> bool:
    """Apply an answered lab-review immediately — the same
    execute_decision() the weekly lab-review-sweep runs, imported once
    from the sibling script so both paths share the transition table
    (promote->backlog, retire->done, extend->review_by+14d). Any failure
    degrades to the old behavior: answer stays, awaiting_action flags."""
    global _LAB_SWEEP_MOD
    if _LAB_SWEEP_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "lab_review_sweep",
            Path(__file__).resolve().parent / "lab-review-sweep.py")
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
            _LAB_SWEEP_MOD = mod
        except Exception:
            _LAB_SWEEP_MOD = False
    if not _LAB_SWEEP_MOD:
        return False
    try:
        return bool(_LAB_SWEEP_MOD.execute_decision(card, req))
    except Exception:
        return False


def _deliver_to_session(card: dict, record: dict) -> str:
    """Best-effort push of one JSON line into a still-running dispatch
    session's $TASK_DIR/answers.jsonl (card board-answer-live-session +
    report-loop-comment-delivery). TASK_RAILS tells sessions to poll that
    file; this is what makes it exist — appended directly for a local
    runner, over ssh for a remote one (same pattern as
    hide_dispatch_session). `at`/`card` are stamped here; callers supply
    the rest ({from, kind, ...}). The record's kind names the line in
    comms notes ('answer delivered…', 'comment saved but…'). Never
    raises: returns a short note for comms, or "" when the card has no
    running dispatch to feed."""
    a = _act(card)
    if a.get("status") != "running":
        return ""
    kind = str(record.get("kind") or "answer")
    tid = str(a.get("task_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", tid):
        # runner-agent claims never stamped action.task_id (only the
        # 'started devin-task-<id>' comm) — recover the session the way
        # merge-sweep.task_id_for does: claim.session -> 'started
        # devin-task-<id>' comms -> runner-agent state.json on the
        # runner host. accept= keeps a corrupt action.task_id from
        # shadowing a valid later leg; launched_only= keeps a comment
        # quoting a foreign/dead tid from rerouting the answer into
        # that taskdir (board-api-session-delivery-task-id).
        try:
            tid = dr.session_task_id(
                card, str(a.get("runner") or ""), self_host=HOST,
                accept=lambda t: bool(
                    re.fullmatch(r"[A-Za-z0-9_-]{1,120}", t)),
                launched_only=True)
        except Exception:
            tid = ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", tid or ""):
        return f"{kind} saved but session delivery skipped (bad task_id)"
    line = json.dumps({"at": datetime.now(timezone.utc).isoformat(),
                       "card": str(card.get("id") or ""), **record},
                      ensure_ascii=False) + "\n"
    runner = str(a.get("runner") or "").strip()
    if not runner or runner == HOST:
        try:
            d = DISPATCH_TASKS / tid
            if d.is_dir():
                with (d / "answers.jsonl").open("a") as f:
                    f.write(line)
                return f"{kind} delivered to running session {tid}"
            if runner:
                return (f"{kind} saved but task dir missing on runner "
                        f"({tid})")
        except OSError as e:
            return f"{kind} saved but session delivery failed: {e}"
    hosts = []
    if runner and runner != HOST:
        if re.fullmatch(r"[A-Za-z0-9_.-]+", runner):
            hosts.append(runner)
        else:
            return f"{kind} saved but bad runner name {runner!r}"
    hosts += [h for h in REMOTE_DISPATCH_HOSTS if h not in hosts]
    for host in hosts:
        try:
            # test -d, not mkdir -p: a fallback host that never ran this
            # task must not grow a phantom task dir holding only answers
            d = f"~/.local/share/devin-dispatch/tasks/{tid}"
            r = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=5", "-o", "BatchMode=yes",
                 host, f"test -d {d} && cat >> {d}/answers.jsonl"],
                input=line, capture_output=True, text=True, timeout=15)
            if r.returncode == 0:
                return (f"{kind} delivered to running session {tid} "
                        f"on {host}")
        except Exception:
            continue
    return f"{kind} saved but session delivery failed (runner unreachable)"


def deliver_answer(card: dict, frm: str, rid: str, answer: str) -> str:
    """/respond path — the answer lands in answers.jsonl as a
    kind:"answer" line, the channel the rails mark authoritative."""
    return _deliver_to_session(
        card, {"from": frm, "kind": "answer",
               "request_id": rid, "answer": answer[:500]})


# Only voices a running session should hear mid-run: Tony's notes and
# Ada's [opinion]-tagged takes. A session's own devin progress posts must
# not echo back into its input, and chaba system notes are noise.
COMMENT_DELIVER_FROM = {"ada", "tony"}


def deliver_comment(card: dict, frm: str, text: str) -> str:
    """/comment path (report-session-loop §3a): while the card's dispatch
    session runs, ada|tony comms land in answers.jsonl as kind:"comment"
    lines — review input to weigh, not answers. Other actors' comments
    are never pushed. Same never-raises contract as _deliver_to_session.
    """
    if frm not in COMMENT_DELIVER_FROM:
        return ""
    return _deliver_to_session(
        card, {"from": frm, "kind": "comment", "text": text[:500]})


def queue_delivery(card: dict, record: dict) -> None:
    """Enqueue a session delivery off the request path. _deliver_to_session
    pays ~5-15s per unreachable runner host over ssh — inside the request
    flock that stalls every other writer (2026-11-16: writes queued for
    minutes). The delivery itself is lock-free; only its result note needs
    the lock, appended by _append_comms_note in a second short write."""
    cid = str(card.get("id") or "")
    # claim + comms ride the snapshot: the session-id fallback legs
    # (claim.session -> 'started devin-task-<id>' comms) resolve off
    # this dict on the worker, after the request lock is gone.
    snap = {"id": cid, "action": dict(_act(card)),
            "claim": dict(_claim(card)),
            "comms": card.get("comms") or []}
    rec = dict(record)

    def work():
        note = _deliver_to_session(snap, rec)
        if note:
            _append_comms_note(cid, note)

    queue_post_write(work)


_RELAY_SHA_RE = re.compile(r"^[0-9a-f]{6,64}$")
_RELAY_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def do_patch_relay(card: dict, body: dict, frm: str) -> tuple:
    """POST /patch-relay — card runner-push-cred-gap's safety net: a
    runner whose close-out push can't authenticate exports its session
    head as a git bundle and relays it here; the file lands in
    $DISPATCH_DIR/patch-inbox/<card>-<head10>.bundle (+ .json sidecar)
    and merge-sweep fetches it like the runner's own remote. Same head
    relays to the same name → idempotent re-posts."""
    head = str(body.get("head") or "")
    branch = str(body.get("branch") or "")
    if not _RELAY_SHA_RE.match(head):
        raise ValueError("head must be a commit sha")
    if branch and (not _RELAY_REF_RE.match(branch) or ".." in branch):
        raise ValueError("bad branch")
    try:
        blob = base64.b64decode(str(body.get("bundle") or ""),
                                validate=True)
    except Exception:
        raise ValueError("bundle must be base64")
    if not blob:
        raise ValueError("bundle required")
    if len(blob) > RELAY_MAX_BYTES:
        raise ValueError(f"bundle too large ({len(blob)} > "
                         f"{RELAY_MAX_BYTES} bytes)")
    if not blob.startswith(b"# v2 git bundle\n") \
            and not blob.startswith(b"# v3 git bundle\n"):
        raise ValueError("payload is not a git bundle")
    PATCH_INBOX.mkdir(parents=True, exist_ok=True)
    name = f"{card.get('id')}-{head[:10]}.bundle"
    (PATCH_INBOX / name).write_bytes(blob)
    sidecar = {k: body.get(k) for k in
               ("repo", "branch", "base", "head", "task_id",
                "exit_code", "host") if body.get(k) is not None}
    sidecar.update(at=now(), via=frm)
    (PATCH_INBOX / (name + ".json")).write_text(
        json.dumps(sidecar, indent=1) + "\n")
    comms_add(card, "chaba",
              f"patch-relay: {branch or head[:8]} from "
              f"{body.get('host') or frm} — {len(blob)}B bundle in "
              f"patch-inbox ({name}); merge-sweep will land it")
    return f"relayed {name}", name


_ATTACH_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def do_attach(card: dict, body: dict, frm: str) -> tuple:
    """POST /attach (alias /upload) — file/photo evidence on a card
    (board-attachments-photo-image-evidence). The payload lands in the
    repo at docs/ssot/kanban/attachments/<card-id>/<file> — canonical
    store, committed with the card in one commit — and a comms entry
    carries the repo path; render-board2 mirrors the tree into the
    board app's public dir where the UI renders thumbnails.
    Returns (message, [paths to commit alongside the card])."""
    raw = str(body.get("filename") or "").strip()
    if not raw:
        raise ValueError("filename required")
    # basename kills client-supplied directories; the char whitelist
    # kills everything else (no spaces -> the comms-link regex stays
    # trivial, no traversal, URL-safe as-is)
    fn = _ATTACH_NAME_RE.sub("-", Path(raw).name).strip(".-")
    if not fn or fn.startswith("."):
        raise ValueError("bad filename")
    ext = fn.rsplit(".", 1)[-1].lower() if "." in fn else ""
    if ext not in ATTACH_EXTS:
        raise ValueError(
            f"filename must end with one of {sorted(ATTACH_EXTS)}")
    b64 = str(body.get("payload") or body.get("b64")
              or body.get("data") or "")
    if b64[:64].lower().startswith("data:") and "," in b64[:128]:
        b64 = b64.split(",", 1)[1]      # strip a data: URI prefix
    try:
        blob = base64.b64decode(b64, validate=True)
    except Exception:
        raise ValueError("payload must be base64")
    if not blob:
        raise ValueError("payload required")
    if len(blob) > ATTACH_MAX_BYTES:
        raise ValueError(f"attachment too large ({len(blob)} > "
                         f"{ATTACH_MAX_BYTES} bytes)")
    cid = _ATTACH_NAME_RE.sub("-", str(card.get("id") or "")) or "card"
    ddir = ATTACH_DIR / cid
    ddir.mkdir(parents=True, exist_ok=True)
    dest = ddir / fn
    n = 2
    while dest.exists() and dest.read_bytes() != blob:
        stem, _, e = fn.rpartition(".")
        dest = ddir / f"{stem.rstrip('-')}-{n}.{e}"
        n += 1
    dest.write_bytes(blob)
    # canonical repo-relative link (what the UI parses + what gets
    # committed) — stable even when ATTACH_DIR is redirected in tests
    rel = f"docs/ssot/kanban/attachments/{cid}/{dest.name}"
    comms_add(card, frm,
              f"attachment: {rel} — {raw[:80]} ({len(blob)} B)")
    return f"attached {dest.name} ({len(blob)} B)", [dest], rel


# --- news-event candidate review surface (OPS-2607) ------------------
# data/news_candidates.jsonl lives in the served checkout's
# experiments/fdi-sector-impact/data/ (gitignored) — the feeds job on
# idc03 writes it into THIS tree, so the read endpoint and the promote
# write share the single-writer checkout. All logic lives in the
# experiment's news_event_store.py — the same module news_event_promote.py
# uses — imported lazily so a missing experiment dir degrades to 503,
# not an import-time crash.
_NEWS_STORE = None


def _news_store():
    global _NEWS_STORE
    if _NEWS_STORE is None:
        exp = REPO / "experiments" / "fdi-sector-impact"
        if str(exp) not in sys.path:
            sys.path.insert(0, str(exp))
        import news_event_store as m
        _NEWS_STORE = m
    return _NEWS_STORE


def do_news_candidates(q: dict) -> dict:
    """GET /news-candidates — review surface for the candidate pool."""
    nes = _news_store()
    market = _q1(q, "market").strip().lower()
    state = _q1(q, "state", "unreviewed").strip() or "unreviewed"
    if state not in ("unreviewed", "promoted", "dismissed", "all"):
        raise ValueError(
            "state must be unreviewed|promoted|dismissed|all")
    since = _q1(q, "since").strip()
    try:
        limit = int(_q1(q, "limit", "50") or 50)
        offset = int(_q1(q, "offset", "0") or 0)
    except ValueError:
        raise ValueError("limit=/offset= must be integers")
    return nes.candidates_view(
        market=market, state=state, since=since,
        limit=max(1, min(limit, 500)), offset=max(0, offset))


def do_news_candidates_ingest(body: dict, frm: str):
    """POST /news-candidates — candidate ingest door (OPS-2616).

    Primary-source producers on hosts that can't reach the served
    checkout's gitignored data/news_candidates.jsonl (SET newswire via
    tony-dell playwright, future BOI/EDGAR legs) push records here; they
    land in the same pool GET /news-candidates reads, cid-deduped
    against both this door and direct-file rows. Body:
    {records: [{title, market?, feed?, tags_hint?, ticker_hint?,
                source?, pub?, url?, fetched_at?}, ...]}
    (a bare single-record body with `title` is also accepted)."""
    nes = _news_store()
    recs = body.get("records")
    if recs is None and str(body.get("title") or "").strip():
        recs = [body]
    if not isinstance(recs, list):
        raise ValueError("records must be a list of candidate objects")
    if len(recs) > 500:
        raise ValueError("too many records (max 500 per POST)")
    res = nes.ingest(recs)
    res["from"] = frm
    return (f"ingested {res['ingested']} news candidates "
            f"({res['skipped']} dupes, {res['invalid']} invalid)", res)


def do_news_event(body: dict, frm: str):
    """POST /news-event — promote/dismiss a news candidate (OPS-2607).

    {op: promote|dismiss, cid, market?, direction?, baskets?,
     dir_map?, date?, event_type?, headline?, note?, source?,
     sector_tags?, card?}
    direction defaults to 'neutral' (unscored placeholder); baskets
    default to the candidate's ticker_hint — both meant to be
    human-confirmed by the caller. The catalog append is queued for the
    post-lock commit worker; body.card (default the lane hub card)
    gets an audit comms entry, best-effort."""
    nes = _news_store()
    op = str(body.get("op") or "promote").strip().lower()
    cid = str(body.get("cid") or "").strip()
    if not cid:
        raise ValueError("cid required")
    if op == "dismiss":
        nes.dismiss(cid)
        return f"dismissed news candidate {cid}", {}
    if op != "promote":
        raise ValueError("op must be promote|dismiss")
    kw = {}
    for bkey in ("market", "direction", "date", "event_type", "note",
                 "headline", "source"):
        v = str(body.get(bkey) or "").strip()
        if v:
            kw[bkey] = v
    for bkey, key in (("baskets", "baskets"),
                      ("sector_tags", "sector_tags")):
        v = body.get(bkey)
        if v is None:
            continue
        if isinstance(v, list):
            kw[key] = [str(x).strip() for x in v if str(x).strip()]
        else:
            kw[key] = [x.strip() for x in str(v).split(",")
                       if x.strip()]
    dm = body.get("dir_map")
    if dm is not None:
        if not isinstance(dm, dict):
            raise ValueError("dir_map must be an object")
        kw["dir_map"] = dm
    row, cpath = nes.promote(cid, **kw)
    _queue_commit(cpath, f"board-api news-event promote {cid}")
    audit = str(body.get("card")
                or getattr(nes, "AUDIT_CARD", "")).strip()
    if audit:
        try:
            ap = card_path(audit)
            acard = load(ap)
            comms_add(
                acard, frm,
                f"news-event promote {cid} -> {row['id']} "
                f"({row['date']}, {row['direction']}, "
                f"baskets={','.join(row['baskets']) or '-'}) by {frm}")
            acard["updated"] = now()
            save(ap, acard, extra=[cpath])
        except Exception as e:
            sys.stderr.write(f"news-event audit comms failed: {e}\n")
    return (f"promoted {cid} -> {row['id']} "
            f"(date={row['date']} dir={row['direction']} "
            f"baskets={row['baskets']})",
            {"catalog_id": row["id"], "baskets": row["baskets"],
             "direction": row["direction"]})


def _recommended_suggestion(opts) -> str:
    """The option the emitter marked as recommended, as a `suggested`
    value that validates against options[] — or '' when zero/multiple
    options carry the mark (ambiguous: don't guess, the optimize gate
    keeps nudging for an explicit suggested).

    Marks: a dict option's `recommended: true` (explicit), or the ★
    convention merge-sweep/answer-sweep already use in the option's
    id/label. Returns the 'id — label' composite for dicts (the same
    shape those emitters pass as suggested), the string verbatim for
    string options."""
    marked = []
    for o in opts or []:
        if isinstance(o, str):
            if "★" in o:
                marked.append(o)
            continue
        if not isinstance(o, dict):
            continue
        oid = str(o.get("id") or "")
        lbl = str(o.get("label") or "")
        if o.get("recommended") or "★" in oid + lbl:
            marked.append(f"{oid} — {lbl}" if oid and lbl
                          else (lbl or oid))
    return marked[0] if len(marked) == 1 else ""


def do_request(card: dict, body: dict) -> str:
    ask = str(body.get("ask") or "").strip()
    if not ask:
        raise ValueError("ask required")
    frm = actor(body)
    to = str(body.get("to") or "tony").strip()
    if to not in ACTORS:
        raise ValueError(f"to must be one of {sorted(ACTORS)}")
    rid = str(body.get("request_id") or "").strip() or slugify(ask)
    reqs = _ensure_reqs(card)
    if any(r.get("id") == rid for r in _reqs(card)):
        raise ValueError(f"duplicate request id {rid}")
    req = {"id": rid, "ask": ask, "status": "open",
           "at": now(), "from": frm}
    if to != "tony":
        req["to"] = to  # absent = tony
    opts = body.get("options")
    if not opts and to == "tony":
        # never emit a buttonless tony-facing request — it renders as an
        # open ask with no way to answer (2026-10-15 complaint). A
        # generic gate is better than a dead card; emitters that know
        # the real choices should pass them explicitly.
        opts = ["proceed", "hold"]
    if opts:
        # dict options may declare the answer's consequence
        # ({id,label,action}) — answer-sweep executes it verbatim.
        # Validate the contract at the door: a bad action would
        # dead-letter the answer silently (KNB-0180).
        for o in opts:
            if isinstance(o, str):
                continue
            if not isinstance(o, dict) or not any(
                    str(o.get(k) or "").strip()
                    for k in ("id", "label", "v", "d")):
                raise ValueError(
                    "options dicts need id/label/v/d")
            act = str(o.get("action") or "").strip().lower()
            if act and act not in OPTION_ACTIONS:
                raise ValueError(
                    f"option action must be one of "
                    f"{sorted(OPTION_ACTIONS)} (got {act!r})")
        req["options"] = opts
    sug = str(body.get("suggested") or "").strip()
    if not sug:
        # producer default (ssot-card-schema-producer-fields): an
        # option marked recommended — ★ in its label or
        # recommended:true — IS the recorded recommendation; derive
        # suggested instead of making the raiser repeat it. Requests
        # with no marked option stay suggested-less on purpose: the
        # ssot-optimize warning is the nudge to record one.
        sug = _recommended_suggestion(req.get("options"))
    if sug:
        valid = set()
        for o in req.get("options") or []:
            if isinstance(o, str):
                valid.add(o)
            else:
                valid.update(str(o.get(k) or "") for k in ("id", "label"))
                valid.add(f"{o.get('id')} — {o.get('label', '')}")
        if not valid:
            raise ValueError("suggested requires options")
        if sug not in valid:
            raise ValueError("suggested must match one of the options")
        req["suggested"] = sug
    reqs.append(req)
    comms_add(card, frm, f"raised request {rid}: {ask[:120]}")
    return f"request {rid} raised"


# --- coverage-aware create-time dedupe (card
# ops-priority-door-and-dedupe FIX 2) ----------------------------------
# Advisory only: a new card whose id/title/spec shares rare tokens with
# a live card, or hits an already-covered event-taxonomy class, gets a
# 'possible duplicate/overlap' comm. Surface, never gate — false
# positives exist and a blocked create is worse than a noisy comm
# (the OPS-2704 collision: auto-filed event-study cards 17-19 overlapped
# in-flight scope because nobody checked the taxonomy/coverage first).

_DEDUPE_TOKEN_RE = re.compile(r"[a-z0-9]+")
# Methodological/ops boilerplate that would make every same-domain card
# "overlap". Compared against raw AND stemmed tokens.
_DEDUPE_STOP = frozenset("""
a an the and or of to in on at for with without within by from as is are
was were be been being it its this that these those there here what which
who whom whose when where why how all any both each few more most other
some such no nor not only own same so than too very can will just should
now new per via vs th us uk eu global multi class classes event events
study studies card cards kanban board api ops devin ada chaba tony report
reports data test tests done make makes made get gets got take takes see
seem seems seen know known think want needs needed use used using find
found give given work works worked working run runs running check checks
checked checking add added adding fix fixes fixed fixing update updates
updated updating create created creating delete deletes deleted file files
filing filed open opens opened opening close closes closed closing start
starts started starting stop stops stopped stopping keep keeps kept keeping
put puts set sets setting let lets time times day days year years may
might must shall could would also into over under again once about above
below up down out off then thai thailand set index market markets pipeline
phase part step first second third fourth next last current existing
proposed propose proposal summary overview details detail note notes status
column title brief spec action type lane executor model tags tag priority
ref claim comms requests response answer options option sector sectors
announcement announcements program programs project projects car battery
cumulative abnormal return returns explore whether episode episodes
thing things review doing backlog lab
""".split())

# live-card corpus cache: path -> (sig, column, status, cid, tokens).
# sig = (mtime_ns, size) so repeat creates only re-scan changed cards.
_DEDUPE_CACHE = {"files": {}}
_DEDUPE_DF_MAX = 15      # token in >15 cards is too common to signal
_DEDUPE_SINGLE_DF = 4    # a lone shared token must be rare (df<=4) —
                         # catches single-keyword scope overlaps like
                         # 'boi' -> lab-corporate-political-events
_DEDUPE_MAX_REFS = 8


def _dedupe_stem(t: str) -> str:
    """Crude de-pluralizer — both sides of a match pass through it, so
    'elections'/'election', 'protests'/'protest', 'launches'/'launch'
    land on the same stem."""
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 4 and t.endswith(
            ("ches", "shes", "sses", "xes", "zes")):
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def _dedupe_tokens(text: str) -> frozenset:
    out = set()
    for t in _DEDUPE_TOKEN_RE.findall(text.lower()):
        if len(t) < 3 or t in _DEDUPE_STOP:
            continue
        s = _dedupe_stem(t)
        if len(s) >= 3 and s not in _DEDUPE_STOP:
            out.add(s)
    return frozenset(out)


def _dedupe_scalar(text: str, key: str) -> str:
    """Top-level `key:` scalar incl. indented continuation lines (yaml
    folded style). save()-written cards keep top-level keys at column 0,
    so a line scan beats yaml.load of ~1000 cards per create."""
    m = re.search(rf"(?m)^{re.escape(key)}:[ \t]*(.*)$", text)
    if not m:
        return ""
    parts = [m.group(1)]
    for ln in text[m.end():].split("\n")[1:]:
        if ln.strip() and ln[0] not in " \t":
            break
        parts.append(ln.strip())
    return " ".join(p for p in parts if p)


def _dedupe_tags(text: str) -> str:
    """tags: block — PyYAML writes indentless `- item` sequences at
    column 0, which _dedupe_scalar's continuation rule can't see."""
    m = re.search(r"(?m)^tags:[ \t]*\n((?:-[ \t]*[^\n]*(?:\n|$))+)", text)
    if m:
        return " ".join(re.findall(r"(?m)^-[ \t]*([^\n]+)", m.group(1)))
    return _dedupe_scalar(text, "tags")


def _dedupe_action_status(text: str) -> str:
    """action.status inside the indented action: block; '' for scalar
    or absent actions (marker cards)."""
    m = re.search(r"(?m)^action:[ \t]*\n"
                  r"((?:[ \t]+\S[^\n]*\n|[ \t]*\n)+)", text)
    if not m:
        return ""
    sm = re.search(r"(?m)^[ \t]+status:[ \t]*['\"]?([A-Za-z_]+)",
                   m.group(1))
    return sm.group(1) if sm else ""


def _dedupe_corpus() -> dict:
    """path -> (column, status, cid, tokens) for every card file,
    signature-cached. df is rebuilt per call — ~40k increments, cheap."""
    files = {}
    for p in CARD_DIR.glob("*.yml"):
        try:
            st = p.stat()
        except OSError:
            continue
        sig = (st.st_mtime_ns, st.st_size)
        ent = _DEDUPE_CACHE["files"].get(str(p))
        if ent and ent[0] == sig:
            files[str(p)] = ent
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hay = " ".join(x for x in (
            _dedupe_scalar(text, "id"),
            _dedupe_scalar(text, "title"),
            _dedupe_scalar(text, "brief"),
            _dedupe_tags(text)) if x)
        ent = (sig, _dedupe_scalar(text, "column"),
               _dedupe_action_status(text), p.stem,
               _dedupe_tokens(hay))
        files[str(p)] = ent
    _DEDUPE_CACHE["files"] = files
    return files


_TAX_CACHE = {"mtime": 0.0, "rows": []}


def _dedupe_taxonomy_rows() -> list:
    """Event-class rows that already have coverage — status past
    'untested' or an owning card in `cards:`. Untested+unowned classes
    are the intended next step, not duplicates. Cached on the file's
    mtime (same pattern as valid_lanes)."""
    try:
        mtime = EVENT_TAXONOMY_FILE.stat().st_mtime
    except OSError:
        return []
    if _TAX_CACHE["mtime"] == mtime:
        return _TAX_CACHE["rows"]
    rows = []
    try:
        doc = yaml.safe_load(EVENT_TAXONOMY_FILE.read_text()) or {}
    except Exception:
        doc = {}
    for row in doc.get("classes") or []:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("class") or "").strip()
        if not slug:
            continue
        status = str(row.get("status") or "")
        owned = [str(c) for c in (row.get("cards") or [])]
        if status == "untested" and not owned:
            continue
        stok = _dedupe_tokens(slug.replace("_", " "))
        kw = stok | _dedupe_tokens(str(row.get("label") or ""))
        rows.append((slug, status, str(row.get("verdict") or "n/a"),
                     owned, stok, kw))
    _TAX_CACHE["mtime"] = mtime
    _TAX_CACHE["rows"] = rows
    return rows


def _coverage_overlap_notes(card: dict) -> list:
    """Advisory duplicate/overlap refs for a just-built /card create.
    Two signals: (1) event-taxonomy classes that are cataloged/studied/
    verdict or already have owning cards, (2) live cards (column !=
    done) sharing >=2 rare tokens or an id-prefix overlap. Returns
    comms-ready strings; [] on any internal error (fail-open — the
    check must never break a create)."""
    try:
        cid = str(card.get("id") or "")
        hay = " ".join(str(card.get(k) or "")
                       for k in ("id", "title", "brief")) \
            + " " + str(card.get("spec") or "")[:6000] \
            + " " + " ".join(str(t) for t in (card.get("tags") or []))
        nt = _dedupe_tokens(hay)
        if not nt:
            return []

        notes = []
        # signal 1 — taxonomy classes with existing coverage
        slug_df = {}
        for _s, _st, _v, _o, stok, _kw in _dedupe_taxonomy_rows():
            for t in stok:
                slug_df[t] = slug_df.get(t, 0) + 1
        for slug, status, verdict, owned, stok, kw in \
                _dedupe_taxonomy_rows():
            shared = nt & kw
            sshared = nt & stok
            if len(shared) >= 2 or any(
                    slug_df.get(t, 99) <= 3 for t in sshared):
                cov = f"{status}/{verdict}"
                if owned:
                    cov += " owned by " + ", ".join(owned[:3]) \
                        + (f" +{len(owned) - 3}" if len(owned) > 3
                           else "")
                notes.append(f"event class '{slug}' ({cov})")

        # signal 2 — live cards sharing rare tokens / id prefixes
        files = _dedupe_corpus()
        df = {}
        for _p, rec in files.items():
            for t in rec[4]:
                df[t] = df.get(t, 0) + 1
        hits = []
        for _p, rec in files.items():
            _sig, col, status, ocid, toks = rec
            if col == "done" or ocid == cid:
                continue
            shared = {t for t in (nt & toks)
                      if df.get(t, 0) <= _DEDUPE_DF_MAX}
            rare = sum(1 for t in shared
                       if df.get(t, 0) <= _DEDUPE_SINGLE_DF)
            if len(shared) >= 2 or (
                    len(shared) == 1 and rare):
                hits.append((-rare, -len(shared), ocid, col or "?",
                             status or "idle", shared))
            elif len(cid) >= 12 and len(ocid) >= 12 and (
                    cid in ocid or ocid in cid):
                hits.append((0, 0, ocid, col or "?",
                             status or "idle", set()))
        hits.sort(key=lambda h: (h[0], h[1], h[2]))
        for _r, _l, ocid, col, status, shared in hits[:_DEDUPE_MAX_REFS]:
            tag = f"{col}/{status}"
            if shared:
                tag += " shares " + ", ".join(sorted(shared)[:6])
            notes.append(f"live card '{ocid}' ({tag})")
        return notes[:8]
    except Exception:
        return []


def do_create(body: dict, frm: str) -> dict:
    """Create a new card — the capture end of the request lifecycle
    (card request-lifecycle) and, with the spawn fields, the card half of
    the report→session loop (report-session-loop §1a). Voice/Ada and
    local automation can drop a bare ask onto the board without a repo
    checkout. Fails closed on a duplicate id unless on_exists:'queue',
    which re-arms the existing card — a second click on a report page's
    spawn button re-queues instead of duplicating."""
    title = str(body.get("title") or "").strip()
    if not title:
        raise ValueError("title required")
    cid = str(body.get("id") or "").strip() or slugify(title)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", cid):
        raise ValueError("id must match [a-z0-9-] (got " + cid + ")")
    col = str(body.get("column") or "backlog").strip()
    if col not in COLUMNS:
        raise ValueError(f"column must be one of {sorted(COLUMNS)}")
    report = str(body.get("report") or "").strip()
    if report and not re.fullmatch(REPORT_SLUG_RE, report):
        raise ValueError("report must match ^[a-z0-9-]{1,80}")
    act = body.get("action")
    if act is not None:
        if not isinstance(act, dict):
            raise ValueError("action must be an object")
        if str(act.get("type") or "") not in ACTION_TYPES:
            raise ValueError(
                f"action.type must be one of {sorted(ACTION_TYPES)}")
        repo = str(act.get("repo") or "").strip()
        if repo and repo not in dr.repos():
            raise ValueError(
                f"action.repo {repo!r} is not in the dispatch whitelist")
        # executor contract (opencode-explicit-executor-routing) —
        # the declared executor is first-class: bad values are refused
        # here so a misspelled executor never routes silently.
        ex = str(act.get("executor") or "").strip()
        if ex and ex not in dr.EXECUTORS:
            raise ValueError(
                f"action.executor must be one of {sorted(dr.EXECUTORS)}")
        # lane is a first-class routing knob too (executor=opencode +
        # lane=free_lane -> ops-readonly via LANE_PROFILES). Whitelist it
        # or the write door silently drops the declaration — the first
        # OPS-1021 claims failed closed on exactly that (2026-10-30).
        ln = str(act.get("lane") or "").strip()
        if ln and ln not in valid_lanes():
            raise ValueError(
                f"action.lane must be one of {sorted(valid_lanes())}")
        for pk in ("agent_profile", "profile"):
            pv = str(act.get(pk) or "").strip()
            if pv and not dr.PROFILE_ID_RE.match(pv):
                raise ValueError(
                    f"action.{pk} must be a profile id "
                    "([a-z0-9][a-z0-9-], max 61)")
        if "lane_envelope" in act and not isinstance(act["lane_envelope"], dict):
            raise ValueError("action.lane_envelope must be an object")
        _sync_lane_envelope_artifact(act)
        oc_err = _unstaged_opencode_error(act)
        if oc_err:
            raise ValueError(oc_err)
        key_alias = str(act.get("llm_key_alias") or "").strip().lower()
        if key_alias and key_alias not in LLM_KEY_ALIASES:
            raise ValueError(
                f"action.llm_key_alias must be one of "
                f"{sorted(LLM_KEY_ALIASES)}")
        th = str(act.get("target_host") or "").strip()
        if th and not dr.HOST_ID_RE.match(th):
            raise ValueError(
                "action.target_host must be a host id "
                "([a-z0-9][a-z0-9.-], max 63)")
        # subject_host is the diagnosis subject, NOT an execution pin —
        # remote-read profiles need it without pinning the claim
        # (OPS-1021 third defer storm: every host read target_host=con01
        # as 'run on con01' and deferred, 2026-11-02)
        sh = str(act.get("subject_host") or "").strip()
        if sh and not dr.HOST_ID_RE.match(sh):
            raise ValueError(
                "action.subject_host must be a host id "
                "([a-z0-9][a-z0-9.-], max 63)")
        ap = str(act.get("artifact") or "").strip()
        if ap and (ap.startswith("/") or ".." in ap.split("/")
                   or len(ap) > 200):
            raise ValueError(
                "action.artifact must be a safe repo-relative path")
        # per-card artifact contract (KNB-3778): extra required fields
        # for profiles with artifact.per_card_contract — validated
        # here, shape re-checked at envelope build (narrowing only)
        if act.get("artifact_contract") is not None:
            _ac, aerr = dr.validate_artifact_contract(
                act.get("artifact_contract"))
            if aerr:
                raise ValueError(aerr)
            act["artifact_contract"] = _ac
        # kk_mac_local executor contract (kk-mac-jev-adapter-integration):
        # the bounded task class is part of the contract — a card must
        # declare one of the admitted classes; other executors need
        # an explicit typed profile envelope.
        tc = str(act.get("task_class") or "").strip()
        if tc and ex == "opencode":
            envelope = act.get("lane_envelope")
            profile = str(act.get("agent_profile") or act.get("profile") or "")
            remote_diagnosis = (
                tc == "diagnosis"
                and profile == "ops-remote-read"
                and isinstance(envelope, dict)
                and envelope.get("task_class") == tc
                and envelope.get("profile") == profile
                and envelope.get("stage") == "S3"
                # staged-lane pool (KNB-2727): the executor host may be
                # any pool member, but envelope + action pin must name
                # the same one
                and dr.canon_host(envelope.get("target_host"))
                    == dr.canon_host(th)
                and dr.canon_host(th) in dr.staged_lane_hosts()
                and envelope.get("unattended") is True
                and bool(sh)
                and sh != th
                and envelope.get("subject_host") == sh
                and isinstance(envelope.get("mcp_allowlist"), list)
                and "mcp_debug" in envelope["mcp_allowlist"]
            )
            # S4 write door (KNB-3805): an artifact_write task_class is
            # admitted only with a fully matching rollback-carrying
            # artifact-write envelope at stage S4/S5, pool-pinned — the
            # runner re-checks every field against the profile and the
            # host's lane stage at claim + start, this door keeps
            # malformed write contracts off the board.
            s4_write = (
                tc == "artifact_write"
                and profile == "artifact-write"
                and isinstance(envelope, dict)
                and envelope.get("task_class") == tc
                and envelope.get("profile") == profile
                and str(envelope.get("stage") or "") in ("S4", "S5")
                and dr.canon_host(envelope.get("target_host"))
                    in dr.staged_lane_hosts()
                and str((envelope.get("rollback") or {})
                        .get("kind") or "") not in ("", "none")
                and envelope.get("unattended") is True
            )
            # S5 branch-code door (OPS-3855; unattended flip 2027-01-01
            # per Tony directive after the OPS-3865 pilot): branch_code
            # is admitted as a fully matching envelope — stage S5,
            # pool-pinned, branch-code profile, strong-verifier rollback
            # floor, independent_devin verifier. Supervised OR unattended
            # both queue now; either way the merge is held for
            # independent attestation, never self-merged. The runner
            # re-checks every field against the profile and the host's
            # lane stage at claim + start.
            s5_branch = (
                tc == "branch_code"
                and profile == "branch-code"
                and isinstance(envelope, dict)
                and envelope.get("task_class") == tc
                and envelope.get("profile") == profile
                and str(envelope.get("stage") or "") == "S5"
                and dr.canon_host(envelope.get("target_host"))
                    in dr.staged_lane_hosts()
                and str((envelope.get("rollback") or {})
                        .get("kind") or "") in ("worktree-drop", "git-revert")
                and isinstance(envelope.get("unattended"), bool)
                and str((envelope.get("verifier") or {})
                        .get("type") or "") == "independent_devin"
            )
            if (not isinstance(envelope, dict)
                    or envelope.get("task_class") != tc
                    or (tc not in ("read_only", "report")
                        and not remote_diagnosis and not s4_write
                        and not s5_branch)):
                raise ValueError(
                    "executor=opencode requires a read_only/report task_class "
                    "matching lane_envelope, an S3 ops-remote-read "
                    "diagnosis envelope, an S4 artifact-write "
                    "rollback-carrying envelope, or an S5 branch-code "
                    "envelope (merge held for independent review)")
        elif tc and ex != "kk_mac_local":
            # A bare task_class (no executor pin) is the auto-route
            # hint (kk-mac-auto-lane-classifier + the claude
            # auto-route): queue-time classification pins
            # executor=kk_mac_local for admitted kk classes or
            # executor=claude for admitted claude classes. A declared
            # executor=claude may carry an admitted claude class as
            # provenance; any other pairing fails closed.
            if ex == "claude":
                if tc not in dr.CLAUDE_TASK_CLASSES:
                    raise ValueError(
                        "executor=claude task_class must be in "
                        f"{sorted(dr.CLAUDE_TASK_CLASSES)}")
            elif ex == "hermes":
                if tc not in dr.HERMES_TASK_CLASSES:
                    raise ValueError(
                        "executor=hermes task_class must be in "
                        f"{sorted(dr.HERMES_TASK_CLASSES)}")
            elif ex or tc not in (dr.KK_MAC_TASK_CLASSES
                                  | dr.CLAUDE_TASK_CLASSES):
                raise ValueError(
                    "action.task_class is only valid with "
                    "executor=kk_mac_local/claude/hermes or, without an "
                    "executor, an admitted class in "
                    f"{sorted(dr.KK_MAC_TASK_CLASSES | dr.CLAUDE_TASK_CLASSES)}")
        if "hermes_seed_file" in act and act.get("hermes_seed_file") is not None:
            hsf = act.get("hermes_seed_file")
            if (not isinstance(hsf, str) or len(hsf) > 200
                    or hsf.startswith("/") or ".." in hsf.split("/")
                    or not hsf.startswith("evals/hermes-lesson-polish/")):
                raise ValueError(
                    "action.hermes_seed_file must be a safe repo-relative path "
                    "under evals/hermes-lesson-polish/ (<=200 chars)")
        if "hermes_max_lessons" in act and act.get("hermes_max_lessons") is not None:
            hml = act.get("hermes_max_lessons")
            if (not isinstance(hml, int) or isinstance(hml, bool)
                    or not (1 <= hml <= 20)):
                raise ValueError(
                    "action.hermes_max_lessons must be an int between 1 and 20")
        if ex == "kk_mac_local" and tc not in dr.KK_MAC_TASK_CLASSES:
            raise ValueError(
                "executor=kk_mac_local requires action.task_class in "
                f"{sorted(dr.KK_MAC_TASK_CLASSES)}")
        if ex == "kk_mac_local" and ap:
            if not any(ap.lstrip("/").startswith(r)
                       for r in dr.KK_MAC_ARTIFACT_ROOTS):
                raise ValueError(
                    "kk_mac_local artifact must live under "
                    + "/".join(r.rstrip("/") for r in
                               dr.KK_MAC_ARTIFACT_ROOTS))
        pr = str(act.get("prompt") or "")
        if len(pr) > 6000:
            raise ValueError("action.prompt exceeds the 6000-char "
                             "read-only lane limit")
        xp = act.get("expect")
        if xp is not None:
            if not isinstance(xp, dict):
                raise ValueError("action.expect must be an object")
            for k in ("required_keys", "facts"):
                v = xp.get(k)
                if v is not None and (not isinstance(v, list)
                                      or len(v) > 20
                                      or any(not isinstance(s, str)
                                             or len(s) > 200
                                             for s in v)):
                    raise ValueError(
                        f"action.expect.{k} must be a list of <=20 "
                        "short strings")
            enums = xp.get("enums")
            if enums is not None and (
                    not isinstance(enums, dict) or len(enums) > 20
                    or any(not isinstance(v, list) or len(v) > 20
                           for v in enums.values())):
                raise ValueError(
                    "action.expect.enums must be an object of small "
                    "lists")
        # verify_* is the held-out verifier contract (opencode profile
        # verify.py fixtures read it live off the card). Validate shapes
        # at the door so a malformed contract fails here, not silently
        # at verify time — card doc-draft-verifier-semantic-gap.
        for vk in ("verify_contains", "verify_sections"):
            vv = act.get(vk)
            if vv is not None and not (
                    isinstance(vv, str)
                    or (isinstance(vv, list) and len(vv) <= 20
                        and all(isinstance(s, str) and len(s) <= 300
                                for s in vv))):
                raise ValueError(
                    f"action.{vk} must be a string or a list of <=20 "
                    "strings (<=300 chars each)")
        vrx = act.get("verify_regex")
        if vrx is not None:
            pats = [vrx] if isinstance(vrx, str) else vrx
            if not (isinstance(pats, list) and len(pats) <= 20
                    and all(isinstance(s, str) and len(s) <= 300
                            for s in pats)):
                raise ValueError(
                    "action.verify_regex must be a string or a list of "
                    "<=20 regex strings (<=300 chars each)")
            for p in pats:
                try:
                    re.compile(p)
                except re.error as e:
                    raise ValueError(
                        "action.verify_regex pattern does not compile: "
                        f"{p!r} ({e})")
        vmt = act.get("verify_min_terms")
        if vmt is not None:
            if isinstance(vmt, dict):
                terms = vmt.get("terms")
                at_least = vmt.get("at_least")
                if not (isinstance(terms, list) and terms
                        and len(terms) <= 50
                        and all(isinstance(s, str) and s.strip()
                                and len(s) <= 200 for s in terms)):
                    raise ValueError(
                        "action.verify_min_terms.terms must be a "
                        "non-empty list of <=50 strings (<=200 chars)")
                if at_least is not None and not (
                        isinstance(at_least, int)
                        and not isinstance(at_least, bool)
                        and 1 <= at_least <= len(terms)):
                    raise ValueError(
                        "action.verify_min_terms.at_least must be an "
                        "int between 1 and len(terms)")
            elif isinstance(vmt, list):
                if not (vmt and len(vmt) <= 50
                        and all(isinstance(s, str) and s.strip()
                                and len(s) <= 200 for s in vmt)):
                    raise ValueError(
                        "action.verify_min_terms must be a non-empty "
                        "list of <=50 strings (<=200 chars) or "
                        "{terms, at_least}")
            else:
                raise ValueError(
                    "action.verify_min_terms must be a list of terms "
                    "or {terms: [...], at_least: N}")
    on_exists = str(body.get("on_exists") or "error").strip()
    if on_exists not in ("error", "queue"):
        raise ValueError("on_exists must be error|queue")
    pri = str(body.get("priority") or "").strip()
    if pri and pri not in PRIORITIES:
        raise ValueError(f"priority must be one of {sorted(PRIORITIES)}")
    tags = body.get("tags")
    if tags is not None and not isinstance(tags, list):
        raise ValueError("tags must be a list")

    p = CARD_DIR / f"{cid}.yml"
    if p.exists():
        if on_exists == "error":
            raise ValueError(f"card {cid} already exists")
        card = load(p)
        a = _ensure_act(card)
        st = a.get("status", "idle")
        queued_human = st == "queued" and bool(queue_wait_reason(card))
        if st in ("queued", "running") and not queued_human:
            return {"message": f"card {cid} already active ({st})",
                    "id": cid, "status": st}
        # A re-queue may carry a freshly approved executor envelope. Preserve
        # board-owned lifecycle fields, but update only caller-owned action
        # fields after the same validation used for new cards.
        if act is not None:
            for key in ACTION_KEYS:
                if key in act:
                    a[key] = act[key]
            if "lane" in act:
                # a caller-declared lane is explicit routing — drop the
                # classifier provenance or the next queue re-classifies
                # over it (lane_source semantics: _apply_classify_at_queue)
                a.pop("lane_source", None)
            if "executor" in act:
                # same for executor_source: a caller-declared executor
                # is the contract — classifier auto-route provenance
                # must not survive onto a fresh pin
                a.pop("executor_source", None)
            if ("lane" in act or "executor" in act) \
                    and "lane_envelope" not in act:
                # OPS-2612: a re-spawn routing edit invalidates a stale
                # classifier envelope the same way /card-set does —
                # unless the caller supplies a fresh one (author
                # contract, kept).
                _drop_stale_lane_envelope(a)
        a.setdefault("type", "dispatch")
        human = (queue_wait_reason(card) if st == "queued"
                 else human_wait_reason(card))
        if human:
            # A manual/human card is never re-armed for dispatch — keep the
            # lifecycle honest (done stays done) and flag it for triage.
            if a.get("status") not in ("done",):
                a["status"] = "idle"
            if card.get("column") != "done":
                card["awaiting_action"] = True
            comms_add(card, frm, f"re-spawn skipped — {human}")
            comms_add(card, "chaba", human)
            card["updated"] = now()
            save(p, card)
            return {"message": f"card {cid} not queued — {human}",
                    "id": cid, "status": a.get("status") or "idle"}
        _sync_lane_envelope_artifact(a)
        oc_err = _unstaged_opencode_error(a)
        if oc_err:
            raise ValueError(oc_err)
        a["status"] = "queued"
        dr.stamp_queued(a)
        a.pop("runner", None)   # same re-arm semantics as /action do=queue
        a.pop("task_id", None)
        # delivered-cycle reset, same as do=queue: a verified card's
        # attempts/stamp belong to the run that already landed — a stale
        # verified surviving into the new dispatch reads to merge-sweep
        # as a regressed delivered card (verified+running -> close
        # decision instead of the merge lane)
        if a.get("verified") is True:
            a["attempts"] = 0
        a.pop("verified", None)
        a.pop("merge_pending", None)  # delivered-cycle reset, same rule
        a.pop("independent_review_pending", None)
        _ensure_claim(card).pop("session", None)
        cmsg = _apply_classify_at_queue(card, a)
        if card.get("column") in ("done", "review"):
            card["column"] = "backlog"
        comms_add(card, frm, "re-spawned from report page")
        card["updated"] = now()
        warn = queue_starve_warn(card)
        uncl = queue_unclaimable_warn(card)
        if uncl:
            comms_add(card, "chaba", uncl)
            card["awaiting_action"] = True
        if warn:
            comms_add(card, "chaba", warn)
        save(p, card)
        warn_all = " ".join(x for x in (warn, uncl) if x)
        return {"message": (f"card {cid} " + (cmsg or "re-queued")
                            + (f" ({warn_all})" if warn_all else "")),
                "id": cid, "status": a.get("status") or "queued"}

    card = {"id": cid, "title": title[:160], "column": col,
            "updated": now()}
    brief = str(body.get("brief") or "").strip()
    if brief:
        card["brief"] = brief[:600]
    if pri:
        card["priority"] = pri
    if report:
        card["report"] = report
    for key in ("program", "blocked_by", "review_kind"):
        v = str(body.get(key) or "").strip()
        if v:
            card[key] = v[:120]
    # auto_done_when is a LIST of bounded check exprs (kanban-act
    # vocabulary) — accept a list or a single scalar string (normalized
    # to a one-element list; a bare string used to land verbatim and
    # kanban-act would iterate its characters). Same contract
    # /card-set enforces for updates.
    adw = body.get("auto_done_when")
    if adw is not None:
        if isinstance(adw, str):
            adw = [adw]
        if not isinstance(adw, list) or not all(
                isinstance(x, str) for x in adw):
            raise ValueError(
                "auto_done_when must be a string or list of strings")
        exprs = [x.strip() for x in adw if x.strip()]
        if len(exprs) > 10 or any(len(x) > 160 for x in exprs):
            raise ValueError(
                "auto_done_when: <=10 exprs of <=160 chars each")
        if exprs:
            card["auto_done_when"] = exprs
    # autonomy tier (t1|t2|t3) — the kanban-act auto-close gate reads
    # it; absent = t1 suggest-only. Producers filing self-closing
    # alert cards stamp t2 explicitly (card
    # kanban-review-heap-auto-triage).
    aut = str(body.get("autonomy") or "").strip().lower()
    if aut:
        if aut not in ("t1", "t2", "t3"):
            raise ValueError("autonomy must be t1|t2|t3")
        card["autonomy"] = aut
    if body.get("spec_verified") is not None:
        # freshness stamp at create time — same contract /card-set
        # enforces on existing cards (card-schema spec_verified lint)
        nsv = _spec_verified_value(body.get("spec_verified"))
        if nsv:
            card["spec_verified"] = nsv
    if body.get("ansible") is not None:
        # OPS-3150 ansible-first disposition at create time — same
        # contract /card-set enforces (card_schema gate reads it)
        nav = _ansible_value(body.get("ansible"))
        if nav:
            card["ansible"] = nav
    if col == "review" and not card.get("auto_done_when"):
        # close-out contract parity with do_move/do_finish — a review
        # card declaring neither auto_done_when nor review_kind trips
        # the ssot-optimize gate on every commit
        # (ssot-card-schema-producer-fields). auto_done_when alone
        # already satisfies the gate — don't stamp a kind over it.
        card.setdefault("review_kind", "verify")
    if tags:
        card["tags"] = [str(t)[:40] for t in tags][:20]
    spec = str(body.get("spec") or "").strip()
    if not spec and report:
        spec = REPORT_SPAWN_TEMPLATE.format(slug=report, title=title)
    if spec:
        card["spec"] = spec[:12000]
    verify = body.get("verify")
    if verify is not None:
        # verify: contract (OPS-1893): prose scalars pass through to the
        # release-lifecycle gate unchanged; the structured block
        # ({checks:[{id,check}], deploy_hosts}) is shape-validated here so
        # a malformed contract fails at the door, not silently at
        # verify-closeout time. Normalized form is stored.
        vblk, verrs = vc.validate_verify(verify)
        if verrs:
            raise ValueError("verify: " + "; ".join(verrs))
        if vblk is not None:
            card["verify"] = vblk
        elif isinstance(verify, str) and verify.strip():
            card["verify"] = verify.strip()[:2000]
    if act is not None:
        card["action"] = {k: act[k] for k in ACTION_KEYS if k in act}
        card["action"]["type"] = str(card["action"]["type"])
        if "repo" in card["action"]:
            card["action"]["repo"] = repo
        if "labels" in card["action"]:
            labels = card["action"]["labels"]
            if not isinstance(labels, list):
                raise ValueError("action.labels must be a list")
            card["action"]["labels"] = [str(x)[:40] for x in labels][:10]
        if "model" in card["action"]:
            model = str(card["action"]["model"]).strip()
            if not dr.MODEL_ID_RE.match(model):
                raise ValueError("action.model must be a model id "
                                 "([a-zA-Z0-9._/-], max 80)")
            card["action"]["model"] = model
        # KNB-3575: advisory touched-paths snapshot for queue collision
        # hints — heuristic, stored at the door, never gates anything
        tp = extract_touched_paths(title, brief, spec)
        if tp:
            card["action"]["touched_paths"] = tp
    dep = body.get("deploy")
    if dep is not None:
        # deploy-preflight contract (OPS-1116): the write door used to
        # drop deploy: silently — first live rehearsal hand-edited YAML.
        # Shape-validate here; deploy-preflight still owns the target
        # registry check (unknown targets stamp deploy.status=error).
        if not isinstance(dep, dict):
            raise ValueError("deploy must be an object")
        tgt = str(dep.get("target") or "").strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", tgt):
            raise ValueError(
                "deploy.target must be a registry key ([a-z0-9-], "
                "max 41)")
        card["deploy"] = {"target": tgt}
        dnote = str(dep.get("note") or "").strip()
        if dnote:
            card["deploy"]["note"] = dnote[:300]
    # OPS-3150 follow-up: an infra-citing card born without an
    # ansible: disposition used to land as invisible A2 debt until a
    # drain sweep stamped it. Stamp the explicit 'triage on first
    # touch' placeholder at the door instead — the field is never
    # absent and the untriaged state is data, not silence. Cards
    # that don't cite live infra are untouched. Must run before the
    # warn computations below so they see the stamped disposition.
    if "ansible" not in card and cschema.ansible_disposition_gap(card):
        card["ansible"] = cschema.ANSIBLE_TRIAGE_PLACEHOLDER
    cmsg = None
    auto_armed = False
    want_queue = body.get("queue")
    if want_queue is None:
        # OPS-2688 loop closure — absent queue: means 'caller didn't
        # decide'; agent-filed specced backlog cards default to armed
        # (_auto_arm_followup). Explicit true/false is honored verbatim.
        want_queue = _auto_arm_followup(card, frm, col)
        auto_armed = bool(want_queue)
    if want_queue:
        a = _ensure_act(card)
        a.setdefault("type", "dispatch")
        human = human_wait_reason(card)
        if human:
            a["status"] = "idle"
            card["awaiting_action"] = True
            auto_armed = False   # refused, not armed — no auto-arm comm
            comms_add(card, "chaba", human)
            cmsg = f"not queued — {human}"
        else:
            a["status"] = "queued"
            dr.stamp_queued(a)
            # KNB-3575: queue-time touched-paths snapshot even when the
            # spawn carried no action block (spawn-and-queue path)
            tp = extract_touched_paths(title, brief, spec)
            if tp:
                a["touched_paths"] = tp
            # same queue-time classification as /action do=queue (OPS-0838 +
            # kk-mac-auto-lane-classifier) — a spawn-and-queue gets the same
            # route pins instead of silently bypassing classification
            cmsg = _apply_classify_at_queue(card, a)
    note = str(body.get("note") or "").strip()
    note_truncated = False
    if note:
        # card note-truncation-spec-gap-20261222: dispatch task text
        # falls back to title+note when spec is absent, so a silently
        # cut note IS a silently cut spec — ops-mddb-cms-vector-search-
        # latency-recall-20261222 lost its done-conditions mid-word and
        # auto-carded a phantom spec-gap remainder. Mark the cut.
        note_truncated = len(note) > 500
        card["note"] = note[:497] + "..." if note_truncated else note
    help_txt = str(body.get("help") or "").strip()
    if help_txt:
        card["help"] = help_txt[:4000]
    want_ref = str(body.get("ref") or "").strip().upper()
    if REF_RE.match(want_ref):
        # explicit refs are first-class claims — but they must not
        # duplicate a ref already carried by another card file, the
        # same uniqueness /card-set enforces on edits
        # (board-api-ref-allocator-collision-guard: two creates carrying
        # ref OPS-3765 broke validate+ci-gate for every open PR).
        # The card being created is not on disk yet; the id exclusion
        # is defensive symmetry with do_card_set.
        cid = str(card.get("id") or "")
        clash = [cidd for _p, cidd in _ref_users(want_ref)
                 if cidd != cid]
        if clash:
            raise ValueError(
                f"ref {want_ref} already used by "
                f"{', '.join(clash[:5])} — refs must be unique; "
                "omit ref to auto-allocate or pick a free CAT-NNNN")
        note_ref(want_ref)   # explicit ref reserves its number (OPS-1037)
        card["ref"] = want_ref
    else:
        card["ref"] = alloc_ref(ref_cat(card, body))
    card.setdefault("comms", []).append(  # setdefault — queue-time
        {"at": now(), "from": frm,      # classification notes land
         "text": str(body.get("text") or  # before the first comms entry
                    "card captured via board-api")[:500]})
    if note_truncated:
        card["comms"].append(
            {"at": now(), "from": "chaba",
             "text": f"note truncated at 500 chars "
                     f"({len(note) - 500} dropped) — long spec/"
                     f"done-conditions text belongs in spec:"})
    if auto_armed and str(_act(card).get("status") or "") == "queued":
        # a manual classification inside _apply_classify_at_queue parks
        # the card idle again — only claim the arm when it survived
        card["comms"].append(
            {"at": now(), "from": "chaba",
             "text": "auto-armed at create — agent-filed specced "
                     "backlog card defaults to queued (OPS-2688 loop "
                     "closure); pass queue:false to file unarmed"})
    warn = queue_starve_warn(card)
    uncl = queue_unclaimable_warn(card)
    colw = queue_collision_warn(card)
    bbw = blocked_by_warn(card)
    # schema warnings (card-schema-program-registry-validation): unknown
    # program / bad column / stale spec_verified — non-blocking during
    # burn-in, surfaced as comms + in the response message
    swarns = cschema.card_warnings(card)
    for w in swarns:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": f"schema: {w}"})
    # spec-refs evidence (write-door integration of
    # scripts/spec-refs-verify): when spec/brief cites live infra, the
    # mechanical verdict lands as comms so a spec_verified stamp is
    # evidence-backed rather than honor-system.
    ev = _spec_refs_evidence(card)
    if ev:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": ev})
    if uncl:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": uncl})
        card["awaiting_action"] = True
    if warn:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": warn})
    if colw:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": colw})
    if bbw:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": bbw})
    # coverage-aware dedupe (card ops-priority-door-and-dedupe FIX 2):
    # advisory 'possible duplicate/overlap' comms when the new card
    # matches an already-covered event-taxonomy class or shares rare
    # tokens with a live card — surface, never gate.
    onotes = _coverage_overlap_notes(card)
    for n in onotes:
        card["comms"].append({"at": now(), "from": "chaba",
                              "text": f"possible duplicate/overlap: {n}"})
    save(p, card)
    warn_all = " ".join(x for x in
                        (warn, uncl, bbw, *swarns) if x)
    if onotes:
        warn_all = (warn_all + " " if warn_all else "") \
            + f"possible overlap x{len(onotes)}"
    msg = f"card {cid} created in {col} as {card['ref']}"
    res = {"message": msg, "id": cid, "ref": card["ref"]}
    a = _act(card)
    if a.get("status"):
        res["status"] = a["status"]
        if a["status"] == "queued":
            res["message"] = msg + " (queued)" \
                + (f" {warn_all}" if warn_all else "")
        elif cmsg:
            res["message"] = msg + f" — {cmsg}"
        elif warn_all:
            res["message"] = msg + f" — {warn_all}"
    elif warn_all:
        res["message"] = msg + f" — {warn_all}"
    return res


# mirrors RETIRE_RE in tests/board/test_runner_tooling_contract.py —
# one definition of "lane is gone" across the door and the contract test
_RETIRE_RE = re.compile(
    r"^\s*(removed|retired|deprecated|disabled|dead)\b", re.I)


def _retired_lanes() -> set:
    """Lane ids the DevNest catalog (ssot.devnest-lanes.yml) marks
    removed/retired/dead — excluded from the lane whitelist. Same rule
    as the lane-retirement contract test; falls back to a line scan
    when the prose-heavy catalog doesn't yaml-load — the
    LANE_MODELS/LANE_EXECUTORS tables are the real gate either way."""
    try:
        txt = LANES_FILE.read_text()
    except OSError:
        return set()
    try:
        doc = yaml.safe_load(txt) or {}
        lanes = doc.get("lanes") or {}
        return {k for k, v in lanes.items()
                if isinstance(v, dict)
                and _RETIRE_RE.match(str(v.get("status") or ""))}
    except Exception:
        pass
    retired, cur = set(), None
    in_lanes = False
    for line in txt.splitlines():
        if re.match(r"^lanes:\s*$", line):
            in_lanes = True
            continue
        if not in_lanes:
            continue
        if line and not line.startswith(" "):
            break                    # next top-level block ends lanes:
        m = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if m:
            cur = m.group(1)
            continue
        if cur:
            sm = re.match(r"^    status:\s*(.+)$", line)
            if sm and _RETIRE_RE.match(sm.group(1)):
                retired.add(cur)
    return retired


_VALID_LANES_CACHE: dict = {"mtime": 0.0, "value": None}


def valid_lanes() -> set:
    """action.lane values the write door admits — the same union /card
    validates against (LANE_MODELS ∪ LANE_EXECUTORS), minus any lane the
    DevNest lane catalog marks removed/retired. Cached on the catalog
    file's mtime so the prose-heavy YAML isn't re-parsed per request."""
    try:
        mtime = LANES_FILE.stat().st_mtime
    except OSError:
        mtime = 0.0
    if _VALID_LANES_CACHE["value"] is not None and \
            _VALID_LANES_CACHE["mtime"] == mtime:
        return _VALID_LANES_CACHE["value"]
    value = (set(dr.LANE_MODELS) | set(dr.LANE_EXECUTORS)) \
        - _retired_lanes()
    _VALID_LANES_CACHE["mtime"] = mtime
    _VALID_LANES_CACHE["value"] = value
    return value


def _drop_stale_lane_envelope(a: dict) -> list:
    """Alias for dr.drop_stale_lane_envelope — the canonical copy lives
    in dispatch_repos so kanban-dispatch's lane-stall fallback drops a
    stalled classifier envelope with identical semantics (OPS-2612:
    classifier OUTPUT, not author intent — a lane/executor edit must
    drop it or the stale envelope silently overrides the new pin)."""
    return dr.drop_stale_lane_envelope(a)


_SPEC_REFS_MOD = None        # None=untried, False=load failed
_SPEC_REFS_CORPORA = {"at": 0.0, "data": None}
_SPEC_REFS_TTL = 3600.0      # declared-truth corpus refresh — infra SSOT
                             # moves on repo-sync cadence, not per write


def _spec_refs_mod():
    """Lazy-load scripts/spec-refs-verify.py (hyphenated filename →
    importlib file load, same pattern as lab-review-sweep). Returns the
    module or None — the write door must never break on a verifier
    problem."""
    global _SPEC_REFS_MOD
    if _SPEC_REFS_MOD is None:
        import importlib.util
        path = REPO / "scripts" / "spec-refs-verify.py"
        if not path.exists():
            _SPEC_REFS_MOD = False
        else:
            try:
                spec = importlib.util.spec_from_file_location(
                    "spec_refs_verify", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _SPEC_REFS_MOD = mod
            except Exception:
                _SPEC_REFS_MOD = False
    return _SPEC_REFS_MOD or None


def _spec_refs_corpora(mod):
    """Declared-truth corpora behind a TTL cache — the cold build walks
    the SSOT declaration surfaces (~1s), too slow to pay per create."""
    now = time.time()
    c = _SPEC_REFS_CORPORA
    if c["data"] and now - c["at"] < _SPEC_REFS_TTL:
        return c["data"]
    hosts, retired = mod.load_declared_hosts(REPO)
    data = {"hosts": hosts, "retired": retired, "live_hosts": set(),
            "units": mod.load_declared_units(REPO),
            "entities": mod.load_declared_entities(REPO)}
    _SPEC_REFS_CORPORA.update(at=now, data=data)
    return data


def _spec_refs_evidence(card: dict) -> str | None:
    """Mechanical spec/brief infra-ref verdict attached as comms at
    create time — the evidence half of the spec_verified freshness
    lint. Runs the same extract/resolve as scripts/spec-refs-verify.py
    against declared truth; returns a comms-ready line, or None when the
    text cites no infra refs. Never raises: a verifier failure must not
    break card create."""
    try:
        mod = _spec_refs_mod()
        if mod is None:
            return None
        corpora = _spec_refs_corpora(mod)
        refs = mod.extract_refs(
            "\n".join(str(card.get(k) or "")
                      for k in ("spec", "brief")))
        if not refs:
            return None
        res = mod.verify_card(card, corpora)
        ok = sum(1 for r in res["refs"] if r["verdict"] == "ok")
        stale = sum(1 for r in res["refs"]
                    if r["verdict"].startswith("stale"))
        missing = sum(1 for r in res["refs"]
                      if r["verdict"] == "missing")
        flag = "" if res["verdict"] == "ok" else f" [{res['verdict'].upper()}]"
        return (f"spec-refs: {len(refs)} refs — {ok} ok, {stale} stale, "
                f"{missing} missing (declared-truth corpus){flag} — "
                "judge, then stamp spec_verified via /card-set")
    except Exception:
        return None


def _spec_verified_value(v) -> str | None:
    """Normalize a spec_verified stamp: '' clears (None), otherwise a
    real YYYY-MM-DD date not in the future. Shared by /card create and
    /card-set so both doors enforce the same contract the
    card-schema freshness lint reads."""
    s = str(v or "").strip()
    if not s:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError("spec_verified must be YYYY-MM-DD")
    try:
        d = date.fromisoformat(s)
    except ValueError:
        raise ValueError("spec_verified must be a real date")
    if d > date.today():
        raise ValueError("spec_verified cannot be in the future")
    return s


def _ansible_value(v) -> str | None:
    """Normalize an `ansible:` disposition (OPS-3150): '' clears
    (None), otherwise a bounded string — a playbook path or
    `na: <reason>`. Shared by /card create and /card-set so both
    doors enforce the same contract the ansible-first gate reads.
    Shape is deliberately NOT enforced here — card_schema's
    ansible_disposition_gap decides what counts (bare na/none
    without a reason still trips the gate)."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("ansible must be a string "
                         "(playbook path or 'na: <reason>')")
    s = v.strip()
    if not s:
        return None
    if len(s) > 300:
        raise ValueError("ansible: <=300 chars")
    return s


def do_card_set(card: dict, body: dict, frm: str) -> str:
    """POST /card-set — the routing-field door (card
    board-api-card-lane-executor-edit): corrects action.lane,
    action.executor, action.model and tags on an EXISTING card without
    hand-editing YAML. Refused while the card is running or claimed;
    runs under the request flock so it can't race a claim.
    Field-ownership rule: workflow fields (column, requests, comms)
    are NOT admitted here — producers must not use this door on
    them. spec_verified, priority, auto_done_when, autonomy, ref and
    ansible are
    the exceptions: card-level metadata (not routing), so they are
    admitted on ANY card — including manual backlog cards with no
    dispatch action, which are exactly the ones the spec-freshness lint
    nags and the ones humans bump by hand today — and they may be set
    while a dispatch runs. `ref` takes a CAT-NNNN literal or 'next'
    (alloc_ref sequence); it is refused when another card file — live
    or under cards/archive/ — already carries it, which is what keeps
    GET /card/<ref> unambiguous (card kanban-ref-duplicate-burndown).
    priority is a human workflow field: the door admits it for any
    actor but every edit is audited in comms (`by <from>: <reason>`),
    matching how /action records its actor."""
    s = body.get("set")
    if not isinstance(s, dict) or not s:
        raise ValueError("set must be a non-empty object "
                         "{lane?, executor?, model?, task_class?, tags?, "
                         "paid_approved?, spec_verified?, priority?, "
                         "auto_done_when?, autonomy?, ref?}")
    # card-level metadata fields — admitted on ANY card (no dispatch
    # action required), same class as spec_verified. auto_done_when +
    # autonomy are the producer close-out contract
    # (kanban-review-heap-auto-triage): alert producers stamp them on
    # existing cards without a routing edit. ref is the display-handle
    # renumber door for duplicate-ref burndown — uniqueness is enforced
    # below against every card file, live and archived. priority is the
    # human bump door (board-api-priority-edit-door /
    # ops-priority-door-and-dedupe) — audited `by <from>` like every
    # other edit here.
    meta_keys = {"spec_verified", "priority", "auto_done_when",
                 "autonomy", "ref", "ansible"}
    bad = set(s) - meta_keys - {"lane", "executor", "model", "task_class",
                                "tags", "paid_approved",
                                "artifact_contract", "agent_profile"}
    if bad:
        raise ValueError(
            f"set only admits lane|executor|model|task_class|tags|"
            f"paid_approved|artifact_contract|agent_profile|"
            f"spec_verified|priority|auto_done_when|autonomy|ref|"
            f"ansible (got {sorted(bad)}) — "
            "workflow fields move via /action")
    # Routing fields live on dispatch actions only. A card with no
    # action block (or a non-dispatch one) must be armed via /card first
    # — _ensure_act would otherwise fabricate an action block here and
    # make a never-dispatched card dispatchable on the next queue.
    # card-level (meta_keys) edits skip this gate entirely.
    routing = bool(set(s) - meta_keys)
    a = None
    if routing:
        raw_a = card.get("action")
        if not isinstance(raw_a, dict) or \
                str(raw_a.get("type") or "").strip() != "dispatch":
            raise ValueError(
                "card has no dispatch action — arm it with /card first; "
                "/card-set only edits routing fields on dispatch cards")
        a = _ensure_act(card)
        st = a.get("status", "idle")
        if st in ("running", "claimed", "starting") or a.get("runner"):
            raise ValueError(
                f"card is {st}"
                + (f" (runner={a['runner']})" if a.get("runner") else "")
                + " — routing fields are frozen until the claim finishes")
    if "spec_verified" in s:
        _spec_verified_value(s["spec_verified"])  # validate early
    if "ansible" in s:
        _ansible_value(s["ansible"])  # validate early
    npri = None
    if "priority" in s:
        npri = str(s["priority"] or "").strip().lower()
        if npri and npri not in PRIORITIES:
            raise ValueError(
                f"priority must be one of {sorted(PRIORITIES)}")
    new_ref = None
    if "ref" in s:
        rv = str(s["ref"] or "").strip().upper()
        if rv in ("NEXT", "AUTO"):
            # keep the card's current CAT- prefix (ref_cat reads
            # body['ref'] before tags/id hints)
            new_ref = alloc_ref(ref_cat(
                card, {"ref": str(card.get("ref") or "")}))
        elif REF_RE.match(rv):
            new_ref = rv
        else:
            raise ValueError(
                "ref must be CAT-NNNN or 'next'/'auto' "
                f"(got {s['ref']!r}) — clearing a ref is not allowed")
        # uniqueness across live cards AND cards/archive/ snapshots —
        # a ref shared with any other card file keeps GET /card/<ref>
        # ambiguous (first glob match wins silently on the write path,
        # resolve_card 404s on the read path). The card being edited is
        # excluded by id so a no-op rename doesn't self-collide.
        cid = str(card.get("id") or "")
        clash = [cidd for _p, cidd in _ref_users(new_ref)
                 if cidd != cid]
        if clash:
            raise ValueError(
                f"ref {new_ref} already used by "
                f"{', '.join(clash[:5])} — refs must be unique")
    new_adw = None
    if "auto_done_when" in s:
        v = s["auto_done_when"]
        if v is None or v == "":
            new_adw = []
        else:
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, list) or not all(
                    isinstance(x, str) for x in v):
                raise ValueError(
                    "auto_done_when must be a string, list of "
                    "strings, or null/empty to clear")
            new_adw = [x.strip() for x in v if x.strip()]
            if len(new_adw) > 10 or any(len(x) > 160 for x in new_adw):
                raise ValueError(
                    "auto_done_when: <=10 exprs of <=160 chars each")
    new_aut = None
    if "autonomy" in s:
        v = str(s["autonomy"] or "").strip().lower()
        if v in ("", "none", "null"):
            new_aut = ""
        elif v not in ("t1", "t2", "t3"):
            raise ValueError("autonomy must be t1|t2|t3 (or empty to "
                             "clear)")
        else:
            new_aut = v

    # validate everything first — a rejected edit must not half-apply
    ln = ex = None
    new_tags = None
    if "lane" in s:
        ln = str(s["lane"] or "").strip()
        if ln and ln not in valid_lanes():
            raise ValueError(
                f"action.lane must be one of {sorted(valid_lanes())} — "
                "note 'devin' is an executor, not a lane")
    if "executor" in s:
        ex = str(s["executor"] or "").strip()
        if ex and ex not in dr.EXECUTORS:
            raise ValueError(
                f"action.executor must be one of {sorted(dr.EXECUTORS)}")
    mn = None
    if "model" in s:
        mn = str(s["model"] or "").strip()
        if mn and not dr.MODEL_ID_RE.match(mn):
            raise ValueError(
                "action.model must be a model id "
                "([a-zA-Z0-9._/-], max 80)")
        # namespace contract (devin-executor-model-routing): the pick
        # must resolve for the executor this edit leaves on the card —
        # a litellm/* id on a devin-bound claim dies 'Unknown model'
        # inside the unit, so refuse it at the door instead.
        eff_ex = ex if "executor" in s else str(a.get("executor") or "")
        if mn and not dr.model_valid_for_executor(mn, eff_ex or "devin"):
            raise ValueError(
                f"model {mn!r} doesn't resolve for executor="
                f"{eff_ex or 'devin'!r} — litellm/* ids need the "
                "opencode executor; devin takes bare model ids")
    ntc = None
    if "task_class" in s:
        ntc = str(s["task_class"] or "").strip()
        if ntc and not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", ntc):
            raise ValueError(
                "action.task_class must be a slug "
                "([a-z0-9_-], max 64)")
    nap = None
    if "agent_profile" in s:
        nap = str(s["agent_profile"] or "").strip()
        if nap and not dr.PROFILE_ID_RE.match(nap):
            raise ValueError(
                "action.agent_profile must be a profile id "
                "([a-z0-9][a-z0-9-], max 61)")
    nac = None
    if "artifact_contract" in s:
        av = s["artifact_contract"]
        if av in (None, "", {}):
            nac = {}                       # explicit clear
        else:
            nac, aerr = dr.validate_artifact_contract(av)
            if aerr:
                raise ValueError(aerr)
    pa = None
    if "paid_approved" in s:
        pv = s["paid_approved"]
        if isinstance(pv, str):
            pv = pv.strip().lower() in ("1", "true", "yes", "on")
        pa = bool(pv)
    if "tags" in s:
        t = s["tags"]
        cur = card.get("tags")
        new_tags = list(cur) if isinstance(cur, list) else []
        if isinstance(t, dict):
            add = t.get("add") or []
            rem = t.get("remove") or []
            if not isinstance(add, list) \
                    or not isinstance(rem, list):
                raise ValueError("tags add/remove must be lists")
            new_tags = [x for x in new_tags
                        if x not in {str(r) for r in rem}]
            for x in add:
                x = str(x).strip()
                if x and x not in new_tags:
                    new_tags.append(x)
        elif isinstance(t, list):
            new_tags = [str(x).strip() for x in t if str(x).strip()]
        else:
            raise ValueError("tags must be a list or {add, remove}")
        if len(new_tags) > 20:
            raise ValueError("tags must be <=20 entries")
        if any(len(x) > 40 for x in new_tags):
            raise ValueError("each tag must be <=40 chars")

    reason = str(body.get("reason") or "").strip()
    if not reason:
        raise ValueError("reason required — routing edits are audited")

    if routing:
        # KNB-3541: validate the state this edit would leave, not just
        # the field being edited. lane/executor/task_class/profile
        # edits invalidate the classifier envelope below, so they are
        # legal only when the resulting executor is not unstaged
        # opencode (or the same request re-pins/clears the executor).
        eff_ex = ex if "executor" in s else str(a.get("executor") or "")
        eff_env = a.get("lane_envelope")
        if "lane" in s or "executor" in s or "task_class" in s \
                or "artifact_contract" in s or "agent_profile" in s:
            eff_env = None
        oc_err = _unstaged_opencode_error(
            {"executor": eff_ex, "lane_envelope": eff_env,
             "artifact": a.get("artifact")})
        if oc_err:
            raise ValueError(oc_err)

    changed = []
    if "lane" in s:
        if ln:
            a["lane"] = ln
            # author-set lane: drop classifier provenance so the next
            # queue does not re-classify over it
            # (_apply_classify_at_queue lane_source semantics)
            a.pop("lane_source", None)
            changed.append(f"lane={ln}")
        else:
            a.pop("lane", None)
            a.pop("lane_source", None)
            changed.append("lane cleared")
    if "executor" in s:
        if ex:
            a["executor"] = ex
            changed.append(f"executor={ex}")
        else:
            a.pop("executor", None)
            changed.append("executor cleared")
        # an author executor edit is a declared pin — drop any
        # classifier auto-route provenance (executor_source semantics
        # mirror lane_source above)
        a.pop("executor_source", None)
    if "task_class" in s:
        if ntc:
            a["task_class"] = ntc
            changed.append(f"task_class={ntc}")
        else:
            a.pop("task_class", None)
            changed.append("task_class cleared")
    if ("task_class" in s or "lane" in s) and "executor" not in s:
        # OPS-3914: queue-time classify at /card create may have stamped
        # executor=kk_mac_local (or claude/hermes) before a follow-up
        # /card-set lands a different task_class/lane. Re-validate the
        # executor/task_class pair and clear an inconsistent executor
        # stamp so the card does not hard-stick on every host.
        cur_ex = str(a.get("executor") or "").strip()
        cur_tc = str(a.get("task_class") or "").strip()
        bad_pair = (
            (cur_ex == "kk_mac_local"
             and cur_tc not in dr.KK_MAC_TASK_CLASSES)
            or (cur_ex == "claude" and cur_tc
                and cur_tc not in dr.CLAUDE_TASK_CLASSES)
            or (cur_ex == "hermes" and cur_tc
                and cur_tc not in dr.HERMES_TASK_CLASSES)
        )
        if bad_pair:
            a.pop("executor", None)
            a.pop("executor_source", None)
            changed.append(
                f"stale executor={cur_ex} cleared "
                f"(task_class={cur_tc or 'none'} not admitted)")
    if "agent_profile" in s:
        if nap:
            a["agent_profile"] = nap
            changed.append(f"agent_profile={nap}")
        else:
            a.pop("agent_profile", None)
            changed.append("agent_profile cleared")
    if "artifact_contract" in s:
        if nac:
            a["artifact_contract"] = nac
            changed.append("artifact_contract set ("
                           + ",".join(nac["required_fields"]) + ")")
        else:
            a.pop("artifact_contract", None)
            changed.append("artifact_contract cleared")
    if "lane" in s or "executor" in s or "task_class" in s \
            or "artifact_contract" in s or "agent_profile" in s:
        # OPS-2612: the staged lane_envelope is classifier output on
        # the OLD routing — a lane/executor/task_class edit invalidates
        # it (and its derived fields) or two contradictory routing
        # decisions coexist and a stale-envelope claim can still fire.
        # artifact_contract + agent_profile ride inside the envelope,
        # so editing them stales it the same way (KNB-3778).
        dropped = _drop_stale_lane_envelope(a)
        if dropped:
            changed.append("stale envelope dropped ("
                           + ", ".join(dropped) + ")")
    if "model" in s:
        if mn:
            a["model"] = mn
            changed.append(f"model={mn}")
        else:
            a.pop("model", None)
            changed.append("model cleared")
    if "paid_approved" in s:
        if pa:
            a["paid_approved"] = True
            changed.append("paid_approved=on")
        else:
            a.pop("paid_approved", None)
            changed.append("paid_approved=off")
    if "tags" in s:
        card["tags"] = new_tags
        changed.append("tags")
    if "spec_verified" in s:
        nsv = _spec_verified_value(s["spec_verified"])
        if nsv:
            card["spec_verified"] = nsv
            changed.append(f"spec_verified={nsv}")
        else:
            card.pop("spec_verified", None)
            changed.append("spec_verified cleared")
    if "ansible" in s:
        nav = _ansible_value(s["ansible"])
        if nav:
            card["ansible"] = nav
            changed.append(f"ansible={nav[:80]}")
        else:
            card.pop("ansible", None)
            changed.append("ansible cleared")
    if "priority" in s:
        if npri:
            card["priority"] = npri
            changed.append(f"priority={npri}")
        else:
            card.pop("priority", None)
            changed.append("priority cleared")
    if "auto_done_when" in s:
        if new_adw:
            card["auto_done_when"] = new_adw
            changed.append(f"auto_done_when={new_adw}")
        else:
            card.pop("auto_done_when", None)
            changed.append("auto_done_when cleared")
    if "autonomy" in s:
        if new_aut:
            card["autonomy"] = new_aut
            changed.append(f"autonomy={new_aut}")
        else:
            card.pop("autonomy", None)
            changed.append("autonomy cleared")
    if "ref" in s:
        old_ref = str(card.get("ref") or "")
        card["ref"] = new_ref
        note_ref(new_ref)  # reserve the number (OPS-1037); 'next' is a
        # no-op bump — alloc_ref already stored it
        changed.append(f"ref {old_ref} -> {new_ref}"
                       if old_ref and old_ref != new_ref
                       else f"ref={new_ref}")
    verb = "routing edited" if routing else "card stamped"
    comms_add(card, frm,
              f"{verb}: {', '.join(changed)} "
              f"by {frm}: {reason}")
    # schema warnings on the resulting card (card-schema-program-
    # registry-validation): /card-set can't set program/column itself,
    # but a card carrying an unregistered program or bad column still
    # gets flagged here so no write path stays silent during burn-in.
    swarns = cschema.card_warnings(card)
    for w in swarns:
        comms_add(card, "chaba", f"schema: {w}")
    suffix = ("; schema: " + "; schema: ".join(swarns)) if swarns else ""
    return f"{verb} ({', '.join(changed)}){suffix}"


# --- request push notifications (card kanban-push-notify) ---------------
# New requests fire a push after a short debounce so a burst of /request
# POSTs arrives as ONE batched summary, not a ping storm. Pending items
# are in-process only — a restart loses at most the pending pings, and
# request-sweep.py re-pings unanswered requests after 12h anyway.
NOTIFY_DEBOUNCE_S = float(os.environ.get("BOARD_NOTIFY_DEBOUNCE_S", "30"))
_notify_pending: list = []
_notify_timer: threading.Timer | None = None
_notify_lock = threading.Lock()


def request_needs_notify(req: dict) -> bool:
    """Push only requests that target tony and weren't raised by him —
    anything else (to:ada, self-notes) stays quiet."""
    return req.get("to", "tony") == "tony" and req.get("from") != "tony"


def _req_line(cid: str, req: dict) -> str:
    opts = ""
    if req.get("options"):
        labels = [str(o) if not isinstance(o, dict)
                  else str(o.get("label") or o.get("id"))
                  for o in req["options"]]
        opts = f"  [{' / '.join(labels[:4])}]"
    return f"• {cid}: {str(req.get('ask'))[:80]}{opts}"


def _flush_request_notify() -> None:
    global _notify_timer
    with _notify_lock:
        items, _notify_pending[:] = _notify_pending[:], []
        _notify_timer = None
    if not items:
        return
    if len(items) == 1:
        cid, req = items[0]
        bn.send("Board request — needs Tony",
                f"{cid}: {str(req.get('ask'))[:180]}")
    else:
        body = "\n".join(_req_line(c, r) for c, r in items[:10])
        if len(items) > 10:
            body += f"\n… +{len(items) - 10} more"
        bn.send(f"Board: {len(items)} new requests", body)


def queue_request_notify(cid: str, req: dict) -> None:
    global _notify_timer
    with _notify_lock:
        _notify_pending.append((cid, req))
        if _notify_timer is None:
            _notify_timer = threading.Timer(
                NOTIFY_DEBOUNCE_S, _flush_request_notify)
            _notify_timer.daemon = True
            _notify_timer.start()


PIPELINE_STAGES = {"plan", "structure", "develop", "audit", "benchmark",
                   "verify"}
PIPELINE_STATUSES = {"pass", "fail", "skip", "delegated", "blocked",
                     "running"}


def do_pipeline(card: dict, body: dict, frm: str) -> str:
    """CI pipeline write path — see docs/ssot/ssot.ci.yml.

    Accepts either a full status block ({pipeline: {...}} — stages are
    deep-merged so partial updates don't clobber earlier stages) or a
    single stage result ({stage, status, detail?}). opt_in:true writes
    the `pipeline: ci` shorthand; opt_in:false removes the block."""
    if "opt_in" in body:
        if body["opt_in"]:
            if not isinstance(card.get("pipeline"), dict):
                card["pipeline"] = "ci"
            else:
                card["pipeline"]["opt_in"] = "ci"
        else:
            card.pop("pipeline", None)
            comms_add(card, frm, "pipeline opt-in removed")
            return "pipeline opt-in removed"

    pipe = body.get("pipeline")
    if isinstance(pipe, dict):
        cur = card.get("pipeline")
        if not isinstance(cur, dict):
            cur = {"opt_in": "ci", "stages": {}}
        merged = dict(cur)
        stages = dict(merged.get("stages") or {})
        for name, res in (pipe.get("stages") or {}).items():
            if name not in PIPELINE_STAGES:
                raise ValueError(f"stage must be one of {sorted(PIPELINE_STAGES)}")
            stages[name] = res
        merged["stages"] = stages
        for k, v in pipe.items():
            if k != "stages":
                merged[k] = v
        merged["opt_in"] = "ci"
        card["pipeline"] = merged
    elif body.get("stage"):
        stage = body["stage"]
        if stage not in PIPELINE_STAGES:
            raise ValueError(f"stage must be one of {sorted(PIPELINE_STAGES)}")
        status = body.get("status")
        if status not in PIPELINE_STATUSES:
            raise ValueError(f"status must be one of {sorted(PIPELINE_STATUSES)}")
        cur = card.get("pipeline")
        if not isinstance(cur, dict):
            cur = {"opt_in": "ci", "stages": {}}
        cur.setdefault("stages", {})[stage] = {
            "status": status, "at": now(),
            "detail": str(body.get("detail") or "")[:300]}
        card["pipeline"] = cur
    elif "opt_in" not in body:
        raise ValueError("pipeline, stage, or opt_in required")

    stages = (card.get("pipeline") or {}).get("stages") \
        if isinstance(card.get("pipeline"), dict) else None
    summary = " ".join(f"{n}={s.get('status')}" for n, s in
                       (stages or {}).items()) or "opt-in"
    comms_add(card, frm, f"pipeline updated: {summary}"[:500])
    return "pipeline updated"


# --- unified mutation door (card nest-api-unified-mutation-service) ----
# WP-bound writes (/lesson, /job) and MDDB-bound writes (/report) run
# under WP_LOCK — remote-service calls serialize among themselves WITHOUT
# holding the card flock (a slow WP round-trip must not stall /comment).
# /inbox writes a repo file, so it stays under the card LOCK where the
# immediate-commit discipline lives.

WP_LOCK = Path(os.environ.get("BOARD_API_WP_LOCK",
                              "/tmp/board-api-wp.lock"))
WP_ENV_FILE = Path(os.environ.get(
    "BOARD_API_WP_ENV",
    str(Path.home() / ".config/secrets/wp-boards.env")))
WIKI_ENV_FILE = Path(os.environ.get(
    "BOARD_API_WIKI_ENV",
    str(Path.home() / ".config/secrets/wiki-h3-gizmo.env")))
INBOX_DIR = REPO / "docs/ssot/focus-inbox"
MDDB = os.environ.get("MDDB_BASE_URL",
                      "http://100.102.134.91:11027/v1").rstrip("/")
MDDB_PAGES = "ada-cms-pages"
# lesson corpus mirror on the content plane (card
# assessments-to-education-split-ssot-keep-113ca4): /lesson dual-writes
# here so agents can retrieve what they file via MDDB search — without
# it, Education knowledge is thin-and-invisible to every agent.
MDDB_LESSONS = os.environ.get("BOARD_API_MDDB_LESSONS",
                              "chaba-lessons")
# /memory write door (card nesttools-door-mddb-writes, SEC-1911):
# per-collection policy + mddb instance routing live in SSOT; the
# banks: registry in ssot.apps.ada-memory-banks.yml is the per-bank
# ACL (writable / write_policy / allowed_tools) enforced server-side.
MDDB_DOOR_POLICY = Path(os.environ.get(
    "BOARD_API_MDDB_DOOR_POLICY",
    str(REPO / "docs/ssot/infrastructure/ssot.mddb-write-door.yml")))
MEMORY_BANKS_FILE = Path(os.environ.get(
    "BOARD_API_MEMORY_BANKS",
    str(REPO / "docs/ssot/apps/ssot.apps.ada-memory-banks.yml")))
# Agent WP identities for POST /wp-comment (card
# lesson-comments-dev-board): per-identity app passwords created by
# scripts/wp-boards/ensure-agent-users.py — the service host holds them,
# callers never see them.
WP_AGENT_ENV_FILE = Path(os.environ.get(
    "BOARD_API_WP_AGENT_ENV",
    str(Path.home() / ".config/secrets/wp-agent-users.env")))
WP_AGENT_IDENTITIES = {"devin", "ada", "chaba"}
REMOTE_WRITE_PATHS = {"/lesson", "/job", "/report", "/publish",
                      "/wiki/extension", "/wiki/news-review",
                      "/wiki/news-diagnose", "/wiki/page",
                      "/wiki/upload",
                      "/opencode-command", "/wp-comment", "/wp",
                      "/memory"}
WIKI_EXTENSION_ALLOWLIST = {
    "CategoryTree", "Mermaid", "MsUpload", "MultimediaViewer",
    "Cargo", "PageForms", "Lockdown",
}
WIKI_API_CALL = None
# Test seam for the Special:Version HTML fetch (not an api.php call).
WIKI_SPECIAL_VERSION = None
# Off-repo receipt store — one JSON receipt per mutation attempt.
WIKI_EXT_STATE = Path(os.environ.get(
    "BOARD_API_WIKI_EXT_STATE",
    str(Path.home() / ".local/state/board-api-wiki-ext")))

# --- publication layer (devnest-publication-adapter-layer) ------------------
# State lives off-repo on the service host; tests redirect via env.
PUB_STATE_DIR = Path(os.environ.get(
    "BOARD_API_PUB_STATE",
    str(Path.home() / ".local/state/board-api-publish")))
PUB_TG_URL = os.environ.get("PUB_TELEGRAM_URL",
                            "http://127.0.0.1:8919/send")
PUB_PROGRESS_MIN_S = int(os.environ.get("PUB_PROGRESS_MIN_S", "900"))
PUB_TG_MIN_S = int(os.environ.get("PUB_TG_MIN_S", "600"))
PUB_ALERT_MIN_S = int(os.environ.get("PUB_ALERT_MIN_S", "60"))
# Piggyback outbox drain budget per /publish — a backlog of due entries
# must not hold WP_LOCK indefinitely; unreached entries stay pending
# (card board-api-wedged-8min-on-hung-outbound-h-389be8). Explicit
# {op:"drain"} gets a larger budget since it's operator-initiated.
PUB_DRAIN_BUDGET_S = int(os.environ.get("PUB_DRAIN_BUDGET_S", "60"))
# Whole-request deadline for the REMOTE_WRITE_PATHS dispatch — bounds
# the do_* call including any upstream chain, so one hung peer can't
# park WP_LOCK forever. On expiry the orphan finishes under its own
# socket timeouts but holds no locks; upsert semantics make a late
# completion + client retry converge. Sized above the slowest legit
# single op (~5 sequential upstream calls at their socket timeouts).
REMOTE_WRITE_DEADLINE_S = float(os.environ.get(
    "BOARD_API_REMOTE_DEADLINE_S", "300"))

# --- runner readiness projection (runner-readiness-projection, KNB-1007) --
# Verdicts live off-repo on the service host: each runner POSTs its own
# claimability verdicts + active claims, so GET /queue reports
# runner-observed truth instead of a central simulation of host state.
READY_STATE_DIR = Path(os.environ.get(
    "BOARD_API_READY_STATE",
    str(Path.home() / ".local/state/board-api-ready")))
READY_FILE = READY_STATE_DIR / "verdicts.json"
READY_LOCK = Path(os.environ.get("BOARD_API_READY_LOCK",
                                 "/tmp/board-api-ready.lock"))
READY_STALE_S = int(os.environ.get("BOARD_API_READY_STALE_S", "900"))
READY_HOST_TTL_S = int(os.environ.get("BOARD_API_READY_HOST_TTL_S",
                                      str(7 * 86400)))

# --- fleet host vitals snapshot (board4 fleet dock) ---------------------
# scripts/chaba/fleet-status.py appends ~/.local/state/fleet-vitals.jsonl
# on its render hosts (idc03 is one); GET /fleet-vitals tails the last
# line for the board's 30s poll — a cheap file read, never a live probe
# (the per-host /host-status fan-out is too heavy for N hosts x 30s).
FLEET_VITALS_FILE = Path(os.environ.get(
    "BOARD_API_FLEET_VITALS",
    str(Path.home() / ".local/state/fleet-vitals.jsonl")))
# daily 07:35 producer cadence + slack — older means the producer missed
FLEET_VITALS_STALE_S = int(os.environ.get(
    "BOARD_API_FLEET_VITALS_STALE_S", str(26 * 3600)))

# --- fleet rate-limit brake (KNB-2301, proposed) ----------------------
# Shared, advisory, short-lived signal: a runner that observed a
# provider 429 POSTs the throttled family so other runners slow
# devin-family claims without each probing the wall. Off-repo state
# under READY_LOCK (same cheap flock discipline as /ready — no card
# files, no render). Server caps TTL so a bad/forgotten brake cannot
# stall the fleet forever; manual clear via POST clear/clear_all.
BRAKE_FILE = READY_STATE_DIR / "fleet-brake.json"
AGY_LANE_CONCURRENCY_CAP = int(os.environ.get("AGY_LANE_CONCURRENCY_CAP", "2"))
AGY_LANE_DAILY_CAP = int(os.environ.get("AGY_LANE_DAILY_CAP", "10"))
# Own-usage meter: runners POST observed transcript tokens to /agy-usage;
# the lane closes at HIGH_WATER of CAP (Google exposes no remaining-quota
# API for key mode). 0 = meter only, no budget gate.
AGY_LANE_DAILY_TOKEN_CAP = int(os.environ.get("AGY_LANE_DAILY_TOKEN_CAP", "0"))
AGY_LANE_QUOTA_HIGH_WATER = float(os.environ.get(
    "AGY_LANE_QUOTA_HIGH_WATER", "0.5"))
AGY_QUOTA_FILE = READY_STATE_DIR / "agy-lane-quota.json"
FLEET_BRAKE_DEFAULT_TTL_S = int(os.environ.get(
    "BOARD_API_FLEET_BRAKE_DEFAULT_TTL_S", "1800"))
FLEET_BRAKE_MAX_TTL_S = int(os.environ.get(
    "BOARD_API_FLEET_BRAKE_MAX_TTL_S", "7200"))
FLEET_BRAKE_QUOTA_MAX_TTL_S = int(os.environ.get(
    "BOARD_API_FLEET_BRAKE_QUOTA_MAX_TTL_S", str(7 * 86400)))
FLEET_BRAKE_ESCALATE_WINDOW_S = int(os.environ.get(
    "BOARD_API_FLEET_BRAKE_ESCALATE_WINDOW_S", "14400"))

# --- backup-producer heartbeats (backup-freshness-heartbeat) -------------
# Push model: every backup producer POSTs its own outcome after each run
# (ExecStartPost success leg + ExecStopPost failure leg via
# scripts/ops/backup-heartbeat-report.sh); one watcher on idc03
# (backup-freshness-watch, ssot.jobs.yml) reads the latest-per-repo map
# and alerts on staleness/missing. Off-repo state under its own flock —
# same contract as /ready: no card writes, no re-render, no upstream.
BACKUP_HB_STATE_DIR = Path(os.environ.get(
    "BOARD_API_BACKUP_HB_STATE",
    str(Path.home() / ".local/state/board-api-backup-hb")))
BACKUP_HB_FILE = BACKUP_HB_STATE_DIR / "heartbeats.json"
BACKUP_HB_LOCK = Path(os.environ.get("BOARD_API_BACKUP_HB_LOCK",
                                     "/tmp/board-api-backup-hb.lock"))
BACKUP_HB_REPO_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
BACKUP_HB_MAX_REPOS = 500


class UpstreamError(RuntimeError):
    """Remote write service (WP/MDDB) failed — surfaces as a 502 so a
    caller can tell door-unavailable from bad-request."""


def _load_env_file(p: Path) -> dict:
    env = {}
    for ln in p.read_text().splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def _wiki_env() -> tuple[dict, str]:
    """Load the Wiki service credentials and normalize its API URL."""
    env = _load_env_file(WIKI_ENV_FILE)
    host = env.get("WIKI_HOST", "").rstrip("/")
    if host.endswith("/v0"):
        host = host[:-3]
    api = (env.get("WIKI_API_URL") or f"{host}/api.php").rstrip("/")
    if not host or not env.get("WIKI_USER") or not env.get("WIKI_PASSWORD"):
        raise UpstreamError("wiki credentials unavailable")
    return env, api


def _wiki_api_call(api_url: str, opener, params: dict, post: bool = False):
    """Call MediaWiki Action API; tests may replace WIKI_API_CALL."""
    if WIKI_API_CALL is not None:
        return WIKI_API_CALL(params, post)
    data = urllib.parse.urlencode(params).encode() if post else None
    url = api_url if post else api_url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url, data=data, headers={"User-Agent": "chaba-board-api/1.0"})
    try:
        return json.loads(opener.open(req, timeout=30).read())
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise UpstreamError(f"mediawiki -> {e.code}: {detail}")
    except OSError as e:
        raise UpstreamError(f"mediawiki -> {e}")


def _wiki_installed(api_url: str, opener) -> list[str]:
    result = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "siteinfo",
         "siprop": "extensions", "format": "json"})
    return sorted(x.get("name", "")
                  for x in result.get("query", {}).get("extensions", []))


def _wiki_special_version(api_url: str, opener) -> dict:
    """Best-effort Special:Version capture. The pretty /wiki/ path 404s
    for special pages on this host — index.php/Special:Version (which
    redirects to the localized name) is the reachable form. Returns a
    hash+size receipt; callers treat a fetch failure as non-fatal but
    recorded (the siteinfo extension table is the structured check)."""
    if WIKI_SPECIAL_VERSION is not None:
        return WIKI_SPECIAL_VERSION(api_url)
    base = api_url.split("/api.php", 1)[0].rstrip("/")
    req = urllib.request.Request(
        base + "/index.php/Special:Version",
        headers={"User-Agent": "chaba-board-api/1.0"})
    try:
        data = opener.open(req, timeout=30).read()
    except OSError as e:
        return {"error": str(e)}
    return {"sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data)}


def _wiki_ext_receipt(state_dir: Path, rec: dict) -> str:
    """Persist one mutation receipt; returns the receipt id (filename
    stem). Never raises — a receipt-write failure must not mask the
    real result, but it is recorded on stderr."""
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        rid = "{}-{}-{}-{}".format(
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            re.sub(r"[^a-z0-9-]", "", rec.get("action", "?").lower()),
            re.sub(r"[^A-Za-z0-9_-]", "", rec.get("name", "none")),
            uuid.uuid4().hex[:6])
        path = state_dir / (rid + ".json")
        path.write_text(json.dumps(rec, indent=2, sort_keys=True))
        return rid
    except OSError as e:
        sys.stderr.write(f"wiki-ext receipt write failed: {e}\n")
        return ""


def do_wiki_extension(body: dict, frm: str) -> dict:
    """List or confirm-gated install/enable/disable of approved extensions.

    Mutations are single-extension, allowlisted, and require
    confirm=true (same gate shape as /opencode-command). Springboard
    stays server-side: callers never see repo/branch/commit/delete
    parameters. Every mutation records before/after Special:Version +
    the siteinfo extension table and a durable receipt; failures raise
    UpstreamError instead of claiming success."""
    action = str(body.get("action") or "list").strip().lower()
    name = str(body.get("name") or "").strip()
    if action not in {"list", "install", "enable", "disable"}:
        raise ValueError("action must be list|install|enable|disable")
    if action != "list" and name not in WIKI_EXTENSION_ALLOWLIST:
        raise ValueError(
            f"name is not approved (choose {sorted(WIKI_EXTENSION_ALLOWLIST)})")
    env, api_url = _wiki_env()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    before_ext = _wiki_installed(api_url, opener)
    if action == "list":
        return {"action": "list", "installed": before_ext,
                "approved": sorted(WIKI_EXTENSION_ALLOWLIST),
                "message": "wiki extension list"}
    if body.get("confirm") is not True:
        raise ValueError(
            f"{action} {name} needs confirm=true — run action=list, "
            "then re-call with confirm=true")

    rec = {"schema": "wiki-extension-receipt/1", "actor": frm,
           "action": action, "name": name, "at": now(),
           "before": {"extensions": before_ext,
                      "special_version": _wiki_special_version(
                          api_url, opener)},
           "status": "failed"}
    # Idempotent no-op: siteinfo lists enabled extensions, so a name
    # already present satisfies install|enable and an absent name
    # satisfies disable. Verify the end-state directly instead of
    # calling Springboard — this also keeps the door honest while
    # Springboard's sbname validation is broken on this MW version.
    already = (name in before_ext) if action in ("install", "enable") \
        else (name not in before_ext)
    if already:
        rec["verified"] = True
        rec["status"] = "ok"
        rec["note"] = "no-op: extension already in requested state"
        rec["after"] = {"extensions": before_ext,
                        "special_version": rec["before"]
                        ["special_version"]}
        rid = _wiki_ext_receipt(WIKI_EXT_STATE, rec)
        return {"action": action, "name": name, "before": before_ext,
                "after": before_ext, "verified": True, "no_op": True,
                "receipt": rid, "actor": frm,
                "message": f"wiki extension {action}: {name} "
                           "(already in requested state)"}
    try:
        login = _wiki_api_call(
            api_url, opener,
            {"action": "query", "meta": "tokens", "type": "login",
             "format": "json"})
        login_token = login["query"]["tokens"]["logintoken"]
        logged = _wiki_api_call(
            api_url, opener,
            {"action": "login", "lgname": env["WIKI_USER"],
             "lgpassword": env["WIKI_PASSWORD"], "lgtoken": login_token,
             "format": "json"}, post=True).get("login", {})
        if logged.get("result") != "Success":
            raise UpstreamError("mediawiki login failed")
        csrf = _wiki_api_call(
            api_url, opener,
            {"action": "query", "meta": "tokens", "format": "json"}
        )["query"]["tokens"]["csrftoken"]
        result = _wiki_api_call(
            api_url, opener,
            {"action": "springboard", "sbaction": action,
             "sbtype": "extension", "sbname": name, "token": csrf,
             "format": "json"}, post=True)
        if "error" in result:
            raise UpstreamError("springboard: " +
                                str(result["error"].get("info") or
                                    result["error"].get("code")))
        after = _wiki_installed(api_url, opener)
        rec["springboard"] = {k: result.get(k) for k in
                              ("springboard", "result") if k in result}
        rec["after"] = {"extensions": after,
                        "special_version": _wiki_special_version(
                            api_url, opener)}
        expected = (name in after) if action in ("install", "enable") \
            else (name not in after)
        rec["verified"] = bool(expected)
        if not expected:
            raise UpstreamError(
                f"{name} {action} was not reflected in Special:Version "
                "extension list")
        rec["status"] = "ok"
    except Exception as e:
        rec["error"] = str(e)[:500]
        _wiki_ext_receipt(WIKI_EXT_STATE, rec)
        raise
    rid = _wiki_ext_receipt(WIKI_EXT_STATE, rec)
    out = {"action": action, "name": name, "before": before_ext,
           "after": after, "verified": True,
           "receipt": rid, "actor": frm,
           "message": f"wiki extension {action}: {name}"}
    return out


def do_wiki_news_review(body: dict, frm: str) -> dict:
    """Read one protected PrivateNews page for Ada's review workflow."""
    title = str(body.get("wiki_title") or "").strip()
    if (not title.startswith("PrivateNews:") or
            "\n" in title or "\r" in title):
        raise ValueError("wiki_title must be under PrivateNews:")
    env, api_url = _wiki_env()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    login = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "tokens", "type": "login",
         "format": "json"})
    login_token = login["query"]["tokens"]["logintoken"]
    logged = _wiki_api_call(
        api_url, opener,
        {"action": "login", "lgname": env["WIKI_USER"],
         "lgpassword": env["WIKI_PASSWORD"], "lgtoken": login_token,
         "format": "json"}, post=True).get("login", {})
    if logged.get("result") != "Success":
        raise UpstreamError("mediawiki login failed")
    result = _wiki_api_call(
        api_url, opener,
         {"action": "query", "titles": title, "prop": "info|revisions",
         "rvprop": "ids|timestamp|content", "rvslots": "main",
         "format": "json"})
    page = next(iter(result.get("query", {}).get("pages", {}).values()), {})
    if "missing" in page:
        raise ValueError("private News page does not exist")
    revision = (page.get("revisions") or [{}])[0]
    content = (revision.get("slots") or {}).get("main", {}).get("*", "")
    return {
        "wiki_title": title,
        "pageid": page.get("pageid"),
        "revid": revision.get("revid"),
        "timestamp": revision.get("timestamp"),
        "wikitext": str(content)[:20000],
        "actor": frm,
        "message": "private News review read",
    }


def do_wiki_news_diagnose(body: dict, frm: str) -> dict:
    """Return promotion gates without reading or mutating a public page."""
    private_title = str(body.get("private_wiki_title") or "").strip()
    public_title = str(body.get("public_wiki_title") or "").strip()
    if not private_title.startswith("PrivateNews:"):
        raise ValueError("private_wiki_title must be under PrivateNews:")
    if not public_title.startswith("News/"):
        raise ValueError("public_wiki_title must be under News/")

    review = do_wiki_news_review(
        {"wiki_title": private_title}, frm)
    checks = [{
        "id": "private_page",
        "status": "pass",
        "revid": review.get("revid"),
    }]
    expected_revid = body.get("review_revid")
    if expected_revid is not None:
        try:
            expected_revid = int(expected_revid)
        except (TypeError, ValueError):
            expected_revid = -1
        checks.append({
            "id": "review_revision",
            "status": "pass" if expected_revid == review.get("revid")
            else "blocked",
            "expected": expected_revid,
            "actual": review.get("revid"),
        })
    else:
        checks.append({
            "id": "review_revision",
            "status": "blocked",
            "reason": "review_revid is required for promotion",
        })

    env, api_url = _wiki_env()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    login = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "tokens", "type": "login",
         "format": "json"})
    login_token = login["query"]["tokens"]["logintoken"]
    logged = _wiki_api_call(
        api_url, opener,
        {"action": "login", "lgname": env["WIKI_USER"],
         "lgpassword": env["WIKI_PASSWORD"], "lgtoken": login_token,
         "format": "json"}, post=True).get("login", {})
    if logged.get("result") != "Success":
        raise UpstreamError("mediawiki login failed")
    target = _wiki_api_call(
        api_url, opener,
        {"action": "query", "titles": public_title, "prop": "info",
         "format": "json"})
    target_page = next(
        iter(target.get("query", {}).get("pages", {}).values()), {})
    checks.append({
        "id": "public_target",
        "status": "blocked" if "missing" not in target_page else "pass",
        "exists": "missing" not in target_page,
    })

    card_ref = str(body.get("card_ref") or "").strip()
    if not card_ref:
        checks.append({
            "id": "card_authorization",
            "status": "blocked",
            "reason": "promotion requires a matching board card",
        })
    else:
        try:
            card = load(card_path(card_ref))
            haystack = json.dumps(card, ensure_ascii=False)
            authorized = private_title in haystack and public_title in haystack
            checks.append({
                "id": "card_authorization",
                "status": "pass" if authorized else "blocked",
                "card_ref": card_ref,
                "reason": None if authorized else
                "card does not name both promotion pages",
            })
        except ValueError as exc:
            checks.append({
                "id": "card_authorization",
                "status": "blocked",
                "card_ref": card_ref,
                "reason": str(exc),
            })
    checks.append({
        "id": "confirmation",
        "status": "pending",
        "reason": "diagnosis never confirms or publishes",
    })
    ready = all(c["status"] == "pass" for c in checks
                if c["id"] != "confirmation")
    return {
        "operation": "promote",
        "ready": ready,
        "diagnosis_id": "diag-" + hashlib.sha1(
            f"{private_title}\0{public_title}\0{review.get('revid')}".encode()
        ).hexdigest()[:16],
        "checks": checks,
        "review": review,
        "actor": frm,
        "message": "News promotion diagnosis",
    }


def _wiki_login(api_url: str, env: dict):
    """Bot-password login -> (opener, csrf_token). The three do_wiki_*
    doors above inline this same dance; new code uses the helper."""
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    login = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "tokens", "type": "login",
         "format": "json"})
    login_token = login["query"]["tokens"]["logintoken"]
    logged = _wiki_api_call(
        api_url, opener,
        {"action": "login", "lgname": env["WIKI_USER"],
         "lgpassword": env["WIKI_PASSWORD"], "lgtoken": login_token,
         "format": "json"}, post=True).get("login", {})
    if logged.get("result") != "Success":
        raise UpstreamError("mediawiki login failed")
    csrf = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "tokens", "format": "json"}
    )["query"]["tokens"]["csrftoken"]
    return opener, csrf


def _wiki_namespaces(api_url: str, opener) -> set:
    """Registered namespace names (canonical + localized), lowercase —
    e.g. {'template', 'แม่แบบ', 'privatenews', 'education', ...}."""
    result = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "siteinfo", "siprop": "namespaces",
         "format": "json"})
    names = set()
    for ns in (result.get("query", {}).get("namespaces") or {}).values():
        for k in ("*", "canonical"):
            v = str(ns.get(k) or "").strip().lower()
            if v:
                names.add(v)
    return names


def _wiki_page_templates(env: dict) -> set:
    """The support templates this door may write — configured names +
    the education/report defaults. Template: is the canonical alias of
    แม่แบบ: on the Thai wiki."""
    out = set()
    for key, default in (("WIKI_EDUCATION_TEMPLATE", "แม่แบบ:Education"),
                         ("WIKI_REPORT_TEMPLATE", "แม่แบบ:Report")):
        t = str(env.get(key) or default).strip()
        if t:
            out.add(t)
            if t.startswith("แม่แบบ:"):
                out.add("Template:" + t.split(":", 1)[1])
    return out


WIKI_PAGE_PREFIXES = ("Education:", "Reports:", "Infrastructure:", "KB:", "Music:")
# News/Desks index + desk root pages (card wiki-market-news-digest):
# navigation rollups, not articles — News is main-namespace subpages so
# no namespace registration applies. Exactly 'News/Desks' or one desk
# segment deep; leaf pages (News/Desks/<Desk>/<leaf>) stay gated behind
# the /publish NewsReport door.
WIKI_DESK_INDEX_RE = re.compile(
    r"News/Desks(?:/[A-Za-z0-9][A-Za-z0-9 _-]{0,60})?")
# Interface (MediaWiki:) pages editable via this door -- narrowly
# allowlisted because they require the editinterface right
# (sysop/interface-admin), which the door's Ada account holds.
# Only the TitleBlacklist spam-control pages are admitted; this is
# NOT a generic MediaWiki: write backdoor.
WIKI_PAGE_EXACT_TITLES = frozenset({
    "MediaWiki:Titleblacklist",
    "MediaWiki:Titleblacklist-custom-spam",
})
WIKI_PAGE_TITLE_MAX = 150
WIKI_PAGE_TEXT_MAX = 200000


def do_wiki_page(body: dict, frm: str) -> dict:
    """POST /wiki/page — guarded raw page write for support pages the
    kind-gated sinks can't reach: แม่แบบ:Education / แม่แบบ:Report
    templates, Education:/Reports:/Infrastructure: index/portal/host
    pages, and News/Desks[/<Desk>] desk index rollups (card
    wiki-market-news-digest; leaves stay on the /publish NewsReport
    door; Infrastructure: admitted by wiki-page-door-infrastructure-
    namespace). The allowlist keeps this from becoming a generic write
    backdoor around the News review gate — main space, News/ article
    pages, PrivateNews: and every other namespace are refused.
    Prefixed writes additionally
    verify the namespace is actually registered (siteinfo) so a premature
    call can't litter main space with 'Education:Foo' pages — and
    Infrastructure: edits still have to pass the wiki-side Lockdown
    group check (inhouse/sysop), the prefix gate is not an ACL grant."""
    title = str(body.get("title") or body.get("wiki_title") or "").strip()
    text = str(body.get("wikitext") or body.get("text") or "")
    if not title or "\n" in title or "\r" in title \
            or len(title) > WIKI_PAGE_TITLE_MAX:
        raise ValueError("title required (<=150 chars, single line)")
    if not text.strip():
        raise ValueError("wikitext required")
    if len(text) > WIKI_PAGE_TEXT_MAX:
        raise ValueError(f"wikitext over {WIKI_PAGE_TEXT_MAX} chars")
    table_problems = pub.lint_wikitext_tables(text)
    if table_problems:
        raise ValueError("wikitext table lint failed: "
                         + "; ".join(table_problems[:3]))
    markers = body.get("markers")
    if markers is not None and (
            not isinstance(markers, list) or len(markers) > 20
            or any(not isinstance(m, str) or not m.strip()
                   or len(m) > 300 for m in markers)):
        raise ValueError("markers must be a list of <=20 non-empty "
                         "strings (<=300 chars each)")
    env, api_url = _wiki_env()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar()))
    is_desk_index = bool(WIKI_DESK_INDEX_RE.fullmatch(title))
    if (not is_desk_index
            and title not in _wiki_page_templates(env)
            and title not in WIKI_UI_TEMPLATES
            and title not in WIKI_PAGE_EXACT_TITLES):
        prefix = next((p for p in WIKI_PAGE_PREFIXES
                       if title.startswith(p)), None)
        if prefix is None:
            raise ValueError(
                "title not allowed — must be an approved template, one of "
                f"{sorted(WIKI_PAGE_EXACT_TITLES)}, News/Desks[/<Desk>], "
                f"or under {'/'.join(WIKI_PAGE_PREFIXES)}")
        if prefix[:-1].lower() not in _wiki_namespaces(api_url, opener):
            raise ValueError(
                f"namespace {prefix[:-1]!r} is not registered on the "
                "wiki — LocalSettings step first (card comm 2026-11-06)")
    # The edit MUST go through the login opener — it carries the session
    # cookies; the anon opener above gets badtoken on a logged-in csrf.
    opener, csrf = _wiki_login(api_url, env)
    result = _wiki_api_call(
        api_url, opener,
        {"action": "edit", "title": title, "text": text,
         "summary": str(body.get("summary")
                        or f"chaba wiki support page ({frm})")[:200],
         "token": csrf, "format": "json"}, post=True)
    edited = result.get("edit", {})
    if edited.get("result") not in ("Success", "Nochange"):
        err = result.get("error") or {}
        raise UpstreamError("mediawiki edit failed: " +
                            str(err.get("info") or edited or result)[:300])
    # OPS-2450 non-empty readback: 'edit: Success' proved nothing — the
    # master trading-eval page was blanked three times by writes that
    # reported success. Fetch the revision back through the same login
    # session and require size>0, the submitted wikitext, and any
    # caller-supplied markers before claiming delivered.
    try:
        readback = pub.verify_wiki_readback(
            lambda p, post=False: _wiki_api_call(api_url, opener, p, post),
            title=title, revid=edited.get("newrevid"),
            markers=markers or (), expect_text=text)
    except pub.WikiReadbackError as e:
        raise UpstreamError(str(e))
    return {"wiki_title": title, "pageid": edited.get("pageid"),
            "revid": edited.get("newrevid"),
            "readback": readback,
            "action": edited.get("result", "").lower(),
            "actor": frm,
            "message": f"wiki page {edited.get('result', '?').lower()}: "
                       f"{title}"}


# Panel UI templates from docs/kb/wiki-panel-ui-standard.md §3 — the
# rich-docs callout/chart wrappers every new Education:/Reports: page
# should use. Template: writes stay pinned to this explicit set (plus
# the configured Education/Report templates); never a generic
# Template: backdoor (card wiki-rich-docs-standard-charts-media).
WIKI_UI_TEMPLATES = frozenset({
    "Template:Panel", "Template:PanelChart",
    "แม่แบบ:Panel", "แม่แบบ:PanelChart",
})

WIKI_UPLOAD_MAX = int(os.environ.get(
    "BOARD_API_WIKI_UPLOAD_MAX", str(8 * 1024 * 1024)))
WIKI_UPLOAD_EXTS = frozenset(
    {".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp",
     ".mp3", ".wav", ".ogg", ".m4a", ".flac"})
WIKI_UPLOAD_CALL = None


def _wiki_multipart_body(fields: dict, file_field: str,
                         filename: str, data: bytes) -> tuple[bytes, str]:
    """Build a multipart/form-data body for action=upload — file bytes
    can't ride the urlencoded _wiki_api_call."""
    boundary = "----chaba-wiki-upload-" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="{file_field}"; filename="{filename}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode()
        + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _wiki_api_upload(api_url: str, opener, params: dict,
                     filename: str, data: bytes) -> dict:
    """Multipart POST for action=upload; tests may replace
    WIKI_UPLOAD_CALL."""
    if WIKI_UPLOAD_CALL is not None:
        return WIKI_UPLOAD_CALL(params, filename, data)
    body, ctype = _wiki_multipart_body(params, "file", filename, data)
    req = urllib.request.Request(
        api_url, data=body,
        headers={"Content-Type": ctype,
                 "User-Agent": "chaba-board-api/1.0"})
    try:
        return json.loads(opener.open(req, timeout=60).read())
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise UpstreamError(f"mediawiki upload -> {e.code}: {detail}")
    except OSError as e:
        raise UpstreamError(f"mediawiki upload -> {e}")


def do_wiki_upload(body: dict, frm: str) -> dict:
    """POST /wiki/upload — MediaWiki action=upload for chart/diagram
    assets (card wiki-rich-docs-standard-charts-media, TIER 1).

    File: namespace ONLY — page writes stay on /wiki/page's
    Education:/Reports:/Infrastructure: allowlist; this door exists so
    rendered charts (scripts/wiki-chart-render.py) land as registered
    File: pages instead of unregistered FTP hotlinks. Requires
    content_b64 (base64 bytes) or text (utf-8, e.g. SVG source). The
    upload is verified by an imageinfo readback (OPS-2450 analog):
    stored size must equal the submitted byte count before the door
    reports delivered."""
    raw_title = str(body.get("filename") or body.get("title")
                    or "").strip()
    if not raw_title or "\n" in raw_title or "\r" in raw_title \
            or len(raw_title) > WIKI_PAGE_TITLE_MAX:
        raise ValueError("filename required (<=150 chars, single line)")
    if ":" in raw_title:
        if not raw_title.startswith("File:"):
            raise ValueError(
                "only File: uploads allowed — page writes go through "
                "/wiki/page")
        file_title = raw_title
        upload_name = raw_title.split(":", 1)[1]
    else:
        file_title = "File:" + raw_title
        upload_name = raw_title
    ext = Path(upload_name).suffix.lower()
    if ext not in WIKI_UPLOAD_EXTS:
        raise ValueError(
            f"file type {ext or '(none)'} not allowed — "
            f"choose one of {sorted(WIKI_UPLOAD_EXTS)}")
    if not upload_name.strip() or upload_name.endswith("/") \
            or "//" in upload_name:
        raise ValueError("filename required")
    b64 = str(body.get("content_b64") or body.get("b64") or "")
    text = body.get("text")
    if b64:
        try:
            data = base64.b64decode(b64, validate=True)
        except ValueError as e:
            raise ValueError(f"content_b64 is not valid base64: {e}")
    elif isinstance(text, str) and text:
        data = text.encode("utf-8")
    else:
        raise ValueError("content_b64 or text required")
    if not data:
        raise ValueError("upload content is empty")
    if len(data) > WIKI_UPLOAD_MAX:
        raise ValueError(
            f"upload over {WIKI_UPLOAD_MAX} bytes "
            f"({len(data)} submitted)")
    description = str(body.get("description") or "").strip()
    if not description:
        description = (f"Chart/media asset uploaded via board-api "
                       f"/wiki/upload ({frm}) — standard: "
                       "docs/kb/wiki-panel-ui-standard.md")
    if len(description) > 50000:
        raise ValueError("description over 50000 chars")
    env, api_url = _wiki_env()
    opener, csrf = _wiki_login(api_url, env)
    result = _wiki_api_upload(
        api_url, opener,
        {"action": "upload", "filename": upload_name,
         "token": csrf, "text": description,
         "comment": str(body.get("summary") or body.get("comment")
                        or f"chaba wiki upload ({frm})")[:200],
         "format": "json"},
        upload_name, data)
    up = result.get("upload", {})
    warn = up.get("warnings")
    warnings = warn if isinstance(warn, list) else (
        [{"code": k} for k in warn] if isinstance(warn, dict) else [])
    # nochange = byte-identical re-upload (MediaWiki nests it under
    # upload.warnings on this version) — the file is already stored,
    # so fall through to the same imageinfo readback verify.
    nochange = bool(up.get("nochange")) or (
        isinstance(warn, dict) and "nochange" in warn)
    if up.get("result") != "Success" and not nochange:
        err = result.get("error") or warnings or up or result
        raise UpstreamError(
            "mediawiki upload failed: " + str(err)[:300])
    # OPS-2450-style readback: prove the file registered with the byte
    # count we sent — 'upload: Success' alone is not evidence.
    rb = _wiki_api_call(
        api_url, opener,
        {"action": "query", "prop": "imageinfo",
         "iiprop": "size|mime|url", "titles": file_title,
         "format": "json"})
    pages = (rb.get("query") or {}).get("pages") or {}
    page = next(iter(pages.values()), None)
    info = ((page or {}).get("imageinfo") or [None])[0]
    if page is None or "missing" in page or not info:
        raise UpstreamError(
            f"upload readback failed — {file_title} not found")
    if int(info.get("size") or -1) != len(data):
        raise UpstreamError(
            f"upload readback size mismatch — {file_title} stores "
            f"{info.get('size')} bytes, sent {len(data)}")
    return {"file_title": file_title, "filename": upload_name,
            "url": info.get("url"), "size": int(info.get("size") or 0),
            "mime": info.get("mime"),
            "warnings": warnings,
            "actor": frm,
            "message": f"wiki upload success: {file_title}"}


def _wp_creds(agent: str | None = None) -> tuple[str, str]:
    """(base_url, basic-auth token) for the wp-boards REST API.

    Creds live in wp-boards.env on the SERVICE host only; callers of
    the /wp door never see them — that is the point of the door.
    Tests monkeypatch wp_api/wp_api_media, not this."""
    try:
        if agent:
            ident = str(agent).strip().lower()
            if ident not in WP_AGENT_IDENTITIES:
                raise ValueError(
                    f"wp agent identity must be one of "
                    f"{sorted(WP_AGENT_IDENTITIES)}")
            aenv = _load_env_file(WP_AGENT_ENV_FILE)
            user = aenv.get(f"WP_AGENT_{ident.upper()}_USER", "")
            pw = aenv.get(f"WP_AGENT_{ident.upper()}_APP_PASSWORD", "")
            base = aenv.get("WP_SITE_URL") or _load_env_file(
                WP_ENV_FILE).get("WP_SITE_URL", "")
            if not user or not pw:
                raise KeyError(f"WP_AGENT_{ident.upper()}_*")
        else:
            env = _load_env_file(WP_ENV_FILE)
            base = env["WP_SITE_URL"].rstrip("/")
            user, pw = env["WP_APP_USER"], env["WP_APP_PASSWORD"]
        base = base.rstrip("/")
        tok = base64.b64encode(
            f"{user}:{pw}".encode()).decode()
    except (OSError, KeyError, ValueError) as e:
        raise UpstreamError(f"wp creds unavailable: {e}")
    return base, tok


# Write-path stats surfaced on /health (card board-api-wedge-watchdog-v2):
# a wedged WP upstream still answers HTTP 200 on /health, so the payload
# carries the last successful WP write timestamp and the consecutive
# write-failure streak — the watchdog alerts on those even when the
# probe itself is green. In-memory only: a restart resets the streak,
# which is correct (the new process hasn't proven writes yet).
_wp_write_stats = {"last_ok": None, "last_fail": None, "fail_streak": 0}


def _wp_note_write(ok: bool) -> None:
    now = time.time()
    if ok:
        _wp_write_stats["last_ok"] = now
        _wp_write_stats["fail_streak"] = 0
    else:
        _wp_write_stats["last_fail"] = now
        _wp_write_stats["fail_streak"] = (
            int(_wp_write_stats["fail_streak"]) + 1)


def wp_api(route: str, data=None, method: str | None = None,
           agent: str | None = None):
    """WP REST call (index.php?rest_route= style — the Plesk vhost 404s
    /wp-json). `agent` (devin|ada|chaba) posts as that WP agent identity
    using its per-identity app password from wp-agent-users.env (card
    lesson-comments-dev-board) instead of the shared app user — the
    comment->work loop-close reply carries a real author and skips the
    hold queue. Tests monkeypatch this seam."""
    base, tok = _wp_creds(agent)
    u = (f"{base}/index.php?rest_route="
         f"{urllib.parse.quote(route, safe='/&=')}")
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(
        u, data=body, method=method or ("POST" if data else "GET"),
        headers={"Authorization": f"Basic {tok}",
                 "Content-Type": "application/json",
                 "User-Agent": "chaba-board-api/1.0"})
    is_write = ((method or ("POST" if data is not None else "GET"))
                .upper() != "GET")
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=45).read())
    except urllib.error.HTTPError as e:
        if is_write:
            _wp_note_write(False)
        detail = e.read()[:300].decode("utf-8", "replace")
        raise UpstreamError(f"wp {route} -> {e.code}: {detail}")
    except OSError as e:
        if is_write:
            _wp_note_write(False)
        raise UpstreamError(f"wp {route} -> {e}")
    if is_write:
        _wp_note_write(True)
    return res


def _mddb_post(path: str, payload: dict, timeout: int = 30):
    return _mddb_post_at(MDDB, path, payload, timeout)


def _mddb_post_at(base: str, path: str, payload: dict, timeout: int = 30):
    req = urllib.request.Request(
        f"{base.rstrip('/')}/{path}", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise UpstreamError(f"mddb {path} -> {e.code}: {detail}")
    except OSError as e:
        raise UpstreamError(f"mddb {path} -> {e}")


_gemini_mod = None


def _litellm_translation_key() -> str:
    """Return the scoped virtual key for free-only lesson translation."""
    key = os.environ.get("LITELLM_KEY_MDDB")
    if key:
        return key
    sources = (
        (Path.home() / ".config/secrets/litellm-keys.env",
         "LITELLM_KEY_MDDB"),
        (Path.home() / ".config/secrets/mddb-gemini.env",
         "LITELLM_KEY"),
    )
    for path, variable in sources:
        try:
            key = _load_env_file(path).get(variable, "")
        except OSError:
            continue
        if key:
            return key
    return ""


# Translation cache (card board-api-lesson-post-flood, KNB-1076): the
# free-tier Thai call is the expensive part of every /lesson write —
# re-filed lessons with identical content re-translated every time, and
# a flooding producer burned the whole free-tier RPM budget. Content is
# deterministic input, so sha256 -> Thai is a safe memo; only non-empty
# results are cached so a transient failure can still retry.
_TH_CACHE_PATH = Path(os.environ.get(
    "BOARD_LESSON_TH_CACHE",
    str(Path.home() / ".local/state/board-api/lesson-th-cache.json")))
_TH_CACHE_MAX = 2000
_th_cache: dict | None = None
_th_cache_lock = threading.Lock()


def _th_cache_get() -> dict:
    global _th_cache
    if _th_cache is None:
        try:
            _th_cache = json.loads(_TH_CACHE_PATH.read_text() or "{}")
            if not isinstance(_th_cache, dict):
                _th_cache = {}
        except Exception:
            _th_cache = {}
    return _th_cache


def _th_cache_put(h: str, th: str) -> None:
    with _th_cache_lock:
        c = _th_cache_get()
        c[h] = th
        if len(c) > _TH_CACHE_MAX:
            for k in list(c)[:len(c) - _TH_CACHE_MAX]:
                c.pop(k, None)
        try:
            _TH_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            _TH_CACHE_PATH.write_text(json.dumps(c))
        except Exception:
            pass


# $0-only Thai-translation model chain (2026-12-07): gemini free-tier
# quotas are per-model per-project, so a single-model pin dies whenever
# that bucket caps. Every leg below is free-tier or local — the scoped
# mddb key has no paid-model access by design (KNB-1076).
# or-free-nemotron-35 was dropped 2026-12-07: a reasoning model that
# burned ~4k tokens and answered "Hello world" in 22s — it can never
# fit the 12s budget on real content. Local ollama legs are gated to
# short content (_TH_LOCAL_MAX): measured on a loaded tony-dell they
# exceed 45s even on ~300-char prompts, so on lesson-length HTML they
# only burn the synchronous write-path budget and return "".
_TH_MODELS = ["gemini-3.5-flash-lite-free", "gemini-3.5-flash-free",
              # gemini-3.1-pro-free removed 2026-12-30 — free-key legs 403
              "ollama-qwen7b", "ollama-llama3.2"]
_TH_LOCAL_MAX = 1500  # chars; ollama legs skip longer content


def _gemini_thai(html_text: str) -> str:
    """Free-only LiteLLM translation; failure degrades to English-only."""
    global _gemini_mod
    if _gemini_mod is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "gemini_rest", REPO / "scripts/ada/gemini_rest.py")
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
            _gemini_mod = mod
        except Exception:
            _gemini_mod = False
    if not _gemini_mod:
        return ""
    key = _litellm_translation_key()
    if not key:
        return ""
    h = hashlib.sha256(html_text.encode()).hexdigest()[:24]
    cached = _th_cache_get().get(h)
    if cached:
        return cached
    prompt = ("Translate the following HTML lesson to natural Thai. "
              "Keep HTML tags, code, URLs, wikitext table markup "
              "({|, |-, !, ||, |}), and proper names verbatim. "
              "Output ONLY the translated HTML.\n\n" + html_text)
    base = os.environ.get(
        "BOARD_API_LITELLM_URL", "http://100.102.134.91:4000")
    try:
        # Do not fall through to a paid provider when the free tier is capped.
        th = ""
        for model in _TH_MODELS:
            if (model.startswith("ollama-")
                    and len(html_text) > _TH_LOCAL_MAX):
                continue
            th = (_gemini_mod.generate(
                prompt, model, key=key, base_url_override=base,
                timeout=12, max_attempts=1,
                label=f"board-api-lesson-th:{model}",
                tags="service=board-api,job=lesson-translation,"
                     "route=free-only") or "").strip()
            if th:
                break
        if th:
            _th_cache_put(h, th)
        return th
    except Exception:
        return ""


LESSON_LEVELS = {"intro", "working", "deep"}
LESSON_SOURCES = {"chat", "voice", "link", "mining"}



def _touch_lessons(body: dict, frm: str) -> dict:
    """Bump WP modified on lessons (all, or the slugs in body['slugs'])."""
    slugs = [str(x).strip() for x in (body.get("slugs") or []) if str(x).strip()]
    now_iso = datetime.now(timezone.utc).replace(
        microsecond=0).isoformat()
    if not slugs:
        hits = wp_api("/wp/v2/lesson&status=private&per_page=100"
                      "&_fields=slug,id")
        if isinstance(hits, list):
            slugs = [h["slug"] for h in hits if h.get("slug")]
    touched, missing = 0, []
    for slug in slugs:
        hits = wp_api(f"/wp/v2/lesson&slug={slug}&status=private")
        if isinstance(hits, list) and hits:
            pid = hits[0]["id"]
            wp_api(f"/wp/v2/lesson/{pid}", {"modified": now_iso})
            touched += 1
        else:
            missing.append(slug)
    return {"message": f"touched {touched} lessons",
            "touched": touched, "missing": missing, "via": frm}


LESSON_LIST_MAX = 500


def _lesson_page(body: dict, rows: list) -> tuple:
    """limit/offset paging for op:list — same convention as GET /cards
    (limit capped at LESSON_LIST_MAX, offset, truncated flag). No
    params -> the full list, so existing consumers are unaffected."""
    total = len(rows)
    try:
        off = max(0, int(body.get("offset") or 0))
    except (TypeError, ValueError):
        off = 0
    try:
        lim = int(body.get("limit") or 0)
    except (TypeError, ValueError):
        lim = 0
    lim = min(lim, LESSON_LIST_MAX) if lim > 0 else 0
    page = rows[off: off + lim if lim else None]
    return page, {"total": total, "offset": off,
                  "truncated": off + len(page) < total}


def _read_lessons(body: dict, frm: str) -> dict:
    """op=list | op=get — read side of the education door (OPS-0821).
    Agents/lessons-due get lesson content without WP creds.
    source=wiki reads the Education: namespace instead of the WP CPT
    (post-migration store; same row shape, plus wiki_title/url).
    Unset source follows the write flag: under
    WIKI_EDUCATION_WRITE=wiki the WP CPT is a frozen archive, so the
    default read must come from the store new writes land in."""
    op = body.get("op")
    source = str(body.get("source") or "").strip().lower()
    if not source:
        mode, _wenv = _lesson_write_env()
        source = "wiki" if mode == "wiki" else "wp"
    if source == "wiki":
        return _read_lessons_wiki(body, frm)
    if source == "mddb":
        return _read_lessons_mddb(body, frm)
    if source != "wp":
        raise ValueError("source must be wp, wiki, or mddb")
    if op == "list":
        hits, page = [], 1
        while page <= 5:                # hard cap 500 — same bound as
            batch = wp_api(             # do_lesson_topics; without
                "/wp/v2/lesson&status=private&per_page=100"  # paging the
                f"&page={page}&_fields=slug,title,modified,meta")  # list
            if not isinstance(batch, list) or not batch:      # silently
                break                   # truncated at 100 of 124
            hits += batch               # (found 2026-11-06)
            if len(batch) < 100:
                break
            page += 1
        out = []
        for h in hits:
            m = h.get("meta") or {}
            out.append({"slug": h.get("slug"),
                            "topic": m.get("topic", ""),
                            "level": m.get("level", ""),
                            "modified": h.get("modified"),
                            "next_review": m.get("next_review", ""),
                            "status": m.get("status", ""),
                            "no_th": bool(m.get("no_th"))})
        rows, paging = _lesson_page(body, out)
        return {"lessons": rows, "count": len(rows), "via": frm,
                "source": "wp",
                "message": f"listed {len(rows)} of {len(out)} lessons",
                **paging}
    slug = str(body.get("slug") or "").strip()
    if not slug:
        raise ValueError("op=get requires slug")
    hits = wp_api(f"/wp/v2/lesson&slug={slug}&status=private")
    if not (isinstance(hits, list) and hits):
        raise ValueError(f"lesson not found: {slug}")
    h = hits[0]
    m = h.get("meta") or {}
    title = (h.get("title") or {}).get("rendered", "")
    return {"slug": h.get("slug"),
            "topic": m.get("topic")
            or title.replace("Education — ", "").strip(),
            "title": title,
            "content": (h.get("content") or {}).get("rendered", ""),
            "meta": m, "modified": h.get("modified"),
            "via": frm, "source": "wp", "message": f"get {slug}"}


def _read_lessons_mddb(body: dict, frm: str) -> dict:
    """op=list | op=get with source=mddb — the chaba-lessons mirror read:
    the retrieval surface the mirror exists for (agents search MDDB
    directly too; this keeps door-shaped reads working)."""
    op = body.get("op")
    docs = _mddb_post("search", {"collection": MDDB_LESSONS,
                                 "limit": 500})
    if not isinstance(docs, list):
        docs = docs.get("result", docs.get("docs", []))
    if op == "list":
        out = []
        for d in docs:
            m = d.get("meta") or {}
            out.append({"slug": d.get("key"),
                        "topic": _meta_first(m, "topic"),
                        "wiki_title": _meta_first(m, "wiki_title"),
                        "url": _meta_first(m, "url"),
                        "level": _meta_first(m, "level"),
                        "modified": d.get("updated_at") or
                        _meta_first(m, "updated"),
                        "next_review": _meta_first(m, "next_review"),
                        "status": _meta_first(m, "status"),
                        "no_th": bool(m.get("no_th"))})
        out.sort(key=lambda r: r["slug"])
        rows, paging = _lesson_page(body, out)
        return {"lessons": rows, "count": len(rows), "via": frm,
                "source": "mddb",
                "message": f"listed {len(rows)} of {len(out)} lessons",
                **paging}
    slug = str(body.get("slug") or "").strip()
    if not slug:
        raise ValueError("op=get requires slug")
    for d in docs:
        if d.get("key") == slug:
            m = d.get("meta") or {}
            return {"slug": slug,
                    "topic": _meta_first(m, "topic"),
                    "title": _meta_first(m, "title"),
                    "wiki_title": _meta_first(m, "wiki_title"),
                    "url": _meta_first(m, "url"),
                    "content": d.get("contentMd") or
                    d.get("content_md", ""),
                    "meta": m,
                    "modified": d.get("updated_at") or
                    _meta_first(m, "updated"),
                    "via": frm, "source": "mddb",
                    "message": f"get {slug}"}
    raise ValueError(f"lesson not found: {slug}")


def _delete_lesson(body: dict, frm: str) -> dict:
    """op=delete — remove a lesson by slug (guarded: devin/tony only).
    KNB-0830: the door had no delete; junk probes (id 2259/2261) were
    stuck and Cloudflare blocks direct WP DELETE (403/1010) on the public
    front — the door's server-side wp_api call bypasses that edge."""
    if frm not in ("devin", "tony"):
        raise ValueError("delete requires devin/tony actor")
    slug = str(body.get("slug") or "").strip()
    if not slug:
        raise ValueError("delete requires slug")
    hits = wp_api(f"/wp/v2/lesson&slug={slug}&status=private")
    if not (isinstance(hits, list) and hits):
        raise ValueError(f"lesson not found: {slug}")
    pid = hits[0]["id"]
    # NB: '&' not '?' — wp_api puts the whole route inside rest_route=,
    # so '?' would be %-encoded into the route path -> rest_no_route.
    r = wp_api(f"/wp/v2/lesson/{pid}&force=true", method="DELETE")
    return {"message": f"deleted {slug} (post {pid})", "slug": slug,
            "post_id": pid, "mddb": _lesson_mddb_delete(slug),
            "via": frm}


def _delete_lesson_wiki(body: dict, frm: str) -> dict:
    """op=delete under WIKI_EDUCATION_WRITE=wiki — the Education: page
    IS the store, so delete targets it (the frozen WP archive is left
    alone). slug lookups walk the namespace minting the same
    lesson-<md5(topic)> slugs the read path uses; topic/wiki_title
    resolve directly."""
    if frm not in ("devin", "tony"):
        raise ValueError("delete requires devin/tony actor")
    slug = str(body.get("slug") or "").strip()
    topic = str(body.get("topic") or "").strip()
    wiki_title = str(body.get("wiki_title") or "").strip()
    if topic and not wiki_title:
        wiki_title = pub.lesson_wiki_title(topic)
    if not (slug or wiki_title):
        raise ValueError("delete requires slug, topic, or wiki_title")
    env, api_url = _wiki_env()
    opener, csrf = _wiki_login(api_url, env)
    if not wiki_title:
        for page in _wiki_ns_pages(api_url, opener, WIKI_LESSON_NS):
            row = _lesson_from_wiki_page(page)
            if row and row["slug"] == slug:
                wiki_title = page["title"]
                break
        if not wiki_title:
            raise ValueError(f"lesson not found: {slug}")
    if not slug:
        # mirror delete needs the md5 slug; fetch the page's lesson row
        page = _wiki_page(api_url, opener, wiki_title)
        row = _lesson_from_wiki_page(page or {})
        slug = (row or {}).get("slug", "")
    r = _wiki_api_call(
        api_url, opener,
        {"action": "delete", "title": wiki_title, "token": csrf,
         "format": "json"}, post=True)
    if "error" in r:
        raise UpstreamError(
            "mediawiki delete failed: " +
            str(r["error"].get("info") or r["error"])[:300])
    result = {"message": f"deleted {wiki_title}",
              "wiki_title": wiki_title, "via": frm, "store": "wiki"}
    if slug:
        result["mddb"] = _lesson_mddb_delete(slug)
    return result


# --- source=wiki lesson reads (Education: namespace) -------------------
# Card wiki-member-knowledge-surface-migrate-wp-3a1cf2: after the
# 2026-11-06 migration the Education: namespace holds the same corpus
# the WP lesson CPT does (124 pages + dual-write). op=list/get with
# source=wiki read it through the same door contract — rows mint the
# SAME lesson-<md5(topic)> slug WP would, so audit keys, op=get-by-slug
# and exceptions files stay valid across the cutover.

WIKI_LESSON_NS = "Education"
_LESSON_TEMPLATE_RE = re.compile(
    r"\{\{\s*(?:แม่แบบ|Template)\s*:\s*Education\s*(\|.*?)\}\}", re.S)
_WIKI_CATEGORY_RE = re.compile(
    r"\[\[\s*(?:Category|หมวดหมู่)\s*:[^\]]*\]\]")
_WIKI_PARAM_RE = re.compile(r"\|\s*([A-Za-z_][\w-]*)\s*=\s*([^|]*)")


def _wiki_namespace_id(api_url: str, opener, name: str):
    """Numeric ns id for a canonical/local name ('Education' -> 3004),
    or None when the namespace is not registered."""
    result = _wiki_api_call(
        api_url, opener,
        {"action": "query", "meta": "siteinfo", "siprop": "namespaces",
         "format": "json"})
    want = name.strip().lower()
    for nsid, ns in (result.get("query", {}).get("namespaces")
                     or {}).items():
        names = {str(ns.get("*") or "").strip().lower(),
                 str(ns.get("canonical") or "").strip().lower()}
        if want in names:
            try:
                return int(nsid)
            except (TypeError, ValueError):
                return int(ns.get("id"))
    return None


def _wiki_ns_pages(api_url: str, opener, ns_name: str) -> list:
    """Every page in a namespace -> [{title, wikitext, modified}]."""
    nsid = _wiki_namespace_id(api_url, opener, ns_name)
    if nsid is None:
        raise UpstreamError(
            f"wiki namespace {ns_name!r} is not registered — "
            "LocalSettings step first")
    titles, cont = [], {}
    while True:
        params = {"action": "query", "list": "allpages",
                  "apnamespace": nsid, "aplimit": "max",
                  "format": "json"}
        params.update(cont)
        r = _wiki_api_call(api_url, opener, params)
        titles += [p.get("title") for p in
                   r.get("query", {}).get("allpages", [])
                   if p.get("title")]
        if "continue" not in r:
            break
        cont = r["continue"]
    pages = []
    for i in range(0, len(titles), 50):
        r = _wiki_api_call(
            api_url, opener,
            {"action": "query", "titles": "|".join(titles[i:i + 50]),
             "prop": "revisions", "rvslots": "main",
             "rvprop": "content|timestamp", "format": "json"})
        for p in (r.get("query", {}).get("pages") or {}).values():
            rev = (p.get("revisions") or [{}])[0]
            pages.append({
                "title": p.get("title", ""),
                "wikitext": (rev.get("slots") or {})
                            .get("main", {}).get("*", ""),
                "modified": rev.get("timestamp", "")})
    return pages


def _lesson_from_wiki_page(page: dict):
    """Education: page -> lesson row, or None for non-lesson pages
    (Index/Due/series hubs carry no Education template call). Template
    params become the meta dict; body = wikitext minus the template
    call and category links (values are writer-emitted scalars — a
    value containing '|' or a nested '{{' would misparse, which the
    sink never produces)."""
    m = _LESSON_TEMPLATE_RE.search(page.get("wikitext") or "")
    if not m:
        return None
    params = {pm.group(1): pm.group(2).strip()
              for pm in _WIKI_PARAM_RE.finditer(m.group(1))}
    topic = params.get("topic") or page["title"].split(":", 1)[-1]
    meta = {k: params.get(k, "") for k in
            ("topic", "level", "source", "learned_at", "next_review",
             "status", "updated")}
    meta["topic"] = topic
    if str(params.get("no_th") or "").strip():
        meta["no_th"] = True
    body = _WIKI_CATEGORY_RE.sub(
        "", page["wikitext"][:m.start()] + page["wikitext"][m.end():]
    ).strip()
    slug = "lesson-" + hashlib.md5(
        topic.lower().encode()).hexdigest()[:12]
    return {"slug": slug, "wiki_title": page["title"], "topic": topic,
            "level": params.get("level", ""),
            "next_review": params.get("next_review", ""),
            "status": params.get("status", ""),
            "no_th": bool(meta.get("no_th")),
            "modified": page.get("modified", ""),
            "content": body, "meta": meta}


def _read_lessons_wiki(body: dict, frm: str) -> dict:
    """/lesson {op:list|get, source:"wiki"} — the Education: namespace
    as the lesson store. The namespace is Lockdown-protected, so reads
    ride the bot login (anon gets accessdenied)."""
    env, api_url = _wiki_env()
    opener, _csrf = _wiki_login(api_url, env)

    def url_of(title):
        return _wiki_page_url(env, title)

    lessons, skipped = [], 0
    for page in _wiki_ns_pages(api_url, opener, WIKI_LESSON_NS):
        row = _lesson_from_wiki_page(page)
        # status=index marks generated support pages written through
        # the sink (Education:Index, synthetic series hubs) — they
        # carry the Education template but are not lessons.
        if row is None or row["status"] == "index":
            skipped += 1
            continue
        lessons.append(row)
    if body.get("op") == "list":
        want_content = bool(body.get("content") or body.get("full"))
        out = [{"slug": l["slug"], "wiki_title": l["wiki_title"],
                "url": url_of(l["wiki_title"]),
                "topic": l["topic"], "level": l["level"],
                "modified": l["modified"],
                "next_review": l["next_review"],
                "status": l["status"], "no_th": l["no_th"]}
               for l in lessons]
        if want_content:
            # bulk read — the namespace scan already fetched every
            # wikitext; per-slug op=get would rescan it each call
            # (lesson-audit-scheduled: 221 lessons x ~13s was a
            # guaranteed 10m-timeout). content=1 costs zero extra
            # upstream calls.
            for row, l in zip(out, lessons):
                row["content"] = l["content"]
                row["meta"] = l["meta"]
        out.sort(key=lambda r: r["slug"])
        rows, paging = _lesson_page(body, out)
        return {"lessons": rows, "count": len(rows),
                "skipped_non_lesson": skipped,
                "source": "wiki", "via": frm,
                "message": f"listed {len(rows)} of {len(out)} wiki lessons",
                **paging}
    wiki_title = str(body.get("wiki_title") or "").strip()
    slug = str(body.get("slug") or "").strip()
    topic = str(body.get("topic") or "").strip()
    if not (wiki_title or slug or topic):
        raise ValueError("op=get requires slug, topic, or wiki_title")
    if topic and not wiki_title:
        wiki_title = pub.lesson_wiki_title(topic)
    row = next((l for l in lessons
                if (wiki_title and l["wiki_title"] == wiki_title)
                or (slug and l["slug"] == slug)
                or (topic and l["topic"] == topic)), None)
    if row is None:
        raise ValueError(
            f"lesson not found: {wiki_title or slug or topic}")
    return {"slug": row["slug"], "wiki_title": row["wiki_title"],
            "url": url_of(row["wiki_title"]),
            "topic": row["topic"], "title": row["topic"],
            "content": row["content"],
            "meta": row["meta"], "modified": row["modified"],
            "source": "wiki", "via": frm,
            "message": f"get {row['wiki_title']}"}


def _wiki_page_url(env: dict, title: str) -> str:
    """Human URL for a wiki page. wiki.h3 has no $wgArticlePath short
    URLs — /wiki/<t> 404s live (verified 2026-11-07); the canonical form
    is /index.php?title=<t>."""
    host = env.get("WIKI_HOST", "").rstrip("/")
    if host.endswith("/v0"):
        host = host[:-3]
    return (f"{host}/index.php?title="
            f"{urllib.parse.quote(title.replace(' ', '_'))}"
            if host else "")


def _lesson_write_env() -> tuple:
    """-> (mode, env) — WIKI_EDUCATION_WRITE in the wiki env file:
    off/absent = WP only; dual = WP + Education:; wiki = wiki-primary
    (Education: is the only store; card
    wiki-education-write-cutover-make-wiki-t-7f2e7d)."""
    try:
        env = _load_env_file(WIKI_ENV_FILE)
    except OSError:
        return "off", {}
    return (str(env.get("WIKI_EDUCATION_WRITE")
                or "").strip().lower(), env)


def _wiki_lesson_sink(env: dict):
    """-> (sink, api_url); sink is None when creds are incomplete.
    Honors the same template/prefix overrides _pub_sinks uses."""
    host = env.get("WIKI_HOST", "").rstrip("/")
    if host.endswith("/v0"):
        host = host[:-3]
    api = (env.get("WIKI_API_URL") or f"{host}/api.php").rstrip("/")
    if not (host and env.get("WIKI_USER") and env.get("WIKI_PASSWORD")):
        return None, api
    return pub.WikiLessonSink(
        api, env["WIKI_USER"], env["WIKI_PASSWORD"],
        template=env.get("WIKI_EDUCATION_TEMPLATE",
                          "แม่แบบ:Education"),
        namespace_prefix=env.get("WIKI_EDUCATION_PREFIX",
                                 "Education:")), api


def _lesson_event(topic: str, level: str, source: str, content: str,
                  meta: dict, fmt: str = "html") -> dict:
    """The canonical lesson event both wiki write paths share. fmt is
    'html' (default — WikiLessonSink converts) or 'wikitext' (verbatim
    passthrough, card lesson-body-max-20000-silent-truncation-190549)."""
    return pub.validate_event({
        "kind": "lesson", "title": topic, "body": content,
        "source": "lesson-door", "visibility": "private",
        "meta": {
            "wiki_title": pub.lesson_wiki_title(topic),
            "topic": topic, "level": level, "lesson_source": source,
            "learned_at": meta.get("learned_at", ""),
            "next_review": meta.get("next_review", ""),
            "status": meta.get("status", "open"),
            "updated": meta.get("updated", ""),
            "no_th": bool(meta.get("no_th")),
            "format": fmt}})


def lesson_mddb_doc(slug: str, topic: str, level: str, source: str,
                    body_text: str, meta: dict, wiki_title: str = "",
                    store: str = "wiki", post_id=None,
                    url: str = "") -> dict:
    """chaba-lessons add payload — the ONE doc shape both the capture-time
    dual-write and the backfill use. body_text is readable text (lesson
    HTML pre-flattened via pub.html_to_wikitext, or wiki-source wikitext
    verbatim). Meta follows the ada-cms-pages list-values contract."""
    m = {"slug": [slug], "kind": ["lesson"], "bank": ["education"],
         "title": [f"Education — {topic}"[:160]], "topic": [topic],
         "level": [level], "lesson_source": [source],
         "learned_at": [str(meta.get("learned_at", ""))],
         "next_review": [str(meta.get("next_review", ""))],
         "status": [str(meta.get("status", "open"))],
         "updated": [str(meta.get("updated", ""))],
         "store": [store], "format": ["wikitext"],
         "written_by": ["board-api /lesson"], "lang": ["en"]}
    if meta.get("no_th"):
        m["no_th"] = ["1"]
    if wiki_title:
        m["wiki_title"] = [wiki_title]
    if post_id:
        m["post_id"] = [str(post_id)]
    if url:
        m["url"] = [url]
    head = (f"# {topic}\n\n*{level} lesson · learned "
            f"{meta.get('learned_at', '')} · review "
            f"{meta.get('next_review', '')}*\n\n")
    return {"collection": MDDB_LESSONS, "key": slug, "lang": "en",
            "contentMd": head + (body_text or "").strip(), "meta": m}


def _lesson_mddb_write(slug: str, topic: str, level: str, source: str,
                       content: str, meta: dict, wiki_title: str = "",
                       post_id=None, url: str = "", store: str = "wiki",
                       fmt: str = "html"):
    """chaba-lessons mirror — every /lesson write lands here as well as
    its primary store, so agents retrieve filed lessons through MDDB
    search (card assessments-to-education-split-ssot-keep-113ca4). The
    mirror is a retrieval index, NOT the store, so a failure degrades to
    a receipt instead of a 502 (a mirror miss is visible, not fatal).
    fmt='wikitext' content is already wikitext — stored verbatim."""
    try:
        doc = lesson_mddb_doc(
            slug, topic, level, source,
            content if fmt == "wikitext"
            else pub.html_to_wikitext(content), meta,
            wiki_title=wiki_title, store=store,
            post_id=post_id, url=url)
        _mddb_post("add", doc, timeout=30)
        return {"status": "delivered", "collection": MDDB_LESSONS,
                "key": slug}
    except Exception as e:
        return {"status": "failed", "reason": str(e)[:300]}


def _lesson_mddb_delete(slug: str):
    """Mirror-side delete for op=delete — best effort, receipt only."""
    try:
        _mddb_post("delete", {"collection": MDDB_LESSONS, "key": slug,
                              "lang": "en"}, timeout=30)
        return {"status": "deleted", "collection": MDDB_LESSONS,
                "key": slug}
    except Exception as e:
        return {"status": "failed", "reason": str(e)[:300]}


def _lesson_publish_mirror(ev: dict, env: dict) -> dict:
    """chaba-lessons mirror for kind=lesson events delivered through the
    /publish wiki-education sink (WikiLessonSink.on_delivered). do_lesson
    dual-writes already; this closes the gap for callers that publish
    straight to Education: — wiki-lesson-migrate --apply and explicit
    sinks=["wiki-education"] — which previously landed wiki pages with
    NO mirror doc (card lessons-mddb-mirror-thin). ev is the sink's
    post-merge event, so preserved meta rides along on sparse re-files.
    The slug formula matches do_lesson/_lesson_from_wiki_page so the
    doc upserts the same key the door would."""
    meta = dict(ev.get("meta") or {})
    topic = str(meta.get("topic") or ev.get("title") or "").strip()
    if not topic:
        raise ValueError("lesson mirror needs meta.topic or title")
    slug = "lesson-" + hashlib.md5(
        topic.lower().encode()).hexdigest()[:12]
    wiki_title = str(meta.get("wiki_title") or "").strip() or \
        pub.lesson_wiki_title(topic)
    fmt = str(meta.get("format") or "html").strip().lower()
    if fmt not in ("html", "wikitext"):
        fmt = "html"
    return _lesson_mddb_write(
        slug, topic, str(meta.get("level") or "intro"),
        str(meta.get("lesson_source") or meta.get("source")
            or ev.get("source") or "chat"),
        ev.get("body") or "", meta,
        wiki_title=wiki_title,
        url=_wiki_page_url(env, wiki_title), store="wiki", fmt=fmt)


def _lesson_wiki_write(topic: str, level: str, source: str,
                       content: str, meta: dict, fmt: str = "html"):
    """Education: dual-write behind WIKI_EDUCATION_WRITE=dual in the wiki
    env file (card wiki-member-knowledge-surface-migrate-wp-3a1cf2).
    A wiki failure never fails the WP write: the WP lesson ledger is
    still canonical in dual mode and the miss reports on the response."""
    mode, env = _lesson_write_env()
    if mode != "dual":
        return None
    sink, _api = _wiki_lesson_sink(env)
    if sink is None:
        return {"status": "skipped", "reason": "wiki creds incomplete"}
    try:
        r = sink.publish(_lesson_event(topic, level, source,
                                       content, meta, fmt))
        return {"status": "delivered", **r}
    except Exception as e:
        return {"status": "failed", "reason": str(e)[:300]}


def _wiki_page(api_url: str, opener, title: str):
    """One page -> {title, wikitext, modified}, or None when it doesn't
    exist."""
    r = _wiki_api_call(
        api_url, opener,
        {"action": "query", "titles": title, "prop": "revisions",
         "rvslots": "main", "rvprop": "content|timestamp",
         "format": "json"})
    for p in (r.get("query", {}).get("pages") or {}).values():
        if "missing" in p:
            return None
        rev = (p.get("revisions") or [{}])[0]
        return {"title": p.get("title") or title,
                "wikitext": (rev.get("slots") or {})
                            .get("main", {}).get("*", ""),
                "modified": rev.get("timestamp", "")}
    return None


def _lesson_wiki_primary(body: dict, frm: str, slug: str, topic: str,
                         level: str, source: str, content: str,
                         meta: dict, th_ok: bool, thai_free: bool,
                         env: dict, fmt: str = "html") -> dict:
    """WIKI_EDUCATION_WRITE=wiki — Education: is the ONLY store; the WP
    CPT is never touched. Same semantics as the WP path: upsert by
    wiki_title (the slug-equivalent — a re-asked topic resolves to the
    same page via lesson_wiki_title), learned_at/next_review/status
    preserved from the existing page on re-file, no_th carried when a
    Thai-free re-file meets a prior exemption, explicit next_review
    wins. There is no second store to hide a failure behind, so a wiki
    error raises (502) instead of degrading to a receipt field."""
    sink, api = _wiki_lesson_sink(env)
    if sink is None:
        raise UpstreamError(
            "WIKI_EDUCATION_WRITE=wiki but wiki credentials are "
            "incomplete — no fallback store for the lesson")
    wiki_title = pub.lesson_wiki_title(topic)
    opener, _csrf = _wiki_login(api, env)
    page = _wiki_page(api, opener, wiki_title)
    action = "created"
    if page is not None:
        action = "updated"
        old_meta = ((_lesson_from_wiki_page(page) or {}).get("meta")
                    or {})
        # preserve first-learn provenance + review state on re-file
        # (identical rule to the WP branch; explicit next_review is the
        # spaced-review advance override — KNB-0830)
        override_review = str(body.get("next_review") or "").strip()
        for k in ("learned_at", "next_review", "status"):
            if k == "next_review" and override_review:
                meta[k] = override_review
            elif old_meta.get(k):
                meta[k] = old_meta[k]
        if thai_free and old_meta.get("no_th"):
            meta["no_th"] = True
    r = sink.publish(_lesson_event(topic, level, source, content, meta,
                                   fmt))
    return {"message": f"{action} {slug} ({wiki_title})",
            "slug": slug, "wiki_title": wiki_title,
            "url": _wiki_page_url(env, wiki_title),
            "wiki": {"status": "delivered", **r},
            "mddb": _lesson_mddb_write(
                slug, topic, level, source, content, meta,
                wiki_title=wiki_title,
                url=_wiki_page_url(env, wiki_title), fmt=fmt),
            "action": action, "th": th_ok, "store": "wiki"}


def do_lesson(body: dict, frm: str) -> dict:
    """/lesson — the remote write half of the lesson-capture duty: upsert
    the WP lesson CPT by topic slug (re-asked topics update in place, WP
    upserts by slug), append the Thai section unless no_th, and preserve
    first-learn provenance + review state on re-file. Identical semantics
    to the old lesson-add.py — which is now a thin client of this door.

    Write store follows WIKI_EDUCATION_WRITE in the wiki env file:
    off = WP only; dual = WP + Education: page (same merged meta);
    wiki = wiki-primary — the Education: page is the ONLY store, the
    WP CPT is not touched and the result carries wiki_title instead of
    post_id (rollback = flag back to dual).

    op:"touch" — bump the WP modified timestamp of every lesson (or the
    slugs given) without touching content, so admin sort-by-last-modified
    reflects re-files (Tony 2026-10-24; WP only auto-bumps modified when
    content bytes change).

    format:"wikitext" — content is already wikitext (e.g. op:get
    source=wiki output re-filed verbatim): the Education: sink stores
    it as-is and the MDDB mirror skips html_to_wikitext. Default 'html'
    is the lesson-add contract."""
    if body.get("op") in ("touch", "list", "get", "delete"):
        if body.get("op") == "touch":
            return _touch_lessons(body, frm)
        if body.get("op") == "delete":
            mode, _wenv = _lesson_write_env()
            if mode == "wiki":
                return _delete_lesson_wiki(body, frm)
            return _delete_lesson(body, frm)
        return _read_lessons(body, frm)
    topic = str(body.get("topic") or "").strip()
    if not topic:
        raise ValueError("topic required")
    level = str(body.get("level") or "intro").strip()
    if level not in LESSON_LEVELS:
        raise ValueError(f"level must be one of {sorted(LESSON_LEVELS)}")
    source = str(body.get("source") or "chat").strip()
    if source not in LESSON_SOURCES:
        raise ValueError(f"source must be one of {sorted(LESSON_SOURCES)}")
    content = str(body.get("content") or "").strip()
    if not content:
        raise ValueError("content required")
    # format=wikitext: content is already wikitext (e.g. a lesson read
    # back via op:get source=wiki) — the wiki sink stores it verbatim
    # and the MDDB mirror skips html_to_wikitext. Default 'html' is the
    # lesson-add contract. The WP CPT leg has no wikitext renderer, so
    # in dual/off modes a wikitext body lands there raw (wiki-primary
    # mode never touches WP).
    fmt = str(body.get("format") or "html").strip().lower()
    if fmt not in ("html", "wikitext"):
        raise ValueError("format must be 'html' or 'wikitext'")
    slug = "lesson-" + hashlib.md5(
        topic.lower().encode()).hexdigest()[:12]
    th_ok = False
    if not body.get("no_th"):
        th = _gemini_thai(content)
        if th:
            if fmt == "wikitext":
                content += ("\n----\n=== ไทย ===\n"
                            + pub.html_to_wikitext(th))
            else:
                content += "\n<hr>\n<h3>ไทย</h3>\n" + th
            th_ok = True
    today = str(date.today())
    meta = {"topic": topic[:160], "level": level, "source": source,
            "learned_at": today,
            "next_review": str(body.get("next_review") or "").strip()
            or str(date.today() + timedelta(days=7)),
            "status": str(body.get("status") or "open").strip()[:40],
            "updated": today}
    # Persist intentional no-Thai (card
    # education-maintenance-consolidated-report; the lesson-polish job's
    # documented gap): meta.no_th marks a Thai-free lesson filed on
    # purpose, so audits tell '--no-th intent' from 'missing
    # translation'. Only when the write both skips Thai AND lands
    # Thai-free — polish passes set no_th to preserve an existing Thai
    # section and must not mark the lesson exempt.
    thai_free = not re.search(r"[\u0e00-\u0e7f]", content)
    if body.get("no_th") and thai_free:
        meta["no_th"] = True
    write_mode, wenv = _lesson_write_env()
    if write_mode == "wiki":
        # cutover mode (card wiki-education-write-cutover-make-wiki-t-
        # 7f2e7d): Education: is the only store — no WP post at all.
        # Rollback = flag back to dual.
        return _lesson_wiki_primary(body, frm, slug, topic, level,
                                    source, content, meta, th_ok,
                                    thai_free, wenv, fmt=fmt)
    payload = {"title": f"Education — {topic}"[:160], "slug": slug,
               "status": "private", "content": content, "meta": meta}
    hits = wp_api(f"/wp/v2/lesson&slug={slug}&status=private")
    if isinstance(hits, list) and hits:
        pid = hits[0]["id"]
        old_meta = hits[0].get("meta", {})
        # preserve first-learn provenance + review state on re-file
        # (unless an explicit next_review override is given — advance the
        # spaced-review date after a review pass; KNB-0830)
        override_review = str(body.get("next_review") or "").strip()
        for k in ("learned_at", "next_review", "status"):
            if k == "next_review" and override_review:
                meta[k] = override_review
            elif old_meta.get(k):
                meta[k] = old_meta[k]
        # a re-file that lands Thai-free again keeps a prior exemption
        # even when this write didn't ask for no_th (e.g. a Thai
        # backfill attempt whose translation failed upstream)
        if thai_free and old_meta.get("no_th"):
            meta["no_th"] = True
        # explicit modified bump — WP only auto-updates it when content
        # bytes change; re-filed lessons with identical content kept the
        # ORIGINAL date, so admin sort-by-last-modified was useless
        # (Tony 2026-10-24).
        now_iso = datetime.now(timezone.utc).replace(
            microsecond=0).isoformat()
        payload["modified"] = now_iso
        r = wp_api(f"/wp/v2/lesson/{pid}", payload)
        action = "updated"
    else:
        r = wp_api("/wp/v2/lesson", payload)
        action = "created"
    result = {"message": f"{action} {slug} (post {r.get('id')})",
              "slug": slug, "post_id": r.get("id"), "action": action,
              "th": th_ok}
    result["mddb"] = _lesson_mddb_write(
        slug, topic, level, source, content, meta,
        wiki_title=pub.lesson_wiki_title(topic),
        post_id=r.get("id"), store="wp", fmt=fmt)
    wiki = _lesson_wiki_write(topic, level, source, content, meta, fmt)
    if wiki is not None:
        result["wiki"] = wiki
    return result


def do_lesson_topics(body: dict = None, frm: str = "?") -> dict:
    """/lesson {op:"topics"} — READ op on the write door: the lesson
    store's existing topic titles + slugs so callers (lesson-miner
    classify, bench agents) can reuse names instead of forking slugs —
    the turn-3 store-awareness fix. WP keeps the creds here; callers
    hold none. source=wiki lists the Education: namespace; unset
    follows the write flag (post-cutover the store-awareness list must
    name the topics the write will upsert into)."""
    body = body or {}
    source = str(body.get("source") or "").strip().lower()
    if not source:
        mode, _wenv = _lesson_write_env()
        source = "wiki" if mode == "wiki" else "wp"
    if source == "wiki":
        r = _read_lessons_wiki({"op": "list"}, frm)
        out = [{"topic": l["topic"], "slug": l["slug"],
                "wiki_title": l["wiki_title"]}
               for l in r.get("lessons") or []]
        return {"message": f"{len(out)} lesson topics", "topics": out,
                "source": "wiki"}
    if source != "wp":
        raise ValueError("source must be wp or wiki")
    out = []
    page = 1
    while page <= 5:                    # hard cap 500 lessons
        hits = wp_api(f"/wp/v2/lesson&status=private&per_page=100"
                      f"&page={page}&_fields=slug,title,meta")
        if not isinstance(hits, list) or not hits:
            break
        for h in hits:
            topic = ((h.get("meta") or {}).get("topic")
                     or (h.get("title") or {}).get("rendered", "")
                     .replace("Education — ", "").strip())
            out.append({"topic": topic, "slug": h.get("slug", "")})
        if len(hits) < 100:
            break
        page += 1
    return {"message": f"{len(out)} lesson topics", "topics": out,
            "source": "wp"}


JOB_STATUSES = {"queued", "claimed", "running", "done", "failed",
                "stalled", "cancelled"}
JOB_META_KEYS = ("kind", "status", "host", "pack", "runner",
                 "result_ref", "error", "updated", "event_id")
JOB_COMMS_CAP = 200
JOB_FROM_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")

# Lifecycle contract (OPS-0923, docs/kb/job-package-status-sop.md):
# nest_job is the Drive-queue mirror — status writes must follow the
# SOP transition map. Same-status rewrites and writes with no status
# are always allowed (idempotent mirror + comms-only updates); a prior
# status outside the map (legacy/garbage meta) imposes no constraint.
# Terminal states only exit through `queued` (explicit requeue) or
# `failed` (a falsely-done job corrected honestly) — never a silent
# resurrection back into claimed/running.
JOB_TRANSITIONS = {
    "queued":    {"claimed", "running", "done", "failed",
                  "stalled", "cancelled"},
    "claimed":   {"running", "done", "failed", "stalled",
                  "cancelled", "queued"},
    "running":   {"done", "failed", "stalled", "cancelled", "queued"},
    "stalled":   {"claimed", "running", "queued", "done",
                  "failed", "cancelled"},
    "failed":    {"claimed", "running", "queued", "done",
                  "stalled", "cancelled"},
    "done":      {"queued", "failed"},
    "cancelled": {"queued", "failed"},
}


def _job_evidence_refs(v) -> list:
    """evidence: str | list[str] -> clean ref list (cap 20)."""
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    return [str(x).strip()[:300] for x in v if str(x).strip()][:20]


def _job_truthy(v) -> bool:
    return v is True or str(v).strip().lower() in (
        "1", "true", "yes", "verified")


def _job_verified_claim(*srcs) -> bool:
    """Explicit verification signal — verified/artifact_verified flag or
    confidence=verified on any of the given dicts (body, body.meta,
    stored meta)."""
    for src in srcs:
        if not isinstance(src, dict):
            continue
        for k in ("verified", "artifact_verified"):
            if _job_truthy(src.get(k)):
                return True
        if str(src.get("confidence") or "").strip().lower() == "verified":
            return True
    return False


def _job_done_evidence(body: dict, meta: dict) -> bool:
    """Terminal-done evidence gate (OPS-0923): a `done` write must show
    the artifact was verified — evidence[] refs, an explicit verified
    flag, or confidence=verified. result_ref is the durable pointer;
    this is the proof someone checked it."""
    extra = body.get("meta")
    srcs = [body, extra if isinstance(extra, dict) else {}, meta]
    for src in srcs:
        if _job_evidence_refs(src.get("evidence")):
            return True
    return _job_verified_claim(*srcs)


def job_actor(body: dict, ident: str) -> str:
    """/job writers are daemons (queue-mgr, pack runners) — allow ACTORS
    plus host/daemon names, defaulting to the verified caller identity."""
    frm = str(body.get("from") or "").strip() or ident
    if frm in ACTORS or JOB_FROM_RE.match(frm):
        return frm
    raise ValueError("from must be an actor or a host/daemon name")


def _job_by_slug(slug: str):
    hits = wp_api(f"/wp/v2/nest_job&slug={slug}"
                  "&status=private,archived&per_page=1")
    return hits[0] if isinstance(hits, list) and hits else None


def do_job(body: dict, frm: str) -> dict:
    """/job — nest_job CPT upsert: the Drive-queue mirror write for
    queue-mgr and pack runners. One post per job slug; status/meta merge;
    `comms` (or `note`) appends {at,from,text} to a JSON log in
    meta.comms; `parent` accepts a post id or a sibling job slug for
    job trees."""
    slug = str(body.get("slug") or "").strip()
    if not re.fullmatch(r"[a-z0-9-]{1,80}", slug):
        raise ValueError("slug must match [a-z0-9-]{1,80}")
    status = str(body.get("status") or "").strip()
    extra = body.get("meta")
    # meta.status is an alternate carrier for the same field (the
    # extra-meta merge below persists JOB_META_KEYS) — fold it into
    # `status` BEFORE the gates so it can't bypass them, and reject a
    # top-level/meta disagreement rather than silently picking one.
    meta_status = str(extra.get("status") or "").strip() \
        if isinstance(extra, dict) else ""
    if meta_status:
        if status and meta_status != status:
            raise ValueError(
                "conflicting status: top-level status and "
                "meta.status disagree")
        status = status or meta_status
    if status and status not in JOB_STATUSES:
        raise ValueError(f"status must be one of {sorted(JOB_STATUSES)}")
    parent = body.get("parent")
    pid = 0
    if parent not in (None, "", 0):
        if isinstance(parent, int) or str(parent).isdigit():
            pid = int(parent)
        else:
            pslug = str(parent).strip()
            if not re.fullmatch(r"[a-z0-9-]{1,80}", pslug):
                raise ValueError("parent must be a post id or job slug")
            hit = _job_by_slug(pslug)
            if not hit:
                raise ValueError(f"no parent job {pslug}")
            pid = hit["id"]

    existing = _job_by_slug(slug)
    meta = dict(existing.get("meta") or {}) if existing else {}

    # Outbox idempotency (card chaba-phone-store-forward): the phone's
    # durable outbox stamps each queued write with `idem`; a flush replay
    # after a lost response must not double-append the comms line. The
    # stamp rides the log entry as `req` — same convention as /comment's
    # request_id dedupe.
    idem = str(body.get("idem") or "").strip()[:80]
    if idem:
        try:
            prior_log = json.loads(str(meta.get("comms") or "[]"))
        except Exception:
            prior_log = []
        if isinstance(prior_log, list) and any(
                isinstance(e, dict) and e.get("req") == idem
                for e in prior_log):
            return {"message": f"deduped nest_job {slug}",
                    "slug": slug, "deduped": True,
                    "post_id": (existing or {}).get("id")}

    # Lifecycle contract (OPS-0923): transitions follow JOB_TRANSITIONS;
    # terminal `done` additionally requires a durable result_ref plus
    # verified artifact evidence — a bare status=done is rejected.
    prior = str(meta.get("status") or "").strip()
    if status and status != prior and prior in JOB_TRANSITIONS \
            and status not in JOB_TRANSITIONS[prior]:
        raise ValueError(
            f"invalid transition {prior} -> {status} for nest_job "
            f"{slug} (allowed from {prior}: "
            f"{sorted(JOB_TRANSITIONS[prior] | {prior})})")
    if status == "done":
        ref = str(body.get("result_ref")
                  or meta.get("result_ref") or "").strip()
        if not ref and isinstance(extra, dict):
            ref = str(extra.get("result_ref") or "").strip()
        if not ref:
            raise ValueError(
                "status=done requires result_ref — a durable pointer "
                "to the verified result")
        if not _job_done_evidence(body, meta):
            raise ValueError(
                "status=done requires verified artifact evidence — "
                "evidence[] refs, verified:true, or confidence=verified")

    note_text = str(body.get("comms") or body.get("note") or "").strip()
    if note_text:
        try:
            log = json.loads(str(meta.get("comms") or "[]"))
            if not isinstance(log, list):
                log = []
        except Exception:
            log = []
        entry = {"at": now(), "from": frm, "text": note_text[:500]}
        if idem:
            entry["req"] = idem
        log.append(entry)
        meta["comms"] = json.dumps(log[-JOB_COMMS_CAP:], ensure_ascii=False)
    for k in JOB_META_KEYS:
        v = body.get(k)
        if v is not None and str(v).strip() != "":
            meta[k] = str(v)[:300]
    if isinstance(extra, dict):
        for k, v in extra.items():
            k = str(k)
            if k in JOB_META_KEYS and str(v).strip():
                meta[k] = str(v)[:300]
    # evidence/verification ride meta for the reconciler + auditors —
    # result_ref is the pointer, these are the proof it was checked
    ev_refs = _job_evidence_refs(body.get("evidence"))
    if not ev_refs and isinstance(extra, dict):
        ev_refs = _job_evidence_refs(extra.get("evidence"))
    if ev_refs:
        meta["evidence"] = " ".join(ev_refs)[:300]
    if _job_verified_claim(body, extra if isinstance(extra, dict) else {}):
        meta["artifact_verified"] = "true"
    meta["updated"] = datetime.now(timezone.utc).isoformat(
        timespec="seconds")
    title = str(body.get("title") or "").strip()
    payload = {"slug": slug, "status": "private", "meta": meta}
    if title or not existing:
        payload["title"] = title or f"nest job {slug}"
    if pid:
        payload["parent"] = pid
    if existing:
        r = wp_api(f"/wp/v2/nest_job/{existing['id']}", payload)
        action = "updated"
    else:
        r = wp_api("/wp/v2/nest_job", payload)
        action = "created"
    return {"message": f"{action} nest_job {slug} (post {r.get('id')})",
            "slug": slug, "post_id": r.get("id"), "action": action}


def _nest_jobs(slug: str = "", limit: int = 200,
               comms: bool = False) -> dict:
    """Read-only nest_job CPT listing — the mirror side of the queue
    contract, for reconciliation/audit (OPS-0923). Status/meta only;
    the bulky comms log is stripped unless explicitly requested."""
    route = ("/wp/v2/nest_job?per_page=100&status=private,archived"
             "&_fields=id,slug,title,modified,meta")
    if slug:
        route += "&slug=" + urllib.parse.quote(slug, safe="")
    out, page = [], 1
    while len(out) < limit and page <= 10:
        hits = wp_api(f"{route}&page={page}")
        if not isinstance(hits, list) or not hits:
            break
        for h in hits:
            meta = dict(h.get("meta") or {})
            if not comms:
                meta.pop("comms", None)
            out.append({"id": h.get("id"), "slug": h.get("slug"),
                        "title": (h.get("title") or {}).get("rendered", ""),
                        "modified": h.get("modified"),
                        "status": meta.get("status"),
                        "meta": meta})
        if len(hits) < 100:
            break
        page += 1
    return {"count": len(out), "jobs": out[:limit]}


def _dashed_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] \
        .strip("-") or "item"


def do_inbox(body: dict, frm: str) -> dict:
    """/inbox — a focus-inbox entry as an endpoint: agents park ideas
    without a repo checkout. Same atomic write + queued commit as
    cards; runs under the card flock."""
    text = str(body.get("text") or "").strip()
    if not text:
        raise ValueError("text required")
    label = str(body.get("label") or body.get("title") or "").strip() \
        or " ".join(text.split())[:80]
    pri = str(body.get("priority") or "medium").strip()
    if pri not in PRIORITIES:
        raise ValueError(f"priority must be one of {sorted(PRIORITIES)}")
    tags = body.get("tags")
    if tags is not None and not isinstance(tags, list):
        raise ValueError("tags must be a list")
    par = body.get("safe_to_parallel")
    if isinstance(par, dict):
        safe_par = {"value": bool(par.get("value")),
                    "reason": str(par.get("reason") or "")[:200]}
    else:
        safe_par = {"value": bool(par),
                    "reason": str(body.get("parallel_reason") or "")[:200]}
    subtasks = []
    for s in (body.get("subtasks") or [])[:20]:
        if isinstance(s, dict):
            subtasks.append({"label": str(s.get("label") or "")[:200],
                             "status": str(s.get("status")
                                           or "not_started")[:20]})
        else:
            subtasks.append({"label": str(s)[:200],
                             "status": "not_started"})
    ts = datetime.now(timezone(timedelta(hours=7)))
    entry = {
        "title": label[:120],
        "subtitle": str(body.get("subtitle")
                        or "Focus inbox item")[:160],
        "icon": str(body.get("icon") or "inbox")[:40],
        "focus": {
            "label": label[:120],
            "text": text[:4000],
            "priority": pri,
            "status": "draft",
            "tags": [str(t)[:40] for t in tags or []][:20],
            "missing_info": [str(m)[:200] for m in
                             (body.get("missing_info") or [])][:10],
            "safe_to_parallel": safe_par,
            "subtasks": subtasks,
        },
        "ownership": {
            "owner": str(body.get("owner") or "tony")[:40],
            "session": "",
            "locked": False,
            "lock_reason": "",
        },
        "source": {
            "session": str(body.get("session") or "")[:80],
            "date": ts.date().isoformat(),
        },
    }
    slug = _dashed_slug(label)
    p = INBOX_DIR / f"{ts.strftime('%Y-%m-%d-%H%M%S')}-{slug}.yml"
    if p.exists():   # same-second collision — hash disambiguates
        h = hashlib.sha1(text.encode()).hexdigest()[:6]
        p = INBOX_DIR / f"{ts.strftime('%Y-%m-%d-%H%M%S')}-{slug}-{h}.yml"
    out = yaml.safe_dump(entry, allow_unicode=True, sort_keys=False,
                         width=110)
    card_io.atomic_write_text(p, out)
    _queue_commit(p, _pending_label or f"inbox {slug}")
    return {"message": f"inbox item {p.name} filed", "file": p.name}


_crn_mod = None


def _crn():
    """scripts/ada/cms-report-note.py — lazy import so /report shares the
    session-log/managed-block/writer-contract logic instead of forking it
    (same pattern as _lab_decision)."""
    global _crn_mod
    if _crn_mod is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "cms_report_note", REPO / "scripts/ada/cms-report-note.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _crn_mod = mod
    return _crn_mod


def _meta_first(meta: dict, name: str) -> str:
    v = (meta or {}).get(name)
    if isinstance(v, list):
        return str(v[0]) if v else ""
    return str(v) if v else ""


def report_search(query: str, limit: int = 10) -> list:
    # /v1/search ignores 'query' (filter/list only) — relevance matching
    # goes through /v1/vector-search (card mddb-search-query-param-ignored).
    res = _mddb_post("vector-search",
                     {"collection": MDDB_PAGES, "query": query,
                      "topK": limit})
    items = res.get("results") if isinstance(res, dict) else res
    docs = []
    for it in items or []:
        d = (it.get("document") or it) if isinstance(it, dict) else {}
        if not isinstance(d, dict):
            continue
        docs.append({"slug": d.get("key"),
                     "title": _meta_first(d.get("meta"), "title"),
                     "updated": _meta_first(d.get("meta"), "updated"),
                     "score": it.get("score")
                     if isinstance(it, dict) else None})
    return docs[:limit]


def report_note_append(slug: str, text: str, lang: str) -> dict:
    try:
        return _crn().note(slug, text, lang)
    except (urllib.error.URLError, OSError) as e:
        raise UpstreamError(f"report note {slug} -> {e}")
    except SystemExit as e:
        raise ValueError(str(e))


def report_create_doc(slug: str, title: str, content_md: str,
                      meta_extra: dict, lang: str = "en") -> dict:
    """Create an ada-cms-pages doc honoring the writer contract — reuses
    cms-report-note's merged_meta (empty doc = contract defaults) so the
    create branch stays format-compatible with note-appended pages.
    `lang` is the MDDB doc lang — any BCP-47-ish code works (en, th, de,
    …); the store keys variants by (collection, key, lang)."""
    now_dt = datetime.now(timezone.utc)
    meta = _crn().merged_meta({}, slug, now_dt, now_dt.date().isoformat())
    if meta_extra:
        for k, v in meta_extra.items():
            meta[str(k)] = v if isinstance(v, list) else [str(v)]
    meta["lang"] = [lang]
    _mddb_post("add", {"collection": MDDB_PAGES, "key": slug, "lang": lang,
                       "contentMd": content_md, "meta": meta}, timeout=60)
    try:
        from lib.cms_index import regen_reports_index
        regen_reports_index(MDDB, written_by="board-api /report")
    except Exception as e:
        sys.stderr.write(f"board-api report index regen failed: {e}\n")
    return {"slug": slug}


def _read_wp_reports(body: dict, frm: str) -> dict:
    """mode=wp-list | wp-get — read side for the member-facing WP report
    CPT (usage-ledger class), needed by the wiki Reports: migration
    (card wiki-member-knowledge-surface-migrate-wp-3a1cf2). Distinct
    store from the MDDB dossiers the other modes serve — hence the
    wp- prefix. Runners hold no WP creds; the door reads for them."""
    mode = str(body.get("mode") or "").strip()
    if mode == "wp-list":
        hits = wp_api("/wp/v2/report&status=private,publish&per_page=100"
                      "&_fields=slug,title,modified,meta,status")
        out = []
        if isinstance(hits, list):
            for h in hits:
                m = h.get("meta") or {}
                out.append({"slug": h.get("slug"),
                            "title": (h.get("title") or {})
                            .get("rendered", ""),
                            "wp_status": h.get("status"),
                            "report_type": m.get("report_type", ""),
                            "period": m.get("period", ""),
                            "source_key": m.get("source_key", ""),
                            "modified": h.get("modified")})
        return {"reports": out, "count": len(out), "via": frm,
                "message": f"listed {len(out)} WP report CPT posts"}
    slug = str(body.get("slug") or "").strip()
    if not slug:
        raise ValueError("wp-get requires slug")
    hits = wp_api(f"/wp/v2/report&slug={slug}&status=private,publish")
    if not (isinstance(hits, list) and hits):
        raise ValueError(f"report not found: {slug}")
    h = hits[0]
    return {"slug": h.get("slug"),
            "title": (h.get("title") or {}).get("rendered", ""),
            "content": (h.get("content") or {}).get("rendered", ""),
            "meta": h.get("meta") or {}, "modified": h.get("modified"),
            "wp_status": h.get("status"), "via": frm,
            "message": f"get {slug}"}


# --- /memory write door (nesttools-door-mddb-writes, SEC-1911) -------------
# Policy files reload on mtime change so an SSOT edit lands without a
# service restart; a missing/unreadable file fails CLOSED (no rules ->
# every write refused).
_MEMORY_DOOR_CACHE = {}
MEMORY_OPS = {"put": "add", "delete": "delete"}
MEMORY_COLLECTION_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}")


def _door_yaml_file(path: Path):
    try:
        return yaml.load(path.read_text(), Loader=_YAML_LOAD) or {}
    except FileNotFoundError:
        return {}


def _door_cached(name: str, path: Path):
    try:
        mt = path.stat().st_mtime
    except OSError:
        mt = 0.0
    ent = _MEMORY_DOOR_CACHE.get(name)
    if not ent or ent[0] != mt:
        ent = (mt, _door_yaml_file(path) if mt else {})
        _MEMORY_DOOR_CACHE[name] = ent
    return ent[1]


def _door_policy() -> dict:
    return _door_cached("policy", MDDB_DOOR_POLICY)


def _bank_registry() -> dict:
    return _door_cached("banks", MEMORY_BANKS_FILE)


def _collection_bank(banks: dict, collection: str):
    """Reverse-resolve a raw collection name to its banks:-registry
    entry. Exact mddb_collection matches win; {instance} patterns are
    fnmatch globs evaluated in registry order."""
    exact = [(s, b) for s, b in banks.items()
             if str(b.get("mddb_collection") or "") == collection]
    if exact:
        return exact[0]
    for slug, b in banks.items():
        coll = str(b.get("mddb_collection") or "")
        if "{instance}" in coll:
            pat = coll.replace("{instance}", "*")
            if fnmatch.fnmatchcase(collection, pat):
                return slug, b
    return None, None


def _door_rule(policy: dict, collection: str):
    cols = policy.get("collections") or {}
    if collection in cols:
        return cols[collection]
    for pat, rule in cols.items():
        if pat != "default" and fnmatch.fnmatchcase(collection, pat):
            return rule
    return None


def _mddb_route(policy: dict, collection: str, fallback: str = "leader"):
    routes = policy.get("routes") or {}
    for pat, bank in routes.items():
        if pat != "default" and fnmatch.fnmatchcase(collection, pat):
            return str(bank)
    return str(routes.get("default") or fallback)


def _mddb_base(bank_name: str, policy: dict) -> str:
    banks = policy.get("mddb_banks") or {}
    spec = banks.get(bank_name)
    if not isinstance(spec, dict):
        raise ValueError(f"unknown mddb bank route: {bank_name}")
    return os.environ.get(str(spec.get("env") or ""),
                          str(spec.get("default") or "")).rstrip("/")


def do_memory(body: dict, frm: str) -> dict:
    """POST /memory — the mddb write door. Two target modes:

    bank=<slug>      — registry-governed (ssot.apps.ada-memory-banks.yml):
                       writable must be true, write_policy=confirmed
                       requires a confirmed:true assertion, and for
                       actor=ada `tool` must be in allowed_tools (the
                       in-lane ACL moved server-side).
    collection=<name> — reverse-resolved to a registry bank when one
                       claims it; otherwise governed by the `collections:`
                       rules in ssot.mddb-write-door.yml (door:
                       required|optional; unlisted -> refused).

    The door authenticates transport + validates shape/policy; lane
    tiers (confirm_token, speaker identity) remain in-lane until the
    signed actor envelope lands — same two-layer split as every other
    door."""
    op = str(body.get("op") or "").strip()
    if op not in MEMORY_OPS:
        raise ValueError("op must be put|delete")
    key = str(body.get("key") or "").strip()
    if not key or len(key) > 500:
        raise ValueError("key required (<=500 chars)")
    lang = str(body.get("lang") or "en").strip()[:10] or "en"
    collection = str(body.get("collection") or "").strip()
    bank_slug = str(body.get("bank") or "").strip()
    tool = str(body.get("tool") or "").strip()[:80]
    instance = str(body.get("instance") or "").strip()[:40]

    banks = (_bank_registry().get("banks") or {})
    entry = None
    if bank_slug:
        entry = banks.get(bank_slug)
        if entry is None:
            raise ValueError(f"unknown memory bank: {bank_slug}")
        coll = str(entry.get("mddb_collection") or "")
        if "{instance}" in coll:
            if not instance:
                raise ValueError(f"bank {bank_slug} requires instance")
            coll = coll.replace("{instance}", instance)
        if collection and collection != coll:
            raise ValueError("collection does not match bank")
        collection = coll
    elif not collection:
        raise ValueError("bank or collection required")
    if not MEMORY_COLLECTION_RE.fullmatch(collection):
        raise ValueError("bad collection name")

    if entry is None:
        bank_slug, entry = _collection_bank(banks, collection)

    policy = _door_policy()
    if entry is not None:
        if entry.get("writable") is not True:
            raise ValueError(
                f"{collection} refused: bank {bank_slug} writable=false")
        if (str(entry.get("write_policy") or "") == "confirmed"
                and body.get("confirmed") is not True):
            raise ValueError(
                f"{collection} refused: write_policy=confirmed requires "
                "confirmed:true")
        if frm == "ada":
            allowed = entry.get("allowed_tools") or []
            if tool not in allowed:
                raise ValueError(
                    f"{collection} refused: tool {tool or '<none>'!r} not "
                    f"in {bank_slug} allowed_tools")
        mddb_bank = _mddb_route(policy, collection)
    else:
        rule = _door_rule(policy, collection)
        if rule is None:
            raise ValueError(f"{collection} is not door-managed")
        if str(rule.get("door") or "none") not in ("required", "optional"):
            raise ValueError(
                f"{collection} writes are not door-managed "
                f"({rule.get('door') or 'none'})")
        if op not in (rule.get("ops") or []):
            raise ValueError(f"op {op} not allowed on {collection}")
        actors = rule.get("actors") or sorted(ACTORS)
        if frm not in actors:
            raise ValueError(f"{frm} may not write {collection}")
        mddb_bank = str(rule.get("bank")
                        or _mddb_route(policy, collection))

    payload = {"collection": collection, "key": key, "lang": lang}
    if op == "put":
        text = str(body.get("contentMd") or body.get("content") or "")
        meta = body.get("meta")
        if not text.strip() and not isinstance(meta, dict):
            raise ValueError("put needs contentMd or meta")
        payload["contentMd"] = text
        if isinstance(meta, dict):
            payload["meta"] = {
                str(k): (v if isinstance(v, list) else [v])
                for k, v in meta.items()}

    base = _mddb_base(mddb_bank, policy)
    res = _mddb_post_at(base, MEMORY_OPS[op], payload, timeout=60)
    sys.stderr.write(
        f"board-api /memory {op} {collection}/{key} bank={bank_slug or '-'} "
        f"tool={tool or '-'} instance={instance or '-'} via={frm}\n")
    return {"message": f"{op} {collection}/{key}",
            "collection": collection, "key": key, "op": op,
            "bank": bank_slug, "mddb_bank": mddb_bank,
            "upstream": res if isinstance(res, dict)
            else {"raw": str(res)[:200]}}


def do_report(body: dict, frm: str) -> dict:
    """/report — the report-integration duty as an endpoint. Callers
    search first (query → candidate slugs), then either note-append to an
    existing page (integrate) or create a new one (create). `mode` may be
    given explicitly; otherwise inferred from the fields present.
    mode=wp-list|wp-get reads the member-facing WP report CPT — a
    different store from the MDDB dossiers (see _read_wp_reports)."""
    mode = str(body.get("mode") or body.get("do") or "").strip()
    slug = str(body.get("slug") or "").strip()
    note_text = str(body.get("note") or "").strip()
    query = str(body.get("query") or "").strip()
    title = str(body.get("title") or "").strip()
    content_md = str(body.get("content_md") or body.get("content")
                     or "").strip()
    if mode in ("wp-list", "wp-get"):
        return _read_wp_reports(body, frm)
    if mode and mode not in ("search", "note", "create"):
        raise ValueError("mode must be search|note|create")
    if not mode:
        if slug and note_text:
            mode = "note"
        elif (slug or title) and content_md:
            mode = "create"
        elif query or title:
            mode = "search"
        else:
            raise ValueError(
                "report needs query | slug+note | title+content_md")
    if mode == "search":
        q = query or title
        if not q:
            raise ValueError("search needs query")
        cands = report_search(q)
        return {"message": f"{len(cands)} candidate page(s) for {q!r}",
                "candidates": cands}
    if mode == "note":
        if not re.fullmatch(REPORT_SLUG_RE, slug):
            raise ValueError("slug must match ^[a-z0-9-]{1,80}")
        if not note_text:
            raise ValueError("note required")
        lang = str(body.get("lang") or "en").strip()[:10]
        r = report_note_append(slug, note_text, lang)
        return {"message": f"noted {r['slug']}: {r['line']}",
                "slug": r["slug"], "updated": r.get("updated")}
    # create
    if not content_md:
        raise ValueError("content_md required")
    if slug and not re.fullmatch(REPORT_SLUG_RE, slug):
        raise ValueError("slug must match ^[a-z0-9-]{1,80}")
    if not slug:
        if not title:
            raise ValueError("create needs slug or title")
        slug = _dashed_slug(title)[:80]
    title = title or slug
    meta_extra = body.get("meta") if isinstance(body.get("meta"), dict) \
        else {}
    lang = str(body.get("lang") or "en").strip()[:10] or "en"
    r = report_create_doc(slug, title, content_md[:200000], meta_extra,
                          lang=lang)
    return {"message": f"created report page {r['slug']}",
            "slug": r["slug"]}


def do_opencode_command(body: dict, frm: str) -> dict:
    """/opencode-command — the narrow OpenCode command publisher (card
    ada-opencode-command-publisher-20261108). All path/git/shape logic
    lives in opencode_command.py behind a fixed COMMANDS allowlist; this
    door only adds the writer-pipeline commit hook and actor audit.
    publish -> canonical write in the served checkout + _queue_commit
    (kanban-commit safe-pull+push lands it upstream); sync -> fixed-argv
    ssh/local atomic copy + sha verify."""
    try:
        res = opc.handle(
            body,
            commit_hook=lambda p: _queue_commit(
                p, f"opencode-command "
                   f"{str(body.get('name') or 'ada')}"))
    except opc.PublishError as e:
        raise UpstreamError(str(e))
    res["actor"] = frm
    return res


# --- /publish — provider-neutral publication door ---------------------------
# One canonical PublicationEvent fans out to sink adapters (see
# scripts/board/publication.py for schema/policy/outbox). Each adapter
# below translates the event into the SAME writer call the compat
# endpoint uses — WP (nest_job/lesson/news), mddb report dossier,
# telegram relay, card comms audit, json ledger are peer adapters.


def _pub_job_send(ev: dict, frm: str) -> dict:
    """progress|milestone|alert -> nest_job live execution state.

    OPS-0923 contract: the sink fires only for an explicit `job` ref —
    card/project-scoped events audit via the board sink and must never
    mint or complete a nest_job post. Status is never implied by the
    event kind beyond liveness hints: progress->running, alert->stalled,
    milestone->no status change (a milestone is a checkpoint, not
    terminal evidence). meta.job_status is the explicit override; a
    `done` assertion still hits do_job's result_ref + verified-artifact
    gate, and contract rejections surface as Skip (never retried)."""
    slug = ev["job"]
    if not slug:
        raise pub.Skip("job sink needs an explicit job ref "
                       "(card/project events are not nest jobs)")
    meta = ev.get("meta") or {}
    status = str(meta.get("job_status") or
                 {"progress": "running",
                  "alert": "stalled"}.get(ev["kind"], ""))
    body = {"slug": slug, "title": ev["title"],
            "comms": ev["body"] or ev["title"],
            "kind": str(meta.get("job_kind") or ev["kind"]),
            "event_id": ev["event_id"]}
    if status:
        body["status"] = status
    if ev["evidence"]:
        body["evidence"] = ev["evidence"]
        body["result_ref"] = ev["evidence"][0]
    if ev["confidence"] == "verified":
        body["verified"] = True
    if ev["kind"] == "alert":
        body["error"] = ev["title"][:300]
    if ev["parent"]:
        body["parent"] = ev["parent"]
    for k in ("host", "pack", "runner"):
        if meta.get(k):
            body[k] = str(meta[k])
    try:
        r = do_job(body, frm)
    except ValueError as e:
        raise pub.Skip(f"job status rejected: {e}")
    return {"ref": f"nest_job:{r['slug']}", "post_id": r.get("post_id"),
            "action": r["action"]}


def _pub_lesson_send(ev: dict, frm: str) -> dict:
    """lesson -> WP lesson CPT (Education — reusable knowledge)."""
    meta = ev.get("meta") or {}
    body = {"topic": str(meta.get("topic") or ev["title"]),
            "content": ev["body"] or f"<p>{ev['title']}</p>"}
    for k in ("level", "next_review", "status"):
        if meta.get(k):
            body[k] = str(meta[k])
    if meta.get("lesson_source"):
        body["source"] = str(meta["lesson_source"])
    if meta.get("no_th"):
        body["no_th"] = True
    if str(meta.get("format") or "").strip().lower() == "wikitext":
        body["format"] = "wikitext"
    r = do_lesson(body, frm)
    return {"ref": f"lesson:{r['slug']}", "post_id": r.get("post_id"),
            "wiki_title": r.get("wiki_title"), "action": r["action"],
            "th": r.get("th")}


def _pub_report_send(ev: dict, frm: str) -> dict:
    """report|milestone -> project dossier (ada-cms-pages note)."""
    slug = ev["project"] or str(
        (ev.get("meta") or {}).get("report_slug") or "")
    if not slug:
        raise pub.Skip("report sink needs a project ref (dossier slug)")
    line = ev["title"]
    if ev["body"]:
        line += f" — {ev['body'][:160]}"
    line += f" [{ev['event_id']}]"
    r = do_report({"slug": slug, "note": line}, frm)
    return {"ref": f"report:{r['slug']}"}


def _pub_news_send(ev: dict, frm: str) -> dict:
    """news -> WP news CPT. Evidence rides inside content (news meta
    keys aren't REST-registered); visibility maps to the post status —
    members stays the private member surface, public flips to publish
    (validation already required confidence=verified for that)."""
    slug = "pub-" + ev["event_id"][4:]
    links = "".join(f'<li><a href="{e}">{e}</a></li>'
                    for e in ev["evidence"])
    content = (
        ev["body"] + "\n<h4>Evidence</h4><ul>" + links + "</ul>"
        f"<p><small>confidence: {ev['confidence']} · "
        f"source: {ev['source']} · event: {ev['event_id']}"
        "</small></p>")
    status = "publish" if ev["visibility"] == "public" else "private"
    hits = wp_api(f"/wp/v2/news&slug={slug}&status=private,publish")
    payload = {"title": ev["title"], "slug": slug, "status": status,
               "content": content}
    if isinstance(hits, list) and hits:
        r = wp_api(f"/wp/v2/news/{hits[0]['id']}", payload)
        action = "updated"
    else:
        r = wp_api("/wp/v2/news", payload)
        action = "created"
    return {"ref": f"news:{slug}", "post_id": r.get("id"),
            "action": action, "wp_status": status}


def _pub_board_send(ev: dict, frm: str) -> dict:
    """any kind -> card comms (operational audit trail)."""
    cid = ev["card"]
    if not cid:
        raise pub.Skip("board sink needs a card ref")
    global _pending_label
    _pending_label = f"publish {ev['event_id']}"
    # lock order WP_LOCK -> LOCK; no path takes LOCK then WP_LOCK, so
    # this nested take cannot deadlock.
    got = acquire_lock(LOCK, LOCK_WAIT_S)
    if got is None:
        raise pub.DeliveryError("board write lock saturated")
    lf, _w = got
    try:
        try:
            p = card_path(cid)
        except ValueError as e:
            raise pub.Skip(str(e))
        card = load(p)
        text = f"pub {ev['kind']}: {ev['title']}"
        if ev["body"]:
            text += f" — {ev['body'][:160]}"
        text += f" [{ev['event_id']}]"
        comms_add(card, frm, text)
        card["updated"] = now()
        save(p, card)
    finally:
        lf.close()
    return {"ref": f"card:{cid}"}


def _pub_sinks(frm: str) -> dict:
    """The adapter registry — WP is only one adapter among peers; the
    'json' ledger proves a second sink receives the same event."""
    sinks = {
        "job": pub.FuncSink(
            "job", surface="members",
            kinds=("progress", "milestone", "alert"),
            send=lambda ev: _pub_job_send(ev, frm)),
        "lesson": pub.FuncSink(
            "lesson", surface="members", kinds=("lesson",),
            send=lambda ev: _pub_lesson_send(ev, frm)),
        "report": pub.FuncSink(
            "report", surface="members",
            kinds=("report", "milestone"),
            send=lambda ev: _pub_report_send(ev, frm)),
        "news": pub.FuncSink(
            "news", surface="members", kinds=("news",),
            evidence_required=True,
            send=lambda ev: _pub_news_send(ev, frm)),
        "board": pub.FuncSink(
            "board", surface="private", kinds=pub.KINDS,
            send=lambda ev: _pub_board_send(ev, frm)),
        "telegram": pub.TelegramSink(PUB_TG_URL),
        "json": pub.JsonSink(PUB_STATE_DIR / "published.jsonl"),
    }
    try:
        wiki_env = _load_env_file(WIKI_ENV_FILE)
        wiki_host = wiki_env.get("WIKI_HOST", "").rstrip("/")
        if wiki_host.endswith("/v0"):
            wiki_host = wiki_host[:-3]
        wiki_api = (wiki_env.get("WIKI_API_URL") or
                    f"{wiki_host}/api.php").rstrip("/")
        if wiki_host and wiki_env.get("WIKI_USER") and \
                wiki_env.get("WIKI_PASSWORD"):
            sinks["wiki"] = pub.MediaWikiSink(
                wiki_api, wiki_env["WIKI_USER"], wiki_env["WIKI_PASSWORD"],
                template=wiki_env.get("WIKI_NEWS_TEMPLATE",
                                       "แม่แบบ:NewsReport"))
            sinks["wiki-private"] = pub.MediaWikiSink(
                wiki_api, wiki_env["WIKI_USER"], wiki_env["WIKI_PASSWORD"],
                template=wiki_env.get("WIKI_NEWS_TEMPLATE",
                                       "แม่แบบ:NewsReport"),
                name="wiki-private", surface="private",
                namespace_prefix="PrivateNews:")
            sinks["wiki-education"] = pub.WikiLessonSink(
                wiki_api, wiki_env["WIKI_USER"], wiki_env["WIKI_PASSWORD"],
                template=wiki_env.get("WIKI_EDUCATION_TEMPLATE",
                                       "แม่แบบ:Education"),
                namespace_prefix=wiki_env.get("WIKI_EDUCATION_PREFIX",
                                              "Education:"),
                on_delivered=lambda ev: _lesson_publish_mirror(
                    ev, wiki_env))
            sinks["wiki-reports"] = pub.WikiReportSink(
                wiki_api, wiki_env["WIKI_USER"], wiki_env["WIKI_PASSWORD"],
                template=wiki_env.get("WIKI_REPORT_TEMPLATE",
                                       "แม่แบบ:Report"),
                namespace_prefix=wiki_env.get("WIKI_REPORT_PREFIX",
                                              "Reports:"))
    except (OSError, KeyError):
        # Optional sink: the news event still follows the configured routes
        # and the missing wiki credentials remain a service-host concern.
        pass
    return sinks


def do_wp_comment(body: dict, frm: str) -> dict:
    """POST /wp-comment — the comment->work loop-close door (card
    lesson-comments-dev-board). An agent that actioned a member comment
    replies IN-THREAD under its own WP identity; wp-comment-sync skips
    agent-authored comments so the reply is never re-routed into a new
    card.

    {post|post_id, parent?, content|text, as: devin|ada|chaba}
    `parent` threads the reply under the member comment id.
    devin/ada callers may only post `as` themselves; chaba/tony (and
    'local' loopback jobs like wp-comment-sync) may use any configured
    identity. `status:"approve"` is requested explicitly — a WP user
    without moderate_comments gets a 403 instead of a silent hold, so
    the caller learns the provisioning is missing."""
    post_id = body.get("post", body.get("post_id"))
    try:
        post_id = int(post_id)
    except (TypeError, ValueError):
        raise ValueError("post (int WP post id) required")
    content = str(body.get("content") or body.get("text") or "").strip()
    if not content:
        raise ValueError("content required")
    agent = str(body.get("as") or body.get("identity") or ""
                ).strip().lower()
    if agent not in WP_AGENT_IDENTITIES:
        raise ValueError(
            f"as must be one of {sorted(WP_AGENT_IDENTITIES)}")
    if frm in ("devin", "ada") and agent != frm:
        raise ValueError(f"from={frm} may only reply as '{frm}'")
    payload = {"post": post_id, "content": content,
               "status": "approve"}
    if body.get("parent"):
        payload["parent"] = int(body["parent"])
    r = wp_api("/wp/v2/comments", payload, agent=agent)
    cid = r.get("id") if isinstance(r, dict) else None
    return {"message": f"comment {cid} posted on post {post_id} "
                       f"as {agent}",
            "comment_id": cid, "post_id": post_id, "as": agent,
            "status": r.get("status") if isinstance(r, dict) else None,
            "link": r.get("link") if isinstance(r, dict) else None}


# --- /wp — the wp-boards content door (card nesttools-door-wp-cms-writes)
# Every agent-facing WP read/write goes through here so lanes (ada-voice
# tools.d writers, cms_publish_page/cms_edit, trip-calendar.py) never
# hold wp-boards.env — the same rule /lesson set for the lesson CPT,
# generalized to the member CMS surface. Post types are allowlisted to
# the agent-writable set; render_job joined 2026-12-07 (card
# cms-wp-client-door-bypass) so ada_render_video's ops log stops being
# the last tools.d wp_client write — its only "door" was the
# render-job-record.py CLI, unreachable from the voice lane. Types with
# real dedicated doors (lesson, nest_job, report, news, activity,
# ops_error, score, repeat_ask, xlate, bench, cam, ops-event) are
# refused — those writers stay on their own doors. Policy tiers
# (confirmed/owner_only) remain lane-side per the write-door audit's
# identity contract; the door enforces transport identity + payload
# shape.

WP_POST_TYPES = {"posts", "pages", "place", "trip", "render_job",
                 "expense", "contact", "reminder", "asset"}
WP_TYPE_ALIASES = {"post": "posts", "page": "pages"}
WP_WRITE_STATUSES = {"draft", "pending", "private", "publish", "trash"}
WP_READ_STATUSES = WP_WRITE_STATUSES | {"future", "any"}
WP_CONTENT_MAX = 200_000
WP_TITLE_MAX = 300
WP_META_MAX_KEYS = 40
WP_META_VALUE_MAX = 4000
WP_LIST_MAX = 100
WP_TAG_MAX = 10
WP_TAG_NAME_MAX = 100
WP_LIST_FIELDS = ("id,slug,title,status,date,modified,link,type,"
                  "parent,featured_media")
WP_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9\-_]{0,199}$")
WP_META_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,60}$")
WP_ORDERBY_RE = re.compile(r"^[a-z_]{1,30}$")
WP_MEDIA_MAX_BYTES = int(os.environ.get(
    "BOARD_API_WP_MEDIA_MAX_BYTES", str(15 * 1024 * 1024)))
WP_MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic", ".heif",
    ".pdf", ".mp4", ".mov", ".m4v", ".webm", ".mp3", ".m4a", ".wav",
    ".ogg", ".aac",
}
WP_OPS = {"get", "list", "tags", "create", "upsert", "update",
          "upload_media"}


def _wp_type(raw) -> str:
    """post_type arg -> WP REST base, allowlisted. Singular 'post'/'page'
    aliases normalize to the REST bases 'posts'/'pages'."""
    t = str(raw or "").strip().lower()
    t = WP_TYPE_ALIASES.get(t, t)
    if t not in WP_POST_TYPES:
        raise ValueError(
            f"post_type must be one of {sorted(WP_POST_TYPES)} "
            "(singular 'post'/'page' accepted) — lesson/nest_job/report/"
            "news/activity have their own doors")
    return t


def _wp_write_status(raw) -> str:
    s = str(raw or "").strip().lower()
    if s not in WP_WRITE_STATUSES:
        raise ValueError(
            f"status must be one of {sorted(WP_WRITE_STATUSES)}")
    return s


def _wp_read_status(raw, default: str = "any") -> str:
    s = str(raw or default).strip().lower()
    if s not in WP_READ_STATUSES:
        raise ValueError(
            f"status must be one of {sorted(WP_READ_STATUSES)}")
    return s


def _wp_slug(raw, required: bool = False) -> str:
    s = str(raw or "").strip().lower()
    if not s:
        if required:
            raise ValueError("slug required for op=upsert")
        return ""
    if not WP_SLUG_RE.match(s):
        raise ValueError(
            "slug must be [a-z0-9][a-z0-9-_] up to 200 chars")
    return s


def _wp_meta(raw) -> dict:
    """meta object -> validated string map. WP itself rejects meta keys
    the chaba-boards plugin didn't register (rest_invalid_meta) — the
    door checks shape only; registration stays the plugin's gate."""
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise ValueError("meta must be an object of string keys")
    if len(raw) > WP_META_MAX_KEYS:
        raise ValueError(f"meta exceeds {WP_META_MAX_KEYS} keys")
    out = {}
    for k, v in raw.items():
        k = str(k)
        if not WP_META_KEY_RE.match(k):
            raise ValueError(f"bad meta key {k!r}")
        if v is None:
            continue
        if isinstance(v, bool):
            v = "true" if v else "false"
        elif not isinstance(v, (str, int, float)):
            raise ValueError(f"meta {k} must be a scalar")
        v = str(v)
        if len(v) > WP_META_VALUE_MAX:
            raise ValueError(
                f"meta {k} exceeds {WP_META_VALUE_MAX} chars")
        out[k] = v
    return out


def _wp_paragraphs(text: str) -> str:
    """Plain text -> minimal HTML: blank-line blocks become <p>, single
    newlines become <br> — the wp_client.paragraphs contract the tools.d
    writers already assume."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        if not block.strip():
            continue
        inner = "<br>".join(
            ln.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;")
            for ln in block.strip().splitlines())
        out.append(f"<p>{inner}</p>")
    return "\n".join(out)


def _wp_content(body: dict):
    """-> HTML string, or None when the caller passed no content field
    (absent = unchanged on update; explicit '' clears)."""
    if "content_html" in body:
        html = str(body.get("content_html") or "")
        if len(html) > WP_CONTENT_MAX:
            raise ValueError(
                f"content_html exceeds {WP_CONTENT_MAX} chars")
        return html
    if "content" in body or "text" in body:
        text = str(body.get("content") or body.get("text") or "")
        if len(text) > WP_CONTENT_MAX:
            raise ValueError(
                f"content exceeds {WP_CONTENT_MAX} chars")
        return _wp_paragraphs(text) if text.strip() else ""
    return None


def _wp_tag_name(raw) -> str:
    s = str(raw or "").strip()
    if not s or len(s) > WP_TAG_NAME_MAX:
        raise ValueError(
            f"tag name must be 1-{WP_TAG_NAME_MAX} chars")
    return s


def _wp_find_tag(name: str) -> int | None:
    """Read-only tag lookup by slug — never creates (wp_read's rule)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        return None
    hits = wp_api("/wp/v2/tags&slug=" + urllib.parse.quote(slug) +
                  "&per_page=1")
    if isinstance(hits, list) and hits:
        return int(hits[0]["id"])
    return None


def _wp_ensure_tag(name: str) -> int:
    """Resolve a tag name to its id, creating it when missing — the
    wp.ensure_tag semantics the writers already rely on."""
    tid = _wp_find_tag(name)
    if tid:
        return tid
    try:
        r = wp_api("/wp/v2/tags", {"name": name})
        if isinstance(r, dict) and r.get("id"):
            return int(r["id"])
    except UpstreamError:
        pass  # rest_term_exists — the name lives under another slug
    hits = wp_api("/wp/v2/tags&search=" +
                  urllib.parse.quote(name) + "&per_page=20")
    if isinstance(hits, list):
        for t in hits:
            if str(t.get("name") or "").lower() == name.lower():
                return int(t["id"])
    raise UpstreamError(f"wp tag ensure failed for {name!r}")


def _wp_tag_ids(body: dict, ensure: bool = True):
    """tags=[names|ids] + person=name -> resolved WP tag ids.
    ensure=True creates missing tags (writes); ensure=False is the
    read-only lookup (a missing tag is a client error, never a create).
    Returns None when no tag fields were passed — distinguishes 'leave
    tags alone' from an explicit empty list."""
    names = []
    raw_tags = body.get("tags")
    if isinstance(raw_tags, str):
        raw_tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    for t in raw_tags or []:
        if isinstance(t, int):
            names.append(t)
        elif isinstance(t, str) and t.strip().isdigit():
            names.append(int(t.strip()))
        else:
            names.append(_wp_tag_name(t))
    person = str(body.get("person") or "").strip()
    if person:
        names.append(_wp_tag_name(person))
    if not names:
        return None
    if len(names) > WP_TAG_MAX:
        raise ValueError(f"too many tags (>{WP_TAG_MAX})")
    ids = []
    for n in names:
        if isinstance(n, int):
            ids.append(n)
        elif ensure:
            ids.append(_wp_ensure_tag(n))
        else:
            tid = _wp_find_tag(n)
            if not tid:
                raise ValueError(f"no wp tag {n!r}")
            ids.append(tid)
    return sorted(set(ids))


def _wp_write_payload(body: dict) -> dict:
    """Validated WP post payload. status is included only when the
    caller passed a non-empty value — updates must not silently demote
    a published post; creates get the private-first default applied by
    the caller."""
    payload: dict[str, Any] = {}
    if "title" in body:
        title = str(body.get("title") or "").strip()
        if len(title) > WP_TITLE_MAX:
            raise ValueError(f"title exceeds {WP_TITLE_MAX} chars")
        payload["title"] = title
    content = _wp_content(body)
    if content is not None:
        payload["content"] = content
    if body.get("status"):
        payload["status"] = _wp_write_status(body.get("status"))
    slug = _wp_slug(body.get("slug"))
    if slug:
        payload["slug"] = slug
    meta = _wp_meta(body.get("meta"))
    if meta:
        payload["meta"] = meta
    if body.get("parent") not in (None, ""):
        try:
            payload["parent"] = int(body["parent"])
        except (TypeError, ValueError):
            raise ValueError("parent must be a post id (int)")
        if payload["parent"] < 0:
            raise ValueError("parent must be >= 0")
    if body.get("featured_media") not in (None, ""):
        try:
            payload["featured_media"] = int(body["featured_media"])
        except (TypeError, ValueError):
            raise ValueError("featured_media must be a media id (int)")
        if payload["featured_media"] < 1:
            raise ValueError("featured_media must be >= 1")
    tags = _wp_tag_ids(body)
    if tags is not None:
        payload["tags"] = tags
    return payload


def _wp_id(body: dict) -> int:
    try:
        pid = int(body.get("id"))
    except (TypeError, ValueError):
        raise ValueError("id (int WP post id) required")
    if pid < 1:
        raise ValueError("id must be >= 1")
    return pid


def _wp_get(body: dict, frm: str) -> dict:
    ptype = _wp_type(body.get("post_type") or body.get("type"))
    pid = body.get("id")
    slug = _wp_slug(body.get("slug"))
    fields = str(body.get("fields") or "").strip()
    if fields and not re.match(r"^[a-zA-Z0-9_,]{1,400}$", fields):
        raise ValueError("fields must be a comma list of field names")
    # _fields goes on the route RAW (commas intact): wp_api's outer
    # quote() encodes them once; pre-encoding here double-encodes and
    # WP sees a literal "id%2Cslug" field name -> empty rows (found
    # live 2026-12-07, card cms-wp-client-door-bypass).
    fqs = ("&_fields=" + fields) if fields else ""
    if pid not in (None, ""):
        route = f"/wp/v2/{ptype}/{_wp_id(body)}{fqs}"
        r = wp_api(route)
        return {"message": f"got {ptype}/{pid}", "op": "get",
                "post_type": ptype, "post": r}
    if not slug:
        raise ValueError("get needs id or slug")
    hits = wp_api(f"/wp/v2/{ptype}&slug={urllib.parse.quote(slug)}"
                  f"&status=any&per_page=1{fqs}")
    if not (isinstance(hits, list) and hits):
        raise ValueError(f"no {ptype} with slug {slug!r}")
    return {"message": f"got {ptype}/{hits[0].get('id')}",
            "op": "get", "post_type": ptype, "post": hits[0]}


def _wp_list(body: dict, frm: str) -> dict:
    ptype = _wp_type(body.get("post_type") or body.get("type"))
    try:
        per_page = int(body.get("per_page") or 20)
    except (TypeError, ValueError):
        raise ValueError("per_page must be an int")
    fields = (str(body.get("fields") or "").strip()
              or WP_LIST_FIELDS)
    if not re.match(r"^[a-zA-Z0-9_,]{1,400}$", fields):
        raise ValueError("fields must be a comma list of field names")
    params: dict[str, Any] = {
        "per_page": max(1, min(per_page, WP_LIST_MAX)),
        "status": _wp_read_status(body.get("status")),
    }
    if body.get("page") not in (None, ""):
        try:
            params["page"] = int(body["page"])
        except (TypeError, ValueError):
            raise ValueError("page must be an int")
    for k in ("slug", "search", "parent", "author"):
        v = body.get(k)
        if v not in (None, ""):
            params[k] = v
    tags = _wp_tag_ids(body, ensure=False)
    # Comma-joined values (_fields, tags) go on the route RAW — see the
    # _wp_get note: urlencode + wp_api's outer quote() double-encodes
    # commas and WP sees a literal "a%2Cb" -> empty result sets.
    raw_params = ""
    if tags:
        raw_params += "&tags=" + ",".join(str(t) for t in tags)
    if fields:
        raw_params += "&_fields=" + fields
    orderby = str(body.get("orderby") or "").strip()
    if orderby:
        if not WP_ORDERBY_RE.match(orderby):
            raise ValueError("bad orderby")
        params["orderby"] = orderby
    order = str(body.get("order") or "").strip().lower()
    if order:
        if order not in ("asc", "desc"):
            raise ValueError("order must be asc|desc")
        params["order"] = order
    route = (f"/wp/v2/{ptype}&" + urllib.parse.urlencode(params)
             + raw_params)
    r = wp_api(route)
    rows = r if isinstance(r, list) else []
    return {"message": f"{len(rows)} {ptype}", "op": "list",
            "post_type": ptype, "count": len(rows), "posts": rows}


def _wp_tags_op(body: dict, frm: str) -> dict:
    params: dict[str, Any] = {
        "per_page": min(int(body.get("per_page") or 20), WP_LIST_MAX)}
    slug = str(body.get("slug") or "").strip()
    name = str(body.get("name") or "").strip()
    search = str(body.get("search") or "").strip()
    if slug:
        params["slug"] = slug
    elif name or search:
        params["search"] = name or search
    else:
        raise ValueError("tags needs slug, name, or search")
    r = wp_api("/wp/v2/tags&" + urllib.parse.urlencode(params))
    rows = r if isinstance(r, list) else []
    return {"message": f"{len(rows)} tag(s)", "op": "tags",
            "tags": rows}


def _wp_write(body: dict, frm: str, op: str) -> dict:
    ptype = _wp_type(body.get("post_type") or body.get("type"))
    payload = _wp_write_payload(body)
    if op == "update":
        pid = _wp_id(body)
        r = wp_api(f"/wp/v2/{ptype}/{pid}", payload)
        return {"message": f"updated {ptype}/{pid}", "op": op,
                "post_type": ptype, "id": pid, "action": "updated",
                "link": r.get("link") if isinstance(r, dict) else None,
                "post": r}
    if op == "upsert":
        slug = _wp_slug(body.get("slug"), required=True)
        payload["slug"] = slug
        hits = wp_api(f"/wp/v2/{ptype}&slug={urllib.parse.quote(slug)}"
                      "&status=any&per_page=1")
        if isinstance(hits, list) and hits:
            pid = int(hits[0]["id"])
            r = wp_api(f"/wp/v2/{ptype}/{pid}", payload)
            return {"message": f"updated {ptype}/{pid} (slug {slug})",
                    "op": op, "post_type": ptype, "id": pid,
                    "slug": slug, "action": "updated",
                    "link": r.get("link")
                    if isinstance(r, dict) else None,
                    "post": r}
        payload.setdefault("status", "private")
        r = wp_api(f"/wp/v2/{ptype}", payload)
        return {"message": f"created {ptype}/{r.get('id')} "
                           f"(slug {slug})",
                "op": op, "post_type": ptype, "id": r.get("id"),
                "slug": slug, "action": "created",
                "link": r.get("link") if isinstance(r, dict) else None,
                "post": r}
    # create
    payload.setdefault("status", "private")
    r = wp_api(f"/wp/v2/{ptype}", payload)
    return {"message": f"created {ptype}/{r.get('id')}", "op": op,
            "post_type": ptype, "id": r.get("id"),
            "slug": payload.get("slug"), "action": "created",
            "link": r.get("link") if isinstance(r, dict) else None,
            "post": r}


def wp_api_media(filename: str, data: bytes,
                 mime: str | None = None) -> dict:
    """POST /wp/v2/media — binary upload; wp_api is JSON-only. Same
    creds/env; tests monkeypatch this seam."""
    base, tok = _wp_creds()
    mime = (mime or mimetypes.guess_type(filename)[0]
            or "application/octet-stream")
    u = (f"{base}/index.php?rest_route="
         f"{urllib.parse.quote('/wp/v2/media', safe='/&=')}")
    req = urllib.request.Request(
        u, data=data, method="POST",
        headers={"Authorization": f"Basic {tok}",
                 "Content-Type": mime,
                 "Content-Disposition":
                     f'attachment; filename="{filename}"',
                 "User-Agent": "chaba-board-api/1.0"})
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=120).read())
    except urllib.error.HTTPError as e:
        _wp_note_write(False)
        detail = e.read()[:300].decode("utf-8", "replace")
        raise UpstreamError(f"wp media -> {e.code}: {detail}")
    except OSError as e:
        _wp_note_write(False)
        raise UpstreamError(f"wp media -> {e}")
    _wp_note_write(True)
    return res


def _wp_upload_media(body: dict, frm: str) -> dict:
    filename = str(body.get("filename") or body.get("name") or "").strip()
    filename = Path(filename).name  # basename — no path into headers
    if not filename:
        raise ValueError("filename required")
    ext = Path(filename).suffix.lower()
    if ext not in WP_MEDIA_EXTS:
        raise ValueError(
            f"filename ext {ext!r} not in {sorted(WP_MEDIA_EXTS)}")
    filename = re.sub(r"[^A-Za-z0-9._\- ]", "_", filename)[:120]
    b64 = str(body.get("content_b64") or body.get("data_b64") or "")
    if not b64:
        raise ValueError("content_b64 required (base64 file bytes)")
    if len(b64) > (WP_MEDIA_MAX_BYTES * 4 // 3) + 1024:
        raise ValueError(
            f"media exceeds {WP_MEDIA_MAX_BYTES} bytes decoded")
    try:
        data = base64.b64decode(b64, validate=True)
    except Exception:
        raise ValueError("content_b64 is not valid base64")
    if not data:
        raise ValueError("content_b64 decoded empty")
    if len(data) > WP_MEDIA_MAX_BYTES:
        raise ValueError(
            f"media exceeds {WP_MEDIA_MAX_BYTES} bytes decoded")
    mime = str(body.get("mime") or "").strip() or None
    r = wp_api_media(filename, data, mime)
    mid = r.get("id") if isinstance(r, dict) else None
    res = {"message": f"media {mid} uploaded ({filename})",
           "op": "upload_media", "id": mid,
           "source_url": r.get("source_url")
           if isinstance(r, dict) else None,
           "mime_type": r.get("mime_type")
           if isinstance(r, dict) else None,
           "post": r}
    alt = str(body.get("alt") or body.get("alt_text") or "").strip()
    if alt and mid:
        try:
            wp_api(f"/wp/v2/media/{mid}", {"alt_text": alt[:200]})
        except UpstreamError:
            pass  # alt is best-effort — the upload itself succeeded
    return res


def do_wp(body: dict, frm: str) -> dict:
    """POST /wp — the wp-boards content door. Ops:

      get           {post_type, id|slug, fields?}
      list          {post_type, slug?|search?|status?|tags?|person?|
                     parent?|per_page?|page?|orderby?|order?|fields?}
      tags          {slug|name|search, per_page?} — read-only lookup
      create        {post_type, title?, slug?, content?|content_html?,
                     status?, meta?, parent?, featured_media?,
                     tags?|person?}
      upsert        create + slug REQUIRED — update-or-create by slug
      update        create fields + id REQUIRED
      upload_media  {filename, content_b64, mime?, alt?}

    post_type is the WP REST base allowlist (posts/pages/place/trip/
    render_job/expense/contact/reminder/asset). status defaults private on create
    (private-first); updates keep the existing status unless told
    otherwise. tags/person resolve to tag ids server-side (ensure on
    writes, read-only lookup on reads)."""
    op = str(body.get("op") or "").strip().lower()
    if op not in WP_OPS:
        raise ValueError(f"op must be one of {sorted(WP_OPS)}")
    if op == "upload_media":
        return _wp_upload_media(body, frm)
    if op == "get":
        return _wp_get(body, frm)
    if op == "list":
        return _wp_list(body, frm)
    if op == "tags":
        return _wp_tags_op(body, frm)
    return _wp_write(body, frm, op)


def _remote_dispatch(path: str, body: dict, frm: str) -> dict:
    """The REMOTE_WRITE_PATHS do_* selection — invoked under
    pub.run_bounded's per-request deadline so one hung upstream peer
    can't park WP_LOCK forever (card
    board-api-wedged-8min-on-hung-outbound-h-389be8)."""
    if path == "/lesson":
        return (do_lesson_topics(body, frm)
                if body.get("op") == "topics"
                else do_lesson(body, frm))
    if path == "/job":
        return do_job(body, frm)
    if path == "/publish":
        return do_publish(body, frm)
    if path == "/wiki/extension":
        return do_wiki_extension(body, frm)
    if path == "/wiki/news-review":
        return do_wiki_news_review(body, frm)
    if path == "/wiki/news-diagnose":
        return do_wiki_news_diagnose(body, frm)
    if path == "/wiki/page":
        return do_wiki_page(body, frm)
    if path == "/wiki/upload":
        return do_wiki_upload(body, frm)
    if path == "/opencode-command":
        return do_opencode_command(body, frm)
    if path == "/wp-comment":
        return do_wp_comment(body, frm)
    if path == "/wp":
        return do_wp(body, frm)
    if path == "/memory":
        return do_memory(body, frm)
    return do_report(body, frm)


def do_publish(body: dict, frm: str) -> dict:
    """POST /publish — canonical event in, per-sink receipts out.
    {op:"sinks"} reports the capability table, {op:"drain"} retries
    the outbox on demand. A real event validates, dedupes on
    idempotency_key, routes by kind (or explicit sinks), and delivers;
    a failed sink queues to the outbox instead of failing the call."""
    box = pub.Outbox(PUB_STATE_DIR)
    noise = pub.NoisePolicy(
        PUB_STATE_DIR / "noise.json",
        progress_min_s=PUB_PROGRESS_MIN_S,
        alert_min_s=PUB_ALERT_MIN_S,
        telegram_min_s=PUB_TG_MIN_S)
    op = str(body.get("op") or "").strip()
    if op == "sinks":
        sinks = _pub_sinks(frm)
        return {"message": f"{len(sinks)} sinks registered",
                "sinks": {n: s.capabilities()
                          for n, s in sinks.items()},
                "pending": box.pending_count()}
    if op == "drain":
        res = box.drain(_pub_sinks(frm),
                        budget_s=PUB_DRAIN_BUDGET_S * 5)
        return {"message": f"drained: {len(res['delivered'])} delivered, "
                           f"{res['retrying']} retrying, "
                           f"{res['dead']} dead, {res['pending']} pending",
                **res}
    sinks = _pub_sinks(frm)
    drained = box.drain(sinks, budget_s=PUB_DRAIN_BUDGET_S)
    res = pub.publish_event(body, sinks, box, noise, frm)
    if drained["delivered"] or drained["dead"]:
        res["drained"] = drained
    return res


_render_flag = threading.Event()
_render_worker_started = False


def render_async() -> None:
    """Respond first, render after — a burst of writes coalesces into the
    fewest renders that still cover every change (KNB-0769: the sync
    render blocked every write response ~10s). The board's poll/replay
    layer already tolerates cards.json regen lag."""
    global _render_worker_started
    if not _render_worker_started:
        threading.Thread(target=_render_loop, daemon=True).start()
        _render_worker_started = True
    _render_flag.set()


def _render_loop() -> None:
    while True:
        _render_flag.wait()
        _render_flag.clear()
        try:
            render()
        except Exception as e:
            sys.stderr.write(f"board-api async render failed: {e}\n")


def render() -> None:
    # own lock, not the card lock — renders may serialize among themselves
    # without blocking card mutations. Bounded acquire: a busy lock skips
    # this pass — the 60s chaba-board-render timer is the backstop, and a
    # blocking flock would park the whole process on py<=3.13 (the
    # 2026-11-25 wedge).
    got = acquire_lock(RENDER_LOCK, RENDER_LOCK_WAIT_S)
    if got is None:
        sys.stderr.write(
            f"board-api render skipped: {RENDER_LOCK} busy "
            f">{RENDER_LOCK_WAIT_S:.0f}s\n")
        return
    rl, _w = got
    try:
        subprocess.run(
            [sys.executable, str(RENDER)], cwd=REPO, timeout=60, check=False
        )
        # tabs view too — a /respond answered on board2 must drop off its
        # needs-tony band on the next poll, not a render-guard tick later
        subprocess.run(
            [sys.executable, str(RENDER2), "--if-changed"],
            cwd=REPO, timeout=60, check=False
        )
    finally:
        rl.close()


def _ready_load() -> dict:
    try:
        return json.loads(READY_FILE.read_text())
    except Exception:
        return {}


def _ready_save(state: dict) -> None:
    READY_STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = READY_STATE_DIR / "verdicts.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(READY_FILE)


def do_ready(body: dict) -> str:
    """/ready — a runner's complete claimability report for this pass.

    {host, verdicts:{card_id:{ok,reason}}, active:[{id,unit,at}]} — the
    host block is replaced wholesale; a runner always reports its full
    current view, so missing verdicts mean "not queued anymore", not
    drift. Card files are never touched (off-repo state, no re-render)."""
    host = str(body.get("host") or "").strip()
    if not dr.HOST_ID_RE.match(host):
        raise ValueError("host must be a valid host id")
    verdicts_in = body.get("verdicts") or {}
    if not isinstance(verdicts_in, dict) or len(verdicts_in) > 2000:
        raise ValueError("verdicts must be an object of card -> verdict")
    now_ts = time.time()
    verdicts = {}
    for cid, v in verdicts_in.items():
        if not isinstance(cid, str) or len(cid) > 120:
            continue
        v = v or {}
        verdicts[cid] = {"ok": bool(v.get("ok")),
                         "reason": str(v.get("reason") or "")[:300],
                         "at": now_ts}
    active = []
    for a in (body.get("active") or [])[:50]:
        if isinstance(a, dict) and a.get("id"):
            ent = {"id": str(a["id"])[:120],
                   "unit": str(a.get("unit") or "")[:160],
                   "at": int(a.get("at") or now_ts)}
            ex = str(a.get("ex") or "").strip()[:32]
            if ex:
                ent["ex"] = ex
            active.append(ent)
    meta = {}
    meta_in = body.get("meta")
    if isinstance(meta_in, dict):
        for k in ("cap", "remote_cap"):
            if k in meta_in:
                try:
                    meta[k] = max(0, min(int(meta_in[k]), 256))
                except (TypeError, ValueError):
                    pass
        lanes_in = meta_in.get("lanes")
        if isinstance(lanes_in, dict):
            lanes_out = {}
            for lname, linfo in list(lanes_in.items())[:20]:
                if not isinstance(lname, str) or not isinstance(linfo, dict):
                    continue
                lkey = lname.strip()[:32]
                if not lkey:
                    continue
                clean = {}
                for bk in ("ok", "enabled", "hold"):
                    if bk in linfo:
                        clean[bk] = bool(linfo[bk])
                for sk in ("auth", "model"):
                    if linfo.get(sk) is not None:
                        clean[sk] = str(linfo[sk])[:64]
                lanes_out[lkey] = clean
            if lanes_out:
                meta["lanes"] = lanes_out
    state = _ready_load()
    hosts = state.setdefault("hosts", {})
    hosts[host] = {"at": now_ts, "verdicts": verdicts, "active": active,
                   "meta": meta}
    # prune hosts silent > READY_HOST_TTL_S so a retired fleet member
    # doesn't keep voting on claimability forever
    for h in list(hosts):
        if now_ts - ((hosts[h] or {}).get("at") or 0) > READY_HOST_TTL_S:
            del hosts[h]
    _ready_save(state)
    return f"readiness recorded for {host} ({len(verdicts)} verdicts)"


def _brake_load() -> dict:
    try:
        return json.loads(BRAKE_FILE.read_text())
    except Exception:
        return {}


def _brake_save(state: dict) -> None:
    READY_STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = READY_STATE_DIR / "fleet-brake.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(BRAKE_FILE)


def _brake_active(state: dict, now_ts: float | None = None) -> dict:
    """Non-expired fleet brake families (prunes expired in-memory)."""
    now_ts = time.time() if now_ts is None else now_ts
    fams = state.get("families")
    if not isinstance(fams, dict):
        state["families"] = {}
        return {}
    out = {}
    for fam, e in list(fams.items()):
        if not isinstance(e, dict):
            fams.pop(fam, None)
            continue
        try:
            until = float(e.get("until") or 0)
        except (TypeError, ValueError):
            fams.pop(fam, None)
            continue
        if now_ts < until:
            out[str(fam)] = e
        else:
            fams.pop(fam, None)
    return out


def do_brake(body: dict) -> dict:
    """/brake — fleet-shared, advisory rate-limit signal (KNB-2301).

    POST {host,family,sig?,ttl_s?} arms/extends a family brake (TTL
    capped server-side). POST {host,family,clear:true} clears one
    family; {host,clear_all:true} clears all. Returns active families.
    Off-repo state, no card writes, no render."""
    host = str(body.get("host") or "").strip()
    if not dr.HOST_ID_RE.match(host):
        raise ValueError("host must be a valid host id")
    clear_all = bool(body.get("clear_all"))
    clear = bool(body.get("clear"))
    family = str(body.get("family") or "").strip()
    if not clear_all and not family:
        raise ValueError("family is required (or set clear_all:true)")
    if family and (len(family) > 40 or not re.match(r"^[A-Za-z0-9_.-]+$", family)):
        raise ValueError("family must be a short id")
    now_ts = time.time()
    state = _brake_load()
    if not isinstance(state, dict):
        state = {}
    active = _brake_active(state, now_ts)
    if clear_all:
        state["families"] = {}
        state["history"] = {}
        active = {}
        msg = f"fleet brake cleared (all) by {host}"
    elif clear:
        (state.get("families") or {}).pop(family, None)
        (state.get("history") or {}).pop(family, None)
        active = _brake_active(state, now_ts)
        msg = f"fleet brake cleared for {family} by {host}"
    else:
        source = str(body.get("source") or "").strip()[:32]
        is_quota = (source == "quota")
        max_ttl = FLEET_BRAKE_QUOTA_MAX_TTL_S if is_quota else FLEET_BRAKE_MAX_TTL_S
        try:
            base_ttl = int(body.get("ttl_s", FLEET_BRAKE_DEFAULT_TTL_S))
        except (TypeError, ValueError):
            base_ttl = FLEET_BRAKE_DEFAULT_TTL_S
        consec = 1
        hist = state.setdefault("history", {})
        if not is_quota and bool(body.get("escalate")):
            prev = hist.get(family) if isinstance(hist.get(family), dict) else {}
            prev_at = float(prev.get("last_at") or 0)
            prev_consec = int(prev.get("consec") or 0)
            if prev_at and (now_ts - prev_at) <= FLEET_BRAKE_ESCALATE_WINDOW_S:
                # Rapid same-window duplicates (within 60s) don't double-escalate.
                consec = prev_consec if (now_ts - prev_at) < 60 else prev_consec + 1
            else:
                consec = 1
            hist[family] = {"consec": consec, "last_at": now_ts}
            ttl = base_ttl * (2 ** min(consec - 1, 2))
        else:
            ttl = base_ttl
        ttl = max(1, min(ttl, max_ttl))
        sig = str(body.get("sig") or "")[:120]
        existing = active.get(family) if isinstance(active.get(family), dict) else {}
        if (not is_quota
                and existing.get("source") == "quota"
                and float(existing.get("until") or 0) > now_ts + ttl):
            # Do not let a shorter runner-reported rate-limit overwrite a
            # longer active quota-exhaustion brake.
            ent = existing
            msg = (f"fleet brake preserved for {family} (quota hold until "
                   f"{int(existing['until'])} > +{ttl}s from {host})")
        else:
            ent = {"until": now_ts + ttl, "sig": sig, "by": host,
                   "at": now_ts, "ttl_s": ttl,
                   "source": source or "ratelimit", "consec": consec}
            state.setdefault("families", {})[family] = ent
            msg = (f"fleet brake armed for {family} by {host} "
                   f"(ttl={ttl}s, source={ent['source']}, "
                   f"consec={consec}, sig={sig or '?'})")
        active = _brake_active(state, now_ts)
    _brake_save(state)
    sys.stderr.write("board-api brake: %s\n" % msg)
    # lane-state accounting is advisory — a brake op must never fail
    # because the devin-lane file can't be written
    try:
        if clear_all:
            _devin_lane_brake_sync(_DEVIN_FAM, None, clear=True,
                                   now_ts=now_ts)
        elif family == _DEVIN_FAM:
            _devin_lane_brake_sync(
                family, (state.get("families") or {}).get(family),
                clear=bool(clear), now_ts=now_ts)
    except Exception as e:
        sys.stderr.write("board-api brake: devin-lane sync failed "
                         "(%s: %s) — brake unaffected\n"
                         % (type(e).__name__, e))
    return {"message": msg, "families": active, "now": now_ts}


# --- fleet devin-lane semaphore (OPS-2527, card
# devins-lane-serialization-global-concurr-9b0ff1) --------------------
# Tony directive 2026-12-15: 'test by doing devin lane one by one, and
# hold out when hit the limit.' The fleet-shared Devin API quota trips
# ~30min holds; every host's LOCAL cooldown expires independently and
# the whole queued board claims at once -> thundering herd -> quota
# trips again. This endpoint is the global semaphore: claim lanes
# (kanban-dispatch, runner-agent) POST acquire before launching a
# devin-dispatch session, report presence each pass, and release on
# finish. State is off-repo under READY_LOCK like /ready + /brake —
# no card writes, no render.
#
# Gates, in order: (1) devin-family fleet brake hold (mirrors the last
# /brake arm so a host whose local cooldown expired still waits out the
# fleet window), (2) staggered release — after a brake expires each
# host becomes eligible at brake_until + a deterministic per-host
# offset in [STAGGER_MIN, STAGGER_MAX) so the queue drains one host at
# a time instead of all at once, (3) daily claim cap — DAY_CAP
# claims+adopted per ICT day is the hard bound, (4) daily spend budget
# — DAILY_COMPLETED_CAP counts completed+failed sessions; over budget
# the lane soft-throttles to a 1-session trickle instead of stopping
# (soft-throttle card 2026-01-02), (5) global cap — at most CAP live
# leases fleet-wide (claim_cap folds the trickle into this check).
# Non-devin executors never call this door.
#
# Fail-open contract: every client treats unreachable/404/error as
# 'no gate' (today's behavior) — a dead advisory must not stall the
# fleet. BOARD_API_DEVIN_GATE=0 disables gating server-side (acquire
# always grants; presence/status still record).
DEVIN_LANE_FILE = READY_STATE_DIR / "devin-lane.json"
DEVIN_LANE_GATE = os.environ.get("BOARD_API_DEVIN_GATE", "1") != "0"
DEVIN_LANE_CAP = int(os.environ.get("BOARD_API_DEVIN_CAP", "1"))
DEVIN_LANE_DAILY_COMPLETED_CAP = int(os.environ.get(
    "BOARD_API_DEVIN_DAILY_COMPLETED_CAP", "0"))
DEVIN_LANE_DAY_CAP = int(os.environ.get("BOARD_API_DEVIN_DAY_CAP", "0"))
DEVIN_LANE_CAP_RETRY_S = int(os.environ.get(
    "BOARD_API_DEVIN_CAP_RETRY_S", "60"))
DEVIN_LANE_STAGGER_MIN_S = int(os.environ.get(
    "BOARD_API_DEVIN_STAGGER_MIN_S", "60"))
DEVIN_LANE_STAGGER_MAX_S = int(os.environ.get(
    "BOARD_API_DEVIN_STAGGER_MAX_S", "300"))
DEVIN_LANE_LEASE_TTL_S = int(os.environ.get(
    "BOARD_API_DEVIN_LEASE_TTL_S", "900"))
DEVIN_LANE_LEASE_TTL_MAX_S = int(os.environ.get(
    "BOARD_API_DEVIN_LEASE_TTL_MAX_S", "21600"))
DEVIN_LANE_STATS_DAYS = int(os.environ.get(
    "BOARD_API_DEVIN_STATS_DAYS", "14"))
# Adaptive effective cap (card devin-lane-adaptive-cap): a NEW
# rate-limit hold window decays effective_cap one step below the
# tighter of inflight and the current cap (floor 1), then it climbs
# back toward DEVIN_LANE_CAP one step per CLEAN_S of brake-free time
# once the decay window has passed. The static cap stays the ceiling.
DEVIN_LANE_CAP_DECAY_S = int(os.environ.get(
    "BOARD_API_DEVIN_CAP_DECAY_S", "18000"))
DEVIN_LANE_CLEAN_S = int(os.environ.get(
    "BOARD_API_DEVIN_CLEAN_S", "3600"))
DEVIN_LANE_MAX_LEASES = 500
_DEVIN_FAM = "devin"


def _devin_lane_load() -> dict:
    try:
        st = json.loads(DEVIN_LANE_FILE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _devin_lane_save(state: dict) -> None:
    DEVIN_LANE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEVIN_LANE_FILE.with_name(DEVIN_LANE_FILE.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(DEVIN_LANE_FILE)


def _ict_day(ts: float | None = None) -> str:
    """YYYY-MM-DD in ICT (+07) — same 'today' the claim budget uses."""
    return datetime.fromtimestamp(
        time.time() if ts is None else ts,
        timezone(timedelta(hours=7))).strftime("%Y-%m-%d")


def _seconds_until_ict_midnight(now_ts: float) -> int:
    """Seconds until the next 00:00 ICT (+07), at least 1."""
    tz = timezone(timedelta(hours=7))
    dt = datetime.fromtimestamp(now_ts, tz)
    nxt = datetime(dt.year, dt.month, dt.day, tzinfo=tz) + timedelta(days=1)
    return max(1, int((nxt - dt).total_seconds()))


def _devin_lane_day_used(day: dict) -> int:
    return int(day.get("claims") or 0) + int(day.get("adopted") or 0)


def _devin_lane_day_spent(day: dict) -> int:
    """Sessions that burned devin quota today — completed + failed.
    A failed session spends ACUs exactly like a completed one; counting
    only 'completed' let the daily budget under-count real spend
    (card devin-lane-governance-soft-throttle-hone-c9d7bb)."""
    return int(day.get("completed") or 0) + int(day.get("failed") or 0)


def _devin_lane_budget(state: dict, day: dict) -> dict:
    """Daily spend-budget view shared by every /devin-lane response and
    the /queue lane-pressure block: spent vs the configured cap, whether
    the soft throttle is active, and the claim cap the gate enforces
    for NEW leases right now — 1 while throttled (the 'effective_cap=1
    trickle' that replaced the daily_cap cliff; DAY_CAP stays the hard
    bound). claim_cap=0 means the concurrency gate is disabled."""
    spent = _devin_lane_day_spent(day)
    cap = DEVIN_LANE_DAILY_COMPLETED_CAP
    throttled = cap > 0 and spent >= cap
    claim_cap = _devin_lane_cap(state)
    if throttled:
        claim_cap = min(claim_cap, 1)
    return {"daily_completed_cap": cap,
            "today_completed": int(day.get("completed") or 0),
            "today_failed": int(day.get("failed") or 0),
            "daily_spent": spent,
            "throttled": throttled,
            "claim_cap": claim_cap}


def _devin_lane_day(state: dict, day: str | None = None) -> dict:
    stats = state.setdefault("stats", {})
    if not isinstance(stats, dict):
        stats = state["stats"] = {}
    day = day or _ict_day()
    d = stats.get(day)
    if not isinstance(d, dict):
        d = stats[day] = {}
    for k in ("claims", "adopted", "denied_hold", "denied_stagger",
              "denied_cap", "denied_daily_cap", "denied_day_cap",
              "completed", "failed", "ended", "rate_limits"):
        d.setdefault(k, 0)
    d.setdefault("hold_s", 0)
    for mk in ("claims_by_owner", "claims_by_host", "denied_by_owner"):
        if not isinstance(d.get(mk), dict):
            d[mk] = {}
    return d


def _devin_lane_prune_stats(state: dict) -> None:
    stats = state.get("stats")
    if not isinstance(stats, dict):
        return
    today = _ict_day()
    for k in list(stats):
        try:
            age = (datetime.strptime(today, "%Y-%m-%d").date()
                   - datetime.strptime(str(k), "%Y-%m-%d").date()).days
        except ValueError:
            stats.pop(k, None)
            continue
        if age > DEVIN_LANE_STATS_DAYS or age < 0:
            stats.pop(k, None)


def _devin_lane_lease_expired(ent: dict, now_ts: float) -> bool:
    try:
        return now_ts >= float(ent.get("until") or 0)
    except (TypeError, ValueError):
        return True


def _devin_lane_reconcile(state: dict, now_ts: float) -> int:
    """Drop expired leases (counted as ended) and settle hold-time
    accounting when the mirrored devin brake has lapsed. Returns the
    number of live leases."""
    leases = state.get("leases")
    if not isinstance(leases, dict):
        leases = state["leases"] = {}
    live = 0
    day = _devin_lane_day(state)
    for lk, ent in list(leases.items()):
        if not isinstance(ent, dict) or _devin_lane_lease_expired(ent, now_ts):
            leases.pop(lk, None)
            day["ended"] = int(day.get("ended") or 0) + 1
        else:
            live += 1
    brake = state.get("brake")
    if isinstance(brake, dict):
        try:
            until = float(brake.get("until") or 0)
            hold_since = float(brake.get("hold_since") or 0)
        except (TypeError, ValueError):
            until = hold_since = 0.0
        # hold window closed (brake lapsed): bank the seconds it was
        # active. until stays set — the stagger window still reads it.
        if hold_since and now_ts >= until:
            day["hold_s"] = float(day.get("hold_s") or 0) + max(
                0.0, until - hold_since)
            brake["hold_since"] = 0
    state.setdefault("effective_cap", DEVIN_LANE_CAP)
    _devin_lane_cap_recover(state, now_ts)
    _devin_lane_prune_stats(state)
    return live


def _devin_lane_brake_active(state: dict, now_ts: float) -> bool:
    brake = state.get("brake")
    if not isinstance(brake, dict):
        return False
    try:
        return now_ts < float(brake.get("until") or 0)
    except (TypeError, ValueError):
        return False


def _devin_lane_stagger_offset(host: str) -> int:
    """Deterministic per-host release offset inside the stagger window —
    same host always gets the same slot, different hosts spread across
    [MIN, MAX) so a fleet-wide hold expiry does not release every
    queued claim in the same second (the thundering herd this gate
    exists to stop)."""
    lo = max(0, DEVIN_LANE_STAGGER_MIN_S)
    hi = max(lo, DEVIN_LANE_STAGGER_MAX_S)
    if hi <= lo:
        return lo
    h = int(hashlib.sha1(str(host or "?").encode()).hexdigest()[:8], 16)
    return lo + (h % (hi - lo))


def _devin_lane_effective_cap(state: dict) -> int:
    """The adaptive cap persisted in lane state — DEVIN_LANE_CAP
    until a brake decays it. Missing/corrupt values fall back to the
    static cap (fail-open toward today's behavior)."""
    try:
        return int(state.get("effective_cap"))
    except (TypeError, ValueError):
        return DEVIN_LANE_CAP


def _devin_lane_cap(state: dict) -> int:
    """Cap actually enforced by the gate: the static DEVIN_LANE_CAP
    ceiling layered over the adaptive effective_cap."""
    return min(DEVIN_LANE_CAP, _devin_lane_effective_cap(state))


def _devin_lane_cap_recover(state: dict, now_ts: float) -> None:
    """Clean-hours recovery for the adaptive cap: once the post-brake
    decay window (cap_decay_until) has passed with no active brake,
    effective_cap climbs back toward DEVIN_LANE_CAP one step per
    DEVIN_LANE_CLEAN_S. Runs inside reconcile so every lane op and
    the status GET advance it."""
    if DEVIN_LANE_CAP <= 0 or _devin_lane_brake_active(state, now_ts):
        return
    eff = _devin_lane_effective_cap(state)
    try:
        decay_until = float(state.get("cap_decay_until") or 0)
    except (TypeError, ValueError):
        decay_until = 0.0
    if eff >= DEVIN_LANE_CAP or decay_until <= 0 or now_ts <= decay_until:
        if eff >= DEVIN_LANE_CAP and decay_until:
            state.pop("cap_decay_until", None)
            state.pop("cap_recover_anchor", None)
        return
    try:
        anchor = float(state.get("cap_recover_anchor") or decay_until)
    except (TypeError, ValueError):
        anchor = decay_until
    anchor = max(anchor, decay_until)
    clean = max(1, DEVIN_LANE_CLEAN_S)
    steps = int((now_ts - anchor) // clean)
    if steps <= 0:
        return
    eff = min(DEVIN_LANE_CAP, eff + steps)
    state["effective_cap"] = eff
    state["cap_recover_anchor"] = anchor + steps * clean
    if eff >= DEVIN_LANE_CAP:
        state.pop("cap_decay_until", None)
        state.pop("cap_recover_anchor", None)


def _devin_lane_cap_retry_s(host: str) -> int:
    """Deterministic jittered retry hint for global concurrency cap
    denials: base + [0, 30)s per host so polled denials do not sync up."""
    base = max(1, DEVIN_LANE_CAP_RETRY_S)
    h = int(hashlib.sha1(str(host or "?").encode()).hexdigest()[:8], 16)
    return base + (h % 30)


def _devin_lane_gate(state: dict, host: str, now_ts: float,
                     live: int) -> tuple:
    """('', retry_after) when a NEW devin claim may be issued on `host`,
    else (reason, retry_after_s). Mirrors the acquire order: brake hold
    -> staggered release -> daily claim cap (hard bound, DAY_CAP) ->
    daily spend budget (SOFT throttle — over budget the lane trickles
    at claim_cap=1 instead of stopping outright) -> concurrency cap."""
    brake = state.get("brake") if isinstance(state.get("brake"), dict) \
        else {}
    try:
        until = float(brake.get("until") or 0)
    except (TypeError, ValueError):
        until = 0.0
    if until > now_ts:
        return ("rate_limit_hold", max(1, int(until - now_ts)))
    if until > 0 and now_ts < until + DEVIN_LANE_STAGGER_MAX_S:
        eligible = until + _devin_lane_stagger_offset(host)
        if now_ts < eligible:
            return ("stagger", max(1, int(eligible - now_ts)))
    day = _devin_lane_day(state, _ict_day(now_ts))
    if DEVIN_LANE_DAY_CAP > 0:
        if _devin_lane_day_used(day) >= DEVIN_LANE_DAY_CAP:
            return ("day_cap", _seconds_until_ict_midnight(now_ts))
    budget = _devin_lane_budget(state, day)
    cap = int(budget.get("claim_cap") or 0)
    if cap > 0 and live >= cap:
        # Over the daily spend budget claim_cap drops to 1 — the lane
        # trickles one session at a time. A busy trickle slot denies as
        # daily_cap with a short retry (the slot frees when the running
        # session ends), not a lockout until ICT midnight.
        reason = "daily_cap" if budget.get("throttled") else "cap"
        return (reason, _devin_lane_cap_retry_s(host))
    return ("", 0)


def _devin_lane_brake_sync(family: str, ent: dict | None,
                           clear: bool, now_ts: float) -> None:
    """Mirror a /brake devin-family event into the lane state: arm
    records the fleet brake's until/sig/by (the lane gate reads it so
    a host whose LOCAL cooldown already expired still waits out the
    fleet window) and extends the hold window — hold_since survives
    extensions so hours-in-hold measures the whole outage, not each
    POST; clear settles it. Runs inside the caller's READY_LOCK hold."""
    if family != _DEVIN_FAM:
        return
    state = _devin_lane_load()
    brake = state.get("brake")
    if not isinstance(brake, dict):
        brake = state["brake"] = {}
    day = _devin_lane_day(state)
    if clear:
        try:
            hold_since = float(brake.get("hold_since") or 0)
            until = float(brake.get("until") or 0)
        except (TypeError, ValueError):
            hold_since = until = 0.0
        if hold_since and until > hold_since:
            day["hold_s"] = float(day.get("hold_s") or 0) + (
                min(now_ts, until) - hold_since)
        brake["hold_since"] = 0
        brake["until"] = 0
    else:
        try:
            old_until = float(brake.get("until") or 0)
            old_since = float(brake.get("hold_since") or 0)
        except (TypeError, ValueError):
            old_until = old_since = 0.0
        ent = ent if isinstance(ent, dict) else {}
        try:
            until = float(ent.get("until") or (now_ts + 1800))
        except (TypeError, ValueError):
            until = now_ts + 1800
        if not (old_until > now_ts) or not old_since:
            # new hold window (first arm, or arm after a lapse).
            # Reconcile FIRST: it banks the lapsed window's hold_s and
            # counts live leases — running it after stamping
            # hold_since would see hold_since set against the OLD
            # (lapsed) until and wipe it as already-banked.
            live = _devin_lane_reconcile(state, now_ts)
            # adaptive cap decay: a fresh rate-limit hold means the
            # static cap is still too hot — drop effective_cap one
            # step below the tighter of inflight and the current cap
            # (floor 1; repeated brakes keep stepping down) and arm
            # the clean-hours recovery clock. Extensions of an
            # active hold do NOT decay again.
            prev = _devin_lane_effective_cap(state)
            state["effective_cap"] = max(
                1, min(live, prev) - 1)
            decay = max(0, DEVIN_LANE_CAP_DECAY_S)
            state["cap_decay_until"] = now_ts + decay
            state["cap_recover_anchor"] = now_ts + decay
            brake["hold_since"] = now_ts
        brake.update({"until": until,
                      "sig": str(ent.get("sig") or "")[:120],
                      "by": str(ent.get("by") or "")[:80],
                      "at": now_ts})
        day["rate_limits"] = int(day.get("rate_limits") or 0) + 1
    _devin_lane_save(state)


def _devin_lane_lease_key(host: str, owner: str, key: str) -> str:
    """Lease identity is (host, key) — NOT owner-scoped. A card has one
    active claim fleet-wide, and on hosts running BOTH claim lanes
    (kanban-dispatch + runner-agent on idc03) the same devin session is
    visible to both dispatchers' presence reports; keying by owner
    would double-count one session against the cap. `owner` stays on
    the entry as first-writer provenance only."""
    return f"{host}|{key}"


def _devin_lane_host_ok(host: str) -> None:
    if not dr.HOST_ID_RE.match(host):
        raise ValueError("host must be a valid host id")


def _devin_lane_active_leases(state: dict, host: str | None,
                              owner: str | None) -> list:
    out = []
    for lk, ent in (state.get("leases") or {}).items():
        if not isinstance(ent, dict):
            continue
        if host and ent.get("host") != host:
            continue
        if owner and ent.get("owner") != owner:
            continue
        out.append((lk, ent))
    return out


def do_devin_lane(body: dict) -> dict:
    """POST /devin-lane — the fleet devin-session semaphore.

    ops:
      acquire  {host, owner, key, card?, unit?, ttl_s?} — atomic
               grant/deny for a NEW devin claim. Idempotent on an
               existing (host,owner,key) lease: refreshes its TTL.
      check    same body minus the grant — dry-run for pass gates.
      release  {host, owner, key, ok?} — free one lease now; ok feeds
               the completed/failed counters.
      presence {host, owner, active:[{key,card?,unit?}], ttl_s?} —
               reconcile this host+owner's leases to the reported set:
               reported keys get/refresh leases (sessions already run —
               the cap only gates NEW claims), unreported leases are
               dropped. One call per claim pass is the heartbeat+GC.
    """
    op = str(body.get("op") or "").strip().lower()
    host = str(body.get("host") or "").strip()
    _devin_lane_host_ok(host)
    owner = str(body.get("owner") or "").strip()[:40] or "runner"
    now_ts = time.time()
    state = _devin_lane_load()
    live = _devin_lane_reconcile(state, now_ts)
    day = _devin_lane_day(state)
    day_used = _devin_lane_day_used(day)
    budget = _devin_lane_budget(state, day)

    if op in ("status", "check", "acquire"):
        reason, retry = _devin_lane_gate(state, host, now_ts, live)
    else:
        reason, retry = "", 0

    if op == "status":
        _devin_lane_save(state)
        return {"op": "status", "gate": DEVIN_LANE_GATE,
                "cap": DEVIN_LANE_CAP,
                "effective_cap": _devin_lane_cap(state),
                **budget,
                "day_cap": DEVIN_LANE_DAY_CAP,
                "day_used": day_used,
                "cap_decay_until": state.get("cap_decay_until") or 0,
                "inflight": live,
                "would_deny": reason, "retry_after_s": retry,
                "brake": state.get("brake") or {},
                "stats": {"today": _ict_day(),
                          "days": {k: v for k, v in
                                   (state.get("stats") or {}).items()}},
                "leases": [{"host": e.get("host"), "owner": e.get("owner"),
                            "key": e.get("key"), "card": e.get("card"),
                            "unit": e.get("unit"),
                            "until": e.get("until")}
                           for _lk, e in _devin_lane_active_leases(
                               state, None, None)][:100]}

    if op == "check":
        _devin_lane_save(state)
        return {"op": "check", "granted": not reason,
                "reason": reason, "retry_after_s": retry,
                "inflight": live, "cap": DEVIN_LANE_CAP,
                "effective_cap": _devin_lane_cap(state),
                **budget,
                "day_cap": DEVIN_LANE_DAY_CAP,
                "day_used": day_used}

    if op == "acquire":
        key = str(body.get("key") or "").strip()[:160]
        if not key:
            raise ValueError("key is required")
        if not DEVIN_LANE_GATE or DEVIN_LANE_CAP <= 0:
            reason, retry = "", 0
        lk = _devin_lane_lease_key(host, owner, key)
        leases = state.setdefault("leases", {})
        ent = leases.get(lk)
        if isinstance(ent, dict) and not _devin_lane_lease_expired(
                ent, now_ts):
            # same claim re-acquiring — refresh, never gate (the
            # session already holds its slot)
            try:
                ttl = int(body.get("ttl_s") or DEVIN_LANE_LEASE_TTL_S)
            except (TypeError, ValueError):
                ttl = DEVIN_LANE_LEASE_TTL_S
            ttl = max(60, min(ttl, DEVIN_LANE_LEASE_TTL_MAX_S))
            ent["until"] = now_ts + ttl
            ent["at"] = now_ts
            _devin_lane_save(state)
            return {"op": "acquire", "granted": True,
                    "reason": "refresh", "lease_until": ent["until"],
                    "inflight": live, "cap": DEVIN_LANE_CAP,
                    "effective_cap": _devin_lane_cap(state),
                    **budget,
                    "day_cap": DEVIN_LANE_DAY_CAP,
                    "day_used": day_used}
        if reason:
            stat = {"rate_limit_hold": "denied_hold",
                    "stagger": "denied_stagger",
                    "daily_cap": "denied_daily_cap",
                    "day_cap": "denied_day_cap",
                    "cap": "denied_cap"}.get(reason, "denied_cap")
            day[stat] = int(day.get(stat) or 0) + 1
            dbo = day.setdefault("denied_by_owner", {})
            dkey = f"{host}:{owner}"
            dbo[dkey] = int(dbo.get(dkey) or 0) + 1
            _devin_lane_save(state)
            return {"op": "acquire", "granted": False,
                    "reason": reason, "retry_after_s": retry,
                    "inflight": live, "cap": DEVIN_LANE_CAP,
                    "effective_cap": _devin_lane_cap(state),
                    **budget,
                    "day_cap": DEVIN_LANE_DAY_CAP,
                    "day_used": day_used}
        try:
            ttl = int(body.get("ttl_s") or DEVIN_LANE_LEASE_TTL_S)
        except (TypeError, ValueError):
            ttl = DEVIN_LANE_LEASE_TTL_S
        ttl = max(60, min(ttl, DEVIN_LANE_LEASE_TTL_MAX_S))
        leases[lk] = {"host": host, "owner": owner, "key": key,
                      "card": str(body.get("card") or "")[:120],
                      "unit": str(body.get("unit") or "")[:160],
                      "at": now_ts, "until": now_ts + ttl}
        if len(leases) > DEVIN_LANE_MAX_LEASES:
            # bound the map — drop the oldest-expiring first
            for old in sorted(
                    leases, key=lambda k: (leases[k] or {}).get(
                        "until") or 0)[:len(leases) - DEVIN_LANE_MAX_LEASES]:
                leases.pop(old, None)
        state["last_grant_at"] = now_ts
        day["claims"] = int(day.get("claims") or 0) + 1
        cbo = day.setdefault("claims_by_owner", {})
        cbo[owner] = int(cbo.get(owner) or 0) + 1
        cbh = day.setdefault("claims_by_host", {})
        cbh[host] = int(cbh.get(host) or 0) + 1
        _devin_lane_save(state)
        return {"op": "acquire", "granted": True,
                "lease_until": now_ts + ttl,
                "inflight": live + 1, "cap": DEVIN_LANE_CAP,
                "effective_cap": _devin_lane_cap(state),
                **budget,
                "day_cap": DEVIN_LANE_DAY_CAP,
                "day_used": day_used + 1}

    if op == "release":
        key = str(body.get("key") or "").strip()[:160]
        lk = _devin_lane_lease_key(host, owner, key)
        leases = state.get("leases") or {}
        released = leases.pop(lk, None) is not None
        if released:
            day["ended"] = int(day.get("ended") or 0) + 1
            ok = body.get("ok")
            if ok is True:
                day["completed"] = int(day.get("completed") or 0) + 1
            elif ok is False:
                day["failed"] = int(day.get("failed") or 0) + 1
        _devin_lane_save(state)
        return {"op": "release", "released": released,
                "inflight": _devin_lane_reconcile(
                    _devin_lane_load(), time.time())}

    if op == "presence":
        active = body.get("active")
        if not isinstance(active, list):
            raise ValueError("active must be a list of {key,...}")
        try:
            ttl = int(body.get("ttl_s") or DEVIN_LANE_LEASE_TTL_S)
        except (TypeError, ValueError):
            ttl = DEVIN_LANE_LEASE_TTL_S
        ttl = max(60, min(ttl, DEVIN_LANE_LEASE_TTL_MAX_S))
        leases = state.setdefault("leases", {})
        reported = {}
        for item in active[:DEVIN_LANE_MAX_LEASES]:
            if not isinstance(item, dict):
                continue
            k = str(item.get("key") or "").strip()[:160]
            if k:
                reported[k] = item
        # drop this host+owner leases the report no longer claims —
        # the session ended (or the claim moved) between passes
        for lk, ent in list(leases.items()):
            if not isinstance(ent, dict):
                continue
            if ent.get("host") != host or ent.get("owner") != owner:
                continue
            k = str(ent.get("key") or "")
            if k not in reported:
                leases.pop(lk, None)
                day["ended"] = int(day.get("ended") or 0) + 1
        for k, item in reported.items():
            lk = _devin_lane_lease_key(host, owner, k)
            ent = leases.get(lk)
            if not isinstance(ent, dict):
                ent = leases[lk] = {"host": host, "owner": owner,
                                    "key": k, "at": now_ts}
                # presence-created leases are sessions already running
                # outside the gate (pre-gate launches, adopted claims) —
                # counted separately so 'claims' stays the gate-grant
                # metric the before/after soak compares
                day["adopted"] = int(day.get("adopted") or 0) + 1
            ent["until"] = now_ts + ttl
            ent["at"] = now_ts
            if item.get("card"):
                ent["card"] = str(item["card"])[:120]
            if item.get("unit"):
                ent["unit"] = str(item["unit"])[:160]
        if len(leases) > DEVIN_LANE_MAX_LEASES:
            for old in sorted(
                    leases, key=lambda k: (leases[k] or {}).get(
                        "until") or 0)[:len(leases) - DEVIN_LANE_MAX_LEASES]:
                leases.pop(old, None)
        _devin_lane_save(state)
        # recount AFTER reconcile+mutations — reported keys may have
        # refreshed existing leases, so live+len(reported) would
        # double-count them
        inflight = sum(
            1 for ent in leases.values()
            if isinstance(ent, dict)
            and not _devin_lane_lease_expired(ent, now_ts))
        return {"op": "presence", "inflight": inflight,
                "reported": len(reported)}

    raise ValueError(f"unknown op {op!r} "
                     "(acquire|check|release|presence|status)")


def _devin_lane_pressure() -> dict:
    """Lane-capacity pressure for /queue consumers (card
    devin-lane-governance-soft-throttle-hone-c9d7bb): would the gate
    grant a new devin claim right now, is the daily spend budget spent
    (soft-throttle trickle), and how deep is today's deny queue. The
    /devin-lane denial is local per-host — nothing upstream sees the
    lane is capped until claims start failing, so the queue projection
    carries the fleet semaphore state proactively for reroute signals.
    Read-only: reconcile runs in memory, the lane file is never saved
    here. Never raises — a missing/corrupt lane file reports gate off."""
    try:
        state = _devin_lane_load()
        now_ts = time.time()
        live = _devin_lane_reconcile(state, now_ts)
        day = _devin_lane_day(state)
        reason, retry = _devin_lane_gate(state, "?", now_ts, live)
        budget = _devin_lane_budget(state, day)
        brake = state.get("brake") if isinstance(state.get("brake"), dict) \
            else {}
        try:
            brake_until = float(brake.get("until") or 0)
        except (TypeError, ValueError):
            brake_until = 0.0
        return {"gate": DEVIN_LANE_GATE,
                "inflight": live,
                "cap": DEVIN_LANE_CAP,
                "effective_cap": _devin_lane_cap(state),
                "would_deny": reason,
                "retry_after_s": retry,
                "throttled": budget["throttled"],
                "claim_cap": budget["claim_cap"],
                "daily_completed_cap": budget["daily_completed_cap"],
                "today_completed": budget["today_completed"],
                "today_failed": budget["today_failed"],
                "daily_spent": budget["daily_spent"],
                "day_cap": DEVIN_LANE_DAY_CAP,
                "day_used": _devin_lane_day_used(day),
                "denied_today": {k: int(day.get(k) or 0) for k in
                                 ("denied_hold", "denied_stagger",
                                  "denied_cap", "denied_daily_cap",
                                  "denied_day_cap")},
                "brake_until": brake_until}
    except Exception:
        return {"gate": DEVIN_LANE_GATE, "error": "lane state unreadable"}


def _backup_hb_load() -> dict:
    try:
        return json.loads(BACKUP_HB_FILE.read_text())
    except Exception:
        return {}


def _backup_hb_save(state: dict) -> None:
    BACKUP_HB_STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = BACKUP_HB_STATE_DIR / "heartbeats.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(BACKUP_HB_FILE)


def do_backup_heartbeat(body: dict) -> str:
    """/backup-heartbeat — one backup producer's run outcome.

    {repo (required slug), ok?=true, age_h?, host?, unit?, src?} — the
    latest record per repo wins wholesale; `at` is always server-side
    receipt time so a producer clock can't skew staleness math."""
    repo = str(body.get("repo") or "").strip()
    if not BACKUP_HB_REPO_RE.match(repo):
        raise ValueError(
            "repo must match ^[a-z0-9][a-z0-9._-]{0,79}$")
    rec = {"at": time.time(), "ok": bool(body.get("ok", True))}
    age = body.get("age_h")
    if age is not None:
        try:
            f = float(age)
        except (TypeError, ValueError):
            raise ValueError("age_h must be a number")
        if f < 0 or f != f or f == float("inf"):
            raise ValueError("age_h must be a finite non-negative number")
        rec["age_h"] = round(f, 3)
    for k in ("host", "unit", "src"):
        v = str(body.get(k) or "").strip()
        if v:
            rec[k] = v[:120]
    state = _backup_hb_load()
    repos = state.setdefault("repos", {})
    repos[repo] = rec
    # undeclared-repo spam guard: heartbeat ids are producer-declared in
    # ssot.backup-repos.yml, so an unbounded map means something is
    # posting garbage — keep the newest N rather than grow forever.
    if len(repos) > BACKUP_HB_MAX_REPOS:
        for old in sorted(repos, key=lambda r: repos[r].get("at", 0))[
                :len(repos) - BACKUP_HB_MAX_REPOS]:
            del repos[old]
    _backup_hb_save(state)
    return f"heartbeat recorded for {repo} (ok={rec['ok']})"


def backup_heartbeat_view() -> dict:
    """GET /backup-heartbeat — latest-per-repo map for the watcher."""
    state = _backup_hb_load()
    return {"ok": True, "repos": state.get("repos") or {}}


# --- chaba-phone app heartbeat ingest (OPS-3032 / Chaba App v0.7) ------
# ChabaService's HeartbeatAgent POSTs /phone-heartbeat every 5 min. Same
# off-repo-state contract as /backup-heartbeat: one tiny JSON file the
# idc03 phone-watchdog reads (mtime freshness -> suppress adb GUARD
# pokes) and /phone-status exposes as the `app` section. `at` is always
# server-side receipt time so a producer clock can't skew staleness.
PHONE_APP_HB_FILE = Path(os.environ.get(
    "BOARD_API_PHONE_APP_HB",
    str(Path.home() / ".local/state/phone-app-heartbeat.json")))
PHONE_APP_HB_LOCK = Path(os.environ.get("BOARD_API_PHONE_APP_HB_LOCK",
                                       "/tmp/board-api-phone-app-hb.lock"))
PHONE_APP_STALE_S = float(os.environ.get(
    "BOARD_API_PHONE_APP_STALE_S", "900"))
PHONE_APP_FIELDS = ("version", "version_code", "ws_state", "battery_pct",
                    "battery_status", "battery_exempt", "net", "persona",
                    "input_mode", "uptime_s", "src")


def do_phone_heartbeat(body: dict) -> str:
    """POST /phone-heartbeat — one Chaba App liveness beat.

    {device?=chaba-phone, ...whitelisted fields} — latest record wins
    wholesale; unknown/oversized values are dropped, never stored raw."""
    device = str(body.get("device") or "chaba-phone").strip()[:64] \
        or "chaba-phone"
    rec = {"at": time.time(), "device": device}
    for k in PHONE_APP_FIELDS:
        v = body.get(k)
        if v is None:
            continue
        if isinstance(v, bool):
            rec[k] = v
        elif isinstance(v, (int, float)):
            if isinstance(v, float) and (v != v or
                                         v in (float("inf"), float("-inf"))):
                continue
            rec[k] = v
        else:
            s = str(v).strip()
            if s:
                rec[k] = s[:120]
    PHONE_APP_HB_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PHONE_APP_HB_FILE.parent / (PHONE_APP_HB_FILE.name + ".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False))
    tmp.replace(PHONE_APP_HB_FILE)
    return f"heartbeat recorded for {device}"


def do_sync_now() -> dict:
    """POST /sync-now — on-demand pull+render (card KNB-3801).

    Collapses the ~15-30min merge→live lag: runs git-safe-pull.sh in the
    served checkout, then board-render-guard.py (which takes
    /tmp/board-render.lock itself and card-files render failures).
    Both steps are subprocesses so a wedged git/render can't park the
    API worker; ThreadingHTTPServer keeps other requests flowing. Safe
    to spam — the scripts' own flocks serialize with the timers."""
    ver_path = REPO / "stacks/web/public/apps/board/ver.txt"
    try:
        before = ver_path.read_text().strip()
    except OSError:
        before = None
    out = {"before_ver": before}
    pull = subprocess.run(
        ["bash", str(REPO / "scripts/git-safe-pull.sh")],
        cwd=REPO, capture_output=True, text=True, timeout=180)
    out["pull"] = {"rc": pull.returncode,
                   "tail": (pull.stdout + pull.stderr).strip()[-500:]}
    if pull.returncode != 0:
        out["ok"] = False
        out["error"] = "git-safe-pull failed — see pull.tail"
        return out
    rend = subprocess.run(
        [sys.executable,
         str(REPO / "scripts/board/board-render-guard.py")],
        cwd=REPO, capture_output=True, text=True, timeout=300)
    out["render"] = {"rc": rend.returncode,
                     "tail": (rend.stdout + rend.stderr).strip()[-500:]}
    try:
        out["after_ver"] = ver_path.read_text().strip()
    except OSError:
        out["after_ver"] = None
    out["ok"] = rend.returncode == 0
    if not out["ok"]:
        out["error"] = "render failed — see render.tail"
    return out


def phone_app_view(now_ts: float) -> dict:
    """App section of GET /phone-status — the heartbeat ingest mirror."""
    try:
        raw = json.loads(PHONE_APP_HB_FILE.read_text())
    except FileNotFoundError:
        return {"available": False,
                "note": "no Chaba App heartbeat yet — app POSTs "
                        "/phone-heartbeat every 5min"}
    except (OSError, ValueError) as e:
        return {"available": False,
                "error": f"heartbeat unreadable: {e}"}
    if not isinstance(raw, dict):
        return {"available": False,
                "error": "heartbeat is not a json object"}
    app = dict(raw)
    try:
        at = float(app.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    if at > 0:
        age = max(0.0, now_ts - at)
        app["age_s"] = round(age, 1)
        app["stale"] = age > PHONE_APP_STALE_S
    else:
        app["age_s"] = None
        app["stale"] = True
    app["available"] = True
    return app


# --- chaba-phone watchdog status (OPS-3050 / Chaba App integration) -----
# Read-only file handoff: phone-watchdog.sh and board-api both run on
# idc03. The watchdog owns all probing/recovery; this endpoint only wraps
# its small status JSON so the app never repeats adb/ssh probes or parses
# card comms. The `app` section is filled by phone_app_view() above —
# the v0.7 heartbeat ingest (OPS-3032).
PHONE_WATCHDOG_STATUS_FILE = Path(os.environ.get(
    "BOARD_API_PHONE_WATCHDOG_STATUS",
    str(Path.home() / ".local/state/phone-watchdog-status.json")))
PHONE_WATCHDOG_STALE_S = float(os.environ.get(
    "BOARD_API_PHONE_WATCHDOG_STALE_S", "120"))


def phone_status_view() -> dict:
    """GET /phone-status — narrow machine-readable phone module state."""
    now_ts = time.time()
    try:
        raw = json.loads(PHONE_WATCHDOG_STATUS_FILE.read_text())
    except FileNotFoundError:
        return {"ok": False, "device": "chaba-phone", "now": now_ts,
                "error": "phone watchdog status not written yet",
                "hint": "phone-watchdog v3.10+ writes "
                        "~/.local/state/phone-watchdog-status.json",
                "app": phone_app_view(now_ts)}
    except (OSError, ValueError) as e:
        return {"ok": False, "device": "chaba-phone", "now": now_ts,
                "error": f"phone watchdog status unreadable: {e}",
                "app": phone_app_view(now_ts)}
    if not isinstance(raw, dict):
        return {"ok": False, "device": "chaba-phone", "now": now_ts,
                "error": "phone watchdog status is not a json object",
                "app": phone_app_view(now_ts)}
    watchdog = dict(raw)
    try:
        updated = float(watchdog.get("updated_at") or 0)
    except (TypeError, ValueError):
        updated = 0.0
    if updated > 0:
        age = max(0.0, now_ts - updated)
        watchdog["age_s"] = round(age, 1)
        watchdog["stale"] = age > PHONE_WATCHDOG_STALE_S
    else:
        watchdog["age_s"] = None
        watchdog["stale"] = True
    return {"ok": True,
            "device": str(watchdog.get("device") or "chaba-phone"),
            "now": now_ts,
            "watchdog": watchdog,
            "app": phone_app_view(now_ts)}


REPORT_LEDGER_YML = REPO / "docs/ssot/generated/report-ledger.yml"


PROGRAMS_YML = REPO / "docs/ssot/generated/programs.yml"


def programs_view(q: dict):
    """GET /programs — read surface over the generated program catalog
    (card program-catalog-surfaces). Regenerate with
    scripts/render-programs-catalog.py; this endpoint only reads, never writes."""
    if not PROGRAMS_YML.exists():
        return {"ok": False, "error": "programs catalog not generated",
                "hint": "run scripts/render-programs-catalog.py on a repo checkout"}
    raw = PROGRAMS_YML.read_text()
    if _q1(q, "format").strip().lower() == "yaml":
        return ("yaml", raw)
    try:
        data = yaml.load(raw, Loader=_YAML_LOAD) or {}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"programs catalog unreadable: {e}"}
    slug = _q1(q, "program").strip()
    if slug:
        progs = data.get("programs") or {}
        if slug not in progs:
            return {"ok": False, "error": f"unknown program: {slug}",
                    "programs": sorted(progs.keys())}
        return {"ok": True, "generated_at": data.get("generated_at"),
                "program": slug, **progs[slug]}
    if _q1(q, "compact").strip().lower() in ("1", "true", "yes"):
        progs = data.get("programs") or {}
        compact_progs = {
            k: {
                "status": v.get("status"),
                "cards": v.get("cards"),
                "open_requests": v.get("open_requests"),
                "flags": v.get("flags"),
            }
            for k, v in progs.items()
        }
        return {"ok": True, "generated_at": data.get("generated_at"),
                "totals": data.get("totals"), "programs": compact_progs}
    return {"ok": True, **data}


def report_ledger_view(q: dict) -> dict:
    """GET /report-ledger — read surface over the generated report-request
    ledger (card lab-report-request-ledger). Regenerate with
    scripts/report-ledger.py; this endpoint only filters, never writes.
    'Did we miss anything' = ?status=open&min_age=14."""
    if not REPORT_LEDGER_YML.exists():
        return {"ok": False, "error": "ledger not generated",
                "hint": "run scripts/report-ledger.py on a repo checkout"}
    try:
        ledger = yaml.load(REPORT_LEDGER_YML.read_text(),
                           Loader=_YAML_LOAD) or {}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"ledger unreadable: {e}"}
    reqs = ledger.get("requests") or []
    status = _q1(q, "status").strip().lower()
    if status:
        reqs = [r for r in reqs
                if str(r.get("status", "")).lower() == status]
    src = _q1(q, "source").strip()
    if src:
        reqs = [r for r in reqs if r.get("source_sink") == src]
    try:
        min_age = int(_q1(q, "min_age") or 0)
    except ValueError:
        min_age = 0
    if min_age:
        reqs = [r for r in reqs if (r.get("age_days") or 0) >= min_age]
    try:
        limit = int(_q1(q, "limit", "200") or 200)
    except ValueError:
        limit = 200
    limit = max(1, min(limit, 1000))
    return {"ok": True, "generated_at": ledger.get("generated_at"),
            "summary": ledger.get("summary"),
            "count": len(reqs), "requests": reqs[:limit]}


DATA_ASSETS_YML = REPO / "docs/ssot/generated/data-assets.yml"


def data_assets_view(q: dict) -> dict:
    """GET /data-assets — read surface over the generated data-store
    catalog (card lab-data-asset-catalog). Regenerate with
    scripts/data-asset-catalog.py; this endpoint only filters.
    'where is X' = ?q=gold; 'what's stale' = ?status=stale or ?stale=1;
    'what updates when' = update.cadence per store."""
    if not DATA_ASSETS_YML.exists():
        return {"ok": False, "error": "catalog not generated",
                "hint": "run scripts/data-asset-catalog.py on a repo "
                        "checkout"}
    try:
        cat = yaml.load(DATA_ASSETS_YML.read_text(),
                        Loader=_YAML_LOAD) or {}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"catalog unreadable: {e}"}
    stores = cat.get("stores") or []
    needle = _q1(q, "q").strip().lower()
    if needle:
        def _hit(s):
            blob = " ".join(str(s.get(k) or "") for k in
                            ("id", "path", "endpoint", "schema_hint",
                             "notes")).lower()
            blob += " " + " ".join(str(c) for c in
                                   s.get("consumers") or []).lower()
            return needle in blob
        stores = [s for s in stores if _hit(s)]
    for param, key in (("kind", "kind"), ("host", "host"),
                       ("status", "status")):
        val = _q1(q, param).strip().lower()
        if val:
            stores = [s for s in stores
                      if str(s.get(key, "")).lower() == val]
    if _q1(q, "stale") in ("1", "true", "yes"):
        stores = [s for s in stores if s.get("stale")]
    try:
        limit = int(_q1(q, "limit", "500") or 500)
    except ValueError:
        limit = 500
    limit = max(1, min(limit, 2000))
    return {"ok": True, "generated_at": cat.get("generated_at"),
            "summary": cat.get("summary"),
            "count": len(stores), "stores": stores[:limit]}


DATA_ASSETS_DB_YML = REPO / "docs/ssot/generated/data-assets-db.yml"


def data_assets_db_view(q: dict) -> dict:
    """GET /data-assets-db — read surface over the generated
    database-tier catalog (card lab-database-catalog). Regenerate
    with scripts/data-asset-catalog-db.py; this endpoint only
    filters. 'what DBs exist' = plain list; 'which copy is truth' =
    ?canonical=canonical; 'what's inside' = collections_or_tables
    per database."""
    if not DATA_ASSETS_DB_YML.exists():
        return {"ok": False, "error": "catalog not generated",
                "hint": "run scripts/data-asset-catalog-db.py on a "
                        "repo checkout"}
    try:
        cat = yaml.load(DATA_ASSETS_DB_YML.read_text(),
                        Loader=_YAML_LOAD) or {}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"catalog unreadable: {e}"}
    dbs = cat.get("databases") or []
    needle = _q1(q, "q").strip().lower()
    if needle:
        def _hit(db):
            blob = " ".join(str(db.get(k) or "") for k in
                            ("id", "engine", "notes")).lower()
            loc = db.get("location") or {}
            blob += " " + " ".join(str(loc.get(k) or "")
                                   for k in ("host", "path",
                                             "endpoint")).lower()
            blob += " " + " ".join(
                str(t.get("name") or "")
                for t in db.get("collections_or_tables") or []).lower()
            return needle in blob
        dbs = [d for d in dbs if _hit(d)]
    for param, key in (("engine", "engine"), ("host", None),
                       ("status", "status"),
                       ("canonical", "canonical_flag")):
        val = _q1(q, param).strip().lower()
        if not val:
            continue
        if key is None:
            dbs = [d for d in dbs
                   if str((d.get("location") or {}).get("host", ""))
                   .lower() == val]
        else:
            dbs = [d for d in dbs
                   if str(d.get(key, "")).lower() == val]
    try:
        limit = int(_q1(q, "limit", "200") or 200)
    except ValueError:
        limit = 200
    limit = max(1, min(limit, 1000))
    return {"ok": True, "generated_at": cat.get("generated_at"),
            "summary": cat.get("summary"),
            "count": len(dbs), "databases": dbs[:limit]}


ANSIBLE_PLAYBOOKS_DIR = REPO / "ansible" / "playbooks"

# /ansible/catalog scan cache — 170+ playbooks re-parsed per request would
# cost ~1s; key on the newest playbook mtime so any checkout update busts it.
_ansible_cat_cache = {"sig": None, "data": []}


def _ansible_readme_desc() -> dict:
    """playbooks/<name>.yml -> trailing '# ...' text from ansible/README.md."""
    desc = {}
    readme = REPO / "ansible" / "README.md"
    if not readme.exists():
        return desc
    for line in readme.read_text(errors="replace").splitlines():
        m = re.search(r"playbooks/([A-Za-z0-9_.-]+\.ya?ml)\b(.*)", line)
        if not m:
            continue
        tail = m.group(2).split("#", 1)
        if len(tail) == 2 and tail[1].strip():
            desc[m.group(1)] = tail[1].strip()
    return desc


def _ansible_catalog_scan() -> list:
    try:
        sig = max(f.stat().st_mtime
                  for f in ANSIBLE_PLAYBOOKS_DIR.glob("*.y*ml"))
    except ValueError:
        return []
    if _ansible_cat_cache["sig"] == sig:
        return _ansible_cat_cache["data"]
    desc = _ansible_readme_desc()
    out = []
    for path in sorted(ANSIBLE_PLAYBOOKS_DIR.glob("*.y*ml")):
        entry = {"name": path.name,
                 "path": f"playbooks/{path.name}",
                 "description": desc.get(path.name, "")}
        plays = []
        try:
            doc = yaml.load(path.read_text(errors="replace"),
                            Loader=_YAML_LOAD)
        except Exception:  # noqa: BLE001 — unreadable playbook still listed
            doc = None
        if isinstance(doc, list):
            for play in doc:
                if not isinstance(play, dict):
                    continue
                pv = play.get("vars")
                pvars = sorted(pv.keys()) if isinstance(pv, dict) else []
                if play.get("import_playbook"):
                    imp = play["import_playbook"]
                    for one in (imp if isinstance(imp, list) else [imp]):
                        plays.append({"import": str(one), "vars": pvars})
                    continue
                if not play.get("hosts") and not play.get("name"):
                    continue
                plays.append({
                    "name": str(play.get("name") or ""),
                    "hosts": str(play.get("hosts") or ""),
                    "vars": pvars})
        entry["plays"] = plays
        out.append(entry)
    _ansible_cat_cache["sig"] = sig
    _ansible_cat_cache["data"] = out
    return out


def ansible_catalog_view(q: dict) -> dict:
    """GET /ansible/catalog[?q=&host=&name=&limit=] — read-only discovery
    surface over ansible/playbooks/ for agents (card OPS-3657). Answers
    'which playbook does X' without a repo checkout; execution stays on
    scripts/ansible-run.sh on the controller (tony-dell)."""
    if not ANSIBLE_PLAYBOOKS_DIR.is_dir():
        return {"ok": False, "error": "ansible/playbooks not in checkout"}
    cat = _ansible_catalog_scan()
    name = _q1(q, "name").strip()
    if name:
        cat = [c for c in cat
               if c["name"] == name or c["path"].endswith("/" + name)]
    needle = _q1(q, "q").strip().lower()
    if needle:
        def _hit(c):
            blob = (c["name"] + " " + c["description"] + " "
                    + " ".join(str(p.get("hosts") or p.get("import") or "")
                               for p in c["plays"])).lower()
            return needle in blob
        cat = [c for c in cat if _hit(c)]
    host = _q1(q, "host").strip().lower()
    if host:
        cat = [c for c in cat
               if any(host in str(p.get("hosts") or "").lower()
                      for p in c["plays"])]
    try:
        limit = int(_q1(q, "limit", "500") or 500)
    except ValueError:
        limit = 500
    limit = max(1, min(limit, 1000))
    return {"ok": True, "count": len(cat), "playbooks": cat[:limit],
            "hints": {
                "run": ("scripts/ansible-run.sh playbooks/<name>.yml "
                        "--limit <host> [--check --diff]"),
                "controller": "tony-dell ~/CascadeProjects/chaba",
                "ledger": ("ansible-ledger.py tail -n 20 — controller-local "
                           "~/.local/state/chaba/ansible-runs.jsonl"),
                "procedure": "docs/kb/ansible-fleet-change-procedure.md"}}


CARDS_JSON = REPO / "stacks/web/public/apps/board/cards.json"

# The read-side contract (AUD-1033, card ops-manual-command-api-mcp-
# efficiency-audit): one small filtered/projected surface so neither
# agents nor daemons pay the whole-board dump for a single fact.
# action_status is synthesized in _project from action.status — compact
# and fields= readers must be able to see queued/claimed state without
# paying for the whole action dict (OPS-1107: clients filtering client-
# side on a projection that lacked action saw "no queued cards").
COMPACT_FIELDS = ("id", "title", "column", "updated", "priority", "ref",
                  "action_status")
# compact=2 (board-api-compact-cards): the card-detail tier — brief+spec
# for summary/answer surfaces, without the comms list or the action
# dict. action_status stays synthesized (OPS-1107).
COMPACT2_FIELDS = ("id", "ref", "title", "column", "priority", "updated",
                   "brief", "spec", "action_status")
# KNB-0147: `summary=1` is the cheap overview projection. It is the same
# field set as compact=1 — kept as a distinct named constant so overview
# callers get a stable, discoverable contract that can be trimmed further
# later without silently changing compact's shape.
SUMMARY_FIELDS = COMPACT_FIELDS
# Gzip only pays off above ~1KB; the full /cards dump is ~15MB so it always
# qualifies, while small replies stay untouched for legacy clients.
GZIP_MIN_BYTES = 1024
CARDS_MAX_LIMIT = 1000


_card_read_cache = {}
_card_read_lock = threading.Lock()

# cards.json payload parse cache — the rendered dump is ~5MB; re-reading
# + re-parsing it on every load_cards() call was a fixed ~100ms+ tax on
# every /cards and /board/* request. Keyed on the file signature so any
# renderer rewrite invalidates it (board-api-perf-write-lock-next-latency).
_cards_json_cache = {"sig": None, "payload": {}}

# Board generation — bumped by load_cards() whenever the set of card-file
# signatures changes, regardless of which process wrote them (board-api,
# kanban-commit, merge-sweep, hand edits). Read-side materializations
# (e.g. /board/next) key their cache on this instead of wall-clock TTLs,
# so external writers invalidate correctly with no coupling.
_board_gen = 0
_board_sig = {}

# /board/next materialization — rank_next_cards scans every card's text
# (~0.5-2s on a full board); the result only changes when the board does,
# so cache it under _board_gen. Writes from ANY process bust it via the
# signature diff in load_cards.
_next_view = {"gen": None, "result": None}
_next_view_mu = threading.Lock()

# Read-side latency telemetry — /lock-stats already histograms the write
# flock; this gives the same visibility for computed views so the
# /board/next SLO (docs/kb/board-api-perf-slo.md) is checkable live.
_view_stats = {}
_view_stats_mu = threading.Lock()


def _view_stat(path: str, ms: float, tag: str = "") -> None:
    with _view_stats_mu:
        st = _view_stats.setdefault(
            path, {"n": 0, "total_ms": 0.0, "max_ms": 0.0})
        st["n"] += 1
        st["total_ms"] = round(st["total_ms"] + ms, 1)
        st["max_ms"] = max(st["max_ms"], round(ms, 1))
        if tag:
            st[tag] = st.get(tag, 0) + 1


def load_cards() -> dict:
    """Current canonical cards with legacy rendered board metadata.
    Unreadable canonical sources fail explicitly, never as stale/empty data."""
    global _board_gen, _board_sig
    try:
        jsig = (lambda s: (s.st_mtime_ns, s.st_ctime_ns,
                           s.st_ino, s.st_size))(CARDS_JSON.stat())
    except OSError:
        jsig = None
    if jsig is not None and _cards_json_cache["sig"] == jsig:
        payload = _cards_json_cache["payload"]
    else:
        try:
            payload = json.loads(CARDS_JSON.read_text()) or {}
        except (OSError, ValueError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        if jsig is not None:
            _cards_json_cache["sig"] = jsig
            _cards_json_cache["payload"] = payload
    if not CARD_DIR.is_dir():
        raise OSError("canonical card directory missing")
    with _card_read_lock:
        current = {}
        cards = []
        for path in sorted(CARD_DIR.glob("*.yml")):
            stat = path.stat()
            signature = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_size)
            cached = _card_read_cache.get(path)
            if cached and cached[0] == signature:
                card = cached[1]
            else:
                card = load(path)
                card.setdefault("id", path.stem)
            current[path] = (signature, card)
            cards.append(card)
        _card_read_cache.clear()
        _card_read_cache.update(current)
        sig_now = {p: s for p, (s, _card) in current.items()}
        if sig_now != _board_sig:
            _board_sig = sig_now
            _board_gen += 1
    return dict(payload, cards=cards)


def _lane_state_dir() -> Path:
    """DevNest lane state dir — read-only mirror of
    scripts/devnest/lane_gate.state_dir()."""
    env = os.environ.get("OPENCODE_LANE_STATE")
    if env:
        return Path(env)
    base = Path(os.environ.get("XDG_STATE_HOME")
                or Path.home() / ".local" / "state")
    return base / "opencode-lane"


def _lane_metrics(card_id: str = "", job_id: str = "",
                  limit: int = 25) -> list:
    """Read-only slice of the DevNest lane ledger (metrics.jsonl,
    METRIC_FIELDS — scripts/devnest/lane_gate.py): latest rows first."""
    out = []
    f = _lane_state_dir() / "metrics.jsonl"
    if not f.is_file():
        return out
    try:
        lines = f.read_text().splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            m = json.loads(ln)
        except (ValueError, TypeError):
            continue
        if not isinstance(m, dict):
            continue
        if card_id and m.get("card") != card_id:
            continue
        if job_id and m.get("job_id") != job_id:
            continue
        out.append(m)
    out.sort(key=lambda m: (str(m.get("at") or ""),
                            str(m.get("job_id") or "")), reverse=True)
    return out[: max(1, min(limit, 100))]


def _usage_for_job(job_id: str = "") -> dict:
    """Runner taskdir usage.json (input/output/cache tokens, exit_code,
    verdict, artifact_landed — scripts/board/runner-agent.py) — read-only."""
    if not job_id:
        return {}
    try:
        u = json.loads((DISPATCH_TASKS / job_id / "usage.json").read_text())
    except (OSError, ValueError):
        return {}
    return u if isinstance(u, dict) else {}


def _envelope_for_job(job_id: str = ""):
    """Committed DevNest envelope (evals/opencode-lane/jobs/<job_id>.yaml)
    — read-only, best-effort."""
    if not job_id:
        return None
    for p in (REPO / "evals" / "opencode-lane" / "jobs" / (job_id + ".yaml"),
              REPO / "evals" / "opencode-lane" / "jobs" / (job_id + ".yml")):
        try:
            if p.is_file():
                v = yaml.safe_load(p.read_text())
                return v if isinstance(v, dict) else None
        except (OSError, ValueError):
            continue
    return None


def _lane_evidence(job_id: str = "", card_id: str = "",
                   limit: int = 25) -> list:
    """Merged evidence rows for the control pane (KNB-0229 design §4):
    per job — ledger metric + usage.json + committed envelope, newest
    first."""
    out = []
    for m in _lane_metrics(card_id=card_id, job_id=job_id, limit=limit):
        job = {k: m.get(k) for k in (
            "job_id", "card", "executor", "profile", "model", "provider",
            "stage", "task_class",
            "input_tokens", "cache_read_tokens", "cache_write_tokens",
            "output_tokens", "provider_cost_usd", "combined_cost_usd",
            "wall_s", "queue_s", "retries", "tool_denials",
            "verifier_pass", "artifact_landed", "failure_reason",
            "escalated", "at")
            if m.get(k) is not None}
        usage = _usage_for_job(str(m.get("job_id") or ""))
        if usage:
            job["usage"] = usage
        env = _envelope_for_job(str(m.get("job_id") or ""))
        if env is not None:
            job["envelope"] = env
        out.append(job)
    return out


def _q1(q: dict, name: str, default: str = "") -> str:
    v = q.get(name)
    return v[0] if v else default


def _truthy(v: str) -> bool:
    return v.strip().lower() in ("1", "true", "yes", "on")


def _accepts_gzip(header: str) -> bool:
    """True when Accept-Encoding explicitly allows gzip (q>0) (KNB-0147).
    Absent, `identity` and `gzip;q=0` stay uncompressed so legacy clients
    are untouched."""
    for part in (header or "").lower().split(","):
        bits = [b.strip() for b in part.split(";")]
        if bits[0] != "gzip":
            continue
        for param in bits[1:]:
            if param.startswith("q="):
                try:
                    return float(param[2:]) > 0
                except ValueError:
                    return False
        return True
    return False


def _field_set(q: dict) -> set:
    fv = _q1(q, "fields").strip()
    if fv.lower() == "all":
        # KNB-0147: explicit full-body opt-out. Before this, fields=all
        # matched no card key and silently projected every card to {}.
        return set()
    cv = _q1(q, "compact").strip()
    if cv and cv.lower() not in ("0", "false", "no", "off"):
        # compact=2 is the detail tier; any other enabled value is the
        # original slim tier. Before this, compact=2 fell through to a
        # full-card dump — the heaviest possible miss.
        return set(COMPACT2_FIELDS) if cv == "2" else set(COMPACT_FIELDS)
    if _truthy(_q1(q, "summary")):
        # KNB-0147: cheap overview projection — no comms/spec/brief.
        return set(SUMMARY_FIELDS)
    return {f.strip() for f in fv.split(",") if f.strip()}


def _comms_tail(q: dict):
    """comms_tail=<n> keeps only the last n comms entries per card;
    0 drops comms entirely. None = untouched."""
    raw = _q1(q, "comms_tail").strip()
    if not raw:
        return None
    try:
        return max(0, int(raw))
    except ValueError:
        return None


def _tail_comms(card: dict, n: int) -> dict:
    comms = card.get("comms")
    if not isinstance(comms, list):
        return card
    out = dict(card)                    # never mutate the read-side cache
    out["comms"] = comms[-n:] if n else []
    out["comms_total"] = len(comms)
    return out


def _project(card: dict, fields: set) -> dict:
    if not fields:
        return card
    out = {k: card.get(k) for k in fields if k in card}
    if "action_status" in fields:
        out["action_status"] = (_act(card)).get("status")
    return out


def card_query(cards: list, q: dict) -> dict:
    """Filtered/projected read over rendered cards (AUD-1033 contract):
    filters -> pagination -> field projection, in that order, so count/
    total describe the filtered set and truncation is honest."""
    out = list(cards)
    cid = _q1(q, "id")
    if cid:
        out = [c for c in out if c.get("id") == cid]
    col = _q1(q, "column")
    if col:
        out = [c for c in out if c.get("column") == col]
    st = _q1(q, "action_status")
    if st:
        out = [c for c in out
               if (_act(c)).get("status") == st]
    since = _q1(q, "since")
    if since:
        out = [c for c in out if str(c.get("updated") or "") >= since]
    total = len(out)
    try:
        off = max(0, int(_q1(q, "offset", "0")))
    except ValueError:
        off = 0
    try:
        lim = int(_q1(q, "limit", "0"))
    except ValueError:
        lim = 0
    lim = min(lim, CARDS_MAX_LIMIT) if lim else 0
    page = out[off: off + lim if lim else None]
    fields = _field_set(q)
    page = [_project(c, fields) for c in page]
    tail = _comms_tail(q)
    if tail is not None:
        page = [_tail_comms(c, tail) for c in page]
    return {"ok": True, "count": len(page), "total": total,
            "offset": off, "truncated": off + len(page) < total,
            "cards": page}


def queue_view() -> dict:
    """GET /queue — the ready-package projection (KNB-1007): queued cards
    in claim-drain order with per-runner verdicts and in-flight claims.
    Read-only; verdicts fresher than READY_STALE_S count as live."""
    cards = (load_cards().get("cards") or [])
    now_ts = time.time()
    hosts_in = (_ready_load().get("hosts") or {})
    hosts = {}
    for h, hb in hosts_in.items():
        age = now_ts - ((hb or {}).get("at") or 0)
        hosts[h] = {"at": (hb or {}).get("at"),
                    "age_s": int(age),
                    "stale": age > READY_STALE_S,
                    "active": (hb or {}).get("active") or [],
                    "meta": (hb or {}).get("meta") or {}}
    # claim availability (KNB-3773): denied/suspended hosts keep their
    # heartbeat + active rows but stop voting in eligible/blocked/
    # unreported — their verdicts are not live claim capacity.
    try:
        deny = dr.claim_denied_hosts()
        susp = dr.claim_suspended_hosts()
    except Exception:
        deny, susp = {}, {}
    avail_ok = set()
    for h, hb in hosts.items():
        ch = dr.canon_host(h)
        if ch in deny:
            hb["avail"], hb["avail_reason"] = "denied", deny[ch]
        elif ch in susp:
            hb["avail"], hb["avail_reason"] = "suspended", susp[ch]
        else:
            hb["avail"], hb["avail_reason"] = "ok", ""
            avail_ok.add(h)

    def verdicts_for(cid: str) -> dict:
        return {h: v for h, hb in hosts_in.items()
                for cv in [((hb or {}).get("verdicts") or {}).get(cid)]
                if cv is not None
                for v in [cv]}

    queued_all = [c for c in cards
                  if (_act(c)).get("status") == "queued"]
    claimable_cards, waiting = [], []
    seen_wait = set()
    for c in queued_all:
        reason = queue_wait_reason(c)
        if reason:
            waiting.append((c, reason))
            seen_wait.add(c.get("id"))
        else:
            claimable_cards.append(c)
    # The write door parks human-owned work at idle/failed + awaiting_action
    # instead of queued — keep that explicit wait visible here too, or the
    # card would vanish from every queue surface.
    for c in cards:
        cid = c.get("id") or ""
        a = _act(c)
        if (cid in seen_wait or a.get("status") == "queued"
                or a.get("status") in ("running", "starting", "claimed",
                                       "done")
                or c.get("column") == "done"
                or not c.get("awaiting_action")):
            continue
        reason = queue_wait_reason(c)
        if reason:
            waiting.append((c, reason))
            seen_wait.add(cid)
    try:
        claimable_cards = dr.sort_claimable(claimable_cards)
    except Exception:
        pass  # dr unavailable -> keep board order; still truthful
    waiting.sort(key=lambda cr: str(cr[0].get("updated") or ""))

    out_q = []
    for i, c in enumerate(claimable_cards, 1):
        cid = c.get("id") or ""
        a = _act(c)
        v = verdicts_for(cid)
        fresh = {h: x for h, x in v.items()
                 if now_ts - (x.get("at") or 0) <= READY_STALE_S
                 and h in avail_ok}
        out_q.append({
            "pos": i, "id": cid, "ref": c.get("ref") or "",
            "title": c.get("title") or "",
            "priority": c.get("priority") or "",
            "updated": c.get("updated") or "",
            "action": {k: a.get(k) for k in
                       ("repo", "type", "lane", "executor", "model",
                        "labels", "host", "target_host", "runner")
                       if a.get(k) not in (None, "", [])},
            "eligible": sorted(h for h, x in fresh.items()
                               if x.get("ok")),
            "blocked": {h: (x.get("reason") or "blocked")
                        for h, x in fresh.items() if not x.get("ok")},
            "verdicts": v,
            "unreported": sorted(
                h for h, hb in hosts.items()
                if not hb["stale"] and h in avail_ok and h not in v)})

    out_wait = []
    for c, reason in waiting:
        cid = c.get("id") or ""
        a = _act(c)
        kind, owner = _wait_kind(c)
        open_reqs = [str(r.get("id") or "?") for r in _reqs(c)
                     if r.get("status") not in ("answered", "closed")]
        if open_reqs:
            next_action = "answer open request(s): " + ", ".join(open_reqs)
        elif kind == "human":
            next_action = "human decision — not runner-dispatchable"
        else:
            next_action = ("fix action.type/executor/lane or declare a "
                           "served lane")
        out_wait.append({
            "id": cid, "ref": c.get("ref") or "",
            "title": c.get("title") or "",
            "priority": c.get("priority") or "",
            "updated": c.get("updated") or "",
            "kind": kind,
            "reason": reason,
            "owner": owner,
            "next_action": next_action,
            "action": {k: a.get(k) for k in
                       ("repo", "type", "lane", "executor", "model",
                        "labels", "host", "target_host", "runner")
                       if a.get(k) not in (None, "", [])}})

    # in-flight: card action.status plus the runner's own active report
    # (richer — unit name + start epoch) when one exists
    active_by_card = {}
    for h, hb in hosts_in.items():
        for a in (hb or {}).get("active") or []:
            if a.get("id"):
                active_by_card[a["id"]] = {"host": h, **a}
    claimed = []
    for c in cards:
        a = _act(c)
        if a.get("status") not in ("claimed", "running", "starting"):
            continue
        cid = c.get("id") or ""
        rep = active_by_card.get(cid) or {}
        claimed.append({
            "id": cid, "ref": c.get("ref") or "",
            "title": c.get("title") or "",
            "status": a.get("status"),
            "host": rep.get("host") or a.get("runner")
                    or _claim(c).get("host") or "",
            "unit": rep.get("unit") or a.get("task_id") or "",
            "at": rep.get("at") or "",
            "repo": a.get("repo") or ""})
    return {"ok": True, "at": now(), "stale_after_s": READY_STALE_S,
            "hosts": hosts, "queued": out_q, "human_waiting": out_wait,
            "counts": {"queued": len(out_q), "human_waiting": len(out_wait),
                       "claimed": len(claimed)},
            "claimed": claimed,
            # lane-capacity pressure (soft-throttle card): the devin
            # semaphore's spend/throttle state rides the queue
            # projection so consumers that only read /queue still see
            # a capped-or-trickling lane before claims start failing
            "lanes": {"devin": _devin_lane_pressure()}}


def _vitals_cadence_s(lines: list[str]) -> float | None:
    """Median seconds between the last snapshot timestamps — the
    producer's observed cadence. None when fewer than two stamps
    parse. Used to scale stale_after_s: a 30-min vitals producer that
    dies must dim in ~1.5h, not coast as 'fresh' for the 26h daily
    ceiling (card fleet-dock-vitals-fresher-than-daily)."""
    stamps = []
    for ln in lines[-40:]:
        try:
            at = json.loads(ln).get("at")
        except Exception:
            continue
        try:
            ts = datetime.fromisoformat(str(at))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone(timedelta(hours=7)))
            stamps.append(ts.timestamp())
        except (TypeError, ValueError):
            continue
    stamps.sort()
    deltas = [b - a for a, b in zip(stamps, stamps[1:]) if b > a]
    if not deltas:
        return None
    deltas.sort()
    return deltas[len(deltas) // 2]


def fleet_vitals_view() -> dict:
    """GET /fleet-vitals — latest host-vitals snapshot from the
    fleet-status producer (card board4-fleet-dock vitals column).

    Reads only the tail of ~/.local/state/fleet-vitals.jsonl — one
    appended jsonl line per producer run — so the board's 30s poll
    stays O(file tail) with no locks and no upstream calls. Producer
    keys are compact (d/m/l/f/u/o/rb/s); they are expanded here so
    consumers get self-describing fields. A missing/stale snapshot is
    data, not an error — hosts render absent/dimmed, never a 5xx.

    stale_after_s self-tunes to the observed producer cadence (3x the
    median snapshot interval, floored at 1h, capped at
    FLEET_VITALS_STALE_S): daily producer -> 26h as before; the
    chaba-fleet-vitals 30-min lane -> ~1.5h so a dead freshness lane
    dims instead of silently falling back to daily-grade staleness."""
    out = {"ok": True, "at": "", "age_s": None,
           "stale_after_s": FLEET_VITALS_STALE_S, "stale": True,
           "hosts": {}}
    try:
        size = FLEET_VITALS_FILE.stat().st_size
        with FLEET_VITALS_FILE.open("rb") as fh:
            fh.seek(max(0, size - 262144))
            tail = fh.read().decode("utf-8", "replace")
    except FileNotFoundError:
        out["note"] = "no fleet-vitals snapshot on this host yet"
        return out
    except Exception as e:
        return {"ok": False,
                "error": f"fleet-vitals unreadable: {e}"[:160]}
    lines = [ln for ln in tail.splitlines() if ln.strip()]
    if not lines:
        out["note"] = "fleet-vitals snapshot file is empty"
        return out
    cad = _vitals_cadence_s(lines)
    if cad:
        out["stale_after_s"] = int(min(
            FLEET_VITALS_STALE_S, max(3600, 3 * cad)))
    try:
        snap = json.loads(lines[-1])
    except Exception:
        return {"ok": False, "error": "fleet-vitals snapshot unparseable"}
    at_s = str(snap.get("at") or "")
    out["at"] = at_s
    try:
        ts = datetime.fromisoformat(at_s)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone(timedelta(hours=7)))
        age = time.time() - ts.timestamp()
        out["age_s"] = max(0, int(age))
        out["stale"] = age > out["stale_after_s"]
    except (TypeError, ValueError):
        pass
    vit = snap.get("v")
    hosts = {}
    for alias, m in (vit.items() if isinstance(vit, dict) else []):
        if not isinstance(m, dict):
            continue
        hosts[str(alias)] = {
            "load": m.get("l"),
            "mem_avail": m.get("m"),
            "disk": m.get("d"),
            "failed": m.get("f"),
            "uptime": m.get("u"),
            "upgradable": m.get("o"),
            "reboot": bool(m.get("rb")),
            "sw_behind": m.get("s") or 0}
    out["hosts"] = hosts
    return out


def _commit_outbox_pending() -> int | None:
    """Pending durable commit-outbox entries (gave-up writes awaiting
    the sweep). None when the dir can't be listed — never raises: this
    runs on the liveness path."""
    try:
        return sum(1 for _ in OUTBOX_DIR.glob("*.json"))
    except OSError:
        return None


def _health_payload() -> dict:
    """Liveness + degradation surface for board-api-watchdog (card
    board-api-wedge-watchdog-v2). HTTP 200 alone must not hide a wedged
    outbox or a dead WP upstream, so the payload carries the pending
    outbox depths and the WP write stats. Every probe stays cheap: one
    small dir glob + one small JSONL read, no locks, no upstream calls."""
    payload = {
        "ok": True,
        "uptime_s": int(time.time() - _PROC_STARTED),
        "commit_outbox_pending": _commit_outbox_pending(),
        "pub_outbox_pending": None,
        "pub_outbox_due": None,
        "last_wp_write_ts": _wp_write_stats.get("last_ok"),
        "last_wp_write_fail_ts": _wp_write_stats.get("last_fail"),
        "wp_write_fail_streak": int(
            _wp_write_stats.get("fail_streak") or 0),
    }
    try:
        box = pub.Outbox(PUB_STATE_DIR)
        payload["pub_outbox_pending"] = box.pending_count()
        payload["pub_outbox_due"] = box.due_count()
    except Exception:
        pass
    return payload


class H(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        # a dead/half-open client must not pin a handler thread forever —
        # threads piling up on stalled sockets was part of the 2026-11-16
        # thread-count symptom
        self.connection.settimeout(120)

    def _send(self, code: int, obj):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode()
        zipped = (len(body) >= GZIP_MIN_BYTES
                  and _accepts_gzip(self.headers.get("Accept-Encoding", "")))
        if zipped:
            body = gzip.compress(body)
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            # Vary on every representation so a Caddy/CDN cache cannot
            # hand a gzip body to an identity-only client (KNB-0147).
            self.send_header("Vary", "Accept-Encoding")
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # client timed out/disconnected after the write already
            # landed — the mutation is committed, only the reply is lost
            sys.stderr.write("board-api reply dropped: client gone\n")

    def log_message(self, fmt, *args):
        sys.stderr.write("board-api %s\n" % (fmt % args))

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path == "/health":
            return self._send(200, _health_payload())
        if path == "/cards" or path.startswith("/card/"):
            try:
                payload = load_cards()
            except (OSError, ValueError, yaml.YAMLError):
                return self._send(503, {"error": "canonical card store unavailable"})
        if path == "/cards":
            if not payload:
                return self._send(404, {"error": "no cards.json yet"})
            q = parse_qs(url.query)
            if not q:
                return self._send(200, payload)
            return self._send(
                200, card_query(payload.get("cards") or [], q))
        if path == "/card" or path == "/card/":
            return self._send(400, {
                "error": "missing card id",
                "hint": "use /card/<id> or /cards?id=<id>"})
        if path.startswith("/card/"):
            cid = unquote(path[len("/card/"):])
            hit = next((c for c in (payload.get("cards") or [])
                        if c.get("id") == cid or c.get("ref") == cid),
                       None)
            if hit is None:
                # archived cards leave cards.json — resolve them via the
                # archive index so lookups keep working (KNB-1178)
                ap = _archive_index().get(cid)
                if ap is None:
                    return self._send(404, {"error": "card not found",
                                            "id": cid})
                hit = load(ap)
            q = parse_qs(url.query)
            card = _project(hit, _field_set(q))
            tail = _comms_tail(q)
            if tail is not None:
                card = _tail_comms(card, tail)
            return self._send(200, {"ok": True, "card": card})
        if path == "/jobs":
            # Read-only evidence for the control pane (KNB-0229 design §4):
            # DevNest lane metrics + runner usage.json + envelope per
            # card/job. Never a write — board-api stays the card mutation
            # door; this is the read door for execution evidence.
            q = parse_qs(url.query)
            card_id = _q1(q, "card").strip()
            job_id = _q1(q, "job_id").strip()
            if not card_id and not job_id:
                return self._send(400, {"error": "card= or job_id= required"})
            try:
                limit = int(_q1(q, "limit", "25") or 25)
            except ValueError:
                limit = 25
            return self._send(200, {
                "ok": True,
                "jobs": _lane_evidence(job_id=job_id, card_id=card_id,
                                       limit=limit)})
        if path == "/nest-jobs":
            # Read-only nest_job CPT mirror listing (OPS-0923) — the
            # status side of queue reconciliation; WP creds stay
            # server-side, callers get slug/status/meta only.
            q = parse_qs(url.query)
            slug = _q1(q, "slug").strip()
            try:
                limit = int(_q1(q, "limit", "200") or 200)
            except ValueError:
                limit = 200
            limit = max(1, min(limit, 500))
            try:
                return self._send(200, {
                    "ok": True,
                    **_nest_jobs(slug=slug, limit=limit,
                                 comms=_q1(q, "comms") == "1")})
            except UpstreamError as e:
                return self._send(502, {"error": str(e)})
        if path == "/queue":
            try:
                return self._send(200, queue_view())
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if path == "/fleet-vitals":
            try:
                return self._send(200, fleet_vitals_view())
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if path == "/host-status":
            # Live-first host answer (card ada-status-live-state-preference,
            # OPS-1045): heartbeat/nest-mgr/runner surfaces BEFORE board
            # records; board claims carry ages; contradictions flagged.
            q = parse_qs(url.query)
            host = _q1(q, "host").strip()
            if not host:
                return self._send(400, {
                    "error": "host= required",
                    "hint": "/host-status?host=kk-mac"})
            try:
                cards = load_cards().get("cards") or hs.default_cards()
            except Exception:
                cards = hs.default_cards()
            try:
                return self._send(200, hs.host_status(host, cards=cards))
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if path == "/lock-stats":
            with _lock_stats_mu:
                snap = json.loads(json.dumps(_lock_stats))
            with _view_stats_mu:
                views = json.loads(json.dumps(_view_stats))
            return self._send(200, {
                "ok": True,
                "buckets_s": list(_LOCK_STAT_BUCKETS),
                "paths": snap,
                "views": views,
                "held_now": _lock_holds_snapshot(),
                "lock_hold_alert_s": LOCK_HOLD_ALERT_S})
        if path == "/backup-heartbeat":
            return self._send(200, backup_heartbeat_view())
        if path == "/phone-status":
            return self._send(200, phone_status_view())
        if path == "/report-ledger":
            return self._send(200, report_ledger_view(parse_qs(url.query)))
        if path == "/data-assets":
            return self._send(200, data_assets_view(parse_qs(url.query)))
        if path == "/data-assets-db":
            return self._send(200, data_assets_db_view(parse_qs(url.query)))
        if path == "/programs":
            res = programs_view(parse_qs(url.query))
            if isinstance(res, tuple) and res[0] == "yaml":
                body = res[1].encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/yaml; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return self._send(200 if res.get("ok") else 404, res)
        if path == "/ansible/catalog":
            return self._send(200, ansible_catalog_view(parse_qs(url.query)))
        if path == "/brake":
            try:
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    state = _brake_load()
                    if not isinstance(state, dict):
                        state = {}
                    now_ts = time.time()
                    active = _brake_active(state, now_ts)
                    # prune expired entries from disk opportunistically
                    _brake_save(state)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "families": active,
                                        "now": now_ts})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if path == "/devin-lane":
            # fleet devin-session semaphore status (OPS-2527) — same
            # cheap-flock discipline as /brake: reconcile + read, no
            # card writes, no render
            try:
                q = parse_qs(url.query)
                host = _q1(q, "host").strip()
                if host and not dr.HOST_ID_RE.match(host):
                    return self._send(400, {
                        "error": "host must be a valid host id"})
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    state = _devin_lane_load()
                    now_ts = time.time()
                    live = _devin_lane_reconcile(state, now_ts)
                    reason, retry = _devin_lane_gate(
                        state, host or "?", now_ts, live)
                    day = _devin_lane_day(state)
                    budget = _devin_lane_budget(state, day)
                    _devin_lane_save(state)
                    res = {"op": "status", "gate": DEVIN_LANE_GATE,
                           "cap": DEVIN_LANE_CAP,
                           "effective_cap": _devin_lane_cap(state),
                           **budget,
                           "day_cap": DEVIN_LANE_DAY_CAP,
                           "day_used": _devin_lane_day_used(day),
                           "cap_decay_until":
                               state.get("cap_decay_until") or 0,
                           "inflight": live,
                           "would_deny": reason,
                           "retry_after_s": retry,
                           "brake": state.get("brake") or {},
                           "stats": {"today": _ict_day(),
                                     "days": state.get("stats") or {}},
                           "leases": [
                               {"host": e.get("host"),
                                "owner": e.get("owner"),
                                "key": e.get("key"),
                                "card": e.get("card"),
                                "unit": e.get("unit"),
                                "until": e.get("until")}
                               for _lk, e in _devin_lane_active_leases(
                                   state, None, None)][:100]}
                finally:
                    lf.close()
                return self._send(200, {"ok": True, **res})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        if path == "/news-candidates":
            # OPS-2607 review surface — unreviewed/promoted/dismissed
            # news-event candidates from the served checkout's
            # experiments/fdi-sector-impact/data/news_candidates.jsonl
            q = parse_qs(url.query)
            try:
                return self._send(200, {"ok": True,
                                        **do_news_candidates(q)})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(503, {"error": str(e)})
        if path.startswith("/board/"):
            return self._board_view(path, url.query)
        self._send(404, {"error": "not found"})

    def _board_cards(self):
        """Full card list for /board/* views — same source as /cards."""
        try:
            return load_cards().get("cards") or []
        except (OSError, ValueError, yaml.YAMLError):
            raise UpstreamError("canonical card store unavailable")

    def _board_card(self, q):
        """Resolve ?ref= to the canonical card via board_views."""
        ref = _q1(q, "ref").strip()
        if not ref:
            self._send(400, {"error": "ref= required"})
            return None
        try:
            return bv.resolve_card(ref, self._board_cards())
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except LookupError as e:
            self._send(404, {"error": str(e)})
        return None

    def _board_view(self, path: str, query: str):
        """GET /board/* — computed board views (card
        nesttools-phase2-thin-adapter). All read-only; the heavy logic
        lives in scripts/board/board_views.py so every agent lane shares
        one implementation instead of reimplementing it per bridge."""
        q = parse_qs(query)
        try:
            if path == "/board/resolve":
                ref = _q1(q, "ref").strip()
                if not ref:
                    return self._send(400, {"error": "ref= required"})
                try:
                    card = bv.resolve_card(ref, self._board_cards())
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                except LookupError as e:
                    return self._send(404, {"error": str(e)})
                return self._send(200, {
                    "ok": True, "operation": "resolve",
                    "card": bv.safe_card(card)})
            if path == "/board/next":
                t_view = time.monotonic()
                cards = self._board_cards()
                gen = _board_gen
                with _next_view_mu:
                    hit = (_next_view["gen"] == gen
                           and _next_view["result"] is not None)
                    ranked = _next_view["result"] if hit else None
                if ranked is None:
                    ranked = bv.rank_next_cards(cards)
                    with _next_view_mu:
                        _next_view["gen"] = gen
                        _next_view["result"] = ranked
                _view_stat("/board/next",
                           (time.monotonic() - t_view) * 1000,
                           "hit" if hit else "miss")
                return self._send(200, {
                    "ok": True, "operation": "next",
                    "cards": ranked,
                    "cache": "hit" if hit else "miss",
                    "mutations_performed": []})
            if path == "/board/pick":
                strategy = _q1(q, "strategy", "sweep").strip() or "sweep"
                if strategy not in bv.PICK_STRATEGIES:
                    return self._send(400, {
                        "error": f"strategy must be one of "
                                 f"{list(bv.PICK_STRATEGIES)}"})
                try:
                    limit = int(_q1(q, "limit", "5") or 5)
                    days = int(_q1(q, "days", "3") or 3)
                except ValueError:
                    return self._send(400, {
                        "error": "limit=/days= must be integers"})
                picks = bv.pick_cards(self._board_cards(), strategy,
                                      days, max(1, min(limit, 20)))
                return self._send(200, {
                    "ok": True, "operation": "pick",
                    "strategy": strategy,
                    "days": days,
                    "candidates": picks,
                    "selection_mode": "tokens",
                    "mutations_performed": []})
            if path == "/board/attention":
                try:
                    oldest = int(_q1(q, "oldest", "5") or 5)
                except ValueError:
                    oldest = 5
                return self._send(200, bv.attention(
                    self._board_cards(), max(0, min(oldest, 20))))
            if path == "/board/needs-you":
                return self._send(200, bv.needs_you(self._board_cards()))
            if path == "/board/sweep":
                try:
                    window = int(_q1(q, "window_hours", "24") or 24)
                    limit = int(_q1(q, "limit", "50") or 50)
                except ValueError:
                    return self._send(400, {
                        "error": "window_hours=/limit= must be integers"})
                doing = [c for c in self._board_cards()
                         if c.get("column") in bv._SWEEP_CARD_COLUMNS]
                return self._send(200, bv.kanban_sweep(
                    queue_view(), doing, window, limit))
            if path == "/board/context":
                card = self._board_card(q)
                if card is None:
                    return
                try:
                    max_files = int(_q1(q, "max_files", "8") or 8)
                    head = int(_q1(q, "head", "40") or 40)
                except ValueError:
                    max_files, head = 8, 40
                markdown = bv.card_context_pack(
                    card, REPO, max(1, min(max_files, 30)),
                    max(1, min(head, 200)))
                return self._send(200, {
                    "ok": True, "operation": "card-context",
                    "card": bv.safe_card(card),
                    "context_markdown": markdown,
                    "mutations_performed": []})
            if path == "/board/plan":
                card = self._board_card(q)
                if card is None:
                    return
                return self._send(200, bv.build_plan(card))
            if path == "/board/handoff":
                card = self._board_card(q)
                if card is None:
                    return
                return self._send(200, bv.build_handoff_preview(card))
            if path == "/board/start-check":
                card = self._board_card(q)
                if card is None:
                    return
                return self._send(200, bv.start_check(card))
            if path == "/board/dispatch-check":
                card = self._board_card(q)
                if card is None:
                    return
                return self._send(200, bv.dispatch_check(card))
            if path == "/board/preflight":
                card = self._board_card(q)
                if card is None:
                    return
                return self._send(200, bv.preflight(card))
            if path == "/board/envelope-draft":
                card = self._board_card(q)
                if card is None:
                    return
                action_raw = _q1(q, "action").strip()
                provided: dict = {}
                if action_raw:
                    try:
                        # parse_qs already percent-decoded the value.
                        parsed = json.loads(action_raw)
                    except ValueError:
                        return self._send(400, {
                            "error": "action= must be a JSON object"})
                    if not isinstance(parsed, dict):
                        return self._send(400, {
                            "error": "action= must be a JSON object"})
                    provided = parsed
                return self._send(200, bv.envelope_draft(card, provided))
            self._send(404, {"error": "unknown /board view",
                             "views": ["resolve", "next", "pick",
                                       "attention", "needs-you", "sweep",
                                       "context", "plan", "handoff",
                                       "start-check", "dispatch-check",
                                       "preflight", "envelope-draft"]})
        except UpstreamError as e:
            return self._send(503, {"error": str(e)})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            body = json.loads(self.rfile.read(
                int(self.headers.get("Content-Length", 0)) or b"0") or b"{}")
        except Exception:
            return self._send(400, {"error": "bad json"})

        ident = caller_identity(self.headers, self.client_address[0])
        if not ident:
            return self._send(403, {
                "error": "writes need a tailnet identity "
                         "(Tailscale-User-Login) or a local caller"})
        sys.stderr.write(
            "board-api write %s id=%s via=%s\n"
            % (path, body.get("id") or body.get("card"), ident))

        # runner readiness reports (KNB-1007) — off-repo state under its
        # own flock; no card writes, no re-render, no upstream calls
        if path == "/ready":
            try:
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    msg = do_ready(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "message": msg,
                                        "via": ident})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # fleet rate-limit brake (KNB-2301, proposed) — advisory shared
        # signal, off-repo state under READY_LOCK; no card writes, no
        # render. Degrades safely: runners fall back to local-only on
        # any error/unreachable.
        if path == "/brake":
            try:
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    res = do_brake(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "via": ident, **res})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # agy lane token meter (agy-quota-meter) — runner-reported usage,
        # off-repo state under READY_LOCK; no card writes, no render.
        if path == "/agy-usage":
            try:
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    res = do_agy_usage(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "via": ident, **res})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # fleet devin-lane semaphore (OPS-2527) — acquire/check/
        # release/presence/status for executor=devin claims. Advisory
        # shared signal under READY_LOCK; no card writes, no render.
        # Clients fail open on any error/unreachable.
        if path == "/devin-lane":
            try:
                got = acquire_lock(READY_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "ready lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    res = do_devin_lane(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "via": ident, **res})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # backup-producer heartbeats — off-repo state under its own
        # flock, same shape as /ready (no card writes, no re-render)
        if path == "/backup-heartbeat":
            try:
                got = acquire_lock(BACKUP_HB_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "backup-heartbeat lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    msg = do_backup_heartbeat(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "message": msg,
                                        "via": ident})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # chaba-phone app heartbeat — off-repo state under its own flock,
        # same shape as /backup-heartbeat (no card writes, no re-render)
        if path == "/phone-heartbeat":
            try:
                got = acquire_lock(PHONE_APP_HB_LOCK, 10)
                if got is None:
                    return self._send(503, {
                        "error": "phone-heartbeat lock busy — retry",
                        "retry_after_s": 5})
                lf, _w = got
                try:
                    msg = do_phone_heartbeat(body)
                finally:
                    lf.close()
                return self._send(200, {"ok": True, "message": msg,
                                        "via": ident})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        # on-demand pull+render (KNB-3801) — collapses the merge→live
        # lag; local subprocesses under the scripts' own flocks, no
        # card writes, tailnet-gated like every POST
        if path == "/sync-now":
            try:
                res = do_sync_now()
            except subprocess.TimeoutExpired as e:
                return self._send(504, {"error": f"sync-now timeout: {e}"})
            except Exception as e:
                return self._send(500, {"error": str(e)})
            return self._send(200 if res.get("ok") else 502,
                              {"via": ident, **res})

        # remote-backed mutation endpoints (WP/MDDB) — separate flock so a
        # slow upstream call never stalls card writes; no board re-render
        # needed (cards.json untouched)
        if path in REMOTE_WRITE_PATHS:
            try:
                frm = (job_actor(body, ident)
                       if path in ("/job", "/publish", "/wiki/extension",
                                   "/wiki/news-review",
                                   "/wiki/news-diagnose", "/wiki/page",
                                   "/wiki/upload")
                       else actor(body))
                got = acquire_lock(
                    WP_LOCK,
                    float(os.environ.get("BOARD_API_WP_LOCK_WAIT_S", "75")))
                if got is None:
                    return self._send(503, {
                        "error": "remote write lock busy — retry",
                        "retry_after_s": 10})
                lf, _w = got
                try:
                    res = pub.run_bounded(
                        lambda: _remote_dispatch(path, body, frm),
                        REMOTE_WRITE_DEADLINE_S, f"remote {path}")
                    if path == "/publish" and (res.get("receipts") or {}).get(
                            "board", {}).get("status") == "delivered":
                        render_async()   # board audit -> cards.json
                finally:
                    lf.close()
                msg = res.pop("message")
                return self._send(200, {"ok": True, "message": msg,
                                        "via": ident, **res})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except UpstreamError as e:
                return self._send(502, {"error": str(e)})
            except pub.DeadlineError as e:
                return self._send(504, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        notify_req = None
        resp_extra = {}
        global _pending_label
        t_lock = time.monotonic()
        got = acquire_lock(LOCK, LOCK_WAIT_S)
        if got is None:
            wait_t = time.monotonic() - t_lock
            _lock_stat(path, wait_t, timeout=True)
            sys.stderr.write(
                f"board-api lock wait >{LOCK_WAIT_S:.0f}s "
                f"path={path} — 503\n")
            return self._send(503, {
                "error": "board write lock saturated — retry",
                "retry_after_s": 5})
        lf, wait_s = got
        _phase_t.on = True
        _phase_t.load_ms = _phase_t.save_ms = _phase_t.card_path_ms = 0.0
        try:
            _pending_label = (
                f"{path.lstrip('/')} "
                f"{body.get('id') or body.get('card') or ''}").strip()
            try:
                if path == "/action":
                    verb = body.get("do", "queue")
                    if verb not in TRANSITIONS:
                        raise ValueError(f"do must be one of {sorted(TRANSITIONS)}")
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    if verb in ("claim", "move", "finish", "session"):
                        if verb == "claim":
                            try:
                                msg = do_claim(card, body)
                            except AttemptCapError:
                                # do_claim parked the card at cap — persist
                                # it before the 400 so it leaves /queue and
                                # the next runner tick skips it entirely.
                                card["updated"] = now()
                                save(p, card)
                                raise
                        elif verb == "move":
                            msg = do_move(card, body, actor(body))
                        elif verb == "session":
                            msg = do_session(card, body)
                        else:
                            msg = do_finish(card, body)
                        card["updated"] = now()
                        save(p, card)
                    elif verb == "archive":
                        msg = do_archive(card, actor(body),
                                         cap=body.get("cap") is True,
                                         min_days=body.get("min_days"))
                        card["updated"] = now()
                        _archive_move(p, card)
                    elif verb == "retire":
                        if p.parent == CARD_DIR / "archive":
                            raise ValueError("card is already archived")
                        msg = do_retire(card, actor(body),
                                        body.get("reason", ""))
                        card["updated"] = now()
                        _archive_move(p, card)
                    elif verb == "unarchive":
                        if p.parent != CARD_DIR / "archive":
                            raise ValueError(
                                "unarchive needs a card under cards/archive/")
                        msg = do_unarchive(card, actor(body))
                        card["updated"] = now()
                        _unarchive_move(p, card)
                    else:
                        frm = actor(body)
                        vbefore = _action_fp(card)
                        host = str(body.get("host") or "").strip() or None
                        reason = str(body.get("reason") or "").strip()[:200] \
                            or None
                        executor = str(body.get("executor") or "").strip() \
                            or None
                        msg = do_action(card, verb, frm, host=host,
                                        reason=reason, executor=executor)
                        card["updated"] = now()
                        save(p, card)
                        resp_extra["_verify"] = {
                            "path": p, "verb": verb, "frm": frm,
                            "host": host, "reason": reason,
                            "before": vbefore, "after": _action_fp(card)}
                elif path == "/respond":
                    frm = actor(body)
                    p = card_path(body.get("id") or body.get("card") or "")
                    card = load(p)
                    msg = do_respond(card, body, frm)
                    # session delivery runs off-lock (queue_delivery) —
                    # ssh round-trips must not stall other writers; its
                    # result note lands in comms via a second write
                    queue_delivery(
                        card, {"from": frm, "kind": "answer",
                               "request_id":
                                   str(body.get("request_id") or "").strip()
                                   or "ask",
                               "answer":
                                   str(body.get("answer") or "")
                                   .strip()[:500]})
                    card["updated"] = now()
                    save(p, card)
                elif path == "/comment":
                    frm = actor(body, default="")
                    text = str(body.get("text") or "").strip()
                    if not text:
                        raise ValueError("text required")
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    req = str(body.get("request_id") or "").strip()
                    if body.get("dedupe") is not False \
                            and dup_comment(card, frm, text, req):
                        msg = "comment already recorded (dedup)"
                        resp_extra = {"deduped": True}
                    else:
                        comms_add(card, frm, text, req=req)
                        # runner defer notes can raise the triage flag in the
                        # same write (fleet-unclaimable cards need a human to
                        # fix labels/pins — OPS-1097)
                        if body.get("awaiting_action"):
                            card["awaiting_action"] = True
                        msg = "comment added"
                        if frm in COMMENT_DELIVER_FROM:
                            queue_delivery(
                                card, {"from": frm, "kind": "comment",
                                       "text": text[:500]})
                        card["updated"] = now()
                        save(p, card)
                elif path == "/patch-relay":
                    frm = actor(body)
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    msg, name = do_patch_relay(card, body, frm)
                    resp_extra = {"file": name}
                    card["updated"] = now()
                    save(p, card)
                elif path in ("/attach", "/upload"):
                    frm = actor(body)
                    p = card_path(body.get("id") or body.get("card") or "")
                    card = load(p)
                    msg, files, rel = do_attach(card, body, frm)
                    resp_extra = {"file": rel}
                    card["updated"] = now()
                    save(p, card, extra=files)
                elif path == "/request":
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    msg = do_request(card, body)
                    card["updated"] = now()
                    save(p, card)
                    req = _reqs(card)[-1]
                    if request_needs_notify(req):
                        notify_req = (card.get("id") or body.get("id"), req)
                        msg += " — notify queued"
                elif path == "/card":
                    frm = actor(body)
                    res = do_create(body, frm)
                    msg = res["message"]
                    resp_extra = {k: v for k, v in res.items()
                                  if k != "message"}
                elif path == "/verify-close":
                    frm = actor(body)
                    p = card_path(body.get("id") or body.get("card") or "")
                    card = load(p)
                    msg = do_verify_close(card, body, frm)
                    card["updated"] = now()
                    save(p, card)
                elif path == "/card-set":
                    frm = actor(body)
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    msg = do_card_set(card, body, frm)
                    card["updated"] = now()
                    save(p, card)
                elif path == "/pipeline":
                    frm = actor(body)
                    p = card_path(body.get("id", ""))
                    card = load(p)
                    msg = do_pipeline(card, body, frm)
                    card["updated"] = now()
                    save(p, card)
                elif path == "/inbox":
                    res = do_inbox(body, actor(body))
                    msg = res["message"]
                    resp_extra = {"file": res["file"]}
                elif path == "/news-event":
                    frm = actor(body)
                    msg, resp_extra = do_news_event(body, frm)
                elif path == "/news-candidates":
                    frm = actor(body)
                    msg, resp_extra = do_news_candidates_ingest(
                        body, frm)
                else:
                    return self._send(404, {"error": "not found"})
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})
        finally:
            hold_s = time.monotonic() - t_lock - wait_s
            lf.close()
            load_ms = getattr(_phase_t, "load_ms", 0.0)
            save_ms = getattr(_phase_t, "save_ms", 0.0)
            cp_ms = getattr(_phase_t, "card_path_ms", 0.0)
            _lock_stat(path, wait_s, hold_s,
                       phases={"load_ms": load_ms, "save_ms": save_ms,
                               "card_path_ms": cp_ms})
            _phase_t.on = False
            if wait_s >= LOCK_SLOW_S or hold_s >= LOCK_SLOW_S:
                mutate_ms = max(
                    0.0, hold_s * 1000 - load_ms - save_ms - cp_ms)
                sys.stderr.write(
                    f"board-api lock wait={wait_s:.1f}s "
                    f"held={hold_s:.1f}s path={path} "
                    f"load_ms={load_ms:.0f} mutate_ms={mutate_ms:.0f} "
                    f"save_ms={save_ms:.0f} card_path_ms={cp_ms:.0f}\n")
        # card lock released — nudge the commit worker, then for
        # do_action verbs prove the write durable BEFORE answering:
        # verify-or-loud (card board-api-queue-write-verify-lost-race-
        # f85f2f) — the 2026-11-18/19 OPS-0200 losses answered 'queued'
        # while a git-safe-pull autostash pop had already reverted the
        # card. A proven revert is re-applied once; anything still
        # unproven answers 503 so the caller retries instead of
        # believing a write that isn't there.
        commit_async()   # flush queued write paths post-lock (worker commits)
        ver = resp_extra.pop("_verify", None)
        if ver is not None and ACTION_VERIFY_S > 0:
            try:
                vres = verify_action_write(ver)
            except Exception as e:  # noqa: BLE001 — loud, never silent
                sys.stderr.write(f"board-api action verify error: {e}\n")
                vres = {"ok": False,
                        "error": f"verify error: {e}"[:200]}
            if not vres.get("ok"):
                return self._send(503, {
                    "error": vres.get("error")
                             or "action write unverified — retry",
                    "verified": False,
                    "persisted": vres.get("persisted"),
                    "retry_after_s": 5})
            if vres.get("reapplied"):
                msg += " — write re-applied after pull race"
            resp_extra["verified"] = True
        if notify_req:
            try:
                queue_request_notify(*notify_req)
            except Exception as e:
                sys.stderr.write(f"board-api notify queue failed: {e}\n")
        self._send(200, {"ok": True, "message": msg, "via": ident,
                         **resp_extra})
        render_async()


def _selftest() -> None:
    """Pure-function smoke test — no HTTP, no card files.
    Run: python3 scripts/board/board-api.py --selftest"""
    def rejects(fn, frag):
        try:
            fn()
        except ValueError as e:
            assert frag in str(e), f"expected {frag!r} in {e!r}"
            return
        raise AssertionError(f"expected ValueError {frag!r}")

    card = {"requests": [{"id": "r1", "ask": "pick one", "status": "open"}]}
    rejects(lambda: do_respond(card, {"request_id": "r1", "answer": " "}, "tony"),
            "answer required")
    rejects(lambda: do_respond(card, {"request_id": "nope", "answer": "x"}, "tony"),
            "no request")
    do_respond(card, {"request_id": "r1", "answer": "yes"}, "ada")
    assert card["requests"][0]["status"] == "answered"
    assert any(m["from"] == "ada" and "answered r1" in m["text"]
               for m in card["comms"])
    assert card.get("awaiting_action") is True  # no armed action -> nudge
    # idempotent retry: same answer again is a no-op success, a
    # different one still requires reopen (KNB-0180)
    n_comms = len(card["comms"])
    assert do_respond(card, {"request_id": "r1", "answer": "yes"},
                      "tony") == "already answered"
    assert len(card["comms"]) == n_comms
    rejects(lambda: do_respond(card, {"request_id": "r1", "answer": "b"}, "tony"),
            "already answered")
    do_respond(card, {"request_id": "r1", "answer": "b", "reopen": True}, "tony")
    assert card["requests"][0]["answer"] == "b"
    assert any("re-answered r1" in m["text"] for m in card["comms"])

    # card-level ask — structured responses (board-structured-responses):
    # /respond with no request_id answers ask.options[N] or free text
    acard = {"id": "c-ask", "column": "backlog",
             "ask": {"question": "ship it?",
                     "options": ["Yes — go", {"id": "n", "label": "No — hold"}]}}
    rejects(lambda: do_respond(acard, {}, "tony"), "answer required")
    rejects(lambda: do_respond(acard, {"option": "x"}, "tony"),
            "option must be an index")
    rejects(lambda: do_respond(acard, {"option": 5}, "tony"),
            "option must be 0..1")
    do_respond(acard, {"option": 0}, "tony")
    assert acard["ask"]["status"] == "answered"
    assert acard["ask"]["answer"] == "Yes — go"
    assert acard["ask"]["answered_at"]
    assert any(m["from"] == "tony" and "answered ask: Yes — go" in m["text"]
               for m in acard["comms"])
    assert acard.get("awaiting_action") is True  # same triage nudge
    # idempotent retry on the ask path too — same option, no error
    assert do_respond(acard, {"option": 0}, "tony") == "already answered"
    rejects(lambda: do_respond(acard, {"option": 1}, "tony"),
            "ask already answered")
    do_respond(acard, {"option": 1, "reopen": True}, "tony")
    assert acard["ask"]["answer"] == "No — hold"
    assert any("re-answered ask" in m["text"] for m in acard["comms"])

    # free text resolves a unique option — voice path "yes to the disk card"
    bcard = {"ask": {"question": "q",
                     "options": ["Yes — full B+C", "No — keep warm-standby"]}}
    do_respond(bcard, {"text": "yes"}, "tony")
    assert bcard["ask"]["answer"] == "Yes — full B+C"
    ccard = {"ask": {"question": "q",
                     "options": [{"id": "a", "label": "A"},
                                 {"id": "b", "label": "B"}]}}
    do_respond(ccard, {"text": "b"}, "tony")
    assert ccard["ask"]["answer"] == "B"
    # unmatched / ambiguous free text stands verbatim
    dcard = {"ask": {"question": "q", "options": ["red", "green"]}}
    do_respond(dcard, {"text": "blue"}, "tony")
    assert dcard["ask"]["answer"] == "blue"
    fcard = {"ask": {"question": "q", "options": ["yes a", "yes b"]}}
    do_respond(fcard, {"text": "yes"}, "tony")
    assert fcard["ask"]["answer"] == "yes"
    # no ask + no request_id -> clear error, not a silent miss
    rejects(lambda: do_respond({}, {"answer": "x"}, "tony"),
            "no request_id and card has no ask")
    # bare-string ask normalizes to a dict on first answer
    ecard = {"ask": "keep going?"}
    do_respond(ecard, {"text": "y"}, "tony")
    assert ecard["ask"]["status"] == "answered"
    # option answer resolves into body['answer'] for session delivery
    gcard = {"ask": {"question": "q", "options": ["go"]}}
    gbody = {"option": 0}
    do_respond(gcard, gbody, "tony")
    assert gbody["answer"] == "go"

    # --- click-approve (ada-dispatch-approve-button): a dict option
    # carrying action:queue|retry|close|hold|none executes through
    # do_action in the same write — the click IS the approval the
    # dispatch gate accepts; the sweep stays the deferral backstop.
    qopts = [{"id": "dispatch", "label": "Approve — queue",
              "action": "queue"},
             {"id": "hold", "label": "Hold", "action": "hold"}]
    # requests[] path: an approve click arms the card immediately
    qcard = {"id": "c-q", "column": "backlog", "spec": "do the thing",
             "action": {"type": "dispatch", "executor": "devin"},
             "requests": [{"id": "ap", "ask": "dispatch?",
                           "status": "open", "options": qopts}]}
    qbody = {"request_id": "ap", "option": 0}
    msg = do_respond(qcard, qbody, "tony")
    assert "executed queue" in msg, msg
    assert qcard["action"]["status"] == "queued"
    assert "queue@respond" in (qcard["requests"][0].get("executed") or "")
    assert "awaiting_action" not in qcard   # resolved is not triage
    assert qbody["answer"] == "dispatch — Approve — queue"  # delivery
    # hold click executes too — and must NOT flag triage
    hcard = {"id": "c-h", "column": "backlog",
             "requests": [{"id": "ap", "ask": "dispatch?",
                           "status": "open", "options": qopts}]}
    msg = do_respond(hcard, {"request_id": "ap", "option": 1}, "tony")
    assert "executed hold" in msg, msg
    assert hcard["action"]["status"] == "idle"
    assert "hold@respond" in (hcard["requests"][0].get("executed") or "")
    assert "awaiting_action" not in hcard
    # action:none stamps executed without a board transition
    ncard = {"id": "c-n", "column": "backlog",
             "requests": [{"id": "ap", "ask": "ok?",
                           "status": "open",
                           "options": [
                               {"id": "d", "label": "Discuss",
                                "action": "none"},
                               {"id": "g", "label": "Go",
                                "action": "queue"}]}]}
    msg = do_respond(ncard, {"request_id": "ap", "option": 0}, "tony")
    assert "no board action" in msg, msg
    assert "none@respond" in (ncard["requests"][0].get("executed") or "")
    assert "awaiting_action" not in ncard
    # guard refusal (manual card) leaves the answer UNexecuted — the
    # sweep keeps it for triage; the refusal is still surfaced
    mcard = {"id": "c-m", "column": "backlog",
             "action": {"type": "dispatch", "executor": "manual"},
             "requests": [{"id": "ap", "ask": "dispatch?",
                           "status": "open", "options": qopts}]}
    msg = do_respond(mcard, {"request_id": "ap", "option": 0}, "tony")
    assert "deferred" in msg, msg
    assert not mcard["requests"][0].get("executed")
    assert mcard["action"].get("status") != "queued"
    assert mcard.get("awaiting_action") is True
    # busy card: retry/hold/close defer to the sweep; 'queue' stamps
    # executed — the approve intent is satisfied by the live session
    bcard = {"id": "c-b", "column": "doing",
             "action": {"type": "dispatch", "status": "running",
                        "task_id": "t1"},
             "requests": [{"id": "ap", "ask": "retry?",
                           "status": "open",
                           "options": [
                               {"id": "r", "label": "Retry",
                                "action": "retry"},
                               {"id": "g", "label": "Go",
                                "action": "queue"}]}]}
    msg = do_respond(bcard, {"request_id": "ap", "option": 0}, "tony")
    assert msg == "answer saved", msg        # deferred — no exec note
    assert not bcard["requests"][0].get("executed")
    assert bcard["action"]["status"] == "running"
    msg = do_respond(bcard, {"request_id": "ap", "option": 1,
                             "reopen": True}, "tony")
    assert "already running" in msg, msg
    assert "queue@respond" in (bcard["requests"][0].get("executed") or "")
    # card-level ask: an index pick AND a uniquely-resolved voice answer
    # both execute a declared action
    acard2 = {"id": "c-a2", "column": "backlog", "spec": "do the thing",
              "action": {"type": "dispatch", "executor": "devin"},
              "ask": {"question": "dispatch?", "options": qopts}}
    msg = do_respond(acard2, {"option": 0}, "tony")
    assert "executed queue" in msg, msg
    assert acard2["action"]["status"] == "queued"
    assert "queue@respond" in (acard2["ask"].get("executed") or "")
    vcard = {"id": "c-v", "column": "backlog", "spec": "do the thing",
             "action": {"type": "dispatch", "executor": "devin"},
             "ask": {"question": "dispatch?", "options": qopts}}
    msg = do_respond(vcard, {"text": "dispatch"}, "tony")
    assert "executed queue" in msg, msg       # voice resolved the option
    assert vcard["action"]["status"] == "queued"
    # free text on requests[] never resolves an option — verbatim only,
    # sweep triages (same conservatism as before)
    tcard = {"id": "c-t", "column": "backlog",
             "requests": [{"id": "ap", "ask": "dispatch?",
                           "status": "open", "options": qopts}]}
    msg = do_respond(tcard, {"request_id": "ap", "answer": "dispatch"},
                     "tony")
    assert msg == "answer saved", msg
    assert not tcard["requests"][0].get("executed")
    assert (tcard.get("action") or {}).get("status") != "queued"

    # _deliver_to_session — /respond on a running card lands in the
    # session's task dir as answers.jsonl (board-answer-live-session);
    # /comment from ada|tony lands as kind:"comment" lines
    # (report-loop-comment-delivery)
    import tempfile
    tmp = Path(tempfile.mkdtemp())

    # /phone-status — missing file degrades cleanly; a watchdog JSON
    # snapshot is wrapped with age/stale for the Chaba App without any
    # active phone probing in board-api.
    phone_status_file = tmp / "phone-watchdog-status.json"
    globals()["PHONE_WATCHDOG_STATUS_FILE"] = phone_status_file
    missing = phone_status_view()
    assert missing["ok"] is False and "not written" in missing["error"]
    phone_status_file.write_text(json.dumps({
        "watchdog_version": "v3.10", "device": "chaba-phone",
        "updated_at": time.time(), "mode": "guard", "locked": "yes",
        "ssh": "fail", "ssh_fail_since": int(time.time()) - 1900,
        "ssh_fail_age_s": 1900, "tailnet_up": "yes",
        "outage_active": True, "outage_alerted": True}))
    ps = phone_status_view()
    assert ps["ok"] is True and ps["device"] == "chaba-phone"
    assert ps["watchdog"]["outage_active"] is True
    assert ps["watchdog"]["age_s"] is not None
    assert ps["watchdog"]["stale"] is False
    assert ps["app"]["available"] is False
    phone_status_file.write_text(json.dumps({"updated_at": 1}))
    ps = phone_status_view()
    assert ps["ok"] is True and ps["watchdog"]["stale"] is True

    globals()["DISPATCH_TASKS"] = tmp / "tasks"
    sess = tmp / "tasks" / "20990101-000000-test_sess"
    sess.mkdir(parents=True)
    assert deliver_answer({"action": {"status": "queued"}},
                          "tony", "r1", "x") == ""        # not running
    run = {"id": "zz-test", "action": {"status": "running",
                      "task_id": sess.name, "runner": HOST}}
    note = deliver_answer(run, "tony", "r1", "go left")
    assert "delivered" in note, note
    lines = (sess / "answers.jsonl").read_text().splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["request_id"] == "r1" and rec["answer"] == "go left"
    assert rec["from"] == "tony" and rec["at"] and rec["card"] == "zz-test"
    assert rec["kind"] == "answer"
    note = deliver_answer(run, "tony", "r1", "again")     # appends
    assert len((sess / "answers.jsonl").read_text().splitlines()) == 2
    # bad ids / missing dirs degrade to a note, never raise
    assert "skipped" in deliver_answer(
        {"action": {"status": "running", "task_id": "../x"}},
        "tony", "r", "a")
    note = deliver_answer({"action": {"status": "running",
                                      "task_id": "20990101-nope",
                                      "runner": HOST}}, "tony", "r", "a")
    assert "task dir missing" in note, note
    assert "bad runner" in deliver_answer(
        {"action": {"status": "running", "task_id": "t",
                    "runner": "-oProxyCommand=evil"}},
        "tony", "r", "a")

    # kind:"comment" — tony/ada comments reach the live session as review
    # input; devin/chaba comments never echo back; a non-running card
    # delivers nothing
    def n_lines():
        return len((sess / "answers.jsonl").read_text().splitlines())

    note = deliver_comment(run, "tony", "looks right so far")
    assert "delivered" in note, note
    rec = json.loads((sess / "answers.jsonl").read_text().splitlines()[-1])
    assert rec["kind"] == "comment" and rec["from"] == "tony"
    assert rec["text"] == "looks right so far" and "request_id" not in rec
    assert rec["at"] and rec["card"] == "zz-test"
    note = deliver_comment(run, "ada", "[opinion] ship it")
    assert "delivered" in note, note
    rec = json.loads((sess / "answers.jsonl").read_text().splitlines()[-1])
    assert rec["kind"] == "comment" and rec["from"] == "ada"
    n = n_lines()
    assert deliver_comment(run, "devin", "progress post") == ""
    assert deliver_comment(run, "chaba", "system note") == ""
    assert n_lines() == n
    assert deliver_comment({"action": {"status": "done"}},
                           "tony", "late note") == ""

    # off-lock delivery (OPS-1314): queue_delivery runs the ssh-capable
    # _deliver_to_session on the post-write worker — the request path
    # never holds the card flock across it
    qcard = {"id": "zz-test",
             "action": {"status": "running", "task_id": sess.name,
                        "runner": HOST}}
    n = n_lines()
    queue_delivery(qcard, {"from": "tony", "kind": "comment",
                           "text": "async note"})
    for _ in range(50):
        if n_lines() > n:
            break
        time.sleep(0.1)
    assert n_lines() == n + 1, "queued delivery never landed"
    rec = json.loads((sess / "answers.jsonl").read_text().splitlines()[-1])
    assert rec["kind"] == "comment" and rec["text"] == "async note"
    # hide path never raises and does not block the caller
    hide_dispatch_session({"id": "zz-test",
                           "action": {"status": "done", "task_id": ""}})

    # session-id fallback (board-api-session-delivery-task-id): a
    # runner-agent claim never stamped action.task_id — the resolver
    # walks merge-sweep's order: claim.session -> comms
    # 'devin-task-<id>' -> runner state.json
    fbs = tmp / "tasks" / "20990102-000000-fb-sess"
    fbs.mkdir(parents=True)
    fcard = {"id": "zz-fb",
             "action": {"status": "running", "runner": HOST},
             "claim": {"session": fbs.name}, "comms": []}
    note = deliver_answer(fcard, "tony", "r1", "via claim.session")
    assert "delivered" in note, note
    assert (fbs / "answers.jsonl").is_file()
    # a corrupt action.task_id must not shadow a valid claim.session
    fcard2 = {"id": "zz-fb2",
              "action": {"status": "running", "task_id": "../x",
                         "runner": HOST},
              "claim": {"session": fbs.name}, "comms": []}
    note = deliver_answer(fcard2, "tony", "r1", "corrupt tid ignored")
    assert "delivered" in note, note
    # comms leg: the 'started devin-task-<id>' line carries the tid
    ccard = {"id": "zz-c",
             "action": {"status": "running", "runner": HOST},
             "comms": [{"at": "2026-01-01 00:00", "from": "chaba",
                        "text": "started devin-task-20990102-000000-fb-sess "
                                "on host (dispatch)"}]}
    note = deliver_answer(ccard, "tony", "r1", "via comms")
    assert "delivered" in note, note
    # a non-launch mention (merge note, quoted tid) must NOT reroute
    # delivery into that taskdir — launched_only keeps it skipped
    ncard = {"id": "zz-nonstart",
             "action": {"status": "running", "runner": HOST},
             "comms": [{"at": "2026-01-01 00:00", "from": "chaba",
                        "text": "merged devin-task-20990102-000000-fb-sess "
                                "notes"}]}
    n_before = len((fbs / "answers.jsonl").read_text().splitlines())
    note = deliver_answer(ncard, "tony", "r1", "must not deliver")
    assert "skipped" in note, note
    assert len((fbs / "answers.jsonl").read_text().splitlines()) \
        == n_before
    # nothing resolvable -> same skipped note as before, never raises
    note = deliver_answer({"id": "zz-none",
                           "action": {"status": "running",
                                      "runner": HOST},
                           "comms": []}, "tony", "r", "a")
    assert "skipped" in note, note

    # do=session — the claiming runner's launch report stamps
    # action.task_id + claim.session atomically (only the claiming
    # host, only while running, once per tid)
    scard = {"id": "zz-s", "action": {"status": "running",
                                      "runner": "con01"},
             "claim": {}}
    rejects(lambda: do_session(scard, {"host": "idc03",
                                       "task_id": "t-1"}),
            "claimed by")
    rejects(lambda: do_session({"action": {"status": "queued"}},
                               {"host": "con01", "task_id": "t-1"}),
            "not running")
    rejects(lambda: do_session(scard, {"host": "con01",
                                       "task_id": "../x"}),
            "task_id must match")
    msg = do_session(scard, {"host": "con01", "task_id": "t-1"})
    assert "t-1" in msg
    assert scard["action"]["task_id"] == "t-1"
    assert scard["claim"]["session"] == "t-1"
    assert do_session(scard, {"host": "con01", "task_id": "t-1"}) \
        .startswith("session t-1")          # idempotent re-post
    rejects(lambda: do_session(scard, {"host": "con01",
                                       "task_id": "t-2"}),
            "already attached")
    # queue_delivery snapshot carries claim+comms for the fallback legs
    qcard2 = {"id": "zz-q2",
              "action": {"status": "running", "runner": HOST},
              "claim": {"session": fbs.name}, "comms": []}
    n = len((fbs / "answers.jsonl").read_text().splitlines())
    queue_delivery(qcard2, {"from": "tony", "kind": "comment",
                            "text": "snap fallback"})
    for _ in range(50):
        if len((fbs / "answers.jsonl").read_text().splitlines()) > n:
            break
        time.sleep(0.1)
    assert len((fbs / "answers.jsonl").read_text().splitlines()) == n + 1

    # /comment dedupe (OPS-1314): a request_id stamps the entry and
    # dedupes forever; same (from, text) inside COMMENT_DEDUP_S dedupes;
    # past the window or a different text writes
    c0 = {"comms": []}
    comms_add(c0, "tony", "x", req="r9")
    assert c0["comms"][0]["req"] == "r9"
    comms_add(c0, "tony", "y")
    assert "req" not in c0["comms"][1]
    assert dup_comment({"comms": c0["comms"]}, "tony", "x", "r9") is True
    assert dup_comment({"comms": c0["comms"]}, "tony", "x", "r8") is False
    dcard = {"comms": [{"at": now(), "from": "devin", "text": "hi"}]}
    assert dup_comment(dcard, "devin", "hi", "") is True
    assert dup_comment(dcard, "ada", "hi", "") is False
    assert dup_comment(dcard, "devin", "other", "") is False
    old = (datetime.now(timezone(timedelta(hours=7)))
           - timedelta(seconds=COMMENT_DEDUP_S + 300)) \
        .strftime("%Y-%m-%d %H:%M")
    assert dup_comment(
        {"comms": [{"at": old, "from": "devin", "text": "hi"}]},
        "devin", "hi", "") is False

    # /cards read projection (board-api-compact-cards): fields=,
    # compact tiers, comms_tail — and none of it may mutate the card
    # dicts the read cache hands out
    big = {"id": "c1", "ref": "KNB-1", "title": "t", "column": "doing",
           "priority": "high", "updated": "2026-01-01", "brief": "b",
           "spec": "s", "note": "n",
           "action": {"status": "queued", "task_id": "x"},
           "comms": [{"at": f"2026-01-0{i}", "from": "devin",
                      "text": f"m{i}"} for i in range(1, 6)]}
    res = card_query([big], parse_qs("fields=id,title"))
    assert res["cards"] == [{"id": "c1", "title": "t"}]
    res = card_query([big], parse_qs("compact=1"))
    assert res["cards"][0]["action_status"] == "queued"
    assert "comms" not in res["cards"][0] and "spec" not in res["cards"][0]
    res = card_query([big], parse_qs("compact=2"))
    c2 = res["cards"][0]
    assert c2["brief"] == "b" and c2["spec"] == "s"
    assert c2["action_status"] == "queued"
    assert "comms" not in c2 and "action" not in c2
    res = card_query([big], parse_qs("comms_tail=2"))
    ct = res["cards"][0]
    assert [m["text"] for m in ct["comms"]] == ["m4", "m5"]
    assert ct["comms_total"] == 5 and ct["spec"] == "s"
    res = card_query([big], parse_qs("comms_tail=0"))
    assert res["cards"][0]["comms"] == [] \
        and res["cards"][0]["comms_total"] == 5
    res = card_query([big], parse_qs("fields=id,comms&comms_tail=1"))
    fc = res["cards"][0]
    assert [m["text"] for m in fc["comms"]] == ["m5"] \
        and "spec" not in fc
    # the source card is untouched — the read cache serves it again
    assert len(big["comms"]) == 5 and "comms_total" not in big
    # garbage comms_tail is ignored, never a 500
    res = card_query([big], parse_qs("comms_tail=abc"))
    assert len(res["cards"][0]["comms"]) == 5
    # compact=0 disables -> fields path (empty -> full card)
    res = card_query([big], parse_qs("compact=0"))
    assert "comms" in res["cards"][0] and "action" in res["cards"][0]
    # unknown compact values map to tier 1, never the silent full dump
    res = card_query([big], parse_qs("compact=9"))
    assert "comms" not in res["cards"][0] \
        and res["cards"][0]["action_status"] == "queued"

    # bounded acquire — a held flock yields None after the deadline,
    # never a silent queue (the pre-fix stall mode)
    lpath = tmp / "t.lock"
    held_fd = lpath.open("w")
    fcntl.flock(held_fd, fcntl.LOCK_EX)
    t0 = time.monotonic()
    assert acquire_lock(lpath, 0.5) is None
    assert 0.4 <= time.monotonic() - t0 < 5
    fcntl.flock(held_fd, fcntl.LOCK_UN)
    got = acquire_lock(lpath, 1)
    assert got is not None
    assert str(lpath) in _held_locks      # watchdog sees the hold
    got[0].close()
    assert str(lpath) not in _held_locks  # ...and clears on release
    held_fd.close()

    # lock-hold watchdog — a hold past the alert threshold dumps all
    # thread stacks once per episode (the 2026-11-25 wedge left zero
    # journal trace; the dump names the culprit next time)
    real_alert = LOCK_HOLD_ALERT_S
    globals()["LOCK_HOLD_ALERT_S"] = 0.01
    dumps = []
    real_dump = faulthandler.dump_traceback
    faulthandler.dump_traceback = lambda *a, **k: dumps.append(1)
    try:
        lf3 = acquire_lock(lpath, 1)[0]
        time.sleep(0.02)
        _lock_watchdog_tick()
        _lock_watchdog_tick()          # alerted -> one dump per episode
        assert len(dumps) == 1
        lf3.close()
    finally:
        faulthandler.dump_traceback = real_dump
        globals()["LOCK_HOLD_ALERT_S"] = real_alert

    # render() bounded acquire — a busy render flock skips the pass
    # instead of parking the process (the wedge: an unbounded flock
    # held the GIL on py<=3.13 and froze every thread)
    noop = tmp / "noop-render.py"
    noop.write_text("pass\n")
    real_r, real_r2 = RENDER, RENDER2
    real_rl, real_rlw = RENDER_LOCK, RENDER_LOCK_WAIT_S
    globals()["RENDER"] = noop
    globals()["RENDER2"] = noop
    rlk = tmp / "board-render.lock"
    rfd = rlk.open("w")
    fcntl.flock(rfd, fcntl.LOCK_EX)
    globals()["RENDER_LOCK"] = rlk
    globals()["RENDER_LOCK_WAIT_S"] = 0.4
    t0 = time.monotonic()
    render()                       # busy -> skip, returns fast
    assert time.monotonic() - t0 < 5
    fcntl.flock(rfd, fcntl.LOCK_UN)
    render()                       # free -> runs both (harmless) renders
    rfd.close()
    globals()["RENDER"] = real_r
    globals()["RENDER2"] = real_r2
    globals()["RENDER_LOCK"] = real_rl
    globals()["RENDER_LOCK_WAIT_S"] = real_rlw

    # /patch-relay (runner-push-cred-gap): a runner that can't push
    # relays its session head as a git bundle into PATCH_INBOX; the
    # sidecar carries the fetch+verify metadata merge-sweep needs
    globals()["PATCH_INBOX"] = tmp / "patch-inbox"
    rcard = {"id": "relay-card", "comms": []}
    good = base64.b64encode(b"# v2 git bundle\nfake").decode()
    rejects(lambda: do_patch_relay(rcard, {"head": "xyz"}, "devin"),
            "head must be a commit sha")
    rejects(lambda: do_patch_relay(rcard, {"head": "ab" * 20}, "devin"),
            "bundle required")
    rejects(lambda: do_patch_relay(
        rcard, {"head": "ab" * 20, "bundle": "!!!"}, "devin"),
        "bundle must be base64")
    rejects(lambda: do_patch_relay(
        rcard, {"head": "ab" * 20,
                "bundle": base64.b64encode(b"junk").decode()}, "devin"),
        "not a git bundle")
    rejects(lambda: do_patch_relay(
        rcard, {"head": "ab" * 20, "branch": "bad..ref",
                "bundle": good}, "devin"), "bad branch")
    msg, name = do_patch_relay(
        rcard, {"head": "ab" * 20, "branch": "dispatch/t-1",
                "bundle": good, "host": "no-push-runner"}, "devin")
    assert name == "relay-card-" + "ab" * 5 + ".bundle"
    assert (tmp / "patch-inbox" / name).read_bytes() == \
        b"# v2 git bundle\nfake"
    meta = json.loads(
        (tmp / "patch-inbox" / (name + ".json")).read_text())
    assert meta["head"] == "ab" * 20 and meta["host"] == "no-push-runner"
    assert meta["branch"] == "dispatch/t-1"
    assert any("patch-relay" in m["text"] for m in rcard["comms"])

    rejects(lambda: do_request(card, {"ask": "  "}), "ask required")
    rejects(lambda: do_request(card, {"ask": "q", "from": "nobody"}),
            "from must be one of")
    do_request(card, {"ask": "ship it?", "request_id": "rq2",
                      "options": ["y", "n"], "from": "ada"})
    req = card["requests"][-1]
    assert req["id"] == "rq2" and req["ask"] == "ship it?"
    assert req["status"] == "open" and req["options"] == ["y", "n"]
    assert req["at"] and req["from"] == "ada" and "to" not in req
    assert request_needs_notify(req)          # agent -> tony: push
    assert card["comms"][-1]["from"] == "ada"
    assert "raised request rq2" in card["comms"][-1]["text"]
    rejects(lambda: do_request(card, {"ask": "again", "request_id": "rq2"}),
            "duplicate request id")
    # suggested — recommendation validated against options, never applied
    # (tony-targeted asks auto-fill [proceed, hold], so exercise the
    # optionless path on an ada-targeted request)
    rejects(lambda: do_request(card, {"ask": "q", "to": "ada",
                                      "suggested": "y"}),
            "suggested requires options")
    rejects(lambda: do_request(card, {"ask": "q", "options": ["y", "n"],
                                      "suggested": "maybe"}),
            "suggested must match one of the options")
    do_request(card, {"ask": "ship it now?", "options": ["y", "n"],
                      "suggested": "y"})
    rs = card["requests"][-1]
    assert rs["suggested"] == "y" and rs["status"] == "open"
    # dict options: suggested may be the id, the label, or 'id — label'
    for sug in ("a", "A", "a — A"):
        do_request(card, {"ask": f"pick {sug}",
                          "options": [{"id": "a", "label": "A"}],
                          "suggested": sug})
        assert card["requests"][-1]["suggested"] == sug
    rejects(lambda: do_request(card, {"ask": "pick b",
                                      "options": [{"id": "a", "label": "A"}],
                                      "suggested": "b"}),
            "suggested must match one of the options")
    # suggested auto-derive (ssot-card-schema-producer-fields): exactly
    # one option marked recommended — ★ in a string option, ★ in a dict
    # label, or recommended:true — becomes suggested verbatim-valid;
    # zero or multiple marks stay unset (the optimize gate keeps
    # nudging), and an explicit suggested always wins.
    do_request(card, {"ask": "auto sug str",
                      "options": ["nah", "yes do it ★"]})
    assert card["requests"][-1]["suggested"] == "yes do it ★"
    do_request(card, {"ask": "auto sug dict",
                      "options": [{"id": "go", "label": "Go ★"},
                                  {"id": "stop", "label": "Stop"}]})
    assert card["requests"][-1]["suggested"] == "go — Go ★"
    do_request(card, {"ask": "auto sug flag",
                      "options": [{"id": "a", "label": "A",
                                   "recommended": True},
                                  {"id": "b", "label": "B"}]})
    assert card["requests"][-1]["suggested"] == "a — A"
    do_request(card, {"ask": "auto sug ambiguous",
                      "options": ["x ★", "y ★", "z"]})
    assert "suggested" not in card["requests"][-1]
    do_request(card, {"ask": "auto sug none",
                      "options": ["x", "y"]})
    assert "suggested" not in card["requests"][-1]
    do_request(card, {"ask": "explicit wins",
                      "options": ["x ★", "y"], "suggested": "y"})
    assert card["requests"][-1]["suggested"] == "y"
    # dict-option action contract (KNB-0180): valid actions pass,
    # unknown actions and label-less dicts are refused at the door
    do_request(card, {"ask": "act?",
                      "options": [{"id": "go", "label": "Go",
                                   "action": "queue"},
                                  {"id": "later", "label": "Later",
                                   "action": "hold"}]})
    assert card["requests"][-1]["options"][0]["action"] == "queue"
    rejects(lambda: do_request(card, {"ask": "bad act",
                                      "options": [{"id": "x",
                                                   "label": "X",
                                                   "action": "explode"}]}),
            "option action must be one of")
    rejects(lambda: do_request(card, {"ask": "bad opt",
                                      "options": [{"action": "hold"}]}),
            "options dicts need id/label/v/d")
    rejects(lambda: do_request(card, {"ask": "q", "to": "nobody"}),
            "to must be one of")
    do_request(card, {"ask": "auto id please"})
    assert card["requests"][-1]["id"].startswith("auto-id-please-")
    do_request(card, {"ask": "ตอบหน่อย"})  # non-ascii ask still gets an id
    assert card["requests"][-1]["id"].startswith("req-")
    # notify gate: tony-raised and non-tony-targeted requests stay quiet
    do_request(card, {"ask": "note to self", "from": "tony"})
    assert not request_needs_notify(card["requests"][-1])
    do_request(card, {"ask": "ada check this", "from": "devin", "to": "ada"})
    r2 = card["requests"][-1]
    assert r2["to"] == "ada" and not request_needs_notify(r2)
    # batched summary format
    assert "•" in _req_line("c1", {"ask": "q" * 100,
                                   "options": [{"id": "a", "label": "A"}]})
    assert "[A]" in _req_line("c1", {"ask": "x",
                                     "options": [{"id": "a", "label": "A"}]})

    # /pipeline
    card = {}
    rejects(lambda: do_pipeline(card, {}, "devin"),
            "pipeline, stage, or opt_in required")
    do_pipeline(card, {"opt_in": True}, "devin")
    assert card["pipeline"] == "ci"
    rejects(lambda: do_pipeline(card, {"stage": "bogus", "status": "pass"},
                                "devin"), "stage must be one of")
    rejects(lambda: do_pipeline(card, {"stage": "plan", "status": "meh"},
                                "devin"), "status must be one of")
    do_pipeline(card, {"stage": "plan", "status": "pass",
                       "detail": "spec ok"}, "devin")
    assert isinstance(card["pipeline"], dict)
    assert card["pipeline"]["stages"]["plan"]["status"] == "pass"
    # full block merge — earlier stages preserved
    do_pipeline(card, {"pipeline": {"stages": {
        "audit": {"status": "pass", "at": "t", "detail": "2 checks"}},
        "benchmark": {"metric": "m", "before": "2"}}}, "devin")
    assert card["pipeline"]["stages"]["plan"]["status"] == "pass"
    assert card["pipeline"]["stages"]["audit"]["status"] == "pass"
    assert card["pipeline"]["benchmark"]["before"] == "2"
    do_pipeline(card, {"opt_in": False}, "devin")
    assert "pipeline" not in card

    # /card-set (board-api-card-lane-executor-edit) — the routing-field
    # door: lane/executor/tags whitelisted, refused while running or
    # claimed, audit line in comms
    scard = {"id": "set-1", "column": "backlog",
             "tags": ["stale-tag"],
             "action": {"type": "dispatch", "status": "queued",
                        "lane": "free_lane",
                        "lane_source": "classifier"},
             "comms": []}
    # set lane — author-set: lane_source provenance is dropped so the
    # queue-time classifier cannot re-route over it
    msg = do_card_set(scard, {"set": {"lane": "paid_frontier"},
                              "reason": "needs frontier reasoning"},
                      "tony")
    assert scard["action"]["lane"] == "paid_frontier"
    assert "lane_source" not in scard["action"]
    assert "lane=paid_frontier" in msg
    assert scard["comms"][-1]["text"].startswith(
        "routing edited: lane=paid_frontier by tony: ")
    assert "needs frontier reasoning" in scard["comms"][-1]["text"]
    # set executor — same door, contract-validated
    do_card_set(scard, {"set": {"executor": "devin"},
                        "reason": "pin devin after jules EOL"}, "devin")
    assert scard["action"]["executor"] == "devin"
    # set model — namespace-validated against the EFFECTIVE executor
    # (lane-cost-guard: pin a free devin model so cost never depends on
    # a host's config.json default)
    do_card_set(scard, {"set": {"model": "swe-2-high"},
                        "reason": "pin free devin model"}, "devin")
    assert scard["action"]["model"] == "swe-2-high"
    # a litellm/* id on a devin-bound card dies 'Unknown model' inside
    # the unit — refused at the door
    rejects(lambda: do_card_set(
        scard, {"set": {"model": "litellm/or-claude-fable-5.1"},
                "reason": "x"}, "devin"),
        "doesn't resolve for executor")
    # KNB-3541: even a same-call executor/model flip may not create an
    # unstaged opencode card — the envelope contract is mandatory.
    rejects(lambda: do_card_set(
        scard, {"set": {"executor": "opencode",
                        "model": "litellm/agent-local"},
                "reason": "opencode free lane"}, "devin"),
        "requires action.lane_envelope")
    assert scard["action"]["executor"] == "devin"
    # with a typed envelope present, the same namespace rule admits the
    # litellm id for executor=opencode (model edits do not invalidate it)
    occard = {"id": "set-oc", "column": "backlog", "tags": [],
              "action": {"type": "dispatch", "status": "queued",
                         "executor": "opencode",
                         "lane_envelope": {"executor": "opencode"}},
              "comms": []}
    do_card_set(occard, {"set": {"model": "litellm/agent-local"},
                         "reason": "opencode free lane"}, "devin")
    assert occard["action"]["model"] == "litellm/agent-local"
    rejects(lambda: do_card_set(
        scard, {"set": {"model": "bad model!"}, "reason": "x"}, "devin"),
        "model id")
    do_card_set(scard, {"set": {"model": ""}, "reason": "unpin model"},
                "devin")
    assert "model" not in scard["action"]
    # back to devin for the remaining assertions
    do_card_set(scard, {"set": {"executor": "devin"},
                        "reason": "restore devin"}, "devin")
    # tags — add/remove form and wholesale replace
    do_card_set(scard,
                {"set": {"tags": {"add": ["dispatch", "fix"],
                                  "remove": ["stale-tag"]}},
                 "reason": "retag after lane fix"}, "devin")
    assert scard["tags"] == ["dispatch", "fix"]
    do_card_set(scard, {"set": {"tags": ["only"]},
                        "reason": "reset tags"}, "devin")
    assert scard["tags"] == ["only"]
    # lane/executor clear — empty value unpins the field
    do_card_set(scard, {"set": {"lane": "", "executor": ""},
                        "reason": "unpin — let the classifier decide"},
                "tony")
    assert "lane" not in scard["action"] \
        and "executor" not in scard["action"]
    # refusals — running/claimed cards freeze routing fields
    scard["action"]["status"] = "running"
    rejects(lambda: do_card_set(
        scard, {"set": {"lane": "free_lane"}, "reason": "x"}, "devin"),
        "frozen until the claim finishes")
    scard["action"]["status"] = "queued"
    scard["action"]["runner"] = "idc02"   # claimed w/o running stamp
    rejects(lambda: do_card_set(
        scard, {"set": {"executor": "devin"}, "reason": "x"}, "devin"),
        "runner=idc02")
    scard["action"].pop("runner")
    # invalid lane/executor and workflow fields fail closed
    rejects(lambda: do_card_set(
        scard, {"set": {"lane": "jules"}, "reason": "x"}, "devin"),
        "action.lane must be one of")
    rejects(lambda: do_card_set(
        scard, {"set": {"lane": "devin"}, "reason": "x"}, "devin"),
        "'devin' is an executor")
    rejects(lambda: do_card_set(
        scard, {"set": {"executor": "jules"}, "reason": "x"}, "devin"),
        "action.executor must be one of")
    rejects(lambda: do_card_set(
        scard, {"set": {"column": "doing"}, "reason": "x"}, "devin"),
        "workflow fields move via /action")
    rejects(lambda: do_card_set(
        scard, {"set": {"tags": ["x"]}}, "devin"), "reason required")
    rejects(lambda: do_card_set(scard, {"reason": "x"}, "devin"),
            "non-empty object")
    rejects(lambda: do_card_set(
        scard, {"set": {"tags": "a,b"}, "reason": "x"}, "devin"),
        "list or {add, remove}")
    rejects(lambda: do_card_set(
        scard, {"set": {"tags": ["x" * 41]}, "reason": "x"}, "devin"),
        "<=40 chars")
    rejects(lambda: do_card_set(
        scard, {"set": {"tags": [str(i) for i in range(21)]},
                "reason": "x"}, "devin"), "<=20 entries")
    # non-dispatch cards (no action, or a non-dispatch type) are refused
    # — /card-set only edits routing fields on dispatch cards; arming
    # happens via /card — and the refusal leaves the card untouched: no
    # fabricated action block, no audit comms
    noact = {"id": "no-action", "comms": [], "tags": []}
    rejects(lambda: do_card_set(
        noact, {"set": {"executor": "devin"}, "reason": "x"}, "devin"),
        "no dispatch action")
    assert "action" not in noact and noact["comms"] == []
    script_card = {"id": "script-card", "comms": [], "tags": [],
                   "action": {"type": "script", "status": "queued"}}
    rejects(lambda: do_card_set(
        script_card, {"set": {"lane": "codemod"}, "reason": "x"},
        "devin"), "no dispatch action")
    assert script_card["action"] == \
        {"type": "script", "status": "queued"} \
        and script_card["comms"] == []
    # spec_verified — card-level freshness stamp, admitted on ANY card
    # (manual/backlog cards are the ones the lint nags about) and NOT
    # frozen while a dispatch runs; must never fabricate an action
    mcard = {"id": "manual-1", "column": "backlog", "comms": []}
    do_card_set(mcard, {"set": {"spec_verified": "2026-12-19"},
                        "reason": "re-checked infra refs"}, "devin")
    assert mcard["spec_verified"] == "2026-12-19"
    assert "action" not in mcard
    assert "card stamped" in mcard["comms"][-1]["text"]
    # valid while a dispatch is running — it is metadata, not routing
    rcard = {"id": "run-1", "comms": [],
             "action": {"type": "dispatch", "status": "running",
                        "runner": "idc02"}}
    do_card_set(rcard, {"set": {"spec_verified": "2026-12-19"},
                        "reason": "verified mid-run"}, "devin")
    assert rcard["spec_verified"] == "2026-12-19"
    # bad shapes fail closed
    rejects(lambda: do_card_set(
        mcard, {"set": {"spec_verified": "2999-01-01"},
                "reason": "x"}, "devin"), "future")
    rejects(lambda: do_card_set(
        mcard, {"set": {"spec_verified": "12/19/2026"},
                "reason": "x"}, "devin"), "YYYY-MM-DD")
    rejects(lambda: do_card_set(
        mcard, {"set": {"spec_verified": "2026-02-30"},
                "reason": "x"}, "devin"), "real date")
    # empty clears the stamp
    do_card_set(mcard, {"set": {"spec_verified": ""},
                        "reason": "clear stamp"}, "devin")
    assert "spec_verified" not in mcard
    # mixed routing+stamp on a non-dispatch card still hits the gate
    rejects(lambda: do_card_set(
        mcard, {"set": {"spec_verified": "2026-12-19",
                        "lane": "free_lane"}, "reason": "x"}, "devin"),
        "no dispatch action")
    assert "spec_verified" not in mcard
    # priority — card-level workflow field (card
    # ops-priority-door-and-dedupe FIX 1 / board-api-priority-edit-door):
    # admitted on ANY card like spec_verified, audited `by <from>`,
    # validated against PRIORITIES, '' clears
    do_card_set(mcard, {"set": {"priority": "HIGH"},
                        "reason": "bump lab noise"}, "tony")
    assert mcard["priority"] == "high"          # normalized lowercase
    assert "action" not in mcard                # no fabricated action
    assert "priority=high" in mcard["comms"][-1]["text"]
    assert "by tony: bump lab noise" in mcard["comms"][-1]["text"]
    # valid while a dispatch runs — not a routing field
    do_card_set(rcard, {"set": {"priority": "low"},
                        "reason": "deprioritize mid-run"}, "devin")
    assert rcard["priority"] == "low"
    # bad values fail closed; mixed routing+priority on a non-dispatch
    # card still hits the action gate
    rejects(lambda: do_card_set(
        mcard, {"set": {"priority": "urgent"}, "reason": "x"}, "devin"),
        "priority must be one of")
    rejects(lambda: do_card_set(
        mcard, {"set": {"priority": "high", "lane": "free_lane"},
                "reason": "x"}, "devin"), "no dispatch action")
    assert mcard["priority"] == "high"          # rejected edit untouched
    # empty clears the field
    do_card_set(mcard, {"set": {"priority": ""},
                        "reason": "clear priority"}, "devin")
    assert "priority" not in mcard
    # the classifier still respects an author-set lane on next queue
    scard2 = {"id": "set-2", "comms": [],
              "action": {"type": "dispatch", "status": "queued"}}
    do_card_set(scard2, {"set": {"lane": "manual"},
                         "reason": "human owns it"}, "tony")
    assert "lane_source" not in scard2["action"]

    # valid_lanes() is cached on the catalog file's mtime — a rewrite at
    # the same mtime still serves the cached set, an mtime bump forces a
    # re-parse (board-api-card-set-non-dispatch-guard §2)
    cat = tmp / "ssot.devnest-lanes.yml"
    cat.write_text("lanes: {}\n")
    os.utime(cat, (1_700_000_000, 1_700_000_000))
    globals()["LANES_FILE"] = cat
    _VALID_LANES_CACHE["mtime"] = 0.0
    _VALID_LANES_CACHE["value"] = None
    base = valid_lanes()
    assert "free_lane" in base
    cat.write_text(
        "lanes:\n  free_lane:\n    status: retired 2026-01-01\n")
    os.utime(cat, (1_700_000_000, 1_700_000_000))   # same mtime
    assert valid_lanes() == base                    # stale cache served
    os.utime(cat, (1_700_000_100, 1_700_000_100))   # mtime bump
    assert "free_lane" not in valid_lanes()         # re-parse happened
    globals()["LANES_FILE"] = \
        REPO / "docs/ssot/infrastructure/ssot.devnest-lanes.yml"
    _VALID_LANES_CACHE["mtime"] = 0.0
    _VALID_LANES_CACHE["value"] = None

    # /card spawn fields + on_exists (report-session-loop §1a). CARD_DIR
    # is redirected to a temp dir — do_create writes real card files.
    cdir = tmp / "cards"
    cdir.mkdir()
    globals()["CARD_DIR"] = cdir

    def mkfile(cid):
        return load(cdir / f"{cid}.yml")

    rejects(lambda: do_create({"title": "t", "report": "Bad_Slug"}, "devin"),
            "report must match")
    rejects(lambda: do_create({"title": "t", "report": "x" * 81}, "devin"),
            "report must match")
    res = do_create({"title": "Dev kanban health", "id": "spawn-1",
                     "report": "dev-kanban"}, "devin")
    assert res["id"] == "spawn-1"
    c1 = mkfile("spawn-1")
    assert c1["report"] == "dev-kanban"
    assert "ada-cms-pages/dev-kanban" in c1["spec"]
    assert "report-linked (report: dev-kanban)" in c1["spec"]
    assert '"Dev kanban health"' in c1["spec"]
    # explicit spec wins over the template
    do_create({"title": "t", "id": "spawn-2", "report": "dev-kanban",
               "spec": "custom spec"}, "devin")
    assert mkfile("spawn-2")["spec"] == "custom spec"
    # spec-refs evidence — a spec citing live infra gets the mechanical
    # declared-truth verdict as comms (write-door integration of
    # scripts/spec-refs-verify.py); prose-only specs get nothing
    do_create({"title": "t", "id": "spawn-refs",
               "spec": "restart idc03 and check "
                       "bogus-nonexistent.service"}, "devin")
    crefs = mkfile("spawn-refs")
    sev = [m["text"] for m in crefs["comms"]
           if m["text"].startswith("spec-refs:")]
    assert sev and "1 missing" in sev[0], sev
    do_create({"title": "t", "id": "spawn-norefs",
               "spec": "pure prose spec with no infra identifiers"},
              "devin")
    assert not [m for m in mkfile("spawn-norefs")["comms"]
                if m["text"].startswith("spec-refs:")]
    # action validation
    rejects(lambda: do_create({"title": "t", "id": "s3",
                               "action": {"type": "bogus"}}, "devin"),
            "action.type must be one of")
    rejects(lambda: do_create({"title": "t", "id": "s3",
                               "action": {"type": "dispatch",
                                          "repo": "no-such-repo-zz"}},
                              "devin"),
            "not in the dispatch whitelist")
    rejects(lambda: do_create({"title": "t", "id": "s3",
                               "action": "dispatch"}, "devin"),
            "action must be an object")
    res = do_create({"title": "t", "id": "spawn-3",
                     "action": {"type": "dispatch", "repo": "chaba",
                                "status": "running"},  # spoof dropped
                     "queue": True}, "devin")
    assert res["status"] == "queued" and "(queued)" in res["message"]
    c3 = mkfile("spawn-3")
    # spoofed status dropped + queued; the queue-time classifier may add
    # lane/executor/task_class pins on top (OPS-0838)
    assert {k: c3["action"][k] for k in ("type", "repo", "status")} \
        == {"type": "dispatch", "repo": "chaba", "status": "queued"}
    # manual type accepted; queue:true with no action arms a dispatch card
    do_create({"title": "t", "id": "spawn-man",
               "action": {"type": "manual"}}, "devin")
    assert mkfile("spawn-man")["action"] == {"type": "manual"}
    do_create({"title": "t", "id": "spawn-4", "queue": True}, "devin")
    assert {k: mkfile("spawn-4")["action"][k]
            for k in ("type", "status")} \
        == {"type": "dispatch", "status": "queued"}
    # OPS-2688 auto-arm: an agent-filed specced backlog card with no
    # queue: field defaults to armed; queue:false, non-devin actors,
    # and specless cards keep the explicit contract
    do_create({"title": "t", "id": "spawn-arm",
               "spec": "follow-up ledger work"}, "devin")
    assert mkfile("spawn-arm")["action"]["status"] == "queued"
    assert any("auto-armed at create" in m["text"]
               for m in mkfile("spawn-arm")["comms"])
    do_create({"title": "t", "id": "spawn-noarm",
               "spec": "triage only", "queue": False}, "devin")
    assert mkfile("spawn-noarm").get("action", {}).get("status") \
        != "queued"
    do_create({"title": "t", "id": "spawn-tony",
               "spec": "tony files unarmed"}, "tony")
    assert mkfile("spawn-tony").get("action", {}).get("status") \
        != "queued"
    do_create({"title": "t", "id": "spawn-nospec"}, "devin")
    assert mkfile("spawn-nospec").get("action", {}).get("status") \
        != "queued"
    # pass-through fields
    rejects(lambda: do_create({"title": "t", "id": "s5",
                               "priority": "urgent"}, "devin"),
            "priority must be one of")
    rejects(lambda: do_create({"title": "t", "id": "s5",
                               "tags": "kanban"}, "devin"),
            "tags must be a list")
    do_create({"title": "t", "id": "spawn-5", "brief": "short brief",
               "priority": "high", "tags": ["report-session-loop", "x"],
               "program": "ada-tools", "blocked_by": "other-card"}, "devin")
    c5 = mkfile("spawn-5")
    assert c5["brief"] == "short brief" and c5["priority"] == "high"
    assert c5["tags"] == ["report-session-loop", "x"]
    assert c5["program"] == "ada-tools" and c5["blocked_by"] == "other-card"
    # column=review create stamps the close-out contract default
    # (ssot-card-schema-producer-fields) — explicit review_kind wins,
    # non-review columns stay untouched
    do_create({"title": "t", "id": "spawn-rev",
               "column": "review"}, "devin")
    assert mkfile("spawn-rev")["review_kind"] == "verify"
    do_create({"title": "t", "id": "spawn-rev2",
               "column": "review", "review_kind": "decide"}, "devin")
    assert mkfile("spawn-rev2")["review_kind"] == "decide"
    do_create({"title": "t", "id": "spawn-rev3",
               "column": "backlog"}, "devin")
    assert "review_kind" not in mkfile("spawn-rev3")
    # on_exists — default error path unchanged
    rejects(lambda: do_create({"title": "t", "id": "spawn-5"}, "devin"),
            "already exists")
    rejects(lambda: do_create({"title": "t", "id": "spawn-5",
                               "on_exists": "merge"}, "devin"),
            "on_exists must be")
    # on_exists=queue on an already-queued card reports status, unchanged
    res = do_create({"title": "t", "id": "spawn-4",
                     "on_exists": "queue"}, "devin")
    assert res["status"] == "queued" and "already active" in res["message"]
    c4 = mkfile("spawn-4")
    assert not any("re-spawned" in m["text"] for m in c4["comms"])
    # finished card re-arms: queued, column reset, runner/task_id cleared
    c4["action"].update(status="done", runner="mn01", task_id="z" * 10)
    c4["column"] = "done"
    save(cdir / "spawn-4.yml", c4)
    res = do_create({"title": "t", "id": "spawn-4",
                     "on_exists": "queue"}, "devin")
    assert res["status"] == "queued" and "re-queued" in res["message"]
    c4 = mkfile("spawn-4")
    assert c4["action"]["status"] == "queued"
    assert "runner" not in c4["action"] and "task_id" not in c4["action"]
    assert c4["column"] == "backlog"
    assert any("re-spawned from report page" in m["text"]
               for m in c4["comms"])

    # coverage-aware dedupe (FIX 2): a fake taxonomy row + a live card
    # sharing rare tokens -> 'possible duplicate/overlap' comms on the
    # new card; a clean card gets none. Advisory only — never blocks.
    taxf = tmp / "event-taxonomy.yml"
    taxf.write_text(yaml.dump({"classes": [
        {"class": "zorblax_class", "label": "Zorblax quux events (ZZ)",
         "status": "verdict", "verdict": "NULL",
         "cards": ["fake-owner-card"]}]}))
    globals()["EVENT_TAXONOMY_FILE"] = taxf
    _TAX_CACHE["mtime"] = 0.0
    _TAX_CACHE["rows"] = []
    (cdir / "live-dupe-target.yml").write_text(yaml.dump({
        "id": "live-dupe-target",
        "title": "Zorblax quux pipeline battery",
        "column": "backlog",
        "action": {"type": "dispatch", "status": "queued"},
        "comms": []}))
    _DEDUPE_CACHE["files"] = {}
    res = do_create({"title": "Zorblax quux pipeline battery round 2",
                     "id": "new-dupe-check",
                     "spec": "zorblax quux coverage again"}, "devin")
    assert "possible overlap" in res["message"]
    cdup = mkfile("new-dupe-check")
    dtexts = [e["text"] for e in cdup["comms"]]
    assert any(t.startswith("possible duplicate/overlap:")
               and "live-dupe-target" in t for t in dtexts), dtexts
    assert any("zorblax_class" in t for t in dtexts), dtexts
    # a card sharing nothing gets no overlap comms
    do_create({"title": "Unrelated widget polish", "id": "clean-card-1"},
              "devin")
    cclean = mkfile("clean-card-1")
    assert not any(t.startswith("possible duplicate/overlap:")
                   for t in (e["text"] for e in cclean["comms"]))
    globals()["EVENT_TAXONOMY_FILE"] = \
        REPO / "docs/ssot/event-taxonomy.yml"
    _TAX_CACHE["mtime"] = 0.0
    _TAX_CACHE["rows"] = []
    _DEDUPE_CACHE["files"] = {}
    globals()["CARD_DIR"] = REPO / "docs/ssot/kanban/cards"

    # save()/load() round-trip guard — a card body whose dump doesn't
    # re-parse as a mapping is refused before the file is touched
    # (guard-card-yaml-syntax-validation-at-wri)
    gdir = tmp / "guard-cards"
    gdir.mkdir()
    gp = gdir / "g1.yml"
    good = {"id": "g1", "title": "t", "column": "backlog",
            "comms": [{"at": "x", "from": "devin", "text": "hi"}]}
    save(gp, good)
    assert load(gp) == good
    assert not (gdir / "g1.yml.tmp").exists()  # tmp renamed, not left
    rejects(lambda: save(gp, "not a mapping"), "did not re-parse")
    rejects(lambda: save(gp, ["a", "b"]), "did not re-parse")
    assert load(gp) == good            # refuse never clobbered the file
    gp.write_text("- a\n- b\n")        # syntactically valid, wrong shape
    rejects(lambda: load(gp), "not a YAML mapping")

    # write gate (card board-api-auth) — caller_identity is pure: fake
    # headers dict + peer ip stand in for a request
    def hdrs(**kw):
        return kw
    # direct loopback caller (scripts/units): no XFF -> trusted local
    assert caller_identity(hdrs(), "127.0.0.1") == "local"
    assert caller_identity(hdrs(), "::1") == "local"
    # tailnet-authed via serve -> Caddy chain (ts ip, loopback hops)
    ts = {"Tailscale-User-Login": "tonezzzz@github",
          "X-Forwarded-For": "100.99.1.2, 127.0.0.1, 127.0.0.1"}
    assert caller_identity(ts, "127.0.0.1") == "tonezzzz@github"
    # tailnet IPv6 ULA hop is trusted too
    ts6 = {"Tailscale-User-Login": "tonezzzz@github",
           "X-Forwarded-For": "fd7a:115c:a1e0::1, 127.0.0.1"}
    assert caller_identity(ts6, "127.0.0.1") == "tonezzzz@github"
    # anonymous proxied request (XFF present, no login) -> deny
    assert caller_identity(hdrs(**{"X-Forwarded-For": "192.168.2.50"}),
                           "127.0.0.1") == ""
    # forged login from LAN: LAN IP stays in the chain -> deny
    forged = {"Tailscale-User-Login": "tonezzzz@github",
              "X-Forwarded-For": "192.168.2.50, 127.0.0.1"}
    assert caller_identity(forged, "127.0.0.1") == ""
    # forged login with spoofed all-trusted XFF still leaves the LAN
    # client IP between the forged entries and the appended hop
    forged2 = {"Tailscale-User-Login": "tonezzzz@github",
               "X-Forwarded-For": "100.99.1.2, 192.168.2.50, 127.0.0.1"}
    assert caller_identity(forged2, "127.0.0.1") == ""
    # garbage XFF entry can't parse -> deny
    bad = {"Tailscale-User-Login": "x@y",
           "X-Forwarded-For": "not-an-ip"}
    assert caller_identity(bad, "127.0.0.1") == ""
    # public-edge lane: valid edge key verifies with cf-email attribution,
    # wrong/missing key falls through to the normal gates and denies
    ek = os.environ.get("BOARD_API_EDGE_KEY")
    if ek:
        edge = {"X-Board-Edge-Key": ek,
                "Cf-Access-Authenticated-User-Email": "t@e.com",
                "X-Forwarded-For": "203.0.113.5"}
        assert caller_identity(edge, "10.0.0.9") == "edge:t@e.com"
        edge2 = {"X-Board-Edge-Key": "wrong",
                 "X-Forwarded-For": "203.0.113.5"}
        assert caller_identity(edge2, "10.0.0.9") == ""

    # deferred commit (board-api-writes-eaten-by-autostash-pops-515009 +
    # board-api-commit-outside-lock): a save() in a real repo queues its
    # paths and the commit worker lands them in HEAD within ~debounce
    # seconds — no dirty card file sits long enough for autostash to
    # eat; BOARD_API_COMMIT=0 falls back to the dirty-until-sweep model;
    # paths outside REPO are ignored; a mid-rebase tree defers the
    # commit and the retry loop lands it once git settles.
    real_repo, real_cards = REPO, CARD_DIR
    real_lock = LOCK
    real_deb, real_retry = COMMIT_DEBOUNCE_S, COMMIT_RETRY_S
    grepo = tmp / "grepo"
    gcards = grepo / "docs/ssot/kanban/cards"
    gcards.mkdir(parents=True)
    subprocess.run(["git", "-C", str(grepo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(grepo), "-c", "user.email=t@t",
                    "-c", "user.name=t", "commit", "-q",
                    "--allow-empty", "-m", "init"], check=True)
    globals()["REPO"] = grepo
    globals()["CARD_DIR"] = gcards
    globals()["LOCK"] = tmp / "board-api.lock"   # probe off the real flock
    globals()["COMMIT_DEBOUNCE_S"] = 0.05
    globals()["COMMIT_RETRY_S"] = 0.2
    g1 = {"id": "gc1", "title": "t", "column": "backlog"}
    save(gcards / "gc1.yml", g1)
    assert commit_pending_flush(10)
    log = subprocess.run(["git", "-C", str(grepo), "log", "--format=%s",
                          "-1"], capture_output=True, text=True).stdout
    assert "write gc1" in log and log.startswith("board-api"), log
    assert subprocess.run(["git", "-C", str(grepo), "status",
                           "--porcelain"], capture_output=True,
                          text=True).stdout.strip() == ""
    # burst coalescing: three writes land in ONE commit
    for i in (2, 3, 4):
        save(gcards / f"gc{i}.yml", {"id": f"gc{i}", "title": "t"})
    assert commit_pending_flush(10)
    log2 = subprocess.run(
        ["git", "-C", str(grepo), "log", "--format=%s", "-2"],
        capture_output=True, text=True).stdout
    assert "board-api write gc" in log2.splitlines()[0], log2
    assert subprocess.run(["git", "-C", str(grepo), "status",
                           "--porcelain"], capture_output=True,
                          text=True).stdout.strip() == ""
    # disabled -> file stays dirty for the sweep
    os.environ["BOARD_API_COMMIT"] = "0"
    g1["note"] = "later"
    save(gcards / "gc1.yml", g1)
    dirty = subprocess.run(["git", "-C", str(grepo), "status",
                            "--porcelain"], capture_output=True,
                           text=True).stdout
    assert "gc1.yml" in dirty
    del os.environ["BOARD_API_COMMIT"]
    # mid-rebase tree -> commit deferred (pending, write dirty) then the
    # retry loop lands it once the rebase state clears
    (grepo / ".git" / "rebase-merge").mkdir()
    g1["note"] = "during rebase"
    save(gcards / "gc1.yml", g1)
    assert not commit_pending_flush(2)     # stays queued while rebasing
    assert "gc1.yml" in subprocess.run(
        ["git", "-C", str(grepo), "status", "--porcelain"],
        capture_output=True, text=True).stdout
    (grepo / ".git" / "rebase-merge").rmdir()
    assert commit_pending_flush(10)        # retry lands it
    assert subprocess.run(["git", "-C", str(grepo), "status",
                           "--porcelain"], capture_output=True,
                          text=True).stdout.strip() == ""
    # sweep race (board-api-residual-lock-holds): queued paths committed
    # by an external commit while the card flock is held must end the
    # batch — `git commit -- <rels>` on clean paths rc=1s over OTHER
    # dirty files, which used to requeue into a 'commit skipped' storm.
    (grepo / "unrelated.txt").write_text("dirty")   # other dirt stays
    lf2 = acquire_lock(LOCK, 5)[0]     # held flock -> worker defers
    g1["note"] = "swept"
    save(gcards / "gc1.yml", g1)
    time.sleep(0.15)                   # let a drain cycle hit the defer
    subprocess.run(
        ["git", "-C", str(grepo), "add", "--",
         "docs/ssot/kanban/cards/gc1.yml"], check=True)
    subprocess.run(["git", "-C", str(grepo), "-c", "user.email=t@t",
                    "-c", "user.name=t", "commit", "-qm",
                    "sweep"], check=True)
    lf2.close()                        # flock released -> drain runs
    assert commit_pending_flush(10)
    head = subprocess.run(["git", "-C", str(grepo), "log",
                           "--format=%s", "-1"], capture_output=True,
                          text=True).stdout.strip()
    assert head == "sweep", head       # worker did not commit over it
    assert "unrelated.txt" in subprocess.run(
        ["git", "-C", str(grepo), "status", "--porcelain"],
        capture_output=True, text=True).stdout
    (grepo / "unrelated.txt").unlink()
    # outside-REPO paths are filtered, never raise
    save(tmp / "outside.yml", {"id": "o", "title": "t"})
    globals()["REPO"] = real_repo
    globals()["CARD_DIR"] = real_cards
    globals()["LOCK"] = real_lock
    globals()["COMMIT_DEBOUNCE_S"] = real_deb
    globals()["COMMIT_RETRY_S"] = real_retry

    # ---- unified mutation door (nest-api-unified-mutation-service) ----
    class FakeWP:
        """Records POSTs, returns `existing` for slug GETs."""
        def __init__(self, existing=None):
            self.existing = existing or []
            self.posts = []

        def __call__(self, route, data=None):
            if data is None:
                return self.existing
            self.posts.append((route, data))
            return {"id": 42}

    real_wp, real_th = wp_api, _gemini_thai
    real_mddb, real_crn = _mddb_post, _crn
    try:
        # /lesson — validation
        rejects(lambda: do_lesson({}, "devin"), "topic required")
        rejects(lambda: do_lesson({"topic": "t"}, "devin"),
                "content required")
        rejects(lambda: do_lesson({"topic": "t", "content": "x",
                                   "level": "phd"}, "devin"),
                "level must be one of")
        rejects(lambda: do_lesson({"topic": "t", "content": "x",
                                   "source": "smoke"}, "devin"),
                "source must be one of")
        # create: Thai section appended, contract meta stamped
        wp = FakeWP()
        globals()["wp_api"] = wp
        globals()["_gemini_thai"] = lambda h: "<p>แปล</p>"
        res = do_lesson({"topic": "Object Storage",
                         "content": "<p>hi</p>", "level": "intro",
                         "source": "chat"}, "devin")
        assert res["action"] == "created" and res["post_id"] == 42
        assert res["th"] is True
        route, payload = wp.posts[-1]
        assert route == "/wp/v2/lesson"
        assert payload["slug"].startswith("lesson-")
        assert "ไทย" in payload["content"]
        assert payload["meta"]["topic"] == "Object Storage"
        assert payload["meta"]["next_review"]
        # re-file: update path, first-learn provenance preserved, no_th honored
        wp2 = FakeWP([{"id": 42, "meta": {"learned_at": "2026-01-01",
                                          "next_review": "2026-01-08",
                                          "status": "learned"}}])
        globals()["wp_api"] = wp2
        res = do_lesson({"topic": "Object Storage",
                         "content": "<p>v2</p>", "no_th": True}, "devin")
        assert res["action"] == "updated" and res["th"] is False
        route, payload = wp2.posts[-1]
        assert route == "/wp/v2/lesson/42"
        assert payload["meta"]["learned_at"] == "2026-01-01"
        assert payload["meta"]["next_review"] == "2026-01-08"
        assert payload["meta"]["status"] == "learned"
        assert "ไทย" not in payload["content"]
        # Thai-free --no-th write records the exemption (meta.no_th)
        assert payload["meta"]["no_th"] is True
        # re-file carrying Thai clears the exemption marker
        wp2b = FakeWP([{"id": 42, "meta": {"no_th": True}}])
        globals()["wp_api"] = wp2b
        globals()["_gemini_thai"] = lambda h: "<p>แปล</p>"
        do_lesson({"topic": "Object Storage", "content": "<p>v3</p>"},
                  "devin")
        _, payload = wp2b.posts[-1]
        assert "ไทย" in payload["content"]
        assert "no_th" not in payload["meta"]
        # re-file landing Thai-free keeps a prior exemption even when
        # this write didn't ask for no_th (translation failed upstream)
        wp2c = FakeWP([{"id": 42, "meta": {"no_th": True}}])
        globals()["wp_api"] = wp2c
        globals()["_gemini_thai"] = lambda h: ""
        do_lesson({"topic": "Object Storage", "content": "<p>v4</p>"},
                  "devin")
        _, payload = wp2c.posts[-1]
        assert "ไทย" not in payload["content"]
        assert payload["meta"]["no_th"] is True

        # /lesson read ops (OPS-0821) — op=list paging + op=get topic
        wpr = FakeWP([{"slug": "lesson-a", "modified": "m1",
                       "title": {"rendered": "Education — Alpha"},
                       "content": {"rendered": "<p>alpha body</p>"},
                       "meta": {"topic": "Alpha", "level": "intro",
                                "next_review": "2026-12-01",
                                "status": "open"}},
                      {"slug": "lesson-b", "modified": "m2",
                       "title": {"rendered": "Education — Beta"},
                       "content": {"rendered": "<p>beta body</p>"},
                       "meta": {"topic": "Beta", "level": "deep",
                                "next_review": "", "status": "learned"}}])
        globals()["wp_api"] = wpr
        res = _read_lessons({"op": "list", "source": "wp"}, "devin")
        assert res["source"] == "wp" and res["count"] == 2
        assert res["total"] == 2 and res["truncated"] is False
        assert res["lessons"][0]["topic"] == "Alpha"
        assert res["lessons"][0]["next_review"] == "2026-12-01"
        res = _read_lessons({"op": "list", "source": "wp",
                             "limit": 1}, "devin")
        assert res["count"] == 1 and res["total"] == 2
        assert res["offset"] == 0 and res["truncated"] is True
        assert res["lessons"][0]["slug"] == "lesson-a"
        res = _read_lessons({"op": "list", "source": "wp",
                             "limit": 1, "offset": 1}, "devin")
        assert res["count"] == 1 and res["total"] == 2
        assert res["offset"] == 1 and res["truncated"] is False
        assert res["lessons"][0]["slug"] == "lesson-b"
        res = _read_lessons({"op": "get", "source": "wp",
                             "slug": "lesson-a"}, "devin")
        assert res["slug"] == "lesson-a" and res["topic"] == "Alpha"
        assert "alpha body" in res["content"]
        assert res["meta"]["level"] == "intro"
        # bad paging params degrade to defaults, not errors
        res = _read_lessons({"op": "list", "source": "wp",
                             "limit": "junk", "offset": -5}, "devin")
        assert res["count"] == 2 and res["offset"] == 0

        # source=mddb — mirror read, same row contract
        globals()["_mddb_post"] = lambda p, payload, timeout=30: [
            {"key": "lesson-x", "updated_at": "u1",
             "contentMd": "# X Topic\n\nmirror body",
             "meta": {"topic": ["X Topic"], "level": ["intro"],
                      "status": ["open"], "next_review": ["2026-12-01"]}}]
        res = _read_lessons({"op": "list", "source": "mddb",
                             "limit": 1}, "devin")
        assert res["source"] == "mddb" and res["count"] == 1
        assert res["total"] == 1 and res["truncated"] is False
        res = _read_lessons({"op": "get", "source": "mddb",
                             "slug": "lesson-x"}, "devin")
        assert res["topic"] == "X Topic" and "mirror body" in res["content"]

        # source=wiki — Education: namespace rows, index pages skipped
        real_we, real_wl = _wiki_env, _wiki_login
        real_wns, real_wpu = _wiki_ns_pages, _wiki_page_url
        globals()["_wiki_env"] = lambda: (
            {"WIKI_HOST": "https://wiki.example"},
            "https://wiki.example/api.php")
        globals()["_wiki_login"] = lambda api, env: (object(), "csrf")
        globals()["_wiki_ns_pages"] = lambda api, opener, ns: [
            {"title": "Education:Alpha", "modified": "2026-11-01T00:00:00Z",
             "wikitext": "{{แม่แบบ:Education|topic=Alpha|level=intro|"
                         "next_review=2026-12-01|status=open}}\n\n"
                         "wiki body"},
            {"title": "Education:Index", "modified": "m",
             "wikitext": "{{แม่แบบ:Education|topic=Index|status=index}}"}]
        globals()["_wiki_page_url"] = (
            lambda env, t: f"https://wiki.example/{t}")
        res = _read_lessons({"op": "list", "source": "wiki"}, "devin")
        assert res["source"] == "wiki" and res["count"] == 1
        assert res["skipped_non_lesson"] == 1
        assert res["lessons"][0]["topic"] == "Alpha"
        assert "content" not in res["lessons"][0]
        res = _read_lessons({"op": "list", "source": "wiki",
                             "content": 1}, "devin")
        assert "wiki body" in res["lessons"][0]["content"]
        assert res["lessons"][0]["meta"]["topic"] == "Alpha"
        wslug = "lesson-" + hashlib.md5(b"alpha").hexdigest()[:12]
        res = _read_lessons({"op": "get", "source": "wiki",
                             "slug": wslug}, "devin")
        assert res["topic"] == "Alpha" and "wiki body" in res["content"]
        globals()["_wiki_env"], globals()["_wiki_login"] = real_we, real_wl
        globals()["_wiki_ns_pages"], globals()["_wiki_page_url"] = (
            real_wns, real_wpu)

        # /job — validation + create/update + comms log + parent
        assert job_actor({}, "local") == "local"
        assert job_actor({"from": "queue-mgr"}, "local") == "queue-mgr"
        rejects(lambda: job_actor({"from": "Bad Name!"}, "x"),
                "from must be")
        rejects(lambda: do_job({}, "queue-mgr"), "slug must match")
        rejects(lambda: do_job({"slug": "Bad_Slug"}, "queue-mgr"),
                "slug must match")
        rejects(lambda: do_job({"slug": "s", "status": "weird"},
                               "queue-mgr"), "status must be one of")
        wp3 = FakeWP()
        globals()["wp_api"] = wp3
        rejects(lambda: do_job({"slug": "s", "parent": "nope"},
                               "queue-mgr"), "no parent job")
        res = do_job({"slug": "thonburian-bench", "status": "done",
                      "comms": "finished in 98s", "pack": "thonburian-bench",
                      "kind": "pack",
                      "result_ref": "ada-nest/packs/thonburian-bench",
                      "evidence": ["ada-nest/packs/thonburian-bench/done"]},
                     "queue-mgr")
        assert res["action"] == "created"
        route, payload = wp3.posts[-1]
        assert route == "/wp/v2/nest_job"
        assert payload["slug"] == "thonburian-bench"
        assert payload["status"] == "private"
        assert payload["meta"]["status"] == "done"
        assert payload["meta"]["result_ref"] == \
            "ada-nest/packs/thonburian-bench"
        assert payload["meta"]["evidence"]
        assert payload["meta"]["pack"] == "thonburian-bench"
        log = json.loads(payload["meta"]["comms"])
        assert log[0]["from"] == "queue-mgr" and "98s" in log[0]["text"]
        assert payload["meta"]["updated"]
        # update: comms append keeps prior entries, status flips
        wp3.existing = [{"id": 7, "meta": {
            "comms": '[{"at":"x","from":"a","text":"first"}]'}}]
        res = do_job({"slug": "thonburian-bench", "status": "failed",
                      "note": "retry blew up"}, "queue-mgr")
        assert res["action"] == "updated"
        route, payload = wp3.posts[-1]
        assert route == "/wp/v2/nest_job/7"
        log = json.loads(payload["meta"]["comms"])
        assert len(log) == 2 and log[0]["text"] == "first"
        assert "retry blew up" in log[1]["text"]
        # bad comms json on the post heals instead of dying
        wp3.existing = [{"id": 7, "meta": {"comms": "not json"}}]
        res = do_job({"slug": "thonburian-bench", "note": "recovered"},
                     "queue-mgr")
        log = json.loads(wp3.posts[-1][1]["meta"]["comms"])
        assert len(log) == 1 and "recovered" in log[0]["text"]
        # parent as numeric id passes straight through
        wp3.existing = [{"id": 7, "meta": {}}]
        do_job({"slug": "child", "parent": 7, "status": "queued"},
               "queue-mgr")
        assert wp3.posts[-1][1]["parent"] == 7
        # idem dedupe (chaba-phone-store-forward): the comms entry carries
        # a `req` stamp; a replayed outbox flush with the same idem is a
        # no-op — no second comms line, no WP write
        wp3.existing = [{"id": 7, "meta": {"comms": json.dumps(
            [{"at": "x", "from": "chaba", "text": "beat 1",
              "req": "abc-123"}])}}]
        n_posts = len(wp3.posts)
        res = do_job({"slug": "thonburian-bench", "comms": "beat 1",
                      "idem": "abc-123"}, "chaba")
        assert res.get("deduped") is True and res["post_id"] == 7
        assert len(wp3.posts) == n_posts
        # a different idem on the same slug still writes
        res = do_job({"slug": "thonburian-bench", "comms": "beat 2",
                      "idem": "def-456"}, "chaba")
        assert res["action"] == "updated"
        log = json.loads(wp3.posts[-1][1]["meta"]["comms"])
        assert log[-1].get("req") == "def-456"

        # /inbox — focus-inbox file write
        idir = tmp / "focus-inbox"
        idir.mkdir()
        globals()["INBOX_DIR"] = idir
        res = do_inbox({"text": "Try the new sweep cadence",
                        "label": "Sweep cadence", "tags": ["ops"],
                        "priority": "high"}, "ada")
        fp = idir / res["file"]
        assert fp.exists() and res["file"].endswith("-sweep-cadence.yml")
        doc = yaml.safe_load(fp.read_text())
        assert doc["focus"]["label"] == "Sweep cadence"
        assert doc["focus"]["priority"] == "high"
        assert doc["focus"]["status"] == "draft"
        assert doc["focus"]["tags"] == ["ops"]
        assert doc["source"]["date"]
        rejects(lambda: do_inbox({"text": "x", "priority": "urgent"}, "ada"),
                "priority must be")
        rejects(lambda: do_inbox({}, "ada"), "text required")

        # /report — mode inference, validation, search/note/create
        globals()["_mddb_post"] = lambda p, payload, timeout=30: [
            {"key": "dev-kanban",
             "meta": {"title": ["Dev kanban"], "updated": "u"}}]
        res = do_report({"query": "kanban"}, "devin")
        assert res["candidates"][0]["slug"] == "dev-kanban"
        assert res["candidates"][0]["title"] == "Dev kanban"
        rejects(lambda: do_report({"slug": "Bad!", "note": "x"}, "devin"),
                "slug must match")
        rejects(lambda: do_report({}, "devin"), "report needs")
        rejects(lambda: do_report({"mode": "bogus"}, "devin"),
                "mode must be")

        class FakeCRN:
            @staticmethod
            def note(slug, text, lang):
                return {"slug": slug, "line": f"* t — {text}",
                        "updated": "u"}

            @staticmethod
            def merged_meta(doc, slug, now, today):
                return {"bank": ["cms"], "subject": [slug]}

        globals()["_crn"] = lambda: FakeCRN
        res = do_report({"slug": "dev-kanban", "note": "progress"},
                        "devin")
        assert "noted dev-kanban" in res["message"]
        adds = []
        globals()["_mddb_post"] = (
            lambda p, payload, timeout=30: adds.append((p, payload)) or {})
        res = do_report({"title": "New Report", "content_md": "# hi"},
                        "devin")
        assert res["slug"] == "new-report"
        assert adds[0][0] == "add" and adds[0][1]["key"] == "new-report"
        assert adds[0][1]["meta"]["subject"] == ["new-report"]

        # /publish — provider-neutral door (devnest-publication-adapter-layer)
        pstate = tmp / "pub-state"
        globals()["PUB_STATE_DIR"] = pstate
        real_tg_url = PUB_TG_URL
        # closed port -> telegram deliveries deterministically queue
        globals()["PUB_TG_URL"] = "http://127.0.0.1:1/send"
        # validation — bad kind, news needs evidence, public needs verified
        rejects(lambda: do_publish({"kind": "heartbeat", "title": "t",
                                    "source": "devin"}, "devin"),
                "kind must be one of")
        rejects(lambda: do_publish({"kind": "news", "title": "t",
                                    "body": "b", "source": "devin"},
                                   "devin"), "news requires")
        rejects(lambda: do_publish(
            {"kind": "news", "title": "t", "body": "b", "source": "devin",
             "evidence": ["http://x"], "visibility": "public",
             "confidence": "observed"}, "devin"),
            "public news requires")
        # capability report — the registry is visible to callers
        res = do_publish({"op": "sinks"}, "devin")
        assert "job" in res["sinks"] and "json" in res["sinks"]
        assert res["sinks"]["telegram"]["surface"] == "members"
        # progress event to members -> job (WP) + json both receive the
        # SAME canonical event — WP is only one adapter
        wp4 = FakeWP()
        globals()["wp_api"] = wp4
        res = do_publish(
            {"kind": "progress", "title": "Pack thonburian-bench 50%",
             "job": "thonburian-bench", "source": "queue-mgr",
             "visibility": "members", "confidence": "measured",
             "sinks": ["job", "json"]}, "queue-mgr")
        assert res["receipts"]["job"]["status"] == "delivered"
        assert res["receipts"]["json"]["status"] == "delivered"
        route, payload = wp4.posts[-1]
        assert route == "/wp/v2/nest_job"
        assert payload["slug"] == "thonburian-bench"
        assert payload["meta"]["status"] == "running"
        assert payload["meta"]["event_id"] == res["event_id"]
        jlines = (pstate / "published.jsonl").read_text().splitlines()
        jev = json.loads(jlines[-1])["event"]
        assert jev["event_id"] == res["event_id"]
        assert jev["kind"] == "progress" and jev["job"] == "thonburian-bench"
        # retry of the same logical event dedupes — no second WP post
        res2 = do_publish(
            {"kind": "progress", "title": "Pack thonburian-bench 50%",
             "job": "thonburian-bench", "source": "queue-mgr",
             "visibility": "members", "confidence": "measured",
             "sinks": ["job", "json"]}, "queue-mgr")
        assert res2["deduped"] is True
        assert res2["idempotency_key"] == res["idempotency_key"]
        assert len([p for p in wp4.posts if p[0] == "/wp/v2/nest_job"]) == 1
        # private visibility gates members surfaces — job skipped,
        # json (private surface) still delivers
        res3 = do_publish(
            {"kind": "progress", "title": "private note", "job": "j1",
             "source": "devin", "sinks": ["job", "json"]}, "devin")
        assert res3["receipts"]["job"]["status"] == "skipped"
        assert "visibility" in res3["receipts"]["job"]["reason"]
        assert res3["receipts"]["json"]["status"] == "delivered"
        # unknown sink is a 400, not a silent drop
        rejects(lambda: do_publish(
            {"kind": "alert", "title": "t", "source": "devin",
             "sinks": ["carrier-pigeon"]}, "devin"), "unknown sink")
        # outbox: a sink that throws queues for retry, drain delivers
        res4 = do_publish(
            {"kind": "milestone", "title": "m1", "job": "j1",
             "source": "devin", "visibility": "members",
             "sinks": ["telegram"]}, "devin")
        assert res4["receipts"]["telegram"]["status"] == "queued"
        assert (pstate / "outbox.jsonl").exists()
        res5 = do_publish({"op": "drain"}, "devin")
        assert res5["pending"] == 1     # not yet due (30s base delay)

        # ---- /wp — the wp-boards content door ----
        class FakeWP2:
            """Route-aware wp_api fake: slug GETs hit slug_hits, tag
            GETs hit tag_ids, POSTs are recorded."""
            def __init__(self, slug_hits=None, tag_ids=None):
                self.slug_hits = slug_hits or {}
                self.tag_ids = tag_ids or {}
                self.posts = []
                self.gets = []

            def __call__(self, route, data=None, method=None,
                         agent=None):
                if data is None:
                    self.gets.append(route)
                    if "/tags" in route:
                        if "slug=" in route:
                            slug = urllib.parse.unquote(
                                route.split("slug=", 1)[1].split("&")[0])
                            tid = self.tag_ids.get(slug)
                            return ([{"id": tid, "name": slug,
                                      "slug": slug}] if tid else [])
                        return []
                    if "&" not in route:      # /wp/v2/<type>/<id>
                        return {"id": int(route.rsplit("/", 1)[-1])}
                    if "slug=" in route:
                        ptype = route.split("/wp/v2/", 1)[1] \
                            .split("&", 1)[0]
                        slug = urllib.parse.unquote(
                            route.split("slug=", 1)[1].split("&")[0])
                        return self.slug_hits.get(f"{ptype}|{slug}", [])
                    return []
                self.posts.append((route, data))
                if route == "/wp/v2/tags":
                    name = data.get("name", "")
                    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()) \
                        .strip("-")
                    tid = self.tag_ids.setdefault(
                        slug, 1000 + len(self.tag_ids))
                    return {"id": tid, "name": name, "slug": slug}
                return {"id": 42, "link": "https://boards.example/p/42",
                        "status": data.get("status") or "private"}

        # validation
        rejects(lambda: do_wp({}, "ada"), "op must be one of")
        rejects(lambda: do_wp({"op": "get"}, "ada"), "post_type must be")
        rejects(lambda: do_wp({"op": "list", "post_type": "lesson"},
                              "ada"), "post_type must be one of")
        rejects(lambda: do_wp({"op": "create", "post_type": "nest_job",
                               "slug": "x"}, "ada"),
                "post_type must be one of")
        rejects(lambda: do_wp({"op": "upsert", "post_type": "posts"},
                              "ada"), "slug required")
        rejects(lambda: do_wp({"op": "update", "post_type": "posts",
                               "title": "t"}, "ada"), "post id")
        rejects(lambda: do_wp({"op": "create", "post_type": "posts",
                               "slug": "Bad Slug!"}, "ada"),
                "slug must be")
        rejects(lambda: do_wp({"op": "create", "post_type": "posts",
                               "status": "archived"}, "ada"),
                "status must be")
        rejects(lambda: do_wp({"op": "create", "post_type": "posts",
                               "meta": {"Bad Key": "x"}}, "ada"),
                "bad meta key")
        rejects(lambda: do_wp({"op": "get", "post_type": "posts"},
                              "ada"), "get needs id or slug")
        rejects(lambda: do_wp({"op": "tags"}, "ada"), "tags needs")
        rejects(lambda: do_wp({"op": "upload_media", "filename": "x.exe",
                               "content_b64": "eA=="}, "ada"), "ext")
        rejects(lambda: do_wp({"op": "upload_media", "filename": "x.png",
                               "content_b64": "!!!"}, "ada"), "base64")

        # create: paragraphs + private default + person tag ensure
        wpd = FakeWP2()
        globals()["wp_api"] = wpd
        res = do_wp({"op": "create", "post_type": "post",
                     "title": "Hello", "content": "line1\nline2\n\np2",
                     "person": "kk"}, "ada")
        assert res["action"] == "created" and res["id"] == 42
        route, payload = wpd.posts[-1]
        assert route == "/wp/v2/posts"
        assert payload["status"] == "private"
        assert payload["tags"] == [1000]
        assert "<p>line1<br>line2</p>" in payload["content"]
        assert "<p>p2</p>" in payload["content"]
        # tag create went through /wp/v2/tags first (ensure semantics)
        assert wpd.posts[0][0] == "/wp/v2/tags"
        assert wpd.posts[0][1] == {"name": "kk"}

        # upsert: slug hit -> update; miss -> create with private default
        wpd2 = FakeWP2({"trip|trip-x": [{"id": 77, "slug": "trip-x"}]})
        globals()["wp_api"] = wpd2
        res = do_wp({"op": "upsert", "post_type": "trip", "slug": "trip-x",
                     "title": "T", "content_html": "<p>hi</p>",
                     "status": "publish", "parent": 5,
                     "meta": {"domain": "personal"}}, "ada")
        assert res["action"] == "updated" and res["id"] == 77
        route, payload = wpd2.posts[-1]
        assert route == "/wp/v2/trip/77"
        assert payload["status"] == "publish"
        assert payload["parent"] == 5
        assert payload["meta"] == {"domain": "personal"}
        assert payload["content"] == "<p>hi</p>"
        res = do_wp({"op": "upsert", "post_type": "trip", "slug": "trip-y",
                     "title": "T2"}, "ada")
        assert res["action"] == "created"
        route, payload = wpd2.posts[-1]
        assert route == "/wp/v2/trip"
        assert payload["status"] == "private"
        assert payload["slug"] == "trip-y"

        # update: no status passed -> WP keeps current (no demote)
        res = do_wp({"op": "update", "post_type": "posts", "id": 42,
                     "meta": {"note": "x"}}, "ada")
        route, payload = wpd2.posts[-1]
        assert route == "/wp/v2/posts/42"
        assert "status" not in payload
        assert payload["meta"] == {"note": "x"}

        # get by slug + by id; missing slug -> 400
        wpd3 = FakeWP2({"pages|about": [{"id": 9, "slug": "about"}]})
        globals()["wp_api"] = wpd3
        res = do_wp({"op": "get", "post_type": "page", "slug": "about"},
                    "ada")
        assert res["post"]["id"] == 9
        res = do_wp({"op": "get", "post_type": "posts", "id": 42}, "ada")
        assert res["post"]["id"] == 42
        rejects(lambda: do_wp({"op": "get", "post_type": "posts",
                               "slug": "missing"}, "ada"), "no posts")

        # list: person= resolves the tag read-only (no create on reads)
        wpd4 = FakeWP2(tag_ids={"kk": 55})
        globals()["wp_api"] = wpd4
        res = do_wp({"op": "list", "post_type": "posts", "person": "kk",
                     "search": "trip"}, "ada")
        assert res["count"] == 0
        route = wpd4.gets[-1]
        assert "/wp/v2/posts&" in route and "tags=55" in route
        assert "search=trip" in route
        rejects(lambda: do_wp({"op": "list", "post_type": "posts",
                               "person": "ghost"}, "ada"), "no wp tag")
        assert not any(p[0] == "/wp/v2/tags" for p in wpd4.posts)

        # tags op — read-only lookup
        res = do_wp({"op": "tags", "slug": "kk"}, "ada")
        assert res["tags"] == [{"id": 55, "name": "kk", "slug": "kk"}]

        # upload_media — binary seam + alt_text follow-up
        real_wm = wp_api_media
        globals()["wp_api_media"] = lambda fn, data, mime=None: {
            "id": 7, "source_url": "https://x/m/7.png",
            "mime_type": "image/png"}
        try:
            res = do_wp({"op": "upload_media", "filename": "photo.png",
                         "content_b64": base64.b64encode(b"PNG")
                         .decode(), "alt": "a cat"}, "ada")
            assert res["id"] == 7
            assert res["source_url"].endswith("7.png")
            assert any(p[0] == "/wp/v2/media/7" for p in wpd4.posts)
        finally:
            globals()["wp_api_media"] = real_wm

        # commit-outbox quarantine (cards
        # board-api-outbox-corrupt-quarantine +
        # board-api-outbox-sweep-json-error-spam): an unparseable entry
        # quarantines to dead/ on FIRST sight (parse errors are
        # permanent — no point counting to OUTBOX_FAIL_LIMIT) and posts
        # exactly one focus-inbox alert; a fresh (< OUTBOX_SWEEP_S) bad
        # file gets one free pass in case a pre-atomic writer is
        # mid-write; a transient failure still counts to the limit.
        real_ob_dir, real_ob_lim = OUTBOX_DIR, OUTBOX_FAIL_LIMIT
        ob = tmp / "commit-outbox"
        ob.mkdir()
        oid = tmp / "outbox-inbox"
        oid.mkdir()
        os.environ["BOARD_API_COMMIT"] = "0"   # alert write, no worker

        def _age(p: Path, secs: float = 120) -> None:
            t = time.time() - secs
            os.utime(p, (t, t))

        try:
            globals()["OUTBOX_DIR"] = ob
            globals()["OUTBOX_FAIL_LIMIT"] = 3
            globals()["INBOX_DIR"] = oid
            # fresh corrupt file — mid-write guard, no error, no quarantine
            fresh = ob / "freshbad.json"
            fresh.write_bytes(b"")
            _outbox_sweep()
            assert fresh.exists()
            assert "freshbad.json" not in _outbox_fail_counts
            # once it ages past one sweep interval it quarantines at once
            _age(fresh)
            _outbox_sweep()
            assert not fresh.exists()
            dead = ob / "dead" / "freshbad.json"
            assert dead.exists() and dead.read_bytes() == b""
            alerts = list(oid.glob("*.yml"))
            assert len(alerts) == 1
            adoc = yaml.safe_load(alerts[0].read_text())
            assert "freshbad.json" in adoc["focus"]["text"]
            assert "Expecting value" in adoc["focus"]["text"]
            assert "permanently unparseable" in adoc["focus"]["text"]
            # journal stays quiet — further sweeps alert nothing new
            _outbox_sweep()
            assert len(list(oid.glob("*.yml"))) == 1
            # transient (non-parse) failures still count to the limit —
            # valid JSON with an unparseable 'at' raises ValueError each
            # pass until the entry is fixed
            rec = ob / "recovers.json"
            rec.write_text(json.dumps(
                {"path": "x", "at": "not-a-number",
                 "content_b64": ""}))
            _age(rec)
            _outbox_sweep()
            _outbox_sweep()
            assert rec.exists()                # under the limit: retrying
            assert _outbox_fail_counts.get("recovers.json") == 2
            rec.write_text(json.dumps({"path": ""}))   # handled -> success
            _outbox_sweep()
            assert "recovers.json" not in _outbox_fail_counts
            assert not rec.exists()
        finally:
            del os.environ["BOARD_API_COMMIT"]
            globals()["OUTBOX_DIR"] = real_ob_dir
            globals()["OUTBOX_FAIL_LIMIT"] = real_ob_lim
            _outbox_fail_counts.clear()
            _outbox_first_err.clear()
            _outbox_logged_err.clear()
    finally:
        globals()["wp_api"] = real_wp
        globals()["_gemini_thai"] = real_th
        globals()["_mddb_post"] = real_mddb
        globals()["_crn"] = real_crn
        globals()["PUB_TG_URL"] = real_tg_url
        globals()["PUB_STATE_DIR"] = Path(os.environ.get(
            "BOARD_API_PUB_STATE",
            str(Path.home() / ".local/state/board-api-publish")))
        globals()["INBOX_DIR"] = REPO / "docs/ssot/focus-inbox"

    print("selftest ok")


# --- accept-loop resilience ---------------------------------------------
# (card board-api-accept-loop-wedge-auto-restart-7dd2f1)
#
# 2026-11-26 08:56-09:17Z on idc03: the main thread parked inside
# Thread.start() -> _started.wait() (socketserver process_request) and
# never returned — no handler thread could spawn, the listen backlog
# filled, and every door (/cards /comment /lesson /health) 503/504'd
# for ~20min until a manual `systemctl --user restart`. Restart=on-failure
# could not help: the process stayed alive, just deaf.
#
# Two layers:
#   1. BoardAPIHTTPServer.process_request hands Thread.start() to a
#      bounded spawner pool, so a wedged start() parks a worker thread —
#      never serve_forever. Spawn exceptions close just that request; a
#      saturated spawn queue answers 503 inline (fail fast, not timeout).
#   2. A liveness watchdog probes GET /health end-to-end; LIVENESS_FAILS
#      consecutive failures means no door can be served — dead accept
#      loop OR dead spawn path, the probe can't tell them apart and
#      doesn't need to. Recovery dumps stacks, drops a pending alert
#      record, then exits nonzero so systemd Restart=on-failure
#      (RestartSec=10) brings the service back; the post-restart drain
#      posts ONE comms entry per wedge to the alert card.

SPAWN_WORKERS = int(os.environ.get("BOARD_API_SPAWN_WORKERS", "4"))
SPAWN_QUEUE_MAX = int(os.environ.get("BOARD_API_SPAWN_QUEUE_MAX", "256"))
LIVENESS_INTERVAL_S = float(os.environ.get(
    "BOARD_API_LIVENESS_INTERVAL_S", "5"))
LIVENESS_TIMEOUT_S = float(os.environ.get(
    "BOARD_API_LIVENESS_TIMEOUT_S", "6"))
LIVENESS_FAILS = int(os.environ.get("BOARD_API_LIVENESS_FAILS", "3"))
LIVENESS_DISABLED = os.environ.get(
    "BOARD_API_LIVENESS_WATCHDOG", "1") == "0"
WATCHDOG_EXIT_CODE = 42        # nonzero -> systemd Restart=on-failure
WATCHDOG_DIR = Path(os.environ.get(
    "BOARD_API_WATCHDOG_DIR",
    str(Path.home() / ".local/state/board-api-watchdog")))
ALERT_CARD = os.environ.get(
    "BOARD_API_ALERT_CARD", "board-api-watchdog-alerts")


class BoardAPIHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with spawn isolation + a liveness watchdog.

    process_request never calls Thread.start() on the accept thread —
    the stock mixin path runs on a bounded spawner pool instead, so the
    2026-11-26 _started.wait() stall degrades to parked workers, not a
    dead accept loop. The watchdog's end-to-end /health probe covers
    every wedge mode (dead accept, dead spawn, dead handlers) because it
    measures serviceability, not a single internal heartbeat."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._spawn_q = queue.Queue(maxsize=SPAWN_QUEUE_MAX)
        self._liveness_fails = 0
        self._wedge_alerted = False
        self._liveness_stop = False
        self._liveness_started = False
        for i in range(SPAWN_WORKERS):
            threading.Thread(target=self._spawn_worker, daemon=True,
                             name=f"req-spawn-{i}").start()

    # -- spawn isolation -------------------------------------------------

    def process_request(self, request, client_address):
        """Enqueue the spawn — Thread.start() runs on a spawner worker.
        A start() that wedges parks that worker only; serve_forever
        keeps accepting."""
        try:
            self._spawn_q.put_nowait((request, client_address))
        except queue.Full:
            self._spawn_overflow(request)

    def _spawn_worker(self) -> None:
        while True:
            request, client_address = self._spawn_q.get()
            try:
                # the stock mixin path verbatim — Thread creation,
                # _threads bookkeeping and t.daemon stay version-correct;
                # only the blocking start() moves off the accept loop.
                socketserver.ThreadingMixIn.process_request(
                    self, request, client_address)
            except Exception as e:
                sys.stderr.write(
                    f"board-api handler spawn failed "
                    f"({client_address}): {e!r}\n")
                try:
                    self.shutdown_request(request)
                except Exception:
                    pass

    def _spawn_overflow(self, request) -> None:
        """Spawn queue saturated — every worker is parked inside
        Thread.start() (the can't-start-threads wedge). Fail fast with
        503 instead of letting clients hit the listen backlog; the
        liveness watchdog owns recovery."""
        body = json.dumps(
            {"ok": False,
             "error": "board-api handler spawn queue saturated"}).encode()
        try:
            request.sendall(
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: " + str(len(body)).encode()
                + b"\r\nConnection: close\r\n\r\n" + body)
        except OSError:
            pass
        try:
            self.shutdown_request(request)
        except Exception:
            pass

    # -- liveness watchdog -------------------------------------------------

    def serve_forever(self, poll_interval=0.5):
        if not LIVENESS_DISABLED and not self._liveness_started:
            self._liveness_started = True
            self._liveness_stop = False
            threading.Thread(target=self._liveness_loop, daemon=True,
                             name="liveness-watchdog").start()
        return super().serve_forever(poll_interval)

    def shutdown(self):
        self._liveness_stop = True
        return super().shutdown()

    def server_close(self):
        self._liveness_stop = True
        return super().server_close()

    def _liveness_loop(self) -> None:
        """Probe /health end-to-end; LIVENESS_FAILS consecutive failures
        = no door can be served -> recover. A merely-slow accept loop
        still answers the trivial lock-free probe well inside the
        timeout, so this can't false-positive on load alone."""
        while not self._liveness_stop:
            time.sleep(LIVENESS_INTERVAL_S)
            if self._liveness_stop:
                break
            try:
                ok = self._liveness_probe()
            except Exception as e:
                ok = False
                sys.stderr.write(f"board-api liveness probe error: {e}\n")
            if ok:
                self._liveness_fails = 0
                self._wedge_alerted = False
                continue
            self._liveness_fails += 1
            sys.stderr.write(
                f"board-api liveness probe failed "
                f"({self._liveness_fails}/{LIVENESS_FAILS})\n")
            if self._liveness_fails >= LIVENESS_FAILS \
                    and not self._wedge_alerted \
                    and not self._liveness_stop:
                self._wedge_alerted = True
                self._on_liveness_wedge()

    def _liveness_probe(self) -> bool:
        """One real /health round-trip on our own bound address — a
        connect that lands in a dead backlog, or a spawn that never
        produces a handler, both read as down."""
        host, port = self.server_address[:2]
        conn = http.client.HTTPConnection(
            host, port, timeout=LIVENESS_TIMEOUT_S)
        try:
            conn.request("GET", "/health",
                         headers={"Connection": "close"})
            r = conn.getresponse()
            r.read(4096)
            return r.status == 200
        finally:
            conn.close()

    def _on_liveness_wedge(self) -> None:
        """Recovery: stacks to the journal, one pending alert record for
        the post-restart board comms, then a nonzero exit so systemd
        Restart=on-failure (RestartSec=10) brings the service back."""
        sys.stderr.write(
            "board-api ACCEPT-LOOP-WATCHDOG: liveness probe failed "
            f"{LIVENESS_FAILS}x — exiting {WATCHDOG_EXIT_CODE} for "
            "systemd auto-restart\n")
        try:
            faulthandler.dump_traceback()
        except Exception:
            pass
        _watchdog_alert_record(
            f"liveness probe failed {LIVENESS_FAILS} consecutive checks")
        sys.stderr.flush()
        os._exit(WATCHDOG_EXIT_CODE)


def _watchdog_alert_record(reason: str) -> None:
    """Append one wedge record — a wedged board-api cannot post to the
    board itself, so the record waits for the post-restart drain."""
    try:
        WATCHDOG_DIR.mkdir(parents=True, exist_ok=True)
        rec = {"at": now(), "epoch": time.time(),
               "pid": os.getpid(), "reason": reason[:300]}
        with open(WATCHDOG_DIR / "alerts.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
    except Exception as e:
        sys.stderr.write(f"board-api watchdog alert write failed: {e}\n")


def _deliver_watchdog_alert(rec: dict) -> None:
    """One board write per wedge record. Card comms on ALERT_CARD when
    it resolves (req-stamped so a crash between post and drain can't
    double-post), else a focus-inbox entry — the same door
    served-checkout-watchdog alerts through."""
    stamp = (f"watchdog-{int(rec.get('epoch') or 0)}"
             f"-{rec.get('pid') or 0}")
    text = (f"board-api accept-loop watchdog fired: "
            f"{rec.get('reason')} — auto-restart at {rec.get('at')}")
    got = acquire_lock(LOCK, LOCK_WAIT_S)
    if got is None:
        raise RuntimeError("card lock saturated")
    lf, _w = got
    try:
        try:
            p = card_path(ALERT_CARD)
        except ValueError:
            p = None
        if p is not None:
            card = load(p)
            if not dup_comment(card, "chaba", text, stamp):
                comms_add(card, "chaba", text, req=stamp)
                card["updated"] = now()
                save(p, card)
        else:
            do_inbox({"text": text, "label": "board-api watchdog alert",
                      "priority": "high",
                      "tags": ["watchdog", "board-api"]}, "chaba")
    finally:
        lf.close()
    commit_async()
    render_async()


def _drain_watchdog_alerts() -> None:
    """Post pending watchdog alerts at startup — one comms entry per
    wedge, written by the PREVIOUS process because a wedged board-api
    cannot alert itself. Undelivered records stay for the next boot."""
    f = WATCHDOG_DIR / "alerts.jsonl"
    try:
        lines = [l for l in f.read_text().splitlines() if l.strip()]
    except OSError:
        return
    if not lines:
        return
    remaining = []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            rec = {"at": "", "reason": line[:200]}
        try:
            _deliver_watchdog_alert(rec)
        except Exception as e:
            sys.stderr.write(
                f"board-api watchdog alert delivery failed: {e}\n")
            remaining.append(line)
    try:
        if remaining:
            tmp = f.with_suffix(".tmp")
            tmp.write_text("\n".join(remaining) + "\n")
            tmp.replace(f)
        else:
            f.unlink()
    except OSError as e:
        sys.stderr.write(f"board-api watchdog alert drain failed: {e}\n")


USAGE = """\
board-api.py — unified kanban mutation door: card
actions/respond/comment -> card YAML + render; /lesson /job -> WP
lesson/nest_job CPTs; /wp -> wp-boards posts/pages/CPTs; /report ->
ada-cms-pages; /inbox -> focus-inbox.
Binds 127.0.0.1:{port} (BOARD_API_PORT overrides).

Usage:
  board-api.py                 serve the API (foreground)
  board-api.py --selftest      run the smoke test and exit
  board-api.py -h | --help     print this and exit 0
  board-api.py --version       print the version and exit 0

Any other argument exits nonzero WITHOUT binding — a stray flag must
never spawn a shadow listener on the board port (OPS-2054: a
`board-api.py --help` once fell through to serve_forever and bound
:8787 serving a stale checkout's cards).
"""

VERSION = "2026-12-22"


def main() -> int:
    """argv handling + serve. The bind runs BEFORE any side effect
    (sentinel write, watchdog threads, alert drain) so a refused or
    flag-only invocation stays completely inert."""
    argv = sys.argv[1:]
    if "--selftest" in argv:
        _selftest()
        return 0
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(USAGE.format(port=PORT))
        return 0
    if "-V" in argv or "--version" in argv:
        sys.stdout.write(f"board-api {VERSION}\n")
        return 0
    if argv:
        sys.stderr.write(
            "board-api: refusing to start — unknown argument(s): "
            f"{' '.join(argv)}\n\n{USAGE.format(port=PORT)}")
        return 2
    try:
        srv = BoardAPIHTTPServer(("127.0.0.1", PORT), H)
    except OSError as e:
        sys.stderr.write(
            f"board-api: cannot bind 127.0.0.1:{PORT}: {e} — the port "
            "is already owned by another listener; refusing to start a "
            "shadow board-api. Stop it or set BOARD_API_PORT.\n")
        return 1
    CARD_DIR.mkdir(parents=True, exist_ok=True)
    # Declare which checkout /tmp/board-api.lock protects — git-safe-pull
    # on a different checkout reads this and skips the shared lock rather
    # than stalling every write across its whole pull phase.
    try:
        LOCK_REPO_SENTINEL.write_text(str(REPO.resolve()) + "\n")
    except OSError:
        pass
    threading.Thread(target=_lock_watchdog_loop, daemon=True,
                     name="lock-watchdog").start()
    # post any accept-loop watchdog alerts the previous (wedged) process
    # could not deliver itself — one comms entry per wedge
    _drain_watchdog_alerts()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
