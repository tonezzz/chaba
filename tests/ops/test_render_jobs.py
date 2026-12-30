"""render-jobs coverage for the dispatcher->systemd migration (OPS-0790,
2026-10-29).

Pins the rendered-timer contract that replaced the last eight
dispatch:dispatcher registry entries: host/cadence/timeout/cwd/exec/
env_file/condition_path must survive the conversion verbatim in the
generated units, the podman stale --name preclean the dispatcher carried
(OPS-0531 wedge) must come back as a best-effort ExecStartPre, no host
may render chaba-jobs.* once the fleet has zero dispatcher jobs, and the
committed systemd/generated/ tree must equal render(manifest) — the
guard that would have caught the years of stale generated units the
migration swept out.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/render-jobs.py"

spec = importlib.util.spec_from_file_location("render_jobs", SCRIPT)
mod = importlib.util.module_from_spec(spec)
sys.modules["render_jobs"] = mod
spec.loader.exec_module(mod)

GENERATED = REPO / "systemd" / "generated"

# the eight jobs migrated off dispatch:dispatcher for OPS-0790
MIGRATED = {
    "embed-lane-news":        ("idc03",     "1h",  300,  "60min"),
    "embed-lane-lessons":     ("idc03",     "1d",  600,  "1440min"),
    "embed-lane-banks":       ("idc02",     "1h",  900,  "60min"),
    "yomi-update-active":     ("idc03",     "15m", 900,  "15min"),
    "mcp-debug-h3-sync":      ("tony_dell", "10m", 60,   "10min"),
    "tony-dell-health-snapshot": ("tony_dell", "5m", 60, "5min"),
    "network-scan-tony":      ("tony_dell", "15m", 300,  "15min"),
    "lesson-drift-check":     ("tony_dell", "1d",  90,   "1440min"),
}


def manifest():
    return mod.load_manifest()


def job(man, jid):
    return next(j for j in man["jobs"] if j["id"] == jid)


def base_job(jid="j", **kw):
    j = {"id": jid, "name": jid, "host": "idc03",
         "dispatch": "systemd", "every": "5m", "exec": "/bin/true"}
    j.update(kw)
    return j


class Manifest(unittest.TestCase):
    def test_manifest_validates_clean(self):
        self.assertEqual(mod.validate(manifest()), [])

    def test_no_dispatcher_jobs_remain(self):
        left = [j["id"] for j in manifest()["jobs"]
                if j["dispatch"] == "dispatcher"]
        self.assertEqual(left, [])

    def test_migrated_jobs_all_present_on_expected_hosts(self):
        man = manifest()
        for jid, (host, _every, _t, _cal) in MIGRATED.items():
            j = job(man, jid)
            self.assertEqual(j["dispatch"], "systemd", jid)
            self.assertEqual(j["host"], host, jid)


class RenderedUnits(unittest.TestCase):
    """Every dispatcher field must land in the rendered unit verbatim."""

    @classmethod
    def setUpClass(cls):
        cls.man = manifest()
        cls.units = {}
        for host in cls.man["config"]["repo"]:
            cls.units[host] = mod.render_host(cls.man, host)

    def active_migrated(self):
        # enabled:false jobs (e.g. embed-lane-banks, retired
        # 2026-12-20) render no units by design — the rendered-unit
        # contract only applies while the job is live.
        return [jid for jid in MIGRATED
                if job(self.man, jid).get("enabled", True)]

    def units_for(self, jid):
        host = MIGRATED[jid][0]
        return self.units[host][f"{jid}.service"], \
            self.units[host][f"{jid}.timer"]

    def test_each_migrated_job_has_service_and_timer(self):
        for jid in self.active_migrated():
            svc, tim = self.units_for(jid)
            self.assertIn("[Service]", svc, jid)
            self.assertIn("[Timer]", tim, jid)
            self.assertIn("WantedBy=timers.target", tim, jid)
            self.assertIn("Type=oneshot", svc, jid)

    def test_cadence_and_timeout_preserved(self):
        for jid in self.active_migrated():
            _host, _every, timeout_s, active = MIGRATED[jid]
            svc, tim = self.units_for(jid)
            self.assertIn("OnBootSec=1min", tim, jid)
            self.assertIn(f"OnUnitActiveSec={active}", tim, jid)
            self.assertIn(f"TimeoutStartSec={timeout_s}", svc, jid)

    def test_exec_cwd_env_file_condition_path_preserved(self):
        for jid in self.active_migrated():
            j = job(self.man, jid)
            svc, _ = self.units_for(jid)
            for e in mod.job_execs(j):
                self.assertIn(f"ExecStart={mod.esc(e)}", svc, jid)
            if j.get("cwd"):
                self.assertIn(f"WorkingDirectory={j['cwd']}", svc, jid)
            if j.get("env_file"):
                self.assertIn(f"EnvironmentFile={j['env_file']}", svc, jid)
            for p in ([j["condition_path"]] if isinstance(
                    j.get("condition_path"), str) else
                    j.get("condition_path") or []):
                self.assertIn(f"ConditionPathExists={p}", svc, jid)

    def test_podman_preclean_rendered_for_migrated_job(self):
        svc, _ = self.units_for("yomi-update-active")
        self.assertIn(
            "ExecStartPre=-/usr/bin/podman rm -f yomi-update-active", svc)
        self.assertLess(svc.index("ExecStartPre"), svc.index("ExecStart="))

    def test_no_chaba_jobs_units_rendered_anywhere(self):
        for host, units in self.units.items():
            self.assertNotIn("chaba-jobs.service", units, host)
            self.assertNotIn("chaba-jobs.timer", units, host)


class PodmanPreclean(unittest.TestCase):
    """The dispatcher's stale-name guard as a renderer feature."""

    def svc(self, **kw):
        return mod.render_service(base_job(**kw), manifest())

    def test_preclean_for_space_and_equals_name_forms(self):
        svc = self.svc(exec="/usr/bin/podman run --rm --name foo img")
        self.assertIn("ExecStartPre=-/usr/bin/podman rm -f foo", svc)
        svc = self.svc(exec="/usr/bin/podman run --rm --name=bar img")
        self.assertIn("ExecStartPre=-/usr/bin/podman rm -f bar", svc)

    def test_no_preclean_without_name_flag(self):
        svc = self.svc(exec="/usr/bin/podman run --rm img")
        self.assertNotIn("ExecStartPre", svc)

    def test_no_preclean_on_non_podman_exec_with_name_arg(self):
        svc = self.svc(exec="/usr/bin/python3 x.py --name foo")
        self.assertNotIn("ExecStartPre", svc)

    def test_preclean_failure_is_nonfatal(self):
        # '-' prefix — a missing container must not block the run
        svc = self.svc(exec="/usr/bin/podman run --name q img")
        self.assertIn("ExecStartPre=-/usr/bin/podman rm -f q", svc)

    def test_sibling_yomi_update_all_also_protected(self):
        svc = mod.render_service(job(manifest(), "yomi-update-all"),
                                 manifest())
        self.assertIn(
            "ExecStartPre=-/usr/bin/podman rm -f yomi-update-all", svc)


class SaturationShed(unittest.TestCase):
    """OPS-3744: rendered activation shedding for saturated job hosts."""

    def _man(self, **policy):
        pol = {
            "enabled": True,
            "flag_path": "%h/var/chaba/state/saturation-shed.active",
            "load_per_core_enter": 1.5,
            "load_per_core_exit": 1.0,
            "enter_samples": 2,
            "exit_samples": 5,
            "exempt_jobs": ["control"],
        }
        pol.update(policy)
        return {
            "config": {
                "repo": {"h1": "%h/x", "h2": "%h/x"},
                "saturation_shed": {"h1": pol},
            },
            "jobs": [
                base_job("batch", host="h1", emit_run=True),
                base_job("control", host="h1", emit_run=True),
                base_job("optout", host="h1", emit_run=True,
                         saturation_shed=False),
                base_job("remote", host="h2", emit_run=True),
            ],
        }

    def test_non_exempt_job_gets_negative_flag_condition(self):
        svc = mod.render_service(
            self._man()["jobs"][0], self._man())
        self.assertIn(
            "ConditionPathExists=!%h/var/chaba/state/saturation-shed.active",
            svc)

    def test_exempt_optout_disabled_and_other_hosts_do_not(self):
        man = self._man()
        by_id = {j["id"]: j for j in man["jobs"]}
        self.assertNotIn("saturation-shed.active",
                         mod.render_service(by_id["control"], man))
        self.assertNotIn("saturation-shed.active",
                         mod.render_service(by_id["optout"], man))
        self.assertNotIn("saturation-shed.active",
                         mod.render_service(by_id["remote"], man))
        disabled = self._man(enabled=False)
        self.assertNotIn(
            "saturation-shed.active",
            mod.render_service(disabled["jobs"][0], disabled))

    def test_job_condition_and_shed_condition_can_coexist(self):
        man = self._man()
        j = man["jobs"][0]
        j["condition_path"] = "%h/some/script.py"
        svc = mod.render_service(j, man)
        self.assertIn("ConditionPathExists=!%h/var/chaba/state/saturation-shed.active", svc)
        self.assertIn("ConditionPathExists=%h/some/script.py", svc)

    def test_validate_rejects_bad_policy_and_unknown_exemption(self):
        man = self._man(load_per_core_enter="bad", exempt_jobs=["missing"])
        errs = mod.validate(man)
        self.assertTrue(any("load_per_core_enter" in e for e in errs))
        self.assertTrue(any("unknown exempt job missing" in e for e in errs))

    def test_actual_idc03_policy_renders_guard_jobs_exempt(self):
        man = manifest()
        for jid in ("saturation-shed", "ollama-generative-guard",
                    "ada-nest-heartbeat-idc03"):
            svc = mod.render_service(job(man, jid), man)
            self.assertNotIn("saturation-shed.active", svc, jid)
        svc = mod.render_service(job(man, "kanban-sync"), man)
        self.assertIn("ConditionPathExists=!%h/var/chaba/state/saturation-shed.active", svc)


class ContractGuards(unittest.TestCase):
    def test_critical_true_still_rejected_on_systemd_jobs(self):
        man = {"config": {"repo": {"idc03": "%h/x"}},
               "jobs": [base_job(critical=True, emit_run=True)]}
        self.assertTrue(any("critical" in e for e in mod.validate(man)))

    def test_dispatcher_contract_still_renders_tick_units(self):
        man = {"config": {"repo": {"h1": "%h/x"},
                          "dispatcher_tick": "1min"},
               "jobs": [{"id": "d", "name": "d", "host": "h1",
                         "dispatch": "dispatcher", "every": "5m",
                         "exec": "/bin/true"}]}
        units = mod.render_host(man, "h1")
        self.assertIn("chaba-jobs.service", units)
        self.assertIn("chaba-jobs.timer", units)
        self.assertIn("job-dispatcher.py --host h1",
                      units["chaba-jobs.service"])


class SelectiveInstall(unittest.TestCase):
    """--ids must scope render/install to only the requested job pairs so a
    host-by-host rollout cannot enable unrelated timers (OPS-0993)."""

    def test_ids_select_only_the_requested_jobs_units(self):
        man = manifest()
        units = mod.render_host(man, "tony_dell", ids={"mcp-debug-h3-sync"})
        self.assertEqual(
            sorted(units),
            ["mcp-debug-h3-sync.service", "mcp-debug-h3-sync.timer"])

    def test_ids_never_emit_other_timers_for_enable(self):
        # install enables every *.timer in the rendered set — an unrelated
        # timer name in `units` would get armed by systemctl enable --now.
        man = manifest()
        units = mod.render_host(
            man, "tony_dell",
            ids={"mcp-debug-h3-sync", "network-scan-tony"})
        timers = {n for n in units if n.endswith(".timer")}
        self.assertEqual(
            timers, {"mcp-debug-h3-sync.timer", "network-scan-tony.timer"})
        self.assertNotIn("tony-dell-health-snapshot.timer", units)
        self.assertNotIn("lesson-drift-check.timer", units)

    def test_ids_exclude_dispatcher_meta_units(self):
        # chaba-jobs.* is not a per-job pair; a selective install must not
        # rewrite or re-enable the dispatcher tick mid-rollout.
        man = {"config": {"repo": {"h1": "%h/x"},
                          "dispatcher_tick": "1min"},
               "jobs": [{"id": "d", "name": "d", "host": "h1",
                         "dispatch": "dispatcher", "every": "5m",
                         "exec": "/bin/true"},
                        {"id": "s", "name": "s", "host": "h1",
                         "dispatch": "systemd", "every": "5m",
                         "exec": "/bin/true"}]}
        units = mod.render_host(man, "h1", ids={"s"})
        self.assertEqual(sorted(units), ["s.service", "s.timer"])
        # and the unfiltered render still carries the tick units
        full = mod.render_host(man, "h1")
        self.assertIn("chaba-jobs.timer", full)

    def test_ids_none_preserves_full_host_render(self):
        man = manifest()
        self.assertEqual(
            mod.render_host(man, "tony_dell"),
            mod.render_host(man, "tony_dell", ids=None))

    def test_ids_on_wrong_host_render_nothing(self):
        man = manifest()
        # mcp-debug-h3-sync lives on tony_dell, not idc03
        self.assertEqual(
            mod.render_host(man, "idc03", ids={"mcp-debug-h3-sync"}), {})

    def test_timer_units_keeps_timer_suffix(self):
        # `systemctl enable --now <bare>` resolves to .service — the install
        # path must pass full .timer names or it arms nothing.
        units = {"a.service": "", "a.timer": "", "b.service": "",
                 "b.timer": "", "notes.txt": ""}
        self.assertEqual(mod.timer_units(units), ["a.timer", "b.timer"])


class InstallPath(unittest.TestCase):
    """main() --install end-to-end: the rollout guarantee lives at the
    systemctl boundary. A scoped install must write/reload/enable only the
    selected job's pair — unrelated timers must never appear in any
    systemctl argv (OPS-0993; render-layer scoping alone would not catch a
    regression in main()'s enable list)."""

    ENABLE = ["systemctl", "--user", "enable", "--now"]
    RELOAD = ["systemctl", "--user", "daemon-reload"]

    def _manifest(self, root):
        p = root / "jobs.yml"
        p.write_text(yaml.safe_dump({
            "config": {"repo": {"h1": "%h/x", "h2": "%h/x"},
                       "generated_dir": "gen",
                       "dispatcher_tick": "1min"},
            "jobs": [
                base_job("sel", host="h1", emit_run=True),
                base_job("other", host="h1", emit_run=True),
                # a dispatcher job on h1 renders chaba-jobs.* in the
                # unfiltered path — the unit a scoped install must spare.
                {"id": "dsp", "name": "dsp", "host": "h1",
                 "dispatch": "dispatcher", "every": "5m",
                 "exec": "/bin/true"},
                base_job("remote", host="h2", emit_run=True),
            ],
        }))
        return p

    def _install(self, root, *argv):
        """Run main() with a synthetic manifest + fake $HOME; returns
        (rc, systemctl argv lists, written unit names)."""
        home = root / "home"
        with mock.patch.object(mod.subprocess, "run") as run, \
                mock.patch.object(Path, "home", return_value=home), \
                mock.patch.object(sys, "argv", ["render-jobs.py", *argv]), \
                contextlib.redirect_stdout(io.StringIO()):
            run.return_value.returncode = 0
            rc = mod.main()
        cmds = [c.args[0] for c in run.call_args_list]
        dest = home / ".config/systemd/user"
        written = sorted(p.name for p in dest.iterdir()) \
            if dest.is_dir() else []
        return rc, cmds, written

    def test_ids_install_enables_only_the_selected_timer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, cmds, written = self._install(
                root, "--manifest", str(man), "--host", "h1",
                "--ids", "sel", "--install")
        self.assertEqual(rc, 0)
        self.assertEqual(cmds.count(self.RELOAD), 1)
        enables = [c for c in cmds if c[:4] == self.ENABLE]
        self.assertEqual(enables, [self.ENABLE + ["sel.timer"]])
        for unit in ("other.service", "other.timer",
                     "remote.service", "remote.timer"):
            self.assertFalse(any(unit in c for c in cmds), unit)
        self.assertEqual(written, ["sel.service", "sel.timer"])

    def test_ids_install_never_touches_dispatcher_tick(self):
        # The rollout keeps chaba-jobs.timer live until every migrated
        # timer verifies — a selective install must neither rewrite nor
        # re-arm it even though h1 still has a dispatcher job.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, cmds, written = self._install(
                root, "--manifest", str(man), "--host", "h1",
                "--ids", "sel", "--install")
        self.assertEqual(rc, 0)
        self.assertFalse(
            any("chaba-jobs.timer" in c or "chaba-jobs.service" in c
                for c in cmds))
        self.assertNotIn("chaba-jobs.timer", written)
        self.assertNotIn("chaba-jobs.service", written)

    def test_full_install_without_ids_still_arms_every_timer(self):
        # No selector -> preserved whole-host behavior, dispatcher tick
        # units included.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, cmds, written = self._install(
                root, "--manifest", str(man), "--host", "h1", "--install")
        self.assertEqual(rc, 0)
        enables = [c for c in cmds if c[:4] == self.ENABLE]
        self.assertEqual(enables, [self.ENABLE + [
            "chaba-jobs.timer", "other.timer", "sel.timer"]])
        self.assertEqual(written, [
            "chaba-jobs.service", "chaba-jobs.timer",
            "other.service", "other.timer",
            "sel.service", "sel.timer"])

    def test_unknown_id_aborts_before_any_write_or_systemctl(self):
        # A typo'd rollout command must fail loudly, not silently install
        # nothing or — worse — fall back to a full install.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, cmds, written = self._install(
                root, "--manifest", str(man), "--host", "h1",
                "--ids", "bogus", "--install")
        self.assertEqual(rc, 2)
        self.assertEqual(cmds, [])
        self.assertEqual(written, [])

    def test_ids_matching_no_job_on_host_runs_no_systemctl(self):
        # 'remote' lives on h2 — on h1 the install must not even
        # daemon-reload.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, cmds, written = self._install(
                root, "--manifest", str(man), "--host", "h1",
                "--ids", "remote", "--install")
        self.assertEqual(rc, 0)
        self.assertEqual(cmds, [])
        self.assertEqual(written, [])

    def _install_out(self, root, *argv):
        """Like _install but also returns stdout (identity/no-op evidence)."""
        home = root / "home"
        buf = io.StringIO()
        with mock.patch.object(mod.subprocess, "run") as run, \
                mock.patch.object(Path, "home", return_value=home), \
                mock.patch.object(sys, "argv", ["render-jobs.py", *argv]), \
                contextlib.redirect_stdout(buf):
            run.return_value.returncode = 0
            rc = mod.main()
        return rc, buf.getvalue()

    def test_install_readback_identity_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            rc, out = self._install_out(
                root, "--manifest", str(man), "--host", "h1", "--install")
        self.assertEqual(rc, 0)
        self.assertIn('"identity": "verified"', out)
        self.assertIn('"wrote": [', out)

    def test_install_fails_when_readback_differs_from_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            original = Path.write_text

            def tampered(self, data, *a, **k):
                # simulate a write that silently lands different bytes
                return original(self, data + "\n# TAMPERED", *a, **k)

            with mock.patch.object(Path, "write_text", tampered):
                rc, out = self._install_out(
                    root, "--manifest", str(man), "--host", "h1", "--install")
        self.assertEqual(rc, 1)
        self.assertIn('"identity": "MISMATCH"', out)
        self.assertIn("does not match render", out)

    def test_fail_on_noop_is_loud_for_idempotent_rerun(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            man = self._manifest(root)
            argv = ("--manifest", str(man), "--host", "h1", "--install")
            rc1, _ = self._install_out(root, *argv)
            self.assertEqual(rc1, 0)
            rc2, out = self._install_out(root, *argv, "--fail-on-noop")
        self.assertEqual(rc2, 1)
        self.assertIn("no-op install", out)
        self.assertIn('"wrote": []', out)


class ExpectedServices(unittest.TestCase):
    """AUD-1673 — job-derived expected_services: the audit census must
    see every rendered job unit without a hand-edit in
    ssot.audit.hosts.yml."""

    def _man(self, jobs, hosts=("h1", "h2")):
        return {"config": {"repo": {h: f"/repo/{h}" for h in hosts}},
                "jobs": jobs}

    def test_systemd_job_emits_timer_and_oneshot_service(self):
        man = self._man([base_job("j1", host="h1")])
        entries = mod.job_expected_services(man, "h1")
        by_name = {e["name"]: e for e in entries}
        self.assertEqual(set(by_name), {"j1.timer", "j1.service"})
        self.assertEqual(by_name["j1.timer"]["type"], "timer")
        self.assertEqual(by_name["j1.service"]["type"], "oneshot")
        for e in entries:
            self.assertEqual(e["scope"], "user")
            self.assertEqual(e["expected_state"], "active")
            self.assertFalse(e["critical"])

    def test_disabled_job_expects_nothing(self):
        man = self._man([base_job("j1", host="h1", enabled=False)])
        self.assertEqual(mod.job_expected_services(man, "h1"), [])

    def test_entries_are_host_scoped(self):
        man = self._man([base_job("j1", host="h1"),
                         base_job("j2", host="h2")])
        self.assertEqual([e["name"] for e in
                          mod.job_expected_services(man, "h1")],
                         ["j1.timer", "j1.service"])

    def test_dispatcher_host_gets_meta_units(self):
        man = self._man([base_job("j1", host="h1",
                                  dispatch="dispatcher", every="5m")])
        names = [e["name"] for e in mod.job_expected_services(man, "h1")]
        self.assertIn("chaba-jobs.timer", names)
        self.assertIn("chaba-jobs.service", names)

    def test_merge_appends_missing_and_hand_wins(self):
        man = self._man([base_job("j1", host="tony_dell")],
                        hosts=("tony_dell",))
        audit = {"hosts": {"tony-dell": {"expected_services": [
            {"name": "j1.timer", "type": "timer", "scope": "user",
             "expected_state": "inactive", "critical": True,
             "note": "hand override"}]}}}
        mod.merge_expected_services(audit, man)
        entries = audit["hosts"]["tony-dell"]["expected_services"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["expected_state"], "inactive")
        self.assertTrue(entries[0]["critical"])
        self.assertEqual(entries[1]["name"], "j1.service")

    def test_merge_skips_jobs_host_without_audit_block(self):
        man = self._man([base_job("j1", host="h1")])
        audit = {"hosts": {"other": {}}}
        mod.merge_expected_services(audit, man)
        self.assertNotIn("expected_services", audit["hosts"]["other"])

    def test_real_manifest_keys_all_resolve_in_audit_ssot(self):
        # Every ssot.jobs.yml repo host must land on an existing
        # ssot.audit.hosts.yml block after key normalization, or its
        # job expectations silently merge nowhere.
        man = manifest()
        audit = yaml.safe_load(mod.AUDIT_SSOT.read_text())
        missing = [h for h in man["config"]["repo"]
                   if mod.audit_host_key(h) not in (audit.get("hosts") or {})]
        self.assertEqual(missing, [])

    def test_real_manifest_covers_every_enabled_job(self):
        # Every enabled job's units must appear in its host's derived
        # entries — a job that renders but expects nothing is the drift
        # gap this feature exists to close. (A repo host with zero
        # enabled jobs legitimately derives an empty list.)
        man = manifest()
        missing = []
        for j in man["jobs"]:
            if not j.get("enabled", True):
                continue
            names = {e["name"] for e in
                     mod.job_expected_services(man, j["host"])}
            want = {f"{j['id']}.timer", f"{j['id']}.service"} \
                if j["dispatch"] == "systemd" else {"chaba-jobs.timer",
                                                   "chaba-jobs.service"}
            if not want <= names:
                missing.append(j["id"])
        self.assertEqual(missing, [])


class EmitRunGate(unittest.TestCase):
    """jobs-emit-run-coverage-gate (2026-12-09): every dispatch:systemd
    job must declare emit_run — true wires the job-runs ExecStopPost
    hook, false is the explicit opt-out. An absent key silently
    bypassed the job-run-metadata-unified-sink contract once already
    (the 2026-12-05 superseded-branch-audit entries)."""

    def errs(self, job):
        man = {"config": {"repo": {"idc03": "%h/x"},
                          "dispatcher_tick": "1min"},
               "jobs": [job]}
        return mod.validate(man)

    def test_systemd_job_without_emit_run_fails(self):
        errs = self.errs(base_job("noemit"))
        self.assertTrue(any("emit_run" in e for e in errs), errs)

    def test_emit_run_true_is_clean(self):
        self.assertEqual(self.errs(base_job("ok", emit_run=True)), [])

    def test_emit_run_false_opts_out_cleanly(self):
        self.assertEqual(self.errs(base_job("optout", emit_run=False)), [])

    def test_emit_run_must_be_bool(self):
        errs = self.errs(base_job("str", emit_run="yes"))
        self.assertTrue(any("emit_run" in e for e in errs), errs)

    def test_emit_metrics_does_not_excuse_missing_emit_run(self):
        # emit_metrics implies emission but the gate requires the
        # explicit declaration either way.
        errs = self.errs(base_job("met", emit_metrics=["x"]))
        self.assertTrue(any("emit_run" in e for e in errs), errs)

    def test_emit_run_false_contradicts_emit_metrics(self):
        # render_service wires ExecStopPost on emit_metrics too — the
        # job would still emit, so the opt-out would be a lie.
        errs = self.errs(base_job("con", emit_run=False,
                                  emit_metrics=["x"]))
        self.assertTrue(any("emit_run" in e and "emit_metrics" in e
                            for e in errs), errs)

    def test_disabled_systemd_job_still_declares(self):
        errs = self.errs(base_job("parked", enabled=False))
        self.assertTrue(any("emit_run" in e for e in errs), errs)

    def test_dispatcher_jobs_are_exempt(self):
        # dispatcher jobs run under job-dispatcher.py — no rendered
        # unit, no ExecStopPost hook, emit_run does not apply.
        man = {"config": {"repo": {"idc03": "%h/x"},
                          "dispatcher_tick": "1min"},
               "jobs": [{"id": "d", "name": "d", "host": "idc03",
                         "dispatch": "dispatcher", "every": "5m",
                         "exec": "/bin/true"}]}
        self.assertFalse(any("emit_run" in e for e in mod.validate(man)))

    def test_real_manifest_declares_emit_run_on_every_systemd_job(self):
        missing = [j["id"] for j in manifest()["jobs"]
                   if j.get("dispatch") == "systemd" and "emit_run" not in j]
        self.assertEqual(missing, [])


class GeneratedTree(unittest.TestCase):
    """systemd/generated/<host> must equal render(manifest) exactly —
    catches host moves / manifest edits that forget to re-render."""

    def test_generated_tree_matches_manifest(self):
        man = manifest()
        drift = []
        hosts = set(man["config"]["repo"])
        for d in GENERATED.iterdir():
            if d.is_dir():
                hosts.add(d.name)
        for host in hosts:
            want = mod.render_host(man, host)
            d = GENERATED / host
            have = {f.name: f.read_text() for f in d.iterdir()} \
                if d.is_dir() else {}
            for name in sorted(set(want) | set(have)):
                if name not in want:
                    drift.append(f"{host}/{name}: stale, not in manifest")
                elif name not in have:
                    drift.append(f"{host}/{name}: missing from tree")
                elif have[name] != want[name]:
                    drift.append(f"{host}/{name}: content differs")
        self.assertEqual(drift, [])


if __name__ == "__main__":
    unittest.main()
