import unittest
from unittest.mock import patch

from gatewaylab.calibration import calibrate, replay_loss
from gatewaylab.integration import integration
from gatewaylab.model import SpecError
from gatewaylab.native_core import portable_profile


class IntegrationTest(unittest.TestCase):
    def run_case(self, case, actions=('menu', 'volume'), timeout_ms=200, destination='infotainment'):
        return integration({
            'case': case,
            'settings': {'actions': list(actions), 'timeout_ms': timeout_ms, 'destination': destination},
        })

    def test_normal_case_and_feature_setting(self):
        baseline = self.run_case('normal')
        enabled = self.run_case('normal', ('menu', 'volume', 'confirm'))
        for mode in ('direct', 'stateful'):
            with self.subTest(mode=mode):
                before = baseline[mode]['receiver']
                after = enabled[mode]['receiver']
                self.assertEqual((before['volume'], before['menus'], before['confirmations']), (11, 1, 0))
                self.assertEqual(after, {**before, 'confirmations': 1})

    def test_duplicate_release_timeout_and_off(self):
        for case, timeout, metric, expected in (
            ('duplicate', 200, 'menus', (3, 2)),
            ('missing_release', 200, 'menus', (3, 2)),
            ('missing_release', 400, 'menus', (3, 1)),
            ('off', 200, 'ignored', (2, 0)),
        ):
            with self.subTest(case=case, timeout=timeout):
                report = self.run_case(case, timeout_ms=timeout)
                self.assertEqual(tuple(report[mode]['receiver'][metric] for mode in ('direct', 'stateful')), expected)
                if case == 'missing_release':
                    self.assertIsNone(report['stateful']['trace'][3]['frame'])

    def test_wrong_port_is_rejected_before_simulation(self):
        with patch('gatewaylab.integration.simulate') as simulate:
            with self.assertRaises(SpecError):
                self.run_case('normal', destination='vehicle')
            simulate.assert_not_called()

    def test_archived_menu_timing_and_controlled_changes(self):
        for case, expected in (
            ('archive', (1, 1)),
            ('archive_duplicate', (2, 1)),
            ('archive_reference', (3, 3)),
            ('archive_missing_release', (3, 2)),
        ):
            with self.subTest(case=case):
                report = self.run_case(case)
                trace = report['stateful']['trace']
                archived = [step for step in trace if step['origin'] == 'archive']
                expected_times = [20] if case == 'archive_missing_release' else [20, 148]
                self.assertEqual([step['at_ms'] for step in archived], expected_times)
                self.assertEqual(tuple(report[mode]['receiver']['menus'] for mode in ('direct', 'stateful')), expected)
                if case == 'archive_missing_release':
                    checks = [step['frame'] is not None for step in trace if step['origin'] == 'injected']
                    self.assertEqual(checks, [False, True])

    def test_display_returns_to_factory_and_waits_for_manual_switch(self):
        report = self.run_case('display_fallback')
        direct = report['direct']
        fallback = report['stateful']
        self.assertEqual(direct['display'], {
            'first_menu_view_after_loss': 'Пустой экран', 'blank_ms': 80, 'factory_menus': 0,
        })
        self.assertEqual(fallback['display'], {
            'first_menu_view_after_loss': 'Штатное меню', 'blank_ms': 0, 'factory_menus': 2,
        })
        trace = {step['at_ms']: step for step in fallback['trace']}
        self.assertIsNone(trace[130]['frame'])
        self.assertEqual(trace[180]['view'], 'Штатное меню')
        self.assertIsNone(trace[190]['frame'])
        self.assertEqual(trace[230]['view'], 'Новая мультимедиа')
        self.assertIsNotNone(trace[245]['frame'])

    def test_calibration_checks_both_requirements_and_reports_a_conflict(self):
        supported = calibrate({'brief_ms': [25, 5, 15], 'deadline_ms': 40})
        self.assertEqual(supported['checked'], 41)
        self.assertEqual(supported['range_ms'], [25, 40])
        self.assertEqual(supported['recommendation_ms'], 25)
        self.assertEqual(supported['cases'][-1]['compared']['returned_at_ms'], 25)
        self.assertTrue(all(case['compared']['returned_at_ms'] is None
                            for case in supported['cases'][:-1]))
        conflict = calibrate({'brief_ms': [25, 5, 15], 'deadline_ms': 20})
        self.assertIsNone(conflict['recommendation_ms'])
        self.assertEqual(conflict['conflict'], {'brief_ms': 25, 'deadline_ms': 20})
        self.assertEqual(replay_loss(25, 25, recovers=True)['returned_at_ms'], None)
        self.assertEqual(replay_loss(25, 25, recovers=False)['returned_at_ms'], 25)

    def test_calibrated_delay_is_used_in_the_regular_simulation(self):
        report = integration({'case': 'display_fallback', 'settings': {
            'actions': ['menu'], 'timeout_ms': 200, 'destination': 'infotainment',
            'return_delay_ms': 25,
        }})
        self.assertEqual(report['return_delay_ms'], 25)
        self.assertEqual(report['stateful']['display']['blank_ms'], 25)
        self.assertEqual(report['stateful']['display']['first_menu_view_after_loss'], 'Штатное меню')

    def test_interactive_trace_links_each_panel_action_to_its_actual_destination(self):
        steps = [
            ('volume', 10), ('menu', 20), ('menu', 30), ('release', 40),
            ('bad_packet', 45), ('lost', 50), ('tick', 80), ('menu', 90),
        ]
        request = {'case': 'interactive', 'steps': [{'action': name, 'at_ms': time} for name, time in steps],
                   'settings': {'destination': 'infotainment', 'actions': ['menu', 'volume'],
                                'timeout_ms': 200, 'return_delay_ms': 25}}
        trace = {step['at_ms']: step for step in integration(request)['stateful']['trace']}
        self.assertEqual((trace[10]['path'], trace[10]['receiver']['volume']), ('can', 11))
        self.assertEqual((trace[20]['path'], trace[20]['receiver']['menus']), ('can', 1))
        self.assertEqual((trace[30]['path'], trace[30]['frame']), ('blocked', None))
        self.assertEqual((trace[45]['event'], trace[45]['frame']), (None, None))
        self.assertEqual(trace[50]['view'], 'Пустой экран')
        self.assertEqual(trace[80]['display_state']['returned_at_ms'], 75)
        self.assertEqual((trace[90]['path'], trace[90]['frame'], trace[90]['view']), ('factory', None, 'Штатное меню'))
        self.assertEqual(trace[90]['receiver']['menus'], 1)
        request['steps'].append({'action': 'menu', 'at_ms': 89})
        with self.assertRaises(SpecError):
            integration(request)

    def test_cpp_core_uses_external_mapping_but_receiver_keeps_its_own_expectations(self):
        profile = portable_profile()
        volume = next(rule for rule in profile['rules'] if rule['signal'] == 'volume')
        volume['output'] = {'id': '602', 'data': 'B7'}
        result = integration({
            'case': 'normal', 'profile': profile,
            'settings': {'destination': 'infotainment', 'actions': ['volume'], 'timeout_ms': 200},
        })['stateful']
        observed = next(step['frame'] for step in result['trace'] if step['input'] == 'Громкость +')
        self.assertEqual(observed, {'id': '602', 'dlc': 1, 'data': 'B7'})
        self.assertEqual(result['receiver']['volume'], 10)
        self.assertEqual(result['receiver']['ignored'], 1)
