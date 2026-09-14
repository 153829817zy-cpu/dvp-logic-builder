import copy
import unittest
from unittest.mock import patch

from services.object_resolver import ObjectResolveError, bind_to_target_instance, resolve_field, resolve_visit_event_id
from services.rdmp_client import RdmpClient
from services.rdmp_rule_pusher import PushResult, push_one_rule


def field(oid, group='tests', repeat=True, visit='*'):
    nodes = [
        {'nodeType': 1, 'oid': 'JHNFS'},
        {'nodeType': 2, 'oid': visit},
        {'nodeType': 3, 'oid': 'lb', 'cnName': '血常规'},
        {'nodeType': 4, 'oid': group, 'repeatability': repeat},
        {'nodeType': 6, 'oid': oid},
    ]
    return {'type': 'SELECTOR', 'selector': {'list': nodes},
            'path': '/'.join(n['oid'] for n in nodes)}


class RepeatBindingTests(unittest.TestCase):
    def test_lab_result_and_clinical_meaning_follow_same_row(self):
        target = field('SYSLBORRES')
        reference = field('LBCLSIG')
        original = copy.deepcopy(reference)
        bound = bind_to_target_instance(reference, target)
        self.assertEqual(bound['path'], '$EG/$E/$F/$IG[$]/LBCLSIG')
        self.assertEqual(reference, original)

    def test_header_condition_does_not_use_repeated_result_group(self):
        bound = bind_to_target_instance(field('BRPERF', 'header', False), field('SYSLBORRES'))
        self.assertEqual(bound['path'], '$EG/$E/$F/header/BRPERF')

    def test_fixed_other_visit_is_not_changed_to_current_visit(self):
        reference = field('DATE', visit='V2')
        bound = bind_to_target_instance(reference, field('RESULT', visit='V1'))
        self.assertEqual(bound, reference)

    def test_composite_lab_title_selects_performed_field_not_laboratory(self):
        class Client:
            def search_objects(self, **kwargs):
                items = []
                for oid, name in [('BRPERF', '血常规'), ('LAB', '实验室')]:
                    item = field(oid, visit='V1')['selector']['list'][-1].copy()
                    item.update(cnName=name, parentPathList=field(oid, visit='V1')['selector']['list'][:-1])
                    items.append(item)
                return {'data': {'itemList': [{'list': items}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'
        selected = resolve_field(Client(), snapshot_id=1, version_id=1,
                                 field_label='实验室检查（血常规，血生化）',
                                 form_name='实验室检查（血常规，血生化）', form_oid='lb')
        self.assertEqual(selected['selector']['list'][-1]['oid'], 'BRPERF')

    def test_lab_companions_must_stay_in_target_group(self):
        class Client:
            def search_objects(self, **kwargs):
                item = field('OTHER_RANGE', group='other')['selector']['list'][-1].copy()
                item.update(cnName='正常值范围', parentPathList=field('OTHER_RANGE', group='other')['selector']['list'][:-1])
                return {'data': {'itemList': [{'list': [item]}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        with self.assertRaises(ObjectResolveError):
            resolve_field(Client(), snapshot_id=1, version_id=1,
                          field_label='正常值范围', form_name='血常规',
                          context_target=field('SYSLBORRES'),
                          require_context_group=True)

    def test_stale_hint_field_oid_falls_back_only_to_current_unique_structure(self):
        class Client:
            def search_objects(self, **kwargs):
                item = field('CURRENT_RESULT')['selector']['list'][-1].copy()
                item.update(
                    cnName='检查结果', fullShortPath='JHNFS/V1/lb/tests/CURRENT_RESULT',
                    parentPathList=field('CURRENT_RESULT')['selector']['list'][:-1],
                )
                return {'data': {'itemList': [{'list': [item]}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        selected = resolve_field(
            Client(), snapshot_id=1, version_id=1, field_label='检查结果', form_name='血常规',
            field_oid='RETIRED_RESULT', form_oid='lb', group_oid='tests',
        )
        self.assertEqual(selected['selector']['list'][-1]['oid'], 'CURRENT_RESULT')

    def test_visit_lookup_normalizes_spacing_but_rejects_ambiguous_fuzzy_match(self):
        self.assertEqual(resolve_visit_event_id(
            'V7 随访（ 12 周）', visit_map={'V7随访（12周）': 7},
        ), 7)
        self.assertIsNone(resolve_visit_event_id(
            'V7', visit_map={'V7随访': 7, 'V7结束': 70},
        ))

    def test_role_preference_separates_same_named_codelist_and_numeric_fields(self):
        class Client:
            def search_objects(self, **kwargs):
                enum = field('DURYN', group='dur')['selector']['list'][-1].copy()
                enum.update(cnName='使用时长', glossaryOid='YN', fullShortPath='JHNFS/V1/lb/dur/DURYN',
                            parentPathList=field('DURYN', group='dur')['selector']['list'][:-1])
                numeric = field('DURRES', group='dur')['selector']['list'][-1].copy()
                numeric.update(cnName='使用时长', type='number', fullShortPath='JHNFS/V1/lb/dur/DURRES',
                               parentPathList=field('DURRES', group='dur')['selector']['list'][:-1])
                return {'data': {'itemList': [{'list': [enum, numeric]}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        kwargs = dict(snapshot_id=1, version_id=1, field_label='使用时长', form_name='血常规')
        self.assertEqual(resolve_field(Client(), prefer_codelist=True, **kwargs)['selector']['list'][-1]['oid'], 'DURYN')
        self.assertEqual(resolve_field(Client(), prefer_codelist=False, **kwargs)['selector']['list'][-1]['oid'], 'DURRES')

    def test_normalized_visit_name_scores_the_matching_candidate(self):
        class Client:
            def search_objects(self, **kwargs):
                items = []
                for visit, label in [('V7 随访（12周）', 'V7随访（12周）'), ('V8 随访（16周）', 'V8随访（16周）')]:
                    item = field('DURRES', group='dur', visit=visit)['selector']['list'][-1].copy()
                    item.update(cnName='使用时长', fullShortPath=f'JHNFS/{visit}/lb/dur/DURRES',
                                absoluteChinesePath=f'{label}/设备使用时长',
                                parentPathList=field('DURRES', group='dur', visit=visit)['selector']['list'][:-1])
                    items.append(item)
                return {'data': {'itemList': [{'list': items}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        selected = resolve_field(Client(), snapshot_id=1, version_id=1, field_label='使用时长',
                                 form_name='血常规', visit_name='V7随访（ 12 周）')
        self.assertIn('/V7 随访（12周）/', selected['path'])

    def test_primary_group_is_preferred_before_all_visit_schema_validation(self):
        def item(visit, group):
            result = field('SYSLBDAT', group=group, visit=visit)['selector']['list'][-1].copy()
            result.update(cnName='标本采集日期', fullShortPath=f'JHNFS/{visit}/lb/{group}/SYSLBDAT',
                          absoluteChinesePath=f'{visit}/血常规/标本采集日期',
                          parentPathList=field('SYSLBDAT', group=group, visit=visit)['selector']['list'][:-1])
            return result

        class Client:
            def search_objects(self, **kwargs):
                return {'data': {'itemList': [{'list': [
                    item('V1', 'lb'), item('V2', 'lb'), item('V1', 'te'), item('V2', 'te'),
                ]}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        selected = resolve_field(Client(), snapshot_id=1, version_id=1, field_label='标本采集日期',
                                 form_name='血常规', form_oid='lb', visit_scope='ALL_EVENT_GROUPS')
        self.assertEqual(selected['path'], '*/*/lb/lb/SYSLBDAT')

    def test_composite_lab_singleton_can_use_planned_visit_wildcard_only_for_main_group(self):
        class Client:
            def search_objects(self, **kwargs):
                item = field('SYSLBDAT', group='lbcg', visit='V1')['selector']['list'][-1].copy()
                parents = field('SYSLBDAT', group='lbcg', visit='V1')['selector']['list'][:-1]
                parents[2]['oid'] = 'lbcg'
                item.update(cnName='标本采集日期', fullShortPath='JHNFS/V1/lbcg/lbcg/SYSLBDAT',
                            parentPathList=parents)
                return {'data': {'itemList': [{'list': [item]}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'

        kwargs = dict(snapshot_id=1, version_id=1, field_label='标本采集日期', form_name='凝血功能',
                      form_oid='lbcg', visit_scope='PLANNED_VISITS')
        self.assertEqual(resolve_field(Client(), allow_lab_singleton_all_visits=True, **kwargs)['path'],
                         'JHNFS/*/lbcg/lbcg/SYSLBDAT')
        with self.assertRaises(ObjectResolveError):
            resolve_field(Client(), **kwargs)

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar', return_value=('已查', ''))
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_composite_lab_condition_uses_singleton_scope_and_relative_binding(self, resolve, _code):
        target = field('SYSLBDAT', group='lbcg', repeat=False, visit='*')
        target['path'] = 'JHNFS/*/lbcg/lbcg/SYSLBDAT'
        condition = field('CGPERF', group='lbcg', repeat=False, visit='*')
        condition['path'] = 'JHNFS/*/lbcg/lbcg/CGPERF'
        resolve.side_effect = [target, condition]
        class Client:
            def grammar_check(self, detail):
                self.detail = detail
                return {'data': {'validOrNot': True}}
        client = Client()
        result = PushResult()
        push_one_rule(client, {
            'check_type': 'CONDITIONAL_REQUIRED', 'check_type_label': '条件必填', 'target_field': '标本采集日期',
            'condition_clauses': [{'field': '凝血功能', 'value': '已查', 'operator': 'EQUAL'}],
            'dvp_row': {'visit': 'V1', 'visit_scope': 'PLANNED_VISITS', 'form_name': '凝血功能',
                        'form_oid': 'lbcg', 'form_oid_source': 'COMPOSITE_LAB_FORM'},
        }, {'query_desc': 'test'}, project_id=1, version_id=1, snapshot_id=1,
           dry_run=True, result=result, visit_map={'V1': 1})
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertTrue(resolve.call_args_list[1].kwargs['allow_lab_singleton_all_visits'])
        paths = [node['path'] for node in client.detail['conditionExp'] if node.get('type') == 'SELECTOR']
        self.assertEqual(paths, ['$EG/$E/$F/$IG/CGPERF'])

    def test_lab_dry_run_binds_range_and_significance_to_result_row(self):
        def item(oid, name, visit='V1'):
            result = field(oid, group='serte', visit=visit)['selector']['list'][-1].copy()
            result.update(
                cnName=name,
                parentPathList=field(oid, group='serte', visit=visit)['selector']['list'][:-1],
                absoluteChinesePath=f'{visit}/血常规/{name}',
                fullShortPath=f'JHNFS/{visit}/lb/serte/{oid}',
            )
            return result

        class Client:
            def __init__(self):
                self.items = [
                    item('SYSLBORRES', '结果'), item('ZCZFW', '正常值范围'),
                    item('LBCLSIG', '临床意义判断'),
                ]
                self.grammar_detail = None
            def search_objects(self, **kwargs):
                return {'data': {'itemList': [{'list': self.items}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'
            def grammar_check(self, detail):
                self.grammar_detail = detail
                return {'data': {'validOrNot': True}}

        client = Client()
        result = PushResult()
        push_one_rule(client, {
            'check_type': 'LAB', 'check_type_label': '实验室核查', 'target_field': '结果',
            'condition_field': '临床意义判断', 'condition_value': '异常无临床意义',
            'lab_normal_range_field': '正常值范围', 'lab_condition_operator': 'EQUAL',
            'dvp_row': {'visit': 'V1', 'form_name': '血常规', 'form_oid': 'lb'},
        }, {'query_desc': 'test', 'result_expression': 'lbIsNormal'},
           project_id=1, version_id=1, snapshot_id=1, dry_run=True, result=result,
           visit_map={'V1': 1})

        self.assertEqual(result.status, 'dry_run_ok')
        result_paths = [node['path'] for node in client.grammar_detail['resultExp']
                        if node.get('type') == 'SELECTOR']
        condition_paths = [node['path'] for node in client.grammar_detail['conditionExp']
                           if node.get('type') == 'SELECTOR']
        self.assertIn('$EG/$E/$F/$IG[$]/ZCZFW', result_paths)
        self.assertEqual(condition_paths, ['$EG/$E/$F/$IG[$]/LBCLSIG'])

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar', return_value=('是', ''))
    def test_fixed_cross_visit_condition_does_not_inherit_target_wildcard(self, _resolve_code):
        def item(oid, name, visit):
            result = field(oid, group='serte', visit=visit)['selector']['list'][-1].copy()
            result.update(
                cnName=name,
                parentPathList=field(oid, group='serte', visit=visit)['selector']['list'][:-1],
                absoluteChinesePath=f'{visit}/血常规/{name}',
                fullShortPath=f'JHNFS/{visit}/lb/serte/{oid}',
            )
            return result

        class Client:
            def __init__(self):
                self.items = [item('RESULT', '结果', 'V1'), item('RESULT', '结果', 'V2'),
                              item('FLAG', '检查开关', 'V1'), item('FLAG', '检查开关', 'V2')]
                self.grammar_detail = None
            def search_objects(self, **kwargs):
                return {'data': {'itemList': [{'list': self.items}]}}
            flatten_items = staticmethod(RdmpClient.flatten_items)
            def next_context_key(self):
                return 'test'
            def grammar_check(self, detail):
                self.grammar_detail = detail
                return {'data': {'validOrNot': True}}

        client = Client()
        result = PushResult()
        push_one_rule(client, {
            'check_type': 'CONDITIONAL_REQUIRED', 'check_type_label': '条件必填', 'target_field': '结果',
            'condition_clauses': [{'field': '检查开关', 'value': '是', 'operator': 'EQUAL', 'visit': 'V2'}],
            'dvp_row': {'visit': 'V1', 'visit_scope': 'ALL_EVENT_GROUPS', 'form_name': '血常规', 'form_oid': 'lb'},
        }, {'query_desc': 'test'}, project_id=1, version_id=1, snapshot_id=1,
           dry_run=True, result=result, visit_map={'V1': 1, 'V2': 2})

        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(client.grammar_detail['targetObj']['path'], '*/*/lb/serte/RESULT')
        condition_paths = [node['path'] for node in client.grammar_detail['conditionExp']
                           if node.get('type') == 'SELECTOR']
        self.assertEqual(condition_paths, ['JHNFS/V2/lb/serte/FLAG'])


if __name__ == '__main__':
    unittest.main()
