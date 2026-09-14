import unittest

from services.project_semantic_mapping import map_field_reference


class ProjectSemanticMappingTests(unittest.TestCase):

    def test_xinzhida_ae_problem_page_alias_is_limited_to_verified_condition(self):
        mapping = map_field_reference(
            project_id=1701,
            form_name='不良事件（adverse event, AE）记录表问题页',
            field_label='有无不良事件发生',
        )
        self.assertEqual(mapping.field_label, '试验期间是否出现不良事件')
        self.assertEqual(mapping.value_override, '是（请填写下表）')
        untouched = map_field_reference(
            project_id=1701,
            form_name='不良事件（adverse event, AE）记录表问题页',
            field_label='有无严重不良事件发生',
        )
        self.assertEqual(untouched.field_label, '有无严重不良事件发生')
        self.assertEqual(untouched.value_override, '')
    def test_chunfeng_pregnancy_alias_is_explicit_and_project_scoped(self):
        mapped = map_field_reference(
            project_id=1718, form_name='妊娠试验', field_label='检查类型',
        )
        self.assertEqual((mapped.form_name, mapped.field_label), ('妊娠检查', '检查方式'))
        other_project = map_field_reference(
            project_id=1719, form_name='妊娠试验', field_label='检查类型',
        )
        self.assertEqual((other_project.form_name, other_project.field_label), ('妊娠试验', '检查类型'))

    def test_vital_item_is_mapped_to_result_with_same_row_condition(self):
        mapped = map_field_reference(
            project_id=1718, form_name='生命体征', field_label='体温',
            comparison_operator='NUMBER_GT',
        )
        self.assertEqual((mapped.field_label, mapped.condition_field, mapped.condition_value), ('检查结果', '检查项目', '体温'))

    def test_cross_vital_item_comparison_is_not_auto_mapped(self):
        mapped = map_field_reference(
            project_id=1718, form_name='生命体征', field_label='舒张压',
            comparison_operator='FIELD_GREATER_THAN_OR_EQUAL',
        )
        self.assertEqual((mapped.field_label, mapped.condition_field), ('舒张压', ''))
