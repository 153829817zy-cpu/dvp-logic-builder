import unittest
from dataclasses import asdict
from unittest.mock import Mock, patch

from services.rule_ast import build_rule_ast
from services.rule_ast_binding import build_current_project_bindings
from services.rule_ast_compiler import (
    activation_unsupported_reason,
    binding_key,
    compile_rebindable_logic_check,
    compile_rebindable_derivation,
    compile_not_empty_logic_check,
    compile_required_logic_check,
    compile_supported_logic_check,
    compile_supported_rule,
    compile_time_date_logic_check,
    rebind_expression,
    unbound_reference_inputs,
)
from services.dvp_parser import DvpRow, _fallback_classify
from services.expression_builder import (
    build_and_expression, build_group_expression, build_include_expression, build_or_expression,
)
from services.object_resolver import ObjectResolveError, resolve_field, resolve_visit
from services.rdmp_rule_pusher import PushResult, push_one_rule
from services.rule_generator import generate_single_rule


def source_selector(uid: str, field: str) -> dict:
    return {
        'type': 'SELECTOR',
        'contextKey': f'source-{uid}',
        'path': f'来源访视/来源表单/{field}',
        'selector': {'properties': 1, 'list': [
            {'nodeType': 2, 'uid': 'source-visit', 'oid': 'V1', 'cnName': '来源访视'},
            {'nodeType': 3, 'uid': 'source-form', 'oid': 'F1', 'cnName': '来源表单'},
            {'nodeType': 6, 'uid': uid, 'oid': field, 'cnName': field},
        ]},
    }


def bound_selector(uid: str, field: str) -> dict:
    selector = source_selector(uid, field)
    selector['contextKey'] = f'target-{uid}'
    selector['path'] = f'目标访视/目标表单/{field}'
    selector['selector']['list'][0]['uid'] = 'target-visit'
    selector['selector']['list'][1]['uid'] = 'target-form'
    selector['selector']['list'][2]['uid'] = f'target-{uid}'
    return selector


def repeated_bound_selector(uid: str, field: str, group: str) -> dict:
    selector = bound_selector(uid, field)
    selector['selector']['list'].insert(-1, {
        'nodeType': 4,
        'uid': f'target-group-{uid}',
        'oid': group,
        'cnName': group,
        'repeatability': True,
    })
    return selector


class RuleAstCompilerTests(unittest.TestCase):
    def setUp(self):
        start = source_selector('start', '开始时间')
        end = source_selector('end', '结束时间')
        self.content = {
            'scene': 'LOGIC_CHECK',
            'iff': False,
            'triggerQuery': True,
            'targetObj': end,
            'conditionExp': [
                {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, start,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
                {'type': 'SYMBOL', 'subType': 'AND', 'code': '&&'},
                {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, end,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
            'resultExp': [
                {'type': 'FUNCTION', 'subType': 'TIME_DIFF', 'expCode': 'timeDiff'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, end,
                {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','}, start,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
                {'type': 'SYMBOL', 'subType': 'GREATER_THAN', 'code': '>'},
                {'type': 'INPUT', 'content': '0'},
            ],
        }
        self.ast = build_rule_ast(self.content, query_text='结束时间应晚于开始时间')
        self.bindings = {}
        for selector in (start, end):
            reference_ast = build_rule_ast({'targetObj': selector})['target']
            self.bindings[binding_key(reference_ast)] = bound_selector(
                selector['selector']['list'][-1]['uid'], selector['selector']['list'][-1]['cnName']
            )

    def test_rebind_replaces_all_source_selectors(self):
        rebound = rebind_expression(self.content['resultExp'], self.bindings)
        rendered = str(rebound)
        self.assertIn('target-start', rendered)
        self.assertIn('target-end', rendered)
        self.assertNotIn('source-start', rendered)
        self.assertNotIn('source-end', rendered)
        self.assertEqual(rebound[0]['subType'], 'TIME_DIFF')

    def test_binding_key_distinguishes_same_named_fields_in_different_repeating_groups(self):
        first = source_selector('dose-a', '剂量')
        second = source_selector('dose-b', '剂量')
        first['selector']['list'].insert(-1, {
            'nodeType': 4, 'uid': 'group-a', 'oid': 'CM_A', 'cnName': '合并用药 A', 'repeatability': True,
        })
        second['selector']['list'].insert(-1, {
            'nodeType': 4, 'uid': 'group-b', 'oid': 'CM_B', 'cnName': '合并用药 B', 'repeatability': True,
        })
        first_ref = build_rule_ast({'targetObj': first})['target']
        second_ref = build_rule_ast({'targetObj': second})['target']
        self.assertNotEqual(binding_key(first_ref), binding_key(second_ref))

    def test_compile_time_date_logic_check_keeps_expression_structure(self):
        detail = compile_time_date_logic_check(self.ast, self.bindings)
        self.assertEqual(detail['scene'], 'LOGIC_CHECK')
        self.assertEqual(detail['resultExp'][0]['subType'], 'TIME_DIFF')
        self.assertEqual(detail['conditionExp'][0]['subType'], 'NOT_NA')
        self.assertEqual(detail['queryExp'][0]['content'], '结束时间应晚于开始时间')
        self.assertNotIn('source-', str(detail))

    def test_compile_fails_when_a_current_field_is_missing(self):
        self.bindings.pop(next(iter(self.bindings)))
        with self.assertRaisesRegex(ValueError, '缺少'):
            compile_time_date_logic_check(self.ast, self.bindings)

    def test_compile_pure_not_empty_rule(self):
        target = source_selector('required', '必填字段')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'triggerQuery': True,
            'resultExp': [
                {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, target,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
        }, query_text='必填字段不得为空')
        bindings = {binding_key(ast['target']): bound_selector('required', '必填字段')}
        detail = compile_not_empty_logic_check(ast, bindings)
        self.assertEqual(detail['resultExp'][0]['subType'], 'NOT_NA')
        self.assertEqual(detail['targetObj']['contextKey'], 'target-required')
        self.assertEqual(compile_supported_logic_check(ast, bindings), detail)

    def test_compile_dvp_required_rule_with_condition(self):
        condition = source_selector('checked', '是否检查')
        target = source_selector('date', '检查日期')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'iff': False, 'triggerQuery': True,
            'conditionExp': [condition, {'type': 'SYMBOL', 'subType': 'EQUAL', 'code': '='}, {'type': 'INPUT', 'content': "'是'"}],
            'resultExp': [
                {'type': 'FUNCTION', 'subType': 'IS_NA', 'expCode': 'isNA'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, target,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
        }, query_text='[是否检查]填写为<是>，[检查日期]缺失，请核对。')
        bindings = {
            binding_key(build_rule_ast({'targetObj': condition})['target']): bound_selector('checked', '是否检查'),
            binding_key(ast['target']): bound_selector('date', '检查日期'),
        }
        detail = compile_required_logic_check(ast, bindings)
        self.assertEqual(detail['resultExp'][0]['subType'], 'IS_NA')
        self.assertEqual(detail['conditionExp'][1]['subType'], 'EQUAL')
        self.assertEqual(detail['conditionExp'][2]['content'], "'是'")
        self.assertEqual(compile_supported_logic_check(ast, bindings), detail)

    def test_compile_rebinds_real_range_tokens_without_reinterpreting_them(self):
        target = source_selector('value', '检测值')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'iff': False, 'triggerQuery': True,
            'conditionExp': [
                {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, target,
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
            'resultExp': [
                {'type': 'FUNCTION', 'subType': 'NOT_IN_RANGE', 'expCode': 'notInRange'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, target,
                {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','}, {'type': 'INPUT', 'content': '1.8'},
                {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','}, {'type': 'INPUT', 'content': '6.3'},
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
        }, query_text='检测值不在正常范围内，请核对。')
        bindings = {binding_key(ast['target']): bound_selector('value', '检测值')}
        detail = compile_rebindable_logic_check(ast, bindings)
        self.assertEqual(detail['resultExp'][0]['subType'], 'NOT_IN_RANGE')
        self.assertEqual(detail['resultExp'][4]['content'], '1.8')
        self.assertIn('target-value', str(detail))
        self.assertNotIn('source-value', str(detail))
        self.assertEqual(compile_supported_logic_check(ast, bindings), detail)

    def test_compile_rejects_unknown_rebind_function(self):
        target = source_selector('value', '检测值')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': target,
            'resultExp': [{'type': 'FUNCTION', 'subType': 'UNKNOWN_FUNCTION', 'expCode': 'unknown'}],
        })
        bindings = {binding_key(ast['target']): bound_selector('value', '检测值')}
        with self.assertRaisesRegex(ValueError, 'UNKNOWN_FUNCTION'):
            compile_supported_logic_check(ast, bindings)

    def test_compile_rebinds_intable_activation_targets_and_condition(self):
        condition = source_selector('flag', '是否用药')
        target = source_selector('drug', '药物名称')
        target['selector']['list'].insert(-1, {
            'nodeType': 4, 'uid': 'source-group', 'oid': 'CM', 'cnName': '合并用药记录', 'repeatability': True,
        })
        content = {
            'scene': 'INTABLE_ACTIVATION',
            'conditionExp': [
                condition, {'type': 'SYMBOL', 'subType': 'EQUAL', 'code': '='},
                {'type': 'INPUT', 'content': "'是'"},
            ],
            'targetObjs': [{'entry': 1, 'selectObj': target, 'frontStyle': 1}],
        }
        ast = build_rule_ast(content)
        bindings = {
            binding_key(ast['targets'][0]['reference']): repeated_bound_selector('drug', '药物名称', '合并用药记录'),
            binding_key(build_rule_ast({'targetObj': condition})['target']): bound_selector('flag', '是否用药'),
        }
        detail = compile_supported_rule(ast, bindings)
        self.assertEqual(detail['scene'], 'INTABLE_ACTIVATION')
        self.assertEqual(detail['targetObjs'][0]['frontStyle'], 1)
        self.assertIn('target-drug', str(detail['targetObjs'][0]['selectObj']))
        self.assertIn('target-flag', str(detail['conditionExp']))
        self.assertNotIn('source-', str(detail))

    def test_activation_rejects_raw_source_variable_without_selector(self):
        target = source_selector('target', '目标字段')
        ast = build_rule_ast({
            'scene': 'INTABLE_ACTIVATION',
            'conditionExp': [{'type': 'INPUT', 'content': 'PEPERF=1'}],
            'targetObjs': [{'entry': 1, 'selectObj': target, 'frontStyle': 1}],
        })
        self.assertEqual(unbound_reference_inputs(ast['condition']['expression']), ['PEPERF=1'])
        self.assertIn('无法重绑定的原文变量', activation_unsupported_reason(ast))
        with self.assertRaisesRegex(ValueError, '无法重绑定的原文变量'):
            compile_supported_rule(ast, {
                binding_key(ast['targets'][0]['reference']): bound_selector('target', '目标字段'),
            })

    @patch('services.rule_ast_binding.resolve_visit')
    def test_activation_visit_level_target_uses_visit_resolver(self, resolve_visit):
        visit_target = {
            'type': 'SELECTOR', 'selector': {'properties': 1, 'list': [{
                'nodeType': 2, 'uid': 'source-visit', 'oid': 'V2', 'cnName': '随访 2',
            }]}, 'contextKey': 'source-visit', 'path': '随访 2',
        }
        ast = build_rule_ast({
            'scene': 'DYNAMIC_ACTIVATION',
            'conditionExp': [{'type': 'INPUT', 'content': '1'}],
            'targetObjs': [{'entry': 1, 'selectObj': visit_target, 'frontStyle': 2}],
        })
        resolve_visit.return_value = bound_selector('visit', '随访 2')
        bindings = build_current_project_bindings(
            object(), ast, project_id=9, version_id=8, snapshot_id=7, visit_map={'随访 2': 1},
        )
        detail = compile_supported_rule(ast, bindings)
        self.assertEqual(resolve_visit.call_args.kwargs['visit_name'], '随访 2')
        self.assertEqual(detail['targetObjs'][0]['frontStyle'], 2)

    def test_compile_rebinds_empty_formula_derivation_without_inventing_expression(self):
        target = source_selector('sex', '性别')
        ast = build_rule_ast({
            'scene': 'DERIVED_CALCULATE', 'targetObj': target,
            'completeNlp': None, 'conditionExp': [], 'conditionExpStr': '',
        })
        bindings = {binding_key(ast['target']): bound_selector('sex', '性别')}
        detail = compile_rebindable_derivation(ast, bindings)
        self.assertEqual(detail['scene'], 'DERIVED_CALCULATE')
        self.assertEqual(detail['conditionExp'], [])
        self.assertIsNone(detail['completeNlp'])
        self.assertIn('target-sex', str(detail['targetObj']))
        self.assertEqual(compile_supported_rule(ast, bindings), detail)

    def test_resolve_visit_uses_exact_rdmp_event_node(self):
        client = Mock()
        client.flatten_items.return_value = [{
            'nodeType': 2, 'uid': 'target-v2', 'oid': 'V2', 'cnName': '随访 2',
            'parentPathList': [{'nodeType': 1, 'uid': 'event-group', 'oid': 'EG', 'cnName': '事件组'}],
        }]
        client.next_context_key.return_value = 'ctx-visit'
        selector = resolve_visit(client, snapshot_id=3, version_id=2, visit_name='随访 2')
        self.assertEqual(client.search_objects.call_args.kwargs['node_type'], 2)
        self.assertEqual(selector['selector']['list'][-1]['uid'], 'target-v2')
        self.assertEqual(selector['structType'], 'EVENT')

    def test_field_resolution_rejects_ambiguous_top_candidates(self):
        client = Mock()
        client.flatten_items.return_value = [
            {
                'id': 'field-v1', 'uid': 'field-v1', 'oid': 'DATE', 'cnName': '检查日期',
                'fullShortPath': 'V1/F1/DATE',
                'parentPathList': [{'nodeType': 2, 'uid': 'v1', 'cnName': 'V1'}],
            },
            {
                'id': 'field-v2', 'uid': 'field-v2', 'oid': 'DATE', 'cnName': '检查日期',
                'fullShortPath': 'V2/F2/DATE',
                'parentPathList': [{'nodeType': 2, 'uid': 'v2', 'cnName': 'V2'}],
            },
        ]
        with self.assertRaisesRegex(ObjectResolveError, '同等匹配对象'):
            resolve_field(client, snapshot_id=3, version_id=2, field_label='检查日期')

    def test_field_resolution_uses_unique_best_form_match(self):
        client = Mock()
        client.flatten_items.return_value = [
            {
                'id': 'field-a', 'uid': 'field-a', 'oid': 'DATE', 'cnName': '检查日期',
                'fullShortPath': 'V1/目标表单/DATE',
                'parentPathList': [{'nodeType': 3, 'uid': 'form-a', 'cnName': '目标表单'}],
            },
            {
                'id': 'field-b', 'uid': 'field-b', 'oid': 'DATE', 'cnName': '检查日期',
                'fullShortPath': 'V1/其他表单/DATE',
                'parentPathList': [{'nodeType': 3, 'uid': 'form-b', 'cnName': '其他表单'}],
            },
        ]
        client.next_context_key.return_value = 'ctx'
        selector = resolve_field(client, snapshot_id=3, version_id=2, field_label='检查日期', form_name='目标表单')
        self.assertEqual(selector['selector']['list'][-1]['uid'], 'field-a')

    @patch('services.rule_ast_binding.resolve_field')
    def test_current_project_bindings_resolve_each_source_field_once(self, resolve_field):
        resolve_field.side_effect = [bound_selector('start', '开始时间'), bound_selector('end', '结束时间')]
        bindings = build_current_project_bindings(
            object(), self.ast, project_id=9, version_id=8, snapshot_id=7, visit_map={'来源访视': 1}
        )
        self.assertEqual(len(bindings), 2)
        self.assertEqual(resolve_field.call_count, 2)
        self.assertEqual({item['contextKey'] for item in bindings.values()}, {'target-start', 'target-end'})

    @patch('services.rule_ast_binding.resolve_field')
    def test_current_project_bindings_passes_repeating_group_to_resolver(self, resolve_field):
        selector = source_selector('dose', '剂量')
        selector['selector']['list'].insert(-1, {
            'nodeType': 4, 'uid': 'source-group', 'oid': 'CM', 'cnName': '合并用药记录', 'repeatability': True,
        })
        ast = build_rule_ast({'scene': 'LOGIC_CHECK', 'targetObj': selector, 'resultExp': [selector]})
        resolve_field.return_value = repeated_bound_selector('dose', '剂量', '合并用药记录')
        build_current_project_bindings(
            object(), ast, project_id=9, version_id=8, snapshot_id=7, visit_map={'来源访视': 1},
        )
        self.assertEqual(resolve_field.call_count, 1)
        self.assertEqual(resolve_field.call_args.kwargs['group_name'], '合并用药记录')

    @patch('services.rule_ast_binding.resolve_item_group')
    @patch('services.rule_ast_binding.resolve_form')
    @patch('services.rule_ast_binding.resolve_field')
    def test_activation_target_bindings_use_form_and_group_resolvers(self, resolve_field, resolve_form, resolve_item_group):
        condition = source_selector('flag', '是否发生不良事件')
        form_target = source_selector('unused', 'unused')
        form_target['selector']['list'] = form_target['selector']['list'][:-1]
        group_target = source_selector('unused-group-field', 'unused')
        group_target['selector']['list'][-1] = {
            'nodeType': 4, 'uid': 'source-group', 'oid': 'AEG', 'cnName': '不良事件分组', 'repeatability': True,
        }
        ast = build_rule_ast({
            'scene': 'DYNAMIC_ACTIVATION',
            'conditionExp': [condition],
            'targetObjs': [
                {'entry': 1, 'selectObj': form_target, 'frontStyle': 2},
                {'entry': 1, 'selectObj': group_target, 'frontStyle': 2},
            ],
        })
        resolve_field.return_value = bound_selector('flag', '是否发生不良事件')
        resolve_form.return_value = bound_selector('form', '来源表单')
        resolve_item_group.return_value = repeated_bound_selector('group', '不良事件分组', '不良事件分组')
        build_current_project_bindings(
            object(), ast, project_id=9, version_id=8, snapshot_id=7, visit_map={'来源访视': 1},
        )
        self.assertEqual(resolve_form.call_count, 1)
        self.assertEqual(resolve_item_group.call_count, 1)
        self.assertEqual(resolve_form.call_args.kwargs['form_name'], '来源表单')
        self.assertEqual(resolve_item_group.call_args.kwargs['group_name'], '不良事件分组')

    def test_cross_visit_date_comparison_uses_explicit_reference_syntax(self):
        parsed = _fallback_classify(DvpRow(
            seq=1, check_id='TIME-1', visit='V2', form_name='治疗记录',
            query_desc='[治疗日期]早于[访视=V1 筛选期；表单=知情同意书签署；字段=知情同意书签署日期]，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'DATE_BEFORE_FIELD')
        self.assertEqual(parsed.comparison_right_visit, 'V1 筛选期')
        self.assertEqual(parsed.comparison_right_form, '知情同意书签署')
        self.assertEqual(parsed.comparison_right_field, '知情同意书签署日期')

    def test_multi_value_conditional_required_is_normalized(self):
        parsed = _fallback_classify(DvpRow(
            seq=2, check_id='MULTI-1', visit='V1', form_name='不良事件表',
            query_desc='[不良事件转归]填写为<症状消失>或<症状缓解>或<死亡>，[结束或缓解日期]缺失，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertEqual(parsed.condition_value, '症状消失||症状缓解||死亡')

    def test_date_apart_uses_explicit_interval_syntax(self):
        parsed = _fallback_classify(DvpRow(
            seq=3, check_id='DATE-1', visit='V3', form_name='随访信息',
            query_desc='[随访日期]较[访视=V2；表单=治疗记录；字段=治疗日期]间隔天数大于<37>，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'DATE_APART_GT')
        self.assertEqual(parsed.comparison_value, '37')
        self.assertEqual(parsed.comparison_right_visit, 'V2')
        self.assertEqual(parsed.comparison_right_form, '治疗记录')
        self.assertEqual(parsed.comparison_right_field, '治疗日期')

    def test_date_apart_outside_window_uses_explicit_interval_syntax(self):
        parsed = _fallback_classify(DvpRow(
            seq=4, check_id='DATE-2', visit='V3', form_name='随访信息',
            query_desc='[随访日期]较[治疗日期]间隔天数不在<23>至<37>，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'DATE_APART_OUTSIDE_RANGE')
        self.assertEqual(parsed.comparison_value, '23')
        self.assertEqual(parsed.comparison_upper_value, '37')

    def test_include_and_not_include_use_explicit_membership_syntax(self):
        include = _fallback_classify(DvpRow(
            seq=5, check_id='INCLUDE-1', visit='V1', form_name='严重不良事件',
            query_desc='[严重不良事件分类]包含<导致死亡>，请核对。',
        ))
        not_include = _fallback_classify(DvpRow(
            seq=6, check_id='INCLUDE-2', visit='V1', form_name='不良事件',
            query_desc='[不良事件名称]不包含<内漏>，请核对。',
        ))
        self.assertEqual(include.comparison_operator, 'INCLUDE')
        self.assertEqual(not_include.comparison_operator, 'NOT_INCLUDE')
        self.assertEqual(include.comparison_value, '导致死亡')
        expression = build_include_expression(bound_selector('sae', '严重不良事件分类'), '导致死亡')
        self.assertEqual(expression[0]['subType'], 'INCLUDE')
        self.assertEqual(expression[4]['content'], "'导致死亡'")

    def test_field_equal_and_not_equal_use_explicit_field_references(self):
        equal = _fallback_classify(DvpRow(
            seq=51, check_id='FIELD-EQ', visit='V2', form_name='随访表',
            query_desc='[确认日期]等于[访视=V1；表单=签署知情同意书；字段=签署日期]，请核对。',
        ))
        not_equal = _fallback_classify(DvpRow(
            seq=52, check_id='FIELD-NE', visit='V2', form_name='随访表',
            query_desc='[开始日期]不等于[结束日期]，请核对。',
        ))
        greater = _fallback_classify(DvpRow(
            seq=53, check_id='FIELD-GT', visit='V2', form_name='生命体征',
            query_desc='[收缩压]大于[舒张压]，请核对。',
        ))
        self.assertEqual(equal.comparison_operator, 'FIELD_EQUAL')
        self.assertEqual(equal.comparison_right_visit, 'V1')
        self.assertEqual(equal.comparison_right_form, '签署知情同意书')
        self.assertEqual(equal.comparison_right_field, '签署日期')
        self.assertEqual(not_equal.comparison_operator, 'FIELD_NOT_EQUAL')
        self.assertEqual(not_equal.comparison_right_field, '结束日期')
        self.assertEqual(greater.comparison_operator, 'FIELD_GREATER_THAN')
        self.assertEqual(greater.comparison_right_field, '舒张压')

    def test_required_conditions_support_not_na_include_cross_form_and_and(self):
        parsed = _fallback_classify(DvpRow(
            seq=7, check_id='REQ-1', visit='V2', form_name='随访表',
            query_desc='[访视=V1；表单=筛选表；字段=是否入组]填写为<是>且[过敏史]不为空且[治疗方式]包含<射频>，[随访日期]缺失，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertEqual(parsed.target_field, '随访日期')
        self.assertEqual([item['operator'] for item in parsed.condition_clauses], ['EQUAL', 'NOT_NA', 'INCLUDE'])
        self.assertEqual(parsed.condition_clauses[0]['visit'], 'V1')
        self.assertEqual(parsed.condition_clauses[0]['form'], '筛选表')
        self.assertEqual(parsed.condition_clauses[0]['field'], '是否入组')
        self.assertEqual(parsed.condition_clauses[2]['value'], '射频')

    def test_ambiguous_not_include_multi_value_is_manual_not_required(self):
        parsed = _fallback_classify(DvpRow(
            seq=8, check_id='REQ-2', visit='V1', form_name='AE',
            query_desc='[不良事件名称]不包含<头痛>或<恶心>，[是否处理]缺失，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CUSTOM')
        self.assertTrue(parsed.needs_manual)

    def test_single_not_na_condition_is_not_rejected_for_empty_condition_value(self):
        parsed = _fallback_classify(DvpRow(
            seq=9, check_id='REQ-NA', visit='V1', form_name='AE',
            query_desc='[开始日期]不为空，[结束日期]缺失，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertFalse(parsed.needs_manual)
        self.assertEqual(parsed.condition_clauses[0]['operator'], 'NOT_NA')

    def test_or_group_preserves_parentheses_when_combined_with_and(self):
        grouped = build_group_expression([
            {'type': 'INPUT', 'content': 'A'},
            {'type': 'SYMBOL', 'subType': 'OR', 'code': '||'},
            {'type': 'INPUT', 'content': 'B'},
        ])
        self.assertEqual(grouped[0]['content'], '(')
        self.assertEqual(grouped[-1]['content'], ' )')

    def test_boolean_connectors_keep_required_rdmp_whitespace_tokens(self):
        left = [{'type': 'INPUT', 'content': 'A'}]
        right = [{'type': 'INPUT', 'content': 'B'}]
        self.assertEqual([item.get('content') for item in build_and_expression([left, right])], ['A', ' ', None, ' ', 'B'])
        self.assertEqual([item.get('content') for item in build_or_expression([left, right])], ['A', ' ', None, ' ', 'B'])

    def test_comparison_templates_parse_time_datetime_and_numeric_difference(self):
        time_check = _fallback_classify(DvpRow(
            seq=11, check_id='TIME-2', visit='V1', form_name='治疗记录',
            query_desc='[治疗结束时间]同日早于[治疗开始时间]，请核对。',
        ))
        datetime_check = _fallback_classify(DvpRow(
            seq=12, check_id='DATETIME-1', visit='V1', form_name='给药记录',
            query_desc='[给药结束日期]+[给药结束时间]早于[给药开始日期]+[给药开始时间]，请核对。',
        ))
        difference_check = _fallback_classify(DvpRow(
            seq=13, check_id='NUMBER-1', visit='V1', form_name='尿垫试验',
            query_desc='[漏尿量]不等于[最终尿垫重量]-[初始尿垫重量]，请核对。',
        ))
        self.assertEqual(time_check.comparison_operator, 'TIME_WITHIN_DAY_BEFORE')
        self.assertEqual(datetime_check.comparison_operator, 'DATETIME_BEFORE')
        self.assertEqual(datetime_check.target_field, '给药结束时间')
        self.assertEqual(datetime_check.comparison_left_auxiliary_field, '给药结束日期')
        self.assertEqual(datetime_check.comparison_right_auxiliary_field, '给药开始日期')
        self.assertEqual(difference_check.comparison_operator, 'NUMBER_DIFFERENCE_NOT_EQUAL')
        self.assertEqual(difference_check.comparison_right_field, '最终尿垫重量')
        self.assertEqual(difference_check.comparison_right_auxiliary_field, '初始尿垫重量')

    def test_number_in_range_uses_explicit_numeric_bounds(self):
        parsed = _fallback_classify(DvpRow(
            seq=16, check_id='RANGE-1', visit='V1', form_name='实验室',
            query_desc='[中性粒细胞测量结果]在<1.8-6.3>正常范围内，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'NUMBER_IN_RANGE')
        self.assertEqual((parsed.comparison_value, parsed.comparison_upper_value), ('1.8', '6.3'))

    def test_activation_templates_parse_to_distinct_scenes(self):
        intable = _fallback_classify(DvpRow(
            seq=17, check_id='ACT-1', visit='V1', form_name='生命体征',
            query_desc='[是否进行生命体征检查]填写为<是>，激活字段[检查日期]。',
        ))
        dynamic = _fallback_classify(DvpRow(
            seq=18, check_id='ACT-2', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【不良事件】。',
        ))
        self.assertEqual((intable.check_type, intable.activation_target_type), ('INTABLE_ACTIVATION', 'FIELD'))
        self.assertEqual((dynamic.check_type, dynamic.activation_target_type), ('DYNAMIC_ACTIVATION', 'FORM'))
        self.assertEqual(generate_single_rule(asdict(dynamic))['scene'], 'DYNAMIC_ACTIVATION')

    def test_activation_templates_support_and_and_value_or_conditions(self):
        parsed = _fallback_classify(DvpRow(
            seq=20, check_id='ACT-AND', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>或<未知>且[知情同意书签署日期]不为空，激活表单【不良事件】。',
        ))
        self.assertEqual(parsed.check_type, 'DYNAMIC_ACTIVATION')
        self.assertEqual([clause['operator'] for clause in parsed.condition_clauses], ['EQUAL', 'NOT_NA'])
        self.assertEqual(parsed.condition_clauses[0]['value'], '是||未知')

    def test_activation_templates_accept_source_style_and_check_method_marker(self):
        dynamic = _fallback_classify(DvpRow(
            seq=22, check_id='ACT-SOURCE', visit='V1', form_name='首页',
            query_desc='[有无不良事件]填写为<有>，---激活【不良事件记录表】LOG表；',
        ))
        intable = _fallback_classify(DvpRow(
            seq=23, check_id='ACT-METHOD', visit='V1', form_name='生命体征', check_method='表内激活',
            query_desc='[是否进行生命体征检查]填写为<是>，[检查日期]缺失，请核对。',
        ))
        self.assertEqual((dynamic.check_type, dynamic.target_field), ('DYNAMIC_ACTIVATION', '不良事件记录表'))
        self.assertEqual((intable.check_type, intable.target_field), ('INTABLE_ACTIVATION', '检查日期'))

    def test_activation_templates_support_explicit_multi_targets(self):
        intable = _fallback_classify(DvpRow(
            seq=24, check_id='ACT-MULTI-I', visit='V1', form_name='生命体征',
            query_desc='[是否进行生命体征检查]填写为<是>，激活字段[检查日期|收缩压]。',
        ))
        dynamic = _fallback_classify(DvpRow(
            seq=25, check_id='ACT-MULTI-D', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【不良事件|严重不良事件】。',
        ))
        self.assertEqual(intable.activation_targets, ['检查日期', '收缩压'])
        self.assertEqual(dynamic.activation_targets, ['不良事件', '严重不良事件'])

    def test_dynamic_activation_target_can_pin_each_visit(self):
        parsed = _fallback_classify(DvpRow(
            seq=27, check_id='ACT-VISIT', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【访视=V2；表单=不良事件|访视=V3；表单=严重不良事件】。',
        ))
        self.assertEqual(parsed.activation_targets, ['不良事件', '严重不良事件'])
        self.assertEqual(parsed.activation_target_visits, ['V2', 'V3'])

    def test_intable_activation_can_pin_a_repeating_group_path(self):
        parsed = _fallback_classify(DvpRow(
            seq=29, check_id='ACT-REPEAT-PARSE', visit='V1', form_name='首页',
            query_desc=(
                '[访视=V1；表单=合并用药；字段组=合并用药记录；字段=是否用药]填写为<是>，'
                '激活字段[访视=V1；表单=合并用药；字段组=合并用药记录；字段=药物名称]。'
            ),
        ))
        self.assertEqual(parsed.check_type, 'INTABLE_ACTIVATION')
        self.assertEqual(parsed.condition_clauses[0]['group'], '合并用药记录')
        self.assertEqual(parsed.activation_target_forms, ['合并用药'])
        self.assertEqual(parsed.activation_target_groups, ['合并用药记录'])
        self.assertEqual(parsed.activation_target_visits, ['V1'])

    def test_dynamic_activation_can_target_an_item_group(self):
        parsed = _fallback_classify(DvpRow(
            seq=31, check_id='ACT-GROUP-PARSE', visit='V1', form_name='首页',
            query_desc=(
                '[是否记录合并用药]填写为<是>，'
                '激活字段组【访视=V2；表单=合并用药；字段组=合并用药记录】。'
            ),
        ))
        self.assertEqual((parsed.check_type, parsed.activation_target_type), ('DYNAMIC_ACTIVATION', 'ITEM_GROUP'))
        self.assertEqual(parsed.activation_targets, ['合并用药记录'])
        self.assertEqual(parsed.activation_target_forms, ['合并用药'])
        self.assertEqual(parsed.activation_target_visits, ['V2'])

    def test_dynamic_activation_can_target_all_forms_in_explicit_visits(self):
        parsed = _fallback_classify(DvpRow(
            seq=33, check_id='ACT-VISIT-FORMS-PARSE', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视【V2|V3】全部表单。',
        ))
        self.assertEqual((parsed.check_type, parsed.activation_target_type), ('DYNAMIC_ACTIVATION', 'VISIT_FORMS'))
        self.assertEqual(parsed.activation_target_visits, ['V2', 'V3'])

    def test_visit_form_activation_can_explicitly_exclude_forms(self):
        parsed = _fallback_classify(DvpRow(
            seq=35, check_id='ACT-VISIT-EXCLUDE-PARSE', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视【V2】全部表单（排除【其他支架系统|手术记录】）。',
        ))
        self.assertEqual(parsed.activation_target_type, 'VISIT_FORMS')
        self.assertEqual(parsed.activation_excluded_forms, ['其他支架系统', '手术记录'])

    def test_dynamic_activation_can_target_an_explicit_visit_range(self):
        parsed = _fallback_classify(DvpRow(
            seq=38, check_id='ACT-VISIT-RANGE-PARSE', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视范围【V4|V10】全部表单。',
        ))
        self.assertEqual((parsed.check_type, parsed.activation_target_type), ('DYNAMIC_ACTIVATION', 'VISIT_RANGE_FORMS'))
        self.assertEqual(parsed.activation_target_visits, ['V4', 'V10'])

    def test_visit_range_requires_exactly_two_endpoints(self):
        parsed = _fallback_classify(DvpRow(
            seq=39, check_id='ACT-VISIT-RANGE-INVALID', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视范围【V4】全部表单。',
        ))
        self.assertTrue(parsed.needs_manual)
        self.assertIn('两个明确', parsed.manual_reason)

    @patch('services.rdmp_rule_pusher.resolve_form')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_activation_rule_to_grammar_check(self, resolve_field, resolve_form):
        parsed = _fallback_classify(DvpRow(
            seq=19, check_id='ACT-3', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【不良事件】。',
        ))
        resolve_field.return_value = bound_selector('condition', '是否发生不良事件')
        resolve_form.return_value = bound_selector('form', '不良事件')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(detail['scene'], 'DYNAMIC_ACTIVATION')
        self.assertEqual(detail['targetObjs'][0]['frontStyle'], 2)

    @patch('services.rdmp_rule_pusher.resolve_form')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_activation_and_or_conditions_with_grouping(self, resolve_field, resolve_form):
        parsed = _fallback_classify(DvpRow(
            seq=21, check_id='ACT-AND-PUSH', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>或<未知>且[知情同意书签署日期]不为空，激活表单【不良事件】。',
        ))
        resolve_field.side_effect = [bound_selector('condition-1', '是否发生不良事件'), bound_selector('condition-2', '知情同意书签署日期')]
        resolve_form.return_value = bound_selector('form', '不良事件')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        condition = client.grammar_check.call_args.args[0]['conditionExp']
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(condition[0]['content'], '(')
        self.assertIn('NOT_NA', [node.get('subType') for node in condition])

    @patch('services.rdmp_rule_pusher.resolve_form')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_multiple_dynamic_targets(self, resolve_field, resolve_form):
        parsed = _fallback_classify(DvpRow(
            seq=26, check_id='ACT-MULTI-PUSH', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【不良事件|严重不良事件】。',
        ))
        resolve_field.return_value = bound_selector('condition', '是否发生不良事件')
        resolve_form.side_effect = [bound_selector('form-1', '不良事件'), bound_selector('form-2', '严重不良事件')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        targets = client.grammar_check.call_args.args[0]['targetObjs']
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(len(targets), 2)

    @patch('services.rdmp_rule_pusher.resolve_form')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_dynamic_targets_with_explicit_visits(self, resolve_field, resolve_form):
        parsed = _fallback_classify(DvpRow(
            seq=28, check_id='ACT-VISIT-PUSH', visit='V1', form_name='首页',
            query_desc='[是否发生不良事件]填写为<是>，激活表单【访视=V2；表单=不良事件|访视=V3；表单=严重不良事件】。',
        ))
        resolve_field.return_value = bound_selector('condition', '是否发生不良事件')
        resolve_form.side_effect = [bound_selector('form-1', '不良事件'), bound_selector('form-2', '严重不良事件')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1, 'V2': 2, 'V3': 3})
        self.assertEqual([call.kwargs['visit_name'] for call in resolve_form.call_args_list], ['V2', 'V3'])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_repeating_group_activation_with_explicit_path(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=30, check_id='ACT-REPEAT-PUSH', visit='V1', form_name='首页',
            query_desc=(
                '[访视=V1；表单=合并用药；字段组=合并用药记录；字段=是否用药]填写为<是>，'
                '激活字段[访视=V1；表单=合并用药；字段组=合并用药记录；字段=药物名称]。'
            ),
        ))
        resolve_field.side_effect = [
            repeated_bound_selector('condition', '是否用药', '合并用药记录'),
            repeated_bound_selector('target', '药物名称', '合并用药记录'),
        ]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        target_call = resolve_field.call_args_list[1].kwargs
        detail = client.grammar_check.call_args.args[0]
        target_nodes = detail['targetObjs'][0]['selectObj']['selector']['list']
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual((target_call['form_name'], target_call['group_name'], target_call['visit_name']), ('合并用药', '合并用药记录', 'V1'))
        self.assertTrue(any(node.get('nodeType') == 4 and node.get('repeatability') for node in target_nodes))

    @patch('services.rdmp_rule_pusher.resolve_item_group')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_dynamic_item_group_activation(self, resolve_field, resolve_item_group):
        parsed = _fallback_classify(DvpRow(
            seq=32, check_id='ACT-GROUP-PUSH', visit='V1', form_name='首页',
            query_desc=(
                '[是否记录合并用药]填写为<是>，'
                '激活字段组【访视=V2；表单=合并用药；字段组=合并用药记录】。'
            ),
        ))
        resolve_field.return_value = bound_selector('condition', '是否记录合并用药')
        resolve_item_group.return_value = repeated_bound_selector('group', '合并用药记录', '合并用药记录')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1, 'V2': 2})
        target_call = resolve_item_group.call_args.kwargs
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual((target_call['group_name'], target_call['form_name'], target_call['visit_name']), ('合并用药记录', '合并用药', 'V2'))
        self.assertEqual(detail['targetObjs'][0]['frontStyle'], 2)

    @patch('services.rdmp_rule_pusher.resolve_forms_in_visit')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_all_forms_in_explicit_visits(self, resolve_field, resolve_forms_in_visit):
        parsed = _fallback_classify(DvpRow(
            seq=34, check_id='ACT-VISIT-FORMS-PUSH', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视【V2|V3】全部表单。',
        ))
        resolve_field.return_value = bound_selector('condition', '患者是否入组')
        resolve_forms_in_visit.side_effect = [
            [bound_selector('form-1', 'V2 表单 A'), bound_selector('form-2', 'V2 表单 B')],
            [bound_selector('form-3', 'V3 表单 A')],
        ]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1, 'V2': 2, 'V3': 3})
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual([call.kwargs['visit_name'] for call in resolve_forms_in_visit.call_args_list], ['V2', 'V3'])
        self.assertEqual(len(detail['targetObjs']), 3)
        self.assertTrue(all(target['frontStyle'] == 2 for target in detail['targetObjs']))

    @patch('services.rdmp_rule_pusher.resolve_forms_in_visit')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_visit_forms_after_explicit_exclusion(self, resolve_field, resolve_forms_in_visit):
        parsed = _fallback_classify(DvpRow(
            seq=36, check_id='ACT-VISIT-EXCLUDE-PUSH', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视【V2】全部表单（排除【V2 表单 B】）。',
        ))
        resolve_field.return_value = bound_selector('condition', '患者是否入组')
        resolve_forms_in_visit.return_value = [bound_selector('form-1', 'V2 表单 A'), bound_selector('form-2', 'V2 表单 B')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1, 'V2': 2})
        targets = client.grammar_check.call_args.args[0]['targetObjs']
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0]['selectObj']['selector']['list'][-1]['cnName'], 'V2 表单 A')

    @patch('services.rdmp_rule_pusher.resolve_forms_in_visit')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_rejects_unmatched_visit_form_exclusion(self, resolve_field, resolve_forms_in_visit):
        parsed = _fallback_classify(DvpRow(
            seq=37, check_id='ACT-VISIT-EXCLUDE-INVALID', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视【V2】全部表单（排除【不存在表单】）。',
        ))
        resolve_field.return_value = bound_selector('condition', '患者是否入组')
        resolve_forms_in_visit.return_value = [bound_selector('form-1', 'V2 表单 A')]
        with self.assertRaisesRegex(ValueError, '排除表单未在目标访视中找到'):
            push_one_rule(Mock(), asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=PushResult(), visit_map={'V1': 1, 'V2': 2})

    @patch('services.rdmp_rule_pusher.resolve_forms_in_visit_range')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_all_forms_in_an_explicit_visit_range(self, resolve_field, resolve_forms_in_visit_range):
        parsed = _fallback_classify(DvpRow(
            seq=40, check_id='ACT-VISIT-RANGE-PUSH', visit='V1', form_name='首页',
            query_desc='[患者是否入组]填写为<是>，激活访视范围【V4|V10】全部表单。',
        ))
        resolve_field.return_value = bound_selector('condition', '患者是否入组')
        resolve_forms_in_visit_range.return_value = [bound_selector('form-1', 'V4 表单'), bound_selector('form-2', 'V10 表单')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_forms_in_visit_range.call_args.kwargs['start_visit'], 'V4')
        self.assertEqual(resolve_forms_in_visit_range.call_args.kwargs['end_visit'], 'V10')

    def test_new_comparison_templates_reject_incomplete_explicit_paths(self):
        parsed = _fallback_classify(DvpRow(
            seq=15, check_id='DATETIME-INVALID', visit='V1', form_name='给药记录',
            query_desc='[访视=V1；字段=结束日期]+[结束时间]早于[开始日期]+[开始时间]，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CUSTOM')
        self.assertTrue(parsed.needs_manual)
        draft = generate_single_rule(asdict(parsed), form_seq=0)
        self.assertTrue(draft['needs_manual'])
        self.assertIn('待解析字段', draft['logic_expression'])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_new_comparison_templates_to_grammar_check(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=14, check_id='DATETIME-2', visit='V1', form_name='给药记录',
            query_desc='[给药结束日期]+[给药结束时间]早于[给药开始日期]+[给药开始时间]，请核对。',
        ))
        resolve_field.side_effect = [
            bound_selector('end-time', '给药结束时间'), bound_selector('end-date', '给药结束日期'),
            bound_selector('start-time', '给药开始时间'), bound_selector('start-date', '给药开始日期'),
        ]
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']}, project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1})
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual([item['subType'] for item in detail['resultExp'] if item.get('type') == 'FUNCTION'], ['TO_TIME_STAMP', 'TO_TIME_STAMP'])
        self.assertEqual([item['subType'] for item in detail['conditionExp'] if item.get('type') == 'FUNCTION'], ['NOT_NA'] * 4)

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_field_equal_and_not_equal_to_grammar_check(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=53, check_id='FIELD-NE-PUSH', visit='V1', form_name='治疗记录',
            query_desc='[开始日期]不等于[结束日期]，请核对。',
        ))
        resolve_field.side_effect = [bound_selector('start', '开始日期'), bound_selector('end', '结束日期')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('NOT_EQUAL', [item.get('subType') for item in detail['resultExp']])
        self.assertEqual([item.get('subType') for item in detail['conditionExp'] if item.get('type') == 'FUNCTION'], ['NOT_NA', 'NOT_NA'])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_field_greater_than_to_grammar_check(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=54, check_id='FIELD-GT-PUSH', visit='V1', form_name='生命体征',
            query_desc='[收缩压]大于[舒张压]，请核对。',
        ))
        resolve_field.side_effect = [bound_selector('sbp', '收缩压'), bound_selector('dbp', '舒张压')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('GREATER_THAN', [item.get('subType') for item in detail['resultExp']])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_date_comparison_with_explicit_day_offset(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=56, check_id='DATE-OFFSET-PUSH', visit='V1', form_name='筛选',
            query_desc='[检查日期]填写为<XXXX>，早于[手术开始日期]-14天，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'DATE_BEFORE_FIELD_OFFSET')
        self.assertEqual(parsed.comparison_value, '-14')
        resolve_field.side_effect = [bound_selector('check', '检查日期'), bound_selector('surgery', '手术开始日期')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('TIME_DIFF', [item.get('subType') for item in detail['resultExp']])
        self.assertEqual(detail['resultExp'][-1]['content'], '-14')

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_not_same_day_date_rule(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=56, check_id='DATE-NOT-SAME-DAY', visit='V1', form_name='检查',
            query_desc='[检查日期]填写为<XXXX>，[手术开始日期]不为同一天，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'DATE_NOT_SAME_DAY')
        resolve_field.side_effect = [bound_selector('check', '检查日期'), bound_selector('surgery', '手术开始日期')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('DATE_APART', [item.get('subType') for item in detail['resultExp']])
        self.assertEqual(detail['resultExp'][-2]['subType'], 'NOT_EQUAL')

    def test_parses_bracketed_numeric_range_with_placeholder_value(self):
        parsed = _fallback_classify(DvpRow(
            seq=57, check_id='RANGE-PARSE', visit='V1', form_name='生命体征',
            query_desc='[收缩压]填写为<XXXX>，不在[90-140]mmHg范围内，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'NUMBER_OUTSIDE_RANGE')
        self.assertEqual((parsed.comparison_value, parsed.comparison_upper_value), ('90', '140'))

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_single_field_value_rule_without_losing_multiple_values(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=58, check_id='VALUE-PUSH', visit='V1', form_name='筛选',
            query_desc='[心绞痛分型]填写为<稳定型>或<不稳定型>，违背入选标准，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'FIELD_EQUAL_VALUE')
        self.assertEqual(parsed.comparison_value, '稳定型||不稳定型')
        resolve_field.return_value = bound_selector('angina', '心绞痛分型')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual([item.get('subType') for item in detail['resultExp'] if item.get('type') == 'SYMBOL'].count('OR'), 1)

    def test_does_not_reduce_two_field_value_combination_to_single_field_rule(self):
        parsed = _fallback_classify(DvpRow(
            seq=59, check_id='VALUE-COMBINATION', visit='V1', form_name='筛选',
            query_desc='既往病史[是否入组]填写为<是>，[一般入选标准]填写为<否>，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CUSTOM')

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_unambiguous_same_form_value_combination(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=60, check_id='COMBO-PUSH', visit='V1', form_name='器械结果',
            query_desc='[TIMI血流]填写为<0级>或<Ⅰ级>，[器械是否成功]填写为<是>，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual(parsed.target_field, '器械是否成功')
        resolve_field.side_effect = [bound_selector('success', '器械是否成功'), bound_selector('flow', 'TIMI血流')]
        resolve_code.side_effect = [('0', 'mapped'), ('1', 'mapped'), ('Y', 'mapped')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('target-flow', str(detail['conditionExp']))
        self.assertIn('target-success', str(detail['resultExp']))
        self.assertIn("'0'", str(detail['conditionExp']))
        self.assertIn("'Y'", str(detail['resultExp']))

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_lab_rule_with_its_actual_reference_range_field(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=55, check_id='LAB-RANGE-PUSH', visit='V1', form_name='实验室检查',
            query_desc='[血钾]填写不在[参考范围]内，[临床意义]填写不为<异常无临床意义>，请核对。',
        ))
        self.assertEqual(parsed.lab_normal_range_field, '参考范围')
        resolve_field.side_effect = [
            bound_selector('potassium', '血钾'), bound_selector('range', '参考范围'),
            bound_selector('clinical', '临床意义'),
        ]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc'], 'result_expression': 'notLbIsNormal'},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['field_label'], '参考范围')
        detail = client.grammar_check.call_args.args[0]
        self.assertIn('NOT_LB_IS_NORMAL', [item.get('subType') for item in detail['resultExp']])

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_push_builds_cross_form_not_na_include_and_conditions(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=10, check_id='REQ-3', visit='V2', form_name='随访表',
            query_desc='[访视=V1；表单=筛选表；字段=是否入组]填写为<是>且[过敏史]不为空且[治疗方式]包含<射频>，[随访日期]缺失，请核对。',
        ))
        target = bound_selector('target', '随访日期')
        enrollment = bound_selector('enrollment', '是否入组')
        allergy = bound_selector('allergy', '过敏史')
        treatment = bound_selector('treatment', '治疗方式')
        resolve_field.side_effect = [target, enrollment, allergy, treatment]
        resolve_code.side_effect = [('1', 'mapped'), ('RF', 'mapped')]
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()

        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True,
            result=result, visit_map={'V1': 11, 'V2': 12},
        )

        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['visit_name'], 'V1')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['form_name'], '筛选表')
        detail = client.grammar_check.call_args.args[0]
        rendered = str(detail['conditionExp'])
        self.assertIn("'1'", rendered)
        self.assertIn("'RF'", rendered)
        self.assertEqual(
            [item['subType'] for item in detail['conditionExp'] if item.get('type') == 'FUNCTION'],
            ['NOT_NA', 'INCLUDE'],
        )


if __name__ == '__main__':
    unittest.main()
