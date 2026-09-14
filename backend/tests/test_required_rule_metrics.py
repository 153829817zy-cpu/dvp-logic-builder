import unittest

from services.required_rule_metrics import summarize_required_rules


class RequiredRuleMetricsTests(unittest.TestCase):
    def test_local_build_rate_excludes_pending_and_unsupported_rules(self):
        checks = [
            {'check_type': 'REQUIRED'},
            {'check_type': 'REQUIRED'},
            {'check_type': 'CONDITIONAL_REQUIRED'},
            {'check_type': 'COMPARISON'},
        ]
        rules = [
            {'check_type': 'REQUIRED', 'needs_manual': False},
            {'check_type': 'REQUIRED', 'needs_manual': True},
            {'check_type': 'CONDITIONAL_REQUIRED', 'needs_manual': False},
            {'check_type': 'COMPARISON', 'needs_manual': False},
        ]

        metrics = summarize_required_rules(checks, rules)

        self.assertEqual(metrics['total'], 3)
        self.assertEqual(metrics['local']['success'], 2)
        self.assertEqual(metrics['local']['pending_manual'], 1)
        self.assertEqual(metrics['local']['eligible'], 2)
        self.assertEqual(metrics['local']['failed'], 0)
        self.assertEqual(metrics['local']['success_rate'], 100.0)
        self.assertIsNone(metrics['rdmp'])

    def test_rdmp_rate_and_full_coverage_have_different_denominators(self):
        checks = [
            {'check_type': 'REQUIRED'},
            {'check_type': 'REQUIRED'},
            {'check_type': 'CONDITIONAL_REQUIRED'},
            {'check_type': 'CONDITIONAL_REQUIRED'},
        ]
        rules = [
            {'check_type': 'REQUIRED'},
            {'check_type': 'REQUIRED'},
            {'check_type': 'CONDITIONAL_REQUIRED'},
        ]
        results = [
            {'check_type': 'REQUIRED', 'status': 'dry_run_ok'},
            {'check_type': 'REQUIRED', 'status': 'failed'},
            {'check_type': 'CONDITIONAL_REQUIRED', 'status': 'success'},
            {'check_type': 'COMPARISON', 'status': 'failed'},
        ]

        metrics = summarize_required_rules(checks, rules, results)

        self.assertEqual(metrics['rdmp']['tested'], 3)
        self.assertEqual(metrics['rdmp']['passed'], 2)
        self.assertEqual(metrics['rdmp']['success_rate'], 66.67)
        self.assertEqual(metrics['rdmp']['coverage_rate'], 50.0)
        conditional = metrics['by_type'][1]
        self.assertEqual(conditional['total'], 2)
        self.assertEqual(conditional['local_success_rate'], 50.0)
        self.assertEqual(conditional['rdmp_success_rate'], 100.0)
        self.assertEqual(conditional['rdmp_coverage_rate'], 50.0)

    def test_empty_input_returns_zero_rates(self):
        metrics = summarize_required_rules([], [], [])
        self.assertEqual(metrics['total'], 0)
        self.assertEqual(metrics['local']['success_rate'], 0.0)
        self.assertEqual(metrics['rdmp']['success_rate'], 0.0)


if __name__ == '__main__':
    unittest.main()
