#!/usr/bin/env node
// colab-lane-arbitrate.mjs — single timer-driven decision point for the
// Colab T4 lane (OPS-3166). One free-T4 session means the batch queue
// (job-console) and the serve worker (ollama+colabtun -> LiteLLM) cannot
// hold the GPU at once — this script picks which lane gets the session
// each tick:
//
//   batch demand  -> colab-t4-connect.mjs   (job-console revive + autoqueue)
//   no demand     -> colab-serve-connect.mjs (serve revive = idle-fill LLM)
//
// Decision order:
//   1. fresh managed GPU runtime registered (job-console cell-1 heartbeat
//      <5min)  -> batch already owns the session; defer to
//      colab-t4-connect's already-fresh path (drops the armed auto-queue
//      request so warm-VM packs keep draining) and exit.
//   2. batch demand pending -> if the serve lane is live, PREEMPT it
//      (disconnect the serve notebook's runtime — chains fall through,
//      zero regression by design), then run the batch connect.
//   3. no demand -> if serve is live, exit (capacity in use); else run
//      the serve connect (idle-fill: a free LLM endpoint beats a hot
//      idle GPU).
//
// Batch demand sources:
//   - queue/demand/<pack>.json markers (written by mcp-colab
//     colab_pack_submit; satisfied entries are garbage-collected once
//     the pack's done marker exists)
//   - un-acked start_queue requests in queue/control/requests/
//     (request file without a matching control/acks/<id>.json)
//
// Exit code = the chosen lane script's exit code, so the systemd unit's
// Restart=on-failure keeps the same retry semantics as before.
//
// Env: CDP_URL, STATE_FILE (default /tmp/colab-lane-arbitrate.jsonl),
// BATCH_SCRIPT / SERVE_SCRIPT (default siblings), NEST_REMOTE
// (default gdrive:ada-nest), SERVE_TAGS (default the :11448 probe),
// COLAB_ARBITRATE_PREEMPT=0 disables serve preemption.

import { appendFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const CDP_URL = process.env.CDP_URL || 'http://127.0.0.1:9228';
const STATE_FILE = process.env.STATE_FILE || '/tmp/colab-lane-arbitrate.jsonl';
const BATCH_SCRIPT = process.env.BATCH_SCRIPT || join(HERE, 'colab-t4-connect.mjs');
const SERVE_SCRIPT = process.env.SERVE_SCRIPT || join(HERE, 'colab-serve-connect.mjs');
const SERVE_NOTEBOOK_URL = process.env.SERVE_NOTEBOOK_URL ||
  'https://colab.research.google.com/drive/12KkgeoTHTJMM-mU0JuUlIyQj-K6gzf-m';
const NEST_REMOTE = process.env.NEST_REMOTE || 'gdrive:ada-nest';
const SERVE_TAGS = process.env.SERVE_TAGS || 'http://100.102.134.91:11448/api/tags';
const PREEMPT = process.env.COLAB_ARBITRATE_PREEMPT !== '0';
const RCLONE_CANDIDATES = [process.env.RCLONE, 'rclone',
  join(homedir(), '.local/bin/rclone')].filter(Boolean);
let RCLONE = RCLONE_CANDIDATES[0];

const sleep = (ms) => new Promise(r => setTimeout(r, ms));
function log(event, data = {}) {
  const rec = { ts: new Date().toISOString(), event, ...data };
  appendFileSync(STATE_FILE, JSON.stringify(rec) + '\n');
  console.log(rec.ts, event, JSON.stringify(data));
}
function rclone(args, { input } = {}) {
  for (const bin of RCLONE_CANDIDATES) {
    try {
      const out = execFileSync(bin, args, {
        encoding: 'utf8', timeout: 120000,
        input, stdio: input !== undefined ? ['pipe', 'pipe', 'pipe'] : ['ignore', 'pipe', 'pipe'],
      });
      return out;
    } catch (e) {
      if (bin === RCLONE_CANDIDATES[RCLONE_CANDIDATES.length - 1]) return null;
    }
  }
  return null;
}

// Executed-artifact sync (2026-12-25): the Colab VM runs queue/*.py
// straight off the Drive mount — the repo is source of truth but nothing
// pushed changes fleet-side (runner.py ran a Dec-07 copy missing the
// entire quota ledger; runtime_registry/gap-runner were weeks stale).
// Each tick, md5-compare local vs Drive and copyto on drift. Python
// loads the file once at start, so overwriting mid-run is safe.
const QUEUE_SCRIPT_SYNC = [
  ['queue-runner.py', 'queue/runner.py'],
  ['runtime_registry.py', 'queue/runtime_registry.py'],
  ['gap-runner.py', 'queue/gap-runner.py'],
];
function syncQueueScripts() {
  for (const [local, remote] of QUEUE_SCRIPT_SYNC) {
    const lp = join(HERE, local);
    let localMd5;
    try {
      localMd5 = execFileSync('md5sum', [lp], { encoding: 'utf8' }).split(' ')[0];
    } catch { continue; }
    const rout = rclone(['md5sum', `${NEST_REMOTE}/${remote}`]);
    const remoteMd5 = rout && rout.trim().split(/\s+/)[0];
    if (remoteMd5 === localMd5) continue;
    rclone(['copyto', lp, `${NEST_REMOTE}/${remote}`]);
    log('queue-script-sync', {
      file: remote,
      local: localMd5.slice(0, 8),
      remote: remoteMd5 ? remoteMd5.slice(0, 8) : 'none',
    });
  }
}

// Fresh managed GPU runtime = job-console cell-1 heartbeat <5min.
// Same gates as colab-t4-connect freshBootId / mcp-colab colab_queue_start.
function freshBootId() {
  const out = rclone(['lsl', `${NEST_REMOTE}/queue/runtime-sessions/`]);
  if (!out) return null;
  const rows = out.split('\n')
    .map(l => l.trim().match(/^(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})\S*\s+(\S+\.json)$/))
    .filter(Boolean)
    .map(m => ({ name: m[4], mt: Date.parse(`${m[2]}T${m[3]}Z`), boot: m[4].replace(/\.json$/, '') }))
    .filter(r => r.mt)
    .sort((a, b) => b.mt - a.mt);
  for (const row of rows.slice(0, 3)) {
    if (Date.now() - row.mt > 300000) break;
    const raw = rclone(['cat', `${NEST_REMOTE}/queue/runtime-sessions/${row.name}`]);
    if (!raw) continue;
    try {
      const rec = JSON.parse(raw);
      const ts = parseFloat(rec.ts || rec.last_seen || 0) * 1000;
      if (!ts || Date.now() - ts > 300000) continue;
      if (rec.kind !== 'managed-notebook' || rec.drive_mounted !== true) continue;
      if (!(parseFloat(rec.gpu_gb || rec.gpu || 0) > 0)) continue;
      return row.boot;
    } catch (_) { /* next */ }
  }
  return null;
}

async function serveAlive() {
  try {
    const r = await fetch(SERVE_TAGS, { signal: AbortSignal.timeout(8000) });
    if (!r.ok) return false;
    const d = await r.json();
    return (d.models || []).length > 0;
  } catch (_) { return false; }
}

// Drive-side serve record (OPS-3181): colab-serve-heartbeat.sh writes
// queue/runtime-sessions/serve-<host>.json every 60s while the tunnel
// lives. Fresh + alive = serve owns the session even when the idc03
// HTTP probe flaps; fresh + !alive = tunnel just died but the kernel
// may still hold the GPU (still preempt before batch).
const SERVE_RECORD_FRESH_MS = 10 * 60 * 1000;
function serveRecord() {
  const lsl = rclone(['lsl', `${NEST_REMOTE}/queue/runtime-sessions/`]) || '';
  let best = null;
  for (const line of lsl.split('\n')) {
    const m = line.trim().match(/^\d+\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})\S*\s+(serve-.+\.json)$/);
    if (!m) continue;
    const mt = Date.parse(`${m[1]}T${m[2]}Z`);
    if (mt && (!best || mt > best.mt)) best = { name: m[3], mt };
  }
  if (!best) return null;
  const raw = rclone(['cat', `${NEST_REMOTE}/queue/runtime-sessions/${best.name}`]);
  if (!raw) return null;
  try {
    const rec = JSON.parse(raw);
    return { fresh: Date.now() - best.mt < SERVE_RECORD_FRESH_MS,
             alive: rec.alive !== false };
  } catch (_) { return null; }
}

async function serveSignal() {
  const http = await serveAlive();
  const rec = serveRecord();
  return {
    http,
    fresh: !!(rec && rec.fresh),
    alive: rec ? rec.alive : null,
  };
}

// Demand = demand/<pack>.json whose pack has no done marker, plus any
// start_queue request with no ack. Satisfied demand markers are deleted.
// Stale demand expires: markers >72h and requests >24h are ignored — a
// permanently-gated pack (e.g. requires an authorization marker that never
// lands) must not starve the serve idle-fill lane forever.
const DEMAND_TTL_MS = 72 * 3600 * 1000;
const REQUEST_TTL_MS = 24 * 3600 * 1000;

function lslRows(path) {
  const out = rclone(['lsl', path]);
  if (!out) return [];
  return out.split('\n')
    .map(l => l.trim().match(/^(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})\S*\s+(\S+)$/))
    .filter(Boolean)
    .map(m => ({ size: +m[1], mt: Date.parse(`${m[2]}T${m[3]}Z`), name: m[4] }))
    .filter(r => r.mt);
}

// Requires-gate (2026-12-25): demand counted any fresh pack dir — a
// pack gated on unmet `requires:` preempted serve for up to 72h while
// being permanently unrunnable (the runner skips it, the arbiter can't
// see that). Evaluate pack.yml requires: against done markers; an
// unreadable pack.yml fails OPEN (still counts as demand) so a transient
// rclone miss can't hide real work. `needs:` caps describe the runtime,
// not the pack — not evaluable host-side; the runner owns those.
// Gated packs stay eligible: markers persist and packscan re-evaluates
// every tick, so demand appears the moment deps complete.
const LAST_GATED = [];
function packRequires(name) {
  const yml = rclone(['cat', `${NEST_REMOTE}/packs/${name}/pack.yml`]);
  if (!yml) return null;
  const reqs = [];
  let inReq = false;
  for (const line of yml.split('\n')) {
    if (/^requires\s*:/.test(line)) {
      const inline = line.replace(/^requires\s*:\s*/, '').trim();
      if (inline.startsWith('[')) {
        for (const m of inline.matchAll(/['"]?([A-Za-z0-9_.-]+)['"]?/g)) reqs.push(m[1]);
      } else if (inline && inline !== '|' && inline !== '>') {
        reqs.push(inline.replace(/^['"]|['"],?$/g, ''));
      }
      inReq = true;
      continue;
    }
    if (!inReq) continue;
    const item = line.match(/^\s+-\s+(.+)$/);
    if (item) {
      reqs.push(item[1].trim().replace(/^['"]|['"]$/g, '').split(/\s+#/)[0]);
      continue;
    }
    if (/^\S/.test(line) && line.trim()) break;
  }
  return reqs.filter(Boolean);
}
function requiresMet(name) {
  const reqs = packRequires(name);
  if (reqs === null) return true;
  for (const req of reqs) {
    const done = rclone(['lsf', `${NEST_REMOTE}/packs/${req}/done`, '--files-only']);
    if (!(done && done.includes('done'))) return false;
  }
  return true;
}

function batchDemand() {
  const reasons = [];
  const now = Date.now();
  for (const row of lslRows(`${NEST_REMOTE}/queue/demand/`)) {
    if (!row.name.endsWith('.json')) continue;
    if (now - row.mt > DEMAND_TTL_MS) {
      rclone(['deletefile', `${NEST_REMOTE}/queue/demand/${row.name}`]);
      continue;
    }
    const pack = row.name.replace(/\.json$/, '');
    const done = rclone(['lsf', `${NEST_REMOTE}/packs/${pack}/done`, '--files-only']);
    if (done && done.includes('done')) {
      rclone(['deletefile', `${NEST_REMOTE}/queue/demand/${row.name}`]);
      continue;
    }
    if (!requiresMet(pack)) { LAST_GATED.push(`demand:${pack}`); continue; }
    reasons.push(`demand:${pack}`);
  }
  const acked = new Set(
    (rclone(['lsf', `${NEST_REMOTE}/queue/control/acks/`, '--files-only']) || '')
      .split('\n').map(s => s.trim()).filter(Boolean));
  for (const row of lslRows(`${NEST_REMOTE}/queue/control/requests/`)) {
    if (!row.name.endsWith('.json') || acked.has(row.name)) continue;
    if (now - row.mt > REQUEST_TTL_MS) continue; // stale request, dead boot
    reasons.push(`request:${row.name.replace(/\.json$/, '').slice(0, 12)}`);
  }
  return reasons;
}

// Pack-scan demand (OPS-3181 item 6): demand markers only cover packs
// submitted via colab_pack_submit — a pack dropped by raw rclone or
// another tool would sit unnoticed while serve holds the session. Scan
// packs/ for dirs touched <72h with inputs but no done marker. Dir mtime
// refreshes on result writes, so a finished pack drops out as soon as
// its done marker lands; a permanently-gated pack expires with the TTL.
const PACK_SCAN_TTL_MS = 72 * 3600 * 1000;
function packDemand() {
  const reasons = [];
  const out = rclone(['lsd', `${NEST_REMOTE}/packs/`]);
  if (!out) return reasons;
  const now = Date.now();
  for (const line of out.split('\n')) {
    const m = line.trim().match(/^-?\d+\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})\s+-?\d+\s+(.+)$/);
    if (!m) continue;
    const name = m[3].replace(/\/+$/, '');
    const mt = Date.parse(`${m[1]}T${m[2]}Z`);
    if (!mt || now - mt > PACK_SCAN_TTL_MS) continue;
    const done = rclone(['lsf', `${NEST_REMOTE}/packs/${name}/done`, '--files-only']);
    if (done && done.includes('done')) continue;
    const inputs = rclone(['lsf', `${NEST_REMOTE}/packs/${name}/inputs`, '--files-only']);
    if (!inputs || !inputs.trim()) continue;
    if (!requiresMet(name)) { LAST_GATED.push(`packscan:${name}`); continue; }
    reasons.push(`packscan:${name}`);
  }
  return reasons;
}

// Auth-expired backoff (OPS-3181 item 3): a lane script that hits a
// Google sign-in redirect writes lane-health/<lane>.json with
// result=auth-expired and exits 4. While that record is fresh the whole
// lane is dark until a human re-signs-in — don't burn CDP cycles retrying.
const AUTH_BACKOFF_MS = 30 * 60 * 1000;
function authBackoff() {
  for (const lane of ['batch', 'serve']) {
    const raw = rclone(['cat', `${NEST_REMOTE}/queue/lane-health/${lane}.json`]);
    if (!raw) continue;
    try {
      const rec = JSON.parse(raw);
      if (rec.result === 'auth-expired' &&
          Date.now() - Date.parse(rec.ts) < AUTH_BACKOFF_MS) {
        log('backoff', { lane, reason: 'auth-expired', ts: rec.ts });
        return true;
      }
    } catch (_) { /* next lane */ }
  }
  return false;
}

// --- serve preemption -----------------------------------------------------
// Open the serve notebook in the CDP Chrome and disconnect its runtime so
// the GPU backend frees for the batch lane. LiteLLM chains fall through
// while the leg is down — by design, zero regression.
const require = createRequire(import.meta.url);
function playwrightChromium() {
  const candidates = [
    process.env.PLAYWRIGHT_CORE,
    join(homedir(), '.local/playlive/node_modules/playwright-core'),
    join(homedir(), '.local/playlive'),
  ].filter(Boolean);
  for (const c of candidates) {
    try {
      return require(c.includes('playwright-core') ? c : join(c, 'playwright-core')).chromium;
    } catch (_) { /* next */ }
  }
  return null;
}

async function preemptServe() {
  const chromium = playwrightChromium();
  if (!chromium) {
    log('preempt', { status: 'error', error: 'playwright-core not found' });
    return false;
  }
  let browser;
  try {
    browser = await chromium.connectOverCDP(CDP_URL);
  } catch (e) {
    log('preempt', { status: 'error', error: String(e).slice(0, 200) });
    return false;
  }
  try {
    const ctx = browser.contexts()[0];
    let page = ctx.pages().find(p => p.url().startsWith(SERVE_NOTEBOOK_URL.slice(0, 60)));
    if (!page) {
      page = await ctx.newPage();
      await page.goto(SERVE_NOTEBOOK_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
      await sleep(12000);
    }
    if (/accounts\.google\.com/.test(page.url())) {
      log('preempt', { status: 'auth-expired' });
      return false;
    }
    const k = await page.evaluate(() =>
      String(window.colab?.global?.notebook?.kernel?.state || 'none')).catch(() => 'none');
    if (!/connected|idle|busy/.test(k)) {
      log('preempt', { status: 'skip', kernel: k });
      return true; // nothing connected — backend already free-ish
    }
    await page.keyboard.press('Escape'); await sleep(400);
    await page.locator('div.goog-menu-button[role="button"]', { hasText: 'รันไทม์' })
      .first().click({ timeout: 8000 }).catch(() => {});
    await sleep(1200);
    const item = page.locator('.goog-menuitem:visible',
      { hasText: 'ยกเลิกการเชื่อมต่อและลบรันไทม์' }).first();
    if (!(await item.count())) { log('preempt', { status: 'menu-miss' }); return false; }
    await item.click({ timeout: 5000 }).catch(() => {});
    await sleep(2000);
    const dlg = page.locator('md-dialog[open]').first();
    if (await dlg.count()) {
      await dlg.getByText('ใช่', { exact: true }).first().click().catch(() => {});
      await sleep(3000);
    }
    log('preempt', { status: 'disconnect-sent' });
    // wait for the tunnel to die (ollama+ssh teardown ~30-90s)
    const deadline = Date.now() + 180000;
    while (Date.now() < deadline) {
      await sleep(15000);
      if (!(await serveAlive())) { log('preempt', { status: 'serve-down' }); return true; }
    }
    log('preempt', { status: 'still-alive' });
    return false;
  } finally {
    await browser.close().catch(() => {});
  }
}

const LANE_STATE = {
  batch: process.env.BATCH_STATE_FILE || join(homedir(), '.local/state/colab-t4-connect.jsonl'),
  serve: process.env.SERVE_STATE_FILE || join(homedir(), '.local/state/colab-serve-connect.jsonl'),
};

function runLane(script, lane) {
  log('lane', { lane, script: script.split('/').pop() });
  try {
    execFileSync(process.execPath, [script], {
      stdio: 'inherit',
      env: { ...process.env, STATE_FILE: LANE_STATE[lane] || process.env.STATE_FILE },
      timeout: 6 * 3600 * 1000,
    });
    return 0;
  } catch (e) {
    return typeof e.status === 'number' ? e.status : 3;
  }
}

async function main() {
  log('start', { cdp: CDP_URL });

  syncQueueScripts();
  if (authBackoff()) process.exit(0);

  const fresh = freshBootId();
  if (fresh) {
    log('decision', { lane: 'batch', reason: `fresh-runtime:${fresh.slice(0, 8)}` });
    process.exit(runLane(BATCH_SCRIPT, 'batch'));
  }

  const demand = [...batchDemand(), ...packDemand()];
  const sig = await serveSignal();
  // serving = tunnel verifiably live (HTTP or fresh Drive record).
  // serveRecent = heartbeat seen recently — covers the dead-tunnel/live-
  // kernel window where the VM still holds the GPU.
  const serving = sig.http || (sig.fresh && sig.alive === true);
  const serveRecent = !!sig.fresh;
  log('state', { serving, serveRecent, http: sig.http, demand, gated: LAST_GATED });

  if (demand.length) {
    if ((serving || serveRecent) && PREEMPT) {
      log('decision', { lane: 'preempt->batch', reason: demand.join(',') });
      const ok = await preemptServe();
      if (!ok) { log('decision', { lane: 'wait', reason: 'preempt-failed' }); process.exit(0); }
      await sleep(15000);
    } else {
      log('decision', { lane: 'batch', reason: demand.join(',') });
    }
    process.exit(runLane(BATCH_SCRIPT, 'batch'));
  }

  if (serving) {
    log('decision', { lane: 'none', reason: 'serve-live-no-demand' });
    process.exit(0);
  }
  // Not verifiably serving. serve-connect's own fast paths handle the
  // degraded cases cheaply (fresh+alive record -> exit; fresh+dead ->
  // disconnect+reprovision repair).
  log('decision', { lane: 'serve', reason: 'idle-fill' });
  process.exit(runLane(SERVE_SCRIPT, 'serve'));
}

main().catch(e => { log('FATAL', { error: String(e).slice(0, 300) }); process.exit(3); });
