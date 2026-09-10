import os
import tempfile
import unittest

from openpyxl import Workbook

from services.dvp_parser import read_dvp_rows


class DvpWorkbookReaderTests(unittest.TestCase):
    def test_uses_dvp_sheet_and_header_below_cover_rows(self):
        workbook = Workbook()
        cover = workbook.active
        cover.title = '封面'
        cover['A1'] = '项目封面'
        sheet = workbook.create_sheet('临床数据核查计划')
        sheet.append(['临床数据核查清单'])
        sheet.append(['SN', 'Edit check ID', 'Applicable Visits', 'Domain', 'Label', 'Edit check Description', 'Query Description'])
        sheet.append(['序号', '核查ID', '适用访视', '所属模块', '变量标签', '核查描述', '疑问描述'])
        sheet.append([1, 'EC001', 'V1', 'DM', '签署日期', '不能为空', '[签署日期]缺失，请核对。'])
        handle = tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False)
        handle.close()
        try:
            workbook.save(handle.name)
            rows = read_dvp_rows(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].check_id, 'EC001')
        self.assertEqual(rows[0].query_desc, '[签署日期]缺失，请核对。')
        self.assertEqual(rows[0].row_index, 4)

    def test_accepts_english_only_dvp_headers(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Edit Checks'
        sheet.append(['SN', 'Edit Check ID', 'Applicable Visits', 'Domain', 'Label', 'Edit Check Description', 'Query Description', 'Check Type'])
        sheet.append([1, 'EC-EN-001', 'Baseline', 'DM', 'Consent date', 'Required', '[Consent date] missing, please review.', 'Manual'])
        handle = tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False)
        handle.close()
        try:
            workbook.save(handle.name)
            rows = read_dvp_rows(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].check_id, 'EC-EN-001')
        self.assertEqual(rows[0].form_name, 'DM')
        self.assertEqual(rows[0].query_desc, '[Consent date] missing, please review.')

    def test_reads_source_style_logic_headers_and_preserves_related_fields(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = '逻辑核查'
        sheet.append(['2.逻辑核查'])
        sheet.append(['序号', 'ID', '核查方式', '质疑产生访视/文件夹', '质疑产生表单', '质疑产生数据点', '相关数据点', '核查规则', '质疑文本'])
        sheet.append([1, 'EC-001', '系统核查', 'V1', '知情同意', '签署日期', '[V2][手术][手术日期]', '日期不能早于手术日期-14天', '[签署日期]早于[V2][手术][手术日期]-14天，请核对。'])
        handle = tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False)
        handle.close()
        try:
            workbook.save(handle.name)
            rows = read_dvp_rows(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].check_id, 'EC-001')
        self.assertEqual(rows[0].form_name, '知情同意')
        self.assertEqual(rows[0].related_fields, '[V2][手术][手术日期]')

    def test_reads_dynamic_rule_sheet_as_separate_source_kind(self):
        workbook = Workbook()
        logic = workbook.active
        logic.title = '逻辑核查'
        logic.append(['2.逻辑核查'])
        logic.append(['核查方式', '核查类型', '质疑产生访视/文件夹', '质疑产生表单', '质疑产生数据点', '相关数据点', '核查规则', '质疑文本'])
        logic.append(['系统核查', '字段检查', 'V1', '入组情况', '是否入组', 'NA', '[是否入组]不能缺失。', '[是否入组]缺失，请核对。'])
        dynamic = workbook.create_sheet('动态规则')
        dynamic.append(['3.动态规则'])
        dynamic.append(['动态规则类型', '起始访视/文件夹', '起始表单', '起始数据点', '触发访视', '触发表单', '触发数据点', '动态规则'])
        dynamic.append(['跨访视动态规则', 'V1', '入组情况', '是否入组', 'V2\nV3', '随访表', 'NA', '是否入组=是，触发随访表。'])
        other = workbook.create_sheet('其他规则')
        other.append(['4.其他规则'])
        other.append(['触发动作', '起始表单', '起始数据点', '规则描述', '备注'])
        other.append(['保存后计算', '量表', '总分', '保存量表后重新计算总分', '需确认函数'])
        handle = tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False)
        handle.close()
        try:
            workbook.save(handle.name)
            rows = read_dvp_rows(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(rows), 3)
        source_dynamic = rows[1]
        self.assertEqual(source_dynamic.source_kind, 'DYNAMIC_RULE')
        self.assertEqual(source_dynamic.activation_target_visit, 'V2\nV3')
        self.assertEqual(source_dynamic.activation_target_form, '随访表')
        source_other = rows[2]
        self.assertEqual(source_other.source_kind, 'OTHER_RULE')
        self.assertEqual(source_other.check_method, '保存后计算')
        self.assertEqual(source_other.form_name, '量表')
        self.assertEqual(source_other.query_desc, '保存量表后重新计算总分')

    def test_keeps_missing_query_description_row_for_manual_review(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = '逻辑核查'
        sheet.append(['2.逻辑核查'])
        sheet.append(['核查方式', '核查类型', '质疑产生访视/文件夹', '质疑产生表单', '质疑产生数据点', '相关数据点', '核查规则', '质疑文本'])
        sheet.append(['系统核查', '字段检查', 'V1', '生命体征', '体温', 'NA', '[体温]不能缺失。', ''])
        handle = tempfile.NamedTemporaryFile(suffix='.xlsx', delete=False)
        handle.close()
        try:
            workbook.save(handle.name)
            rows = read_dvp_rows(handle.name)
        finally:
            os.unlink(handle.name)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].query_desc, '')
        self.assertIn('缺少质疑描述', rows[0].parse_errors[0])
