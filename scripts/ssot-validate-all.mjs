#!/usr/bin/env node

/**
 * SSOT Validation Script - optimized
 * 
 * Validates all SSOT YAML files for syntax and structure using a single
 * batched Python invocation with parallel file processing.
 */

import { readFileSync, readdirSync, existsSync, writeFileSync, statSync, unlinkSync, mkdirSync } from 'fs';
import { dirname, join, relative } from 'path';
import { fileURLToPath } from 'url';
import { execSync } from 'child_process';
import { createHash } from 'crypto';

const __dirname = dirname(fileURLToPath(import.meta.url));
const REPO = join(__dirname, '..');
const SSOT_DIR = join(__dirname, '..', 'docs', 'ssot');
const CACHE_DIR = join(REPO, '.cache');
const CACHE_FILE = join(CACHE_DIR, 'ssot-validate.json');
const TEMP_PY = join(CACHE_DIR, `ssot-validate-batch-${process.pid}.py`);

function sha256(filePath) {
  const content = readFileSync(filePath);
  return createHash('sha256').update(content).digest('hex');
}

function loadCache() {
  if (!existsSync(CACHE_FILE)) return {};
  try {
    return JSON.parse(readFileSync(CACHE_FILE, 'utf8'));
  } catch {
    return {};
  }
}

function saveCache(cache) {
  if (!existsSync(CACHE_DIR)) mkdirSync(CACHE_DIR, { recursive: true });
  writeFileSync(CACHE_FILE, JSON.stringify(cache, null, 2), 'utf8');
}

function findYAMLFiles(dir, files = []) {
  const items = readdirSync(dir);
  for (const item of items) {
    const fullPath = join(dir, item);
    const stat = statSync(fullPath);
    if (stat.isDirectory()) {
      findYAMLFiles(fullPath, files);
    } else if (item.endsWith('.yml') && !item.toLowerCase().includes('template')) {
      files.push(fullPath);
    }
  }
  return files;
}

function buildPythonScript(filePaths) {
  const pathsStr = filePaths.map(p => p.replace(/\\/g, '\\\\').replace(/'/g, "\\'")).map(p => `'${p}'`).join(',\n    ');
  return `
import concurrent.futures
import json
import re
import sys
import yaml

FILE_PATHS = [
    ${pathsStr}
]

OPTIMIZATION_DOC = yaml.safe_load(open('${SSOT_DIR}/ssot.file-optimization.yml'))
BLOAT_EXEMPTIONS = OPTIMIZATION_DOC.get('config', {}).get('bloat_exemptions', {})
HARD_EXEMPT = set(BLOAT_EXEMPTIONS.get('hard_threshold', []))
REVIEW_EXEMPT = set(BLOAT_EXEMPTIONS.get('review_threshold', []))

CONFIG_TYPE_MARKERS = ('ssot.health', 'ssot.gpu', 'ssot.mcp', 'ssot.automation', 'ssot.containerization')

REVIEW_LINES = 350
REVIEW_SECTIONS = 10
REVIEW_ITEMS = 45
HARD_LINES = 750
HARD_SECTIONS = 12
HARD_ITEMS = 60

IP4_RE = re.compile(r'''(?<!\\d)(?:25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)\\.(?:25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)\\.(?:25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)\\.(?:25[0-5]|2[0-4]\\d|1\\d\\d|[1-9]?\\d)(?!\\d)''')
SECRETS_RE = re.compile(r'''(password|secret|token|api_key|private_key|access_key)["']?[ \\t]*[:=][ \\t]*["']?([^\\s\\n"']+)''', re.IGNORECASE)
RUNTIME_RE = re.compile(r'''(last_seen|last_login|generated_at|timestamp|updated_at):\\s+["']?\\d{4}-\\d{2}-\\d{2}''', re.IGNORECASE)


def _is_config_type(path):
    return any(marker in path for marker in CONFIG_TYPE_MARKERS)


# docs/ssot/generated/ holds build outputs (e.g. gen-tool-surfaces.py
# artifacts, OPS-1891) — generated files carry a do-not-edit header,
# not the title/sections contract of canonical SSOT documents.
GENERATED_ARTIFACT_MARKERS = ("docs/ssot/generated/",)


def _is_generated_artifact(path):
    return any(marker in path for marker in GENERATED_ARTIFACT_MARKERS)


def _count_lines(content):
    return content.count('\\n') + 1 if content else 0


def _data_isolation_scan(rel, content, warnings):
    # Skip per-host SSOTs and health/perf baseline files that legitimately contain runtime values
    if any(skip in rel for skip in ('ssot.mysystem.', 'ssot.health.', 'ssot.security.', 'performance-baselines')):
        return
    # focus-inbox is an operational inbox — its items quote findings
    # (including IPs) verbatim; the canonical-purity rule would re-flag
    # its own warnings and deadlock the auto-committer
    if 'focus-inbox' in rel:
        return
    # jobs/ records are operational history — they quote real endpoints and
    # IPs from the work they document (e.g. migrations naming hosts by IP)
    if 'jobs/' in rel:
        return
    # docs/ssot/generated/ holds build outputs (report-ledger.yml etc.) —
    # they aggregate live data verbatim (IPs, timestamps, ask text), same
    # exemption class as focus-inbox/jobs above (card
    # lab-report-request-ledger, 2026-12-18).
    if rel.startswith('generated/'):
        return
    for match in IP4_RE.finditer(content):
        # Skip loopback, Tailscale, wildcard bind, and documented home subnets
        ip = match.group(0)
        if ip.startswith(('127.', '100.', '0.0.0.0', '192.168.', '8.8.8.8', '8.8.4.4')):
            continue
        warnings.append(f'Data isolation: hardcoded IPv4 address {ip}')
        break
    for match in SECRETS_RE.finditer(content):
        value = match.group(2)
        # Skip references to environment variables, secret file paths, and placeholders
        if re.match(r'^[A-Z_]+$', value):
            continue
        # os.environ/NAME is the litellm env-ref syntax, not a secret value
        # (card gemini-eval-judge-lane quotes it inside a spec string).
        if re.match(r'^os\.environ/[A-Za-z_][A-Za-z0-9_]*$', value):
            continue
        if re.match(r'^[~/.]', value):
            continue
        if 'environment variable' in value.lower() or 'do not commit' in value.lower():
            continue
        if re.match(r'^(<.*>|\$\{[^}]+\}|example|placeholder)$', value, re.IGNORECASE):
            continue
        warnings.append(f'Data isolation: possible secret value embedded in YAML: {value[:40]}')
        break
    for match in RUNTIME_RE.finditer(content):
        warnings.append('Data isolation: runtime timestamp field may not belong in canonical SSOT')
        break


def validate_one(file_path):
    rel = file_path.replace('${SSOT_DIR}/', '')
    try:
        with open(file_path, 'r') as f:
            content = f.read()
        try:
            data = yaml.safe_load(content)
        except yaml.YAMLError as e:
            return {'path': rel, 'valid': False, 'errors': [f'YAML syntax error: {str(e)}'], 'warnings': []}

        if data is None:
            return {'path': rel, 'valid': False, 'errors': ['Empty file'], 'warnings': []}

        errors = []
        warnings = []
        metrics = {
            'lines': _count_lines(content),
            'sections': 0,
            'items': 0,
        }

        is_config_type = (_is_config_type(file_path)
                           or _is_generated_artifact(file_path))
        if not is_config_type and 'title' not in data:
            errors.append('Missing required field: title')

        if 'sections' in data and isinstance(data['sections'], list):
            section_titles = set()
            metrics['sections'] = len(data['sections'])
            for idx, section in enumerate(data['sections']):
                if 'title' not in section:
                    errors.append(f'Section {idx}: Missing required field: title')
                if 'icon' not in section:
                    warnings.append(f'Section {idx}: Missing recommended field: icon')
                if 'layout' not in section:
                    warnings.append(f'Section {idx}: Missing recommended field: layout')
                if 'title' in section and section['title'] in section_titles:
                    errors.append(f'Duplicate section title: {section["title"]}')
                section_titles.add(section.get('title', ''))

                if 'items' in section and isinstance(section['items'], list):
                    item_labels = set()
                    metrics['items'] += len(section['items'])
                    for item_idx, item in enumerate(section['items']):
                        if not isinstance(item, dict):
                            continue
                        if 'label' not in item:
                            errors.append(f'Section {idx}, item {item_idx}: Missing required field: label')
                        if 'label' in item and item['label'] in item_labels:
                            errors.append(f'Section {idx}: Duplicate item label: {item["label"]}')
                        item_labels.add(item.get('label', ''))

        # kanban/cards are board data mutated by board-api on every card
        # write — comms growth is normal traffic, not debt, so bloat checks
        # don't apply (2026-12-05, ssot-optimize-gate-whack-a-mole-kanban-c-df8fae).
        # kanban/card-archive/ is the same class: board-api's comms/requests
        # rotation sink (KNB-0083) — append-only audit log, sized by traffic.
        # docs/ssot/generated/ build outputs (report-ledger.yml) are sized
        # by their source data, not by editorial discipline — same class.
        is_kanban_card = rel.startswith(('kanban/cards/',
                                         'kanban/card-archive/'))
        is_generated = _is_generated_artifact(file_path)
        is_exempt_from_bloat = is_kanban_card or is_generated
        # Bloat thresholds (respect grandfathered exemptions)
        if not is_exempt_from_bloat and rel not in HARD_EXEMPT:
            if metrics['lines'] > HARD_LINES:
                warnings.append(f'Bloat: {metrics["lines"]} lines exceeds hard threshold of {HARD_LINES}')
            if metrics['sections'] > HARD_SECTIONS:
                warnings.append(f'Bloat: {metrics["sections"]} sections exceeds hard threshold of {HARD_SECTIONS}')
            if metrics['items'] > HARD_ITEMS:
                warnings.append(f'Bloat: {metrics["items"]} items exceeds hard threshold of {HARD_ITEMS}')
        if not is_exempt_from_bloat and rel not in REVIEW_EXEMPT and rel not in HARD_EXEMPT:
            if metrics['lines'] > REVIEW_LINES:
                warnings.append(f'Bloat: {metrics["lines"]} lines exceeds review threshold of {REVIEW_LINES}')
            if metrics['sections'] > REVIEW_SECTIONS:
                warnings.append(f'Bloat: {metrics["sections"]} sections exceeds review threshold of {REVIEW_SECTIONS}')
            if metrics['items'] > REVIEW_ITEMS:
                warnings.append(f'Bloat: {metrics["items"]} items exceeds review threshold of {REVIEW_ITEMS}')

        _data_isolation_scan(rel, content, warnings)

        # Kanban review-lane nudge (kanban-act-loop, 2026-10-08): a review
        # card with no close-out contract and no review_kind has no declared
        # way out of Tony's queue. Warning only — never blocks.
        if rel.startswith('kanban/cards/') and isinstance(data, dict):
            if data.get('column') == 'review' \
                    and not data.get('auto_done_when') \
                    and not data.get('review_kind'):
                warnings.append('Kanban: review card declares no auto_done_when '
                                'and no review_kind — add one (ssot.kanban.yml card_schema)')
            # Request-shape nudge: an open request that is a bare string or
            # lacks id/ask can't be answered via /respond (falls through to
            # a missing card ask → "no request_id and card has no ask"), and
            # without options+suggested it renders free-text-only — buttons
            # are the standard.
            for r in data.get('requests') or []:
                if not isinstance(r, dict):
                    warnings.append('Kanban: request is a bare string — needs '
                                    '{id, ask, status, options, suggested}')
                    continue
                if r.get('status') == 'open':
                    if not r.get('id') or not r.get('ask'):
                        warnings.append('Kanban: open request missing id/ask — '
                                        'unanswerable via board (needs {id, ask})')
                    if not r.get('options'):
                        warnings.append(f"Kanban: open request '{r.get('id') or r.get('ask', '?')[:40]}' "
                                        'has no options — add options+suggested for click-to-answer')
                    elif not r.get('suggested'):
                        warnings.append(f"Kanban: open request '{r.get('id') or '?'}' has no suggested — "
                                        "record the raiser's recommendation")

        if 'ideas' in data and isinstance(data['ideas'], list):
            for idx, idea in enumerate(data['ideas']):
                if isinstance(idea, str):
                    continue
                if isinstance(idea, dict) and 'text' not in idea:
                    warnings.append(f'Idea {idx}: Missing recommended field: text')

        return {'path': rel, 'valid': len(errors) == 0, 'errors': errors, 'warnings': warnings, 'metrics': metrics}

    except Exception as e:
        return {'path': rel, 'valid': False, 'errors': [f'Validation error: {str(e)}'], 'warnings': [], 'metrics': {'lines': 0, 'sections': 0, 'items': 0}}


def main():
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(validate_one, p): p for p in FILE_PATHS}
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda r: r['path'])
    print(json.dumps(results))


if __name__ == '__main__':
    main()
`;
}

function resolveInputs(args) {
  if (args.length === 0) return { files: [], mode: null };
  const mode = args.find(a => a.startsWith('--'));
  const resolved = [];
  for (const a of args) {
    if (a === '--staged') {
      try {
        const staged = execSync('git diff --cached --name-only', { encoding: 'utf8', cwd: REPO }).trim().split('\n').filter(Boolean);
        resolved.push(...staged.map(p => join(REPO, p)));
      } catch { /* ignore */ }
    } else if (a === '--changed') {
      try {
        const changed = execSync('git diff --name-only', { encoding: 'utf8', cwd: REPO }).trim().split('\n').filter(Boolean);
        resolved.push(...changed.map(p => join(REPO, p)));
      } catch { /* ignore */ }
    } else if (a === '--uncommitted') {
      try {
        const staged = execSync('git diff --cached --name-only', { encoding: 'utf8', cwd: REPO }).trim().split('\n').filter(Boolean);
        const changed = execSync('git diff --name-only', { encoding: 'utf8', cwd: REPO }).trim().split('\n').filter(Boolean);
        const all = new Set([...staged, ...changed]);
        resolved.push(...[...all].map(p => join(REPO, p)));
      } catch { /* ignore */ }
    } else {
      resolved.push(join(REPO, a));
    }
  }
  const filtered = resolved.filter(p => existsSync(p) && p.endsWith('.yml') && p.includes('docs/ssot'));
  return mode ? { files: filtered, mode } : { files: filtered, mode: null };
}

function main() {
  if (!existsSync(SSOT_DIR)) {
    console.log('SSOT directory not found');
    return;
  }

  const args = process.argv.slice(2);
  const resolved = resolveInputs(args);
  const allFiles = resolved.mode && resolved.files.length === 0
    ? []
    : (resolved.files.length > 0 ? resolved.files : findYAMLFiles(SSOT_DIR));
  if (allFiles.length === 0) {
    console.log('=== SSOT Validation Report ===\n');
    console.log('Found 0 SSOT YAML files\n');
    console.log('=== Summary ===');
    console.log('Total files checked: 0');
    console.log('Valid files: 0');
    console.log('Total errors: 0');
    console.log('Total warnings: 0');
    console.log('Validation time: 0ms');
    console.log('\n✅ All SSOT files are valid');
    return;
  }

  const cache = loadCache();
  // Exemption/threshold config changes must invalidate cached results —
  // otherwise stale warnings (or suppressed errors) replay forever.
  // The validator's own hash is folded in too, or rule edits replay
  // results computed by the old code under unchanged file hashes.
  const optDoc = join(SSOT_DIR, 'ssot.file-optimization.yml');
  const configHash = `${existsSync(optDoc) ? sha256(optDoc) : 'none'}|${sha256(fileURLToPath(import.meta.url))}`;
  if (cache.__configHash !== configHash) {
    for (const k of Object.keys(cache)) delete cache[k];
    cache.__configHash = configHash;
  }
  const toValidate = [];
  const cachedResults = [];
  const start = Date.now();
  for (const file of allFiles) {
    const hash = sha256(file);
    if (cache[file] && cache[file].hash === hash) {
      cachedResults.push(cache[file].result);
    } else {
      toValidate.push(file);
    }
  }

  let pyResults = [];
  if (toValidate.length > 0) {
    console.log('=== SSOT Validation Report ===\n');
    console.log(`Found ${allFiles.length} SSOT YAML files (${toValidate.length} to validate, ${cachedResults.length} from cache)\n`);

    const pythonScript = buildPythonScript(toValidate);
    if (!existsSync(CACHE_DIR)) mkdirSync(CACHE_DIR, { recursive: true });
    writeFileSync(TEMP_PY, pythonScript, 'utf8');

    try {
      const output = execSync(`python3 ${TEMP_PY}`, {
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe'],
        maxBuffer: 64 * 1024 * 1024,
      });
      pyResults = JSON.parse(output);
    } catch (error) {
      console.error('Python execution error:', error.message);
      process.exit(1);
    } finally {
      // Debug: keep temp file
      console.log(TEMP_PY);
    }

    for (const r of pyResults) {
      const fullPath = join(SSOT_DIR, r.path);
      cache[fullPath] = { hash: sha256(fullPath), result: r };
    }
    saveCache(cache);
  } else {
    console.log('=== SSOT Validation Report ===\n');
    console.log(`Found ${allFiles.length} SSOT YAML files (all ${cachedResults.length} from cache)\n`);
  }

  const results = [...cachedResults, ...pyResults].sort((a, b) => a.path.localeCompare(b.path));
  const elapsed = Date.now() - start;

  let totalErrors = 0;
  let totalWarnings = 0;
  let validFiles = 0;

  for (const result of results) {
    console.log(`Validating: ${result.path}`);
    if (result.errors.length > 0) {
      console.log(`  ❌ Errors:`);
      result.errors.forEach(error => console.log(`    - ${error}`));
      totalErrors += result.errors.length;
    }
    if (result.warnings.length > 0) {
      console.log(`  ⚠️  Warnings:`);
      result.warnings.forEach(warning => console.log(`    - ${warning}`));
      totalWarnings += result.warnings.length;
    }
    if (result.valid) {
      console.log(`  ✅ Valid`);
      validFiles++;
    }
    console.log();
  }

  console.log('=== Summary ===');
  console.log(`Total files checked: ${allFiles.length}`);
  console.log(`Valid files: ${validFiles}`);
  console.log(`Total errors: ${totalErrors}`);
  console.log(`Total warnings: ${totalWarnings}`);
  console.log(`Validation time: ${elapsed}ms`);

  if (totalErrors === 0) {
    console.log(`\n✅ All SSOT files are valid`);
  } else {
    console.log(`\n❌ ${allFiles.length - validFiles} SSOT files have validation issues`);
  }

  // Errors must fail the run — a nonzero exit is what makes the
  // pre-commit `--staged` gate and `check:ssot` actually refuse a bad
  // file (incl. unparseable kanban cards) instead of reporting then
  // passing (guard-card-yaml-syntax-validation-at-wri).
  process.exitCode = totalErrors > 0 ? 1 : 0;
}

main();
