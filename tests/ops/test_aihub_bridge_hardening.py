"""AI Hub bridge hardening — card aihub-bridge-hardening (2026-12-26).

Static contract checks on the bridge + extension + producers, plus a
functional check that the sweep's enqueue program stamps the bridge
auth_token into queued commands (run against a temp HOME).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
EXT = REPO / "stacks" / "web" / "public" / "apps" / "ai-hub-extension"
BRIDGE = EXT / "page-dump-bridge.mjs"
BACKGROUND = EXT / "background.js"
SIDEPANEL_JS = EXT / "sidepanel.js"
SIDEPANEL_HTML = EXT / "sidepanel.html"
MANIFEST = EXT / "manifest.json"
SWEEP = REPO / "scripts" / "ops" / "aihub-credit-usage-sweep.py"
AICMD = REPO / "scripts" / "ops" / "aihub-cmd.py"
CAPTURE = REPO / "infra" / "scripts" / "devin" / "capture_aihub_dump.py"
SETTRADE = REPO / "scripts" / "trading" / "set" / "settrade_aihub_portfolio.py"
FLOWCAP = REPO / "scripts" / "ops" / "settrade-flow-capture.py"
PLAYBOOK = REPO / "ansible" / "playbooks" / "aihub-bridge.yml"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestBridgeSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = BRIDGE.read_text()

    def test_queue_ttl_and_cap(self):
        self.assertIn("COMMAND_TTL_MS", self.src)
        self.assertIn("MAX_COMMANDS", self.src)
        self.assertIn("sweepQueue", self.src)
        self.assertIn("QUEUE_SWEEP_MS", self.src)
        # periodic sweeper keeps the file bounded even when /commands
        # is never polled (dead extension)
        self.assertIn("setInterval", self.src)

    def test_auth_token_gate(self):
        self.assertIn("auth_token", self.src)
        self.assertIn("AIHUB_BRIDGE_TOKEN", self.src)
        self.assertIn("timingSafeEqual", self.src)
        self.assertIn("unauthorized", self.src)
        # /config must not echo the secret back
        self.assertIn("auth_token, ...publicCfg", self.src)

    def test_atomic_queue_writes(self):
        self.assertIn("writeJsonAtomic", self.src)
        self.assertIn("renameSync", self.src)

    def test_status_reports_queue_and_auth(self):
        self.assertIn("evictedTotal", self.src)
        self.assertIn('auth: { required:', self.src)


class TestExtensionSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bg = BACKGROUND.read_text()

    def test_auth_header_plumbing(self):
        self.assertIn("bridgeToken", self.bg)
        self.assertIn("Authorization", self.bg)
        self.assertIn("bridgeFetch", self.bg)
        # all bridge calls route through the authed helper
        self.assertNotIn("fetch(`${await bridgeBase()}/commands`)", self.bg)
        self.assertNotIn("fetch(`${await bridgeBase()}/config`)", self.bg)

    def test_poll_latency(self):
        # chrome.alarms floor is 30s (0.5min); was 60s
        self.assertIn("periodInMinutes: 0.5", self.bg)
        self.assertNotIn("periodInMinutes: 1 }", self.bg)
        # wake path: debounced poll on tab loads
        self.assertIn("tabs.onUpdated", self.bg)
        self.assertIn("kickPoll", self.bg)

    def test_sidepanel_token_field(self):
        self.assertIn('id="bridgeToken"', SIDEPANEL_HTML.read_text())
        self.assertIn("bridgeToken", SIDEPANEL_JS.read_text())

    def test_manifest_bumped(self):
        self.assertEqual(json.loads(MANIFEST.read_text())["version"], "0.4.11")

    def test_command_handler_timeout(self):
        # 2026-01-02 extension-silent outage: a handler promise that never
        # settles (wedged renderer) pinned commandBusy and killed the poll
        # loop — every producer timed out for ~27h. pollCommands must race
        # each handler against a timeout so the loop always drains.
        self.assertIn("COMMAND_TIMEOUT_MS", self.bg)
        self.assertIn("withCommandTimeout", self.bg)
        self.assertIn("commandTimeoutMs", self.bg)


class TestProducers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sweep = SWEEP.read_text()
        cls.acmd = AICMD.read_text()
        cls.cap = CAPTURE.read_text()
        cls.st = SETTRADE.read_text()

    def test_sweep_tab_match_and_token(self):
        for slug in ("gemini_rate_limits", "gcp_billing", "gcp_quotas",
                     "devin_usage"):
            self.assertIn(f'"slug": "{slug}"', self.sweep)
        self.assertGreaterEqual(self.sweep.count('"tab_match"'), 5)
        self.assertIn("auth_token", self.sweep)
        self.assertIn("CONFIG_FILE", self.sweep)

    def test_aihub_cmd_stamps_token_and_queued_at(self):
        self.assertIn('setdefault("queued_at"', self.acmd)
        self.assertIn('setdefault("token", tok)', self.acmd)
        self.assertIn("auth_token", self.acmd)
        self.assertIn("--tab-match", self.acmd)

    def test_capture_merges_and_stamps(self):
        # must not clobber the queue: append + os.replace, not cat > file
        self.assertIn("os.replace(tmp,path)", self.cap)
        self.assertNotIn("cat > {COMMANDS_PATH}", self.cap)
        self.assertIn("auth_token", self.cap)
        self.assertIn("--tab-match", self.cap)

    def test_settrade_tab_match_and_token(self):
        self.assertIn("TAB_MATCH", self.st)
        self.assertGreaterEqual(self.st.count('"tab_match": TAB_MATCH'), 4)
        self.assertIn("auth_token", self.st)

    def test_wedged_tab_auto_retry(self):
        # card aihub-eval-js-wedged-tab-auto-recovery: every eval_js
        # consumer retries once with a forced tab reload on the
        # wedged-renderer error string.
        for src, name in ((self.acmd, "aihub-cmd"),
                          (self.st, "settrade_aihub_portfolio")):
            self.assertIn("Cannot access contents of the page", src, name)
        self.assertIn("_send_wedged_retry", self.acmd)
        self.assertIn("reload=True", self.acmd)
        self.assertIn("reload=True", self.st)
        flow = (REPO / "scripts" / "ops" / "settrade-flow-capture.py").read_text()
        self.assertIn("Cannot access contents of the page", flow)
        self.assertIn("reload=True", flow)
        # bridge: cmd.reload must work on the tab_id path too
        bg = BACKGROUND.read_text()
        self.assertIn("cmd.reload", bg)

    def test_playbook_preserves_token(self):
        pb = PLAYBOOK.read_text()
        self.assertIn("auth_token", pb)
        self.assertIn("secrets.token_hex", pb)
        self.assertIn("pre-copy preserve", pb)
        # deployed config carries the secret -> owner-only
        self.assertIn('mode: "0600"', pb)


class TestSweepEnqueueFunctional(unittest.TestCase):
    """Run the sweep's remote enqueue program against a temp HOME —
    verifies token stamping + queue merge end to end (no ssh needed)."""

    def test_enqueue_stamps_token(self):
        sweep = _load("aihub_credit_usage_sweep", SWEEP)
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            aihub = home / ".local" / "ai-hub"
            aihub.mkdir(parents=True)
            (aihub / "config.json").write_text(
                json.dumps({"auth_token": "sekret-1"}))
            (aihub / "commands.json").write_text(
                json.dumps({"commands": [{"id": "existing"}]}))
            tgt = sweep.Target("local")
            with mock.patch.dict(os.environ, {"HOME": td}):
                ok = tgt.enqueue([{"id": "new-1", "action": "navigate"}])
            self.assertTrue(ok)
            d = json.loads((aihub / "commands.json").read_text())
            ids = [c["id"] for c in d["commands"]]
            self.assertEqual(ids, ["existing", "new-1"])
            new = d["commands"][1]
            self.assertEqual(new["token"], "sekret-1")

    def test_enqueue_without_token_omits_field(self):
        sweep = _load("aihub_credit_usage_sweep", SWEEP)
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            aihub = home / ".local" / "ai-hub"
            aihub.mkdir(parents=True)
            (aihub / "config.json").write_text(json.dumps({"allow_hosts": []}))
            tgt = sweep.Target("local")
            with mock.patch.dict(os.environ, {"HOME": td}):
                self.assertTrue(tgt.enqueue([{"id": "n2"}]))
            d = json.loads((aihub / "commands.json").read_text())
            self.assertNotIn("token", d["commands"][0])


class TestWedgedTabRetryFunctional(unittest.TestCase):
    """aihub-cmd eval/cmd auto-retry on the wedged-renderer error —
    mocked enqueue/wait_result, no ssh or bridge needed."""

    WEDGED = ("Cannot access contents of the page. Extension manifest "
              "must request permission to access the respective host.")

    def _load_cmd(self, wait_fn):
        mod = _load("aihub_cmd_wedged", AICMD)
        sent = []

        def fake_enqueue(cmd):
            sent.append(cmd)
            return 0, "", ""

        mod.enqueue = fake_enqueue
        mod.wait_result = wait_fn
        return mod, sent

    def test_eval_retries_once_with_reload_and_fresh_id(self):
        def wait(cid, timeout):
            if cid.endswith("-reload"):
                return {"id": cid, "ok": True, "data": "ok"}
            return {"id": cid, "ok": False, "error": self.WEDGED}

        mod, sent = self._load_cmd(wait)

        class A:
            timeout = 5
            url = "https://x"
            code = "1"
            main_world = False
            tab_match = ""

        with mock.patch("sys.stdout"):
            rc = mod.cmd_eval(A())
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 2)
        self.assertNotIn("reload", sent[0])
        self.assertEqual(sent[1]["reload"], True)
        self.assertEqual(sent[1]["id"], f"{sent[0]['id']}-reload")

    def test_non_wedged_error_does_not_retry(self):
        mod, sent = self._load_cmd(
            lambda cid, t: {"id": cid, "ok": False, "error": "boom"})

        class A:
            timeout = 5
            url = "https://x"
            code = "1"
            main_world = False
            tab_match = ""

        with mock.patch("sys.stdout"):
            rc = mod.cmd_eval(A())
        self.assertEqual(rc, 1)
        self.assertEqual(len(sent), 1)

    def test_explicit_reload_is_not_retried(self):
        mod, sent = self._load_cmd(
            lambda cid, t: {"id": cid, "ok": False, "error": self.WEDGED})

        class A:
            timeout = 5
            action = "eval_js"
            url = "https://x"
            code = "1"
            reload = True
            tab_id = selector = text = value = world = None
            new_tab = active = dry_run = None
            slug = match = keep_tab_id = keep_match = tab_match = None
            limit = None

        with mock.patch("sys.stdout"):
            rc = mod.cmd_command(A())
        self.assertEqual(rc, 1)
        self.assertEqual(len(sent), 1)


class TestFlowCaptureWedgedRetryFunctional(unittest.TestCase):
    """settrade-flow-capture main() retries once with reload:true on the
    wedged-renderer error — mocked enqueue/wait_result, tmp --out dir."""

    WEDGED = ("Cannot access contents of the page. Extension manifest "
              "must request permission to access the respective host.")
    GOOD = {"t": "2027-01-02T00:00:00Z", "snap": {}, "vbp": {}, "errs": {}}

    def _run(self, wait_fn):
        mod = _load("flow_capture_wedged", FLOWCAP)
        sent = []
        mod.enqueue = lambda cmd: sent.append(cmd)
        mod.wait_result = wait_fn
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(sys, "argv",
                                  ["flowcap", "--out", td, "--tag", "t",
                                   "--timeout", "5"]), \
                mock.patch("sys.stdout"):
            rc = mod.main()
        return rc, sent

    def test_retries_once_with_reload_and_fresh_id(self):
        def wait(cid, timeout):
            if cid.endswith("-reload"):
                return {"id": cid, "ok": True, "data": dict(self.GOOD)}
            return {"id": cid, "ok": False, "error": self.WEDGED}

        rc, sent = self._run(wait)
        self.assertEqual(rc, 0)
        self.assertEqual(len(sent), 2)
        self.assertNotIn("reload", sent[0])
        self.assertEqual(sent[1]["reload"], True)
        self.assertEqual(sent[1]["id"], f"{sent[0]['id']}-reload")

    def test_non_wedged_error_does_not_retry(self):
        rc, sent = self._run(
            lambda cid, timeout=5: {"id": cid, "ok": False, "error": "boom"})
        self.assertEqual(rc, 1)
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
