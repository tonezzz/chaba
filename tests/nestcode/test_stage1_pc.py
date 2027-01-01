"""Unit tests for scripts/nestcode/stage1_pc.py (OPS-3891 Phase 1)."""
from __future__ import annotations

import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.nestcode import stage1_pc as s1  # noqa: E402


class _FakeResp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_extract_code_paths_filters_and_dedupes():
    spec = (
        "Update scripts/foo/bar.py and rust/mod/lib.rs; avoid ../escape.py "
        "and /abs/path.py. Also check scripts/foo/bar.py and helper.ts."
    )
    touched = ["host:tony-dell", "scripts/aaa/first.py", "scripts/foo/bar.py", "pkg/a.go", "../bad.py", "/etc/x.py"]
    assert s1.extract_code_paths(spec, touched) == [
        "scripts/foo/bar.py",
        "rust/mod/lib.rs",
        "helper.ts",
        "scripts/aaa/first.py",
        "pkg/a.go",
    ]


def test_extract_file_outline_python_ast_and_fallback(tmp_path: Path):
    py = tmp_path / "sample.py"
    py.write_text(
        'import os\n'
        'from pathlib import Path\n\n'
        'class Worker(Base):\n'
        '    """Runs tasks."""\n'
        '    async def run(self, x: int) -> bool:\n'
        '        """Execute one item."""\n'
        '        return True\n\n'
        'def helper(a: str, b: int = 1) -> str:\n'
        '    return a\n',
        encoding="utf-8",
    )
    out = s1.extract_file_outline(str(py), "sample.py")
    assert "import os" in out
    assert "class Worker(Base):" in out
    assert "async def run(self, x: int) -> bool:" in out
    assert "def helper(a: str, b: int=1) -> str:" in out

    bad = tmp_path / "broken.py"
    bad.write_text("import sys\ndef broken(x:\n    pass\n", encoding="utf-8")
    fb = s1.extract_file_outline(str(bad), "broken.py")
    assert "import sys" in fb
    assert "def broken(x:" in fb


def test_extract_file_outline_rust_and_ts(tmp_path: Path):
    rs = tmp_path / "lib.rs"
    rs.write_text(
        "use std::fs;\npub struct Cfg { pub n: usize }\npub fn parse(s: &str) -> bool { true }\n",
        encoding="utf-8",
    )
    rs_out = s1.extract_file_outline(str(rs), "lib.rs")
    assert "use std::fs;" in rs_out
    assert "pub struct Cfg" in rs_out
    assert "pub fn parse" in rs_out

    ts = tmp_path / "util.ts"
    ts.write_text(
        "import { foo } from './foo';\nexport interface Item { id: string }\nexport async function run(x: Item) {}\n",
        encoding="utf-8",
    )
    ts_out = s1.extract_file_outline(str(ts), "util.ts")
    assert "import { foo }" in ts_out
    assert "export interface Item" in ts_out
    assert "export async function run" in ts_out


def test_build_repo_context_containment_and_truncation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "secret.py"
    outside.write_text("def leak(): pass\n", encoding="utf-8")
    big = repo / "big.py"
    funcs = "\n".join(f"def fn_{i}(x: int) -> int:\n    return x\n" for i in range(40))
    big.write_text(funcs, encoding="utf-8")

    text, files = s1.build_repo_context(str(repo), ["../secret.py", "big.py"], max_bytes=220)
    assert "leak" not in text
    assert files == ["big.py"]
    assert "[truncated]" in text
    assert len(text.encode("utf-8")) <= 220


def test_build_repo_context_per_file_cap_prevents_starvation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    big1 = repo / "alpha.py"
    big1.write_text("\n".join(f"def alpha_{i}(x: int) -> int:\n    return x\n" for i in range(60)), encoding="utf-8")
    target = repo / "target.py"
    target.write_text("def primary_entry(flag: bool) -> str:\n    return 'ok'\n", encoding="utf-8")

    # Multi-file mode caps alpha.py so target.py is still included
    text, files = s1.build_repo_context(
        str(repo), ["alpha.py", "target.py"], max_bytes=1200, max_per_file_bytes=400
    )
    assert files == ["alpha.py", "target.py"]
    assert "def primary_entry" in text
    assert "[truncated]" in text
    assert len(text.encode("utf-8")) <= 1200

    # Single-file mode can still use the full max_bytes budget
    solo_text, solo_files = s1.build_repo_context(
        str(repo), ["alpha.py"], max_bytes=1000, max_per_file_bytes=300
    )
    assert solo_files == ["alpha.py"]
    assert len(solo_text.encode("utf-8")) > 500
    assert len(solo_text.encode("utf-8")) <= 1000


def test_extract_json_variants():
    assert s1.extract_json('{"pseudocode": "- step 1"}') == {"pseudocode": "- step 1"}
    assert s1.extract_json('```json\n{"pseudocode": ["a", "b"]}\n```') == {"pseudocode": "a\nb"}
    assert s1.extract_json('preamble {"pseudocode": "do x"} trailing') == {"pseudocode": "do x"}
    assert s1.extract_json('{"pseudocode": "   "}') is None
    assert s1.extract_json("not json") is None


def test_generate_stage1_pc_litellm_happy_and_400_fallback():
    captured_payloads: list[dict] = []

    def fake_urlopen(req, timeout=0):
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeResp({
            "choices": [{"message": {"content": '{"pseudocode": "- step 1\\n- step 2"}'}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 45},
        })

    with patch.object(s1, "litellm_key", return_value="k-test"), \
         patch("urllib.request.urlopen", side_effect=fake_urlopen):
        res = s1.generate_stage1_pc("Implement parser", backend="litellm", model="m1")
    assert res is not None and res["ok"] is True
    assert res["structured_mode"] == "json_schema"
    assert res["tokens_in"] == 120 and res["tokens_out"] == 45
    assert captured_payloads[0]["response_format"]["type"] == "json_schema"

    captured_payloads.clear()
    calls = {"n": 0}

    def fake_400_then_ok(req, timeout=0):
        calls["n"] += 1
        captured_payloads.append(json.loads(req.data.decode("utf-8")))
        if calls["n"] == 1:
            raise urllib.error.HTTPError(req.full_url, 400, "bad schema", {}, io.BytesIO(b""))
        return _FakeResp({
            "choices": [{"message": {"content": '{"pseudocode": "- fallback step"}'}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 20},
        })

    with patch.object(s1, "litellm_key", return_value="k-test"), \
         patch("urllib.request.urlopen", side_effect=fake_400_then_ok):
        res2 = s1.generate_stage1_pc("Implement parser", backend="litellm", model="m1")
    assert res2 is not None and res2["ok"] is True
    assert res2["structured_mode"] == "json_object"
    assert captured_payloads[1]["response_format"]["type"] == "json_object"


def test_generate_stage1_pc_ollama_schema():
    seen = {}

    def fake_urlopen(req, timeout=0):
        seen["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp({
            "response": '{"pseudocode": "- ollama step"}',
            "prompt_eval_count": 50,
            "eval_count": 15,
        })

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        res = s1.generate_stage1_pc("Do work", backend="ollama", model="qwen3:14b")
    assert res is not None and res["ok"] is True
    assert res["structured_mode"] == "ollama_schema"
    assert res["tokens_in"] == 50 and res["tokens_out"] == 15
    assert seen["payload"]["format"] == s1.PC_JSON_SCHEMA


def test_generate_stage1_pc_fail_open_and_closed():
    for exc_or_resp in (
        TimeoutError("timed out"),
        urllib.error.HTTPError("http://x", 500, "err", {}, io.BytesIO(b"")),
        _FakeResp({"choices": [{"message": {"content": "not json"}}]}),
        _FakeResp({"choices": [{"message": {"content": '{"pseudocode": ""}'}}]}),
    ):
        kwargs = {"side_effect": exc_or_resp} if isinstance(exc_or_resp, Exception) else {"return_value": exc_or_resp}
        with patch.object(s1, "litellm_key", return_value="k-test"), \
             patch("urllib.request.urlopen", **kwargs):
            assert s1.generate_stage1_pc("Task", fail_open=True) is None
            err = s1.generate_stage1_pc("Task", fail_open=False)
            assert err is not None and err["ok"] is False and "error" in err


def test_formatters():
    res = {"pseudocode": "- step A\n- step B", "model": "gemini-3.5-flash-lite-free", "latency_ms": 2140, "tokens_in": 300, "tokens_out": 150}
    block = s1.format_primer_block(res)
    assert "## STAGE-1 DRAFT PSEUDOCODE (ADVISORY)" in block
    assert "override this outline" in block
    assert "- step A" in block
    assert s1.format_comms_line(res) == "nestcode-pc injected (model=gemini-3.5-flash-lite-free, 2.1s, 450 tok)"
    assert s1.format_comms_line({"model": "m", "latency_ms": 500}) == "nestcode-pc injected (model=m, 0.5s, tok=n/a)"
