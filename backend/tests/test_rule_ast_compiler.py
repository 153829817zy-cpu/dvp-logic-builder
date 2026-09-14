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
from services.dvp_parser import (
    DvpRow, ParsedCheck, _fallback_classify, classify_dvp_rows,
    enrich_local_checks_with_llm,
)
from services.expression_builder import (
    build_and_expression, build_group_expression, build_include_expression, build_or_expression,
)
from services.object_resolver import ObjectResolveError, apply_relative_selector_template, resolve_field, resolve_visit
from services.rdmp_rule_pusher import PushResult, push_dvp_to_rdmp, push_one_rule
from services.rule_generator import generate_single_rule
from services.visit_scope_expander import expand_visit_scoped_checks
from services.visit_scope import ALL_EVENT_GROUPS, PLANNED_VISITS, is_all_visit_scope, visit_scope_mode
from services.pipeline_filter import split_next_step_checks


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

    @patch('services.dvp_parser.classify_rows_with_llm_batched')
    def test_rules_first_only_sends_unmatched_entries_to_ai(self, classify_with_llm):
        required_row = DvpRow(seq=1, check_id='REQ', visit='V1', form_name='表单', query_desc='[姓名]缺失，请核对。')
        custom_row = DvpRow(seq=2, check_id='CUSTOM', visit='V1', form_name='表单', query_desc='复杂跨表规则')
        local_checks = [_fallback_classify(required_row), _fallback_classify(custom_row)]
        classify_with_llm.return_value = [ParsedCheck(
            check_type='COMPARISON', check_type_label='比较/范围核查', target_field='检查结果',
            comparison_operator='NUMBER_GT', comparison_value='10', needs_manual=False,
            dvp_row={'seq': 2, 'check_id': 'CUSTOM', 'visit': 'V1', 'form_name': '表单'},
        )]

        outcome = enrich_local_checks_with_llm([required_row, custom_row], local_checks)

        self.assertEqual(classify_with_llm.call_args.args[0], [custom_row])
        self.assertEqual(local_checks[0].check_type, 'REQUIRED')
        self.assertEqual(local_checks[1].check_type, 'COMPARISON')
        self.assertEqual(outcome['enriched_count'], 1)

    def test_cross_form_value_combination_uses_current_visit_without_guessing_a_visit(self):
        row = DvpRow(
            seq=244, visit='V0 筛选期', form_name='入选或排除标准', field_label='排除标准9',
            query_desc='[妊娠试验][检查结果]填写为<阳性>，[排除标准9]填写为<否>，请核对。',
        )

        parsed = _fallback_classify(row)

        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual(parsed.target_field, '排除标准9')
        self.assertEqual(parsed.condition_clauses[0]['field'], '检查结果')
        self.assertEqual(parsed.condition_clauses[0]['form'], '妊娠试验')
        self.assertEqual(parsed.condition_clauses[0]['visit'], '')
        self.assertFalse(parsed.needs_manual)

    def test_conditional_required_ignores_explicit_form_context_prefix(self):
        row = DvpRow(
            seq=81, check_id='LAB-81', visit='V1', form_name='实验室检查', field_label='检查结果',
            query_desc=(
                '[实验室检查] [临床意义判断]填写为<正常>或<异常无临床意义>或<异常有临床意义>，'
                '[检查结果]缺失，请核对。'
            ),
        )

        parsed = _fallback_classify(row)

        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertEqual(parsed.target_field, '检查结果')
        self.assertEqual(parsed.condition_field, '临床意义判断')
        self.assertEqual(parsed.condition_value, '正常||异常无临床意义||异常有临床意义')
        self.assertFalse(parsed.needs_manual)
        self.assertEqual(
            generate_single_rule(asdict(parsed))['condition_expression'],
            "临床意义判断='正常' 或 临床意义判断='异常无临床意义' 或 临床意义判断='异常有临床意义'",
        )

    def test_field_comparison_allows_an_explicit_unbracketed_right_operand(self):
        row = DvpRow(
            seq=92, check_id='VS-92', visit='V1', form_name='生命体征',
            query_desc='[舒张压]大于收缩压，请核对。',
        )

        parsed = _fallback_classify(row)

        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'FIELD_GREATER_THAN')
        self.assertEqual(parsed.target_field, '舒张压')
        self.assertEqual(parsed.comparison_right_field, '收缩压')
        self.assertFalse(parsed.needs_manual)

    def test_named_problem_page_condition_is_normalized_as_a_form_reference(self):
        row = DvpRow(
            seq=373, visit='不良事件', form_name='器械缺陷', field_label='器械缺陷是否导致严重不良事件',
            query_desc='[器械缺陷是否导致严重不良事件]填写为<是>，严重不良事件问题页[有无发生严重不良事件]填写为<无>，请核对。',
        )

        parsed = _fallback_classify(row)

        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual(parsed.target_field, '有无发生严重不良事件')
        self.assertEqual(parsed.target_form, '严重不良事件问题页')
        self.assertEqual(parsed.condition_clauses[0]['field'], '器械缺陷是否导致严重不良事件')

    @patch('services.rdmp_rule_pusher.build_visit_map', return_value={})
    @patch('services.rdmp_rule_pusher.push_one_rule')
    def test_dry_run_uses_bounded_parallelism_and_keeps_result_order(self, push_one, _build_visit_map):
        def mark_dry_run(*args, **kwargs):
            kwargs['result'].status = 'dry_run_ok'
            kwargs['result'].grammar_valid = True

        push_one.side_effect = mark_dry_run
        checks = [
            {
                'check_type': 'REQUIRED', 'needs_manual': False,
                'dvp_row': {'seq': index, 'visit': 'V1', 'form_name': '表单'},
            }
            for index in range(1, 5)
        ]
        rules = [
            {'rule_oid': f'R{index}', 'rule_name': f'规则{index}', 'readable_rule': ''}
            for index in range(1, 5)
        ]
        progress, statuses = [], []

        with patch('services.rdmp_rule_pusher.RdmpClient.get_project_basic', return_value={}):
            outcome = push_dvp_to_rdmp(
                checks, rules, base_url='http://rdmp.test', token='token', project_id=1,
                version_id=2, snapshot_id=3, dry_run=True,
                on_progress=lambda completed, total, result: progress.append((completed, total, result.rule_oid)),
                on_status=lambda stage, message, item: statuses.append(stage),
            )

        self.assertEqual(outcome['summary']['dry_run_ok'], 4)
        self.assertEqual([item['rule_oid'] for item in outcome['results']], ['R1', 'R2', 'R3', 'R4'])
        self.assertEqual(sorted(item[0] for item in progress), [1, 2, 3, 4])
        self.assertIn('prepare', statuses)
        self.assertEqual(push_one.call_count, 4)

    def test_multi_visit_scope_expands_same_visit_rules_with_unique_oids(self):
        checks = [{
            'check_type': 'REQUIRED', 'target_visit': '', 'comparison_right_visit': '',
            'dvp_row': {'check_id': 'VS-1', 'visit': 'V0 基线、V1 手术日', 'form_name': '生命体征'},
        }]

        expanded = expand_visit_scoped_checks(checks)

        self.assertEqual([item['dvp_row']['check_id'] for item in expanded], ['VS-1_V0', 'VS-1_V1'])
        self.assertEqual([item['target_visit'] for item in expanded], ['V0 基线', 'V1 手术日'])
        self.assertEqual([item['dvp_row']['source_check_id'] for item in expanded], ['VS-1', 'VS-1'])

    def test_all_visit_scope_keeps_one_rule_for_wildcard_selector(self):
        checks = [{
            'check_type': 'REQUIRED', 'target_visit': '',
            'dvp_row': {
                'check_id': 'VS-1', 'form_name': '生命体征',
                'visit': '筛选期V1\n访视期V2\n访视期V3\n访视期V4\n访视期V5\n访视期V6\n访视期V7\n脱落访视',
            },
        }]

        expanded = expand_visit_scoped_checks(checks)

        self.assertTrue(is_all_visit_scope(checks[0]['dvp_row']['visit']))
        self.assertEqual(len(expanded), 1)
        self.assertEqual(expanded[0]['dvp_row']['visit_scope'], ALL_EVENT_GROUPS)

    def test_published_wildcard_hint_prevents_finite_visit_expansion(self):
        query = '[血常规]缺失，请核对。'
        checks = [{
            'check_type': 'REQUIRED', 'target_visit': '',
            'dvp_row': {
                'check_id': 'LBBR-1', 'form_name': '血常规',
                'visit': '筛选期V1\n访视期V3\n脱落访视/计划外访视', 'query_desc': query,
            },
        }]
        hints = {'LBBR-1': {
            'query_text': query,
            'target': {'path': '*/*/lbbr/lbbr/BRPERF', 'field_oid': 'BRPERF'},
        }}

        expanded = expand_visit_scoped_checks(checks, selector_hints=hints)

        self.assertEqual(len(expanded), 1)
        self.assertEqual(expanded[0]['dvp_row']['check_id'], 'LBBR-1')
        self.assertEqual(expanded[0]['dvp_row']['visit_scope'], ALL_EVENT_GROUPS)
        self.assertEqual(expanded[0]['dvp_row']['selector_template_source'], 'PUBLISHED_RULE')

    def test_changed_dvp_text_does_not_reuse_published_wildcard_scope(self):
        checks = [{
            'check_type': 'REQUIRED', 'target_visit': '',
            'dvp_row': {
                'check_id': 'LBBR-1', 'form_name': '血常规',
                'visit': '筛选期V1、访视期V3', 'query_desc': '[检查日期]缺失，请核对。',
            },
        }]
        hints = {'LBBR-1': {
            'query_text': '[血常规]缺失，请核对。',
            'target': {'path': '*/*/lbbr/lbbr/BRPERF', 'field_oid': 'BRPERF'},
        }}

        expanded = expand_visit_scoped_checks(checks, selector_hints=hints)

        self.assertEqual(len(expanded), 2)

    def test_resolve_field_builds_all_visit_selector_only_for_same_schema(self):
        def item(visit: str):
            return {
                'id': f'item-{visit}', 'uid': 'uid-vsperf', 'oid': 'VSPERF',
                'cnName': '是否进行生命体征检查', 'nodeType': 6,
                'fullShortPath': f'JHNFS/{visit}/vs/vs/VSPERF',
                'parentPathList': [
                    {'id': 'cat', 'oid': 'JHNFS', 'cnName': '计划内访视', 'nodeType': 1, 'fullShortPath': 'JHNFS', 'treeId': '1~JHNFS'},
                    {'id': visit, 'oid': visit, 'cnName': visit, 'nodeType': 2, 'fullShortPath': f'JHNFS/{visit}', 'treeId': f'2~JHNFS~{visit}'},
                    {'id': 'form', 'uid': 'form-vs', 'oid': 'vs', 'cnName': '生命体征', 'nodeType': 3, 'fullShortPath': f'JHNFS/{visit}/vs', 'treeId': f'3~JHNFS~{visit}~form'},
                    {'id': 'group', 'uid': 'group-vs', 'oid': 'vs', 'cnName': '生命体征', 'nodeType': 4, 'fullShortPath': f'JHNFS/{visit}/vs/vs', 'treeId': f'4~JHNFS~{visit}~form~vs'},
                ],
                'treeId': f'6~JHNFS~{visit}~form~vs~VSPERF',
            }

        client = Mock()
        client.search_objects.return_value = {'data': {'itemList': []}}
        client.flatten_items.return_value = [item('V1'), item('V2'), item('V3'), item('V4')]
        client.next_context_key.return_value = 'target-vsperf'

        selector = resolve_field(
            client, snapshot_id=3, version_id=2, project_id=1,
            field_label='是否进行生命体征检查', form_name='生命体征',
            visit_name='V1\nV2\nV3\nV4\n脱落访视', visit_map={},
        )

        self.assertEqual(selector['path'], '*/*/vs/vs/VSPERF')
        self.assertEqual([node['oid'] for node in selector['selector']['list'][:2]], ['*', '*'])

    def test_resolve_field_honors_published_visit_scope_with_finite_dvp_text(self):
        def item(visit: str):
            return {
                'id': f'item-{visit}', 'uid': 'uid-brperf', 'oid': 'BRPERF',
                'cnName': '血常规', 'nodeType': 6,
                'fullShortPath': f'JHNFS/{visit}/lbbr/lbbr/BRPERF',
                'parentPathList': [
                    {'nodeType': 1, 'oid': 'JHNFS', 'cnName': '计划内访视'},
                    {'nodeType': 2, 'oid': visit, 'cnName': visit},
                    {'nodeType': 3, 'oid': 'lbbr', 'cnName': '血常规'},
                    {'nodeType': 4, 'oid': 'lbbr', 'cnName': '血常规'},
                ],
            }

        client = Mock()
        client.search_objects.return_value = {'data': {'itemList': []}}
        client.flatten_items.return_value = [item('V1'), item('V3'), item('EXIT')]
        client.next_context_key.return_value = 'target-brperf'

        selector = resolve_field(
            client, snapshot_id=3, version_id=2, project_id=1,
            field_label='血常规', form_name='血常规',
            visit_name='筛选期V1\n访视期V3\n脱落访视/计划外访视',
            visit_scope=ALL_EVENT_GROUPS, field_oid='BRPERF',
            form_oid='lbbr', group_oid='lbbr', visit_map={},
        )

        self.assertEqual(selector['path'], '*/*/lbbr/lbbr/BRPERF')

    def test_rebuilds_published_relative_condition_path_from_current_selector(self):
        selector = {
            'type': 'SELECTOR', 'contextKey': 'new-context',
            'path': '*/*/lbbr/lbbr/BRPERF', 'structType': 'ITEM',
            'selector': {'properties': 1, 'list': [
                {'nodeType': 1, 'oid': '*', 'cnName': '所有', 'fullShortPath': '*'},
                {'nodeType': 2, 'oid': '*', 'cnName': '所有', 'fullShortPath': '*/*'},
                {'nodeType': 3, 'oid': 'lbbr', 'uid': 'new-form', 'cnName': '血常规', 'fullShortPath': '*/*/lbbr'},
                {'nodeType': 4, 'oid': 'lbbr', 'uid': 'new-group', 'cnName': '血常规', 'fullShortPath': '*/*/lbbr/lbbr'},
                {'nodeType': 6, 'oid': 'BRPERF', 'uid': 'new-field', 'cnName': '血常规', 'fullShortPath': '*/*/lbbr/lbbr/BRPERF'},
            ]},
        }

        relative = apply_relative_selector_template(
            selector, '$EG/$E/$F/$IG/BRPERF',
        )

        self.assertEqual(relative['path'], '$EG/$E/$F/$IG/BRPERF')
        self.assertEqual(relative['contextKey'], 'new-context')
        self.assertEqual(
            [node.get('uid') for node in relative['selector']['list'][2:]],
            ['new-form', 'new-group', 'new-field'],
        )
        self.assertEqual(
            [node['cnName'] for node in relative['selector']['list'][:4]],
            ['当前', '当前', '当前', '当前'],
        )

    def test_resolve_field_uses_published_oid_hint_for_same_named_candidates(self):
        def item(oid: str):
            return {
                'id': oid, 'uid': f'uid-{oid}', 'oid': oid, 'cnName': '其他', 'nodeType': 6,
                'fullShortPath': f'JHNFS/V1/mh4/mh4/{oid}',
                'parentPathList': [
                    {'nodeType': 1, 'oid': 'JHNFS', 'cnName': '计划内访视'},
                    {'nodeType': 2, 'oid': 'V1', 'cnName': '筛选期'},
                    {'nodeType': 3, 'oid': 'mh4', 'cnName': '现病史'},
                    {'nodeType': 4, 'oid': 'mh4', 'cnName': '现病史'},
                ],
            }
        client = Mock()
        client.search_objects.return_value = {'data': {'itemList': []}}
        client.flatten_items.return_value = [item('MH4CODOT'), item('MH4SEVOT'), item('MH4PO3')]
        client.next_context_key.return_value = 'target-other'

        resolved = resolve_field(
            client, snapshot_id=3, version_id=2, field_label='其他', form_name='现病史',
            visit_name='V1', visit_event_id=1, field_oid='MH4SEVOT', form_oid='mh4', group_oid='mh4',
        )

        self.assertEqual(resolved['path'], 'JHNFS/V1/mh4/mh4/MH4SEVOT')

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_push_required_rule_applies_verified_target_oid_hint(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=1, check_id='MH4-4', visit='V1', form_name='现病史',
            query_desc='[损伤原因]填写为<其他>，[其他]缺失，请核对。',
        ))
        resolve_field.return_value = bound_selector('other', '其他')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        hint = {
            'target': {
                'field_oid': 'MH4CODOT', 'form_oid': 'mh4', 'group_oid': 'mh4',
                'path': '*/*/mh4/mh4/MH4CODOT',
            },
            'conditions': [{
                'field_oid': 'MH4COD', 'form_oid': 'mh4', 'group_oid': 'mh4',
                'visit_oid': 'V1', 'path': 'JHNFS/V1/mh4/mh4/MH4COD',
            }],
        }

        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result,
            visit_map={'V1': 1}, rule_hint=hint,
        )

        self.assertEqual(resolve_field.call_args_list[0].kwargs['field_oid'], 'MH4CODOT')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['field_oid'], 'MH4COD')
        self.assertEqual(resolve_field.call_args_list[0].kwargs['visit_scope'], ALL_EVENT_GROUPS)
        self.assertEqual(resolve_field.call_args_list[1].kwargs['visit_scope'], '')
        self.assertEqual(result.status, 'dry_run_ok')

    def test_planned_visit_scope_generates_jhnfs_wildcard_only(self):
        self.assertEqual(visit_scope_mode('V1\nV2\nV3\nV4'), PLANNED_VISITS)

    def test_explicit_cross_visit_rule_is_not_expanded(self):
        checks = [{
            'check_type': 'COMPARISON', 'target_visit': '', 'comparison_right_visit': 'V2 随访',
            'dvp_row': {'check_id': 'DATE-1', 'visit': 'V0 基线、V1 手术日', 'form_name': '表单'},
        }]

        self.assertEqual(expand_visit_scoped_checks(checks), checks)

    def test_pending_manual_rule_does_not_flow_to_next_step(self):
        executable, pending = split_next_step_checks([
            {'check_type': 'REQUIRED', 'needs_manual': False},
            {'check_type': 'CUSTOM', 'needs_manual': True},
        ])

        self.assertEqual([check['check_type'] for check in executable], ['REQUIRED'])
        self.assertEqual([check['check_type'] for check in pending], ['CUSTOM'])

    @patch('services.dvp_parser.classify_rows_with_llm_batched')
    def test_classify_defaults_to_local_templates_without_waiting_for_llm(self, classify_with_llm):
        result = classify_dvp_rows([
            DvpRow(seq=1, check_id='CUSTOM', visit='V1', form_name='表单', query_desc='复杂跨表规则'),
        ])

        classify_with_llm.assert_not_called()
        self.assertEqual(result['classification_source'], 'local')
        self.assertEqual(result['parsed_checks'][0]['check_type'], 'CUSTOM')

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

    def test_compile_rebinds_verified_arithmetic_tokens_without_executing_them(self):
        target = source_selector('bmi', 'BMI')
        height = source_selector('height', '身高')
        weight = source_selector('weight', '体重')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'iff': False, 'triggerQuery': True,
            'resultExp': [
                weight, {'type': 'SYMBOL', 'subType': 'DIVISION', 'code': '/'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
                height, {'type': 'SYMBOL', 'subType': 'DIVISION', 'code': '/'},
                {'type': 'INPUT', 'content': '100'},
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
                {'type': 'SYMBOL', 'subType': 'MULTIPLY', 'code': '*'},
                {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('},
                height, {'type': 'SYMBOL', 'subType': 'DIVISION', 'code': '/'},
                {'type': 'INPUT', 'content': '100'},
                {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            ],
        }, query_text='BMI 由身高和体重计算。')
        bindings = {
            binding_key(ast['target']): bound_selector('bmi', 'BMI'),
            binding_key(build_rule_ast({'targetObj': height})['target']): bound_selector('height', '身高'),
            binding_key(build_rule_ast({'targetObj': weight})['target']): bound_selector('weight', '体重'),
        }
        detail = compile_rebindable_logic_check(ast, bindings)
        self.assertIn('DIVISION', [item.get('subType') for item in detail['resultExp']])
        self.assertIn('MULTIPLY', [item.get('subType') for item in detail['resultExp']])
        self.assertNotIn('source-', str(detail))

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
    def test_current_project_bindings_use_verified_field_oid_to_disambiguate_same_name_fields(self, resolve_field):
        selector = source_selector('source-rate', '成功率')
        selector['selector']['list'][-1]['oid'] = 'MCSUR2'
        ast = build_rule_ast({'scene': 'LOGIC_CHECK', 'targetObj': selector, 'resultExp': [selector]})
        resolve_field.return_value = bound_selector('rate-2', '成功率')
        build_current_project_bindings(
            object(), ast, project_id=9, version_id=8, snapshot_id=7, visit_map={'来源访视': 1},
        )
        self.assertEqual(resolve_field.call_args.kwargs['field_label'], '成功率')
        self.assertEqual(resolve_field.call_args.kwargs['field_oid'], 'MCSUR2')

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

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_missing_pair_condition_compiles_to_two_is_na_expressions(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=960, check_id='CM-960', visit='V1', form_name='合并用药记录表',
            query_desc='[是否持续]未填写，[结束日期]缺失，请核对。',
        ))

        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertEqual(parsed.condition_clauses[0]['operator'], 'IS_NA')
        self.assertFalse(parsed.needs_manual)
        self.assertEqual(generate_single_rule(asdict(parsed))['condition_expression'], 'isNA(是否持续)')

        resolve_field.side_effect = [
            bound_selector('target', '结束日期'), bound_selector('continued', '是否持续'),
        ]
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True,
            result=result, visit_map={'V1': 1},
        )

        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(
            [node['subType'] for node in detail['conditionExp'] if node.get('type') == 'FUNCTION'],
            ['IS_NA'],
        )
        self.assertEqual(detail['resultExp'][0]['subType'], 'IS_NA')

    @patch('services.rdmp_rule_pusher.compile_supported_rule')
    @patch('services.rdmp_rule_pusher.build_current_project_bindings')
    def test_verified_rebind_recompiles_cached_ast_before_grammar_check(self, bindings, compile_rule):
        source = source_selector('score', '总分')
        part = source_selector('item', '评分项')
        ast = build_rule_ast({
            'scene': 'LOGIC_CHECK', 'targetObj': source, 'triggerQuery': True,
            'resultExp': [part, {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}, source],
        }, query_text='[总分]与计算结果不一致，请核对。')
        parsed = ParsedCheck(
            check_type='VERIFIED_REBIND', check_type_label='已验证规则重绑定', target_field='总分',
            verified_rule_ast=ast, needs_manual=False,
            dvp_row={'seq': 1, 'check_id': 'SCORE-01', 'visit': 'V1', 'form_name': '量表',
                     'query_desc': '[总分]与计算结果不一致，请核对。'},
        )
        bindings.return_value = {'source-score': bound_selector('score', '总分')}
        compile_rule.return_value = {
            'scene': 'LOGIC_CHECK', 'targetObj': bound_selector('score', '总分'),
            'resultExp': [], 'queryExp': [],
        }
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()

        push_one_rule(
            client, asdict(parsed), {'rule_oid': 'SCORE-01', 'rule_name': '评分',
                                     'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True,
            result=result, visit_map={'V1': 1},
        )

        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(result.grammar_valid, True)
        self.assertEqual(bindings.call_args.kwargs['snapshot_id'], 3)
        self.assertEqual(client.grammar_check.call_args.args[0]['queryExp'][0]['content'], parsed.dvp_row['query_desc'])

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
    def test_xinzhida_verified_ae_activation_alias_uses_published_field_and_value(self, resolve_field, resolve_form):
        parsed = ParsedCheck(
            check_type='DYNAMIC_ACTIVATION', check_type_label='动态激活规则',
            target_field='不良事件（adverse event, AE）记录表',
            condition_field='有无不良事件发生', condition_value='是',
            condition_clauses=[{'operator': 'EQUAL', 'field': '有无不良事件发生', 'value': '是'}],
            activation_target_type='FORM', activation_targets=['不良事件（adverse event, AE）记录表'],
            activation_target_forms=['不良事件（adverse event, AE）记录表'],
            activation_target_visits=['量表'],
            dvp_row={
                'visit': '量表',
                'form_name': '不良事件（adverse event, AE）记录表问题页',
                'query_desc': '[有无不良事件发生]填写为<是>，触发不良事件表。',
            },
        )
        resolve_field.return_value = bound_selector('aeyn', '试验期间是否出现不良事件')
        resolve_form.return_value = bound_selector('ae', '不良事件（adverse event, AE）记录表')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1701, version_id=2, snapshot_id=3, dry_run=True,
            result=result, visit_map={'量表': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_field.call_args.kwargs['field_label'], '试验期间是否出现不良事件')
        rendered = str(client.grammar_check.call_args.args[0]['conditionExp'])
        self.assertIn('是（请填写下表）', rendered)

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

    def test_parses_bracketed_numeric_range_when_placeholder_and_range_both_have_units(self):
        parsed = _fallback_classify(DvpRow(
            seq=57, check_id='RANGE-UNIT-PARSE', visit='V1', form_name='人口学资料',
            query_desc='[身高]填写为<XXX>（cm），不在[140-200]（cm）范围内，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.target_field, '身高')
        self.assertEqual(parsed.comparison_operator, 'NUMBER_OUTSIDE_RANGE')
        self.assertEqual((parsed.comparison_value, parsed.comparison_upper_value), ('140', '200'))

    def test_parses_percentage_range_and_date_comparison_with_dvp_punctuation(self):
        range_rule = _fallback_classify(DvpRow(
            seq=57, check_id='PERCENT-RANGE', visit='V1', form_name='造影结果',
            query_desc='[狭窄程度]不在（70%-99%）范围内，请核对。',
        ))
        self.assertEqual(range_rule.comparison_operator, 'NUMBER_OUTSIDE_RANGE')
        self.assertEqual((range_rule.comparison_value, range_rule.comparison_upper_value), ('70', '99'))

        date_rule = _fallback_classify(DvpRow(
            seq=58, check_id='DATE-PUNCTUATION', visit='V1', form_name='量表',
            query_desc='[评分日期]，早于本访视[访视日期]，请核对。',
        ))
        self.assertEqual(date_rule.comparison_operator, 'DATE_BEFORE_FIELD')
        self.assertEqual((date_rule.target_field, date_rule.comparison_right_field), ('评分日期', '访视日期'))

    def test_parses_dvp_not_equal_aliases_and_date_without_placeholder_value(self):
        direct = _fallback_classify(DvpRow(
            seq=58, check_id='NOT-EQUAL-ALIAS', visit='V1', form_name='手术基本信息',
            query_desc='[靶病变数量]填写不为<1>，请核对。',
        ))
        self.assertEqual((direct.comparison_operator, direct.comparison_value), ('FIELD_NOT_EQUAL_VALUE', '1'))

        should_not = _fallback_classify(DvpRow(
            seq=59, check_id='SHOULD-NOT-EQUAL', visit='V1', form_name='妊娠试验',
            query_desc='[如果否，请说明]不应填写为<未查(ND)>，请核对。',
        ))
        self.assertEqual(should_not.comparison_operator, 'FIELD_NOT_EQUAL_VALUE')

        date_rule = _fallback_classify(DvpRow(
            seq=60, check_id='DATE-EMPTY-PLACEHOLDER', visit='V1', form_name='严重不良事件',
            query_desc='[是，请填写日期]填写为，早于[发生日期]，请核对。',
        ))
        self.assertEqual(date_rule.comparison_operator, 'DATE_BEFORE_FIELD')

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_explicit_field_mismatch(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=61, check_id='FIELD-MISMATCH', visit='V1', form_name='器械缺陷',
            query_desc='[发生日期]，与[穿刺开始日期]不一致，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'FIELD_NOT_EQUAL')
        resolve_field.side_effect = [bound_selector('event-date', '发生日期'), bound_selector('puncture-date', '穿刺开始日期')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('NOT_EQUAL', [item.get('subType') for item in client.grammar_check.call_args.args[0]['resultExp']])

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_bracketed_cross_form_value_combination_by_explicit_paths(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=59, check_id='CROSS-FORM-COMBO', visit='V2', form_name='当前表单',
            query_desc=(
                '[V1筛选期][妊娠检查][检查结果]填写为<阳性>，'
                '[V1筛选期][入选标准][入选标准10]填写为<否>，请核对。'
            ),
        ))
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual((parsed.target_field, parsed.target_visit, parsed.target_form), ('入选标准10', 'V1筛选期', '入选标准'))
        self.assertEqual(parsed.condition_clauses[0]['field'], '检查结果')
        self.assertEqual(parsed.condition_clauses[0]['form'], '妊娠检查')

        resolve_field.side_effect = [
            bound_selector('criterion', '入选标准10'), bound_selector('pregnancy', '检查结果'),
        ]
        resolve_code.side_effect = lambda _client, **kwargs: (kwargs['display_value'], '')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result,
            visit_map={'V1筛选期': 11, 'V2': 12},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_field.call_args_list[0].kwargs['form_name'], '入选标准')
        self.assertEqual(resolve_field.call_args_list[0].kwargs['visit_name'], 'V1筛选期')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['form_name'], '妊娠检查')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['visit_name'], 'V1筛选期')

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_enum_condition_with_target_not_equal(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=60, check_id='ENUM-NOT-EQUAL', visit='V1', form_name='手术记录',
            query_desc='[组别]填写为<试验组>，[手术方式]填写不为<导航手术>，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_NOT_EQUAL')
        self.assertEqual(parsed.condition_clauses[0]['operator'], 'EQUAL')
        resolve_field.side_effect = [bound_selector('operation', '手术方式'), bound_selector('group', '组别')]
        resolve_code.side_effect = lambda _client, **kwargs: (kwargs['display_value'], '')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        detail = client.grammar_check.call_args.args[0]
        self.assertIn('NOT_EQUAL', [item.get('subType') for item in detail['resultExp']])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_parses_and_pushes_symbolic_two_field_comparison(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=58, check_id='BP-COMPARE', visit='V1', form_name='生命体征',
            query_desc='[舒张压]≥[收缩压]，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertEqual(parsed.target_field, '舒张压')
        self.assertEqual(parsed.comparison_operator, 'FIELD_GREATER_THAN_OR_EQUAL')
        self.assertEqual(parsed.comparison_right_field, '收缩压')
        resolve_field.side_effect = [bound_selector('dia', '舒张压'), bound_selector('sys', '收缩压')]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('GREATER_THAN_OR_EQUAL', [item.get('subType') for item in detail['resultExp']])

    @patch('services.rdmp_rule_pusher.resolve_codelist_value_with_grammar')
    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_pushes_vital_business_item_through_verified_repeat_structure(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=62, check_id='VITAL-TEMP', visit='V1', form_name='生命体征',
            query_desc='[体温]大于<42>，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'NUMBER_GT')
        resolve_field.side_effect = [
            repeated_bound_selector('result', '检查结果', 'vs'),
            repeated_bound_selector('test', '检查项目', 'vs'),
        ]
        resolve_code.side_effect = lambda _client, **kwargs: (kwargs['display_value'], '')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()

        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1718, version_id=2, snapshot_id=3, dry_run=True, result=result,
            visit_map={'V1': 1},
        )

        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(resolve_field.call_args_list[0].kwargs['field_label'], '检查结果')
        self.assertEqual(resolve_field.call_args_list[1].kwargs['field_label'], '检查项目')
        detail = client.grammar_check.call_args.args[0]
        self.assertIn('检查项目', str(detail['conditionExp']))
        self.assertIn("'体温'", str(detail['conditionExp']))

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
    def test_pushes_or_joined_value_combination(self, resolve_field, resolve_code):
        parsed = _fallback_classify(DvpRow(
            seq=59, check_id='OR-COMBO-PUSH', visit='V1', form_name='入排标准',
            query_desc='[脊柱肿瘤]填写为<有>，或[脊柱结核]填写为<有>，[排除标准2]填写为<否>，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual([x['join_with_previous'] for x in parsed.condition_clauses], ['AND', 'OR'])
        resolve_field.side_effect = [
            bound_selector('exclude', '排除标准2'), bound_selector('tumor', '脊柱肿瘤'), bound_selector('tb', '脊柱结核'),
        ]
        resolve_code.side_effect = lambda _client, **kwargs: (kwargs['display_value'], '')
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
            project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertIn('OR', [item.get('subType') for item in detail['conditionExp']])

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

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_builds_lab_normality_function_for_direct_clinical_significance_values(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=56, check_id='LAB-DIRECT-SIGNIFICANCE', visit='V1', form_name='血常规',
            query_desc=(
                '[结果]填写为<XXX>，在正常值范围内，'
                '[临床意义判定]填写为<异常无临床意义>或<异常有临床意义>，请核对。'
            ),
        ))
        self.assertEqual(parsed.check_type, 'LAB')
        self.assertFalse(parsed.lab_use_not_lb)
        self.assertEqual(parsed.lab_condition_operator, 'EQUAL')
        self.assertEqual(parsed.condition_value, '异常无临床意义||异常有临床意义')

        draft = generate_single_rule(asdict(parsed))
        self.assertIn('lbIsNormal', draft['result_expression'])
        self.assertIn("临床意义判定 == '异常无临床意义'", draft['condition_expression'])

        resolve_field.side_effect = [
            bound_selector('result', '结果'), bound_selector('range', '正常值范围'),
            bound_selector('significance', '临床意义判定'),
        ]
        client = Mock(); client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), draft, project_id=1, version_id=2, snapshot_id=3,
            dry_run=True, result=result, visit_map={'V1': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        detail = client.grammar_check.call_args.args[0]
        self.assertIn('LB_IS_NORMAL', [item.get('subType') for item in detail['resultExp']])
        self.assertIn('OR', [item.get('subType') for item in detail['conditionExp']])
        self.assertNotIn('NOT_EQUAL', [item.get('subType') for item in detail['conditionExp']])

    def test_builds_not_lb_is_normal_for_abnormal_result_with_normal_significance(self):
        parsed = _fallback_classify(DvpRow(
            seq=57, check_id='LAB-ABNORMAL-SIGNIFICANCE', visit='V1', form_name='血常规',
            query_desc='[结果]填写为<XXX>，不在正常值范围内，[临床意义判定]填写为<正常>，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'LAB')
        self.assertTrue(parsed.lab_use_not_lb)
        self.assertEqual(parsed.lab_condition_operator, 'EQUAL')
        self.assertIn('notLbIsNormal', generate_single_rule(asdict(parsed))['result_expression'])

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

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_builds_bmi_derived_calculation_from_explicit_dvp_formula(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=13, check_id='BMI', visit='筛选期', form_name='人口学资料', field_label='BMI',
            check_content='[BMI]=[体重]÷（[身高]/100*[身高]/100）。', query_desc='/',
        ))
        self.assertEqual(parsed.check_type, 'DERIVED_CALCULATE')
        self.assertEqual(parsed.derived_input_fields, ['身高', '体重'])
        draft = generate_single_rule(asdict(parsed), form_seq=0)
        self.assertEqual(draft['scene'], 'DERIVED_CALCULATE')
        self.assertFalse(draft['needs_manual'])

        resolve_field.side_effect = [
            bound_selector('bmi', 'BMI'), bound_selector('height', '身高'), bound_selector('weight', '体重'),
        ]
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), draft, project_id=1, version_id=2, snapshot_id=3,
            dry_run=True, result=result, visit_map={'筛选期': 1},
        )
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(result.status, 'dry_run_ok')
        self.assertEqual(detail['scene'], 'DERIVED_CALCULATE')
        self.assertEqual([item['subType'] for item in detail['conditionExp'] if item.get('type') == 'FUNCTION'], ['BMI'])

    @patch('services.rdmp_rule_pusher.resolve_field')
    def test_builds_explicit_arithmetic_derived_calculation(self, resolve_field):
        parsed = _fallback_classify(DvpRow(
            seq=14, check_id='SCORE', visit='筛选期', form_name='量表评估', field_label='总评分',
            check_content='[总评分] = ([疼痛评分]+[活动评分])*2-[扣减分]。', query_desc='/',
        ))
        self.assertEqual(parsed.check_type, 'DERIVED_CALCULATE')
        self.assertEqual(parsed.derived_function, 'ARITHMETIC')
        self.assertEqual(parsed.derived_input_fields, ['疼痛评分', '活动评分', '扣减分'])
        draft = generate_single_rule(asdict(parsed), form_seq=0)
        self.assertEqual(draft['result_expression'], '([疼痛评分]+[活动评分])*2-[扣减分]')
        self.assertFalse(draft['needs_manual'])

        resolve_field.side_effect = [
            bound_selector('total', '总评分'), bound_selector('pain', '疼痛评分'),
            bound_selector('activity', '活动评分'), bound_selector('deduct', '扣减分'),
        ]
        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        push_one_rule(
            client, asdict(parsed), draft, project_id=1, version_id=2, snapshot_id=3,
            dry_run=True, result=result, visit_map={'筛选期': 1},
        )
        self.assertEqual(result.status, 'dry_run_ok')
        detail = client.grammar_check.call_args.args[0]
        self.assertEqual(detail['scene'], 'DERIVED_CALCULATE')
        self.assertEqual(
            [item['subType'] for item in detail['conditionExp'] if item.get('type') == 'SYMBOL'],
            ['PLUS', 'MULTIPLY', 'MINUS'],
        )

    def test_does_not_guess_natural_language_derived_calculation(self):
        parsed = _fallback_classify(DvpRow(
            seq=15, check_id='SCORE-MANUAL', visit='筛选期', form_name='量表评估', field_label='总评分',
            check_content='总评分为疼痛评分和活动评分的加总。', query_desc='请核对。',
        ))
        self.assertNotEqual(parsed.check_type, 'DERIVED_CALCULATE')

    def test_does_not_build_self_referential_derived_calculation(self):
        parsed = _fallback_classify(DvpRow(
            seq=16, check_id='SCORE-LOOP', visit='筛选期', form_name='量表评估', field_label='总评分',
            check_content='[总评分]=[总评分]+[附加分]。', query_desc='请核对。',
        ))
        self.assertNotEqual(parsed.check_type, 'DERIVED_CALCULATE')

    def test_source_dynamic_sheet_rule_is_not_misclassified_as_comparison(self):
        parsed = _fallback_classify(DvpRow(
            seq=1, check_id='DYN-001', visit='V1', form_name='入组情况', field_label='是否入组',
            query_desc='是否入组=是，触发随访表。', source_kind='DYNAMIC_RULE',
            activation_target_visit='V2\nV3', activation_target_form='随访表', activation_target_field='NA',
        ))
        self.assertEqual((parsed.check_type, parsed.activation_target_type), ('DYNAMIC_ACTIVATION', 'FORM'))
        self.assertEqual(parsed.activation_targets, ['随访表', '随访表'])
        self.assertEqual(parsed.activation_target_visits, ['V2', 'V3'])
        self.assertEqual(generate_single_rule(asdict(parsed))['scene'], 'DYNAMIC_ACTIVATION')

    def test_source_dynamic_sheet_event_rule_stays_manual(self):
        parsed = _fallback_classify(DvpRow(
            seq=2, check_id='DYN-002', visit='新增试验参与者', form_name='试验参与者信息',
            field_label='试验参与者信息', query_desc='新增试验参与者的信息提交后，触发所有表单。',
            source_kind='DYNAMIC_RULE', activation_target_visit='V1',
            activation_target_form='除[入组结果]外所有表单', activation_target_field='NA',
        ))
        self.assertTrue(parsed.needs_manual)
        self.assertEqual(parsed.check_type, 'CUSTOM')
        self.assertIn('提交事件', parsed.manual_reason)

    def test_source_dynamic_not_empty_condition_uses_not_na_token_semantics(self):
        parsed = _fallback_classify(DvpRow(
            seq=3, check_id='DYN-003', visit='V1', form_name='量表', field_label='是否进行评测',
            query_desc='[是否进行评测]=<>，触发字段：[总分|评测日期]。', source_kind='DYNAMIC_RULE',
            activation_target_visit='V1', activation_target_form='量表',
            activation_target_field='总分|评测日期',
        ))
        self.assertEqual(parsed.check_type, 'INTABLE_ACTIVATION')
        self.assertEqual(parsed.condition_clauses[0]['operator'], 'NOT_NA')
        self.assertEqual(parsed.activation_targets, ['总分', '评测日期'])
        draft = generate_single_rule(asdict(parsed))
        self.assertIn('是否进行评测不为空', draft['logic_expression'])

    def test_missing_query_description_keeps_manual_draft_instead_of_aborting(self):
        parsed = _fallback_classify(DvpRow(
            seq=4, check_id='DYN-004', visit='V1', form_name='量表', field_label='是否进行评测',
            query_desc='', source_kind='DYNAMIC_RULE', activation_target_form='量表',
            activation_target_field='总分', row_index=50,
        ))
        draft = generate_single_rule(asdict(parsed))
        self.assertTrue(draft['needs_manual'])
        self.assertIn('第 50 行缺少质疑描述', draft['rule_desc'])


if __name__ == '__main__':
    unittest.main()
