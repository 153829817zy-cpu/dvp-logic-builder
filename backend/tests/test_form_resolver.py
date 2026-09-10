import unittest
from unittest.mock import patch

from services.form_resolver import FormResolutionContext, resolve_batch, resolve_form_oid


class FormResolverTests(unittest.TestCase):
    def test_form_name_formatting_differences_are_normalized(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '不良事件（adverse event, AE）记录表': {
                'id': '10',
                'formName': '不良事件（adverse event, AE）记录表',
                'oid': 'AE',
            },
        }

        matches = resolve_form_oid(
            'REQUIRED',
            '不良事件（adverse\nevent，&#10;AE）记录表',
            ctx,
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].rdmp_form_oid, 'AE')
        self.assertEqual(matches[0].match_level, 'normalized_exact')

    def test_unmatched_form_marks_only_affected_rule_for_manual_completion(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '生命体征': {'id': '10', 'formName': '生命体征', 'oid': 'VS'},
        }
        checks = [
            {
                'check_type': 'REQUIRED',
                'needs_manual': False,
                'manual_reason': '',
                'dvp_row': {'seq': 1, 'form_name': '生命体征'},
            },
            {
                'check_type': 'REQUIRED',
                'needs_manual': False,
                'manual_reason': '',
                'dvp_row': {'seq': 2, 'form_name': '未知表单'},
            },
        ]

        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch(checks, {'id': 'project'})

        self.assertEqual(len(result['expanded_checks']), 2)
        self.assertFalse(result['expanded_checks'][0]['needs_manual'])
        self.assertEqual(result['expanded_checks'][0]['dvp_row']['form_oid'], 'VS')
        self.assertTrue(result['expanded_checks'][1]['needs_manual'])
        self.assertIn('未知表单', result['expanded_checks'][1]['manual_reason'])
        self.assertEqual(result['form_mapping']['unmatched_rule_count'], 1)
        self.assertEqual(
            result['form_mapping']['unmatched_forms'],
            [{'dvp_form_name': '未知表单', 'rule_count': 1}],
        )

    def test_missing_project_form_cache_degrades_to_manual_instead_of_raising(self):
        check = {
            'check_type': 'REQUIRED',
            'needs_manual': False,
            'manual_reason': '',
            'dvp_row': {'seq': 1, 'form_name': '生命体征'},
        }

        with patch('services.form_resolver.build_resolution_context', return_value=None):
            result = resolve_batch([check], None)

        self.assertTrue(result['expanded_checks'][0]['needs_manual'])
        self.assertEqual(result['form_mapping']['unmatched_rule_count'], 1)


if __name__ == '__main__':
    unittest.main()
