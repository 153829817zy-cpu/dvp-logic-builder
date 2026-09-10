import unittest

from services.rule_generator import generate_rules


def required_check(check_id: str) -> dict:
    return {
        'check_type': 'REQUIRED',
        'check_type_label': '必填核查',
        'target_field': '目标字段',
        'dvp_row': {
            'check_id': check_id,
            'form_name': 'SAE 表',
            'query_desc': '目标字段缺失，请核对。',
        },
    }


class RuleGeneratorTests(unittest.TestCase):
    def test_duplicate_dvp_check_ids_are_given_unique_oids(self):
        rules = generate_rules([required_check('SAE-31'), required_check('SAE-31')])

        self.assertEqual([rule['rule_oid'] for rule in rules], ['SAE-31', 'SAE-31_002'])
        self.assertEqual(rules[1]['original_rule_oid'], 'SAE-31')
        self.assertIn('已自动调整为「SAE-31_002」', rules[1]['oid_adjustment'])

    def test_generated_duplicate_does_not_overwrite_an_explicit_oid(self):
        generated = required_check('')
        generated['dvp_row']['form_oid'] = 'SAE-31'
        explicit = required_check('SAE-31_001')

        rules = generate_rules([generated, explicit])

        self.assertEqual([rule['rule_oid'] for rule in rules], ['SAE-31_001_002', 'SAE-31_001'])
        self.assertEqual(rules[0]['original_rule_oid'], 'SAE-31_001')

    def test_unresolved_manual_form_gets_preview_only_oid(self):
        check = required_check('')
        check['needs_manual'] = True
        check['manual_reason'] = '未匹配到 RDMP 表单'

        rule = generate_rules([check])[0]

        self.assertEqual(rule['rule_oid'], 'PENDING_0001')
        self.assertTrue(rule['needs_manual'])
        self.assertEqual(rule['manual_reason'], '未匹配到 RDMP 表单')


if __name__ == '__main__':
    unittest.main()
