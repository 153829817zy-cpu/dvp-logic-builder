import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from services.rule_selector_hints import (
    hint_matches_draft, load_rule_selector_hints, lookup_rule_selector_hint,
)


def selector(field_oid='TARGET', field_name='其他'):
    return {
        'type': 'SELECTOR', 'path': f'JHNFS/V1/form/group/{field_oid}',
        'selector': {'list': [
            {'nodeType': 1, 'oid': 'JHNFS', 'cnName': '计划内访视'},
            {'nodeType': 2, 'oid': 'V1', 'cnName': '筛选期'},
            {'nodeType': 3, 'oid': 'form', 'cnName': '现病史'},
            {'nodeType': 4, 'oid': 'group', 'cnName': '现病史'},
            {'nodeType': 6, 'oid': field_oid, 'cnName': field_name},
        ]},
    }


class RuleSelectorHintTests(unittest.TestCase):
    def test_adjacent_group_and_field_labels_match_flattened_dvp_label(self):
        hint = {
            'query_text': '[是否进行评测]填写为<是>，[最大号积木][左手用时]缺失，请核对。',
        }
        self.assertTrue(hint_matches_draft(
            hint,
            '[是否进行评测]填写为<是>，[最大号积木左手用时]缺失，请核对。',
        ))

    def test_adjacent_label_normalization_does_not_hide_semantic_change(self):
        hint = {'query_text': '[最大号积木][左手用时]缺失，请核对。'}
        self.assertFalse(hint_matches_draft(hint, '[最小号积木左手用时]缺失，请核对。'))

    def test_loads_only_matching_project_snapshot_and_keeps_condition_order(self):
        with tempfile.TemporaryDirectory() as temp:
            rdmp = Path(temp) / 'rdmp'; rdmp.mkdir()
            (rdmp / 'context.json').write_text(json.dumps({
                'project_id': 1701, 'version_id': 2, 'snapshot_id': 3,
            }), encoding='utf-8')
            (rdmp / 'rules.json').write_text(json.dumps([{
                'oid': 'MH4-4', 'desc': '[损伤原因]填写为<其他>，[其他]缺失，请核对。',
                'detail': {
                    'targetObj': selector('MH4CODOT'),
                    'conditionExp': [selector('MH4COD', '损伤原因'), selector('MH4COD', '当前')],
                },
            }], ensure_ascii=False), encoding='utf-8')

            hints = load_rule_selector_hints(
                temp, project_id=1701, version_id=2, snapshot_id=3,
            )

            self.assertEqual(hints['MH4-4']['target']['field_oid'], 'MH4CODOT')
            self.assertEqual([x['field_oid'] for x in hints['MH4-4']['conditions']], ['MH4COD'])
            self.assertTrue(hint_matches_draft(
                hints['MH4-4'], '[损伤原因]填写为<其他>，\n[其他]缺失，请核对。',
            ))

    def test_rejects_stale_snapshot_and_changed_rule_text(self):
        with tempfile.TemporaryDirectory() as temp:
            rdmp = Path(temp) / 'rdmp'; rdmp.mkdir()
            (rdmp / 'context.json').write_text(json.dumps({
                'project_id': 1701, 'version_id': 2, 'snapshot_id': 99,
            }), encoding='utf-8')
            (rdmp / 'rules.json').write_text('[]', encoding='utf-8')
            self.assertEqual(load_rule_selector_hints(
                temp, project_id=1701, version_id=2, snapshot_id=3,
            ), {})
            self.assertFalse(hint_matches_draft(
                {'query_text': '[用药频次]填写为<其他>，[其他]缺失，请核对。'},
                '[用药频次]填写为<是>，[其他]缺失，请核对。',
            ))

    def test_lookup_falls_back_to_unique_normalized_query_not_an_ambiguous_one(self):
        with tempfile.TemporaryDirectory() as temp:
            rdmp = Path(temp) / 'rdmp'; rdmp.mkdir()
            (rdmp / 'context.json').write_text(json.dumps({
                'project_id': 1701, 'version_id': 2, 'snapshot_id': 3,
            }), encoding='utf-8')
            (rdmp / 'rules.json').write_text(json.dumps([
                {'oid': 'ONE', 'desc': '[唯一]缺失，请核对。', 'detail': {'targetObj': selector('ONE')}},
                {'oid': 'TWO', 'desc': '[重复]缺失，请核对。', 'detail': {'targetObj': selector('TWO')}},
                {'oid': 'THREE', 'desc': '[重复]缺失，请核对。', 'detail': {'targetObj': selector('THREE')}},
            ], ensure_ascii=False), encoding='utf-8')
            hints = load_rule_selector_hints(temp, project_id=1701, version_id=2, snapshot_id=3)
            self.assertEqual(
                lookup_rule_selector_hint(hints, '', '[唯一]缺失，请核对。')['rule_oid'], 'ONE',
            )
            self.assertIsNone(lookup_rule_selector_hint(hints, '', '[重复]缺失，请核对。'))
            self.assertEqual(
                lookup_rule_selector_hint(hints, 'MISSING', '[唯一]缺失，请核对。')['rule_oid'], 'ONE',
            )
            self.assertIsNone(lookup_rule_selector_hint(hints, 'ONE', '[唯一]填写为<是>，请核对。'))


if __name__ == '__main__':
    unittest.main()
