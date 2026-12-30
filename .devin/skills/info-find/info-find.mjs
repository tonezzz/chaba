#!/usr/bin/env node
// info-find.mjs — thin Devin-facing wrapper over the canonical portable
// planner scripts/devnest/info_find.py (OPS-3746 consolidation: one
// routing table, one audit contract — this file no longer classifies).
//
//   plan   -> info_find.py plan
//   record -> info_find.py record  (--record-result <json> [--elapsed-ms N]
//                                   [--resolved yes|no])
//
// The repo root is found by walking up from this file until
// scripts/devnest/info_find.py exists, so the wrapper works from the
// main checkout and every linked worktree.

import { spawnSync } from "child_process";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function findRepoRoot(start) {
  let dir = start;
  for (let i = 0; i < 8; i++) {
    if (fs.existsSync(path.join(dir, "scripts/devnest/info_find.py"))) {
      return dir;
    }
    const parent = path.dirname(dir);
    if (parent === dir) break;
    dir = parent;
  }
  return null;
}

const REPO = findRepoRoot(__dirname);
const SCRIPT = REPO && path.join(REPO, "scripts/devnest/info_find.py");

function usage() {
  console.error(
    'Usage: info-find.mjs --query "<query>" [--session <id>] [--project P] ' +
      "[--root DIR] [--quick] [--web] [--max-results N] " +
      "[--record-result <json> [--elapsed-ms N] [--resolved yes|no]]"
  );
  console.error(
    "Delegates to scripts/devnest/info_find.py — run from a project root."
  );
}

function main() {
  const args = process.argv.slice(2);
  if (!SCRIPT || !fs.existsSync(SCRIPT)) {
    console.error(
      "info_find.py not found above this skill dir — use " +
        "`python3 scripts/devnest/info_find.py` directly from a repo checkout."
    );
    process.exit(1);
  }
  const py = [SCRIPT];
  const has = (f) => args.includes(f);
  const val = (f) => {
    const i = args.indexOf(f);
    return i >= 0 ? args[i + 1] : undefined;
  };

  const recordResult = val("--record-result");
  if (recordResult !== undefined) {
    py.push("record", "--session", val("--session") || process.env.DEVIN_SESSION_ID || String(process.pid),
      "--result", recordResult);
    const ms = val("--elapsed-ms");
    if (ms !== undefined) py.push("--elapsed-ms", ms);
    const resolved = val("--resolved");
    if (resolved !== undefined) py.push("--resolved", resolved);
    if (val("--project")) py.push("--project", val("--project"));
    py.push("--root", val("--root") || process.cwd());
  } else {
    const query = val("--query");
    if (!query) {
      usage();
      process.exit(1);
    }
    py.push("plan", "--query", query);
    for (const f of ["--session", "--project", "--root", "--max-results"]) {
      if (val(f) !== undefined) py.push(f, val(f));
    }
    if (has("--quick")) py.push("--quick");
    if (has("--web")) py.push("--web");
    // plan/run share _base_args; --root defaults to cwd inside the script
    if (val("--root") === undefined) py.push("--root", process.cwd());
  }

  const r = spawnSync("python3", py, { encoding: "utf8" });
  if (r.stdout) process.stdout.write(r.stdout);
  if (r.stderr) process.stderr.write(r.stderr);
  process.exit(r.status === null ? 1 : r.status);
}

main();
