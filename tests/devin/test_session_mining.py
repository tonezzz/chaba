"""Unit tests for scripts/devin/session-mining.py promote path
(card devin-session-mining): recurrence gate, promote-kind mapping,
lesson slug recipe, miss-card id shape, and promote() dedupe/caps —
all with board-api calls mocked."""
import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devin/session-mining.py"

spec = importlib.util.spec_from_file_location("session_mining", SCRIPT)
sm = importlib.util.module_from_spec(spec)
sys.modules["session_mining"] = sm
spec.loader.exec_module(sm)

KNOWN = {"devin-session/a", "devin-session/b", "devin-session/c"}


def finding(**kw):
    base = {"topic": "some-topic", "kind": "lesson",
            "insight": "it", "suggested_action": "lesson",
            "sessions": [], "batches": 1}
    base.update(kw)
    return base


class TestSlugAndId(unittest.TestCase):
    def test_lesson_slug_matches_door_recipe(self):
        topic = "Cross-Session Pattern!"
        expect = "lesson-" + hashlib.md5(
            topic.strip().lower().encode()).hexdigest()[:12]
        self.assertEqual(sm._lesson_slug(topic), expect)

    def test_miss_card_id_within_door_cap(self):
        f = finding(topic="x" * 200)
        cid = sm.miss_card_id(f)
        self.assertTrue(cid.startswith("audit-miss-session-mining-"))
        self.assertLessEqual(len(cid), 61)
        self.assertRegex(cid, r"^[a-z0-9][a-z0-9-]{0,60}$")


class TestRecurrence(unittest.TestCase):
    def test_two_verified_sessions_recurs(self):
        f = finding(sessions=["devin-session/a", "devin-session/b"])
        self.assertTrue(sm._recurring(f, KNOWN))

    def test_single_session_not_recurring(self):
        f = finding(sessions=["devin-session/a"])
        self.assertFalse(sm._recurring(f, KNOWN))

    def test_unverified_citations_do_not_count(self):
        f = finding(sessions=["devin-session/a", "made-up-key",
                              "also-made-up"])
        self.assertFalse(sm._recurring(f, KNOWN))

    def test_two_batches_recurs_without_sessions(self):
        f = finding(sessions=[], batches=2)
        self.assertTrue(sm._recurring(f, KNOWN))


class TestPromoteKind(unittest.TestCase):
    def test_lesson_kind(self):
        self.assertEqual(sm._promote_kind(finding(kind="lesson")),
                         "lesson")

    def test_process_miss_kind(self):
        self.assertEqual(
            sm._promote_kind(finding(kind="process-miss",
                                     suggested_action="none")), "card")

    def test_suggested_action_overrides_kind(self):
        self.assertEqual(
            sm._promote_kind(finding(kind="pattern",
                                     suggested_action="lesson")),
            "lesson")
        self.assertEqual(
            sm._promote_kind(finding(kind="tooling-gap",
                                     suggested_action="card")), "card")

    def test_pattern_report_only(self):
        self.assertIsNone(
            sm._promote_kind(finding(kind="pattern",
                                     suggested_action="none")))


class TestPromote(unittest.TestCase):
    def _sessions(self):
        return [{"key": k} for k in KNOWN]

    def test_dry_run_files_nothing_but_reports(self):
        f = finding(sessions=["devin-session/a", "devin-session/b"])
        with mock.patch.object(sm, "_post") as post, \
                mock.patch.object(sm, "card_state") as cs:
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=True)
        post.assert_not_called()
        cs.assert_not_called()
        self.assertEqual(len(out["lessons"]), 1)
        self.assertEqual(out["lessons"][0]["why"], "dry-run")

    def test_existing_lesson_topic_skipped(self):
        f = finding(sessions=["devin-session/a", "devin-session/b"])
        with mock.patch.object(sm, "lesson_topic_slugs",
                               return_value={sm._lesson_slug("some-topic")}), \
                mock.patch.object(sm, "_post") as post:
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=False)
        post.assert_not_called()
        self.assertEqual(len(out["lesson_skips"]), 1)
        self.assertIn("already a lesson", out["lesson_skips"][0]["why"])

    def test_new_lesson_filed_via_door(self):
        f = finding(sessions=["devin-session/a", "devin-session/b"])
        with mock.patch.object(sm, "lesson_topic_slugs", return_value=set()), \
                mock.patch.object(sm, "_post",
                                  return_value=(True, "created x")) as post:
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=False)
        self.assertEqual(len(out["lessons"]), 1)
        path, body = post.call_args[0]
        self.assertEqual(path, "/lesson")
        self.assertEqual(body["topic"], "some-topic")
        self.assertEqual(body["source"], "mining")
        # board-api actor() only accepts devin|ada|chaba|tony
        self.assertEqual(body["from"], "chaba")

    def test_miss_card_dedupes_on_open(self):
        f = finding(kind="process-miss", suggested_action="none",
                    sessions=["devin-session/a", "devin-session/b"])
        with mock.patch.object(sm, "card_state", return_value="open"):
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=False)
        self.assertEqual(len(out["card_skips"]), 1)
        self.assertIn("already open", out["card_skips"][0]["why"])

    def test_miss_card_filed_when_missing(self):
        f = finding(kind="process-miss", suggested_action="none",
                    sessions=["devin-session/a", "devin-session/b"])
        with mock.patch.object(sm, "card_state", return_value="missing"), \
                mock.patch.object(sm, "_post",
                                  return_value=(True, "created")) as post:
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=False)
        self.assertEqual(len(out["cards"]), 1)
        path, body = post.call_args[0]
        self.assertEqual(path, "/card")
        self.assertEqual(body["column"], "backlog")
        self.assertTrue(body["id"].startswith("audit-miss-session-mining-"))

    def test_caps_bound_writes(self):
        fs = [finding(topic=f"t{i}",
                      sessions=["devin-session/a", "devin-session/b"])
              for i in range(5)]
        with mock.patch.object(sm, "lesson_topic_slugs", return_value=set()), \
                mock.patch.object(sm, "_post",
                                  return_value=(True, "ok")) as post:
            out = sm.promote(fs, self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 2, 2, dry=False)
        lesson_calls = [c for c in post.call_args_list
                        if c[0][0] == "/lesson"]
        card_calls = [c for c in post.call_args_list
                      if c[0][0] == "/card"]
        self.assertEqual(len(lesson_calls), 2)
        self.assertEqual(len(card_calls), 0)  # kind=lesson -> no cards
        self.assertEqual(len(out["lesson_skips"]), 3)

    def test_non_recurring_never_files(self):
        f = finding(sessions=["devin-session/a"])
        with mock.patch.object(sm, "_post") as post, \
                mock.patch.object(sm, "card_state") as cs:
            out = sm.promote([f], self._sessions(), "2026-12-09",
                             "session-mining-2026-12-09", 3, 2, dry=False)
        post.assert_not_called()
        cs.assert_not_called()
        self.assertIn("not recurring", out["lesson_skips"][0]["why"])


if __name__ == "__main__":
    unittest.main()
