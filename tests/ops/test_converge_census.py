"""converge-census coverage — the static discovery lane for
converge-check. Pins the tier contract: secrets/destructive names,
unresolvable hosts, YAML failures and risky check_mode:false bypasses
stay manual; probe-idiom bypasses and non-whitelisted apply paths are
digest; only fully whitelisted plays with resolved hosts are auto.
Also pins the converge-check census state machine: rotation by
last_attempt, error backoff, unreachable retry, CONVERGES dedup."""

from __future__ import annotations

import importlib.util
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
OPS = REPO / "scripts" / "ops"


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, OPS / fname)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


census = _load("converge_census", "converge_census.py")
cc = _load("converge_check", "converge-check.py")

# converge-check's _census_select does `import converge_census` — register
# this loaded module so the import resolves to the same object the tests
# patch.
import sys
sys.modules.setdefault("converge_census", census)


def _playbook(tmp: Path, name: str, body: str) -> Path:
    p = tmp / name
    p.write_text(body)
    return p


class TierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.groups = {"web": {"h1", "h2"}, "db": {"h3"}}

    def test_manual_name_patterns(self):
        for name in ("secrets-push.yml", "reboot-host.yml",
                     "cloudflare-dns.yml", "breakglass.yml"):
            pb = _playbook(self.tmp, name,
                           "- hosts: h1\n  tasks:\n    - debug: msg=x\n")
            info = census.classify_playbook(pb, cc, self.groups)
            self.assertEqual(info["tier"], "manual", name)

    def test_yaml_parse_failure_is_manual(self):
        pb = _playbook(self.tmp, "broken.yml", "- hosts: [unclosed\n")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")

    def test_no_hosts_is_manual(self):
        pb = _playbook(self.tmp, "nohosts.yml",
                       "- tasks:\n    - debug: msg=x\n")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")

    def test_broad_host_scope_is_manual(self):
        pb = _playbook(self.tmp, "allhosts.yml",
                       "- hosts: all\n  tasks:\n    - debug: msg=x\n")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")

    def test_whitelisted_only_is_auto(self):
        pb = _playbook(self.tmp, "converge.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.copy:
        src: a
        dest: /tmp/b
    - ansible.builtin.systemd:
        name: x.timer
        enabled: true
        state: started
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "auto")
        self.assertEqual(sorted(info["hosts"]), ["h1", "h2"])

    def test_unsafe_module_is_digest(self):
        pb = _playbook(self.tmp, "probe.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.command: uptime
      changed_when: false
    - ansible.builtin.copy:
        src: a
        dest: /tmp/b
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "digest")

    def test_probe_idiom_bypass_is_digest(self):
        pb = _playbook(self.tmp, "health.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.command: systemctl is-active x.service
      changed_when: false
      check_mode: false
    - ansible.builtin.copy:
        src: a
        dest: /tmp/b
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "digest")
        self.assertTrue(any("probe-idiom" in r for r in info["reasons"]))

    def test_write_bypass_is_manual(self):
        pb = _playbook(self.tmp, "writer.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.shell: echo hi > /tmp/x
      changed_when: false
      check_mode: false
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")
        self.assertTrue(any("write/mutation" in r for r in info["reasons"]))

    def test_secret_bypass_is_manual(self):
        pb = _playbook(self.tmp, "leak.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.shell: cat .config/secrets/x.env
      changed_when: false
      check_mode: false
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")
        self.assertTrue(any("secrets" in r for r in info["reasons"]))

    def test_uri_post_bypass_is_manual(self):
        pb = _playbook(self.tmp, "api.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.uri:
        url: http://x/api
        method: POST
      changed_when: false
      check_mode: false
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")

    def test_uri_get_bypass_is_digest(self):
        pb = _playbook(self.tmp, "probe-api.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.uri:
        url: http://x/health
        method: GET
        status_code: 200
      changed_when: false
      check_mode: false
    - ansible.builtin.command: uptime
      changed_when: false
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "digest")

    def test_verified_bypass_allowlist(self):
        pb = _playbook(self.tmp, "devin-desktop-health.yml", """\
- hosts: web
  tasks:
    - ansible.builtin.shell: rm -rf /tmp/x
      changed_when: false
      check_mode: false
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "digest")
        self.assertTrue(info["bypass_verified"])

    def test_jinja_default_hosts(self):
        pb = _playbook(self.tmp, "janitor.yml", """\
- hosts: "{{ my_hosts | default('h1,h2') }}"
  tasks:
    - ansible.builtin.command: uptime
      changed_when: false
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(sorted(info["hosts"]), ["h1", "h2"])

    def test_jinja_groups_hosts(self):
        pb = _playbook(self.tmp, "grp.yml", """\
- hosts: "{{ groups['web'] }}"
  tasks:
    - ansible.builtin.command: uptime
      changed_when: false
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(sorted(info["hosts"]), ["h1", "h2"])

    def test_unresolvable_jinja_is_manual(self):
        pb = _playbook(self.tmp, "dyn.yml", """\
- hosts: "{{ hostvars[inventory_hostname] }}"
  tasks:
    - ansible.builtin.debug:
        msg: ok
""")
        info = census.classify_playbook(pb, cc, self.groups)
        self.assertEqual(info["tier"], "manual")


class CensusSelectTests(unittest.TestCase):
    """converge-check's census lane state machine."""

    def _select(self, st):
        return cc._census_select(st)

    def test_select_orders_by_last_attempt_and_caps(self):
        st = {"census": {}}
        with mock.patch.object(census, "census_pairs",
                               return_value=[
                                   {"playbook": "playbooks/a.yml",
                                    "host": "h1", "tier": "digest",
                                    "apply_var": "a_apply",
                                    "reasons": [], "modules": [],
                                    "bypass_verified": False},
                                   {"playbook": "playbooks/b.yml",
                                    "host": "h1", "tier": "digest",
                                    "apply_var": "b_apply",
                                    "reasons": [], "modules": [],
                                    "bypass_verified": False},
                                   {"playbook": "playbooks/m.yml",
                                    "host": "h1", "tier": "manual",
                                    "apply_var": "", "reasons": [],
                                    "modules": [], "bypass_verified": False},
                               ]):
            items, meta, keys = self._select(st)
        self.assertEqual(len(items), 2)  # manual excluded
        # record a as checked -> b (never attempted) sorts first next time
        cc._census_record(st, "playbooks/a.yml@h1", "digest", "clean")
        with mock.patch.object(census, "census_pairs",
                               return_value=[
                                   {"playbook": "playbooks/a.yml",
                                    "host": "h1", "tier": "digest",
                                    "apply_var": "a_apply",
                                    "reasons": [], "modules": [],
                                    "bypass_verified": False},
                                   {"playbook": "playbooks/b.yml",
                                    "host": "h1", "tier": "digest",
                                    "apply_var": "b_apply",
                                    "reasons": [], "modules": [],
                                    "bypass_verified": False},
                               ]):
            items2, _, _ = self._select(st)
        self.assertEqual(items2[0][0], "playbooks/b.yml")

    def test_error_backoff_defers_pair(self):
        st = {"census": {}}
        pair = {"playbook": "playbooks/a.yml", "host": "h1",
                "tier": "digest", "apply_var": "a_apply",
                "reasons": [], "modules": [], "bypass_verified": False}
        with mock.patch.object(census, "census_pairs",
                               return_value=[pair]):
            cc._census_record(st, "playbooks/a.yml@h1", "digest",
                              "error", "boom")
            items, _, _ = self._select(st)
            self.assertEqual(items, [])  # inside 24h backoff
            rec = st["census"]["playbooks/a.yml@h1"]
            self.assertEqual(rec["fail_streak"], 1)
            self.assertGreater(rec["next_retry"], time.time())
            # second error doubles the backoff
            cc._census_record(st, "playbooks/a.yml@h1", "digest",
                              "error", "boom2")
            rec = st["census"]["playbooks/a.yml@h1"]
            self.assertEqual(rec["fail_streak"], 2)
            self.assertGreater(rec["next_retry"],
                               time.time() + 3600 * 30)
            # clean resets the streak and re-arms
            cc._census_record(st, "playbooks/a.yml@h1", "digest",
                              "clean")
            self.assertNotIn("next_retry", rec)
            self.assertEqual(rec["fail_streak"], 0)

    def test_unreachable_retries_in_2d(self):
        st = {"census": {}}
        cc._census_record(st, "playbooks/a.yml@h1", "digest",
                          "unreachable")
        rec = st["census"]["playbooks/a.yml@h1"]
        self.assertAlmostEqual(
            rec["next_retry"] - time.time(), 2 * 86400, delta=60)
        self.assertNotIn("fail_streak", rec)

    def test_curated_pairs_excluded(self):
        st = {"census": {}}
        curated_pb = cc.CONVERGES[0][0]
        curated_host = cc.CONVERGES[0][1]
        pair = {"playbook": curated_pb, "host": curated_host,
                "tier": "digest", "apply_var": "x",
                "reasons": [], "modules": [], "bypass_verified": False}
        with mock.patch.object(census, "census_pairs",
                               return_value=[pair]):
            items, _, _ = self._select(st)
        self.assertEqual(items, [])

    def test_stale_state_pruned(self):
        st = {"census": {"playbooks/gone.yml@h1": {"tier": "digest"}}}
        with mock.patch.object(census, "census_pairs",
                               return_value=[]):
            self._select(st)
        self.assertNotIn("playbooks/gone.yml@h1", st["census"])

    def test_auto_tier_promotes_after_clean_streak(self):
        st = {"census": {}}
        key = "playbooks/a.yml@h1"
        for _ in range(cc.CENSUS_PROMOTE_CLEAN - 1):
            rec = cc._census_record(st, key, "auto", "clean")
            self.assertFalse(rec["promoted"])
        rec = cc._census_record(st, key, "auto", "drift")
        self.assertTrue(rec["promoted"])
        # unreachable doesn't touch the streak
        rec = cc._census_record(st, key, "auto", "unreachable")
        self.assertTrue(rec["promoted"])
        # error resets the streak and demotes
        rec = cc._census_record(st, key, "auto", "error", "boom")
        self.assertFalse(rec["promoted"])
        self.assertEqual(rec["clean_streak"], 0)

    def test_digest_tier_never_promotes(self):
        st = {"census": {}}
        key = "playbooks/d.yml@h1"
        for _ in range(cc.CENSUS_PROMOTE_CLEAN + 2):
            rec = cc._census_record(st, key, "digest", "clean")
            self.assertFalse(rec["promoted"])

    def test_promotion_disabled_by_zero_threshold(self):
        st = {"census": {}}
        key = "playbooks/a.yml@h1"
        with mock.patch.object(cc, "CENSUS_PROMOTE_CLEAN", 0):
            for _ in range(5):
                rec = cc._census_record(st, key, "auto", "clean")
                self.assertFalse(rec["promoted"])


class CensusPairsTests(unittest.TestCase):
    def test_real_census_runs_and_dedups_converges(self):
        pairs = census.census_pairs()
        self.assertGreater(len(pairs), 50)
        curated = {(p, h) for p, h, _ in cc.CONVERGES}
        for pr in pairs:
            self.assertNotIn((pr["playbook"], pr["host"]), curated)
            self.assertIn(pr["tier"], ("auto", "digest", "manual"))
        # the devin-iteration families must be discoverable
        names = {p["playbook"] for p in pairs}
        for want in ("playbooks/devin-desktop-health.yml",
                     "playbooks/tmp-janitor.yml",
                     "playbooks/deploy-devin-desktop-gpu-off.yml"):
            self.assertIn(want, names)

    def test_localhost_pairs_are_manual(self):
        # 'hosts: localhost' is invocation-relative (dell under the
        # timer, a laptop by hand) and --limit localhost cannot scope
        # implicit localhost (rc=1 'no hosts to target') — these pairs
        # must never enter the digest/auto rotation.
        pairs = census.census_pairs()
        loc = [p for p in pairs if p["host"] == "localhost"]
        self.assertTrue(loc)  # sanity: localhost plays exist
        for p in loc:
            self.assertEqual(p["tier"], "manual", p["playbook"])
            self.assertTrue(any("localhost" in r for r in p["reasons"]),
                            p["playbook"])


if __name__ == "__main__":
    unittest.main()
