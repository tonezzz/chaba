#!/usr/bin/env python3
"""Tests for scripts/audits/ci-master-transition-watch.py — the
master red/green transition alerter (card
ci-alerting-operating-model-red-transiti-511f12, lesson-c9264eea67c2).

derive_state/plan_alert are pure: run lists and prior state are
injected, no gh/network needed.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SPEC = importlib.util.spec_from_file_location(
    'ci_master_transition_watch',
    os.path.join(ROOT, 'scripts', 'audits',
                 'ci-master-transition-watch.py'))
w = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(w)


def run(wf, conclusion, status='completed', sha='abc', at='2026-12-13T00:00:00Z'):
    return {'workflowName': wf, 'conclusion': conclusion, 'status': status,
            'headSha': sha, 'createdAt': at, 'url': f'https://x/{wf}',
            'headBranch': 'master', 'databaseId': 1, 'event': 'push',
            'displayTitle': 't'}


class DeriveStateTest(unittest.TestCase):

    def test_all_green(self):
        cur = w.derive_state([run('ssot', 'success'),
                              run('repo-lint', 'success')])
        self.assertEqual(cur['state'], 'green')
        self.assertEqual(cur['failing'], {})

    def test_one_failure_is_red(self):
        cur = w.derive_state([run('ssot', 'failure'),
                              run('repo-lint', 'success')])
        self.assertEqual(cur['state'], 'red')
        self.assertEqual(list(cur['failing']), ['ssot'])

    def test_latest_completed_per_workflow_wins(self):
        # newest first: an old failure followed by a newer success is green
        cur = w.derive_state([run('ssot', 'success', at='2026-12-13T02:00:00Z'),
                              run('ssot', 'failure', at='2026-12-13T01:00:00Z')])
        self.assertEqual(cur['state'], 'green')
        # in-progress newest run does not hide the last completed failure
        cur = w.derive_state([run('ssot', '', status='in_progress',
                                  at='2026-12-13T03:00:00Z'),
                              run('ssot', 'failure', at='2026-12-13T01:00:00Z')])
        self.assertEqual(cur['state'], 'red')

    def test_cancelled_is_not_red(self):
        cur = w.derive_state([run('ssot', 'cancelled'),
                              run('repo-lint', 'success')])
        self.assertEqual(cur['state'], 'green')

    def test_failure_class_conclusions(self):
        for c in ('failure', 'timed_out', 'startup_failure'):
            self.assertEqual(w.derive_state([run('x', c)])['state'], 'red', c)
        for c in ('success', 'neutral', 'skipped', 'cancelled',
                  'action_required', 'stale'):
            self.assertEqual(w.derive_state([run('x', c)])['state'],
                             'green', c)

    def test_empty_runs_is_green(self):
        self.assertEqual(w.derive_state([])['state'], 'green')
        self.assertEqual(w.derive_state(None)['state'], 'green')


class PlanAlertTest(unittest.TestCase):

    def cur(self, state):
        return {'state': state, 'workflows': {}, 'failing': {}}

    def test_no_prior_green_is_silent_baseline(self):
        self.assertIsNone(w.plan_alert(None, self.cur('green')))

    def test_no_prior_red_alerts_once(self):
        self.assertEqual(w.plan_alert(None, self.cur('red')),
                         'baseline_red')

    def test_steady_state_silent(self):
        self.assertIsNone(w.plan_alert('red', self.cur('red')))
        self.assertIsNone(w.plan_alert('green', self.cur('green')))

    def test_flips_alert(self):
        self.assertEqual(w.plan_alert('green', self.cur('red')),
                         'enter_red')
        self.assertEqual(w.plan_alert('red', self.cur('green')),
                         'enter_green')


class StateFileTest(unittest.TestCase):

    def test_roundtrip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'sub', 'state.json')
            doc = {'state': 'red', 'since': 'x', 'workflows': {}}
            w.save_state(doc, p)
            self.assertEqual(w.load_state(p), doc)
            self.assertIsNone(w.load_state(os.path.join(d, 'nope.json')))


if __name__ == '__main__':
    unittest.main()
