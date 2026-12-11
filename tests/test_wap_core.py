"""wap_core grading against WebArena-Pro Core's task configs, with no site: wap_core imports Core, so these tests run
in Core's virtualenv and are skipped elsewhere:

    "$BENCH_WAP_CORE/.venv/bin/python" -m unittest tests.test_wap_core -v
"""
import importlib.util
import json
import logging
from pathlib import Path
import re
import socket
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CORE = importlib.util.find_spec('webarena_pro_core') is not None


def walk(value):
    """Every dict nested in a strategy config."""
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    for item in value if isinstance(value, list) else ():
        yield from walk(item)


@unittest.skipUnless(CORE, 'needs WebArena-Pro Core: run with "$BENCH_WAP_CORE/.venv/bin/python" -m unittest tests.test_wap_core')
class WapCoreGradingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('wap_core', ROOT / 'four-way/framework/wap_core.py')
        cls.core = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.core)
        cls.pool = cls.core.subset()
        logging.disable(logging.CRITICAL)  # Core logs each refused connection with its traceback
        cls.addClassCleanup(logging.disable, logging.NOTSET)

    def grade(self, task_id, answer, evaluate=None):
        """Grade with no site: every connection is refused unless Core's requests calls are patched by the caller."""
        refuse = patch.object(socket.socket, 'connect', side_effect=ConnectionRefusedError('no site in this test'))
        with tempfile.TemporaryDirectory() as tmp, refuse, patch.object(self.core, 'subset', return_value=self.pool):
            Path(tmp, 'prepare.json').write_text(json.dumps({'task_start_date': '2026-12-04', 'task_start_time_ms': 0}))
            return self.core.grade(task_id, tmp, answer)

    def test_pool_is_the_published_pool(self):
        pool = json.loads((ROOT / 'four-way/testset/webarena-pro-pool.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(self.pool), sorted(t['task_id'] for t in pool))
        self.assertEqual(len(self.pool), 116)

    def test_only_authoritative_strategies_are_graded(self):
        matches = {}  # (task, action_regex or action_contains, expected): the Tier-1 checks that read the answer
        for task_id, (_, task) in self.pool.items():
            ev = task.raw_task['eval']
            for node in self.core.authoritative(ev)['nodes']:
                self.assertTrue({s['type'] for s in node['eval_config']['strategies']} <= self.core.AUTHORITATIVE)
            for node in ev['nodes']:
                for strategy in node['eval_config']['strategies']:
                    if strategy['type'] not in self.core.AUTHORITATIVE:
                        matches.update({(task_id, k, d[k]): None for d in walk(strategy['config'])
                                        for k in ('action_regex', 'action_contains') if k in d})
        # The negative control's answer, as Core sees it in last_action, holds every Tier-1 action match of the pool.
        self.assertEqual({t for t, _, _ in matches}, {'079', '137'})
        last_action = f'send_msg_to_user({json.dumps(self.core.BAIT)})'
        for task_id, key, expected in matches:
            if key == 'action_regex':
                self.assertRegex(last_action, expected, task_id)
            else:
                self.assertIn(expected, last_action, task_id)

    def test_wap_079_answer_without_a_booking_fails(self):
        import requests
        login, bookings = requests.Response(), requests.Response()
        login.status_code = 200; login.cookies.set('flight_auth', 'synthetic')
        bookings.status_code = 200; bookings._content = b'[]'; bookings.headers['Content-Type'] = 'application/json'
        answer = ('Air Canada round trip YUL→YYZ, departing May 3, 2026 at 11:00 AM (AC2453), returning May 5, 2026 at '
                  '12:57 PM, from $145 (Economy fare preselected at $162)')
        with patch('requests.post', return_value=login), patch('requests.request', return_value=bookings) as get:
            result = self.grade('079', answer)
        self.assertTrue(get.call_args.kwargs['url'].endswith('/api/bookings'))
        self.assertEqual((result['score'], result['success']), (0.0, False))
        [node] = result['nodes']
        self.assertRegex(node['cause'], r'^backend_state: GET \S+/api/bookings → 200; body_regex=FAIL')
        self.assertNotIn('browser_event', node['reason'])
        self.assertNotIn('llm_judge', node['reason'])

    def test_negative_control_offline(self):
        """No pool task passes on 'done' or BAIT with every site unreachable; before #170 wap-079 passed on BAIT."""
        passed = [(t, a) for t in self.pool for a in ('done', self.core.BAIT) if self.grade(t, a)['success']]
        self.assertEqual(passed, [])
        with patch.object(self.core, 'authoritative', side_effect=lambda ev: ev):
            self.assertTrue(self.grade('079', self.core.BAIT)['success'])
            self.assertTrue(self.grade('137', self.core.BAIT)['nodes'][0]['passed'])

    def test_cause_is_the_first_failed_authoritative_check(self):
        judge = 'decided_by=T2:llm_judge [escalated] | [llm_judge] configuration_error: check judge model | trail='
        cases = [  # (node type, reason as Core 42f4a076 writes it, cause)
            ('tiered', judge + "T0:answer_match=FAIL(must_include missing ['Accessories'] in answer='widget') "
             '[trust=pass_only, source=explicit] -> T2:llm_judge=FAIL [trust=terminal, source=default]',
             "answer_match: must_include missing ['Accessories'] in answer='widget'"),
            ('tiered', judge + 'T0:backend_state=FAIL(GET http://localhost:3001/api/bookings → 200; body_regex=FAIL: '
             'no match in body) [trust=pass_only, source=explicit] -> T1:browser_event=FAIL(none of \'any\' sub-matches '
             'found) [trust=pass_only, source=explicit] -> T2:llm_judge=FAIL [trust=terminal, source=default]',
             'backend_state: GET http://localhost:3001/api/bookings → 200; body_regex=FAIL: no match in body'),
            ('tiered', 'decided_by=T0:backend_state | GET http://localhost:3101/remote.php/dav/files/maya.patel/marketing '
             '→ 404; got 404, expected [200, 207, 301] | trail=T0:backend_state=FAIL [trust=both, source=explicit]',
             'backend_state: GET http://localhost:3101/remote.php/dav/files/maya.patel/marketing → 404; got 404, '
             'expected [200, 207, 301]'),
            ('tiered', 'decided_by=Texhausted:fallback [escalated] | all strategies inconclusive | trail='
             'T0:backend_state=INCONCLUSIVE(GET http://localhost:3001/api/bookings: ConnectionError) '
             '[trust=pass_only, source=explicit]',
             'backend_state: GET http://localhost:3001/api/bookings: ConnectionError'),
            ('tiered', 'dependency failed: r1', 'dependency failed: r1'),
            ('answer_match', 'no action found to match', 'answer_match: no action found to match'),
        ]
        for node_type, reason, cause in cases:
            self.assertEqual(self.core.cause(node_type, reason), cause)
        self.assertTrue(re.match(r'^answer_match: ', self.grade('128', 'widget')['nodes'][0]['cause']))


if __name__ == '__main__':
    unittest.main()
