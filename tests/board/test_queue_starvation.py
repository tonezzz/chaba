"""Unit tests for queue-type-starvation-guard: a card whose action.type
is not 'dispatch' can never be claimed by kanban-dispatch, so queueing
one must be loud, not silent (2026-10-13 zombie-sweep: 6 cards queued
for days, zero claims, no skip log line).

Covers all three legs of the fix:
  - board-api queue_starve_warn + do_action/do_create warn the queuer
    (and never auto-flip the type)
  - kanban-dispatch prints a skip reason instead of a bare `continue`
  - board-invariants Q1 flags a non-dispatch card starved >24h

Imports the dash-named modules via importlib; no dispatch, no git, no
network (BOARD_API_COMMIT=0 keeps save() out of the repo's git index).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["BOARD_API_COMMIT"] = "0"  # tmp card dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_card(d: Path, cid: str, **fields) -> Path:
    import yaml
    card = {"id": cid}
    card.update(fields)
    p = d / f"{cid}.yml"
    p.write_text(yaml.safe_dump(card, sort_keys=False))
    return p


class BoardApiQueueWarnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def test_queue_refuses_manual_type(self):
        card = {"id": "c-manual", "column": "backlog",
                "action": {"type": "manual"}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("not queued", msg)
        self.assertIn("manual", msg)
        # never armed for dispatch — type NOT auto-flipped, status not queued
        self.assertEqual(card["action"]["type"], "manual")
        self.assertNotEqual(card["action"].get("status"), "queued")
        self.assertTrue(card.get("awaiting_action"))
        self.assertTrue(any("queue skipped" in c["text"]
                            for c in card["comms"]))

    def test_queue_refuses_executor_and_lane_manual(self):
        for action in ({"type": "dispatch", "executor": "manual"},
                       {"type": "dispatch", "lane": "manual"}):
            card = {"id": "c-human", "column": "backlog",
                    "action": dict(action)}
            msg = self.mod.do_action(card, "queue", "tony")
            self.assertIn("not queued", msg)
            self.assertNotEqual(card["action"].get("status"), "queued")
            self.assertTrue(card.get("awaiting_action"))

    def test_retry_refuses_manual(self):
        card = {"id": "c-manual", "column": "backlog",
                "action": {"type": "manual", "status": "failed",
                           "result": "nope"}}
        msg = self.mod.do_action(card, "retry", "tony")
        self.assertIn("not re-queued", msg)
        self.assertEqual(card["action"]["status"], "failed")
        self.assertTrue(card.get("awaiting_action"))

    def test_claim_refuses_queued_manual(self):
        card = {"id": "c-manual", "column": "backlog",
                "action": {"type": "manual", "status": "queued"}}
        with self.assertRaises(ValueError) as cm:
            self.mod.do_claim(card, {"host": "idc03"})
        self.assertIn("not claimable", str(cm.exception))
        self.assertIn("manual", str(cm.exception))

    def test_queue_reconciles_legacy_queued_manual(self):
        """A card already stuck at status=queued is fixed by the same
        write door — queue becomes the reconcile verb, not 'already
        queued' forever."""
        card = {"id": "c-stuck", "column": "backlog",
                "action": {"type": "manual", "status": "queued"}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("not queued", msg)
        self.assertEqual(card["action"]["status"], "idle")
        self.assertTrue(card.get("awaiting_action"))

    def test_queue_reconciles_classifier_stamped_manual_lane(self):
        """lane_source=kw manual is still unclaimable while queued; once
        parked idle a fresh queue may re-classify it."""
        card = {"id": "c-lane", "column": "backlog",
                "action": {"type": "dispatch", "lane": "manual",
                           "lane_source": "kw", "status": "queued"}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("not queued", msg)
        self.assertEqual(card["action"]["status"], "idle")
        self.assertTrue(card.get("awaiting_action"))

    def test_hold_flags_manual_waiting(self):
        card = {"id": "c-hold", "column": "doing",
                "action": {"type": "dispatch", "executor": "manual",
                           "status": "queued"}}
        msg = self.mod.do_action(card, "hold", "tony")
        self.assertEqual(msg, "back to backlog")
        self.assertEqual(card["action"]["status"], "idle")
        self.assertEqual(card["column"], "backlog")
        self.assertTrue(card.get("awaiting_action"))
        self.assertTrue(any("executor=manual" in c["text"]
                            for c in card["comms"]))

    def test_queue_dispatch_type_no_warn(self):
        for action in ({"type": "dispatch"}, {}):
            card = {"id": "c-ok", "column": "backlog", "action": action}
            msg = self.mod.do_action(card, "queue", "tony")
            self.assertEqual(msg, "queued — kanban-dispatch will claim it")
            self.assertEqual(card["action"]["type"], "dispatch")
            self.assertFalse(any("starve" in c["text"]
                                 for c in card["comms"]))

    def test_create_requeue_refuses_manual(self):
        """on_exists:'queue' never re-arms a manual card for dispatch."""
        import yaml
        with tempfile.TemporaryDirectory() as td:
            self.mod.CARD_DIR = Path(td)
            _write_card(Path(td), "c-re", column="backlog",
                        action={"type": "manual", "status": "failed"})
            res = self.mod.do_create(
                {"id": "c-re", "title": "re", "on_exists": "queue"},
                "tony")
            self.assertIn("not queued", res["message"])
            self.assertEqual(res["status"], "idle")
            saved = yaml.safe_load((Path(td) / "c-re.yml").read_text())
            self.assertEqual(saved["action"]["type"], "manual")
            self.assertEqual(saved["action"]["status"], "idle")
            self.assertTrue(saved.get("awaiting_action"))
            self.assertTrue(any("re-spawn skipped" in c["text"]
                                for c in saved["comms"]))

    def test_create_requeue_reconciles_queued_manual(self):
        """on_exists:'queue' on a legacy queued manual card parks it —
        'already active' would leave it looking claimable forever."""
        import yaml
        with tempfile.TemporaryDirectory() as td:
            self.mod.CARD_DIR = Path(td)
            _write_card(Path(td), "c-q", column="backlog",
                        action={"type": "manual", "status": "queued"})
            res = self.mod.do_create(
                {"id": "c-q", "title": "q", "on_exists": "queue"},
                "tony")
            self.assertIn("not queued", res["message"])
            self.assertEqual(res["status"], "idle")
            saved = yaml.safe_load((Path(td) / "c-q.yml").read_text())
            self.assertEqual(saved["action"]["status"], "idle")
            self.assertTrue(saved.get("awaiting_action"))

    def test_create_queue_true_refuses_manual(self):
        import yaml
        with tempfile.TemporaryDirectory() as td:
            self.mod.CARD_DIR = Path(td)
            res = self.mod.do_create(
                {"id": "c-new", "title": "new", "queue": True,
                 "action": {"type": "manual"}}, "tony")
            self.assertIn("not queued", res["message"])
            self.assertEqual(res["status"], "idle")
            saved = yaml.safe_load((Path(td) / "c-new.yml").read_text())
            self.assertEqual(saved["action"]["type"], "manual")
            self.assertEqual(saved["action"]["status"], "idle")
            self.assertTrue(saved.get("awaiting_action"))
            self.assertTrue(any("human-owned" in c["text"]
                                for c in saved["comms"]))

    def test_create_requeue_verified_card_resets_delivered_cycle(self):
        """on_exists:'queue' parity with do=queue: a verified card's
        delivered-cycle stamp/budget must not survive into the new run —
        a stale verified reads to merge-sweep as a regressed delivered
        card (verified+running -> close decision, not the merge lane)."""
        import yaml
        with tempfile.TemporaryDirectory() as td:
            self.mod.CARD_DIR = Path(td)
            _write_card(Path(td), "c-v", column="done",
                        action={"type": "dispatch", "status": "done",
                                "attempts": 2, "verified": True},
                        claim={"session": "s1", "since": "x"})
            res = self.mod.do_create(
                {"id": "c-v", "title": "v", "on_exists": "queue"},
                "tony")
            self.assertEqual(res["status"], "queued")
            saved = yaml.safe_load((Path(td) / "c-v.yml").read_text())
            a = saved["action"]
            self.assertEqual(a["status"], "queued")
            self.assertEqual(a["attempts"], 0)
            self.assertNotIn("verified", a)
            self.assertNotIn("session", saved.get("claim") or {})
            self.assertEqual(saved["column"], "backlog")

    def test_requeue_updates_approved_executor_envelope(self):
        with tempfile.TemporaryDirectory() as td:
            self.mod.CARD_DIR = Path(td)
            _write_card(Path(td), "c-re",
                        column="backlog",
                        action={"type": "dispatch", "status": "done"})
            self.mod.do_create(
                {"id": "c-re", "title": "re", "on_exists": "queue",
                 "action": {
                     "type": "dispatch",
                     "repo": "chaba",
                     "executor": "opencode",
                     "agent_profile": "branch-code-supervised-pilot",
                     "model": "litellm/claude-fable-5.1",
                     "target_host": "idc02",
                     "artifact": "evals/opencode-lane/out/ops-1039.json",
                     "lane": "free_lane",
                     "lane_envelope": {
                         "executor": "opencode",
                         "profile": "branch-code-supervised-pilot",
                         "target_host": "idc02",
                     },
                 }}, "tony")
            import yaml
            saved = yaml.safe_load((Path(td) / "c-re.yml").read_text())
            action = saved["action"]
            self.assertEqual(action["status"], "queued")
            self.assertEqual(action["executor"], "opencode")
            self.assertEqual(action["agent_profile"],
                             "branch-code-supervised-pilot")
            self.assertEqual(action["target_host"], "idc02")
            self.assertEqual(action["artifact"],
                             "evals/opencode-lane/out/ops-1039.json")


class CreateAutoArmTest(unittest.TestCase):
    """OPS-2688 loop closure (ops-loop-closure-batch FIX 1, option a):
    /card create default-arms agent-filed specced backlog cards —
    lab-set-52w-high-paper sat action.status-less ~2h until a human
    queued it. queue:false opts out; tony/ada/chaba filings and
    spec-less cards keep the explicit queue:true contract."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")
        # queue-time classification is not under test here — keep it
        # off so no jevos call leaves the process
        cls._saved_classify = cls.mod.BOARD_CLASSIFY_AT_QUEUE
        cls.mod.BOARD_CLASSIFY_AT_QUEUE = False

    @classmethod
    def tearDownClass(cls):
        cls.mod.BOARD_CLASSIFY_AT_QUEUE = cls._saved_classify

    def _create(self, td: str, body: dict, frm: str = "devin"):
        import yaml
        self.mod.CARD_DIR = Path(td)
        res = self.mod.do_create(body, frm)
        p = Path(td) / f"{res['id']}.yml"
        return res, yaml.safe_load(p.read_text())

    def test_devin_spec_backlog_auto_arms(self):
        """The incident replay: spec+note, no action, from=devin —
        lands queued with an auto-arm audit comm."""
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-follow", "title": "follow-up study",
                "spec": "PROMOTED by parent gauntlet — build the "
                        "mark-only paper ledger.",
                "note": "Created by parent dispatch."})
            self.assertEqual(res["status"], "queued")
            self.assertEqual(saved["action"]["status"], "queued")
            self.assertTrue(any("auto-armed at create" in c["text"]
                                for c in saved["comms"]))

    def test_queue_false_opts_out(self):
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-triage", "title": "triage me",
                "spec": "look at this", "queue": False})
            self.assertNotEqual(res.get("status"), "queued")
            self.assertNotEqual(
                (saved.get("action") or {}).get("status"), "queued")
            self.assertFalse(any("auto-armed" in c["text"]
                                 for c in saved["comms"]))

    def test_tony_filing_stays_unarmed(self):
        """Human captures keep the explicit contract — Tony files a
        card to look at later, not to auto-dispatch."""
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(
                td, {"id": "c-tony", "title": "idea", "spec": "do X"},
                frm="tony")
            self.assertNotEqual(res.get("status"), "queued")
            self.assertFalse(any("auto-armed" in c["text"]
                                 for c in saved["comms"]))

    def test_chaba_and_ada_stay_unarmed(self):
        """Job/voice filings keep the explicit queue:true contract —
        daemons that want arming already pass it (lessons-audit)."""
        for frm in ("chaba", "ada"):
            with tempfile.TemporaryDirectory() as td:
                res, saved = self._create(
                    td, {"id": f"c-{frm}", "title": "job card",
                         "spec": "do the thing"}, frm=frm)
                self.assertNotEqual(res.get("status"), "queued", frm)

    def test_specless_never_auto_arms(self):
        """The specless-queue contract: no spec: means the dispatch
        prompt would fall back to title+note — stays unarmed."""
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-specless", "title": "bare ask",
                "note": "no spec here"})
            self.assertNotEqual(res.get("status"), "queued")
            self.assertFalse(any("auto-armed" in c["text"]
                                 for c in saved["comms"]))

    def test_non_backlog_column_stays_unarmed(self):
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-review", "title": "already done-ish",
                "column": "review", "spec": "verify this"})
            self.assertNotEqual(res.get("status"), "queued")

    def test_manual_action_flagged_not_armed(self):
        """A devin-filed card declaring action.type=manual is
        human-owned — the human_wait_reason guard parks it with
        awaiting_action instead of arming."""
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-man", "title": "buy the cams",
                "spec": "physically install", 
                "action": {"type": "manual"}})
            self.assertIn("not queued", res["message"])
            self.assertEqual(saved["action"]["status"], "idle")
            self.assertTrue(saved.get("awaiting_action"))
            self.assertFalse(any("auto-armed" in c["text"]
                                 for c in saved["comms"]))

    def test_explicit_queue_true_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            res, saved = self._create(td, {
                "id": "c-q", "title": "explicit", "queue": True,
                "spec": "do it"}, frm="tony")
            self.assertEqual(res["status"], "queued")
            self.assertFalse(any("auto-armed" in c["text"]
                                 for c in saved["comms"]))


class QueueViewHumanWaitingTest(unittest.TestCase):
    """GET /queue separates claimable dispatch work from human-waiting
    cards that still carry a legacy action.status=queued."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def test_human_waiting_split_from_claimable_queue(self):
        mod = self.mod
        cards = [
            {"id": "c-man", "title": "Manual", "column": "backlog",
             "updated": "2026-01-01 00:00",
             "action": {"type": "manual", "status": "queued"},
             "requests": [{"id": "r1", "ask": "decide",
                           "status": "open"}]},
            {"id": "c-dis", "title": "Dispatch", "column": "backlog",
             "updated": "2026-01-02 00:00",
             "action": {"type": "dispatch", "status": "queued"}},
            {"id": "c-idle", "title": "Idle manual", "column": "backlog",
             "updated": "2026-01-03 00:00", "awaiting_action": True,
             "action": {"type": "dispatch", "executor": "manual",
                        "status": "idle"}},
            {"id": "c-unserved", "title": "Unserved", "column": "backlog",
             "updated": "2026-01-04 00:00", "awaiting_action": True,
             "action": {"type": "devin", "status": "idle"}},
            {"id": "c-lane", "title": "Lane manual", "column": "backlog",
             "updated": "2026-01-05 00:00",
             "action": {"type": "dispatch", "lane": "manual",
                        "lane_source": "kw", "status": "queued"}},
        ]
        saved = (mod.load_cards, mod._ready_load)
        mod.load_cards = lambda: {"cards": cards}
        mod._ready_load = lambda: {"hosts": {}}
        try:
            v = mod.queue_view()
        finally:
            mod.load_cards, mod._ready_load = saved
        self.assertEqual([c["id"] for c in v["queued"]], ["c-dis"])
        self.assertEqual([c["id"] for c in v["human_waiting"]],
                         ["c-man", "c-idle", "c-unserved", "c-lane"])
        by_id = {c["id"]: c for c in v["human_waiting"]}
        self.assertEqual(by_id["c-man"]["kind"], "human")
        self.assertEqual(by_id["c-man"]["owner"], "tony")
        self.assertIn("r1", by_id["c-man"]["next_action"])
        self.assertEqual(by_id["c-idle"]["kind"], "human")
        self.assertIn("human decision", by_id["c-idle"]["next_action"])
        self.assertEqual(by_id["c-unserved"]["kind"], "unserved")
        self.assertEqual(by_id["c-unserved"]["owner"], "chaba")
        self.assertIn("fix action.type", by_id["c-unserved"]["next_action"])
        self.assertIn("lane=manual", by_id["c-lane"]["reason"])
        self.assertEqual(v["counts"]["queued"], 1)
        self.assertEqual(v["counts"]["human_waiting"], 4)


class QueueViewAvailTest(unittest.TestCase):
    """KNB-3773 — suspended/claim-denied hosts keep their heartbeat row
    but stop voting in eligible/blocked/unreported; hosts[] carries an
    avail flag + reason so surfaces can mark them."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def _view(self, cards, hosts, ssot_yml=None):
        import time
        import yaml
        mod = self.mod
        env = {}
        if ssot_yml is not None:
            with tempfile.TemporaryDirectory() as td:
                p = Path(td) / "ssot.kanban.yml"
                p.write_text(ssot_yml)
                env["KANBAN_SSOT"] = str(p)
                return self._view_env(cards, hosts, env, time)
        return self._view_env(cards, hosts, env, time)

    def _view_env(self, cards, hosts, env, time):
        mod = self.mod
        now = time.time()
        hosts = {h: {"at": now, **hb} for h, hb in hosts.items()}
        saved = (mod.load_cards, mod._ready_load)
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        mod.load_cards = lambda: {"cards": cards}
        mod._ready_load = lambda: {"hosts": hosts}
        try:
            return mod.queue_view()
        finally:
            mod.load_cards, mod._ready_load = saved
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_suspended_host_excluded_from_verdicts(self):
        cid = "c-avail"
        cards = [{"id": cid, "title": "Avail", "column": "backlog",
                  "updated": "2026-01-01 00:00",
                  "action": {"type": "dispatch", "status": "queued"}}]
        import time
        now = time.time()
        v = self._view(cards, {
            "tony-macbook": {"verdicts": {cid: {"ok": True, "at": now}},
                             "active": []},
            "con01": {"verdicts": {cid: {"ok": True, "at": now}},
                      "active": []},
        }, ssot_yml="execution:\n  concurrency:\n    runner_suspend:\n"
                   "      tony-macbook: suspended for test\n")
        it = v["queued"][0]
        self.assertEqual(it["eligible"], ["con01"])
        self.assertEqual(v["hosts"]["tony-macbook"]["avail"], "suspended")
        self.assertIn("suspended for test",
                      v["hosts"]["tony-macbook"]["avail_reason"])
        self.assertEqual(v["hosts"]["con01"]["avail"], "ok")

    def test_denied_host_excluded_and_marked(self):
        cid = "c-avail2"
        cards = [{"id": cid, "title": "Avail2", "column": "backlog",
                  "updated": "2026-01-01 00:00",
                  "action": {"type": "dispatch", "status": "queued"}}]
        import time
        now = time.time()
        v = self._view(cards, {
            "kk-mac": {"verdicts": {cid: {"ok": True, "at": now}},
                       "active": []},
            "idc02": {"verdicts": {cid: {"ok": True, "at": now}},
                      "active": []},
        }, ssot_yml="execution:\n  concurrency:\n    runner_claim_deny:\n"
                   "      kk-mac: denied for test\n")
        it = v["queued"][0]
        self.assertEqual(it["eligible"], ["idc02"])
        self.assertEqual(v["hosts"]["kk-mac"]["avail"], "denied")

    def test_no_ssot_map_all_ok(self):
        cid = "c-avail3"
        cards = [{"id": cid, "title": "Avail3", "column": "backlog",
                  "updated": "2026-01-01 00:00",
                  "action": {"type": "dispatch", "status": "queued"}}]
        import time
        now = time.time()
        v = self._view(cards, {
            "mn01": {"verdicts": {cid: {"ok": True, "at": now}},
                     "active": []},
        })
        self.assertEqual(v["queued"][0]["eligible"], ["mn01"])
        self.assertEqual(v["hosts"]["mn01"]["avail"], "ok")


class DispatchSkipLogTest(unittest.TestCase):
    """kanban-dispatch prints a skip reason for a non-dispatch queued
    card instead of a silent continue."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("kanban-dispatch.py")
        # runner-agent's import leaks BOARD_API=<live idc03> into
        # os.environ — without this the module's /devin-lane status
        # POST hits the real fleet semaphore and a live rate-limit
        # hold makes main() exit before the skip log under test.
        cls.mod.DEVIN_LANE_ON = False

    def test_manual_queued_card_logs_skip(self):
        m = self.mod
        with tempfile.TemporaryDirectory() as td:
            m.CARD_DIR = Path(td)
            m.LOCK = Path(td) / "lock"
            _write_card(Path(td), "c-manual",
                        column="backlog",
                        action={"type": "manual", "status": "queued"})
            saved = (m.load_policy, m.overloaded, m.active_tasks,
                     m.push_capable)
            m.load_policy = lambda: {
                "kill_switch": str(Path(td) / "no-kill")}
            m.overloaded = lambda: False
            m.active_tasks = lambda: 0
            m.push_capable = lambda repo: True
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    m.main()
            finally:
                (m.load_policy, m.overloaded, m.active_tasks,
                 m.push_capable) = saved
            out = buf.getvalue()
            self.assertIn("c-manual", out)
            self.assertIn("skipped", out)
            self.assertIn("manual", out)


class InvariantQ1Test(unittest.TestCase):
    """board-invariants Q1 flags queued non-dispatch cards >24h old."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-invariants.py")

    def _run(self, cards: dict) -> dict:
        import yaml
        m = self.mod
        with tempfile.TemporaryDirectory() as td:
            m.CARD_DIR = Path(td)
            for cid, fields in cards.items():
                (Path(td) / f"{cid}.yml").write_text(
                    yaml.safe_dump({"id": cid, **fields}))
            return m.check_cards()

    def _ago(self, hours: float) -> str:
        return (dt.datetime.now()
                - dt.timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")

    def test_starved_manual_card_flagged(self):
        finds = self._run({
            "c-starved": {"updated": self._ago(72),
                          "action": {"type": "manual",
                                     "status": "queued"}},
        })
        self.assertEqual(len(finds["Q1"]), 1)
        self.assertIn("c-starved", finds["Q1"][0])

    def test_fresh_queue_not_flagged(self):
        finds = self._run({
            "c-fresh": {"updated": self._ago(1),
                        "action": {"type": "manual",
                                   "status": "queued"}},
        })
        self.assertEqual(finds["Q1"], [])

    def test_dispatch_type_never_flagged(self):
        """A dispatch card queued >24h is a backlog/throughput question,
        not deterministic starvation — Q1 stays off it."""
        finds = self._run({
            "c-waiting": {"updated": self._ago(72),
                          "action": {"type": "dispatch",
                                     "status": "queued"}},
            "c-idle": {"updated": self._ago(72),
                       "action": {"type": "manual",
                                  "status": "idle"}},
        })
        self.assertEqual(finds["Q1"], [])


class FleetCapabilitiesTest(unittest.TestCase):
    """dispatch_repos.fleet_capabilities parses the runner_fleet prose
    into the declared claim surface; unsatisfiable_reasons is the
    shared no-runner verdict behind the queue/eval flags."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos.py")

    def test_fleet_parse(self):
        fleet = self.dr.fleet_capabilities()
        self.assertIn("idc03", fleet)
        self.assertIn("ada", fleet["idc03"]["labels"])
        self.assertIn("container", fleet["idc03"]["types"])
        self.assertIn("push:chaba", fleet["tony-dell"]["labels"])
        # macbook re-enabled dispatch+script 2026-12-30 (#564 — the
        # 2026-12-06 push-guard suspension outlived its creds fix);
        # still no podman so no container lane
        self.assertNotIn("container",
                         fleet["tony-macbook"]["types"])
        self.assertIn("dispatch",
                      fleet["tony-macbook"]["types"])

    def test_kkmac_is_declared(self):
        """OPS-0220: the kk-mac launchd runner was provisioned and
        e2e-verified 2026-11-19 (script card claimed+finished), but the
        old _FLEET_HOST_RE matched only tony-*/idc*/mn* — host:kk-mac
        pins were flagged as naming no declared runner fleet-wide."""
        fleet = self.dr.fleet_capabilities()
        self.assertIn("kk-mac", fleet)
        self.assertIn("desktop", fleet["kk-mac"]["labels"])
        self.assertIn("script", fleet["kk-mac"]["types"])
        card = {"action": {"type": "script", "status": "queued",
                           "host": "kk-mac", "repo": "chaba"}}
        self.assertEqual(
            self.dr.unsatisfiable_reasons(card, local_host="nowhere"), [])

    def test_ops0790_reason(self):
        """labels:[exec] + target_host:idc03 — the 2026-11-07 starve."""
        card = {"action": {"type": "dispatch", "status": "queued",
                           "labels": ["exec"], "target_host": "idc03",
                           "repo": "chaba"}}
        r = self.dr.unsatisfiable_reasons(card, local_host="nowhere")
        self.assertEqual(r, ["idc03 lacks labels ['exec']"])

    def test_satisfiable_is_quiet(self):
        for action in ({"type": "dispatch", "repo": "chaba"},
                       {"type": "dispatch", "labels": ["ada"]},
                       {"type": "dispatch", "target_host": "tony-dell",
                        "repo": "chaba"},
                       {"type": "dispatch", "executor": "manual"}):
            r = self.dr.unsatisfiable_reasons({"action": action},
                                              local_host="nowhere")
            self.assertEqual(r, [], action)

    def test_pin_and_executor_reasons(self):
        for action, want in (
                ({"target_host": "idc99"}, "names no declared runner"),
                ({"host": "ghost-host"}, "names no declared runner"),
                ({"executor": "gandalf"}, "no known executor"),
                ({"host": "tony-dell", "target_host": "idc03"},
                 "conflicts")):
            a = {"type": "dispatch", "status": "queued"}
            a.update(action)
            r = self.dr.unsatisfiable_reasons({"action": a},
                                              local_host="nowhere")
            self.assertTrue(any(want in x for x in r),
                            (action, r))

    def test_single_eligible_local_push_guard(self):
        """Pinned to this host, local probe fails -> deterministic push
        reason; remote single-candidate push is unprovable -> quiet."""
        a = {"type": "dispatch", "status": "queued",
             "target_host": "me", "repo": "chaba"}
        fleet = {"me": {"labels": set(), "types": {"dispatch"}}}
        r = self.dr.unsatisfiable_reasons(
            {"action": a}, fleet=fleet, local_host="me",
            push_probe=lambda repo: False)
        self.assertTrue(any("push guard" in x for x in r))
        r = self.dr.unsatisfiable_reasons(
            {"action": a}, fleet=fleet, local_host="other",
            push_probe=lambda repo: False)
        self.assertEqual(r, [])


class QueueUnclaimableWarnTest(unittest.TestCase):
    """board-api queue_unclaimable_warn + awaiting_action on queue."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")
        # a single-eligible card pinned to THIS host would run a real
        # `git push --dry-run` — pin the probe instead
        cls._push_probe = cls.mod.dr.push_probe
        cls.mod.dr.push_probe = lambda repo: {"pushable": True}

    @classmethod
    def tearDownClass(cls):
        cls.mod.dr.push_probe = cls._push_probe

    def test_queue_flags_unsatisfiable_labels(self):
        card = {"id": "c-exec", "column": "backlog",
                "action": {"type": "dispatch", "labels": ["exec"]}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("unclaimable", msg)
        self.assertTrue(card.get("awaiting_action"))
        hits = [c for c in card["comms"]
                if c["from"] == "chaba" and "unclaimable" in c["text"]]
        self.assertEqual(len(hits), 1)
        self.assertIn("exec", hits[0]["text"])

    def test_queue_flags_dead_target_host(self):
        card = {"id": "c-pindead", "column": "backlog",
                "action": {"type": "dispatch", "target_host": "idc99"}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("idc99", msg)
        self.assertTrue(card.get("awaiting_action"))

    def test_queue_satisfiable_no_flag(self):
        card = {"id": "c-ok", "column": "backlog",
                "action": {"type": "dispatch", "labels": ["ada"]}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertEqual(msg, "queued — kanban-dispatch will claim it")
        self.assertIsNone(card.get("awaiting_action"))


class DispatchUnclaimableFlagTest(unittest.TestCase):
    """kanban-dispatch eval: fleet-unclaimable cards get comms +
    awaiting_action; satisfiable label misses get a per-host defer."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("kanban-dispatch.py")
        cls.mod.DEVIN_LANE_ON = False  # same live-API leak guard

    def _run(self, *cards):
        import yaml
        m = self.mod
        with tempfile.TemporaryDirectory() as td:
            m.CARD_DIR = Path(td)
            m.LOCK = Path(td) / "lock"
            # render-board rglobs docs/ssot/jobs across every dispatch-wt-*
            # sibling (~60-100s on a worktree-heavy host) — not under test
            noop = Path(td) / "_render_noop.py"
            noop.write_text("")
            m.RENDER = noop
            for cid, fields in cards:
                _write_card(Path(td), cid, **fields)
            saved = (m.load_policy, m.overloaded, m.active_tasks,
                     m.push_capable, m.push_capable_locked,
                     m.start_pending)
            started = []
            m.load_policy = lambda: {
                "kill_switch": str(Path(td) / "k"),
                "state_file": str(Path(td) / "state.json")}
            m.overloaded = lambda: False
            m.active_tasks = lambda: 0
            m.push_capable = lambda repo: True
            # audit S9: in-flock claims read push_capable_locked —
            # delegate so the probe mock still drives the gate
            m.push_capable_locked = lambda repo: m.push_capable(repo)
            m.start_pending = lambda p: (started.append(p.stem)
                                         or "started")
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    m.main()
            finally:
                (m.load_policy, m.overloaded, m.active_tasks,
                 m.push_capable, m.push_capable_locked,
                 m.start_pending) = saved
            cards_out = {}
            for p in Path(td).glob("*.yml"):
                cards_out[p.stem] = yaml.safe_load(p.read_text())
            return buf.getvalue(), cards_out, started

    def test_unsatisfiable_labels_flagged(self):
        out, cards, started = self._run(
            ("c-exec", {"column": "backlog",
                        "action": {"type": "dispatch",
                                   "status": "queued",
                                   "labels": ["exec"]}}))
        self.assertIn("UNCLAIMABLE", out)
        c = cards["c-exec"]
        self.assertTrue(c.get("awaiting_action"))
        hits = [x for x in c.get("comms") or []
                if "unclaimable" in (x.get("text") or "")]
        self.assertEqual(len(hits), 1)
        self.assertEqual(started, [])

    def test_satisfiable_labels_get_defer_note(self):
        """ada is satisfiable (idc03) — this host's miss lands as a
        defer comms line, not the unclaimable flag."""
        out, cards, started = self._run(
            ("c-ada", {"column": "backlog",
                       "action": {"type": "dispatch",
                                  "status": "queued",
                                  "labels": ["ada"]}}))
        self.assertNotIn("UNCLAIMABLE", out)
        c = cards["c-ada"]
        self.assertIsNone(c.get("awaiting_action"))
        hits = [x for x in c.get("comms") or []
                if "defers: missing labels" in (x.get("text") or "")]
        self.assertEqual(len(hits), 1)
        self.assertEqual(started, [])

    def test_staged_lane_envelope_never_a_devin_claim(self):
        """kanban-free-lane-routing-contract + OPS-2612: a card
        carrying action.lane_envelope is opencode-bound even with
        executor unset — this devin-only dispatcher must skip it, not
        steal it. An executor=devin pin that leaves the STALE envelope
        behind is now a routing conflict (OPS-2601) — skipped with a
        defer note, not claimed; the escape hatch is a routing edit
        that drops the envelope, after which a clean devin card
        claims."""
        env = {"id": "j1", "card": "c-env"}
        out, cards, started = self._run(
            ("c-env", {"column": "backlog",
                       "action": {"type": "dispatch",
                                  "status": "queued",
                                  "lane": "free_lane",
                                  "lane_envelope": env}}),
            ("c-pin", {"column": "backlog",
                       "action": {"type": "dispatch",
                                  "status": "queued",
                                  "executor": "devin",
                                  "lane": "free_lane",
                                  "lane_envelope": env}}),
            ("c-clean", {"column": "backlog",
                         "action": {"type": "dispatch",
                                    "status": "queued",
                                    "executor": "devin"}}))
        self.assertIn("staged", out)
        self.assertIn("lane_envelope", out)
        self.assertIn("routing conflict", out)
        # opencode-bound card skipped; the contradictory devin pin is
        # held (no attempt burned); the clean devin card claims
        # (mark_start leaves status=starting — start_pending is stubbed)
        self.assertEqual(started, ["c-clean"])
        self.assertEqual(cards["c-env"]["action"]["status"], "queued")
        self.assertEqual(cards["c-pin"]["action"]["status"], "queued")
        self.assertTrue(any("routing conflict" in (x.get("text") or "")
                            for x in cards["c-pin"].get("comms") or []))
        self.assertEqual(cards["c-clean"]["action"]["status"], "starting")
        self.assertEqual(cards["c-clean"]["column"], "doing")

    def test_flag_debounced_on_second_pass(self):
        """An unchanged reason isn't re-logged every pass."""
        fields = {"column": "backlog",
                  "action": {"type": "dispatch", "status": "queued",
                             "labels": ["exec"]}}
        _, cards1, _ = self._run(("c-exec", dict(fields)))
        n1 = len(cards1["c-exec"].get("comms") or [])
        # second pass over the already-flagged card
        import yaml
        m = self.mod
        with tempfile.TemporaryDirectory() as td:
            m.CARD_DIR = Path(td)
            m.LOCK = Path(td) / "lock"
            noop = Path(td) / "_render_noop.py"
            noop.write_text("")
            m.RENDER = noop
            (Path(td) / "c-exec.yml").write_text(
                yaml.safe_dump(cards1["c-exec"]))
            saved = (m.load_policy, m.overloaded, m.active_tasks,
                     m.push_capable)
            m.load_policy = lambda: {
                "kill_switch": str(Path(td) / "k"),
                "state_file": str(Path(td) / "state.json")}
            m.overloaded = lambda: False
            m.active_tasks = lambda: 0
            m.push_capable = lambda repo: True
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    m.main()
            finally:
                (m.load_policy, m.overloaded, m.active_tasks,
                 m.push_capable) = saved
            c2 = yaml.safe_load((Path(td) / "c-exec.yml").read_text())
        self.assertEqual(n1, len(c2.get("comms") or []))


if __name__ == "__main__":
    unittest.main()
