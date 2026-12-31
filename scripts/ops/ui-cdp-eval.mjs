#!/usr/bin/env node
/**
 * ui-cdp-eval.mjs — Zero-dependency headless Chrome UX/UI evaluator.
 *
 * Uses Node's built-in WebSocket + fetch against chrome-cdp-headless.service
 * (default http://127.0.0.1:9222) to capture screenshots, DOM/overflow metrics,
 * console errors, and uncaught exceptions across viewports.
 *
 * Usage:
 *   node scripts/ops/ui-cdp-eval.mjs --url http://127.0.0.1:8088/apps/board/
 *   node scripts/ops/ui-cdp-eval.mjs --board-preview --out /tmp/board-eval
 *   node scripts/ops/ui-cdp-eval.mjs --board-preview --offline --viewports 1440x900,1024x768,390x844
 *   node scripts/ops/ui-cdp-eval.mjs --help
 */

import fs from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(__dirname, '../..');

const HELP = `Usage: node scripts/ops/ui-cdp-eval.mjs [options]

Options:
  --url <url>             Evaluate an existing HTTP/HTTPS URL
  --board-preview         Render scripts/render-board2.py (board4) into a temp dir,
                          serve on localhost, and run Fleet/Lanes/Modal checks
  --api <url>             board-api base for --board-preview live snapshots
                          (default: https://idc03.taila0626a.ts.net:10000)
  --offline               Skip live board-api fetches in --board-preview
  --cdp <url>             Chrome DevTools HTTP base (default: http://127.0.0.1:9222)
  --viewports <list>      Comma-separated WxH list (default: 1440x900,1024x768,390x844)
  --out <dir>             Screenshot output directory (default: /tmp/ui-cdp-eval-<ts>)
  --no-fail-on-error      Always exit 0 even if errors/assertions fail
  --help, -h              Show this help text
`;

function parseArgs(argv) {
  const opts = {
    url: '',
    boardPreview: false,
    api: 'https://idc03.taila0626a.ts.net:10000',
    offline: false,
    cdp: 'http://127.0.0.1:9222',
    viewports: '1440x900,1024x768,390x844',
    out: '',
    failOnError: true,
    help: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--help' || a === '-h') opts.help = true;
    else if (a === '--board-preview') opts.boardPreview = true;
    else if (a === '--offline') opts.offline = true;
    else if (a === '--no-fail-on-error') opts.failOnError = false;
    else if (a === '--url') opts.url = argv[++i] || '';
    else if (a === '--api') opts.api = argv[++i] || opts.api;
    else if (a === '--cdp') opts.cdp = argv[++i] || opts.cdp;
    else if (a === '--viewports') opts.viewports = argv[++i] || opts.viewports;
    else if (a === '--out') opts.out = argv[++i] || '';
    else throw new Error(`Unknown option: ${a}`);
  }
  return opts;
}

function parseViewports(spec) {
  return spec.split(',').map(s => s.trim()).filter(Boolean).map(s => {
    const m = s.match(/^(\d+)x(\d+)$/i);
    if (!m) throw new Error(`Invalid viewport: ${s} (expected WxH)`);
    return { label: `${m[1]}x${m[2]}`, width: Number(m[1]), height: Number(m[2]) };
  });
}

function fetchJsonInsecure(urlStr, timeoutMs = 10000) {
  return new Promise((resolve, reject) => {
    const mod = urlStr.startsWith('https:') ? https : http;
    const req = mod.get(urlStr, { rejectUnauthorized: false, timeout: timeoutMs }, res => {
      let body = '';
      res.on('data', chunk => { body += chunk; });
      res.on('end', () => {
        if (res.statusCode >= 400) return reject(new Error(`HTTP ${res.statusCode}`));
        try { resolve(JSON.parse(body)); } catch (e) { reject(e); }
      });
    });
    req.on('error', reject);
    req.on('timeout', () => req.destroy(new Error('timeout')));
  });
}

async function buildBoardPreview(dir, apiBase, offline) {
  fs.mkdirSync(dir, { recursive: true });
  let q = { ok: true, hosts: {}, queued: [], claimed: [], human_waiting: [] };
  let dl = { ok: true, cap: 3, effective_cap: 1, inflight: 0, would_deny: 'daily_cap',
             retry_after_s: 50400, stats: { today: '2026-12-31', days: { '2026-12-31': { rate_limits: 6 } } }, leases: [] };
  let br = { ok: true, families: {} };
  let hlth = { ok: true, uptime_s: 600 };
  let fv = { ok: true, age_s: 120, stale_after_s: 93600, stale: false, hosts: {} };

  if (!offline) {
    const base = apiBase.replace(/\/$/, '');
    const results = await Promise.allSettled([
      fetchJsonInsecure(`${base}/queue`),
      fetchJsonInsecure(`${base}/devin-lane`),
      fetchJsonInsecure(`${base}/brake`),
      fetchJsonInsecure(`${base}/health`),
      fetchJsonInsecure(`${base}/fleet-vitals`),
    ]);
    if (results[0].status === 'fulfilled') q = results[0].value;
    if (results[1].status === 'fulfilled') dl = results[1].value;
    if (results[2].status === 'fulfilled') br = results[2].value;
    if (results[3].status === 'fulfilled') hlth = results[3].value;
    if (results[4].status === 'fulfilled') fv = results[4].value;
  }

  // Ensure tony-dell shows representative antigravity meta even if board-api hasn't reloaded yet.
  q.hosts = q.hosts || {};
  const td = q.hosts['tony-dell'] || (q.hosts['tony-dell'] = {
    age_s: 12, stale: false, active: [], avail: 'ok', avail_reason: '',
  });
  if (!td.meta || !Object.keys(td.meta).length) {
    td.meta = {
      cap: 2,
      remote_cap: 6,
      lanes: {
        antigravity: { ok: true, enabled: true, auth: 'api_key', model: 'gemini-4-hydrogen-high' },
        opencode: { ok: true },
        devin: { ok: true },
        claude: { ok: false, enabled: true, hold: true },
      },
    };
    td.active = [{ id: 'agy-pilot-card', unit: 'devin-task-agy-pilot', at: Math.floor(Date.now() / 1000) - 90, ex: 'antigravity' }];
  }

  const cards = [
    {
      id: 'agy-pilot-card', ref: 'OPS-4001', title: 'Antigravity pilot — verify fleet panel badge',
      column: 'doing', priority: 'high', updated: '2026-12-31 10:00',
      brief: 'Pilot card executing on tony-dell via agy-dispatch.',
      action: { type: 'dispatch', status: 'running', executor: 'antigravity', model: 'gemini-4-hydrogen-high', runner: 'tony-dell' },
      comms: [],
    },
    {
      id: 'agy-queued-demo', ref: 'OPS-4002', title: 'Queued Antigravity task (click ✦ agy pill to filter)',
      column: 'backlog', priority: 'medium', updated: '2026-12-31 09:58',
      brief: 'Shows cyan ✦ badge and executor filter behavior.',
      spec: 'Run a bounded verified task.',
      action: { type: 'dispatch', status: 'queued', executor: 'antigravity' },
      comms: [],
    },
    {
      id: 'oc-queued-demo', ref: 'OPS-4003', title: 'OpenCode staged report card',
      column: 'backlog', priority: 'low', updated: '2026-12-31 09:50',
      action: { type: 'dispatch', status: 'queued', executor: 'opencode' },
      comms: [],
    },
    {
      id: 'claude-queued-demo', ref: 'OPS-4004', title: 'Claude verify_only card',
      column: 'backlog', priority: 'medium', updated: '2026-12-31 09:45',
      action: { type: 'dispatch', status: 'queued', executor: 'claude' },
      comms: [],
    },
    {
      id: 'devin-queued-demo', ref: 'OPS-4005', title: 'Devin default dispatch card',
      column: 'backlog', priority: 'medium', updated: '2026-12-31 09:40',
      action: { type: 'dispatch', status: 'queued', executor: 'devin', lane: 'free_lane' },
      comms: [],
    },
    {
      id: 'idle-pick-demo', ref: 'OPS-4006', title: 'Idle dispatchable card (open to pick executor)',
      column: 'backlog', priority: 'high', updated: '2026-12-31 10:01',
      brief: 'Click to inspect the .ex-pick executor dropdown next to ▶ Start.',
      spec: 'Smoke test spec.',
      action: { type: 'dispatch', status: 'idle' },
      comms: [],
    },
  ];
  q.queued = [
    { pos: 1, id: 'agy-queued-demo', ref: 'OPS-4002', action: { type: 'dispatch', executor: 'antigravity' }, eligible: ['tony-dell'], blocked: {} },
    { pos: 2, id: 'oc-queued-demo', ref: 'OPS-4003', action: { type: 'dispatch', executor: 'opencode' }, eligible: ['idc02', 'con01', 'tony-dell'], blocked: {} },
    { pos: 3, id: 'claude-queued-demo', ref: 'OPS-4004', action: { type: 'dispatch', executor: 'claude' }, eligible: [], blocked: { 'tony-dell': 'claude billing hold' } },
    { pos: 4, id: 'devin-queued-demo', ref: 'OPS-4005', action: { type: 'dispatch', executor: 'devin', lane: 'free_lane' }, eligible: ['idc02'], blocked: {} },
    ...(q.queued || []).slice(0, 10),
  ];

  const cols = [
    { id: 'lab', label: 'Lab' },
    { id: 'backlog', label: 'Backlog' },
    { id: 'doing', label: 'Doing' },
    { id: 'review', label: 'Review' },
    { id: 'done', label: 'Done' },
  ];

  const pyScript = `
import importlib.util, json, sys
from pathlib import Path
rb2_path, out_html, cols_json, cards_json, lanes_json = sys.argv[1:6]
spec = importlib.util.spec_from_file_location("rb2", rb2_path)
rb2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb2)
cols = json.loads(cols_json)
cards = json.loads(cards_json)
data = {"generated": "preview", "page_version": "preview", "columns": cols, "cards": cards}
html = (rb2.PAGE
    .replace("__B3__", "1")
    .replace("__B4__", "1")
    .replace("__B4_BLOCK__", rb2.B4_BLOCK_JS)
    .replace("__DATA__", json.dumps(data))
    .replace("__COLS__", json.dumps(cols))
    .replace("__COLUMNS__", json.dumps(cols))
    .replace("__GEN__", "preview")
    .replace("__GENERATED__", "preview")
    .replace("__VER__", "preview")
    .replace("__PAGE_VER__", "preview")
    .replace("__API__", "")
    .replace("__POLL__", "300000")
    .replace("__POLL_SECONDS__", "300")
    .replace("__ARCHIVE_URL__", "#"))
html = html.replace("pollLanes(); setInterval(pollLanes, 30000);",
    "lanesData = " + lanes_json + "; renderBoard(); renderLanes(); renderFleet();")
Path(out_html).write_text(html, encoding="utf-8")
`;

  const lanesState = { q, dl, br, hlth, locks: { held_now: {} }, fv, err: 0 };
  const outHtml = path.join(dir, 'index.html');
  execFileSync('python3', [
    '-c', pyScript,
    path.join(REPO, 'scripts/render-board2.py'),
    outHtml,
    JSON.stringify(cols),
    JSON.stringify(cards),
    JSON.stringify(lanesState),
  ], { stdio: 'inherit' });
  fs.writeFileSync(path.join(dir, 'ver.txt'), 'preview\n');
  fs.writeFileSync(path.join(dir, 'cards.json'), JSON.stringify({ ok: true, cards, truncated: false }));
  fs.writeFileSync(path.join(dir, 'close-assessments.json'), JSON.stringify({ assessments: {}, suggestions: {} }));
  return dir;
}

function startStaticServer(dir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const reqPath = (req.url || '/').split('?')[0];
      const filePath = path.join(dir, reqPath === '/' ? 'index.html' : reqPath);
      if (!filePath.startsWith(dir) || !fs.existsSync(filePath)) {
        res.writeHead(404); res.end('not found'); return;
      }
      const ext = path.extname(filePath);
      const mime = ext === '.html' ? 'text/html; charset=utf-8' : ext === '.json' ? 'application/json' : 'text/plain';
      res.writeHead(200, { 'Content-Type': mime });
      fs.createReadStream(filePath).pipe(res);
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, url: `http://127.0.0.1:${addr.port}/index.html` });
    });
  });
}

async function runEval(targetUrl, opts) {
  const cdpBase = opts.cdp.replace(/\/$/, '');
  const outDir = opts.out || path.join('/tmp', `ui-cdp-eval-${Date.now()}`);
  fs.mkdirSync(outDir, { recursive: true });
  const viewports = parseViewports(opts.viewports);

  const created = await (await fetch(`${cdpBase}/json/new?${encodeURIComponent(targetUrl)}`, { method: 'PUT' })).json();
  const ws = new WebSocket(created.webSocketDebuggerUrl);
  let seq = 0;
  const pending = new Map();
  const consoleErrors = [];
  const exceptions = [];

  ws.onmessage = ev => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) rej(new Error(JSON.stringify(msg.error)));
      else res(msg.result);
    } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
      consoleErrors.push(msg.params.args.map(a => a.value ?? a.description).join(' '));
    } else if (msg.method === 'Runtime.exceptionThrown') {
      const ex = msg.params.exceptionDetails;
      exceptions.push(`${ex.text} ${ex.exception?.description || ''}`.trim());
    }
  };
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });

  const send = (method, params = {}) => new Promise((res, rej) => {
    const id = ++seq;
    pending.set(id, { res, rej });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const evalJs = async expression => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text);
    return r.result.value;
  };
  const snap = async filename => {
    const r = await send('Page.captureScreenshot', { format: 'png' });
    const full = path.join(outDir, filename);
    fs.writeFileSync(full, Buffer.from(r.data, 'base64'));
    return full;
  };

  const report = { url: targetUrl, outDir, viewports: {}, interactive: null, consoleErrors, exceptions, ok: true };
  try {
    await send('Runtime.enable');
    await send('Page.enable');
    await send('Network.enable');
    await send('Network.setCacheDisabled', { cacheDisabled: true });

    for (let i = 0; i < viewports.length; i++) {
      const vp = viewports[i];
      await send('Emulation.setDeviceMetricsOverride', {
        width: vp.width, height: vp.height, deviceScaleFactor: 1, mobile: vp.width <= 480,
      });
      if (i === 0) {
        await send('Page.navigate', { url: targetUrl });
        await new Promise(r => setTimeout(r, 1500));
      } else {
        await new Promise(r => setTimeout(r, 350));
      }
      const metrics = await evalJs(`(() => {
        const fp = document.getElementById('fleet-panel');
        const lp = document.getElementById('lanes-panel');
        const tblWrap = fp?.querySelector('table')?.parentElement;
        const doing = fp?.closest('.col');
        const pills = [...document.querySelectorAll('[data-exfilter]')].map(b => ({
          ex: b.dataset.exfilter,
          text: b.innerText.replace(/\\s+/g, ' ').trim(),
          w: Math.round(b.getBoundingClientRect().width),
          clipped: b.scrollWidth > b.clientWidth + 1,
        }));
        return {
          docOverflowX: Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth),
          doingW: doing ? Math.round(doing.getBoundingClientRect().width) : 0,
          fleetOverflowX: tblWrap ? Math.max(0, tblWrap.scrollWidth - tblWrap.clientWidth) : 0,
          tblScrollW: tblWrap?.scrollWidth || 0,
          tblClientW: tblWrap?.clientWidth || 0,
          lanesOverflowX: lp ? Math.max(0, lp.scrollWidth - lp.clientWidth) : 0,
          cardCount: document.querySelectorAll('.card').length,
          agyBadges: document.querySelectorAll('.ex-antigravity').length,
          hasDailyCap: lp ? lp.innerText.includes('daily_cap') : false,
          pills,
        };
      })()`);
      const file = await snap(`vp-${vp.label}.png`);
      report.viewports[vp.label] = { ...metrics, screenshot: file };
    }

    if (opts.boardPreview) {
      await send('Emulation.setDeviceMetricsOverride', {
        width: viewports[0].width, height: viewports[0].height, deviceScaleFactor: 1, mobile: false,
      });
      await new Promise(r => setTimeout(r, 250));
      const filter = await evalJs(`(() => {
        const btn = document.querySelector('[data-exfilter="antigravity"]');
        if (!btn) return { ok: false, reason: 'missing agy pill' };
        const before = document.querySelectorAll('.card').length;
        btn.click();
        const filteredQ = document.getElementById('q')?.value || '';
        const filteredCards = document.querySelectorAll('.card').length;
        const active = document.querySelector('[data-exfilter="antigravity"]')?.classList.contains('on') || false;
        return { ok: filteredQ === 'ex:antigravity' && active && filteredCards > 0 && filteredCards < before, before, filteredQ, filteredCards, active };
      })()`);
      await new Promise(r => setTimeout(r, 200));
      const filteredShot = await snap('interactive-filtered.png');

      const modal = await evalJs(`(() => {
        document.querySelector('[data-exfilter="antigravity"]')?.click();
        const card = document.querySelector('.card[data-id="idle-pick-demo"]');
        if (!card) return { ok: false, reason: 'missing idle-pick-demo' };
        card.click();
        const pick = document.querySelector('#dmodal .ex-pick');
        const options = pick ? [...pick.options].map(o => o.value) : [];
        return {
          ok: !!pick && options.includes('antigravity'),
          modalOpen: !document.getElementById('dmodal')?.classList.contains('hidden'),
          options,
        };
      })()`);
      await new Promise(r => setTimeout(r, 200));
      const modalShot = await snap('interactive-modal.png');
      report.interactive = { filter: { ...filter, screenshot: filteredShot }, modal: { ...modal, screenshot: modalShot } };
      if (!filter.ok || !modal.ok) report.ok = false;
    }

    if (consoleErrors.length || exceptions.length) report.ok = false;
  } finally {
    ws.close();
    await fetch(`${cdpBase}/json/close/${created.id}`).catch(() => {});
  }
  return report;
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.help) {
    process.stdout.write(HELP);
    return;
  }
  if (!opts.url && !opts.boardPreview) {
    throw new Error('Pass either --url <url> or --board-preview (see --help)');
  }

  let serverObj = null;
  let tmpPreview = '';
  try {
    let targetUrl = opts.url;
    if (opts.boardPreview) {
      tmpPreview = fs.mkdtempSync(path.join(os.tmpdir(), 'chaba-board-preview-'));
      await buildBoardPreview(tmpPreview, opts.api, opts.offline);
      serverObj = await startStaticServer(tmpPreview);
      targetUrl = serverObj.url;
    }
    const report = await runEval(targetUrl, opts);
    console.log(JSON.stringify(report, null, 2));
    if (opts.failOnError && !report.ok) process.exitCode = 1;
  } finally {
    if (serverObj) serverObj.server.close();
    if (tmpPreview) fs.rmSync(tmpPreview, { recursive: true, force: true });
  }
}

main().catch(err => {
  console.error(err?.stack || String(err));
  process.exit(1);
});
