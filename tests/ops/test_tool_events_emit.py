"""tool-events.py emit-ada / emit-ada-ocb (card
nesttools-telemetry-schedule-emit-devin-00af50).

Pins the canonical-event contract for the two post-hoc ada emitters:
schema fields, event_id dedupe, call/result pairing -> latency_ms,
interrupted/orphan handling, ok/error_type mapping, and the
secret-scrubbing rule (no args/result payloads in events).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/nesttools/tool-events.py"

spec = importlib.util.spec_from_file_location("tool_events", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["tool_events"] = mod
spec.loader.exec_module(mod)


def _ts(dt: datetime) -> str:
    # call-logs write second-precision ts — latency is second-granular
    return dt.astimezone().isoformat(timespec="seconds")


def _call_log_line(ts: datetime, session: str, cid: str, name: str):
    return {"ts": _ts(ts), "session_id": session, "event": "function_call",
            "id": cid, "name": name, "args": {"secret": "ARGSPAYLOAD"}}


def _result_log_line(ts: datetime, session: str, cid: str, name: str,
                     result):
    return {"ts": _ts(ts), "session_id": session,
            "event": "function_result", "id": cid, "name": name,
            "result": result,
            "result_full": {"payload": "FULLPAYLOAD"}}


class EmitAda(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.sink = self.dir / "sink.jsonl"
        self.now = datetime.now().astimezone()

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, lines):
        p = self.dir / name
        p.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
        return p

    def _events(self):
        return [json.loads(l) for l in self.sink.read_text().splitlines()]

    def test_pair_yields_latency_and_ok(self):
        t0 = self.now - timedelta(minutes=5)
        self._write("2026-12-08-sess1.jsonl", [
            _call_log_line(t0, "sess1", "c1", "ada_memory_search"),
            _result_log_line(t0 + timedelta(seconds=2), "sess1",
                             "c1", "ada_memory_search", {"ok": True}),
        ])
        res = mod.emit_ada(self.dir, "ada-voice", self.sink)
        self.assertEqual(res["emitted"], 1)
        ev = self._events()[0]
        self.assertEqual(ev["lane"], "ada-voice")
        self.assertEqual(ev["session"], "sess1")
        self.assertEqual(ev["tool"], "ada_memory_search")
        self.assertTrue(ev["ok"])
        self.assertIsNone(ev["error_type"])
        self.assertEqual(ev["latency_ms"], 2000)
        self.assertEqual(ev["event_id"].split(":")[0], "ada-voice")

    def test_failed_result_maps_failed_status(self):
        t0 = self.now - timedelta(minutes=5)
        self._write("2026-12-08-s.jsonl", [
            _call_log_line(t0, "s", "c9", "tool_x"),
            _result_log_line(t0, "s", "c9", "tool_x",
                             {"ok": False, "error": "boom"}),
        ])
        mod.emit_ada(self.dir, "ada-dev", self.sink)
        ev = self._events()[0]
        self.assertFalse(ev["ok"])
        self.assertEqual(ev["error_type"], "failed_status")

    def test_unpaired_old_call_is_interrupted_young_deferred(self):
        old = self.now - timedelta(hours=2)
        young = self.now - timedelta(seconds=30)
        self._write("2026-12-08-s.jsonl", [
            _call_log_line(old, "s", "old1", "tool_a"),
            _call_log_line(young, "s", "young1", "tool_b"),
        ])
        mod.emit_ada(self.dir, "ada-voice", self.sink, grace_s=1800)
        evs = {e["tool"]: e for e in self._events()}
        self.assertIn("tool_a", evs)
        self.assertFalse(evs["tool_a"]["ok"])
        self.assertEqual(evs["tool_a"]["error_type"], "interrupted")
        self.assertNotIn("tool_b", evs)  # deferred to next run

    def test_orphan_result_still_emits(self):
        t0 = self.now - timedelta(minutes=5)
        self._write("2026-12-08-s.jsonl", [
            _result_log_line(t0, "s", "orphan1", "tool_c",
                             {"ok": True}),
        ])
        mod.emit_ada(self.dir, "ada-voice", self.sink)
        ev = self._events()[0]
        self.assertTrue(ev["ok"])
        self.assertIsNone(ev["latency_ms"])

    def test_idempotent_rerun_and_no_payload_leak(self):
        t0 = self.now - timedelta(minutes=5)
        self._write("2026-12-08-s.jsonl", [
            _call_log_line(t0, "s", "c1", "tool_d"),
            _result_log_line(t0, "s", "c1", "tool_d", {"ok": True}),
        ])
        mod.emit_ada(self.dir, "ada-voice", self.sink)
        res2 = mod.emit_ada(self.dir, "ada-voice", self.sink)
        self.assertEqual(res2["emitted"], 0)
        self.assertEqual(len(self._events()), 1)
        blob = self.sink.read_text()
        self.assertNotIn("ARGSPAYLOAD", blob)
        self.assertNotIn("FULLPAYLOAD", blob)
        self.assertNotIn("args", blob)

    def test_duplicate_call_ids_pair_positionally(self):
        # synthetic sessions reuse one call id — nth call pairs with
        # nth result and event_ids get a ~i suffix so none collapse
        t0 = self.now - timedelta(minutes=5)
        lines = []
        for i in range(3):
            lines.append(_call_log_line(t0, "s", "ms-1", "tool_x"))
            lines.append(_result_log_line(
                t0 + timedelta(seconds=1), "s", "ms-1", "tool_x",
                {"ok": True}))
        self._write("2026-12-08-s.jsonl", lines)
        mod.emit_ada(self.dir, "ada-voice", self.sink)
        evs = self._events()
        self.assertEqual(len(evs), 3)
        self.assertEqual(
            sorted(e["event_id"].rsplit(":", 1)[-1] for e in evs),
            ["ms-1", "ms-1~1", "ms-1~2"])
        self.assertTrue(all(e["ok"] for e in evs))
        # rerun dedupes all three
        res2 = mod.emit_ada(self.dir, "ada-voice", self.sink)
        self.assertEqual(res2["emitted"], 0)
        self.assertEqual(res2["skipped_existing"], 3)

    def test_missing_dir_errors(self):
        res = mod.emit_ada(self.dir / "nope", "ada-voice", self.sink)
        self.assertIn("error", res)


class EmitAdaOcb(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.sink = self.dir / "sink.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _events(self):
        return [json.loads(l) for l in self.sink.read_text().splitlines()]

    def test_entries_emit_with_latency_and_scrub(self):
        lines = [
            {"ts": "2026-12-08T21:00:09+0700",
             "event": "startup", "bridge_version": "git-x",
             "tools_count": 30, "pid": 1},
            {"ts": "2026-12-08T21:00:10+0700", "tool": "ada_preflight",
             "elapsed_s": 0.073, "args": {"q": "SECRETARG"},
             "result_preview": "{\"ok\": true}", "ok": True},
            {"ts": "2026-12-08T21:00:11+0700", "tool": "ada_card",
             "elapsed_s": 1.5, "ok": False},
            {"ts": "2026-12-08T21:00:12+0700", "tool": "ada_boom",
             "elapsed_s": 0.1, "error": "Traceback..."},
        ]
        (self.dir / "calls.jsonl").write_text(
            "\n".join(json.dumps(l) for l in lines) + "\n")
        res = mod.emit_ada_ocb(self.dir, self.sink)
        self.assertEqual(res["emitted"], 3)  # startup line skipped
        evs = self._events()
        self.assertEqual([e["tool"] for e in evs],
                         ["ada_preflight", "ada_card", "ada_boom"])
        self.assertEqual(evs[0]["latency_ms"], 73)
        self.assertTrue(evs[0]["ok"])
        self.assertFalse(evs[1]["ok"])
        self.assertEqual(evs[1]["error_type"], "failed_status")
        self.assertFalse(evs[2]["ok"])
        self.assertEqual(evs[2]["error_type"], "unknown")
        for e in evs:
            self.assertEqual(e["lane"], "ada-ocb")
            self.assertEqual(e["session"], "ocb")
        blob = self.sink.read_text()
        self.assertNotIn("SECRETARG", blob)
        self.assertNotIn("result_preview", blob)
        # ts normalized to colon-offset ISO for py3.10-safe census
        self.assertIn("+07:00", evs[0]["ts"])

    def test_idempotent_and_rotation_safe(self):
        line = {"ts": "2026-12-08T21:00:10+0700", "tool": "t",
                "elapsed_s": 0.01, "ok": True}
        (self.dir / "calls.jsonl").write_text(json.dumps(line) + "\n")
        mod.emit_ada_ocb(self.dir, self.sink)
        # rotated copy — same content must dedupe on event_id
        (self.dir / "calls.jsonl.1").write_text(json.dumps(line) + "\n")
        res = mod.emit_ada_ocb(self.dir, self.sink)
        self.assertEqual(res["emitted"], 0)
        self.assertEqual(len(self._events()), 1)

    def test_missing_log_errors(self):
        res = mod.emit_ada_ocb(self.dir, self.sink)
        self.assertIn("error", res)


class EmitOpencode(unittest.TestCase):
    """emit-opencode — v1 `part` + v2 `session_message` tool parts."""

    def setUp(self):
        import sqlite3
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.sink = self.dir / "sink.jsonl"
        self.db = self.dir / "opencode.db"
        self.now_ms = int(self._now().timestamp() * 1000)
        con = sqlite3.connect(self.db)
        con.executescript("""
            create table part (id text primary key, message_id text,
                session_id text, time_created int, time_updated int,
                data text);
            create table session_message (id text primary key,
                session_id text, type text, seq int, time_created int,
                time_updated int, data text);
        """)
        self.con = con

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def _now(self):
        return datetime.now().astimezone()

    def _events(self):
        return [json.loads(l) for l in self.sink.read_text().splitlines()]

    def _v1_part(self, pid, sid, tool, status, start, end, err=None,
                 call_id="call-x"):
        st = {"status": status, "input": {"command": "SECRETARG"},
              "time": {"start": start, "end": end}}
        if err is not None:
            st["error"] = err
        self.con.execute(
            "insert into part values (?,?,?,?,?,?)",
            (pid, "m" + pid, sid, start, end,
             json.dumps({"type": "tool", "tool": tool,
                         "callID": call_id, "state": st})))

    def _v2_msg(self, mid, sid, tools):
        content = [{"type": "tool", "id": t[0], "name": t[1],
                    "state": {"status": t[2],
                              "input": {"filePath": "SECRETARG"},
                              **({"error": t[4]} if len(t) > 4 else {})},
                    "time": {"created": t[3][0], "ran": t[3][1],
                             "completed": t[3][2]}}
                   for t in tools]
        self.con.execute(
            "insert into session_message values (?,?,?,?,?,?,?)",
            (mid, sid, "assistant", 1, self.now_ms, self.now_ms,
             json.dumps({"content": content,
                         "finish": "stop"})))

    def test_both_schemas_emit_with_latency(self):
        t0 = self.now_ms - 5000
        self._v1_part("p1", "ses_old", "bash", "completed",
                      t0, t0 + 800, call_id="call-1")
        self._v2_msg("msg1", "ses_new", [
            ("call-2", "read", "completed", (t0, t0 + 10, t0 + 60)),
        ])
        self.con.commit()
        res = mod.emit_opencode(self.db, self.sink, days=30)
        self.assertEqual(res["emitted"], 2)
        self.assertTrue(res["v1"] and res["v2"])
        evs = {e["session"]: e for e in self._events()}
        self.assertEqual(evs["ses_old"]["latency_ms"], 800)
        self.assertTrue(evs["ses_old"]["ok"])
        self.assertEqual(evs["ses_new"]["latency_ms"], 50)
        self.assertEqual(evs["ses_new"]["tool"], "read")
        blob = self.sink.read_text()
        self.assertNotIn("SECRETARG", blob)

    def test_error_and_denied_mapping(self):
        t0 = self.now_ms - 5000
        self._v1_part("p1", "s", "bash", "error", t0, t0 + 5,
                      err="Permission denied: this prevents you from "
                          "using this tool", call_id="c1")
        self._v2_msg("m1", "s", [
            ("c2", "edit", "error",
             (t0, t0 + 1, t0 + 9),
             {"type": "permission.rejected",
              "message": "Permission denied"}),
            ("c3", "bash", "error",
             (t0, t0 + 1, t0 + 9),
             {"type": "tool.execution", "message": "exit 1"}),
        ])
        self.con.commit()
        mod.emit_opencode(self.db, self.sink, days=30)
        by_tool = {}
        for e in self._events():
            by_tool.setdefault(e["tool"], []).append(e)
        self.assertEqual(by_tool["bash"][0]["error_type"], "denied")
        self.assertEqual(by_tool["edit"][0]["error_type"], "denied")
        self.assertEqual(by_tool["bash"][1]["error_type"], "failed_status")
        self.assertTrue(all(not e["ok"] for e in self._events()))

    def test_running_deferred_then_interrupted(self):
        t0 = self.now_ms - 1000
        old = self.now_ms - 3 * 3600 * 1000
        self._v1_part("p1", "s", "bash", "running", t0, None,
                      call_id="young")
        self._v1_part("p2", "s", "bash", "running", old, None,
                      call_id="stale")
        self.con.commit()
        res = mod.emit_opencode(self.db, self.sink, days=30,
                                grace_s=7200)
        self.assertEqual(res["emitted"], 1)
        self.assertEqual(res["deferred"], 1)
        ev = self._events()[0]
        self.assertEqual(ev["error_type"], "interrupted")
        self.assertIn("stale", ev["event_id"])

    def test_migrated_duplicate_call_ids_dedupe(self):
        # same call present in v1 part AND v2 session_message with the
        # same call id -> one event (event_id dedupe)
        t0 = self.now_ms - 5000
        self._v1_part("p1", "ses_x", "read", "completed",
                      t0, t0 + 100, call_id="call-dup")
        self._v2_msg("m1", "ses_x", [
            ("call-dup", "read", "completed",
             (t0, t0 + 5, t0 + 100)),
        ])
        self.con.commit()
        res = mod.emit_opencode(self.db, self.sink, days=30)
        self.assertEqual(res["emitted"], 1)
        self.assertEqual(len(self._events()), 1)
        # rerun fully idempotent
        res2 = mod.emit_opencode(self.db, self.sink, days=30)
        self.assertEqual(res2["emitted"], 0)

    def test_missing_db_errors(self):
        res = mod.emit_opencode(self.dir / "nope.db", self.sink)
        self.assertIn("error", res)


if __name__ == "__main__":
    unittest.main()
