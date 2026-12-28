"""Agent-lane hardening guards in scripts/bench-edu-manage.py.

Covers the 2026-12-28 production-readiness changes:
- read-only reply grounding check (meta narration vs actual answer)
- timeout retry cap separate from transient-error retries
- recall force-search nudge and read-only answer nudge
- soft task-budget forced final answer without tools
- per-host benchmark lock
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/ada"))
spec = importlib.util.spec_from_file_location(
    "bench_edu_manage_guards", REPO / "scripts/bench-edu-manage.py")
bench = importlib.util.module_from_spec(spec)
sys.modules["bench_edu_manage_guards"] = bench
spec.loader.exec_module(bench)


def _tool_call(name, args):
    return {"id": "1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


class FakeStore:
    def __init__(self):
        self.recs = {
            "lesson-abdcd6c6c5e1": {
                "slug": "lesson-abdcd6c6c5e1",
                "topic": "spaced repetition",
                "title": "Education — spaced repetition",
                "content": "",
            },
        }

    def search(self, q):
        return [{"slug": "lesson-abdcd6c6c5e1", "topic": "spaced repetition",
                 "title": "Education — spaced repetition"}]

    def list_all(self):
        return [{"slug": "lesson-abdcd6c6c5e1",
                 "topic": "spaced repetition"}]

    def get(self, slug):
        return self.recs.get(slug, {"error": "not found"})

    def due(self):
        return [{"slug": "lesson-abdcd6c6c5e1",
                 "topic": "spaced repetition"}]


def _usage():
    return {"prompt_tokens": 1, "completion_tokens": 1}


class ReplyGrounding(unittest.TestCase):
    def test_answer_grounded_requires_tool_result_content(self):
        calls = [{"tool": "lessons_due", "args": {}, "result": {
            "due": [{"slug": "lesson-abdcd6c6c5e1",
                     "topic": "spaced repetition"}]}}]
        self.assertTrue(bench._answer_grounded(
            "due: lesson-abdcd6c6c5e1", calls))
        self.assertTrue(bench._answer_grounded(
            "Due now: spaced repetition (lesson-abdcd6c6c5e1)", calls))
        # meta narration of what the agent did is NOT an answer
        self.assertFalse(bench._answer_grounded(
            "User asked for due lessons list, not a new or updated lesson.",
            calls))
        self.assertFalse(bench._answer_grounded("", calls))


class TimeoutRetryCap(unittest.TestCase):
    def test_timeout_stops_after_one_retry(self):
        lane = bench.AgentLane("t", "http://x/v1", "k", "m", 1,
                               timeout_retries=1)
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise TimeoutError("timed out")

        with mock.patch.object(urllib.request, "urlopen", boom), \
                mock.patch.object(bench.time, "sleep"):
            _, _, _, err = lane._chat([{"role": "user", "content": "x"}], None)
        self.assertEqual(calls["n"], 2)
        self.assertIn("timed out", err)

    def test_transient_connection_error_rides_out_gateway_reset(self):
        lane = bench.AgentLane("t", "http://x/v1", "k", "m", 1)
        calls = {"n": 0}

        def boom(*a, **k):
            calls["n"] += 1
            raise OSError("connection reset")

        with mock.patch.object(urllib.request, "urlopen", boom), \
                mock.patch.object(bench.time, "sleep"):
            _, _, _, _ = lane._chat([{"role": "user", "content": "x"}], None)
        # retries=2 defaults -> 5 connection attempts (retries + 2 extra)
        self.assertEqual(calls["n"], 5)


class RunTaskGuards(unittest.TestCase):
    def test_recall_without_search_is_nudged(self):
        lane = bench.AgentLane("t", "http://x/v1", "k", "m", 10)
        seq = [
            ({"content": "none"}, _usage(), "m", None),
            ({"content": "", "tool_calls": [
                _tool_call("lesson_search",
                           {"query": "spaced repetition"})]},
             _usage(), "m", None),
            ({"content": "lesson-abdcd6c6c5e1"}, _usage(), "m", None),
        ]
        it = iter(seq)
        lane._chat = lambda *a, **k: next(it)
        rec = lane.run_task("Tony asks: spaced repetition?", FakeStore(),
                            force_search=True)
        self.assertIsNone(rec["err"])
        self.assertEqual(len(rec["calls"]), 1)
        self.assertIn("lesson-abdcd6c6c5e1", rec["final_text"])

    def test_meta_reply_is_nudged_to_the_answer(self):
        lane = bench.AgentLane("t", "http://x/v1", "k", "m", 10)
        seq = [
            ({"content": "", "tool_calls": [
                _tool_call("lessons_due", {})]}, _usage(), "m", None),
            ({"content": "User asked for due lessons list, not a new or "
                         "updated lesson."}, _usage(), "m", None),
            ({"content": "Due now: spaced repetition — "
                         "lesson-abdcd6c6c5e1"}, _usage(), "m", None),
        ]
        it = iter(seq)
        lane._chat = lambda *a, **k: next(it)
        rec = lane.run_task("Which lessons are due?", FakeStore(),
                            require_answer=True)
        self.assertIsNone(rec["err"])
        self.assertEqual(rec["llm_calls"], 3)
        self.assertIn("lesson-abdcd6c6c5e1", rec["final_text"])

    def test_task_budget_forces_final_call_without_tools(self):
        lane = bench.AgentLane("t", "http://x/v1", "k", "m", 10,
                               task_budget=1)
        seen_tools = []

        def fake_chat(messages, tools, response_format=None):
            seen_tools.append(tools)
            if len(seen_tools) == 1:
                return ({"content": "", "tool_calls": [
                    _tool_call("lessons_due", {})]}, _usage(), "m", None)
            return ({"content": "Due: spaced repetition "
                                "lesson-abdcd6c6c5e1"},
                    _usage(), "m", None)

        lane._chat = fake_chat

        def step_time():
            # 0s at task start and first loop check; 5s after the first
            # tool round so the next loop check crosses the 1s budget.
            return 1000.0 if len(seen_tools) == 0 else 1005.0

        with mock.patch.object(bench.time, "time", step_time):
            rec = lane.run_task("Which lessons are due?", FakeStore(),
                                require_answer=True)
        self.assertIsNone(rec["err"])
        self.assertIsNone(seen_tools[-1])
        self.assertIn("lesson-abdcd6c6c5e1", rec["final_text"])


class JudgeFallback(unittest.TestCase):
    def test_judge_falls_back_to_gateway_model(self):
        drafts = [{"lane": "clawbot", "task": "t1", "slug": "lesson-1",
                   "topic": "x", "q": "question",
                   "html": "<p>" + "word " * 20 + "</p>"}]
        calls = []

        def fake_generate_json(prompt, model, **kw):
            calls.append((model, kw.get("base_url_override")))
            if kw.get("base_url_override"):
                return {"direct_answer": 5, "accuracy": 5, "structure": 5,
                        "hygiene": 5, "length": 5}
            return None

        with mock.patch.object(bench.gemini_rest, "generate_json",
                               side_effect=fake_generate_json), \
                mock.patch.object(bench.time, "sleep"):
            counts = bench.judge_drafts(
                drafts, key="direct-key",
                fallbacks=[("http://gw:4000", "gw-key",
                            "gemini-3.5-flash-lite-free")])
        self.assertEqual(counts, {"gemini-3.5-flash-lite-free": 1})
        self.assertEqual(drafts[0]["judge_model"],
                         "gemini-3.5-flash-lite-free")
        self.assertEqual(len(calls), 2)


class HostLock(unittest.TestCase):
    def test_second_lock_on_same_host_is_refused(self):
        url = f"http://locktest-{bench.os.getpid()}.invalid:9/v1"
        held = bench._acquire_host_locks([url])
        try:
            with self.assertRaises(SystemExit) as cm:
                bench._acquire_host_locks([url])
            self.assertEqual(cm.exception.code, 3)
        finally:
            for f in held:
                f.close()


if __name__ == "__main__":
    unittest.main()
