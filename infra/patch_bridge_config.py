#!/usr/bin/env python3
"""Add GET /config to an AI Hub bridge script (idempotent)."""
import sys
from pathlib import Path

p = Path(sys.argv[1])
s = p.read_text()
if '"/config"' in s:
    print("already patched:", p)
    raise SystemExit(0)

if "readFileSync" not in s:
    s = s.replace('import { writeFileSync, mkdirSync } from "fs";',
                  'import { writeFileSync, mkdirSync, readFileSync } from "fs";', 1)

snippet = '''  if (req.method === "GET" && req.url === "/config") {
    let cfg = {};
    try {
      cfg = JSON.parse(readFileSync(CONFIG_FILE, "utf8"));
    } catch (_) {}
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify(cfg));
    return;
  }

'''
for name in ("CMD_FILE", "DUMP_DIR", "DIR"):
    marker = 'const ' + name
    idx = s.find(marker)
    if idx >= 0:
        eol = s.find("\n", idx)
        s = s[:eol + 1] + 'const CONFIG_FILE = `${homedir()}/.local/ai-hub/config.json`;\n' + s[eol + 1:]
        break
else:
    raise SystemExit("no anchor found")

idx = s.rfind('  res.writeHead(404);')
if idx < 0:
    raise SystemExit("404 marker not found")
s = s[:idx] + snippet + s[idx:]
p.write_text(s)
print("patched:", p)
