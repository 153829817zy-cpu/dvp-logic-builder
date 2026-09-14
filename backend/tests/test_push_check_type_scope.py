import unittest

import app


class PushCheckTypeScopeTests(unittest.TestCase):
    def test_selected_types_are_normalized_and_used_to_filter_checks(self):
        with app.app.test_request_context(
            '/api/dvp/push-stream',
            method='POST',
            data={'check_types': '["required", "COMPARISON", "REQUIRED"]'},
        ):
            selected = app._selected_build_check_types()

        self.assertEqual(selected, ['REQUIRED', 'COMPARISON'])
        checks = [
            {'check_type': 'REQUIRED', 'rule_oid': 'R1'},
            {'check_type': 'LAB', 'rule_oid': 'R2'},
            {'check_type': 'COMPARISON', 'rule_oid': 'R3'},
        ]
        self.assertEqual(
            [check['rule_oid'] for check in app._filter_checks_by_type(checks, selected)],
            ['R1', 'R3'],
        )

    def test_invalid_type_is_rejected(self):
        with app.app.test_request_context(
            '/api/dvp/push-stream', method='POST', data={'check_types': '["UNKNOWN"]'},
        ):
            with self.assertRaises(ValueError):
                app._selected_build_check_types()


if __name__ == '__main__':
    unittest.main()
