"""Queue-time lane_envelope staging (card
kanban-free-lane-routing-contract, DECISION 2026-11-26 Tony: adopt).

When a queued card's lane resolves to the opencode executor, board-api
stages action.lane_envelope + the declared routing fields so the
runner's claim gate sees the complete contract instead of holding the
card for "lane_envelope is not staged". The envelope must satisfy the
same admission contract runner-agent.prepare_profile_dispatch enforces
at start — these tests prove the staged shape actually passes it, that
the card claims on a capable host without manual pinning, and that the
executor=devin pin escape hatch is untouched.

No network, no git, no systemd — every seam is stubbed.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path

os.environ["BOARD_API_COMMIT"] = "0"  # tmp card dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"


def _load(name: str):
    if not name.endswith(".py"):
        name += ".py"
    spec = importlib.util.spec_from_file_location(
        name[:-3].replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(cid="c1", **fields):
    card = {"id": cid, "title": "weekly host health report",
            "spec": "collect the host facts and write the report",
            "column": "backlog", "action": {"type": "dispatch"}}
    card.update(fields)
    return card


class _ApiCase(unittest.TestCase):
    """board-api loaded with the same stubs test_queue_time_classify
    uses — comms/save/noop warners, no card dir writes."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")
        cls.api = _load("board-api")
        cls.api.dr = cls.dr

    def setUp(self):
        self.api.CARD_DIR = Path("/tmp/nonexistent")
        self.api.now = lambda: "2026-11-26T00:00:00Z"
        self.api.comms_add = lambda card, frm, text: card.setdefault(
            "comms", []).append({"from": frm, "text": text})
        self.api.save = lambda p, c: None
        self.api.queue_starve_warn = lambda c: ""
        self.api.queue_unclaimable_warn = lambda c: ""
        self.api.HOST = "localhost"

    def queue(self, card):
        return self.api.do_action(card, "queue", "devin")


class QueueEnvelopeStagingTest(_ApiCase):
    """do_action queue on a free_lane-classified card stages the whole
    opencode contract — envelope + executor/profile/host/class/artifact
    pins — in one shot."""

    def test_free_lane_card_gets_complete_envelope(self):
        # Author-pinned lane: master's queue-time kk_mac/claude auto-
        # routing preempts classified "report" cards before staging,
        # so the author-pinned path is the one that reaches this code.
        card = _card(action={"type": "dispatch", "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertEqual(a["lane"], "free_lane")
        # resolved executor declared — kanban-dispatch/devin paths
        # can never claim it
        self.assertEqual(a["executor"], "opencode")
        self.assertEqual(a["agent_profile"], "ops-readonly")
        self.assertEqual(a["task_class"], "report")
        # KNB-2727: unpinned pool cards carry NO action.target_host —
        # any staged-lane pool host may claim; the admit probe gates
        self.assertNotIn("target_host", a)
        self.assertEqual(a["artifact"],
                         "evals/opencode-lane/out/c1.json")
        env = a.get("lane_envelope")
        self.assertIsInstance(env, dict)
        for k in ("id", "card", "task_class", "stage", "target_host",
                  "executor", "model", "provider", "mcp_allowlist",
                  "allowed_paths", "artifact", "verifier",
                  "escalation", "rollback", "heartbeat"):
            self.assertIn(k, env, k)
        self.assertEqual(env["card"], "c1")
        self.assertEqual(env["profile"], "ops-readonly")
        self.assertEqual(env["stage"], "S1")  # floor: min declared profile stage (OPS-2626)
        self.assertEqual(env["target_host"], "idc02")
        self.assertEqual(env["executor"], "opencode")
        self.assertEqual(env["model"], "litellm/agent-local")
        self.assertEqual(env["provider"], "litellm")
        self.assertEqual(env["task_class"], "report")
        self.assertEqual(env["artifact"]["path"], a["artifact"])
        self.assertTrue(any("staged lane_envelope" in c["text"]
                            for c in card["comms"]))

    def test_staged_envelope_passes_lane_gate_lint_and_profile_check(self):
        """The staged shape must satisfy lane_gate.lint_envelope AND
        opencode_profiles.check_envelope against the real ops-readonly
        profile — the two gates prepare_profile_dispatch re-runs."""
        import sys as _sys
        _sys.path.insert(0, str(REPO / "scripts" / "devnest"))
        try:
            import lane_gate, opencode_profiles as ocp
        finally:
            _sys.path.remove(str(REPO / "scripts" / "devnest"))
        card = _card(action={"type": "dispatch", "lane": "free_lane"})
        self.queue(card)
        env = card["action"]["lane_envelope"]
        self.assertEqual(lane_gate.lint_envelope(env), [])
        prof = ocp.load_profile("ops-readonly")
        self.assertEqual(ocp.check_envelope(env, prof), [])
        # verifier must equal the profile's held-out verifier verbatim
        self.assertEqual(env["verifier"], prof["verifier"])
        self.assertEqual(env["artifact"]["schema"],
                         prof["artifact"]["schema"])

    def test_staged_envelope_passes_prepare_profile_dispatch(self):
        """End-to-end contract proof: the queued card's envelope is
        accepted by runner-agent.prepare_profile_dispatch on the
        qualified host — the exact check that used to hold the card."""
        mod = _load("runner-agent.py")
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-readonly")
        card = _card(action={"type": "dispatch", "lane": "free_lane"})
        self.queue(card)
        mod.HOST = "idc02"
        # the model the claim resolves: action.model unset -> lane pick
        model = mod.LANE_MODELS["free_lane"]
        self.assertEqual(model, "litellm/agent-local")
        frozen = mod.prepare_profile_dispatch(
            card, "tid-test-1", prof, model, ocp)
        self.assertEqual(frozen["id"], "tid-test-1")
        self.assertEqual(frozen["card"], "c1")
        self.assertEqual(frozen["stage"], "S1")
        self.assertEqual(frozen["model"], "litellm/agent-local")

    def test_staged_card_claims_on_capable_host(self):
        """runner-agent on an OPENCODE_LANES host claims the staged
        card — no lane_envelope hold, no manual pinning."""
        mod = _load("runner-agent.py")
        saved = {k: getattr(mod, k) for k in
                 ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        saved_fn = {k: getattr(mod, k) for k in
                    ("opencode_bin", "push_capable", "shutil_which")}
        # _staged_lane_defer probes the LIVE lane_gate.admit — stage
        # state on the test host (S0 vs the envelope's S3) made this
        # fail 'wrong_stage' depending on where it ran. The test's
        # contract is "a capable host claims", so admit is stubbed.
        lg = getattr(mod.oc_profiles_module(), "lane_gate", None)
        admit0 = getattr(lg, "admit", None) if lg is not None else None
        try:
            mod.DISPATCH = str(SCRIPT)
            mod.push_capable = lambda repo: True
            mod.shutil_which = lambda name: True
            mod.LABELS = set()
            mod.OPENCODE_LANES = True
            mod.opencode_bin = lambda: "/x/opencode"
            if lg is not None:
                lg.admit = lambda env, **kw: {"admit": True,
                                              "reasons": []}
            card = _card(action={"type": "dispatch", "lane": "free_lane"})
            self.queue(card)
            mod.HOST = "idc02"
            self.assertEqual(mod.claimable(card), "dispatch")
            self.assertEqual(mod.executor_defer_reason(card), "")
            # KNB-2727: any pool host claims the same staged card —
            # con01 joined the pool 2026-12-19
            mod.HOST = "con01"
            self.assertEqual(mod.claimable(card), "dispatch")
            # a host outside the pool declines — it can never pass
            # start-time admission anyway. kk-macbook is not a staged
            # pool member (tony-dell IS — pool added 2026-12-29).
            mod.HOST = "kk-macbook"
            self.assertEqual(mod.claimable(card), "")
            self.assertIn("lane pool", mod.executor_defer_reason(card))
        finally:
            for k, v in {**saved, **saved_fn}.items():
                setattr(mod, k, v)
            if lg is not None and admit0 is not None:
                lg.admit = admit0


class QueueEnvelopeEscapeTest(_ApiCase):
    """The paths that must NOT get an auto-staged envelope."""

    def test_devin_pin_escape_hatch(self):
        """executor=devin is the author's own contract — queue keeps it,
        stages nothing, and the card stays on the devin path."""
        card = _card(action={"type": "dispatch", "executor": "devin",
                             "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertEqual(a["executor"], "devin")
        self.assertNotIn("lane_envelope", a)

    def test_devin_pin_still_claims_via_devin_path(self):
        mod = _load("runner-agent.py")
        saved = {k: getattr(mod, k) for k in
                 ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        saved_fn = {k: getattr(mod, k) for k in
                    ("opencode_bin", "push_capable", "shutil_which")}
        try:
            mod.DISPATCH = str(SCRIPT)
            mod.push_capable = lambda repo: True
            mod.shutil_which = lambda name: True
            mod.LABELS = set()
            mod.OPENCODE_LANES = True
            mod.opencode_bin = lambda: "/x/opencode"
            mod.HOST = "idc02"
            card = _card(action={"type": "dispatch", "executor": "devin",
                                 "lane": "free_lane"})
            self.queue(card)
            # executor=devin pins lane="" at start — it can never hit
            # the opencode route, so the unstaged hold must not touch it
            self.assertEqual(mod.claimable(card), "dispatch")
            self.assertEqual(mod.executor_defer_reason(card), "")
        finally:
            for k, v in {**saved, **saved_fn}.items():
                setattr(mod, k, v)

    def test_mutating_free_lane_card_falls_back_to_devin(self):
        """A card with mutation intent must NOT get a read-only
        envelope — it would 'succeed' as a report and close with the
        wrong artifact. With no other lane evidence the queue pins
        executor=devin (queue-lane-envelope-devin-fallback) instead of
        leaving it held at claim forever."""
        card = _card(title="install the weekly report collector",
                     spec="install the collector and write the report",
                     action={"type": "dispatch", "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertEqual(a["lane"], "free_lane")
        self.assertNotIn("lane_envelope", a)
        self.assertEqual(a.get("executor"), "devin")
        self.assertTrue(any("fell back to executor=devin" in c["text"]
                            for c in card["comms"]))

    def test_code_change_card_gets_no_envelope(self):
        """classifier-staging-impossible-envelopes (OPS-2338): a
        branch/code-class card must NEVER carry action.lane_envelope —
        the lane caps at read_only/report below S5 and branch-code is
        status:disabled, so the envelope would be impossible at any
        stage. Phrased to dodge KK_MAC_MUTATING_RE ('edit'/'change'
        near a code surface is the work-type gate's job)."""
        card = _card(
            title="OPS-9999 classifier staging follow-up",
            spec=("edit scripts/board/dispatch_repos.py so the lane "
                  "envelope plan rejects branch-code intent; the "
                  "change is confined to that module"),
            action={"type": "dispatch", "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertNotIn("lane_envelope", a)
        self.assertEqual(a.get("executor"), "devin")
        self.assertTrue(any("code-intent" in c["text"]
                            for c in card["comms"]))

    def test_read_only_card_naming_code_paths_still_stages(self):
        """The work-type gate must not over-fire: a read-only
        investigation that REFERENCES code paths ('read scripts/x.py
        and report') is exactly what the lane exists for — it keeps
        its envelope."""
        card = _card(
            title="runner-agent claim-order investigation",
            spec=("read scripts/board/runner-agent.py and "
                  "scripts/board/dispatch_repos.py, then write the "
                  "weekly report on claim ordering"),
            action={"type": "dispatch", "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertIsInstance(a.get("lane_envelope"), dict)
        self.assertEqual(a.get("executor"), "opencode")

    def test_paid_frontier_unapproved_not_staged(self):
        """OPS-2555: an explicit paid_frontier pin WITHOUT
        action.paid_approved stages nothing — the spend gate refuses
        before profile resolution."""
        card = _card(action={"type": "dispatch", "lane": "paid_frontier"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertNotIn("lane_envelope", a)

    def test_paid_frontier_approved_stages_paid_profile(self):
        """OPS-2555: explicit pin + paid_approved stages the
        paid-frontier-report envelope — billable model, idc02, S3."""
        card = _card(action={"type": "dispatch", "lane": "paid_frontier",
                             "paid_approved": True})
        plan = self.dr.lane_envelope_plan(card, "paid_frontier", REPO)
        self.assertIsNotNone(plan)
        env = plan["envelope"]
        self.assertEqual(env["profile"], "paid-frontier-report")
        self.assertEqual(env["model"], "litellm/or-claude-fable-5.1")
        self.assertEqual(env["executor"], "opencode")
        self.assertEqual(env["target_host"], "idc02")
        self.assertEqual(env["stage"], "S1")  # floor: min declared profile stage (OPS-2626)
        self.assertTrue(env["unattended"])

    def test_non_opencode_lane_not_staged(self):
        card = _card(title="remove the deprecated config knob",
                     spec="drop the old setting")
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        self.assertNotIn("lane_envelope", card["action"])

    def test_author_staged_envelope_never_overwritten(self):
        custom = {"id": "hand-made", "card": "c1"}
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "lane_envelope": custom})
        self.queue(card)
        self.assertEqual(card["action"]["lane_envelope"], custom)
        # and the author's own executor choice is untouched too
        self.assertNotEqual(card["action"].get("executor"), "opencode")

    def test_declared_executor_opencode_without_envelope_refused(self):
        """KNB-3541: executor=opencode without the author's typed
        envelope fails at the queue door instead of starving queued."""
        card = _card(action={"type": "dispatch", "executor": "opencode",
                             "lane": "free_lane"})
        with self.assertRaises(ValueError) as ctx:
            self.queue(card)
        self.assertIn("requires action.lane_envelope", str(ctx.exception))
        self.assertNotIn("lane_envelope", card["action"])
        self.assertNotEqual(card["action"].get("status"), "queued")

    def test_declared_executor_opencode_with_envelope_queues(self):
        env = {"id": "hand-made", "card": "c1", "executor": "opencode"}
        card = _card(action={"type": "dispatch", "executor": "opencode",
                             "lane": "free_lane", "lane_envelope": env})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        self.assertEqual(card["action"]["lane_envelope"], env)

    def test_foreign_target_host_pin_blocks_staging(self):
        """A card pinned to a different host keeps its own route — the
        queue must not pin it to the staged host over the author's pin.
        The host pin is not lane evidence, so the devin fallback still
        applies: executor=devin honors target_host and the card runs
        there instead of sitting held."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "target_host": "idc01"})
        self.queue(card)
        a = card["action"]
        self.assertEqual(a["target_host"], "idc01")
        self.assertNotIn("lane_envelope", a)
        self.assertEqual(a.get("executor"), "devin")

    def test_pool_member_pin_stages_and_narrows(self):
        """KNB-2727: a pin to a pool member (con01) is NOT foreign —
        the envelope targets that host and the author's pin survives,
        so claims narrow to con01."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "target_host": "con01"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertEqual(a["target_host"], "con01")
        env = a.get("lane_envelope")
        self.assertIsInstance(env, dict)
        self.assertEqual(env["target_host"], "con01")
        self.assertEqual(a.get("executor"), "opencode")

    def test_declared_artifact_outside_lane_dirs_not_staged(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "artifact": "etc/passwd.json"})
        self.queue(card)
        self.assertNotIn("lane_envelope", card["action"])
        # artifact is a lane-contract field devin ignores — the
        # fallback still applies
        self.assertEqual(card["action"].get("executor"), "devin")

    def test_foreign_repo_not_staged(self):
        """The lane's verifier/artifact roots resolve inside the card
        repo's dispatch worktree — a non-chaba card can never satisfy
        them. repo is the work target, not lane evidence: the devin
        fallback pins executor=devin and the card runs on its own
        repo's normal dispatch path."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "repo": "ada-voice"})
        self.queue(card)
        self.assertNotIn("lane_envelope", card["action"])
        self.assertEqual(card["action"].get("executor"), "devin")

    def test_foreign_subject_host_not_staged(self):
        """subject_host is the remote-read contract's field; a staged
        non-remote envelope must not contradict a foreign declaration
        (prepare_profile_dispatch's subject_ok would fail at claim).
        subject_host is not lane evidence either — devin honors it as
        card context, so the fallback applies."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "subject_host": "idc01"})
        self.queue(card)
        self.assertNotIn("lane_envelope", card["action"])
        self.assertEqual(card["action"].get("executor"), "devin")

    def test_non_staged_profile_not_staged(self):
        """agent_profile outside runner-agent's S3_STAGED_PROFILES
        (here the remote-read profile, which needs a subject_host +
        mcp_debug allowlist the queue can't derive) keeps the hold —
        staging it would burn a claim on admission failure. A declared
        exotic profile IS lane evidence, so the devin fallback must
        NOT fire either: no executor is pinned."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-remote-read"})
        self.queue(card)
        a = card["action"]
        self.assertNotIn("lane_envelope", a)
        self.assertNotIn("executor", a)


class LaneEnvelopePlanUnitTest(unittest.TestCase):
    """dr.lane_envelope_plan directly — fail-safe returns None."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def test_missing_profile_yaml_fails_safe(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            plan = self.dr.lane_envelope_plan(
                _card(), "free_lane", repo_root=td)
        self.assertIsNone(plan)

    def test_unmapped_lane_returns_none(self):
        # paid_frontier resolves a profile now but refuses staging
        # without paid_approved — still None, different guard.
        self.assertIsNone(
            self.dr.lane_envelope_plan(_card(), "paid_frontier", REPO))
        self.assertIsNone(
            self.dr.lane_envelope_plan(_card(), "devin", REPO))
        self.assertIsNone(
            self.dr.lane_envelope_plan(_card(), "manual", REPO))

    def test_declared_task_class_respected(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "task_class": "read_only"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["task_class"], "read_only")
        self.assertEqual(plan["action"]["task_class"], "read_only")

    def test_unadmitted_declared_task_class_rejected(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "task_class": "branch_code"})
        self.assertIsNone(
            self.dr.lane_envelope_plan(card, "free_lane", REPO))

    def test_author_model_pin_propagates_to_envelope(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "model": "litellm/gemini-3.5-flash"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["model"],
                         "litellm/gemini-3.5-flash")
        self.assertEqual(plan["envelope"]["provider"], "litellm")

    def test_mcp_allowlist_is_profile_allowed_narrowed_to_stage(self):
        """OPS-3530 ph.3: env.mcp_allowlist = prof.mcp.allowed filtered
        to lane_gate-permitted tools for the declared stage — the
        Phase-2 hardcoded [] is gone. Every staged profile's ceiling
        sits inside LANE_MCP_TOOLS, so the filter is currently a
        pass-through; it exists so a profile can never stage a tool
        the stage forbids."""
        import sys as _sys
        _sys.path.insert(0, str(REPO / "scripts" / "devnest"))
        try:
            import lane_gate
        finally:
            _sys.path.remove(str(REPO / "scripts" / "devnest"))
        card = _card(action={"type": "dispatch", "lane": "free_lane"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        env = plan["envelope"]
        prof = self.dr._lane_profile_yaml(REPO, env["profile"])
        want = [str(t) for t in
                ((prof.get("mcp") or {}).get("allowed") or [])]
        self.assertEqual(env["mcp_allowlist"], want)
        self.assertTrue(want)   # ops-readonly's ceiling is non-empty
        permitted = set(lane_gate.STAGES[env["stage"]]["mcp_tools"])
        self.assertTrue(set(env["mcp_allowlist"]) <= permitted)
        # the queue-staged signature still recognizes the envelope —
        # lane_stall_check's devin fallback depends on it
        card["action"].update(plan["action"])
        self.assertTrue(self.dr.lane_envelope_queue_staged(card))
        # a hand-narrowed author allowlist does NOT inherit the
        # classifier signature
        env["mcp_allowlist"] = env["mcp_allowlist"][:1]
        self.assertFalse(self.dr.lane_envelope_queue_staged(card))

    def test_doc_draft_profile_stages_via_agent_profile(self):
        """OPS-3530: doc-draft joined the staged set — a card pinning
        action.agent_profile=doc-draft on free_lane gets an envelope.
        opencode-lane-profile-model-routing: the profile's
        model.default_for_lane outranks the lane table, so the envelope
        resolves gemini-3.5-flash-lite (agent-local was too weak —
        missing_artifact x2 on the OPS-3540/3548 proof runs), and the
        profile's declared escalation.on_fail=retry_stronger flows into
        the envelope."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "doc-draft"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        env = plan["envelope"]
        self.assertEqual(env["profile"], "doc-draft")
        self.assertEqual(env["task_class"], "report")
        self.assertEqual(env["model"], "litellm/gemini-3.5-flash-lite")
        self.assertEqual(env["mcp_allowlist"], [])
        self.assertEqual(env["escalation"]["on_fail"], "retry_stronger")
        self.assertEqual(plan["action"]["agent_profile"], "doc-draft")

    def test_doc_draft_declared_model_pin_wins(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "doc-draft",
                             "model": "litellm/gemini-3.5-flash-lite"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["model"],
                         "litellm/gemini-3.5-flash-lite")

    def test_ops3530_profiles_stage_via_agent_profile(self):
        """OPS-3530 capacity card: info-find / mddb-sequence /
        gs-capture-eval joined the staged set. Each resolves a valid
        envelope — mddb-sequence + gs-capture-eval pick the profile's
        default_for_lane free_lane model (agent-local isn't in their
        allowed sets), info-find takes the lane-table agent-local pick
        (it IS allowed there)."""
        for pid, model in (("info-find", "litellm/agent-local"),
                           ("mddb-sequence", "litellm/gemini-3.5-flash-lite"),
                           ("gs-capture-eval",
                            "litellm/gemini-3.5-flash-lite")):
            with self.subTest(profile=pid):
                card = _card(action={"type": "dispatch",
                                     "lane": "free_lane",
                                     "agent_profile": pid})
                plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
                self.assertIsNotNone(plan, pid)
                env = plan["envelope"]
                self.assertEqual(env["profile"], pid)
                self.assertEqual(env["model"], model)
                self.assertIn(env["task_class"], ("read_only", "report"))
                # every staged profile's mcp ceiling sits inside the
                # stage tool set — allowlist may be non-empty now
                self.assertIsInstance(env["mcp_allowlist"], list)

    def test_info_find_envelope_uses_s1_floor(self):
        """info-find declares stages:[S1] — the envelope carries the
        S1 floor (min declared stage), which lane_gate.admit accepts
        on an S3 lane."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "info-find"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["stage"], "S1")

    def test_ops_bounded_run_stages_report_triage_via_class_map(self):
        """OPS-3770 end-to-end: the pilot scenario that fell back to
        devin x13 — a report_triage card author-pinned to
        ops-bounded-run now stages: the profile's class_map translates
        the queue class to the lane class for the envelope while
        action.task_class keeps the author's report_triage."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-bounded-run",
                             "task_class": "report_triage"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        env = plan["envelope"]
        self.assertEqual(env["profile"], "ops-bounded-run")
        self.assertEqual(env["task_class"], "report")
        self.assertEqual(env["model"], "litellm/gemini-3.5-flash-lite")
        self.assertEqual(plan["action"]["task_class"], "report_triage")
        self.assertEqual(plan["action"]["executor"], "opencode")
        card["action"].update(plan["action"])
        self.assertTrue(self.dr.lane_envelope_queue_staged(card))

    def test_class_mapped_envelope_passes_prepare_dispatch(self):
        """Regression (real-card claim failures): env.task_class is the
        LANE class (report) while action.task_class keeps the queue
        class (report_triage) — prepare_profile_dispatch must compare
        against the class_map-resolved class, not the raw action
        class, or every mapped card fails start."""
        mod = _load("runner-agent.py")
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-bounded-run")
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-bounded-run",
                             "task_class": "report_triage"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        card["action"].update(plan["action"])
        env = card["action"]["lane_envelope"]
        self.assertEqual(env["task_class"], "report")
        self.assertEqual(card["action"]["task_class"], "report_triage")
        mod.HOST = "idc02"
        frozen = mod.prepare_profile_dispatch(
            card, "tid-map-1", prof, env["model"], ocp)
        self.assertEqual(frozen["card"], "c1")
        self.assertEqual(frozen["task_class"], "report")

    def test_gs_capture_eval_pins_idc02_target_host(self):
        """gs-capture-eval's target_host.allowed=[idc02] (the kornia
        MCP upstream only exists there) — queue staging must pin
        action.target_host so mn01/con01/tony-omen can't claim an
        envelope check_envelope would refuse at start."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "gs-capture-eval"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["target_host"], "idc02")
        self.assertEqual(plan["action"]["target_host"], "idc02")
        # the queue-staged signature still recognizes it
        card["action"].update(plan["action"])
        self.assertTrue(self.dr.lane_envelope_queue_staged(card))

    def test_profile_host_conflict_falls_back(self):
        """A card pinned to a pool host outside the profile's
        target_host.allowed refuses staging — the devin fallback
        takes it rather than burning a claim on profile_wrong_host."""
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "gs-capture-eval",
                             "target_host": "mn01"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNone(plan)
        fb = self.dr.lane_envelope_fallback(card, "free_lane", REPO)
        self.assertIsNotNone(fb)
        self.assertEqual(fb["executor"], "devin")


class LaneCodeIntentTest(unittest.TestCase):
    """dr.lane_code_intent — the work-type gate behind the 'code-intent'
    plan refusal (classifier-staging-impossible-envelopes)."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def test_code_surface_verbs_flagged(self):
        for text in (
                "edit scripts/board/dispatch_repos.py",
                "update board-api so queueing refuses bad envelopes",
                "change the staging logic in board_views.py",
                "revise the classifier's lane keywords",
                "create a new playbook under ansible/",
                "the branch-code profile stays disabled"):
            self.assertTrue(self.dr.lane_code_intent(text), text)

    def test_report_class_text_passes(self):
        for text in (
                "collect the host facts and write the report",
                "read scripts/board/runner-agent.py logs and write "
                "the weekly report",
                "update the report wording",
                "evaluate the classifier's accuracy and write "
                "evals/opencode-lane/out/x.json",
                "read-only investigation — no restarts, no service "
                "changes, no sysctl writes",
                "no production agent changes. record the eval in "
                "docs/ssot/jobs/x.yml",
                "playbook/role vs ansible change procedure + host "
                "roles/software ssot",
                "don't update the classifier"):
            self.assertFalse(self.dr.lane_code_intent(text), text)

    def test_code_intent_reason_reaches_fallback(self):
        """The new refusal slug flows through lane_envelope_fallback
        like every other staging-guard reason — free_lane + no lane
        evidence pins executor=devin."""
        card = _card(title="OPS-9999 classifier follow-up",
                     spec="edit scripts/board/dispatch_repos.py",
                     action={"type": "dispatch", "lane": "free_lane"})
        fb = self.dr.lane_envelope_fallback(card, "free_lane", REPO)
        self.assertEqual(fb, {"executor": "devin",
                              "reason": "code-intent"})


class LaneEnvelopeFallbackTest(unittest.TestCase):
    """dr.lane_envelope_fallback — the automatic executor=devin pin for
    free_lane cards whose envelope can't stage
    (queue-lane-envelope-devin-fallback). One test per
    lane_envelope_plan None-reason branch: staging failures with no
    other lane evidence fall back to devin; declared lane evidence
    (author envelope, exotic agent_profile, opencode-namespace model
    pin, non-free_lane) keeps the claim hold."""

    @classmethod
    def setUpClass(cls):
        cls.dr = _load("dispatch_repos")

    def _fb(self, card, lane="free_lane", repo_root=REPO):
        return self.dr.lane_envelope_fallback(card, lane, repo_root)

    def _free_lane(self, **action):
        action.setdefault("type", "dispatch")
        action.setdefault("lane", "free_lane")
        return _card(action=action)

    def _profile_tree(self, mutate):
        """tmp repo_root whose ops-readonly profile.yml is `mutate`d —
        reaches the profile-content guards the real checkout can't."""
        import tempfile
        import yaml
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        src = REPO / "evals" / "opencode-lane" / "profiles" \
            / "ops-readonly" / "profile.yml"
        prof = yaml.safe_load(src.read_text())
        mutate(prof)
        p = Path(td.name) / "evals" / "opencode-lane" / "profiles" \
            / "ops-readonly" / "profile.yml"
        p.parent.mkdir(parents=True)
        p.write_text(yaml.safe_dump(prof))
        return td.name

    # --- no fallback: staged, non-dispatch, non-free_lane, lane evidence

    def test_staged_card_needs_no_fallback(self):
        self.assertIsNone(self._fb(self._free_lane()))

    def test_non_dispatch_type_no_fallback(self):
        card = self._free_lane()
        card["action"]["type"] = "script"
        self.assertIsNone(self._fb(card))

    def test_non_free_lane_no_fallback(self):
        """paid_frontier/unmapped lanes keep their own routing — the
        paid route needs a human, devin/codemod/manual never hit the
        opencode hold."""
        for lane in ("devin", "codemod", "manual", "paid_frontier", ""):
            card = _card(action={"type": "dispatch", "lane": lane})
            self.assertIsNone(self._fb(card, lane=lane), lane)

    def test_author_envelope_keeps_hold(self):
        card = self._free_lane(lane_envelope={"id": "hand-made"})
        self.assertIsNone(self._fb(card))

    def test_exotic_profile_keeps_hold(self):
        """agent_profile outside the staged set is lane evidence — the
        devin executor would silently void the declared opencode
        profile contract, so the card keeps the hold."""
        card = self._free_lane(agent_profile="ops-remote-read")
        self.assertIsNone(self._fb(card))
        card = self._free_lane(profile="ops-remote-read")  # alias
        self.assertIsNone(self._fb(card))

    def test_opencode_namespace_model_pin_keeps_hold(self):
        """A declared litellm/* model is opencode-namespace evidence —
        executor=devin would fail its model preflight, so even an
        otherwise fallback-eligible plan failure keeps the hold."""
        card = _card(title="install the weekly collector",
                     action={"type": "dispatch", "lane": "free_lane",
                             "model": "litellm/gemini-3.5-flash"})
        self.assertIsNone(self._fb(card))

    def test_declared_executor_returned_verbatim(self):
        """'(or the card's declared executor)' — when one exists the
        fallback value is that executor, never a hardcoded devin."""
        card = _card(title="install the weekly collector",
                     action={"type": "dispatch", "lane": "free_lane",
                             "executor": "claude"})
        fb = self._fb(card)
        self.assertEqual(fb["executor"], "claude")
        self.assertEqual(fb["reason"], "mutating-intent")

    # --- fallback: every staging-guard None reason with no lane evidence

    def test_foreign_host_pin_falls_back(self):
        for pin in ("target_host", "host"):
            card = self._free_lane(**{pin: "idc01"})
            fb = self._fb(card)
            self.assertEqual(fb, {"executor": "devin",
                                  "reason": "foreign-host-pin"}, pin)

    def test_foreign_subject_host_falls_back(self):
        card = self._free_lane(subject_host="idc01")
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "foreign-subject-host")
        self.assertEqual(fb["executor"], "devin")

    def test_foreign_repo_falls_back(self):
        card = self._free_lane(repo="ada-voice")
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "foreign-repo")
        self.assertEqual(fb["executor"], "devin")

    def test_missing_profile_yaml_falls_back(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            fb = self._fb(self._free_lane(), repo_root=td)
        self.assertEqual(fb["reason"], "profile-unavailable")
        self.assertEqual(fb["executor"], "devin")

    def test_disabled_profile_falls_back(self):
        root = self._profile_tree(lambda p: p.update(status="disabled"))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "profile-unavailable")

    def test_stage_not_admitted_falls_back(self):
        root = self._profile_tree(
            lambda p: p.update(stages=[]))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "stage-not-admitted")

    def test_task_class_rejected_falls_back(self):
        card = self._free_lane(task_class="branch_code")
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "task-class-rejected")
        self.assertEqual(fb["executor"], "devin")

    def test_no_task_class_falls_back(self):
        root = self._profile_tree(
            lambda p: p.update(task_classes=["branch_code"]))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "no-task-class")

    def test_mutating_intent_falls_back(self):
        card = _card(title="install the weekly report collector",
                     spec="install the collector and write the report",
                     action={"type": "dispatch", "lane": "free_lane"})
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "mutating-intent")
        self.assertEqual(fb["executor"], "devin")

    def test_artifact_rejected_falls_back(self):
        for art in ("etc/passwd.json", "/abs/x.json",
                    "reports/../evil.json"):
            card = self._free_lane(artifact=art)
            fb = self._fb(card)
            self.assertEqual(fb["reason"], "artifact-rejected", art)
            self.assertEqual(fb["executor"], "devin", art)

    def test_no_model_falls_back(self):
        """Unreachable with the shipped lane tables (every LANE_MODELS
        pick is opencode-valid) — exercised by emptying the lane pick
        and the profile default."""
        from unittest.mock import patch
        root = self._profile_tree(
            lambda p: p["model"].update(default=""))
        with patch.dict(self.dr.LANE_MODELS, {"free_lane": ""}):
            fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "no-model")

    def test_model_not_admitted_falls_back(self):
        root = self._profile_tree(
            lambda p: p["model"].update(allowed=["litellm/other"]))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "model-not-admitted")
        self.assertEqual(fb["executor"], "devin")

    def test_declared_devin_model_still_falls_back(self):
        """A devin-namespace model pin is not lane evidence — the
        fallback fires and the pin stays valid for the devin
        executor."""
        card = _card(title="install the weekly collector",
                     action={"type": "dispatch", "lane": "free_lane",
                             "model": "swe-2-high"})
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "mutating-intent")
        self.assertEqual(fb["executor"], "devin")

    def test_staged_set_profile_still_falls_back(self):
        """agent_profile=ops-readonly IS in the staged set — a plan
        failure for another reason (here mutating intent) is not
        profile evidence, so the fallback fires."""
        card = _card(title="install the weekly collector",
                     action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-readonly"})
        fb = self._fb(card)
        self.assertEqual(fb["reason"], "mutating-intent")
        self.assertEqual(fb["executor"], "devin")

    def test_verifier_missing_falls_back(self):
        root = self._profile_tree(lambda p: p.update(verifier={}))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "verifier-missing")

    def test_escalation_missing_falls_back(self):
        root = self._profile_tree(
            lambda p: p.update(escalation={"allowed_on_fail": []}))
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "escalation-missing")

    def test_bad_max_retries_falls_back(self):
        def mutate(p):
            p["escalation"]["max_retries"] = "x"
        root = self._profile_tree(mutate)
        fb = self._fb(self._free_lane(), repo_root=root)
        self.assertEqual(fb["reason"], "bad-max-retries")

    def test_no_allowed_paths_falls_back(self):
        """artifact dirs that admit the artifact path but none sit
        under STAGED_LANE_ROOTS → empty allowed_paths."""
        def mutate(p):
            p["artifact"]["dirs"] = ["reportsx/"]
        root = self._profile_tree(mutate)
        card = self._free_lane(artifact="reportsx/r.json")
        fb = self._fb(card, repo_root=root)
        self.assertEqual(fb["reason"], "no-allowed-paths")
        self.assertEqual(fb["executor"], "devin")


class QueueEnvelopeFallbackQueueTest(_ApiCase):
    """do_action queue end-to-end: free_lane cards that can't stage
    an envelope get executor=devin pinned — unless they carry lane
    evidence, in which case the claim hold stays."""

    def test_mutating_card_gets_devin_pin_and_claims(self):
        card = _card(title="install the weekly report collector",
                     spec="install the collector and write the report",
                     action={"type": "dispatch", "lane": "free_lane"})
        res = self.queue(card)
        self.assertTrue(res.startswith("queued"), res)
        a = card["action"]
        self.assertEqual(a["executor"], "devin")
        self.assertNotIn("lane_envelope", a)
        self.assertTrue(any("lane_envelope not staged (mutating-intent)"
                            in c["text"] for c in card["comms"]))
        # the pinned card claims via the normal devin path even on an
        # OPENCODE_LANES host — the unstaged-opencode hold requires
        # executor unset
        mod = _load("runner-agent.py")
        saved = {k: getattr(mod, k) for k in
                 ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        saved_fn = {k: getattr(mod, k) for k in
                    ("opencode_bin", "push_capable", "shutil_which")}
        try:
            mod.DISPATCH = str(SCRIPT)
            mod.push_capable = lambda repo: True
            mod.shutil_which = lambda name: True
            mod.LABELS = set()
            mod.OPENCODE_LANES = True
            mod.opencode_bin = lambda: "/x/opencode"
            mod.HOST = "idc02"
            self.assertEqual(mod.claimable(card), "dispatch")
            self.assertEqual(mod.executor_defer_reason(card), "")
        finally:
            for k, v in {**saved, **saved_fn}.items():
                setattr(mod, k, v)

    def test_foreign_repo_gets_devin_pin(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "repo": "ada-voice"})
        self.queue(card)
        self.assertEqual(card["action"].get("executor"), "devin")
        self.assertNotIn("lane_envelope", card["action"])

    def test_exotic_profile_stays_held(self):
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-remote-read"})
        self.queue(card)
        self.assertNotIn("executor", card["action"])
        self.assertNotIn("lane_envelope", card["action"])
        self.assertFalse(any("fell back" in c["text"]
                             for c in card["comms"]))

    def test_opencode_model_pin_stays_held(self):
        card = _card(title="install the weekly collector",
                     action={"type": "dispatch", "lane": "free_lane",
                             "model": "litellm/gemini-3.5-flash"})
        self.queue(card)
        self.assertNotIn("executor", card["action"])
        self.assertNotIn("lane_envelope", card["action"])


class ProfileClassMapTest(_ApiCase):
    """Profile-declared class_map (OPS-3770): queue-side executor
    classes (report_triage/verify_only/...) are routing vocabulary,
    not lane vocabulary. A profile translates the queue classes it
    honestly serves into STAGED_LANE_CLASSES for the envelope while
    action.task_class keeps the author's declared class."""

    def _profile_with_map(self, class_map):
        prof = dict(self.dr._lane_profile_yaml(REPO, "ops-readonly"))
        prof["class_map"] = class_map
        orig = self.dr._lane_profile_yaml
        self.dr._lane_profile_yaml = (
            lambda root, pid: dict(prof)
            if pid == "ops-readonly" else orig(root, pid))
        self.addCleanup(setattr, self.dr, "_lane_profile_yaml", orig)

    def test_class_map_translates_queue_class(self):
        self._profile_with_map({"report_triage": "report"})
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "task_class": "report_triage"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(plan["envelope"]["task_class"], "report")
        # author's queue class survives on the action (provenance)
        self.assertEqual(plan["action"]["task_class"], "report_triage")

    def test_unmapped_queue_class_still_rejected(self):
        # no class_map on ops-readonly — report_triage is not a lane
        # class and must keep falling back to devin
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-readonly",
                             "task_class": "report_triage"})
        self.assertIsNone(
            self.dr.lane_envelope_plan(card, "free_lane", REPO))
        fb = self.dr.lane_envelope_fallback(card, "free_lane", REPO)
        self.assertEqual(fb["reason"], "task-class-rejected")

    def test_class_map_to_non_lane_class_rejected(self):
        self._profile_with_map({"report_triage": "branch_code"})
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "ops-readonly",
                             "task_class": "report_triage"})
        self.assertIsNone(
            self.dr.lane_envelope_plan(card, "free_lane", REPO))

    def test_class_map_to_class_profile_lacks_rejected(self):
        # paid-frontier-report declares task_classes:[report] only —
        # a map landing on read_only must still reject: the profile
        # ceiling wins over the translation
        prof = dict(self.dr._lane_profile_yaml(
            REPO, "paid-frontier-report"))
        prof["class_map"] = {"report_triage": "read_only"}
        orig = self.dr._lane_profile_yaml
        self.dr._lane_profile_yaml = (
            lambda root, pid: dict(prof)
            if pid == "paid-frontier-report" else orig(root, pid))
        self.addCleanup(setattr, self.dr, "_lane_profile_yaml", orig)
        card = _card(action={"type": "dispatch", "lane": "free_lane",
                             "agent_profile": "paid-frontier-report",
                             "task_class": "report_triage"})
        self.assertIsNone(
            self.dr.lane_envelope_plan(card, "free_lane", REPO))


class ArtifactContractTest(_ApiCase):
    """Per-card artifact contract (KNB-3778): action.artifact_contract
    adds required artifact fields — narrowing only, honored solely by
    profiles declaring artifact.per_card_contract (ops-bounded-report).
    A contract anywhere else must refuse staging, not stage an
    unenforceable contract."""

    def _report_card(self, **action_kw):
        action = {"type": "dispatch", "lane": "free_lane",
                  "agent_profile": "ops-bounded-report",
                  "task_class": "report_triage"}
        action.update(action_kw)
        return _card(action=action)

    def test_ops_bounded_report_stages_report_triage(self):
        card = self._report_card()
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        env = plan["envelope"]
        self.assertEqual(env["profile"], "ops-bounded-report")
        self.assertEqual(env["task_class"], "report")
        self.assertEqual(env["verifier"]["ref"],
                         "evals/opencode-lane/verifiers/contract_check.py")
        self.assertNotIn("contract", env["artifact"])

    def test_artifact_contract_lands_in_envelope(self):
        card = self._report_card(artifact_contract={
            "required_fields": ["root_cause", "affected_hosts"],
            "format": "json"})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(
            plan["envelope"]["artifact"]["contract"],
            {"format": "json",
             "required_fields": ["root_cause", "affected_hosts"]})

    def test_contract_on_non_opted_profile_refused(self):
        # ops-bounded-run's verifier can't check extra fields — the
        # card must fall back to devin rather than stage a contract
        # nobody enforces
        card = self._report_card(
            agent_profile="ops-bounded-run",
            artifact_contract={"required_fields": ["root_cause"]})
        self.assertIsNone(
            self.dr.lane_envelope_plan(card, "free_lane", REPO))
        fb = self.dr.lane_envelope_fallback(card, "free_lane", REPO)
        self.assertEqual(fb["reason"], "artifact-contract-unsupported")

    def test_invalid_contract_refused(self):
        for bad in ({"required_fields": ["BAD-NAME!"]},
                    {"required_fields": []},
                    {"required_fields": "root_cause"},
                    {"required_fields": ["ok_field"], "format": "md"},
                    "not-a-dict"):
            card = self._report_card(artifact_contract=bad)
            self.assertIsNone(
                self.dr.lane_envelope_plan(card, "free_lane", REPO),
                f"expected refusal for {bad!r}")
            fb = self.dr.lane_envelope_fallback(card, "free_lane", REPO)
            self.assertEqual(fb["reason"], "artifact-contract-invalid")

    def test_contract_fields_dedup_and_bound(self):
        card = self._report_card(artifact_contract={
            "required_fields": ["card", "card", "extra_field"]})
        plan = self.dr.lane_envelope_plan(card, "free_lane", REPO)
        self.assertIsNotNone(plan)
        self.assertEqual(
            plan["envelope"]["artifact"]["contract"]
            ["required_fields"], ["card", "extra_field"])


class LaneTableLockstepTest(unittest.TestCase):
    """runner-agent's vendored lane tables must mirror dispatch_repos —
    the staged envelope's model/profile resolution depends on both
    sides agreeing (the OPS-1363 free_lane->agent-local repoint drifted
    once already)."""

    def test_lane_models_in_lockstep(self):
        dr = _load("dispatch_repos")
        ra = _load("runner-agent.py")
        self.assertEqual(dr.LANE_MODELS, ra.LANE_MODELS)
        self.assertEqual(dr.DEVIN_LANE_MODELS, ra.DEVIN_LANE_MODELS)

    def test_lane_profiles_in_lockstep(self):
        dr = _load("dispatch_repos")
        ra = _load("runner-agent.py")
        self.assertEqual(dr.LANE_PROFILES, ra.LANE_PROFILES)


class EnvelopeArtifactSyncTest(_ApiCase):
    """OPS-3835: keep action.artifact and lane_envelope.artifact.path in
    sync at the write doors so runner-agent's exact-match gate never
    dead-letters a staged card."""

    def setUp(self):
        super().setUp()
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.api.CARD_DIR = Path(self._tmp.name)
        self.api.alloc_ref = lambda cat: f"{cat}-9999"
        self.api.ref_cat = lambda c, b: "OPS"

    def tearDown(self):
        self._tmp.cleanup()

    def test_do_create_syncs_missing_action_artifact_from_envelope(self):
        body = {
            "id": "s4-sync-sample",
            "title": "S4 artifact sync test",
            "column": "backlog",
            "action": {
                "type": "dispatch",
                "executor": "opencode",
                "lane_envelope": {
                    "stage": "S4",
                    "artifact": {"path": "docs/reports/sample.md"},
                },
            },
        }
        saved = {}
        orig_save = self.api.save
        self.api.save = lambda p, c: saved.update(c)
        try:
            self.api.do_create(body, "devin")
        finally:
            self.api.save = orig_save
        self.assertEqual(saved["action"]["artifact"], "docs/reports/sample.md")

    def test_do_create_rejects_mismatched_artifact(self):
        body = {
            "id": "s4-mismatch-sample",
            "title": "S4 artifact mismatch test",
            "column": "backlog",
            "action": {
                "type": "dispatch",
                "executor": "opencode",
                "artifact": "reports/other.md",
                "lane_envelope": {
                    "stage": "S4",
                    "artifact": {"path": "docs/reports/sample.md"},
                },
            },
        }
        with self.assertRaises(ValueError) as ctx:
            self.api.do_create(body, "devin")
        self.assertIn("must match", str(ctx.exception))

    def test_do_create_rejects_absolute_or_traversal_envelope_artifact(self):
        for bad in ("/etc/passwd", "../escape.md"):
            body = {
                "id": "s4-bad-path",
                "title": "S4 bad artifact path test",
                "column": "backlog",
                "action": {
                    "type": "dispatch",
                    "executor": "opencode",
                    "lane_envelope": {
                        "stage": "S4",
                        "artifact": {"path": bad},
                    },
                },
            }
            with self.assertRaises(ValueError) as ctx:
                self.api.do_create(body, "devin")
            self.assertIn("relative path", str(ctx.exception))

    def test_minimal_envelope_without_artifact_still_passes(self):
        err = self.api._unstaged_opencode_error({
            "executor": "opencode",
            "lane_envelope": {"stage": "S3"},
        })
        self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
