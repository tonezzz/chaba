#!/usr/bin/env node
// Periodic snapshot of mcp-health status without desktop notifications.
// Spawns mcp-health via the SSH wrapper, calls check_health (the only tool
// that writes health_checks rows — get_health_status is a pure read of
// whatever the last interactive check left behind; AUD-0130), logs to file,
// verifies row freshness afterwards, and posts to the focus inbox via
// board-api only when something is failing or the pipeline is stale.
import { spawn } from "child_process";
import { mkdirSync, readFileSync, writeFileSync } from "fs";
import { dirname, join } from "path";
import { fileURLToPath } from "url";

const __dirname = dirname(fileURLToPath(import.meta.url));
// This unit runs on exec-role checkouts where focus-inbox file writes can
// never commit — findings go through board-api POST /inbox instead
// (card exec-checkout-generated-writes-focus-inb-da698a).
const LOG_DIR = "/home/tony/CascadeProjects/chaba/logs";
const LOG_FILE = join(LOG_DIR, "mcp-health-snapshot.log");
const BOARD_API = (process.env.BOARD_API ||
  "https://idc03.taila0626a.ts.net:10000").replace(/\/+$/, "");
// MCP_HEALTH_WRAPPER overrides the SSH wrapper (testing/ops).
const WRAPPER = process.env.MCP_HEALTH_WRAPPER ||
  "/home/tony/.config/devin/mcp-scripts/mcp-health-ssh.sh";
const STATE_FILE = "/home/tony/.local/state/mcp-health-snapshot.json";
const ALERT_REPEAT_MS = 6 * 3600 * 1000;
// health_checks rows must be younger than ~2x the 15min cadence; anything
// older means the writer side of the pipeline is dead again (AUD-0130).
const FRESHNESS_MAX_AGE_MS = 45 * 60 * 1000;

mkdirSync(LOG_DIR, { recursive: true });
mkdirSync(dirname(STATE_FILE), { recursive: true });

function lastAlertAt(kind) {
  try {
    return JSON.parse(readFileSync(STATE_FILE, "utf8"))[kind] || 0;
  } catch {
    return {};
  }
}

function markAlerted(kind) {
  let state = {};
  try {
    state = JSON.parse(readFileSync(STATE_FILE, "utf8")) || {};
  } catch { /* first write */ }
  state[kind] = Date.now();
  try {
    writeFileSync(STATE_FILE, JSON.stringify(state));
  } catch (e) {
    log(`state write failed: ${e.message}`);
  }
}

function lastAlertAt() {
  return readState().at || 0;
}

function markAlerted() {
  writeState({ at: Date.now() });
}

function lastFullCheckAt() {
  return readState().full_at || 0;
}

function markFullCheck() {
  writeState({ full_at: Date.now() });
}

function log(message) {
  const line = `${new Date().toISOString()} ${message}`;
  console.error(line);
  writeFileSync(LOG_FILE, line + "\n", { flag: "a" });
}

function send(proc, msg) {
  proc.stdin.write(JSON.stringify(msg) + "\n");
}

function callTool(proc, id, name, args = {}) {
  send(proc, {
    jsonrpc: "2.0",
    id,
    method: "tools/call",
    params: { name, arguments: args },
  });
}

async function runSnapshot() {
  const proc = spawn(WRAPPER, [], { stdio: ["pipe", "pipe", "pipe"] });
  let buffer = "";
  let requestId = 1;

  const pending = new Map();
  const results = [];

  proc.stdout.on("data", (data) => {
    buffer += data.toString("utf8");
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.trim()) continue;
      try {
        const msg = JSON.parse(line);
        if (msg.id !== undefined && pending.has(msg.id)) {
          const { resolve } = pending.get(msg.id);
          pending.delete(msg.id);
          resolve(msg);
        } else if (msg.method === "ping" && msg.id !== undefined) {
          send(proc, { jsonrpc: "2.0", id: msg.id, result: {} });
        } else if (msg.method) {
          // Ignore server notifications
        }
      } catch (e) {
        log(`JSON parse error: ${e.message}`);
      }
    }
  });

  proc.stderr.on("data", (data) => {
    const txt = data.toString("utf8").trim();
    if (txt) log(`server: ${txt}`);
  });

  const request = (name, args = {}, timeoutMs = 120000) =>
    new Promise((resolve, reject) => {
      const id = requestId++;
      pending.set(id, { resolve, reject });
      callTool(proc, id, name, args);
      setTimeout(() => {
        if (pending.has(id)) {
          pending.delete(id);
          reject(new Error(`Timeout waiting for ${name}`));
        }
      }, timeoutMs);
    });

  try {
    send(proc, {
      jsonrpc: "2.0",
      id: requestId++,
      method: "initialize",
      params: {
        protocolVersion: "2024-11-05",
        capabilities: {},
        clientInfo: { name: "mcp-health-snapshot", version: "1.0" },
      },
    });

    // Wait briefly for initialize to be acknowledged before making calls
    await new Promise((r) => setTimeout(r, 500));

    // check_health is the only tool that writes health_checks; ~60s for the
    // full 132-service sweep, so give it headroom over the default timeout.
    const result = await request("check_health", {}, 300000);
    if (result.error) {
      throw new Error(result.error.message);
    }

    const text = result.result?.content?.[0]?.text;
    if (!text) {
      throw new Error("No text content in response");
    }

    const status = JSON.parse(text);
    if (mode === "full") markFullCheck();
    const { healthy, degraded, error, unknown, total } = status.summary || {};
    log(
      `summary total=${total} healthy=${healthy} degraded=${degraded} error=${error} unknown=${unknown}`
    );

    const categories = status.services_by_category || {};
    const allServices = Object.values(categories).flat();
    const failing = allServices.filter((s) => s.status !== "healthy" && s.status !== "intentional");

    if (failing.length > 0) {
      log(`failing services: ${failing.map((s) => s.service).join(", ")}`);
      if (Date.now() - lastAlertAt("failing") < ALERT_REPEAT_MS) {
        log("alert suppressed — posted within the last 6h");
      } else {
      const text = failing.map((s) =>
        `- ${s.category} / ${s.service}: ${s.status}` +
        (s.error ? ` - ${s.error}` : "")).join("\n");
      const body = {
        text: `mcp-health snapshot: ${failing.length} service(s) not healthy\n${text}`,
        label: `mcp-health: ${failing.length} failing`,
        priority: "high",
        tags: ["health", "monitoring", "snapshot", "mcp-health"],
        owner: "tony",
        session: "mcp-health-snapshot",
        subtasks: failing.map((s) => ({
          label: `Investigate ${s.service}`, status: "not_started",
        })),
      };
      try {
        const res = await fetch(`${BOARD_API}/inbox`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal: AbortSignal.timeout(20000),
        });
        if (!res.ok) {
          log(`inbox post failed: HTTP ${res.status}`);
        } else {
          markAlerted("failing");
          log("inbox alert posted via board-api");
        }
      } catch (e) {
        log(`inbox post failed: ${e.message}`);
      }
      }
    } else {
      log("all healthy");
    }

    // Freshness watchdog: check_health returned live results, but verify the
    // rows actually persisted — a writer that silently stops inserting would
    // leave get_health_status serving stale data again (the AUD-0130 bug).
    try {
      const fresh = await request("get_health_status");
      const freshText = fresh.result?.content?.[0]?.text;
      if (freshText) {
        const freshStatus = JSON.parse(freshText);
        const ages = Object.values(freshStatus.services_by_category || {})
          .flat()
          .map((s) => (s.last_checked ? Date.now() - Date.parse(s.last_checked) : Infinity));
        const maxAge = ages.length ? Math.max(...ages) : Infinity;
        if (maxAge > FRESHNESS_MAX_AGE_MS) {
          log(`health_checks stale: newest row ${Math.round(maxAge / 60000)}min old`);
          if (Date.now() - lastAlertAt("stale") >= ALERT_REPEAT_MS) {
            const body = {
              text: `mcp-health pipeline stale: newest health_checks row is ${Math.round(maxAge / 60000)}min old (limit ${FRESHNESS_MAX_AGE_MS / 60000}min) — check_health may not be persisting`,
              label: "mcp-health: pipeline stale",
              priority: "high",
              tags: ["health", "monitoring", "snapshot", "mcp-health", "staleness"],
              owner: "tony",
              session: "mcp-health-snapshot",
            };
            const res = await fetch(`${BOARD_API}/inbox`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
              signal: AbortSignal.timeout(20000),
            });
            if (res.ok) {
              markAlerted("stale");
              log("stale-pipeline alert posted via board-api");
            } else {
              log(`stale alert post failed: HTTP ${res.status}`);
            }
          } else {
            log("stale alert suppressed — posted within the last 6h");
          }
        } else {
          log(`health_checks fresh: newest row ${Math.round(maxAge / 1000)}s old`);
        }
      }
    } catch (e) {
      log(`freshness check failed: ${e.message}`);
    }

    proc.stdin.end();
    // Give the server a moment to exit cleanly, then force kill and exit
    setTimeout(() => {
      if (proc.exitCode === null) {
        log("force killing mcp-health process");
        proc.stdout.removeAllListeners();
        proc.stderr.removeAllListeners();
        proc.stdin.removeAllListeners();
        proc.stdout.destroy();
        proc.stderr.destroy();
        proc.stdin.destroy();
        proc.kill("SIGKILL");
      }
      process.exit(process.exitCode || 0);
    }, 2000);
  } catch (e) {
    log(`snapshot failed: ${e.message}`);
    if (proc.exitCode === null) {
      proc.stdout.removeAllListeners();
      proc.stderr.removeAllListeners();
      proc.stdin.removeAllListeners();
      proc.stdout.destroy();
      proc.stderr.destroy();
      proc.stdin.destroy();
      proc.kill("SIGKILL");
    }
    process.exit(1);
  }
}

runSnapshot();
