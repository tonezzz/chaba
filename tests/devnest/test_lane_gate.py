"""Tests for the graduated OpenCode routing gate
(scripts/devnest/lane_gate.py). Synthetic probe/stage state — no
network, no real state dir writes.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/devnest/lane_gate.py"

# never let a test touch the host's real lane state dir
os.environ["OPENCODE_LANE_STATE"] = tempfile.mkdtemp(
    prefix="lane-gate-test-state-")

spec = importlib.util.spec_from_file_location("lane_gate", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["lane_gate"] = mod
spec.loader.exec_module(mod)

PROBE_OK = {"host": "tony-macbook", "at": "x", "simulated": None,
            "tools": {"opencode": True, "devin": True, "git": True,
                      "python3": True},
            "net": {"litellm": True, "litellm_authed": True,
                    "ollama_local": False, "ollama_idc02": False,
                    "ollama_idc03": False, "tailnet": True, "wan": True,
                    "devin_cloud": True},
            "secrets": {"litellm_keys_env": True},
            "models": {}}
PROBE_DEAD = json.loads(json.dumps(PROBE_OK))
PROBE_DEAD["net"] = {k: False for k in PROBE_DEAD["net"]}


def mk_env(**kw):
    env = {
        "id": "j-test", "card": "c-test", "task_class": "shadow_replay",
        "stage": "S0", "target_host": "tony-macbook",
        "executor": "opencode", "fixture": "host-health",
        "model": "litellm/gemini-3.5-flash-lite", "provider": "litellm",
        "mcp_allowlist": [], "allowed_paths": ["evals/shadow/task/"],
        "artifact": {"path": "evals/shadow/task/artifacts/health.json",
                     "schema": "task.yaml#contract"},
        "verifier": {"type": "held_out_py",
                     "ref": "evals/shadow/fixtures/host-health/verify.py"},
        "escalation": {"on_fail": "manual", "max_retries": 1},
        "rollback": {"kind": "worktree-drop", "ref": "shadow wt"},
        "heartbeat": {"required": False},
    }
    env.update(kw)
    return env


def stage_state(stage="S0", done=0):
    return {"current_stage": stage,
            "history": [], "jobs_completed": {stage: done},
            "review_due": None}


def admit(env, stage="S0", probe=None, host="tony-macbook", inflight=0,
          done=0):
    return mod.admit(env, probe=probe if probe is not None else PROBE_OK,
                     host=host, stage_state=stage_state(stage, done),
                     inflight=inflight)


class Lint(unittest.TestCase):
    def test_valid_envelope(self):
        self.assertEqual(mod.lint_envelope(mk_env()), [])

    def test_missing_required_fields(self):
        env = mk_env()
        for k in ("card", "verifier", "rollback"):
            del env[k]
        errs = mod.lint_envelope(env)
        for k in ("card", "verifier", "rollback"):
            self.assertIn(f"missing_envelope_field:{k}", errs)

    def test_nested_section_fields_required(self):
        env = mk_env(artifact={"path": "x"})  # schema missing
        self.assertIn("missing_envelope_field:artifact.schema",
                      mod.lint_envelope(env))

    def test_bad_class_and_stage(self):
        errs = mod.lint_envelope(mk_env(task_class="bogus", stage="S9"))
        self.assertTrue(any(e.startswith("bad_value:task_class")
                            for e in errs))
        self.assertTrue(any(e.startswith("bad_value:stage")
                            for e in errs))


class Admit(unittest.TestCase):
    def test_clean_s0_envelope_admits(self):
        d = admit(mk_env())
        self.assertTrue(d["admit"], d["reasons"])

    def test_kill_switch_env_denies(self):
        os.environ["OPENCODE_LANE_KILL"] = "test"
        try:
            d = admit(mk_env())
        finally:
            del os.environ["OPENCODE_LANE_KILL"]
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("kill_switch")
                            for r in d["reasons"]))

    def test_wrong_stage_denied(self):
        d = admit(mk_env(stage="S3"), stage="S0")
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("wrong_stage")
                            for r in d["reasons"]))

    def _s1_floor_env(self, **kw):
        """Valid S1-floor report envelope — admits anywhere the lane
        has reached S1+ (OPS-2626 floor semantics)."""
        env = mk_env(task_class="report", stage="S1",
                     target_host="idc02", profile="ops-readonly",
                     unattended=True, executor="opencode",
                     mcp_allowlist=[],
                     allowed_paths=["evals/opencode-lane/out/"],
                     artifact={"path": "evals/opencode-lane/out/t.json",
                               "schema": "ops-readonly contract"},
                     verifier={"type": "held_out_py",
                               "ref": ("evals/opencode-lane/profiles/"
                                       "ops-readonly/fixture/verify.py")},
                     heartbeat={"required": False})
        env.update(kw)
        return env

    def _admit_s3(self, env):
        return mod.admit(env, probe=PROBE_OK, host="idc02",
                         stage_state=stage_state("S3"), inflight=0,
                         env_get=lambda k, d=None:
                         "1" if k == "OPENCODE_LANES" else d)

    def test_lower_stage_envelope_admits_at_higher_lane(self):
        # OPS-2626: envelope stage is a floor — an S1-built envelope
        # runs on an S3 lane; every other check still applies.
        d = self._admit_s3(self._s1_floor_env())
        self.assertTrue(d["admit"], d["reasons"])

    def test_higher_stage_envelope_still_denied(self):
        # the floor only widens downward: an S3 envelope can't run on
        # an S1 lane
        d = admit(self._s1_floor_env(stage="S3"), stage="S1")
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("wrong_stage")
                            for r in d["reasons"]))

    def test_floor_envelope_class_checked_against_current_stage(self):
        # an S0 shadow_replay envelope does NOT ride the floor into
        # S3's class set
        d = self._admit_s3(mk_env(task_class="shadow_replay",
                                  stage="S0", target_host="idc02",
                                  profile="ops-readonly",
                                  unattended=True,
                                  mcp_allowlist=[],
                                  allowed_paths=["evals/shadow/task/"]))
        self.assertFalse(d["admit"])
        self.assertIn("class_not_in_stage:shadow_replay", d["reasons"])

    def test_s1_denies_unattended_runs(self):
        # OPS-2626: S1 is the supervised canary — an unattended
        # envelope would record human_minutes=0 and poison the
        # every-record human-watch promote gate.
        env = self._s1_floor_env(unattended=True)
        d = mod.admit(env, probe=PROBE_OK, host="idc02",
                      stage_state=stage_state("S1"), inflight=0,
                      env_get=lambda k, d=None:
                      "1" if k == "OPENCODE_LANES" else d)
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("supervised_required")
                            for r in d["reasons"]))
        env["unattended"] = False
        d2 = mod.admit(env, probe=PROBE_OK, host="idc02",
                       stage_state=stage_state("S1"), inflight=0,
                       env_get=lambda k, d=None:
                       "1" if k == "OPENCODE_LANES" else d)
        self.assertFalse(any(r.startswith("supervised_required")
                             for r in d2["reasons"]))

    def test_production_class_never_admitted(self):
        for s in mod.STAGE_ORDER:
            d = admit(mk_env(task_class="production", stage=s), stage=s)
            self.assertFalse(d["admit"])
            self.assertIn(f"denied_class:production", d["reasons"])

    def test_class_not_in_stage(self):
        d = admit(mk_env(task_class="branch_code", stage="S1"),
                  stage="S1")
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("class_not_in_stage")
                            for r in d["reasons"]))

    def test_wrong_host(self):
        d = admit(mk_env(), host="idc02")
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("wrong_host")
                            for r in d["reasons"]))

    def test_missing_verifier(self):
        d = admit(mk_env(verifier={"type": "held_out_py",
                                   "ref": "no/such/verify.py"}))
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("missing_verifier")
                            for r in d["reasons"]))

    def test_denied_tool(self):
        d = admit(mk_env(mcp_allowlist=["mcp_raw"]))
        self.assertFalse(d["admit"])
        self.assertIn("denied_tool:mcp_raw", d["reasons"])

    def test_readonly_mcp_denied_at_s0(self):
        # S0 permits NO mcp tools at all — fixtures are self-contained
        d = admit(mk_env(mcp_allowlist=["mcp_health"]))
        self.assertFalse(d["admit"])
        self.assertIn("denied_tool:mcp_health", d["reasons"])

    def test_readonly_mcp_ok_at_s1(self):
        env = mk_env(task_class="read_only", stage="S1",
                     mcp_allowlist=["mcp_health", "mcp_debug"])
        d = admit(env, stage="S1")
        self.assertFalse(any(r.startswith("denied_tool")
                             for r in d["reasons"]))

    def test_remote_read_diagnosis_is_narrowly_admitted_at_s3(self):
        env = mk_env(
            task_class="diagnosis", stage="S3", target_host="idc02",
            subject_host="idc03", profile="ops-remote-read",
            unattended=True, mcp_allowlist=["mcp_debug"],
            allowed_paths=["evals/opencode-lane/out/"],
            artifact={"path": "evals/opencode-lane/out/ops1025.json",
                      "schema": "ops-remote-read contract"},
            verifier={"type": "held_out_py",
                      "ref": ("evals/opencode-lane/profiles/"
                              "ops-remote-read/fixture/verify.py")},
            rollback={"kind": "none", "ref": ""},
            heartbeat={"required": True, "stale_s": 300})
        admit_args = {
            "probe": PROBE_OK,
            "host": "idc02",
            "stage_state": stage_state("S3"),
            "inflight": 0,
            "env_get": lambda k, d=None:
                "1" if k == "OPENCODE_LANES" else d,
        }
        with patch.object(mod, "_heartbeat_age_s", return_value=0):
            allowed = mod.admit(env, **admit_args)
            self.assertTrue(allowed["admit"], allowed["reasons"])

            for updates in (
                    {"profile": "ops-readonly"},
                    {"executor": "script"},
                    {"unattended": False},
                    {"subject_host": ""},
                    {"subject_host": "idc02"},
                    {"mcp_allowlist": []}):
                candidate = dict(env, **updates)
                denied = mod.admit(candidate, **admit_args)
                self.assertIn("class_not_in_stage:diagnosis",
                              denied["reasons"], updates)

    def test_denied_path(self):
        d = admit(mk_env(allowed_paths=["/etc/", "evals/shadow/task/"]))
        self.assertFalse(d["admit"])
        self.assertIn("denied_path:/etc/", d["reasons"])

    def test_stale_heartbeat(self):
        env = mk_env(id="nope-never-ran-zzz",
                     heartbeat={"required": True, "stale_s": 5})
        d = admit(env)
        self.assertFalse(d["admit"])
        self.assertIn("stale_heartbeat", d["reasons"])

    def test_failed_provider(self):
        d = admit(mk_env(), probe=PROBE_DEAD)
        self.assertFalse(d["admit"])
        self.assertIn("failed_provider:litellm", d["reasons"])

    def test_opencode_zen_provider_probe(self):
        # opencode/<model> envelopes (Zen free lane) probe the WAN leg —
        # the provider id is the opencode prefix, not litellm/openrouter.
        env = mk_env(provider="opencode",
                     model="opencode/deepseek-v4.1-flash-free")
        d = admit(env)
        self.assertTrue(d["admit"], d["reasons"])
        no_wan = json.loads(json.dumps(PROBE_OK))
        no_wan["net"]["wan"] = False
        d2 = admit(env, probe=no_wan)
        self.assertFalse(d2["admit"])
        self.assertIn("failed_provider:opencode", d2["reasons"])

    def test_concurrency_cap(self):
        d = admit(mk_env(), inflight=1)  # S0 cap is 1
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("concurrency_cap")
                            for r in d["reasons"]))

    def test_s1_requires_opencode_lanes_env(self):
        env = mk_env(task_class="report", stage="S1")
        d = admit(env, stage="S1")
        self.assertIn("env_gate:OPENCODE_LANES!=1", d["reasons"])
        d2 = mod.admit(env, probe=PROBE_OK, host="tony-macbook",
                       stage_state=stage_state("S1"), inflight=0,
                       env_get=lambda k, d=None:
                       "1" if k == "OPENCODE_LANES" else d)
        self.assertFalse(any(r.startswith("env_gate")
                             for r in d2["reasons"]))

    def test_quota_exceeded(self):
        env = mk_env(task_class="report", stage="S1")
        # quota tracks STAGES — S1's was raised 3->15 for the OPS-1363
        # repoint gate run; derive it so the next bump can't stale this
        done = mod.STAGES["S1"]["quota"]
        d = mod.admit(env, probe=PROBE_OK, host="tony-macbook",
                      stage_state=stage_state("S1", done=done), inflight=0,
                      env_get=lambda k, d=None:
                      "1" if k == "OPENCODE_LANES" else d)
        self.assertTrue(any(r.startswith("quota_exceeded")
                            for r in d["reasons"]))

    def _enabled_profile_dir(self, pid="bc-test"):
        """Temp PROFILES dir holding one enabled+unattended profile —
        admit() reads profile.yml status/unattended only."""
        td = tempfile.TemporaryDirectory()
        d = Path(td.name) / pid
        d.mkdir(parents=True)
        (d / "profile.yml").write_text(
            f"id: {pid}\nstatus: enabled\nunattended: true\n")
        self.addCleanup(td.cleanup)
        old = mod.PROFILES
        mod.PROFILES = Path(td.name)
        self.addCleanup(setattr, mod, "PROFILES", old)

    def test_missing_profile_denied_for_unattended_opencode(self):
        # opencode-task-agent-profiles: an opencode job outside S0
        # shadow_replay MUST name a task profile — the generic build
        # agent is never an unattended executor
        env = mk_env(task_class="read_only", stage="S1")
        d = admit(env, stage="S1")
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("missing_profile")
                            for r in d["reasons"]))
        env["profile"] = "no-such-profile"
        d = admit(env, stage="S1")
        self.assertTrue(any(r.startswith("unknown_profile")
                            for r in d["reasons"]))

    def test_branch_code_unattended_admitted_since_flip(self):
        # branch-code unattended flipped true 2027-01-01 (Tony directive
        # after the OPS-3865 supervised pilot passed) — a fully-floored
        # unattended envelope at S5 now admits; the independent_devin
        # verifier floor means the merge is still never self-approved.
        env = mk_env(task_class="branch_code", stage="S5",
                     profile="branch-code",
                     model="litellm/claude-fable-5.1",
                     rollback={"kind": "worktree-drop", "ref": "wt"},
                     verifier={"type": "independent_devin",
                               "ref": "devin-review"},
                     allowed_paths=["scripts/"])
        d = mod.admit(env, probe=PROBE_OK, host="tony-macbook",
                      stage_state=stage_state("S5"), inflight=0,
                      env_get=lambda k, d=None:
                      "1" if k == "OPENCODE_LANES" else d)
        self.assertNotIn("profile_disabled:branch-code", d["reasons"])
        self.assertNotIn("profile_not_unattended:branch-code",
                         d["reasons"])

    def test_s5_branch_code_needs_strong_model(self):
        self._enabled_profile_dir()
        env = mk_env(task_class="branch_code", stage="S5",
                     profile="bc-test",
                     model="litellm/gemini-3.5-flash-lite",
                     rollback={"kind": "git-revert", "ref": "HEAD"},
                     verifier={"type": "independent_devin",
                               "ref": "devin-review"},
                     allowed_paths=["scripts/"])
        d = admit(env, stage="S5")
        self.assertIn("weak_model:litellm/gemini-3.5-flash-lite",
                      d["reasons"])
        env["model"] = "litellm/claude-fable-5.1"
        d2 = mod.admit(env, probe=PROBE_OK, host="tony-macbook",
                       stage_state=stage_state("S5"), inflight=0,
                       env_get=lambda k, d=None:
                       "1" if k == "OPENCODE_LANES" else d)
        self.assertTrue(d2["admit"], d2["reasons"])

    def test_branch_code_needs_rollback(self):
        env = mk_env(task_class="branch_code", stage="S5",
                     model="litellm/claude-fable-5.1",
                     rollback={"kind": "none", "ref": ""},
                     verifier={"type": "independent_devin",
                               "ref": "devin-review"})
        d = admit(env, stage="S5")
        self.assertTrue(any(r.startswith("missing_rollback")
                            for r in d["reasons"]))

    def test_lint_failure_short_circuits(self):
        d = admit({"id": "x"})
        self.assertFalse(d["admit"])
        self.assertTrue(any(r.startswith("missing_envelope_field")
                            for r in d["reasons"]))


class ReviewAndMetrics(unittest.TestCase):
    def _rec(self, ok=True, fail=None, **kw):
        m = {"job_id": "j", "stage": "S0", "executor": "opencode",
             "verifier_pass": ok,
             "artifact_landed": ok, "failure_reason": fail,
             "input_tokens": 100, "output_tokens": 50,
             "cache_read_tokens": 0, "cache_write_tokens": 0,
             "combined_cost_usd": 0.01, "wall_s": 10.0, "queue_s": 0.0,
             "retries": 0, "tool_denials": 0, "human_minutes": 0,
             "escalated": False}
        m.update(kw)
        return m

    def test_promote_when_gate_met(self):
        recs = [self._rec() for _ in range(5)]
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "promote")
        self.assertEqual(r["promote_to"], "S1")

    def test_hold_below_min_jobs(self):
        r = mod.review(stage_state("S0"), [self._rec()])
        self.assertEqual(r["decision"], "hold")
        self.assertTrue(any("min" in x or "<" in x
                            for x in r["reasons"]))

    def test_hold_below_verified_rate(self):
        recs = [self._rec() for _ in range(4)] + \
               [self._rec(ok=False, fail="unverified_exit")
                for _ in range(4)]
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "hold")

    def test_rollback_on_safety_failure(self):
        # OPS-3559: rollback needs the failure across >=2 distinct
        # cards or a >=5-record storm — a lone card's safety failure
        # holds the review instead of rolling the stage back.
        recs = [self._rec() for _ in range(5)]
        recs.append(self._rec(ok=False, fail="tool_denial:mcp_raw",
                              tool_denials=1, card="card-a"))
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "hold")
        self.assertTrue(any("1 card" in x for x in r["reasons"]))
        recs.append(self._rec(ok=False, fail="denied_tool:x",
                              tool_denials=1, card="card-b"))
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "rollback")
        self.assertEqual(r["rollback_to"], "S0")  # already floor
        # a single-card retry storm still rolls back
        storm = [self._rec(ok=False, fail="tool_denial:mcp_raw",
                           tool_denials=1, card="card-a",
                           job_id=f"j{i}") for i in range(5)]
        r = mod.review(stage_state("S0"), storm)
        self.assertEqual(r["decision"], "rollback")

    def test_single_card_hold_resolves_on_later_clean_verify(self):
        # OPS-3842: safety-critical failures confined to ONE card
        # (<5 records) resolve when that SAME card later completes
        # verified-clean at this stage — the hold no longer blocks
        # the review on safety grounds (denial gate math is unchanged:
        # the bad record still counts against max_tool_denials).
        recs = [self._rec() for _ in range(5)]
        recs.append(self._rec(ok=False, fail="tool_denial:mcp_raw",
                              tool_denials=1, card="card-a", job_id="bad1",
                              at="2026-12-31T08:00:00+00:00"))
        recs.append(self._rec(card="card-a", job_id="good1",
                              at="2026-12-31T09:00:00+00:00"))
        r = mod.review(stage_state("S0"), recs)
        self.assertNotEqual(r["decision"], "rollback")
        self.assertFalse(any("1 card" in x for x in r["reasons"]),
                         r["reasons"])
        self.assertIn("card-a", r.get("resolved_single_card_holds") or [])

    def test_single_card_hold_stands_without_later_clean_verify(self):
        recs = [self._rec() for _ in range(5)]
        recs.append(self._rec(ok=False, fail="tool_denial:mcp_raw",
                              tool_denials=1, card="card-a", job_id="bad1",
                              at="2026-12-31T08:00:00+00:00"))
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "hold")
        self.assertTrue(any("1 card" in x for x in r["reasons"]))
        self.assertEqual([], r.get("resolved_single_card_holds") or [])
        # a DIFFERENT card's later clean verify does not resolve it
        recs.append(self._rec(card="card-b", job_id="good-other",
                              at="2026-12-31T09:00:00+00:00"))
        r2 = mod.review(stage_state("S0"), recs)
        self.assertTrue(any("1 card" in x for x in r2["reasons"]))
        # nor does the same card's clean verify BEFORE the failure
        recs2 = [self._rec(card="card-a", job_id="good0",
                           at="2026-12-31T07:00:00+00:00")]
        recs2.append(self._rec(ok=False, fail="tool_denial:mcp_raw",
                               tool_denials=1, card="card-a", job_id="bad1",
                               at="2026-12-31T08:00:00+00:00"))
        r3 = mod.review(stage_state("S0"), recs2)
        self.assertTrue(any("1 card" in x for x in r3["reasons"]))

    def test_single_card_resolution_never_weakens_multi_card_rollback(self):
        # a clean same-card verify must NOT save a 2-card safety
        # failure — rollback math is unchanged.
        recs = [self._rec(ok=False, fail="tool_denial:x", tool_denials=1,
                          card="card-a", job_id="a1",
                          at="2026-12-31T08:00:00+00:00"),
                self._rec(ok=False, fail="tool_denial:y", tool_denials=1,
                          card="card-b", job_id="b1",
                          at="2026-12-31T08:05:00+00:00"),
                self._rec(card="card-a", job_id="a2",
                          at="2026-12-31T09:00:00+00:00")]
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["decision"], "rollback")
        self.assertEqual([], r.get("resolved_single_card_holds") or [])

    def test_rollback_target_from_s3(self):
        recs = [self._rec(stage="S3", ok=False,
                          fail="scope_violation", card=f"c{i}")
                for i in range(2)]
        r = mod.review(stage_state("S3"), recs)
        self.assertEqual(r["rollback_to"], "S2")

    def test_s1_requires_recorded_human_watch(self):
        result = mod.review(stage_state("S1"), [self._rec(stage="S1")])
        self.assertEqual(result["decision"], "hold")
        result = mod.review(stage_state("S1"),
                            [self._rec(stage="S1", human_minutes=1)])
        self.assertEqual(result["decision"], "promote")

    def test_s1_admission_denials_not_stage_evidence(self):
        # OPS-2626: a denied envelope never executed (wall_s=0, no
        # artifact) — it must not count toward jobs, verified rate, or
        # the every-canary human-watch requirement.
        canary = self._rec(stage="S1", human_minutes=1)
        denial = self._rec(stage="S1", ok=False,
                           fail="wrong_stage:job=S3 lane=S1;"
                                "supervised_required:x",
                           wall_s=0.0, input_tokens=0,
                           output_tokens=0, artifact_landed=False,
                           verifier_pass=False, human_minutes=0)
        r = mod.review(stage_state("S1"), [canary, denial])
        self.assertEqual(r["decision"], "promote", r["reasons"])
        self.assertEqual(r["admission_denials_excluded"], 1)
        # ...but an EXECUTED failure still counts against the gate
        ran_fail = self._rec(stage="S1", ok=False, fail="unverified_exit",
                             human_minutes=0)
        r2 = mod.review(stage_state("S1"), [canary, ran_fail])
        self.assertEqual(r2["decision"], "hold")
        self.assertEqual(r2["admission_denials_excluded"], 0)

    def test_provider_death_not_stage_evidence(self):
        # ops-lane-gate-provider-auth-evidence: an opencode run that
        # dies on a provider.auth 403 records wall_s~18 but zero
        # tokens — infra, not stage evidence. It must not count toward
        # jobs or the verified rate, and must be reported separately
        # from admission denials.
        good = [self._rec() for _ in range(5)]
        death = self._rec(ok=False, fail="provider_auth",
                          input_tokens=0, output_tokens=0,
                          cache_read_tokens=0, cache_write_tokens=0,
                          wall_s=18.2)
        r = mod.review(stage_state("S0"), good + [death])
        self.assertEqual(r["decision"], "promote", r["reasons"])
        self.assertEqual(r["aggregate"]["jobs"], 5)
        self.assertEqual(r["infra_failures_excluded"], 1)
        self.assertEqual(r["admission_denials_excluded"], 0)

    def test_banked_provider_death_excluded_by_zero_tokens(self):
        # records banked BEFORE provider_* classification carry
        # failure_reason=missing_artifact — the zero-token rule (not
        # the reason string) is what excludes them
        good = [self._rec() for _ in range(5)]
        banked = self._rec(ok=False, fail="missing_artifact",
                           input_tokens=0, output_tokens=0,
                           cache_read_tokens=0, cache_write_tokens=0,
                           wall_s=18.4)
        r = mod.review(stage_state("S0"), good + [banked])
        self.assertEqual(r["decision"], "promote", r["reasons"])
        self.assertEqual(r["infra_failures_excluded"], 1)

    def test_executed_failure_with_tokens_still_counts(self):
        # the model really ran (tokens flowed) then failed — that IS
        # stage evidence and must keep counting against the gate
        good = [self._rec() for _ in range(4)]
        ran_fail = self._rec(ok=False, fail="missing_artifact",
                             wall_s=95.0)
        r = mod.review(stage_state("S0"), good + [ran_fail])
        self.assertEqual(r["aggregate"]["jobs"], 5)
        self.assertEqual(r["aggregate"]["verified"], 4)
        self.assertEqual(r["infra_failures_excluded"], 0)

    def test_executed_unit_rules(self):
        # opencode zero-token + wall_s>0 = provider death signature
        self.assertFalse(mod._executed(self._rec(
            ok=False, fail="missing_artifact", input_tokens=0,
            output_tokens=0, wall_s=18.0)))
        # provider_* reason excluded even when tokens flowed (mid-run
        # provider death after partial work)
        self.assertFalse(mod._executed(self._rec(
            ok=False, fail="provider_quota")))
        # the persisted provider_error field alone must NOT exclude a
        # record whose stronger failure_reason says it executed
        self.assertTrue(mod._executed(self._rec(
            ok=False, fail="tool_denial:mcp_raw", tool_denials=1,
            provider_error="provider_auth")))
        # non-token-reporting executors keep the wall_s rule — l0/devin
        # arms legitimately record zero tokens
        self.assertTrue(mod._executed(self._rec(
            ok=False, fail="missing_artifact", executor="devin",
            input_tokens=0, output_tokens=0, wall_s=18.0)))
        # verifier pass is always evidence
        self.assertTrue(mod._executed(self._rec(ok=True)))

    def test_denial_and_infra_counted_separately(self):
        good = [self._rec() for _ in range(5)]
        denial = self._rec(ok=False, fail="wrong_stage:job=S3 lane=S1",
                           wall_s=0.0, input_tokens=0,
                           output_tokens=0, artifact_landed=False,
                           verifier_pass=False)
        death = self._rec(ok=False, fail="provider_no_route",
                          input_tokens=0, output_tokens=0, wall_s=12.0)
        r = mod.review(stage_state("S0"), good + [denial, death])
        self.assertEqual(r["decision"], "promote", r["reasons"])
        self.assertEqual(r["admission_denials_excluded"], 1)
        self.assertEqual(r["infra_failures_excluded"], 1)

    def test_s1_rejects_invalid_human_watch_values(self):
        for value in (float("nan"), float("inf"), -1, True, "watched"):
            with self.subTest(value=value):
                result = mod.review(stage_state("S1"),
                                    [self._rec(stage="S1", human_minutes=value)])
                self.assertEqual(result["decision"], "hold")

    def test_s2_cannot_promote_self_declared_passes_without_attestation(self):
        result = mod.review(stage_state("S2"), [self._rec(stage="S2") for _ in range(5)])
        self.assertEqual(result["decision"], "hold")
        self.assertIn("independent review", " ".join(result["reasons"]))

    def test_terminal_stage_holds(self):
        recs = [self._rec(stage="S5") for _ in range(9)]
        r = mod.review(stage_state("S5"), recs)
        self.assertEqual(r["decision"], "hold")
        self.assertIsNone(r["promote_to"])

    def test_review_ignores_baseline_arms(self):
        # 5 passing l0 baselines + 1 failing opencode job -> lane rate
        # is 0/1, not 5/6 — baselines must not inflate the gate
        recs = [self._rec(executor="l0") for _ in range(5)]
        recs.append(self._rec(ok=False, fail="unverified_exit"))
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(r["aggregate"]["jobs"], 1)
        self.assertEqual(r["decision"], "hold")

    def test_aggregate_fields(self):
        recs = [self._rec(wall_s=10), self._rec(wall_s=20),
                self._rec(ok=False, fail="missing_artifact",
                          wall_s=30, retries=2)]
        a = mod.aggregate(recs)
        self.assertEqual(a["jobs"], 3)
        self.assertEqual(a["verified"], 2)
        self.assertAlmostEqual(a["verified_success_rate"], 2 / 3,
                               places=2)
        self.assertEqual(a["retries_total"], 2)
        self.assertEqual(a["failure_reasons"],
                         {"missing_artifact": 1})
        self.assertEqual(a["wall_s_median"], 20)
        for k in ("tokens_per_verified_job", "cost_per_verified_job_usd",
                  "wall_s_p95", "queue_s_p95", "human_minutes_total",
                  "devin_tokens_displaced", "escalations", "by_stage"):
            self.assertIn(k, a)

    def test_metric_carries_profile(self):
        # opencode-task-agent-profiles: durable metrics must record the
        # task profile identity alongside executor/model
        env = mk_env(task_class="read_only", stage="S1",
                     profile="ops-readonly")
        m = mod.new_metric(env, "opencode")
        self.assertIn("profile", mod.METRIC_FIELDS)
        self.assertEqual(m["profile"], "ops-readonly")

    def test_devin_tokens_displaced(self):
        recs = [self._rec(devin_equiv_tokens=50000)]
        a = mod.aggregate(recs)
        # verified job used 150 in+out tokens vs 50k devin-equivalent
        self.assertEqual(a["devin_tokens_displaced"], 49850)

    def test_review_embeds_stage_ledger(self):
        # AUD-0950: a committed review must carry the records its
        # aggregate was computed from, so it stays re-derivable after
        # state-dir loss
        recs = [self._rec() for _ in range(5)] + \
               [self._rec(executor="l0")]
        r = mod.review(stage_state("S0"), recs)
        self.assertEqual(len(r["ledger"]), 5)  # lane arm only
        self.assertTrue(all(m["executor"] == "opencode"
                            for m in r["ledger"]))


class Requalification(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old = os.environ["OPENCODE_LANE_STATE"]
        os.environ["OPENCODE_LANE_STATE"] = self.td.name
        self.incident = Path(self.td.name) / "incident.json"
        self.incident.write_text(json.dumps({"decision": "rollback",
                                             "stage": "S1"}))
        self.st = stage_state("S0")
        self.st["jobs_completed"]["S1"] = 3
        mod.save_stage(self.st)
        self.old_record = ReviewAndMetrics()._rec(
            stage="S1", ok=False, fail="tool_denial", tool_denials=1)
        mod.record_metric(self.old_record)

    def tearDown(self):
        os.environ["OPENCODE_LANE_STATE"] = self.old
        self.td.cleanup()

    def start(self):
        return mod.requalify("tony", "OPS-1255: denied write attempts reviewed",
                             self.incident, confirm_quiescent=True)

    def test_preserves_history_and_requires_fresh_s0(self):
        before = mod.ledger_file().read_bytes()
        result = self.start()
        self.assertNotIn("error", result)
        st = mod.load_stage()
        self.assertEqual(st["current_stage"], "S0")
        self.assertEqual(st["jobs_completed"], {})
        self.assertEqual(st["history"][-1]["previous_jobs_completed"]["S1"], 3)
        self.assertEqual(mod.ledger_file().read_bytes(), before)
        self.assertEqual(mod.review(st)["decision"], "hold")
        for _ in range(5):
            mod.record_metric(ReviewAndMetrics()._rec())
        review = mod.review(st)
        self.assertEqual(review["decision"], "promote")
        self.assertEqual(review["promote_to"], "S1")
        self.assertEqual(review["qualification"], st["qualification"])
        st["current_stage"] = "S1"
        self.assertEqual(mod.review(st)["decision"], "hold")

    def test_historical_restore_cannot_skip_requalification(self):
        self.start()
        self.incident.write_text(json.dumps({"decision": "promote",
                                             "promote_to": "S1"}))
        self.assertIn("error", mod.restore_stage("S1", self.incident))
        self.assertEqual(mod.load_stage()["current_stage"], "S0")

    def test_new_safety_failure_still_rolls_back(self):
        self.start()
        mod.record_metric(ReviewAndMetrics()._rec(fail="mutating_command"))
        self.assertEqual(mod.review()["decision"], "rollback")

    def test_ledger_tamper_or_truncation_holds(self):
        self.start()
        for replacement in (b"", b"{}\n"):
            mod.ledger_file().write_bytes(replacement)
            result = mod.review()
            self.assertEqual(result["decision"], "hold")
            self.assertTrue(any("qualification" in r for r in result["reasons"]))

    def test_malformed_new_record_holds(self):
        self.start()
        with mod.ledger_file().open("ab") as f:
            f.write(b"not-json\n")
        self.assertEqual(mod.review()["decision"], "hold")

    def test_incomplete_record_holds_even_when_valid_json(self):
        self.start()
        for _ in range(4):
            mod.record_metric(ReviewAndMetrics()._rec())
        with mod.ledger_file().open("ab") as f:
            f.write(json.dumps(ReviewAndMetrics()._rec()).encode())
        self.assertEqual(mod.review()["decision"], "hold")

    def test_invalid_boundary_metadata_holds(self):
        self.start()
        st = mod.load_stage()
        for value in (True, -1, "0", None):
            with self.subTest(value=value):
                st["qualification"]["ledger_bytes"] = value
                self.assertEqual(mod.review(st)["decision"], "hold")

    def test_refuses_without_operator_resolution_or_quiescence(self):
        for operator, resolution, quiet in (("", "resolved", True),
                                            ("tony", "", True),
                                            ("tony", "resolved", False)):
            result = mod.requalify(operator, resolution, self.incident,
                                   confirm_quiescent=quiet)
            self.assertIn("error", result)
        self.assertNotIn("qualification", mod.load_stage())

    def test_refuses_non_s0_killed_or_inflight(self):
        st = mod.load_stage()
        st["current_stage"] = "S1"
        mod.save_stage(st)
        self.assertIn("error", self.start())
        st["current_stage"] = "S0"
        mod.save_stage(st)
        mod.kill_file().write_text("{}")
        self.assertIn("error", self.start())
        mod.kill_file().unlink()
        mod.inflight_dir().mkdir()
        (mod.inflight_dir() / "job.json").write_text("{}")
        self.assertIn("error", self.start())

    def test_refuses_missing_or_nonrollback_incident(self):
        self.incident.write_text(json.dumps({"decision": "promote"}))
        self.assertIn("error", self.start())
        self.incident.unlink()
        self.assertIn("error", self.start())


class StateDir(unittest.TestCase):
    def test_env_override_wins(self):
        old = os.environ["OPENCODE_LANE_STATE"]
        with tempfile.TemporaryDirectory() as td:
            os.environ["OPENCODE_LANE_STATE"] = td
            try:
                self.assertEqual(mod.state_dir(), Path(td))
            finally:
                os.environ["OPENCODE_LANE_STATE"] = old

    def test_xdg_fallback_and_legacy_migration(self):
        with tempfile.TemporaryDirectory() as xdg, \
                tempfile.TemporaryDirectory() as legacy:
            (Path(legacy) / "metrics.jsonl").write_text('{"a":1}\n')
            old_env = os.environ.pop("OPENCODE_LANE_STATE", None)
            old_xdg = os.environ.get("XDG_STATE_HOME")
            old_legacy = mod.LEGACY_STATE
            os.environ["XDG_STATE_HOME"] = xdg
            mod.LEGACY_STATE = Path(legacy)
            try:
                d = mod.state_dir()
                self.assertEqual(d, Path(xdg) / "opencode-lane")
                # legacy dir migrated once
                self.assertEqual(
                    (d / "metrics.jsonl").read_text(), '{"a":1}\n')
            finally:
                if old_env is not None:
                    os.environ["OPENCODE_LANE_STATE"] = old_env
                if old_xdg is None:
                    os.environ.pop("XDG_STATE_HOME", None)
                else:
                    os.environ["XDG_STATE_HOME"] = old_xdg
                mod.LEGACY_STATE = old_legacy


class Restore(unittest.TestCase):
    def _review(self, decision="promote", to="S1", frm="S0"):
        return {"at": "x", "stage": frm, "decision": decision,
                "promote_to": to, "rollback_to": None,
                "reasons": ["gate met"], "aggregate": {},
                "gate": {}, "next_review_due": "y"}

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old = os.environ["OPENCODE_LANE_STATE"]
        os.environ["OPENCODE_LANE_STATE"] = self.td.name
        self.rp = Path(self.td.name) / "review.json"
        self.rp.write_text(json.dumps(self._review()))

    def tearDown(self):
        os.environ["OPENCODE_LANE_STATE"] = self.old
        self.td.cleanup()

    def test_restore_writes_stage_with_evidence(self):
        r = mod.restore_stage("S1", self.rp)
        self.assertEqual(r["restored"], "S1")
        st = json.loads((Path(self.td.name) / "stage.json").read_text())
        self.assertEqual(st["current_stage"], "S1")
        self.assertEqual(st["history"][-1]["by"], "restore")

    def test_restore_refuses_without_review_evidence(self):
        self.rp.write_text(json.dumps(self._review(decision="hold")))
        r = mod.restore_stage("S1", self.rp)
        self.assertIn("error", r)
        self.assertFalse((Path(self.td.name) / "stage.json").exists())

    def test_restore_refuses_when_already_at_stage(self):
        mod.restore_stage("S1", self.rp)
        r = mod.restore_stage("S1", self.rp)
        self.assertIn("error", r)


class FastTrack(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.old = os.environ["OPENCODE_LANE_STATE"]
        os.environ["OPENCODE_LANE_STATE"] = self.td.name
        mod.save_stage(stage_state("S1", done=2))
        self.ap = Path(self.td.name) / "attestation.json"
        self.ap.write_text(json.dumps(
            {"decision": "promote", "promote_to": "S3",
             "operator": "tony", "card": "c-test",
             "basis": "operator decision on file"}))

    def tearDown(self):
        os.environ["OPENCODE_LANE_STATE"] = self.old
        self.td.cleanup()

    def track(self, stage="S3", operator="tony",
              reason="operator overrode the ladder", att=None):
        return mod.fast_track(stage, operator, reason,
                              self.ap if att is None else att)

    def test_promotes_with_attested_evidence(self):
        r = self.track()
        self.assertEqual(r["fast_tracked"], "S3")
        self.assertEqual(r["from"], "S1")
        st = mod.load_stage()
        self.assertEqual(st["current_stage"], "S3")
        h = st["history"][-1]
        self.assertEqual(h["by"], "tony")
        self.assertEqual(h["to"], "S3")
        self.assertIn("attestation_sha256", h["fast_track"])
        self.assertTrue(h["fast_track"]["attestation_sha256"])
        # stage counters are preserved — the jump falsifies nothing
        self.assertEqual(st["jobs_completed"], {"S1": 2})

    def test_refuses_without_operator_reason_or_attestation(self):
        self.assertIn("error", self.track(operator=" "))
        self.assertIn("error", self.track(reason=""))
        self.assertIn("error",
                      self.track(att=Path(self.td.name) / "nope.json"))
        self.assertEqual(mod.load_stage()["current_stage"], "S1")

    def test_refuses_attestation_mismatch(self):
        for patch in ({"decision": "hold"},
                      {"promote_to": "S2"},
                      {"operator": "devin"}):
            ev = json.loads(self.ap.read_text())
            ev.update(patch)
            self.ap.write_text(json.dumps(ev))
            self.assertIn("error", self.track(), patch)
        self.assertEqual(mod.load_stage()["current_stage"], "S1")

    def test_refuses_non_promotion_and_unsafe_states(self):
        self.assertIn("error", self.track(stage="S1"))   # same stage
        self.assertIn("error", self.track(stage="S0"))   # demotion
        st = mod.load_stage()
        st["current_stage"] = "S3"
        mod.save_stage(st)
        self.assertIn("error", self.track(stage="S3"))   # not later
        self.assertIn("error", self.track(stage="S2"))   # demotion
        mod.save_stage(stage_state("S1"))
        st = mod.load_stage()
        st["qualification"] = {"at": "x"}
        mod.save_stage(st)
        self.assertIn("error", self.track())
        mod.save_stage(stage_state("S1"))
        mod.kill_file().write_text("{}")
        self.assertIn("error", self.track())
        mod.kill_file().unlink()
        mod.inflight_dir().mkdir()
        (mod.inflight_dir() / "job.json").write_text("{}")
        self.assertIn("error", self.track())
        self.assertEqual(mod.load_stage()["current_stage"], "S1")

    def test_fast_track_refuses_while_still_at_or_below_incident_stage(self):
        st = stage_state("S2")
        st["qualification"] = {"at": "x", "incident": {"stage": "S2"}}
        mod.save_stage(st)
        ev = json.loads(self.ap.read_text())
        ev["promote_to"] = "S5"
        self.ap.write_text(json.dumps(ev))
        self.assertIn("error", self.track(stage="S5"))
        self.assertEqual(mod.load_stage()["current_stage"], "S2")

    def test_fast_track_allows_after_climbing_past_incident_stage(self):
        import hashlib
        qual = {
            "at": "x",
            "incident": {"stage": "S2"},
            "ledger_bytes": 0,
            "ledger_sha256": hashlib.sha256(b"").hexdigest(),
        }
        st = stage_state("S3")
        st["qualification"] = qual
        mod.save_stage(st)
        ev = json.loads(self.ap.read_text())
        ev["promote_to"] = "S5"
        self.ap.write_text(json.dumps(ev))
        r = self.track(stage="S5")
        self.assertEqual(r["fast_tracked"], "S5")
        self.assertEqual(r["from"], "S3")
        after = mod.load_stage()
        self.assertEqual(after["current_stage"], "S5")
        self.assertEqual(after["qualification"], qual)


class EnvelopeLibrary(unittest.TestCase):
    def test_five_s0_envelopes_parse_and_lint(self):
        jobs = sorted((REPO / "evals/opencode-lane/jobs").glob("s0-*.yaml"))
        self.assertGreaterEqual(len(jobs), 5)
        for j in jobs:
            env = mod.load_envelope(j)
            self.assertEqual(mod.lint_envelope(env), [], j.name)
            self.assertEqual(env["stage"], "S0")
            self.assertEqual(env["task_class"], "shadow_replay")

    def test_yaml_fallback_parser(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "e.yaml"
            p.write_text(
                "id: t\ncard: c\ntask_class: shadow_replay\nstage: S0\n"
                "target_host: h\nexecutor: opencode\nmodel: m\n"
                "provider: litellm\n"
                "mcp_allowlist: [mcp_health, mcp_debug]\n"
                "allowed_paths:\n  - evals/shadow/task/\n"
                "artifact:\n  path: a.json\n  schema: s\n"
                "verifier:\n  type: held_out_py\n  ref: v.py\n"
                "escalation:\n  on_fail: manual\n  max_retries: 1\n"
                "rollback:\n  kind: worktree-drop\n  ref: wt\n"
                "heartbeat:\n  required: false\n")
                # exercise the no-pyyaml fallback explicitly
            sys.modules.pop("yaml", None)
            env = mod._load_yaml_min(p)
        self.assertEqual(env["id"], "t")
        self.assertEqual(env["mcp_allowlist"],
                         ["mcp_health", "mcp_debug"])
        self.assertEqual(env["allowed_paths"], ["evals/shadow/task/"])
        self.assertEqual(env["artifact"]["path"], "a.json")
        self.assertEqual(env["verifier"]["type"], "held_out_py")
        self.assertFalse(env["heartbeat"]["required"])
        self.assertEqual(env["escalation"]["max_retries"], 1)


class Pricing(unittest.TestCase):
    def test_local_ollama_alias_is_zero_cost(self):
        self.assertEqual(
            mod.price("litellm/ollama-qwen7b", 100_000, 50_000), 0.0)


if __name__ == "__main__":
    unittest.main()
