#!/usr/bin/env node
/* Extract window.__NUXT__ payload from a saved SET factsheet HTML page.
 *
 * Usage: node nuxt_extract.js <html-file> [out-json]
 * Prints a JSON envelope to stdout (or writes to out-json):
 *   {ok:true,  truncated:false, nuxt:{...}}
 *   {ok:false, truncated:true|false, reason:"..."}
 *
 * The payload is Nuxt 2's devalue IIFE — self-contained JS, evaluated in a
 * vm sandbox. Truncated crawls (WARC cut mid-payload, no closing </script>)
 * are reported, not eval'd.
 */
'use strict';
const fs = require('fs');
const vm = require('vm');

const file = process.argv[2];
const out = process.argv[3];
if (!file) {
  console.error('usage: nuxt_extract.js <html-file> [out-json]');
  process.exit(64);
}
const html = fs.readFileSync(file, 'utf8');
const start = html.indexOf('window.__NUXT__=');
if (start < 0) {
  const res = { ok: false, truncated: false, reason: 'no __NUXT__ payload' };
  emit(res); process.exit(3);
}
const end = html.indexOf('</script>', start);
if (end < 0) {
  const res = { ok: false, truncated: true, reason: 'payload not closed (truncated capture)' };
  emit(res); process.exit(3);
}
const code = html.slice(start, end);
const sandbox = { window: {}, console: { log() {}, warn() {}, error() {} } };
vm.createContext(sandbox);
try {
  vm.runInContext(code, sandbox, { timeout: 30000 });
} catch (e) {
  const res = { ok: false, truncated: false, reason: 'eval failed: ' + e.message };
  emit(res); process.exit(4);
}
const nuxt = sandbox.window && sandbox.window.__NUXT__;
if (!nuxt || typeof nuxt !== 'object') {
  const res = { ok: false, truncated: false, reason: '__NUXT__ not an object' };
  emit(res); process.exit(4);
}
emit({ ok: true, truncated: false, nuxt });
process.exit(0);

function emit(obj) {
  const s = JSON.stringify(obj);
  if (out) {
    fs.writeFileSync(out, s);
  } else {
    // synchronous fd write — process.exit() would truncate async stdout
    fs.writeFileSync(1, s);
  }
}
