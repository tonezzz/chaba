// Minimal AI Hub page-dump bridge for tony-dell.
// Only /health and /page-dump — no cookie sync, no NotebookLM restarts.
import { createServer } from "http";
import { writeFileSync, mkdirSync } from "fs";
import { homedir } from "os";

const PORT = Number(process.env.PORT || 9876);
const DIR = `${homedir()}/.local/ai-hub/page-dumps`;

createServer((req, res) => {
  if (req.method === "GET" && req.url === "/health") {
    res.writeHead(200);
    res.end("ok");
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
        const ts = new Date().toISOString().replace(/[:.]/g, "-");
        const slug = String(d.title || d.url || "page")
          .replace(/[^a-z0-9]+/gi, "_").slice(0, 40);
        mkdirSync(DIR, { recursive: true });
        const path = `${DIR}/${ts}_${slug}.json`;
        writeFileSync(path, JSON.stringify(
          { receivedAt: new Date().toISOString(), ...d }, null, 2));
        res.writeHead(200);
        res.end(`dump: ${path}`);
      } catch (e) {
        res.writeHead(400);
        res.end(e.message);
      }
    });
    return;
  }
  res.writeHead(404);
  res.end("not found");
}).listen(PORT, "127.0.0.1", () =>
  console.log(`page-dump bridge listening on 127.0.0.1:${PORT}`));
