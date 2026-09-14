import json
import tempfile
import unittest
from pathlib import Path

from services.rule_ast import build_rule_ast
from services.verified_rule_rebind import apply_verified_rule_rebinds


def _selector(uid: str, oid: str, label: str) -> dict:
    return {
        'type': 'SELECTOR',
        'selector': {'list': [
            {'nodeType': 2, 'uid': 'visit', 'oid': 'V1', 'cnName': 'V1'},
            {'nodeType': 3, 'uid': 'form', 'oid': 'FORM', 'cnName': '量表'},
            {'nodeType': 6, 'uid': uid, 'oid': oid, 'cnName': label},
        ]},
    }


def _ratio_ast() -> dict:
    target = _selector('rate', 'MCSUR', '成功率')
    numerator = _selector('success', 'MCNU2', '成功试次数')
    denominator = _selector('total', 'MCNU', '第一组：总试次数')
    not_na = lambda selector: [
        {'type': 'FUNCTION', 'subType': 'NOT_NA', 'expCode': 'notNA'},
        {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, selector,
        {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
    ]
    content = {
        'scene': 'LOGIC_CHECK', 'targetObj': target, 'triggerQuery': True,
        'conditionExp': [*not_na(target), {'type': 'SYMBOL', 'subType': 'AND', 'code': '&&'}, *not_na(numerator)],
        'resultExp': [
            {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, numerator,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            {'type': 'SYMBOL', 'subType': 'DIVISION', 'code': '/'},
            {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, denominator,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}, target,
        ],
    }
    return build_rule_ast(content, query_text='[成功率]与成功试次数/第一组：总试次数结果不一致，请核对。')


def _sum_ast() -> dict:
    target = _selector('sum', 'SUM', '右侧总分')
    item_a = _selector('a', 'A', '评分项 A')
    item_b = _selector('b', 'B', '评分项 B')
    content = {
        'scene': 'LOGIC_CHECK', 'targetObj': target, 'triggerQuery': True,
        'resultExp': [
            {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, item_a,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            {'type': 'SYMBOL', 'subType': 'PLUS', 'code': '+'},
            {'type': 'FUNCTION', 'subType': 'TO_NUMBER', 'expCode': 'toNumber'},
            {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}, item_b,
            {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'},
            {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}, target,
        ],
    }
    ast = build_rule_ast(content, query_text='[右侧总分]与计算结果不一致，请核对。')
    # 结构重绑定要求来源与当前 DVP 同一表单；测试夹具显式保留该约束。
    ast['target']['form']['name'] = '评分表'
    return ast


class VerifiedRuleRebindTests(unittest.TestCase):
    def test_reuses_only_exact_oid_and_query_match(self):
        target = _selector('total', 'TOTAL', '总分')
        part = _selector('part', 'PART', '评分项')
        content = {
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'triggerQuery': True,
            'resultExp': [part, {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}, target],
        }
        ast = build_rule_ast(content, query_text='[总分]与计算结果不一致，请核对。')
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'SCORE-01', 'desc': '[总分]与计算结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[总分]与计算结果不一致，请核对。', 'ast': ast,
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'check_id': 'SCORE-01', 'query_desc': '[总分]与计算结果不一致，请核对。'},
            }, {
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'check_id': 'SCORE-01', 'query_desc': '[总分]与实际情况不一致，请核对。'},
            }]

            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        self.assertEqual(result[0]['check_type'], 'VERIFIED_REBIND')
        self.assertFalse(result[0]['needs_manual'])
        self.assertEqual(result[0]['target_field'], '总分')
        self.assertEqual(result[0]['verified_source_rule_oid'], 'SCORE-01')
        self.assertEqual(result[1]['check_type'], 'CUSTOM')
        self.assertTrue(result[1]['needs_manual'])

    def test_skips_misaligned_raw_and_parsed_cache_rows(self):
        target = _selector('total', 'TOTAL', '总分')
        content = {
            'scene': 'LOGIC_CHECK', 'targetObj': target, 'triggerQuery': True,
            'resultExp': [target, {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}, target],
        }
        ast = build_rule_ast(content, query_text='[总分]与计算结果不一致，请核对。')
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'SCORE-01', 'desc': '[另一规则]缺失，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[总分]与计算结果不一致，请核对。', 'ast': ast,
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'check_id': 'SCORE-01', 'query_desc': '[总分]与计算结果不一致，请核对。'},
            }]

            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        self.assertEqual(result[0]['check_type'], 'CUSTOM')
        self.assertTrue(result[0]['needs_manual'])

    def test_rebinds_verified_ratio_structure_only_for_adjacent_same_group_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'MC-10', 'desc': '[成功率]与成功试次数/第一组：总试次数结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[成功率]与成功试次数/第一组：总试次数结果不一致，请核对。',
                'ast': _ratio_ast(),
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'forms.json').write_text(json.dumps([{
                'formName': '脑控光标四目标选择测试',
                'struct': {'children': [{'flag': 'IG', 'children': [
                    {'flag': 'I', 'oid': 'MCNU3', 'standardName': '第二组：总试次数', 'orderSort': 7},
                    {'flag': 'I', 'oid': 'MCNU4', 'standardName': '成功试次数', 'orderSort': 8},
                    {'flag': 'I', 'oid': 'MCSUR2', 'standardName': '成功率', 'orderSort': 9},
                ]}]},
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {
                    'form_name': '脑控光标四目标选择测试',
                    'query_desc': '[成功率]与成功试次数/第二组：总试次数结果不一致，请核对。',
                },
            }]
            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        check = result[0]
        self.assertEqual(check['check_type'], 'VERIFIED_REBIND')
        self.assertEqual(check['verified_rebind_mode'], 'STRUCTURAL')
        self.assertEqual(check['verified_source_rule_oid'], 'MC-10')
        self.assertEqual(check['verified_rule_ast']['target']['field']['oid'], 'MCSUR2')
        rendered = json.dumps(check['verified_rule_ast'], ensure_ascii=False)
        self.assertIn('MCNU3', rendered)
        self.assertIn('MCNU4', rendered)
        self.assertIn('MCSUR2', rendered)

    def test_rebinds_verified_sum_only_when_preceding_items_are_contiguous(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'SUM-R', 'desc': '[右侧总分]与计算结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[右侧总分]与计算结果不一致，请核对。', 'ast': _sum_ast(),
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'forms.json').write_text(json.dumps([{
                'formName': '评分表', 'struct': {'children': [{'flag': 'IG', 'children': [
                    {'flag': 'I', 'oid': 'L_A', 'standardName': '评分项 A', 'orderSort': 1, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'L_B', 'standardName': '评分项 B', 'orderSort': 2, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'L_SUM', 'standardName': '左侧总分', 'orderSort': 3, 'type': 'selectSummary'},
                ]}]},
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'form_name': '评分表', 'query_desc': '[左侧总分]与计算结果不一致，请核对。'},
            }]
            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        check = result[0]
        self.assertEqual(check['check_type'], 'VERIFIED_REBIND')
        self.assertEqual(check['verified_rebind_mode'], 'STRUCTURAL')
        self.assertEqual(check['verified_rule_ast']['target']['field']['oid'], 'L_SUM')
        rendered = json.dumps(check['verified_rule_ast'], ensure_ascii=False)
        self.assertIn('L_A', rendered)
        self.assertIn('L_B', rendered)

    def test_synthesizes_verified_sum_for_a_different_confirmed_item_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'SUM-R', 'desc': '[右侧总分]与计算结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[右侧总分]与计算结果不一致，请核对。', 'ast': _sum_ast(),
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'forms.json').write_text(json.dumps([{
                'formName': '评分表', 'struct': {'children': [{'flag': 'IG', 'children': [
                    {'flag': 'I', 'oid': 'L_A', 'standardName': '评分项 A', 'orderSort': 1, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'L_B', 'standardName': '评分项 B', 'orderSort': 2, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'L_C', 'standardName': '评分项 C', 'orderSort': 3, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'L_SUM', 'standardName': '左侧总分', 'orderSort': 4, 'type': 'selectSummary'},
                ]}]},
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'form_name': '评分表', 'query_desc': '[左侧总分]与计算结果不一致，请核对。'},
            }]
            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        ast = result[0]['verified_rule_ast']
        self.assertEqual(result[0]['check_type'], 'VERIFIED_REBIND')
        self.assertEqual(ast['assertion']['functions'], ['TO_NUMBER', 'TO_NUMBER', 'TO_NUMBER'])
        self.assertEqual(ast['condition']['functions'], ['NOT_NA', 'NOT_NA', 'NOT_NA'])
        self.assertIn('L_C', json.dumps(ast, ensure_ascii=False))

    def test_refuses_sum_when_preceding_segment_contains_another_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'SUM-R', 'desc': '[右侧总分]与计算结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[右侧总分]与计算结果不一致，请核对。', 'ast': _sum_ast(),
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'forms.json').write_text(json.dumps([{
                'formName': '评分表', 'struct': {'children': [{'flag': 'IG', 'children': [
                    {'flag': 'I', 'oid': 'A', 'standardName': '评分项 A', 'orderSort': 1, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'PREV_SUM', 'standardName': '上肢总分', 'orderSort': 2, 'type': 'inputSummary'},
                    {'flag': 'I', 'oid': 'B', 'standardName': '评分项 B', 'orderSort': 3, 'type': 'selectSummary'},
                    {'flag': 'I', 'oid': 'SUM', 'standardName': '本期总分', 'orderSort': 4, 'type': 'selectSummary'},
                ]}]},
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'form_name': '评分表', 'query_desc': '[本期总分]与计算结果不一致，请核对。'},
            }]
            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        self.assertEqual(result[0]['check_type'], 'CUSTOM')
        self.assertTrue(result[0]['needs_manual'])

    def test_rebinds_confirmed_upper_lower_total_pair_only_for_two_adjacent_scores(self):
        source = _sum_ast()
        source['query_text'] = '[上肢总分]与计算结果不一致，请核对。'
        source['target']['field']['name'] = '上肢总分'
        with tempfile.TemporaryDirectory() as tmp:
            rdmp = Path(tmp) / 'rdmp'
            rdmp.mkdir()
            (rdmp / 'rule_details.json').write_text(json.dumps([{
                'oid': 'ISN-UPPER', 'desc': '[上肢总分]与计算结果不一致，请核对。',
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'rule_details_parsed.json').write_text(json.dumps([{
                'query_text': '[上肢总分]与计算结果不一致，请核对。', 'ast': source,
            }], ensure_ascii=False), encoding='utf-8')
            (rdmp / 'forms.json').write_text(json.dumps([{
                'formName': '评分表', 'struct': {'children': [{'flag': 'IG', 'children': [
                    {'flag': 'I', 'oid': 'UPPER', 'standardName': '上肢总分', 'orderSort': 1, 'type': 'inputSummary'},
                    {'flag': 'I', 'oid': 'LOWER_R', 'standardName': '右下肢评分', 'orderSort': 2, 'type': 'inputSummary'},
                    {'flag': 'I', 'oid': 'LOWER_L', 'standardName': '左下肢评分', 'orderSort': 3, 'type': 'inputSummary'},
                    {'flag': 'I', 'oid': 'LOWER', 'standardName': '下肢总分', 'orderSort': 4, 'type': 'inputSummary'},
                ]}]},
            }], ensure_ascii=False), encoding='utf-8')
            checks = [{
                'check_type': 'CUSTOM', 'needs_manual': True,
                'dvp_row': {'form_name': '评分表', 'query_desc': '[下肢总分]与计算结果不一致，请核对。'},
            }]
            result = apply_verified_rule_rebinds(checks, {'local_path': tmp})

        self.assertEqual(result[0]['check_type'], 'VERIFIED_REBIND')
        rendered = json.dumps(result[0]['verified_rule_ast'], ensure_ascii=False)
        self.assertIn('LOWER_R', rendered)
        self.assertIn('LOWER_L', rendered)
        self.assertNotIn('UPPER', rendered)
