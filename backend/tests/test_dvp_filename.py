import unittest
from datetime import datetime

from services.dvp_filename import timestamped_dvp_filename, validate_dvp_filename


class DvpFilenameTests(unittest.TestCase):
    def test_preserves_chinese_original_name_and_adds_timestamp_before_extension(self):
        name = timestamped_dvp_filename(
            '春风化雨-数据核查计划 V0.1.xlsx', now=datetime(2026, 9, 11, 16, 4, 12, 123456),
        )
        self.assertEqual(name, '春风化雨-数据核查计划 V0.1_20260911_160412_123.xlsx')

    def test_rejects_path_like_names_without_transliterating_valid_names(self):
        self.assertEqual(validate_dvp_filename('原始 DVP（终稿）.xlsx'), '原始 DVP（终稿）.xlsx')
        with self.assertRaises(ValueError):
            validate_dvp_filename('../DVP.xlsx')
