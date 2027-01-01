#!/usr/bin/env python3
"""NestCode Stage-1 pseudocode-only (pc) generator — module & CLI (OPS-3891 Phase 1).

Extracts the winning Stage-1 `pc` (pseudocode-only, no `tests[]`) contract from
evals/nestcode/run_eval.py into a stdlib-only helper with:
  - Structured JSON-schema output (LiteLLM `response_format`, Ollama `format`)
    with automatic HTTP 400 fallback to `json_object` on LiteLLM/OpenAI backends.
  - Repo signature grounding (<= 4 KB compact outline of imports + symbols from
    `action.touched_paths` and relative code paths mentioned in the spec).
  - Strict fail-open timeout semantics (`generate_stage1_pc(..., fail_open=True)`
    returns `None` on any error/timeout/parse failure so runner callers never block).

Usage:
  python3 scripts/nestcode/stage1_pc.py --card-id <id> --repo .
  python3 scripts/nestcode/stage1_pc.py --spec-file spec.md --repo . --format primer
  python3 scripts/nestcode/stage1_pc.py --prompt "Add retry jitter" --format text
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_LITELLM = os.environ.get("NESTCODE_LITELLM", "http://100.102.134.91:4000")
DEFAULT_OLLAMA = os.environ.get("NESTCODE_OLLAMA", "http://tony-omen:11434")
DEFAULT_BOARD_API = os.environ.get("BOARD_API", "https://idc03.taila0626a.ts.net:10000")
DEFAULT_MODEL = "gemini-3.5-flash-lite-free"
PROMPT_CAP = 6000
MAX_IMPORTS = 15

CODE_EXTS = (".py", ".rs", ".ts", ".tsx", ".js", ".mjs", ".go", ".sh")

PC_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"pseudocode": {"type": "string"}},
    "required": ["pseudocode"],
    "additionalProperties": False,
}

STAGE1_PC_TEMPLATE = """You are stage 1 of a two-stage code generator. Given the task below,
produce a JSON object with exactly one key:
  "pseudocode": a language-agnostic step-by-step algorithm (bullet lines ok)
{context_section}
Task:
{prompt}

Output ONLY the JSON object, no prose, no markdown fences."""

_SPEC_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.(?:py|rs|ts|tsx|js|mjs|go|sh))(?![A-Za-z0-9_/-]|\.[A-Za-z0-9_])"
)
_SPEC_BARE_FILE_RE = re.compile(
    r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9_.-]+\.(?:py|rs|ts|tsx|js|mjs|go|sh))(?![A-Za-z0-9_/-]|\.[A-Za-z0-9_])"
)
_PY_FALLBACK_RE = re.compile(r"^\s*(?:import |from |class |(?:async\s+)?def )")
_NON_PY_IMPORT_RE = re.compile(r"^\s*(?:use\s+|import\s+|from\s+|require\(|source\s+)")
_NON_PY_SYM_RE = re.compile(
    r"^\s*(?:"
    r"(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+|"
    r"(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|type|mod)\s+|"
    r"impl(?:<[^>]*>)?\s+|"
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class|interface|type)\s+|"
    r"func\s+|"
    r"[A-Za-z_][A-Za-z0-9_]*\s*\(\s*\)\s*\{"
    r")"
)


def litellm_key() -> str:
    """Fleet convention: env first, then ~/.config/secrets/litellm-*.env."""
    for var in ("LITELLM_KEY", "LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA", "LITELLM_KEY_ADA"):
        val = os.environ.get(var)
        if val:
            return val
    for name, vars_ in (
        (
            "litellm-keys.env",
            ("LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA", "LITELLM_KEY", "LITELLM_KEY_ADA"),
        ),
        ("litellm-chaba.env", ("LITELLM_KEY",)),
    ):
        path = os.path.join(os.path.expanduser("~"), ".config", "secrets", name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    for var in vars_:
                        if line.startswith(var + "="):
                            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _clean_rel_path(raw: str) -> str | None:
    p = raw.strip().strip("`'\"(),;:[]")
    if not p or p.startswith("host:") or p.startswith("/"):
        return None
    if "\\" in p:
        return None
    parts = p.split("/")
    if any(part in ("..", "") for part in parts):
        return None
    if not p.endswith(CODE_EXTS):
        return None
    return p


def extract_code_paths(spec: str, touched_paths: list[str] | None = None) -> list[str]:
    """Collect deduplicated safe relative code paths, prioritizing spec paths over touched_paths."""
    out: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        cleaned = _clean_rel_path(candidate)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)

    for m in _SPEC_PATH_RE.finditer(spec or ""):
        _add(m.group(1))
    for m in _SPEC_BARE_FILE_RE.finditer(spec or ""):
        _add(m.group(1))
    for tp in touched_paths or []:
        if isinstance(tp, str):
            _add(tp)
    return out


def _fmt_py_func(node: ast.FunctionDef | ast.AsyncFunctionDef, indent: str = "") -> list[str]:
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    try:
        args = ast.unparse(node.args)
    except Exception:
        args = "..."
    ret = ""
    if node.returns is not None:
        try:
            ret = f" -> {ast.unparse(node.returns)}"
        except Exception:
            ret = ""
    lines = [f"{indent}{prefix}{node.name}({args}){ret}:"]
    doc = ast.get_docstring(node, clean=True)
    if doc:
        first = doc.splitlines()[0].strip()[:100]
        if first:
            lines.append(f'{indent}    """{first}"""')
    return lines


def _extract_python_outline(source: str) -> str:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        lines = [ln.rstrip() for ln in source.splitlines() if _PY_FALLBACK_RE.match(ln)]
        return "\n".join(lines)

    imports: list[str] = []
    symbols: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if len(imports) < MAX_IMPORTS:
                try:
                    imports.append(ast.unparse(node))
                except Exception:
                    pass
        elif isinstance(node, ast.ClassDef):
            bases = ""
            if node.bases:
                try:
                    bases = f"({', '.join(ast.unparse(b) for b in node.bases)})"
                except Exception:
                    bases = ""
            symbols.append(f"class {node.name}{bases}:")
            doc = ast.get_docstring(node, clean=True)
            if doc:
                first = doc.splitlines()[0].strip()[:100]
                if first:
                    symbols.append(f'    """{first}"""')
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.extend(_fmt_py_func(item, indent="    "))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.extend(_fmt_py_func(node, indent=""))
    parts = imports + ([""] if imports and symbols else []) + symbols
    return "\n".join(parts)


def _extract_generic_outline(source: str) -> str:
    imports: list[str] = []
    symbols: list[str] = []
    for ln in source.splitlines():
        stripped = ln.rstrip()
        if not stripped:
            continue
        if _NON_PY_IMPORT_RE.match(stripped):
            if len(imports) < MAX_IMPORTS:
                imports.append(stripped)
        elif _NON_PY_SYM_RE.match(stripped):
            symbols.append(stripped[:160])
    parts = imports + ([""] if imports and symbols else []) + symbols
    return "\n".join(parts)


def extract_file_outline(abs_path: str, rel_path: str) -> str:
    """Extract a compact signature/import outline from a source file."""
    with open(abs_path, encoding="utf-8", errors="replace") as fh:
        source = fh.read()
    if rel_path.endswith(".py"):
        return _extract_python_outline(source)
    return _extract_generic_outline(source)


def build_repo_context(
    repo_root: str,
    paths: list[str],
    max_bytes: int = 4096,
    max_per_file_bytes: int = 1500,
) -> tuple[str, list[str]]:
    """Build a bounded signature-outline context block under repo_root."""
    if not repo_root or not paths or max_bytes <= 0:
        return "", []
    root_real = os.path.realpath(repo_root)
    valid: list[tuple[str, str]] = []
    for raw in paths:
        rel = _clean_rel_path(raw)
        if not rel:
            continue
        abs_cand = os.path.realpath(os.path.join(root_real, rel))
        if os.path.commonpath([root_real, abs_cand]) != root_real:
            continue
        if not os.path.isfile(abs_cand):
            continue
        valid.append((rel, abs_cand))
    if not valid:
        return "", []

    multi = len(valid) > 1 and max_per_file_bytes > 0
    chunks: list[str] = []
    included: list[str] = []
    used = 0
    marker = "\n[truncated]\n"
    marker_len = len(marker.encode("utf-8"))

    for rel, abs_cand in valid:
        try:
            outline = extract_file_outline(abs_cand, rel).strip()
        except OSError:
            continue
        if not outline:
            continue
        sep = 1 if chunks else 0
        remaining_total = max_bytes - used - sep
        if remaining_total <= marker_len + 20:
            break
        block = f"# {rel}\n{outline}\n"
        block_bytes = len(block.encode("utf-8"))
        file_cap = min(max_per_file_bytes, remaining_total) if multi else remaining_total
        if block_bytes <= file_cap:
            chunks.append(block)
            included.append(rel)
            used += block_bytes + sep
        else:
            keep = file_cap - marker_len
            if keep > 40:
                encoded = block.encode("utf-8")[:keep]
                piece = encoded.decode("utf-8", errors="ignore").rstrip() + marker
                chunks.append(piece)
                included.append(rel)
                used += len(piece.encode("utf-8")) + sep
            if not multi:
                break

    text = "\n".join(chunks).strip()
    if len(text.encode("utf-8")) > max_bytes:
        budget = max(0, max_bytes - len("\n[truncated]".encode("utf-8")))
        text = text.encode("utf-8")[:budget].decode("utf-8", errors="ignore").rstrip() + "\n[truncated]"
    return text, included


def extract_json(text: str) -> dict[str, Any] | None:
    """Parse JSON object from raw model output, handling fences and list pseudocode."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?|```$", "", cleaned, flags=re.M).strip()
    data: Any = None
    try:
        data = json.loads(cleaned)
    except Exception:
        m = re.search(r"\{.*\}", cleaned, flags=re.S)
        if m:
            try:
                data = json.loads(m.group(0))
            except Exception:
                return None
    if not isinstance(data, dict):
        return None
    pc = data.get("pseudocode")
    if isinstance(pc, list):
        pc = "\n".join(str(x) for x in pc)
    if not isinstance(pc, str) or not pc.strip():
        return None
    return {"pseudocode": pc.strip()}


def _build_prompt(spec: str, context_text: str) -> str:
    if context_text:
        context_section = (
            "\nRepo file outlines (existing symbols to respect):\n"
            f"{context_text}\n"
        )
    else:
        context_section = ""
    return STAGE1_PC_TEMPLATE.format(
        context_section=context_section,
        prompt=(spec or "").strip()[:PROMPT_CAP],
    )


def _post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str], timeout_s: float
) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=max(0.5, timeout_s)) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _call_chat_completions(
    base: str,
    model: str,
    prompt: str,
    max_tokens: int,
    timeout_s: float,
    headers: dict[str, str],
) -> tuple[str, dict[str, Any], str]:
    url = base.rstrip("/") + "/v1/chat/completions"
    deadline = time.monotonic() + timeout_s
    modes = [
        (
            "json_schema",
            {
                "type": "json_schema",
                "json_schema": {
                    "name": "stage1_pc",
                    "strict": True,
                    "schema": PC_JSON_SCHEMA,
                },
            },
        ),
        ("json_object", {"type": "json_object"}),
    ]
    last_err: Exception | None = None
    for idx, (mode, response_format) in enumerate(modes):
        remaining = deadline - time.monotonic()
        if remaining <= 0.2:
            raise TimeoutError("stage1_pc deadline exceeded")
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
            "response_format": response_format,
        }
        try:
            d = _post_json(url, payload, headers, remaining)
            msg = d["choices"][0]["message"]
            content = msg.get("content")
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError("empty content in completion response")
            return content, d.get("usage") or {}, mode
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 400 and idx == 0:
                continue
            raise
    assert last_err is not None
    raise last_err


def _call_litellm(
    base: str, model: str, prompt: str, max_tokens: int, timeout_s: float
) -> tuple[str, dict[str, Any], str]:
    key = litellm_key()
    if not key:
        raise RuntimeError(
            "no litellm key (env LITELLM_KEY* or ~/.config/secrets/litellm-*.env)"
        )
    return _call_chat_completions(
        base, model, prompt, max_tokens, timeout_s, {"Authorization": f"Bearer {key}"}
    )


def _call_openai(
    base: str, model: str, prompt: str, max_tokens: int, timeout_s: float
) -> tuple[str, dict[str, Any], str]:
    return _call_chat_completions(base, model, prompt, max_tokens, timeout_s, {})


def _call_ollama(
    base: str, model: str, prompt: str, max_tokens: int, timeout_s: float
) -> tuple[str, dict[str, Any], str]:
    url = base.rstrip("/") + "/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "format": PC_JSON_SCHEMA,
        "options": {"temperature": 0.2, "num_predict": max_tokens},
    }
    d = _post_json(url, payload, {}, timeout_s)
    content = d.get("response")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("empty response from ollama")
    usage = {
        "prompt_tokens": d.get("prompt_eval_count"),
        "completion_tokens": d.get("eval_count"),
    }
    return content, usage, "ollama_schema"


def generate_stage1_pc(
    spec: str,
    *,
    repo_root: str | None = None,
    touched_paths: list[str] | None = None,
    context_files: list[str] | None = None,
    backend: str = "litellm",
    model: str = DEFAULT_MODEL,
    base_url: str | None = None,
    timeout_s: float = 15.0,
    max_tokens: int = 1024,
    max_context_bytes: int = 4096,
    max_per_file_bytes: int = 1500,
    fail_open: bool = True,
) -> dict[str, Any] | None:
    """Generate a Stage-1 pseudocode-only (`pc`) outline.

    Returns a structured dict on success; on any error, timeout, or parse failure
    returns `None` when `fail_open=True`, else `{"ok": False, "error": ...}`.
    """
    t0 = time.monotonic()
    try:
        if not (spec or "").strip():
            raise ValueError("empty spec")
        if context_files is not None:
            paths = list(context_files)
        else:
            paths = extract_code_paths(spec, touched_paths)
        context_text, included_files = (
            build_repo_context(
                repo_root,
                paths,
                max_bytes=max_context_bytes,
                max_per_file_bytes=max_per_file_bytes,
            )
            if repo_root
            else ("", [])
        )
        prompt = _build_prompt(spec, context_text)

        if backend == "litellm":
            raw, usage, mode = _call_litellm(
                base_url or DEFAULT_LITELLM, model, prompt, max_tokens, timeout_s
            )
        elif backend == "ollama":
            raw, usage, mode = _call_ollama(
                base_url or DEFAULT_OLLAMA, model, prompt, max_tokens, timeout_s
            )
        elif backend == "openai":
            if not base_url:
                raise ValueError("--base-url required for openai backend")
            raw, usage, mode = _call_openai(base_url, model, prompt, max_tokens, timeout_s)
        else:
            raise ValueError(f"unsupported backend: {backend}")

        parsed = extract_json(raw)
        if not parsed:
            raise ValueError("invalid stage1_pc JSON payload")

        return {
            "ok": True,
            "pseudocode": parsed["pseudocode"],
            "model": model,
            "backend": backend,
            "latency_ms": int(round((time.monotonic() - t0) * 1000)),
            "tokens_in": usage.get("prompt_tokens"),
            "tokens_out": usage.get("completion_tokens"),
            "context_files": included_files,
            "context_bytes": len(context_text.encode("utf-8")),
            "structured_mode": mode,
        }
    except Exception as e:  # noqa: BLE001 — fail-open boundary
        if fail_open:
            return None
        return {
            "ok": False,
            "error": f"{type(e).__name__}: {e}"[:400],
            "model": model,
            "backend": backend,
            "latency_ms": int(round((time.monotonic() - t0) * 1000)),
        }


def format_primer_block(result: dict[str, Any]) -> str:
    """Render advisory primer markdown block with anti-anchoring disclaimer."""
    return (
        "## STAGE-1 DRAFT PSEUDOCODE (ADVISORY)\n\n"
        "> Advisory algorithm outline generated from spec + repo signatures. "
        "Actual codebase conventions, types, and compiler/test errors always override this outline.\n\n"
        f"{result['pseudocode'].strip()}\n"
    )


def format_comms_line(result: dict[str, Any]) -> str:
    """Render concise board comms line matching runner-agent primer style."""
    secs = (result.get("latency_ms") or 0) / 1000.0
    tin = result.get("tokens_in")
    tout = result.get("tokens_out")
    if tin is not None or tout is not None:
        tok = (tin or 0) + (tout or 0)
        tok_part = f"{tok} tok"
    else:
        tok_part = "tok=n/a"
    return f"nestcode-pc injected (model={result.get('model')}, {secs:.1f}s, {tok_part})"


def fetch_card(
    card_id: str, board_api: str = DEFAULT_BOARD_API, timeout_s: float = 10.0
) -> dict[str, Any]:
    """Fetch a single card record from board-api."""
    ctx = ssl._create_unverified_context()
    url = f"{board_api.rstrip('/')}/card/{card_id}"
    with urllib.request.urlopen(url, context=ctx, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return data.get("card", data)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="NestCode Stage-1 pseudocode-only (pc) CLI")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--card-id", help="Fetch spec + touched_paths from board-api")
    src.add_argument("--spec-file", help="Path to spec text file ('-' for stdin)")
    src.add_argument("--prompt", help="Inline spec/prompt text")

    ap.add_argument("--repo", default=None, help="Repo root for signature grounding")
    ap.add_argument("--context-files", default=None, help="Comma-separated relative file list")
    ap.add_argument("--backend", choices=("litellm", "ollama", "openai"), default="litellm")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--board-api", default=DEFAULT_BOARD_API)
    ap.add_argument("--timeout", type=float, default=15.0)
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--max-context-bytes", type=int, default=4096)
    ap.add_argument("--max-per-file-bytes", type=int, default=1500)
    ap.add_argument("--format", choices=("json", "primer", "text"), default="json")
    ap.add_argument("--out", default=None, help="Optional output file path")
    args = ap.parse_args(argv)

    touched_paths: list[str] | None = None
    if args.card_id:
        card = fetch_card(args.card_id, board_api=args.board_api)
        spec = (card.get("spec") or card.get("brief") or "").strip()
        if card.get("title") and spec:
            spec = f"{card['title']}\n\n{spec}"
        touched_paths = ((card.get("action") or {}).get("touched_paths") or [])
    elif args.spec_file == "-":
        spec = sys.stdin.read()
    elif args.spec_file:
        with open(args.spec_file, encoding="utf-8", errors="replace") as fh:
            spec = fh.read()
    else:
        spec = args.prompt

    ctx_files = (
        [p.strip() for p in args.context_files.split(",") if p.strip()]
        if args.context_files is not None
        else None
    )

    res = generate_stage1_pc(
        spec,
        repo_root=args.repo,
        touched_paths=touched_paths,
        context_files=ctx_files,
        backend=args.backend,
        model=args.model,
        base_url=args.base_url,
        timeout_s=args.timeout,
        max_tokens=args.max_tokens,
        max_context_bytes=args.max_context_bytes,
        max_per_file_bytes=args.max_per_file_bytes,
        fail_open=False,
    )
    assert res is not None

    if args.format == "json":
        rendered = json.dumps(res, indent=2, ensure_ascii=False)
    elif args.format == "primer" and res.get("ok"):
        rendered = format_primer_block(res)
    elif args.format == "text" and res.get("ok"):
        rendered = res["pseudocode"]
    else:
        rendered = json.dumps(res, indent=2, ensure_ascii=False)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(rendered + ("\n" if not rendered.endswith("\n") else ""))
    print(rendered)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
