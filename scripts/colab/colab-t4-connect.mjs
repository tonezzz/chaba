#!/usr/bin/env node
// colab-t4-connect.mjs — hands-off Colab T4 connect + cell-1 register.
//
// Drives the job-console notebook in the PlayLive CDP Chrome
// (connectOverCDP) through the whole revive sequence:
//
//   1. open the notebook (or reuse the existing tab)
//   2. click Connect (hosted runtime — T4 is pre-selected on the button)
//   3. survive the "no GPU backend" dialog: cancel, back off, retry —
//      T4 capacity fluctuates; allocation itself can take ~20 min
//   4. once kernel.state is connected/idle: run CELL 1 via the notebook
//      JS API (manualExecute) — mounts Drive, registers boot_id, starts
//      the MCP control watcher
//   5. verify GPU in the cell-1 output; refuse-and-retry on CPU fallback
//   6. on SUCCESS: optionally drop the queue-start control request on
//      Drive (same JSON mcp-colab colab_queue_start writes) so the
//      revived runtime drains the queue with no human step
//
// Exit 0 = runtime registered WITH GPU (safe to colab_queue_start).
// Exit 2 = gave up after MAX_ATTEMPTS. Exit 3 = connected but no GPU
// after retries. State transitions are appended to STATE_FILE as JSONL.
//
// Env:
//   CDP_URL        default http://127.0.0.1:9228
//   NOTEBOOK_URL   default the ada-nest-job-console Drive URL
//   STATE_FILE     default /tmp/colab-t4-connect.jsonl
//   MAX_ATTEMPTS   default 40  (~5h at RETRY_S=450)
//   RETRY_S        default 450  (delay after a failed/no-GPU attempt)
//   ALLOC_POLL_S   default 20   (poll cadence while allocating)
//   ALLOC_MAX_S    default 1800 (give up on one allocation after 30m)
//   CELL1_TIMEOUT_S default 300 (wait for cell 1 to finish)
//   COLAB_AUTO_QUEUE  '1' arms auto-queue; otherwise armed by the Drive
//                     marker ada-nest/queue/auto-queue.enabled (create or
//                     delete that file to toggle — no redeploy needed)
//   COLAB_GPU_TYPE    '' (default) = leave the notebook's configured
//                     runtime type untouched (today: T4). 'L4', 'A100',
//                     'G4', 'H100', 'CPU', 'TPU-V6E1', 'TPU-V5E1' make
//                     the script open Runtime → Change runtime type and
//                     pick that accelerator BEFORE connecting, once per
//                     process. Radio DOM verified 2026-12-25; every step
//                     is logged as a 'gpu-type' state event; a miss
//                     falls back to whatever type the UI already had,
//                     and the pack needs.gpu_gb floor + cell-1 GPU
//                     check still gate what actually runs.
//   COLAB_HIGH_RAM    '1'/'true' also flips the dialog's High-RAM
//                     md-switch before saving (A100 40->80GB SKU,
//                     T4/L4 bigger system RAM — see ssot.colab-quota).
//   NEST_REMOTE       default gdrive:ada-nest (rclone remote:subdir)
//   AUTOQUEUE_ACK_S   default 90   (wait for the watcher ack)
//
// Requires node + playwright-core (playlive install:
// ~/.local/playlive/node_modules). Run on the host owning the CDP Chrome.

// playwright-core resolution: PLAYWRIGHT_CORE env > playlive install >
// local node_modules > npx cache. The playlive daemon installs it under
// ~/.local/playlive on every playlive_browser host.
import { createRequire } from 'node:module';
import { existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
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
import { appendFileSync, writeFileSync, mkdtempSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { randomUUID } from 'node:crypto';

const CDP_URL = process.env.CDP_URL || 'http://127.0.0.1:9228';
const NOTEBOOK_URL = process.env.NOTEBOOK_URL ||
  'https://colab.research.google.com/drive/1cwP7iB3YzS5tVvB0ZVGHZ45CD2559VWY';
const STATE_FILE = process.env.STATE_FILE || '/tmp/colab-t4-connect.jsonl';
const MAX_ATTEMPTS = parseInt(process.env.MAX_ATTEMPTS || '40', 10);
const RETRY_S = parseInt(process.env.RETRY_S || '450', 10);
const ALLOC_POLL_S = parseInt(process.env.ALLOC_POLL_S || '20', 10);
const ALLOC_MAX_S = parseInt(process.env.ALLOC_MAX_S || '1800', 10);
const CELL1_TIMEOUT_S = parseInt(process.env.CELL1_TIMEOUT_S || '300', 10);
const AUTOQUEUE_ACK_S = parseInt(process.env.AUTOQUEUE_ACK_S || '90', 10);
const NEST_REMOTE = process.env.NEST_REMOTE || 'gdrive:ada-nest';
const GPU_TYPE = process.env.COLAB_GPU_TYPE || '';
const RCLONE_CANDIDATES = [process.env.RCLONE, 'rclone',
  join(homedir(), '.local/bin/rclone')].filter(Boolean);
let RCLONE = RCLONE_CANDIDATES[0];
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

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
      // Session-expired signal: the notebook page itself redirected to
      // Google sign-in. OAuth *popups* are separate page objects and do
      // not trip this — only a full-page auth redirect does.
      login: location.href.startsWith('https://accounts.google.com/'),
    };
  }).catch(e => ({ kernel: 'eval-err', btn: '', dialog: '', url: '', login: false, err: String(e).slice(0, 80) }));
}

async function findColabPage(ctx) {
  // Reuse only a tab already on THIS notebook — any other colab page may
  // belong to the serve lane (or a human), and navigating it away would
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
  // Preferred: hosted-runtime T4 entry in the connect dropdown.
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
  } catch (_) { /* fall through to plain connect */ }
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
  // Disconnect-confirm or other yes/no: prefer Cancel (safe default).
  const cancel = dlg.getByText('ยกเลิก', { exact: true }).first();
  if (await cancel.count()) { await cancel.click().catch(() => {}); return 'cancelled:' + body.slice(0, 60); }
  await page.keyboard.press('Escape');
  return 'escaped:' + body.slice(0, 60);
}

// Colab's Drive-mount auth prompt blocks drive.mount() inside cell 1 —
// confirm it so preflight can proceed. Only fires on dialogs whose text
// mentions drive/mount/access; never touches the GPU/alloc dialogs.
async function clickDriveAuth(page) {
  // The Drive-auth dialog does NOT match md-dialog/[role=dialog] selectors
  // (verified 2026-12-07) — find it by its label text instead. It asks
  // "allow this notebook to access files in your Google Drive?" with a
  // "เชื่อมต่อ Google ไดรฟ์" / "Connect Google Drive" button; clicking it
  // opens an accounts.google.com OAuth popup handled below.
  const btn = page.getByText(/เชื่อมต่อ Google ไดรฟ์|Connect Google Drive/i).first();
  if (await btn.count().catch(() => 0) && await btn.isVisible().catch(() => false)) {
    await btn.click({ timeout: 3000 }).catch(() => {});
    return 'drive-auth:connect-google-drive';
  }
  // Fallback: any visible dialog mentioning drive/mount/access.
  const dlgs = page.locator('md-dialog[open], [role="dialog"], .goog-modalpopup, [class*="dialog"], [class*="popup"]');
  const n = await dlgs.count().catch(() => 0);
  for (let i = 0; i < n; i++) {
    const d = dlgs.nth(i);
    const txt = ((await d.innerText().catch(() => '')) || '').replace(/\s+/g, ' ');
    if (!/drive|mount|access|permission|드라이브|마운트|액세스|권한|허용|동의/i.test(txt)) continue;
    const btns = d.locator('button, [role="button"], md-button, .goog-flat-button, .goog-button');
    const bn = await btns.count().catch(() => 0);
    let target = null;
    for (let j = 0; j < bn; j++) {
      const t = ((await btns.nth(j).innerText().catch(() => '')) || '').trim();
      if (/cancel|close|deny|no thanks|later|취소|닫기|거부|나중에/i.test(t)) continue;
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
    if (!/drive|colab|access|permission|드라이브|액세스|권한/i.test(body)) continue;
    const btn = p.locator('button, [role="button"], input[type="submit"]')
      .filter({ hasText: /allow|continue|confirm|accept|อนุญาต|계속|확인|동의/i }).first();
    if (await btn.count().catch(() => 0)) {
      await btn.click({ timeout: 3000 }).catch(() => {});
      return 'oauth-consent:' + body.slice(0, 80);
    }
  }
  return null;
}

// OAuth/Drive grant watch: mirror every consent click to Drive as
// queue/oauth-consent/<ms>.json so fleet can count re-prompts over time
// (item 4, card colab-lane-hardening). Deduped — the cell-1 poll loop can
// see the same dialog for minutes; one event per distinct detail per 10m.
let _lastOauth = { detail: '', at: 0 };
function oauthEvent(detail) {
  try {
    const now = Date.now();
    if (_lastOauth.detail === detail && now - _lastOauth.at < 600000) return;
    _lastOauth = { detail, at: now };
    const rec = JSON.stringify({
      ts: new Date(now).toISOString(), boot_hint: 'connect-loop',
      kind: /oauth-consent/.test(detail) ? 'oauth-popup' : 'drive-auth-dialog',
      detail: String(detail).slice(0, 200),
    }) + '\n';
    // rcat needs stdin — execFileSync 'input' option
    execFileSync(RCLONE, ['rcat', `${NEST_REMOTE}/queue/oauth-consent/${now}.json`],
                 { input: rec, encoding: 'utf8', timeout: 60000 });
  } catch (_) { /* observability must never break the connect loop */ }
}

// Lane-health ledger (OPS-3181): one rolling record per lane at
// queue/lane-health/<lane>.json on Drive, so fleet/doctor can see
// consecutive failures without SSHing to the CDP host. Read-modify-write;
// a lost increment race is benign.
function laneHealth(result, extra = {}) {
  try {
    const path = `${NEST_REMOTE}/queue/lane-health/batch.json`;
    let prev = {};
    try {
      prev = JSON.parse(execFileSync(RCLONE, ['cat', path],
        { encoding: 'utf8', timeout: 60000 }));
    } catch (_) { /* first write */ }
    const rec = {
      ts: new Date().toISOString(), lane: 'batch', result,
      consecutive_failures: result === 'ok' ? 0 : (prev.consecutive_failures || 0) + 1,
      ...(extra.error ? { error: String(extra.error).slice(0, 160) } : {}),
    };
    execFileSync(RCLONE, ['rcat', path],
      { input: JSON.stringify(rec) + '\n', encoding: 'utf8', timeout: 60000 });
  } catch (_) { /* observability must never break the connect loop */ }
}

async function runCell1(page) {
  // CELL 1 = first executable cell (index 2 in this notebook: two markdown
  // headers precede it). Find it by source signature instead of index.
  const idx = await page.evaluate(() => {
    const cells = window.colab?.global?.notebook?.cells || [];
    for (let i = 0; i < cells.length; i++) {
      const t = (cells[i].cellContentsDiv?.innerText || '');
      if (/mount Drive.*register|preflight|boot_id/i.test(t) && cells[i].executionCountStatus !== undefined) return i;
    }
    // fallback: first exec cell
    for (let i = 0; i < cells.length; i++) {
      if (cells[i].executionCountStatus !== undefined) return i;
    }
    return -1;
  });
  if (idx < 0) return { ok: false, error: 'no exec cell found' };
  await page.evaluate((i) => {
    window.colab.global.notebook.cells[i].manualExecute();
  }, idx);
  const deadline = Date.now() + CELL1_TIMEOUT_S * 1000;
  while (Date.now() < deadline) {
    await sleep(5000);
    const da = await clickDriveAuth(page).catch(() => null);
    if (da) log('drive-auth', { detail: da });
    const st = await page.evaluate((i) => {
      const c = window.colab.global.notebook.cells[i];
      const running = c.isRunning ? c.isRunning() : false;
      const txt = (c.cellContentsDiv?.innerText || '').replace(/\s+/g, ' ');
      return { running, tail: txt.slice(-600) };
    }, idx);
    // OAuth/Drive grant watch (card colab-lane-hardening item 4): every
    // consent click is mirrored to Drive as queue/oauth-consent/<ts>.json
    // so fleet can count re-prompts — Google re-granting periodically
    // would show up as a growing event count.
    if (da && /oauth-consent|drive-auth/.test(da)) {
      oauthEvent(da);
    }
    if (!st.running && /PREFLIGHT-OK|REFUSED|Error|error/i.test(st.tail)) {
      return { ok: /PREFLIGHT-OK/.test(st.tail) && !/no GPU on this runtime/.test(st.tail),
               gpu: !/no GPU on this runtime/.test(st.tail), tail: st.tail };
    }
  }
  return { ok: false, error: 'cell1 timeout' };
}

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
    // confirm dialog: click ใช่ (Yes)
    const dlg = page.locator('md-dialog[open]').first();
    if (await dlg.count()) {
      await dlg.getByText('ใช่', { exact: true }).first().click().catch(() => {});
      await sleep(3000);
    }
  }
}

// --- auto-queue -----------------------------------------------------------
// On SUCCESS, replicate what mcp-colab colab_queue_start does: write a
// start_queue control request to Drive; the runtime's cell-1 watcher
// (CONTROL_POLL_S=5) picks it up and launches the shared runner. Armed by
// COLAB_AUTO_QUEUE=1 or the Drive marker queue/auto-queue.enabled — the
// marker is the standing "yes, spend quota" consent, toggled without a
// redeploy. Default OFF: a bare T4 connect must not burn compute quota.

function rclone(args) {
  for (let i = 0; i < RCLONE_CANDIDATES.length; i++) {
    if (i > 0) RCLONE = RCLONE_CANDIDATES[i];
    try {
      return execFileSync(RCLONE, args, { encoding: 'utf8', timeout: 90000 }).trim();
    } catch (e) {
      // ENOENT = binary missing on this candidate; try the next one.
      if (e && e.code === 'ENOENT' && i < RCLONE_CANDIDATES.length - 1) continue;
      return null;
    }
  }
  return null;
}

function autoQueueArmed() {
  if (process.env.COLAB_AUTO_QUEUE === '1') return true;
  const out = rclone(['lsf', `${NEST_REMOTE}/queue/auto-queue.enabled`]);
  return !!(out && out.includes('auto-queue.enabled'));
}

// Freshest runtime-sessions/<boot_id>.json record = the runtime cell 1
// just registered (it refreshes every 60s). Same gates colab_queue_start
// applies: managed-notebook, drive_mounted, gpu>0, ts within TTL.
function freshBootId() {
  const out = rclone(['lsl', `${NEST_REMOTE}/queue/runtime-sessions/`]);
  if (!out) return null;
  const rows = out.split('\n')
    .map(l => l.trim().match(/^(\d+)\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})\S*\s+(\S+\.json)$/))
    .filter(Boolean)
    .map(m => ({ name: m[4], mt: Date.parse(`${m[2]}T${m[3]}Z`), boot: m[4].replace(/\.json$/, '') }))
    .filter(r => r.mt)
    .sort((a, b) => b.mt - a.mt);
  const ttlS = 300000; // lsl modtime clock skew margin; record ts is authoritative below
  for (const row of rows.slice(0, 3)) {
    if (Date.now() - row.mt > ttlS) break;
    const raw = rclone(['cat', `${NEST_REMOTE}/queue/runtime-sessions/${row.name}`]);
    if (!raw) continue;
    try {
      const rec = JSON.parse(raw);
      const ts = parseFloat(rec.ts || rec.last_seen || 0) * 1000;
      if (!ts || Date.now() - ts > 300000) continue;
      if (rec.kind !== 'managed-notebook' || rec.drive_mounted !== true) continue;
      if (!(parseFloat(rec.gpu_gb || rec.gpu || 0) > 0)) continue;
      return row.boot;
    } catch (_) { /* next record */ }
  }
  return null;
}

async function submitQueueRequest(bootId) {
  const requestId = randomUUID().replace(/-/g, '');
  const request = {
    request_id: requestId,
    command: 'start_queue',
    confirmed: true,
    target_boot_id: bootId,
    created_at: Date.now() / 1000,
    source: 'colab-t4-connect',
  };
  const dir = mkdtempSync(join(tmpdir(), 'colab-queue-'));
  const local = join(dir, `${requestId}.json`);
  writeFileSync(local, JSON.stringify(request) + '\n');
  for (const d of ['requests', 'acks']) {
    if (rclone(['mkdir', `${NEST_REMOTE}/queue/control/${d}`]) === null) {
      return { status: 'error', stage: 'mkdir', detail: d };
    }
  }
  if (rclone(['copyto', local, `${NEST_REMOTE}/queue/control/requests/${requestId}.json`]) === null) {
    return { status: 'error', stage: 'publish' };
  }
  // Watcher polls every 5s; ack lands in control/acks/<id>.json.
  const deadline = Date.now() + AUTOQUEUE_ACK_S * 1000;
  while (Date.now() < deadline) {
    await sleep(10000);
    const ack = rclone(['cat', `${NEST_REMOTE}/queue/control/acks/${requestId}.json`]);
    if (ack) {
      try {
        const a = JSON.parse(ack);
        return { status: a.status || 'acked', detail: String(a.message || '').slice(0, 160) };
      } catch (_) { return { status: 'acked', detail: ack.slice(0, 160) }; }
    }
  }
  return { status: 'no-ack', detail: `no ack within ${AUTOQUEUE_ACK_S}s` };
}

// Quota estimate for the auto-queue path (item 2, colab-lane-hardening):
// the runner publishes queue/quota-status.json (month actuals + pending
// snapshot). Read it before dropping the start_queue request so the
// state log records what the allotment looked like at spend time.
function quotaEstimate() {
  const raw = rclone(['cat', `${NEST_REMOTE}/queue/quota-status.json`]);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw);
    return {
      month: s.month,
      gpu_min_actual: s.gpu_min_actual,
      events: s.events,
      pending_gpu_min: s.pending_gpu_min,
      pending_units: s.pending_units,
    };
  } catch (_) { return { raw: raw.slice(0, 200) }; }
}

// Never throws — auto-queue is best-effort garnish on a successful connect.
// Returns the submit result so the caller can gate the keep-alive cell.
async function maybeAutoQueue() {
  try {
    if (!autoQueueArmed()) { log('autoqueue', { status: 'disarmed' }); return null; }
    const quota = quotaEstimate();
    if (quota) log('autoqueue-quota', quota);
    const bootId = freshBootId();
    if (!bootId) { log('autoqueue', { status: 'no-fresh-runtime' }); return null; }
    const res = await submitQueueRequest(bootId);
    log('autoqueue', { boot_id: bootId.slice(0, 8), ...res });
    return res;
  } catch (e) {
    log('autoqueue', { status: 'error', error: String(e).slice(0, 200) });
    return null;
  }
}

// Bounded keep-alive (weakpoint #7, 2026-12-25): after a queue start the
// runtime has no executing cell — Colab idle-disconnects it and the next
// demand tick pays ~7min reprovision + T4 capacity dice. Cell 3 of the
// job-console notebook is a self-terminating warm window (~25min
// post-drain, exits early on empty queue). Fire-and-forget: manualExecute
// returns immediately; the cell manages its own lifetime on the kernel.
async function runKeepAliveCell(page) {
  try {
    const idx = await page.evaluate(() => {
      const cells = window.colab?.global?.notebook?.cells || [];
      for (let i = cells.length - 1; i >= 0; i--) {
        const c = cells[i];
        if (c.executionCountStatus === undefined) continue;
        const t = (c.cellContentsDiv?.innerText || '');
        if (/keep-?alive|KEEPALIVE/i.test(t)) return i;
      }
      return -1;
    });
    if (idx < 0) { log('keepalive', { status: 'no-cell' }); return; }
    const st = await page.evaluate((i) => {
      const c = window.colab.global.notebook.cells[i];
      const running = c.isRunning ? c.isRunning() : false;
      if (!running) c.manualExecute();
      return { idx: i, was_running: running };
    }, idx);
    log('keepalive', { status: 'fired', ...st });
  } catch (e) {
    log('keepalive', { status: 'error', error: String(e).slice(0, 160) });
  }
}

// --- runtime-type selection (COLAB_GPU_TYPE / COLAB_HIGH_RAM) -------------
// Runtime → Change runtime type → the dialog is shadow DOM:
// colab-runtime-attributes-selector hosts mwc-radio[name=accelerator]
// (values "GPU,T4"/"GPU,L4"/"GPU,A100"/"GPU,G4"/"GPU,H100"/"TPU,V6E1"/
// "TPU,V5E1"/"CPU") plus an md-switch for High-RAM. Playwright CSS
// pierces open shadow roots, so plain descendant selectors reach them.
// Verified against the live dialog DOM 2026-12-25. Runs once before the
// connect loop; every branch logs a 'gpu-type' event and ANY failure
// leaves the existing runtime type untouched — never blocks connect.
const RUNTIME_TYPE_VALUES = {
  // CPU's radio carries value="" (verified live 2026-12-25) — the empty
  // string IS the selector, not a missing attribute.
  CPU: '', T4: 'GPU,T4', L4: 'GPU,L4', A100: 'GPU,A100',
  G4: 'GPU,G4', H100: 'GPU,H100',
  'TPU-V6E1': 'TPU,V6E1', 'TPU-V5E1': 'TPU,V5E1',
  V6E1: 'TPU,V6E1', V5E1: 'TPU,V5E1',
};
const WANT_HIGH_RAM = /^(1|true|yes)$/i.test(process.env.COLAB_HIGH_RAM || '');

async function maybeSetRuntimeType(page) {
  if (!GPU_TYPE) return;
  const step = (s, extra = {}) => log('gpu-type', { want: GPU_TYPE, step: s, ...extra });
  const value = RUNTIME_TYPE_VALUES[GPU_TYPE.trim().toUpperCase().replace(/[\s_]+/g, '-')];
  if (value === undefined) { step('bad-gpu-type'); return; }
  try {
    const k = await pageState(page);
    if (/connected|idle|busy/.test(k.kernel)) {
      step('skip-already-connected', { kernel: k.kernel });
      return;
    }
    const menuBtn = page.locator(
      'div.goog-menu-button[role="button"]',
      { hasText: /รันไทม์|Runtime/ }).first();
    if (!(await menuBtn.count())) { step('no-runtime-menu'); return; }
    await menuBtn.click({ timeout: 8000 });
    await sleep(1200);
    const item = page.locator(
      '.goog-menuitem:visible, [role="menuitem"]:visible',
      { hasText: /เปลี่ยนประเภทรันไทม์|Change runtime type/i }).first();
    if (!(await item.count())) {
      await page.keyboard.press('Escape');
      step('menu-item-not-found');
      return;
    }
    await item.click({ timeout: 5000 });
    await sleep(3000);

    // Accelerator radios — log what's actually offered (entitlement map)
    // before picking, so a disabled/absent shape is diagnosable.
    const radios = page.locator('mwc-radio[name="accelerator"]');
    const nRadios = await radios.count();
    if (!nRadios) {
      await page.keyboard.press('Escape');
      step('no-accelerator-radios');
      return;
    }
    const offered = await radios.evaluateAll(els => els.map(e => ({
      value: e.getAttribute('value'),
      checked: !!(e.checked || e.hasAttribute('checked')),
      disabled: !!(e.disabled || e.hasAttribute('disabled') ||
                    e.getAttribute('aria-disabled') === 'true'),
    })));
    step('dialog-open', { offered: offered.map(o => o.value) });

    const want = offered.find(o => o.value === value);
    if (!want) {
      await page.keyboard.press('Escape');
      step('shape-not-offered', { offered: offered.map(o => o.value) });
      return;
    }
    if (want.disabled) {
      await page.keyboard.press('Escape');
      step('shape-disabled', { offered: offered.map(o => o.value) });
      return;
    }
    if (!want.checked) {
      await page.locator(
        `mwc-radio[name="accelerator"][value="${value}"]`).first()
        .click({ timeout: 5000 });
      await sleep(800);
    }
    step('shape-picked', { value, high_ram: WANT_HIGH_RAM || null });

    // High-RAM md-switch — only touched when COLAB_HIGH_RAM is set; we
    // never force it OFF (a std shape on a high-ram default is fine).
    // The toggleable element is the shadow <input role="switch"> —
    // clicking the md-switch host does not flip state (verified live).
    if (WANT_HIGH_RAM) {
      const sw = page.locator(
        'colab-runtime-attributes-selector md-switch').first();
      if (await sw.count()) {
        const on = await sw.evaluate(e =>
          !!(e.selected || e.checked ||
             e.shadowRoot?.querySelector('input')?.checked));
        if (!on) {
          const inner = page.locator(
            'colab-runtime-attributes-selector md-switch input[role="switch"]').first();
          if (await inner.count()) {
            await inner.click({ timeout: 4000 }).catch(() => {});
          } else {
            await sw.click({ timeout: 4000 }).catch(() => {});
          }
          await sleep(500);
          step('high-ram-toggled');
        } else {
          step('high-ram-already-on');
        }
      } else {
        step('no-high-ram-switch');
      }
    }

    const dlg = page.locator('md-dialog[open], [role="dialog"]').last();
    const save = dlg.getByText(/บันทึก|Save|Confirm/i).first();
    if (await save.count()) {
      await save.click({ timeout: 5000 });
      await sleep(2000);
      step('saved');
    } else {
      step('no-save-button');
      await page.keyboard.press('Escape');
    }
  } catch (e) {
    step('error', { error: String(e).slice(0, 200) });
    await page.keyboard.press('Escape').catch(() => {});
  }
}

async function main() {
  writeFileSync(STATE_FILE, '');
  log('start', { cdp: CDP_URL, notebook: NOTEBOOK_URL.slice(0, 60), gpu_type: GPU_TYPE || 'default' });

  // Timer-driven lane (colab-t4-connect.timer): when a fresh managed GPU
  // runtime is already registered, skip the whole connect dance but still
  // drop the armed auto-queue request — that is what lets packs submitted
  // while the VM sits warm get drained on the next timer tick. The request
  // is lease-idempotent; an empty queue just boots the runner to
  // QUEUE-DRAINED and exits.
  const already = freshBootId();
  if (already) {
    log('already-fresh', { boot_id: already.slice(0, 8) });
    laneHealth('ok', { reason: 'already-fresh' });
    await maybeAutoQueue();
    process.exit(0);
  }

  const browser = await chromium.connectOverCDP(CDP_URL);
  const ctx = browser.contexts()[0];
  const page = await findColabPage(ctx);
  await maybeSetRuntimeType(page);

  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    let st = await pageState(page);
    log('state', { attempt, ...st });

    // Auth-expired circuit breaker (OPS-3181): a full-page redirect to
    // accounts.google.com means every click below lands on a login form —
    // bail immediately instead of burning MAX_ATTEMPTS. The lane-health
    // record lets the arbiter back off until a human re-signs-in.
    if (st.login) {
      log('auth-expired', { attempt, url: st.url });
      laneHealth('auth-expired', { error: 'google sign-in redirect' });
      await browser.close();
      process.exit(4);
    }

    // Blocked by a dialog? Handle it first.
    if (st.dialog) {
      const d = await dismissDialog(page, st.dialog);
      log('dialog', { action: d, text: st.dialog.slice(0, 100) });
      if (d === 'no-gpu-backend') { await sleep(RETRY_S * 1000); continue; }
      await sleep(2000); continue;
    }

    const k = st.kernel;
    if (k === 'connected' || k === 'idle' || k === 'busy') {
      // Already connected — go run cell 1.
    } else if (/allocating|connecting/.test(k)) {
      // allocation in progress — poll
      const deadline = Date.now() + ALLOC_MAX_S * 1000;
      let done = false;
      while (Date.now() < deadline && !done) {
        await sleep(ALLOC_POLL_S * 1000);
        st = await pageState(page);
        if (st.dialog) {
          const d = await dismissDialog(page, st.dialog);
          log('dialog', { action: d });
          if (d === 'no-gpu-backend') break; // retry whole attempt
        }
        if (/connected|idle|busy/.test(st.kernel)) done = true;
        else if (!/allocating|connecting/.test(st.kernel)) break;
      }
      if (!done) { log('alloc-timeout', { attempt }); await sleep(RETRY_S * 1000); continue; }
    } else {
      // disconnected — click connect
      const how = await clickConnect(page);
      log('connect-click', { attempt, how });
      await sleep(ALLOC_POLL_S * 1000);
      continue;
    }

    // connected — run cell 1 once per attempt
    const r1 = await runCell1(page);
    log('cell1', { attempt, ...{ ok: r1.ok, gpu: r1.gpu, error: r1.error } });
    if (r1.ok) {
      log('SUCCESS', { attempt, tail: (r1.tail || '').slice(-200) });
      laneHealth('ok');
      const aq = await maybeAutoQueue();
      // Warm-window keep-alive only when a queue request actually went
      // out — a refused/disarmed connect shouldn't pin the GPU.
      if (aq && !['refused', 'error'].includes(aq.status)) {
        await runKeepAliveCell(page);
      }
      await browser.close();
      process.exit(0);
    }
    if (r1.gpu === false) {
      log('cpu-fallback', { attempt });
      await disconnect(page);
      await sleep(RETRY_S * 1000);
      continue;
    }
    // cell1 error/timeout — retry connect next round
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
