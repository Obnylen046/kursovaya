import unittest

from gatewaylab.model import Profile, SpecError
from gatewaylab.workbench import demo, evaluate


class GatewayLabTests(unittest.TestCase):
    def test_independent_expectations_in_both_profiles(self):
        for name, num_inputs, num_received in [('e46', 10, 5), ('can', 7, 6)]:
            with self.subTest(name=name):
                report = evaluate(name)
                self.assertTrue(report['passed'])
                self.assertEqual((report['inputs'], report['received_frames']), (num_inputs, num_received))
                self.assertTrue(all(row['match'] for row in report['trace']))

    def test_state_change_at_tick_is_published_once(self):
        result = evaluate('can')
        periodic = [(row['at_ms'], row['data']) for row in result['emissions']
                    if row['reason'] == 'periodic']
        self.assertEqual(periodic, [(0, '55 10'), (100, '55 20'), (200, '55 20'), (300, '55 00')])
        self.assertEqual(result, evaluate('can'))

    def test_valid_but_wrong_configuration_is_detected(self):
        for name, fault in [('e46', 'payload'), ('e46', 'drop'), ('can', 'period')]:
            with self.subTest(name=name, fault=fault):
                self.assertFalse(evaluate(name, fault)['passed'])
        self.assertEqual(evaluate('e46', 'payload')['status_errors'], 0)

    def test_rejects_conflicting_can_conditions_before_running(self):
        profile, _ = demo('can')
        profile['inputs'].append({'id': '180', 'dlc': 2, 'byte': 1, 'mask': '01',
                                  'equals': '01', 'signal': 'power', 'value': 'on'})
        with self.assertRaisesRegex(SpecError, 'пересекаются'):
            Profile.parse(profile)
        with self.assertRaisesRegex(SpecError, 'дублируется'):
            evaluate('e46', 'duplicate')

    def test_user_profile_does_not_modify_independent_etalon(self):
        profile, scenario = demo('can')
        profile['routes'][0]['values']['press'] = '07'
        report = evaluate('can', profile=profile, scenario=scenario)
        self.assertFalse(report['passed'])
        self.assertEqual(report['trace'][1]['expected']['data'], '01')
        self.assertEqual(report['trace'][1]['observed']['data'], '07')

    def test_lin_schedule_and_faults(self):
        from gatewaylab.lin import checksum, protected_id

        self.assertEqual(protected_id(0x22), 0xE2)
        self.assertEqual(checksum(0xE2, b'\xA1', True), 0x7B)
        self.assertEqual(checksum(0xE2, b'\xA1', False), 0x5E)
        result = evaluate('lin')
        self.assertTrue(result['passed'])
        self.assertEqual((result['inputs'], result['received_frames']), (7, 3))
        self.assertEqual([row['status'] for row in result['decisions'][2:5]],
                         ['no_response', 'invalid_checksum', 'invalid_pid'])
        self.assertEqual([row['at_ms'] for row in result['emissions']], [0, 50, 250])
        self.assertFalse(evaluate('lin', 'payload')['passed'])

    def test_lin_rejects_scenario_inconsistent_with_schedule(self):
        _, scenario = demo('lin')
        scenario['inputs'][1]['at_ms'] = 51
        with self.assertRaisesRegex(SpecError, 'не совпадает с тактом'):
            evaluate('lin', scenario=scenario)
