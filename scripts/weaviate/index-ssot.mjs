#!/usr/bin/env node

/**
 * SSOT Document Indexer for Weaviate
 *
 * Indexes SSOT YAML files, kanban cards, session archives, job defs,
 * dispatch outcomes, reports and documentation into Weaviate for
 * semantic search using all-MiniLM-L6-v2 via the GPU embedding service.
 *
 * Incremental (KNB-3664): objects get deterministic UUIDs derived from
 * (path, chunkIndex) and per-doc state (mtime+size+chunkCount) is kept in
 * ~/.local/share/weaviate-ssot-index/state.json, so daily runs only
 * re-embed changed/new docs and delete removed ones. The previous
 * delete-class-and-rebuild-everything flow could not absorb the expanded
 * ~18k-file corpus inside the timer's 3h cap.
 *
 * Flags:
 *   --dry-run   classify docs and print counts; no Weaviate writes
 *   --full      ignore state, delete the collection, reindex everything
 */

import { createHash } from "crypto";
import { readFile, writeFile, rename, stat, unlink, mkdtemp, rmdir, mkdir } from "fs/promises";
import { join, dirname } from "path";
import { fileURLToPath } from "url";
import { exec } from "child_process";
import { promisify } from "util";
import { tmpdir, homedir } from "os";

const execAsync = promisify(exec);
const __dirname = dirname(fileURLToPath(import.meta.url));

// Configuration
const WEAVIATE_URL = process.env.WEAVIATE_URL || "http://localhost:8082";
const EMBEDDING_DIM = 384; // all-MiniLM-L6-v2 (GPU-accelerated via embedding service)
const CHABA_ROOT = "/home/tony/CascadeProjects/chaba";
const CLASS_NAME = "SSOTDocument";
const STATE_PATH = join(homedir(), ".local", "share", "weaviate-ssot-index", "state.json");
const CONCURRENCY = parseInt(process.env.INDEX_CONCURRENCY || "6", 10);
const DRY_RUN = process.argv.includes("--dry-run");
const FULL_REBUILD = process.argv.includes("--full");

// Document patterns to index. `find` receives shell-glob-expanded paths,
// so each depth level needs its own pattern entry.
const DOCUMENT_PATTERNS = [
  { pattern: "docs/ssot/*.yml", type: "ssot", category: "ssot" },
  { pattern: "docs/ssot/infrastructure/*.yml", type: "ssot", category: "infrastructure" },
  { pattern: "docs/ssot/apps/*.yml", type: "ssot", category: "apps" },
  { pattern: "docs/ssot/kanban/*.yml", type: "kanban", category: "kanban" },
  { pattern: "docs/ssot/kanban/cards/*.yml", type: "kanban", category: "kanban-cards" },
  { pattern: "docs/ssot/kanban/cards/*/*.yml", type: "kanban", category: "kanban-archive" },
  { pattern: "docs/ssot/focus-inbox/*.yml", type: "focus-inbox", category: "focus-inbox" },
  { pattern: "docs/ssot/focus-inbox/*/*.yml", type: "focus-inbox", category: "focus-inbox-archive" },
  { pattern: "docs/ssot/jobs/*/*.yml", type: "job", category: "jobs" },
  { pattern: "docs/ssot/jobs/*/*/*.yml", type: "job", category: "jobs-nested" },
  { pattern: "docs/overview/*.yml", type: "docs", category: "overview" },
  { pattern: "docs/sessions/*.yml", type: "session", category: "sessions" },
  { pattern: "docs/kb/*.md", type: "kb", category: "kb" },
  { pattern: "docs/assessments/*.md", type: "assessment", category: "assessments" },
  { pattern: "docs/assessments/gpu-embedding/**/*.md", type: "assessment", category: "gpu-embedding" },
  { pattern: "docs/architecture/*.md", type: "architecture", category: "architecture" },
  { pattern: "docs/dispatch-outcomes/*/*.md", type: "dispatch-outcome", category: "dispatch-outcomes" },
  { pattern: "docs/reports/*.md", type: "report", category: "reports" },
  { pattern: "docs/reports/*/*.md", type: "report", category: "reports-nested" },
];

// Connect to Weaviate using REST API
const WEAVIATE_API = `${WEAVIATE_URL}/v1`;

// Deterministic UUID per (path, chunkIndex) so re-runs upsert in place and
// stale chunks can be deleted without querying the collection.
function chunkUuid(filePath, chunkIndex) {
  const hex = createHash("sha256")
    .update(`${CLASS_NAME}|${filePath}|${chunkIndex}`)
    .digest("hex")
    .slice(0, 32);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20, 32)}`;
}

// Retry transient failures (network resets, 5xx, timeouts) — the embed
// service and weaviate both hiccup under load; writes are idempotent by
// deterministic UUID so a retry after a server-side success is safe.
async function withRetry(fn, attempts = 3) {
  let lastErr;
  for (let i = 0; i < attempts; i++) {
    try {
      return await fn();
    } catch (e) {
      lastErr = e;
      if (i < attempts - 1) {
        await new Promise((r) => setTimeout(r, 2000 * (i + 1)));
      }
    }
  }
  throw lastErr;
}

async function weaviateFetch(path, options = {}) {
  return withRetry(async () => {
    const response = await fetch(`${WEAVIATE_API}${path}`, {
      ...options,
      signal: AbortSignal.timeout(90000),
    });
    if (response.status >= 500) {
      throw new Error(`weaviate ${response.status} on ${options.method || "GET"} ${path}`);
    }
    return response;
  });
}

async function connectToWeaviate() {
  try {
    const response = await weaviateFetch("/.well-known/ready");
    if (response.ok) {
      console.log("Connected to Weaviate at", WEAVIATE_URL);
    } else {
      throw new Error("Weaviate not ready");
    }
  } catch (error) {
    console.error("Failed to connect to Weaviate:", error);
    throw error;
  }
}

// Create the collection if missing; delete+recreate only on --full.
async function ensureCollection() {
  const schema = JSON.parse(await readFile(join(__dirname, "schema.json"), "utf-8"));

  const existing = await weaviateFetch(`/schema/${schema.class}`);
  if (existing.ok) {
    if (!FULL_REBUILD) {
      console.log(`Collection ${schema.class} exists — incremental mode`);
      return;
    }
    await weaviateFetch(`/schema/${schema.class}`, { method: "DELETE" });
    console.log(`Deleted existing collection: ${schema.class}`);
  }

  const response = await weaviateFetch(`/schema`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ class: schema.class, ...schema }),
  });

  if (!response.ok) {
    throw new Error(`Failed to create collection: ${response.status}`);
  }

  console.log(`Created collection: ${schema.class}`);
}

// Generate embedding using GPU service
async function generateEmbedding(text) {
  return withRetry(async () => {
    const response = await fetch("http://localhost:5000/embed-single", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, use_gpu: true }),
      signal: AbortSignal.timeout(180000),
    });

    if (!response.ok) {
      throw new Error(`Embedding service error: ${response.status} ${response.statusText}`);
    }

    const data = await response.json();
    return data.embedding;
  });
}

// Batch embeddings via /embed — one HTTP call per group instead of one
// /embed-single per chunk. The CPU embed service encodes the whole batch
// in a single model.encode pass, which is ~5-10x cheaper per chunk than
// sequential single-text calls over the tailnet proxy.
async function generateEmbeddings(texts) {
  return withRetry(async () => {
    const response = await fetch("http://localhost:5000/embed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texts, use_gpu: true }),
      signal: AbortSignal.timeout(180000),
    });

    if (!response.ok) {
      throw new Error(`Embedding service error: ${response.status} ${response.statusText}`);
    }

    const data = await response.json();
    return data.embeddings;
  });
}

// Detect language (simple heuristic)
function detectLanguage(text) {
  const thaiChars = text.match(/[\u0E00-\u0E7F]/g);
  if (thaiChars && thaiChars.length > text.length * 0.3) {
    return "th";
  } else if (thaiChars && thaiChars.length > 0) {
    return "mixed";
  }
  return "en";
}

// Extract tags from content
function extractTags(content, type) {
  const tags = [type];

  const keywords = content.match(
    /\b(apps|infrastructure|gpu|docker|api|database|weaviate|postgres|redis|yomi|track4|imagen|video|kanban|dispatch|report|job|focus|mddb|ada)\b/gi
  );
  if (keywords) {
    keywords.forEach((kw) => {
      const normalized = kw.toLowerCase();
      if (!tags.includes(normalized)) {
        tags.push(normalized);
      }
    });
  }

  return tags;
}

// Chunk text using Chonkie Python script
async function chunkText(content, chunkSize = 512, chunkOverlap = 50) {
  try {
    const tempDir = await mkdtemp(join(tmpdir(), "chunk-"));
    const tempFile = join(tempDir, "input.txt");
    await writeFile(tempFile, content, "utf-8");

    const { stdout } = await execAsync(
      `/home/tony/venv-embeddings/bin/python /home/tony/CascadeProjects/chaba/scripts/chunk-text.py "${tempFile}" ${chunkSize} ${chunkOverlap}`,
      { timeout: 30000 }
    );

    await unlink(tempFile);
    await rmdir(tempDir);

    const result = JSON.parse(stdout);
    return result.chunks;
  } catch (error) {
    console.error("Error chunking text, falling back to simple chunking:", error.message);
    if (content.length <= chunkSize) {
      return [content];
    }

    const chunks = [];
    let start = 0;
    while (start < content.length) {
      const end = Math.min(start + chunkSize, content.length);
      chunks.push(content.substring(start, end));
      start = end - chunkOverlap;
      if (start < 0) start = 0;
    }
    return chunks;
  }
}

// Upsert one chunk object. POST /objects with a deterministic `id` creates;
// on conflict (422 already-exists) PATCH merges the same full property set,
// which is equivalent to a replace here. (PUT /objects/{class}/{id} rejects
// with "field 'id' is immutable" on this Weaviate version.)
async function upsertChunk(filePath, chunkIndex, totalChunks, chunkContent, embedding, meta) {
  const id = chunkUuid(filePath, chunkIndex);
  const properties = {
    title: meta.title,
    content: chunkContent,
    path: filePath,
    type: meta.type,
    category: meta.category,
    tags: meta.tags,
    language: meta.language,
    lastModified: meta.mtimeIso,
    size: meta.size,
    chunkIndex,
    totalChunks,
  };

  let response = await weaviateFetch(`/objects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ class: CLASS_NAME, id, properties, vector: embedding }),
  });

  if (response.status === 422) {
    response = await weaviateFetch(`/objects/${CLASS_NAME}/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ properties, vector: embedding }),
    });
  }

  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    throw new Error(`Failed to upsert chunk ${chunkIndex}: ${response.status} ${detail.slice(0, 200)}`);
  }
}

async function deleteDocChunks(filePath, chunkCount) {
  for (let i = 0; i < chunkCount; i++) {
    const id = chunkUuid(filePath, i);
    const response = await weaviateFetch(`/objects/${CLASS_NAME}/${id}`, { method: "DELETE" });
    // 404 is fine — the chunk may never have been written.
    if (!response.ok && response.status !== 404) {
      throw new Error(`Failed to delete chunk ${i} of ${filePath}: ${response.status}`);
    }
  }
}

// Index or re-index a single document. Returns chunkCount on success.
async function indexDocument(doc, prevChunkCount = 0) {
  const content = await readFile(doc.path, "utf-8");
  const stats = await stat(doc.path);
  const title = doc.path.split("/").pop();

  const chunks = await chunkText(content, 512, 50);

  // Shrinking docs: remove chunk objects beyond the new count first so a
  // mid-run failure can't leave orphan chunks the state file no longer
  // knows about.
  if (prevChunkCount > chunks.length) {
    for (let i = chunks.length; i < prevChunkCount; i++) {
      const id = chunkUuid(doc.path, i);
      await weaviateFetch(`/objects/${CLASS_NAME}/${id}`, { method: "DELETE" });
    }
  }

  const meta = {
    title,
    type: doc.type,
    category: doc.category,
    tags: extractTags(content, doc.type),
    language: detectLanguage(content),
    mtimeIso: stats.mtime.toISOString(),
    size: stats.size,
  };

  const EMBED_BATCH = 32;
  for (let b = 0; b < chunks.length; b += EMBED_BATCH) {
    const batch = chunks.slice(b, b + EMBED_BATCH);
    const embeddings = await generateEmbeddings(batch);
    for (let j = 0; j < batch.length; j++) {
      await upsertChunk(doc.path, b + j, chunks.length, batch[j], embeddings[j], meta);
    }
  }

  return chunks.length;
}

// Find files matching patterns
async function findDocuments() {
  const documents = [];

  for (const { pattern, type, category } of DOCUMENT_PATTERNS) {
    try {
      const { stdout } = await execAsync(`find ${CHABA_ROOT}/${pattern} -type f 2>/dev/null`);
      const files = stdout.trim().split("\n").filter(Boolean);

      for (const file of files) {
        documents.push({ path: file, type, category });
      }
    } catch (error) {
      console.warn(`No files found for pattern: ${pattern}`);
    }
  }

  // A file can match multiple patterns (e.g. nested reports); keep first.
  const seen = new Set();
  return documents.filter((d) => (seen.has(d.path) ? false : (seen.add(d.path), true)));
}

async function loadState() {
  try {
    const raw = await readFile(STATE_PATH, "utf-8");
    const state = JSON.parse(raw);
    if (state && state.docs) return state.docs;
  } catch {
    // missing/corrupt state -> treat everything as new
  }
  return {};
}

async function saveState(docs) {
  await mkdir(dirname(STATE_PATH), { recursive: true });
  const tmp = `${STATE_PATH}.tmp`;
  await writeFile(tmp, JSON.stringify({ version: 1, docs }, null, 0));
  await rename(tmp, STATE_PATH);
}

async function weaviateCount() {
  try {
    const response = await weaviateFetch(`/graphql`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: `{Aggregate{${CLASS_NAME}{meta{count}}}}`,
      }),
    });
    const data = await response.json();
    return data?.data?.Aggregate?.[CLASS_NAME]?.[0]?.meta?.count;
  } catch {
    return null;
  }
}

// Minimal worker pool
async function runPool(items, worker, concurrency) {
  let idx = 0;
  let done = 0;
  const results = new Array(items.length);
  async function lane() {
    while (idx < items.length) {
      const i = idx++;
      results[i] = await worker(items[i], i);
      done++;
      if (done % 50 === 0) {
        console.log(`progress: ${done}/${items.length} docs`);
      }
    }
  }
  await Promise.all(Array.from({ length: concurrency }, lane));
  return results;
}

async function main() {
  const startedAt = Date.now();
  console.log(`Starting SSOT document indexing (mode: ${FULL_REBUILD ? "full" : DRY_RUN ? "dry-run" : "incremental"})...`);

  await connectToWeaviate();
  if (!DRY_RUN) {
    await ensureCollection();
  } else {
    console.log("dry-run: skipping collection ensure");
  }

  const documents = await findDocuments();
  console.log(`Found ${documents.length} candidate documents`);

  // Stat everything once for change detection.
  const desired = [];
  for (const doc of documents) {
    try {
      const s = await stat(doc.path);
      desired.push({ ...doc, mtimeMs: s.mtimeMs, size: s.size });
    } catch {
      // file vanished between find and stat — skip
    }
  }

  const prevDocs = FULL_REBUILD ? {} : await loadState();
  const desiredPaths = new Set(desired.map((d) => d.path));

  const unchanged = [];
  const changed = [];
  const isNew = [];
  for (const doc of desired) {
    const prev = prevDocs[doc.path];
    if (prev && prev.mtimeMs === doc.mtimeMs && prev.size === doc.size) {
      unchanged.push(doc);
    } else if (prev) {
      changed.push(doc);
    } else {
      isNew.push(doc);
    }
  }
  const removed = Object.keys(prevDocs).filter((p) => !desiredPaths.has(p));

  const prevChunks = (list) => list.reduce((n, d) => n + (prevDocs[d.path]?.chunkCount || 0), 0);
  console.log(
    `classify: ${unchanged.length} unchanged, ${changed.length} changed, ${isNew.length} new, ${removed.length} removed ` +
      `(changed docs held ~${prevChunks(changed)} old chunks; new-doc chunk counts known after chunking)`
  );

  if (DRY_RUN) {
    console.log("dry-run: no writes performed");
    return;
  }

  // State is a conservative superset of what we believe is in Weaviate:
  // it starts as a copy of the previous state, successes overwrite their
  // entries, and removed-doc entries are only dropped after their chunks
  // are actually deleted. Checkpointing every slice means a killed run
  // resumes as a normal incremental pass instead of restarting from zero.
  const newState = { ...prevDocs };
  const toIndex = [...changed, ...isNew];
  let failures = 0;
  let indexed = 0;

  const SLICE = 250;
  for (let s = 0; s < toIndex.length; s += SLICE) {
    const slice = toIndex.slice(s, s + SLICE);
    await runPool(slice, async (doc) => {
      const prev = prevDocs[doc.path];
      try {
        // indexDocument upserts chunks 0..n-1 and deletes the tail when
        // the doc shrinks, so a mid-run failure leaves a retryable state:
        // the prior state entry is kept below and the file still classifies
        // as changed next run.
        const chunkCount = await indexDocument(doc, prev?.chunkCount || 0);
        newState[doc.path] = {
          mtimeMs: doc.mtimeMs,
          size: doc.size,
          chunkCount,
          type: doc.type,
          category: doc.category,
        };
        return { ok: true };
      } catch (error) {
        failures++;
        console.error(`Error indexing ${doc.path}:`, error.message);
        // newState already carries any prior entry (or none for new docs)
        // — the file classifies as changed/new again next run.
        return { ok: false };
      }
    }, CONCURRENCY);
    indexed += slice.length;
    await saveState(newState);
    console.log(`checkpoint: ${indexed}/${toIndex.length} docs processed, state saved`);
  }

  // Delete chunks for docs that vanished from the corpus.
  for (const path of removed) {
    try {
      await deleteDocChunks(path, prevDocs[path].chunkCount);
      delete newState[path];
    } catch (error) {
      failures++;
      console.error(`Error deleting chunks for ${path}:`, error.message);
      // entry stays in newState -> retried next run
    }
  }

  await saveState(newState);

  const expectedChunks = Object.values(newState).reduce((n, d) => n + (d.chunkCount || 0), 0);
  const actual = await weaviateCount();
  console.log(
    `Indexing complete in ${Math.round((Date.now() - startedAt) / 1000)}s — ` +
      `${Object.keys(newState).length} docs / ~${expectedChunks} chunks tracked, ` +
      `weaviate count=${actual ?? "?"}, failures=${failures}`
  );
  if (actual != null && Math.abs(actual - expectedChunks) > Math.max(50, expectedChunks * 0.05)) {
    console.warn(
      `RECONCILE MISMATCH: state expects ~${expectedChunks} chunks but weaviate has ${actual}. ` +
        `Run with --full to rebuild, or investigate partial failures.`
    );
  }
}

main().catch((error) => {
  console.error("Indexing failed:", error);
  process.exit(1);
});
