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

    def test_required_composite_lab_form_expands_to_child_form_oids(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '血常规': {'id': '1', 'formName': '血常规', 'oid': 'lbbr'},
            '尿常规': {'id': '2', 'formName': '尿常规', 'oid': 'lbur'},
        }
        matches = resolve_form_oid('CONDITIONAL_REQUIRED', '实验室检查（血常规、尿常规）', ctx)
        self.assertEqual([match.rdmp_form_oid for match in matches], ['lbbr', 'lbur'])

    def test_check_id_without_form_oid_still_resolves_composite_child_forms(self):
        ctx = FormResolutionContext()
        ctx.name_index = {'血常规': {'id': '1', 'formName': '血常规', 'oid': 'lbbr'}}
        ctx.lab_capable_forms = [{'form_id': '1', 'form_name': '血常规', 'form_oid': 'lbbr'}]
        check = {
            'check_type': 'REQUIRED', 'dvp_row': {
                'check_id': 'HH-BR-1', 'form_name': '实验室检查（血常规）',
            },
        }
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project'})
        self.assertEqual(result['expanded_checks'][0]['dvp_row']['form_oid'], 'lbbr')

    def test_check_id_without_hint_or_composite_lab_form_is_preserved(self):
        ctx = FormResolutionContext()
        ctx.name_index = {'普通表单': {'id': '1', 'formName': '普通表单', 'oid': 'normal'}}
        check = {'check_type': 'REQUIRED', 'dvp_row': {'check_id': 'OLD-1', 'form_name': '普通表单'}}
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project'})
        self.assertEqual(result['expanded_checks'], [check])

    def test_check_id_uses_unique_visit_qualified_form_segment(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '血生化(V0)': {'id': '1', 'formName': '血生化(V0)', 'oid': 'lbbb'},
            '血生化': {'id': '2', 'formName': '血生化', 'oid': 'lbbb3'},
        }
        check = {'check_type': 'REQUIRED', 'dvp_row': {
            'check_id': 'LBBB-1_V0', 'form_name': '血生化（V0）/血生化',
        }}
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project'})
        self.assertEqual(result['expanded_checks'][0]['dvp_row']['form_oid'], 'lbbb')

    def test_non_lab_required_name_does_not_expand_to_all_lab_forms(self):
        ctx = FormResolutionContext()
        ctx.lab_capable_forms = [
            {'form_id': '1', 'form_name': '血常规', 'form_oid': 'lbbr'},
            {'form_id': '2', 'form_name': '尿常规', 'form_oid': 'lbur'},
        ]
        self.assertEqual(resolve_form_oid('REQUIRED', '知情同意书', ctx), [])

    def test_unmatched_form_uses_strictly_matched_published_hint(self):
        ctx = FormResolutionContext()
        check = {
            'check_type': 'REQUIRED', 'dvp_row': {
                'check_id': 'XR2-1', 'form_name': '组合表单展示名', 'query_desc': '[结果]缺失，请核对。',
            },
        }
        hints = {'XR2-1': {
            'query_text': '[结果]缺失，请核对。', 'target': {'form_oid': 'xr2'},
        }}
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project'}, selector_hints=hints)
        row = result['expanded_checks'][0]['dvp_row']
        self.assertEqual(row['form_oid'], 'xr2')
        self.assertEqual(row['form_oid_source'], 'PUBLISHED_SELECTOR_HINT')
        self.assertFalse(result['expanded_checks'][0].get('needs_manual'))

    def test_verified_project_alias_rewrites_only_the_confirmed_project_form(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '不良事件（adverse event, AE）记录表问题页': {
                'id': '10', 'formName': '不良事件（adverse event, AE）记录表问题页', 'oid': 'aehq',
            },
        }
        check = {
            'check_type': 'DYNAMIC_ACTIVATION', 'needs_manual': False,
            'dvp_row': {'seq': 1, 'form_name': '不良事件问题页'},
        }
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project', 'rdmp_project_id': 1701})
        row = result['expanded_checks'][0]['dvp_row']
        self.assertEqual(row['form_name_source'], '不良事件问题页')
        self.assertEqual(row['form_name'], '不良事件（adverse event, AE）记录表问题页')
        self.assertEqual(row['form_oid'], 'aehq')
        self.assertEqual(row['form_oid_source'], 'VERIFIED_PROJECT_ALIAS')
        self.assertEqual(result['form_mapping']['matched_forms'][0]['dvp_form_name'], '不良事件问题页')

    def test_project_alias_does_not_leak_to_other_projects(self):
        ctx = FormResolutionContext()
        ctx.name_index = {
            '不良事件（adverse event, AE）记录表问题页': {
                'id': '10', 'formName': '不良事件（adverse event, AE）记录表问题页', 'oid': 'aehq',
            },
        }
        check = {'check_type': 'DYNAMIC_ACTIVATION', 'needs_manual': False, 'dvp_row': {'seq': 1, 'form_name': '不良事件问题页'}}
        with patch('services.form_resolver.build_resolution_context', return_value=ctx):
            result = resolve_batch([check], {'id': 'project', 'rdmp_project_id': 9999})
        self.assertTrue(result['expanded_checks'][0]['needs_manual'])


if __name__ == '__main__':
    unittest.main()
