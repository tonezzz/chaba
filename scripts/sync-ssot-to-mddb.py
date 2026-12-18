#!/usr/bin/env python3
"""Sync SSOT YAML files to MDDB for semantic search"""
import os
import json
import hashlib
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import yaml
from pathlib import Path


SSOT_DIR = os.environ.get("SSOT_DIR", str(Path(__file__).resolve().parent.parent / "docs" / "ssot"))
MDBB_SERVER = os.environ.get("MDDB_BASE", "http://100.102.134.91:11027") + "/v1"

# Card substrate is volatile workflow state (every board mutation rewrites
# updated:/comms: so md5 dedup never skips) and already has its own surfaces:
# board2/board-api for interactive search, kanban-cms -> ada-cms-pages
# 'dev-kanban' for rendered search, fanout.py 'board' lane for grep.
# Syncing it to MDDB caused the 2026-12-15 write storm (MEM-2534).
EXCLUDE_PREFIXES = ("kanban/cards/", "kanban/card-archive/")

# Abort the run after this many consecutive file-sync failures — a wedged
# /v1/add otherwise burns Retry(total) x timeout per doc for hours.
MAX_CONSECUTIVE_FAILURES = int(os.environ.get("SSOT_SYNC_MAX_CONSECUTIVE_FAILURES", "10"))
ADD_TIMEOUT = (10, 120)  # (connect, read) — server may queue on embed slots

# Reusable session with retries to survive transient connection drops
_mddb_session = requests.Session()
retry_strategy = Retry(
    total=3,
    backoff_factor=1.0,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["HEAD", "GET", "POST", "PUT", "DELETE", "OPTIONS", "TRACE"]
)
_mddb_session.mount("http://", HTTPAdapter(max_retries=retry_strategy))
_mddb_session.mount("https://", HTTPAdapter(max_retries=retry_strategy))

def get_ssot_collection(rel_path):
    """Determine MDDB collection based on SSOT file path"""
    # All SSOT documents now go to infrastructure-ssot
    return "infrastructure-ssot"

def convert_yaml_to_mddb(yaml_path, rel_path):
    """Convert SSOT YAML file to MDDB document format"""
    with open(yaml_path, 'r') as f:
        yaml_content = f.read()
    
    # Parse YAML to extract title and description for better search
    try:
        yaml_data = yaml.safe_load(yaml_content)
        title = yaml_data.get('title', rel_path)
        description = yaml_data.get('subtitle', yaml_data.get('description', ''))
    except:
        title = rel_path
        description = ''
    
    # Format as Markdown with YAML code block
    content_md = f"""# {title}

{description}

## File Path
`{rel_path}`

## YAML Content
```yaml
{yaml_content}
```
"""
    
    # Generate key from relative path
    key = rel_path.replace('/', '-').replace('.yml', '')
    
    collection = get_ssot_collection(rel_path)
    
    return {
        "name": "add_document",
        "arguments": {
            "collection": collection,
            "key": key,
            "lang": "en",
            "content_md": content_md,
            "meta": {
                "title": title,
                "source": "ssot",
                "original_path": rel_path,
                "type": "yaml",
                "collection": collection
            }
        }
    }

def _flatten_values(data, prefix=""):
    rows = []
    if isinstance(data, dict):
        for k, v in data.items():
            new_prefix = f"{prefix}.{k}" if prefix else str(k)
            rows.extend(_flatten_values(v, new_prefix))
    elif isinstance(data, list):
        for i, v in enumerate(data):
            rows.extend(_flatten_values(v, f"{prefix}[{i}]"))
    else:
        rows.append(f"{prefix}: {data}")
    return rows


def build_glossary_document(values_path):
    """Build a natural-language glossary document from ssot.values.yml"""
    with open(values_path, 'r') as f:
        yaml_content = f.read()
    values = yaml.safe_load(yaml_content) or {}

    # Turn values into natural-language statements for semantic search
    statements = _flatten_values(values)
    glossary_lines = []
    for s in statements:
        # e.g. hosts.tony_dell.tailscale_ip: 100.68.142.13
        key, _, value = s.partition(": ")
        parts = key.split(".")
        if len(parts) >= 2:
            category = parts[0]
            dotted = ".".join(parts[1:])
            glossary_lines.append(
                f"- The SSOT value for **{dotted}** in category **{category}** is **{value}**. "
                f"(key: `{key}`)"
            )
        else:
            glossary_lines.append(f"- The SSOT value for **{key}** is **{value}**.")

    content_md = f"""# SSOT Values Glossary

This document contains canonical values from `ssot.values.yml` expressed in plain English for semantic search.

## Canonical values

{chr(10).join(glossary_lines)}
"""

    return {
        "collection": "chaba-glossary",
        "key": "ssot-values-glossary",
        "lang": "en",
        "contentMd": content_md,
        "meta": {
            "title": ["SSOT Values Glossary"],
            "source": ["ssot"],
            "original_path": ["docs/ssot/infrastructure/ssot.values.yml"],
            "type": ["glossary"],
            "collection": ["chaba-glossary"],
        }
    }


def _existing_md5(collection, key, lang):
    """content_md5 of the stored doc, or None if absent/unreadable."""
    try:
        r = _mddb_session.post(
            f"{MDBB_SERVER}/get",
            json={"collection": collection, "key": key, "lang": lang},
            timeout=15,
        )
        if not r.ok:
            return None
        meta = (r.json().get("meta") or {})
        v = meta.get("content_md5")
        return v[0] if isinstance(v, list) and v else v
    except Exception:
        return None


def sync_file(yaml_path, rel_path):
    """Sync a single SSOT YAML file to MDDB"""
    payload = convert_yaml_to_mddb(yaml_path, rel_path)
    args = payload["arguments"]

    try:
        md5 = hashlib.md5(args["content_md"].encode()).hexdigest()
        args["meta"]["content_md5"] = md5
        if _existing_md5(args["collection"], args["key"], args["lang"]) == md5:
            return True, args["collection"], True  # unchanged — skip write
        # MDDB expects meta values to be string arrays
        meta_arrays = {k: [v] if isinstance(v, str) else v for k, v in args["meta"].items()}
        response = _mddb_session.post(
            f"{MDBB_SERVER}/add",
            json={
                "collection": args["collection"],
                "key": args["key"],
                "lang": args["lang"],
                "contentMd": args["content_md"],
                "meta": meta_arrays
            },
            timeout=ADD_TIMEOUT
        )
        response.raise_for_status()
        return True, args["collection"], False
    except Exception as e:
        print(f"❌ Error syncing {rel_path}: {e}")
        return False, args["collection"], False

def main():
    # Find all SSOT YAML files
    ssot_files = []
    excluded = 0
    for root, dirs, files in os.walk(SSOT_DIR):
        for f in files:
            if f.endswith('.yml'):
                rel_path = os.path.relpath(os.path.join(root, f), SSOT_DIR)
                rel_path = rel_path.replace(os.sep, '/')
                if rel_path.startswith(EXCLUDE_PREFIXES):
                    excluded += 1
                    continue
                ssot_files.append(rel_path)

    total_files = len(ssot_files)
    print(f"📁 Found {total_files} SSOT YAML files to sync "
          f"({excluded} card-substrate files excluded)")

    # Sync files
    success_count = 0
    collection_counts = {}
    consecutive_failures = 0
    aborted = False

    for rel_path in ssot_files:
        yaml_path = os.path.join(SSOT_DIR, rel_path)

        print(f"📄 Syncing: {rel_path}", end=" ... ")
        success, collection, skipped = sync_file(yaml_path, rel_path)

        if success:
            consecutive_failures = 0
            print("⏭ unchanged" if skipped else f"✅ ({collection})")
            success_count += 1
            if not skipped:
                collection_counts[collection] = collection_counts.get(collection, 0) + 1
        else:
            consecutive_failures += 1
            print("❌")
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                print(f"\n🛑 Circuit breaker: {consecutive_failures} consecutive "
                      f"sync failures — aborting run (MDDB likely wedged). "
                      f"Progress is durable; next run resumes via md5 dedup.")
                aborted = True
                break

    if not aborted:
        # Sync natural-language glossary for ssot.values.yml
        values_path = os.path.join(SSOT_DIR, "infrastructure", "ssot.values.yml")
        print(f"📄 Syncing: SSOT glossary", end=" ... ")
        glossary_doc = build_glossary_document(values_path)
        try:
            gmd5 = hashlib.md5(glossary_doc["contentMd"].encode()).hexdigest()
            glossary_doc["meta"]["content_md5"] = [gmd5]
            if _existing_md5(glossary_doc["collection"], glossary_doc["key"],
                             glossary_doc["lang"]) == gmd5:
                print("⏭ unchanged")
            else:
                response = _mddb_session.post(
                    f"{MDBB_SERVER}/add",
                    json=glossary_doc,
                    timeout=ADD_TIMEOUT
                )
                response.raise_for_status()
                print(f"✅ ({glossary_doc['collection']})")
                collection_counts[glossary_doc['collection']] = collection_counts.get(glossary_doc['collection'], 0) + 1
            success_count += 1
        except Exception as e:
            print(f"❌ {e}")

    if aborted:
        print(f"\n🛑 SSOT sync aborted after {success_count}/{total_files} files")
        raise SystemExit(2)

    print(f"\n🎉 SSOT sync completed!")
    print(f"📊 Files synced: {success_count}/{total_files}")
    print(f"📁 Collection breakdown:")
    for collection, count in collection_counts.items():
        print(f"   - {collection}: {count}")

if __name__ == "__main__":
    main()