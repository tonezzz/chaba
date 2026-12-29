#!/usr/bin/env node
// colab-serve-connect.mjs — hands-off revive for the colab-serve lane.
//
// Drives the serve-worker notebook (eval-colab-qwen3-serve-worker.ipynb on
// Drive — ollama qwen3:8b + colabtun reverse-SSH to idc03:11434, surfaced
// through upstream-fwd-11448 -> LiteLLM colab-qwen3/colab-gemma3 legs)
// through the whole revive sequence:
//
//   1. open the notebook (or reuse the existing tab)
//   2. click Connect (hosted T4 — same dropdown path as colab-t4-connect)
//   3. survive no-GPU-backend dialogs, retry through capacity droughts
//   4. once kernel connected: run EVERY code cell in order via the
//      notebook JS API (manualExecute), awaiting each non-final cell;
//      the last cell is the infinite keep-alive — fire and verify
//   5. verify fleet-side: http://100.102.134.91:11448/api/tags lists a
//      served model (qwen3:8b) — the same probe colab_tunnel_check uses
//
// GPU guard: after connect, cell 1's nvidia-smi output must name a real
// GPU; a CPU fallback disconnects and retries like the batch lane.
//
// Exit 0 = tunnel live with a model on :11448. Exit 2 = gave up after
// MAX_ATTEMPTS. Exit 3 = connected but cells/verify failed.
// State transitions append to STATE_FILE as JSONL.
//
// Env: same names as colab-t4-connect.mjs (CDP_URL, STATE_FILE,
// MAX_ATTEMPTS, RETRY_S, ALLOC_POLL_S, ALLOC_MAX_S, COLAB_GPU_TYPE,
// NOTEBOOK_URL override) plus:
//   SERVE_NOTEBOOK_URL  default the eval-colab-qwen3-serve-worker Drive URL
//   SERVE_CELL_TIMEOUT_S default 900 per cell (ollama install/pull is slow)
//   SERVE_VERIFY_S      default 1800 total verify window on :11448
//   SERVE_TUNNEL_TAGS   default http://100.102.134.91:11448/api/tags
//
// Requires node + playwright-core (playlive install) — same as
// colab-t4-connect.mjs. Run on the host owning the CDP Chrome.

import { createRequire } from 'node:module';
import { homedir, hostname } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
const require = createRequire(import.meta.url);
const candidates = [
  process.env.PLAYWRIGHT_CORE,
  join(homedir(), '.local/playlive/node_modules/playwright-core'),
  join(homedir(), '.local/playlive'),
].filter(Boolean);
let chromium;
for (const c of candidates) {
  try {
    ({ chromium } = require(c.includes('playwright-core') ? c : join(c, 'playwright-core')));
    break;
  } catch (_) { /* next */ }
}
if (!chromium) {
  try { ({ chromium } = await import('playwright-core')); }
  catch (e) { console.error('playwright-core not found:', e.message); process.exit(3); }
}
import { appendFileSync, writeFileSync } from 'node:fs';

const CDP_URL = process.env.CDP_URL || 'http://127.0.0.1:9228';
const NOTEBOOK_URL = process.env.SERVE_NOTEBOOK_URL || process.env.NOTEBOOK_URL ||
  'https://colab.research.google.com/drive/12KkgeoTHTJMM-mU0JuUlIyQj-K6gzf-m';
const STATE_FILE = process.env.STATE_FILE || '/tmp/colab-serve-connect.jsonl';
const MAX_ATTEMPTS = parseInt(process.env.MAX_ATTEMPTS || '40', 10);
const RETRY_S = parseInt(process.env.RETRY_S || '450', 10);
const ALLOC_POLL_S = parseInt(process.env.ALLOC_POLL_S || '20', 10);
const ALLOC_MAX_S = parseInt(process.env.ALLOC_MAX_S || '1800', 10);
const CELL_TIMEOUT_S = parseInt(process.env.SERVE_CELL_TIMEOUT_S || '900', 10);
const VERIFY_S = parseInt(process.env.SERVE_VERIFY_S || '1800', 10);
const TUNNEL_TAGS = process.env.SERVE_TUNNEL_TAGS || 'http://100.102.134.91:11448/api/tags';
const NEST_REMOTE = process.env.NEST_REMOTE || 'gdrive:ada-nest';
const SERVE_FRESH_MS = parseInt(process.env.SERVE_FRESH_MS || '600000', 10);
const HB_SCRIPT = join(dirname(fileURLToPath(import.meta.url)), 'colab-serve-heartbeat.sh');
const RCLONE_CANDIDATES = [process.env.RCLONE, 'rclone',
  join(homedir(), '.local/bin/rclone')].filter(Boolean);
let RCLONE = RCLONE_CANDIDATES[0];
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

function rclone(args, { input } = {}) {
  for (const bin of RCLONE_CANDIDATES) {
    try {
      return execFileSync(bin, args, {
        encoding: 'utf8', timeout: 120000,
        input, stdio: input !== undefined ? ['pipe', 'pipe', 'pipe'] : ['ignore', 'pipe', 'pipe'],
      });
    } catch (e) {
      if (bin === RCLONE_CANDIDATES[RCLONE_CANDIDATES.length - 1]) return null;
    }
  }
  return null;
}

function log(event, data = {}) {
  const rec = { ts: new Date().toISOString(), event, ...data };
  appendFileSync(STATE_FILE, JSON.stringify(rec) + '\n');
  console.log(rec.ts, event, JSON.stringify(data));
}

async function pageState(page) {
  return page.evaluate(() => {
    let kernel = 'none';
    try { kernel = String(window.colab?.global?.notebook?.kernel?.state || 'none'); }
    catch (e) { kernel = 'err'; }
    const cb = document.querySelector('colab-connect-button');
    const btn = cb?.shadowRoot
      ? cb.shadowRoot.textContent.replace(/\s+/g, ' ').trim().slice(0, 80) : '';
    const dlg = document.querySelector('md-dialog[open]');
    return {
      kernel, btn,
      dialog: dlg ? (dlg.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 200) : '',
      url: location.href.slice(0, 90),
      login: location.href.startsWith('https://accounts.google.com/'),
    };
  }).catch(e => ({ kernel: 'eval-err', btn: '', dialog: '', url: '', login: false, err: String(e).slice(0, 80) }));
}

async function findColabPage(ctx) {
  // Reuse only a tab already on THIS notebook — any other colab page may
  // belong to the batch lane (or a human); navigating it away would
  // hijack that lane's runtime. Open a fresh tab instead.
  const want = NOTEBOOK_URL.slice(0, 60);
  let page = ctx.pages().find(p => p.url().startsWith(want));
  if (page) return page;
  page = await ctx.newPage();
  await page.goto(NOTEBOOK_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await sleep(12000);
  return page;
}

async function clickConnect(page) {
  const dd = page.getByLabel('ตัวเลือกการเชื่อมต่อเพิ่มเติม').first();
  try {
    await dd.click({ timeout: 6000 });
    await sleep(1200);
    const opt = await page.evaluate(() => {
      const el = Array.from(document.querySelectorAll(
        '.goog-menuitem, [role="menuitem"], md-menu-item'))
        .find(e => e.offsetParent !== null &&
          (e.innerText || '').includes('เชื่อมต่อรันไทม์ที่โฮสต์'));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
    });
    if (opt) { await page.mouse.click(opt.x, opt.y); return 'dropdown-t4'; }
  } catch (_) { /* fall through */ }
  await page.keyboard.press('Escape');
  await sleep(400);
  await page.locator('colab-connect-button').click({ timeout: 8000 });
  return 'connect-button';
}

async function dismissDialog(page, text) {
  const dlg = page.locator('md-dialog[open]').first();
  if (!(await dlg.count())) return null;
  const body = (await dlg.innerText().catch(() => '')).replace(/\s+/g, ' ');
  if (/ไม่มีแบ็กเอนด์ที่มี GPU|no GPU backend/i.test(body)) {
    await dlg.getByText('ยกเลิก', { exact: true }).first().click().catch(() => {});
    return 'no-gpu-backend';
  }
  const cancel = dlg.getByText('ยกเลิก', { exact: true }).first();
  if (await cancel.count()) { await cancel.click().catch(() => {}); return 'cancelled:' + body.slice(0, 60); }
  await page.keyboard.press('Escape');
  return 'escaped:' + body.slice(0, 60);
}

// Colab's Drive-access prompt blocks drive.mount() inside the keypair cell —
// it re-asks ONCE PER RUNTIME (verified 2026-12-28: consent granted on one
// runtime does not carry to the next), so every fresh serve runtime needs
// this click or the notebook falls back to an ephemeral ssh key that idc03
// rejects. Ported from colab-t4-connect.mjs clickDriveAuth — same dialog,
// same OAuth popup. Never touches GPU/alloc dialogs.
async function clickDriveAuth(page) {
  const btn = page.getByText(/เชื่อมต่อ Google ไดรฟ์|Connect Google Drive/i).first();
  if (await btn.count().catch(() => 0) && await btn.isVisible().catch(() => false)) {
    await btn.click({ timeout: 3000 }).catch(() => {});
    return 'drive-auth:connect-google-drive';
  }
  const dlgs = page.locator('md-dialog[open], [role="dialog"], .goog-modalpopup, [class*="dialog"], [class*="popup"]');
  const n = await dlgs.count().catch(() => 0);
  for (let i = 0; i < n; i++) {
    const d = dlgs.nth(i);
    const txt = ((await d.innerText().catch(() => '')) || '').replace(/\s+/g, ' ');
    if (!/drive|mount|access|permission|ไดรฟ์|드라이브|액세스|권한|허용|동의/i.test(txt)) continue;
    const btns = d.locator('button, [role="button"], md-button, md-filled-button, .goog-flat-button, .goog-button');
    const bn = await btns.count().catch(() => 0);
    let target = null;
    for (let j = 0; j < bn; j++) {
      const t = ((await btns.nth(j).innerText().catch(() => '')) || '').trim();
      if (/cancel|close|deny|no thanks|later|ไม่เป็นไร|ยกเลิก/i.test(t)) continue;
      if (/connect|mount|allow|authorize|confirm|ok|select|continue|เชื่อมต่อ|อนุญาต|ยืนยัน|마운트|동의|계속|확인/i.test(t)) { target = btns.nth(j); break; }
    }
    if (!target && bn > 0) target = btns.nth(bn - 1);
    if (target) {
      await target.click({ timeout: 3000 }).catch(() => {});
      return 'drive-auth:' + txt.slice(0, 80);
    }
  }
  // OAuth consent may open as a separate accounts.google.com popup.
  for (const p of page.context().pages()) {
    if (p === page || !/accounts\.google\.com/.test(p.url())) continue;
    const body = ((await p.evaluate(() => document.body?.innerText || '').catch(() => '')) || '')
      .replace(/\s+/g, ' ');
    if (!/drive|colab|access|permission|ไดรฟ์|드라이브|액세스|권한/i.test(body)) continue;
    const btn = p.locator('button, [role="button"], input[type="submit"]')
      .filter({ hasText: /allow|continue|confirm|accept|อนุญาต|계속|확인|동의/i }).first();
    if (await btn.count().catch(() => 0)) {
      await btn.click({ timeout: 3000 }).catch(() => {});
      return 'oauth-consent:' + body.slice(0, 80);
    }
  }
  return null;
}

// Mirror consent clicks to Drive (queue/oauth-consent/<ms>.json) so fleet can
// count re-prompts — same ledger the batch lane writes.
let _lastOauth = { detail: '', at: 0 };
function oauthEvent(detail) {
  try {
    const now = Date.now();
    if (_lastOauth.detail === detail && now - _lastOauth.at < 600000) return;
    _lastOauth = { detail, at: now };
    const rec = JSON.stringify({
      ts: new Date(now).toISOString(), lane: 'serve',
      kind: /oauth-consent/.test(detail) ? 'oauth-popup' : 'drive-auth-dialog',
      detail: String(detail).slice(0, 200),
    }) + '\n';
    rclone(['rcat', `${NEST_REMOTE}/queue/oauth-consent/${now}.json`], { input: rec });
  } catch (_) { /* observability must never break the connect loop */ }
}

// Serve notebook: cell 1 prints nvidia-smi — a CPU runtime shows no driver
// output. cellContentsDiv.innerText includes rendered OUTPUT (same field
// the batch lane greps for PREFLIGHT-OK), so look for driver-table markers,
// not the word "GPU" (plain nvidia-smi has no such column header).
async function gpuPresent(page) {
  return page.evaluate(() => {
    const cells = window.colab?.global?.notebook?.cells || [];
    for (const c of cells) {
      const t = c.cellContentsDiv?.innerText || '';
      // driver table present AND not the NVML init failure = real GPU
      if (/NVIDIA-SMI|Tesla T4|H100|A100|RTX ?\d/i.test(t) &&
          !/Failed to initialize NVML|command not found|not found/i.test(t)) return true;
    }
    return false;
  }).catch(() => false);
}

// Run every code cell in order. Cells are independent top-level statements
// but later ones depend on earlier side effects (settings vars, ollama
// install) — execute sequentially, awaiting each. Keep-alive cells
// (infinite `while True` heartbeat loops) are detected by content, NOT
// position — the Drive notebook has a pubkey-print diagnostic cell AFTER
// the heartbeat — and fired last without waiting.
async function runAllCells(page) {
  const cells = await page.evaluate(() => {
    const out = [];
    const all = window.colab?.global?.notebook?.cells || [];
    for (let i = 0; i < all.length; i++) {
      const c = all[i];
      // model.type is the reliable code/markdown discriminator;
      // executionCountStatus is the fallback (verified live 202612-23).
      const isCode = c.model?.type === 'code' || c.executionCountStatus !== undefined;
      if (!isCode) continue;
      // Full source via the text model — cellContentsDiv.innerText only
      // covers RENDERED lines (CodeMirror virtualization), so a 'while
      // True' deep in a long cell can be invisible there.
      let src = '';
      try { src = c.model?.textModel?.getValue?.() || ''; } catch (_) {}
      out.push({ i, keepalive: /while True/.test(src) });
    }
    return out;
  });
  if (!cells.length) return { ok: false, error: 'no exec cells found' };
  const normal = cells.filter(c => !c.keepalive);
  const keepalive = cells.filter(c => c.keepalive);
  log('cells', { count: cells.length, normal: normal.length, keepalive: keepalive.map(c => c.i) });

  for (const { i } of normal) {
    await page.evaluate((i) => {
      window.colab.global.notebook.cells[i].manualExecute();
    }, i);
    const deadline = Date.now() + CELL_TIMEOUT_S * 1000;
    let done = false, tail = '', ephSeen = false;
    while (Date.now() < deadline && !done) {
      await sleep(10000);
      // Drive-access consent re-asks per runtime — clear it so drive.mount
      // inside the keypair cell can proceed (2026-12-28 incident).
      const da = await clickDriveAuth(page).catch(() => null);
      if (da) { log('drive-auth', { detail: da }); oauthEvent(da); }
      const st = await page.evaluate((i) => {
        const c = window.colab.global.notebook.cells[i];
        const running = c.isRunning ? c.isRunning() : false;
        // lastExecutionFailed/lastExecutionError are the cell's own error
        // flags — far more reliable than regexing innerText, which mixes
        // source code and output (a print("...failed...") false-positives).
        const failed = c.lastExecutionFailed === true || !!c.lastExecutionError;
        const txt = (c.cellContentsDiv?.innerText || '').replace(/\s+/g, ' ');
        // ephemeral-key early bail: the keypair cell's fallback WARNING is
        // line-anchored (source prints it inside print("...") so it can't
        // match) — checked on the RAW innerText before whitespace collapse.
        const eph = /(^|\n)\s*WARNING: colab-tun-key missing on Drive/
          .test(c.cellContentsDiv?.innerText || '');
        return { running, failed, eph, tail: txt.slice(-400) };
      }, i).catch(() => ({ running: true, failed: false, tail: '' }));
      tail = st.tail;
      if (st.eph) ephSeen = true;
      if (st.failed) return { ok: false, error: `cell ${i} execution failed`, tail };
      if (!st.running) done = true;
    }
    if (!done) return { ok: false, error: `cell ${i} timeout`, tail };
    if (ephSeen) return { ok: false, error: `cell ${i} ephemeral-key`, ephemeral: true, tail };
    log('cell-done', { idx: i, tail: tail.slice(-120) });
  }
  for (const { i } of keepalive) {
    await page.evaluate((i) => {
      window.colab.global.notebook.cells[i].manualExecute();
    }, i);
    log('cell-fired', { idx: i, note: 'keep-alive (no wait)' });
  }
  return { ok: true };
}

async function tunnelLive() {
  try {
    const r = await fetch(TUNNEL_TAGS, { signal: AbortSignal.timeout(8000) });
    if (!r.ok) return null;
    const d = await r.json();
    const names = (d.models || []).map(m => m.name);
    return names.length ? names : null;
  } catch (_) { return null; }
}

// --- Drive-side serve state (OPS-3181) -------------------------------------
// The :11448 probe crosses tailnet to idc03 — a route flap would make the
// arbiter think serve is dead while its VM still holds the GPU. The
// heartbeat sidecar writes queue/runtime-sessions/serve-<host>.json every
// 60s; the arbiter and this script prefer that signal.

function serveRecordName() {
  return `serve-${hostname().split('.')[0]}.json`;
}

// Returns {fresh, alive, models} from the Drive record, or null if absent.
function serveRecord() {
  const name = serveRecordName();
  const raw = rclone(['cat', `${NEST_REMOTE}/queue/runtime-sessions/${name}`]);
  if (!raw) return null;
  try {
    const rec = JSON.parse(raw);
    const ts = parseFloat(rec.ts || 0) * 1000;
    if (!ts) return null;
    return { fresh: Date.now() - ts < SERVE_FRESH_MS, alive: rec.alive !== false,
             models: rec.models || [], ts };
  } catch (_) { return null; }
}

function writeServeRecord(alive, models = []) {
  const rec = JSON.stringify({
    kind: 'serve-worker', host: hostname().split('.')[0],
    ts: Math.floor(Date.now() / 1000), alive, models,
    source: 'colab-serve-connect',
  }) + '\n';
  rclone(['rcat', `${NEST_REMOTE}/queue/runtime-sessions/${serveRecordName()}`], { input: rec });
}

// Lane-health ledger — same shape as the batch lane's batch.json.
function laneHealth(result, extra = {}) {
  try {
    const path = `${NEST_REMOTE}/queue/lane-health/serve.json`;
    let prev = {};
    try { prev = JSON.parse(rclone(['cat', path]) || '{}'); } catch (_) {}
    const rec = {
      ts: new Date().toISOString(), lane: 'serve', result,
      consecutive_failures: result === 'ok' ? 0 : (prev.consecutive_failures || 0) + 1,
      ...(extra.error ? { error: String(extra.error).slice(0, 160) } : {}),
    };
    rclone(['rcat', path], { input: JSON.stringify(rec) + '\n' });
  } catch (_) { /* observability must never break the connect loop */ }
}

// Launch the Drive-heartbeat sidecar once per boot — systemd-run gives it
// a clean lifecycle; a detached fallback covers non-systemd sessions.
let _hbLaunched = false;
function ensureHeartbeat() {
  if (_hbLaunched) return;
  _hbLaunched = true;
  try {
    spawnSync('systemctl', ['--user', 'stop', 'colab-serve-heartbeat.service'],
      { stdio: 'ignore', timeout: 10000 });
    const r = spawnSync('systemd-run', ['--user', '--unit=colab-serve-heartbeat',
      '--collect', 'bash', HB_SCRIPT], { encoding: 'utf8', timeout: 15000 });
    if (r.status === 0) { log('heartbeat', { via: 'systemd-run' }); return; }
  } catch (_) { /* fall through to detached spawn */ }
  try {
    const p = spawn('bash', [HB_SCRIPT], { detached: true, stdio: 'ignore' });
    p.unref();
    log('heartbeat', { via: 'detached' });
  } catch (e) { log('heartbeat', { status: 'error', error: String(e).slice(0, 120) }); }
}

// Disconnect the serve notebook's runtime (same menu path as the batch
// lane). Used to clear a stale/degraded session before reprovisioning —
// re-running cells on a live kernel would double-bind the tunnel port.
async function disconnect(page) {
  await page.keyboard.press('Escape'); await sleep(400);
  await page.locator('div.goog-menu-button[role="button"]', { hasText: 'รันไทม์' })
    .first().click({ timeout: 8000 }).catch(() => {});
  await sleep(1200);
  const item = page.locator('.goog-menuitem:visible',
    { hasText: 'ยกเลิกการเชื่อมต่อและลบรันไทม์' }).first();
  if (await item.count()) {
    await item.click({ timeout: 5000 }).catch(() => {});
    await sleep(2000);
    const dlg = page.locator('md-dialog[open]').first();
    if (await dlg.count()) {
      await dlg.getByText('ใช่', { exact: true }).first().click().catch(() => {});
      await sleep(3000);
    }
  }
}

async function main() {
  writeFileSync(STATE_FILE, '');
  log('start', { cdp: CDP_URL, notebook: NOTEBOOK_URL.slice(0, 70) });

  // Fast path 1: the :11448 probe sees models — already serving. Keep the
  // Drive record fresh and make sure the heartbeat sidecar is alive.
  const live = await tunnelLive();
  if (live) {
    log('already-serving', { models: live });
    writeServeRecord(true, live);
    laneHealth('ok', { reason: 'already-serving' });
    ensureHeartbeat();
    process.exit(0);
  }

  // Fast path 2: HTTP probe failed but the Drive heartbeat says the tunnel
  // was alive <SERVE_FRESH_MS ago — probe flake (tailnet route to idc03),
  // not a dead lane. The sidecar keeps the record honest.
  const rec0 = serveRecord();
  if (rec0 && rec0.fresh && rec0.alive) {
    log('serve-recent-alive', { models: rec0.models });
    ensureHeartbeat();
    process.exit(0);
  }

  const browser = await chromium.connectOverCDP(CDP_URL);
  const ctx = browser.contexts()[0];
  const page = await findColabPage(ctx);

  // Pre-clear: an already-connected kernel here is a LEFTOVER session —
  // the Drive record is stale or alive:false, so provisioning is broken
  // (dead tunnel, half-run cells). Disconnect once so the attempt loop
  // provisions a clean runtime; re-running cells on a live kernel would
  // double-bind the ssh tunnel port.
  const st0 = await pageState(page);
  if (st0.login) {
    log('auth-expired', { url: st0.url });
    laneHealth('auth-expired', { error: 'google sign-in redirect' });
    await browser.close();
    process.exit(4);
  }
  if (/connected|idle|busy/.test(st0.kernel)) {
    log('pre-clear-stale-session', { kernel: st0.kernel });
    await disconnect(page);
    await sleep(8000);
  }

  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    let st = await pageState(page);
    log('state', { attempt, ...st });

    if (st.login) {
      log('auth-expired', { attempt, url: st.url });
      laneHealth('auth-expired', { error: 'google sign-in redirect' });
      await browser.close();
      process.exit(4);
    }

    if (st.dialog) {
      const d = await dismissDialog(page, st.dialog);
      log('dialog', { action: d, text: st.dialog.slice(0, 100) });
      if (d === 'no-gpu-backend') { await sleep(RETRY_S * 1000); continue; }
      await sleep(2000); continue;
    }

    const k = st.kernel;
    if (/connected|idle|busy/.test(k)) {
      // already connected — run cells
    } else if (/allocating|connecting/.test(k)) {
      const deadline = Date.now() + ALLOC_MAX_S * 1000;
      let done = false;
      while (Date.now() < deadline && !done) {
        await sleep(ALLOC_POLL_S * 1000);
        st = await pageState(page);
        if (st.dialog) {
          const d = await dismissDialog(page, st.dialog);
          log('dialog', { action: d });
          if (d === 'no-gpu-backend') break;
        }
        if (/connected|idle|busy/.test(st.kernel)) done = true;
        else if (!/allocating|connecting/.test(st.kernel)) break;
      }
      if (!done) { log('alloc-timeout', { attempt }); await sleep(RETRY_S * 1000); continue; }
    } else {
      // ensure we're on the serve notebook, not whatever Colab tab is front
      if (!page.url().startsWith(NOTEBOOK_URL.slice(0, 60))) {
        await page.goto(NOTEBOOK_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
        await sleep(12000);
      }
      const how = await clickConnect(page);
      log('connect-click', { attempt, how });
      await sleep(ALLOC_POLL_S * 1000);
      continue;
    }

    // connected — GPU guard then run all cells once per attempt.
    // Reload before EVERY attempt's cell run: the notebook lives on Drive
    // and may have been edited since the tab loaded (e.g. the smoke-test
    // timeout fix, the embedded-key cell); the kernel survives a reload.
    // Once-per-run reload was not enough — attempts 2+ reused the stale
    // in-memory notebook (hit live 2026-12-24, OPS-3166).
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
    await sleep(12000);
    log('reloaded', { attempt });
    if (!(await gpuPresent(page))) {
      log('cpu-fallback', { attempt });
      await page.keyboard.press('Escape');
      await sleep(RETRY_S * 1000);
      continue;
    }
    const cells = await runAllCells(page);
    log('cells', { attempt, ...cells });
    if (!cells.ok) {
      if (cells.ephemeral) {
        log('ephemeral-key', { attempt, cell: cells.error });
        laneHealth('fail', { error: 'ephemeral-key: Drive secrets unreachable' });
      }
      // Cells partially ran on this kernel — tear the runtime down so the
      // next attempt provisions clean (re-running would double-bind the
      // ssh tunnel / duplicate ollama).
      await disconnect(page);
      await sleep(RETRY_S * 1000);
      continue;
    }

    // Ephemeral-key early fail (2026-12-28 incident): when the keypair cell
    // can't reach the Drive secrets file it generates a throwaway key that
    // idc03 sshd rejects — the verify window would burn the full VERIFY_S
    // for a guaranteed failure. The WARNING print is line-anchored so the
    // cell's own source can't false-positive. Retry gets a fresh runtime
    // and re-runs the consent+mount path.
    const eph = await page.evaluate(() => {
      const cells = window.colab?.global?.notebook?.cells || [];
      for (const c of cells) {
        const t = c.cellContentsDiv?.innerText || '';
        if (/(^|\n)\s*WARNING: colab-tun-key missing on Drive/.test(t)) return true;
      }
      return false;
    }).catch(() => false);
    if (eph) {
      log('ephemeral-key', { attempt });
      laneHealth('fail', { error: 'ephemeral-key: Drive secrets unreachable' });
      await disconnect(page);
      await sleep(RETRY_S * 1000);
      continue;
    }

    // verify window: ollama pull + tunnel bring-up can take a while
    const vdeadline = Date.now() + VERIFY_S * 1000;
    while (Date.now() < vdeadline) {
      const models = await tunnelLive();
      if (models) {
        log('SUCCESS', { attempt, models });
        writeServeRecord(true, models);
        laneHealth('ok');
        ensureHeartbeat();
        await browser.close();
        process.exit(0);
      }
      await sleep(30000);
    }
    log('verify-timeout', { attempt });
    await disconnect(page);
    await sleep(RETRY_S * 1000);
  }
  log('GAVE-UP', { attempts: MAX_ATTEMPTS });
  laneHealth('fail', { error: `gave up after ${MAX_ATTEMPTS} attempts` });
  await browser.close();
  process.exit(2);
}

main().catch(e => {
  log('FATAL', { error: String(e).slice(0, 300) });
  laneHealth('fail', { error: String(e).slice(0, 160) });
  process.exit(3);
});
