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
