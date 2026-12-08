// AI Hub page-dump bridge for tony-dell.
// Endpoints: /health, /page-dump, /commands, /commands/ack, /config, /status
// Backward-compatible: /commands/ack accepts {id} (legacy) or {id,status,...}.
import { createServer } from "http";
import { writeFileSync, mkdirSync, readFileSync, existsSync, statSync, readdirSync } from "fs";
import { homedir } from "os";
import { createHash } from "crypto";

const PORT = Number(process.env.PORT || 9876);
const DIR = `${homedir()}/.local/ai-hub/page-dumps`;
const CMD_FILE = `${homedir()}/.local/ai-hub/commands.json`;
const RESULTS_FILE = `${homedir()}/.local/ai-hub/command-results.json`;
const CONFIG_FILE = `${homedir()}/.local/ai-hub/config.json`;
const DEDUP_WINDOW_MS = Number(process.env.DEDUP_WINDOW_MS || 10 * 60 * 1000); // 10 min
const startedAt = new Date().toISOString();
const recentDumpsByUrl = new Map(); // url -> {hash, path, receivedAt, ts}
const commandState = new Map(); // id -> {seenAt, ackedAt, result}

function readJson(path, fallback) {
  try { return JSON.parse(readFileSync(path, "utf8")); } catch { return fallback; }
}
function writeJson(path, obj) {
  mkdirSync(path.substring(0, path.lastIndexOf("/")), { recursive: true });
  writeFileSync(path, JSON.stringify(obj, null, 2));
}
function normalizeTextForHash(text) {
  return String(text || "").replace(/\s+/g, " ").trim().slice(0, 200000);
}
function contentHash(url, text, html) {
  const h = createHash("sha256");
  h.update(String(url || ""));
  h.update("\n");
  h.update(normalizeTextForHash(text || html || ""));
  return h.digest("hex");
}
function loadResults() {
  const d = readJson(RESULTS_FILE, { results: [] });
  return Array.isArray(d.results) ? d.results : [];
}
function saveResult(result) {
  const results = loadResults();
  const idx = results.findIndex((r) => r && r.id === result.id);
  if (idx >= 0) results[idx] = { ...results[idx], ...result };
  else results.push(result);
  // keep last 200
  const trimmed = results.slice(-200);
  writeJson(RESULTS_FILE, { results: trimmed });
}
function listRecentDumps(limit = 20) {
  try {
    const files = readdirSync(DIR).filter((f) => f.endsWith(".json")).sort().slice(-limit);
    const out = [];
    for (const f of files.reverse()) {
      try {
        const d = JSON.parse(readFileSync(`${DIR}/${f}`, "utf8"));
        out.push({ file: `${DIR}/${f}`, receivedAt: d.receivedAt, url: d.url, title: d.title, slug: d.slug });
      } catch {}
    }
    return out;
  } catch { return []; }
}

createServer((req, res) => {
  console.log(new Date().toISOString(), req.method, req.url);
  if (req.method === "GET" && req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: true, service: "ai-hub-page-dump-bridge", startedAt, now: new Date().toISOString() }));
    return;
  }

  if (req.method === "POST" && req.url === "/page-dump") {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      try {
        const d = JSON.parse(body);
        if (typeof d.text !== "string" && typeof d.html !== "string") {
          throw new Error("Expected text or html");
        }
        const now = Date.now();
        const receivedAt = new Date(now).toISOString();
        const url = String(d.url || "");
        const hash = contentHash(url, d.text, d.html);
        const prev = recentDumpsByUrl.get(url);
        if (prev && prev.hash === hash && (now - prev.ts) < DEDUP_WINDOW_MS && existsSync(prev.path)) {
          res.writeHead(200, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ ok: true, deduped: true, path: prev.path, receivedAt: prev.receivedAt, url }));
          return;
        }
        const ts = receivedAt.replace(/[:.]/g, "-");
        const slug = String(d.title || d.url || "page").replace(/[^a-z0-9]+/gi, "_").slice(0, 40);
        mkdirSync(DIR, { recursive: true });
        const path = `${DIR}/${ts}_${slug}.json`;
        writeFileSync(path, JSON.stringify({ receivedAt, ...d }, null, 2));
        recentDumpsByUrl.set(url, { hash, path, receivedAt, ts: now });
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: true, deduped: false, path, receivedAt, url }));
      } catch (e) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: e.message }));
      }
    });
    return;
  }

  if (req.method === "GET" && req.url === "/commands") {
    const d = readJson(CMD_FILE, { commands: [] });
    const cmds = Array.isArray(d.commands) ? d.commands : [];
    const now = new Date().toISOString();
    for (const c of cmds) {
      if (c && c.id && !commandState.has(c.id)) commandState.set(c.id, { seenAt: now });
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ commands: cmds }));
    return;
  }

  if (req.method === "POST" && req.url === "/commands/ack") {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      try {
        const ack = JSON.parse(body || "{}");
        const id = ack.id;
        if (!id) throw new Error("id required");
        const d = readJson(CMD_FILE, { commands: [] });
        const cmds = Array.isArray(d.commands) ? d.commands : [];
        const found = cmds.find((c) => c && c.id === id) || null;
        d.commands = cmds.filter((c) => c && c.id !== id);
        writeJson(CMD_FILE, d);
        // eval_js/click/fill results ride the ack as `data` — cap the stored
        // copy so large page dumps can't bloat command-results.json.
        let data = ack.data !== undefined ? ack.data : null;
        try {
          if (data !== null && JSON.stringify(data).length > 65536) {
            data = { __truncated: true, preview: JSON.stringify(data).slice(0, 60000) };
          }
        } catch {}
        const now = new Date().toISOString();
        const result = {
          id,
          status: ack.status || "acked",
          ok: ack.ok !== undefined ? !!ack.ok : ack.status ? ack.status === "ok" || ack.status === "deduped" : true,
          command: found,
          dump_path: ack.dump_path || ack.path || null,
          receivedAt: ack.receivedAt || null,
          url: ack.url || found?.url || null,
          error: ack.error || null,
          data,
          tab_id: ack.tab_id !== undefined ? ack.tab_id : null,
          ackedAt: now,
        };
        commandState.set(id, { ...(commandState.get(id) || {}), ackedAt: now, result });
        saveResult(result);
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: true, result }));
      } catch (e) {
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ ok: false, error: e.message }));
      }
    });
    return;
  }

  if (req.method === "GET" && req.url === "/config") {
    const cfg = readJson(CONFIG_FILE, {});
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify(cfg));
    return;
  }

  if (req.method === "GET" && req.url === "/status") {
    const d = readJson(CMD_FILE, { commands: [] });
    const cmds = Array.isArray(d.commands) ? d.commands : [];
    const results = loadResults().slice(-20).reverse();
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({
      ok: true,
      service: "ai-hub-page-dump-bridge",
      startedAt,
      now: new Date().toISOString(),
      pid: process.pid,
      port: PORT,
      dumpsDir: DIR,
      pendingCommands: cmds,
      recentResults: results,
      recentDumps: listRecentDumps(10),
      dedupWindowMs: DEDUP_WINDOW_MS,
    }, null, 2));
    return;
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ ok: false, error: "not found" }));
}).listen(PORT, "127.0.0.1", () =>
  console.log(`page-dump bridge listening on 127.0.0.1:${PORT}`));
