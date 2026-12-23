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
    };
  }).catch(e => ({ kernel: 'eval-err', btn: '', dialog: '', url: '', err: String(e).slice(0, 80) }));
}

async function findColabPage(ctx) {
  let page = ctx.pages().find(p => p.url().startsWith('https://colab.research.google.com'));
  if (!page) {
    page = await ctx.newPage();
    await page.goto(NOTEBOOK_URL, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await sleep(12000);
  }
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
      if (all[i].executionCountStatus === undefined) continue; // markdown
      const txt = (all[i].cellContentsDiv?.innerText || '');
      out.push({ i, keepalive: /while True/.test(txt) });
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
    let done = false, tail = '';
    while (Date.now() < deadline && !done) {
      await sleep(10000);
      const st = await page.evaluate((i) => {
        const c = window.colab.global.notebook.cells[i];
        const running = c.isRunning ? c.isRunning() : false;
        const txt = (c.cellContentsDiv?.innerText || '').replace(/\s+/g, ' ');
        return { running, tail: txt.slice(-400) };
      }, i).catch(() => ({ running: true, tail: '' }));
      tail = st.tail;
      if (!st.running) {
        if (/error|traceback|exception|failed/i.test(tail) && !/error_handler|0 error/i.test(tail)) {
          return { ok: false, error: `cell ${i} failed`, tail };
        }
        done = true;
      }
    }
    if (!done) return { ok: false, error: `cell ${i} timeout`, tail };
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

async function main() {
  writeFileSync(STATE_FILE, '');
  log('start', { cdp: CDP_URL, notebook: NOTEBOOK_URL.slice(0, 70) });
  const browser = await chromium.connectOverCDP(CDP_URL);
  const ctx = browser.contexts()[0];
  const page = await findColabPage(ctx);

  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    let st = await pageState(page);
    log('state', { attempt, ...st });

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

    // connected — GPU guard then run all cells once per attempt
    if (!(await gpuPresent(page))) {
      log('cpu-fallback', { attempt });
      await page.keyboard.press('Escape');
      await sleep(RETRY_S * 1000);
      continue;
    }
    const cells = await runAllCells(page);
    log('cells', { attempt, ...cells });
    if (!cells.ok) { await sleep(RETRY_S * 1000); continue; }

    // verify window: ollama pull + tunnel bring-up can take a while
    const vdeadline = Date.now() + VERIFY_S * 1000;
    while (Date.now() < vdeadline) {
      const models = await tunnelLive();
      if (models) {
        log('SUCCESS', { attempt, models });
        await browser.close();
        process.exit(0);
      }
      await sleep(30000);
    }
    log('verify-timeout', { attempt });
    await sleep(RETRY_S * 1000);
  }
  log('GAVE-UP', { attempts: MAX_ATTEMPTS });
  await browser.close();
  process.exit(2);
}

main().catch(e => { log('FATAL', { error: String(e).slice(0, 300) }); process.exit(3); });
