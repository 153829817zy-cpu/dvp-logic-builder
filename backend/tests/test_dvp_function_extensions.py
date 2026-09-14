import unittest
from dataclasses import asdict
from unittest.mock import Mock, patch

from services.dvp_parser import DvpRow, _fallback_classify
from services.expression_builder import build_arithmetic_expression, build_not_na_expression
from services.rdmp_rule_pusher import PushResult, push_one_rule
from services.rule_generator import generate_single_rule


def selector(label: str) -> dict:
    return {
        'type': 'SELECTOR',
        'path': f'JHNFS/V1/F/F/{label}',
        'contextKey': f'ctx-{label}',
        'selector': {'properties': 1, 'list': [
            {'nodeType': 2, 'oid': 'V1', 'uid': 'visit-1', 'cnName': 'V1'},
            {'nodeType': 3, 'oid': 'F', 'uid': 'form-1', 'cnName': '表单'},
            {'nodeType': 4, 'oid': 'F', 'uid': 'group-1', 'cnName': '字段组'},
            {'nodeType': 6, 'oid': label, 'uid': f'field-{label}', 'cnName': label},
        ]},
    }


class DvpFunctionExtensionTests(unittest.TestCase):
    def test_not_time_serial_is_parsed_and_sent_with_verified_argument_order(self):
        parsed = _fallback_classify(DvpRow(
            seq=1, check_id='TIME-RANGE', visit='V1', form_name='手术记录',
            query_desc='[拔管时间]晚于[手术结束时间]的小时数不在<1>至<24>范围内，请核对。',
        ))
        self.assertEqual(parsed.comparison_operator, 'TIME_OUTSIDE_RANGE')
        self.assertEqual(parsed.comparison_time_unit, 'hh')
        self.assertEqual((parsed.comparison_value, parsed.comparison_upper_value), ('1', '24'))

        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        with patch('services.rdmp_rule_pusher.resolve_field', side_effect=[selector('拔管时间'), selector('手术结束时间')]):
            push_one_rule(
                client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
                project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
            )

        expression = client.grammar_check.call_args.args[0]['resultExp']
        self.assertEqual(expression[0], {'type': 'FUNCTION', 'subType': 'NOT_TIME_SERIAL', 'expCode': 'notTimeSerial'})
        self.assertEqual(expression[6]['content'], "'hh'")
        self.assertEqual(expression[8]['content'], '1')
        self.assertEqual(expression[10]['content'], '24')
        self.assertEqual(result.status, 'dry_run_ok')

    def test_explicit_site_code_condition_uses_fixed_rdmp_context_variable(self):
        parsed = _fallback_classify(DvpRow(
            seq=2, check_id='SITE-REQUIRED', visit='V1', form_name='随访表',
            query_desc='中心编码为<14>，[随访日期]缺失，请核对。',
        ))
        self.assertEqual(parsed.check_type, 'CONDITIONAL_REQUIRED')
        self.assertEqual(parsed.condition_clauses, [{'operator': 'SITE_CODE_EQUAL', 'value': '14'}])
        draft = generate_single_rule(asdict(parsed))
        self.assertIn("getSiteCode(#var_code)='14'", draft['condition_expression'])

        client = Mock()
        client.grammar_check.return_value = {'data': {'validOrNot': True}}
        result = PushResult()
        with patch('services.rdmp_rule_pusher.resolve_field', return_value=selector('随访日期')) as resolve_field:
            push_one_rule(
                client, asdict(parsed), {'query_desc': parsed.dvp_row['query_desc']},
                project_id=1, version_id=2, snapshot_id=3, dry_run=True, result=result, visit_map={'V1': 1},
            )

        condition = client.grammar_check.call_args.args[0]['conditionExp']
        self.assertEqual(condition[0]['subType'], 'GET_SITE_CODE')
        self.assertEqual(condition[2]['content'], '#var_code')
        self.assertEqual(condition[-1]['content'], "'14'")
        resolve_field.assert_called_once()
        self.assertEqual(result.status, 'dry_run_ok')

    def test_explicit_formula_supports_floor_and_get_score_without_guessing_parameters(self):
        parsed = _fallback_classify(DvpRow(
            seq=3, check_id='SCALE-SCORE', visit='V1', form_name='量表', field_label='总分',
            check_content='[总分] = floor([原始分]) + getScore([评分项], 1)',
        ))
        self.assertEqual(parsed.check_type, 'DERIVED_CALCULATE')
        self.assertEqual(parsed.derived_input_fields, ['原始分', '评分项'])
        draft = generate_single_rule(asdict(parsed))
        self.assertEqual(draft['result_expression'], 'floor([原始分])+getScore([评分项], 1)')

        expression = build_arithmetic_expression(parsed.derived_expression, {
            '原始分': selector('原始分'),
            '评分项': selector('评分项'),
        })
        self.assertEqual([item.get('subType') for item in expression if item.get('type') == 'FUNCTION'], ['FLOOR', 'GET_SCORE'])
        self.assertIn({'type': 'INPUT', 'content': '1'}, expression)

    def test_not_na_remains_a_boolean_guard_not_a_standalone_query_trigger(self):
        expression = build_not_na_expression(selector('开始日期'))
        self.assertEqual(expression[0]['subType'], 'NOT_NA')
        self.assertEqual(expression[0]['expCode'], 'notNA')

    def test_unmatched_rules_explain_the_actual_automation_boundary(self):
        center_rule = _fallback_classify(DvpRow(
            seq=4, check_id='CENTER-UNIT', visit='V1', form_name='血常规',
            query_desc='同一中心相同检查项目单位不一致，请核对。',
        ))
        duplicate_rule = _fallback_classify(DvpRow(
            seq=5, check_id='CM-DUP', visit='V1', form_name='合并用药记录表',
            query_desc='药物名称***与***重复记录，请核对。',
        ))
        total_rule = _fallback_classify(DvpRow(
            seq=6, check_id='SCORE-TOTAL', visit='V1', form_name='量表',
            query_desc='[下肢总分]与计算结果不一致，请核对。',
        ))
        self.assertIn('中心级汇总', center_rule.manual_reason)
        self.assertIn('Log 表', duplicate_rule.manual_reason)
        self.assertIn('评分区段不明确', total_rule.manual_reason)

    def test_explicit_form_group_field_value_conflict_uses_existing_combination_template(self):
        parsed = _fallback_classify(DvpRow(
            seq=7, check_id='SAE-COMPLETE', visit='V1', form_name='严重不良事件',
            query_desc=(
                '[采取何种风险控制措施]填写为<终止医疗器械临床试验>，'
                '[试验完成情况][试验完成情况][是否完成试验]填写为<是>，请核对。'
            ),
        ))
        self.assertEqual(parsed.check_type, 'COMPARISON')
        self.assertFalse(parsed.needs_manual)
        self.assertEqual(parsed.comparison_operator, 'VALUE_COMBINATION_EQUAL')
        self.assertEqual(parsed.target_field, '是否完成试验')
        self.assertEqual(parsed.target_form, '试验完成情况')
        self.assertEqual(parsed.target_group, '试验完成情况')
        self.assertEqual(parsed.condition_clauses, [{
            'operator': 'EQUAL', 'field': '采取何种风险控制措施', 'value': '终止医疗器械临床试验',
            'visit': '', 'form': '', 'group': '', 'join_with_previous': 'AND',
        }])


if __name__ == '__main__':
    unittest.main()
