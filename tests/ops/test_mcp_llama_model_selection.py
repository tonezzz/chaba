"""mcp-llama Ollama model-selection contract (OPS-3744).

The server may run against model-zoo hosts. An explicit LLAMA_OLLAMA_MODEL
must win over /api/tags ordering; otherwise mcp-llama can silently pick a
large coder model just because it happens to be first in the tags list.
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "mcp-servers/mcp-llama/server.py"


class _FastMCP:
    def __init__(self, *_args, **_kwargs):
        pass

    def tool(self):
        return lambda fn: fn


def load_server():
    mcp_mod = types.ModuleType("mcp")
    server_mod = types.ModuleType("mcp.server")
    fastmcp_mod = types.ModuleType("mcp.server.fastmcp")
    fastmcp_mod.FastMCP = _FastMCP
    saved = {k: sys.modules.get(k) for k in
             ("mcp", "mcp.server", "mcp.server.fastmcp")}
    sys.modules["mcp"] = mcp_mod
    sys.modules["mcp.server"] = server_mod
    sys.modules["mcp.server.fastmcp"] = fastmcp_mod
    try:
        spec = importlib.util.spec_from_file_location("mcp_llama_server_test", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for key, old in saved.items():
            if old is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = old


mod = load_server()


class ModelSelection(unittest.TestCase):
    def test_explicit_model_argument_wins(self):
        with mock.patch.object(mod, "ENV_OLLAMA_MODEL", "llama3.2:3b"):
            self.assertEqual(mod._ollama_model("hermes3:8b"), "hermes3:8b")

    def test_env_default_wins_over_tags_order(self):
        with mock.patch.object(mod, "ENV_OLLAMA_MODEL", "llama3.2:3b"), \
                mock.patch.object(mod, "_request") as req:
            self.assertEqual(mod._ollama_model(None), "llama3.2:3b")
            req.assert_not_called()

    def test_tags_first_non_embed_is_only_the_no_env_fallback(self):
        body = {"models": [
            {"name": "nomic-embed-text:latest"},
            {"name": "qwen2.5-coder:7b"},
        ]}
        with mock.patch.object(mod, "ENV_OLLAMA_MODEL", None), \
                mock.patch.object(mod, "_request", return_value=(200, body)):
            self.assertEqual(mod._ollama_model(None), "qwen2.5-coder:7b")


if __name__ == "__main__":
    unittest.main()
