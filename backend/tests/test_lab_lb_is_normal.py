import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.dvp_parser import (
    ParsedCheck,
    _regex_extract_lab_from_desc,
    build_parsed_check_from_classification_item,
    DvpRow,
)
from services.expression_builder import (
    build_lb_is_normal_expression,
    build_not_equal_expression,
    build_not_lb_is_normal_expression,
)
from services.rule_generator import generate_single_rule


def _mock_selector(label: str, data_type: str = '', oid: str = 'FIELD') -> dict:
    return {
        'type': 'SELECTOR',
        'contextKey': f'var_{oid}',
        'structType': 'ITEM',
        'path': f'$EG/$E/$F/$IG[$]/{oid}',
        'selector': {
            'list': [
                {'nodeType': 4, 'oid': 'lab02', 'cnName': '检测项'},
                {'nodeType': 6, 'oid': oid, 'cnName': label, 'type': data_type},
            ],
            'properties': 1,
        },
    }


class TestExpressionBuilder:
    def test_lb_is_normal_structure(self):
        result = _mock_selector('检查结果', 'checkResult', 'SYSLBORRES')
        range_field = _mock_selector('正常值范围', 'normalRange', 'ZCZFW')
        exp = build_lb_is_normal_expression(result, range_field)

        assert exp[0] == {'type': 'FUNCTION', 'subType': 'LB_IS_NORMAL', 'expCode': None}
        assert exp[1]['subType'] == 'LEFT_BRACKET'
        assert exp[2]['type'] == 'SELECTOR'
        assert exp[4]['subType'] == 'COMMA'
        assert exp[5]['type'] == 'SELECTOR'
        assert exp[6]['subType'] == 'RIGHT_BRACKET'

    def test_not_lb_is_normal_structure(self):
        result = _mock_selector('检查结果', 'checkResult', 'SYSLBORRES')
        range_field = _mock_selector('正常值范围', 'normalRange', 'ZCZFW')
        exp = build_not_lb_is_normal_expression(result, range_field)

        assert exp[0]['subType'] == 'NOT_LB_IS_NORMAL'
        assert exp[2]['type'] == 'SELECTOR'
        assert exp[3]['subType'] == 'COMMA'

    def test_not_equal_structure(self):
        cond = _mock_selector('临床评估', 'clinicalJudgment', 'LBCLSIG')
        exp = build_not_equal_expression(cond, "'正常'")
        assert exp[1]['subType'] == 'NOT_EQUAL'
        assert exp[3]['content'] == "'正常'"


class TestLabRegexExtract:
    def test_lb_is_normal_desc(self):
        desc = "临床评估为异常时，检查结果应在正常值范围内，请核对。"
        rx = _regex_extract_lab_from_desc(desc)
        assert rx is not None
        assert rx['check_type'] == 'LAB_NORMAL_CHECK'
        assert rx['lab_function'] == 'lbIsNormal'
        assert rx['lab_result_field'] == '检查结果'
        assert rx['condition_operator'] == '!='

    def test_not_lb_is_normal_desc(self):
        desc = "临床评估为正常，检查结果超出正常值范围，请核对。"
        rx = _regex_extract_lab_from_desc(desc)
        assert rx is not None
        assert rx['lab_function'] == 'notLbIsNormal'


class TestRuleGeneratorLab:
    def _base_check(self, **overrides):
        base = {
            'check_type': 'LAB_NORMAL_CHECK',
            'check_type_label': '实验室正常值核查',
            'target_field': '检查结果',
            'condition_field': '临床评估',
            'condition_value': '正常',
            'condition_operator': '!=',
            'lab_function': 'lbIsNormal',
            'lab_result_field': '检查结果',
            'lab_range_field': '正常值范围',
            'needs_manual': False,
            'manual_reason': '',
            'confidence': 'high',
            'dvp_row': {
                'seq': 1,
                'form_oid': 'LAB',
                'form_name': '实验室检查',
                'query_desc': '临床评估为异常时，检查结果应在正常值范围内，请核对。',
            },
        }
        base.update(overrides)
        return base

    def test_generate_lb_is_normal_rule(self):
        rule = generate_single_rule(self._base_check(), form_seq=1)
        assert rule['check_type'] == 'LAB_NORMAL_CHECK'
        assert rule['result_expression'] == 'lbIsNormal(检查结果, 正常值范围)'
        assert rule['condition_expression'] == "临床评估!='正常'"
        assert '当且仅当' in rule['logic_expression']
        assert rule['needs_manual'] is False

    def test_generate_not_lb_is_normal_rule(self):
        check = self._base_check(
            condition_operator='=',
            lab_function='notLbIsNormal',
            condition_value='正常',
        )
        rule = generate_single_rule(check, form_seq=2)
        assert rule['result_expression'] == 'notLbIsNormal(检查结果, 正常值范围)'
        assert rule['condition_expression'] == "临床评估='正常'"


class TestClassificationItem:
    def test_build_parsed_check_lab(self):
        row = DvpRow(
            seq=1,
            query_desc='临床评估为异常时，检查结果应在正常值范围内，请核对。',
            form_name='实验室检查',
        )
        base = {'dvp_row': {'seq': 1, 'form_name': '实验室检查', 'query_desc': row.query_desc}}
        item = {
            'check_type': 'LAB_NORMAL_CHECK',
            'target_field': '检查结果',
            'condition_field': '临床评估',
            'condition_value': '正常',
            'condition_operator': '!=',
            'lab_function': 'lbIsNormal',
            'lab_result_field': '检查结果',
            'lab_range_field': '正常值范围',
            'needs_manual': False,
        }
        parsed = build_parsed_check_from_classification_item(item, row, base)
        assert parsed.check_type == 'LAB_NORMAL_CHECK'
        assert parsed.lab_function == 'lbIsNormal'
        assert parsed.needs_manual is False
