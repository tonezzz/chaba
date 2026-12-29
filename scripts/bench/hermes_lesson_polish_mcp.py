#!/usr/bin/env python3
"""Shadow MCP stdio server (v2) for the Hermes OPS-1477 lesson-polish pilot.

Exposes ONLY three R0 shadow tools (no shell, no delete, no live network,
no full-body echo overwrites):
  - lesson_get(slug)
  - lesson_touch_meta(slug, level, next_review, summary)
  - lesson_insert_pointer(slug, pointer_line, position="before_thai", summary="")

Reloads PILOT_SEED_FILE on mtime change, appends every call to PILOT_CALL_LOG,
and writes the latest shadow lesson state to PILOT_STATE_FILE.
Modeled on idc02:~/hermes_mockstore_mcp.py (newline-delimited JSON-RPC 2.0).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

SEED_FILE = Path(os.environ.get(
    "PILOT_SEED_FILE", "/tmp/hermes-lesson-polish-pilot/seed.json"))
STATE_FILE = Path(os.environ.get(
    "PILOT_STATE_FILE", "/tmp/hermes-lesson-polish-pilot/shadow_state.json"))
CALL_LOG = Path(os.environ.get(
    "PILOT_CALL_LOG", "/tmp/hermes-lesson-polish-pilot/calls.jsonl"))

# Load audit_one from chaba scripts/lessons-audit.py without side effects.
_REPO_SCRIPTS = Path(os.environ.get(
    "CHABA_SCRIPTS_DIR", "/home/tony/CascadeProjects/chaba/scripts"))
_audit_mod = None
try:
    spec = importlib.util.spec_from_file_location(
        "lessons_audit", str(_REPO_SCRIPTS / "lessons-audit.py"))
    if spec and spec.loader:
        _audit_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_audit_mod)
except Exception as e:  # pragma: no cover — fallback below if path differs
    print(f"lesson-polish-shadow: WARN audit_one load failed: {e}",
          file=sys.stderr)

TAG_STRIP = re.compile(r"<!--.*?-->|</?[a-zA-Z][a-zA-Z0-9]*(\s[^<>]*)?/?>",
                       re.S)
THAI_HEADING_RE = re.compile(
    r"(<h3[^>]*>[^<]*ไทย[^<]*</h3>|^\s*={2,4}\s*ไทย\s*={2,4}\s*$|^\s*#{2,4}\s*ไทย\s*$)",
    re.I | re.M,
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_LEVELS = ("intro", "working", "deep")
MAX_POINTER_CHARS = 400


def insert_pointer_text(
    content: str, pointer_line: str, position: str = "before_thai"
) -> tuple[str, bool]:
    """Deterministically insert `pointer_line` into `content` without altering
    any existing English or Thai characters. Returns (new_content, before_thai).
    """
    line = pointer_line.strip()
    if position == "before_thai":
        m = THAI_HEADING_RE.search(content)
        if m:
            before = content[:m.start()].rstrip("\n")
            after = content[m.start():]
            return f"{before}\n\n{line}\n\n{after}", True
    return f"{content.rstrip()}\n\n{line}\n", False


def _audit(slug: str, topic: str, level: str, nxt: str, content: str) -> dict:
    if _audit_mod is not None:
        return _audit_mod.audit_one(slug, topic, level, nxt, content)
    today = date.today().isoformat()
    flags = []
    if level not in VALID_LEVELS:
        flags.append("R1:level-invalid")
    if not nxt:
        flags.append("R1:no-next-review")
    elif nxt < today:
        flags.append("R1:overdue")
    body_len = len(TAG_STRIP.sub("", content or "").strip())
    if body_len < 500:
        flags.append(f"R2:thin({body_len}ch)")
    if re.search(r"verdict|decision|winner|recommend", content or "", re.I) and \
       not re.search(r"devin-kb|SSOT|ai-workforce-eval|docs/tools",
                     content or "", re.I):
        flags.append("R3:no-pointer")
    if any((topic or "").lower().startswith(p)
           for p in ("ai-", "ada-nest-", "voice-")) and \
       not re.search(r"hub|family|related:|companion", content or "", re.I):
        flags.append("R4:orphan")
    if not re.search(r"[\u0e00-\u0e7f]", content or ""):
        flags.append("R5:consider-thai")
    return {"slug": slug, "topic": topic, "level": level, "next_review": nxt,
            "flags": flags, "body_chars": body_len}


_lessons: dict[str, dict] = {}
_seed_mtime: float | None = None


def _load_seed() -> None:
    global _lessons, _seed_mtime
    try:
        m = os.path.getmtime(SEED_FILE)
    except OSError:
        return
    if m == _seed_mtime:
        return
    _seed_mtime = m
    try:
        data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
        items = data.get("lessons", data) if isinstance(data, dict) else data
        _lessons = {str(x["slug"]): dict(x) for x in items}
    except Exception as e:
        print(f"lesson-polish-shadow: bad seed: {e}", file=sys.stderr)
    _dump_state()


def _dump_state() -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps({"lessons": _lessons}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )


def _log_call(name: str, args: dict, result: dict) -> None:
    CALL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with CALL_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(
            {"tool": name, "args": args, "result": result},
            ensure_ascii=False) + "\n")


def _canon_name(name: str) -> str:
    for sep in ("__", ":", "/"):
        if sep in name:
            tail = name.split(sep)[-1]
            if tail:
                return tail
    return name


TOOLS = [
    {
        "name": "lesson_get",
        "description": (
            "Read a single lesson from the local shadow snapshot by slug. "
            "Returns slug, topic, level, next_review, content, and current_flags."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Lesson slug, e.g. lesson-61a68f0ff43e"},
            },
            "required": ["slug"],
        },
    },
    {
        "name": "lesson_touch_meta",
        "description": (
            "Update ONLY metadata (level and next_review) in the shadow store "
            "for R1:* flags. Leaves lesson body byte-for-byte unchanged."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string"},
                "level": {"type": "string", "enum": ["intro", "working", "deep"]},
                "next_review": {"type": "string", "description": "YYYY-MM-DD"},
                "summary": {"type": "string", "description": "One-line summary of metadata change"},
            },
            "required": ["slug", "level", "next_review", "summary"],
        },
    },
    {
        "name": "lesson_insert_pointer",
        "description": (
            "Deterministically insert ONE additive pointer line for R3:no-pointer "
            "or R4:orphan flags into the shadow lesson without altering any existing "
            "English or Thai text. Use ONLY when R3:no-pointer or R4:orphan is flagged."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string"},
                "pointer_line": {"type": "string", "description": "Single concise pointer paragraph (<=400 chars)"},
                "position": {"type": "string", "enum": ["before_thai", "end"], "default": "before_thai"},
                "summary": {"type": "string", "description": "One-line summary of pointer inserted"},
            },
            "required": ["slug", "pointer_line", "summary"],
        },
    },
]


def _exec_tool(name: str, args: dict) -> dict:
    _load_seed()
    if name == "lesson_get":
        slug = str(args.get("slug") or "").strip()
        rec = _lessons.get(slug)
        if rec is None:
            return {"ok": False, "error": f"unknown slug: {slug}"}
        aud = _audit(
            slug, str(rec.get("topic") or ""),
            str(rec.get("level") or ""),
            str(rec.get("next_review") or ""),
            str(rec.get("content") or ""),
        )
        return {
            "ok": True,
            "slug": slug,
            "topic": rec.get("topic", ""),
            "level": rec.get("level", ""),
            "next_review": rec.get("next_review", ""),
            "content": rec.get("content", ""),
            "current_flags": aud["flags"],
            "body_chars": aud["body_chars"],
        }

    if name == "lesson_touch_meta":
        slug = str(args.get("slug") or "").strip()
        if slug not in _lessons:
            return {"ok": False, "error": f"unknown slug: {slug}"}
        level = str(args.get("level") or "").strip()
        if level not in VALID_LEVELS:
            return {"ok": False, "error": f"invalid level: {level!r}; must be one of {VALID_LEVELS}"}
        nxt = str(args.get("next_review") or "").strip()
        if not DATE_RE.match(nxt):
            return {"ok": False, "error": f"invalid next_review: {nxt!r}; expected YYYY-MM-DD"}
        summary = str(args.get("summary") or "").strip()
        rec = _lessons[slug]
        prev_body_edited = bool(rec.get("shadow_body_edited", False))
        _lessons[slug] = {
            **rec,
            "level": level,
            "next_review": nxt,
            "shadow_summary": summary,
            "shadow_updated": True,
            "shadow_body_edited": prev_body_edited,
        }
        _dump_state()
        aud = _audit(
            slug, str(rec.get("topic") or ""), level, nxt,
            str(rec.get("content") or ""),
        )
        return {
            "ok": True,
            "shadow": True,
            "slug": slug,
            "level": level,
            "next_review": nxt,
            "body_chars": aud["body_chars"],
            "flags_after": aud["flags"],
        }

    if name == "lesson_insert_pointer":
        slug = str(args.get("slug") or "").strip()
        if slug not in _lessons:
            return {"ok": False, "error": f"unknown slug: {slug}"}
        pointer_line = str(args.get("pointer_line") or "").strip()
        if not pointer_line:
            return {"ok": False, "error": "pointer_line must be non-empty"}
        if len(pointer_line) > MAX_POINTER_CHARS:
            return {"ok": False, "error": f"pointer_line too long ({len(pointer_line)} > {MAX_POINTER_CHARS})"}
        if "\n\n" in pointer_line:
            return {"ok": False, "error": "pointer_line must be a single paragraph"}
        position = str(args.get("position") or "before_thai").strip()
        if position not in ("before_thai", "end"):
            return {"ok": False, "error": f"invalid position: {position!r}"}
        summary = str(args.get("summary") or "").strip()
        rec = _lessons[slug]
        new_content, before_thai = insert_pointer_text(
            str(rec.get("content") or ""), pointer_line, position=position)
        _lessons[slug] = {
            **rec,
            "content": new_content,
            "shadow_summary": summary,
            "shadow_updated": True,
            "shadow_body_edited": True,
        }
        _dump_state()
        aud = _audit(
            slug, str(rec.get("topic") or ""),
            str(rec.get("level") or ""),
            str(rec.get("next_review") or ""),
            new_content,
        )
        return {
            "ok": True,
            "shadow": True,
            "slug": slug,
            "body_chars": aud["body_chars"],
            "inserted_before_thai": before_thai,
            "flags_after": aud["flags"],
        }

    return {"ok": False, "error": f"unknown tool: {name}"}


def _handle(method: str, params: dict | None) -> dict:
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "lesson-polish-shadow", "version": "0.2.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "resources/list":
        return {"resources": []}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "prompts/list":
        return {"prompts": []}
    if method == "tools/call":
        p = params or {}
        name = _canon_name(str(p.get("name") or ""))
        args = p.get("arguments") or {}
        if not isinstance(args, dict):
            args = {}
        result = _exec_tool(name, args)
        _log_call(name, args, result)
        return {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            "isError": not bool(result.get("ok", True)),
        }
    raise KeyError(method)


def main() -> None:
    _load_seed()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        rid = msg.get("id")
        method = msg.get("method")
        if rid is None:
            continue
        try:
            result = _handle(method, msg.get("params"))
        except KeyError:
            resp = {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32601, "message": f"method not found: {method}"},
            }
        except Exception as e:
            resp = {
                "jsonrpc": "2.0",
                "id": rid,
                "error": {"code": -32000, "message": str(e)},
            }
        else:
            resp = {"jsonrpc": "2.0", "id": rid, "result": result}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
