"""Executor capability floor (card ops-executor-capability-floor,
2026-12-19; the OPS-2658 lab-database-catalog miss).

POINT 1 — classify-time floor: repo-code specs never stamp
kk_mac_local (or any EXECUTOR_FLOOR_EXCLUDE member) at queue time;
explicitly read-only/probe/report-only specs stay eligible.

POINT 2 — retry-time re-route: a zero-commit finish on a floored
small executor + repo-touching spec + trivially-small session
classifies capability_mismatch and bumps one tier
(EXECUTOR_TIER_UP) before re-queue; provider_flake keeps the
executor. The merge-sweep integration half lives in
test_merge_sweep.py's zero-commit section.
"""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["BOARD_API_COMMIT"] = "0"

REPO = Path(__file__).resolve().parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, REPO / "scripts" / "board" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FloorUnitTest(unittest.TestCase):
    """dr.repo_work_strength / executor_floor_reason /
    kk_mac_route / claude_route — the classify-time floor."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def _card(self, title="t", spec="", action=None, **kw):
        a = {"type": "dispatch"}
        a.update(action or {})
        card = {"id": "fl1", "title": title, "spec": spec,
                "action": a}
        card.update(kw)
        return card

    # ------------------------------------------------ repo-work detect
    def test_ops2658_spec_is_repo_work(self):
        # the actual miss: 'cash_summary.json' substring-matched the
        # 'summar' keyword while the spec's deliverable was
        # 'Extend scripts/data-asset-catalog.py -> docs/ssot/...'.
        c = self._card(
            title="Database-tier catalog: MDDB collections, postgres "
                  "schemas, sqlite/JSONL stores",
            spec="bank-harvest: kasset_ledger.jsonl, cash_summary.json "
                 "(macbook + tony-dell copies — which is canonical?)\n\n"
                 "BUILD:\n\n1. Extend scripts/data-asset-catalog.py "
                 "(or sibling data-asset-catalog-db.py) -> "
                 "docs/ssot/generated/data-assets-db.yml",
            action={"task_class": "summary"})
        self.assertEqual(self.dr.repo_work_strength(c), "strong")
        self.assertEqual(self.dr.kk_mac_route(c), "")
        self.assertEqual(self.dr.executor_floor_reason(
            c, "kk_mac_local"), "repo-code spec")

    def test_repo_spec_never_routes_kk_mac(self):
        # verbs that slip past KK_MAC_MUTATING_RE (edit/extend/write/
        # build aren't in it) but mean repo work — the exact gap the
        # floor covers. impl admits them; the floor vetoes.
        for title, spec in (
                ("Classifier drift", "edit scripts/x.py"),
                ("Digest job", "build scripts/digest.sh"),
                ("Write helper", "write scripts/helper.sh for the job"),
                ("Catalog update",
                 "extend experiments/gold-lab/run.py and write "
                 "docs/ssot/jobs/lab/x.yml")):
            c = self._card(title=title, spec=spec,
                           action={"task_class": "summary"})
            self.assertEqual(self.dr._kk_mac_route_impl(c), "summary",
                             title)
            self.assertEqual(self.dr.kk_mac_route(c), "", title)
            self.assertTrue(
                self.dr.executor_floor_reason(c, "kk_mac_local"),
                title)

    def test_probe_spec_stays_eligible(self):
        # mirror guard: explicitly read-only/probe/report-only specs
        # keep kk_mac_local — bounded text work IS its lane.
        for title, spec in (
                ("Probe idc03 disk usage",
                 "read-only audit of scripts/foo.py — report findings"),
                ("Classifier drift check",
                 "probe scripts/checks.sh read-only; report-only "
                 "findings"),
                ("Summarize host events",
                 "write a report about scripts/x.py classifier drift")):
            c = self._card(title=title, spec=spec,
                           action={"task_class": "summary"})
            self.assertEqual(self.dr.kk_mac_route(c), "summary", title)

    def test_clean_summary_unaffected(self):
        c = self._card(title="Summarize the last 24h of host events",
                       action={"task_class": "summary"})
        self.assertEqual(self.dr.repo_work_strength(c), "")
        self.assertEqual(self.dr.kk_mac_route(c), "summary")
        self.assertEqual(self.dr.executor_floor_reason(
            c, "kk_mac_local"), "")

    def test_floor_only_vetoes_would_route(self):
        # a repo-work spec that never matched a kk_mac class isn't a
        # floor event — executor_floor_reason stays silent so callers
        # don't post spurious comms.
        c = self._card(title="Rotate the API keys",
                       spec="update ansible/vault.yml",
                       action={"task_class": "code_mutation"})
        self.assertEqual(self.dr.executor_floor_reason(
            c, "kk_mac_local"), "")

    def test_non_floored_executor_unaffected(self):
        c = self._card(title="Fix the classifier",
                       spec="edit scripts/x.py",
                       action={"task_class": "summary"})
        self.assertEqual(self.dr.executor_floor_reason(
            c, "devin"), "")
        self.assertEqual(self.dr.executor_floor_reason(
            c, "opencode"), "")

    def test_floor_set_configurable(self):
        # EXECUTOR_FLOOR_EXCLUDE is env-read at module load — a fresh
        # _load with a widened set floors claude too. The card is a
        # repo_fix claude would admit (fix + verify command) with NO
        # read-only marker, so the floor — not the mirror guard — is
        # what vetoes it.
        spec = ("fix scripts/x.py — run pytest to verify; "
                "docs/ssot/jobs note goes stale")
        old = os.environ.get("EXECUTOR_FLOOR_EXCLUDE")
        os.environ["EXECUTOR_FLOOR_EXCLUDE"] = "kk_mac_local,claude"
        try:
            dr2 = _load("dispatch_repos")
            c = self._card(title="Fix the timer check", spec=spec,
                           action={})
            # claude_route would admit repo_fix absent the floor
            self.assertEqual(dr2._claude_route_impl(c), "repo_fix")
            self.assertEqual(dr2.claude_route(c), "")
            self.assertEqual(dr2.executor_floor_reason(
                c, "claude"), "repo-code spec")
        finally:
            if old is None:
                os.environ.pop("EXECUTOR_FLOOR_EXCLUDE", None)
            else:
                os.environ["EXECUTOR_FLOOR_EXCLUDE"] = old
        # default set does NOT floor claude
        c2 = self._card(title="Fix the timer check", spec=spec,
                        action={})
        self.assertEqual(self.dr.claude_route(c2), "repo_fix")


class FloorQueueStampTest(unittest.TestCase):
    """/action do=queue end-to-end: repo-spec card never stamps
    executor=kk_mac_local and the floor comm explains the fall-
    through; a probe-spec card still stamps it."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")
        cls.api = _load("board-api")
        cls.api.dr = cls.dr

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.now = lambda: "2026-10-31T00:00:00Z"
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.save = lambda p, c: None
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.HOST = "localhost"

    def _card(self, **kw):
        a = {"type": "dispatch"}
        a.update(kw.pop("action", {}))
        card = {"id": "flq1", "title": kw.pop("title", "t"),
                "column": "backlog", "action": a}
        card.update(kw)
        return card

    @patch("urllib.request.urlopen")
    def test_repo_spec_never_stamps_kk_mac(self, mock_urlopen):
        mock_urlopen.side_effect = Exception("jevos down")
        card = self._card(
            title="Database-tier catalog",
            spec="Extend scripts/data-asset-catalog.py -> "
                 "docs/ssot/generated/data-assets-db.yml — "
                 "cash_summary.json is one surface",
            action={"task_class": "summary"})
        self.api.do_action(card, "queue", "devin")
        a = card["action"]
        self.assertNotEqual(a.get("executor"), "kk_mac_local")
        texts = [m.get("text", "") for m in card.get("comms") or []]
        self.assertTrue(any("capability floor" in t
                            and "kk_mac_local ineligible" in t
                            for t in texts), texts)

    @patch("urllib.request.urlopen")
    def test_probe_spec_still_stamps_kk_mac(self, mock_urlopen):
        mock_urlopen.side_effect = Exception("jevos down")
        card = self._card(
            title="Probe idc03 disk usage",
            spec="read-only audit of scripts/foo.py — report findings",
            action={"task_class": "summary"})
        self.api.do_action(card, "queue", "devin")
        a = card["action"]
        self.assertEqual(a.get("executor"), "kk_mac_local")
        self.assertEqual(a.get("task_class"), "summary")
        texts = [m.get("text", "") for m in card.get("comms") or []]
        self.assertFalse(any("capability floor" in t
                             for t in texts), texts)


class RerouteUnitTest(unittest.TestCase):
    """dr.zero_commit_reroute / apply_executor_reroute /
    session_tokens_total / session_duration_s — POINT 2."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def _card(self, title="t", spec="", action=None, comms=None):
        a = {"type": "dispatch"}
        a.update(action or {})
        card = {"id": "rr1", "title": title, "spec": spec,
                "action": a}
        if comms:
            card["comms"] = comms
        return card

    _REPO_SPEC = ("Extend scripts/data-asset-catalog.py -> "
                  "docs/ssot/generated/data-assets-db.yml")

    def test_capability_mismatch_reroutes(self):
        c = self._card(title="Database-tier catalog", spec=self._REPO_SPEC,
                       action={"executor": "kk_mac_local",
                               "task_class": "summary"})
        probe = {"meta": {"executor": "kk_mac_local",
                          "started_at": "2026-12-19T05:16:00+00:00",
                          "finished_at": "2026-12-19T05:18:00+00:00"},
                 "usage": {"usage": {"prompt_eval_count": 1800,
                                     "eval_count": 151}},
                 "exit_mtime": 0}
        rr = self.dr.zero_commit_reroute(c, probe)
        self.assertIsNotNone(rr)
        self.assertEqual(rr["cause"], "capability_mismatch")
        self.assertEqual(rr["from"], "kk_mac_local")
        self.assertEqual(rr["to"], "devin")
        self.assertEqual(rr["tokens"], 1951)
        self.assertAlmostEqual(rr["duration_s"], 120.0)

    def test_provider_flake_keeps_executor(self):
        # big session on the same executor+spec = provider flake, not
        # a capability mismatch — no re-route.
        c = self._card(title="Database-tier catalog", spec=self._REPO_SPEC,
                       action={"executor": "kk_mac_local"})
        probe = {"meta": {"executor": "kk_mac_local",
                          "started_at": "2026-12-19T05:16:00+00:00",
                          "finished_at": "2026-12-19T06:16:00+00:00"},
                 "usage": {"usage": {"prompt_eval_count": 40000,
                                     "eval_count": 9000}},
                 "exit_mtime": 0}
        self.assertIsNone(self.dr.zero_commit_reroute(c, probe))

    def test_devin_executor_never_reroutes(self):
        c = self._card(title="Fix scripts/x.py", spec=self._REPO_SPEC,
                       action={"executor": "devin"})
        probe = {"meta": {"executor": "devin"},
                 "usage": {}, "exit_mtime": 0}
        self.assertIsNone(self.dr.zero_commit_reroute(c, probe))

    def test_non_repo_spec_never_reroutes(self):
        c = self._card(title="Summarize host events",
                       spec="recap the last day",
                       action={"executor": "kk_mac_local"})
        probe = {"meta": {"executor": "kk_mac_local"},
                 "usage": {"usage": {"prompt_eval_count": 100,
                                     "eval_count": 50}},
                 "exit_mtime": 0}
        self.assertIsNone(self.dr.zero_commit_reroute(c, probe))

    def test_missing_evidence_is_provider_flake(self):
        # no probe, no tokens, no duration — can't prove tiny, so the
        # safe default keeps the executor.
        c = self._card(title="Fix scripts/x.py", spec=self._REPO_SPEC,
                       action={"executor": "kk_mac_local"})
        self.assertIsNone(self.dr.zero_commit_reroute(c, {}))
        self.assertIsNone(self.dr.zero_commit_reroute(c))

    def test_duration_only_evidence(self):
        # tokens absent but a 2-minute session is still 'tiny'.
        c = self._card(title="Fix scripts/x.py", spec=self._REPO_SPEC,
                       action={"executor": "kk_mac_local"})
        probe = {"meta": {"executor": "kk_mac_local",
                          "started_at": "2026-12-19T05:16:00+00:00",
                          "finished_at": "2026-12-19T05:18:00+00:00"},
                 "usage": {}, "exit_mtime": 0}
        rr = self.dr.zero_commit_reroute(c, probe)
        self.assertIsNotNone(rr)
        self.assertEqual(rr["to"], "devin")
        self.assertIsNone(rr["tokens"])

    def test_exit_mtime_is_finish_evidence(self):
        # no finished_at — exit_code mtime brackets the session.
        import datetime as _dt
        start = _dt.datetime(2026, 12, 19, 5, 16,
                             tzinfo=_dt.timezone.utc)
        mtime = (start + _dt.timedelta(seconds=120)).timestamp()
        c = self._card(title="Fix scripts/x.py", spec=self._REPO_SPEC,
                       action={"executor": "kk_mac_local"})
        probe = {"meta": {"executor": "kk_mac_local",
                          "started_at": start.isoformat()},
                 "usage": {},
                 "exit_mtime": mtime}
        rr = self.dr.zero_commit_reroute(c, probe)
        self.assertIsNotNone(rr)
        self.assertAlmostEqual(rr["duration_s"], 120.0)

    def test_comms_fallback_duration(self):
        c = self._card(
            title="Fix scripts/x.py", spec=self._REPO_SPEC,
            action={"executor": "kk_mac_local"},
            comms=[{"at": "2026-12-19 12:16", "from": "chaba",
                    "text": "started devin-task-20990101-000000-x on h"},
                   {"at": "2026-12-19 12:18", "from": "tony",
                    "text": "finished (ok) — nothing to merge"}])
        probe = {"meta": {"executor": "kk_mac_local"},
                 "usage": {}, "exit_mtime": 0}
        rr = self.dr.zero_commit_reroute(c, probe)
        self.assertIsNotNone(rr)
        self.assertAlmostEqual(rr["duration_s"], 120.0)

    def test_tokens_fragment_in_result(self):
        # the lane-savings fragment prepended to action.result is the
        # last-resort token source (no probe at all).
        c = self._card(
            title="Fix scripts/x.py", spec=self._REPO_SPEC,
            action={"executor": "kk_mac_local",
                    "result": '{"tokens":{"total":1951,"input":1800,'
                              '"output":151}} exit=0'})
        rr = self.dr.zero_commit_reroute(c, {})
        self.assertIsNotNone(rr)
        self.assertEqual(rr["tokens"], 1951)

    def test_apply_executor_reroute_drops_contract(self):
        a = {"executor": "kk_mac_local", "task_class": "summary",
             "lane_envelope": {"executor": "opencode",
                               "profile": "free_lane"},
             "model": "litellm/qwen3:8b",
             "agent_profile": "free_lane"}
        dropped = self.dr.apply_executor_reroute(a, "devin")
        self.assertEqual(a["executor"], "devin")
        for k in ("task_class", "lane_envelope", "model",
                  "agent_profile"):
            self.assertNotIn(k, a)
        self.assertIn("task_class", dropped)
        self.assertIn("lane_envelope", dropped)
        self.assertIn("model", dropped)

    def test_apply_executor_reroute_same_executor_noop(self):
        a = {"executor": "devin", "task_class": "summary"}
        self.assertEqual(self.dr.apply_executor_reroute(a, "devin"), [])
        self.assertEqual(a["executor"], "devin")

    def test_opencode_lite_tier_up(self):
        c = self._card(title="Fix scripts/x.py", spec=self._REPO_SPEC,
                       action={"executor": "opencode-lite"})
        probe = {"meta": {"executor": "opencode-lite"},
                 "usage": {"input_tokens": 900, "output_tokens": 100},
                 "exit_mtime": 0}
        rr = self.dr.zero_commit_reroute(c, probe)
        self.assertIsNotNone(rr)
        self.assertEqual(rr["from"], "opencode-lite")
        self.assertEqual(rr["to"], "devin")
        self.assertEqual(rr["tokens"], 1000)


if __name__ == "__main__":
    unittest.main()
