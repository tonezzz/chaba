"""unit-map-drift.py — CI/source guard coverage.

Pins the two contracts that keep a service-unit rename/repoint from
reaching a deploy:

  * static: a deploy-map unit with no repo declaration fails (the stale
    map class behind the 2026-12-14 ada-ha-michael incident);
  * diff: a rename/delete/repoint of a deploy-mapped unit fails unless the
    same PR touches a deploy-map source AND the SSOT.

Everything runs in a throwaway git repo — no hosts, no ssh, no network.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts/ops/unit-map-drift.py"

spec = importlib.util.spec_from_file_location("unit_map_drift", SCRIPT)
umd = importlib.util.module_from_spec(spec)
sys.modules["unit_map_drift"] = umd
spec.loader.exec_module(umd)


def _sh(repo: Path, *args):
    env = {**os.environ,
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, check=True,
                          env=env)


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._seed()

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rel: str, text: str):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def _seed(self):
        # Copy the real map-audit parser so the guard reuses the same
        # parser code it will use in CI.
        src = (REPO / "scripts/deploy/deploy-map-audit.py").read_text()
        self._write("scripts/deploy/deploy-map-audit.py", src)
        self._write("scripts/deploy-ada.sh",
                    '#!/bin/bash\n'
                    'host_config() {\n'
                    '  idc03) echo "foo.service|,," ;;\n'
                    '}\n')
        self._write("scripts/ops/deploy-diff.sh",
                    'DEPLOY_POINTS="\nidc03|repo|foo.service\n"\n')
        self._write("scripts/home-assistant/deploy-mn-ha-dev.sh",
                    'DEV_SERVICE="${MN_HA_DEV_SERVICE:-mn-ha-dev.service}"\n')
        self._write("scripts/home-assistant/promote-lane.sh",
                    '# scopes: dashboards|bundle|automations|helpers|users\n')
        self._write("docs/ssot/infrastructure/ssot.services.yml",
                    "mn01:\n"
                    "  mn-ha-dev:\n"
                    "    container: mn-ha-dev\n"
                    "    host: mn01\n"
                    "    quadlet:\n"
                    "      service_unit: /etc/systemd/user/mn-ha-dev.service\n")
        for rel in ("ssot.audit.hosts.yml", "ssot.jobs.yml",
                    "ssot.home-assistant.instances.yml",
                    "ssot.home-assistant.lanes.yml"):
            self._write(f"docs/ssot/infrastructure/{rel}", "{}\n")
        self._write("systemd/foo.service",
                    "[Service]\nExecStart=/opt/one/run.py\n")
        self._write("systemd/unmapped.service",
                    "[Service]\nExecStart=/opt/one/plain.py\n")
        self._write("stacks/app/stack.yml",
                    "services:\n  foo:\n    service_unit: foo.service\n")
        _sh(self.root, "init", "-q")
        _sh(self.root, "add", "-A")
        _sh(self.root, "commit", "-qm", "baseline")

    def _run(self, *extra):
        """Run the guard in-process; returns (rc, findings)."""
        import contextlib
        import io
        import json
        argv = ["unit-map-drift.py", "--repo", str(self.root),
                "--base", "HEAD", "--json", *extra]
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(buf):
            rc = umd.main()
        return rc, json.loads(buf.getvalue())

    def _stage(self):
        _sh(self.root, "add", "-A")

    def _fails(self, findings, check):
        return [f for f in findings
                if f["severity"] == "FAIL" and f["check"] == check]

    # ------------------------------------------------------------ static

    def test_clean_repo_passes(self):
        rc, findings = self._run()
        self.assertEqual(rc, 0, findings)
        self.assertEqual(findings, [])

    def test_stale_map_unit_without_declaration_fails(self):
        (self.root / "systemd/foo.service").unlink()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        stale = self._fails(findings, "stale-map-unit")
        self.assertEqual([f["subject"] for f in stale], ["foo.service"])

    # -------------------------------------------------------------- diff

    def test_rename_without_map_or_ssot_fails(self):
        (self.root / "systemd/foo.service").rename(
            self.root / "systemd/bar.service")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        drift = self._fails(findings, "unit-map-drift")
        self.assertTrue(any("foo.service -> bar.service" in f["subject"]
                            for f in drift), findings)

    def test_rename_with_map_and_ssot_passes(self):
        (self.root / "systemd/foo.service").rename(
            self.root / "systemd/bar.service")
        ada = self.root / "scripts/deploy-ada.sh"
        ada.write_text(ada.read_text().replace("foo.service", "bar.service"))
        diff = self.root / "scripts/ops/deploy-diff.sh"
        diff.write_text(diff.read_text().replace("foo.service", "bar.service"))
        ssot = self.root / "docs/ssot/infrastructure/ssot.services.yml"
        ssot.write_text(ssot.read_text() + "# renamed foo->bar\n")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 0, findings)

    def test_repoint_without_map_or_ssot_fails(self):
        unit = self.root / "systemd/foo.service"
        unit.write_text("[Service]\nExecStart=/opt/two/run.py\n")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        drift = self._fails(findings, "unit-map-drift")
        self.assertTrue(any(f["subject"] == "foo.service repointed"
                            for f in drift), findings)

    def test_repoint_with_map_and_ssot_passes(self):
        unit = self.root / "systemd/foo.service"
        unit.write_text("[Service]\nExecStart=/opt/two/run.py\n")
        ada = self.root / "scripts/deploy-ada.sh"
        ada.write_text(ada.read_text() + "# repointed foo\n")
        ssot = self.root / "docs/ssot/infrastructure/ssot.services.yml"
        ssot.write_text(ssot.read_text() + "# repointed foo\n")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 0, findings)

    def test_quadlet_service_unit_repoint_fails_without_map_ssot(self):
        p = self.root / "stacks/app/stack.yml"
        p.write_text(p.read_text().replace("foo.service", "bar.service"))
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        self.assertTrue(any(f["subject"] == "foo.service repointed"
                            for f in self._fails(findings,
                                                 "unit-map-drift")), findings)

    def test_unmapped_unit_rename_is_ignored(self):
        (self.root / "systemd/unmapped.service").rename(
            self.root / "systemd/unmapped2.service")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 0, findings)

    def test_ssot_only_unit_rename_needs_no_deploy_map(self):
        # A unit mentioned only in SSOT (no deploy map names it) still
        # needs the SSOT updated on a rename, but there is no map to edit.
        self._write("docs/ssot/infrastructure/ssot.jobs.yml",
                    "units: [only-ssot.service]\n")
        self._write("systemd/only-ssot.service",
                    "[Service]\nExecStart=/opt/only/run.py\n")
        self._stage()
        _sh(self.root, "commit", "-qm", "add ssot-only unit")
        (self.root / "systemd/only-ssot.service").rename(
            self.root / "systemd/only-ssot2.service")
        jobs = self.root / "docs/ssot/infrastructure/ssot.jobs.yml"
        jobs.write_text(jobs.read_text().replace(
            "only-ssot.service", "only-ssot2.service"))
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 0, findings)

    def test_ssot_only_unit_rename_without_ssot_update_fails(self):
        self._write("docs/ssot/infrastructure/ssot.jobs.yml",
                    "units: [only-ssot.service]\n")
        self._write("systemd/only-ssot.service",
                    "[Service]\nExecStart=/opt/only/run.py\n")
        self._stage()
        _sh(self.root, "commit", "-qm", "add ssot-only unit")
        (self.root / "systemd/only-ssot.service").rename(
            self.root / "systemd/only-ssot2.service")
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        drift = self._fails(findings, "unit-map-drift")
        self.assertTrue(any("SSOT" in f["detail"] for f in drift), findings)

    def test_delete_of_mapped_unit_without_map_update_fails(self):
        (self.root / "systemd/foo.service").unlink()
        self._stage()
        rc, findings = self._run()
        self.assertEqual(rc, 1)
        self.assertTrue(any("foo.service deleted" in f["subject"]
                            for f in self._fails(findings,
                                                 "unit-map-drift"))
                        or any(f["check"] == "stale-map-unit"
                               for f in findings), findings)


if __name__ == "__main__":
    unittest.main()
