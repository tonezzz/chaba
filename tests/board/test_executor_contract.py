"""Tests for the explicit executor contract (card
opencode-explicit-executor-routing).

The contract: `action.executor` in {opencode, devin, script, manual} is
the card's declared executor. It is validated at the board-api door,
honored before lane classification in both claimers, persisted into the
claim body / task meta / usage.json / closeout, and — critically — a
card whose executor can't be served NEVER silently falls back to
another executor. Unset executor keeps the pre-contract classifier
fallback; unknown values fail closed.

No network, no git, no systemd — every seam is stubbed.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ["BOARD_API_COMMIT"] = "0"  # tmp card dirs aren't repo files

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))
SCRIPT = REPO / "scripts" / "board" / "runner-agent.py"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), REPO / "scripts" / "board" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _proc(rc=0, out="", err=""):
    return types.SimpleNamespace(returncode=rc, stdout=out, stderr=err)


def _card(**action_kw):
    a = {"type": "dispatch", "status": "queued", "repo": "chaba"}
    a.update(action_kw)
    return {"id": "ex-card", "title": "executor test", "spec": "do a thing",
            "column": "backlog", "action": a}


def _no_profile(*a, **k):
    """load_profile stub for claim-gating tests: raising SystemExit is
    the 'bad profile ref' path _lane_contract_defer (KNB-3781) treats
    as loud-at-start, so the probe bows out and claim gating decides.
    The contract probe itself is covered by test_lane_contract_defer."""
    raise SystemExit("profile load not stubbed")


def _write_card(d: Path, cid: str, **fields) -> Path:
    import yaml
    card = {"id": cid}
    card.update(fields)
    p = d / f"{cid}.yml"
    p.write_text(__import__("yaml").safe_dump(card, sort_keys=False))
    return p


# ------------------------------------------------------------ claimable

class ClaimableContractTest(unittest.TestCase):
    """runner-agent.claimable + executor_defer_reason."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable", "shutil_which",
                           "task_runtime")}
        m.DISPATCH = str(SCRIPT)          # dispatch executor present
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        # host-runtime probe stays out — a launchd host takes a
        # different claimable branch and flakes the contract
        m.task_runtime = lambda: "systemd"

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def test_manual_executor_never_claimed(self):
        self.assertEqual(self.mod.claimable(_card(executor="manual")), "")

    def test_unknown_executor_fails_closed(self):
        self.assertEqual(self.mod.claimable(_card(executor="gandalf")), "")
        # and the defer note explains why instead of silent starvation
        r = self.mod.executor_defer_reason(_card(executor="gandalf"))
        self.assertIn("not a known executor", r)
        self.assertIn("fail closed", r)

    def test_opencode_executor_claimable_when_capable(self):
        self.mod.OPENCODE_LANES = True
        self.mod.opencode_bin = lambda: "/home/x/.opencode/bin/opencode"
        # a claimable opencode card must now also carry its staged
        # lane_envelope — start_opencode_lane requires it, so the claim
        # gate holds envelope-less cards (ada-card-runner, 2026-11-19)
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope={"id": "env-1"})
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=types.SimpleNamespace(
                                   load_profile=_no_profile)):
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_opencode_executor_deferred_when_lanes_off(self):
        """The core no-silent-fallback case: OPENCODE_LANES=0 leaves the
        card queued for a capable host — never a devin claim."""
        self.mod.OPENCODE_LANES = False
        self.mod.opencode_bin = lambda: "/x/opencode"
        c = _card(executor="opencode", agent_profile="ops-readonly")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("OPENCODE_LANES=0", r)
        self.assertIn("never silently fall back", r)

    def test_opencode_executor_deferred_without_binary(self):
        self.mod.OPENCODE_LANES = True
        self.mod.opencode_bin = lambda: ""
        c = _card(executor="opencode")
        self.assertEqual(self.mod.claimable(c), "")
        self.assertIn("no opencode binary",
                      self.mod.executor_defer_reason(c))

    def test_opencode_executor_needs_push_too(self):
        self.mod.OPENCODE_LANES = True
        self.mod.opencode_bin = lambda: "/x/opencode"
        self.mod.push_capable = lambda repo: False
        self.assertEqual(
            self.mod.claimable(_card(executor="opencode",
                                     agent_profile="ops-readonly",
                                     lane_envelope={"id": "e"})), "")

    def test_devin_executor_claimable(self):
        self.assertEqual(
            self.mod.claimable(_card(executor="devin")), "dispatch")

    def test_script_executor_routes_to_script_block(self):
        c = _card(executor="script",
                  script={"cmd": "make check", "repo": "chaba"})
        self.assertEqual(self.mod.claimable(c), "script")
        # without the script block the contract can't be served
        self.assertEqual(self.mod.claimable(_card(executor="script")), "")

    def test_no_executor_preserves_fallback(self):
        """Unset executor = pre-contract claimability unchanged."""
        self.assertEqual(self.mod.claimable(_card()), "dispatch")

    def test_target_host_pin(self):
        c = _card(executor="devin", target_host="otherhost")
        self.assertEqual(self.mod.claimable(c), "")
        c2 = _card(executor="devin", target_host="testhost")
        self.assertEqual(self.mod.claimable(c2), "dispatch")

    def test_executor_on_non_dispatch_type_fails_closed(self):
        """executor=opencode on a script-typed card is a contradictory
        contract — not claimed rather than improvising a route."""
        c = _card(executor="opencode")
        c["action"]["type"] = "script"
        c["action"]["script"] = {"cmd": "x", "repo": "chaba"}
        self.assertEqual(self.mod.claimable(c), "")


# ------------------------------------------------- staged-admission hold

class UnstagedOpencodeHoldTest(unittest.TestCase):
    """Claim-time hold for opencode-routed cards lacking a staged
    action.lane_envelope (ada-card-runner idc02 fail, 2026-11-19):
    start_opencode_lane hard-requires the envelope, so an unstaged card
    claimed anyway burns one attempt per scan. The hold converts that
    deterministic ineligibility into a defer — queued, not failed."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable",
                           "shutil_which", "task_runtime")}
        m.DISPATCH = str(SCRIPT)
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m.OPENCODE_LANES = True
        m.opencode_bin = lambda: "/x/opencode"
        # host-runtime probe stays out (same hermeticity guard as
        # ClaimableContractTest)
        m.task_runtime = lambda: "systemd"

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def test_declared_opencode_without_envelope_held(self):
        c = _card(executor="opencode", agent_profile="ops-readonly")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("lane_envelope", r)
        self.assertIn("staged", r)

    def test_declared_opencode_with_envelope_claims(self):
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope={"id": "env-1"})
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=types.SimpleNamespace(
                                   load_profile=_no_profile)):
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_staged_envelope_wrong_stage_defers_without_attempt(self):
        """Lane below the staged window (S2 lane vs S3 envelope) must
        defer at CLAIM — the 2026-12-08 idc02 burn: every claim launched
        a unit whose admit() denied wrong_stage until fail 3/3.
        KNB-2727: the transient-admit probe moved into _claimable, so
        the card is not claimable at all (no attempt burned)."""
        self.mod.HOST = "idc02"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        fake = types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            admit=lambda *a, **k: {"admit": False, "reasons": [
                "wrong_stage:job=S3 lane=S2", "quota_exceeded:S2 did 5/5"]}))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            r = self.mod.executor_defer_reason(c)
            self.assertIn("wrong_stage", r)
            self.assertIn("no attempt burned", r)
            self.assertEqual(self.mod.claimable(c), "")

    def test_staged_envelope_quota_defers(self):
        self.mod.HOST = "idc02"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        fake = types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            admit=lambda *a, **k: {"admit": False, "reasons": [
                "quota_exceeded:S3 did 20/20"]}))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            r = self.mod.executor_defer_reason(c)
            self.assertIn("quota_exceeded", r)
            self.assertEqual(self.mod.claimable(c), "")

    def test_staged_envelope_contract_denial_still_claims(self):
        """Non-transient admit reasons (denied_class etc.) are real
        misconfigurations — no defer, the claim fails loudly at start."""
        self.mod.HOST = "idc02"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        fake = types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            admit=lambda *a, **k: {"admit": False, "reasons": [
                "denied_class:deploy"]}))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            self.assertEqual(self.mod.executor_defer_reason(c), "")
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_staged_envelope_foreign_host_no_defer(self):
        """An envelope pinned OUTSIDE the lane pool is not pool-routed
        — no admit probe, no defer; the start-time contract check
        fails it loudly."""
        self.mod.HOST = "idc02"
        # 'macbook' is a fleet host outside the staged pool —
        # tony-dell joined the pool 2026-12-29 and can no longer
        # serve as the foreign-pin example
        env = {"id": "ex-card", "stage": "S3", "target_host": "macbook"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        with mock.patch.object(self.mod, "oc_profiles_module") as m:
            self.assertEqual(self.mod.executor_defer_reason(c), "")
            m.assert_not_called()

    def test_staged_envelope_non_pool_host_defers(self):
        """KNB-2727: a pool-routed envelope (target_host inside the
        pool) is not claimable on a host outside the pool — the card
        waits for idc02/con01 instead of burning an attempt."""
        # HOST must be outside the staged pool — tony-dell joined it
        # 2026-12-29; 'macbook' stays a non-member fleet host
        self.mod.HOST = "macbook"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        with mock.patch.object(self.mod, "oc_profiles_module") as m:
            self.assertEqual(self.mod.claimable(c), "")
            r = self.mod.executor_defer_reason(c)
            self.assertIn("lane pool", r)
            self.assertIn("no attempt burned", r)
            m.assert_not_called()

    def test_staged_envelope_pool_peer_claims(self):
        """KNB-2727 done-condition: an envelope staged for idc02 is
        claimed by con01 once con01's lane admits it — the admit
        probe rebinds target_host to the serving host."""
        self.mod.HOST = "con01"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        seen = {}

        def admit(env2, **kw):
            seen["target_host"] = env2.get("target_host")
            return {"admit": True, "reasons": []}
        fake = types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            admit=admit))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            self.assertEqual(self.mod.claimable(c), "dispatch")
        self.assertEqual(seen["target_host"], "con01")

    def test_staged_envelope_admitted_no_defer(self):
        self.mod.HOST = "idc02"
        env = {"id": "ex-card", "stage": "S3", "target_host": "idc02"}
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  lane_envelope=env)
        fake = types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            admit=lambda *a, **k: {"admit": True, "reasons": []}))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            self.assertEqual(self.mod.executor_defer_reason(c), "")

    def test_free_lane_card_without_envelope_held(self):
        """The exact ada-card-runner case: classifier-stamped free_lane
        routes to ops-readonly on this host — held at claim, not
        failed at start."""
        c = _card(lane="free_lane")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("free_lane", r)
        self.assertIn("lane_envelope", r)
        self.assertIn("executor=devin", r)

    def test_free_lane_card_with_envelope_claims(self):
        c = _card(lane="free_lane", lane_envelope={"id": "env-1"})
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=types.SimpleNamespace(
                                   load_profile=_no_profile)):
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_lanes_off_host_still_serves_devin_path(self):
        """OPENCODE_LANES=0 hosts never route to the opencode lane —
        an unstaged free_lane card stays claimable for devin."""
        self.mod.OPENCODE_LANES = False
        self.assertEqual(
            self.mod.claimable(_card(lane="free_lane")), "dispatch")
        self.assertEqual(
            self.mod.executor_defer_reason(_card(lane="free_lane")), "")

    def test_devin_lane_never_held(self):
        """lane=devin is not in LANE_MODELS — devin path regardless."""
        self.assertEqual(
            self.mod.claimable(_card(lane="devin")), "dispatch")

    def test_devin_executor_pin_never_held(self):
        """executor=devin forces lane='' at start — it can never hit
        the opencode route, so the hold must not touch it either."""
        c = _card(executor="devin", lane="free_lane")
        self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_paid_frontier_unapproved_held(self):
        """OPS-2555: paid_frontier maps to paid-frontier-report via
        LANE_PROFILES, but a bare lane pin without action.paid_approved
        is held at claim — the billable lane never runs on a pin alone."""
        self.assertEqual(
            self.mod.claimable(_card(lane="paid_frontier")), "")

    def test_paid_frontier_with_profile_held(self):
        """A declared profile + paid pin still holds without
        paid_approved — approval is checked before envelope staging."""
        c = _card(lane="paid_frontier", agent_profile="ops-readonly")
        self.assertEqual(self.mod.claimable(c), "")

    def test_declared_opencode_mapped_lane_without_profile_claims(self):
        """executor=opencode + lane=free_lane + staged envelope, no
        agent_profile: LANE_PROFILES maps free_lane -> ops-readonly,
        so the card is servable — the OPS-1021 lane-forwarding route."""
        c = _card(executor="opencode", lane="free_lane",
                  lane_envelope={"id": "env-1"})
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=types.SimpleNamespace(
                                   load_profile=_no_profile)):
            self.assertEqual(self.mod.claimable(c), "dispatch")
            self.assertEqual(self.mod.executor_defer_reason(c), "")

    def test_declared_opencode_paid_unapproved_held(self):
        """OPS-2555: executor=opencode + lane=paid_frontier + staged
        envelope now RESOLVES a profile (paid-frontier-report) — the
        hold moved to the spend gate: no paid_approved, no claim."""
        c = _card(executor="opencode", lane="paid_frontier",
                  lane_envelope={"id": "env-1"})
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("paid_approved", r)
        self.assertIn("no attempt burned", r)

    def test_declared_opencode_no_lane_no_profile_held(self):
        """executor=opencode + staged envelope but neither
        agent_profile nor a mapped lane — deterministic ineligibility,
        held with the '(none)' lane named."""
        c = _card(executor="opencode", lane_envelope={"id": "env-1"})
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("agent_profile", r)
        self.assertIn("(none)", r)

    def test_declared_opencode_profile_alias_claims(self):
        """action.profile (pre-contract alias) satisfies the same
        resolution as agent_profile."""
        c = _card(executor="opencode", profile="ops-readonly",
                  lane_envelope={"id": "env-1"})
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=types.SimpleNamespace(
                                   load_profile=_no_profile)):
            self.assertEqual(self.mod.claimable(c), "dispatch")


# ------------------------------------------- admission-reject surfacing

class ProfileAdmitRejectTest(unittest.TestCase):
    """OPS-2200: a staged-profile unit refused by lane_gate.admit()
    exits 2 and collect() only sees systemd's
    'status=2/INVALIDARGUMENT'. finish_pass must surface the durable
    profile-result.json reasons verbatim in the finish result + comms
    instead of the bare exit-code label."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def _taskdir(self, td: Path, tid: str, payload) -> Path:
        tdir = Path(td) / ".local/share/devin-dispatch/tasks" / tid
        tdir.mkdir(parents=True)
        if payload is not None:
            (tdir / "profile-result.json").write_text(
                payload if isinstance(payload, str)
                else json.dumps(payload))
        return tdir

    def test_admit_false_reasons_surfaced_verbatim(self):
        with tempfile.TemporaryDirectory() as td:
            self._taskdir(td, "tid-x", {
                "admit": False,
                "reasons": ["wrong_stage:job=S3 lane=S2",
                            "weak_verifier:stage requires "
                            "independent_devin",
                            "quota_exceeded:S2 did 5/5"]})
            with mock.patch("pathlib.Path.home", return_value=Path(td)):
                out = self.mod._profile_admit_reject("tid-x")
        self.assertIn("wrong_stage:job=S3 lane=S2", out)
        self.assertIn("weak_verifier:stage requires independent_devin",
                      out)
        self.assertIn("quota_exceeded:S2 did 5/5", out)

    def test_admit_true_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self._taskdir(td, "tid-y", {"admit": True, "reasons": []})
            with mock.patch("pathlib.Path.home", return_value=Path(td)):
                self.assertEqual(self.mod._profile_admit_reject("tid-y"),
                                 "")

    def test_missing_or_malformed_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("pathlib.Path.home", return_value=Path(td)):
                self.assertEqual(
                    self.mod._profile_admit_reject("no-such-tid"), "")
            self._taskdir(td, "tid-bad", "{not json")
            with mock.patch("pathlib.Path.home", return_value=Path(td)):
                self.assertEqual(
                    self.mod._profile_admit_reject("tid-bad"), "")
                self.assertEqual(self.mod._profile_admit_reject(""), "")

    def test_admit_false_without_reasons_still_named(self):
        with tempfile.TemporaryDirectory() as td:
            self._taskdir(td, "tid-z", {"admit": False})
            with mock.patch("pathlib.Path.home", return_value=Path(td)):
                out = self.mod._profile_admit_reject("tid-z")
        self.assertIn("admission refused", out)


# ------------------------------------------------------------- routing

class StartTaskContractTest(unittest.TestCase):
    """runner-agent.start_task honors the declared executor."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "DISPATCH", "HOST",
                        "DEVIN_LANE_ON")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("sh", "classify_lane", "start_opencode_lane",
                           "dr_module", "enforce_task_limits",
                           "devin_lane_acquire", "dt_module",
                           "task_runtime", "api")}
        m.DISPATCH = str(SCRIPT)
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        # live-API leak guard: the fleet semaphore is a real POST —
        # a live rate-limit hold/cap fails start_task before the
        # routing path under test runs
        m.DEVIN_LANE_ON = False
        m.devin_lane_acquire = lambda cid: (True, "")
        # dispatch_task's lesson primer rescans docs/ssot + MDDB —
        # live/heavy state that has no bearing on the routing contract
        m.dt_module = lambda: None
        # host-runtime probe stays out — a launchd host refuses the
        # devin-dispatch path before the routing under test runs
        m.task_runtime = lambda: "systemd"
        # board-api comments are a live POST — keep them off the wire
        m.api = lambda *a, **k: {}
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append(argv) or _proc(
            0, "fake-tid-123\n")

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def test_explicit_opencode_routes_to_lane(self):
        seen = []
        self.mod.start_opencode_lane = lambda card, lane, unit: (
            seen.append((lane, unit)) or ("devin-task-x", "x", ""))
        unit, tid, err = self.mod.start_task(
            _card(executor="opencode", lane="free_lane",
                  agent_profile="ops-readonly"),
            "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-x")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], "free_lane")
        self.assertFalse(self.calls)      # no devin-dispatch spawn

    def test_opencode_start_failure_never_falls_back(self):
        """A failing OpenCode start fails the task — devin is never
        tried (this is the contract's central guarantee)."""
        self.mod.start_opencode_lane = lambda *a: (
            "", "", "opencode is not installed on this runner")
        unit, tid, err = self.mod.start_task(
            _card(executor="opencode"), "dispatch")
        self.assertEqual(unit, "")
        self.assertIn("not installed", err)
        self.assertFalse(self.calls)

    def test_explicit_devin_stays_devin_even_with_lane(self):
        """executor=devin wins over lane routing — no classify, no
        opencode detour, plain devin-dispatch argv."""
        self.mod.OPENCODE_LANES = True
        oc_calls = []
        self.mod.start_opencode_lane = lambda *a: (
            oc_calls.append(a) or ("u", "t", ""))
        cls = []
        self.mod.classify_lane = lambda card: (
            cls.append(card) or "free_lane")
        unit, tid, err = self.mod.start_task(
            _card(executor="devin", lane="free_lane",
                  agent_profile="ops-readonly"), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-fake-tid-123")
        self.assertFalse(oc_calls)   # lane+profile can't steal it
        self.assertFalse(cls)        # classifier never consulted
        self.assertTrue(self.calls)  # devin-dispatch spawn happened
        self.assertEqual(self.calls[0][0], str(SCRIPT))

    def test_manual_and_unknown_fail_closed(self):
        for ex in ("manual", "gandalf"):
            unit, tid, err = self.mod.start_task(
                _card(executor=ex), "dispatch")
            self.assertEqual(unit, "")
            self.assertIn("fail closed", err)
            self.assertFalse(self.calls)

    def test_no_executor_classifier_fallback(self):
        """No executor -> the old safe fallback: classifier decides."""
        self.mod.OPENCODE_LANES = False
        self.mod.classify_lane = lambda card: "paid_frontier"
        card = _card()
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(card["action"]["lane"], "paid_frontier")
        self.assertEqual(unit, "devin-task-fake-tid-123")


# ------------------------------------------------------------ finish

class StagedProfileDispatchTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load("runner-agent.py")
        self.ocp = self.mod.oc_profiles_module()
        self.prof = self.ocp.load_profile("ops-readonly")
        self.env = self.ocp.lane_gate.load_envelope(REPO / "evals/opencode-lane/jobs/p1-ops-readonly-idc02.yaml")
        self.env.update(id="requested-report", card="ex-card", stage="S3")
        self.card = _card(executor="opencode", agent_profile="ops-readonly", model=self.env["model"],
                          task_class="report", target_host="idc02", artifact=self.env["artifact"]["path"],
                          lane_envelope=self.env)
        self.mod.HOST = "idc02"

    def prepare(self):
        return self.mod.prepare_profile_dispatch(self.card, "actual-task", self.prof, self.env["model"], self.ocp)

    def test_unstaged_dispatch_is_held_before_any_launch(self):
        del self.card["action"]["lane_envelope"]
        self.assertEqual(self.mod.start_opencode_lane(self.card, "free_lane", "runner-new")[:2], ("", ""))

    def test_freezes_full_envelope_with_actual_job_identity(self):
        frozen = self.prepare()
        self.assertEqual(frozen["id"], "actual-task")
        self.assertEqual(frozen["card"], "ex-card")
        self.assertEqual(frozen["stage"], "S3")
        self.assertNotIn("_path", frozen)
        self.assertEqual(self.env["id"], "requested-report")
        self.assertEqual(frozen["task"], self.card["spec"])

    def test_rejects_stage_host_card_model_or_artifact_drift(self):
        for key, value in (("stage", "S4"), ("target_host", "other"), ("card", "other"),
                           ("model", "litellm/other"), ("task_class", "branch_code")):
            with self.subTest(key=key):
                old = self.env[key]
                self.env[key] = value
                with self.assertRaises(ValueError):
                    self.prepare()
                self.env[key] = old
        self.env["artifact"]["path"] = "../escape.json"
        with self.assertRaises(ValueError):
            self.prepare()

    def closeout_fixture(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.taskdir = Path(self.tmp.name) / "task"
        self.taskdir.mkdir()
        self.wt = Path(self.tmp.name) / "worktree"
        self.rd = self.wt / "evals/opencode-lane/runs/actual-task-run"
        self.rd.mkdir(parents=True)
        self.frozen = self.prepare()
        artifact = b'{"value":1}\n'
        (self.rd / "artifact.out").write_bytes(artifact)
        dest = self.wt / self.frozen["artifact"]["path"]
        dest.parent.mkdir(parents=True)
        dest.write_bytes(artifact)
        (self.rd / "events.jsonl").write_text(json.dumps({"part": {"tool": "bash", "state": {
            "status": "completed", "input": {"command": "python3 scripts/devnest/host_snapshot.py"},
            "metadata": {"exit": 0}, "output": artifact.decode()}}}) + "\n")
        (self.rd / "prompt.md").write_text(self.ocp.build_prompt(self.frozen, self.prof))
        config = self.ocp.render_config(self.frozen, self.prof)
        config.pop("_allowfile", None)
        (self.rd / "opencode.json").write_text(json.dumps(config))
        (self.rd / "manifest.json").write_text(json.dumps({"envelope": self.frozen,
            "profile": {k: v for k, v in self.prof.items() if k != "_path"}}))
        self.metric = self.ocp.lane_gate.new_metric(self.frozen, "opencode")
        self.metric.update(verifier_pass=True, artifact_landed=True)
        self.records = [self.metric]
        self.run = {"job": "actual-task", "verification_status": "complete", "exit_code": 0,
                    "admit": {"admit": True, "stage": "S3"}, "metric": self.metric, "scope_violations": []}
        (self.rd / "run.json").write_text(json.dumps(self.run))
        (self.taskdir / "profile-result.json").write_text(json.dumps({"run_dir": str(self.rd)}))
        (self.taskdir / "exit_code").write_text("0")
        self.meta = {"card": "ex-card", "worktree": str(self.wt), "lane_envelope": self.frozen,
                     "verifier_sha256": hashlib.sha256((REPO / self.frozen["verifier"]["ref"]).read_bytes()).hexdigest()}
        self.fake = types.SimpleNamespace(
            REPO=REPO, load_profile=self.ocp.load_profile, check_envelope=self.ocp.check_envelope,
            render_config=self.ocp.render_config, build_prompt=self.ocp.build_prompt,
            artifact_matches_snapshot=self.ocp.artifact_matches_snapshot,
            lane_gate=types.SimpleNamespace(lint_envelope=self.ocp.lane_gate.lint_envelope,
                STAGE_ORDER=self.ocp.lane_gate.STAGE_ORDER,
                load_stage=lambda: {}, qualification_ledger=lambda st: self.records),
            audit_events=lambda *a, **k: {}, _verify=lambda *a: {"verdict": "pass"})

    def finish(self):
        return self.mod.finish_profile_dispatch("ex-card", self.taskdir, self.meta, self.card, self.fake)

    def test_staged_closeout_copies_verified_report_and_receipt(self):
        self.closeout_fixture()
        ok, notes = self.finish()
        self.assertTrue(ok, notes)
        self.assertEqual((self.taskdir / "artifact.out").read_bytes(), (self.rd / "artifact.out").read_bytes())
        self.assertEqual(json.loads((self.taskdir / "profile-verified.json").read_text())["stage"], "S3")
        self.assertEqual(json.loads((self.taskdir / "usage.json").read_text())["executor"], "opencode:profile-run")

    def test_staged_closeout_rejects_missing_or_duplicate_stage_evidence(self):
        self.closeout_fixture()
        self.records.clear()
        self.assertFalse(self.finish()[0])
        self.records.extend([self.metric, self.metric])
        self.assertFalse(self.finish()[0])

    def test_staged_closeout_rejects_changed_artifact_prompt_or_verifier(self):
        self.closeout_fixture()
        path = self.wt / self.frozen["artifact"]["path"]
        data = path.read_bytes()
        path.write_text('{"value":2}')
        self.assertFalse(self.finish()[0])
        path.write_bytes(data)
        prompt = (self.rd / "prompt.md").read_text()
        (self.rd / "prompt.md").write_text("different task")
        self.assertFalse(self.finish()[0])
        (self.rd / "prompt.md").write_text(prompt)
        self.meta["verifier_sha256"] = "wrong"
        self.assertFalse(self.finish()[0])

    def test_staged_closeout_accepts_min_stage_floor(self):
        # OPS-3553: queue staging writes env.stage = the profile's
        # minimum declared stage; the lane executes at its current
        # stage, so admit/metric stage may sit ABOVE the envelope floor.
        self.env["stage"] = "S1"
        self.closeout_fixture()
        self.metric["stage"] = "S3"
        self.records[0]["stage"] = "S3"
        self.run["admit"]["stage"] = "S3"
        (self.rd / "run.json").write_text(json.dumps(self.run))
        ok, notes = self.finish()
        self.assertTrue(ok, notes)
        # but a stage BELOW the envelope floor still fails
        self.metric["stage"] = "S0"
        self.records[0]["stage"] = "S0"
        (self.rd / "run.json").write_text(json.dumps(self.run))
        self.assertFalse(self.finish()[0])

    def test_staged_closeout_ignores_post_dispatch_spec_edit(self):
        # KNB-3564: "task" re-derives from the live card spec — a
        # post-dispatch spec edit is content, not contract drift.
        self.closeout_fixture()
        self.card["spec"] = "spec edited after dispatch"
        ok, notes = self.finish()
        self.assertTrue(ok, notes)

    def test_staged_closeout_still_rejects_envelope_drift(self):
        # but a mutated lane_envelope field IS contract drift
        self.closeout_fixture()
        self.card["action"]["lane_envelope"]["stage"] = "S2"
        self.assertFalse(self.finish()[0])

    def test_staged_closeout_never_passes_on_exit_zero_alone(self):
        self.closeout_fixture()
        self.run["admit"]["admit"] = False
        (self.rd / "run.json").write_text(json.dumps(self.run))
        self.assertFalse(self.finish()[0])

    def test_staged_closeout_accepts_mcp_allowfile_rewritten_by_render_bundle(self):
        self.closeout_fixture()
        allowfile = {"allowed": ["mcp_health"]}
        base_rc = self.ocp.render_config

        def rc_with_allowfile(e, p):
            c = base_rc(e, p)
            c["_allowfile"] = json.loads(json.dumps(allowfile))
            c["mcp"] = {
                "servers": {
                    "mcp-debug-readonly": {
                        "type": "local",
                        "command": ["python3", "mcp-allowlist.py"],
                        "environment": {
                            "MCP_ALLOWFILE": "allowlist.ops-readonly.json"
                        },
                        "codemode": False,
                    }
                }
            }
            return c

        self.fake.render_config = rc_with_allowfile
        self.fake.agent_name = self.ocp.agent_name
        cfg = rc_with_allowfile(self.frozen, self.prof)
        cfg.pop("_allowfile")
        af_path = self.rd / f"allowlist.{self.ocp.agent_name(self.prof['id'])}.json"
        af_path.write_text(json.dumps(allowfile, indent=1))
        cfg["mcp"]["servers"]["mcp-debug-readonly"]["environment"]["MCP_ALLOWFILE"] = str(af_path)
        (self.rd / "opencode.json").write_text(json.dumps(cfg))
        ok, notes = self.finish()
        self.assertTrue(ok, notes)

        # tampered allowlist must fail closeout
        af_path.write_text(json.dumps({"allowed": ["mcp_health", "mcp_raw"]}, indent=1))
        self.assertFalse(self.finish()[0])

    def test_rejects_incomplete_or_independent_or_supervised_contract(self):
        del self.env["rollback"]
        with self.assertRaises(ValueError):
            self.prepare()
        self.env["rollback"] = {"kind": "none"}
        self.env["verifier"]["type"] = "independent_devin"
        with self.assertRaises(ValueError):
            self.prepare()
        self.env["verifier"]["type"] = "held_out_py"
        self.env["unattended"] = False
        with self.assertRaises(ValueError):
            self.prepare()


class SelfStaleGateTest(unittest.TestCase):
    """claimable() version gate (card opencode-lane-s3-dispatch-hardening):
    a deployed snapshot byte-different from the repo reference declines
    every claim — a stale agent's gates may be missing fixes."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.home = Path(self.td.name) / "home"
        self.mod = _load("runner-agent.py")
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("DISPATCH", "LABELS", "HOST", "_SELF_STALE",
                        "__file__")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("push_capable", "shutil_which", "_self_ref",
                           "task_runtime")}
        self._home_old = os.environ.get("HOME")
        self.addCleanup(self._restore_home)
        m.DISPATCH = str(SCRIPT)
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m._SELF_STALE = None
        # host-runtime probe stays out — claimable() branches on it
        m.task_runtime = lambda: "systemd"

    def _restore_home(self):
        if self._home_old is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home_old

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def _deploy(self, snap_bytes: bytes, ref_bytes: bytes):
        snap = self.home / ".local/bin/runner-agent"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_bytes(snap_bytes)
        ref = self.home / "chaba/scripts/board/runner-agent.py"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_bytes(ref_bytes)
        os.environ["HOME"] = str(self.home)
        self.mod.__file__ = str(snap)
        self.mod._self_ref = lambda: ref
        self.mod._SELF_STALE = None

    def test_drifted_snapshot_declines_every_claim_with_reason(self):
        self._deploy(b"old-binary", b"new-binary")
        typ, reason = self.mod._claimable(_card())
        self.assertEqual(typ, "")
        self.assertIn("drifted", reason)
        self.assertIn("runner-agent", reason)

    def test_matching_snapshot_claims_normally(self):
        self._deploy(b"same-bytes", b"same-bytes")
        self.assertEqual(self.mod.claimable(_card()), "dispatch")

    def test_in_place_checkout_run_is_never_stale(self):
        # __file__ outside ~/.local/bin (repo checkout, worktree, test
        # import) is a dev run — the gate only watches the snapshot.
        ref = self.home / "chaba/scripts/board/runner-agent.py"
        ref.parent.mkdir(parents=True, exist_ok=True)
        ref.write_bytes(b"different-content")
        self.mod._self_ref = lambda: ref
        self.mod._SELF_STALE = None
        self.assertEqual(self.mod.self_stale_reason(), "")
        self.assertEqual(self.mod.claimable(_card()), "dispatch")

    def test_canonical_master_match_ignores_stale_checkout(self):
        # OPS-3875: installed==origin/master while the exec checkout's
        # HEAD lags — drift must compare the canonical blob, not the
        # working-tree file, or every claim defers on a false positive.
        self._deploy(b"master-bytes", b"stale-checkout-bytes")

        class _R:
            returncode = 0
            stdout = b"master-bytes"

        with mock.patch("subprocess.run", return_value=_R()):
            self.assertEqual(self.mod.self_stale_reason(), "")
        self.assertEqual(self.mod.claimable(_card()), "dispatch")

    def test_canonical_master_drift_still_declines(self):
        self._deploy(b"old-bytes", b"stale-checkout-bytes")

        class _R:
            returncode = 0
            stdout = b"newer-master-bytes"

        with mock.patch("subprocess.run", return_value=_R()):
            typ, reason = self.mod._claimable(_card())
        self.assertEqual(typ, "")
        self.assertIn("drifted", reason)

    def test_git_failure_falls_back_to_working_tree(self):
        # no git answer -> the old working-tree comparison still gates
        self._deploy(b"same-bytes", b"other-bytes")

        class _R:
            returncode = 128
            stdout = b""

        with mock.patch("subprocess.run", return_value=_R()):
            typ, reason = self.mod._claimable(_card())
        self.assertEqual(typ, "")
        self.assertIn("drifted", reason)

    def test_missing_reference_does_not_gate(self):
        snap = self.home / ".local/bin/runner-agent"
        snap.parent.mkdir(parents=True, exist_ok=True)
        snap.write_bytes(b"only-copy")
        os.environ["HOME"] = str(self.home)
        self.mod.__file__ = str(snap)
        self.mod._self_ref = lambda: None
        self.mod._SELF_STALE = None
        self.assertEqual(self.mod.claimable(_card()), "dispatch")


class StagedDispatchShellTest(unittest.TestCase):
    """launch_profile_dispatch's transient devin-task-* unit must carry
    OPENCODE_LANES itself — it does not inherit runner-agent.service's
    drop-in env (idc02 env_gate failure, 2026-11-14)."""

    def test_unit_shell_exports_opencode_lanes(self):
        m = _load("runner-agent.py")
        with tempfile.TemporaryDirectory() as td:
            taskdir = Path(td) / "task"
            taskdir.mkdir()
            (taskdir / "meta.json").write_text(json.dumps({"card": "c"}))
            wt = Path(td) / "wt"
            (wt / "v").mkdir(parents=True)
            (wt / "v/verify.py").write_text("def verify(x): return {}")
            env = {"id": "job", "timeout_s": 60,
                   "verifier": {"ref": "v/verify.py"}}
            argv = []
            with mock.patch.object(m, "opencode_bin",
                                   return_value="/usr/bin/opencode"), \
                    mock.patch.object(m, "sh",
                                      return_value=_proc(0)) as sh:
                unit, tid, err = m.launch_profile_dispatch(
                    _card(), env, taskdir, wt, "tid-1")
            self.assertEqual(err, "")
            shell = sh.call_args.args[0][-1]
            self.assertIn("export OPENCODE_LANES=1", shell)
            self.assertIn("litellm-devnest.env", shell)
            self.assertIn(
                "${LITELLM_KEY_DEVNEST:-${LITELLM_KEY_ADA:-${LITELLM_KEY_CHABA:-${LITELLM_KEY:-}}}}",
                shell,
            )

    def test_opencode_key_shell_defaults_strict_and_rejects_unknown(self):
        m = _load("runner-agent.py")
        prefix, err = m._opencode_key_shell("")
        self.assertEqual(err, "")
        self.assertIn("litellm-chaba.env", prefix)
        self.assertIn("litellm-keys.env", prefix)
        self.assertIn("litellm-devnest.env", prefix)
        self.assertIn("litellm-paid.env", prefix)
        self.assertIn(
            "export LITELLM_KEY=${LITELLM_KEY_DEVNEST:-${LITELLM_KEY_ADA:-${LITELLM_KEY_CHABA:-${LITELLM_KEY:-}}}}",
            prefix,
        )
        prefix_paid, err_paid = m._opencode_key_shell("", paid=True)
        self.assertEqual(err_paid, "")
        self.assertIn("litellm-paid.env", prefix_paid)
        self.assertIn("export LITELLM_KEY=${LITELLM_KEY_PAID:-};", prefix_paid)
        self.assertNotIn("LITELLM_KEY_DEVNEST", prefix_paid)
        self.assertNotIn("LITELLM_KEY_ADA", prefix_paid)
        prefix_paid_exp, err_paid_exp = m._opencode_key_shell("paid")
        self.assertEqual(err_paid_exp, "")
        self.assertIn("export LITELLM_KEY=${LITELLM_KEY_PAID:-};",
                      prefix_paid_exp)
        prefix_ada, err_ada = m._opencode_key_shell("ada")
        self.assertEqual(err_ada, "")
        self.assertIn("export LITELLM_KEY=${LITELLM_KEY_ADA:-};", prefix_ada)
        prefix_bad, err_bad = m._opencode_key_shell("bogus")
        self.assertEqual(prefix_bad, "")
        self.assertIn("unknown profile credential alias", err_bad)

    def test_unit_shell_paid_frontier_routes_dedicated_key(self):
        m = _load("runner-agent.py")
        with tempfile.TemporaryDirectory() as td:
            taskdir = Path(td) / "task"
            taskdir.mkdir()
            (taskdir / "meta.json").write_text(json.dumps({"card": "c"}))
            wt = Path(td) / "wt"
            (wt / "v").mkdir(parents=True)
            (wt / "v/verify.py").write_text("def verify(x): return {}")
            env = {"id": "job", "timeout_s": 60,
                   "model": "litellm/or-claude-fable-5.1",
                   "verifier": {"ref": "v/verify.py"}}
            with mock.patch.object(m, "opencode_bin",
                                   return_value="/usr/bin/opencode"), \
                    mock.patch.object(m, "sh",
                                      return_value=_proc(0)) as sh:
                _, _, err = m.launch_profile_dispatch(
                    _card(lane="paid_frontier"), env, taskdir, wt, "tid-paid")
            self.assertEqual(err, "")
            shell = sh.call_args.args[0][-1]
            self.assertIn("litellm-paid.env", shell)
            self.assertIn("export LITELLM_KEY=${LITELLM_KEY_PAID:-};", shell)
            self.assertNotIn("LITELLM_KEY_DEVNEST", shell)

    def test_unit_shell_explicit_alias_and_invalid_alias(self):
        m = _load("runner-agent.py")
        with tempfile.TemporaryDirectory() as td:
            taskdir = Path(td) / "task"
            taskdir.mkdir()
            (taskdir / "meta.json").write_text(json.dumps({"card": "c"}))
            wt = Path(td) / "wt"
            (wt / "v").mkdir(parents=True)
            (wt / "v/verify.py").write_text("def verify(x): return {}")
            env = {"id": "job", "timeout_s": 60,
                   "verifier": {"ref": "v/verify.py"}}
            with mock.patch.object(m, "opencode_bin",
                                   return_value="/usr/bin/opencode"), \
                    mock.patch.object(m, "sh",
                                      return_value=_proc(0)) as sh:
                _, _, err = m.launch_profile_dispatch(
                    _card(llm_key_alias="ada"), env, taskdir, wt, "tid-2")
            self.assertEqual(err, "")
            self.assertIn("export LITELLM_KEY=${LITELLM_KEY_ADA:-};",
                          sh.call_args.args[0][-1])
            with mock.patch.object(m, "opencode_bin",
                                   return_value="/usr/bin/opencode"):
                _, _, err_bad = m.launch_profile_dispatch(
                    _card(llm_key_alias="bogus"), env, taskdir, wt, "tid-3")
            self.assertIn("unknown profile credential alias", err_bad)


class StagedProfileAdmissionTest(unittest.TestCase):
    """S3 admit-set: the read-only/report profiles cleared for
    unattended staged dispatch (OPS-1255 set + OPS-3530 additions:
    doc-draft, info-find, mddb-sequence, gs-capture-eval). Profiles
    outside the set — disabled, supervised, shadow_replay, S4/S5 —
    stay rejected."""

    def _try(self, profile_id, env_file, task_class):
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile(profile_id)
        env = ocp.lane_gate.load_envelope(REPO / "evals/opencode-lane/jobs" / env_file)
        env.update(id="job", card="ex-card", stage="S3", profile=profile_id)
        card = _card(executor="opencode", agent_profile=profile_id, model=env["model"],
                     task_class=task_class, target_host="idc02",
                     artifact=env["artifact"]["path"], lane_envelope=env)
        return mod.prepare_profile_dispatch(card, "actual-task", prof, env["model"], ocp)

    def test_admits_the_three_approved_s3_profiles(self):
        for pid, f, tc in (("ops-readonly", "p1-ops-readonly-idc02.yaml", "report"),
                           ("ssot-research", "p1-ssot-research-idc02.yaml", "read_only"),
                           ("storage-dryrun", "p1-storage-dryrun-idc02.yaml", "read_only")):
            with self.subTest(profile=pid):
                self.assertEqual(self._try(pid, f, tc)["profile"], pid)

    def test_non_remote_allowlist_must_stay_within_profile_ceiling(self):
        """OPS-3530 ph.3: for non-remote profiles mcp_ok is 'every
        allowlisted tool is in the profile's mcp.allowed' (was ==[]).
        A subset of the ceiling passes; a lane-legal tool outside the
        profile's own allowed set fails — the envelope may narrow the
        profile, never widen it."""
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-readonly")
        env = ocp.lane_gate.load_envelope(
            REPO / "evals/opencode-lane/jobs/p1-ops-readonly-idc02.yaml")
        env.update(id="job", card="ex-card", stage="S3",
                   profile="ops-readonly")
        card = _card(executor="opencode", agent_profile="ops-readonly",
                     model=env["model"], task_class="report",
                     target_host="idc02",
                     artifact=env["artifact"]["path"], lane_envelope=env)
        # a non-empty subset of the profile ceiling is admitted
        env["mcp_allowlist"] = ["mcp_debug"]
        out = mod.prepare_profile_dispatch(card, "actual-task", prof,
                                           env["model"], ocp)
        self.assertEqual(out["profile"], "ops-readonly")
        # lane_gate.LANE_MCP_TOOLS member but outside THIS profile's
        # mcp.allowed — the ceiling check refuses the widening
        env["mcp_allowlist"] = ["mcp_files_list"]
        with self.assertRaises(ValueError):
            mod.prepare_profile_dispatch(card, "actual-task", prof,
                                         env["model"], ocp)
        # a non-list allowlist is not a valid narrowing either
        env["mcp_allowlist"] = "mcp_debug"
        with self.assertRaises(ValueError):
            mod.prepare_profile_dispatch(card, "actual-task", prof,
                                         env["model"], ocp)

    def test_ops3530_profiles_admitted(self):
        """OPS-3530 capacity card: mddb-sequence + gs-capture-eval
        joined S3_STAGED_PROFILES after per-profile gate verification.
        Both declare S3 so the S3-staged fixture envelope admits
        as-is; gs-capture-eval's idc02-only target_host.allowed is
        satisfied because the fixture pins target_host=idc02."""
        for pid, f, tc in (("mddb-sequence", "p1-mddb-sequence-idc02.yaml", "read_only"),
                           ("gs-capture-eval", "p1-gs-capture-eval-idc02.yaml", "read_only")):
            with self.subTest(profile=pid):
                self.assertEqual(self._try(pid, f, tc)["profile"], pid)

    def test_ops_bounded_run_admitted(self):
        """OPS-3770: ops-bounded-run joined S3_STAGED_PROFILES — the
        script-runner profile (host_snapshot/video_queue_status/
        mddb_probe allowlist) clears prepare_profile_dispatch with its
        p1 canary envelope."""
        self.assertEqual(
            self._try("ops-bounded-run", "p1-ops-bounded-run-idc02.yaml",
                      "report")["profile"], "ops-bounded-run")

    def test_info_find_admitted_at_declared_s1_floor(self):
        """info-find declares stages:[S1] only — queue staging writes
        the S1 floor and lane_gate.admit treats it as a minimum, so a
        lane at S3 serves it. prepare_profile_dispatch must accept the
        S1 envelope (an S3 stage would fail check_envelope's
        profile_wrong_stage — the queue never writes one)."""
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("info-find")
        env = ocp.lane_gate.load_envelope(
            REPO / "evals/opencode-lane/jobs/p1-info-find-idc02.yaml")
        env.update(id="job", card="ex-card", stage="S1",
                   profile="info-find")
        card = _card(executor="opencode", agent_profile="info-find",
                     model=env["model"], task_class="read_only",
                     target_host="idc02",
                     artifact=env["artifact"]["path"], lane_envelope=env)
        out = mod.prepare_profile_dispatch(card, "actual-task", prof,
                                           env["model"], ocp)
        self.assertEqual(out["profile"], "info-find")

    def test_rejects_profiles_outside_the_approved_set(self):
        # branch-code stays disabled below S5 — the defined-but-disabled
        # fixture envelope is refused by every admission path.
        with self.assertRaises(ValueError):
            self._try("branch-code", "p5-branch-code-disabled.yaml",
                      "branch_code")

    def test_paid_frontier_admits_declared_s1_canary(self):
        """OPS-2555 S1 canary: paid-frontier-report declares
        stages:[S1,S2,S3], so an author-staged S1 envelope (the
        supervised first-spend run while the lane re-climbs from the
        OPS-2102 demotion) passes prepare_profile_dispatch. The
        lane_gate admit() wrong_stage check still pins estage to the
        lane's CURRENT stage at claim — this only widens which
        declared stages the profile may carry."""
        import dispatch_repos as dr
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("paid-frontier-report")
        card = _card(executor="opencode", agent_profile="paid-frontier-report",
                     lane="paid_frontier", paid_approved=True,
                     model="litellm/or-claude-fable-5.1",
                     target_host="idc02")
        plan = dr.lane_envelope_plan(card, "paid_frontier", REPO)
        self.assertIsNotNone(plan, "paid envelope must stage")
        env = dict(plan["envelope"])
        env["stage"] = "S1"  # author-staged canary: lane is at S1
        card["action"].update(plan["action"])
        card["action"]["lane_envelope"] = env
        # _paid_spend_today() reads the LIVE lane metrics ledger
        # (~/.local/state/opencode-lane) — a host that already spent the
        # daily cap today would flake this admission check
        with mock.patch.object(mod, "_paid_spend_today",
                               return_value=0.0):
            out = mod.prepare_profile_dispatch(
                card, "actual-task", prof, env["model"], ocp)
        self.assertEqual(out["profile"], "paid-frontier-report")
        self.assertEqual(out["stage"], "S1")

    def test_paid_cap_gates_start_but_not_closeout(self):
        """OPS-2558 canary bug: a run that crosses the daily cap
        mid-flight must still close out — the cap gates NEW spend,
        not verification of sunk spend. prepare_profile_dispatch
        refuses over-cap at start (closeout=False) but admits the
        same card with closeout=True."""
        import dispatch_repos as dr
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("paid-frontier-report")
        card = _card(executor="opencode", agent_profile="paid-frontier-report",
                     lane="paid_frontier", paid_approved=True,
                     model="litellm/or-claude-fable-5.1",
                     target_host="idc02")
        plan = dr.lane_envelope_plan(card, "paid_frontier", REPO)
        env = dict(plan["envelope"])
        card["action"].update(plan["action"])
        card["action"]["lane_envelope"] = env
        with mock.patch.object(mod, "_paid_spend_today",
                               return_value=mod.PAID_FRONTIER_DAILY_CAP_USD
                               + 1.0):
            with self.assertRaises(ValueError):
                mod.prepare_profile_dispatch(card, "actual-task", prof,
                                             env["model"], ocp)
            out = mod.prepare_profile_dispatch(card, "actual-task", prof,
                                               env["model"], ocp,
                                               closeout=True)
        self.assertEqual(out["profile"], "paid-frontier-report")

    def test_undeclared_stage_still_rejected(self):
        """The stage check is profile-declared, not a free pass: an
        admitted profile carrying a stage it never declared (S5 —
        branch-code territory) stays refused at prepare."""
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-readonly")
        env = ocp.lane_gate.load_envelope(
            REPO / "evals/opencode-lane/jobs/p1-ops-readonly-idc02.yaml")
        env.update(id="job", card="ex-card", stage="S5",
                   profile="ops-readonly")
        card = _card(executor="opencode", agent_profile="ops-readonly",
                     model=env["model"], task_class="report",
                     target_host="idc02",
                     artifact=env["artifact"]["path"], lane_envelope=env)
        with self.assertRaises(ValueError):
            mod.prepare_profile_dispatch(card, "actual-task", prof,
                                         env["model"], ocp)


class RemoteReadAdmissionTest(unittest.TestCase):
    """OPS-1025: ops-remote-read is admitted only with a declared
    matching remote subject_host and an mcp_debug-bearing allowlist —
    the local read-only profiles keep their stricter bounds."""

    VERIFY_REF = ("evals/opencode-lane/profiles/ops-remote-read/"
                  "fixture/verify.py")
    SCHEMA = ("evals/opencode-lane/profiles/ops-remote-read/fixture/"
              "task.yaml #contract.required_fields")

    def _env(self, **kw):
        env = {
            "id": "job", "card": "ex-card", "task_class": "read_only",
            "stage": "S3", "target_host": "idc02",
            "executor": "opencode", "profile": "ops-remote-read",
            "model": "litellm/gemini-3.5-flash-lite",
            "provider": "litellm", "unattended": True,
            "subject_host": "idc03",
            "mcp_allowlist": ["mcp_debug", "mcp_health"],
            "allowed_paths": ["evals/opencode-lane/out/"],
            "artifact": {
                "path": "evals/opencode-lane/out/ops-remote-read-t.json",
                "schema": self.SCHEMA},
            "verifier": {"type": "held_out_py", "ref": self.VERIFY_REF},
            "escalation": {"on_fail": "manual", "max_retries": 0},
            "rollback": {"kind": "none"},
            "heartbeat": {"required": True},
        }
        env.update(kw)
        return env

    def _try(self, env=None, card_updates=None):
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-remote-read")
        env = env if env is not None else self._env()
        a = {"executor": "opencode", "agent_profile": "ops-remote-read",
             "model": env["model"], "task_class": env["task_class"],
             "target_host": "idc02", "subject_host": "idc03",
             "artifact": env["artifact"]["path"],
             "lane_envelope": env}
        a.update(card_updates or {})
        card = {"id": "ex-card", "title": "t", "spec": "s", "action": a}
        return mod.prepare_profile_dispatch(
            card, "actual-task", prof, env["model"], ocp)

    def test_remote_read_admitted_with_remote_subject(self):
        frozen = self._try()
        self.assertEqual(frozen["profile"], "ops-remote-read")
        self.assertEqual(frozen["id"], "actual-task")
        self.assertEqual(frozen["subject_host"], "idc03")

    def test_rejects_empty_or_debugless_allowlist(self):
        for allow in ([], ["mcp_health"], "mcp_debug"):
            with self.subTest(allow=allow):
                with self.assertRaises(ValueError):
                    self._try(env=self._env(mcp_allowlist=allow))

    def test_rejects_missing_or_mismatched_subject(self):
        with self.assertRaises(ValueError):
            self._try(env=self._env(subject_host=""))
        with self.assertRaises(ValueError):
            self._try(card_updates={"subject_host": "idc02"})
        with self.assertRaises(ValueError):
            self._try(card_updates={"subject_host": ""})

    def test_local_profiles_still_reject_remote_subject(self):
        mod = _load("runner-agent.py")
        mod.HOST = "idc02"
        ocp = mod.oc_profiles_module()
        prof = ocp.load_profile("ops-readonly")
        env = ocp.lane_gate.load_envelope(
            REPO / "evals/opencode-lane/jobs/p1-ops-readonly-idc02.yaml")
        env.update(id="job", card="ex-card", stage="S3",
                   profile="ops-readonly", subject_host="idc03")
        card = _card(executor="opencode", agent_profile="ops-readonly",
                     model=env["model"], task_class="report",
                     target_host="idc02", subject_host="idc03",
                     artifact=env["artifact"]["path"], lane_envelope=env)
        with self.assertRaises(ValueError):
            mod.prepare_profile_dispatch(
                card, "actual-task", prof, env["model"], ocp)


class FinishOpenCodeLaneTest(unittest.TestCase):
    """finish_opencode_lane: declared artifact must land + verifier pass
    before the merge gate runs; contract failures hold the merge."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self._home_old = os.environ.get("HOME")
        os.environ["HOME"] = self.td.name
        self.addCleanup(self._restore_home)
        self._ocp = m.oc_profiles_module
        self.tid = "20260101-000000-t"
        self.taskdir = (Path(self.td.name) / ".local/share/devin-dispatch"
                        "/tasks" / self.tid)
        self.taskdir.mkdir(parents=True)
        self.wt = Path(self.td.name) / "wt"
        self.wt.mkdir()
        self.vdir = Path(self.td.name) / "verifiers"
        self.vdir.mkdir()

    def _restore_home(self):
        if self._home_old is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home_old

    def tearDown(self):
        self.mod.oc_profiles_module = self._ocp

    def _meta(self, executor="opencode:ops-readonly"):
        (self.taskdir / "meta.json").write_text(json.dumps({
            "executor": executor, "profile": "ops-readonly",
            "model": "litellm/gemini-3.5-flash-lite",
            "provider": "litellm", "worktree": str(self.wt),
            "repo_root": str(self.td.name)}))

    def _events(self, text):
        ev = {"part": {"type": "text", "text": text}}
        (self.taskdir / "events.jsonl").write_text(
            json.dumps(ev) + "\n")
        (self.taskdir / "exit_code").write_text("0\n")

    def _fake_ocp(self, prof=None):
        prof = prof or {"id": "ops-readonly",
                        "artifact": {"mode": "message", "format": "json",
                                     "dirs": ["evals/out/"]},
                        "verifier": {"ref": "verifiers/v.py"},
                        "mcp": {"allowed": []}}
        return types.SimpleNamespace(
            load_profile=lambda pid: prof,
            audit_events=lambda *a, **k: {
                "tokens": {"input": 10, "output": 5, "cache_read": 0,
                           "cache_write": 0},
                "tool_calls": ["read"], "denials": [],
                "mutating_commands": [], "verifier_peeks": [],
                "write_attempts": []},
            final_text=lambda p: json.loads(
                Path(p).read_text().splitlines()[-1])["part"]["text"],
            extract_artifact=lambda text, fmt: text if text else None,
            agent_name=lambda pid: f"task-{pid}",
            lane_gate=None)

    def _card_artifact(self, path="evals/out/report.json"):
        return _card(executor="opencode", artifact=path)

    def test_not_opencode_task_is_noop(self):
        self._meta(executor="devin")
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid}, self._card_artifact())
        self.assertTrue(may)
        self.assertEqual(notes, [])

    def test_artifact_lands_and_verifier_passes(self):
        self._meta()
        self._events('{"host": "h1"}')
        (self.vdir / "v.py").write_text(
            "def verify(rd): return {'verdict': 'pass', 'checks': {}}\n")
        self.mod.oc_profiles_module = lambda: self._fake_ocp()
        card = self._card_artifact()
        may, notes = self.mod.finish_opencode_lane(
            card["id"], {"tid": self.tid}, card)
        self.assertTrue(may)
        self.assertIn("artifact landed", " ".join(notes))
        # durable proof: worktree file + taskdir artifact.out + verdict
        self.assertTrue((self.wt / "evals/out/report.json").is_file())
        self.assertTrue((self.taskdir / "artifact.out").is_file())
        self.assertTrue((self.taskdir / "verdict.json").is_file())
        usage = json.loads((self.taskdir / "usage.json").read_text())
        self.assertEqual(usage["verdict"], "pass")
        self.assertTrue(usage["artifact_landed"])
        self.assertEqual(usage["exit_code"], 0)

    def test_missing_artifact_holds_merge(self):
        self._meta()
        self._events("")  # agent emitted nothing
        self.mod.oc_profiles_module = lambda: self._fake_ocp()
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid}, self._card_artifact())
        self.assertFalse(may)
        self.assertIn("merge held", " ".join(notes))
        usage = json.loads((self.taskdir / "usage.json").read_text())
        self.assertEqual(usage["verdict"], "fail")
        self.assertFalse(usage["artifact_landed"])

    def test_verifier_fail_holds_merge(self):
        self._meta()
        self._events('{"host": "h1"}')
        (self.vdir / "v.py").write_text(
            "def verify(rd): return {'verdict': 'fail', "
            "'checks': {'facts match': False}}\n")
        self.mod.oc_profiles_module = lambda: self._fake_ocp()
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid}, self._card_artifact())
        self.assertFalse(may)
        self.assertIn("opencode verifier: fail", " ".join(notes))
        # the artifact still landed for inspection — the merge is held
        self.assertTrue((self.wt / "evals/out/report.json").is_file())

    def test_artifact_outside_profile_dirs_holds_merge(self):
        self._meta()
        self._events('{"x": 1}')
        self.mod.oc_profiles_module = lambda: self._fake_ocp()
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid},
            self._card_artifact(path="src/evil.py"))
        self.assertFalse(may)
        self.assertIn("outside profile dirs", " ".join(notes))

    def test_denials_fail_the_closeout(self):
        """A verifier pass with denied tool calls is still a contract
        violation — the merge holds."""
        self._meta()
        self._events('{"x": 1}')
        (self.vdir / "v.py").write_text(
            "def verify(rd): return {'verdict': 'pass', 'checks': {}}\n")
        fake = self._fake_ocp()
        a = fake.audit_events("x")
        a["denials"] = ["write:/etc/passwd"]
        fake = types.SimpleNamespace(**{**fake.__dict__,
                                        "audit_events": lambda *x: a})
        self.mod.oc_profiles_module = lambda: fake
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid}, self._card_artifact())
        self.assertFalse(may)

    def test_no_declared_artifact_still_enriches_usage(self):
        self._meta()
        self._events('{"x": 1}')
        self.mod.oc_profiles_module = lambda: self._fake_ocp()
        may, notes = self.mod.finish_opencode_lane(
            "c1", {"tid": self.tid}, _card(executor="opencode"))
        self.assertTrue(may)
        self.assertIn("no action.artifact", " ".join(notes))
        usage = json.loads((self.taskdir / "usage.json").read_text())
        self.assertEqual(usage["tool_calls"], 1)


# -------------------------------------------------------------- board

class BoardApiContractTest(unittest.TestCase):
    """board-api preserves + validates the executor fields."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.mod.CARD_DIR = Path(self.td.name)

    def rejects(self, body, frag):
        try:
            self.mod.do_create(body, "devin")
        except ValueError as e:
            self.assertIn(frag, str(e))
            return
        raise AssertionError(f"expected ValueError containing {frag!r}")

    def test_create_preserves_executor_fields(self):
        res = self.mod.do_create(
            {"id": "c-oc", "title": "t",
             "action": {"type": "dispatch", "executor": "opencode",
                        "agent_profile": "ops-readonly",
                        "model": "litellm/gemini-3.5-flash-lite",
                        "target_host": "idc02",
                        "lane_envelope": {"executor": "opencode",
                                          "profile": "ops-readonly",
                                          "target_host": "idc02"}},
             "queue": True}, "devin")
        import yaml
        saved = yaml.safe_load((Path(self.td.name) / "c-oc.yml")
                               .read_text())
        a = saved["action"]
        self.assertEqual(a["executor"], "opencode")
        self.assertEqual(a["agent_profile"], "ops-readonly")
        self.assertEqual(a["target_host"], "idc02")
        self.assertEqual(a["model"], "litellm/gemini-3.5-flash-lite")

    def test_create_stamps_ansible_triage_placeholder(self):
        """OPS-3150 follow-up: an infra-citing card created without an
        ansible: disposition gets the explicit 'triage on first touch'
        placeholder at the door — the field is never absent and the
        untriaged state is data, not silent A2 debt. Non-infra cards
        stay clean."""
        self.mod.do_create(
            {"id": "c-infra", "title": "t",
             "spec": "restart the idc03 mddb follower"}, "devin")
        saved = self.mod.load(Path(self.td.name) / "c-infra.yml")
        self.assertEqual(
            saved["ansible"],
            "na: uncategorized — triage on first touch")
        self.assertFalse(any("ansible-first" in str(c.get("text"))
                             for c in saved["comms"]))

        self.mod.do_create(
            {"id": "c-plain", "title": "t",
             "spec": "pure repo refactor, no live infra"}, "devin")
        saved2 = self.mod.load(Path(self.td.name) / "c-plain.yml")
        self.assertNotIn("ansible", saved2)

        # an explicit disposition is never overwritten
        self.mod.do_create(
            {"id": "c-explicit", "title": "t",
             "spec": "fix idc02 disk",
             "ansible": "ansible/playbooks/disk-remediate.yml"}, "devin")
        saved3 = self.mod.load(Path(self.td.name) / "c-explicit.yml")
        self.assertEqual(saved3["ansible"],
                         "ansible/playbooks/disk-remediate.yml")

    def test_create_note_truncation_is_visible(self):
        """card note-truncation-spec-gap-20261222: dispatch task text
        falls back to title+note when spec is absent — a silently cut
        note is a silently cut spec (ops-mddb-cms-vector-search-
        latency-recall-20261222 lost its done-conditions mid-word and
        auto-carded a phantom spec-gap). Over-cap notes get a '...'
        marker plus a comms warning instead of a silent cut."""
        self.mod.do_create(
            {"id": "c-note-long", "title": "t", "note": "x" * 600},
            "devin")
        saved = self.mod.load(Path(self.td.name) / "c-note-long.yml")
        self.assertEqual(len(saved["note"]), 500)
        self.assertTrue(saved["note"].endswith("..."))
        warns = [c for c in saved["comms"]
                 if "note truncated" in str(c.get("text"))]
        self.assertEqual(len(warns), 1)
        self.assertIn("100 dropped", warns[0]["text"])

        self.mod.do_create(
            {"id": "c-note-ok", "title": "t", "note": "short"}, "devin")
        saved2 = self.mod.load(Path(self.td.name) / "c-note-ok.yml")
        self.assertEqual(saved2["note"], "short")
        self.assertFalse(any("note truncated" in str(c.get("text"))
                             for c in saved2["comms"]))

    def test_create_preserves_typed_lane_envelope(self):
        runner = _load("runner-agent.py")
        ocp = runner.oc_profiles_module()
        env = ocp.lane_gate.load_envelope(REPO / "evals/opencode-lane/jobs/p1-ops-readonly-idc02.yaml")
        env.pop("_path", None)
        env.update(id="requested-report", card="staged", stage="S3")
        action = {"type": "dispatch", "executor": "opencode", "task_class": "report",
                  "target_host": "idc02", "agent_profile": "ops-readonly", "model": env["model"],
                  "artifact": env["artifact"]["path"], "lane_envelope": env}
        self.mod.do_create({"id": "staged", "title": "health report", "action": action}, "devin")
        saved = self.mod.load(Path(self.td.name) / "staged.yml")
        self.assertEqual(saved["action"]["task_class"], "report")
        self.assertEqual(saved["action"]["lane_envelope"], env)
        runner.HOST = "idc02"
        admitted = runner.prepare_profile_dispatch(saved, "actual-job", ocp.load_profile("ops-readonly"), env["model"], ocp)
        self.assertEqual(admitted["stage"], "S3")
        self.rejects({"id": "bad-envelope", "title": "t", "action": {"type": "dispatch", "lane_envelope": "S3"}},
                     "action.lane_envelope must be an object")

    def test_opencode_task_class_requires_matching_readonly_envelope(self):
        # KNB-3541: a missing envelope is rejected by the envelope-presence
        # gate before the older task-class pairing validation runs.
        self.rejects({"id": "bad-class-missing", "title": "t", "action": {
            "type": "dispatch", "executor": "opencode",
            "task_class": "report"}},
            "requires action.lane_envelope")
        for tc, env in (("report", {"task_class": "read_only"}),
                        ("branch_code", {"task_class": "branch_code"}),
                        ("diagnosis", {"task_class": "diagnosis"})):
            self.rejects({"id": "bad-class", "title": "t", "action": {
                "type": "dispatch", "executor": "opencode", "task_class": tc,
                "lane_envelope": env}},
                "executor=opencode requires a read_only/report")

    def test_remote_diagnosis_requires_ops_remote_read_s3_contract(self):
        env = {
            "task_class": "diagnosis",
            "profile": "ops-remote-read",
            "stage": "S3",
            "target_host": "idc02",
            "subject_host": "idc03",
            "unattended": True,
            "mcp_allowlist": ["mcp_debug", "mcp_health"],
        }
        action = {
            "type": "dispatch",
            "executor": "opencode",
            "task_class": "diagnosis",
            "agent_profile": "ops-remote-read",
            "target_host": "idc02",
            "subject_host": "idc03",
            "lane_envelope": env,
        }
        self.mod.do_create(
            {"id": "remote-diagnosis", "title": "remote diagnosis",
             "action": action}, "devin")
        saved = self.mod.load(
            Path(self.td.name) / "remote-diagnosis.yml")
        self.assertEqual(saved["action"]["task_class"], "diagnosis")

        for updates in (
                {"agent_profile": "ops-readonly"},
                {"target_host": "idc03"},
                {"subject_host": ""},
                {"lane_envelope": {**env, "stage": "S2"}},
                {"lane_envelope": {**env, "mcp_allowlist": ["mcp_health"]}},
                {"lane_envelope": {**env, "subject_host": "idc02"}}):
            with self.subTest(updates=updates):
                invalid = dict(action)
                invalid.update(updates)
                self.rejects(
                    {"id": "remote-diagnosis-invalid", "title": "t",
                     "action": invalid},
                    "executor=opencode requires a read_only/report")

    def test_create_validates_executor(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "gandalf"}},
                     "action.executor must be one of")

    def test_create_validates_profile_and_host(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "opencode",
                                 "agent_profile": "Bad_Prof!"}},
                     "action.agent_profile")
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "target_host": "bad host;rm"}},
                     "action.target_host")

    def test_create_model_accepts_provider_ids(self):
        self.mod.do_create(
            {"id": "c-mod", "title": "t",
             "action": {"type": "dispatch",
                        "model": "litellm/or-claude-fable-5.1"}}, "devin")
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "model": "x; rm -rf /"}},
                     "action.model")

    def test_create_preserves_deploy_block(self):
        # OPS-1116: /card used to drop deploy: silently — the first live
        # gate rehearsal had to hand-edit card YAML.
        self.mod.do_create(
            {"id": "c-dep", "title": "t",
             "deploy": {"target": "ada-voice-prod",
                        "note": "deploy after merge"}}, "devin")
        import yaml
        saved = yaml.safe_load((Path(self.td.name) / "c-dep.yml")
                               .read_text())
        self.assertEqual(saved["deploy"]["target"], "ada-voice-prod")
        self.assertEqual(saved["deploy"]["note"], "deploy after merge")

    def test_create_validates_deploy_block(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "deploy": "ada-voice-prod"},
                     "deploy must be an object")
        self.rejects({"id": "c-bad", "title": "t",
                      "deploy": {"target": "Bad Target!"}},
                     "deploy.target")
        self.rejects({"id": "c-bad", "title": "t",
                      "deploy": {}},
                     "deploy.target")

    def test_create_preserves_verify_contract(self):
        # card doc-draft-verifier-semantic-gap: action.verify_* is the
        # held-out verifier contract — the write door must persist it
        # (it was silently dropped before, leaving sentinel checks
        # unreachable — the OPS-1014 miss).
        self.mod.do_create(
            {"id": "c-ver", "title": "t",
             "action": {"type": "dispatch",
                        "verify_contains": ["sentinel-a"],
                        "verify_sections": ["legacy-b"],
                        "verify_regex": [r"## Verified working"],
                        "verify_min_terms": {"terms": ["alpha", "beta"],
                                             "at_least": 1}}},
            "devin")
        saved = self.mod.load(Path(self.td.name) / "c-ver.yml")
        a = saved["action"]
        self.assertEqual(a["verify_contains"], ["sentinel-a"])
        self.assertEqual(a["verify_sections"], ["legacy-b"])
        self.assertEqual(a["verify_regex"], [r"## Verified working"])
        self.assertEqual(a["verify_min_terms"],
                         {"terms": ["alpha", "beta"], "at_least": 1})

    def test_create_validates_verify_contract(self):
        def body(**action_kw):
            return {"id": "c-bad", "title": "t",
                    "action": {"type": "dispatch", **action_kw}}
        self.rejects(body(verify_contains={"a": 1}),
                     "action.verify_contains")
        self.rejects(body(verify_contains=["ok", 3]),
                     "action.verify_contains")
        self.rejects(body(verify_regex=["([unclosed"]),
                     "does not compile")
        self.rejects(body(verify_min_terms=42),
                     "action.verify_min_terms")
        self.rejects(body(verify_min_terms={"at_least": 1}),
                     "verify_min_terms.terms")
        self.rejects(body(verify_min_terms={"terms": ["a"],
                                            "at_least": 5}),
                     "at_least")
        self.rejects(body(verify_min_terms={"terms": ["a"],
                                            "at_least": True}),
                     "at_least")
        # accepted shapes: bare string sentinels, bare term list
        self.mod.do_create(body(verify_contains="one-sentinel",
                                verify_min_terms=["alpha", "beta"]),
                           "devin")
        saved = self.mod.load(Path(self.td.name) / "c-bad.yml")
        self.assertEqual(saved["action"]["verify_contains"],
                         "one-sentinel")
        self.assertEqual(saved["action"]["verify_min_terms"],
                         ["alpha", "beta"])

    def test_queue_refuses_manual_executor(self):
        card = {"id": "c-em", "column": "backlog",
                "action": {"type": "dispatch", "executor": "manual"}}
        msg = self.mod.do_action(card, "queue", "tony")
        self.assertIn("executor=manual", msg)
        self.assertIn("not queued", msg)
        self.assertNotEqual(card["action"].get("status"), "queued")
        self.assertTrue(card.get("awaiting_action"))

    def test_claim_persists_executor_fields(self):
        card = {"id": "c-claim", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.mod.do_claim(card,
                          {"host": "h1", "executor": "opencode",
                           "agent_profile": "ops-readonly",
                           "target_host": "h1"})
        a = card["action"]
        self.assertEqual(a["executor"], "opencode")
        self.assertEqual(a["agent_profile"], "ops-readonly")
        self.assertEqual(a["target_host"], "h1")

    def test_claim_refuses_executor_change(self):
        card = {"id": "c-lock", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued",
                           "executor": "opencode"}}
        try:
            self.mod.do_claim(card, {"host": "h1", "executor": "devin"})
        except ValueError as e:
            self.assertIn("can't change the contract", str(e))
            return
        raise AssertionError("expected ValueError")

    def test_claim_rejects_bad_executor(self):
        card = {"id": "c-bex", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        try:
            self.mod.do_claim(card, {"host": "h1", "executor": "gandalf"})
        except ValueError as e:
            self.assertIn("invalid action executor", str(e))
            return
        raise AssertionError("expected ValueError")


# ------------------------------------------------------- kanban-dispatch

class KanbanDispatchContractTest(unittest.TestCase):
    """kanban-dispatch's only executor is devin — declared non-devin
    executors are skipped with a reason, never silently run."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("kanban-dispatch.py")
        # runner-agent's import leaks BOARD_API=<live idc03> into
        # os.environ — the module's /devin-lane status POST would hit
        # the real fleet semaphore and a live hold exits main() early.
        cls.mod.DEVIN_LANE_ON = False

    def _run(self, *cards):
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
                _write_card(Path(td), cid,
                            **{"column": "backlog", **fields})
            saved = (m.load_policy, m.overloaded, m.active_tasks,
                     m.push_capable, m.push_capable_locked,
                     m.start_pending)
            self.started = []
            m.load_policy = lambda: {
                "kill_switch": str(Path(td) / "k"),
                "state_file": str(Path(td) / "state.json"),
            }
            m.overloaded = lambda: False
            m.active_tasks = lambda: 0
            m.push_capable = lambda repo: True
            # audit S9: the in-flock claim path reads the probe CACHE
            # via push_capable_locked (None = defer, never probe) —
            # warm it so the claim tests exercise the real gates
            m.push_capable_locked = lambda repo: True
            m.start_pending = lambda p: (self.started.append(p.stem)
                                         or "started")
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    m.main()
            finally:
                (m.load_policy, m.overloaded, m.active_tasks,
                 m.push_capable, m.push_capable_locked,
                 m.start_pending) = saved
            return buf.getvalue()

    def test_opencode_executor_skipped(self):
        out = self._run(("c-oc", {"action": {"status": "queued",
                                            "executor": "opencode"}}))
        self.assertIn("skipped — executor=opencode", out)
        self.assertEqual(self.started, [])

    def test_manual_and_unknown_skipped(self):
        out = self._run(
            ("c-man", {"action": {"status": "queued",
                                  "executor": "manual"}}),
            ("c-bog", {"action": {"status": "queued",
                                  "executor": "gandalf"}}))
        self.assertIn("executor=manual", out)
        self.assertIn("Tony's hands", out)
        self.assertIn("not a known executor", out)
        self.assertEqual(self.started, [])

    def test_manual_lane_skipped(self):
        out = self._run(("c-lane", {"action": {"status": "queued",
                                               "lane": "manual",
                                               "lane_source": "kw"}}))
        self.assertIn("lane=manual", out)
        self.assertIn("Tony's hands", out)
        self.assertEqual(self.started, [])

    def test_devin_executor_claimed(self):
        out = self._run(("c-dev", {"action": {"status": "queued",
                                             "executor": "devin"}}))
        self.assertNotIn("skipped", out)
        self.assertEqual(self.started, ["c-dev"])

    def test_target_host_mismatch_skipped(self):
        out = self._run(("c-pin", {"action": {"status": "queued",
                                             "target_host": "idc99"}}))
        self.assertIn("target_host=idc99", out)
        self.assertEqual(self.started, [])

    def test_no_executor_still_claims(self):
        out = self._run(("c-plain", {"action": {"status": "queued"}}))
        self.assertEqual(self.started, ["c-plain"])

    def test_start_pending_executor_env(self):
        """start_pending passes the contract to devin-dispatch via
        DISPATCH_* env so _meta_write can stamp meta+usage."""
        m = self.mod
        with tempfile.TemporaryDirectory() as td:
            m.CARD_DIR = Path(td)
            m.LOCK = Path(td) / "lock"
            _write_card(Path(td), "c-env",
                        action={"status": "starting", "executor": "devin",
                                "model": "swe-2-high",
                                "target_host": "idc02"})
            calls = []
            saved = (m.sh, m.DISPATCH)
            m.sh = lambda argv, **kw: (
                calls.append(kw.get("env") or {})
                or _proc(0, "tid-env-1\n"))
            try:
                # start_pending -> build_task runs the lesson primer (full
                # docs/ssot rescan + MDDB fetch); env vars under test only
                with mock.patch.dict(
                        os.environ,
                        {"KANBAN_PRIMER": "0", "KANBAN_PRIMER_GOOD": "0"}):
                    m.start_pending(Path(td) / "c-env.yml")
            finally:
                (m.sh, m.DISPATCH) = saved
            self.assertTrue(calls)
            env = calls[0]
            self.assertEqual(env["DISPATCH_EXECUTOR"], "devin")
            self.assertEqual(env["DISPATCH_CARD"], "c-env")
            self.assertEqual(env["DISPATCH_PROVIDER"], "devin")
            self.assertEqual(env["DISPATCH_TARGET_HOST"], "idc02")


# ---------------------------------------------------------- shared helpers

class DispatchReposContractTest(unittest.TestCase):
    """dispatch_repos contract helpers + closeout executor fields."""

    @classmethod
    def setUpClass(cls):
        import dispatch_repos as dr
        cls.dr = dr

    def test_helpers(self):
        dr = self.dr
        c = _card(executor="opencode", agent_profile="ops-readonly",
                  model="litellm/g-3.5", target_host="idc02")
        self.assertEqual(dr.card_executor(c), "opencode")
        self.assertEqual(dr.card_profile(c), "ops-readonly")
        self.assertEqual(dr.card_target_host(c), "idc02")
        self.assertEqual(dr.model_provider("litellm/g-3.5"), "litellm")
        self.assertEqual(dr.model_provider("swe-2-high"), "devin")
        self.assertEqual(dr.model_provider(""), "")
        b = dr.executor_blurb(c)
        for frag in ("executor=opencode", "provider=litellm",
                     "model=litellm/g-3.5", "profile=ops-readonly"):
            self.assertIn(frag, b)
        # pre-contract alias still resolves
        c2 = _card(profile="branch-code")
        self.assertEqual(dr.card_profile(c2), "branch-code")
        self.assertEqual(dr.card_executor(_card()), "")

    def test_closeout_notes_executor_line(self):
        res = {"merged": True, "merged_sha": "abc",
               "session": {"executor": "opencode:ops-readonly",
                           "provider": "litellm",
                           "model": "litellm/g-3.5",
                           "profile": "ops-readonly"}}
        notes = self.dr.close_out_notes(res)
        self.assertTrue(any("executor=opencode" in n for n in notes))
        self.assertTrue(any("provider=litellm" in n for n in notes))

    def test_regexes(self):
        dr = self.dr
        for good in ("litellm/g-3.5", "swe-2-high", "or.claude_5.1"):
            self.assertTrue(dr.MODEL_ID_RE.match(good), good)
        for bad in ("x; rm -rf /", "sp ace", "", "x" * 81):
            self.assertFalse(dr.MODEL_ID_RE.match(bad), bad)
        for good in ("ops-readonly", "branch-code"):
            self.assertTrue(dr.PROFILE_ID_RE.match(good))
        for bad in ("Bad", "x_y", "-x", "x" * 62):
            self.assertFalse(dr.PROFILE_ID_RE.match(bad), bad)
        for good in ("idc02", "tony-dell.ts.net"):
            self.assertTrue(dr.HOST_ID_RE.match(good))
        for bad in ("bad host", "-x", "x" * 64):
            self.assertFalse(dr.HOST_ID_RE.match(bad), bad)


# ------------------------------------------------------------- kk_mac lane

class KkMacExecutorContractTest(unittest.TestCase):
    """The kk_mac_local try-first executor contract
    (kk-mac-jev-adapter-integration): bounded task class required,
    serving gated on KK_MAC_LANES, and every lane decline falls back to
    the next lane under the same claim."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("KK_MAC_LANES", "DISPATCH", "LABELS", "HOST",
                        "DEVIN_LANE_ON")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("push_capable", "shutil_which",
                           "kk_mac_probe", "start_kk_mac_lane", "api",
                           "sh", "classify_lane", "dr_module",
                           "enforce_task_limits", "dt_module",
                           "task_runtime")}
        m.DISPATCH = str(SCRIPT)
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        # live-API leak guard: the /devin-lane fleet semaphore is a
        # real POST — a live rate-limit hold/cap fails start_task's
        # devin fallback before the kk_mac contract under test runs
        m.DEVIN_LANE_ON = False
        # kk_mac_probe() is a live heartbeat/MDDB probe (60s cache) —
        # default the lane ineligible; tests that need 'live elsewhere'
        # override per-test
        m.kk_mac_probe = lambda: {"eligible": False}
        # dispatch_task's lesson primer rescans docs/ssot + MDDB —
        # live/heavy state that has no bearing on the contract
        m.dt_module = lambda: None
        # host-runtime probe stays out — a launchd host takes a
        # different claimable/start branch and flakes the contract
        m.task_runtime = lambda: "systemd"
        self.comments = []
        m.api = lambda path, body=None: (
            self.comments.append((path, body)) or {})
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append(argv) or _proc(
            0, "fake-tid-9\n")

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def _kk_card(self, **kw):
        return _card(executor="kk_mac_local", task_class="summary",
                     prompt="summarize the host evidence", **kw)

    # --- claimable -------------------------------------------------

    def test_claimable_on_serving_host(self):
        self.mod.KK_MAC_LANES = True
        self.assertEqual(self.mod.claimable(self._kk_card()), "dispatch")

    def test_claimable_defers_when_lane_live_elsewhere(self):
        """A non-serving host leaves a live lane's card for a capable
        runner — with a visible defer reason, not silent starvation."""
        self.mod.KK_MAC_LANES = False
        self.mod.kk_mac_probe = lambda: {"eligible": True}
        c = self._kk_card()
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("kk_mac-capable runner", r)

    def test_claimable_fallback_when_lane_ineligible(self):
        """Lane currently ineligible -> any dispatch host may claim it;
        the card just runs the next lane."""
        self.mod.KK_MAC_LANES = False
        self.mod.kk_mac_probe = lambda: {"eligible": False}
        self.assertEqual(self.mod.claimable(self._kk_card()), "dispatch")

    def test_bad_contract_fails_closed(self):
        self.mod.KK_MAC_LANES = True
        c = _card(executor="kk_mac_local")   # no task_class
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("task_class", r)
        self.assertIn("fail closed", r)

    def test_tried_executor_consumed(self):
        """A card marked kk_mac_tried routes normally — the executor had
        its one shot."""
        self.mod.KK_MAC_LANES = False
        c = self._kk_card(kk_mac_tried=True)
        self.assertEqual(self.mod.claimable(c), "dispatch")

    # --- start_task -------------------------------------------------

    def test_start_routes_to_kk_mac_lane(self):
        self.mod.KK_MAC_LANES = True
        seen = []
        self.mod.start_kk_mac_lane = lambda card, unit: (
            seen.append(unit) or ("devin-task-kk", "kk", ""))
        unit, tid, err = self.mod.start_task(self._kk_card(), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-kk")
        self.assertFalse(self.calls)      # no devin-dispatch spawn

    def test_start_ineligible_falls_back_in_claim(self):
        """Admission decline at start -> same-claim fallback to the
        normal lane, with a board note."""
        self.mod.KK_MAC_LANES = True
        self.mod.start_kk_mac_lane = lambda card, unit: (
            self.mod.KK_MAC_FALLBACK, "", "ineligible: heartbeat_stale")
        self.mod.classify_lane = lambda card: "devin"
        unit, tid, err = self.mod.start_task(self._kk_card(), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-fake-tid-9")
        self.assertTrue(self.calls)       # devin-dispatch ran instead
        self.assertTrue(any("declined" in (b or {}).get("text", "")
                            or "next lane" in (b or {}).get("text", "")
                            for p, b in self.comments))

    def test_start_unservable_goes_next_lane(self):
        self.mod.KK_MAC_LANES = False
        self.mod.classify_lane = lambda card: "devin"
        unit, tid, err = self.mod.start_task(self._kk_card(), "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-fake-tid-9")
        self.assertTrue(self.calls)

    # --- finish ------------------------------------------------------

    def _taskdir(self, tid):
        td = (Path.home() / ".local/share/devin-dispatch/tasks" / tid)
        td.mkdir(parents=True, exist_ok=True)
        return td

    def test_finish_noop_for_other_executors(self):
        may, notes, fb = self.mod.finish_kk_mac_lane(
            "c", {"tid": "nope"}, self._kk_card())
        self.assertTrue(may)
        self.assertEqual((notes, fb), ([], ""))

    def test_finish_pass_requires_artifact_landed(self):
        with tempfile.TemporaryDirectory() as td:
            home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                tid = "kk-t1"
                taskdir = self._taskdir(tid)
                wt = Path(td) / "wt"
                (wt / "evals/kk-mac-lane/out").mkdir(parents=True)
                (taskdir / "meta.json").write_text(json.dumps({
                    "executor": "kk_mac_local", "worktree": str(wt),
                    "repo_root": td}))
                (wt / "evals/kk-mac-lane/out/c.json").write_text("{}")
                (taskdir / "verdict.json").write_text(json.dumps({
                    "verdict": "pass", "checks": {"json": True},
                    "artifact": "evals/kk-mac-lane/out/c.json"}))
                (taskdir / "kk_mac_result.json").write_text(json.dumps({
                    "usage": {"eval_count": 5}}))
                may, notes, fb = self.mod.finish_kk_mac_lane(
                    "c", {"tid": tid}, self._kk_card())
                self.assertTrue(may)
                self.assertEqual(fb, "")
                self.assertIn("artifact landed", " ".join(notes))
            finally:
                if home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = home

    def test_finish_fallback_runs_next_lane(self):
        with tempfile.TemporaryDirectory() as td:
            home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                tid = "kk-t2"
                taskdir = self._taskdir(tid)
                wt = Path(td) / "wt"
                wt.mkdir()
                (taskdir / "meta.json").write_text(json.dumps({
                    "executor": "kk_mac_local", "worktree": str(wt),
                    "repo_root": td, "branch": "dispatch/kk-t2"}))
                (taskdir / "verdict.json").write_text(json.dumps({
                    "verdict": "fallback", "checks": {},
                    "reasons": ["invalid_output:json_parses"],
                    "artifact": "evals/kk-mac-lane/out/c.json"}))
                (taskdir / "kk_mac_result.json").write_text("{}")
                may, notes, fb = self.mod.finish_kk_mac_lane(
                    "c", {"tid": tid}, self._kk_card())
                self.assertFalse(may)
                self.assertIn("invalid_output", fb)
                self.assertIn("fell back", " ".join(notes))
            finally:
                if home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = home

    def test_finish_contract_violation_holds_merge(self):
        with tempfile.TemporaryDirectory() as td:
            home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                tid = "kk-t3"
                taskdir = self._taskdir(tid)
                wt = Path(td) / "wt"
                wt.mkdir()
                (taskdir / "meta.json").write_text(json.dumps({
                    "executor": "kk_mac_local", "worktree": str(wt),
                    "repo_root": td}))
                (taskdir / "verdict.json").write_text(json.dumps({
                    "verdict": "fail",
                    "reasons": ["class_not_admitted:x"]}))
                may, notes, fb = self.mod.finish_kk_mac_lane(
                    "c", {"tid": tid}, self._kk_card())
                self.assertFalse(may)
                self.assertEqual(fb, "")
                self.assertIn("merge held", " ".join(notes))
            finally:
                if home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = home

    # --- token-usage evidence (kk-mac-usage-to-lane-savings) ----------

    def test_finish_usage_sets_result_extra_fragment(self):
        """A landed kk_mac run's Ollama usage becomes a TOKENS_RE
        fragment on the state entry — finish_pass prepends it so it
        survives board-api's result[:300] -> action.result cap."""
        savings = _load("lane-savings.py")
        with tempfile.TemporaryDirectory() as td:
            home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                tid = "kk-t4"
                taskdir = self._taskdir(tid)
                wt = Path(td) / "wt"
                (wt / "evals/kk-mac-lane/out").mkdir(parents=True)
                (wt / "evals/kk-mac-lane/out/c.json").write_text("{}")
                (taskdir / "meta.json").write_text(json.dumps({
                    "executor": "kk_mac_local", "worktree": str(wt),
                    "repo_root": td}))
                (taskdir / "verdict.json").write_text(json.dumps({
                    "verdict": "pass", "checks": {"json": True},
                    "artifact": "evals/kk-mac-lane/out/c.json"}))
                (taskdir / "kk_mac_result.json").write_text(json.dumps({
                    "usage": {"prompt_eval_count": 1500,
                              "eval_count": 200,
                              "eval_duration": 99}}))
                ent = {"tid": tid}
                may, notes, fb = self.mod.finish_kk_mac_lane(
                    "c", ent, self._kk_card())
                self.assertTrue(may)
                frag = ent.get("result_extra") or ""
                tm = savings.TOKENS_RE.search(frag)
                self.assertIsNotNone(tm)
                self.assertEqual(
                    (int(tm.group(1)), int(tm.group(2)),
                     int(tm.group(3))), (1700, 1500, 200))
                # the prepend survives board-api's result[:300] cap
                stored = (frag + "exit=0 " + "x" * 500)[:300]
                self.assertIsNotNone(savings.TOKENS_RE.search(stored))
            finally:
                if home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = home

    def test_finish_no_usage_no_fragment(self):
        with tempfile.TemporaryDirectory() as td:
            home = os.environ.get("HOME")
            os.environ["HOME"] = td
            try:
                tid = "kk-t5"
                taskdir = self._taskdir(tid)
                wt = Path(td) / "wt"
                (wt / "evals/kk-mac-lane/out").mkdir(parents=True)
                (wt / "evals/kk-mac-lane/out/c.json").write_text("{}")
                (taskdir / "meta.json").write_text(json.dumps({
                    "executor": "kk_mac_local", "worktree": str(wt),
                    "repo_root": td}))
                (taskdir / "verdict.json").write_text(json.dumps({
                    "verdict": "pass", "checks": {"json": True},
                    "artifact": "evals/kk-mac-lane/out/c.json"}))
                (taskdir / "kk_mac_result.json").write_text(json.dumps({
                    "usage": {"eval_duration": 99}}))
                ent = {"tid": tid}
                may, notes, fb = self.mod.finish_kk_mac_lane(
                    "c", ent, self._kk_card())
                self.assertTrue(may)
                self.assertNotIn("result_extra", ent)
            finally:
                if home is None:
                    os.environ.pop("HOME", None)
                else:
                    os.environ["HOME"] = home


class KkMacLaneTimeoutTest(unittest.TestCase):
    """OPS-0999: the kk_mac_local transient unit must carry
    RuntimeMaxSec — action.timeout_s when declared, else the 900s
    default — on the systemd-run argv (rt_launch maps timeout_s to
    --property=RuntimeMaxSec; launchd gets the wrapper watchdog)."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in ("HOST",)}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("kk_mac_module", "dr_module", "sh", "api",
                           "enforce_task_limits", "task_runtime")}
        m.HOST = "testhost"
        m.api = lambda *a, **k: {}
        m.enforce_task_limits = lambda *a, **k: None
        m.task_runtime = lambda: "systemd"
        self._home_old = os.environ.get("HOME")
        self.td = tempfile.TemporaryDirectory()
        os.environ["HOME"] = self.td.name
        fake_kme = types.SimpleNamespace(
            artifact_allowed=lambda p: True,
            admission_gate=lambda tc, p: {"eligible": True,
                                          "reasons": [], "gate": {}})
        m.kk_mac_module = lambda: fake_kme
        repo = Path(self.td.name) / "repo"
        repo.mkdir()
        m.dr_module = lambda: types.SimpleNamespace(
            repos=lambda: {"chaba": {"path": str(repo),
                                     "default_branch": "master"}})
        self.argvs = []
        m.sh = lambda argv, **kw: (
            self.argvs.append(list(argv)) or _proc(0))

    def tearDown(self):
        m = self.mod
        if self._home_old is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home_old
        self.td.cleanup()
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def _run(self, **action_kw):
        card = _card(executor="kk_mac_local", task_class="summary",
                     prompt="summarize the host evidence", **action_kw)
        unit, tid, err = self.mod.start_kk_mac_lane(
            card, "runner-20260101-000000-kk1")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-20260101-000000-kk1")
        sdr = [a for a in self.argvs if a and a[0] == "systemd-run"]
        self.assertTrue(sdr, "no systemd-run argv captured")
        return sdr[-1]

    def test_default_timeout_armed(self):
        argv = self._run()
        self.assertIn("--property=RuntimeMaxSec=900", argv)

    def test_action_timeout_s_wins(self):
        argv = self._run(timeout_s=123)
        self.assertIn("--property=RuntimeMaxSec=123", argv)
        self.assertNotIn("--property=RuntimeMaxSec=900", argv)


class KkMacBoardApiTest(unittest.TestCase):
    """board-api validates the kk_mac_local contract at the door."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.mod.CARD_DIR = Path(self.td.name)

    def rejects(self, body, frag):
        try:
            self.mod.do_create(body, "devin")
        except ValueError as e:
            self.assertIn(frag, str(e))
            return
        raise AssertionError(f"expected ValueError containing {frag!r}")

    def test_kk_mac_card_accepted(self):
        res = self.mod.do_create(
            {"id": "c-kk", "title": "t",
             "action": {"type": "dispatch", "executor": "kk_mac_local",
                        "task_class": "summary",
                        "prompt": "summarize this",
                        "expect": {"facts": ["x"]},
                        "artifact": "evals/kk-mac-lane/out/c-kk.json"}},
            "devin")
        import yaml
        saved = yaml.safe_load((Path(self.td.name) / "c-kk.yml")
                               .read_text())
        a = saved["action"]
        self.assertEqual(a["executor"], "kk_mac_local")
        self.assertEqual(a["task_class"], "summary")
        self.assertEqual(a["expect"], {"facts": ["x"]})

    def test_kk_mac_requires_task_class(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "kk_mac_local"}},
                     "requires action.task_class")

    def test_kk_mac_rejects_unadmitted_class(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "kk_mac_local",
                                 "task_class": "code_mutation"}},
                     "requires action.task_class")

    def test_kk_mac_rejects_held_classes(self):
        # operator_brief/safe_route held unadmitted pending re-eval
        # (kk-mac-admitted-classes-narrow)
        for slug, tc in (("opbrief", "operator_brief"),
                         ("saferoute", "safe_route")):
            self.rejects({"id": f"c-bad-{slug}", "title": "t",
                          "action": {"type": "dispatch",
                                     "executor": "kk_mac_local",
                                     "task_class": tc}},
                         "requires action.task_class")
            self.rejects({"id": f"c-bad-hint-{slug}", "title": "t",
                          "action": {"type": "dispatch",
                                     "task_class": tc}},
                         "only valid with")

    def test_task_class_needs_kk_mac_executor(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "devin",
                                 "task_class": "summary"}},
                     "only valid with")

    def test_bare_task_class_is_the_auto_route_hint(self):
        """kk-mac-auto-lane-classifier: a bare task_class (no executor
        pin) is accepted as the auto-route hint — queue-time
        classification pins executor=kk_mac_local for it."""
        res = self.mod.do_create(
            {"id": "c-hint", "title": "t",
             "action": {"type": "dispatch", "task_class": "summary",
                        "prompt": "summarize this"}},
            "devin")
        import yaml
        saved = yaml.safe_load((Path(self.td.name) / "c-hint.yml")
                               .read_text())
        self.assertEqual(saved["action"]["task_class"], "summary")
        self.assertNotIn("executor", saved["action"])

    def test_bare_unadmitted_task_class_rejected(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "task_class": "code_mutation"}},
                     "only valid with")

    def test_create_queue_true_auto_routes(self):
        """The do_create queue:true path runs the same queue-time
        classification — a spawned card with a bare admitted task_class
        comes out pinned to executor=kk_mac_local."""
        self.mod.do_create(
            {"id": "c-spawn", "title": "t", "queue": True,
             "action": {"type": "dispatch", "task_class": "summary",
                        "prompt": "summarize this"}},
            "devin")
        import yaml
        saved = yaml.safe_load((Path(self.td.name) / "c-spawn.yml")
                               .read_text())
        a = saved["action"]
        self.assertEqual(a["status"], "queued")
        self.assertEqual(a["executor"], "kk_mac_local")
        self.assertEqual(a["task_class"], "summary")
        self.assertTrue(any("auto-routed" in c["text"]
                            for c in saved["comms"]))

    def test_claim_persists_kk_mac_route(self):
        """The claim-time auto-route persists executor+task_class
        atomically with the claim."""
        card = {"id": "c-kkclaim", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.mod.do_claim(card, {"host": "h1",
                                 "executor": "kk_mac_local",
                                 "task_class": "summary"})
        a = card["action"]
        self.assertEqual(a["executor"], "kk_mac_local")
        self.assertEqual(a["task_class"], "summary")

    def test_claim_task_class_requires_kk_mac(self):
        for body in ({"host": "h1", "task_class": "summary"},
                     {"host": "h1", "executor": "devin",
                      "task_class": "summary"},
                     {"host": "h1", "executor": "kk_mac_local",
                      "task_class": "code_mutation"}):
            card = {"id": "c-kkclaim-bad", "column": "backlog",
                    "action": {"type": "dispatch", "status": "queued"}}
            try:
                self.mod.do_claim(card, body)
            except ValueError as e:
                self.assertIn("task_class", str(e))
                continue
            raise AssertionError(f"expected ValueError for {body}")

    def test_kk_mac_artifact_roots(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "kk_mac_local",
                                 "task_class": "summary",
                                 "artifact": "scripts/evil.py"}},
                     "must live under")

    def test_kk_mac_prompt_and_expect_bounds(self):
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "kk_mac_local",
                                 "task_class": "summary",
                                 "prompt": "x" * 6001}},
                     "6000-char")
        self.rejects({"id": "c-bad", "title": "t",
                      "action": {"type": "dispatch",
                                 "executor": "kk_mac_local",
                                 "task_class": "summary",
                                 "expect": ["not-a-dict"]}},
                     "expect must be an object")

    def test_kk_mac_skipped_by_served_dispatcher(self):
        """kanban-dispatch (devin-only claimer) never serves it — the
        card waits for a runner host, like every non-devin executor."""
        kd = _load("kanban-dispatch.py")
        # live-API leak guard: a fresh module load resets
        # DEVIN_LANE_ON — without this the /devin-lane status POST
        # hits the real fleet semaphore and a live hold/cap makes
        # main() exit before the skip log under test
        kd.DEVIN_LANE_ON = False
        with tempfile.TemporaryDirectory() as td:
            kd.CARD_DIR = Path(td)
            kd.LOCK = Path(td) / "lock"
            noop = Path(td) / "_render_noop.py"
            noop.write_text("")
            kd.RENDER = noop
            _write_card(Path(td), "c-kkq", column="backlog",
                        action={"status": "queued",
                                "executor": "kk_mac_local",
                                "task_class": "summary"})
            started = []
            saved = (kd.load_policy, kd.overloaded, kd.active_tasks,
                     kd.push_capable, kd.push_capable_locked,
                     kd.start_pending)
            kd.load_policy = lambda: {"kill_switch": str(Path(td) / "k")}
            kd.overloaded = lambda: False
            kd.active_tasks = lambda: 0
            kd.push_capable = lambda repo: True
            # audit S9: in-flock claims read push_capable_locked —
            # delegate so the probe mock still drives the gate
            kd.push_capable_locked = lambda repo: kd.push_capable(repo)
            kd.start_pending = lambda p: (started.append(p.stem)
                                          or "started")
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    kd.main()
            finally:
                (kd.load_policy, kd.overloaded, kd.active_tasks,
                 kd.push_capable, kd.push_capable_locked,
                 kd.start_pending) = saved
            self.assertIn("executor=kk_mac_local", buf.getvalue())
            self.assertEqual(started, [])


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------ claude lane

class ClaudeExecutorContractTest(unittest.TestCase):
    """executor=claude (claude-dispatch lane, 2026-11-18 eval):

    Same contract as opencode — claimed only where the lane can run
    (CLAUDE_LANES=1 AND the claude-dispatch wrapper present), routed to
    CLAUDE_DISPATCH in start_task, never silently falls back to devin.
    action.model passes through DISPATCH_MODEL (claude-dispatch
    validates it); action.effort becomes DISPATCH_EFFORT; provider is
    stamped "claude" for usage accounting.
    """

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "CLAUDE_LANES", "DISPATCH",
                        "CLAUDE_DISPATCH", "HOST", "LABELS",
                        "DEVIN_LANE_ON")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable", "shutil_which",
                           "sh", "dr_module", "enforce_task_limits",
                           "dt_module", "task_runtime", "api",
                           "claude_lane_ready")}
        m.DISPATCH = str(SCRIPT)
        # distinct existing path so argv[0] proves which wrapper ran
        m.CLAUDE_DISPATCH = str(REPO / "scripts/board/kanban-dispatch.py")
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        # live-API leak guard: the /devin-lane fleet semaphore is a
        # real POST — a live rate-limit hold/cap fails start_task's
        # devin path (test_devin_path_unchanged) before the routing
        # under test runs. DEVIN_LANE_ON=False covers every lane op
        # (acquire/release/presence/status), not just acquire.
        m.DEVIN_LANE_ON = False
        # dispatch_task's lesson primer rescans docs/ssot + MDDB —
        # live/heavy state that has no bearing on the contract
        m.dt_module = lambda: None
        # host-runtime probe stays out — a launchd host refuses the
        # devin-dispatch path before the routing under test runs
        m.task_runtime = lambda: "systemd"
        # board-api comments are a live POST — keep them off the wire
        m.api = lambda *a, **k: {}
        # claude_lane_ready() shells out to `claude auth status` —
        # unreachable for declared pins, stubbed so an auto-route
        # regression can't reach the live probe either
        m.claude_lane_ready = lambda: False
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append((argv, kw)) or _proc(
            0, "fake-tid-123\n")

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def test_claude_executor_claimable_when_capable(self):
        self.mod.CLAUDE_LANES = True
        c = _card(executor="claude")
        self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_claude_executor_deferred_when_lanes_off(self):
        """CLAUDE_LANES=0 leaves the card queued for a capable host —
        never a devin claim (the no-silent-fallback guarantee)."""
        self.mod.CLAUDE_LANES = False
        c = _card(executor="claude")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("CLAUDE_LANES=0", r)
        self.assertIn("never silently fall back", r)

    def test_claude_executor_deferred_without_wrapper(self):
        self.mod.CLAUDE_LANES = True
        self.mod.CLAUDE_DISPATCH = "/nonexistent/claude-dispatch"
        c = _card(executor="claude")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("no claude-dispatch", r)

    def test_claude_start_routes_to_claude_dispatch(self):
        """argv[0] is CLAUDE_DISPATCH, not devin-dispatch; unit keeps
        the devin-task-<id> contract finish_pass/merge-sweep read."""
        self.mod.CLAUDE_LANES = True
        unit, tid, err = self.mod.start_task(_card(executor="claude"),
                                             "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-fake-tid-123")
        self.assertEqual(len(self.calls), 1)
        argv, kw = self.calls[0]
        self.assertEqual(argv[0], str(REPO / "scripts/board/kanban-dispatch.py"))
        self.assertNotEqual(argv[0], str(self.mod.DISPATCH))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "claude")
        self.assertEqual(kw["env"]["DISPATCH_PROVIDER"], "claude")

    def test_claude_model_and_effort_propagate(self):
        self.mod.CLAUDE_LANES = True
        card = _card(executor="claude", model="sonnet", effort="low")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        env = self.calls[0][1]["env"]
        self.assertEqual(env["DISPATCH_MODEL"], "sonnet")
        self.assertEqual(env["DISPATCH_EFFORT"], "low")
        self.assertEqual(env["DISPATCH_EXECUTOR"], "claude")
        self.assertEqual(env["DISPATCH_PROVIDER"], "claude")

    def test_claude_no_effort_leaves_env_unset(self):
        """Unattended default stays claude's own — no invented default."""
        self.mod.CLAUDE_LANES = True
        unit, tid, err = self.mod.start_task(_card(executor="claude"),
                                             "dispatch")
        self.assertEqual(err, "")
        env = self.calls[0][1]["env"]
        self.assertNotIn("DISPATCH_EFFORT", env)

    def test_devin_path_unchanged(self):
        """executor=devin still launches DISPATCH with provider from
        model_provider — the claude branch doesn't leak."""
        card = _card(executor="devin")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0], str(self.mod.DISPATCH))
        self.assertNotIn("DISPATCH_EFFORT", kw["env"])


# ---------------------------------------------- antigravity executor

class AntigravityExecutorContractTest(unittest.TestCase):
    """executor=antigravity (agy-dispatch sibling lane):

    Same contract as claude/opencode — claimed only where AGY_LANES=1
    AND agy-dispatch exists, routed to AGY_DISPATCH in start_task,
    never silently falls back to devin. action.model passes through
    DISPATCH_MODEL; action.effort becomes DISPATCH_EFFORT; provider is
    stamped "antigravity" for usage accounting.
    """

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "CLAUDE_LANES", "AGY_LANES",
                        "DISPATCH", "CLAUDE_DISPATCH", "AGY_DISPATCH",
                        "HOST", "LABELS", "DEVIN_LANE_ON")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable", "shutil_which",
                           "sh", "dr_module", "enforce_task_limits",
                           "dt_module", "task_runtime", "api",
                           "claude_lane_ready", "agy_lane_ready")}
        m.DISPATCH = str(SCRIPT)
        # distinct existing path so argv[0] proves which wrapper ran
        m.AGY_DISPATCH = str(REPO / "scripts/devin/agy-dispatch.sh")
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        m.DEVIN_LANE_ON = False
        m.dt_module = lambda: None
        m.task_runtime = lambda: "systemd"
        m.api = lambda *a, **k: {}
        m.claude_lane_ready = lambda: False
        m.agy_lane_ready = lambda: False
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append((argv, kw)) or _proc(
            0, "fake-agy-tid-456\n")

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def test_antigravity_executor_claimable_when_capable(self):
        self.mod.AGY_LANES = True
        c = _card(executor="antigravity")
        self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_antigravity_executor_deferred_when_lanes_off(self):
        self.mod.AGY_LANES = False
        c = _card(executor="antigravity")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("AGY_LANES=0", r)
        self.assertIn("never silently fall back", r)

    def test_antigravity_executor_deferred_without_wrapper(self):
        self.mod.AGY_LANES = True
        self.mod.AGY_DISPATCH = "/nonexistent/agy-dispatch"
        c = _card(executor="antigravity")
        self.assertEqual(self.mod.claimable(c), "")
        r = self.mod.executor_defer_reason(c)
        self.assertIn("no agy-dispatch", r)

    def test_antigravity_start_routes_to_agy_dispatch(self):
        self.mod.AGY_LANES = True
        unit, tid, err = self.mod.start_task(_card(executor="antigravity"),
                                             "dispatch")
        self.assertEqual(err, "")
        self.assertEqual(unit, "devin-task-fake-agy-tid-456")
        self.assertEqual(len(self.calls), 1)
        argv, kw = self.calls[0]
        self.assertEqual(argv[0], str(REPO / "scripts/devin/agy-dispatch.sh"))
        self.assertNotEqual(argv[0], str(self.mod.DISPATCH))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "antigravity")
        self.assertEqual(kw["env"]["DISPATCH_PROVIDER"], "antigravity")

    def test_antigravity_model_and_effort_propagate(self):
        self.mod.AGY_LANES = True
        card = _card(executor="antigravity", model="gemini-4-neon-high",
                     effort="high")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        env = self.calls[0][1]["env"]
        self.assertEqual(env["DISPATCH_MODEL"], "gemini-4-neon-high")
        self.assertEqual(env["DISPATCH_EFFORT"], "high")
        self.assertEqual(env["DISPATCH_EXECUTOR"], "antigravity")
        self.assertEqual(env["DISPATCH_PROVIDER"], "antigravity")

    def test_antigravity_no_effort_leaves_env_unset(self):
        self.mod.AGY_LANES = True
        unit, tid, err = self.mod.start_task(_card(executor="antigravity"),
                                             "dispatch")
        self.assertEqual(err, "")
        env = self.calls[0][1]["env"]
        self.assertNotIn("DISPATCH_EFFORT", env)

    def test_devin_path_unchanged(self):
        card = _card(executor="devin")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0], str(self.mod.DISPATCH))
        self.assertNotIn("DISPATCH_EFFORT", kw["env"])


# ------------------------------------------------- claude auto-route

class ClaudeAutoRouteContractTest(unittest.TestCase):
    """executor_source marks a classifier-owned claude pin
    (auto-route-bounded-card-classes-to-execu): the card never
    declared claude, so an unservable host falls back to the normal
    lanes under the same claim — try-first like kk_mac_local. A
    declared executor=claude (no executor_source) stays fail-closed.
    """

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "CLAUDE_LANES", "DISPATCH",
                        "CLAUDE_DISPATCH", "HOST", "LABELS",
                        "DEVIN_LANE_ON")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable", "shutil_which",
                           "sh", "dr_module", "enforce_task_limits",
                           "api", "dt_module", "claude_lane_ready",
                           "start_opencode_lane", "classify_lane",
                           "devin_lane_acquire", "task_runtime")}
        m.DISPATCH = str(SCRIPT)
        m.CLAUDE_DISPATCH = str(REPO / "scripts/board/kanban-dispatch.py")
        m.push_capable = lambda repo: True
        # live-API leak guard (same class as DEVIN_LANE_ON=False in the
        # kanban-dispatch tests): the fleet semaphore is a real POST —
        # a live rate-limit hold/cap fails start_task before the
        # fallback path under test runs. DEVIN_LANE_ON=False covers
        # every lane op, not just acquire.
        m.DEVIN_LANE_ON = False
        m.devin_lane_acquire = lambda cid: (True, "")
        # host-runtime probe stays out — a launchd host takes a
        # different claimable/start branch and flakes the contract
        m.task_runtime = lambda: "systemd"
        m.shutil_which = lambda name: True
        m.HOST = "testhost"
        m.LABELS = set()
        m.dr_module = lambda: None
        m.enforce_task_limits = lambda *a, **k: None
        m.dt_module = lambda: None
        m.claude_lane_ready = lambda: False
        m.start_opencode_lane = lambda *a: self.fail(
            "opencode lane must not serve a claude pin")
        m.classify_lane = lambda card: "devin"
        self.comments = []
        m.api = lambda path, body=None: (
            self.comments.append(body) if path == "/comment" else {})
        self.calls = []
        m.sh = lambda argv, **kw: self.calls.append((argv, kw)) or _proc(
            0, "fake-tid-123\n")

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)

    def _auto_card(self, **kw):
        a = {"type": "dispatch", "status": "queued", "repo": "chaba",
             "executor": "claude", "executor_source": "queue",
             "task_class": "verify_only"}
        a.update(kw)
        return {"id": "auto-card", "title": "verify", "spec": "check",
                "column": "backlog", "action": a}

    def test_auto_claimable_on_ready_host(self):
        self.mod.claude_lane_ready = lambda: True
        self.mod.CLAUDE_LANES = True
        self.assertEqual(self.mod.claimable(self._auto_card()), "dispatch")

    def test_auto_falls_back_on_unready_host(self):
        """CLAUDE_LANES=0 + no ready lane: the auto pin is judged as
        undeclared — the card takes the normal devin gates."""
        self.mod.claude_lane_ready = lambda: False
        self.mod.CLAUDE_LANES = False
        self.assertEqual(self.mod.claimable(self._auto_card()), "dispatch")
        # and no misleading 'stays queued' defer note — it IS claimed
        self.assertEqual(
            self.mod.executor_defer_reason(self._auto_card()), "")

    def test_auto_invalid_class_falls_back(self):
        """A stale/hand-edited pin outside CLAUDE_TASK_CLASSES never
        runs claude — it falls back like any unservable auto route."""
        self.mod.claude_lane_ready = lambda: True
        self.mod.CLAUDE_LANES = True
        c = self._auto_card(task_class="bogus")
        # judged as undeclared -> the devin gates decide
        self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_declared_claude_never_falls_back_at_start(self):
        """executor=claude with NO executor_source is the author
        contract — start_task routes claude-dispatch even when this
        host couldn't have claimed it (the claim gate is the guard;
        a forced start honors the pin, never silently re-routes)."""
        card = _card(executor="claude")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0],
                         str(REPO / "scripts/board/kanban-dispatch.py"))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "claude")

    def test_auto_served_runs_claude_dispatch(self):
        self.mod.claude_lane_ready = lambda: True
        self.mod.CLAUDE_LANES = True
        unit, tid, err = self.mod.start_task(self._auto_card(), "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0],
                         str(REPO / "scripts/board/kanban-dispatch.py"))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "claude")
        self.assertEqual(kw["env"]["DISPATCH_PROVIDER"], "claude")

    def test_auto_unserved_runs_devin_path(self):
        """The fallback run is a real devin dispatch — executor env
        says devin, the fallback note lands on the board."""
        self.mod.claude_lane_ready = lambda: False
        self.mod.CLAUDE_LANES = False
        unit, tid, err = self.mod.start_task(self._auto_card(), "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0], str(self.mod.DISPATCH))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "devin")
        self.assertTrue(any("auto-route not servable" in
                            (c.get("text") or "")
                            for c in self.comments))

    def test_claude_pin_not_hijacked_to_opencode(self):
        """Latent lane-hijack fix: executor=claude + a lane that
        resolves to opencode must still run claude-dispatch — the
        lane classify is model context, not a route."""
        self.mod.OPENCODE_LANES = True
        self.mod.opencode_bin = lambda: "/x/opencode"
        card = _card(executor="claude", lane="free_lane",
                     agent_profile="ops-readonly")
        unit, tid, err = self.mod.start_task(card, "dispatch")
        self.assertEqual(err, "")
        argv, kw = self.calls[0]
        self.assertEqual(argv[0],
                         str(REPO / "scripts/board/kanban-dispatch.py"))
        self.assertEqual(kw["env"]["DISPATCH_EXECUTOR"], "claude")


class ClaudeAutoRouteBoardTest(unittest.TestCase):
    """board-api doors for the claude auto-route: do_create accepts
    the claude task_class pairings, do_claim persists
    executor_source atomically — and never lets a claim forge
    classifier provenance onto a declared pin."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("board-api.py")

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.mod.CARD_DIR = Path(self.td.name)

    def rejects(self, fn, frag):
        try:
            fn()
        except ValueError as e:
            self.assertIn(frag, str(e))
            return
        raise AssertionError(f"expected ValueError containing {frag!r}")

    def test_create_claude_task_class_pairing(self):
        self.mod.do_create(
            {"id": "c-cl", "title": "t",
             "action": {"type": "dispatch", "executor": "claude",
                        "task_class": "verify_only"}}, "devin")
        saved = self.mod.load(Path(self.td.name) / "c-cl.yml")
        self.assertEqual(saved["action"]["task_class"], "verify_only")

    def test_create_claude_rejects_foreign_task_class(self):
        self.rejects(
            lambda: self.mod.do_create(
                {"id": "c-bad", "title": "t",
                 "action": {"type": "dispatch", "executor": "claude",
                            "task_class": "summary"}}, "devin"),
            "executor=claude task_class")

    def test_create_bare_claude_class_is_auto_hint(self):
        # a bare admitted claude class queues as the auto-route hint —
        # _apply_classify_at_queue pins executor=claude for it
        self.mod.do_create(
            {"id": "c-hint", "title": "t",
             "action": {"type": "dispatch",
                        "task_class": "report_triage"}}, "devin")
        saved = self.mod.load(Path(self.td.name) / "c-hint.yml")
        self.assertEqual(saved["action"]["task_class"], "report_triage")
        self.assertNotIn("executor", saved["action"])

    def test_create_bare_unknown_class_rejected(self):
        self.rejects(
            lambda: self.mod.do_create(
                {"id": "c-bad", "title": "t",
                 "action": {"type": "dispatch",
                            "task_class": "bogus"}}, "devin"),
            "action.task_class")

    def test_claim_persists_claude_auto_route(self):
        card = {"id": "c-auto", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.mod.do_claim(card, {"host": "h1", "executor": "claude",
                                 "task_class": "repo_fix",
                                 "executor_source": "claim"})
        a = card["action"]
        self.assertEqual(a["executor"], "claude")
        self.assertEqual(a["task_class"], "repo_fix")
        self.assertEqual(a["executor_source"], "claim")

    def test_claim_rejects_source_on_declared_pin(self):
        """executor_source may not be stamped onto a card that already
        declares executor=claude without one — that would silently
        weaken the fail-closed contract."""
        card = {"id": "c-decl", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued",
                           "executor": "claude"}}
        self.rejects(
            lambda: self.mod.do_claim(
                card, {"host": "h1", "executor": "claude",
                       "executor_source": "claim"}),
            "invalid action executor_source")

    def test_claim_rejects_source_without_claude(self):
        card = {"id": "c-dev", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.rejects(
            lambda: self.mod.do_claim(
                card, {"host": "h1", "executor": "devin",
                       "executor_source": "claim"}),
            "invalid action executor_source")

    def test_claim_rejects_bad_source_value(self):
        card = {"id": "c-src", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.rejects(
            lambda: self.mod.do_claim(
                card, {"host": "h1", "executor": "claude",
                       "executor_source": "author"}),
            "invalid action executor_source")

    def test_claim_task_class_pairing(self):
        # claude pairs only with admitted claude classes
        card = {"id": "c-tc", "column": "backlog",
                "action": {"type": "dispatch", "status": "queued"}}
        self.mod.do_claim(card, {"host": "h1", "executor": "claude",
                                 "task_class": "verify_only"})
        self.assertEqual(card["action"]["task_class"], "verify_only")
        card2 = {"id": "c-tc2", "column": "backlog",
                 "action": {"type": "dispatch", "status": "queued"}}
        self.rejects(
            lambda: self.mod.do_claim(
                card2, {"host": "h1", "executor": "claude",
                        "task_class": "summary"}),
            "claim task_class")
        card3 = {"id": "c-tc3", "column": "backlog",
                 "action": {"type": "dispatch", "status": "queued"}}
        self.rejects(
            lambda: self.mod.do_claim(
                card3, {"host": "h1", "executor": "devin",
                        "task_class": "verify_only"}),
            "claim task_class")


# ------------------------------------------------- lane circuit breaker

class LaneCircuitBreakerTest(unittest.TestCase):
    """opencode-lane-card-circuit-breaker: LANE_BREAKER_N consecutive
    same-reason opencode-executor failures on one card open the
    breaker — the claim defers board-visibly (no attempt burned)
    instead of storming. The streak is read from the lane_gate metric
    ledger (the same rows review() counts); a verifier_pass record or
    a deliberate re-arm comms resets it."""

    @classmethod
    def setUpClass(cls):
        cls.mod = _load("runner-agent.py")

    def setUp(self):
        m = self.mod
        self._saved = {k: getattr(m, k) for k in
                       ("OPENCODE_LANES", "DISPATCH", "LABELS", "HOST",
                        "LANE_BREAKER_FILE", "LANE_BREAKER_N")}
        self._saved_fn = {k: getattr(m, k) for k in
                          ("opencode_bin", "push_capable",
                           "shutil_which", "task_runtime")}
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        m.DISPATCH = str(SCRIPT)
        m.push_capable = lambda repo: True
        m.shutil_which = lambda name: True
        # pool member — the breaker only holds claims this host would
        # actually run on the staged lane
        m.HOST = "idc02"
        m.LABELS = set()
        m.OPENCODE_LANES = True
        m.opencode_bin = lambda: "/x/opencode"
        m.task_runtime = lambda: "systemd"
        m.LANE_BREAKER_FILE = Path(self._td.name) / "lane-breaker.json"
        m.LANE_BREAKER_N = 3
        m._LANE_LEDGER_CACHE["key"] = None
        m._LANE_LEDGER_CACHE["recs"] = []

    def tearDown(self):
        m = self.mod
        for k, v in {**self._saved, **self._saved_fn}.items():
            setattr(m, k, v)
        m._LANE_LEDGER_CACHE["key"] = None
        m._LANE_LEDGER_CACHE["recs"] = []

    def _metric(self, cid="ex-card", reason="missing_artifact",
                ok=False, executor="opencode", at="2026-12-29T01:00:00+00:00",
                **kw):
        m = {"job_id": f"j-{at}-{reason}", "card": cid,
             "executor": executor, "failure_reason": reason,
             "verifier_pass": ok, "artifact_landed": ok, "at": at}
        m.update(kw)
        return m

    def _fake_lg(self, recs):
        return types.SimpleNamespace(load_profile=_no_profile,
                                     lane_gate=types.SimpleNamespace(
            LANE_EXECUTOR="opencode",
            admit=lambda *a, **k: {"admit": True, "reasons": []},
            load_ledger=lambda: list(recs)))

    def _opencode_card(self, **kw):
        a = {"executor": "opencode", "agent_profile": "ops-readonly",
             "lane_envelope": {"id": "env-1"}}
        a.update(kw.pop("action", {}))
        c = _card(**a)
        c.update(kw)
        return c

    def test_below_threshold_claims(self):
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(2)]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "dispatch")
            self.assertEqual(self.mod.executor_defer_reason(c), "")

    def test_storm_trips_breaker(self):
        """The dryrun2 shape: N>=3 consecutive same-reason failures —
        claim held, board-visible defer reason, no attempt burned."""
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(3)]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "")
            r = self.mod.executor_defer_reason(c)
            self.assertIn("lane circuit breaker", r)
            self.assertIn("3 consecutive missing_artifact", r)
            self.assertIn("held for review", r)
            self.assertIn("no attempt burned", r)

    def test_mixed_reasons_do_not_streak(self):
        recs = [self._metric(reason="missing_artifact",
                             at="2026-12-29T01:00:00+00:00"),
                self._metric(reason="tool_denial:x",
                             at="2026-12-29T01:01:00+00:00"),
                self._metric(reason="missing_artifact",
                             at="2026-12-29T01:02:00+00:00"),
                self._metric(reason="missing_artifact",
                             at="2026-12-29T01:03:00+00:00")]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_verifier_pass_resets_streak(self):
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(3)]
        recs.append(self._metric(ok=True, reason=None,
                                 at="2026-12-29T01:05:00+00:00"))
        recs.append(self._metric(at="2026-12-29T01:06:00+00:00"))
        recs.append(self._metric(at="2026-12-29T01:07:00+00:00"))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_manual_retry_rearms_streak(self):
        """A deliberate re-arm comms (RETRY_REARM_TEXTS) after the
        failures forgives the pre-rearm tail — the counter resets."""
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(4)]
        fake = self._fake_lg(recs)
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=fake):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "")
            # Tony hits retry — rearm comms lands, no new failures yet
            c["comms"] = [{"from": "tony", "at": "2026-12-29 08:00",
                           "text": "retry requested"}]
            self.assertEqual(self.mod.claimable(c), "dispatch")
            # ...and post-rearm failures rebuild the streak from zero:
            # two new same-reason fails still below threshold
            recs.extend([self._metric(at="2026-12-29T02:00:00+00:00"),
                         self._metric(at="2026-12-29T02:01:00+00:00")])
            self.mod._LANE_LEDGER_CACHE["key"] = None
            self.assertEqual(self.mod.claimable(c), "dispatch")
            # a third post-rearm failure trips it again
            recs.append(self._metric(at="2026-12-29T02:02:00+00:00"))
            self.mod._LANE_LEDGER_CACHE["key"] = None
            self.assertEqual(self.mod.claimable(c), "")

    def test_non_lane_records_ignored(self):
        """devin-executor records for the same card are a different
        lane's evidence — they neither count nor break the streak."""
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(3)]
        recs.insert(1, self._metric(executor="devin",
                                    at="2026-12-29T01:01:30+00:00"))
        recs.insert(0, self._metric(cid="other-card",
                                    at="2026-12-29T01:02:30+00:00"))
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "")
            r = self.mod.executor_defer_reason(c)
            self.assertIn("lane circuit breaker", r)

    def test_breaker_reason_outside_set_does_not_trip(self):
        """Reasons outside the card/model failure set (provider_*,
        timeouts) don't open the breaker — infra flakes are lane_gate
        review()'s _infra_failure class, not per-card storms."""
        recs = [self._metric(reason="provider_auth",
                             at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(4)]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = self._opencode_card()
            self.assertEqual(self.mod.claimable(c), "dispatch")

    def test_unstaged_lane_card_breaker_holds(self):
        """The unset-executor route: a free_lane card with a staged
        envelope that would run on the opencode lane is held the same
        way — the claim can't fall back to devin silently."""
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(3)]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = _card(lane="free_lane", lane_envelope={"id": "env-1"})
            self.assertEqual(self.mod.claimable(c), "")
            r = self.mod.executor_defer_reason(c)
            self.assertIn("lane circuit breaker", r)

    def test_devin_pin_never_breaker_held(self):
        """executor=devin never routes to the lane — the breaker must
        not touch it even with an open streak on record."""
        recs = [self._metric(at=f"2026-12-29T01:0{i}:00+00:00")
                for i in range(3)]
        with mock.patch.object(self.mod, "oc_profiles_module",
                               return_value=self._fake_lg(recs)):
            c = _card(executor="devin")
            self.assertEqual(self.mod.claimable(c), "dispatch")
            self.assertEqual(self.mod.executor_defer_reason(c), "")
