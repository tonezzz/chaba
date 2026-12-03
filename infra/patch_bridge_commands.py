#!/usr/bin/env python3
"""Add /commands and /commands/ack to an AI Hub bridge script (idempotent)."""
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text()
if '"/commands"' in s:
    print("already patched:", p)
    raise SystemExit(0)

# both bridge variants import homedir from "os"; ensure readFileSync is present
if "readFileSync" not in s.split("\n")[2]:
    s = s.replace(
        'import { writeFileSync, mkdirSync } from "fs";',
        'import { writeFileSync, mkdirSync, readFileSync } from "fs";', 1)

snippet = '''  if (req.method === "GET" && req.url === "/commands") {
    let cmds = [];
    try {
      cmds = JSON.parse(readFileSync(CMD_FILE, "utf8")).commands || [];
    } catch (_) {}
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ commands: cmds }));
    return;
  }

  if (req.method === "POST" && req.url === "/commands/ack") {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      try {
        const id = JSON.parse(body).id;
        let d = { commands: [] };
        try { d = JSON.parse(readFileSync(CMD_FILE, "utf8")); } catch (_) {}
        d.commands = (d.commands || []).filter((c) => c.id !== id);
        writeFileSync(CMD_FILE, JSON.stringify(d, null, 2));
        res.writeHead(200);
        res.end("ok");
      } catch (e) {
        res.writeHead(400);
        res.end(e.message);
      }
    });
    return;
  }

'''
# declare CMD_FILE next to DUMP_DIR and insert endpoints before final 404
for const_name in ("DUMP_DIR", "DIR"):
    old = f'const {const_name} = `${{homedir()}}/.local/ai-hub/page-dumps`;'
    if old in s:
        s = s.replace(old, old + '\n'
                      'const CMD_FILE = `${homedir()}/.local/ai-hub/commands.json`;', 1)
        break
marker = '  res.writeHead(404);'
idx = s.rfind(marker)
if idx < 0:
    raise SystemExit("404 marker not found")
s = s[:idx] + snippet + s[idx:]
p.write_text(s)
print("patched:", p)
