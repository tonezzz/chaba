"""OPS-2077 regression tests — nest-worker pack-timeout orphan leak.

History: pack runs execute `sh -c '<tool>'` via subprocess.run(timeout=).
On TimeoutExpired only the sh wrapper died; the real tool (classify.py)
was reparented to systemd --user, kept a deleted cwd, kept making
vision-API calls and pinning ~13G scratch that the GC live-proc gate
then protected (4 orphans, ~38G, up to 27h on idc03, 2026-12-07).

Pinned here:
  - run_timed() kills the whole process GROUP on timeout — the
    `sh -c` grandchild dies with the wrapper
  - run_timed() returns a CompletedProcess with the child rc otherwise
  - reap_orphans() SIGTERMs a pack child whose cwd under WORKDIR was
    deleted (the orphan signature)
  - reap_orphans() spares a pack child with a live nest-worker ancestor
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "nest_worker_orphans", REPO / "scripts/ada/nest-worker.py")
nw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nw)


def pid_dead(pid, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        # zombie still answers kill(0) — check stat state
        try:
            with open(f"/proc/{pid}/stat") as f:
                if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                    return True
        except OSError:
            return True
        time.sleep(0.1)
    return False


class RunTimedTest(unittest.TestCase):
    def test_timeout_kills_process_group(self):
        with tempfile.TemporaryDirectory() as td:
            shell_pid = os.path.join(td, "shell.pid")
            bg_pid = os.path.join(td, "bg.pid")
            # mirrors `sh -c 'python3 classify.py ...'`: a foreground
            # child plus a backgrounded grandchild, same process group
            cmd = (f"echo $$ > {shell_pid}; sleep 300 & "
                   f"echo $! > {bg_pid}; exec sleep 300")
            with self.assertRaises(nw.PackTimeout):
                nw.run_timed(cmd, timeout_s=1, shell=True)
            pids = []
            for f in (shell_pid, bg_pid):
                try:
                    pids.append(int(open(f).read().strip()))
                except (OSError, ValueError):
                    pass
            self.assertEqual(len(pids), 2)
            for pid in pids:
                self.assertTrue(pid_dead(pid),
                                f"pid {pid} survived group kill")

    def test_success_returns_completed_process(self):
        r = nw.run_timed("exit 3", 10, shell=True)
        self.assertEqual(r.returncode, 3)
        r = nw.run_timed([sys.executable, "-c", "pass"], 10)
        self.assertEqual(r.returncode, 0)


class ReapOrphansTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._old_workdir = nw.WORKDIR
        nw.WORKDIR = self.td.name
        self.procs = []
        self.pids = []

    def tearDown(self):
        nw.WORKDIR = self._old_workdir
        for pid in self.pids:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
        for p in self.procs:
            try:
                p.kill()
            except OSError:
                pass
        for p in self.procs:
            try:
                p.wait(timeout=5)
            except Exception:
                pass
        self.td.cleanup()

    def _spawn_pack_child(self, cwd):
        """A pack-tool-shaped child: argv references WORKDIR (the
        --workdir arg in the real classify.py cmdline) so the reaper's
        plausibility guard passes."""
        p = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(300)",
             os.path.join(nw.WORKDIR, "marker")],
            cwd=cwd)
        self.procs.append(p)
        return p

    def test_kills_deleted_cwd_orphan(self):
        packdir = os.path.join(self.td.name, "pack-x")
        os.makedirs(packdir)
        p = self._spawn_pack_child(packdir)
        time.sleep(0.3)          # let it exec + settle cwd
        shutil.rmtree(packdir)   # -> /proc/pid/cwd shows '(deleted)'
        nw.reap_orphans()
        self.assertTrue(pid_dead(p.pid), "deleted-cwd orphan survived")

    def test_kills_live_cwd_without_worker_ancestor(self):
        packdir = os.path.join(self.td.name, "pack-y")
        os.makedirs(packdir)
        marker = os.path.join(self.td.name, "orphan-marker")
        helper = os.path.join(self.td.name, "spawner.py")
        Path(helper).write_text(
            "import subprocess, sys\n"
            "subprocess.Popen(\n"
            "    [sys.executable, '-c', 'import time; time.sleep(300)',\n"
            "     sys.argv[2]], cwd=sys.argv[1])\n")
        # spawner exits immediately -> the child reparents to
        # init/systemd --user: live cwd, dead nest-worker parent — the
        # exact orphan shape (a direct Popen child would chain back to
        # this test process, which the reaper rightly treats as 'me')
        subprocess.run([sys.executable, helper, packdir, marker],
                       check=True, timeout=10)
        child_pid = None
        deadline = time.time() + 5
        while time.time() < deadline and child_pid is None:
            for pid_s in os.listdir("/proc"):
                if not pid_s.isdigit():
                    continue
                pid = int(pid_s)
                if pid == os.getpid():
                    continue
                try:
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        cmd = f.read()
                except OSError:
                    continue
                if marker.encode() in cmd:
                    child_pid = pid
                    break
            time.sleep(0.1)
        self.assertIsNotNone(child_pid, "reparented orphan not found")
        self.pids.append(child_pid)
        nw.reap_orphans()
        self.assertTrue(pid_dead(child_pid),
                        "live-cwd orphan with dead spawner survived")

    def test_spares_child_of_live_worker(self):
        packdir = os.path.join(self.td.name, "pack-z")
        os.makedirs(packdir)
        helper = os.path.join(self.td.name, "nest-worker.py")
        Path(helper).write_text(
            "import subprocess, sys, time\n"
            "subprocess.Popen(\n"
            "    [sys.executable, '-c', 'import time; time.sleep(300)',\n"
            "     sys.argv[2]], cwd=sys.argv[1])\n"
            "time.sleep(600)\n")
        # filename 'nest-worker.py' puts the token in the worker parent's
        # cmdline — the reaper's ancestor walk keys on that string.
        # argv[2] becomes the pack child's extra arg so its cmdline
        # references the workdir like a real --workdir flag would.
        fake = subprocess.Popen(
            [sys.executable, helper, packdir, packdir])
        self.procs.append(fake)
        time.sleep(0.8)          # helper spawns the pack child
        child_pid = None
        for pid_s in os.listdir("/proc"):
            if not pid_s.isdigit():
                continue
            pid = int(pid_s)
            if pid in (os.getpid(), fake.pid):
                continue
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    cmd = f.read()
                with open(f"/proc/{pid}/status") as f:
                    status = f.read()
            except OSError:
                continue
            if (b"time.sleep(300)" in cmd
                    and os.fsencode(packdir) in cmd
                    and f"PPid:\t{fake.pid}" in status):
                child_pid = pid
                break
        self.assertIsNotNone(child_pid, "helper's pack child not found")
        nw.reap_orphans()
        self.assertFalse(pid_dead(child_pid, timeout=3),
                         "legit pack child was reaped")
        # child stays tracked for tearDown via the fake worker's kill —
        # reap it directly to be tidy
        try:
            os.kill(child_pid, 9)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
