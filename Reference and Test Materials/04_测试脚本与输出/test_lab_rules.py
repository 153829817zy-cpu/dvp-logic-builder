"""测试实验室核查（LAB）类型分类 + 规则表达式生成"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

import pytest

# ── 测试数据 ──

DESC_133 = (
    '[检查结果]填写在[正常值范围]内，[临床意义]填写不为<正常>，'
    '请核对临床意义判定是否无误，若无误，请回复该受试者正常值范围。'
)

DESC_134 = (
    '[检查结果]填写不在[正常值范围]内，[临床意义]填写不为<异常无临床意义>'
    '或<异常有临床意义>，请核对临床意义判定是否无误，若无误，请回复该受试者正常值范围。'
)


# ── 1. dvp_parser 单元测试 ──

class TestDvpParser:
    """测试 dvp_parser 中的 LAB 相关改动"""

    def test_check_type_labels_map_has_lab(self):
        from services.dvp_parser import CHECK_TYPE_LABELS_MAP
        assert 'LAB' in CHECK_TYPE_LABELS_MAP
        assert CHECK_TYPE_LABELS_MAP['LAB'] == '实验室核查'

    def test_regex_extract_lab_inside_normal(self):
        """Row 133: 在正常值范围内 → lbIsNormal"""
        from services.dvp_parser import _regex_extract_lab_from_desc
        result = _regex_extract_lab_from_desc(DESC_133)
        assert result is not None
        assert result['check_type'] == 'LAB'
        assert result['target_field'] == '检查结果'
        assert result['condition_field'] == '临床意义'
        assert result['condition_value'] == '正常'
        assert result['normal_range_field'] == '正常值范围'
        assert result['use_not_lb'] is False

    def test_regex_extract_lab_outside_normal(self):
        """Row 134: 不在正常值范围内 → notLbIsNormal"""
        from services.dvp_parser import _regex_extract_lab_from_desc
        result = _regex_extract_lab_from_desc(DESC_134)
        assert result is not None
        assert result['check_type'] == 'LAB'
        assert result['target_field'] == '检查结果'
        assert result['condition_field'] == '临床意义'
        assert result['condition_value'] == '异常无临床意义'
        assert result['normal_range_field'] == '正常值范围'
        assert result['use_not_lb'] is True
        assert result['second_clinical_value'] == '异常有临床意义'

    def test_regex_extract_lab_none_for_required(self):
        """非实验室描述不应匹配"""
        from services.dvp_parser import _regex_extract_lab_from_desc
        result = _regex_extract_lab_from_desc('[身高]缺失，请核对。')
        assert result is None

    def test_fallback_classify_detects_lab(self):
        """兜底分类应能识别实验室规则"""
        from services.dvp_parser import _fallback_classify, DvpRow
        row = DvpRow(
            seq=133, form_name='血常规', field_label='临床意义',
            query_desc=DESC_133, row_index=2,
        )
        result = _fallback_classify(row)
        assert result.check_type == 'LAB'
        assert result.check_type_label == '实验室核查'
        assert result.target_field == '检查结果'
        assert result.condition_field == '临床意义'
        assert result.needs_manual is False


# ── 2. rule_generator 单元测试 ──

class TestRuleGenerator:
    """测试 rule_generator 中的 _build_lab_rule"""

    def _make_check(self, target, cond_field, cond_val, query_desc):
        return {
            'check_type': 'LAB',
            'check_type_label': '实验室核查',
            'target_field': target,
            'condition_field': cond_field,
            'condition_value': cond_val,
            'dvp_row': {
                'seq': 1, 'visit': '筛选期', 'form_name': '血常规',
                'form_oid': 'xcg', 'query_desc': query_desc,
                'field_label': '临床意义',
            },
            'confidence': 'high',
            'needs_manual': False,
            'manual_reason': '',
        }

    def test_lab_rule_inside_normal(self):
        """Row 133: lbIsNormal + 单值条件"""
        from services.rule_generator import generate_single_rule
        check = self._make_check('检查结果', '临床意义', '正常', DESC_133)
        rule = generate_single_rule(check, form_seq=1)

        assert rule['check_type'] == 'LAB'
        assert rule['needs_manual'] is False
        assert rule['trigger_mode'] == 'iff'
        assert rule['condition_iff'] is True
        assert rule['result_expression'] == 'lbIsNormal(检查结果, 正常值范围)'
        assert rule['condition_expression'] == "临床意义 != '正常'"
        assert 'lbIsNormal' in rule['logic_expression']
        assert '当且仅当' in rule['logic_expression']

    def test_lab_rule_outside_normal(self):
        """Row 134: notLbIsNormal + 多值条件（或分隔）"""
        from services.rule_generator import generate_single_rule
        check = self._make_check(
            '检查结果', '临床意义',
            '异常无临床意义或异常有临床意义', DESC_134,
        )
        rule = generate_single_rule(check, form_seq=2)

        assert rule['check_type'] == 'LAB'
        assert rule['needs_manual'] is False
        assert rule['trigger_mode'] == 'iff'
        assert rule['condition_iff'] is True
        assert rule['result_expression'] == 'notLbIsNormal(检查结果, 正常值范围)'
        assert "临床意义 != '异常无临床意义'" in rule['condition_expression']
        assert "临床意义 != '异常有临床意义'" in rule['condition_expression']
        assert '&&' in rule['condition_expression']
        assert 'notLbIsNormal' in rule['logic_expression']
        assert '当且仅当' in rule['logic_expression']

    def test_lab_rule_pipe_separated_values(self):
        """|| 分隔的多值也能正确拆分"""
        from services.rule_generator import generate_single_rule
        check = self._make_check(
            '检查结果', '临床评估',
            '异常无临床意义||异常有临床意义', DESC_134,
        )
        rule = generate_single_rule(check, form_seq=2)

        assert '&&' in rule['condition_expression']
        assert "异常无临床意义" in rule['condition_expression']
        assert "异常有临床意义" in rule['condition_expression']

    def test_lab_rule_preserves_backward_compat_required(self):
        """LAB 改动不影响 REQUIRED 类型"""
        from services.rule_generator import generate_single_rule
        check = {
            'check_type': 'REQUIRED',
            'check_type_label': '必填核查',
            'target_field': '签署知情同意书日期',
            'condition_field': '',
            'condition_value': '',
            'dvp_row': {
                'seq': 1, 'visit': '筛选期', 'form_name': '签署知情同意书',
                'form_oid': 'ds', 'query_desc': '[签署知情同意书日期]缺失，请核对。',
            },
            'confidence': 'high', 'needs_manual': False, 'manual_reason': '',
        }
        rule = generate_single_rule(check, form_seq=1)
        assert rule['check_type'] == 'REQUIRED'
        assert rule['needs_manual'] is False
        assert rule['trigger_mode'] == 'then'
        assert 'isNA' in rule['result_expression']

    def test_lab_rule_preserves_backward_compat_conditional(self):
        """LAB 改动不影响 CONDITIONAL_REQUIRED 类型"""
        from services.rule_generator import generate_single_rule
        check = {
            'check_type': 'CONDITIONAL_REQUIRED',
            'check_type_label': '条件必填核查',
            'target_field': '未查原因',
            'condition_field': '是否检查',
            'condition_value': '否',
            'dvp_row': {
                'seq': 1, 'visit': '筛选期', 'form_name': '生命体征',
                'form_oid': 'sm', 'query_desc': '[是否检查]为<否>，[未查原因]缺失。',
            },
            'confidence': 'high', 'needs_manual': False, 'manual_reason': '',
        }
        rule = generate_single_rule(check, form_seq=1)
        assert rule['check_type'] == 'CONDITIONAL_REQUIRED'
        assert rule['needs_manual'] is False
        assert rule['condition_iff'] is False
        assert 'isNA' in rule['result_expression']


# ── 3. expression_builder 单元测试 ──

class TestExpressionBuilder:
    """测试新增的 lab 函数 AST 构建器"""

    def test_build_lb_is_normal(self):
        from services.expression_builder import build_lb_is_normal_expression
        sel1 = {'type': 'SELECTOR', 'path': '/a/b'}
        sel2 = {'type': 'SELECTOR', 'path': '/a/c'}
        ast = build_lb_is_normal_expression(sel1, sel2)

        assert len(ast) == 6
        assert ast[0] == {'type': 'FUNCTION', 'subType': 'LB_IS_NORMAL', 'expCode': 'lbIsNormal'}
        assert ast[1] == {'type': 'SYMBOL', 'subType': 'LEFT_BRACKET', 'code': '('}
        assert ast[2]['path'] == '/a/b'
        assert ast[3] == {'type': 'SYMBOL', 'subType': 'COMMA', 'code': ','}
        assert ast[4]['path'] == '/a/c'
        assert ast[5] == {'type': 'SYMBOL', 'subType': 'RIGHT_BRACKET', 'code': ')'}

    def test_build_not_lb_is_normal(self):
        from services.expression_builder import build_not_lb_is_normal_expression
        sel1 = {'type': 'SELECTOR', 'path': '/a/b'}
        sel2 = {'type': 'SELECTOR', 'path': '/a/c'}
        ast = build_not_lb_is_normal_expression(sel1, sel2)

        assert ast[0] == {
            'type': 'FUNCTION', 'subType': 'NOT_LB_IS_NORMAL',
            'expCode': 'notLbIsNormal',
        }

    def test_build_not_equal(self):
        from services.expression_builder import build_not_equal_expression
        sel = {'type': 'SELECTOR', 'path': '/a/b'}
        ast = build_not_equal_expression(sel, "'正常'")
        assert ast[0]['path'] == '/a/b'
        assert ast[1] == {'type': 'SYMBOL', 'subType': 'NOT_EQUAL', 'code': '!='}
        assert ast[2] == {'type': 'INPUT', 'content': "'正常'"}

    def test_existing_functions_unchanged(self):
        """现有函数签名和行为不变"""
        from services.expression_builder import (
            build_is_na_expression, build_equal_expression,
            build_query_expression, build_logic_check_detail,
            build_create_rule_payload,
        )
        sel = {'type': 'SELECTOR', 'path': '/a/b'}
        # isNA
        ast = build_is_na_expression(sel)
        assert ast[0]['subType'] == 'IS_NA'
        # equal
        ast = build_equal_expression(sel, "'是'")
        assert ast[1]['subType'] == 'EQUAL'
        # query
        ast = build_query_expression('测试质疑')
        assert ast[0]['content'] == '测试质疑'
        # detail — condition_exp 为 []（falsy）时 iff 自动置 None（与现有逻辑一致）
        detail = build_logic_check_detail(
            target_obj=sel, result_exp=[],
            query_exp=[], condition_exp=[],
            iff=True,
        )
        assert detail['iff'] is None  # 空条件时不设置 iff
        assert detail['conditionExp'] is None


# ── 4. form_resolver 单元测试 ──

import json
import tempfile
from pathlib import Path
from unittest.mock import patch


# 测试用的最小 forms.json（模拟 RDMP 项目清单）
MOCK_FORMS = [
    {"id": "1001", "oid": "lbbr", "formName": "血常规"},
    {"id": "1002", "oid": "lbur", "formName": "尿常规"},
    {"id": "1003", "oid": "lbbb", "formName": "血生化"},
    {"id": "1004", "oid": "lbxg", "formName": "凝血功能"},
    {"id": "1005", "oid": "ds", "formName": "签署知情同意书"},
    {"id": "1006", "oid": "sm", "formName": "生命体征"},
    {"id": "1007", "oid": "tz", "formName": "体格检查"},
    {"id": "1008", "oid": "xb", "formName": "心肌损伤标志物"},
]

# 测试用的最小 form_items.json（只含关键字段 OID）
MOCK_FIELDS = [
    # 血常规 — 有完整 LAB 三元组
    {"oid": "SYSLBORRES", "fieldName": "检查结果", "formId": "1001", "formName": "血常规", "applyField": "lbbr"},
    {"oid": "LBCLSIG", "fieldName": "临床评估", "formId": "1001", "formName": "血常规", "applyField": "lbbr"},
    {"oid": "ZCZFW", "fieldName": "正常值范围", "formId": "1001", "formName": "血常规", "applyField": "lbbr"},
    # 尿常规 — 有完整 LAB 三元组
    {"oid": "SYSLBORRES", "fieldName": "检查结果", "formId": "1002", "formName": "尿常规", "applyField": "lbur"},
    {"oid": "LBCLSIG", "fieldName": "临床评估", "formId": "1002", "formName": "尿常规", "applyField": "lbur"},
    {"oid": "ZCZFW", "fieldName": "正常值范围", "formId": "1002", "formName": "尿常规", "applyField": "lbur"},
    # 血生化 — 有完整 LAB 三元组
    {"oid": "SYSLBORRES", "fieldName": "检查结果", "formId": "1003", "formName": "血生化", "applyField": "lbbb"},
    {"oid": "LBCLSIG", "fieldName": "临床评估", "formId": "1003", "formName": "血生化", "applyField": "lbbb"},
    {"oid": "ZCZFW", "fieldName": "正常值范围", "formId": "1003", "formName": "血生化", "applyField": "lbbb"},
    # 签署知情同意书 — 无 LAB 字段
    {"oid": "RFICDAT", "fieldName": "签署日期", "formId": "1005", "formName": "签署知情同意书", "applyField": "ds"},
    # 生命体征 — 无 LAB 字段
    {"oid": "VSORRES", "fieldName": "体温", "formId": "1006", "formName": "生命体征", "applyField": "sm"},
    # 体格检查 — 无 LAB 字段
    {"oid": "PEORRES", "fieldName": "检查结果", "formId": "1007", "formName": "体格检查", "applyField": "tz"},
    # 体格检查 — 额外字段但无 LAB 三元组
    {"oid": "PECLSIG", "fieldName": "临床评估", "formId": "1007", "formName": "体格检查", "applyField": "tz"},
]


def _write_mock_project(tmp_dir: Path) -> dict:
    """在临时目录中创建模拟项目文件，返回 project dict。"""
    rdmp_dir = tmp_dir / "rdmp"
    rdmp_dir.mkdir(parents=True, exist_ok=True)
    with open(rdmp_dir / "forms.json", "w", encoding="utf-8") as f:
        json.dump(MOCK_FORMS, f, ensure_ascii=False)
    with open(rdmp_dir / "form_items.json", "w", encoding="utf-8") as f:
        json.dump(MOCK_FIELDS, f, ensure_ascii=False)
    project = {
        "id": "test_project",
        "name": "测试项目",
        "init_status": "ready",
    }
    return project


class TestFormResolver:
    """测试 form_resolver 服务"""

    def test_extract_bracket_subnames_single(self):
        """括号内单个子名称"""
        from services.form_resolver import extract_bracket_subnames
        result = extract_bracket_subnames("实验室检查（血常规）")
        assert result == ["血常规"]

    def test_extract_bracket_subnames_multiple(self):
        """括号内多个子名称（中文顿号分隔）"""
        from services.form_resolver import extract_bracket_subnames
        result = extract_bracket_subnames("实验室检查（血常规、尿常规、血生化）")
        assert result == ["血常规", "尿常规", "血生化"]

    def test_extract_bracket_subnames_comma(self):
        """括号内逗号分隔"""
        from services.form_resolver import extract_bracket_subnames
        result = extract_bracket_subnames("检查（A, B, C）")
        assert result == ["A", "B", "C"]

    def test_extract_bracket_subnames_no_bracket(self):
        """无括号返回空列表"""
        from services.form_resolver import extract_bracket_subnames
        result = extract_bracket_subnames("血常规")
        assert result == []

    def test_extract_bracket_subnames_english_bracket(self):
        """英文括号"""
        from services.form_resolver import extract_bracket_subnames
        result = extract_bracket_subnames("Lab Test (Blood, Urine)")
        assert result == ["Blood", "Urine"]

    def test_discover_lab_forms(self):
        """通过字段 OID 三元组自动发现 LAB 表单"""
        from services.form_resolver import _discover_lab_forms
        lab_forms = _discover_lab_forms(MOCK_FIELDS)
        lab_names = {lf["form_name"] for lf in lab_forms}
        assert lab_names == {"血常规", "尿常规", "血生化"}
        # 体格检查有 PECLSIG 但没有完整三元组，不应被识别
        assert "体格检查" not in lab_names

    def test_discover_lab_forms_empty(self):
        """空字段列表返回空"""
        from services.form_resolver import _discover_lab_forms
        assert _discover_lab_forms([]) == []

    def test_build_resolution_context(self):
        """构建表单解析上下文"""
        from services.form_resolver import build_resolution_context

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)

            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            assert ctx is not None
            assert len(ctx.forms) == 8
            assert "血常规" in ctx.name_index
            assert "lbbr" in ctx.oid_index
            assert ctx.name_to_oid["血常规"] == "lbbr"
            assert len(ctx.lab_capable_forms) == 3
            lab_names = {lf["form_name"] for lf in ctx.lab_capable_forms}
            assert lab_names == {"血常规", "尿常规", "血生化"}

    def test_build_resolution_context_null_project(self):
        """无项目返回 None"""
        from services.form_resolver import build_resolution_context
        assert build_resolution_context(None) is None

    def test_resolve_form_oid_exact(self):
        """Level 1: 精确匹配"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            matches = resolve_form_oid("", "血常规", ctx)
            assert len(matches) == 1
            assert matches[0].match_level == "exact"
            assert matches[0].rdmp_form_name == "血常规"
            assert matches[0].rdmp_form_oid == "lbbr"
            assert matches[0].is_lab_capable is True

    def test_resolve_form_oid_exact_non_lab(self):
        """精确匹配非 LAB 表单"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            matches = resolve_form_oid("", "签署知情同意书", ctx)
            assert len(matches) == 1
            assert matches[0].match_level == "exact"
            assert matches[0].rdmp_form_oid == "ds"
            assert matches[0].is_lab_capable is False

    def test_resolve_form_oid_bracket_split(self):
        """Level 2: 括号拆分子名称匹配"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            matches = resolve_form_oid("", "实验室检查（血常规、尿常规、血生化、凝血功能、心肌损伤标志物）", ctx)
            # 5 个子名称全部在 name_index 中精确匹配
            assert len(matches) == 5
            levels = {m.match_level for m in matches}
            assert levels == {"bracket_split"}
            names = {m.rdmp_form_name for m in matches}
            assert names == {"血常规", "尿常规", "血生化", "凝血功能", "心肌损伤标志物"}

    def test_resolve_form_oid_lab_structural(self):
        """Level 3: LAB 结构自动发现（check_type=LAB 时触发）"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            # 使用一个不在 name_index 中的 LAB 表单名
            matches = resolve_form_oid("LAB", "实验室检查", ctx)
            assert len(matches) == 3  # 三个 lab-capable 表单
            levels = {m.match_level for m in matches}
            assert levels == {"lab_structural"}
            assert all(m.is_lab_capable for m in matches)
            names = {m.rdmp_form_name for m in matches}
            assert names == {"血常规", "尿常规", "血生化"}

    def test_resolve_form_oid_lab_structural_non_lab_type(self):
        """非 LAB check_type 不触发结构发现"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            # REQUIRED 类型 + 不存在的表单名 → 不应触发 lab_structural
            matches = resolve_form_oid("REQUIRED", "实验室检查", ctx)
            # "实验室检查" 不在 name_index 中，没有括号子名，也不是 LAB 类型
            # 进入 level 4 substring: "实验室检查" 可能包含/被包含 某些表单名
            # 检查：没有表单名包含"实验室检查"或被其包含，所以应该返回空
            assert matches == []

    def test_resolve_form_oid_substring(self):
        """Level 4: 子串包含匹配（非 LAB 兜底）"""
        from services.form_resolver import build_resolution_context, resolve_form_oid

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                ctx = build_resolution_context(project)

            # "知情同意" 是 "签署知情同意书" 的子串
            matches = resolve_form_oid("", "知情同意", ctx)
            assert len(matches) >= 1
            assert matches[0].match_level == "substring"
            assert "签署知情同意书" in matches[0].rdmp_form_name

    def test_resolve_batch_expansion(self):
        """resolve_batch 将一个 check 展开为多条（lab_structural 匹配到多个表单）"""
        from services.form_resolver import resolve_batch

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                result = resolve_batch([
                    {
                        "check_type": "LAB",
                        "dvp_row": {"form_name": "实验室检查（血常规、尿常规、血生化、凝血功能、心肌损伤标志物）"},
                    },
                ], project)

        expanded = result["expanded_checks"]
        # 5 个 bracket_split 匹配（血常规、尿常规、血生化、凝血功能、心肌损伤标志物）
        assert len(expanded) == 5
        oids = {c["dvp_row"]["form_oid"] for c in expanded}
        assert oids == {"lbbr", "lbur", "lbbb", "lbxg", "xb"}

        fm = result["form_mapping"]
        assert fm["lab_structural_count"] == 0  # 这次用的是 bracket_split，不是 lab_structural
        assert len(fm["matched_forms"]) == 5
        assert len(fm["all_lab_capable_forms"]) == 3

    def test_resolve_batch_lab_structural(self):
        """resolve_batch 对未知 LAB 表单触发结构发现"""
        from services.form_resolver import resolve_batch

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                result = resolve_batch([
                    {
                        "check_type": "LAB",
                        "dvp_row": {"form_name": "未知实验室检查"},
                    },
                ], project)

        expanded = result["expanded_checks"]
        assert len(expanded) == 3
        fm = result["form_mapping"]
        assert fm["lab_structural_count"] == 3
        oids = {c["dvp_row"]["form_oid"] for c in expanded}
        assert oids == {"lbbr", "lbur", "lbbb"}

    def test_resolve_batch_missing_form_raises(self):
        """完全无法匹配的表单抛出 ValueError"""
        from services.form_resolver import resolve_batch

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                with pytest.raises(ValueError, match="未找到以下 DVP 表单"):
                    resolve_batch([
                        {
                            "check_type": "REQUIRED",
                            "dvp_row": {"form_name": "完全不存在的表单名称XYZ"},
                        },
                    ], project)

    def test_resolve_batch_skip_existing_check_id(self):
        """已有 check_id 的记录跳过匹配"""
        from services.form_resolver import resolve_batch

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                result = resolve_batch([
                    {
                        "check_type": "REQUIRED",
                        "dvp_row": {"check_id": "existing_rule_001", "form_name": "血常规"},
                    },
                ], project)

        assert len(result["expanded_checks"]) == 1
        # 有 check_id 的记录跳过匹配，但 form_mapping 仍包含统计信息
        assert result["form_mapping"]["matched_forms"] == []

    def test_resolve_batch_empty_form_name(self):
        """空 form_name 跳过"""
        from services.form_resolver import resolve_batch

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            project = _write_mock_project(tmp_dir)
            with patch("services.project_store.resolve_project_path",
                       return_value=str(tmp_dir)):
                result = resolve_batch([
                    {"check_type": "REQUIRED", "dvp_row": {"form_name": ""}},
                    {"check_type": "REQUIRED", "dvp_row": {}},
                ], project)

        assert len(result["expanded_checks"]) == 2
        # 空 form_name 跳过匹配，form_mapping 有结构但无匹配
        assert result["form_mapping"]["matched_forms"] == []

    def test_resolve_batch_null_project(self):
        """无项目 + 无 check → 返回空"""
        from services.form_resolver import resolve_batch
        result = resolve_batch([], None)
        assert result["expanded_checks"] == []
        assert result["form_mapping"] == {}

    def test_as_list_variants(self):
        """_as_list 兼容多种 JSON 响应格式"""
        from services.form_resolver import _as_list
        assert _as_list([1, 2]) == [1, 2]
        assert _as_list({"results": [1, 2]}) == [1, 2]
        assert _as_list({"data": {"results": [1, 2]}}) == [1, 2]
        assert _as_list({"data": {"list": [3]}}) == [3]
        assert _as_list({"data": [4]}) == [4]
        assert _as_list({}) == []

    def test_pick_utility(self):
        """_pick 取第一个非空值"""
        from services.form_resolver import _pick
        assert _pick({"a": "x"}, "a") == "x"
        assert _pick({"a": "", "b": "y"}, "a", "b") == "y"
        assert _pick({}, "x") == ""


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
