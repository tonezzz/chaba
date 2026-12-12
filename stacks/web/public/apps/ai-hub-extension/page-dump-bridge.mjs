// AI Hub page-dump bridge for tony-dell.
// Endpoints: /health, /page-dump, /commands, /commands/ack, /config, /status
// Backward-compatible: /commands/ack accepts {id} (legacy) or {id,status,...}.
import { createServer } from "http";
import { writeFileSync, mkdirSync, readFileSync, existsSync, statSync, readdirSync } from "fs";
import { execFileSync, spawn } from "child_process";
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

// --- extension watchdog ---------------------------------------------------
// The extension's 1-min alarm is its heartbeat: every pollCommands tick it
// GETs /config then /commands. The sweep also GETs /commands, so /config,
// /commands/ack and /page-dump are the reliable extension-alive signals.
// 2026-12-10→12 outage: Chrome was closed ~55h (LXQt session stayed up) —
// not an MV3 suspend — and every sweep exit-3'd. When polls stop AND no
// Chrome browser process exists, relaunch it on the graphical session.
const EXT_DEAD_MS = Number(process.env.EXT_DEAD_MS || 10 * 60 * 1000);
const WD_TICK_MS = Number(process.env.WATCHDOG_TICK_MS || 60 * 1000);
const RELAUNCH_GAP_MS = 10 * 60 * 1000;
const CHROME_BIN = process.env.CHROME_BIN || "/usr/bin/google-chrome";
const SESSION_COMM = new Set([
  "lxqt-session", "gnome-shell", "plasmashell", "xfce4-session",
  "cinnamon", "mate-session", "lxqt-panel",
]);
const SESSION_ENV_KEYS = [
  "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
  "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE", "DESKTOP_SESSION",
  "XDG_CURRENT_DESKTOP",
];
let lastExtensionPoll = Date.now(); // grace period after bridge start
let lastRelaunch = 0;
let relaunchCount = 0;
let wedgedLoggedAt = 0;

function noteExtensionPoll() {
  lastExtensionPoll = Date.now();
}

// Chrome *browser* process = chrome binary argv without --type=; the
// session-restored chrome on tony-dell carries its whole command line in
// argv[0], so normalize NUL-separated argv and the flat-string shape.
function chromeRunning() {
  try {
    for (const pid of readdirSync("/proc")) {
      if (!/^\d+$/.test(pid)) continue;
      let raw;
      try { raw = readFileSync(`/proc/${pid}/cmdline`, "utf8"); } catch { continue; }
      if (!raw) continue;
      const toks = raw.replace(/\0/g, " ").split(/\s+/).filter(Boolean);
      if (!toks.length) continue;
      const a0 = toks[0];
      if (a0.includes("crashpad") || a0.includes("native-messaging")) continue;
      if (!(a0.endsWith("/chrome") || a0.endsWith("google-chrome"))) continue;
      if (toks.some((t) => t.startsWith("--type="))) continue;
      return true;
    }
  } catch {}
  return false;
}

// Borrow DISPLAY/DBUS/etc from the graphical session leader's environ —
// the bridge unit itself has no session env.
function sessionEnv() {
  const env = {};
  try {
    for (const pid of readdirSync("/proc")) {
      if (!/^\d+$/.test(pid)) continue;
      let comm = "";
      try { comm = readFileSync(`/proc/${pid}/comm`, "utf8").trim(); } catch { continue; }
      if (!SESSION_COMM.has(comm)) continue;
      let raw;
      try { raw = readFileSync(`/proc/${pid}/environ`, "utf8"); } catch { continue; }
      for (const item of raw.split("\0")) {
        const eq = item.indexOf("=");
        if (eq < 0) continue;
        const k = item.slice(0, eq);
        if (SESSION_ENV_KEYS.includes(k) && !(k in env)) env[k] = item.slice(eq + 1);
      }
      if (env.DISPLAY) break;
    }
  } catch {}
  return env;
}

function relaunchChrome() {
  const env = sessionEnv();
  if (!env.DISPLAY && !env.WAYLAND_DISPLAY) {
    return { ok: false, skipped: "no graphical session env found" };
  }
  env.DISPLAY = env.DISPLAY || ":0";
  env.XAUTHORITY = env.XAUTHORITY || `${homedir()}/.Xauthority`;
  env.XDG_RUNTIME_DIR = env.XDG_RUNTIME_DIR || `/run/user/${process.getuid()}`;
  env.DBUS_SESSION_BUS_ADDRESS =
    env.DBUS_SESSION_BUS_ADDRESS || `unix:path=${env.XDG_RUNTIME_DIR}/bus`;
  const envArg = Object.entries(env).map(([k, v]) => `${k}=${v}`).join(" ");
  const unit = `aihub-chrome-ensure-${Date.now()}`;
  try {
    execFileSync("systemd-run", [
      "--user", `--unit=${unit}`, "--collect",
      "-p", "Type=simple", "-p", "Restart=on-failure", "-p", "RestartSec=10",
      "-p", "StartLimitIntervalSec=300", "-p", "StartLimitBurst=3",
      "-p", `Environment=${envArg}`,
      "--", CHROME_BIN, "--profile-directory=Default",
    ], { timeout: 20000 });
    return { ok: true, via: "systemd-run", unit };
  } catch (e) {
    // Last resort: setsid detach — dies with this service's cgroup, but
    // the next watchdog tick relaunches if chrome is still absent.
    try {
      const flat = Object.entries(env).map(([k, v]) => `${k}=${v}`);
      const child = spawn("setsid",
        ["-f", "env", ...flat, CHROME_BIN, "--profile-directory=Default"],
        { detached: true, stdio: "ignore" });
      child.unref();
      return { ok: true, via: "setsid", warn: String(e.message || e).slice(0, 200) };
    } catch (e2) {
      return { ok: false, error: String(e2.message || e2).slice(0, 200) };
    }
  }
}

function watchdogTick() {
  try {
    const now = Date.now();
    const extAlive = now - lastExtensionPoll < EXT_DEAD_MS;
    if (extAlive) return;
    if (chromeRunning()) {
      // Browser alive but extension silent — wedged SW or disabled ext.
      // Can't fix from here; the sweep's exit-3 is the alert signal.
      if (now - wedgedLoggedAt > 3600e3) {
        wedgedLoggedAt = now;
        console.log(new Date().toISOString(), "watchdog: chrome up but extension silent",
          JSON.stringify({ lastExtensionPoll: new Date(lastExtensionPoll).toISOString() }));
      }
      return;
    }
    if (now - lastRelaunch < RELAUNCH_GAP_MS) return;
    lastRelaunch = now;
    const r = relaunchChrome();
    if (r.ok) relaunchCount += 1;
    console.log(new Date().toISOString(), "watchdog: chrome absent — relaunch",
      JSON.stringify(r));
  } catch (e) {
    console.log(new Date().toISOString(), "watchdog error:", e.message);
  }
}
setInterval(watchdogTick, WD_TICK_MS);

createServer((req, res) => {
  console.log(new Date().toISOString(), req.method, req.url);
  if (req.method === "GET" && req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: true, service: "ai-hub-page-dump-bridge", startedAt, now: new Date().toISOString() }));
    return;
  }

  if (req.method === "POST" && req.url === "/page-dump") {
    noteExtensionPoll();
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
    noteExtensionPoll();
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
    noteExtensionPoll(); // extension-only endpoint — the heartbeat signal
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
      watchdog: {
        lastExtensionPoll: new Date(lastExtensionPoll).toISOString(),
        extensionAlive: Date.now() - lastExtensionPoll < EXT_DEAD_MS,
        chromeRunning: chromeRunning(),
        deadAfterMs: EXT_DEAD_MS,
        tickMs: WD_TICK_MS,
        relaunches: relaunchCount,
      },
    }, null, 2));
    return;
  }

  res.writeHead(404, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ ok: false, error: "not found" }));
}).listen(PORT, "127.0.0.1", () =>
  console.log(`page-dump bridge listening on 127.0.0.1:${PORT}`));
