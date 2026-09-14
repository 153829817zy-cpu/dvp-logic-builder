import json
import tempfile
import unittest
from pathlib import Path

from services.project_structure_profile import (
    PROFILE_FILE,
    build_structure_profile,
    load_project_structure_profile,
    write_project_structure_profile,
)
from services.rdmp_cache_reader import load_rdmp_cache_summary
from services.rule_topology import diagnose_rule_topology
from services.form_resolver import resolve_batch


class ProjectStructureProfileTests(unittest.TestCase):
    def setUp(self):
        self.visits = [{'id': 'V1', 'oid': 'SCREEN', 'visitEventName': '筛选期', 'visitType': 'PLANNED'}]
        self.forms = [
            {'id': 'AE', 'oid': 'AE', 'formName': '不良事件记录表', 'visitEventId': 'V1'},
            {'id': 'DM', 'oid': 'DM', 'formName': '人口学资料', 'visitEventId': 'V1', 'repeatability': False},
        ]
        self.groups = [
            {'id': 'AELOG', 'oid': 'AELOG', '_form_id': 'AE', 'groupName': '不良事件记录', 'repeatability': True},
            {'id': 'DMG', 'oid': 'DMG', '_form_id': 'DM', 'groupName': '基本资料', 'repeatability': False},
        ]
        self.fields = [
            {'id': 'AESTDAT', 'oid': 'AESTDAT', '_form_id': 'AE', 'fieldName': '开始日期'},
            {'id': 'BRTHDTC', 'oid': 'BRTHDTC', '_form_id': 'DM', 'fieldName': '出生日期'},
        ]

    def test_profile_keeps_only_observed_visit_form_relations_and_repeatability(self):
        profile = build_structure_profile(self.visits, self.forms, self.groups, self.fields, context={'project_id': 1})

        self.assertEqual(profile['summary']['matrix_relation_count'], 2)
        ae = next(form for form in profile['forms'] if form['oid'] == 'AE')
        self.assertTrue(ae['has_repeatable_node'])
        self.assertEqual(ae['visit_names'], ['筛选期'])
        self.assertEqual(profile['summary']['forms_without_cached_visit_relation'], 0)
        self.assertEqual(ae['scope_type'], 'LOG_REPEATABLE')
        dm = next(form for form in profile['forms'] if form['oid'] == 'DM')
        self.assertEqual(dm['scope_type'], 'NORMAL_SINGLE_VISIT')

    def test_profile_reads_rdmp_apply_event_codes_for_multi_visit_normal_form(self):
        visits = [
            {'id': 'visit-0', 'code': 'V0', 'cnName': '基线', 'type': 1},
            {'id': 'visit-1', 'code': 'V1', 'cnName': '治疗日', 'type': 1},
        ]
        forms = [{'id': 'VS', 'oid': 'VS', 'formName': '生命体征', 'applyEvent': 'V0,V1'}]
        groups = [{'id': 'VSG', 'oid': 'VSG', '_form_id': 'VS', 'formGroupName': '生命体征', 'repeatability': False}]

        profile = build_structure_profile(visits, forms, groups, [])

        form = profile['forms'][0]
        self.assertEqual(form['visit_names'], ['基线', '治疗日'])
        self.assertEqual(form['scope_type'], 'NORMAL_MULTI_VISIT')
        self.assertEqual(profile['summary']['matrix_relation_count'], 2)

    def test_profile_prefers_group_form_ids_over_stale_cache_form_id(self):
        forms = [
            {'id': 'DM', 'oid': 'DM', 'formName': '人口学资料', 'visitEventId': 'V1'},
            {'id': 'AE', 'oid': 'AE', 'formName': '不良事件', 'visitEventId': 'V1'},
        ]
        groups = [
            # _form_id 是缓存抓取上下文，formIds 是 RDMP 返回的真实所属表单。
            {'id': 'AELOG', 'oid': 'AELOG', '_form_id': 'DM', 'formIds': 'AE',
             'formGroupName': '不良事件记录', 'repeatability': True},
            {'id': 'DMG', 'oid': 'DMG', '_form_id': 'DM', 'formIds': 'DM',
             'formGroupName': '基本资料', 'repeatability': False},
        ]
        profile = build_structure_profile(self.visits, forms, groups, [])

        ae = next(form for form in profile['forms'] if form['oid'] == 'AE')
        dm = next(form for form in profile['forms'] if form['oid'] == 'DM')
        self.assertEqual(ae['scope_type'], 'LOG_REPEATABLE')
        self.assertEqual(dm['scope_type'], 'NORMAL_SINGLE_VISIT')

    def test_profile_can_be_written_and_loaded_from_project_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            rdmp = Path(directory) / 'rdmp'
            rdmp.mkdir()
            for filename, data in {
                'visits.json': self.visits,
                'forms.json': self.forms,
                'form_groups.json': self.groups,
                'form_items.json': self.fields,
                'context.json': {'project_id': 1, 'version_id': 2, 'snapshot_id': 3},
            }.items():
                (rdmp / filename).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

            written = write_project_structure_profile(directory)
            loaded = load_project_structure_profile(directory)

            self.assertTrue((rdmp / PROFILE_FILE).exists())
            self.assertEqual(loaded, written)
            self.assertEqual(loaded['context']['snapshot_id'], 3)

    def test_cache_summary_exposes_profile_for_existing_project_caches(self):
        with tempfile.TemporaryDirectory() as directory:
            rdmp = Path(directory) / 'rdmp'
            rdmp.mkdir()
            for filename, data in {
                'visits.json': self.visits,
                'forms.json': self.forms,
                'form_groups.json': self.groups,
                'form_items.json': self.fields,
                'context.json': {'project_id': 1, 'version_id': 2, 'snapshot_id': 3},
            }.items():
                (rdmp / filename).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

            summary = load_rdmp_cache_summary(directory)

            self.assertTrue(summary['synced'])
            self.assertEqual(summary['structure_profile']['summary']['matrix_relation_count'], 2)
            self.assertEqual(summary['structure_profile']['context']['project_id'], 1)

    def test_topology_uses_confirmed_repeat_structure_instead_of_form_name_guessing(self):
        profile = build_structure_profile(self.visits, self.forms, self.groups, self.fields)
        check = {
            'check_type': 'CONDITIONAL_REQUIRED',
            'target_field': '结束日期',
            'condition_field': '是否结束',
            'condition_value': '是',
            'dvp_row': {
                'check_id': 'AE-1', 'form_name': '不良事件记录表', 'form_oid': 'AE',
                'query_desc': '任一[不良事件记录表][是否结束]填写为<是>，[结束日期]缺失，请核对。',
            },
        }

        diagnosis = diagnose_rule_topology(check, profile)

        self.assertEqual(diagnosis['target_scope'], 'ALL_REPEAT')
        self.assertEqual(diagnosis['binding_evidence'], 'FORM_OID')
        self.assertTrue(diagnosis['automation_ready'])

    def test_topology_blocks_dynamic_rule_when_trigger_parts_are_missing(self):
        profile = build_structure_profile(self.visits, self.forms, self.groups, self.fields)
        check = {
            'activation_target_type': 'FORM',
            'activation_targets': ['访视问询'],
            'dvp_row': {'check_id': 'DS-1', 'form_name': '人口学资料', 'form_oid': 'DM'},
        }

        diagnosis = diagnose_rule_topology(check, profile)

        self.assertEqual(diagnosis['scene'], 'DYNAMIC_ACTIVATION')
        self.assertIn('DYNAMIC_TRIGGER_SOURCE_MISSING', diagnosis['blockers'])
        self.assertIn('DYNAMIC_TRIGGER_VALUE_MISSING', diagnosis['blockers'])
        self.assertFalse(diagnosis['automation_ready'])

    def test_form_resolution_returns_topology_diagnostics_even_without_project_cache(self):
        check = {
            'check_type': 'REQUIRED',
            'target_field': '出生日期',
            'dvp_row': {'check_id': 'DM-1', 'form_name': '人口学资料'},
        }

        result = resolve_batch([check], None)

        diagnostics = result['form_mapping']['topology_diagnostics']
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]['check_id'], 'DM-1')
        self.assertIn('FORM_OID_MISSING', diagnostics[0]['blockers'])
