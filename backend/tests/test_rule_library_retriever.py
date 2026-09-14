import unittest
from unittest.mock import patch

from services.dvp_parser import DvpRow, _build_classify_prompt, classify_rows_with_llm_batched
from services.rule_library_retriever import retrieve_rule_library_examples


class RuleLibraryRetrieverTests(unittest.TestCase):
    def test_examples_expose_only_structure_fields(self):
        examples = retrieve_rule_library_examples([
            DvpRow(seq=1, form_name='不良事件', field_label='严重程度', query_desc='复杂核查'),
        ], limit=3)

        self.assertTrue(examples)
        forbidden = {'id', 'oid', 'uid', 'selector', 'target', 'condition_expression', 'assertion_expression'}
        for example in examples:
            self.assertFalse(forbidden & set(example))

    def test_prompt_keeps_library_as_reference_not_current_rule_input(self):
        prompt = _build_classify_prompt([
            DvpRow(seq=1, query_desc='[开始日期]应早于[结束日期]'),
        ], [{'source': 'builtin_rule_library', 'template': '[字段]不能缺失'}])

        self.assertIn('规则库的结构参考', prompt)
        self.assertIn('[开始日期]应早于[结束日期]', prompt)
        self.assertIn('[字段]不能缺失', prompt)

    @patch('services.dvp_parser.classify_rows_with_llm')
    def test_batched_llm_forwards_shared_library_reference(self, classify_with_llm):
        row = DvpRow(seq=1, query_desc='复杂核查')
        classify_with_llm.return_value = []
        library = [{'source': 'builtin_rule_library', 'template': '[字段]不能缺失'}]

        classify_rows_with_llm_batched([row], batch_size=1, rule_library_examples=library)

        self.assertEqual(classify_with_llm.call_args.kwargs['rule_library_examples'], library)


if __name__ == '__main__':
    unittest.main()
